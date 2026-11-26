"""DI-3 delta 2 (Bedrock, followups-delta3 review, check 2 residual): RED-FIRST tests, written before the tracking.py fix.

Residual: the private ``tracking._upto`` returned a step-less cut that still carried the whole kernel.  Fed into a DI-2 function
(``answers.is_on``, ``answers.freshness_lines``) it answered from snapshots received after ``now`` (``HH_SHORT_REPORTED``, "current").
No caller did this, but the cut existed.  Fail closed: an empty cut is never built (``_upto`` returns ``None``), so it cannot be fed
to DI-2 as if it were data, and no DI-3 function hands a step-less scene to DI-2.  Every public DI-3 answer stays the same; no new
template, wording or reason label.

D2-01..05: the residual.  D2-10..15: adversarial checks on the Cast "playing" case (spec principle 5: a media session is never power
evidence and never a second device) at early, before-first-receipt and exact-receipt times."""
from __future__ import annotations

from datetime import timedelta

import pytest

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import answers as A
from guppi.awareness import tracking as tr
from guppi.kernel import Status

US = timedelta(microseconds=1)
FIRST, LATER = h.at(5), h.at(35)
EARLY = (h.at(0), h.at(4), FIRST - US)                       # all before the first receipt
CAST = d.SRC[d.TV_MEDIA]                                     # the TV's Cast media-session source ("playing")


def _two_step_scene(tmp_path):
    """Receipts at 5 s and 35 s; the TV reports power "on" and Cast "playing" in both."""
    return h.scene(tmp_path, [(FIRST, d.snap(h.fresh_all(h.at(0), tv_power="on"), "s0")),
                              (LATER, d.snap(h.fresh_all(h.at(30), tv_power="on"), "s1"))])


def _public(sc, now):
    out = {"silence": tr.silence(sc, now=now), "silence_lines": tr.silence_lines(sc, now=now),
           "followups": tr.followups(sc, now=now), "followup_lines": tr.followup_lines(sc, now=now)}
    for r in sorted(tr.hh.resources(sc)):
        out[f"power_basis:{r}"] = tr.power_basis(sc, r, now=now)
        out[f"power_lines:{r}"] = tr.power_lines(sc, r, now=now)
    return out


# --------------------------------------------------------------------------- D2-01..05: the empty cut (residual)

@pytest.mark.parametrize("now", EARLY)
def test_d2_01_no_step_at_or_before_now_gives_no_cut_at_all(tmp_path, now):
    sc = _two_step_scene(tmp_path)
    assert tr._upto(sc, now) is None                           # 460cc02: a 0-step scene that still holds the whole kernel


def test_d2_02_a_cut_from_before_the_first_receipt_cannot_answer_is_on(tmp_path):
    sc = _two_step_scene(tmp_path)
    assert A.is_on(sc, h.layout(), "tv_a", now=LATER).short.template.startswith("HH_SHORT_REPORTED")   # control: real data, an answer
    with pytest.raises((AttributeError, TypeError)):
        A.is_on(tr._upto(sc, h.at(4)), h.layout(), "tv_a", now=h.at(4))   # 460cc02: HH_SHORT_REPORTED from the 35 s snapshot


def test_d2_03_a_cut_from_before_the_first_receipt_cannot_answer_freshness(tmp_path):
    sc = _two_step_scene(tmp_path)
    with pytest.raises((AttributeError, TypeError)):
        A.freshness_lines(tr._upto(sc, FIRST - US), now=FIRST - US)       # 460cc02: "current" from later reports


_SPIED = ("resources", "roots_of", "point", "staleness", "latest_step", "conflicts")


