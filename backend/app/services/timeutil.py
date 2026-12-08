"""Package duration rules.

All timestamps are stored in UTC. A package lasts N calendar months from the
activation timestamp, calculated with dateutil.relativedelta:

- the clock time is preserved;
- if the resulting day does not exist, the date moves to the last valid day
  of that month (31 January + 1 month -> 28 or 29 February).

A package is active while `now < expires_at`. At `expires_at` it is expired
and only its own unused credits are burned.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("Datetime must be timezone-aware UTC")
    return value.astimezone(timezone.utc)


def add_calendar_months(start: datetime, months: int) -> datetime:
    start = ensure_utc(start)
    if months < 1:
        raise ValueError("Duration must be at least one calendar month")
    return start + relativedelta(months=months)


def format_local(value: datetime, timezone_name: str) -> str:
    local = ensure_utc(value).astimezone(ZoneInfo(timezone_name))
    return local.strftime("%d.%m.%Y %H:%M")
