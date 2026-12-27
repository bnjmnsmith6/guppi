"""Malformed-input boundaries of canonical JSON, identity records, the offline researcher, capability status and the media-state view.

Every case here is offline and synthetic.  Malformed input must fail closed (a documented refusal, a skipped field, or the module's
own error type) instead of raising an incidental exception, and valid input must keep its exact previous result.
"""
from __future__ import annotations

import sys
import time

import pytest

from di_helpers import fixture
from guppi.device_intelligence import approvals, canonical, capabilities, identity, netpolicy, views
from guppi.device_intelligence.registrar import QuarantineArea
from guppi.device_intelligence.research import ReplayTransport, Researcher

NOW = 1_800_000_000
PUB = "93.184.215.14"
REGD = fixture("registry.json")
TLS = {"not_before": NOW - 100, "not_after": NOW + 100, "trusted_chain": True}
TOKENS = {"manufacturer": "vendor-a", "model": "tv-pro-x", "firmware": "1.5"}
START = "https://docs.vendor-a.test/manuals/vendor-a/tv-pro-x"


def ok(body, host="docs.vendor-a.test", ctype="text/plain", **kw):
    return {"status": 200, "content_type": ctype, "body": body, "tls": {**TLS, "cert_names": [host]}, **kw}


def redirect(to, host="docs.vendor-a.test"):
    return {"status": 302, "headers": {"location": to}, "tls": {**TLS, "cert_names": [host]}}


_MISSING = object()


class _Returns(ReplayTransport):
    """A transport whose fetch returns a fixed value (a malformed transport answer)."""

    def __init__(self, recordings, ret):
        super().__init__(recordings)
        self._ret = ret

    def fetch(self, pinned_address, url):
        self.requests.append((pinned_address, url))
        return self._ret


class Run:
    def __init__(self, responses, clock=None, ret=_MISSING):
        self.reg = netpolicy.SourceRegistry.from_dict({"policy_version": "t", "sources": [REGD["sources"][0]]})
        self.proxy = netpolicy.ProxyPolicy(self.reg, lambda h: {"cnames": [], "addresses": [PUB]})
        self.transport = ReplayTransport({"responses": responses}) if ret is _MISSING else _Returns({"responses": responses}, ret)
        self.quarantine = QuarantineArea()
        self.researcher = Researcher(self.reg, self.proxy, self.transport, clock or (lambda: NOW), self.quarantine)

    def go(self, tokens=TOKENS):
        return self.researcher.research("S", tokens)


def events(result):
    return [(e["event"], e.get("reason")) for e in result.events]


def fetched(run, result):
    return [u for _, u in run.transport.requests], [s.body for s in result.snapshots]


# ---------------------------------------------------------------- canonical JSON
VALID_CANONICAL = [
    ({"b": 1, "a": [True, None, "x"]}, b'{"a":[true,null,"x"],"b":1}'),
    (True, b"true"),
    (5, b"5"),
    ((1, 2), b"[1,2]"),
    ({"a": (1, 2)}, b'{"a":[1,2]}'),
    ("\u00e9", '"\u00e9"'.encode()),
    ({}, b"{}"),
    ([], b"[]"),
    (None, b"null"),
]


@pytest.mark.parametrize("obj,expected", VALID_CANONICAL)
def test_canonical_valid_inputs_unchanged(obj, expected):
    assert canonical.canonical_bytes(obj) == expected


def test_canonical_digest_unchanged():
    import hashlib
    assert canonical.digest({"b": 1, "a": [True, None, "x"]}) == hashlib.sha256(b'{"a":[true,null,"x"],"b":1}').hexdigest()


def _cycle_list():
    x = []
    x.append(x)
    return x


def _cycle_dict():
    d = {}
    d["a"] = d
    return d


def _cycle_indirect():
    a = {"b": []}
    a["b"].append({"c": a})
    return a


def _deep(n):
    x = None
    for _ in range(n):
        x = [x]
    return x


@pytest.mark.parametrize("make", [_cycle_list, _cycle_dict, _cycle_indirect, lambda: _deep(100_000)])
def test_canonical_cycles_and_deep_nesting_raise_type_error(make):
    with pytest.raises(TypeError):
        canonical.canonical_bytes(make())


