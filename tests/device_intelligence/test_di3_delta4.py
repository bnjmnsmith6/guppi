"""DI-3 on top of #44: ``tracking._upto`` takes its prefix from DI-2's ``household.upto`` (one cut rule, one place).

Ben's early-now rule (2026-11-26, relayed via Bedrock): DI-2 refuses a ``now`` before the first receipt with
``household:NOW_BEFORE_FIRST``; DI-3 answers it as "nothing yet" and never builds an empty scene.  Both specs state this.
So ``_upto`` calls ``household.upto``, catches only that refusal and returns ``None``; any other refusal is raised.
Synthetic only, offline.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

import di2_world as h
import di3_world as d
from guppi.awareness import household as hh
from guppi.awareness import tracking as tr

US = timedelta(microseconds=1)
DOCS = Path(__file__).resolve().parents[2] / "docs" / "integration"


def _scene(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), tv_power="on"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap(h.fresh_all(h.at(30), tv_power="off", load="on"), "s1", events=[d.cmd(d.LAMP_C, h.at(31))])
    return h.scene(tmp_path, [(h.at(5), s0), (h.at(35), s1)])


@pytest.mark.parametrize("now", (h.at(5), h.at(12), h.at(35), h.at(400)))
def test_d4_01_upto_is_household_upto(tmp_path, monkeypatch, now):
    sc = _scene(tmp_path)
    calls = []
    real = hh.upto

    def spy(scene, at):
        calls.append(at)
        return real(scene, at)
    monkeypatch.setattr(hh, "upto", spy)
    assert tr._upto(sc, now) is real(sc, now) if now >= h.at(35) else tr._upto(sc, now) == real(sc, now)
    assert calls and set(calls) == {now}


@pytest.mark.parametrize("now", (h.at(4), h.at(5) - US))
def test_d4_02_only_now_before_first_becomes_nothing_yet(tmp_path, now):
    sc = _scene(tmp_path)
    with pytest.raises(ValueError, match="^household:NOW_BEFORE_FIRST$"):
        hh.upto(sc, now)                                       # DI-2 refuses
    assert tr._upto(sc, now) is None                           # DI-3: nothing yet, never an empty scene


def test_d4_03_any_other_refusal_from_household_upto_is_raised(tmp_path, monkeypatch):
    sc = _scene(tmp_path)

    def other(scene, at):
        raise ValueError("household:SOMETHING_ELSE")
    monkeypatch.setattr(hh, "upto", other)
    for call in (lambda: tr._upto(sc, h.at(12)), lambda: tr.silence(sc, now=h.at(12)), lambda: tr.followups(sc, now=h.at(12)),
                 lambda: tr.power_basis(sc, "tv_a", now=h.at(12))):
        with pytest.raises(ValueError, match="^household:SOMETHING_ELSE$"):
            call()


def test_d4_04_a_scene_with_no_steps_is_still_nothing_yet(tmp_path):
    sc = h.scene(tmp_path, [])
    assert tr._upto(sc, h.at(4)) is None                       # DI-3 keeps "nothing yet" here; DI-2 answers this scene as before


def test_d4_05_both_specs_state_the_early_now_split():
    di3 = " ".join((DOCS / "DI-3-SPEC.md").read_text().split())
    di2 = " ".join((DOCS / "DI-2-SPEC.md").read_text().split())
    rule = ("DI-2 refuses a `now` before the first receipt with `household:NOW_BEFORE_FIRST`; DI-3 answers it as \"nothing yet\" "
            "and never builds an empty scene")
    assert rule in di3 and rule in di2
    assert "Ben, 2026-11-26" in di3 and "Ben, 2026-11-26" in di2
    assert "catches only its `household:NOW_BEFORE_FIRST` refusal" in di3
    assert "Known limitation (inherited" not in di3            # DI-2's point() is cut at now since #44
    assert "M1's `explain`, called directly, is not cut at `now`" in di3
    assert "is not changed (see section 7)" not in di3
