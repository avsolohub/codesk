"""Pydantic schemas (API contract, published as OpenAPI)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import BookingStatus, Role, SpaceType


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str = Field(pattern=r"^\+?\d{10,15}$")
    password: str = Field(min_length=8)
    consent: bool = Field(description="Згода на обробку персональних даних (FR1-01)")


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    name: str
    role: Role


class LocationIn(BaseModel):
    name: str
    address: str
    opens_at: int = Field(8, ge=0, le=23)
    closes_at: int = Field(22, ge=1, le=24)


class LocationOut(LocationIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    free_now: int = 0


class SpaceIn(BaseModel):
    code: str = Field(max_length=20)
    zone: str = "open"
    type: SpaceType
    capacity: int = Field(1, ge=1)
    hourly_price: Decimal = Field(gt=0)
    x: int = 0
    y: int = 0


class SpaceOut(SpaceIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    location_id: int


class SpaceStatusOut(SpaceOut):
    status: str  # free | busy


class BookingIn(BaseModel):
    space_id: int
    starts_at: datetime
    ends_at: datetime
    discount_percent: int = Field(0, ge=0, le=100)


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    space_id: int
    starts_at: datetime
    ends_at: datetime
    status: BookingStatus
    price: Decimal
    refund: Decimal
    qr_token: str


class PaymentCallbackIn(BaseModel):
    data: str = Field(description="base64 JSON від LiqPay")
    signature: str


class CheckInIn(BaseModel):
    qr_token: str


class OccupancyOut(BaseModel):
    location_id: int
    total_spaces: int
    busy_now: int
    bookings_today: int
    revenue_today: Decimal
