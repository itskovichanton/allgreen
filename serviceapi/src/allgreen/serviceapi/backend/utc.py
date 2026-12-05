"""UTC helpers for timestamps stored as naive datetimes and sent with a Z suffix."""

from __future__ import annotations

import datetime


def utc_now() -> datetime.datetime:
    """Current UTC instant as a naive datetime (Postgres / Peewee friendly)."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def as_utc_naive(value) -> datetime.datetime | None:
    """Parse API / Redis values into naive UTC. Naive inputs are treated as UTC."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return value
    try:
        parsed = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return parsed


def iso_z(value: datetime.datetime | None) -> str | None:
    """Serialize a naive-UTC datetime with a trailing Z."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return value.replace(microsecond=0).isoformat() + "Z"
