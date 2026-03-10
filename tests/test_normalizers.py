"""Tests for Provider A and B normalizers."""

import pytest
from datetime import date

from app.normalizers import provider_a as norm_a
from app.normalizers import provider_b as norm_b


# ── Provider A ────────────────────────────────────────────────────────────────

class TestProviderANormalizer:
    def _raw_event(self, **overrides):
        base = {
            "event_id": "pa-AAPL-earnings-202603",
            "ticker": "AAPL",
            "type": "earnings",
            "date": "2026-03-15",
            "title": "AAPL Earnings - Mar 2026",
            "details": {"eps_estimate": 2.5, "fiscal_quarter": "Q1"},
            "metadata": {"source": "provider_a"},
        }
        base.update(overrides)
        return base

    def test_earnings_normalized(self):
        event = norm_a.normalize(self._raw_event())
        assert event is not None
        assert event.symbol == "AAPL"
        assert event.event_type == "earnings"
        assert event.event_date == date(2026, 3, 15)
        assert event.provider_a_id == "pa-AAPL-earnings-202603"

    def test_dividend_type_mapped(self):
        event = norm_a.normalize(self._raw_event(type="dividend", event_id="pa-AAPL-dividend-202603"))
        assert event is not None
        assert event.event_type == "dividend"

    def test_split_type_mapped(self):
        event = norm_a.normalize(self._raw_event(type="split", event_id="pa-AAPL-split-202603"))
        assert event is not None
        assert event.event_type == "split"

    def test_unknown_type_returns_none(self):
        event = norm_a.normalize(self._raw_event(type="unknown_type"))
        assert event is None

    def test_missing_ticker_returns_none(self):
        raw = self._raw_event()
        raw["ticker"] = ""
        assert norm_a.normalize(raw) is None

    def test_invalid_date_returns_none(self):
        event = norm_a.normalize(self._raw_event(date="not-a-date"))
        assert event is None

    def test_symbol_uppercased(self):
        event = norm_a.normalize(self._raw_event(ticker="aapl"))
        assert event is not None
        assert event.symbol == "AAPL"

    def test_dedup_key_format(self):
        event = norm_a.normalize(self._raw_event(date="2026-03-15"))
        assert event is not None
        assert event.dedup_key == "AAPL_earnings_202603"

    def test_normalize_many_deduplicates(self):
        raw = [self._raw_event(), self._raw_event()]  # duplicates
        events = norm_a.normalize_many(raw)
        assert len(events) == 1

    def test_normalize_many_skips_invalid(self):
        raw = [self._raw_event(), self._raw_event(type="bad")]
        events = norm_a.normalize_many(raw)
        assert len(events) == 1


# ── Provider B ────────────────────────────────────────────────────────────────

class TestProviderBNormalizer:
    def _raw_event(self, **overrides):
        base = {
            "id": "pb_MSFT_earnings_release_20260315_1234",
            "instrument": {"symbol": "MSFT", "exchange": "NASDAQ"},
            "event": {
                "category": "earnings_release",
                "scheduled_at": "2026-03-15T14:00:00Z",
                "title": "MSFT Earnings Release",
                "earnings_data": {"eps_consensus": 3.1, "period": "FY2026Q1"},
            },
            "provider_metadata": {"source": "provider_b", "quality_score": 95},
        }
        base.update(overrides)
        return base

    def test_earnings_release_mapped(self):
        event = norm_b.normalize(self._raw_event())
        assert event is not None
        assert event.event_type == "earnings"
        assert event.symbol == "MSFT"
        assert event.event_date == date(2026, 3, 15)
        assert event.provider_b_id == "pb_MSFT_earnings_release_20260315_1234"

    def test_dividend_payment_mapped(self):
        raw = self._raw_event()
        raw["event"]["category"] = "dividend_payment"
        raw["event"]["dividend_data"] = {"amount_per_share": 0.75}
        event = norm_b.normalize(raw)
        assert event is not None
        assert event.event_type == "dividend"

    def test_stock_split_mapped(self):
        raw = self._raw_event()
        raw["event"]["category"] = "stock_split"
        event = norm_b.normalize(raw)
        assert event is not None
        assert event.event_type == "split"

    def test_economic_indicator_mapped(self):
        raw = self._raw_event()
        raw["instrument"]["symbol"] = "ECONOMIC"
        raw["event"]["category"] = "economic_indicator"
        raw["event"]["economic_data"] = {"indicator_name": "CPI"}
        event = norm_b.normalize(raw)
        assert event is not None
        assert event.event_type == "economic"

    def test_unknown_category_returns_none(self):
        raw = self._raw_event()
        raw["event"]["category"] = "mystery_event"
        assert norm_b.normalize(raw) is None

    def test_missing_symbol_returns_none(self):
        raw = self._raw_event()
        raw["instrument"]["symbol"] = ""
        assert norm_b.normalize(raw) is None

    def test_invalid_scheduled_at_returns_none(self):
        raw = self._raw_event()
        raw["event"]["scheduled_at"] = "not-a-date"
        assert norm_b.normalize(raw) is None

    def test_dedup_key_uses_year_month(self):
        event = norm_b.normalize(self._raw_event())
        assert event is not None
        assert event.dedup_key == "MSFT_earnings_202603"

    def test_normalize_many_deduplicates(self):
        raw = [self._raw_event(), self._raw_event()]
        events = norm_b.normalize_many(raw)
        assert len(events) == 1
