"""Mock Core Banking System (CBS) for Smart Krishok.

Stands in for a bank's core system. It holds account balances (farmer subsidy cards and
dealer settlement accounts) and exposes debit, credit and transaction-status lookup.

Every debit/credit carries a caller-supplied ``reference``. References are unique: a repeat
call with the same reference returns the original result and never moves money twice.

Fault injection (``POST /admin/faults``) lets the demo produce an *unknown result*: the CBS
either applies the posting and then "times out" (504), or times out without applying it.
The backend must then reconcile by looking the reference up via ``GET /transactions/{ref}``.

There is deliberately no withdrawal endpoint: subsidy cards are scheme-only.
"""
from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Numeric, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

DATABASE_URL = os.getenv("CBS_DATABASE_URL", "sqlite:///./cbs.db")
API_KEY = os.getenv("CBS_API_KEY", "")  # empty = no key required
ALLOW_RESET = os.getenv("CBS_ALLOW_RESET", "true").lower() == "true"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"
    account_no: Mapped[str] = mapped_column(String(32), primary_key=True)
    holder_name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))  # FARMER_CARD | DEALER | TREASURY
    balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")  # ACTIVE | BLOCKED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CbsTxn(Base):
    __tablename__ = "cbs_transactions"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    reference: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    account_no: Mapped[str] = mapped_column(String(32), index=True)
    direction: Mapped[str] = mapped_column(String(6))  # DEBIT | CREDIT
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(8))  # SUCCESS | FAILED
    reason: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    balance_after: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    narration: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
Base.metadata.create_all(engine)

# One lock serialises postings. This is a mock: correctness over throughput.
_posting_lock = threading.Lock()


# --------------------------------------------------------------------------- fault injection
class FaultState(BaseModel):
    mode: Literal["none", "unknown_after_commit", "unknown_before_commit", "down"] = "none"
    operations: list[Literal["debit", "credit", "status", "balance"]] = Field(default_factory=lambda: ["debit"])
    remaining: int = Field(1, description="How many matching requests to affect; -1 = until cleared")


_fault = FaultState()
_fault_lock = threading.Lock()


def _take_fault(operation: str) -> Optional[str]:
    """Return the fault mode to apply to this request, consuming one use."""
    global _fault
    with _fault_lock:
        if _fault.mode == "none" or operation not in _fault.operations or _fault.remaining == 0:
            return None
        mode = _fault.mode
        if _fault.remaining > 0:
            _fault.remaining -= 1
            if _fault.remaining == 0:
                _fault = FaultState()
        return mode


def _simulated_timeout() -> JSONResponse:
    return JSONResponse(status_code=504, content={"detail": "CBS gateway timeout (simulated)"})


# --------------------------------------------------------------------------- deps & schemas
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_key(x_cbs_key: Optional[str] = Header(default=None)):
    if API_KEY and x_cbs_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid CBS key")


class AccountIn(BaseModel):
    account_no: str = Field(min_length=3, max_length=32)
    holder_name: str
    kind: Literal["FARMER_CARD", "DEALER", "TREASURY"]
    opening_balance: Decimal = Decimal("0")


class AccountStatusIn(BaseModel):
    status: Literal["ACTIVE", "BLOCKED"]


class PostingIn(BaseModel):
    account_no: str
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    reference: str = Field(min_length=3, max_length=80)
    narration: Optional[str] = None


def _money(v) -> str:
    return f"{Decimal(v):.2f}"


def _account_out(a: Account) -> dict:
    return {
        "account_no": a.account_no,
        "holder_name": a.holder_name,
        "kind": a.kind,
        "balance": _money(a.balance),
        "status": a.status,
    }


def _txn_out(t: CbsTxn, duplicate: bool = False) -> dict:
    return {
        "reference": t.reference,
        "account_no": t.account_no,
        "direction": t.direction,
        "amount": _money(t.amount),
        "status": t.status,
        "reason": t.reason,
        "balance_after": _money(t.balance_after) if t.balance_after is not None else None,
        "cbs_txn_id": t.id,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "duplicate": duplicate,
    }


app = FastAPI(title="Smart Krishok — Mock CBS", version="1.0.0",
              description="Mock core banking system: balances, debit, credit, status lookup.")


@app.get("/health")
def health():
    return {"status": "ok", "service": "mock-cbs", "fault": _fault.model_dump()}


@app.post("/accounts", dependencies=[Depends(check_key)])
def create_account(body: AccountIn, db: Session = Depends(get_db)):
    """Open an account. Idempotent on account_no (returns the existing account)."""
    with _posting_lock:
        acct = db.get(Account, body.account_no)
        if acct:
            return _account_out(acct)
        acct = Account(account_no=body.account_no, holder_name=body.holder_name,
                       kind=body.kind, balance=body.opening_balance)
        db.add(acct)
        db.commit()
        return _account_out(acct)


