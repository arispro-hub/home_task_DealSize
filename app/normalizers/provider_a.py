"""Normalize Provider A flat event format into NormalizedEvent."""

from datetime import date
from typing import Any

from app.schemas.event import NormalizedEvent

_TYPE_MAP: dict[str, str] = {
    "earnings": "earnings",
    "dividend": "dividend",
    "split": "split",
}


def normalize(raw: dict[str, Any]) -> NormalizedEvent | None:
    """
    Convert a Provider A event dict to NormalizedEvent.
    Returns None if the event type is unrecognized.
    """
    raw_type = raw.get("type", "")
    event_type = _TYPE_MAP.get(raw_type)
    if event_type is None:
        return None

    raw_date = raw.get("date", "")
    try:
        event_date = date.fromisoformat(raw_date)
    except (ValueError, TypeError):
        return None

    symbol = raw.get("ticker", "")
    if not symbol:
        return None

    return NormalizedEvent(
        symbol=symbol.upper(),
        event_type=event_type,
        event_date=event_date,
        title=raw.get("title", f"{symbol} {event_type}"),
        details=raw.get("details"),
        provider_a_id=raw.get("event_id"),
    )


def normalize_many(raw_events: list[dict[str, Any]]) -> list[NormalizedEvent]:
    """Normalize a list, deduplicating by dedup_key (keep first occurrence)."""
    seen: set[str] = set()
    result: list[NormalizedEvent] = []
    for raw in raw_events:
        event = normalize(raw)
        if event is None:
            continue
        key = event.dedup_key
        if key not in seen:
            seen.add(key)
            result.append(event)
    return result
