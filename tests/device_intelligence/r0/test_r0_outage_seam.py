"""Receiver -> adapter outage seam.  Synthetic data only; offline.

The real receiver writes an ``unavailable`` / ``unknown`` push as ``state: null`` plus
``availability: "unavailable"`` / `"unknown"`.  The adapter used to read only ``state``,
so that outage row was skipped and the previous ``playing`` stayed current.  The older MF3
tests wrote ``state: "unavailable"`` straight into the inbox, which bypassed the receiver.
"""
from __future__ import annotations

import io
from datetime import timedelta

import pytest

from r0_adapter_util import T0, DualClock, fixture_gate, inbox_row, write_inbox
from r0_helpers import ENTITY, FakeOpener, make_base
from r0_receiver_util import inbox_rows, make_trial

from guppi.r0.adapter import Adapter
from guppi.r0.ha import push
from guppi.r0.receiver import Receiver

M = timedelta(minutes=1)


def _tids(expl):
    return [line.template for line in expl.lines]


def _texts(expl):
    return [line.text for line in expl.lines]


def _assert_no_current(expl):
    texts = " ".join(_texts(expl)).lower()
    assert "UNK_R0_NO_CURRENT" in _tids(expl), _texts(expl)
    assert "OBS_R0_MEDIA" not in _tids(expl), _texts(expl)
    assert "INF_MEDIA_ON" not in _tids(expl), _texts(expl)
    assert "probably on" not in texts, _texts(expl)
    assert '"playing"' not in texts, _texts(expl)


def _assert_playing(expl):
    assert "OBS_R0_MEDIA" in _tids(expl), _texts(expl)
    assert '"playing"' in " ".join(_texts(expl)), _texts(expl)


class Chain:
    """Real sender (push, fake network) -> real receiver -> inbox -> adapter."""

    def __init__(self, tmp_path):
        (tmp_path / "ha").mkdir()
        (tmp_path / "rx").mkdir()
        self.base = make_base(tmp_path / "ha")
        self.t = make_trial(tmp_path / "rx")
        self.gate = fixture_gate(tmp_path / "gate.json")
        self.clock = DualClock(T0)
        self.rx = Receiver.from_config(self.t["cfg_path"], clock=self.clock)
        self.adapter = None

    def send(self, state, minute, kind="change"):
        when = T0 + minute * M
        op = FakeOpener()
        rc = push.main([kind, ENTITY, state], base_dir=self.base, clock=lambda: when, opener=op,
                       out=io.StringIO(), err=io.StringIO())
        assert rc == 0
        req, _ = op.calls[0]
        hdr = {k.lower(): v for k, v in req.header_items()}["x-guppi-r0-sig"]
        assert self.rx.handle(req.data, [hdr], received_at=when).accepted
        self.clock.set(when)

    def rows(self):
        return inbox_rows(self.t["inbox"])

    def ask(self, minute):
        self.rx.close()
        if self.adapter is None:
            self.adapter = Adapter(self.t["trial"], clock=self.clock, monotonic=self.clock.monotonic,
                                   gate_path=self.gate)
            self.adapter.start()
        return self.adapter.answer(now=T0 + minute * M)

    def close(self):
        self.rx.close()
        if self.adapter is not None:
            self.adapter.close()


def _direct(tmp_path, rows, minute):
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows)
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(T0 + minute * M)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    try:
        return adapter.answer(now=T0 + minute * M)
    finally:
        adapter.close()


def _row(state, minute, seq, **extra):
    row = inbox_row(state, T0 + minute * M, seq=seq)
    row.update(extra)
    return row


# ------------------------------------------------------------------ real sender -> receiver -> adapter


@pytest.mark.parametrize("outage", ["unavailable", "unknown"])
def test_real_path_outage_ends_previous_playing(tmp_path, outage):
    c = Chain(tmp_path)
    try:
        c.send("playing", 0)
        c.send(outage, 1)
        assert [(r["state"], r["availability"]) for r in c.rows()] == [("playing", None), (None, outage)]
        _assert_playing(c.ask(0.5))
        _assert_no_current(c.ask(2))
    finally:
        c.close()


