"""What a given farmer may buy from a given dealer: approved + in stock + within limits."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Card, Dealer, Farmer, Order, OrderItem, Product, SchemeProduct, Stock
from .rules import COMMITTED_ORDER_STATES


def used_quantities(db: Session, farmer_id: int, scheme_id: int) -> dict[int, int]:
    rows = db.execute(select(OrderItem.product_id, func.sum(OrderItem.quantity))
                      .join(Order, Order.id == OrderItem.order_id)
                      .where(Order.farmer_id == farmer_id, Order.scheme_id == scheme_id,
                             Order.status.in_(COMMITTED_ORDER_STATES))
                      .group_by(OrderItem.product_id)).all()
    return {pid: int(q) for pid, q in rows}


def catalogue_for(db: Session, dealer: Dealer, farmer: Farmer, include_out_of_stock: bool = True) -> list[dict]:
    card = db.scalar(select(Card).where(Card.farmer_id == farmer.id))
    if card is None:
        return []
    used = used_quantities(db, farmer.id, card.scheme_id)
    stock = {s.product_id: s.quantity for s in db.scalars(select(Stock).where(Stock.dealer_id == dealer.id))}
    out = []
    for sp in db.scalars(select(SchemeProduct).where(SchemeProduct.scheme_id == card.scheme_id)):
        p: Product = sp.product
        if not p.is_active:
            continue
        have = stock.get(p.id, 0)
        if have <= 0 and not include_out_of_stock:
            continue
        u = used.get(p.id, 0)
        out.append({"product_id": p.id, "sku": p.sku, "name": p.name, "name_bn": p.name_bn,
                    "category": p.category, "unit": p.unit, "unit_price": p.unit_price, "in_stock": have,
                    "season_limit": sp.max_qty_per_season, "already_bought": u,
                    "remaining_limit": max(0, sp.max_qty_per_season - u)})
    out.sort(key=lambda x: (x["category"], x["name"]))
    return out
