"""AI service hook.

The AI service (or the farmer app) posts a disease diagnosis; the backend answers with the
remedy and the APPROVED products under the farmer's scheme that treat it, each with the
AUTHORIZED dealers in the farmer's own zone that have it in stock. This is what ties the AI
to the transaction: the farmer can go straight from "late blight" to an order.

Auth: either a farmer JWT (diagnosis is for that farmer) or the AI service's X-Service-Key
header (then farmer_id is required).
"""
from typing import Optional

from fastapi import APIRouter, Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..errors import AppError
from ..models import Card, Dealer, DiseaseRemedy, Diagnosis, Farmer, Product, SchemeProduct, Stock, User, Zone
from ..schemas import BroadcastIn, DiagnosisIn, DiagnosisOut, ZoneOut
from ..security import get_current_user, require_service_key
from ..services import audit
from ..services.catalogue import used_quantities
from ..services.sms import notify_farmer

router = APIRouter(prefix="/ai", tags=["AI service hook"])
_bearer = HTTPBearer(auto_error=False)


def _caller(creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
            x_service_key: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    if x_service_key:
        require_service_key(x_service_key)
        return None  # service caller
    if creds is None:
        raise AppError(401, "UNAUTHENTICATED", "Send a farmer/admin bearer token or X-Service-Key")
    return get_current_user(creds.credentials, db)


def normalise(code: str) -> str:
    return code.strip().replace(" ", "_").lower()


def find_remedy(db: Session, code: str) -> Optional[DiseaseRemedy]:
    return db.scalar(select(DiseaseRemedy).where(func.lower(DiseaseRemedy.disease_code) == normalise(code)))


def remedy_products(db: Session, remedy: DiseaseRemedy, farmer: Optional[Farmer]) -> list[dict]:
    if farmer is None or remedy.is_healthy or not remedy.product_skus:
        return []
    card = db.scalar(select(Card).where(Card.farmer_id == farmer.id))
    if card is None:
        return []
    used = used_quantities(db, farmer.id, card.scheme_id)
    out = []
    for sku in remedy.product_skus:
        p = db.scalar(select(Product).where(Product.sku == sku, Product.is_active.is_(True)))
        if p is None:
            continue
        sp = db.scalar(select(SchemeProduct).where(SchemeProduct.scheme_id == card.scheme_id,
                                                   SchemeProduct.product_id == p.id))
        if sp is None:
            continue  # not approved under this farmer's scheme -> never recommended
        dealers = db.execute(select(Dealer, Stock.quantity).join(Stock, Stock.dealer_id == Dealer.id)
                             .where(Dealer.zone_id == farmer.zone_id, Dealer.authorization_status == "AUTHORIZED",
                                    Stock.product_id == p.id, Stock.quantity > 0)).all()
        out.append({"product_id": p.id, "sku": p.sku, "name": p.name, "name_bn": p.name_bn, "unit": p.unit,
                    "unit_price": p.unit_price,
                    "remaining_limit": max(0, sp.max_qty_per_season - used.get(p.id, 0)),
                    "dealers": [{"dealer_id": d.id, "shop_name": d.shop_name, "phone": d.phone, "in_stock": q}
                                for d, q in dealers]})
    return out


def _resolve_farmer(db: Session, caller: Optional[User], farmer_id: Optional[int]) -> Optional[Farmer]:
    if caller is not None and caller.role == "farmer":
        return db.get(Farmer, caller.farmer_id)
    if farmer_id is None:
        return None
    f = db.get(Farmer, farmer_id)
    if f is None:
        raise AppError(404, "NOT_FOUND", f"Farmer {farmer_id} not found")
    return f


def _diagnosis_out(db, remedy, farmer, confidence, diagnosis_id=None):
    prods = remedy_products(db, remedy, farmer)
    note = None
    if not remedy.is_healthy and farmer is not None and not any(p["dealers"] for p in prods):
        note = "No approved treating product is currently in stock at an authorized dealer in your zone."
    return {"diagnosis_id": diagnosis_id, "disease_code": remedy.disease_code, "display_name": remedy.display_name,
            "crop": remedy.crop, "is_healthy": remedy.is_healthy, "confidence": confidence, "remedy": remedy.remedy,
            "remedy_bn": remedy.remedy_bn, "recommended_products": prods, "note": note}


@router.post("/diagnoses", response_model=DiagnosisOut)
def post_diagnosis(body: DiagnosisIn, caller: Optional[User] = Depends(_caller), db: Session = Depends(get_db)):
    """Record a diagnosis and return remedy + approved, in-zone, in-stock products."""
    remedy = find_remedy(db, body.disease_code)
    if remedy is None:
        raise AppError(404, "UNKNOWN_DISEASE", f"No remedy mapping for '{body.disease_code}'. See GET /ai/diseases")
    farmer = _resolve_farmer(db, caller, body.farmer_id)
    if caller is None and farmer is None:
        raise AppError(400, "FARMER_REQUIRED", "farmer_id is required when calling with X-Service-Key")
    d = Diagnosis(farmer_id=farmer.id if farmer else None, disease_code=remedy.disease_code,
                  confidence=body.confidence, crop=body.crop or remedy.crop, model_version=body.model_version,
                  image_ref=body.image_ref)
    db.add(d)
    db.flush()
    out = _diagnosis_out(db, remedy, farmer, body.confidence, d.id)
    audit.record(db, action="DISEASE_DIAGNOSED", actor=caller, actor_role=None if caller else "service",
                 entity_type="diagnosis", entity_id=d.id, farmer_id=farmer.id if farmer else None,
                 details={"disease_code": remedy.disease_code, "confidence": body.confidence,
                          "recommended_skus": [p["sku"] for p in out["recommended_products"]]})
    if body.notify_sms and farmer is not None:
        prods = ", ".join(p["name"] for p in out["recommended_products"][:2])
        notify_farmer(db, farmer, "DISEASE",
                      f"Smart Krishok: {remedy.display_name} detected ({body.confidence:.0%}). {remedy.remedy[:200]}"
                      + (f" Available: {prods}." if prods else ""))
    db.commit()
    return out


@router.get("/remedies/{disease_code}", response_model=DiagnosisOut)
def get_remedy(disease_code: str, farmer_id: Optional[int] = None, caller: Optional[User] = Depends(_caller),
               db: Session = Depends(get_db)):
    """Remedy lookup without recording a diagnosis."""
    remedy = find_remedy(db, disease_code)
    if remedy is None:
        raise AppError(404, "UNKNOWN_DISEASE", f"No remedy mapping for '{disease_code}'")
    return _diagnosis_out(db, remedy, _resolve_farmer(db, caller, farmer_id), 1.0)


@router.get("/diseases")
def list_diseases(caller: Optional[User] = Depends(_caller), db: Session = Depends(get_db)):
    """Every disease label the backend can map. The AI model's class names should match these
    (matching is case-insensitive)."""
    return [{"disease_code": r.disease_code, "crop": r.crop, "display_name": r.display_name,
             "is_healthy": r.is_healthy, "product_skus": r.product_skus}
            for r in db.scalars(select(DiseaseRemedy).order_by(DiseaseRemedy.crop, DiseaseRemedy.disease_code))]


@router.get("/zones", response_model=list[ZoneOut], dependencies=[Depends(require_service_key)])
def zones_for_weather(db: Session = Depends(get_db)):
    """Zones with coordinates, for the weather-alert job."""
    return db.scalars(select(Zone).order_by(Zone.id)).all()


@router.post("/broadcast", dependencies=[Depends(require_service_key)])
def broadcast(body: BroadcastIn, db: Session = Depends(get_db)):
    """SMS every active farmer in a zone (weather alerts). Feature phones included."""
    z = db.get(Zone, body.zone_id)
    if z is None:
        raise AppError(404, "NOT_FOUND", "Zone not found")
    farmers = db.scalars(select(Farmer).where(Farmer.zone_id == z.id, Farmer.status == "ACTIVE")).all()
    for f in farmers:
        notify_farmer(db, f, body.kind, body.message)
    audit.record(db, action="BROADCAST", actor_role="service", entity_type="zone", entity_id=z.id,
                 details={"kind": body.kind, "recipients": len(farmers), "message": body.message})
    db.commit()
    return {"zone_id": z.id, "recipients": len(farmers)}
