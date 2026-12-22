"""Wave 13: malformed-input boundaries of passport.verify_passport_chain and extract.accepted_claims.

Offline and synthetic only.  Red on main f7d3ea7: verify_passport_chain raised instead of reporting a version that cannot be
canonical JSON (DI-0-SPEC 2: a passport version is canonical JSON, integers only, no floats), and accepted_claims raised on a
non-list ``items`` that validate_extractor_output already treats as no items.
"""
from __future__ import annotations

import copy
import json

import pytest

from guppi.device_intelligence import extract
from guppi.device_intelligence import passport as pp
from guppi.device_intelligence.snapshots import Snapshot

# ------------------------------------------------------------------ helpers


def chain(n: int = 3) -> list[dict]:
    out: list[dict] = []
    prev = None
    for i in range(1, n + 1):
        v = pp.make_version("pp-S", i, prev, {"note": f"v{i}", "list": [1, "two", None, True]})
        out.append(v)
        prev = v["content_hash"]
    return out


def snap(body: bytes = b"Capability: OBSERVE power\nCapability: CONTROL media_pause\n") -> Snapshot:
    return Snapshot.create(url="https://docs.example.test/m", source_id="src", tier="T1", body=body, content_type="text/plain",
                           retrieved_at=1, policy_version="p1")


GOOD_ITEM = {"kind": "capability", "value": "OBSERVE power", "span": "Capability: OBSERVE power"}

# ------------------------------------------------------------------ verify_passport_chain: pins of existing behaviour


def test_valid_chain_verifies():
    assert pp.verify_passport_chain(chain()) is None
    assert pp.verify_passport_chain([]) is None
    assert pp.verify_passport_chain(tuple(chain())) is None


def test_edited_section_is_reported():
    c = chain()
    c[1]["sections"]["note"] = "edited"
    assert pp.verify_passport_chain(c) == 2


def test_broken_link_is_reported():
    c = chain()
    c[2]["prev_hash"] = "0" * 64
    assert pp.verify_passport_chain(c) == 3


def test_non_dict_entry_reports_position():
    c = chain()
    c[1] = "not a version"
    assert pp.verify_passport_chain(c) == 2
    assert pp.verify_passport_chain(["x", "y"]) == 1


def test_wrong_version_number_reports_stored_number_when_int():
    c = chain()
    c[1]["version"] = 7
    assert pp.verify_passport_chain(c) == 7
    c = chain()
    c[1]["version"] = "2"
    assert pp.verify_passport_chain(c) == 2


def test_json_roundtrip_chain_verifies():
    assert pp.verify_passport_chain(json.loads(json.dumps(chain()))) is None


# ------------------------------------------------------------------ verify_passport_chain: versions that cannot be canonical JSON


def _with(index: int, **changes) -> list[dict]:
    c = chain()
    c[index] = dict(c[index], **changes)
    return c


NON_CANONICAL = {
    "float_in_sections": {"sections": {"note": 1.5}},
    "nan_in_sections": {"sections": {"note": float("nan")}},
    "inf_nested": {"sections": {"a": {"b": [1, float("inf")]}}},
    "bytes_value": {"sections": {"note": b"x"}},
    "set_value": {"sections": {"note": {1, 2}}},
    "object_value": {"sections": {"note": object()}},
    "int_key": {"sections": {1: "x"}},
    "nested_tuple_key": {"sections": {"a": [{"b": {("c",): 1}}]}},
    "lone_surrogate_value": {"sections": {"note": "\ud800"}},
    "lone_surrogate_key": {"sections": {"\ud800": 1}},
    "float_extra_field": {"extra": 0.5},
}


@pytest.mark.parametrize("name", sorted(NON_CANONICAL))
@pytest.mark.parametrize("index", [0, 2])
def test_non_canonical_version_is_reported_not_raised(name, index):
    c = _with(index, **NON_CANONICAL[name])
    assert pp.verify_passport_chain(c) == index + 1


def test_non_canonical_first_failure_wins():
    c = chain()
    c[0]["sections"]["note"] = "edited"          # hash mismatch at 1
    c[2] = dict(c[2], sections={"f": 1.5})       # non-canonical later
    assert pp.verify_passport_chain(c) == 1


