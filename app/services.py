"""Application services: booking workflow on top of rules and DB."""

from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Booking, BookingStatus, Notification, Space, SpaceType, User, WaitlistEntry
from app.rules import Interval, RuleViolation, calculate_price, calculate_refund, validate_interval, validate_large_room


def active_booking_filter(now: datetime):
    """Bookings that occupy a space: paid ones and unexpired payment holds."""
    return or_(
        Booking.status.in_([BookingStatus.confirmed, BookingStatus.checked_in]),
        and_(Booking.status == BookingStatus.pending, Booking.hold_expires_at > now),
    )


def find_conflicts(db: Session, space: Space, interval: Interval, now: datetime) -> list[Booking]:
    buffer = timedelta(minutes=10) if space.type == SpaceType.meeting_room else timedelta(0)  # FR3-06
    stmt = select(Booking).where(
        Booking.space_id == space.id,
        active_booking_filter(now),
        Booking.starts_at < interval.end + buffer,
        Booking.ends_at > interval.start - buffer,
    )
    return list(db.scalars(stmt))


def create_booking(
    db: Session, user: User, space_id: int, interval: Interval, now: datetime, discount_percent: int = 0
) -> Booking:
    """FR3-01..FR3-04: validate, lock the space row and create a payment hold atomically."""
    space = db.scalars(select(Space).where(Space.id == space_id).with_for_update()).first()
    if space is None:
        raise LookupError("Місце не знайдено")
    validate_interval(interval, space.type, now)
    if space.type == SpaceType.meeting_room:
        validate_large_room(interval, space.capacity)
    if find_conflicts(db, space, interval, now):
        raise RuleViolation("Місце вже зайняте на цей інтервал")
    booking = Booking(
        user_id=user.id,
        space_id=space.id,
        starts_at=interval.start,
        ends_at=interval.end,
        status=BookingStatus.pending,
        price=calculate_price(space.hourly_price, interval, discount_percent),
        hold_expires_at=now + timedelta(minutes=settings.hold_minutes),
    )
    db.add(booking)
    db.commit()
    db.refresh(booking)
    return booking


def confirm_payment(db: Session, booking: Booking) -> Booking:
    """FR4-03: idempotent confirmation after a valid LiqPay callback."""
    if booking.status == BookingStatus.pending:
        booking.status = BookingStatus.confirmed
        booking.hold_expires_at = None
        notify(db, booking.user_id, "booking_confirmed", f"Бронювання #{booking.id} підтверджено")
        db.commit()
    return booking


def cancel_booking(db: Session, booking: Booking, now: datetime) -> Booking:
    """FR3-08 with refund by BRL-03, then notify waitlist (FR3-10)."""
    if booking.status in (BookingStatus.cancelled, BookingStatus.no_show):
        raise RuleViolation("Бронювання вже неактивне")
    paid = booking.status in (BookingStatus.confirmed, BookingStatus.checked_in)
    booking.refund = calculate_refund(booking.price, booking.starts_at, now) if paid else booking.refund
    booking.status = BookingStatus.cancelled
    notify(db, booking.user_id, "booking_cancelled", f"Бронювання #{booking.id} скасовано, повернення {booking.refund} грн")
    first = db.scalars(
        select(WaitlistEntry)
        .where(
            WaitlistEntry.space_id == booking.space_id,
            WaitlistEntry.starts_at < booking.ends_at,
            WaitlistEntry.ends_at > booking.starts_at,
        )
        .order_by(WaitlistEntry.created_at)
    ).first()
    if first:
        notify(db, first.user_id, "waitlist", f"Місце #{booking.space_id} звільнилося")
        db.delete(first)
    db.commit()
    return booking


def expire_no_shows(db: Session, now: datetime) -> int:
    """FR5-04: cancel hot-desk bookings without check-in after 15 min."""
    deadline = now - timedelta(minutes=settings.checkin_grace_minutes)
    stmt = (
        select(Booking)
        .join(Space)
        .where(
            Space.type == SpaceType.hot_desk,
            Booking.status == BookingStatus.confirmed,
            Booking.starts_at < deadline,
        )
    )
    expired = list(db.scalars(stmt))
    for booking in expired:
        booking.status = BookingStatus.no_show
        notify(db, booking.user_id, "no_show", f"Бронювання #{booking.id} анульовано через відсутність чек-іну")
    db.commit()
    return len(expired)


def notify(db: Session, user_id: int, kind: str, message: str) -> None:
    db.add(Notification(user_id=user_id, kind=kind, message=message))
