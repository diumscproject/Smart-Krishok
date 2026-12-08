"""Payment orchestration: idempotent, OTP-gated, with reconciliation of unknown CBS results.

pay():
  1. Idempotency: a key seen before returns the original outcome. Never a second debit.
     An order also has at most one purchase transaction (unique order_id), so even a
     *different* key cannot pay the same order twice.
  2. Rule engine, checks 1–8 (8 = OTP), with row locks on card and stock.
  3. HOLD: reserve the amount on the card and decrement dealer stock; commit (INITIATED).
  4. DEBIT the farmer's card at the CBS (reference <txn_ref>-D).
       SUCCESS -> order PAID, release hold, CREDIT dealer (<txn_ref>-C) -> COMPLETED
       FAILED  -> release hold, restore stock, order REJECTED, farmer notified
       UNKNOWN -> PENDING_RECONCILIATION; hold and stock stay reserved; farmer told to wait
  5. reconcile() resolves UNKNOWN by looking the reference up at the CBS, and retries any
     dealer credit that did not confirm. Postings are idempotent by reference.
"""
from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models import Card, Dealer, Farmer, Order, Scheme, Stock, Transaction, User, utcnow
from . import audit
from .cbs_client import CbsResult, cbs
from .orders import get_order_for_actor, notify_rejection, rejection_error, serialize_order, serialize_txn
from .rules import evaluate
from .sms import notify_dealer, notify_farmer
from .timeutil import aware

log = logging.getLogger("smartkrishok.payments")

# A rule failure at payment time that leaves the order open (the farmer can simply retry).
RETRYABLE_OTP_CODES = {"OTP_INVALID", "OTP_EXPIRED", "OTP_NOT_ISSUED", "OTP_ALREADY_USED"}


def new_txn_ref(prefix: str = "TXN") -> str:
    return f"{prefix}-{utcnow():%y%m%d%H%M%S}-{secrets.token_hex(3).upper()}"


# ----------------------------------------------------------------------------- responses
def payment_response(db: Session, txn: Transaction, replay: bool = False) -> tuple[int, dict]:
    order = db.get(Order, txn.order_id)
    body = {"order": serialize_order(db, order, include_txn=False), "transaction": serialize_txn(txn),
            "idempotent_replay": replay}
    if txn.status in ("COMPLETED", "DEBITED"):
        body.update(result="COMPLETED", message="Payment successful. Dealer may hand over the goods.")
        return 200, body
    if txn.status in ("INITIATED", "PENDING_RECONCILIATION"):
        body.update(result="PENDING",
                    message="Bank confirmation pending. Do NOT pay again; the result will be reconciled "
                            "automatically and the farmer notified by SMS.")
        return 202, body
    raise AppError(422, txn.failure_code or "PAYMENT_FAILED", txn.failure_reason or "Payment failed",
                   order_id=order.id, order_status=order.status, transaction=_jsonable(serialize_txn(txn)),
                   idempotent_replay=replay)


def _jsonable(d: dict) -> dict:
    return {k: (str(v) if isinstance(v, Decimal) else v.isoformat() if hasattr(v, "isoformat") else v)
            for k, v in d.items()}


