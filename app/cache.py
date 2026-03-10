import json
import logging
from typing import Any

import redis.asyncio as aioredis

from app.config import settings

logger = logging.getLogger(__name__)

_redis_client: aioredis.Redis | None = None

LAST_SYNC_PREFIX = "last_sync:"
EVENTS_CACHE_PREFIX = "events:"


def get_redis() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


async def get_cache(key: str) -> Any | None:
    try:
        client = get_redis()
        value = await client.get(key)
        if value is None:
            return None
        return json.loads(value)
    except Exception:
        logger.warning("Redis get failed for key=%s", key)
        return None


async def set_cache(key: str, value: Any, ttl: int = 300) -> None:
    try:
        client = get_redis()
        await client.set(key, json.dumps(value), ex=ttl)
    except Exception:
        logger.warning("Redis set failed for key=%s", key)


async def invalidate_events_for_symbols(symbols: list[str]) -> None:
    """Delete all cached event list keys that include any of the given symbols."""
    try:
        client = get_redis()
        keys = await client.keys(f"{EVENTS_CACHE_PREFIX}*")
        to_delete = [k for k in keys if any(s in k for s in symbols)]
        if to_delete:
            await client.delete(*to_delete)
    except Exception:
        logger.warning("Redis invalidation failed for symbols=%s", symbols)


async def get_last_sync(symbol: str) -> float | None:
    try:
        client = get_redis()
        value = await client.get(f"{LAST_SYNC_PREFIX}{symbol}")
        return float(value) if value else None
    except Exception:
        return None


async def set_last_sync(symbol: str, timestamp: float) -> None:
    try:
        client = get_redis()
        # Keep for 2x cooldown period
        await client.set(f"{LAST_SYNC_PREFIX}{symbol}", str(timestamp), ex=settings.sync_cooldown_seconds * 2)
    except Exception:
        logger.warning("Redis set_last_sync failed for symbol=%s", symbol)


async def ping() -> bool:
    try:
        client = get_redis()
        return await client.ping()
    except Exception:
        return False
