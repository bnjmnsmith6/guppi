"""DI-1 / M1 (offline awareness), PR 3: replay through the kernel's public API, the timeline, D1 (same device is never
independent), D2 (quarantined entities never reach the kernel), the manifest device cross-check, and the W08 follow-up (a Cast
UUID shared by two registry devices quarantines both).  Written before replay.py and timeline.py."""
from __future__ import annotations

from datetime import datetime

import pytest

import m1_world as w
from guppi.awareness import recognize as rz
from guppi.awareness import replay as rp
from guppi.awareness import timeline as tl
from guppi.kernel import Status
from m1_scenes import DEVICES, ENTITY_DEVICE, UUID_TV, after, run, snap, st

T0 = w.T0
FRESH = after(T0, -5)
TV = ("tv_a", "media_state")
POWER = ("tv_a", "power")
LAMP = ("lamp_c", "power")


def last(timeline, target):
    return timeline.points[target][-1]


# --------------------------------------------------------------------------- replay basics

def test_the_anchor_snapshot_replays_media_state_only(tmp_path):
    world, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))])
    s, = steps
    assert s.refused is None and [(e, src) for e, src, _ in s.ingested] == [("media_player.tv_a", "sim.media_player.tv_a")]
    assert (last(t, TV).status, last(t, TV).estimate) == (Status.KNOWN, "playing")
    assert last(t, POWER).status is Status.UNKNOWN and not last(t, POWER).actionable


def test_replay_sets_the_kernel_clock_to_each_receipt_time(tmp_path):
    world, steps, _ = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)])),
                                     (after(T0, 30), snap([st("light.lamp_c", "on", after(T0, 25))], sid="s2"))])
    received = [world.kernel.explain(world.kernel.project("lamp_c", "power", now=after(T0, 30)).supporting[-1]).raw["received_at"]]
    assert received == [after(T0, 30)] and world.clock.now == after(T0, 30)


def test_unrouted_entities_are_skipped_never_ingested(tmp_path):
    ents = [{"entity_id": "switch.extra", "device_id": "dev_plug_b", "platform": "x"}]
    world, steps, _ = run(tmp_path, [(T0, snap([st("switch.extra", "on", FRESH)], entities=ents))])
    assert steps[0].ingested == () and steps[0].skipped == (("switch.extra", "UNROUTED"),)
    assert world.kernel.events("raw") == []


def test_an_assumed_report_without_an_assumed_route_is_skipped(tmp_path):
    _, steps, _ = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH, assumed=True)]))])
    assert steps[0].skipped == (("media_player.tv_a", "UNROUTED"),)


def test_replay_needs_aware_receipt_times(tmp_path):
    with pytest.raises(ValueError):
        run(tmp_path, [(datetime(2026, 11, 1, 20, 0), snap([]))])


def test_replay_is_deterministic(tmp_path):
    sched = [(T0, snap([st("light.lamp_c", "on", FRESH), st("media_player.tv_a", "paused", FRESH)])),
             (after(T0, 200), snap([st("light.lamp_c", "off", after(T0, 190))], sid="s2"))]
    a = run(tmp_path / "a", sched)
    b = run(tmp_path / "b", sched)
    assert a[2] == b[2] and [s.ingested for s in a[1]] == [s.ingested for s in b[1]]


# --------------------------------------------------------------------------- D2: quarantined entities never reach the kernel

def test_an_orphan_entity_with_a_route_is_not_ingested(tmp_path):
    ents = [{"entity_id": "media_player.tv_a", "device_id": "gone", "platform": "cast"}]
    world, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], entities=ents))])
    assert steps[0].ingested == () and steps[0].skipped == (("media_player.tv_a", "QUARANTINED:ORPHAN"),)
    assert last(t, TV).status is Status.UNKNOWN and world.kernel.events("raw") == []


def test_a_device_conflict_entity_with_a_route_is_not_ingested(tmp_path):
    ents = [{"entity_id": "media_player.tv_a", "device_id": "dev_tv_a", "platform": "cast"},
            {"entity_id": "media_player.tv_a", "device_id": "dev_plug_b", "platform": "cast"}]
    _, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], entities=ents))])
    assert steps[0].skipped == (("media_player.tv_a", "QUARANTINED:DEVICE_CONFLICT"),) and last(t, TV).status is Status.UNKNOWN


def test_an_unlisted_entity_is_not_ingested(tmp_path):
    _, steps, _ = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)], entities=[]))])
    assert steps[0].skipped == (("light.lamp_c", "QUARANTINED:UNLISTED"),)


def test_after_an_identity_change_reports_stop_reaching_the_kernel(tmp_path):
    moved = dict(DEVICES["dev_tv_a"], identifiers=[["cast", "00000000-0000-4000-8000-0000000000cc"]])
    devs = [moved, DEVICES["dev_plug_b"], DEVICES["dev_lamp_c"]]
    _, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)])),
                                 (after(T0, 30), snap([st("media_player.tv_a", "paused", after(T0, 25))], sid="s2", devices=devs))])
    assert steps[1].skipped == (("media_player.tv_a", "QUARANTINED:IDENTITY_CHANGED"),)
    assert last(t, TV).estimate == "playing"                          # the new device's 'paused' is not attributed to the old TV


