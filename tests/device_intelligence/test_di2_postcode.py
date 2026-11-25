"""DI-2 (offline household awareness): tests written AFTER the code (post-code, disclosed in DI-2-RESULTS.md), added because the first
mutation run showed these behaviours were unpinned.  The golden file holds rendered output that was reviewed line by line before it
was frozen; these tests pin reviewed behaviour and are not independent of the implementation."""
from __future__ import annotations

import dataclasses
import json
import types

import pytest

import di2_postcode_scenarios as ps
import di2_world as h
from guppi.awareness import answers, household
from guppi.awareness import timeline as tl
from guppi.kernel import Reason, Status

GOLDEN = json.loads((h.FIX / "postcode_golden.json").read_text())
ORDER = ["DISPUTED", "STALE", "FRESHNESS_UNCERTAIN", "SUPERSEDED", "UNREADABLE", "EXCLUDED", "SET_ASIDE"]       # spec 4.2


def test_the_golden_file_covers_exactly_the_scenarios():
    assert sorted(GOLDEN) == sorted(ps.SCENARIOS)


@pytest.mark.parametrize("name", sorted(ps.SCENARIOS))
def test_rendered_answers_equal_the_reviewed_golden_output(tmp_path, name):
    build, questions = ps.SCENARIOS[name]
    sc = h.scene(tmp_path, build())
    got = [{"q": q, "args": json.loads(json.dumps(a)), "lines": ps.render(sc, q, a)} for q, a in questions]
    assert got == GOLDEN[name]


# --------------------------------------------------------------------------- per-source verdict from the kernel's placement

def _d(i, placement, reason=None, at=0):
    return tl.ObservationDetail(i, "sim.x", None, h.at(at), placement, reason)


def test_no_observation_is_no_report():
    assert household._kernel_verdict([]) == ("NO_REPORT", None, None)


@pytest.mark.parametrize("reason, verdict", [
    (Reason.TTL_EXPIRED, "STALE"), (Reason.FRESHNESS_UNCERTAIN, "FRESHNESS_UNCERTAIN"), (Reason.SUPERSEDED, "SUPERSEDED"),
    (Reason.INVALID, "UNREADABLE"), (Reason.LATEST_INVALID, "UNREADABLE"), (Reason.MAPPING_REVOKED, "EXCLUDED")])
def test_each_exclusion_reason_maps_to_its_verdict(reason, verdict):
    assert household._kernel_verdict([_d(1, "excluded", reason, 7)]) == (verdict, reason, h.at(7))


def test_the_newest_exclusion_by_observation_order_decides():
    older_superseded = [_d(1, "excluded", Reason.SUPERSEDED, 0), _d(2, "excluded", Reason.TTL_EXPIRED, 95)]
    assert household._kernel_verdict(older_superseded) == ("STALE", Reason.TTL_EXPIRED, h.at(95))
    newer_superseded = [_d(1, "excluded", Reason.TTL_EXPIRED, 0), _d(2, "excluded", Reason.SUPERSEDED, 95)]
    assert household._kernel_verdict(newer_superseded) == ("SUPERSEDED", Reason.SUPERSEDED, h.at(95))


def test_supporting_beats_conflicting_and_the_newest_counted_observation_gives_the_time():
    assert household._kernel_verdict([_d(1, "supporting", at=0), _d(2, "supporting", at=30)]) == ("CURRENT", None, h.at(30))
    assert household._kernel_verdict([_d(1, "conflicting", at=0), _d(2, "conflicting", at=30)]) == ("DISPUTED", None, h.at(30))
    assert household._kernel_verdict([_d(1, "excluded", Reason.TTL_EXPIRED), _d(2, "conflicting", at=3), _d(3, "supporting", at=1)])[0] == "CURRENT"


