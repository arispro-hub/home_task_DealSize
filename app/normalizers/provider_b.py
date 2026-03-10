"""Normalize Provider B nested event format into NormalizedEvent."""

from datetime import date, datetime, timezone
from typing import Any

from app.schemas.event import NormalizedEvent

_TYPE_MAP: dict[str, str] = {
    "earnings_release": "earnings",
    "dividend_payment": "dividend",
    "stock_split": "split",
    "economic_indicator": "economic",
}


def normalize(raw: dict[str, Any]) -> NormalizedEvent | None:
    """
    Convert a Provider B event dict to NormalizedEvent.
    Returns None if the event type is unrecognized or data is malformed.
    """
    event_data = raw.get("event", {})
    instrument = raw.get("instrument", {})

    raw_type = event_data.get("category", "")
    event_type = _TYPE_MAP.get(raw_type)
    if event_type is None:
        return None

    symbol = instrument.get("symbol", "")
    if not symbol:
        return None

    scheduled_at = event_data.get("scheduled_at", "")
    try:
        # Parse ISO datetime and extract just the date
        dt = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
        event_date = dt.astimezone(timezone.utc).date()
    except (ValueError, TypeError, AttributeError):
        return None

    # Build details based on event type
    details: dict[str, Any] | None = None
    if event_type == "earnings" and "earnings_data" in event_data:
        details = event_data["earnings_data"]
    elif event_type == "dividend" and "dividend_data" in event_data:
        details = event_data["dividend_data"]
    elif event_type == "economic" and "economic_data" in event_data:
        details = event_data["economic_data"]

    return NormalizedEvent(
        symbol=symbol.upper(),
        event_type=event_type,
        event_date=event_date,
        title=event_data.get("title", f"{symbol} {event_type}"),
        details=details,
        provider_b_id=raw.get("id"),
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
