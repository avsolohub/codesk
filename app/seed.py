"""Demo data: `python -m app.seed` (also run by docker compose)."""

from decimal import Decimal

from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import Location, Role, Space, SpaceType, User
from app.security import hash_password


def seed() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalar(select(Location)):
            return
        loc = Location(name="CoDesk Центр", address="Харків, вул. Сумська, 10", opens_at=8, closes_at=22)
        db.add(loc)
        db.flush()
        for i in range(8):
            db.add(Space(location_id=loc.id, code=f"A{i + 1}", zone="open", type=SpaceType.hot_desk,
                         hourly_price=Decimal("60.00"), x=20 + (i % 4) * 80, y=20 + (i // 4) * 60))
        for i in range(4):
            db.add(Space(location_id=loc.id, code=f"F{i + 1}", zone="quiet", type=SpaceType.fixed_desk,
                         hourly_price=Decimal("80.00"), x=20 + i * 80, y=160))
        db.add(Space(location_id=loc.id, code="M1", zone="rooms", type=SpaceType.meeting_room, capacity=6,
                     hourly_price=Decimal("300.00"), x=380, y=20))
        db.add(Space(location_id=loc.id, code="M2", zone="rooms", type=SpaceType.meeting_room, capacity=10,
                     hourly_price=Decimal("500.00"), x=380, y=100))
        db.add(User(name="Адміністратор", email="admin@codesk.ua", phone="+380000000000",
                    password_hash=hash_password("admin12345"), role=Role.location_admin))
        db.commit()


if __name__ == "__main__":
    seed()
