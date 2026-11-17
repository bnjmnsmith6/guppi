"""DI-1 / M1 (offline awareness), PR 1: the synthetic snapshot format `guppi.sim-ha-snapshot/1` (docs/integration/M1-AWARENESS-SPEC.md,
section 3).  Written before the implementation."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from fractions import Fraction

import pytest

from guppi.awareness import snapshot as sn
from m1_helpers import RECEIVED, base, device, encode, state, UUID_A, UUID_B


def refused(tree=None, payload=None, **kw) -> str:
    with pytest.raises(sn.SnapshotRefused) as e:
        if payload is not None:
            sn.decode(payload, **kw)
        else:
            sn.validate(tree, **kw)
    assert e.value.code in sn.REFUSAL_CODES
    return e.value.code


# --------------------------------------------------------------------------- the base fixture

def test_base_fixture_is_accepted_with_every_section_mapped():
    s = sn.decode(encode(base()), received_at=RECEIVED)
    assert s.snapshot_id == "s-0003" and s.exporter == "sim-exporter-a"
    assert s.captured_at == datetime(2026, 11, 1, 20, 9, 30, tzinfo=timezone.utc)
    assert [d["id"] for d in s.devices] == ["dev_tv_a"] and len(s.discovered) == 1
    assert [(e.entity_id, e.device_id, e.status) for e in s.entities] == [("media_player.tv_a", "dev_tv_a", "ATTACHED")]
    assert [st["state"] for st in s.states] == ["playing"]
    assert s.counts == {} and s.flags == frozenset()


def test_a_command_event_is_kept_as_a_command_record_never_as_a_state():
    s = sn.decode(encode(base()))
    assert s.commands == (sn.CommandRecord("call_service", "media_player", "media_player.tv_a", "2026-11-01T20:00:55+00:00"),)
    assert all(st["entity_id"] != "call_service" for st in s.states) and len(s.states) == 1


def test_owner_records_are_always_marked_owner_reported():
    t = base()
    t["owner_records"][0]["provenance"] = "DEVICE_MEASURED"            # a record cannot promote itself
    s = sn.validate(t)
    assert [r["provenance"] for r in s.owner_records] == ["OWNER_REPORTED"]


def test_inventory_export_hands_only_devices_and_discovered_to_device_intelligence():
    exp = sn.validate(base()).inventory_export()
    assert set(exp) == {"devices", "discovered"}
    assert exp["devices"][0]["id"] == "dev_tv_a" and exp["discovered"][0]["flow_id"] == "flow_r1"


def test_the_snapshot_is_a_copy_later_mutation_of_the_input_changes_nothing():
    t = base()
    s = sn.validate(t)
    t["states"][0]["state"] = "off"
    t["devices"][0]["name"] = "changed"
    assert s.states[0]["state"] == "playing" and s.devices[0]["name"] == "TV A"
    exp = s.inventory_export()
    exp["devices"][0]["name"] = "changed again"
    assert s.devices[0]["name"] == "TV A"


# --------------------------------------------------------------------------- whole-snapshot refusals

def test_not_an_object_is_refused():
    assert refused([]) == "snapshot:NOT_AN_OBJECT"
    assert refused(payload=b"[1, 2]") == "snapshot:NOT_AN_OBJECT"


@pytest.mark.parametrize("payload", [b"{", b"\xff\xfe", b'{"a": NaN}', b'{"format": 1, "format": 2}'])
def test_undecodable_or_ambiguous_json_is_refused(payload):
    assert refused(payload=payload) == "snapshot:DECODE_FAILED"


@pytest.mark.parametrize("fmt", ["guppi.sim-ha-snapshot/2", "", None, 1])
def test_unknown_format_is_refused(fmt):
    t = base()
    t["format"] = fmt
    assert refused(t) == "snapshot:FORMAT_UNKNOWN"


def test_missing_format_is_refused():
    t = base()
    del t["format"]
    assert refused(t) == "snapshot:FORMAT_UNKNOWN"


@pytest.mark.parametrize("marker", [False, "true", 1, None, "missing"])
def test_only_a_literal_true_synthetic_marker_is_accepted(marker):
    t = base()
    if marker == "missing":
        del t["synthetic"]
    else:
        t["synthetic"] = marker
    assert refused(t) == "snapshot:NOT_MARKED_SYNTHETIC"


@pytest.mark.parametrize("field,value", [("snapshot_id", None), ("snapshot_id", ""), ("snapshot_id", 7), ("captured_at", None)])
def test_required_fields(field, value):
    t = base()
    if value is None:
        del t[field]
    else:
        t[field] = value
    assert refused(t) == "snapshot:MISSING_FIELD"


def test_a_naive_capture_time_is_refused():
    t = base()
    t["captured_at"] = "2026-11-01T20:09:30"
    assert refused(t) == "snapshot:TIME_NAIVE"


@pytest.mark.parametrize("value", ["yesterday", 12345])
def test_an_unreadable_capture_time_is_refused(value):
    t = base()
    t["captured_at"] = value
    assert refused(t) == "snapshot:TIME_INVALID"


def test_more_than_2000_entries_in_a_section_refuses_the_whole_snapshot():
    t = base()
    t["states"] = [state(f"sensor.s{i}", "1") for i in range(2001)]
    assert refused(t) == "snapshot:TOO_LARGE"
    t["states"] = t["states"][:2000]
    assert len(sn.validate(t).states) == 2000


def test_a_text_longer_than_256_anywhere_refuses_the_whole_snapshot():
    t = base()
    t["states"][0]["attributes"]["note"] = "x" * 257
    assert refused(t) == "snapshot:TOO_LARGE"
    t = base()
    t["states"][0]["attributes"]["k" * 257] = 1                         # keys count too
    assert refused(t) == "snapshot:TOO_LARGE"
    t = base()
    t["states"][0]["attributes"]["note"] = "x" * 256
    sn.validate(t)


def test_nesting_deeper_than_8_refuses_the_whole_snapshot():
    t = base()
    deep: dict = {}
    t["states"][0]["attributes"]["deep"] = deep
    for _ in range(8):
        deep["d"] = {}
        deep = deep["d"]
    assert refused(t) == "snapshot:TOO_LARGE"


def test_aliased_or_wide_object_graphs_are_bounded_not_exponential():
    """DI-0 R7: shared objects cost width^depth to walk.  JSON cannot alias, but validate() takes a tree from a caller."""
    shared: list = list(range(50))
    for _ in range(5):
        shared = [shared] * 50
    t = base()
    t["states"][0]["attributes"]["alias"] = shared
    start = time.monotonic()
    assert refused(t) == "snapshot:TOO_LARGE"
    assert time.monotonic() - start < 2


def test_a_self_referencing_tree_is_refused_not_looped():
    t = base()
    loop: dict = {}
    loop["self"] = loop
    t["states"][0]["attributes"]["loop"] = loop
    assert refused(t) == "snapshot:TOO_LARGE"


@pytest.mark.parametrize("value", [{1, 2}, b"bytes", 1.5, object()])
def test_values_json_cannot_carry_are_refused(value):
    t = base()
    t["states"][0]["attributes"]["odd"] = value
    assert refused(t) == "snapshot:NOT_JSON"


def test_exact_numbers_from_the_strict_decoder_are_accepted():
    t = base()
    t["states"][0]["attributes"]["draw"] = Fraction(121, 2)
    assert sn.validate(t).states[0]["attributes"]["draw"] == Fraction(121, 2)
    assert sn.decode(b'{"format": "guppi.sim-ha-snapshot/1", "synthetic": true, "snapshot_id": "x", "captured_at": "2026-11-01T00:00:00Z",'
                     b' "states": [{"entity_id": "sensor.p", "state": "60.5"}], "x_num": 60.5}').counts == {"snapshot:SECTION_IGNORED": 1}


def test_a_refusal_never_echoes_input_text():
    t = base()
    t["format"] = "SECRET-FORMAT-TEXT-12345"
    with pytest.raises(sn.SnapshotRefused) as e:
        sn.validate(t)
    assert "SECRET-FORMAT-TEXT-12345" not in str(e.value) and "SECRET-FORMAT-TEXT-12345" not in repr(e.value.args)


# --------------------------------------------------------------------------- receipt time

def test_a_capture_time_after_receipt_is_flagged_not_refused():
    s = sn.validate(base(), received_at=RECEIVED - timedelta(minutes=30))
    assert s.flags == frozenset({"snapshot:CAPTURED_AFTER_RECEIPT"}) and len(s.states) == 1
    assert sn.validate(base(), received_at=RECEIVED).flags == frozenset()
    assert sn.validate(base()).flags == frozenset()                       # no receipt time given: nothing to compare


def test_receipt_time_must_be_timezone_aware():
    with pytest.raises(ValueError):
        sn.validate(base(), received_at=datetime(2026, 11, 1, 20, 9, 35))


# --------------------------------------------------------------------------- per-entry rules

def test_conflicting_duplicate_states_are_both_dropped_and_identical_ones_collapse():
    t = base()
    t["states"] = [state("light.c1", "on"), state("light.c1", "off"), state("light.c2", "on"), state("light.c2", "on")]
    s = sn.validate(t)
    assert [x["entity_id"] for x in s.states] == ["light.c2"]
    assert s.counts == {"states:DUPLICATE_ENTITY_CONFLICT": 2, "states:DUPLICATE_ENTITY_IDENTICAL": 1}


def test_duplicate_states_differing_only_in_value_type_are_a_conflict():
    t = base()
    a, b = state("sensor.t", "1"), state("sensor.t", "1")
    a["attributes"]["flag"], b["attributes"]["flag"] = True, 1           # True == 1 in Python, not in the snapshot
    t["states"] = [a, b]
    s = sn.validate(t)
    assert s.states == () and s.counts == {"states:DUPLICATE_ENTITY_CONFLICT": 2}


@pytest.mark.parametrize("bad", [{"state": "on"}, {"entity_id": "", "state": "on"}, {"entity_id": 5, "state": "on"}])
def test_a_state_without_an_entity_id_is_dropped(bad):
    t = base()
    t["states"].append(bad)
    s = sn.validate(t)
    assert len(s.states) == 1 and s.counts == {"states:MISSING_ENTITY_ID": 1}


def test_a_state_missing_its_value_or_time_passes_through_for_the_kernel_to_judge():
    t = base()
    t["states"] = [{"entity_id": "light.x", "last_reported": "2026-11-01T20:09:00+00:00"},
                   {"entity_id": "light.y", "state": "on"},
                   {"entity_id": "light.z", "state": "on", "last_reported": "2026-11-01T20:09:00"}]
    s = sn.validate(t)
    assert [x["entity_id"] for x in s.states] == ["light.x", "light.y", "light.z"] and s.counts == {}
    assert "state" not in s.states[0] and "last_reported" not in s.states[1] and s.states[2]["last_reported"] == "2026-11-01T20:09:00"


def test_an_entity_claimed_by_two_devices_is_attached_to_neither():
    t = base()
    t["devices"].append(device("dev_b", "ce_b", UUID_B, "TV B"))
    t["entities"].append({"entity_id": "media_player.tv_a", "device_id": "dev_b", "platform": "cast"})
    s = sn.validate(t)
    (e,) = s.entities
    assert (e.entity_id, e.device_id, e.status, e.claimed_device_ids) == ("media_player.tv_a", None, "DEVICE_CONFLICT", ("dev_tv_a", "dev_b"))
    assert s.counts == {"entities:DEVICE_CONFLICT": 1}


def test_an_entity_listed_twice_with_the_same_device_is_one_entity():
    t = base()
    t["entities"].append(dict(t["entities"][0]))
    s = sn.validate(t)
    assert [(e.entity_id, e.status) for e in s.entities] == [("media_player.tv_a", "ATTACHED")] and s.counts == {}


def test_an_entity_naming_an_absent_device_is_an_orphan():
    t = base()
    t["entities"] = [{"entity_id": "media_player.r", "device_id": "nope", "platform": "cast"},
                     {"entity_id": "media_player.s", "platform": "cast"}]
    s = sn.validate(t)
    assert [(e.entity_id, e.device_id, e.status) for e in s.entities] == [("media_player.r", None, "ORPHAN"), ("media_player.s", None, "ORPHAN")]
    assert s.counts == {"entities:ORPHAN": 2}


def test_an_entity_without_an_id_is_dropped():
    t = base()
    t["entities"].append({"device_id": "dev_tv_a"})
    assert sn.validate(t).counts == {"entities:MISSING_ENTITY_ID": 1}


def test_duplicate_device_ids_conflicting_are_both_dropped_and_their_entities_attach_to_neither():
    t = base()
    t["devices"].append(device("dev_tv_a", "ce_other", UUID_B, "Impostor"))
    s = sn.validate(t)
    assert s.devices == ()
    assert [(e.entity_id, e.device_id, e.status) for e in s.entities] == [("media_player.tv_a", None, "DEVICE_CONFLICT")]
    assert s.counts == {"devices:DUPLICATE_ID_CONFLICT": 2, "entities:DEVICE_CONFLICT": 1}


def test_identical_duplicate_devices_collapse():
    t = base()
    t["devices"].append(dict(t["devices"][0]))
    s = sn.validate(t)
    assert len(s.devices) == 1 and s.counts == {"devices:DUPLICATE_ID_IDENTICAL": 1}


def test_a_device_without_an_id_is_dropped():
    t = base()
    t["devices"].append(device("", "ce_x", UUID_B, "No id"))
    t["devices"].append({"config_entry": "ce_y"})
    s = sn.validate(t)
    assert len(s.devices) == 1 and s.counts == {"devices:MISSING_ID": 2}


def test_events_other_than_service_calls_are_counted_and_ignored():
    t = base()
    t["events"] += [{"type": "state_changed"}, "not an object", {"type": "call_service", "domain": 5}]
    s = sn.validate(t)
    assert s.counts == {"events:TYPE_IGNORED": 1, "events:ENTRY_NOT_AN_OBJECT": 1}
    assert s.commands[1] == sn.CommandRecord("call_service", None, None, None)


@pytest.mark.parametrize("section", ["devices", "discovered", "entities", "states", "events", "owner_records"])
def test_a_section_that_is_not_a_list_is_counted_and_treated_as_empty(section):
    t = base()
    t[section] = {"oops": 1}
    s = sn.validate(t)
    assert s.counts.get(f"{section}:NOT_A_LIST") == 1


@pytest.mark.parametrize("section", ["devices", "discovered", "entities", "states", "owner_records"])
def test_an_entry_that_is_not_an_object_is_counted(section):
    t = base()
    t[section] = list(t[section]) + [["x"]]
    assert sn.validate(t).counts.get(f"{section}:ENTRY_NOT_AN_OBJECT") == 1


def test_unknown_top_level_sections_are_counted_and_ignored():
    t = base()
    t["cameras"] = [{"id": "c"}]
    t["people"] = []
    s = sn.validate(t)
    assert s.counts == {"snapshot:SECTION_IGNORED": 2} and len(s.states) == 1


def test_every_count_code_is_a_declared_fixed_code():
    t = base()
    t["cameras"] = []
    t["devices"] += [{"x": 1}, device("dev_tv_a", "ce_o", UUID_B, "I"), "s"]
    t["entities"] += [{"device_id": "d"}, {"entity_id": "e.o", "device_id": "zz"}]
    t["states"] += [{"state": "on"}, state("l.a", "on"), state("l.a", "off"), state("l.b", "1"), state("l.b", "1")]
    t["events"] += [{"type": "other"}, 1]
    t["owner_records"] = "no"
    s = sn.validate(t)
    assert s.counts and set(s.counts) <= sn.COUNT_CODES


# --------------------------------------------------------------------------- critique fixes adopted for PR 1 (D9, D10)

@pytest.mark.parametrize("marker", ["true", 1, 0, None, "false", [True]])
def test_a_malformed_assumed_state_marker_drops_the_state_never_defaults_to_measured(marker):
    """Critique D9 / ADV-25: only a boolean marker is readable; anything else is not silently treated as 'not assumed'."""
    t = base()
    t["states"][0]["attributes"]["assumed_state"] = marker
    s = sn.validate(t)
    assert s.states == () and s.counts == {"states:ASSUMED_STATE_MALFORMED": 1}


@pytest.mark.parametrize("marker", [True, False, "missing"])
def test_a_boolean_or_absent_assumed_state_marker_is_accepted(marker):
    t = base()
    if marker == "missing":
        del t["states"][0]["attributes"]["assumed_state"]
    else:
        t["states"][0]["attributes"]["assumed_state"] = marker
    assert len(sn.validate(t).states) == 1


def test_attributes_that_are_not_an_object_drop_the_state():
    t = base()
    t["states"][0]["attributes"] = ["x"]
    s = sn.validate(t)
    assert s.states == () and s.counts == {"states:ATTRIBUTES_NOT_AN_OBJECT": 1}


@pytest.mark.parametrize("field", ["last_reported", "last_changed"])
@pytest.mark.parametrize("value", ["2026-13-01T20:09:00+00:00", "not a time", 1762027740, True])
def test_an_unreadable_state_time_drops_only_that_entity_before_anything_could_be_ingested(field, value):
    """Critique D10 / ADV-39: a zone-aware but impossible time on the 2nd of 3 entities drops that entity with a fixed code, raises
    nothing, and leaves entities 1 and 3 in place."""
    t = base()
    t["states"] = [state("light.e1", "on"), state("light.e2", "on"), state("light.e3", "on")]
    t["states"][1][field] = value
    s = sn.validate(t)
    assert [x["entity_id"] for x in s.states] == ["light.e1", "light.e3"] and s.counts == {"states:TIME_INVALID": 1}


def test_a_naive_state_time_is_not_dropped_the_kernel_flags_it():
    t = base()
    t["states"][0]["last_reported"] = "2026-11-01T20:09:00"
    assert len(sn.validate(t).states) == 1


def test_uuid_constants_differ():
    assert UUID_A != UUID_B


def test_a_malformed_duplicate_cannot_leave_its_rival_as_the_only_survivor():
    t = base()
    bad = state("light.d", "off")
    bad["last_reported"] = "2026-13-01T00:00:00+00:00"
    t["states"] = [state("light.d", "on"), bad]
    s = sn.validate(t)
    assert s.states == () and s.counts == {"states:DUPLICATE_ENTITY_CONFLICT": 2}
