"""Cases D (Home Assistant faults), each with fixed inputs and its one registered result (cases.json).  Times are relative to t_issue."""
import importlib.util
import json

import pytest

from everyday_cases import load, result
from guppi.everyday.contract import Capability, Refusal, TypedAction
from guppi.kernel import Status
from guppi.sources import ha_sim
from rig import ANN
from sim_ha import kernel_world as kw
from sim_ha.world import iso

LAMP_ON = TypedAction(Capability.LAMP_POWER_SET, "on")
TV_OFF = TypedAction(Capability.TV_POWER_SET, "off")
NOT_FOUND = json.dumps({"message": "Entity not found."}).encode()


def scene(make_rig, *, baseline=False, baseline_at=-10, **rigs):
    rig = make_rig(**rigs)
    if baseline is not None:
        rig.baseline("lamp", baseline, at=baseline_at)
    rig.to(0)
    return rig


def lamp_projection(rig):
    return rig.kernel.project(rig.ids.lamp, rig.ids.lamp_power, now=rig.clock())


@pytest.mark.case("D1")
def test_D1_home_assistant_refuses_the_connection_at_the_issue(make_rig):
    rig = scene(make_rig, lamp=("push", False))
    rig.sim.fail_next_call("refused")
    view = rig.run(ANN, LAMP_ON, "k")
    done = rig.settle(view)
    assert done.token == result("D1")
    spec = load()["D1"]
    kinds = rig.kinds(view.request_id)
    assert [k for k in kinds if k in ("issue_failed", "reconciling")] == ["issue_failed", "reconciling"] and spec["path"] == ["ISSUE_FAILED", "RECONCILING"]
    assert len(rig.sim.calls) == spec["calls"] and done.calls == 1


@pytest.mark.case("D2")
def test_D2_a_restarting_home_assistant_reports_unavailable(make_rig):
    rig = scene(make_rig, lamp=("push", False))
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.hub_raw(rig.ids.lamp_entity, rig.t(1), NOT_FOUND)
    rig.sim.forge_hub(rig.ids.lamp_entity, rig.t(4), "unavailable")
    assert rig.settle(view).token == result("D2")


@pytest.mark.case("D3")
def test_D3_home_assistant_disappears_after_the_acknowledgment(make_rig):
    rig = scene(make_rig, lamp=("push", False))
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    assert rig.settle(view).token == result("D3")


@pytest.mark.case("D4")
def test_D4_the_connection_is_lost_during_the_call(make_rig):
    rig = scene(make_rig, lamp=("push", False))
    rig.sim.fail_next_call("lost", reaches_device=False)
    view = rig.run(ANN, LAMP_ON, "k")
    done = rig.settle(view)
    assert done.token == result("D4")
    spec = load()["D4"]
    assert [k for k in rig.kinds(view.request_id) if k in ("issue_unknown", "reconciling")] == ["issue_unknown", "reconciling"]
    assert spec["path"] == ["ISSUE_UNKNOWN", "RECONCILING"] and len(rig.sim.calls) == spec["calls"] == done.calls
    assert "ack_unknown" in done.annotations


@pytest.mark.case("D5")
def test_D5_a_state_older_than_its_validity_is_stale_not_off(make_rig):
    rig = scene(make_rig, lamp=("push", False), baseline_at=-200)
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    assert rig.settle(view).token == result("D5")


@pytest.mark.case("D6")
def test_D6_a_renamed_entity_fails_closed_and_ages_to_stale_with_a_gap_note(make_rig):
    rig = scene(make_rig, lamp=("push", False), baseline_at=-30)
    new_id = "light.living_room_lamp_2"
    rig.sim.rename_entity(rig.ids.lamp_entity, new_id, rig.t(-1))
    rig.to(80)
    assert lamp_projection(rig).status is Status.KNOWN                              # still within 120 s of the last old-id report
    rig.to(100)
    rig.engine.evaluate_due()
    rig.engine.evaluate_due()                                                       # once per episode, not once per evaluation
    p = lamp_projection(rig)
    assert p.status is Status.STALE and p.last_observed is not None and result("D6") == "stale_with_gap"
    assert [r.body["resource_id"] for r in rig.log.records() if r.kind == "evidence_gap"] == [rig.ids.lamp]
    assert rig.world.unrouted == [("hub", new_id)]
    q = rig.kernel.quarantine_inspect(kw.KernelWorld.UNROUTED_SOURCE)
    assert [e.reasons[0].value for e in q] == [load()["D6"]["quarantine"]]
    assert all(o != new_id for o in rig.world.routes.values()) and new_id not in {k[1] for k in rig.world.routes}      # no silent remap