def test_non_canonical_earlier_ok_later_bad():
    c = chain()
    c[2] = dict(c[2], sections={"f": 1.5})
    assert pp.verify_passport_chain(c) == 3


def test_cyclic_version_is_reported_not_raised():
    cyc: dict = {}
    cyc["self"] = cyc
    assert pp.verify_passport_chain(_with(1, sections=cyc)) == 2
    lst: list = []
    lst.append(lst)
    assert pp.verify_passport_chain(_with(0, sections={"l": lst})) == 1


def test_deeply_nested_version_is_reported_not_raised():
    d: dict = {}
    cur = d
    for _ in range(100_000):
        cur["a"] = {}
        cur = cur["a"]
    assert pp.verify_passport_chain(_with(2, sections=d)) == 3


def test_non_iterable_versions_reported_not_raised():
    for bad in (None, 5, 1.5, True, object()):
        assert pp.verify_passport_chain(bad) == 1


def test_verification_does_not_mutate_input():
    c = _with(1, sections={"f": 1.5})
    before = copy.deepcopy(c)
    try:
        pp.verify_passport_chain(c)
    except Exception:
        pass
    assert c[0] == before[0] and c[1]["sections"] == {"f": 1.5} and c[2] == before[2]


# ------------------------------------------------------------------ accepted_claims: pins of existing behaviour


def test_accepted_claims_returns_accepted_items_only():
    s = snap()
    items = [GOOD_ITEM, {"kind": "capability", "value": "x", "span": "not in body"}, {"kind": "bogus", "value": "x", "span": "Capability"}]
    out = extract.accepted_claims(s, items)
    assert [c["value"] for c in out] == ["OBSERVE power"]
    assert out[0]["tier"] == "T1" and out[0]["snapshot_id"] == s.snapshot_id
    assert extract.accepted_claims(s, []) == []


def test_accepted_claims_list_subclass():
    class L(list):
        pass
    assert len(extract.accepted_claims(snap(), L([GOOD_ITEM]))) == 1


def test_accepted_claims_iterable_non_list_yields_nothing():
    # validate_extractor_output judges a non-list as no items, so nothing is accepted
    for items in ("abc", b"abc", (GOOD_ITEM,), {"kind": "capability"}, (x for x in [GOOD_ITEM])):
        assert extract.validate_extractor_output(snap(), items) == []
        assert extract.accepted_claims(snap(), items) == []


# ------------------------------------------------------------------ accepted_claims: non-iterable non-list items


class _NoIter:
    pass


@pytest.mark.parametrize("items", [None, 5, 1.5, True, _NoIter()])
def test_accepted_claims_non_iterable_items_yield_nothing(items):
    assert extract.validate_extractor_output(snap(), items) == []
    assert extract.accepted_claims(snap(), items) == []


# ------------------------------------------------------------------ mutation-kill pins (existing behaviour)


def _rehashed(v: dict, **changes) -> dict:
    v = dict(v, **changes)
    v["content_hash"] = pp.content_hash(v)
    return v


def test_renumbered_and_rehashed_version_is_reported():
    c = chain()
    assert pp.verify_passport_chain([c[0], _rehashed(c[1], version=5), c[2]]) == 5


def test_relinked_and_rehashed_version_is_reported():
    c = chain()
    assert pp.verify_passport_chain([c[0], _rehashed(c[1], prev_hash="0" * 64), c[2]]) == 2


def test_missing_version_reports_position():
    c = chain()
    m = dict(c[1])
    del m["version"]
    assert pp.verify_passport_chain([c[0], m, c[2]]) == 2


def test_mismatch_reports_stored_int_version_not_position():
    c = chain()
    c[1] = dict(c[1], version=7)       # stored 7 at position 2, hash no longer matches
    assert pp.verify_passport_chain(c) == 7
    c = chain()
    c[1] = dict(c[1], version=7, sections={"f": 1.5})
    assert pp.verify_passport_chain(c) == 7


def test_bool_version_behaviour_unchanged():
    # pre-existing: True == 1, so a bool version is reported as stored (True), not as the position
    c = chain()
    assert pp.verify_passport_chain([dict(c[0], version=True)]) is True