# ----------------------------------------------------------------------------- pay
def pay(db: Session, actor: User, order_id: int, otp_code: str, idempotency_key: Optional[str]) -> tuple[int, dict]:
    if not idempotency_key or len(idempotency_key) < 8:
        raise AppError(400, "IDEMPOTENCY_KEY_REQUIRED",
                       "Send a unique Idempotency-Key header (>= 8 chars) and reuse it on retries")
    key = f"PAY:{idempotency_key}"

    existing = db.scalar(select(Transaction).where(Transaction.idempotency_key == key))
    if existing:
        if existing.order_id != order_id:
            raise AppError(422, "IDEMPOTENCY_KEY_REUSED", "This Idempotency-Key was used for a different order")
        get_order_for_actor(db, actor, order_id)  # authorisation still applies on replay
        return payment_response(db, existing, replay=True)

    order = get_order_for_actor(db, actor, order_id, lock=True)
    if actor.role == "admin":
        raise AppError(403, "FORBIDDEN", "Admins cannot pay on behalf of a farmer")

    prior = db.scalar(select(Transaction).where(Transaction.order_id == order.id))
    if prior:
        if prior.status in ("COMPLETED", "DEBITED"):
            raise AppError(409, "ORDER_ALREADY_PAID", "This order is already paid",
                           transaction=_jsonable(serialize_txn(prior)))
        if prior.status in ("INITIATED", "PENDING_RECONCILIATION"):
            raise AppError(409, "PAYMENT_IN_PROGRESS", "A payment for this order is awaiting bank confirmation",
                           transaction=_jsonable(serialize_txn(prior)))
    if order.status != "PENDING_PAYMENT":
        raise AppError(409, "ORDER_NOT_PAYABLE", f"Order is {order.status}")

    items = [(i.product_id, i.quantity) for i in order.items]
    result = evaluate(db, farmer_id=order.farmer_id, dealer_id=order.dealer_id, items=items, order=order,
                      otp_code=otp_code, check_otp=True, lock=True)
    details = {"stage": "payment", "checks": result.trace, "amount": str(order.total_amount)}

    if not result.passed:
        if result.code in RETRYABLE_OTP_CODES:
            audit.record(db, action="PAYMENT_REJECTED", outcome="REJECTED", actor=actor, entity_type="order",
                         entity_id=order.id, reason_code=result.code, reason=result.message,
                         farmer_id=order.farmer_id, dealer_id=order.dealer_id, details=details)
            notify_farmer(db, result.farmer, "REJECTION",
                          f"Smart Krishok: payment for order {order.order_no} not approved: {result.message}",
                          order_id=order.id)
            db.commit()
            raise rejection_error(order, result)
        order.status, order.rejection_code, order.rejection_reason = "REJECTED", result.code, result.message[:300]
        audit.record(db, action="PAYMENT_REJECTED", outcome="REJECTED", actor=actor, entity_type="order",
                     entity_id=order.id, reason_code=result.code, reason=result.message,
                     farmer_id=order.farmer_id, dealer_id=order.dealer_id, details=details)
        notify_rejection(db, order, result, "Payment for order")
        db.commit()
        raise rejection_error(order, result)

    # ---- HOLD (money reserved on the card, stock reserved at the dealer), then commit
    card, amount = result.card, Decimal(order.total_amount)
    txn = Transaction(txn_ref=new_txn_ref(), idempotency_key=key, type="PURCHASE", order_id=order.id,
                      farmer_id=order.farmer_id, dealer_id=order.dealer_id, scheme_id=order.scheme_id,
                      amount=amount, status="INITIATED")
    txn.cbs_debit_ref, txn.cbs_credit_ref = f"{txn.txn_ref}-D", f"{txn.txn_ref}-C"
    card.held_amount = Decimal(card.held_amount) + amount
    for it in order.items:
        stock = db.scalar(select(Stock).where(Stock.dealer_id == order.dealer_id, Stock.product_id == it.product_id))
        stock.quantity -= it.quantity
    order.status = "PAYMENT_PROCESSING"
    db.add(txn)
    audit.record(db, action="PAYMENT_HOLD", actor=actor, entity_type="transaction", entity_id=txn.txn_ref,
                 farmer_id=order.farmer_id, dealer_id=order.dealer_id, details=details)
    try:
        db.commit()
    except IntegrityError:
        # Lost a race with a concurrent request using the same key / same order.
        db.rollback()
        again = db.scalar(select(Transaction).where(Transaction.idempotency_key == key))
        if again:
            return payment_response(db, again, replay=True)
        raise AppError(409, "PAYMENT_IN_PROGRESS", "A payment for this order is already in progress")

    # ---- DEBIT at the CBS (no DB locks held across the network call)
    res = cbs.debit(card.cbs_account_no, amount, txn.cbs_debit_ref,
                    narration=f"Smart Krishok purchase {order.order_no}")
    _apply_debit_outcome(db, txn.id, res, actor=actor)
    db.refresh(txn)
    return payment_response(db, txn)


