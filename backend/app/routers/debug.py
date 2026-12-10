"""DEMO-ONLY endpoints, mounted only when DEBUG_ENDPOINTS=true.

There is no real SMS gateway in the demo, so these read the SMS outbox — including OTPs —
so the demo can show what the farmer's phone would have received.
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import AppError
from ..models import Notification
from ..schemas import NotificationOut

router = APIRouter(prefix="/debug", tags=["debug (demo only)"])


@router.get("/otp/latest")
def latest_otp(phone: str, db: Session = Depends(get_db)):
    """The most recent OTP SMS sent to this phone."""
    n = db.scalar(select(Notification).where(Notification.phone == phone, Notification.kind == "OTP")
                  .order_by(Notification.id.desc()).limit(1))
    if n is None:
        raise AppError(404, "NOT_FOUND", "No OTP sent to this phone")
    code = n.message.split("OTP ", 1)[1].split(".", 1)[0].strip()
    return {"phone": phone, "otp": code, "order_id": n.related_order_id, "sent_at": n.created_at,
            "message": n.message}


@router.get("/sms", response_model=list[NotificationOut])
def sms_outbox(phone: Optional[str] = None, limit: int = Query(50, le=500), db: Session = Depends(get_db)):
    """The SMS outbox (what would have gone to phones)."""
    q = select(Notification).where(Notification.channel == "SMS")
    if phone:
        q = q.where(Notification.phone == phone)
    return db.scalars(q.order_by(Notification.id.desc()).limit(limit)).all()
