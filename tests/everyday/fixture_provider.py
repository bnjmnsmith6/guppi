"""A lookup provider that returns canned answers.  It exists only here, under tests/: `src/` has no provider but NullProvider, and this
one answers only when a test explicitly puts its id in the service's approved set (owner clarification, 2026-10-12)."""
from __future__ import annotations

from datetime import timedelta

from guppi.everyday.lookup import ExternalText, Fact, LookupResult, OutboundQuery, SourceRef


class FixtureProvider:
    provider_id = "fixture"

    def __init__(self, text: str = "The main card starts at 22:00.", clock=None):
        self.text, self.clock, self.fetch_calls, self.queries = text, clock, 0, []

    def fetch(self, query: OutboundQuery) -> LookupResult:
        self.fetch_calls += 1
        self.queries.append(query)
        now = self.clock()
        return LookupResult(ExternalText(self.text), (Fact("start", "22:00"),), SourceRef("fixture-sports-feed"), now, now + timedelta(hours=6))
