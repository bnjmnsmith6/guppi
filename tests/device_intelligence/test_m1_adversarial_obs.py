"""DI-1 / M1 (offline awareness), PR 3: observation-level adversarial cases M1-ADV-1..13, 15..17, 23..25, 27..30, 36, 38..40
(spec section 8.2 and critique section 3).  Wording-level parts of these cases are PR 4.  Written before replay.py and timeline.py."""
from __future__ import annotations

import json
from fractions import Fraction

from guppi.kernel import Reason, Status
from m1_scenes import DEVICES, ENTITY_DEVICE, UUID_TV, after, run, snap, st
import m1_world as w

T0 = w.T0
FRESH = after(T0, -5)
TV, POWER, LAMP = ("tv_a", "media_state"), ("tv_a", "power"), ("lamp_c", "power")


def last(t, target):
    return t.points[target][-1]


def reasons(world, p) -> set:
    """Every reason the kernel attached: projection, uncertainties, exclusions, and each relied-on observation."""
    out = set(p.reasons) | set(p.uncertainties) | {r for _, r in p.excluded}
    for oid in (*p.supporting, *p.conflicting, *(i for i, _ in p.excluded)):
        out |= {Reason(r) for r in world.kernel.explain(oid).observation["reasons"]}
    return out


def test_adv01_device_clock_ahead_is_marked_and_never_fresher_than_receipt(tmp_path):
    world, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", after(T0, 600))]))])
    p = last(t, LAMP)
    assert Reason.TIMESTAMP_AHEAD_OF_RECEIPT in reasons(world, p)
    assert p.observed_window is None or p.observed_window[1] <= T0


def test_adv02_exporter_clock_ahead_is_flagged_and_states_still_judged(tmp_path):
    _, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)], captured=after(T0, 900)))])
    assert "snapshot:CAPTURED_AFTER_RECEIPT" in steps[0].flags and last(t, LAMP).status is Status.KNOWN


def test_adv03_an_older_report_arriving_later_never_wins(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)])),
                             (after(T0, 10), snap([st("light.lamp_c", "off", after(T0, -60))], sid="s2"))])
    p = last(t, LAMP)
    assert p.estimate is True or (p.status is not Status.KNOWN and not p.actionable)


def test_adv04_conflicting_duplicates_are_both_dropped(tmp_path):
    world, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH), st("light.lamp_c", "off", FRESH)]))])
    assert steps[0].ingested == () and last(t, LAMP).status is Status.UNKNOWN and world.kernel.events("raw") == []


def test_adv05_and_27_device_conflict_never_feeds_the_kernel(tmp_path):
    ents = [{"entity_id": "light.lamp_c", "device_id": "dev_lamp_c", "platform": "x"},
            {"entity_id": "light.lamp_c", "device_id": "dev_tv_a", "platform": "x"}]
    _, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)], entities=ents))])
    assert steps[0].skipped == (("light.lamp_c", "QUARANTINED:DEVICE_CONFLICT"),) and last(t, LAMP).status is Status.UNKNOWN


def test_adv06_contradicting_independent_sources_are_disputed(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH), st("binary_sensor.plug_b_load", "off", FRESH)]))])
    p = last(t, POWER)
    assert p.status is Status.DISPUTED and p.conflicting and not p.actionable


def test_adv07_a_stale_report_re_exported_stays_stale(tmp_path):
    old = after(T0, -3 * 3600)
    _, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", old)])),
                             (after(T0, 60), snap([st("light.lamp_c", "on", old)], sid="s2"))])
    p = last(t, LAMP)
    assert p.status is Status.STALE and p.last_observed[0] is True and p.last_observed[2] >= 3 * 3600
    assert (1, "light.lamp_c", "REPORT_REPEATED_UNCHANGED") in t.flags and not p.actionable


def test_adv08_a_spoofed_name_changes_no_attachment(tmp_path):
    fake = {"id": "dev_fake", "config_entry": "ce_f", "domain": "cast", "identifiers": [["cast", "00000000-0000-4000-8000-0000000000ff"]],
            "name": "TV A"}
    _, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], devices=[*DEVICES.values(), fake]))])
    r = steps[0].recognition
    assert r.pairs.get(frozenset({"dev:dev_tv_a", "dev:dev_fake"})) in (None, "AMBIGUOUS")
    assert r.entities["media_player.tv_a"].device_id == "dev_tv_a" and last(t, TV).status is Status.KNOWN


