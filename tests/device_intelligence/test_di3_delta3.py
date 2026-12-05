"""DI-3 delta 3 (Bedrock di3-delta2 review, S1): RED-FIRST test, written before the tracking.py change.

S1: on its no-cut branch ``power_lines`` rebound ``scene`` to the FULL scene, including steps received after ``now``.  Safe only
because the power result is empty there; a later device lookup on that branch would read the future, and D2-04 (0-step scenes
only) would not see it.  Contract: no DI-3 helper and no DI-2 function that DI-3 calls receives a scene holding a step received
after ``now``.  The one exemption is ``household.resources`` in ``power_basis``'s unknown-resource check, which must work before
any receipt and reads only ``specs`` and ``routes``.

D3-01: the contract, by spies (red at 42cfcbf: ``power_lines`` passes the full scene to ``_name``; ``silence_lines`` passes it to
``_entity_of``).  D3-02: steps received after ``now`` are replaced by poison steps that raise on any field but ``received_at``;
every public DI-3 answer is still produced and unchanged.  No new template, wording or reason label."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

import di2_world as h
import di3_world as d
from guppi.awareness import tracking as tr

US = timedelta(microseconds=1)
NOWS = (h.at(4), h.at(5) - US, h.at(5), h.at(12), h.at(35) - US, h.at(35), h.at(400))   # before, at and between the receipts


def _scene(tmp_path):
    """Receipts at 5 s and 35 s; the second carries a TV command, Cast "playing", Plug B load and a later TV power report."""
    s0 = d.snap(h.fresh_all(h.at(0), tv_power="on"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap(h.fresh_all(h.at(30), tv_power="off", load="on"), "s1", events=[d.cmd(d.LAMP_C, h.at(31))])
    return h.scene(tmp_path, [(h.at(5), s0), (h.at(35), s1)])


def _public(sc, now, resources):
    out = [tr.silence(sc, now=now), tr.silence_lines(sc, now=now), tr.followups(sc, now=now), tr.followup_lines(sc, now=now)]
    for r in resources:
        out += [tr.power_basis(sc, r, now=now), tr.power_lines(sc, r, now=now)]
    return out


_TR_HELPERS = ("_name", "_device", "_entity_of", "_item_line")
_HH = ("roots_of", "point", "staleness", "latest_step", "conflicts")


@pytest.mark.parametrize("now", NOWS)
def test_d3_01_no_helper_receives_a_scene_with_a_step_after_now(tmp_path, monkeypatch, now):
    sc = _scene(tmp_path)
    resources = sorted(tr.hh.resources(sc))
    expected = _public(sc, now, resources)
    breaches = []

    def watch(where, steps):
        late = [s.index for s in steps if s.received_at > now]
        if late:
            breaches.append((where, late))

    for mod, names in ((tr, _TR_HELPERS), (tr.hh, _HH)):
        for fn in names:
            real = getattr(mod, fn)

            def spy(scene, *a, _real=real, _fn=fn, **k):
                watch(_fn, scene.steps)
                return _real(scene, *a, **k)
            monkeypatch.setattr(mod, fn, spy)
    real_vr = tr.verified_roots

    def spy_vr(steps, *a, **k):
        watch("verified_roots", steps)
        return real_vr(steps, *a, **k)
    monkeypatch.setattr(tr, "verified_roots", spy_vr)
    assert _public(sc, now, resources) == expected             # the spies change nothing
    assert breaches == []                                      # 42cfcbf: power_lines -> _name, silence_lines -> _entity_of


class _Poison:
    """A step received after ``now``: only its receipt time may be read."""

    def __init__(self, step):
        object.__setattr__(self, "_step", step)

    def __getattr__(self, name):
        if name == "received_at":
            return self._step.received_at
        raise AssertionError(f"a step received after now was read: .{name}")


@pytest.mark.parametrize("now", NOWS)
def test_d3_02_no_field_of_a_step_received_after_now_is_read(tmp_path, now):
    sc = _scene(tmp_path)
    resources = sorted(tr.hh.resources(sc))
    expected = _public(sc, now, resources)
    poisoned = replace(sc, steps=tuple(s if s.received_at <= now else _Poison(s) for s in sc.steps))
    assert _public(poisoned, now, resources) == expected


def test_d3_03_an_unknown_resource_is_refused_before_and_after_the_first_receipt(tmp_path):
    sc = _scene(tmp_path)
    for now in (h.at(4), h.at(35)):
        for fn in (tr.power_basis, tr.power_lines):
            with pytest.raises(ValueError):
                fn(sc, "no_such_resource", now=now)
