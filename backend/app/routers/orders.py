"""Shared order + payment endpoints. Flow A (farmer app) and Flow B (dealer on behalf) both
use exactly these routes; the JWT decides the actor."""
from typing import Optional

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..errors import AppError, to_json
from ..models import OtpChallenge, Transaction, User
from ..schemas import OrderCreate, OrderOut, OtpIssuedOut, PayIn, PaymentOut, TransactionOut
from ..security import get_current_user, require_roles
from ..services import audit, otp as otp_service, payments
from ..services.orders import cancel_order, create_order, fulfil_order, get_order_for_actor, serialize_order

router = APIRouter(tags=["orders & payments"])
farmer_or_dealer = require_roles("farmer", "dealer")


@router.post("/orders", response_model=OrderOut, status_code=201,
             responses={200: {"description": "Replay of an order already created with this Idempotency-Key"},
                        422: {"description": "Rejected by the rule engine; body.error has code, check and trace"}})
def place_order(body: OrderCreate, user: User = Depends(farmer_or_dealer), db: Session = Depends(get_db),
                idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
    """Place an order. **Farmer token** → send `dealer_id` (Flow A). **Dealer token** → send
    `farmer_id` (Flow B). Runs rule checks 1–7. A rejected order is still stored (status
    REJECTED), logged, and the farmer is SMS'd; on OUT_OF_STOCK the dealer gets a restock alert.
    No money is held at this stage."""
    code, data = create_order(db, user, body, idempotency_key)
    return JSONResponse(status_code=code, content=to_json(data))


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return serialize_order(db, get_order_for_actor(db, user, order_id))


@router.post("/orders/{order_id}/otp", response_model=OtpIssuedOut)
def request_otp(order_id: int, user: User = Depends(farmer_or_dealer), db: Session = Depends(get_db)):
    """Send a one-time password to the **farmer's own phone** by SMS. Any earlier OTP for this
    order stops working. Max 5 OTPs per order."""
    order = get_order_for_actor(db, user, order_id, lock=True)
    if order.status != "PENDING_PAYMENT":
        raise AppError(409, "ORDER_NOT_PAYABLE", f"Order is {order.status}")
    sent = db.scalar(select(func.count()).select_from(OtpChallenge).where(OtpChallenge.order_id == order.id))
    if sent >= 5:
        raise AppError(429, "OTP_RESEND_LIMIT", "Too many OTPs requested for this order; place a new order")
    ch = otp_service.issue(db, order)
    audit.record(db, action="OTP_ISSUED", actor=user, entity_type="order", entity_id=order.id,
                 farmer_id=order.farmer_id, dealer_id=order.dealer_id,
                 details={"phone": otp_service.mask_phone(ch.phone), "expires_at": ch.expires_at.isoformat()})
    db.commit()
    return {"order_id": order.id, "sent_to": otp_service.mask_phone(ch.phone), "expires_at": ch.expires_at,
            "expires_in_seconds": settings.otp_ttl_seconds, "max_attempts": settings.otp_max_attempts}


@router.post("/orders/{order_id}/pay", response_model=PaymentOut,
             responses={202: {"description": "Bank result unknown — reconciliation pending. Do not pay again."},
                        409: {"description": "Already paid / in progress / not payable"},
                        422: {"description": "Rejected (rule check failed, wrong OTP, bank declined)"}})
def pay_order(order_id: int, body: PayIn, user: User = Depends(farmer_or_dealer), db: Session = Depends(get_db),
              idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
    """Settle the order from the farmer's card. Requires the farmer's OTP and an
    **Idempotency-Key** header. Re-sending the same key returns the original result and never
    debits twice — clients on a weak connection should retry with the same key."""
    code, data = payments.pay(db, user, order_id, body.otp, idempotency_key)
    return JSONResponse(status_code=code, content=to_json(data),
                        headers={"Idempotent-Replay": "true" if data.get("idempotent_replay") else "false"})


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: int, user: User = Depends(farmer_or_dealer), db: Session = Depends(get_db)):
    return cancel_order(db, user, order_id)


@router.post("/orders/{order_id}/fulfil", response_model=OrderOut)
def fulfil(order_id: int, user: User = Depends(require_roles("dealer")), db: Session = Depends(get_db)):
    """Dealer confirms the goods were handed over (PAID → FULFILLED)."""
    return fulfil_order(db, user, order_id)


@router.get("/transactions/{txn_ref}", response_model=TransactionOut)
def get_transaction(txn_ref: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Poll a payment's status (e.g. after a 202 PENDING)."""
    t = db.scalar(select(Transaction).where(Transaction.txn_ref == txn_ref))
    if t is None or (user.role == "farmer" and t.farmer_id != user.farmer_id) or \
            (user.role == "dealer" and t.dealer_id != user.dealer_id):
        raise AppError(404, "NOT_FOUND", "Transaction not found")
    return t
