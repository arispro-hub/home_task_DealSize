# Market Events Service

A FastAPI microservice that aggregates financial market events (earnings, dividends, splits, economic indicators) from multiple providers, normalizes them into a unified schema, stores them in PostgreSQL, and serves them via a REST API with Redis caching.

---

## Architecture

```
┌─────────────┐     ┌─────────────┐
│  Provider A │     │  Provider B │
│ (flat JSON) │     │ (paginated/ │
│             │     │  nested)    │
└──────┬──────┘     └──────┬──────┘
       │                   │
       └────────┬──────────┘
                │ asyncio.gather (concurrent fetch)
                ▼
       ┌────────────────┐
       │   Normalizers  │  provider_a.py / provider_b.py
       │  → NormalizedEvent (unified schema)
       └────────┬───────┘
                │ dedup_key = symbol_type_YYYYMM
                ▼
       ┌────────────────┐
       │  Sync Service  │  INSERT ... ON CONFLICT DO UPDATE
       │  (upsert)      │
       └────────┬───────┘
                │
       ┌────────▼───────┐     ┌──────────┐
       │   PostgreSQL   │     │  Redis   │
       │  market_events │     │  cache   │
       └────────────────┘     └──────────┘
                │                   │
       ┌────────▼───────────────────▼────┐
       │         FastAPI REST API        │
       │  GET  /api/v1/events            │
       │  GET  /api/v1/events/{id}       │
       │  POST /api/v1/events/sync       │
       │  GET  /api/v1/health            │
       └─────────────────────────────────┘
```

### Key design decisions

**Deduplication**
Both providers can return the same real-world event. Provider A IDs use month granularity (`pa-AAPL-earnings-202603`); Provider B uses day+random (`pb_AAPL_earnings_release_20260310_1234`). The dedup key `symbol_event_type_YYYYMM` safely merges events from both providers using `INSERT ... ON CONFLICT (dedup_key) DO UPDATE`.

**Cross-provider merge**
When the same event appears in both providers, Provider A's title/details take priority (more structured data), while both provider IDs are preserved in the row.

**Caching**
`GET /api/v1/events` responses are cached in Redis for 5 minutes, keyed by query parameters. Cache is invalidated per-symbol on every sync. Single-event responses (`GET /events/{id}`) are also cached. `X-Cache: HIT/MISS` header is always included.

**Sync cooldown**
`force: false` skips symbols synced within the last hour (tracked via Redis). `force: true` bypasses this and always fetches fresh data.

**Provider resilience**
- Exponential backoff (up to 3 retries) for transient errors (5xx, timeout)
- Rate limit errors respected via `retry_after`
- Both providers are fetched concurrently with `asyncio.gather`; if one fails, the other's results are still used
- Provider B's cursor-based pagination is fully handled, with a stuck-cursor guard

**Event type mapping**

| Provider A | Provider B | Unified |
|---|---|---|
| `earnings` | `earnings_release` | `earnings` |
| `dividend` | `dividend_payment` | `dividend` |
| `split` | `stock_split` | `split` |
| — | `economic_indicator` | `economic` |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12, async/await throughout |
| Framework | FastAPI, Pydantic v2 |
| ORM | SQLAlchemy 2.0 async + asyncpg |
| Database | PostgreSQL 16 |
| Cache | Redis 7 |
| Migrations | Alembic |
| Testing | pytest, pytest-asyncio, httpx |
| Infrastructure | Docker, Docker Compose |

---

## Setup

### Option 1: Docker Compose (recommended — runs everything)

```bash
docker compose up -d
```

This starts PostgreSQL, Redis, runs Alembic migrations, and starts the API on port 8000.

```bash
curl http://localhost:8000/api/v1/health
```

### Option 2: Local development

**Prerequisites:** Python 3.12, Poetry, Docker