def test_a_redelivered_copy_defers_to_its_original_and_a_lone_copy_is_plain_excluded():
    assert household._kernel_verdict([_d(1, "excluded", Reason.TTL_EXPIRED, 0), _d(2, "excluded", Reason.DUPLICATE, 0)])[:2] == (
        "STALE", Reason.TTL_EXPIRED)
    assert household._kernel_verdict([_d(2, "excluded", Reason.DUPLICATE, 0)])[:2] == ("EXCLUDED", Reason.DUPLICATE)


# --------------------------------------------------------------------------- entity and device verdicts

def test_entity_verdict_any_current_else_the_fixed_order_else_no_report():
    assert household._entity_verdict([]) == "NO_REPORT"
    assert household._entity_verdict(["NO_REPORT", "NO_REPORT"]) == "NO_REPORT"
    assert household._entity_verdict(["SET_ASIDE", "CURRENT"]) == "CURRENT"
    for i, first in enumerate(ORDER):
        assert household._entity_verdict(["NO_REPORT", first]) == first
        for later in ORDER[i + 1:]:
            assert household._entity_verdict([later, first, "NO_REPORT"]) == first, (first, later)


@pytest.mark.parametrize("vs, verdict", [
    ([], "NO_REPORTS"), (["NO_REPORT", "NO_REPORT"], "NO_REPORTS"), (["CURRENT", "CURRENT"], "CURRENT"),
    (["CURRENT", "STALE"], "PARTLY_CURRENT"), (["NO_REPORT", "CURRENT"], "PARTLY_CURRENT"), (["STALE", "NO_REPORT"], "NOT_CURRENT"),
    (["SET_ASIDE"], "NOT_CURRENT"), (["DISPUTED", "UNREADABLE"], "NOT_CURRENT")])
def test_device_verdict(vs, verdict):
    assert household._device_verdict(vs) == verdict


@pytest.mark.parametrize("name, now, entity, verdict, device, dverdict", [
    ("all_stale", 400, "media_player.tv_a", "STALE", "dev_tv_a", "NOT_CURRENT"),
    ("power_sources_disagree", 10, "binary_sensor.plug_b_load", "DISPUTED", "dev_plug_b", "NOT_CURRENT"),
    ("unreadable_times", 10, "light.lamp_e", "UNREADABLE", "dev_lamp_e", "NOT_CURRENT"),
    ("identity_changed", 40, "media_player.tv_a", "SET_ASIDE", "dev_tv_a", "NOT_CURRENT"),
])
def test_entity_and_device_verdicts_in_real_scenes(tmp_path, name, now, entity, verdict, device, dverdict):
    f = household.staleness(h.scene(tmp_path, ps.SCENARIOS[name][0]()), now=h.at(now))
    assert f.entities[entity] == verdict
    assert f.devices[device].verdict == dverdict


def test_device_newest_is_the_latest_of_its_sources(tmp_path):
    f = household.staleness(h.scene(tmp_path, ps.SCENARIOS["rich_living_room"][0]()), now=h.at(200))
    assert f.sources["sim.binary_sensor.plug_b_load"].observed_at == h.at(60)
    assert f.devices["dev_plug_b"].newest == h.at(195)


@pytest.mark.parametrize("name, reason", [("orphan_entity", "ORPHAN"), ("device_mismatch", "DEVICE_MISMATCH")])
def test_an_orphan_or_a_device_mismatch_is_set_aside_with_its_reason(tmp_path, name, reason):
    sc = h.scene(tmp_path, ps.SCENARIOS[name][0]())
    s = household.staleness(sc, now=h.at(10)).sources["sim.light.lamp_e"]
    assert (s.verdict, s.reason, s.kernel_verdict) == ("SET_ASIDE", reason, "NO_REPORT")
    reg = household.registry(sc, h.layout())
    if reason == "ORPHAN":
        assert reg.set_aside == (household.EntityEntry("light.lamp_e", None, household.Grouping("NONE", "ORPHAN"), ("ORPHAN",)),)


# --------------------------------------------------------------------------- registry hint rule (hand-built recognition)

