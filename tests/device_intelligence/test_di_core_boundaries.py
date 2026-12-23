"""Wave 24: subclass-spoofing boundaries in DI extract, inventory and passport chain verification.

Offline and synthetic only.  A ``str`` or ``int`` subclass can override ``__eq__``/``__ne__``, so any boundary that compares a
caller-supplied value with plain ``==``, ``!=`` or ``in`` can be made to answer whatever the subclass wants.  These tests pin that
each boundary decides on the value's actual characters or number.
"""
from __future__ import annotations

import pytest

from guppi.device_intelligence import extract
from guppi.device_intelligence import inventory as inv
from guppi.device_intelligence import passport as pp
from guppi.device_intelligence.snapshots import Snapshot


class AlwaysEqStr(str):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = str.__hash__


class NeverEqStr(str):
    def __eq__(self, other):
        return False

    def __ne__(self, other):
        return True

    __hash__ = str.__hash__


class AlwaysEqInt(int):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = int.__hash__


class NeverEqInt(int):
    def __eq__(self, other):
        return False

    def __ne__(self, other):
        return True

    __hash__ = int.__hash__


def snap(body: bytes = b"Capability: OBSERVE power\nCapability: CONTROL media_pause\n") -> Snapshot:
    return Snapshot.create(url="https://docs.example.test/m", source_id="src", tier="T1", body=body, content_type="text/plain",
                           retrieved_at=1, policy_version="p1")


def chain(n: int = 3) -> list[dict]:
    out: list[dict] = []
    prev = None
    for i in range(1, n + 1):
        v = pp.make_version("pp-S", i, prev, {"note": f"v{i}"})
        out.append(v)
        prev = v["content_hash"]
    return out


SPAN = "Capability: OBSERVE power"


# ------------------------------------------------------------------ extract: closed kind table
@pytest.mark.parametrize("kind", ["bogus", "", "CAPABILITY", "capability "])
def test_validate_rejects_kind_subclass_that_claims_equality(kind):
    item = {"kind": AlwaysEqStr(kind), "value": "OBSERVE power", "span": SPAN}
    assert extract.validate_extractor_output(snap(), [item]) == ["BAD_KIND"]


def test_validate_plain_bad_kind_still_rejected():
    assert extract.validate_extractor_output(snap(), [{"kind": "bogus", "value": "OBSERVE power", "span": SPAN}]) == ["BAD_KIND"]


@pytest.mark.parametrize("kind", extract.KINDS)
def test_validate_accepts_kind_subclass_with_listed_content(kind):
    # the decision follows the characters, not the subclass: a listed kind stays accepted even if it denies equality
    item = {"kind": NeverEqStr(kind), "value": "OBSERVE power", "span": SPAN}
    assert extract.validate_extractor_output(snap(), [item]) == ["ACCEPTED"]


@pytest.mark.parametrize("kind", extract.KINDS)
def test_validate_plain_kinds_accepted(kind):
    assert extract.validate_extractor_output(snap(), [{"kind": kind, "value": "OBSERVE power", "span": SPAN}]) == ["ACCEPTED"]


def test_validate_non_string_kind_is_bad_kind():
    assert extract.validate_extractor_output(snap(), [{"kind": 1, "value": "x", "span": SPAN}]) == ["BAD_KIND"]
    assert extract.validate_extractor_output(snap(), [{"kind": None, "value": "x", "span": SPAN}]) == ["BAD_KIND"]


def test_accepted_claims_drop_kind_subclass_claiming_equality():
    items = [{"kind": AlwaysEqStr("bogus"), "value": "OBSERVE power", "span": SPAN},
             {"kind": "capability", "value": "CONTROL media_pause", "span": "Capability: CONTROL media_pause"}]
    got = extract.accepted_claims(snap(), items)
    assert [c["kind"] for c in got] == ["capability"]


def test_applicability_ignores_kind_subclass_claiming_equality():
    claims = [{"kind": AlwaysEqStr("capability"), "value": "1.0"}, {"kind": "applies_firmware", "value": "2.0"}]
    assert extract.applicability(claims) == "2.0"


