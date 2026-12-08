"""Admin endpoints: onboarding, catalogue, schemes, disbursement, monitoring and audit.

The Django admin portal calls these — it never writes to the database directly.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import (AuditLog, Card, Dealer, Farmer, Notification, Order, Product, Scheme, SchemeProduct, Stock,
                      Transaction, User, Zone)
from ..schemas import (AuditOut, CardOut, DealerIn, DealerOut, DealerPatch, DisburseIn, FarmerIn, FarmerOut,
                       FarmerPatch, NotificationOut, OrderOut, ProductIn, ProductOut, ProductPatch, SchemeIn,
                       SchemeOut, SchemePatch, SchemeProductIn, StockOut, TransactionOut, ZoneIn, ZoneOut)
from ..security import hash_password, require_admin
from ..services import audit, payments
from ..services.cbs_client import cbs
from ..services.disbursement import disburse
from ..services.orders import serialize_order
from .common import card_out, farmer_out

router = APIRouter(prefix="/admin", tags=["admin"])


def _commit(db: Session, what: str):
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise AppError(409, "DUPLICATE", f"{what} conflicts with an existing record (unique field already used)",
                       detail=str(e.orig)[:200])


# ------------------------------------------------------------------ zones
@router.post("/zones", response_model=ZoneOut, status_code=201)
def create_zone(body: ZoneIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    z = Zone(**body.model_dump())
    db.add(z)
    db.flush()
    audit.record(db, action="ZONE_CREATED", actor=admin, entity_type="zone", entity_id=z.id, details=body.model_dump())
    _commit(db, "Zone")
    return z


# ------------------------------------------------------------------ farmers
def onboard_farmer(db: Session, admin: Optional[User], body: FarmerIn) -> Farmer:
    if db.get(Zone, body.zone_id) is None:
        raise AppError(404, "NOT_FOUND", f"Zone {body.zone_id} not found")
    scheme = db.get(Scheme, body.scheme_id)
    if scheme is None:
        raise AppError(404, "NOT_FOUND", f"Scheme {body.scheme_id} not found")
    data = body.model_dump(exclude={"scheme_id", "password"})
    f = Farmer(**data)
    db.add(f)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "DUPLICATE", "A farmer with this NID or phone already exists")
    card_no = f"8801{f.id:08d}"
    acct = f"FC-{card_no}"
    res = cbs.open_account(acct, f.name, "FARMER_CARD")
    if res.outcome != "SUCCESS":
        db.rollback()
        raise AppError(503, "CBS_UNAVAILABLE", f"Could not open card account at the bank: {res.reason}")
    db.add(Card(card_number=card_no, farmer_id=f.id, scheme_id=scheme.id, cbs_account_no=acct))
    db.add(User(username=f.phone, password_hash=hash_password(body.password or "farmer123"), role="farmer",
                full_name=f.name, farmer_id=f.id))
    audit.record(db, action="FARMER_ONBOARDED", actor=admin, actor_role=None if admin else "system",
                 entity_type="farmer", entity_id=f.id, farmer_id=f.id,
                 details={**data, "card_number": card_no, "scheme_id": scheme.id})
    _commit(db, "Farmer")
    db.refresh(f)
    return f


@router.post("/farmers", response_model=FarmerOut, status_code=201)
def create_farmer(body: FarmerIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Onboard a farmer: creates the farmer, opens a card account at the bank, issues a
    scheme-only card, and creates an app login (username = phone)."""
    return farmer_out(onboard_farmer(db, admin, body))


@router.get("/farmers", response_model=list[FarmerOut])
def list_farmers(zone_id: Optional[int] = None, q: Optional[str] = None, status: Optional[str] = None,
                 limit: int = Query(100, le=500), offset: int = 0,
                 admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(Farmer)
    if zone_id:
        stmt = stmt.where(Farmer.zone_id == zone_id)
    if status:
        stmt = stmt.where(Farmer.status == status.upper())
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Farmer.name.ilike(like), Farmer.phone.like(like), Farmer.nid.like(like)))
    return [farmer_out(f) for f in db.scalars(stmt.order_by(Farmer.id).limit(limit).offset(offset))]


