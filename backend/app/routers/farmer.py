"""Farmer app (Flow A). Everything is scoped to the logged-in farmer."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import Dealer, Farmer, Notification, Order, Transaction, User
from ..schemas import CardOut, CatalogueItem, DealerOut, FarmerOut, NotificationOut, OrderOut, TransactionOut
from ..security import require_farmer
from ..services.catalogue import catalogue_for
from ..services.orders import serialize_order
from .common import card_out, farmer_out, refresh_card_balance

router = APIRouter(prefix="/farmer", tags=["farmer app"])


def _me(db: Session, user: User) -> Farmer:
    return db.get(Farmer, user.farmer_id)


@router.get("/me", response_model=FarmerOut)
def me(user: User = Depends(require_farmer), db: Session = Depends(get_db)):
    return farmer_out(_me(db, user))


@router.get("/card", response_model=CardOut)
def card(user: User = Depends(require_farmer), db: Session = Depends(get_db)):
    """Card balance, refreshed from the bank when reachable."""
    f = _me(db, user)
    if f.card is None:
        raise AppError(404, "NO_CARD", "No card issued")
    refresh_card_balance(db, f.card)
    return card_out(f.card)


@router.get("/dealers", response_model=list[DealerOut])
def my_dealers(user: User = Depends(require_farmer), db: Session = Depends(get_db)):
    """Only AUTHORIZED dealers in the farmer's own zone are ever listed."""
    f = _me(db, user)
    return db.scalars(select(Dealer).where(Dealer.zone_id == f.zone_id, Dealer.authorization_status == "AUTHORIZED")
                      .order_by(Dealer.shop_name)).all()


@router.get("/dealers/{dealer_id}/catalogue", response_model=list[CatalogueItem])
def dealer_catalogue(dealer_id: int, in_stock_only: bool = False, user: User = Depends(require_farmer),
                     db: Session = Depends(get_db)):
    """Approved products under my scheme that this dealer carries, with my remaining season limit."""
    f = _me(db, user)
    d = db.get(Dealer, dealer_id)
    if d is None or d.authorization_status != "AUTHORIZED":
        raise AppError(404, "DEALER_NOT_AVAILABLE", "Dealer not found or not authorized")
    if d.zone_id != f.zone_id:
        raise AppError(403, "DEALER_OUT_OF_ZONE", "You can only buy from dealers in your own zone")
    return catalogue_for(db, d, f, include_out_of_stock=not in_stock_only)


@router.get("/orders", response_model=list[OrderOut])
def my_orders(user: User = Depends(require_farmer), db: Session = Depends(get_db),
              limit: int = Query(50, le=200), offset: int = 0):
    rows = db.scalars(select(Order).where(Order.farmer_id == user.farmer_id).order_by(Order.id.desc())
                      .limit(limit).offset(offset)).all()
    return [serialize_order(db, o) for o in rows]


@router.get("/transactions", response_model=list[TransactionOut])
def my_transactions(user: User = Depends(require_farmer), db: Session = Depends(get_db),
                    limit: int = Query(50, le=200), offset: int = 0):
    return db.scalars(select(Transaction).where(Transaction.farmer_id == user.farmer_id)
                      .order_by(Transaction.id.desc()).limit(limit).offset(offset)).all()


@router.get("/notifications", response_model=list[NotificationOut])
def my_notifications(user: User = Depends(require_farmer), db: Session = Depends(get_db),
                     limit: int = Query(50, le=200), include_otp: bool = False):
    """SMS + in-app messages for this farmer. OTP messages are hidden unless include_otp=true."""
    q = select(Notification).where(Notification.recipient_type == "FARMER",
                                   Notification.recipient_id == user.farmer_id)
    if not include_otp:
        q = q.where(Notification.kind != "OTP")
    return db.scalars(q.order_by(Notification.id.desc()).limit(limit)).all()


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: int, user: User = Depends(require_farmer), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if n is None or n.recipient_type != "FARMER" or n.recipient_id != user.farmer_id:
        raise AppError(404, "NOT_FOUND", "Notification not found")
    n.is_read = True
    db.commit()
    return n