@pytest.mark.parametrize("outage", ["unavailable", "unknown"])
def test_real_path_recovers_after_fresh_playing(tmp_path, outage):
    c = Chain(tmp_path)
    try:
        c.send("playing", 0)
        c.send(outage, 1)
        _assert_no_current(c.ask(2))
        c.send("playing", 3)
        expl = c.ask(4)
        _assert_playing(expl)
        since = [t for t in _texts(expl) if '"playing"' in t][0]
        assert "20:12:00" in since, since  # the new run began at the fresh playing push
    finally:
        c.close()


def test_real_path_outage_as_first_row_is_no_current(tmp_path):
    c = Chain(tmp_path)
    try:
        c.send("unavailable", 0)
        _assert_no_current(c.ask(1))
    finally:
        c.close()


def test_real_path_heartbeat_playing_after_outage_recovers(tmp_path):
    c = Chain(tmp_path)
    try:
        c.send("playing", 0)
        c.send("unknown", 1)
        _assert_no_current(c.ask(2))
        c.send("playing", 3, kind="heartbeat")
        _assert_playing(c.ask(4))
    finally:
        c.close()


# ------------------------------------------------------------------ direct inbox rows


@pytest.mark.parametrize("outage", ["unavailable", "unknown", "none"])
def test_direct_string_outage_still_ends_playing(tmp_path, outage):
    _assert_no_current(_direct(tmp_path, [_row("playing", 0, 1), _row(outage, 1, 2)], 2))


@pytest.mark.parametrize("outage", ["unavailable", "unknown"])
def test_direct_receiver_form_outage_ends_playing(tmp_path, outage):
    _assert_no_current(_direct(tmp_path, [_row("playing", 0, 1), _row(None, 1, 2, availability=outage)], 2))


@pytest.mark.parametrize("extra", [{}, {"availability": None}, {"availability": "weird"}, {"availability": 7},
                                   {"availability": ["unavailable"]}])
def test_direct_null_state_without_known_availability_fails_closed(tmp_path, extra):
    expl = _direct(tmp_path, [_row("playing", 0, 1), _row(None, 1, 2, **extra)], 2)
    _assert_no_current(expl)


@pytest.mark.parametrize("outage", ["unavailable", "unknown"])
@pytest.mark.parametrize("state", ["playing", "paused", "other"])
def test_direct_contradictory_row_outage_flag_wins(tmp_path, state, outage):
    _assert_no_current(_direct(tmp_path, [_row("playing", 0, 1), _row(state, 1, 2, availability=outage)], 2))


def test_direct_unexpected_availability_with_playing_fails_closed(tmp_path):
    _assert_no_current(_direct(tmp_path, [_row("playing", 0, 1), _row("playing", 1, 2, availability="weird")], 2))


def test_direct_null_availability_on_playing_keeps_playing(tmp_path):
    _assert_playing(_direct(tmp_path, [_row("playing", 0, 1, availability=None)], 1))


@pytest.mark.parametrize("outage_row", [
    {"state": None, "availability": "unavailable"},
    {"state": None},
    {"state": "playing", "availability": "unknown"},
    {"state": "unavailable"},
])
def test_direct_recovery_after_outage(tmp_path, outage_row):
    rows = [_row("playing", 0, 1), _row(outage_row["state"], 1, 2,
                                        **{k: v for k, v in outage_row.items() if k != "state"}),
            _row("paused", 2, 3), _row("playing", 3, 4)]
    _assert_no_current(_direct(tmp_path / "a", rows[:2], 2))
    expl = _direct(tmp_path / "b", rows, 4)
    _assert_playing(expl)
    since = [t for t in _texts(expl) if '"playing"' in t][0]
    assert "20:12:00" in since, since


def test_direct_outage_row_flags_are_not_carried_to_later_playing(tmp_path):
    rows = [_row("playing", 0, 1, availability="unavailable", flags=["CLOCK_AHEAD"]),
            _row("playing", 1, 2)]
    expl = _direct(tmp_path, rows, 2)
    _assert_playing(expl)
    assert not any("ahead" in t.lower() for t in _texts(expl)), _texts(expl)


def test_direct_malformed_state_string_is_still_skipped_not_an_outage(tmp_path):
    # Existing behavior: a malformed state has no claims and does not end the previous value.
    _assert_playing(_direct(tmp_path, [_row("playing", 0, 1), _row("Not A State", 1, 2)], 2))
