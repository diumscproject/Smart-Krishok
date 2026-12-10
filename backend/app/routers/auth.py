from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import Dealer, Farmer, User
from ..schemas import LoginIn, MeOut, TokenOut
from ..security import create_token, get_current_user, verify_password
from ..services import audit

router = APIRouter(prefix="/auth", tags=["auth"])


def _login(db: Session, username: str, password: str) -> dict:
    user = db.scalar(select(User).where(User.username == username.strip()))
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        raise AppError(401, "INVALID_CREDENTIALS", "Wrong username or password")
    if user.role == "dealer":
        d = db.get(Dealer, user.dealer_id)
        if d.authorization_status in ("REVOKED",):
            raise AppError(403, "DEALER_REVOKED", "Dealer authorization revoked")
    if user.role == "farmer" and db.get(Farmer, user.farmer_id).status != "ACTIVE":
        raise AppError(403, "FARMER_INACTIVE", "Farmer account is not active")
    audit.record(db, action="LOGIN", actor=user, entity_type="user", entity_id=user.id)
    db.commit()
    return {"access_token": create_token(user), "token_type": "bearer", "role": user.role, "user_id": user.id,
            "farmer_id": user.farmer_id, "dealer_id": user.dealer_id, "full_name": user.full_name}


@router.post("/login", response_model=TokenOut, summary="Log in (JSON). Returns a JWT bearer token.")
def login(body: LoginIn, db: Session = Depends(get_db)):
    return _login(db, body.username, body.password)


@router.post("/token", response_model=TokenOut, summary="Log in (OAuth2 form) — used by the Swagger 'Authorize' button")
def token(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    return _login(db, form.username, form.password)


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)):
    return user