```bash
# 1. Start infrastructure
docker compose up -d postgres redis

# 2. Install dependencies
cp .env.example .env
poetry install

# 3. Run migrations
poetry run alembic upgrade head

# 4. Start the API server
poetry run uvicorn app.main:app --reload --port 8000
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://assessment:assessment@localhost:5433/events_db` | PostgreSQL connection |
| `REDIS_URL` | `redis://localhost:6380` | Redis connection |
| `PROVIDER_A_API_KEY` | `test-key-a` | Provider A API key |
| `PROVIDER_B_API_KEY` | `test-key-b` | Provider B API key |
| `LOG_LEVEL` | `INFO` | Logging level |
| `ENV` | `development` | Environment name |

---

## API Reference

### `GET /api/v1/events`

List market events with optional filters.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `symbols` | string | — | Comma-separated tickers (e.g. `AAPL,MSFT`) |
| `event_type` | string | — | `earnings`, `dividend`, `split`, `economic` |
| `from_date` | string | — | YYYY-MM-DD |
| `to_date` | string | — | YYYY-MM-DD |
| `limit` | int | 50 | Max 500 |
| `offset` | int | 0 | Pagination offset |

Response includes `X-Cache: HIT` or `X-Cache: MISS` header.

```bash
curl "http://localhost:8000/api/v1/events?symbols=AAPL,MSFT&event_type=earnings&limit=10"
```

### `GET /api/v1/events/{event_id}`

Fetch a single event by UUID.

```bash
curl "http://localhost:8000/api/v1/events/ddc4099f-dc7d-456b-ad92-07a229a9b3dc"
```

### `POST /api/v1/events/sync`

Fetch fresh events from both providers and upsert into the database.

```bash
curl -X POST http://localhost:8000/api/v1/events/sync \
  -H "Content-Type: application/json" \
  -d '{"symbols": ["AAPL", "MSFT"], "force": true}'
```

- `force: false` — skips symbols already synced within the last hour
- `force: true` — always fetches fresh data

### `GET /api/v1/health`

```bash
curl http://localhost:8000/api/v1/health
# {"status":"ok","postgres":"ok","redis":"ok"}
```

---

## Running Tests

```bash
poetry run pytest -v
```

Tests cover:
- **Normalizers** — type mapping, field extraction, deduplication, error cases for both providers
- **Sync logic** — cross-provider merge, dedup key correctness, provider priority
- **API endpoints** — all routes, cache HIT/MISS, pagination, 404 handling, input validation

---

## Project Structure

```
app/
├── main.py              # FastAPI app factory and lifespan
├── config.py            # Settings from environment variables
├── database.py          # Async SQLAlchemy engine and session
├── cache.py             # Redis client wrapper
├── models/
│   └── event.py         # MarketEvent ORM model
├── schemas/
│   └── event.py         # Pydantic request/response schemas
├── normalizers/
│   ├── provider_a.py    # Provider A → NormalizedEvent
│   └── provider_b.py    # Provider B → NormalizedEvent
├── services/
│   ├── event_service.py # Database queries
│   └── sync_service.py  # Provider orchestration and upsert
└── routers/
    ├── events.py        # GET /events, GET /events/{id}
    ├── sync.py          # POST /events/sync
    └── health.py        # GET /health
alembic/
└── versions/
    └── 001_initial.py   # Creates market_events table
providers/               # Simulated external APIs (do not modify)
tests/
├── test_normalizers.py
├── test_sync_service.py
└── test_api.py
```

---

## Assumptions

- Provider A's month-granularity IDs are intentional — two events of the same type in the same month for the same symbol are treated as duplicates
- Provider B's `economic_indicator` events use the symbol field from `instrument.symbol`; in practice these would likely use a macro symbol (e.g. `CPI`, `GDP`) rather than stock tickers
- The 1-hour sync cooldown is tracked per-symbol in Redis; it resets if Redis is restarted
- `force: true` is intended for backfills and testing; normal scheduled syncs should use `force: false`