@app.get("/accounts/{account_no}", dependencies=[Depends(check_key)])
def get_account(account_no: str, db: Session = Depends(get_db)):
    if _take_fault("balance") in ("down", "unknown_before_commit", "unknown_after_commit"):
        return _simulated_timeout()
    acct = db.get(Account, account_no)
    if not acct:
        raise HTTPException(404, detail="account not found")
    return _account_out(acct)


@app.patch("/accounts/{account_no}", dependencies=[Depends(check_key)])
def set_account_status(account_no: str, body: AccountStatusIn, db: Session = Depends(get_db)):
    acct = db.get(Account, account_no)
    if not acct:
        raise HTTPException(404, detail="account not found")
    acct.status = body.status
    db.commit()
    return _account_out(acct)


@app.get("/accounts/{account_no}/statement", dependencies=[Depends(check_key)])
def statement(account_no: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(CbsTxn).where(CbsTxn.account_no == account_no).order_by(CbsTxn.id.desc())).all()
    return [_txn_out(t) for t in rows]


def _post(direction: str, body: PostingIn, db: Session):
    op = direction.lower()
    fault = _take_fault(op)
    if fault in ("down", "unknown_before_commit"):
        return _simulated_timeout()

    with _posting_lock:
        existing = db.scalar(select(CbsTxn).where(CbsTxn.reference == body.reference))
        if existing:
            if existing.account_no != body.account_no or existing.direction != direction \
                    or Decimal(existing.amount) != body.amount:
                raise HTTPException(409, detail="reference already used for a different posting")
            return _txn_out(existing, duplicate=True)

        acct = db.get(Account, body.account_no)
        txn = CbsTxn(reference=body.reference, account_no=body.account_no, direction=direction,
                     amount=body.amount, narration=body.narration)
        if acct is None:
            txn.status, txn.reason = "FAILED", "ACCOUNT_NOT_FOUND"
        elif acct.status != "ACTIVE":
            txn.status, txn.reason = "FAILED", "ACCOUNT_BLOCKED"
        elif direction == "DEBIT" and Decimal(acct.balance) < body.amount:
            txn.status, txn.reason = "FAILED", "INSUFFICIENT_FUNDS"
            txn.balance_after = acct.balance
        else:
            acct.balance = Decimal(acct.balance) + (body.amount if direction == "CREDIT" else -body.amount)
            txn.status, txn.balance_after = "SUCCESS", acct.balance
        db.add(txn)
        db.commit()
        result = _txn_out(txn)

    if fault == "unknown_after_commit":
        # The posting is applied, but the caller never hears about it.
        return _simulated_timeout()
    return result


@app.post("/debit", dependencies=[Depends(check_key)])
def debit(body: PostingIn, db: Session = Depends(get_db)):
    """Debit an account. Business failures return 200 with status=FAILED and a reason."""
    return _post("DEBIT", body, db)


@app.post("/credit", dependencies=[Depends(check_key)])
def credit(body: PostingIn, db: Session = Depends(get_db)):
    return _post("CREDIT", body, db)


@app.get("/transactions/{reference}", dependencies=[Depends(check_key)])
def transaction_status(reference: str, db: Session = Depends(get_db)):
    """Status lookup used for reconciliation. 404 + status NOT_FOUND means never applied."""
    if _take_fault("status") is not None:
        return _simulated_timeout()
    txn = db.scalar(select(CbsTxn).where(CbsTxn.reference == reference))
    if not txn:
        return JSONResponse(status_code=404, content={"reference": reference, "status": "NOT_FOUND"})
    return _txn_out(txn)


@app.get("/admin/faults")
def get_faults():
    return _fault.model_dump()


@app.post("/admin/faults")
def set_faults(body: FaultState):
    """Inject a fault. Example: {"mode": "unknown_after_commit", "operations": ["debit"], "remaining": 1}."""
    global _fault
    with _fault_lock:
        _fault = body if body.mode != "none" else FaultState()
    return _fault.model_dump()


@app.post("/admin/reset")
def reset(db: Session = Depends(get_db)):
    """Wipe all accounts and postings (used by the seed script). Disabled unless CBS_ALLOW_RESET."""
    global _fault
    if not ALLOW_RESET:
        raise HTTPException(403, detail="reset disabled")
    with _posting_lock:
        db.query(CbsTxn).delete()
        db.query(Account).delete()
        db.commit()
    _fault = FaultState()
    return {"status": "reset"}
