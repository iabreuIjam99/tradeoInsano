"""Local calendar helpers for the single-user application."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.config import settings


def today_local() -> date:
    """Return today's date in the configured application timezone."""
    return datetime.now(ZoneInfo(settings.app_tz)).date()


def local_day_range_utc(
    start: date, end: date
) -> tuple[datetime, datetime]:
    """Return UTC-naive [start 00:00, end+1 00:00) for local calendar days."""
    tz = ZoneInfo(settings.app_tz)
    local_start = datetime.combine(start, time.min, tzinfo=tz)
    local_end = datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz)
    return (
        local_start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None),
        local_end.astimezone(ZoneInfo("UTC")).replace(tzinfo=None),
    )
