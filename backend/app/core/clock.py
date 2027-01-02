"""Single source of "now" so business-date logic is consistent and easy to freeze in tests."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def now() -> datetime:
    return datetime.now(UTC)


def start_of(day: date) -> datetime:
    """Midnight at the start of `day` in the configured business timezone."""
    return datetime.combine(day, time.min, tzinfo=ZoneInfo(get_settings().timezone))


def today() -> date:
    """Today's date in the configured business timezone (used for overdue / due-soon)."""
    return datetime.now(ZoneInfo(get_settings().timezone)).date()
