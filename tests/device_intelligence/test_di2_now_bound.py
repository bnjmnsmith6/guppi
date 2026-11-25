"""DI-2: answers at a ``now`` earlier than the last snapshot read only what had arrived by then.

The DI-3 review (Bedrock F2) found that DI-3 inherited this from DI-2: ``household.point`` and the other DI-2 functions read every
step of the scene, so a ``now`` earlier than the last snapshot still counted the later snapshots and the observations received after
``now``.  Spec principle (DI-2 section 3, "Answers at now"): every DI-2 answer at ``now`` is the answer of the scene as it stood at
``now``, the longest run of steps, in arrival order, received at or before ``now``.  A ``now`` before the first receipt is refused
(``household:NOW_BEFORE_FIRST``) by every function that reads the kernel at ``now``; ``changes`` answers it (nothing had arrived).

The oracle is the same world replayed with only the receipts at or before ``now``: an answer from the full scene at ``now`` must
equal the answer from that shorter replay at ``now``.  Synthetic only, offline.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh

US = timedelta(microseconds=1)
SCHEDULE = [
    (h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")),
    (h.at(20), h.snap(h.fresh_all(h.at(15), lamp_c="off", lamp_e="on", media="paused", draw="3", load="off"), sid="s2")),
    (h.at(35), h.snap(h.fresh_all(h.at(30), lamp_c="on", spk="playing", switch_f="on"), sid="s3")),
]
REFUSED = (h.at(40), b"not a snapshot")          # a refused receipt after the last snapshot


def _everything(sc, now):
    rooms = h.layout()
    res = sorted(hh.resources(sc))
    targets = sorted({r.target for r in sc.routes.values()})
    return {
        "point": [hh.point(sc, t, now) for t in targets],
        "staleness": hh.staleness(sc, now=now),
        "conflicts": hh.conflicts(sc, rooms, now=now),
        "is_on": [answers.is_on(sc, rooms, r, now=now) for r in res],
        "freshness_lines": answers.freshness_lines(sc, now=now),
        "conflict_lines": answers.conflict_lines(sc, rooms, now=now),
        "changes": [answers.changes(sc, rooms, room, since=h.at(0), now=now) for room in sorted(set(rooms.values()))],
    }


def _as_of(tmp_path, schedule, now, name):
    """The same world, replayed with only the receipts at or before ``now``."""
    return h.scene(tmp_path / name, [(t, p) for t, p in schedule if t <= now])


CASES = {
    "between_snapshots": h.at(12),
    "one_microsecond_before_a_receipt": h.at(20) - US,
    "exactly_at_a_receipt": h.at(20),
    "one_microsecond_after_a_receipt": h.at(20) + US,
    "between_the_last_two_snapshots": h.at(30),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_an_answer_at_an_earlier_now_reads_only_what_had_arrived_by_then(tmp_path, case):
    now = CASES[case]
    full = h.scene(tmp_path / "full", SCHEDULE)
    want = _everything(_as_of(tmp_path, SCHEDULE, now, "as-of"), now)
    got = _everything(full, now)
    for key in want:
        assert got[key] == want[key], key


def test_a_receipt_exactly_at_now_counts_and_one_a_microsecond_later_does_not(tmp_path):
    full = h.scene(tmp_path, SCHEDULE)
    lamp = ("lamp_c", "power")
    at_receipt = hh.point(full, lamp, h.at(20))
    just_before = hh.point(full, lamp, h.at(20) - US)
    assert at_receipt.estimate != just_before.estimate          # s2 turned Lamp C off at receipt 20: counted at 20, not at 20 - 1us
    assert just_before.estimate == hh.point(full, lamp, h.at(19)).estimate


def test_a_now_before_the_first_receipt_is_refused_and_never_reads_later_data(tmp_path):
    full = h.scene(tmp_path, SCHEDULE)
    rooms, now = h.layout(), h.at(2)
    calls = [lambda: hh.point(full, ("lamp_c", "power"), now), lambda: hh.staleness(full, now=now),
             lambda: hh.conflicts(full, rooms, now=now), lambda: answers.is_on(full, rooms, "lamp_c", now=now),
             lambda: answers.freshness_lines(full, now=now), lambda: answers.conflict_lines(full, rooms, now=now)]
    for call in calls:
        with pytest.raises(ValueError, match="^household:NOW_BEFORE_FIRST$"):
            call()
    none = h.scene(tmp_path / "none", [])
    for room in sorted(set(rooms.values())):          # a change answer before anything arrived: no change, as with no receipts
        assert answers.changes(full, rooms, room, since=h.at(0), now=now) == answers.changes(none, rooms, room, since=h.at(0), now=now)
    assert hh.at_now(full, h.at(5)).steps == full.steps[:1]          # the first receipt itself is at or before now


def test_a_scene_with_no_receipts_is_answered_as_before(tmp_path):
    empty = h.scene(tmp_path, [])
    assert hh.at_now(empty, h.at(2)) is empty
    assert set(hh.staleness(empty, now=h.at(2)).entities.values()) == {"NO_REPORT"}


def test_a_refused_first_receipt_bounds_the_kernel_before_any_snapshot(tmp_path):
    """A refused receipt reached no kernel, so a ``now`` after it and before the first snapshot is answered, from nothing."""
    sched = [(h.at(3), b"not a snapshot")] + SCHEDULE
    full = h.scene(tmp_path / "full", sched)
    now = h.at(4)
    assert _everything(full, now) == _everything(_as_of(tmp_path, sched, now, "as-of"), now)
    assert set(hh.staleness(full, now=now).entities.values()) == {"NO_REPORT"}


def test_now_at_or_after_the_last_receipt_is_unchanged(tmp_path):
    """The bound never changes an answer for a ``now`` at or after the last receipt (here, after a refused one too)."""
    sched = SCHEDULE + [REFUSED]
    full = h.scene(tmp_path / "full", sched)
    for now in (h.at(40), h.at(40) + US, h.at(900)):
        assert _everything(full, now) == _everything(_as_of(tmp_path, sched, now, f"as-of-{now.timestamp()}"), now)


def test_a_refused_receipt_after_now_is_not_read(tmp_path):
    sched = SCHEDULE + [REFUSED]
    full = h.scene(tmp_path / "full", sched)
    now = h.at(37)
    assert _everything(full, now) == _everything(_as_of(tmp_path, sched, now, "as-of"), now)


def test_the_bound_is_idempotent_and_keeps_the_scene_when_nothing_is_cut(tmp_path):
    full = h.scene(tmp_path, SCHEDULE)
    assert hh.upto(full, h.at(35)) is full
    cut = hh.upto(full, h.at(20))
    assert [s.received_at for s in cut.steps] == [h.at(5), h.at(20)]
    assert hh.upto(cut, h.at(20)) is cut
    with pytest.raises(ValueError, match="^household:NOW_BEFORE_FIRST$"):   # upto itself refuses an empty cut (Bedrock delta 2 SF1)
        hh.upto(full, h.at(2))


def test_the_bound_follows_arrival_order_past_a_backwards_receipt(tmp_path):
    """A receipt stamped earlier than one already received is refused (BACKWARDS) in arrival order; its stamp is not trusted to place
    it before the later snapshot, so a ``now`` before that snapshot does not read it either."""
    sched = [SCHEDULE[0], SCHEDULE[1], (h.at(12), h.snap(h.fresh_all(h.at(11), lamp_c="off"), sid="back"))]
    full = h.scene(tmp_path, sched)
    assert full.steps[2].refused is not None
    assert [s.index for s in hh.upto(full, h.at(15)).steps] == [0]
    assert [s.index for s in hh.upto(full, h.at(20)).steps] == [0, 1, 2]


def test_a_naive_now_is_still_refused_with_the_same_error(tmp_path):
    full = h.scene(tmp_path, SCHEDULE)
    with pytest.raises(ValueError, match="timezone-aware"):
        hh.point(full, ("lamp_c", "power"), h.at(20).replace(tzinfo=None))


def test_the_spec_states_the_answers_at_now_rule():
    text = " ".join((Path(__file__).resolve().parents[2] / "docs" / "integration" / "DI-2-SPEC.md").read_text().split())
    assert "**Answers at now**" in text
    assert 'ValueError("household:NOW_BEFORE_FIRST")' in text
    assert "with `upto_seq` of the last replay step received at or before `now`" in text
    assert "`household.upto` itself refuses that `now` with the same error" in text


# --- the bound is applied by every public function itself, not only through point() (statement-deletion probes D2, D5, D7) ---

TV_Z = {"id": "dev_tv_z", "config_entry": "ce_cast", "domain": "cast", "identifiers": [["cast", h.UUID_TV]],
        "manufacturer": "Vendor-Z", "model": "TV-Z", "name": "TV Z"}
ENTS_Z = [{"entity_id": e, "device_id": d, "platform": "x"} for e, d in h.ENTITY_DEVICE.items()] + [
    {"entity_id": "media_player.tv_z", "device_id": "dev_tv_z", "platform": "x"}]


def _registry_change_schedule():
    """s1: TV Z shares TV A's identity (an IDENTITY conflict).  s2, later: TV A is renamed and Lamp C is listed under Lamp E's device
    (so the latest step sets Lamp C aside).  Neither registry change had arrived at a now between them."""
    states = h.fresh_all(h.at(0)) + [h.st("media_player.tv_z", "playing", h.at(0))]
    devs1 = list(h.DEVICES.values()) + [TV_Z]
    devs2 = [dict(d, name="TV A renamed") if d["id"] == "dev_tv_a" else d for d in devs1]
    ents2 = [dict(e, device_id="dev_lamp_e") if e["entity_id"] == "light.lamp_c" else e for e in ENTS_Z]
    states2 = h.fresh_all(h.at(15)) + [h.st("media_player.tv_z", "playing", h.at(15))]
    return [(h.at(5), h.snap(states, sid="r1", devices=devs1, entities=ENTS_Z)),
            (h.at(20), h.snap(states2, sid="r2", devices=devs2, entities=ents2))]


def test_staleness_and_conflict_lines_use_the_registry_as_it_stood_at_now(tmp_path):
    sched = _registry_change_schedule()
    full = h.scene(tmp_path / "full", sched)
    now = h.at(12)
    asof = _as_of(tmp_path, sched, now, "as-of")
    assert hh.staleness(full, now=now) == hh.staleness(asof, now=now)
    assert hh.staleness(full, now=now).sources["sim.light.lamp_c"].verdict != "SET_ASIDE"
    ident = [x for x in answers.conflict_lines(full, h.layout(), now=now) if x.template == "HH_CONF_IDENTITY"]
    assert ident and all("renamed" not in x.text for x in ident)
    assert answers.conflict_lines(full, h.layout(), now=now) == answers.conflict_lines(asof, h.layout(), now=now)
    assert hh.staleness(full, now=h.at(25)).sources["sim.light.lamp_c"].verdict == "SET_ASIDE"     # and after s2 it has arrived


def test_changes_does_not_read_a_backwards_refusal_that_arrived_after_now(tmp_path):
    """Arrival order: the refused BACKWARDS receipt (stamped 12) arrived after the snapshot received at 20, so at now = 15 it had not
    arrived; "what changed" at 15 is the answer of the scene with only the first snapshot (no refused-snapshot note)."""
    back = (h.at(12), h.snap(h.fresh_all(h.at(11), lamp_c="off"), sid="back"))
    full = h.scene(tmp_path / "full", [SCHEDULE[0], SCHEDULE[1], back])
    first = h.scene(tmp_path / "first", [SCHEDULE[0]])
    rooms = h.layout()
    for room in sorted(set(rooms.values())):
        got = answers.changes(full, rooms, room, since=h.at(0), now=h.at(15))
        assert got == answers.changes(first, rooms, room, since=h.at(0), now=h.at(15))
        assert "HH_ROOM_REFUSED" not in [x.template for x in got.lines]


# --- Bedrock delta 2 SF1: upto is public, so an early pre-cut scene must never reach a now-function as "no receipts" ---

EARLY = [h.at(2), h.at(5) - US]          # before the first receipt (at 5 s), including one microsecond before it


@pytest.mark.parametrize("now", EARLY, ids=["well_before", "one_microsecond_before"])
@pytest.mark.parametrize("entry", ["point", "staleness", "conflicts", "is_on", "freshness_lines", "conflict_lines"])
def test_an_early_pre_cut_scene_is_refused_by_every_public_entry_point(tmp_path, entry, now):
    full = h.scene(tmp_path, SCHEDULE)
    rooms = h.layout()
    calls = {
        "point": lambda sc: hh.point(sc, ("lamp_c", "power"), now),
        "staleness": lambda sc: hh.staleness(sc, now=now),
        "conflicts": lambda sc: hh.conflicts(sc, rooms, now=now),
        "is_on": lambda sc: answers.is_on(sc, rooms, "lamp_c", now=now),
        "freshness_lines": lambda sc: answers.freshness_lines(sc, now=now),
        "conflict_lines": lambda sc: answers.conflict_lines(sc, rooms, now=now),
    }
    with pytest.raises(ValueError, match="^household:NOW_BEFORE_FIRST$"):
        calls[entry](hh.upto(full, now))            # the pre-cut scene: refused, never answered from data received after now
    with pytest.raises(ValueError, match="^household:NOW_BEFORE_FIRST$"):
        calls[entry](full)                          # the full scene: refused as before


def test_upto_refuses_only_an_empty_cut_of_a_scene_that_has_receipts(tmp_path):
    full = h.scene(tmp_path / "full", SCHEDULE)
    empty = h.scene(tmp_path / "none", [])
    assert hh.upto(empty, h.at(2)) is empty                          # no receipts at all: answered as before
    assert [s.received_at for s in hh.upto(full, h.at(5)).steps] == [h.at(5)]     # the first receipt itself counts
    with pytest.raises(ValueError, match="^household:NOW_BEFORE_FIRST$"):
        hh.upto(full, h.at(5) - US)


def test_changes_still_answers_an_early_now_as_no_change(tmp_path):
    full = h.scene(tmp_path / "full", SCHEDULE)
    none = h.scene(tmp_path / "none", [])
    rooms = h.layout()
    for now in EARLY:
        for room in sorted(set(rooms.values())):
            got = answers.changes(full, rooms, room, since=h.at(0), now=now)
            assert got == answers.changes(none, rooms, room, since=h.at(0), now=now)
            assert got.short.template == "HH_ROOM_NONE"


def test_changes_catches_only_the_now_before_first_refusal(tmp_path, monkeypatch):
    """Deletion probe P3: ``changes`` catches NOW_BEFORE_FIRST by name, never every ValueError ``upto`` could raise."""
    full = h.scene(tmp_path, SCHEDULE)
    rooms = h.layout()
    room = sorted(set(rooms.values()))[0]

    def other(scene, now):
        raise ValueError("household:SOMETHING_ELSE")

    monkeypatch.setattr(hh, "upto", other)
    with pytest.raises(ValueError, match="^household:SOMETHING_ELSE$"):
        answers.changes(full, rooms, room, since=h.at(0), now=h.at(30))
