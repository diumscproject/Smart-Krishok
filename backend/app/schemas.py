"""Request and response models. These drive the OpenAPI document at /docs and /openapi.json."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------------ auth
class LoginIn(BaseModel):
    username: str = Field(description="Phone number for farmers/dealers, or admin username")
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: int
    farmer_id: Optional[int] = None
    dealer_id: Optional[int] = None
    full_name: str = ""


class MeOut(ORM):
    id: int
    username: str
    role: str
    full_name: str
    farmer_id: Optional[int] = None
    dealer_id: Optional[int] = None


# ------------------------------------------------------------------ reference data
class ZoneIn(BaseModel):
    code: str
    name: str
    district: str
    division: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class ZoneOut(ORM, ZoneIn):
    id: int


class ProductIn(BaseModel):
    sku: str
    name: str
    name_bn: Optional[str] = None
    category: Literal["FERTILISER", "SEED", "PESTICIDE"]
    unit: str
    unit_price: Decimal = Field(gt=0)
    description: Optional[str] = None
    is_active: bool = True


class ProductPatch(BaseModel):
    name: Optional[str] = None
    name_bn: Optional[str] = None
    unit_price: Optional[Decimal] = Field(default=None, gt=0)
    is_active: Optional[bool] = None
    description: Optional[str] = None


class ProductOut(ORM, ProductIn):
    id: int


class SchemeProductIn(BaseModel):
    product_id: int
    max_qty_per_season: int = Field(gt=0)


class SchemeProductOut(ORM):
    product_id: int
    max_qty_per_season: int
    product: ProductOut


class SchemeIn(BaseModel):
    code: str
    name: str
    season: str
    start_date: date
    end_date: date
    subsidy_amount: Decimal = Field(gt=0, description="Fixed amount every farmer receives")
    status: Literal["DRAFT", "ACTIVE", "CLOSED"] = "ACTIVE"
    products: list[SchemeProductIn] = []


class SchemePatch(BaseModel):
    name: Optional[str] = None
    end_date: Optional[date] = None
    status: Optional[Literal["DRAFT", "ACTIVE", "CLOSED"]] = None


class SchemeOut(ORM):
    id: int
    code: str
    name: str
    season: str
    start_date: date
    end_date: date
    subsidy_amount: Decimal
    status: str
    products: list[SchemeProductOut] = []


# ------------------------------------------------------------------ people
class FarmerIn(BaseModel):
    nid: str
    name: str
    name_bn: Optional[str] = None
    phone: str = Field(pattern=r"^01[3-9]\d{8}$", description="Bangladeshi mobile, 11 digits")
    has_smartphone: bool = False
    zone_id: int
    village: Optional[str] = None
    land_acres: Decimal = Decimal("0")
    crops: list[str] = []
    scheme_id: int = Field(description="Scheme whose card is issued to this farmer")
    password: Optional[str] = Field(default=None, description="App login password; default 'farmer123'")


class FarmerPatch(BaseModel):
    status: Optional[Literal["ACTIVE", "SUSPENDED"]] = None
    has_smartphone: Optional[bool] = None
    land_acres: Optional[Decimal] = None
    crops: Optional[list[str]] = None
    village: Optional[str] = None


class CardOut(ORM):
    id: int
    card_number: str
    scheme_id: int
    status: str
    balance: Decimal
    held_amount: Decimal
    available_balance: Optional[Decimal] = None


class FarmerOut(ORM):
    id: int
    nid: str
    name: str
    name_bn: Optional[str] = None
    phone: str
    has_smartphone: bool
    zone_id: int
    zone: ZoneOut
    village: Optional[str] = None
    land_acres: Decimal
    crops: list[str]
    status: str
    card: Optional[CardOut] = None


class DealerIn(BaseModel):
    name: str
    shop_name: str
    phone: str = Field(pattern=r"^01[3-9]\d{8}$")
    license_no: str
    zone_id: int
    address: Optional[str] = None
    authorization_status: Literal["PENDING", "AUTHORIZED", "SUSPENDED", "REVOKED"] = "AUTHORIZED"
    password: Optional[str] = Field(default=None, description="App login password; default 'dealer123'")


class DealerPatch(BaseModel):
    authorization_status: Optional[Literal["PENDING", "AUTHORIZED", "SUSPENDED", "REVOKED"]] = None
    address: Optional[str] = None
    shop_name: Optional[str] = None


class DealerOut(ORM):
    id: int
    name: str
    shop_name: str
    phone: str
    license_no: str
    zone_id: int
    zone: ZoneOut
    address: Optional[str] = None
    authorization_status: str


class StockOut(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    unit: str
    unit_price: Decimal
    quantity: int
    updated_at: Optional[datetime] = None


class StockSet(BaseModel):
    quantity: int = Field(ge=0, description="New absolute quantity on hand")


class StockAdjust(BaseModel):
    delta: int = Field(description="Positive to add received stock, negative to write off")


class CatalogueItem(BaseModel):
    product_id: int
    sku: str
    name: str
    name_bn: Optional[str] = None
    category: str
    unit: str
    unit_price: Decimal
    in_stock: int
    season_limit: int
    already_bought: int
    remaining_limit: int


# ------------------------------------------------------------------ orders & payments
class OrderItemIn(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, le=10000)


class OrderCreate(BaseModel):
    farmer_id: Optional[int] = Field(default=None, description="Required when a DEALER places the order (Flow B)")
    dealer_id: Optional[int] = Field(default=None, description="Required when a FARMER places the order (Flow A)")
    items: list[OrderItemIn] = Field(min_length=1)


class OrderItemOut(ORM):
    product_id: int
    product_name: str
    unit: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderOut(BaseModel):
    id: int
    order_no: str
    farmer_id: Optional[int]
    farmer_name: Optional[str] = None
    farmer_phone_masked: Optional[str] = None
    dealer_id: Optional[int]
    dealer_shop_name: Optional[str] = None
    scheme_id: Optional[int]
    channel: str
    status: str
    total_amount: Decimal
    rejection_code: Optional[str] = None
    rejection_reason: Optional[str] = None
    items: list[OrderItemOut]
    created_at: datetime
    paid_at: Optional[datetime] = None
    fulfilled_at: Optional[datetime] = None
    transaction: Optional["TransactionOut"] = None


class OtpIssuedOut(BaseModel):
    order_id: int
    sent_to: str = Field(description="Farmer's phone, masked")
    expires_at: datetime
    expires_in_seconds: int
    max_attempts: int


class PayIn(BaseModel):
    otp: str = Field(min_length=4, max_length=8, description="One-time password the farmer received by SMS")


class TransactionOut(ORM):
    id: int
    txn_ref: str
    type: str
    order_id: Optional[int] = None
    farmer_id: int
    dealer_id: Optional[int] = None
    amount: Decimal
    status: str
    failure_code: Optional[str] = None
    failure_reason: Optional[str] = None
    balance_after: Optional[Decimal] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class PaymentOut(BaseModel):
    result: Literal["COMPLETED", "PENDING", "FAILED"]
    message: str
    order: OrderOut
    transaction: TransactionOut
    idempotent_replay: bool = False


class DisburseIn(BaseModel):
    farmer_ids: Optional[list[int]] = Field(default=None, description="Omit to disburse to every eligible farmer")


class NotificationOut(ORM):
    id: int
    recipient_type: str
    recipient_id: Optional[int]
    phone: Optional[str]
    channel: str
    kind: str
    message: str
    status: str
    is_read: bool
    related_order_id: Optional[int]
    created_at: datetime


class AuditOut(ORM):
    id: int
    ts: datetime
    actor_user_id: Optional[int]
    actor_role: str
    action: str
    entity_type: Optional[str]
    entity_id: Optional[str]
    outcome: str
    reason_code: Optional[str]
    reason: Optional[str]
    farmer_id: Optional[int]
    dealer_id: Optional[int]
    details: dict
    prev_hash: str
    hash: str


# ------------------------------------------------------------------ AI hook
class DiagnosisIn(BaseModel):
    disease_code: str = Field(description="Model label, e.g. 'Tomato___Late_blight' or 'Rice___Brown_spot'")
    confidence: float = Field(ge=0, le=1)
    farmer_id: Optional[int] = Field(default=None, description="Required with X-Service-Key; ignored for farmer tokens")
    crop: Optional[str] = None
    model_version: Optional[str] = None
    image_ref: Optional[str] = None
    notify_sms: bool = Field(default=False, description="Also SMS the diagnosis + remedy to the farmer")


class RemedyDealer(BaseModel):
    dealer_id: int
    shop_name: str
    phone: str
    in_stock: int


class RemedyProduct(BaseModel):
    product_id: int
    sku: str
    name: str
    name_bn: Optional[str] = None
    unit: str
    unit_price: Decimal
    remaining_limit: int
    dealers: list[RemedyDealer]


class DiagnosisOut(BaseModel):
    diagnosis_id: Optional[int] = None
    disease_code: str
    display_name: str
    crop: str
    is_healthy: bool
    confidence: float
    remedy: str
    remedy_bn: Optional[str] = None
    recommended_products: list[RemedyProduct]
    note: Optional[str] = None


class BroadcastIn(BaseModel):
    zone_id: int
    kind: Literal["WEATHER", "INFO", "DISEASE"] = "WEATHER"
    message: str = Field(min_length=3, max_length=480)


OrderOut.model_rebuild()
