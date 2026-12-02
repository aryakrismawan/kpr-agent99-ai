"""Timezone helpers. All datetimes stored in UTC; business logic converts to campaign tz."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def parse_hhmm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def local_day_bounds_utc(tz_name: str, now: datetime | None = None, day: date | None = None) -> tuple[datetime, datetime]:
    """UTC [start, end) of the local calendar day in tz_name."""
    tz = ZoneInfo(tz_name)
    now = ensure_aware(now) or utcnow()
    local_day = day or now.astimezone(tz).date()
    start_local = datetime.combine(local_day, time(0, 0), tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def in_calling_window(
    now: datetime, tz_name: str, start: str, end: str, days: list[int] | None
) -> bool:
    tz = ZoneInfo(tz_name)
    local = ensure_aware(now).astimezone(tz)
    if days is not None and len(days) > 0 and local.weekday() not in days:
        return False
    t = local.time()
    return parse_hhmm(start) <= t < parse_hhmm(end)


def next_window_start(
    after: datetime, tz_name: str, start: str, end: str, days: list[int] | None
) -> datetime:
    """Earliest moment >= `after` that falls inside the calling window (UTC)."""
    tz = ZoneInfo(tz_name)
    after = ensure_aware(after)
    if in_calling_window(after, tz_name, start, end, days):
        return after
    local = after.astimezone(tz)
    for offset in range(0, 15):
        d = local.date() + timedelta(days=offset)
        if days and d.weekday() not in days:
            continue
        candidate = datetime.combine(d, parse_hhmm(start), tzinfo=tz)
        if candidate >= local:
            return candidate.astimezone(timezone.utc)
    return after  # pragma: no cover - misconfigured window


def clamp_into_window(
    when: datetime, tz_name: str, start: str, end: str, days: list[int] | None
) -> datetime:
    return next_window_start(when, tz_name, start, end, days)
