"""Order placement — ONE code path for both purchase flows.

Flow A: a smartphone farmer places the order himself (actor = farmer, he names the dealer).
Flow B: a dealer builds the order on a feature-phone farmer's behalf (actor = dealer, he
        names the farmer).
Only the actor and channel differ; the same rule engine runs on both.
"""
from __future__ import annotations

import secrets
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models import Dealer, Order, OrderItem, Product, Transaction, User, utcnow
from . import audit
from .otp import mask_phone
from .rules import RuleResult, evaluate
from .sms import notify_dealer, notify_farmer


def new_order_no() -> str:
    return f"ORD-{utcnow():%y%m%d}-{secrets.token_hex(3).upper()}"


def serialize_order(db: Session, o: Order, include_txn: bool = True) -> dict:
    txn = db.scalar(select(Transaction).where(Transaction.order_id == o.id)) if include_txn else None
    return {
        "id": o.id, "order_no": o.order_no,
        "farmer_id": o.farmer_id, "farmer_name": o.farmer.name if o.farmer else None,
        "farmer_phone_masked": mask_phone(o.farmer.phone) if o.farmer else None,
        "dealer_id": o.dealer_id, "dealer_shop_name": o.dealer.shop_name if o.dealer else None,
        "scheme_id": o.scheme_id, "channel": o.channel, "status": o.status,
        "total_amount": o.total_amount, "rejection_code": o.rejection_code,
        "rejection_reason": o.rejection_reason,
        "items": [{"product_id": i.product_id, "product_name": i.product.name, "unit": i.product.unit,
                   "quantity": i.quantity, "unit_price": i.unit_price, "line_total": i.line_total}
                  for i in o.items],
        "created_at": o.created_at, "paid_at": o.paid_at, "fulfilled_at": o.fulfilled_at,
        "transaction": serialize_txn(txn) if txn else None,
    }


def serialize_txn(t: Transaction) -> dict:
    return {k: getattr(t, k) for k in ("id", "txn_ref", "type", "order_id", "farmer_id", "dealer_id", "amount",
                                       "status", "failure_code", "failure_reason", "balance_after",
                                       "created_at", "completed_at")}


def rejection_error(order: Optional[Order], result: RuleResult, status_code: int = 422) -> AppError:
    return AppError(status_code, result.code, result.message,
                    check=result.failed_check, check_name=result.failed_check_name,
                    order_id=order.id if order else None,
                    order_status=order.status if order else None,
                    checks=result.trace, **result.extra)


def notify_rejection(db: Session, order: Order, result: RuleResult, stage: str) -> None:
    """Farmer always hears about a rejection; dealer gets a restock alert on OUT_OF_STOCK."""
    if result.farmer is not None:
        notify_farmer(db, result.farmer, "REJECTION",
                      f"Smart Krishok: {stage} {order.order_no} rejected. Reason: {result.message}",
                      order_id=order.id)
    if result.code == "OUT_OF_STOCK" and result.dealer is not None:
        lines = "; ".join(f"{s['name']} need {s['requested']} have {s['available']}" for s in result.out_of_stock)
        notify_dealer(db, result.dealer, "RESTOCK",
                      f"Smart Krishok RESTOCK: order {order.order_no} rejected, out of stock: {lines}. "
                      "Please restock and update stock in the dealer app.", order_id=order.id)


