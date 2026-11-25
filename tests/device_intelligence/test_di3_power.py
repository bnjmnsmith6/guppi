"""DI-3 (offline observation tracking): how many separate devices stand behind a power answer (spec 4.3; plan T3-30..36).
Written before the code.  A media session is never power evidence and never a second device (the TCL Cast acceptance case)."""
from __future__ import annotations

import re

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr
from guppi.kernel import Status


def _ask(tmp_path, states, resource="tv_a", now=None, man=None, received=None):
    sc = h.scene(tmp_path, [(received or h.at(5), d.snap(states, "s0"))], man=man)
    now = now or h.at(10)
    pb = tr.power_basis(sc, resource, now=now)
    lines = tr.power_lines(sc, resource, now=now)
    oracle.lines_ok(lines)
    return pb, lines


def _never_power_on(lines):
    for x in lines:
        if x.template.startswith("TR_PWR") and x.template not in ("TR_PWR_MEDIA", "TR_PWR_MEDIA_SAME"):
            assert '"on"' not in x.text and '"playing"' not in x.text, x.text


def test_t3_30_acceptance_playing_alone_counts_no_device(tmp_path):
    pb, lines = _ask(tmp_path, h.fresh_all(h.at(0), media="playing", draw=None, load=None))
    assert (pb.verdict, pb.status, pb.devices) == ("NOT_CURRENT", Status.UNKNOWN, ())
    assert [(m.entity_id, m.value, m.use) for m in pb.media] == [(d.TV_MEDIA, "playing", "NOT_COUNTED")]
    tids = [x.template for x in lines]
    assert tids == ["TR_PWR_NOT_CURRENT", "TR_PWR_MEDIA"]
    _never_power_on(lines)


def test_t3_31_acceptance_cast_and_tv_power_sensor_are_one_device(tmp_path):
    pb, lines = _ask(tmp_path, h.fresh_all(h.at(0), media="playing", draw=None, load=None, tv_power="on"))
    assert pb.status is Status.KNOWN
    assert (pb.verdict, pb.devices, pb.media_same_device) == ("ONE_DEVICE", ("dev_tv_a",), ("dev_tv_a",))
    tids = [x.template for x in lines]
    assert tids == ["TR_PWR_ONE", "TR_PWR_MEDIA_SAME"]
    assert "not independent confirmation" in lines[0].text


def test_t3_32_two_registry_devices(tmp_path):
    pb, lines = _ask(tmp_path, h.fresh_all(h.at(0), media=None, draw=None, load="on", tv_power="on"))
    assert (pb.verdict, pb.devices) == ("SEPARATE_DEVICES", ("dev_plug_b", "dev_tv_a"))
    assert lines[0].template == "TR_PWR_SEPARATE" and dict(lines[0].slots)["n"] == "2"
    assert "one simulated hub export" in lines[0].text


def test_t3_33_hub_assumption_only(tmp_path):
    man = h.manifest_with_assumed("sim.binary_sensor.tv_a_power")
    states = h.fresh_all(h.at(0), media=None, draw=None, load=None)
    states.append(h.st(d.TV_POWER, "on", h.at(0), assumed=True))
    pb, lines = _ask(tmp_path, states, man=man)
    assert pb.status is Status.ESTIMATED and (pb.verdict, pb.devices) == ("ASSUMED_ONLY", ())
    assert [x.template for x in lines] == ["TR_PWR_ASSUMED"] and lines[0].kind == "ESTIMATED"
    assert not any(x.kind == "OBSERVED" for x in lines)


def test_t3_34_speaker_without_power_property(tmp_path):
    pb, lines = _ask(tmp_path, h.fresh_all(h.at(0), spk="playing"), resource="spk_d")
    assert pb.verdict == "NO_POWER_PROPERTY" and pb.media == ()
    assert [x.template for x in lines] == ["TR_PWR_NO_PROP"]


def test_t3_35_playing_against_zero_watts(tmp_path):
    pb, lines = _ask(tmp_path, h.fresh_all(h.at(0), media="playing", draw="0", load=None))
    assert pb.verdict == "NOT_CURRENT" and pb.devices == ()
    assert len(pb.media) == 1 and pb.media[0].use == "NOT_COUNTED"
    _never_power_on(lines)


def test_t3_36_stale_power_and_fresh_playing(tmp_path):
    states = h.fresh_all(h.at(0), media=None, draw=None, load=None, tv_power="off")
    states.append(h.st(d.TV_MEDIA, "playing", h.at(195)))
    pb, lines = _ask(tmp_path, states, now=h.at(200), received=h.at(198))
    assert (pb.verdict, pb.status) == ("NOT_CURRENT", Status.STALE)
    assert dict(lines[0].slots)["status"] == "too old to describe now"
    assert any(x.template == "TR_PWR_MEDIA" for x in lines)
    _never_power_on(lines)
    assert not any(re.search(r"\bon\b", oracle.bare(x.text)) for x in lines)
