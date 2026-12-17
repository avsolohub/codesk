"""Application settings loaded from environment variables."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./codesk.db")
    secret_key: str = os.getenv("SECRET_KEY", "dev-secret-change-me")
    token_ttl_minutes: int = int(os.getenv("TOKEN_TTL_MINUTES", "120"))
    liqpay_private_key: str = os.getenv("LIQPAY_PRIVATE_KEY", "sandbox_private_key")
    # Business rules (see KP, table 1.4)
    max_failed_logins: int = 5  # FR1-04
    lockout_minutes: int = 15  # FR1-04
    slot_minutes: int = 30  # BRL-01
    min_desk_minutes: int = 60  # BRL-01
    min_room_minutes: int = 30  # BRL-01
    max_days_ahead: int = 30  # BRL-02
    free_cancel_hours: int = 2  # BRL-03
    late_cancel_penalty: float = 0.5  # BRL-03
    checkin_grace_minutes: int = 15  # BRL-04
    qr_early_minutes: int = 15  # BRL-13
    hold_minutes: int = 10  # FR3-04


settings = Settings()
