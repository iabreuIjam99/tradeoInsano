"""Local calendar helpers for the single-user application."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings


def today_local() -> date:
    """Return today's date in the configured application timezone."""
    return datetime.now(ZoneInfo(settings.app_tz)).date()
