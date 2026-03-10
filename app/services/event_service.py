import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import MarketEvent


async def list_events(
    db: AsyncSession,
    symbols: list[str] | None = None,
    event_type: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[MarketEvent], int]:
    query = select(MarketEvent)
    count_query = select(func.count()).select_from(MarketEvent)

    if symbols:
        upper_symbols = [s.upper() for s in symbols]
        query = query.where(MarketEvent.symbol.in_(upper_symbols))
        count_query = count_query.where(MarketEvent.symbol.in_(upper_symbols))
    if event_type:
        query = query.where(MarketEvent.event_type == event_type)
        count_query = count_query.where(MarketEvent.event_type == event_type)
    if from_date:
        query = query.where(MarketEvent.event_date >= from_date)
        count_query = count_query.where(MarketEvent.event_date >= from_date)
    if to_date:
        query = query.where(MarketEvent.event_date <= to_date)
        count_query = count_query.where(MarketEvent.event_date <= to_date)

    total_result = await db.execute(count_query)
    total = total_result.scalar_one()

    query = query.order_by(MarketEvent.event_date.asc()).offset(offset).limit(limit)
    result = await db.execute(query)
    events = list(result.scalars().all())

    return events, total


async def get_event(db: AsyncSession, event_id: uuid.UUID) -> MarketEvent | None:
    result = await db.execute(select(MarketEvent).where(MarketEvent.id == event_id))
    return result.scalar_one_or_none()
