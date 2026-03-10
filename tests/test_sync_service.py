"""Tests for sync_service: deduplication and merging logic."""

import pytest
from datetime import date

from app.normalizers import provider_a as norm_a
from app.normalizers import provider_b as norm_b
from app.schemas.event import NormalizedEvent


def make_event(symbol="AAPL", event_type="earnings", year_month="202603",
               provider_a_id=None, provider_b_id=None) -> NormalizedEvent:
    return NormalizedEvent(
        symbol=symbol,
        event_type=event_type,
        event_date=date(2026, 3, 15),
        title=f"{symbol} {event_type}",
        provider_a_id=provider_a_id,
        provider_b_id=provider_b_id,
    )


class TestDeduplicationLogic:
    """
    Test the cross-provider deduplication merge logic
    (mirrors what sync_service.sync_symbols does internally).
    """

    def _merge(self, events_a: list[NormalizedEvent], events_b: list[NormalizedEvent]) -> dict[str, NormalizedEvent]:
        """Replicate the merge logic from sync_service."""
        merged: dict[str, NormalizedEvent] = {}
        for event in events_b:
            merged[event.dedup_key] = event
        for event in events_a:
            key = event.dedup_key
            if key in merged:
                existing = merged[key]
                merged[key] = event.model_copy(update={"provider_b_id": existing.provider_b_id})
            else:
                merged[key] = event
        return merged

    def test_same_event_from_both_providers_merged(self):
        """Same dedup_key from A and B should produce a single merged event."""
        a = [make_event(provider_a_id="pa-id-001")]
        b = [make_event(provider_b_id="pb-id-999")]
        merged = self._merge(a, b)
        assert len(merged) == 1
        event = list(merged.values())[0]
        assert event.provider_a_id == "pa-id-001"
        assert event.provider_b_id == "pb-id-999"

    def test_unique_events_from_each_provider_kept(self):
        """Events with different symbols/types should not be merged."""
        a = [make_event(symbol="AAPL", event_type="earnings", provider_a_id="pa-1")]
        b = [make_event(symbol="MSFT", event_type="dividend", provider_b_id="pb-1")]
        merged = self._merge(a, b)
        assert len(merged) == 2

    def test_provider_a_title_wins_on_conflict(self):
        """When same event from both providers, Provider A title is used."""
        a = [NormalizedEvent(
            symbol="AAPL", event_type="earnings", event_date=date(2026, 3, 15),
            title="Title from A", provider_a_id="pa-1"
        )]
        b = [NormalizedEvent(
            symbol="AAPL", event_type="earnings", event_date=date(2026, 3, 15),
            title="Title from B", provider_b_id="pb-1"
        )]
        merged = self._merge(a, b)
        event = list(merged.values())[0]
        assert event.title == "Title from A"

    def test_only_provider_b_event_preserved(self):
        """Events only in B (like economic) are preserved."""
        a: list[NormalizedEvent] = []
        b = [make_event(symbol="ECON", event_type="economic", provider_b_id="pb-econ")]
        merged = self._merge(a, b)
        assert len(merged) == 1
        assert list(merged.values())[0].provider_b_id == "pb-econ"

    def test_dedup_key_same_symbol_type_month(self):
        """Events for same symbol+type in same month share dedup_key."""
        e1 = NormalizedEvent(
            symbol="AAPL", event_type="earnings", event_date=date(2026, 3, 1),
            title="Early March"
        )
        e2 = NormalizedEvent(
            symbol="AAPL", event_type="earnings", event_date=date(2026, 3, 28),
            title="Late March"
        )
        assert e1.dedup_key == e2.dedup_key

    def test_different_months_different_keys(self):
        e1 = NormalizedEvent(
            symbol="AAPL", event_type="earnings", event_date=date(2026, 3, 15),
            title="March"
        )
        e2 = NormalizedEvent(
            symbol="AAPL", event_type="earnings", event_date=date(2026, 4, 15),
            title="April"
        )
        assert e1.dedup_key != e2.dedup_key
