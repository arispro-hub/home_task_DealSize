"""API endpoint tests using FastAPI TestClient with mocked DB and Redis."""

import uuid
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


def make_db_event(symbol="AAPL", event_type="earnings"):
    mock = MagicMock()
    mock.id = uuid.uuid4()
    mock.symbol = symbol
    mock.event_type = event_type
    mock.event_date = date(2026, 3, 15)
    mock.title = f"{symbol} {event_type} Q1 2026"
    mock.details = {"eps_estimate": 2.5}
    mock.created_at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    return mock


@pytest.fixture
def mock_db():
    """Provides a mock AsyncSession."""
    session = AsyncMock()
    return session


@pytest.fixture
def mock_cache_miss():
    """Simulate Redis cache miss."""
    with patch("app.routers.events.cache_module.get_cache", return_value=None), \
         patch("app.routers.events.cache_module.set_cache", return_value=None):
        yield


@pytest.fixture
def mock_cache_hit():
    """Simulate Redis cache hit."""
    cached_data = {
        "data": [
            {
                "id": str(uuid.uuid4()),
                "symbol": "AAPL",
                "event_type": "earnings",
                "event_date": "2026-03-15",
                "title": "AAPL Earnings Q1 2026",
                "details": None,
                "created_at": "2026-03-01T00:00:00Z",
            }
        ],
        "total": 1,
        "limit": 50,
        "offset": 0,
        "has_more": False,
    }
    with patch("app.routers.events.cache_module.get_cache", return_value=cached_data):
        yield


async def _get_test_client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestHealthEndpoint:
    async def test_health_returns_status(self):
        with patch("app.routers.health.AsyncSessionLocal") as mock_session_cls, \
             patch("app.routers.health.cache_module.ping", return_value=True):
            mock_session = AsyncMock()
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=None)
            mock_session.execute = AsyncMock()
            mock_session_cls.return_value = mock_session

            async with await _get_test_client() as client:
                response = await client.get("/api/v1/health")

            assert response.status_code == 200
            data = response.json()
            assert "status" in data
            assert "postgres" in data
            assert "redis" in data

    async def test_health_degraded_when_redis_down(self):
        with patch("app.routers.health.AsyncSessionLocal") as mock_session_cls, \
             patch("app.routers.health.cache_module.ping", return_value=False):
            mock_session = AsyncMock()
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=None)
            mock_session.execute = AsyncMock()
            mock_session_cls.return_value = mock_session

            async with await _get_test_client() as client:
                response = await client.get("/api/v1/health")

            data = response.json()
            assert data["redis"] == "error"
            assert data["status"] == "degraded"


class TestEventsListEndpoint:
    async def test_list_events_cache_miss_returns_data(self, mock_cache_miss):
        events = [make_db_event("AAPL", "earnings")]
        with patch("app.routers.events.event_service.list_events", return_value=(events, 1)), \
             patch("app.database.get_db"):
            async with await _get_test_client() as client:
                response = await client.get("/api/v1/events")

            assert response.status_code == 200
            assert response.headers["X-Cache"] == "MISS"
            data = response.json()
            assert data["total"] == 1
            assert len(data["data"]) == 1

    async def test_list_events_cache_hit(self, mock_cache_hit):
        async with await _get_test_client() as client:
            response = await client.get("/api/v1/events")

        assert response.status_code == 200
        assert response.headers["X-Cache"] == "HIT"

    async def test_list_events_with_symbol_filter(self, mock_cache_miss):
        events = [make_db_event("MSFT", "dividend")]
        with patch("app.routers.events.event_service.list_events", return_value=(events, 1)) as mock_svc, \
             patch("app.database.get_db"):
            async with await _get_test_client() as client:
                response = await client.get("/api/v1/events?symbols=MSFT&event_type=dividend")

            assert response.status_code == 200
            call_kwargs = mock_svc.call_args.kwargs
            assert call_kwargs["symbols"] == ["MSFT"]
            assert call_kwargs["event_type"] == "dividend"

    async def test_list_events_limit_validation(self):
        async with await _get_test_client() as client:
            response = await client.get("/api/v1/events?limit=501")
        assert response.status_code == 422

    async def test_list_events_has_more_flag(self, mock_cache_miss):
        events = [make_db_event() for _ in range(50)]
        with patch("app.routers.events.event_service.list_events", return_value=(events, 150)), \
             patch("app.database.get_db"):
            async with await _get_test_client() as client:
                response = await client.get("/api/v1/events?limit=50&offset=0")

            data = response.json()
            assert data["has_more"] is True
            assert data["total"] == 150


class TestEventDetailEndpoint:
    async def test_get_event_not_found(self):
        event_id = uuid.uuid4()
        with patch("app.routers.events.cache_module.get_cache", return_value=None), \
             patch("app.routers.events.event_service.get_event", return_value=None), \
             patch("app.database.get_db"):
            async with await _get_test_client() as client:
                response = await client.get(f"/api/v1/events/{event_id}")

            assert response.status_code == 404

    async def test_get_event_found(self):
        event = make_db_event()
        with patch("app.routers.events.cache_module.get_cache", return_value=None), \
             patch("app.routers.events.cache_module.set_cache", return_value=None), \
             patch("app.routers.events.event_service.get_event", return_value=event), \
             patch("app.database.get_db"):
            async with await _get_test_client() as client:
                response = await client.get(f"/api/v1/events/{event.id}")

            assert response.status_code == 200
            assert response.headers["X-Cache"] == "MISS"
            data = response.json()
            assert data["symbol"] == "AAPL"


class TestSyncEndpoint:
    async def test_sync_returns_summary(self):
        from app.schemas.event import SyncResponse
        mock_response = SyncResponse(
            status="completed",
            symbols_synced=["AAPL"],
            symbols_skipped=[],
            events_created=5,
            events_updated=2,
            errors=[],
        )
        with patch("app.routers.sync.sync_service.sync_symbols", return_value=mock_response), \
             patch("app.database.get_db"):
            async with await _get_test_client() as client:
                response = await client.post(
                    "/api/v1/events/sync",
                    json={"symbols": ["AAPL"], "force": True},
                )

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "completed"
            assert data["events_created"] == 5

    async def test_sync_empty_symbols_rejected(self):
        async with await _get_test_client() as client:
            response = await client.post(
                "/api/v1/events/sync",
                json={"symbols": [], "force": False},
            )
        assert response.status_code == 422
