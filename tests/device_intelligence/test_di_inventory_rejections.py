"""Final narrow review of PR #15 (R6): inventory input that cannot be mapped must not disappear silently.  Written before the fix.

Rejections are counted by fixed reason codes only (no input text is echoed), reach the reconciliation and the Device Passport as
incompleteness, and change nothing about trust or authority.
"""
from __future__ import annotations

from guppi.device_intelligence import identity, inventory, pipeline
from guppi.device_intelligence import passport as pp

MAC = "02:00:00:00:00:01"
DEVICE = {"id": "tv", "config_entry": "ce_cast", "connections": [["mac", MAC]]}
LABEL = {"kind": "owner_label", "keys": {"mac": MAC}}


def admission(rec, seed="dev:tv"):
    sub = pipeline.subject_reconciliation(seed, rec)
    return pp.compose(sub.records, sub, [])["admission"]


def test_n1_an_unknown_owner_record_kind_is_counted_and_marks_the_passport_incomplete():
    rec = pipeline.discover({"devices": [DEVICE], "owner_records": [LABEL, {"kind": "owner-label", "keys": {"mac": MAC}}]})
    assert rec.input_rejected == {"owner_records:UNKNOWN_KIND": 1}
    adm = admission(rec)
    assert adm["complete"] is False and adm["input_rejected"] == {"owner_records:UNKNOWN_KIND": 1}
    assert "owner-label" not in repr(adm)                                   # reason codes only, no input text


def test_n2_malformed_entries_and_sections_are_counted():
    export = {"devices": [DEVICE, "x", 5], "discovered": [None], "owner_records": [LABEL, "s"], "router_leases": [3],
              "announcements": ["a"], "states": [], "mystery": {"secret": "hunter2"}}
    rec = pipeline.discover(export)
    assert rec.input_rejected == {"devices:ENTRY_NOT_AN_OBJECT": 2, "discovered:ENTRY_NOT_AN_OBJECT": 1,
                                  "owner_records:ENTRY_NOT_AN_OBJECT": 1, "router_leases:ENTRY_NOT_AN_OBJECT": 1,
                                  "announcements:ENTRY_NOT_AN_OBJECT": 1, "export:SECTION_IGNORED": 1}
    assert "hunter2" not in repr(rec.input_rejected) and "mystery" not in repr(rec.input_rejected)
    rec = pipeline.discover({"devices": {"tv": DEVICE}, "owner_records": [LABEL]})
    assert rec.input_rejected == {"devices:NOT_A_LIST": 1}
    records, rejected = inventory.load_ha_export_with_report(["not", "an", "object"])
    assert records == [] and rejected == {"export:NOT_AN_OBJECT": 1}


def test_n3_an_unsupported_announcement_channel_is_counted():
    rec = pipeline.discover({"devices": [DEVICE], "owner_records": [LABEL],
                             "announcements": [{"channel": "upnp", "keys": {"mac": MAC}}, {"channel": "mdns", "keys": {"mac": MAC}},
                                               {"keys": {"mac": MAC}}]})
    assert rec.input_rejected == {"announcements:UNSUPPORTED_CHANNEL": 2}
    assert [r["channel"] for r in rec.records].count("mdns") == 1


def test_n4_an_unresolved_owner_derivation_is_kept_counted_and_never_independent():
    # before the fix the derivation was silently dropped and the record became an independent root (it corroborated the device)
    for src in ("owner:9", "mdns:0", 7):
        export = {"devices": [DEVICE], "owner_records": [{"kind": "owner_observation", "derived_from": src, "keys": {"mac": MAC}}]}
        rec = pipeline.discover(export)
        assert rec.input_rejected == {"owner_records:DERIVATION_UNRESOLVED": 1}
        assert "owner:0" in {r["record_id"] for r in rec.records}           # kept, not dropped
        assert "DERIVATION_UNRESOLVED" in rec.flags["owner:0"]
        assert rec.pairs.get(frozenset(("dev:tv", "owner:0"))) != "CORROBORATED"


def test_n5_a_resolved_owner_derivation_still_works_and_a_clean_export_is_complete():
    export = {"devices": [DEVICE], "owner_records": [LABEL, {"kind": "owner_observation", "derived_from": "owner:0", "keys": {"mac": MAC}}],
              "router_leases": [{"mac": MAC}], "states": [], "entities": [], "export_version": 1, "_note": "x"}
    rec = pipeline.discover(export)
    assert rec.input_rejected == {}
    assert rec.pairs[frozenset(("dev:tv", "owner:0"))] == "CORROBORATED"
    assert rec.pairs[frozenset(("owner:0", "owner:1"))] == "SAME_ROOT_ONLY"
    adm = admission(rec)
    assert adm["complete"] is True and adm["input_rejected"] == {}


