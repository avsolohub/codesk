"""FastAPI dependencies: current user and role checks (FR1-07)."""

from datetime import datetime

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Role, User
from app.security import decode_token

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/token")


def utcnow() -> datetime:
    """Single source of time (overridden in tests)."""
    return datetime.utcnow().replace(microsecond=0)


def current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)) -> User:
    try:
        payload = decode_token(token)
    except Exception as exc:  # noqa: BLE001 - any JWT error means unauthorized
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Недійсний токен") from exc
    user = db.get(User, int(payload["sub"]))
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Користувача не знайдено")
    return user


def require_roles(*roles: Role):
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Недостатньо прав")
        return user

    return checker


staff = require_roles(Role.location_admin, Role.network_manager)
