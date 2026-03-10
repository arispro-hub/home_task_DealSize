from fastapi import APIRouter
from sqlalchemy import text

from app import cache as cache_module
from app.database import AsyncSessionLocal

router = APIRouter()


@router.get("/api/v1/health")
async def health() -> dict:
    postgres_ok = False
    redis_ok = False

    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        postgres_ok = True
    except Exception:
        pass

    redis_ok = await cache_module.ping()

    overall = "ok" if postgres_ok and redis_ok else "degraded"
    return {
        "status": overall,
        "postgres": "ok" if postgres_ok else "error",
        "redis": "ok" if redis_ok else "error",
    }
