"""Pure business rules of CoDesk (no I/O) — easy to unit-test.

References point to the requirements specification (KP, tables 1.4 and 3.1-3.8).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.config import settings
from app.models import SpaceType


class RuleViolation(ValueError):
    """Raised when a request breaks a business rule."""


@dataclass(frozen=True)
class Interval:
    start: datetime
    end: datetime

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)

    def overlaps(self, other: "Interval") -> bool:
        return self.start < other.end and other.start < self.end


def validate_interval(interval: Interval, space_type: SpaceType, now: datetime) -> None:
    """BRL-01, BRL-02, FR3-01, FR3-02."""
    if interval.end <= interval.start:
        raise RuleViolation("Кінець бронювання має бути пізніше за початок")
    if interval.start < now:
        raise RuleViolation("Не можна бронювати в минулому")
    step = settings.slot_minutes
    if interval.start.minute % step or interval.end.minute % step or interval.start.second or interval.end.second:
        raise RuleViolation(f"Час має бути кратним {step} хв")
    minimum = settings.min_room_minutes if space_type == SpaceType.meeting_room else settings.min_desk_minutes
    if interval.minutes < minimum:
        raise RuleViolation(f"Мінімальна тривалість — {minimum} хв")
    if interval.start > now + timedelta(days=settings.max_days_ahead):
        raise RuleViolation(f"Бронювати можна не більш ніж на {settings.max_days_ahead} днів наперед")


def validate_large_room(interval: Interval, capacity: int) -> None:
    """BRL-11: rooms for 8+ people — max 4 h, weekdays 10:00-18:00."""
    if capacity < 8:
        return
    if interval.minutes > 240:
        raise RuleViolation("Велику переговорну можна бронювати не довше 4 год")
    if interval.start.weekday() >= 5:
        raise RuleViolation("Велику переговорну можна бронювати лише в робочі дні")
    day_start = interval.start.replace(hour=10, minute=0)
    day_end = interval.start.replace(hour=18, minute=0)
    if interval.start < day_start or interval.end > day_end:
        raise RuleViolation("Велику переговорну можна бронювати з 10:00 до 18:00")


def money(value: Decimal) -> Decimal:
    """BRL-12: round to 1 kopeck."""
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_price(hourly_price: Decimal, interval: Interval, discount_percent: int = 0) -> Decimal:
    """FR4-01: price by tariff with discount."""
    if not 0 <= discount_percent <= 100:
        raise RuleViolation("Знижка має бути в межах 0-100 %")
    hours = Decimal(interval.minutes) / Decimal(60)
    gross = hourly_price * hours
    return money(gross * (Decimal(100 - discount_percent) / Decimal(100)))


def calculate_refund(price: Decimal, starts_at: datetime, now: datetime) -> Decimal:
    """BRL-03: free cancel ≥ 2 h before start, otherwise 50 % is withheld."""
    if now >= starts_at:
        raise RuleViolation("Бронювання вже розпочалося")
    if starts_at - now >= timedelta(hours=settings.free_cancel_hours):
        return money(price)
    return money(price * Decimal(str(1 - settings.late_cancel_penalty)))


def qr_is_active(starts_at: datetime, ends_at: datetime, now: datetime) -> bool:
    """FR5-02 / BRL-13: pass is valid 15 min before start until end."""
    return starts_at - timedelta(minutes=settings.qr_early_minutes) <= now <= ends_at


def is_no_show(starts_at: datetime, checked_in: bool, now: datetime) -> bool:
    """FR5-04 / BRL-04."""
    return not checked_in and now > starts_at + timedelta(minutes=settings.checkin_grace_minutes)
