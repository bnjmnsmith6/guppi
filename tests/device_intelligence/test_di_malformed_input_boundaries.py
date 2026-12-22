"""Malformed input at three Device Intelligence boundaries must not crash (offline, synthetic data only).

* ``inventory.load_states`` follows its sibling ``load_ha_export_with_report``: input it cannot map is skipped, never raised on.
* ``netpolicy.SourceRegistry.from_dict`` follows its own ``__init__``: an unusable registry is refused with ``ValueError``.
* ``outbound.outbound_tokens`` / ``fill_template`` follow DI-0-SPEC section 5: anything that is not an allowed token is dropped, and a
  template that cannot be filled gives ``None`` (the researcher records ``SKIPPED`` / ``MISSING_TOKEN``).
"""
from __future__ import annotations

import pytest

from guppi.device_intelligence import inventory, netpolicy, outbound

NOT_OBJECTS = [None, True, 5, 1.5, "str", b"b", [], [1], (1,), object()]
UNHASHABLE_IDS = [[], [1], {}, {"a": 1}, {1, 2}]


# ------------------------------------------------------------------ inventory.load_states
@pytest.mark.parametrize("export", NOT_OBJECTS)
def test_load_states_non_object_export_gives_no_states(export):
    assert inventory.load_states(export) == {}


@pytest.mark.parametrize("states", [True, 5, 1.5, object()])
def test_load_states_non_iterable_states_gives_no_states(states):
    assert inventory.load_states({"states": states}) == {}


@pytest.mark.parametrize("eid", UNHASHABLE_IDS)
def test_load_states_unhashable_entity_id_is_skipped(eid):
    export = {"states": [{"entity_id": eid, "state": "playing"}, {"entity_id": "media_player.example_tv", "state": "playing"}]}
    assert inventory.load_states(export) == {"media_player.example_tv": {"entity_id": "media_player.example_tv", "state": "playing"}}


def test_load_states_keeps_existing_behaviour_for_well_formed_and_skipped_input():
    a = {"entity_id": "media_player.a", "state": "playing"}
    b = {"entity_id": "media_player.b", "state": "idle"}
    assert inventory.load_states({"states": [a, "x", None, {"state": "on"}, b]}) == {"media_player.a": a, "media_player.b": b}
    assert inventory.load_states({}) == {}
    assert inventory.load_states({"states": None}) == {}
    assert inventory.load_states({"states": []}) == {}
    assert inventory.load_states({"states": "str"}) == {}
    assert inventory.load_states({"states": {"media_player.a": a}}) == {}          # a mapping iterates its (string) keys
    assert inventory.load_states({"states": (a,)}) == {"media_player.a": a}         # any other iterable is still read
    assert inventory.load_states({"states": [{}]}) == {} 
    assert inventory.load_states({"states": [{"entity_id": None}]}) == {None: {"entity_id": None}}   # hashable non-string ids unchanged
    out = inventory.load_states({"states": [a]})
    out["media_player.a"]["state"] = "changed"
    assert a["state"] == "playing"                                                   # copies, never aliases


# ------------------------------------------------------------------ netpolicy.SourceRegistry.from_dict
GOOD = {"source_id": "s", "host": "Docs.Vendor-A.Test", "path_prefixes": ["/manuals/"]}


def registry(*sources, **top):
    return netpolicy.SourceRegistry.from_dict(dict(top, sources=list(sources)))


@pytest.mark.parametrize("d", NOT_OBJECTS)
def test_from_dict_non_object_registry_is_refused(d):
    with pytest.raises(ValueError):
        netpolicy.SourceRegistry.from_dict(d)


@pytest.mark.parametrize("sources", [None, True, 5, 1.5, "str", b"b", {"a": 1}, object()])
def test_from_dict_sources_that_are_not_a_list_are_refused(sources):
    with pytest.raises(ValueError):
        netpolicy.SourceRegistry.from_dict({"sources": sources})


@pytest.mark.parametrize("entry", NOT_OBJECTS + [{}, {"a": 1}, {"source_id": "s"}, {"host": "docs.vendor-a.test"}])
def test_from_dict_source_entry_that_is_not_an_object_or_lacks_required_fields_is_refused(entry):
    with pytest.raises(ValueError):
        netpolicy.SourceRegistry.from_dict({"sources": [GOOD, entry]})


@pytest.mark.parametrize("host", [None, True, 5, 1.5, [], {}, (1,), object()])
def test_from_dict_non_string_host_is_refused(host):
    with pytest.raises(ValueError):
        registry(dict(GOOD, host=host))


@pytest.mark.parametrize("field", ["path_prefixes", "content_types"])
@pytest.mark.parametrize("value", [None, True, 5, 1.5, object()])
def test_from_dict_non_iterable_prefixes_or_content_types_are_refused(field, value):
    with pytest.raises(ValueError):
        registry(dict(GOOD, **{field: value}))


@pytest.mark.parametrize("field", ["max_bytes", "max_pages", "max_depth", "max_attempts"])
@pytest.mark.parametrize("value", [None, "abc", "", b"b", [], [1], {}, (1,), object(), float("nan"), float("inf"), float("-inf")])
def test_from_dict_limits_that_are_not_integers_are_refused(field, value):
    with pytest.raises(ValueError, match="^source limits must be integers"$):
        registry(dict(GOOD, **{field: value}))