def test_hints_are_discovered_records_with_a_hint_status_never_registry_devices():
    """M1 recognition does not emit CORROBORATED today and gives registry-device pairs CONFLICT, so this uses a hand-built recognition."""
    links = (("dev:dev_b", "SAME_ROOT_ONLY"), ("flow:f1", "CORROBORATED"), ("flow:f2", "SAME_ROOT_ONLY"), ("flow:f3", "CONFLICT"),
             ("dev:dev_c", "AMBIGUOUS"))
    rec = types.SimpleNamespace(entities={}, devices={"dev_a": types.SimpleNamespace(name=None, links=links)})
    sc = types.SimpleNamespace(steps=(types.SimpleNamespace(refused=None, recognition=rec, snapshot_id="s"),), routes={}, specs={})
    dev = household.registry(sc, {}).devices["dev_a"]
    # amended after Bedrock review (A-S2, spec 4.1 HINT form): hints are Hint(record_id, link, grouping) entries
    assert [(x.record_id, x.link) for x in dev.hints] == [("flow:f1", "CORROBORATED"), ("flow:f2", "SAME_ROOT_ONLY")]
    assert {x.grouping for x in dev.hints} == {household.Grouping("HINT", "SHARES_IDENTIFIER_WITH_DISCOVERED")}
    assert dev.name_only == ("dev_c",)


# --------------------------------------------------------------------------- the observed side of a conflict

def _p(status, **kw):
    return types.SimpleNamespace(**{"status": status, "estimate": None, "observed_window": None, "last_observed": None, **kw})


def test_a_conflict_side_takes_the_end_of_the_observed_window_or_the_last_stale_value():
    t = ("tv_a", "power")
    assert household._side_of_point(_p(Status.KNOWN, estimate="on", observed_window=(h.at(1), h.at(9))), t).observed_at == h.at(9)
    assert household._side_of_point(_p(Status.KNOWN, estimate="on"), t).value == "on"
    side = household._side_of_point(_p(Status.STALE, last_observed=("off", h.at(3))), t)
    assert (side.value, side.observed_at, side.status) == ("off", h.at(3), Status.STALE)
    for p in (_p(Status.STALE), _p(Status.UNKNOWN, last_observed=("off", h.at(3))), _p(Status.DISPUTED, last_observed=("off", h.at(3)))):
        s = household._side_of_point(p, t)
        assert (s.value, s.observed_at) == (None, None), p


# --------------------------------------------------------------------------- layout and window boundaries, immutability

def test_a_layout_naming_a_property_instead_of_a_resource_is_refused_and_the_room_length_limit_is_inclusive(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0))))])
    for bad in ({"power": "living room"}, {"media_state": "living room"}, {"tv_a": "x" * (household.ROOM_MAX + 1)}):
        with pytest.raises(ValueError, match=household.LAYOUT_INVALID):
            household.check_layout(sc, bad)
    assert household.ROOM_MAX == 64
    assert household.check_layout(sc, {"tv_a": "x" * 64}) == {"tv_a": "x" * 64}


def test_a_window_with_since_equal_to_now_is_allowed_and_empty(tmp_path):
    sc = h.scene(tmp_path, ps.SCENARIOS["rich_living_room"][0]())
    a = answers.changes(sc, h.layout(), "living room", since=h.at(65), now=h.at(65))
    assert a.short.template == "HH_ROOM_NONE"
    with pytest.raises(ValueError):
        answers.changes(sc, h.layout(), "living room", since=h.at(66), now=h.at(65))


def test_every_result_type_is_frozen():
    for cls in (household.Grouping, household.EntityEntry, household.DeviceEntry, household.Registry, household.SourceFreshness,
                household.DeviceFreshness, household.Freshness, household.ObservedSide, household.Conflict, answers.Answer,
                tl.ObservationDetail):
        assert dataclasses.is_dataclass(cls) and cls.__dataclass_params__.frozen, cls
