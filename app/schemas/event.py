import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


EventType = Literal["earnings", "dividend", "split", "economic"]


class NormalizedEvent(BaseModel):
    """Internal model produced by normalizers before DB upsert."""
    symbol: str
    event_type: str
    event_date: date
    title: str
    details: dict[str, Any] | None = None
    provider_a_id: str | None = None
    provider_b_id: str | None = None

    @property
    def dedup_key(self) -> str:
        return f"{self.symbol}_{self.event_type}_{self.event_date.strftime('%Y%m')}"


class EventResponse(BaseModel):
    id: uuid.UUID
    symbol: str
    event_type: str
    event_date: date
    title: str
    details: dict[str, Any] | None
    created_at: datetime

    model_config = {"from_attributes": True}


class EventListResponse(BaseModel):
    data: list[EventResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class SyncRequest(BaseModel):
    symbols: list[str] = Field(..., min_length=1)
    force: bool = False


class SyncResponse(BaseModel):
    status: str
    symbols_synced: list[str]
    symbols_skipped: list[str]
    events_created: int
    events_updated: int
    errors: list[str]