def test_canonical_shared_substructure_is_not_a_cycle():
    shared = [1, 2]
    assert canonical.canonical_bytes({"a": shared, "b": shared, "c": [shared]}) == b'{"a":[1,2],"b":[1,2],"c":[[1,2]]}'


def test_canonical_deep_but_reasonable_nesting_still_encodes():
    assert canonical.canonical_bytes(_deep(50)) == b"[" * 50 + b"null" + b"]" * 50


def test_approval_check_with_cyclic_statement_fails_closed():
    class Keys:
        def public_of(self, kid):
            return b"\x01" * 32

        def is_revoked(self, kid):
            return False
    stmt = {"signature": "00", "alg": "ed25519", "v": 1, "key_id": "k", "scope": _cycle_list()}
    assert approvals.check_signature(stmt, Keys()) == "SIGNATURE_INVALID"


@pytest.mark.parametrize("obj", [1.5, float("nan"), float("inf"), {"a": 1.0}, [1, [2.5]]])
def test_canonical_floats_still_type_error(obj):
    with pytest.raises(TypeError):
        canonical.canonical_bytes(obj)


@pytest.mark.parametrize("obj", [{1: "a"}, {(1, 2): "a"}, {"a": 1, 2: "b"}, {None: 1}])
def test_canonical_non_string_keys_still_type_error(obj):
    with pytest.raises(TypeError):
        canonical.canonical_bytes(obj)


@pytest.mark.parametrize("obj", ["a\ud800", {"\ud800": 1}, {"a": ["\udfff"]}])
def test_canonical_lone_surrogates_still_refused(obj):
    with pytest.raises(ValueError):          # UnicodeEncodeError is a ValueError
        canonical.canonical_bytes(obj)


def test_canonical_huge_integer_still_refused():
    with pytest.raises(ValueError):
        canonical.canonical_bytes(10 ** 5000)


# ---------------------------------------------------------------- identity.sanitize_record
EMPTY = {"record_id": None, "channel": None, "config_entry": None, "derived_from": None, "sw_version": None, "hw_version": None,
         "keys": {}, "attributes": {}}


@pytest.mark.parametrize("record", [None, [], "abc", 5, [{"record_id": "r1"}], ("record_id",)])
def test_sanitize_record_non_dict_is_an_empty_malformed_record(record):
    flags: set[str] = set()
    assert identity.sanitize_record(record, flags) == EMPTY
    assert "MALFORMED" in flags


@pytest.mark.parametrize("attrs", [[1, 2], "text", ("a",), 5, [{"a": 1}]])
def test_sanitize_record_non_dict_attributes_are_dropped(attrs):
    flags: set[str] = set()
    clean = identity.sanitize_record({"record_id": "r1", "channel": "ssdp", "attributes": attrs}, flags)
    assert clean["attributes"] == {}
    assert isinstance(clean["attributes"], dict)


def test_sanitize_record_valid_record_unchanged():
    rec = {"record_id": "r1", "channel": "ssdp", "keys": {"mac": "AA:BB:CC:DD:EE:FF", "model": "TV"},
           "attributes": {"location": "https://user:SECRETPW@cam.test/x?token=abc123", "n": 3}, "sw_version": "1.5"}
    flags: set[str] = set()
    clean = identity.sanitize_record(rec, flags)
    assert clean == {"record_id": "r1", "channel": "ssdp", "config_entry": None, "derived_from": None, "sw_version": "1.5",
                     "hw_version": None, "keys": {"mac": "AA:BB:CC:DD:EE:FF", "model": "TV"},
                     "attributes": {"location": "https://REDACTED@cam.test/x?token=REDACTED", "n": 3}}
    assert flags == set()
    assert rec["attributes"]["location"].startswith("https://user:SECRETPW")      # input not mutated


def test_sanitize_record_falsy_attributes_unchanged():
    for attrs in (None, {}, [], ""):
        assert identity.sanitize_record({"record_id": "r1", "attributes": attrs})["attributes"] == {}


def test_reconcile_unaffected_by_sanitize_guard():
    r = identity.reconcile([None, {"record_id": "o1", "channel": "owner_label", "keys": {"mac": "aa:bb:cc:dd:ee:ff"}}])
    assert [c["record_id"] for c in r.records] == ["o1"]
    assert r.skipped == {"malformed_records": 1}