@pytest.mark.case("D6b")
def test_D6b_a_command_after_a_rename_reaches_nothing_and_is_not_confirmed(make_rig):
    rig = scene(make_rig, lamp=("push", False), baseline_at=-40)
    rig.sim.rename_entity(rig.ids.lamp_entity, "light.living_room_lamp_2", rig.t(-10))
    rig.to(0)
    view = rig.run(ANN, LAMP_ON, "k")                                               # the translator still addresses the old id
    done = rig.settle(view)
    assert done.token == result("D6b") and len(rig.sim.calls) == load()["D6b"]["calls"]
    assert rig.sim.calls[0].result == "unknown_entity"


@pytest.mark.case("D7")
def test_D7_a_removed_entity_ages_to_stale_with_a_gap_note(make_rig):
    rig = scene(make_rig, lamp=("push", False), baseline_at=-30)
    rig.sim.not_found(rig.ids.lamp_entity, rig.t(-5))
    rig.to(100)
    rig.engine.evaluate_due()
    assert lamp_projection(rig).status is Status.STALE and result("D7") == "stale_with_gap"
    assert len([r for r in rig.log.records() if r.kind == "evidence_gap"]) == 1


@pytest.mark.case("D8")
def test_D8_duplicates_and_reconnect_snapshots_are_not_double_counted(make_rig):
    rig = scene(make_rig)
    view = rig.run(ANN, LAMP_ON, "k")
    for _ in range(3):
        rig.sim.probe_reports_truth("probe-lamp", rig.t(3))
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4), event_time=rig.t(3))        # a reconnect snapshot carrying the same event time
    done = rig.settle(view)
    p = lamp_projection(rig)
    probe_support = [i for i in p.supporting if rig.reader.observation(i).source_id == rig.ids.probe_source("lamp")]
    spec = load()["D8"]
    assert done.token == result("D8") and len(probe_support) == spec["supporting"]
    assert [r.value for _, r in p.excluded].count("duplicate") == spec["duplicates"]


@pytest.mark.case("D9")
def test_D9_one_blocked_source_does_not_block_another_resource(make_rig):
    rig = make_rig(lamp=("push", False), tv=("push", True))
    rig.baseline("lamp", False)
    rig.baseline("tv", "on")
    rig.to(0)
    lamp = rig.run(ANN, LAMP_ON, "k1")
    tv = rig.run(ANN, TV_OFF, "k2")
    rig.sim.hub_raw(rig.ids.lamp_entity, rig.t(2), b"{broken")
    rig.sim.probe_reports_truth("probe-tv", rig.t(3))
    rig.sim.run_until(rig.t(15))
    rig.engine.evaluate_due()
    expected = result("D9")
    assert rig.engine.view(lamp.request_id).token == expected["lamp"]
    assert rig.engine.view(tv.request_id).token == expected["tv"]


@pytest.mark.case("D10")
def test_D10_an_ambiguous_timeout_when_the_device_already_holds_the_state(make_rig):
    rig = scene(make_rig, baseline=True, baseline_at=-5)
    rig.sim.fail_next_call("lost", reaches_device=True)
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    done = rig.settle(view)
    spec = load()["D10"]
    assert done.token == result("D10") and done.outcome["effect_attributable"] is spec["effect_attributable"]
    assert spec["annotation"] in done.annotations and len(rig.sim.calls) == spec["calls"]
    assert [k for k in rig.kinds(view.request_id) if k in ("issue_unknown", "reconciling")] == ["issue_unknown", "reconciling"]


@pytest.mark.case("D11")
def test_D11_an_ambiguous_timeout_is_not_retried_even_when_the_device_did_nothing(make_rig):
    rig = scene(make_rig)
    rig.sim.fail_next_call("lost", reaches_device=False)
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    done = rig.settle(view)
    spec = load()["D11"]
    assert done.token == result("D11") and spec["annotation"] in done.annotations
    assert len(rig.sim.calls) == spec["calls"] == 1 and rig.sim.devices["lamp"].truth["on"] is False


