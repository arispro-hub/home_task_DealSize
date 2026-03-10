from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.event import SyncRequest, SyncResponse
from app.services import sync_service

router = APIRouter()


@router.post("/api/v1/events/sync", response_model=SyncResponse)
async def sync_events(
    request: SyncRequest,
    db: AsyncSession = Depends(get_db),
) -> SyncResponse:
    return await sync_service.sync_symbols(db, request.symbols, force=request.force)