# ---------------------------------------------------------------- researcher
@pytest.mark.parametrize("body", [None, {"a": 1}, [300], [-1], "a\ud800", 1.5, object()])
def test_research_malformed_body_is_refused_without_crashing(body):
    run = Run({START: ok(body)})
    r = run.go()
    assert r.snapshots == []
    assert events(r) and events(r)[0][0] in ("REFUSED", "FETCH_FAILED")


@pytest.mark.parametrize("body", [None, {"a": 1}, [300], "a\ud800", 1.5])
def test_research_malformed_gzip_body_is_refused_without_crashing(body):
    run = Run({START: ok(body, encoding="gzip")})
    r = run.go()
    assert r.snapshots == []
    assert events(r) and events(r)[0][0] in ("REFUSED", "FETCH_FAILED")


@pytest.mark.parametrize("body,expected", [("hi", b"hi"), (b"hi", b"hi"), (bytearray(b"hi"), b"hi"), (memoryview(b"hi"), b"hi")])
def test_research_valid_bodies_unchanged(body, expected):
    run = Run({START: ok(body)})
    r = run.go()
    assert [s.body for s in r.snapshots] == [expected]


@pytest.mark.parametrize("ret", [None, "x", [("status", 200)], 5, b"x"])
def test_research_non_dict_transport_answer_is_refused(ret):
    run = Run({}, ret=ret)
    r = run.go()
    assert r.snapshots == []
    assert events(r) and events(r)[0][0] in ("REFUSED", "FETCH_FAILED")


@pytest.mark.parametrize("headers", [["location"], "location", 5, [("location", START)]])
def test_research_non_dict_redirect_headers_do_not_crash(headers):
    run = Run({START: {"status": 302, "headers": headers, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}})
    r = run.go()
    assert r.snapshots == []
    assert events(r) == [("FETCH_FAILED", "REDIRECT_WITHOUT_LOCATION")]


@pytest.mark.parametrize("clock", [float("nan"), NOW + 0.5])
def test_research_float_clock_does_not_crash_snapshot(clock):
    run = Run({START: ok("hi")}, clock=lambda: clock)
    r = run.go()
    assert r.snapshots == []
    assert events(r) and events(r)[0][0] in ("REFUSED", "FETCH_FAILED", "LIMIT_REACHED")


def test_research_integer_clock_unchanged():
    run = Run({START: ok("hi")})
    r = run.go()
    assert len(r.snapshots) == 1 and r.snapshots[0].retrieved_at == NOW


@pytest.mark.parametrize("tokens", [None, "manufacturer", 5, {"manufacturer": 5, "model": "tv-pro-x"},
                                     {"manufacturer": "\ud800", "model": "tv-pro-x"}])
def test_research_malformed_tokens_skip_source_without_crashing(tokens):
    run = Run({START: ok("hi")})
    r = run.go(tokens)
    assert r.snapshots == [] and run.transport.requests == []


def test_research_bytes_tokens_unchanged():
    run = Run({START: ok("hi")})
    r = run.go({"manufacturer": b"vendor-a", "model": "tv-pro-x"})
    assert len(r.snapshots) == 1


def test_research_long_hostile_redirect_location_is_recorded_quickly():
    loc = "https://" + "a:" * 40_000 + "x"
    run = Run({START: redirect(loc)})
    t = time.monotonic()
    r = run.go()
    elapsed = time.monotonic() - t
    assert r.snapshots == []
    assert events(r)[0][0] == "REFUSED"
    assert elapsed < 2.0, elapsed


def test_research_credential_redirect_still_redacted():
    run = Run({START: redirect("https://user:SECRETPW@docs.vendor-a.test/manuals/a?token=SECRETTOK")})
    r = run.go()
    blob = repr(r.events)
    assert "SECRETPW" not in blob and "SECRETTOK" not in blob
    assert "REDACTED" in blob


def test_research_redirect_and_links_unchanged():
    a = "https://docs.vendor-a.test/manuals/a"
    run = Run({START: redirect(a), a: ok("see https://evil.test/manuals/x?token=SECRETTOK")})
    r = run.go()
    assert [s.url for s in r.snapshots] == [a]
    assert ("LINK_NOT_FOLLOWED", "HOST_NOT_APPROVED") in events(r)
    assert "SECRETTOK" not in repr(r.events)


# ---------------------------------------------------------------- capabilities
@pytest.mark.parametrize("claims", [None, 5, {"tier": "T1"}, [1, "x"], [None], [{"tier": ["T1"], "supports": True}],
                                     [{"tier": {"a": 1}, "supports": True, "capability": "CONTROL_X"}]])