@pytest.mark.parametrize("now", EARLY)
def test_d2_04_no_di3_answer_hands_di2_a_step_less_scene(tmp_path, monkeypatch, now):
    """A contract breach, not a leak: at 460cc02 ``followups`` handed the empty cut to ``household.roots_of`` and
    ``verified_roots``, which read only routes and an empty step tuple, so nothing from after ``now`` came out.  Kept strict because DI-2
    internals may change (#44); a step-less scene must never reach DI-2 at all."""
    sc = _two_step_scene(tmp_path)
    expected = _public(sc, now)
    seen = []
    for fn in _SPIED:
        real = getattr(tr.hh, fn)

        def spy(scene, *a, _real=real, _fn=fn, **k):
            seen.append((_fn, len(scene.steps)))
            return _real(scene, *a, **k)
        monkeypatch.setattr(tr.hh, fn, spy)
    real_vr = tr.verified_roots

    def spy_vr(steps, *a, **k):
        seen.append(("verified_roots", len(steps)))
        return real_vr(steps, *a, **k)
    monkeypatch.setattr(tr, "verified_roots", spy_vr)
    assert _public(sc, now) == expected                        # the spies change nothing
    assert seen and all(n > 0 for _, n in seen), [x for x in seen if x[1] == 0]   # 460cc02: followups passes the empty cut (contract breach)


@pytest.mark.parametrize("now", (FIRST, FIRST + US, h.at(34), LATER - US, LATER, h.at(400)))
def test_d2_05_a_cut_with_steps_is_the_received_prefix_and_keeps_everything_else(tmp_path, now):
    sc = _two_step_scene(tmp_path)
    cut = tr._upto(sc, now)
    k = 1 if now < LATER else 2
    assert cut is not None and cut.steps == sc.steps[:k]
    assert (cut.kernel, cut.names, cut.routes, cut.links, cut.specs) == (sc.kernel, sc.names, sc.routes, sc.links, sc.specs)


def test_d2_06_the_early_public_answers_are_unchanged(tmp_path):
    """The answers before the first receipt, pinned (same as d1_14 plus the Cast source): nothing is known, nothing counted."""
    sc = _two_step_scene(tmp_path)
    for now in EARLY:
        sil = tr.silence(sc, now=now)
        assert {(s.verdict, s.last_step, s.silent_steps, s.refused_steps, s.siblings, s.kernel_verdict) for s in sil.values()} == \
            {("NEVER_REPORTED", None, 0, 0, (), "NO_REPORT")}
        lines = tr.silence_lines(sc, now=now)
        oracle.lines_ok(lines)
        assert {x.template for x in lines} <= {"TR_NEVER", "TR_NEVER_ASSUMED"} and {dict(x.slots)["n"] for x in lines} == {"0"}
        assert len(lines) == len(sil)
        assert tr.followups(sc, now=now) == () and tr.followup_lines(sc, now=now) == ()
        for r in sorted(tr.hh.resources(sc)):
            pb = tr.power_basis(sc, r, now=now)
            if (r, "power") in sc.specs:
                assert (pb.verdict, pb.status, pb.devices, pb.media, pb.media_same_device) == ("NOT_CURRENT", Status.UNKNOWN, (), (), ())
                assert [x.template for x in tr.power_lines(sc, r, now=now)] == ["TR_PWR_NOT_CURRENT"]
            else:
                assert pb.verdict == "NO_POWER_PROPERTY"


# --------------------------------------------------------------------------- D2-10..15: the Cast "playing" case, early and at receipt

def _cast_scene(tmp_path, *, playing_received=LATER, power=None):
    """The TV: Cast "playing" arrives only in the snapshot received at ``playing_received``; the first snapshot has no Cast report."""
    s0 = d.snap(h.fresh_all(h.at(0), media=None, tv_power=power, draw=None, load=None), "s0",
                events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.TV_MEDIA, "playing", playing_received - timedelta(seconds=2))], "s1")
    return h.scene(tmp_path, [(FIRST, s0), (playing_received, s1)])


def _text(lines):
    oracle.lines_ok(lines)
    return " ".join(x.text for x in lines)


@pytest.mark.parametrize("now", EARLY)
def test_d2_10_cast_playing_before_the_first_receipt_is_nothing(tmp_path, now):
    sc = _two_step_scene(tmp_path)                             # "playing" is in both snapshots
    pb = tr.power_basis(sc, "tv_a", now=now)
    assert (pb.verdict, pb.status, pb.devices, pb.media) == ("NOT_CURRENT", Status.UNKNOWN, (), ())
    assert "playing" not in _text(tr.power_lines(sc, "tv_a", now=now))
    assert tr.silence(sc, now=now)[CAST].verdict == "NEVER_REPORTED"
    assert "playing" not in _text(tr.silence_lines(sc, now=now))


