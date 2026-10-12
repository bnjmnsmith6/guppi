"""T5: the two wire adapters, at the evidence level (what the kernel makes of each report).  Verdict-level cases are in test_outcomes.py."""
import importlib.util
import json
from datetime import timedelta

import pytest

from guppi.kernel import Disposition, Reason, Status
from guppi.sources import ha_sim
from sim_ha import kernel_world as kw
from synthetic import T0, FakeClock

RIGS = {"lamp": ("push", True), "tv": ("push", True), "lock": ("push", False)}


@pytest.fixture(params=[kw.CANONICAL, kw.PERMUTED], ids=["canonical-ids", "permuted-ids"])
def world(request, tmp_path):
    clock = FakeClock(T0)
    w = kw.build(tmp_path / "evidence.db", clock, request.param, RIGS)
    yield w
    w.kernel.close()


def at(s):
    return T0 + timedelta(seconds=s)


def lamp_hub(world, state, event_time, **attrs):
    return world.kernel.ingest(world.ids.hub_source("lamp"), kw.hub_doc(world.ids.lamp_entity, state, event_time, **attrs))


def lamp_proj(world):
    return world.kernel.project(world.ids.lamp, world.ids.lamp_power, now=world.sim.clock())


def test_a_state_report_becomes_a_known_boolean(world):
    receipt = lamp_hub(world, "on", T0)
    assert receipt.disposition is Disposition.INTERPRETED and len(receipt.observation_ids) == 1
    p = lamp_proj(world)
    assert p.status is Status.KNOWN and p.estimate is True


def test_an_error_body_parses_to_zero_claims_and_changes_nothing(world):
    receipt = world.kernel.ingest(world.ids.hub_source("lamp"), json.dumps({"message": "Entity not found."}).encode())
    assert receipt.disposition is Disposition.INTERPRETED and receipt.observation_ids == ()
    assert lamp_proj(world).status is Status.UNKNOWN


def test_unavailable_is_an_invalid_observation_not_a_stale_one_and_not_off(world):
    lamp_hub(world, "off", T0)
    world.sim.clock.advance(seconds=5)
    lamp_hub(world, "unavailable", world.sim.clock())
    p = lamp_proj(world)
    assert p.status is Status.INVALID and p.estimate is None and Reason.LATEST_INVALID in p.reasons      # the older "off" is masked
    tv = world.kernel.ingest(world.ids.hub_source("tv"), kw.hub_doc(world.ids.tv_entity, "unavailable", world.sim.clock()))
    assert world.kernel.project(world.ids.tv, world.ids.tv_power, now=world.sim.clock()).status is Status.INVALID and tv.observation_ids


def test_tv_power_and_input_decode_through_the_code_tables(world):
    ids = world.ids
    world.kernel.ingest(ids.hub_source("tv"), kw.hub_doc(ids.tv_entity, "on", T0, source="HDMI 2"))
    now = world.sim.clock()
    assert world.kernel.project(ids.tv, ids.tv_power, now=now).estimate == ids.on
    assert world.kernel.project(ids.tv, ids.tv_input, now=now).estimate == ids.slots[1]
    world.kernel.ingest(ids.hub_source("tv"), kw.hub_doc(ids.tv_entity, "off", T0 + timedelta(seconds=1)))
    assert world.kernel.project(ids.tv, ids.tv_power, now=now + timedelta(seconds=2)).estimate == ids.off


def test_a_source_name_outside_the_three_slots_is_invalid_never_a_new_slot(world):
    ids = world.ids
    world.kernel.ingest(ids.hub_source("tv"), kw.hub_doc(ids.tv_entity, "on", T0, source="HDMI 4"))
    p = world.kernel.project(ids.tv, ids.tv_input, now=world.sim.clock())
    assert p.status is Status.INVALID