def test_from_dict_unknown_tier_keeps_its_existing_error():
    with pytest.raises(ValueError, match="unknown tier"):
        registry(dict(GOOD, tier="T9"))


def test_from_dict_keeps_existing_behaviour_for_accepted_input():
    assert netpolicy.SourceRegistry.from_dict({}).sources == ()
    assert netpolicy.SourceRegistry.from_dict({"sources": []}).policy_version == "unversioned"
    assert netpolicy.SourceRegistry.from_dict({"sources": {}}).sources == ()          # an empty mapping iterates nothing, as before
    assert netpolicy.SourceRegistry.from_dict({"sources": (GOOD,)}).sources[0].host == "docs.vendor-a.test"
    (s,) = registry(GOOD, policy_version="v1").sources
    assert s == netpolicy.Source("s", "docs.vendor-a.test", ("/manuals/",), "T4", ("text/plain",), 200_000, 1, 0, "", 10, False)
    (s,) = registry(dict(GOOD, tier="T1", content_types=["text/html"], max_bytes="12", max_pages=True, max_depth=1.5,
                         max_attempts="3", query_template="https://docs.vendor-a.test/{model}", allow_query=True)).sources
    assert (s.tier, s.content_types, s.max_bytes, s.max_pages, s.max_depth, s.max_attempts, s.allow_query) == \
        ("T1", ("text/html",), 12, 1, 1, 3, True)
    assert s.query_template == "https://docs.vendor-a.test/{model}"
    assert registry(dict(GOOD, allow_query=1)).sources[0].allow_query is False
    assert registry(dict(GOOD, path_prefixes="ab")).sources[0].path_prefixes == ("a", "b")   # iterable strings kept as before
    assert registry(dict(GOOD, host=b"Docs.Test")).sources[0].host == b"docs.test"           # bytes host kept as before
    assert netpolicy.SourceRegistry.from_dict({"sources": [], "policy_version": 3}).policy_version == 3
    reg = registry(GOOD)
    assert netpolicy.check_url("https://docs.vendor-a.test/manuals/x", reg) == "ALLOW"


# ------------------------------------------------------------------ outbound.outbound_tokens
@pytest.mark.parametrize("record", NOT_OBJECTS + [{}])
def test_outbound_tokens_non_object_record_gives_no_tokens(record):
    assert outbound.outbound_tokens(record) == {}


@pytest.mark.parametrize("keys", [True, 5, 1.5, "str", b"b", [1], (1,), object()])
def test_outbound_tokens_non_object_keys_gives_no_tokens(keys):
    assert outbound.outbound_tokens({"keys": keys, "sw_version": "1.2"}) == {"firmware": "1.2"}


def test_outbound_tokens_keeps_existing_behaviour():
    outbound.DROPPED.clear()
    rec = {"keys": {"manufacturer": "Vendor-A", "model": "TV Pro", "serial": "SYN1"}, "sw_version": "1.2.3"}
    assert outbound.outbound_tokens(rec) == {"manufacturer": "vendor-a", "model": "tv pro", "firmware": "1.2.3"}
    assert outbound.outbound_tokens({"keys": None}) == {}
    assert outbound.outbound_tokens({"keys": []}) == {}
    assert outbound.outbound_tokens({"keys": {"model": "bad/model"}, "sw_version": 5}) == {}
    assert [d["field"] for d in outbound.DROPPED] == ["model", "firmware"]
    outbound.DROPPED.clear()


# ------------------------------------------------------------------ outbound.fill_template
@pytest.mark.parametrize("template", [None, True, 5, b"https://a/{model}", [], {}, (1,), object()])
def test_fill_template_non_string_template_gives_none(template):
    assert outbound.fill_template(template, {"model": "x"}) is None


@pytest.mark.parametrize("tokens", [None, True, 5, 1.5, "the model", b"model", object()])
def test_fill_template_non_object_tokens_gives_none(tokens):
    assert outbound.fill_template("https://a/{model}", tokens) is None


@pytest.mark.parametrize("value", [None, True, 5, 1.5, [], [1], {}, (1,), object()])
def test_fill_template_non_string_token_value_gives_none(value):
    assert outbound.fill_template("https://a/{model}", {"model": value}) is None


def test_fill_template_keeps_existing_behaviour():
    assert outbound.fill_template("https://a/{manufacturer}/{model}", {"manufacturer": "a b", "model": "x/y"}) == "https://a/a%20b/x%2Fy"
    assert outbound.fill_template("https://a/{model}", {}) is None
    assert outbound.fill_template("https://a/{other}", {"model": "x"}) is None
    assert outbound.fill_template("https://a/static", {}) == "https://a/static"
    assert outbound.fill_template("https://a/{model}", []) is None                    # a list has no token names, as before
    assert outbound.fill_template("https://a/{model}", {"model": b"x"}) == "https://a/x"   # bytes token kept as before
    class Tokens(dict):
        pass
    assert outbound.fill_template("https://a/{model}", Tokens(model="x")) == "https://a/x"


def test_load_states_falsy_but_iterable_states_stay_empty_as_before():
    # pins the kept "or []": a falsy container is treated as no states, exactly as on the previous version
    class FalsyList(list):
        def __bool__(self):
            return False
    assert inventory.load_states({"states": FalsyList([{"entity_id": "media_player.a", "state": "playing"}])}) == {}
