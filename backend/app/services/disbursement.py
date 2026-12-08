"""Disbursement: credit the scheme's FIXED subsidy amount to each eligible farmer's card.

One disbursement per card per scheme (idempotency key DISB:<scheme>:<card>), so running it
twice never pays a farmer twice. Unknown CBS results are reconciled like purchases.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models import Card, Farmer, Scheme, Transaction, User, utcnow
from . import audit
from .cbs_client import cbs
from .payments import new_txn_ref
from .sms import notify_farmer


def _complete(db: Session, txn: Transaction, card: Card, farmer: Farmer, balance_after, via: str):
    txn.status, txn.completed_at, txn.balance_after = "COMPLETED", utcnow(), balance_after
    if balance_after is not None:
        card.balance = balance_after
    audit.record(db, action="SUBSIDY_DISBURSED", actor_role="system", entity_type="transaction",
                 entity_id=txn.txn_ref, farmer_id=farmer.id,
                 details={"via": via, "amount": str(txn.amount), "card": card.card_number})
    notify_farmer(db, farmer, "DISBURSEMENT",
                  f"Smart Krishok: subsidy BDT {txn.amount} credited to card {card.card_number}. "
                  f"Balance BDT {card.balance}. Use only for approved inputs at authorised dealers in your zone.")


def disburse(db: Session, actor: User, scheme_id: int, farmer_ids: Optional[list[int]] = None) -> dict:
    scheme = db.get(Scheme, scheme_id)
    if scheme is None:
        raise AppError(404, "NOT_FOUND", f"Scheme {scheme_id} not found")
    if scheme.status != "ACTIVE":
        raise AppError(409, "SCHEME_INACTIVE", "Disbursement only for an ACTIVE scheme")
    amount = Decimal(scheme.subsidy_amount)
    q = select(Card).where(Card.scheme_id == scheme.id).order_by(Card.id)
    if farmer_ids:
        q = q.where(Card.farmer_id.in_(farmer_ids))
    cards = db.scalars(q).all()
    out = {"scheme_id": scheme.id, "amount_per_farmer": str(amount), "disbursed": [], "already_disbursed": [],
           "skipped_ineligible": [], "failed": [], "pending": []}
    for card in cards:
        farmer = db.get(Farmer, card.farmer_id)
        key = f"DISB:{scheme.id}:{card.id}"
        prior = db.scalar(select(Transaction).where(Transaction.idempotency_key == key))
        if prior is not None and prior.status != "FAILED":
            out["already_disbursed" if prior.status == "COMPLETED" else "pending"].append(farmer.id)
            continue
        if farmer.status != "ACTIVE" or card.status != "ACTIVE":
            out["skipped_ineligible"].append(farmer.id)
            continue
        if prior is not None:  # an earlier attempt failed outright: retry under a fresh key suffix
            key = f"{key}:{prior.id}"
        txn = Transaction(txn_ref=new_txn_ref("DSB"), idempotency_key=key, type="DISBURSEMENT",
                          farmer_id=farmer.id, scheme_id=scheme.id, amount=amount, status="INITIATED")
        txn.cbs_credit_ref = f"{txn.txn_ref}-C"
        db.add(txn)
        db.commit()
        res = cbs.credit(card.cbs_account_no, amount, txn.cbs_credit_ref,
                         narration=f"Subsidy {scheme.code}")
        if res.outcome == "SUCCESS":
            _complete(db, txn, card, farmer, res.balance_after, via="disbursement")
            out["disbursed"].append(farmer.id)
        elif res.outcome == "FAILED":
            txn.status, txn.failure_code, txn.failure_reason = "FAILED", f"CBS_{res.reason}", "Bank declined credit"
            audit.record(db, action="SUBSIDY_DISBURSE_FAILED", outcome="ERROR", actor=actor, entity_type="transaction",
                         entity_id=txn.txn_ref, reason_code=txn.failure_code, farmer_id=farmer.id)
            out["failed"].append(farmer.id)
        else:
            txn.status, txn.failure_reason = "PENDING_RECONCILIATION", f"CBS result unknown: {res.reason}"
            audit.record(db, action="SUBSIDY_DISBURSE_UNKNOWN", outcome="PENDING", actor=actor,
                         entity_type="transaction", entity_id=txn.txn_ref, reason_code="CBS_UNKNOWN",
                         farmer_id=farmer.id)
            out["pending"].append(farmer.id)
        db.commit()
    audit.record(db, action="DISBURSEMENT_RUN", actor=actor, entity_type="scheme", entity_id=scheme.id,
                 details={k: v for k, v in out.items()})
    db.commit()
    return out


def reconcile_disbursement(db: Session, txn_id: int) -> str:
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id).with_for_update())
    if txn.status not in ("PENDING_RECONCILIATION", "INITIATED"):
        db.rollback()
        return txn.status
    res = cbs.status(txn.cbs_credit_ref)
    card = db.scalar(select(Card).where(Card.farmer_id == txn.farmer_id).with_for_update())
    farmer = db.get(Farmer, txn.farmer_id)
    if res.outcome == "SUCCESS":
        _complete(db, txn, card, farmer, res.balance_after, via="reconciliation")
    elif res.outcome in ("FAILED", "NOT_FOUND"):
        txn.status, txn.failure_code = "FAILED", "CBS_NOT_APPLIED" if res.outcome == "NOT_FOUND" else f"CBS_{res.reason}"
        txn.failure_reason = "Credit never applied at the bank; run disbursement again to retry"
        audit.record(db, action="SUBSIDY_DISBURSE_FAILED", outcome="ERROR", actor_role="system",
                     entity_type="transaction", entity_id=txn.txn_ref, reason_code=txn.failure_code,
                     farmer_id=txn.farmer_id)
    else:
        db.rollback()
        return "PENDING_RECONCILIATION"
    db.commit()
    return txn.status