def create_order(db: Session, actor: User, body, client_ref: Optional[str]) -> tuple[int, dict]:
    if actor.role == "farmer":
        farmer_id, dealer_id, channel = actor.farmer_id, body.dealer_id, "FARMER_APP"
        if dealer_id is None:
            raise AppError(400, "DEALER_REQUIRED", "dealer_id is required when a farmer places an order")
    elif actor.role == "dealer":
        farmer_id, dealer_id, channel = body.farmer_id, actor.dealer_id, "DEALER_ASSISTED"
        if farmer_id is None:
            raise AppError(400, "FARMER_REQUIRED", "farmer_id is required when a dealer orders on a farmer's behalf")
    else:
        raise AppError(403, "FORBIDDEN", "Only farmers and dealers place orders")

    scoped_ref = f"{actor.id}:{client_ref}" if client_ref else None
    if scoped_ref:
        existing = db.scalar(select(Order).where(Order.client_ref == scoped_ref))
        if existing:  # retried submission from an offline queue: return the original
            return 200, serialize_order(db, existing)

    items = [(i.product_id, i.quantity) for i in body.items]
    result = evaluate(db, farmer_id=farmer_id, dealer_id=dealer_id, items=items)

    order = Order(order_no=new_order_no(),
                  farmer_id=result.farmer.id if result.farmer else None,
                  dealer_id=db.get(Dealer, dealer_id).id if dealer_id and db.get(Dealer, dealer_id) else None,
                  scheme_id=result.card.scheme_id if result.card else None,
                  channel=channel, created_by_user_id=actor.id, client_ref=scoped_ref,
                  status="PENDING_PAYMENT" if result.passed else "REJECTED")
    total = Decimal("0")
    for pid, qty in items:
        product = db.get(Product, pid)
        if product is None:
            continue  # cannot store a line for a product that does not exist; it is in the audit details
        price = Decimal(product.unit_price)
        line = (price * qty).quantize(Decimal("0.01"))
        total += line
        order.items.append(OrderItem(product_id=pid, quantity=qty, unit_price=price, line_total=line))
    order.total_amount = total
    db.add(order)
    db.flush()

    details = {"channel": channel, "requested_items": [{"product_id": p, "quantity": q} for p, q in items],
               "total": str(total), "checks": result.trace}
    if not result.passed:
        order.rejection_code, order.rejection_reason = result.code, result.message[:300]
        audit.record(db, action="ORDER_REJECTED", outcome="REJECTED", actor=actor, entity_type="order",
                     entity_id=order.id, reason_code=result.code, reason=result.message,
                     farmer_id=order.farmer_id, dealer_id=order.dealer_id, details=details)
        notify_rejection(db, order, result, "Order")
        db.commit()
        raise rejection_error(order, result)

    audit.record(db, action="ORDER_PLACED", actor=actor, entity_type="order", entity_id=order.id,
                 farmer_id=order.farmer_id, dealer_id=order.dealer_id, details=details)
    if channel == "FARMER_APP":
        notify_dealer(db, result.dealer, "NEW_ORDER",
                      f"New order {order.order_no} from {result.farmer.name}: BDT {total}. Awaiting farmer OTP.",
                      order_id=order.id, sms=False)
    db.commit()
    return 201, serialize_order(db, order)


def get_order_for_actor(db: Session, actor: User, order_id: int, lock: bool = False) -> Order:
    q = select(Order).where(Order.id == order_id)
    order = db.scalar(q.with_for_update() if lock else q)
    if order is None:
        raise AppError(404, "NOT_FOUND", f"Order {order_id} not found")
    if actor.role == "admin":
        return order
    if actor.role == "farmer" and order.farmer_id == actor.farmer_id:
        return order
    if actor.role == "dealer" and order.dealer_id == actor.dealer_id:
        return order
    raise AppError(403, "FORBIDDEN", "This order does not belong to you")


def cancel_order(db: Session, actor: User, order_id: int) -> dict:
    order = get_order_for_actor(db, actor, order_id, lock=True)
    if order.status != "PENDING_PAYMENT":
        raise AppError(409, "ORDER_NOT_CANCELLABLE", f"Order is {order.status}; only unpaid orders can be cancelled")
    order.status = "CANCELLED"
    audit.record(db, action="ORDER_CANCELLED", actor=actor, entity_type="order", entity_id=order.id,
                 farmer_id=order.farmer_id, dealer_id=order.dealer_id)
    db.commit()
    return serialize_order(db, order)


def fulfil_order(db: Session, actor: User, order_id: int) -> dict:
    order = get_order_for_actor(db, actor, order_id, lock=True)
    if actor.role != "dealer":
        raise AppError(403, "FORBIDDEN", "Only the dealer marks goods as handed over")
    if order.status != "PAID":
        raise AppError(409, "ORDER_NOT_PAID", f"Order is {order.status}; goods are handed over only after payment")
    order.status, order.fulfilled_at = "FULFILLED", utcnow()
    audit.record(db, action="ORDER_FULFILLED", actor=actor, entity_type="order", entity_id=order.id,
                 farmer_id=order.farmer_id, dealer_id=order.dealer_id)
    db.commit()
    return serialize_order(db, order)