def test_capability_status_malformed_claims_do_not_crash(claims):
    assert capabilities.capability_status(claims) in ("UNKNOWN", "LEAD_ONLY", "REGISTRABLE", "CONFLICTED",
                                                     "DOCUMENTED_NOT_SUPPORTED")


def test_capability_status_non_iterable_claims_are_unknown():
    assert capabilities.capability_status(None) == "UNKNOWN"
    assert capabilities.capability_status(5) == "UNKNOWN"


def test_capability_status_skips_only_malformed_claims():
    good = [{"tier": "T1", "supports": True, "capability": "OBSERVE_X"}]
    assert capabilities.capability_status(good + [None, 3, {"tier": ["T2"], "supports": True}]) == "REGISTRABLE"


@pytest.mark.parametrize("policy", ["x", ["a"], 5])
def test_capability_status_malformed_policy_does_not_crash(policy):
    assert capabilities.capability_status([{"tier": "T3", "supports": True, "capability": "OBSERVE_X"}], policy) == "LEAD_ONLY"


def test_capability_status_valid_unchanged():
    assert capabilities.capability_status([{"tier": "T3", "supports": True, "capability": "OBSERVE_X"}],
                                          {"t3_supports_observe": True}) == "REGISTRABLE"
    assert capabilities.capability_status([{"tier": "T1", "supports": True, "capability": "CONTROL_X", "source_id": "a"},
                                           {"tier": "T2", "supports": True, "capability": "CONTROL_X", "source_id": "b"}]) \
        == "REGISTRABLE"
    assert capabilities.capability_status([{"tier": "T1", "supports": True, "capability": "X"},
                                           {"tier": "T1", "supports": False, "capability": "X"}]) == "CONFLICTED"
    assert capabilities.capability_status([]) == "UNKNOWN"


def test_parse_version_huge_digits_is_incomparable_not_a_crash():
    huge = "9" * 5000
    assert capabilities.parse_version(huge) is None
    assert capabilities.covers(huge + "+", "1.0") is False
    assert capabilities.covers("1.0-" + huge, "1.0") is False
    assert capabilities.claim_status_after_firmware_change(huge + "+", "1.0", "2.0") == "STALE_FOR_FIRMWARE"


def test_parse_version_valid_unchanged():
    assert capabilities.parse_version("1.2.3") == (1, 2, 3)
    assert capabilities.parse_version(" 1.2 ") == (1, 2)
    assert capabilities.covers("1.0-1.9", "1.5") is True
    assert capabilities.covers("2+", "1.5") is False


# ---------------------------------------------------------------- media-state view
UNKNOWN_EMPTY = {"power": "UNKNOWN", "owner_observations": [], "media_state": None, "status": "UNKNOWN", "last_reported": None}


@pytest.mark.parametrize("state", ["playing", ["playing"], 5])
def test_view_non_dict_state_is_unknown(state):
    assert views.media_state_view(state, [], 10, 5) == UNKNOWN_EMPTY


@pytest.mark.parametrize("obs", [None, {"a": 1}, 5])
def test_view_malformed_owner_observations_do_not_crash(obs):
    v = views.media_state_view(None, obs, 10, 5)
    assert v["status"] == "UNKNOWN" and v["power"] == "UNKNOWN"


def test_view_non_dict_observation_items_are_skipped():
    v = views.media_state_view(None, [{"note": "on"}, 1, "x", None], 10, 5)
    assert v["owner_observations"] == [{"note": "on", "provenance": "OWNER_REPORTED"}]


@pytest.mark.parametrize("now,ttl", [("x", 5), (10, None), (None, 5), (10, "5")])
def test_view_non_numeric_time_is_unknown_not_a_crash(now, ttl):
    v = views.media_state_view({"state": "playing", "last_reported": 5}, [], now, ttl)
    assert v["status"] == "UNKNOWN" and v["media_state"] == "playing" and v["power"] == "UNKNOWN"


def test_view_boolean_last_reported_is_not_a_timestamp():
    v = views.media_state_view({"state": "playing", "last_reported": True}, [], 1, 5)
    assert v["status"] == "UNKNOWN"


