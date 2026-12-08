"""The rule engine: ONE callable that runs every pre-payment check, in order.

    1 FARMER_ELIGIBLE        farmer exists, active, has an active card in an active scheme
    2 DEALER_AUTHORIZED      dealer exists and is AUTHORIZED
    3 DEALER_IN_FARMER_ZONE  dealer.zone == farmer.zone (no override, ever)
    4 PRODUCTS_APPROVED      every product is approved under the farmer's scheme
    5 WITHIN_SEASON_LIMIT    already-bought + requested <= per-season limit, per product
    6 DEALER_HAS_STOCK       dealer holds enough of every product
    7 BALANCE_SUFFICIENT     card balance minus in-flight holds covers the total
    8 OTP_VALID              farmer's one-time password (only at payment time)

The engine stops at the first failure and returns a trace of every check (passed / failed /
skipped) so the reason can be logged and shown. It never commits; the caller decides.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Card, Dealer, Farmer, Order, OrderItem, Product, Scheme, SchemeProduct, Stock
from . import otp as otp_service

CHECKS = [
    (1, "FARMER_ELIGIBLE"),
    (2, "DEALER_AUTHORIZED"),
    (3, "DEALER_IN_FARMER_ZONE"),
    (4, "PRODUCTS_APPROVED"),
    (5, "WITHIN_SEASON_LIMIT"),
    (6, "DEALER_HAS_STOCK"),
    (7, "BALANCE_SUFFICIENT"),
    (8, "OTP_VALID"),
]

# Orders in these states count towards the season limit (money spent or being spent).
COMMITTED_ORDER_STATES = ("PAYMENT_PROCESSING", "PENDING_RECONCILIATION", "PAID", "FULFILLED")


@dataclass
class PricedItem:
    product: Product
    quantity: int
    unit_price: Decimal

    @property
    def line_total(self) -> Decimal:
        return (self.unit_price * self.quantity).quantize(Decimal("0.01"))


@dataclass
class RuleResult:
    passed: bool = True
    code: Optional[str] = None
    message: Optional[str] = None
    failed_check: Optional[int] = None
    trace: list = field(default_factory=list)
    farmer: Optional[Farmer] = None
    dealer: Optional[Dealer] = None
    card: Optional[Card] = None
    scheme: Optional[Scheme] = None
    items: list = field(default_factory=list)          # PricedItem
    total: Decimal = Decimal("0")
    out_of_stock: list = field(default_factory=list)   # [{product_id, sku, name, requested, available}]
    extra: dict = field(default_factory=dict)

    @property
    def failed_check_name(self) -> Optional[str]:
        return dict(CHECKS).get(self.failed_check) if self.failed_check else None

    def as_dict(self) -> dict:
        return {"passed": self.passed, "code": self.code, "message": self.message,
                "failed_check": self.failed_check, "failed_check_name": self.failed_check_name,
                "checks": self.trace}


class _Stop(Exception):
    pass


def evaluate(db: Session, *, farmer_id: Optional[int], dealer_id: Optional[int],
             items: list[tuple[int, int]], order: Optional[Order] = None,
             otp_code: Optional[str] = None, check_otp: bool = False,
             lock: bool = False) -> RuleResult:
    """Run checks 1..7 (and 8 when ``check_otp``). ``items`` is [(product_id, quantity)].

    When ``order`` is given (payment time) its stored prices and total are used, and the
    order itself is excluded from the season-limit tally. ``lock`` takes row locks on the
    card and stock rows (PostgreSQL) so the checks hold until the caller commits.
    """
    r = RuleResult()
    run = [n for n, _ in CHECKS if n != 8 or check_otp]
    names = dict(CHECKS)
    state = {"i": 0}

    def ok(n: int, detail: str = ""):
        r.trace.append({"check": n, "name": names[n], "result": "PASS", "detail": detail})
        state["i"] += 1

    def fail(n: int, code: str, message: str, **extra):
        r.passed, r.code, r.message, r.failed_check = False, code, message, n
        r.extra.update(extra)
        r.trace.append({"check": n, "name": names[n], "result": "FAIL", "code": code, "detail": message})
        for m in run:
            if m > n:
                r.trace.append({"check": m, "name": names[m], "result": "SKIPPED"})
        raise _Stop()

    # merge duplicate lines
    merged: dict[int, int] = {}
    for pid, qty in items:
        merged[pid] = merged.get(pid, 0) + int(qty)

    try:
        # ---- 1. farmer eligible and active
        farmer = db.get(Farmer, farmer_id) if farmer_id is not None else None
        r.farmer = farmer
        if farmer is None:
            fail(1, "FARMER_NOT_FOUND", "Farmer is not registered")
        if farmer.status != "ACTIVE":
            fail(1, "FARMER_INACTIVE", f"Farmer account is {farmer.status.lower()}")
        card = db.scalar(select(Card).where(Card.farmer_id == farmer.id)
                         .with_for_update() if lock else select(Card).where(Card.farmer_id == farmer.id))
        r.card = card
        if card is None:
            fail(1, "NO_CARD", "Farmer has no subsidy card")
        if card.status != "ACTIVE":
            fail(1, "CARD_BLOCKED", "Farmer's subsidy card is blocked")
        scheme = db.get(Scheme, card.scheme_id)
        r.scheme = scheme
        today = date.today()
        if scheme is None or scheme.status != "ACTIVE" or not (scheme.start_date <= today <= scheme.end_date):
            fail(1, "SCHEME_INACTIVE", "Farmer's subsidy scheme is not active today")
        ok(1, f"{farmer.name} active, card {card.card_number}, scheme {scheme.code}")

        # ---- 2. dealer authorized
        dealer = db.get(Dealer, dealer_id) if dealer_id is not None else None
        r.dealer = dealer
        if dealer is None:
            fail(2, "DEALER_NOT_FOUND", "Dealer is not registered")
        if dealer.authorization_status != "AUTHORIZED":
            fail(2, "DEALER_NOT_AUTHORIZED",
                 f"Dealer {dealer.shop_name} is not authorized (status {dealer.authorization_status})")
        ok(2, f"{dealer.shop_name} authorized")

        # ---- 3. dealer in farmer's zone
        if dealer.zone_id != farmer.zone_id:
            fail(3, "DEALER_OUT_OF_ZONE",
                 f"Dealer is in zone {dealer.zone.name}; farmer is registered in zone {farmer.zone.name}. "
                 "Purchases are allowed only from dealers in the farmer's own zone.")
        ok(3, f"both in zone {farmer.zone.name}")

        # ---- 4. products approved under the scheme
        if not merged:
            fail(4, "EMPTY_ORDER", "Order has no items")
        approved = {sp.product_id: sp for sp in db.scalars(
            select(SchemeProduct).where(SchemeProduct.scheme_id == scheme.id))}
        stored_prices = {}
        if order is not None:
            stored_prices = {it.product_id: Decimal(it.unit_price) for it in order.items}
        for pid, qty in merged.items():
            product = db.get(Product, pid)
            if product is None:
                fail(4, "PRODUCT_NOT_FOUND", f"Product {pid} does not exist", product_id=pid)
            if pid not in approved or not product.is_active:
                fail(4, "PRODUCT_NOT_APPROVED",
                     f"{product.name} is not an approved product under scheme {scheme.code}",
                     product_id=pid)
            r.items.append(PricedItem(product, qty, stored_prices.get(pid, Decimal(product.unit_price))))
        ok(4, f"{len(merged)} product(s) approved")

        # ---- 5. per-season limit
        for it in r.items:
            q = (select(func.coalesce(func.sum(OrderItem.quantity), 0))
                 .join(Order, Order.id == OrderItem.order_id)
                 .where(Order.farmer_id == farmer.id, Order.scheme_id == scheme.id,
                        OrderItem.product_id == it.product.id,
                        Order.status.in_(COMMITTED_ORDER_STATES)))
            if order is not None:
                q = q.where(Order.id != order.id)
            used = int(db.scalar(q) or 0)
            limit = approved[it.product.id].max_qty_per_season
            if used + it.quantity > limit:
                fail(5, "SEASON_LIMIT_EXCEEDED",
                     f"{it.product.name}: season limit {limit} {it.product.unit}, already bought {used}, "
                     f"requested {it.quantity}", product_id=it.product.id, limit=limit, used=used)
        ok(5, "within per-season limits")

        # ---- 6. dealer has stock
        short = []
        for it in r.items:
            sq = select(Stock).where(Stock.dealer_id == dealer.id, Stock.product_id == it.product.id)
            stock = db.scalar(sq.with_for_update() if lock else sq)
            have = stock.quantity if stock else 0
            if have < it.quantity:
                short.append({"product_id": it.product.id, "sku": it.product.sku, "name": it.product.name,
                              "requested": it.quantity, "available": have})
        if short:
            r.out_of_stock = short
            names_ = ", ".join(f"{s['name']} (need {s['requested']}, have {s['available']})" for s in short)
            fail(6, "OUT_OF_STOCK", f"Dealer is out of stock: {names_}", out_of_stock=short)
        ok(6, "dealer has stock")

        # ---- 7. balance sufficient
        r.total = order.total_amount if order is not None else sum((i.line_total for i in r.items), Decimal("0"))
        available = Decimal(card.balance) - Decimal(card.held_amount)
        if r.total > available:
            fail(7, "INSUFFICIENT_BALANCE",
                 f"Order total BDT {r.total} exceeds available card balance BDT {available}",
                 total=str(r.total), available=str(available))
        ok(7, f"total {r.total} <= available {available}")

        # ---- 8. OTP valid (payment time only)
        if check_otp:
            res = otp_service.verify(db, order, otp_code)
            if not res.ok:
                fail(8, res.code, res.message, attempts_remaining=res.attempts_remaining)
            ok(8, "OTP verified and consumed")
    except _Stop:
        pass
    return r
