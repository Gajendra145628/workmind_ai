"""Dates and times, shown in the team's timezone."""

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

DAYS_PER_WEEK = 7
SAME_YEAR_DAYS = 180  # further away than this, a date needs its year to be clear
NOON = 12
EVENING = 17
TIMEZONE_VARIABLE = "WORKMIND_TIMEZONE"


def timestamp(value: str) -> str:
    """An API time in the team's timezone: `2026-12-19T10:30:00Z` → `19 Dec 2026, 10:30`."""
    return datetime.fromisoformat(value).astimezone(_timezone()).strftime("%d %b %Y, %H:%M")


def day(value: str) -> str:
    """`2026-12-19` → `19 Dec 2026`."""
    return date.fromisoformat(value).strftime("%d %b %Y")


def friendly_day(value: date, today: date) -> str:
    """`Today`, `Tomorrow`, `Sat 26 Dec` or `7 Jan`, so nobody has to count days."""
    days = (value - today).days
    near = {-1: "Yesterday", 0: "Today", 1: "Tomorrow"}
    if days in near:
        return near[days]
    text = f"{value.day} {value:%b}"
    if 0 < days < DAYS_PER_WEEK:
        return f"{value:%a} {text}"
    return text if abs(days) <= SAME_YEAR_DAYS else f"{text} {value.year}"


def friendly_moment(value: str) -> str:
    """An API time as `Today, 10:30`."""
    moment = datetime.fromisoformat(value).astimezone(_timezone())
    return f"{friendly_day(moment.date(), today())}, {moment:%H:%M}"


def greeting() -> str:
    hour = datetime.now(_timezone()).hour
    if hour < NOON:
        return "Good morning"
    return "Good afternoon" if hour < EVENING else "Good evening"


def today() -> date:
    """Today in the team's timezone, which is what the API uses for due dates."""
    return datetime.now(_timezone()).date()


def _timezone() -> ZoneInfo:
    return ZoneInfo(os.environ.get(TIMEZONE_VARIABLE) or "UTC")


def parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None
