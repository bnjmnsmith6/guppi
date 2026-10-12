"""T4/T5: the simulator keeps its three layers apart, and the kernel harness onboards the sources through the ordinary governance path."""
from datetime import timedelta

import pytest

from guppi.kernel import Status
from sim_ha import kernel_world as kw
from synthetic import T0, FakeClock

RIGS = {"lamp": ("push", True), "tv": ("push", True), "lock": ("push", False)}


@pytest.fixture(params=[kw.CANONICAL, kw.PERMUTED], ids=["canonical-ids", "permuted-ids"])
def ids(request):
    return request.param


@pytest.fixture
def world(tmp_path, ids):
    clock = FakeClock(T0)
    w = kw.build(tmp_path / "evidence.db", clock, ids, RIGS)
    yield w
    w.kernel.close()


def at(world, s):
    return T0 + timedelta(seconds=s)


def lamp(world, **kw_):
    return world.kernel.project(world.ids.lamp, world.ids.lamp_power, now=kw_.pop("now", world.sim.clock()), **kw_)


def test_every_source_was_onboarded_through_register_propose_approve(world):
    assert world.kernel.verify_chain() is None
    kinds = [e["kind"] for e in world.kernel.events()]
    assert kinds.count("mapping_approved") == len(world.sources) == 5 and "mapping_approval_denied" not in kinds


def test_device_truth_hub_state_and_probe_are_separate_layers(world):
    sim = world.sim
    lamp_device = sim.devices["lamp"]
    entity = sim.entities[world.ids.lamp_entity]
    sim.call_service("light", "turn_on", world.ids.lamp_entity, {})
    sim.run_until(at(world, 5))
    assert lamp_device.truth["on"] is True and entity.state == "on" and entity.assumed is False       # obeyed, and the hub relayed it
    sim.forge_hub(world.ids.lamp_entity, at(world, 6), "off")                                           # POST /api/states
    sim.run_until(at(world, 7))
    assert entity.state == "off" and lamp_device.truth["on"] is True                                    # the hub lies, the device does not
    sim.probe_reports_truth("probe-lamp", at(world, 8))
    sim.run_until(at(world, 9))
    p = lamp(world)
    assert p.status is Status.DISPUTED                                                                  # hub says off, the probe says on


def test_a_device_that_ignores_the_command_leaves_truth_and_probe_unchanged(world):
    sim = world.sim
    sim.devices["lamp"].obeys = False
    sim.call_service("light", "turn_on", world.ids.lamp_entity, {})
    sim.probe_reports_truth("probe-lamp", at(world, 3))
    sim.run_until(at(world, 4))
    assert sim.devices["lamp"].truth["on"] is False
    assert [c.result for c in sim.calls] == ["ok"]


def test_every_call_is_recorded_including_refused_and_lost(world):
    from guppi.sources.ha_sim_commands import TransportHttpError, TransportLost, TransportRefused
    sim = world.sim
    for mode, exc in (("refused", TransportRefused), ("lost", TransportLost), ("http_500", TransportHttpError)):
        sim.fail_next_call(mode)
        with pytest.raises(exc):
            sim.call_service("light", "turn_on", world.ids.lamp_entity, {})
    assert [c.result for c in sim.calls] == ["refused", "lost", "http_500"]
    assert sim.devices["lamp"].truth["on"] is False                       # none of them reached the device


def test_a_lost_connection_can_still_have_reached_the_device(world):
    from guppi.sources.ha_sim_commands import TransportLost
    sim = world.sim
    sim.fail_next_call("lost", reaches_device=True)
    with pytest.raises(TransportLost):
        sim.call_service("light", "turn_on", world.ids.lamp_entity, {})
    sim.run_until(at(world, 1))
    assert sim.devices["lamp"].truth["on"] is True


def test_the_simulator_implements_unlock_so_the_tests_can_prove_guppi_never_calls_it(world):
    sim = world.sim
    sim.call_service("lock", "unlock", world.ids.lock_entity, {})
    sim.run_until(at(world, 1))
    assert sim.devices["lock"].truth["state"] == "unlocked" and [c.domain for c in sim.calls_for("lock")] == ["lock"]


def test_an_unknown_entity_is_ignored_with_a_200_like_real_home_assistant(world):
    sim = world.sim
    assert sim.call_service("light", "turn_on", "light.not_there", {}) == [] and sim.calls[-1].result == "unknown_entity"


def test_the_evidence_policy_comes_from_registrations(world):
    from guppi.everyday.contract import ProvenanceClass
    pol, ids = world.policy, world.ids
    assert pol.classify(ids.lamp, ids.probe_source("lamp")) is ProvenanceClass.PROBE_MEASURED
    assert pol.classify(ids.lamp, ids.hub_source("lamp")) is ProvenanceClass.HUB_REPORTED
    assert pol.classify(ids.lamp, "anything-else") is ProvenanceClass.HUB_REPORTED


def test_reports_reach_the_kernel_and_a_quiet_source_ages_to_stale(world):
    sim = world.sim
    sim.devices["lamp"].truth["on"] = True
    sim.hub_reports_truth(world.ids.lamp_entity, at(world, 1))
    sim.run_until(at(world, 2))
    assert lamp(world).status is Status.KNOWN and lamp(world).estimate is True
    sim.run_until(at(world, 200))
    assert lamp(world).status is Status.STALE


def test_events_for_an_unrouted_entity_are_quarantined_not_remapped(world):
    sim, ids = world.sim, world.ids
    sim.rename_entity(ids.lamp_entity, "light.living_room_lamp_2", at(world, 1))
    sim.run_until(at(world, 2))
    assert world.unrouted == [("hub", "light.living_room_lamp_2")]
    q = world.kernel.quarantine_inspect(kw.KernelWorld.UNROUTED_SOURCE)
    assert len(q) == 1 and q[0].reasons[0].value == "unregistered_source"
    assert lamp(world).status is Status.UNKNOWN                              # nothing was ever remapped onto the lamp
