"""Pluggable SMS delivery + notification outbox.

For the demo the gateway is ``ConsoleSMSGateway``: messages are printed to the container
log and kept in the ``notifications`` table, where the debug endpoints can read them.
A real gateway only needs to implement ``SMSGateway.send``.
"""
from __future__ import annotations

import logging
from typing import Optional, Protocol

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Notification, utcnow

log = logging.getLogger("smartkrishok.sms")


class SMSGateway(Protocol):
    def send(self, phone: str, message: str) -> bool: ...


class ConsoleSMSGateway:
    def send(self, phone: str, message: str) -> bool:
        line = f"[SMS -> {phone}] {message}"
        log.warning(line)
        print(line, flush=True)
        return True


_GATEWAYS = {"console": ConsoleSMSGateway}
gateway: SMSGateway = _GATEWAYS.get(settings.sms_gateway, ConsoleSMSGateway)()


def set_gateway(gw: SMSGateway) -> None:
    global gateway
    gateway = gw


def notify(db: Session, *, recipient_type: str, recipient_id: Optional[int], phone: Optional[str],
           kind: str, message: str, channel: str = "SMS", order_id: Optional[int] = None) -> Notification:
    """Queue a notification and, for SMS, hand it to the gateway. Caller commits."""
    n = Notification(recipient_type=recipient_type, recipient_id=recipient_id, phone=phone,
                     channel=channel, kind=kind, message=message, related_order_id=order_id)
    if channel == "SMS" and phone:
        ok = gateway.send(phone, message)
        n.status, n.sent_at = ("SENT", utcnow()) if ok else ("FAILED", None)
    else:
        n.status = "SENT"
        n.sent_at = utcnow()
    db.add(n)
    db.flush()
    return n


def notify_farmer(db: Session, farmer, kind: str, message: str, order_id: Optional[int] = None):
    # Every farmer gets SMS (works on any phone); smartphone users also see it in-app,
    # because the farmer app lists the same rows.
    return notify(db, recipient_type="FARMER", recipient_id=farmer.id, phone=farmer.phone,
                  kind=kind, message=message, order_id=order_id)


def notify_dealer(db: Session, dealer, kind: str, message: str, order_id: Optional[int] = None,
                  sms: bool = True):
    return notify(db, recipient_type="DEALER", recipient_id=dealer.id, phone=dealer.phone,
                  kind=kind, message=message, order_id=order_id, channel="SMS" if sms else "APP")
