"""Time helpers: store UTC, display BST (+06:00), parse durations like '5m' or '3d'."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
BST = timezone(timedelta(hours=6))


def parse_ts(value: str | None) -> datetime | None:
    """ISO-8601 with an explicit offset ('Z' accepted). A naive timestamp is rejected."""
    if value in (None, ""):
        return None
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"timestamp without a UTC offset: {value!r}")
    return dt


def duration_seconds(text: str) -> float:
    """'5m' -> 300.0, '1h' -> 3600.0, '3d' -> 259200.0."""
    text = str(text).strip()
    if len(text) < 2 or text[-1] not in UNITS:
        raise ValueError(f"bad duration {text!r}; use s, m, h or d")
    return float(text[:-1]) * UNITS[text[-1]]


def label_minutes(seconds: float) -> str:
    return f"{round(seconds / 60)}m"


def to_utc_iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat() if dt else None


def to_bst_iso(dt: datetime | None) -> str | None:
    return dt.astimezone(BST).isoformat() if dt else None
