"""HTTP API of CoDesk (REST, documented via OpenAPI at /docs)."""

import base64
import json
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import schemas
from app.config import settings
from app.db import get_db
from app.deps import current_user, staff, utcnow
from app.models import Booking, BookingStatus, Location, Space, SpaceType, User, WaitlistEntry
from app.rules import Interval, RuleViolation, qr_is_active
from app.security import create_token, hash_password, verify_liqpay_signature, verify_password
from app.services import active_booking_filter, cancel_booking, confirm_payment, create_booking, find_conflicts

router = APIRouter(prefix="/api")


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))


# ---------- Function 1. Users and access ----------
@router.post("/auth/register", response_model=schemas.UserOut, status_code=201, tags=["auth"])
def register(body: schemas.RegisterIn, db: Session = Depends(get_db)):
    if not body.consent:
        raise HTTPException(422, "Потрібна згода на обробку персональних даних")
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(409, "Користувач з таким email вже існує")
    user = User(name=body.name, email=body.email, phone=body.phone, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return user


def _login(db: Session, email: str, password: str, now: datetime) -> schemas.TokenOut:
    user = db.scalar(select(User).where(User.email == email))
    if user and user.locked_until and user.locked_until > now:
        raise HTTPException(423, "Вхід тимчасово заблоковано")
    if not user or not verify_password(password, user.password_hash):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= settings.max_failed_logins:  # FR1-04
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_logins = 0
            db.commit()
        raise HTTPException(401, "Невірний email або пароль")
    user.failed_logins = 0
    user.locked_until = None
    db.commit()
    return schemas.TokenOut(access_token=create_token(user.id, user.role.value))


@router.post("/auth/login", response_model=schemas.TokenOut, tags=["auth"])
def login(body: schemas.LoginIn, db: Session = Depends(get_db), now: datetime = Depends(utcnow)):
    return _login(db, body.email, body.password, now)


@router.post("/auth/token", response_model=schemas.TokenOut, include_in_schema=False)
def token(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db), now: datetime = Depends(utcnow)):
    return _login(db, form.username, form.password, now)


@router.get("/me", response_model=schemas.UserOut, tags=["auth"])
def me(user: User = Depends(current_user)):
    return user


# ---------- Function 2. Locations and floor map ----------
@router.get("/locations", response_model=list[schemas.LocationOut], tags=["locations"])
def list_locations(db: Session = Depends(get_db), now: datetime = Depends(utcnow)):
    result = []
    for loc in db.scalars(select(Location).order_by(Location.id)):
        busy = db.scalar(
            select(func.count(func.distinct(Booking.space_id)))
            .join(Space)
            .where(Space.location_id == loc.id, active_booking_filter(now), Booking.starts_at <= now, Booking.ends_at > now)
        )
        item = schemas.LocationOut.model_validate(loc)
        item.free_now = len(loc.spaces) - (busy or 0)
        result.append(item)
    return result


@router.post("/locations", response_model=schemas.LocationOut, status_code=201, tags=["locations"])
def create_location(body: schemas.LocationIn, db: Session = Depends(get_db), _: User = Depends(staff)):
    loc = Location(**body.model_dump())
    db.add(loc)
    db.commit()
    return schemas.LocationOut.model_validate(loc)


@router.post("/locations/{location_id}/spaces", response_model=schemas.SpaceOut, status_code=201, tags=["locations"])
def add_space(location_id: int, body: schemas.SpaceIn, db: Session = Depends(get_db), _: User = Depends(staff)):
    if db.get(Location, location_id) is None:
        raise HTTPException(404, "Локацію не знайдено")
    space = Space(location_id=location_id, **body.model_dump())
    db.add(space)
    db.commit()
    return space


@router.delete("/spaces/{space_id}", status_code=204, tags=["locations"])
def delete_space(
    space_id: int, db: Session = Depends(get_db), now: datetime = Depends(utcnow), _: User = Depends(staff)
):
    space = db.get(Space, space_id)
    if space is None:
        raise HTTPException(404, "Місце не знайдено")
    future = db.scalar(
        select(func.count()).where(Booking.space_id == space_id, Booking.ends_at > now, active_booking_filter(now))
    )
    if future:  # FR2-06
        raise HTTPException(409, "Місце має майбутні бронювання")
    db.delete(space)
    db.commit()