def test_n6_untrusted_skipping_also_marks_the_passport_incomplete():
    flood = [{"id": f"q{i}", "config_entry": "mqtt"} for i in range(identity.MAX_UNTRUSTED_RECORDS + 1)]
    rec = pipeline.discover({"devices": flood + [DEVICE], "owner_records": [LABEL]})
    assert rec.input_rejected == {} and rec.skipped
    assert admission(rec)["complete"] is False


def test_n7_rejections_change_no_trust_and_lease_fields_ignored_are_counted():
    # a near-miss owner kind is not trusted, and nothing in the report grants or implies authority
    rec = pipeline.discover({"devices": [DEVICE], "owner_records": [{"kind": "owner_label ", "keys": {"mac": MAC}}],
                             "router_leases": [{"mac": MAC, "hostname": "tv", "vendor": "x", "lease_secret": "s"}]})
    assert rec.input_rejected == {"owner_records:UNKNOWN_KIND": 1, "router_leases:FIELD_IGNORED": 2}
    assert not any(r["channel"] in identity.TRUSTED_CHANNELS for r in rec.records)
    assert "dev:tv" in {r["record_id"] for r in rec.records} and "CORROBORATED" not in rec.pairs.values()
    assert set(rec.input_rejected) <= inventory.REJECTION_CODES


# ---------------------------------------------------------------- remaining R6 edge case (O1 to O4), written before the fix
def _owner_ids(rec):
    return {r["record_id"] for r in rec.records if r["record_id"].startswith("owner:")}


def _never_independent(rec, rid):
    assert "DERIVATION_UNRESOLVED" in rec.flags[rid]
    assert not any(s == "CORROBORATED" for p, s in rec.pairs.items() if rid in p)


def test_o1_an_owner_record_deriving_from_itself():
    rec = pipeline.discover({"devices": [DEVICE], "owner_records": [{"kind": "owner_observation", "derived_from": "owner:0",
                                                                    "keys": {"mac": MAC}}]})
    assert "owner:0" in _owner_ids(rec)                                     # kept, not discarded as MALFORMED
    _never_independent(rec, "owner:0")
    assert rec.input_rejected == {"owner_records:DERIVATION_UNRESOLVED": 1}
    assert admission(rec)["complete"] is False


def test_o2_two_owner_records_deriving_from_each_other():
    rec = pipeline.discover({"devices": [DEVICE], "owner_records": [
        {"kind": "owner_label", "derived_from": "owner:1", "keys": {"mac": MAC}},
        {"kind": "owner_observation", "derived_from": "owner:0", "keys": {"mac": MAC}}]})
    assert _owner_ids(rec) == {"owner:0", "owner:1"}
    _never_independent(rec, "owner:0")
    _never_independent(rec, "owner:1")
    assert rec.input_rejected == {"owner_records:DERIVATION_UNRESOLVED": 2}
    assert admission(rec)["complete"] is False


def test_o3_a_valid_owner_record_deriving_from_a_rejected_owner_entry():
    for bad in ({"kind": "owner-label", "keys": {"mac": MAC}}, "not an object"):
        rec = pipeline.discover({"devices": [DEVICE], "owner_records": [
            bad, {"kind": "owner_observation", "derived_from": "owner:0", "keys": {"mac": MAC}}]})
        assert _owner_ids(rec) == {"owner:1"}
        _never_independent(rec, "owner:1")
        assert rec.input_rejected.get("owner_records:DERIVATION_UNRESOLVED") == 1
        assert admission(rec)["complete"] is False


def test_o3b_a_chain_through_an_unresolved_owner_record_is_not_independent_either():
    rec = pipeline.discover({"devices": [DEVICE], "owner_records": [
        {"kind": "owner_label", "derived_from": "owner:9", "keys": {"mac": MAC}},
        {"kind": "owner_observation", "derived_from": "owner:0", "keys": {"mac": MAC}}]})
    assert _owner_ids(rec) == {"owner:0", "owner:1"}
    assert not any(s == "CORROBORATED" for p, s in rec.pairs.items() if "owner:1" in p)


def test_o4_a_record_discarded_in_reconciliation_is_never_silent():
    # safety net: a record the loader passes on but reconciliation drops as MALFORMED (here a non-string config entry)
    rec = pipeline.discover({"devices": [DEVICE, {"id": "x", "config_entry": ["ce"]}], "owner_records": [LABEL]})
    assert "dev:x" not in {r["record_id"] for r in rec.records}
    assert rec.skipped.get("malformed_records") == 1
    assert admission(rec)["complete"] is False