def test_w08_a_cast_uuid_shared_across_config_entries_quarantines_both_devices(tmp_path):
    clone = {"id": "dev_clone", "config_entry": "ce_other", "domain": "cast", "identifiers": [["cast", UUID_TV]], "name": "TV A"}
    devs = [*DEVICES.values(), clone]
    ents = [*({"entity_id": e, "device_id": d, "platform": "x"} for e, d in ENTITY_DEVICE.items()),
            {"entity_id": "media_player.clone", "device_id": "dev_clone", "platform": "cast"}]
    _, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH), st("media_player.clone", "playing", FRESH)],
                                           devices=devs, entities=ents))])
    r = steps[0].recognition
    assert r.pairs[frozenset({"dev:dev_tv_a", "dev:dev_clone"})] == "SAME_ROOT_ONLY"
    for eid in ("media_player.tv_a", "media_player.clone"):
        assert r.entities[eid].quarantined and "IDENTITY_SHARED" in r.entities[eid].quarantine_reasons
    assert last(t, TV).status is Status.UNKNOWN


def test_a_name_only_lookalike_device_quarantines_nothing():
    from m1_helpers import base, device, UUID_B
    from guppi.awareness import snapshot as sn
    t = base()
    t["devices"].append(device("dev_x", "ce_x", UUID_B, "TV A"))
    r = rz.recognize(sn.validate(t))
    assert not r.entities["media_player.tv_a"].quarantined


def test_a_route_whose_manifest_device_differs_from_recognition_is_skipped(tmp_path):
    ents = [{"entity_id": e, "device_id": ("dev_plug_b" if e == "light.lamp_c" else d), "platform": "x"} for e, d in ENTITY_DEVICE.items()]
    _, steps, _ = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)], entities=ents))])
    assert steps[0].skipped == (("light.lamp_c", "DEVICE_MISMATCH"),)


# --------------------------------------------------------------------------- D1: one device is one root

def _same_root_manifest():
    from test_m1_governance import _same_root_pair
    return _same_root_pair()


def test_d1_two_entities_of_one_device_agreeing_are_one_root(tmp_path):
    ents = [*({"entity_id": e, "device_id": d, "platform": "x"} for e, d in ENTITY_DEVICE.items()),
            {"entity_id": "switch.tv_a_power", "device_id": "dev_tv_a", "platform": "x"}]
    _, _, t = run(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH), st("switch.tv_a_power", "on", FRESH)], entities=ents))],
                  manifest=_same_root_manifest())
    p = last(t, POWER)
    assert p.status is Status.KNOWN and p.agreeing_sources == 2 and p.kernel_actionable is True      # what the kernel says
    assert p.roots == ("dev_tv_a",) and p.independent_roots == 1 and p.same_root_only is True
    assert p.actionable is False                                       # D1: awareness never lets a same-root pair act


def test_d1_two_devices_agreeing_are_two_roots(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH), st("binary_sensor.plug_b_load", "on", FRESH)]))])
    p = last(t, POWER)
    assert p.status is Status.KNOWN and p.roots == ("dev_plug_b", "dev_tv_a") and p.independent_roots == 2 and not p.same_root_only
    assert p.actionable is p.kernel_actionable is True


def test_d1_measured_and_assumed_reports_of_one_entity_are_one_root(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH, assumed=True)])),
                             (after(T0, 10), snap([st("light.lamp_c", "on", after(T0, 8))], sid="s2"))])
    p = last(t, LAMP)
    assert p.roots == ("dev_lamp_c",) and p.independent_roots == 1


# --------------------------------------------------------------------------- the timeline

def test_query_time_must_be_explicit_and_aware(tmp_path):
    world, _, _ = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)]))])
    with pytest.raises(TypeError):
        tl.observe(world.kernel, *LAMP, roots={})                      # no default 'now'
    with pytest.raises(ValueError):
        tl.observe(world.kernel, *LAMP, now=datetime(2026, 11, 1, 20, 0), roots={})


def test_changes_are_derived_and_cite_observations(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)])),
                             (after(T0, 30), snap([st("light.lamp_c", "off", after(T0, 25))], sid="s2")),
                             (after(T0, 400), snap([], sid="s3"))])
    kinds = [(c.step, c.kind) for c in t.changes if c.target == LAMP]
    assert kinds == [(0, "VALUE_CHANGED"), (1, "VALUE_CHANGED"), (2, "BECAME_STALE")]
    assert all(c.cites for c in t.changes if c.target == LAMP)


def test_gap_and_repeated_report_flags(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH), st("media_player.tv_a", "playing", FRESH)])),
                             (after(T0, 30), snap([st("light.lamp_c", "on", FRESH)], sid="s2"))])
    assert (1, "media_player.tv_a", "GAP") in t.flags and (1, "light.lamp_c", "REPORT_REPEATED_UNCHANGED") in t.flags


def test_points_record_the_query_horizon(tmp_path):
    _, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)]))])
    p = last(t, LAMP)
    assert (p.now, p.upto_seq) == (T0, steps[0].last_seq)


def test_a_device_with_no_strong_identifier_quarantines_its_entities(tmp_path):
    """Found by the PR 3 checker pass (written after the code): with an empty identity baseline a swap could never be detected."""
    bare = {"id": "dev_lamp_c", "config_entry": "ce_lamp", "domain": "lamp_x", "name": "Lamp C"}
    devs = [DEVICES["dev_tv_a"], DEVICES["dev_plug_b"], bare]
    _, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)], devices=devs))])
    assert steps[0].skipped == (("light.lamp_c", "QUARANTINED:NO_STRONG_IDENTITY"),) and last(t, LAMP).status is Status.UNKNOWN
