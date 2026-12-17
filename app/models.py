"""ORM models of the CoDesk domain."""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Role(str, enum.Enum):
    client = "client"
    corporate_manager = "corporate_manager"
    location_admin = "location_admin"
    network_manager = "network_manager"


class SpaceType(str, enum.Enum):
    hot_desk = "hot_desk"
    fixed_desk = "fixed_desk"
    meeting_room = "meeting_room"


class BookingStatus(str, enum.Enum):
    pending = "pending"  # held for payment (FR3-04)
    confirmed = "confirmed"  # paid (FR4-03)
    checked_in = "checked_in"  # FR5-03
    cancelled = "cancelled"
    no_show = "no_show"  # FR5-04


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role), default=Role.client)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    bookings: Mapped[list["Booking"]] = relationship(back_populates="user")


class Location(Base):
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(String(255))
    opens_at: Mapped[int] = mapped_column(Integer, default=8)  # hour
    closes_at: Mapped[int] = mapped_column(Integer, default=22)

    spaces: Mapped[list["Space"]] = relationship(back_populates="location", cascade="all, delete-orphan")


class Space(Base):
    __tablename__ = "spaces"
    __table_args__ = (UniqueConstraint("location_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))
    code: Mapped[str] = mapped_column(String(20))
    zone: Mapped[str] = mapped_column(String(50), default="open")
    type: Mapped[SpaceType] = mapped_column(Enum(SpaceType))
    capacity: Mapped[int] = mapped_column(Integer, default=1)
    hourly_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    x: Mapped[int] = mapped_column(Integer, default=0)  # floor-plan coordinates
    y: Mapped[int] = mapped_column(Integer, default=0)

    location: Mapped[Location] = relationship(back_populates="spaces")
    bookings: Mapped[list["Booking"]] = relationship(back_populates="space")


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    space_id: Mapped[int] = mapped_column(ForeignKey("spaces.id"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[BookingStatus] = mapped_column(Enum(BookingStatus), default=BookingStatus.pending)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    refund: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    qr_token: Mapped[str] = mapped_column(String(64), default=lambda: uuid.uuid4().hex, unique=True)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped[User] = relationship(back_populates="bookings")
    space: Mapped[Space] = relationship(back_populates="bookings")


class WaitlistEntry(Base):
    __tablename__ = "waitlist"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    space_id: Mapped[int] = mapped_column(ForeignKey("spaces.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Notification(Base):
    """Outbox of notifications (FR8); delivered by channel adapters."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
