"""Read-only reference data, open to any logged-in user."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Product, Scheme, Zone
from ..schemas import ProductOut, SchemeOut, ZoneOut
from ..security import get_current_user

router = APIRouter(tags=["reference data"], dependencies=[Depends(get_current_user)])


@router.get("/zones", response_model=list[ZoneOut])
def zones(db: Session = Depends(get_db)):
    return db.scalars(select(Zone).order_by(Zone.district, Zone.name)).all()


@router.get("/products", response_model=list[ProductOut])
def products(db: Session = Depends(get_db)):
    return db.scalars(select(Product).order_by(Product.category, Product.name)).all()


@router.get("/schemes", response_model=list[SchemeOut])
def schemes(db: Session = Depends(get_db)):
    return db.scalars(select(Scheme).order_by(Scheme.id)).all()