@router.get("/locations/{location_id}/map", response_model=list[schemas.SpaceStatusOut], tags=["locations"])
def floor_map(
    location_id: int,
    starts_at: datetime,
    ends_at: datetime,
    type: SpaceType | None = None,
    min_capacity: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    now: datetime = Depends(utcnow),
):
    """FR2-02, FR2-04: statuses of spaces for an interval with filters."""
    interval = Interval(starts_at, ends_at)
    stmt = select(Space).where(Space.location_id == location_id, Space.capacity >= min_capacity)
    if type:
        stmt = stmt.where(Space.type == type)
    out = []
    for space in db.scalars(stmt.order_by(Space.code)):
        busy = bool(find_conflicts(db, space, interval, now))
        data = schemas.SpaceOut.model_validate(space).model_dump()
        out.append(schemas.SpaceStatusOut(**data, status="busy" if busy else "free"))
    return out


# ---------- Function 3. Bookings ----------
@router.post("/bookings", response_model=schemas.BookingOut, status_code=201, tags=["bookings"])
def book(
    body: schemas.BookingIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    now: datetime = Depends(utcnow),
):
    try:
        return create_booking(db, user, body.space_id, Interval(body.starts_at, body.ends_at), now, body.discount_percent)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except RuleViolation as exc:
        raise _bad_request(exc) from exc


@router.get("/bookings", response_model=list[schemas.BookingOut], tags=["bookings"])
def my_bookings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return list(db.scalars(select(Booking).where(Booking.user_id == user.id).order_by(Booking.starts_at.desc())))


@router.post("/bookings/{booking_id}/cancel", response_model=schemas.BookingOut, tags=["bookings"])
def cancel(
    booking_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), now: datetime = Depends(utcnow)
):
    booking = db.get(Booking, booking_id)
    if booking is None or (booking.user_id != user.id and user.role.value not in ("location_admin", "network_manager")):
        raise HTTPException(404, "Бронювання не знайдено")
    try:
        return cancel_booking(db, booking, now)
    except RuleViolation as exc:
        raise _bad_request(exc) from exc


@router.post("/waitlist", status_code=201, tags=["bookings"])
def join_waitlist(body: schemas.BookingIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """FR3-10."""
    entry = WaitlistEntry(user_id=user.id, space_id=body.space_id, starts_at=body.starts_at, ends_at=body.ends_at)
    db.add(entry)
    db.commit()
    return {"id": entry.id}


# ---------- Function 4. Payments (LiqPay callback) ----------
@router.post("/payments/liqpay/callback", tags=["payments"])
def liqpay_callback(body: schemas.PaymentCallbackIn, db: Session = Depends(get_db)):
    """FR4-03 / SI 1-02: verify signature, then confirm idempotently."""
    if not verify_liqpay_signature(body.data, body.signature):
        raise HTTPException(400, "Невірний підпис")
    payload = json.loads(base64.b64decode(body.data))
    booking = db.get(Booking, int(payload["order_id"]))
    if booking is None:
        raise HTTPException(404, "Бронювання не знайдено")
    if payload.get("status") in ("success", "sandbox"):
        confirm_payment(db, booking)
    return {"booking_id": booking.id, "status": booking.status}


# ---------- Function 5. Check-in ----------
@router.post("/checkin", response_model=schemas.BookingOut, tags=["access"])
def checkin(body: schemas.CheckInIn, db: Session = Depends(get_db), now: datetime = Depends(utcnow)):
    """FR5-02, FR5-03: access controller sends the scanned QR token."""
    booking = db.scalar(select(Booking).where(Booking.qr_token == body.qr_token))
    if booking is None or booking.status not in (BookingStatus.confirmed, BookingStatus.checked_in):
        raise HTTPException(403, "Перепустка недійсна")
    if not qr_is_active(booking.starts_at, booking.ends_at, now):
        raise HTTPException(403, "Перепустка неактивна в цей час")
    if booking.status == BookingStatus.confirmed:
        booking.status = BookingStatus.checked_in
        booking.checked_in_at = now
        db.commit()
    return booking


# ---------- Function 7. Analytics ----------
@router.get("/locations/{location_id}/dashboard", response_model=schemas.OccupancyOut, tags=["analytics"])
def dashboard(location_id: int, db: Session = Depends(get_db), now: datetime = Depends(utcnow), _: User = Depends(staff)):
    """FR7-01."""
    day_start = now.replace(hour=0, minute=0, second=0)
    day_end = day_start + timedelta(days=1)
    base = select(Booking).join(Space).where(Space.location_id == location_id)
    paid = Booking.status.in_([BookingStatus.confirmed, BookingStatus.checked_in])
    today = base.where(Booking.starts_at >= day_start, Booking.starts_at < day_end, paid)
    return schemas.OccupancyOut(
        location_id=location_id,
        total_spaces=db.scalar(select(func.count()).select_from(Space).where(Space.location_id == location_id)) or 0,
        busy_now=len(list(db.scalars(base.where(paid, Booking.starts_at <= now, Booking.ends_at > now)))),
        bookings_today=len(list(db.scalars(today))),
        revenue_today=sum((b.price for b in db.scalars(today)), start=0),
    )
