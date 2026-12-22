"""When the next daily briefing runs (spec 002)."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SATURDAY = 5


def next_run_at(now: datetime, tz: str, at: time = time(9, 0)) -> datetime:
    """Return the first Monday to Friday run at local time `at` in `tz` strictly after `now`.

    Raises ValueError for a `now` without a timezone or an unknown `tz`.
    """
    if now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, OSError) as exc:  # OSError: a folder, such as "Europe"
        raise ValueError(f"unknown timezone: {tz!r}") from exc
    today = now.astimezone(zone).date()
    days = (today + timedelta(days=offset) for offset in range(8))
    runs = (datetime.combine(day, at, tzinfo=zone) for day in days if day.weekday() < SATURDAY)
    return next(run for run in runs if run > now)
