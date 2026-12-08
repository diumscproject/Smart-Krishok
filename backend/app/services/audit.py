"""Append-only, hash-chained audit log. Every check, rejection and money movement lands here."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..db import is_postgres
from ..models import AuditLog, User, utcnow

GENESIS = "0" * 64


def _ts_micros(ts: datetime) -> int:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return int(ts.timestamp() * 1_000_000)


def _digest(row: AuditLog) -> str:
    payload = {
        "ts": _ts_micros(row.ts), "actor_user_id": row.actor_user_id, "actor_role": row.actor_role,
        "action": row.action, "entity_type": row.entity_type, "entity_id": row.entity_id,
        "outcome": row.outcome, "reason_code": row.reason_code, "reason": row.reason,
        "farmer_id": row.farmer_id, "dealer_id": row.dealer_id, "details": row.details,
    }
    blob = row.prev_hash + json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def record(db: Session, *, action: str, outcome: str = "OK", actor: Optional[User] = None,
           actor_role: Optional[str] = None, entity_type: Optional[str] = None,
           entity_id: Any = None, reason_code: Optional[str] = None, reason: Optional[str] = None,
           farmer_id: Optional[int] = None, dealer_id: Optional[int] = None,
           details: Optional[dict] = None) -> AuditLog:
    """Append an audit entry to the current DB transaction (caller commits)."""
    if is_postgres(db):
        # Serialise appends so the hash chain has no forks.
        db.execute(text("SELECT pg_advisory_xact_lock(424242)"))
    last = db.scalar(select(AuditLog).order_by(AuditLog.id.desc()).limit(1))
    row = AuditLog(
        ts=utcnow(),
        actor_user_id=actor.id if actor else None,
        actor_role=actor_role or (actor.role if actor else "system"),
        action=action, entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        outcome=outcome, reason_code=reason_code, reason=(reason or None) and reason[:300],
        farmer_id=farmer_id, dealer_id=dealer_id,
        details=json.loads(json.dumps(details or {}, default=str)),
        prev_hash=last.hash if last else GENESIS,
    )
    row.hash = _digest(row)
    db.add(row)
    db.flush()
    return row


def verify_chain(db: Session) -> dict:
    prev = GENESIS
    count = 0
    for row in db.scalars(select(AuditLog).order_by(AuditLog.id)):
        if row.prev_hash != prev or _digest(row) != row.hash:
            return {"valid": False, "entries_checked": count, "broken_at_id": row.id}
        prev = row.hash
        count += 1
    return {"valid": True, "entries_checked": count, "head_hash": prev}