def test_view_valid_unchanged():
    state = {"state": "playing", "last_reported": 5, "entity_id": "media_player.tv"}
    owner = [{"note": "on"}]
    assert views.media_state_view(state, owner, 8, 5) == {
        "power": "UNKNOWN", "owner_observations": [{"note": "on", "provenance": "OWNER_REPORTED"}], "entity_id": "media_player.tv",
        "media_state": "playing", "last_reported": 5, "status": "CURRENT"}
    assert views.media_state_view(state, owner, 20, 5)["status"] == "STALE"
    assert views.media_state_view(dict(state, state="unavailable"), [], 5, 5)["status"] == "UNKNOWN"
    assert views.media_state_view(None, [], 5, 5) == UNKNOWN_EMPTY
    assert state == {"state": "playing", "last_reported": 5, "entity_id": "media_player.tv"}


def test_python_recursion_limit_is_default():
    assert sys.getrecursionlimit() >= 1000


# ---------------------------------------------------------------- mutation pins
@pytest.mark.parametrize("obj", [(1.5,), {"a": (1, [2.0])}, ((float("inf"),),)])
def test_canonical_floats_inside_tuples_still_type_error(obj):
    with pytest.raises(TypeError):
        canonical.canonical_bytes(obj)


def test_sanitize_record_attribute_flags():
    flags: set[str] = set()
    identity.sanitize_record({"record_id": "r1", "attributes": None}, flags)
    assert flags == set()                                   # absent attributes are not a rejected field
    for attrs in ([1], "text", 5):
        flags = set()
        identity.sanitize_record({"record_id": "r1", "attributes": attrs}, flags)
        assert flags == {"FIELD_REJECTED"}, attrs
    flags = set()
    identity.sanitize_record({"record_id": "r1", "attributes": {"a": 1.5}}, flags)
    assert flags == {"FIELD_REJECTED"}                      # rejected inside the object, as before


def test_research_long_url_is_recorded_by_length_only_and_boundary_is_exact():
    from guppi.device_intelligence import research
    loc = "https://user:SECRETPW@" + "a:" * 40_000 + "x"
    run = Run({START: redirect(loc)})
    r = run.go()
    assert r.events[0]["url"] == f"<URL of {len(loc)} characters not recorded>"
    assert "SECRETPW" not in repr(r.events) and "a:a:a" not in repr(r.events)
    limit = research._MAX_RECORDED_URL
    exact = "https://docs.vendor-a.test/manuals/" + "p" * (limit - len("https://docs.vendor-a.test/manuals/"))
    assert len(exact) == limit
    assert research._recorded_url(exact) == exact            # exactly at the limit: recorded (redacted) as before
    assert research._recorded_url(exact + "p") == f"<URL of {limit + 1} characters not recorded>"
    assert research._recorded_url("https://u:SECRETPW@h/x") == "https://REDACTED@h/x"


def test_view_float_times_are_judged_as_before():
    state = {"state": "playing", "last_reported": 5}
    assert views.media_state_view(state, [], 8.5, 5)["status"] == "CURRENT"
    assert views.media_state_view(state, [], 8, 2.5)["status"] == "STALE"
    assert views.media_state_view(state, [], 8.5, 2.5)["status"] == "STALE"


def test_view_boolean_now_or_ttl_is_not_a_time():
    state = {"state": "playing", "last_reported": 0}
    assert views.media_state_view(state, [], True, 5)["status"] == "UNKNOWN"
    assert views.media_state_view(state, [], 0, True)["status"] == "UNKNOWN"


# ---------------------------------------------------------------- v2: URLs longer than the recording limit are refused before fetching
PREFIX = "https://docs.vendor-a.test/manuals/"


def long_url(fill, n=5000):
    u = PREFIX + fill * (n - len(PREFIX))
    assert len(u) == n
    return u


def missing(host="docs.vendor-a.test"):
    return {"status": 404, "tls": {**TLS, "cert_names": [host]}}


def requested(run):
    return [u for _, u in run.transport.requests]


def test_two_long_equal_length_urls_with_different_bodies_are_refused_unfetched():
    a, b = long_url("a"), long_url("b")
    run = Run({START: ok(f"see {a} and {b}"), a: ok("body-a"), b: ok("body-b")})
    r = run.go()
    assert requested(run) == [START]
    assert [s.url for s in r.snapshots] == [START]
    assert run.researcher.store.changes() == []
    refused = [e for e in r.events if e.get("reason") == "URL_TOO_LONG"]
    assert len(refused) == 2 and all(e["event"] == "REFUSED" for e in refused)
    assert sorted(e["url"] for e in refused) == [f"<URL of {len(a)} characters not recorded>"] * 2


