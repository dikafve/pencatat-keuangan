from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    verify_token: str
    app_secret: str
    wa_token: str
    phone_number_id: str
    allowed_numbers: set[str]
    gemini_api_key: str
    gemini_model: str
    db_path: str
    tz_name: str

    @property
    def tz(self) -> tzinfo:
        try:
            return ZoneInfo(self.tz_name)
        except ZoneInfoNotFoundError:
            if self.tz_name == "Asia/Jakarta":
                return timezone(timedelta(hours=7), name="WIB")
            return timezone.utc

    @property
    def wa_configured(self) -> bool:
        return bool(self.verify_token and self.app_secret and self.wa_token and self.phone_number_id)

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key)


def get_settings(reload_env: bool = False) -> Settings:
    """Load settings from environment variables (and .env if present)."""
    load_dotenv(override=reload_env)
    allowed_raw = os.getenv("ALLOWED_NUMBERS", "")
    allowed = {n.strip() for n in allowed_raw.split(",") if n.strip()}
    return Settings(
        verify_token=os.getenv("VERIFY_TOKEN", "").strip(),
        app_secret=os.getenv("APP_SECRET", "").strip(),
        wa_token=os.getenv("WA_TOKEN", "").strip(),
        phone_number_id=os.getenv("PHONE_NUMBER_ID", "").strip(),
        allowed_numbers=allowed,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        db_path=os.getenv("DB_PATH", "expenses.db").strip() or "expenses.db",
        tz_name=os.getenv("TZ_NAME", "Asia/Jakarta").strip() or "Asia/Jakarta",
    )