def _apply_debit_outcome(db: Session, txn_id: int, res: CbsResult, actor: Optional[User] = None,
                         via: str = "payment") -> str:
    """Move a purchase transaction forward given the CBS debit outcome. Safe to call twice."""
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id).with_for_update())
    if txn.status not in ("INITIATED", "PENDING_RECONCILIATION"):
        db.rollback()
        return txn.status
    order = db.scalar(select(Order).where(Order.id == txn.order_id).with_for_update())
    card = db.scalar(select(Card).where(Card.farmer_id == txn.farmer_id).with_for_update())
    farmer, dealer = db.get(Farmer, txn.farmer_id), db.get(Dealer, txn.dealer_id)
    amount = Decimal(txn.amount)
    role = None if actor else "system"

    if res.outcome == "SUCCESS":
        card.held_amount = Decimal(card.held_amount) - amount
        if res.balance_after is not None:
            card.balance = res.balance_after
        txn.status, txn.balance_after = "DEBITED", res.balance_after
        order.status, order.paid_at = "PAID", utcnow()
        audit.record(db, action="CARD_DEBITED", actor=actor, actor_role=role, entity_type="transaction",
                     entity_id=txn.txn_ref, farmer_id=txn.farmer_id, dealer_id=txn.dealer_id,
                     details={"via": via, "cbs_ref": txn.cbs_debit_ref, "amount": str(amount),
                              "balance_after": str(res.balance_after)})
        notify_farmer(db, farmer, "RECEIPT",
                      f"Smart Krishok receipt: BDT {amount} paid to {dealer.shop_name} for order {order.order_no}. "
                      f"Txn {txn.txn_ref}. Card balance BDT {card.balance}.", order_id=order.id)
        notify_dealer(db, dealer, "PAYMENT_RECEIVED",
                      f"Order {order.order_no} PAID (BDT {amount}, txn {txn.txn_ref}). Hand over the goods.",
                      order_id=order.id, sms=False)
        db.commit()
        _credit_dealer(db, txn.id, via=via)
        return "DEBITED"

    if res.outcome in ("FAILED", "NOT_FOUND"):
        code = "CBS_NOT_APPLIED" if res.outcome == "NOT_FOUND" else f"CBS_{res.reason or 'DECLINED'}"
        msg = ("Bank confirms the debit was never applied; no money moved" if res.outcome == "NOT_FOUND"
               else f"Bank declined the debit ({res.reason}); no money moved")
        card.held_amount = Decimal(card.held_amount) - amount
        for it in order.items:
            stock = db.scalar(select(Stock).where(Stock.dealer_id == txn.dealer_id,
                                                  Stock.product_id == it.product_id).with_for_update())
            stock.quantity += it.quantity
        txn.status, txn.failure_code, txn.failure_reason = "FAILED", code, msg
        order.status, order.rejection_code, order.rejection_reason = "REJECTED", code, msg
        audit.record(db, action="PAYMENT_FAILED", outcome="REJECTED", actor=actor, actor_role=role,
                     entity_type="transaction", entity_id=txn.txn_ref, reason_code=code, reason=msg,
                     farmer_id=txn.farmer_id, dealer_id=txn.dealer_id, details={"via": via, "cbs": res.data})
        notify_farmer(db, farmer, "REJECTION",
                      f"Smart Krishok: payment for order {order.order_no} failed. {msg}.", order_id=order.id)
        db.commit()
        return "FAILED"

    # UNKNOWN: money may or may not have moved. Keep the hold, reconcile later.
    if txn.status != "PENDING_RECONCILIATION":
        txn.status, order.status = "PENDING_RECONCILIATION", "PENDING_RECONCILIATION"
        txn.failure_reason = f"CBS result unknown: {res.reason}"
        audit.record(db, action="PAYMENT_UNKNOWN", outcome="PENDING", actor=actor, actor_role=role,
                     entity_type="transaction", entity_id=txn.txn_ref, reason_code="CBS_UNKNOWN",
                     reason=res.reason, farmer_id=txn.farmer_id, dealer_id=txn.dealer_id, details={"via": via})
        notify_farmer(db, farmer, "PAYMENT_PENDING",
                      f"Smart Krishok: payment for order {order.order_no} is awaiting bank confirmation. "
                      "Do not pay again. You will get an SMS when it is confirmed.", order_id=order.id)
        db.commit()
    else:
        db.rollback()
    return "PENDING_RECONCILIATION"