@pytest.mark.case("D12")
def test_D12_partial_failure_across_two_independent_requests(make_rig):
    rig = make_rig(lamp=("push", True), tv=("push", True))
    rig.baseline("lamp", False)
    rig.baseline("tv", "on")
    rig.to(0)
    lamp = rig.run(ANN, LAMP_ON, "k1")
    rig.sim.fail_next_call("http_500")
    tv = rig.run(ANN, TV_OFF, "k2")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(3))
    rig.sim.run_until(rig.t(15))
    rig.engine.evaluate_due()
    expected = result("D12")
    assert rig.engine.view(lamp.request_id).token == expected["lamp"] and rig.engine.view(tv.request_id).token == expected["tv"]
    assert len(rig.sim.calls) == load()["D12"]["calls"] == 2
    assert all(isinstance(c.entity_id, str) for c in rig.sim.calls) and [c.result for c in rig.sim.calls] == ["ok", "http_500"]
    assert [k for k in rig.kinds(tv.request_id) if k in ("issue_failed", "reconciling")] == ["issue_failed", "reconciling"]


@pytest.mark.case("D13")
def test_D13_a_forged_hub_state_against_an_independent_probe_is_a_conflict(make_rig):
    rig = scene(make_rig)
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.forge_hub(rig.ids.lamp_entity, rig.t(3), "on")                          # POST /api/states
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    assert rig.settle(view).token == result("D13")
    assert rig.device("lamp").truth["on"] is False


@pytest.mark.case("D13b")
def test_D13b_a_forged_hub_state_without_a_probe_is_never_matched(make_rig):
    rig = scene(make_rig, lamp=("push", False))
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.forge_hub(rig.ids.lamp_entity, rig.t(3), "on")
    assert rig.settle(view).token == result("D13b")


@pytest.mark.case("D14")
def test_D14_a_capability_the_device_binding_does_not_declare_is_refused(make_rig):
    rig = make_rig(tv=("ir", False), supported=frozenset(Capability) - {Capability.TV_INPUT_SELECT})
    out = rig.engine.submit(ANN, __import__("rig").DIRECT, TypedAction(Capability.TV_INPUT_SELECT, "input_2"), "k")
    assert isinstance(out, Refusal) and out.token == result("D14") and len(rig.sim.calls) == load()["D14"]["calls"]


@pytest.mark.case("D15")
def test_D15_pinned_limit_a_forged_report_on_the_probe_itself_is_accepted(make_rig):
    rig = scene(make_rig, lamp=("none", True))
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_says("probe-lamp", rig.t(3), on=True)                              # injected into the probe's own source
    done = rig.settle(view)
    spec = load()["D15"]
    assert done.token == result("D15") and done.outcome["basis"] == spec["basis"] and done.outcome["sources"] == [rig.ids.probe_source("lamp")]
    assert rig.device("lamp").truth["on"] is False                                  # the limit: GUPPI cannot tell (no authenticated ingestion, FW-6)


def test_D15_with_a_fresh_disagreeing_hub_report_the_same_forgery_reads_as_a_conflict(make_rig):
    rig = scene(make_rig)
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_says("probe-lamp", rig.t(3), on=True)
    assert rig.settle(view).token == "conflicting"


@pytest.mark.case("D16")
def test_D16_an_adapter_edited_after_approval_is_never_run(make_rig, tmp_path):
    rig = scene(make_rig, lamp=("push", False))
    edited = tmp_path / "ha_sim_edited.py"
    edited.write_text(open(ha_sim.__file__).read().replace("from ._wire", "from guppi.sources._wire") + "\n# an edit made after approval\n")
    spec = importlib.util.spec_from_file_location("ha_sim_edited", edited)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ids = rig.ids
    rig.kernel.install_adapter(rig.world.sources["hub-lamp"].adapter_ref,
                               module.HaStateAdapter(kind="lamp", entity_id=ids.lamp_entity, resource_id=ids.lamp, properties={"power": ids.lamp_power}))
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.forge_hub(ids.lamp_entity, rig.t(3), "on")
    done = rig.settle(view)
    q = rig.kernel.quarantine_inspect(ids.hub_source("lamp"))
    assert done.token == result("D16") and q and {e.reasons[0].value for e in q} == {load()["D16"]["quarantine"]}      # every hub payload, the relay too


@pytest.mark.case("D17")
def test_D17_a_payload_that_asserts_its_own_provenance_gains_nothing(make_rig):
    rig = scene(make_rig, lamp=("push", False))
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    doc = {"entity_id": rig.ids.lamp_entity, "state": "on", "attributes": {"assumed_state": False}, "last_reported": iso(rig.t(3)),
           "provenance": "probe_measured", "verified": True}
    rig.sim.hub_raw(rig.ids.lamp_entity, rig.t(3), json.dumps(doc).encode())
    assert rig.settle(view).token == result("D17")
