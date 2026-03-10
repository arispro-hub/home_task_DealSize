import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import cache as cache_module
from app.cache import EVENTS_CACHE_PREFIX
from app.config import settings
from app.database import get_db
from app.schemas.event import EventListResponse, EventResponse
from app.services import event_service

router = APIRouter()


def _make_cache_key(
    symbols: str | None,
    event_type: str | None,
    from_date: date | None,
    to_date: date | None,
    limit: int,
    offset: int,
) -> str:
    return (
        f"{EVENTS_CACHE_PREFIX}"
        f"s={symbols or ''}_t={event_type or ''}_"
        f"f={from_date or ''}_to={to_date or ''}_"
        f"l={limit}_o={offset}"
    )


@router.get("/api/v1/events", response_model=EventListResponse)
async def list_events(
    response: Response,
    symbols: str | None = Query(None, description="Comma-separated ticker symbols"),
    event_type: str | None = Query(None, description="earnings, dividend, split, economic"),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> EventListResponse:
    symbol_list = [s.strip().upper() for s in symbols.split(",")] if symbols else None
    cache_key = _make_cache_key(symbols, event_type, from_date, to_date, limit, offset)

    cached = await cache_module.get_cache(cache_key)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return EventListResponse(**cached)

    events, total = await event_service.list_events(
        db,
        symbols=symbol_list,
        event_type=event_type,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )

    result = EventListResponse(
        data=[EventResponse.model_validate(e) for e in events],
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(events)) < total,
    )

    await cache_module.set_cache(cache_key, result.model_dump(mode="json"), ttl=settings.cache_ttl_seconds)
    response.headers["X-Cache"] = "MISS"
    return result


@router.get("/api/v1/events/{event_id}", response_model=EventResponse)
async def get_event(
    event_id: uuid.UUID,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> EventResponse:
    cache_key = f"{EVENTS_CACHE_PREFIX}id={event_id}"
    cached = await cache_module.get_cache(cache_key)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return EventResponse(**cached)

    event = await event_service.get_event(db, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    result = EventResponse.model_validate(event)
    await cache_module.set_cache(cache_key, result.model_dump(mode="json"), ttl=settings.cache_ttl_seconds)
    response.headers["X-Cache"] = "MISS"
    return result