@router.get("/farmers/{farmer_id}", response_model=FarmerOut)
def get_farmer(farmer_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    f = db.get(Farmer, farmer_id)
    if f is None:
        raise AppError(404, "NOT_FOUND", "Farmer not found")
    return farmer_out(f)


@router.patch("/farmers/{farmer_id}", response_model=FarmerOut)
def update_farmer(farmer_id: int, body: FarmerPatch, admin: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    """Suspend/reactivate a farmer or update land/crops. Zone changes are not allowed here."""
    f = db.get(Farmer, farmer_id)
    if f is None:
        raise AppError(404, "NOT_FOUND", "Farmer not found")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(f, k, v)
    audit.record(db, action="FARMER_UPDATED", actor=admin, entity_type="farmer", entity_id=f.id, farmer_id=f.id,
                 details=changes)
    _commit(db, "Farmer")
    return farmer_out(f)


@router.patch("/cards/{card_id}", response_model=CardOut)
def set_card_status(card_id: int, status: str = Query(pattern="^(ACTIVE|BLOCKED)$"),
                    admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    c = db.get(Card, card_id)
    if c is None:
        raise AppError(404, "NOT_FOUND", "Card not found")
    c.status = status
    audit.record(db, action="CARD_STATUS", actor=admin, entity_type="card", entity_id=c.id, farmer_id=c.farmer_id,
                 details={"status": status})
    db.commit()
    return card_out(c)


# ------------------------------------------------------------------ dealers
def onboard_dealer(db: Session, admin: Optional[User], body: DealerIn) -> Dealer:
    if db.get(Zone, body.zone_id) is None:
        raise AppError(404, "NOT_FOUND", f"Zone {body.zone_id} not found")
    data = body.model_dump(exclude={"password"})
    d = Dealer(**data, cbs_account_no="pending")
    db.add(d)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "DUPLICATE", "A dealer with this phone or licence already exists")
    d.cbs_account_no = f"DL-{d.id:06d}"
    res = cbs.open_account(d.cbs_account_no, d.shop_name, "DEALER")
    if res.outcome != "SUCCESS":
        db.rollback()
        raise AppError(503, "CBS_UNAVAILABLE", f"Could not open dealer account at the bank: {res.reason}")
    db.add(User(username=d.phone, password_hash=hash_password(body.password or "dealer123"), role="dealer",
                full_name=d.name, dealer_id=d.id))
    audit.record(db, action="DEALER_ONBOARDED", actor=admin, actor_role=None if admin else "system",
                 entity_type="dealer", entity_id=d.id, dealer_id=d.id, details=data)
    _commit(db, "Dealer")
    db.refresh(d)
    return d


@router.post("/dealers", response_model=DealerOut, status_code=201)
def create_dealer(body: DealerIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Onboard a dealer in a zone, open its settlement account, create an app login (username = phone)."""
    return onboard_dealer(db, admin, body)


@router.get("/dealers", response_model=list[DealerOut])
def list_dealers(zone_id: Optional[int] = None, authorization_status: Optional[str] = None,
                 admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(Dealer)
    if zone_id:
        stmt = stmt.where(Dealer.zone_id == zone_id)
    if authorization_status:
        stmt = stmt.where(Dealer.authorization_status == authorization_status.upper())
    return db.scalars(stmt.order_by(Dealer.id)).all()


@router.patch("/dealers/{dealer_id}", response_model=DealerOut)
def update_dealer(dealer_id: int, body: DealerPatch, admin: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    """Authorize, suspend or revoke a dealer. Zone is fixed at onboarding."""
    d = db.get(Dealer, dealer_id)
    if d is None:
        raise AppError(404, "NOT_FOUND", "Dealer not found")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(d, k, v)
    audit.record(db, action="DEALER_UPDATED", actor=admin, entity_type="dealer", entity_id=d.id, dealer_id=d.id,
                 details=changes)
    db.commit()
    return d


@router.get("/dealers/{dealer_id}/stock", response_model=list[StockOut])
def dealer_stock(dealer_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(Stock).where(Stock.dealer_id == dealer_id)).all()
    return [{"product_id": s.product.id, "sku": s.product.sku, "name": s.product.name,
             "category": s.product.category, "unit": s.product.unit, "unit_price": s.product.unit_price,
             "quantity": s.quantity, "updated_at": s.updated_at} for s in rows]


# ------------------------------------------------------------------ products
@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(body: ProductIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    p = Product(**body.model_dump())
    db.add(p)
    _commit(db, "Product")
    audit.record(db, action="PRODUCT_CREATED", actor=admin, entity_type="product", entity_id=p.id,
                 details=body.model_dump())
    db.commit()
    return p


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(product_id: int, body: ProductPatch, admin: User = Depends(require_admin),
                   db: Session = Depends(get_db)):
    p = db.get(Product, product_id)
    if p is None:
        raise AppError(404, "NOT_FOUND", "Product not found")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(p, k, v)
    audit.record(db, action="PRODUCT_UPDATED", actor=admin, entity_type="product", entity_id=p.id, details=changes)
    db.commit()
    return p


# ------------------------------------------------------------------ schemes
@router.post("/schemes", response_model=SchemeOut, status_code=201)
def create_scheme(body: SchemeIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.end_date < body.start_date:
        raise AppError(422, "BAD_DATES", "end_date is before start_date")
    s = Scheme(**body.model_dump(exclude={"products"}))
    for sp in body.products:
        if db.get(Product, sp.product_id) is None:
            raise AppError(404, "NOT_FOUND", f"Product {sp.product_id} not found")
        s.products.append(SchemeProduct(product_id=sp.product_id, max_qty_per_season=sp.max_qty_per_season))
    db.add(s)
    _commit(db, "Scheme")
    audit.record(db, action="SCHEME_CREATED", actor=admin, entity_type="scheme", entity_id=s.id,
                 details=body.model_dump())
    db.commit()
    return s


@router.patch("/schemes/{scheme_id}", response_model=SchemeOut)
def update_scheme(scheme_id: int, body: SchemePatch, admin: User = Depends(require_admin),
                  db: Session = Depends(get_db)):
    """Name, end date and status only. The subsidy amount is fixed once created."""
    s = db.get(Scheme, scheme_id)
    if s is None:
        raise AppError(404, "NOT_FOUND", "Scheme not found")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(s, k, v)
    audit.record(db, action="SCHEME_UPDATED", actor=admin, entity_type="scheme", entity_id=s.id, details=changes)
    db.commit()
    return s


@router.put("/schemes/{scheme_id}/products", response_model=SchemeOut)
def set_scheme_products(scheme_id: int, body: list[SchemeProductIn], admin: User = Depends(require_admin),
                        db: Session = Depends(get_db)):
    """Replace the scheme's approved product list and per-season limits."""
    s = db.get(Scheme, scheme_id)
    if s is None:
        raise AppError(404, "NOT_FOUND", "Scheme not found")
    for sp in body:
        if db.get(Product, sp.product_id) is None:
            raise AppError(404, "NOT_FOUND", f"Product {sp.product_id} not found")
    s.products.clear()
    db.flush()
    for sp in body:
        s.products.append(SchemeProduct(product_id=sp.product_id, max_qty_per_season=sp.max_qty_per_season))
    audit.record(db, action="SCHEME_PRODUCTS_SET", actor=admin, entity_type="scheme", entity_id=s.id,
                 details={"products": [sp.model_dump() for sp in body]})
    db.commit()
    db.refresh(s)
    return s


@router.post("/schemes/{scheme_id}/disburse")
def disburse_subsidy(scheme_id: int, body: Optional[DisburseIn] = None, admin: User = Depends(require_admin),
                     db: Session = Depends(get_db)):
    """Credit the scheme's FIXED subsidy amount to every eligible farmer's card (or the listed
    farmers). Safe to run twice: a farmer already paid under this scheme is skipped."""
    return disburse(db, admin, scheme_id, body.farmer_ids if body else None)


# ------------------------------------------------------------------ monitoring
@router.get("/orders", response_model=list[OrderOut])
def list_orders(status: Optional[str] = None, farmer_id: Optional[int] = None, dealer_id: Optional[int] = None,
                limit: int = Query(100, le=500), offset: int = 0,
                admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(Order)
    if status:
        q = q.where(Order.status == status.upper())
    if farmer_id:
        q = q.where(Order.farmer_id == farmer_id)
    if dealer_id:
        q = q.where(Order.dealer_id == dealer_id)
    return [serialize_order(db, o) for o in db.scalars(q.order_by(Order.id.desc()).limit(limit).offset(offset))]


@router.get("/transactions", response_model=list[TransactionOut])
def list_transactions(type: Optional[str] = None, status: Optional[str] = None, farmer_id: Optional[int] = None,
                      dealer_id: Optional[int] = None, limit: int = Query(100, le=500), offset: int = 0,
                      admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(Transaction)
    if type:
        q = q.where(Transaction.type == type.upper())
    if status:
        q = q.where(Transaction.status == status.upper())
    if farmer_id:
        q = q.where(Transaction.farmer_id == farmer_id)
    if dealer_id:
        q = q.where(Transaction.dealer_id == dealer_id)
    return db.scalars(q.order_by(Transaction.id.desc()).limit(limit).offset(offset)).all()


@router.get("/audit", response_model=list[AuditOut])
def audit_log(action: Optional[str] = None, outcome: Optional[str] = None, reason_code: Optional[str] = None,
              farmer_id: Optional[int] = None, dealer_id: Optional[int] = None,
              limit: int = Query(100, le=1000), offset: int = 0,
              admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action == action.upper())
    if outcome:
        q = q.where(AuditLog.outcome == outcome.upper())
    if reason_code:
        q = q.where(AuditLog.reason_code == reason_code.upper())
    if farmer_id:
        q = q.where(AuditLog.farmer_id == farmer_id)
    if dealer_id:
        q = q.where(AuditLog.dealer_id == dealer_id)
    return db.scalars(q.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).all()


@router.get("/audit/verify")
def audit_verify(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Walk the hash chain and confirm no audit entry was altered or removed."""
    return audit.verify_chain(db)


@router.get("/rejections", response_model=list[AuditOut])
def rejections(limit: int = Query(100, le=1000), admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Every rejected order/payment with its reason code."""
    return db.scalars(select(AuditLog).where(AuditLog.outcome == "REJECTED")
                      .order_by(AuditLog.id.desc()).limit(limit)).all()


@router.get("/notifications", response_model=list[NotificationOut])
def notifications(kind: Optional[str] = None, phone: Optional[str] = None, limit: int = Query(100, le=1000),
                  admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(Notification)
    if kind:
        q = q.where(Notification.kind == kind.upper())
    if phone:
        q = q.where(Notification.phone == phone)
    return db.scalars(q.order_by(Notification.id.desc()).limit(limit)).all()


@router.post("/reconcile")
def reconcile_now(min_age_seconds: int = 60, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Resolve payments whose bank result was unknown (also runs automatically in the background)."""
    return payments.reconcile(db, min_age_seconds=min_age_seconds)


@router.get("/stats")
def stats(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Dashboard numbers."""
    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    def total(model_col, *where):
        return str(db.scalar(select(func.coalesce(func.sum(model_col), 0)).where(*where)) or 0)

    by_reason = db.execute(select(AuditLog.reason_code, func.count()).where(AuditLog.outcome == "REJECTED")
                           .group_by(AuditLog.reason_code)).all()
    return {
        "farmers": count(Farmer), "farmers_smartphone": count(Farmer, Farmer.has_smartphone.is_(True)),
        "dealers": count(Dealer), "dealers_authorized": count(Dealer, Dealer.authorization_status == "AUTHORIZED"),
        "zones": count(Zone), "products": count(Product),
        "active_schemes": count(Scheme, Scheme.status == "ACTIVE"),
        "orders": count(Order), "orders_paid": count(Order, Order.status.in_(("PAID", "FULFILLED"))),
        "orders_rejected": count(Order, Order.status == "REJECTED"),
        "payments_pending_reconciliation": count(Transaction, Transaction.status == "PENDING_RECONCILIATION"),
        "total_disbursed": total(Transaction.amount, Transaction.type == "DISBURSEMENT",
                                 Transaction.status == "COMPLETED"),
        "total_spent": total(Transaction.amount, Transaction.type == "PURCHASE",
                             Transaction.status.in_(("COMPLETED", "DEBITED"))),
        "total_card_balance": total(Card.balance),
        "rejections_by_reason": {r or "UNKNOWN": c for r, c in by_reason},
    }