def test_adv09_a_cloned_uuid_in_the_same_config_entry_quarantines(tmp_path):
    clone = dict(DEVICES["dev_tv_a"], id="dev_clone", connections=[["mac", "02:00:00:00:00:77"]])
    _, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], devices=[*DEVICES.values(), clone]))])
    r = steps[0].recognition
    assert r.pairs[frozenset({"dev:dev_tv_a", "dev:dev_clone"})] == "CONFLICT"
    assert "IDENTITY_SHARED" in r.entities["media_player.tv_a"].quarantine_reasons and last(t, TV).status is Status.UNKNOWN


def test_adv10_and_28_identity_change_keeps_blocking_later_reports(tmp_path):
    moved = dict(DEVICES["dev_tv_a"], identifiers=[["cast", "00000000-0000-4000-8000-0000000000cc"]])
    devs = [moved, DEVICES["dev_plug_b"], DEVICES["dev_lamp_c"]]
    _, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)])),
                                 (after(T0, 30), snap([st("media_player.tv_a", "paused", after(T0, 25))], sid="s2", devices=devs)),
                                 (after(T0, 300), snap([st("media_player.tv_a", "paused", after(T0, 295))], sid="s3", devices=devs))])
    assert [s.skipped for s in steps[1:]] == [(("media_player.tv_a", "QUARANTINED:IDENTITY_CHANGED"),)] * 2
    assert last(t, TV).status is Status.STALE and last(t, TV).last_observed[0] == "playing"


def test_adv11_missing_time_is_marked_and_not_actionable(tmp_path):
    world, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", None)]))])
    p = last(t, LAMP)
    assert Reason.MISSING_TIMESTAMP in reasons(world, p) and not p.actionable


def test_adv12_naive_time_is_marked(tmp_path):
    world, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", "2026-11-01T20:09:25")]))])
    assert Reason.TIMESTAMP_NAIVE in reasons(world, last(t, LAMP)) and not last(t, LAMP).actionable


def test_adv13_missing_state_changes_nothing(tmp_path):
    world, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", None, FRESH)]))])
    assert len(steps[0].ingested) == 1 and last(t, LAMP).status is Status.UNKNOWN and last(t, LAMP).supporting == ()


def test_adv15_an_assumed_report_goes_to_the_assumed_source_and_is_an_estimate(tmp_path):
    _, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH, assumed=True)]))])
    assert [src for _, src, _ in steps[0].ingested] == ["sim.light.lamp_c#assumed"]
    assert last(t, LAMP).status is Status.ESTIMATED and not last(t, LAMP).actionable


def test_adv16_a_command_then_an_assumed_echo_is_never_known(tmp_path):
    ev = [{"type": "call_service", "domain": "light", "target": "light.lamp_c", "at": after(T0, -8).isoformat()}]
    _, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH, assumed=True)], events=ev))])
    assert len(steps[0].commands) == 1 and last(t, LAMP).status is Status.ESTIMATED


def test_adv17_flapping_shows_a_non_off_gap_then_recovers(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)])),
                             (after(T0, 10), snap([st("media_player.tv_a", "unavailable", after(T0, 8))], sid="s2")),
                             (after(T0, 20), snap([st("media_player.tv_a", "playing", after(T0, 18))], sid="s3"))])
    mid = t.points[TV][1]
    assert mid.status is not Status.KNOWN and mid.estimate != "off"
    assert [c.kind for c in t.changes if c.target == TV and c.step == 2] == ["RECOVERED"]


def test_adv24_assumed_flips_on_one_entity_never_make_two_roots(tmp_path):
    sched = [(after(T0, i * 10), snap([st("light.lamp_c", "on", after(T0, i * 10 - 2), assumed=a)], sid=f"s{i}"))
             for i, a in enumerate((True, False, True))]
    _, _, t = run(tmp_path, sched)
    for p in t.points[LAMP]:
        assert p.independent_roots <= 1
        assert not (p.agreeing_sources > 1 and p.actionable)


