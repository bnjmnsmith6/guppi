"""The typed current-information seam (design 6; D5).  No live call: `src/` has exactly one provider, `NullProvider`.

Minimization is by construction.  A subject is a member of a closed, owner-approved catalog, so a name, an address or any free text
cannot become query content, and `OutboundQuery` has no field that could hold household state.  A provider that answers with canned
data exists only under tests/ and answers only when a test explicitly approves its id (owner clarification, 2026-10-12)."""
from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable, Protocol


class Topic(str, enum.Enum):
    SPORTS_SCHEDULE = "sports_schedule"


class League(str, enum.Enum):
    """The illustrative approved catalog for SPORTS_SCHEDULE (O-4: changed only by the owner's approval)."""
    UFC = "ufc"
    NFL = "nfl"
    NBA = "nba"


CATALOG = {Topic.SPORTS_SCHEDULE: frozenset(League)}


class TimeScope(str, enum.Enum):
    TODAY = "today"
    TOMORROW = "tomorrow"
    THIS_WEEK = "this_week"


class InvalidSubject(ValueError):
    pass


@dataclass(frozen=True)
class LookupRequest:
    topic: Topic
    subject: League
    scope: TimeScope
    requester: str                      # for policy and audit only: it is not a field of the outbound query

    def __post_init__(self) -> None:
        if not isinstance(self.topic, Topic) or not isinstance(self.scope, TimeScope):
            raise InvalidSubject("topic and scope are closed types")
        if not isinstance(self.subject, League) or self.subject not in CATALOG[self.topic]:
            raise InvalidSubject(f"{self.subject!r} is not an approved subject")


@dataclass(frozen=True)
class OutboundQuery:
    """Every field is an enum or a date.  Anything else is a TypeError at construction."""
    topic: Topic
    subject: League
    date_from: date
    date_to: date

    def __post_init__(self) -> None:
        if not (isinstance(self.topic, Topic) and isinstance(self.subject, League) and type(self.date_from) is date and type(self.date_to) is date):
            raise TypeError("an outbound query holds a topic, an approved subject and two dates, nothing else")


@dataclass(frozen=True)
class ExternalText:
    """Text that came from outside.  It is data: nothing parses it as a request."""
    text: str


@dataclass(frozen=True)
class Fact:
    label: str
    value: str


@dataclass(frozen=True)
class SourceRef:
    name: str


@dataclass(frozen=True)
class LookupResult:
    answer: ExternalText
    structured: tuple[Fact, ...]
    source: SourceRef
    retrieved_at: datetime
    valid_until: datetime
    provenance: str = "external"

    @property
    def token(self) -> str:
        return "LookupResult"


@dataclass(frozen=True)
class Unavailable:
    reason: str

    @property
    def token(self) -> str:
        return f"Unavailable({self.reason})"


class LookupProvider(Protocol):
    provider_id: str

    def fetch(self, query: OutboundQuery) -> "LookupResult | Unavailable": ...


class NullProvider:
    """The default: nothing is approved, so nothing is asked."""
    provider_id = "null"

    def fetch(self, query: OutboundQuery) -> Unavailable:
        return Unavailable("no_provider_approved")


def _is_text_or_bytes_like(value: object) -> bool:
    """A str, or anything that exports a raw buffer (bytes, bytearray, memoryview, array.array): iterating it yields characters or ints."""
    if isinstance(value, str):
        return True
    try:
        memoryview(value)  # type: ignore[call-overload]
    except TypeError:
        return False
    return True


class LookupService:
    def __init__(self, provider: LookupProvider | None = None, approved_provider_ids: frozenset = frozenset(), *,
                 clock: Callable[[], datetime] | None = None, max_per_minute: int = 10):
        self.provider: LookupProvider = provider if provider is not None else NullProvider()
        # a bare string or bytes-like object is a sequence of characters or byte values, not a list of provider ids: it approves nothing
        self._approved = frozenset() if _is_text_or_bytes_like(approved_provider_ids) else frozenset(approved_provider_ids)
        self._clock = clock
        # only a plain non-negative int is a limit; anything else (bool, float, NaN, inf, None, text) allows nothing
        self._max_per_minute = max_per_minute if type(max_per_minute) is int and max_per_minute >= 0 else 0
        self._recent: list[datetime] = []

    @staticmethod
    def query_for(request: LookupRequest, today: date) -> OutboundQuery:
        span = {TimeScope.TODAY: (0, 0), TimeScope.TOMORROW: (1, 1), TimeScope.THIS_WEEK: (0, 6)}[request.scope]
        return OutboundQuery(request.topic, request.subject, today + timedelta(days=span[0]), today + timedelta(days=span[1]))

    def lookup(self, request: LookupRequest) -> "LookupResult | Unavailable":
        if self.provider.provider_id not in self._approved or isinstance(self.provider, NullProvider):
            return Unavailable("no_provider_approved")            # an unapproved provider is never called
        now = self._clock()
        self._recent = [t for t in self._recent if now - t < timedelta(minutes=1)]
        if len(self._recent) >= self._max_per_minute:
            return Unavailable("rate_limited")
        self._recent.append(now)
        result = self.provider.fetch(self.query_for(request, now.date()))
        return result if isinstance(result, (LookupResult, Unavailable)) else Unavailable("malformed_provider_reply")
