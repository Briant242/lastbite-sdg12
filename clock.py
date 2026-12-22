"""Pickup times are local wall-clock times. Everything stored in the database is UTC."""
import os
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.environ.get("APP_TIMEZONE", "Asia/Jakarta"))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def now_local() -> datetime:
    return utcnow().astimezone(TZ)


def today() -> date:
    return now_local().date()


def now_hhmm() -> str:
    return now_local().strftime("%H:%M")


def as_utc(value: datetime) -> datetime:
    """A datetime without a timezone is taken to be UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def to_local(value: datetime) -> datetime:
    return as_utc(value).astimezone(TZ)


def deadline_utc(day: date, hhmm: str) -> datetime:
    """End of the pickup minute on `day`, in UTC."""
    hour, minute = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day, time(hour, minute, 59), tzinfo=TZ).astimezone(timezone.utc)