def test_every_lock_state_is_representable_including_unlocked_and_jammed(world):
    ids = world.ids
    for i, state in enumerate(("locked", "unlocked", "jammed", "open")):
        t = T0 + timedelta(seconds=i)
        world.sim.clock.set(t)
        world.kernel.ingest(ids.hub_source("lock"), kw.hub_doc(ids.lock_entity, state, t))
        assert world.kernel.project(ids.lock, ids.lock_state, now=t).estimate == state


def test_a_malformed_body_is_quarantined_and_surfaces_on_the_projection(world):
    lamp_hub(world, "off", T0)
    receipt = world.kernel.ingest(world.ids.hub_source("lamp"), b"{not json")
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == (Reason.SCHEMA_VERSION_UNKNOWN,)
    world.sim.clock.advance(seconds=2)
    p = lamp_proj(world)
    assert Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in p.reasons and p.quarantined_raw_seqs


def test_a_report_for_another_entity_is_quarantined(world):
    receipt = world.kernel.ingest(world.ids.hub_source("lamp"), kw.hub_doc(world.ids.tv_entity, "on", T0))
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == (Reason.ADAPTER_ERROR,)


def test_exact_repeats_collapse_as_duplicates(world):
    world.sim.clock.set(at(3))
    payload = kw.probe_doc(at(3), on=True)
    for _ in range(4):
        world.kernel.ingest(world.ids.probe_source("lamp"), payload)
    p = lamp_proj(world)
    reasons = [r for _, r in p.excluded]
    assert reasons.count(Reason.DUPLICATE) == 3 and len(p.supporting) == 1


def test_a_cached_report_has_a_later_sequence_but_an_old_event_time(world):
    world.sim.clock.set(at(10))
    lamp_hub(world, "off", at(10))
    receipt = lamp_hub(world, "on", at(-30))                                  # delivered now, stamped 40 s earlier
    obs = world.kernel.explain(receipt.observation_ids[0]).observation
    assert obs["received_at_us"] - obs["observed_at_us"] == 40_000_000 and obs["raw_seq"] > world.kernel.explain(1).observation["raw_seq"]


def test_a_clock_far_ahead_of_ours_is_invalid_not_trusted(world):
    r = lamp_hub(world, "on", T0 + timedelta(seconds=400))
    p = lamp_proj(world)
    assert p.status is Status.INVALID
    assert Reason.TIMESTAMP_AHEAD_OF_RECEIPT.value in world.kernel.explain(r.observation_ids[0]).observation["reasons"]


def test_payload_claims_about_provenance_are_inert(world):
    r = lamp_hub(world, "on", T0, **{})
    r2 = world.kernel.ingest(world.ids.hub_source("lamp"), json.dumps(
        {"entity_id": world.ids.lamp_entity, "state": "on", "attributes": {"assumed_state": False}, "last_reported": kw.iso(T0 + timedelta(seconds=1)),
         "provenance": "probe_measured", "verified": True}).encode())
    interp = world.kernel.explain(r2.observation_ids[0]).interpretation
    assert r.disposition is Disposition.INTERPRETED and "provenance" in str(interp) and "verified" in str(interp)
    from guppi.everyday.contract import ProvenanceClass
    assert world.policy.classify(world.ids.lamp, world.ids.hub_source("lamp")) is ProvenanceClass.HUB_REPORTED


def test_an_edited_adapter_module_is_never_run(world, tmp_path):
    """D16 at the evidence level: the adapter's module source no longer matches the one pinned when the mapping was proposed."""
    edited = tmp_path / "ha_sim_edited.py"
    edited.write_text(open(ha_sim.__file__).read().replace("from ._wire", "from guppi.sources._wire") + "\n# an edit made after approval\n")
    spec = importlib.util.spec_from_file_location("ha_sim_edited", edited)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ids = world.ids
    src = world.sources["hub-lamp"]
    world.kernel.install_adapter(src.adapter_ref, module.HaStateAdapter(kind="lamp", entity_id=ids.lamp_entity, resource_id=ids.lamp,
                                                                       properties={"power": ids.lamp_power}))
    receipt = lamp_hub(world, "on", T0)
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == (Reason.ADAPTER_CODE_CHANGED,)