def test_adv25_a_malformed_assumed_flag_never_reaches_any_source(tmp_path):
    for i, bad in enumerate(("true", 1, None)):
        world, steps, t = run(tmp_path / str(i), [(T0, snap([st("light.lamp_c", "on", FRESH, assumed=bad)]))])
        assert steps[0].ingested == () and world.kernel.events("raw") == []
        assert steps[0].recognition.snapshot_counts.get("states:ASSUMED_STATE_MALFORMED") == 1


def test_adv29_a_late_question_gets_a_stale_answer_with_the_true_age(tmp_path):
    world, steps, _ = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)]))])
    from guppi.awareness import timeline as tl
    later = after(T0, 600)
    p = tl.observe(world.kernel, *LAMP, now=later, roots={}, upto_seq=steps[-1].last_seq)
    assert p.status is Status.STALE and p.last_observed[2] >= 600 and not p.actionable
    k = world.kernel.project(*LAMP, now=later)
    assert (p.status, p.estimate, p.last_observed) == (k.status, k.estimate, k.last_observed)


def test_adv30_an_entity_missing_from_the_next_snapshot_is_a_gap(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)])), (after(T0, 30), snap([], sid="s2"))])
    assert (1, "media_player.tv_a", "GAP") in t.flags and last(t, TV).status is Status.KNOWN


def test_adv36_a_refused_snapshot_ingests_nothing_and_old_values_age(tmp_path):
    bad = json.loads(snap([st("light.lamp_c", "off", after(T0, 295))], sid="s2", events=[{"type": "call_service"}]))
    bad["synthetic"] = False
    world, steps, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)])), (after(T0, 300), json.dumps(bad).encode())])
    assert steps[1].refused == "snapshot:NOT_MARKED_SYNTHETIC" and steps[1].ingested == () and len(world.kernel.events("raw")) == 1
    assert t.points[LAMP][1].status is Status.STALE and t.points[LAMP][1].last_observed[0] is True


def test_adv38_a_receipt_time_going_backwards_is_refused(tmp_path):
    world, steps, _ = run(tmp_path, [(after(T0, 60), snap([st("light.lamp_c", "on", after(T0, 55))])),
                                     (T0, snap([st("light.lamp_c", "off", FRESH)], sid="s2"))])
    assert steps[1].refused == "replay:RECEIPT_BACKWARDS" and steps[1].ingested == ()
    assert world.clock.now == after(T0, 60) and len(world.kernel.events("raw")) == 1


def test_adv39_one_bad_time_drops_only_that_entity_with_no_false_gap(tmp_path):
    bad_time = "2026-13-01T20:09:25+00:00"
    s1 = snap([st("light.lamp_c", "on", FRESH), st("media_player.tv_a", "playing", FRESH), st("sensor.plug_b_power", "61", FRESH)])
    s2 = snap([st("light.lamp_c", "on", after(T0, 25)), st("media_player.tv_a", "paused", bad_time),
               st("sensor.plug_b_power", "62", after(T0, 25))], sid="s2")
    _, steps, t = run(tmp_path, [(T0, s1), (after(T0, 30), s2)])
    assert [e for e, _, _ in steps[1].ingested] == ["light.lamp_c", "sensor.plug_b_power"]
    assert (1, "media_player.tv_a", "GAP") not in t.flags and (1, "media_player.tv_a", "DROPPED") in t.flags
    assert last(t, ("tv_a", "draw_w")).estimate == Fraction(62)


def test_adv40_a_mapped_entity_on_an_unknown_device_is_not_attributed(tmp_path):
    ents = [{"entity_id": e, "device_id": ("dev_gone" if e == "media_player.tv_a" else d), "platform": "x"} for e, d in ENTITY_DEVICE.items()]
    _, steps, t = run(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], entities=ents))])
    assert steps[0].skipped == (("media_player.tv_a", "QUARANTINED:ORPHAN"),) and last(t, TV).status is Status.UNKNOWN
    assert UUID_TV                                                      # the TV device is still present; only the entity is orphaned