def test_applicability_counts_firmware_kind_subclass_denying_equality():
    claims = [{"kind": NeverEqStr("applies_firmware"), "value": "1.0"}, {"kind": "applies_firmware", "value": "2.0"}]
    assert extract.applicability(claims) == "conflicting"


def test_applicability_plain_behaviour_unchanged():
    assert extract.applicability([]) == "unstated"
    assert extract.applicability([{"kind": "capability", "value": "1.0"}]) == "unstated"
    assert extract.applicability([{"kind": "applies_firmware", "value": "2.0"}]) == "2.0"
    assert extract.applicability([{"kind": "applies_firmware", "value": "2.0"},
                                  {"kind": "applies_firmware", "value": "3.0"}]) == "conflicting"


# ------------------------------------------------------------------ inventory: identity keys and closed channel/kind tables
def _device_keys(device: dict) -> dict:
    return inv.load_ha_export({"devices": [dict(device, id="a")]})[0]["keys"]


def test_identifier_domain_subclass_does_not_become_cast():
    assert "cast_uuid" not in _device_keys({"identifiers": [[AlwaysEqStr("evil"), "u1"]]})


def test_identifier_cast_subclass_denying_equality_is_still_cast():
    assert _device_keys({"identifiers": [[NeverEqStr("cast"), "u1"]]}).get("cast_uuid") == "u1"


def test_identifier_plain_domains_unchanged():
    assert _device_keys({"identifiers": [["cast", "u1"]]}) == {"cast_uuid": "u1", "ha_identifier": "cast:u1"}
    assert _device_keys({"identifiers": [["mqtt", "u1"]]}) == {"ha_identifier": "mqtt:u1"}


def test_connection_type_subclass_does_not_become_mac():
    assert "mac" not in _device_keys({"connections": [[AlwaysEqStr("bluetooth"), "m1"]]})


def test_connection_mac_subclass_denying_equality_is_still_mac():
    assert _device_keys({"connections": [[NeverEqStr("mac"), "m1"]]}).get("mac") == "m1"


def test_connection_plain_types_unchanged():
    assert _device_keys({"connections": [["mac", "m1"]]}) == {"mac": "m1"}
    assert _device_keys({"connections": [["bluetooth", "m1"]]}) == {}


@pytest.mark.parametrize("channel", ["evil", "owner_label", "router_lease", ""])
def test_announcement_channel_subclass_is_rejected_as_unsupported(channel):
    records, rejected = inv.load_ha_export_with_report({"announcements": [{"channel": AlwaysEqStr(channel), "keys": {}}]})
    assert records == []
    assert rejected == {"announcements:UNSUPPORTED_CHANNEL": 1}


@pytest.mark.parametrize("channel", ["mdns", "ssdp"])
def test_announcement_supported_channel_subclass_denying_equality_is_accepted(channel):
    records, rejected = inv.load_ha_export_with_report({"announcements": [{"channel": NeverEqStr(channel), "keys": {}}]})
    assert [r["record_id"] for r in records] == [f"{channel}:0"]
    assert rejected == {}


def test_announcement_plain_channels_unchanged():
    records, rejected = inv.load_ha_export_with_report(
        {"announcements": [{"channel": "mdns"}, {"channel": "ssdp"}, {"channel": "evil"}, {"channel": None}]})
    assert [r["record_id"] for r in records] == ["mdns:0", "ssdp:1"]
    assert rejected == {"announcements:UNSUPPORTED_CHANNEL": 2}


@pytest.mark.parametrize("kind", ["evil", "", "owner"])
def test_owner_record_kind_subclass_is_rejected_as_unknown(kind):
    records, rejected = inv.load_ha_export_with_report({"owner_records": [{"kind": AlwaysEqStr(kind)}]})
    assert records == []
    assert rejected == {"owner_records:UNKNOWN_KIND": 1}


@pytest.mark.parametrize("kind", ["owner_label", "owner_observation", "purchase_record"])
def test_owner_record_known_kind_subclass_denying_equality_is_accepted(kind):
    records, rejected = inv.load_ha_export_with_report({"owner_records": [{"kind": NeverEqStr(kind)}]})
    assert [str.__str__(r["channel"]) for r in records] == [kind]
    assert rejected == {}