def test_two_long_equal_length_urls_with_same_body_are_refused_unfetched():
    a, b = long_url("a"), long_url("b")
    run = Run({START: ok(f"see {a} and {b}"), a: ok("same"), b: ok("same")})
    r = run.go()
    assert requested(run) == [START]
    assert len(r.snapshots) == 1 and len(run.researcher.store.all()) == 1
    assert [e.get("reason") for e in r.events].count("URL_TOO_LONG") == 2


def test_long_url_404_does_not_flag_another_long_document_unavailable():
    a, b = long_url("a"), long_url("b")
    run = Run({START: ok(f"see {a} and {b}"), a: ok("body-a"), b: missing()})
    r = run.go()
    assert requested(run) == [START]
    assert not [e for e in r.events if e["event"] == "SOURCE_UNAVAILABLE"]
    unavailable = [e["url"] for e in r.events if e["event"] == "SOURCE_UNAVAILABLE"]
    assert not [s for s in r.snapshots if s.url in unavailable]
    assert [e.get("reason") for e in r.events].count("URL_TOO_LONG") == 2


def test_long_start_url_is_refused_before_fetching():
    start = long_url("s")
    registry = {"policy_version": "t", "sources": [{**REGD["sources"][0], "query_template": start}]}
    reg = netpolicy.SourceRegistry.from_dict(registry)
    proxy = netpolicy.ProxyPolicy(reg, lambda h: {"cnames": [], "addresses": [PUB]})
    transport = ReplayTransport({"responses": {start: ok("x")}})
    r = Researcher(reg, proxy, transport, lambda: NOW, QuarantineArea()).research("S", TOKENS)
    assert transport.requests == [] and r.snapshots == []
    assert events(r) == [("REFUSED", "URL_TOO_LONG")]
    assert r.events[0]["url"] == f"<URL of {len(start)} characters not recorded>"


def test_long_redirect_location_is_refused_without_fetching_it():
    a = long_url("a")
    run = Run({START: redirect(a), a: ok("x")})
    r = run.go()
    assert requested(run) == [START] and r.snapshots == []
    assert events(r) == [("REFUSED", "URL_TOO_LONG")]
    assert r.events[0]["url"] == f"<URL of {len(a)} characters not recorded>"


def test_url_length_boundary_4096_fetched_4097_refused():
    ok_url = long_url("p", 4096)
    long_ = long_url("q", 4097)
    run = Run({START: ok(f"see {ok_url} and {long_}"), ok_url: ok("fine"), long_: ok("no")})
    r = run.go()
    assert requested(run) == [START, ok_url]
    stored = [s.url for s in r.snapshots]
    assert stored == [START, ok_url]
    assert ("REFUSED", "URL_TOO_LONG") in events(r)
    from guppi.device_intelligence import research
    assert research._MAX_RECORDED_URL == 4096


def test_boundary_snapshot_url_with_credentials_is_redacted():
    # a 4096-character URL is still fetched only if approved; approved URLs carry no userinfo, so check redaction directly
    from guppi.device_intelligence import research
    u = "https://user:SECRETPW@docs.vendor-a.test/manuals/" + "p" * 10 + "?token=SECRETTOK"
    assert research._recorded_url(u) == "https://REDACTED@docs.vendor-a.test/manuals/" + "p" * 10 + "?token=REDACTED"
    exact = long_url("p", 4096)
    assert research._recorded_url(exact) == exact


def test_long_rejected_link_is_recorded_without_echoing_secrets():
    link = "https://user:SECRETPW@evil.test/manuals/" + "z" * 5000 + "?token=SECRETTOK"
    assert len(link) > 4096
    run = Run({START: ok("see " + link)})
    r = run.go()
    assert requested(run) == [START]
    blob = repr(r.events)
    assert "SECRETPW" not in blob and "SECRETTOK" not in blob and "zzzz" not in blob
    followed = [e for e in r.events if e["event"] == "LINK_NOT_FOLLOWED"]
    assert len(followed) == 1 and followed[0]["url"] == f"<URL of {len(link)} characters not recorded>"
