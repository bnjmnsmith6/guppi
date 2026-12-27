"""Boundary hardening for the Everyday lookup seam: a malformed approval list never approves a provider, and a malformed
rate limit never lifts the limit or crashes the lookup.  Offline and synthetic only."""
import array
from datetime import datetime, timedelta, timezone

import pytest

from guppi.everyday.lookup import League, LookupRequest, LookupService, NullProvider, TimeScope, Topic, Unavailable

REQUEST = LookupRequest(Topic.SPORTS_SCHEDULE, League.NFL, TimeScope.TODAY, "ann")
T0 = datetime(2026, 10, 12, 10, 0, tzinfo=timezone.utc)


class Counting:
    def __init__(self, provider_id):
        self.provider_id = provider_id
        self.calls = 0

    def fetch(self, query):
        self.calls += 1
        return Unavailable("answered")


def service(provider, approved, **kw):
    return LookupService(provider, approved, clock=lambda: T0, **kw)


def tokens(svc, n):
    out = []
    for _ in range(n):
        try:
            out.append(svc.lookup(REQUEST).token)
        except Exception as exc:                       # a crash is recorded, not hidden
            out.append(f"EXC {type(exc).__name__}")
    return out


# ------------------------------------------------------------------ approval list: a bare string or bytes is not a list of ids
@pytest.mark.parametrize("provider_id, approved", [
    ("p", "approved-providers"),          # 'p' is a character of the string
    ("a", "approved-providers"),
    ("p", "p"),                           # even a string equal to the id is not a list of ids
    ("e", b"approved"),
])
def test_a_bare_string_or_bytes_approval_list_approves_nothing(provider_id, approved):
    p = Counting(provider_id)
    try:
        svc = service(p, approved)
    except TypeError:
        assert p.calls == 0
        return
    assert tokens(svc, 1) == ["Unavailable(no_provider_approved)"]
    assert p.calls == 0


# ------------------------------------------------------------------ rate limit: a malformed limit fails closed
@pytest.mark.parametrize("limit", [float("nan"), float("inf"), float("-inf"), None, "5", 2.5, True, False, -1, [3]])
def test_a_malformed_rate_limit_never_lets_more_through_than_no_limit_allows_and_never_crashes(limit):
    p = Counting("p")
    try:
        svc = service(p, frozenset({"p"}), max_per_minute=limit)
    except (TypeError, ValueError):
        assert p.calls == 0
        return
    got = tokens(svc, 12)
    assert not any(t.startswith("EXC") for t in got), got
    assert p.calls == 0, (limit, got, p.calls)


def test_nan_rate_limit_does_not_disable_the_limit():
    p = Counting("p")
    svc = service(p, frozenset({"p"}), max_per_minute=float("nan"))
    tokens(svc, 12)
    assert p.calls == 0


# ------------------------------------------------------------------ unchanged behaviour for ordinary inputs
@pytest.mark.parametrize("approved", [frozenset({"p"}), {"p"}, ["p"], ("p",), frozenset()])
def test_ordinary_approval_collections_behave_as_before(approved):
    p = Counting("p")
    got = tokens(service(p, approved), 1)
    if approved:
        assert got == ["Unavailable(answered)"] and p.calls == 1
    else:
        assert got == ["Unavailable(no_provider_approved)"] and p.calls == 0


def test_an_unapproved_provider_is_never_called():
    p = Counting("p")
    assert tokens(service(p, frozenset({"other"})), 1) == ["Unavailable(no_provider_approved)"]
    assert p.calls == 0
    n = NullProvider()
    assert tokens(LookupService(n, frozenset({"null"}), clock=lambda: T0), 1) == ["Unavailable(no_provider_approved)"]


@pytest.mark.parametrize("limit, allowed", [(10, 10), (2, 2), (1, 1), (0, 0)])
def test_ordinary_integer_rate_limits_behave_as_before(limit, allowed):
    p = Counting("p")
    got = tokens(service(p, frozenset({"p"}), max_per_minute=limit), 12)
    assert got.count("Unavailable(answered)") == allowed
    assert got[allowed:] == ["Unavailable(rate_limited)"] * (12 - allowed)
    assert p.calls == allowed


def test_default_rate_limit_is_ten_and_the_window_is_one_minute():
    now = [T0]
    p = Counting("p")
    svc = LookupService(p, frozenset({"p"}), clock=lambda: now[0])
    assert tokens(svc, 11) == ["Unavailable(answered)"] * 10 + ["Unavailable(rate_limited)"]
    now[0] = T0 + timedelta(seconds=60) - timedelta(microseconds=1)
    assert tokens(svc, 1) == ["Unavailable(rate_limited)"]
    now[0] = T0 + timedelta(seconds=60)
    assert tokens(svc, 1) == ["Unavailable(answered)"]


@pytest.mark.parametrize("provider_id, approved", [
    (112, b"p"),                          # frozenset(bytes) is a set of ints
    (112, bytearray(b"p")),
    (112, memoryview(b"p")),
    (112, array.array("B", b"p")),
    ("p", memoryview(b"p")),
])
def test_a_bytes_like_approval_list_approves_nothing_even_for_integer_provider_ids(provider_id, approved):
    p = Counting(provider_id)
    assert tokens(service(p, approved), 1) == ["Unavailable(no_provider_approved)"]
    assert p.calls == 0
