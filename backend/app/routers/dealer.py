"""Dealer app (Flow B + stock + incoming orders). Everything is scoped to the logged-in dealer."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import Card, Dealer, Farmer, Notification, Order, Product, Stock, Transaction, User
from ..schemas import (CatalogueItem, DealerOut, NotificationOut, OrderOut, StockAdjust, StockOut, StockSet,
                       TransactionOut)
from ..security import require_dealer
from ..services import audit
from ..services.catalogue import catalogue_for
from ..services.orders import serialize_order
from ..services.otp import mask_phone

router = APIRouter(prefix="/dealer", tags=["dealer app"])


def _me(db: Session, user: User) -> Dealer:
    return db.get(Dealer, user.dealer_id)


def _stock_out(s: Stock) -> dict:
    p = s.product
    return {"product_id": p.id, "sku": p.sku, "name": p.name, "category": p.category, "unit": p.unit,
            "unit_price": p.unit_price, "quantity": s.quantity, "updated_at": s.updated_at}


@router.get("/me", response_model=DealerOut)
def me(user: User = Depends(require_dealer), db: Session = Depends(get_db)):
    return _me(db, user)


@router.get("/farmers/lookup", summary="Find a farmer at the counter by phone, NID or card number")
def lookup_farmer(q: str = Query(min_length=4), user: User = Depends(require_dealer), db: Session = Depends(get_db)):
    """Returns minimal identity info plus whether the farmer is in this dealer's zone. The
    dealer may still try to order for an out-of-zone farmer — the rule engine will reject it."""
    d = _me(db, user)
    q = q.strip()
    rows = db.scalars(select(Farmer).outerjoin(Card, Card.farmer_id == Farmer.id)
                      .where(or_(Farmer.phone == q, Farmer.nid == q, Card.card_number == q)).limit(5)).all()
    return [{"farmer_id": f.id, "name": f.name, "name_bn": f.name_bn, "phone_masked": mask_phone(f.phone),
             "has_smartphone": f.has_smartphone, "zone_id": f.zone_id, "zone_name": f.zone.name,
             "in_my_zone": f.zone_id == d.zone_id, "status": f.status,
             "card_number": f.card.card_number if f.card else None} for f in rows]


@router.get("/farmers/{farmer_id}/catalogue", response_model=list[CatalogueItem])
def farmer_catalogue(farmer_id: int, user: User = Depends(require_dealer), db: Session = Depends(get_db)):
    """What this farmer may buy from me: approved under his scheme, my stock, his remaining limits."""
    d, f = _me(db, user), db.get(Farmer, farmer_id)
    if f is None:
        raise AppError(404, "NOT_FOUND", "Farmer not found")
    if f.zone_id != d.zone_id:
        raise AppError(403, "DEALER_OUT_OF_ZONE", "This farmer is registered in another zone")
    return catalogue_for(db, d, f)


@router.get("/stock", response_model=list[StockOut])
def my_stock(user: User = Depends(require_dealer), db: Session = Depends(get_db)):
    rows = db.scalars(select(Stock).where(Stock.dealer_id == user.dealer_id)).all()
    return sorted((_stock_out(s) for s in rows), key=lambda x: (x["category"], x["name"]))


def _get_or_create_stock(db: Session, dealer_id: int, product_id: int) -> Stock:
    if db.get(Product, product_id) is None:
        raise AppError(404, "NOT_FOUND", f"Product {product_id} not found")
    s = db.scalar(select(Stock).where(Stock.dealer_id == dealer_id, Stock.product_id == product_id)
                  .with_for_update())
    if s is None:
        s = Stock(dealer_id=dealer_id, product_id=product_id, quantity=0)
        db.add(s)
        db.flush()
    return s


@router.put("/stock/{product_id}", response_model=StockOut)
def set_stock(product_id: int, body: StockSet, user: User = Depends(require_dealer), db: Session = Depends(get_db)):
    """Set the absolute quantity on hand (e.g. after a stock count or restock)."""
    s = _get_or_create_stock(db, user.dealer_id, product_id)
    before = s.quantity
    s.quantity = body.quantity
    audit.record(db, action="STOCK_SET", actor=user, entity_type="stock", entity_id=s.id, dealer_id=user.dealer_id,
                 details={"product_id": product_id, "before": before, "after": body.quantity})
    db.commit()
    db.refresh(s)
    return _stock_out(s)


@router.post("/stock/{product_id}/adjust", response_model=StockOut)
def adjust_stock(product_id: int, body: StockAdjust, user: User = Depends(require_dealer),
                 db: Session = Depends(get_db)):
    """Add received stock (positive delta) or write off (negative). Never goes below zero."""
    s = _get_or_create_stock(db, user.dealer_id, product_id)
    before = s.quantity
    if before + body.delta < 0:
        raise AppError(422, "STOCK_NEGATIVE", f"Only {before} on hand")
    s.quantity = before + body.delta
    audit.record(db, action="STOCK_ADJUSTED", actor=user, entity_type="stock", entity_id=s.id,
                 dealer_id=user.dealer_id, details={"product_id": product_id, "before": before, "after": s.quantity})
    db.commit()
    db.refresh(s)
    return _stock_out(s)


@router.get("/orders", response_model=list[OrderOut])
def my_orders(status: Optional[str] = None, user: User = Depends(require_dealer), db: Session = Depends(get_db),
              limit: int = Query(50, le=200), offset: int = 0):
    """Incoming and assisted orders. Filter e.g. status=PENDING_PAYMENT or status=PAID."""
    q = select(Order).where(Order.dealer_id == user.dealer_id)
    if status:
        q = q.where(Order.status == status.upper())
    rows = db.scalars(q.order_by(Order.id.desc()).limit(limit).offset(offset)).all()
    return [serialize_order(db, o) for o in rows]


@router.get("/transactions", response_model=list[TransactionOut])
def my_transactions(user: User = Depends(require_dealer), db: Session = Depends(get_db),
                    limit: int = Query(50, le=200), offset: int = 0):
    return db.scalars(select(Transaction).where(Transaction.dealer_id == user.dealer_id)
                      .order_by(Transaction.id.desc()).limit(limit).offset(offset)).all()


@router.get("/notifications", response_model=list[NotificationOut])
def my_notifications(kind: Optional[str] = None, user: User = Depends(require_dealer), db: Session = Depends(get_db),
                     limit: int = Query(50, le=200)):
    q = select(Notification).where(Notification.recipient_type == "DEALER",
                                   Notification.recipient_id == user.dealer_id)
    if kind:
        q = q.where(Notification.kind == kind.upper())
    return db.scalars(q.order_by(Notification.id.desc()).limit(limit)).all()


@router.get("/restock-alerts", response_model=list[NotificationOut])
def restock_alerts(user: User = Depends(require_dealer), db: Session = Depends(get_db)):
    """Orders rejected for lack of stock — the dealer's restock to-do list."""
    return db.scalars(select(Notification).where(Notification.recipient_type == "DEALER",
                                                 Notification.recipient_id == user.dealer_id,
                                                 Notification.kind == "RESTOCK")
                      .order_by(Notification.id.desc()).limit(100)).all()


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: int, user: User = Depends(require_dealer), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if n is None or n.recipient_type != "DEALER" or n.recipient_id != user.dealer_id:
        raise AppError(404, "NOT_FOUND", "Notification not found")
    n.is_read = True
    db.commit()
    return n
