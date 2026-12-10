"""Data model — the spine of Smart Krishok.

zones · farmers · dealers · products · schemes (+ approved products & limits) · cards ·
stock · orders (+ items) · transactions · otp challenges · notifications (SMS outbox) ·
disease remedies (AI hook) · audit log (append-only, hash-chained).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String,
                        Text, UniqueConstraint, DDL, event)
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


Money = Numeric(14, 2)


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC datetimes on every backend (SQLite drops tzinfo otherwise)."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Zone(Base):
    __tablename__ = "zones"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(80))           # upazila / zone name
    district: Mapped[str] = mapped_column(String(80))
    division: Mapped[str] = mapped_column(String(80))
    latitude: Mapped[Optional[float]] = mapped_column(nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(nullable=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(10))  # admin | dealer | farmer
    full_name: Mapped[str] = mapped_column(String(120), default="")
    farmer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("farmers.id"), nullable=True)
    dealer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("dealers.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Farmer(Base):
    __tablename__ = "farmers"
    id: Mapped[int] = mapped_column(primary_key=True)
    nid: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    name_bn: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    has_smartphone: Mapped[bool] = mapped_column(Boolean, default=False)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"), index=True)
    village: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    land_acres: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=Decimal("0"))
    crops: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")  # ACTIVE | SUSPENDED
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    zone: Mapped[Zone] = relationship()
    card: Mapped[Optional["Card"]] = relationship(back_populates="farmer", uselist=False)


class Dealer(Base):
    __tablename__ = "dealers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    shop_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    license_no: Mapped[str] = mapped_column(String(40), unique=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"), index=True)
    address: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # PENDING | AUTHORIZED | SUSPENDED | REVOKED
    authorization_status: Mapped[str] = mapped_column(String(12), default="PENDING")
    cbs_account_no: Mapped[str] = mapped_column(String(32), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    zone: Mapped[Zone] = relationship()


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    name_bn: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    category: Mapped[str] = mapped_column(String(12))  # FERTILISER | SEED | PESTICIDE
    unit: Mapped[str] = mapped_column(String(30))       # e.g. "bag (50 kg)"
    unit_price: Mapped[Decimal] = mapped_column(Money)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Scheme(Base):
    __tablename__ = "schemes"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    season: Mapped[str] = mapped_column(String(40))  # e.g. "Boro 2026-27"
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    # Fixed subsidy for every farmer (DIU rule: not scaled by land or crop).
    subsidy_amount: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")  # DRAFT | ACTIVE | CLOSED
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    products: Mapped[list["SchemeProduct"]] = relationship(back_populates="scheme",
                                                           cascade="all, delete-orphan")


class SchemeProduct(Base):
    """An approved product under a scheme, with its per-season quantity limit per farmer."""
    __tablename__ = "scheme_products"
    __table_args__ = (UniqueConstraint("scheme_id", "product_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    scheme_id: Mapped[int] = mapped_column(ForeignKey("schemes.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    max_qty_per_season: Mapped[int] = mapped_column(Integer)

    scheme: Mapped[Scheme] = relationship(back_populates="products")
    product: Mapped[Product] = relationship()


class Card(Base):
    """Scheme-only subsidy card. The CBS holds the authoritative balance; ``balance`` here is
    the last balance the CBS reported. ``held_amount`` is money reserved by an in-flight
    payment, so two concurrent payments cannot both spend the same taka."""
    __tablename__ = "cards"
    id: Mapped[int] = mapped_column(primary_key=True)
    card_number: Mapped[str] = mapped_column(String(20), unique=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"), unique=True)
    scheme_id: Mapped[int] = mapped_column(ForeignKey("schemes.id"))
    cbs_account_no: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")  # ACTIVE | BLOCKED
    balance: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    held_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    farmer: Mapped[Farmer] = relationship(back_populates="card")
    scheme: Mapped[Scheme] = relationship()


class Stock(Base):
    __tablename__ = "stock"
    __table_args__ = (UniqueConstraint("dealer_id", "product_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    dealer_id: Mapped[int] = mapped_column(ForeignKey("dealers.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    product: Mapped[Product] = relationship()


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[str] = mapped_column(String(30), unique=True)
    farmer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("farmers.id"), nullable=True, index=True)
    dealer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("dealers.id"), nullable=True, index=True)
    scheme_id: Mapped[Optional[int]] = mapped_column(ForeignKey("schemes.id"), nullable=True)
    channel: Mapped[str] = mapped_column(String(20))  # FARMER_APP | DEALER_ASSISTED
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Client-supplied idempotency key for order creation (offline queue retries).
    client_ref: Mapped[Optional[str]] = mapped_column(String(80), unique=True, nullable=True)
    # PENDING_PAYMENT | PAYMENT_PROCESSING | PENDING_RECONCILIATION | PAID | FULFILLED | REJECTED | CANCELLED
    status: Mapped[str] = mapped_column(String(24), index=True)
    total_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    rejection_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
    paid_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)
    fulfilled_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)

    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    farmer: Mapped[Optional[Farmer]] = relationship()
    dealer: Mapped[Optional[Dealer]] = relationship()


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)
    line_total: Mapped[Decimal] = mapped_column(Money)

    order: Mapped[Order] = relationship(back_populates="items")
    product: Mapped[Product] = relationship()


class Transaction(Base):
    """A money movement. PURCHASE (farmer card -> dealer) or DISBURSEMENT (treasury -> card).

    ``order_id`` is unique: an order can be paid at most once, whatever idempotency key the
    client sends. ``idempotency_key`` is unique: a retried request returns this row.
    """
    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    txn_ref: Mapped[str] = mapped_column(String(40), unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    type: Mapped[str] = mapped_column(String(14))  # PURCHASE | DISBURSEMENT
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"), index=True)
    dealer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("dealers.id"), nullable=True, index=True)
    scheme_id: Mapped[Optional[int]] = mapped_column(ForeignKey("schemes.id"), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    # INITIATED -> (DEBITED ->) COMPLETED | FAILED | PENDING_RECONCILIATION
    # DEBITED = farmer debited, dealer credit not yet confirmed (settled by reconciliation).
    status: Mapped[str] = mapped_column(String(24), index=True)
    cbs_debit_ref: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    cbs_credit_ref: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    failure_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    balance_after: Mapped[Optional[Decimal]] = mapped_column(Money, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


class OtpChallenge(Base):
    __tablename__ = "otp_challenges"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("farmers.id"))
    phone: Mapped[str] = mapped_column(String(20))
    code_hash: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")  # ACTIVE | USED | LOCKED | SUPERSEDED
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    used_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


class Notification(Base):
    """Outbox for SMS and in-app notifications. The SMS gateway is pluggable."""
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_type: Mapped[str] = mapped_column(String(10))  # FARMER | DEALER | ADMIN
    recipient_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(6), default="SMS")  # SMS | APP
    # OTP | RECEIPT | REJECTION | RESTOCK | DISBURSEMENT | PAYMENT_PENDING | NEW_ORDER | WEATHER | DISEASE | INFO
    kind: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="QUEUED")  # QUEUED | SENT | FAILED
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    related_order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    sent_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime(), nullable=True)


class DiseaseRemedy(Base):
    """Maps a disease label (as emitted by the AI model) to remedy text and treating products."""
    __tablename__ = "disease_remedies"
    id: Mapped[int] = mapped_column(primary_key=True)
    disease_code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    crop: Mapped[str] = mapped_column(String(40))
    display_name: Mapped[str] = mapped_column(String(120))
    is_healthy: Mapped[bool] = mapped_column(Boolean, default=False)
    remedy: Mapped[str] = mapped_column(Text)
    remedy_bn: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    product_skus: Mapped[list] = mapped_column(JSON, default=list)


class Diagnosis(Base):
    __tablename__ = "diagnoses"
    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("farmers.id"), nullable=True, index=True)
    disease_code: Mapped[str] = mapped_column(String(80))
    confidence: Mapped[float] = mapped_column()
    crop: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    model_version: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    image_ref: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AuditLog(Base):
    """Append-only. Each row carries the hash of the previous row (tamper-evident chain).
    On PostgreSQL a trigger rejects UPDATE and DELETE outright."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    actor_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    actor_role: Mapped[str] = mapped_column(String(10))  # admin | dealer | farmer | system | service
    action: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    entity_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    outcome: Mapped[str] = mapped_column(String(10), index=True)  # OK | REJECTED | ERROR | PENDING
    reason_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    farmer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    dealer_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


_audit_guard_fn = DDL("""
CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only (%% not allowed)', TG_OP;
END;
$$ LANGUAGE plpgsql;
""")
_audit_guard_trg = DDL("""
CREATE TRIGGER audit_log_no_update_delete
BEFORE UPDATE OR DELETE ON audit_log
FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
""")
event.listen(AuditLog.__table__, "after_create", _audit_guard_fn.execute_if(dialect="postgresql"))
event.listen(AuditLog.__table__, "after_create", _audit_guard_trg.execute_if(dialect="postgresql"))