def _credit_dealer(db: Session, txn_id: int, via: str) -> str:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id).with_for_update())
    if txn.status != "DEBITED":
        db.rollback()
        return txn.status
    dealer = db.get(Dealer, txn.dealer_id)
    db.commit()  # release lock during the network call; credit is idempotent by reference
    res = cbs.credit(dealer.cbs_account_no, Decimal(txn.amount), txn.cbs_credit_ref,
                     narration=f"Smart Krishok settlement {txn.txn_ref}")
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id).with_for_update())
    if res.outcome == "SUCCESS" and txn.status == "DEBITED":
        txn.status, txn.completed_at, txn.failure_reason = "COMPLETED", utcnow(), None
        audit.record(db, action="DEALER_CREDITED", actor_role="system", entity_type="transaction",
                     entity_id=txn.txn_ref, farmer_id=txn.farmer_id, dealer_id=txn.dealer_id,
                     details={"via": via, "cbs_ref": txn.cbs_credit_ref, "amount": str(txn.amount)})
        db.commit()
        return "COMPLETED"
    if txn.status == "DEBITED":
        txn.failure_reason = f"Dealer settlement pending: {res.outcome} {res.reason or ''}".strip()
        audit.record(db, action="DEALER_CREDIT_PENDING", outcome="PENDING", actor_role="system",
                     entity_type="transaction", entity_id=txn.txn_ref, reason_code=f"CBS_{res.outcome}",
                     reason=res.reason, farmer_id=txn.farmer_id, dealer_id=txn.dealer_id, details={"via": via})
        db.commit()
    else:
        db.rollback()
    return txn.status


# ----------------------------------------------------------------------------- reconciliation
def reconcile(db: Session, min_age_seconds: int = 60) -> dict:
    """Resolve purchase/disbursement transactions whose CBS outcome is not yet known.

    PENDING_RECONCILIATION — look up the CBS reference: applied -> complete; never applied
                             -> fail and release; CBS still unreachable -> leave for next run.
    INITIATED older than ``min_age_seconds`` — process crashed mid-call; treated the same way.
    DEBITED — farmer paid, dealer credit unconfirmed; retry the (idempotent) credit.
    """
    summary = {"checked": 0, "completed": 0, "failed": 0, "still_pending": 0, "dealer_credits_settled": 0}
    cutoff = utcnow() - timedelta(seconds=min_age_seconds)
    rows = db.scalars(select(Transaction).where(
        Transaction.status.in_(("PENDING_RECONCILIATION", "INITIATED", "DEBITED"))).order_by(Transaction.id)).all()
    db.commit()
    for t in rows:
        if t.status == "INITIATED" and aware(t.created_at) > cutoff:
            continue
        summary["checked"] += 1
        try:
            if t.type == "DISBURSEMENT":
                from .disbursement import reconcile_disbursement
                out = reconcile_disbursement(db, t.id)
            elif t.status == "DEBITED":
                out = _credit_dealer(db, t.id, via="reconciliation")
                if out == "COMPLETED":
                    summary["dealer_credits_settled"] += 1
                continue
            else:
                res = cbs.status(t.cbs_debit_ref)
                out = _apply_debit_outcome(db, t.id, res, via="reconciliation")
                if out == "DEBITED":
                    db.refresh(t)
                    out = "COMPLETED" if t.status == "COMPLETED" else "DEBITED"
        except Exception:  # never let one bad row stop the loop
            log.exception("reconcile failed for txn %s", t.id)
            db.rollback()
            out = "PENDING_RECONCILIATION"
        if out in ("COMPLETED", "DEBITED"):
            summary["completed"] += 1
        elif out == "FAILED":
            summary["failed"] += 1
        else:
            summary["still_pending"] += 1
    return summary