@pytest.mark.parametrize("now", (FIRST, h.at(20), LATER - US))
def test_d2_11_cast_playing_received_after_now_is_not_listed_anywhere(tmp_path, now):
    sc = _cast_scene(tmp_path)
    pb = tr.power_basis(sc, "tv_a", now=now)
    assert pb.media == () and pb.media_same_device == ()
    assert "playing" not in _text(tr.power_lines(sc, "tv_a", now=now))
    fu = tr.followups(sc, now=now)
    assert len(fu) == 1 and fu[0].outcome == "UNVERIFIED"
    assert not any(i.relation == "MEDIA_SESSION" for i in fu[0].items)
    assert "playing" not in _text(tr.followup_lines(sc, now=now))
    assert tr.silence(sc, now=now)[CAST].verdict == "NEVER_REPORTED"


def test_d2_12_cast_playing_at_its_exact_receipt_is_listed_as_media_only(tmp_path):
    sc = _cast_scene(tmp_path)
    pb = tr.power_basis(sc, "tv_a", now=LATER)
    assert [m.value for m in pb.media] == ["playing"] and pb.devices == ()
    assert pb.verdict != "ONE_DEVICE" and pb.verdict != "SEPARATE_DEVICES"
    tids = [x.template for x in tr.power_lines(sc, "tv_a", now=LATER)]
    assert "TR_PWR_MEDIA" in tids or "TR_PWR_MEDIA_SAME" in tids
    fu = tr.followups(sc, now=LATER)[0]
    assert [i.relation for i in fu.items if i.target == ("tv_a", "media_state")] == ["MEDIA_SESSION"]
    assert fu.evidence == "DERIVED_ONLY" and fu.outcome == "UNVERIFIED"
    assert tr.followup_lines(sc, now=LATER)[-1].template == "TR_FU_DERIVED"


@pytest.mark.parametrize("power", (None, "on", "off"))
def test_d2_13_cast_playing_never_changes_the_power_verdict_or_device_count(tmp_path, power):
    with_cast = _cast_scene(tmp_path / "a", power=power)
    s0 = d.snap(h.fresh_all(h.at(0), media=None, tv_power=power, draw=None, load=None), "s0",
                events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    without = h.scene(tmp_path / "b", [(FIRST, s0), (LATER, d.snap([], "s1"))])
    for now in (*EARLY, FIRST, LATER - US, LATER, h.at(60)):
        a, b = tr.power_basis(with_cast, "tv_a", now=now), tr.power_basis(without, "tv_a", now=now)
        assert (a.verdict, a.status, a.devices) == (b.verdict, b.status, b.devices), now
        assert b.media == ()


def test_d2_14_cast_playing_received_one_microsecond_after_now_is_ignored(tmp_path):
    sc = _cast_scene(tmp_path, playing_received=h.at(12))
    assert tr.power_basis(sc, "tv_a", now=h.at(12) - US).media == ()
    assert [m.value for m in tr.power_basis(sc, "tv_a", now=h.at(12)).media] == ["playing"]          # control: at receipt
    assert tr.followups(sc, now=h.at(12) - US)[0].evidence == "NONE_AFTER"
    assert tr.followups(sc, now=h.at(12))[0].evidence == "DERIVED_ONLY"


def test_d2_15_cast_playing_is_never_a_separate_device_even_with_a_separate_power_report(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), media=None, draw=None, load=None), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.TV_MEDIA, "playing", h.at(8)), h.st(d.PLUG_LOAD, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(FIRST, s0), (h.at(10), s1)])
    for now in (h.at(10) - US, h.at(10)):
        fu = tr.followups(sc, now=now)[0]
        media = [i for i in fu.items if i.target == ("tv_a", "media_state")]
        assert all(i.relation == "MEDIA_SESSION" for i in media)
        pb = tr.power_basis(sc, "tv_a", now=now)
        assert "dev_tv_a" not in pb.devices and pb.media_same_device == ()   # the Cast session never counts as a power device
    assert tr.followups(sc, now=h.at(10) - US)[0].evidence == "NONE_AFTER"
    assert tr.followups(sc, now=h.at(10))[0].evidence == "SEPARATE_DEVICE_AFTER"