def test_owner_record_plain_kinds_unchanged():
    records, rejected = inv.load_ha_export_with_report(
        {"owner_records": [{"kind": "owner_label"}, {"kind": "evil"}, {}, {"kind": "purchase_record"}]})
    assert [r["record_id"] for r in records] == ["owner:0", "owner:3"]
    assert rejected == {"owner_records:UNKNOWN_KIND": 2}


def test_owner_derivation_subclass_denying_equality_still_resolves_by_content():
    records = inv.load_ha_export({"owner_records": [{"kind": "owner_label"},
                                                    {"kind": "owner_label", "derived_from": NeverEqStr("owner:0")}]})
    assert records[1]["derived_from"] == "owner:0"
    assert "derivation_unresolved" not in records[1]


def test_owner_derivation_plain_behaviour_unchanged():
    records, rejected = inv.load_ha_export_with_report(
        {"owner_records": [{"kind": "owner_label"}, {"kind": "owner_label", "derived_from": "owner:0"},
                           {"kind": "owner_label", "derived_from": "owner:9"},
                           {"kind": "owner_label", "derived_from": AlwaysEqStr("owner:9")}]})
    assert [r["derived_from"] for r in records] == [None, "owner:0", None, None]
    assert rejected == {"owner_records:DERIVATION_UNRESOLVED": 2}


# ------------------------------------------------------------------ passport chain verification
def test_chain_valid_verifies():
    assert pp.verify_passport_chain(chain()) is None


def test_tampered_content_hash_subclass_claiming_equality_is_reported():
    c = chain()
    c[1]["sections"] = {"note": "edited"}
    c[1]["content_hash"] = AlwaysEqStr(c[1]["content_hash"])
    assert pp.verify_passport_chain(c) == 2


def test_wrong_content_hash_subclass_claiming_equality_is_reported():
    c = chain()
    c[2]["content_hash"] = AlwaysEqStr("0" * 64)
    assert pp.verify_passport_chain(c) == 3


def test_broken_link_with_subclass_prev_hash_claiming_equality_is_reported():
    c = chain()
    c[2]["prev_hash"] = AlwaysEqStr("0" * 64)
    c[2]["content_hash"] = AlwaysEqStr(pp.content_hash(c[2]))
    assert pp.verify_passport_chain(c) == 3


def test_first_version_prev_hash_subclass_claiming_none_is_reported():
    c = chain()
    c[0]["prev_hash"] = AlwaysEqStr("anything")
    c[0]["content_hash"] = AlwaysEqStr(pp.content_hash(c[0]))
    assert pp.verify_passport_chain(c) == 1


def test_correct_hashes_as_subclass_denying_equality_still_verify():
    c = chain()
    for i, v in enumerate(c):
        v["content_hash"] = NeverEqStr(v["content_hash"])
        if i:
            v["prev_hash"] = NeverEqStr(v["prev_hash"])
    assert pp.verify_passport_chain(c) is None


def test_version_subclass_claiming_equality_with_wrong_number_is_reported():
    c = chain()
    c[1]["version"] = AlwaysEqInt(7)
    assert pp.verify_passport_chain(c) == 7


def test_version_subclass_with_correct_number_verifies():
    c = chain()
    c[1]["version"] = AlwaysEqInt(2)
    assert pp.verify_passport_chain(c) is None


def test_version_subclass_denying_equality_with_correct_number_verifies():
    c = chain()
    c[1]["version"] = NeverEqInt(2)
    assert pp.verify_passport_chain(c) is None


def test_bool_version_behaviour_unchanged():
    c = chain()
    assert pp.verify_passport_chain([dict(c[0], version=True)]) is True
    assert pp.verify_passport_chain([c[0], dict(c[1], version=True)]) is True   # True == 1, not position 2: reported as stored


def test_non_string_hash_is_reported():
    c = chain()
    c[1]["content_hash"] = 5
    assert pp.verify_passport_chain(c) == 2
    c = chain()
    c[1]["prev_hash"] = None
    assert pp.verify_passport_chain(c) == 2
