"""Password hashing, JWT issue/verify, and role-based FastAPI dependencies."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, Header
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .errors import AppError
from .models import User

_ITER = int(os.getenv("PASSWORD_HASH_ITERATIONS", "120000"))
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITER)
    return f"pbkdf2_sha256${_ITER}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt_b64, dk_b64 = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False


def create_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "farmer_id": user.farmer_id,
        "dealer_id": user.dealer_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def get_current_user(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    if not token:
        raise AppError(401, "UNAUTHENTICATED", "Missing bearer token")
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise AppError(401, "TOKEN_EXPIRED", "Token expired, log in again")
    except jwt.PyJWTError:
        raise AppError(401, "UNAUTHENTICATED", "Invalid token")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise AppError(401, "UNAUTHENTICATED", "User not found or disabled")
    return user


def require_roles(*roles: str):
    def dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise AppError(403, "FORBIDDEN", f"Requires role: {', '.join(roles)}")
        return user
    return dep


require_admin = require_roles("admin")
require_dealer = require_roles("dealer")
require_farmer = require_roles("farmer")


def require_service_key(x_service_key: Optional[str] = Header(default=None)) -> None:
    if not x_service_key or not hmac.compare_digest(x_service_key, settings.service_api_key):
        raise AppError(401, "INVALID_SERVICE_KEY", "Missing or invalid X-Service-Key")
