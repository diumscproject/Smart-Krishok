"""Seed the demo dataset through the real service layer (so the CBS and backend agree).

    python -m app.seed            # seed if the database is empty, otherwise do nothing
    python -m app.seed --reset    # wipe backend DB + mock CBS, then seed

Past purchases go through the real order → OTP → pay path, so history, balances, stock,
SMS outbox and audit chain are all consistent.
"""
from __future__ import annotations

import argparse
import logging
import secrets
import sys
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import seed_data as D
from .db import Base, SessionLocal, engine
from .errors import AppError
from .models import (Dealer, DiseaseRemedy, Farmer, Notification, Product, Scheme, SchemeProduct, Stock, User,
                     Zone)
from .routers.admin import onboard_dealer, onboard_farmer
from .schemas import DealerIn, FarmerIn, OrderCreate, OrderItemIn
from .security import hash_password
from .services import audit, otp as otp_service
from .services.cbs_client import TREASURY_ACCOUNT, cbs
from .services.disbursement import disburse
from .services.orders import create_order
from .services.payments import pay

log = logging.getLogger("smartkrishok.seed")


def reset_all() -> None:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    resp = cbs.http.post("/admin/reset")
    resp.raise_for_status()


def _latest_otp(db: Session, phone: str) -> str:
    n = db.scalar(select(Notification).where(Notification.phone == phone, Notification.kind == "OTP")
                  .order_by(Notification.id.desc()).limit(1))
    return n.message.split("OTP ", 1)[1].split(".", 1)[0].strip()


def run_purchase(db: Session, farmer_phone: str, actor_kind: str, dealer_phone: str, items) -> dict:
    """Place + pay an order via the same functions the API uses. Returns the order dict
    (raises AppError on rejection)."""
    farmer = db.scalar(select(Farmer).where(Farmer.phone == farmer_phone))
    dealer = db.scalar(select(Dealer).where(Dealer.phone == dealer_phone))
    actor = db.scalar(select(User).where(User.username == (farmer_phone if actor_kind == "farmer" else dealer_phone)))
    skus = {p.sku: p.id for p in db.scalars(select(Product))}
    body = OrderCreate(farmer_id=farmer.id if actor_kind == "dealer" else None,
                       dealer_id=dealer.id if actor_kind == "farmer" else None,
                       items=[OrderItemIn(product_id=skus[s], quantity=q) for s, q in items])
    _, order = create_order(db, actor, body, None)
    from .models import Order
    o = db.get(Order, order["id"])
    otp_service.issue(db, o)
    db.commit()
    code = _latest_otp(db, farmer_phone)
    status, res = pay(db, actor, o.id, code, f"seed-{secrets.token_hex(8)}")
    return res


def seed(db: Session) -> dict:
    if db.scalar(select(User).where(User.role == "admin")):
        return {"seeded": False, "reason": "database already has an admin; use --reset to reseed"}

    cbs.open_account(TREASURY_ACCOUNT, "Government Subsidy Treasury", "TREASURY", Decimal("100000000"))
    admin = User(username=D.ADMIN["username"], password_hash=hash_password(D.ADMIN["password"]), role="admin",
                 full_name=D.ADMIN["full_name"])
    db.add(admin)
    db.flush()
    audit.record(db, action="SYSTEM_SEEDED", actor_role="system", details={"note": "demo dataset"})

    zones = {}
    for code, name, district, division, lat, lon in D.ZONES:
        z = Zone(code=code, name=name, district=district, division=division, latitude=lat, longitude=lon)
        db.add(z)
        zones[code] = z
    products = {}
    for sku, name, name_bn, cat, unit, price, desc in D.PRODUCTS:
        p = Product(sku=sku, name=name, name_bn=name_bn, category=cat, unit=unit, unit_price=Decimal(price),
                    description=desc)
        db.add(p)
        products[sku] = p
    db.flush()
    scheme = Scheme(**{**D.SCHEME, "subsidy_amount": Decimal(D.SCHEME["subsidy_amount"])}, status="ACTIVE")
    for sku, lim in D.SCHEME_LIMITS.items():
        scheme.products.append(SchemeProduct(product_id=products[sku].id, max_qty_per_season=lim))
    db.add(scheme)
    for code, crop, name, remedy, skus in D.DISEASES:
        db.add(DiseaseRemedy(disease_code=code.replace(" ", "_"), crop=crop, display_name=name,
                             is_healthy=code.endswith("healthy"), remedy=remedy, product_skus=skus))
    db.commit()

    for name, shop, phone, lic, zcode, status in D.DEALERS:
        d = onboard_dealer(db, admin, DealerIn(name=name, shop_name=shop, phone=phone, license_no=lic,
                                               zone_id=zones[zcode].id, authorization_status=status,
                                               address=f"{zones[zcode].name} Bazar, {zones[zcode].district}"))
        for i, (sku, p) in enumerate(products.items()):
            qty = D.STOCK_OVERRIDES.get((phone, sku), 20 + (i * 7) % 60)
            db.add(Stock(dealer_id=d.id, product_id=p.id, quantity=qty))
        db.commit()

    for i, (name, name_bn, phone, smart, zcode, village, acres, crops) in enumerate(D.FARMERS, start=1):
        onboard_farmer(db, admin, FarmerIn(nid=f"19{8800000000 + i:011d}", name=name, name_bn=name_bn, phone=phone,
                                           has_smartphone=smart, zone_id=zones[zcode].id, village=village,
                                           land_acres=Decimal(acres), crops=crops, scheme_id=scheme.id))

    disb = disburse(db, admin, scheme.id)

    # suspend after disbursement so the FARMER_INACTIVE case has a funded card
    for f in db.scalars(select(Farmer).where(Farmer.phone.in_(D.SUSPENDED_FARMER_PHONES))):
        f.status = "SUSPENDED"
        audit.record(db, action="FARMER_UPDATED", actor=admin, entity_type="farmer", entity_id=f.id,
                     farmer_id=f.id, details={"status": "SUSPENDED"})
    db.commit()

    paid, rejected = 0, 0
    for args in D.PAST_PURCHASES:
        run_purchase(db, *args)
        paid += 1
    for args in D.PAST_REJECTIONS:
        try:
            run_purchase(db, *args)
        except AppError as e:
            db.rollback()
            rejected += 1
            log.info("seeded rejection: %s", e.code)
    return {"seeded": True, "zones": len(zones), "products": len(products), "dealers": len(D.DEALERS),
            "farmers": len(D.FARMERS), "disbursed": len(disb["disbursed"]), "past_purchases": paid,
            "past_rejections": rejected}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Seed Smart Krishok demo data")
    ap.add_argument("--reset", action="store_true", help="wipe backend DB and mock CBS first")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if args.reset:
        reset_all()
    else:
        Base.metadata.create_all(engine)
    with SessionLocal() as db:
        out = seed(db)
    print(out)
    if out.get("seeded"):
        print("\nDemo logins (password):\n  admin / admin123\n  dealer 01711000001 / dealer123 (Karim Krishi Bitan, Savar)"
              "\n  farmer 01811000001 / farmer123 (Rafiqul Islam, Savar, smartphone)"
              "\n  feature-phone farmer 01911000002 (Morium Akter, Savar) — served by the dealer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
