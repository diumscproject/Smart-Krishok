from decimal import Decimal

from sqlalchemy.orm import Session

from ..models import Card, Farmer
from ..services.cbs_client import cbs


def farmer_out(f: Farmer) -> dict:
    d = {c: getattr(f, c) for c in ("id", "nid", "name", "name_bn", "phone", "has_smartphone", "zone_id",
                                     "village", "land_acres", "crops", "status")}
    d["zone"] = f.zone
    d["card"] = card_out(f.card) if f.card else None
    return d


def card_out(c: Card) -> dict:
    return {"id": c.id, "card_number": c.card_number, "scheme_id": c.scheme_id, "status": c.status,
            "balance": c.balance, "held_amount": c.held_amount,
            "available_balance": Decimal(c.balance) - Decimal(c.held_amount)}


def refresh_card_balance(db: Session, card: Card) -> bool:
    """Pull the authoritative balance from the CBS. Returns False if the CBS is unreachable
    (the last known balance is then shown)."""
    res = cbs.balance(card.cbs_account_no)
    if res.outcome == "SUCCESS":
        card.balance = Decimal(res.data["balance"])
        db.commit()
        return True
    return False
