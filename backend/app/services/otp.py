"""One-time passwords: single use, short expiry, lockout after N failed attempts.

The code itself is never stored, only an HMAC of it bound to the order. It is delivered to
the *farmer's own phone* by SMS — that is the identity control for both purchase flows.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import OtpChallenge, Order, utcnow
from .sms import notify_farmer
from .timeutil import aware


def _hash(order_id: int, code: str) -> str:
    return hmac.new(settings.jwt_secret.encode(), f"{order_id}:{code}".encode(), hashlib.sha256).hexdigest()


def mask_phone(phone: str) -> str:
    return phone[:3] + "*" * max(0, len(phone) - 6) + phone[-3:] if len(phone) > 6 else phone


def issue(db: Session, order: Order) -> OtpChallenge:
    """Issue a fresh OTP for ``order`` (supersedes any active one) and SMS it to the farmer."""
    for old in db.scalars(select(OtpChallenge).where(OtpChallenge.order_id == order.id,
                                                     OtpChallenge.status == "ACTIVE")):
        old.status = "SUPERSEDED"
    code = "".join(secrets.choice("0123456789") for _ in range(settings.otp_length))
    farmer = order.farmer
    ch = OtpChallenge(order_id=order.id, farmer_id=farmer.id, phone=farmer.phone,
                      code_hash=_hash(order.id, code),
                      expires_at=utcnow() + timedelta(seconds=settings.otp_ttl_seconds))
    db.add(ch)
    db.flush()
    minutes = max(1, settings.otp_ttl_seconds // 60)
    notify_farmer(db, farmer, "OTP",
                  f"Smart Krishok OTP {code}. Pay BDT {order.total_amount} to {order.dealer.shop_name} "
                  f"for order {order.order_no}. Valid {minutes} min. Share it only to approve this purchase.",
                  order_id=order.id)
    return ch


@dataclass
class OtpResult:
    ok: bool
    code: Optional[str] = None
    message: Optional[str] = None
    attempts_remaining: Optional[int] = None


def verify(db: Session, order: Order, code: Optional[str]) -> OtpResult:
    """Check ``code`` against the order's latest challenge. Mutates attempt counters; caller commits."""
    ch = db.scalar(select(OtpChallenge).where(OtpChallenge.order_id == order.id)
                   .order_by(OtpChallenge.id.desc()).limit(1))
    if ch is None or ch.status == "SUPERSEDED":
        return OtpResult(False, "OTP_NOT_ISSUED", "No OTP has been issued for this order; request one first")
    if ch.status == "LOCKED":
        return OtpResult(False, "OTP_LOCKED", "OTP locked after too many wrong attempts", 0)
    if ch.status == "USED":
        return OtpResult(False, "OTP_ALREADY_USED", "This OTP has already been used")
    if ch.status == "EXPIRED" or aware(ch.expires_at) < utcnow():
        ch.status = "EXPIRED"
        return OtpResult(False, "OTP_EXPIRED", "OTP has expired; request a new one")
    if not code or not hmac.compare_digest(ch.code_hash, _hash(order.id, code.strip())):
        ch.attempts += 1
        left = settings.otp_max_attempts - ch.attempts
        if left <= 0:
            ch.status = "LOCKED"
            return OtpResult(False, "OTP_LOCKED",
                             f"Wrong OTP entered {settings.otp_max_attempts} times; OTP locked", 0)
        return OtpResult(False, "OTP_INVALID", f"Wrong OTP; {left} attempt(s) left", left)
    ch.status = "USED"
    ch.used_at = utcnow()
    return OtpResult(True)
