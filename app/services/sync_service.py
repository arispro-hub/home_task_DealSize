"""
Sync service: fetches events from both providers concurrently,
normalizes, deduplicates, and upserts into the database.
"""

import asyncio
import logging
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import cache as cache_module
from app import normalizers
from app.config import settings
from app.normalizers import provider_a as norm_a
from app.normalizers import provider_b as norm_b
from app.schemas.event import NormalizedEvent, SyncResponse
from providers import ProviderA, ProviderB
from providers.provider_a import ProviderAError, RateLimitError as ARateLimitError, ProviderUnavailableError
from providers.provider_b import ProviderBError, RateLimitError as BRateLimitError, ProviderTimeoutError

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BACKOFF_BASE = 1.5  # seconds


async def _fetch_provider_a(symbols: list[str], api_key: str) -> list[dict[str, Any]]:
    """Fetch all events from Provider A with retry/backoff."""
    for attempt in range(MAX_RETRIES):
        try:
            async with ProviderA(api_key=api_key) as provider:
                return await provider.fetch_events(symbols)
        except ARateLimitError as e:
            wait = e.retry_after
            logger.warning("Provider A rate limit hit, waiting %ss", wait)
            await asyncio.sleep(wait)
        except ProviderUnavailableError:
            if attempt < MAX_RETRIES - 1:
                wait = BACKOFF_BASE ** attempt
                logger.warning("Provider A unavailable, retry %d in %.1fs", attempt + 1, wait)
                await asyncio.sleep(wait)
            else:
                logger.error("Provider A unavailable after %d retries", MAX_RETRIES)
                raise
    return []


async def _fetch_provider_b(symbols: list[str], api_key: str) -> list[dict[str, Any]]:
    """Fetch all pages from Provider B with retry/backoff."""
    all_events: list[dict[str, Any]] = []
    for attempt in range(MAX_RETRIES):
        try:
            async with ProviderB(api_key=api_key) as provider:
                cursor = None
                page_count = 0
                max_pages = 50  # Safety limit to avoid infinite pagination
                while page_count < max_pages:
                    result = await provider.fetch_events(symbols, cursor=cursor)
                    all_events.extend(result["events"])
                    pagination = result["pagination"]
                    if not pagination["has_next"]:
                        break
                    next_cursor = pagination["next_cursor"]
                    if next_cursor == cursor:
                        # Stuck pagination guard
                        logger.warning("Provider B pagination stuck, breaking")
                        break
                    cursor = next_cursor
                    page_count += 1
            return all_events
        except BRateLimitError as e:
            wait = e.retry_after
            logger.warning("Provider B rate limit hit, waiting %ss", wait)
            await asyncio.sleep(wait)
            all_events = []
        except ProviderTimeoutError:
            if attempt < MAX_RETRIES - 1:
                wait = BACKOFF_BASE ** attempt
                logger.warning("Provider B timeout, retry %d in %.1fs", attempt + 1, wait)
                await asyncio.sleep(wait)
                all_events = []
            else:
                logger.error("Provider B timeout after %d retries", MAX_RETRIES)
                raise
    return all_events


async def _upsert_events(db: AsyncSession, events: list[NormalizedEvent]) -> tuple[int, int]:
    """
    Upsert events using INSERT ... ON CONFLICT (dedup_key) DO UPDATE.
    Returns (created_count, updated_count).
    """
    if not events:
        return 0, 0

    created = 0
    updated = 0

    for event in events:
        result = await db.execute(
            text("""
                INSERT INTO market_events
                    (id, symbol, event_type, event_date, title, details,
                     provider_a_id, provider_b_id, dedup_key, created_at, updated_at)
                VALUES
                    (gen_random_uuid(), :symbol, :event_type, :event_date, :title, CAST(:details AS jsonb),
                     :provider_a_id, :provider_b_id, :dedup_key, now(), now())
                ON CONFLICT (dedup_key) DO UPDATE SET
                    title = EXCLUDED.title,
                    details = EXCLUDED.details,
                    provider_a_id = COALESCE(EXCLUDED.provider_a_id, market_events.provider_a_id),
                    provider_b_id = COALESCE(EXCLUDED.provider_b_id, market_events.provider_b_id),
                    updated_at = now()
                RETURNING (xmax = 0) AS was_inserted
            """),
            {
                "symbol": event.symbol,
                "event_type": event.event_type,
                "event_date": event.event_date,
                "title": event.title,
                "details": __import__("json").dumps(event.details) if event.details else None,
                "provider_a_id": event.provider_a_id,
                "provider_b_id": event.provider_b_id,
                "dedup_key": event.dedup_key,
            },
        )
        row = result.fetchone()
        if row and row[0]:
            created += 1
        else:
            updated += 1

    await db.commit()
    return created, updated


async def sync_symbols(
    db: AsyncSession,
    symbols: list[str],
    force: bool = False,
) -> SyncResponse:
    """
    Main sync entrypoint. Fetches from both providers concurrently,
    normalizes, deduplicates, upserts to DB, and invalidates cache.
    """
    symbols_to_sync: list[str] = []
    symbols_skipped: list[str] = []
    errors: list[str] = []
    now = time.time()

    # Check cooldown per symbol
    for symbol in symbols:
        if not force:
            last_sync = await cache_module.get_last_sync(symbol)
            if last_sync and (now - last_sync) < settings.sync_cooldown_seconds:
                symbols_skipped.append(symbol)
                continue
        symbols_to_sync.append(symbol)

    events_created = 0
    events_updated = 0

    if symbols_to_sync:
        # Fetch from both providers concurrently
        results = await asyncio.gather(
            _fetch_provider_a(symbols_to_sync, settings.provider_a_api_key),
            _fetch_provider_b(symbols_to_sync, settings.provider_b_api_key),
            return_exceptions=True,
        )

        raw_a, raw_b = results

        if isinstance(raw_a, Exception):
            errors.append(f"Provider A error: {raw_a}")
            raw_a = []
        if isinstance(raw_b, Exception):
            errors.append(f"Provider B error: {raw_b}")
            raw_b = []

        # Normalize
        normalized_a = norm_a.normalize_many(raw_a)  # type: ignore[arg-type]
        normalized_b = norm_b.normalize_many(raw_b)  # type: ignore[arg-type]

        # Merge and deduplicate across providers (prefer provider A data if same dedup_key)
        merged: dict[str, NormalizedEvent] = {}
        for event in normalized_b:
            merged[event.dedup_key] = event
        for event in normalized_a:
            key = event.dedup_key
            if key in merged:
                # Merge: keep provider A's data but preserve provider_b_id
                existing = merged[key]
                merged[key] = event.model_copy(update={"provider_b_id": existing.provider_b_id})
            else:
                merged[key] = event

        all_events = list(merged.values())

        if all_events:
            events_created, events_updated = await _upsert_events(db, all_events)

        # Update last_sync timestamps and invalidate cache
        for symbol in symbols_to_sync:
            await cache_module.set_last_sync(symbol, now)
        await cache_module.invalidate_events_for_symbols(symbols_to_sync)

    return SyncResponse(
        status="completed",
        symbols_synced=symbols_to_sync,
        symbols_skipped=symbols_skipped,
        events_created=events_created,
        events_updated=events_updated,
        errors=errors,
    )
