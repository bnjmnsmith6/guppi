"""R0 adapter: malformed inbox rows appended after start() must be skipped, not crash answer() (Bedrock N4).

Synthetic data only; offline.  read_rows records a corrupt JSON line as None and returns non-object JSON ([] , 123,
"str", true) as-is.  start() purges such lines, but a line appended after start() is read by the next answer(), and
_ingest / _change_since / _flags_for called row.get(...) without checking isinstance(row, dict): AttributeError.
Dict rows with malformed field types (flags an int or a list of unhashable items, received_at an int / float / bool /
list, state a list / dict, received_at missing) crashed with TypeError or KeyError.  The adapter must fail closed:
ignore the malformed row and answer exactly as if it had never been written.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox

from guppi.r0.adapter import Adapter

NOW = T0 + timedelta(seconds=30)
LATER = T0 + timedelta(seconds=10)
LATER_TEXT_2 = (T0 + timedelta(seconds=15)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _line(row) -> bytes:
    return json.dumps(row).encode()


def _row(state="playing", at=LATER, **kw) -> dict:
    r = inbox_row(state, at, seq=3)
    r.update(kw)
    return r


class Rig:
    def __init__(self, tmp_path, rows=None):
        self.trial = tmp_path / "trial"
        base = rows if rows is not None else [inbox_row("idle", T0 - timedelta(minutes=5)), inbox_row("playing", T0, seq=2)]
        self.inbox = write_inbox(self.trial, base)
        gate = fixture_gate(tmp_path / "gate.json")
        self.clock = DualClock(NOW)
        self.adapter = Adapter(self.trial, clock=self.clock, monotonic=self.clock.monotonic, gate_path=gate)

    def texts(self):
        return [line.text for line in self.adapter.answer().lines]

    def append(self, *lines: bytes):
        with open(self.inbox, "ab") as f:
            for line in lines:
                f.write(line + b"\n")

    def close(self):
        self.adapter.close()


def _started(tmp_path, rows=None):
    rig = Rig(tmp_path, rows)
    rig.adapter.start()
    return rig, rig.texts()


NON_OBJECT_LINES = {
    "null": b"null",
    "bad-json": b"{not json",
    "deep-nested": b"[" * 5000 + b"]" * 5000,
    "list": b"[]",
    "int": b"123",
    "str": b'"str"',
    "true": b"true",
    "float": b"1.5",
}


@pytest.mark.parametrize("line", list(NON_OBJECT_LINES.values()), ids=list(NON_OBJECT_LINES))
def test_non_object_line_appended_after_start_is_ignored(tmp_path, line):
    rig, base = _started(tmp_path)
    try:
        rig.append(line)
        assert rig.texts() == base
        rig.append(_line(_row("paused")))
        after = rig.texts()
    finally:
        rig.close()
    assert after[0].startswith('HA still reports "paused"')


MALFORMED_DICTS = {
    "flags-int": _row(flags=5),
    "flags-list-of-lists": _row(flags=[["CLOCK_AHEAD"]]),
    "flags-list-of-dicts": _row(flags=[{"CLOCK_AHEAD": 1}]),
    "received-at-int": _row("paused", received_at=5),
    "received-at-float": _row("paused", received_at=1.5),
    "received-at-bool": _row("paused", received_at=True),
    "received-at-list": _row("paused", received_at=[]),
    "received-at-dict": _row("paused", received_at={}),
    "received-at-missing": {k: v for k, v in _row("paused").items() if k != "received_at"},
    "state-list": _row(state=[]),
    "state-dict": _row(state={}),
    "empty-dict": {},
}


BAD_FLAGS = {k: v for k, v in MALFORMED_DICTS.items() if k.startswith("flags-")}
UNREADABLE_DICTS = {k: v for k, v in MALFORMED_DICTS.items() if not k.startswith("flags-")}


@pytest.mark.parametrize("row", list(UNREADABLE_DICTS.values()), ids=list(UNREADABLE_DICTS))
def test_malformed_dict_row_appended_after_start_is_ignored(tmp_path, row):
    rig, base = _started(tmp_path)
    try:
        rig.append(_line(row))
        assert rig.texts() == base
    finally:
        rig.close()


@pytest.mark.parametrize("row", list(BAD_FLAGS.values()), ids=list(BAD_FLAGS))
def test_row_with_malformed_flags_is_still_a_reading_and_carries_no_flag(tmp_path, row):
    """flags is metadata: a valid state + receipt with unreadable flags is still ingested, with no carried flag."""
    rig, base = _started(tmp_path)
    try:
        rig.append(_line(row))
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing" (last heard 20 s ago; since 2026-11-18T20:09:00Z)')
    assert not any("carries forward" in t for t in texts)
    assert texts[1:] == base[1:]


@pytest.mark.parametrize("row", list(MALFORMED_DICTS.values()), ids=list(MALFORMED_DICTS))
def test_malformed_dict_row_present_before_start_does_not_crash_start(tmp_path, row):
    rig = Rig(tmp_path)
    rig.append(_line(row))
    try:
        rig.adapter.start()
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing"')


def test_every_malformed_kind_together_is_ignored(tmp_path):
    rig, base = _started(tmp_path)
    try:
        rig.append(*NON_OBJECT_LINES.values(), *[_line(r) for r in UNREADABLE_DICTS.values()])
        assert rig.texts() == base
        # A state-list / state-dict row already marked this receipt time as seen, so rows sharing it are duplicates.
        rig.append(*[_line(dict(r, received_at=LATER_TEXT_2)) for r in BAD_FLAGS.values()])
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing" (last heard 15 s ago')
    assert not any("carries forward" in t for t in texts)


def test_malformed_flags_do_not_hide_the_rows_own_state(tmp_path):
    """A row whose state and receipt are valid is still a reading; only its unreadable flags are dropped."""
    rig, _ = _started(tmp_path)
    try:
        rig.append(_line(_row("paused", flags=5)))
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "paused"')
    assert not any("carries forward" in t for t in texts)


def test_unhashable_flag_item_drops_only_that_item(tmp_path):
    rig, _ = _started(tmp_path)
    try:
        rig.append(_line(_row("playing", flags=[["x"], "CLOCK_AHEAD"])))
        texts = rig.texts()
    finally:
        rig.close()
    assert any("clock ahead" in t for t in texts)


def test_valid_rows_keep_their_meaning(tmp_path):
    rig, base = _started(tmp_path)
    try:
        rig.append(b"null", _line(_row("playing", flags=["SEQ_RESET"])), b"[]")
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing" (last heard 20 s ago; since 2026-11-18T20:09:00Z)')
    assert any("sequence reset" in t for t in texts)
    assert base != texts


def test_outage_rows_still_break_the_run(tmp_path):
    """PR #54 semantics: an unavailable push (state null + availability) is an outage, not skipped as malformed."""
    rig, _ = _started(tmp_path)
    try:
        rig.append(b"null", _line(_row(None, availability="unavailable")), _line(_row("playing", LATER + timedelta(seconds=5))))
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing"')
    assert "since 2026-11-18T20:09:15Z" in texts[0]


def test_null_received_at_keeps_existing_behavior(tmp_path):
    """received_at null never crashed; it is quarantined by the kernel and stays that way (not reclassified)."""
    rig, _ = _started(tmp_path)
    try:
        rig.append(_line(_row("paused", received_at=None)))
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing" (last heard 30 s ago')
    assert any("quarantined" in t for t in texts)


def test_unhashable_state_is_no_reading_not_an_outage(tmp_path):
    """A list/dict state is ignored like an int state; unlike an outage it does not break the run, so 'since' stays."""
    rig, base = _started(tmp_path)
    try:
        rig.append(_line(_row(state=[])), _line(_row("playing", LATER + timedelta(seconds=5), seq=4)))
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing"')
    assert "since 2026-11-18T20:09:00Z" in texts[0]
    assert "20:09:15Z" not in texts[0]


def test_flags_on_a_row_with_a_different_state_are_not_carried(tmp_path):
    rig = Rig(tmp_path, [inbox_row("playing", T0 - timedelta(minutes=5), flags=["CLOCK_AHEAD"]),
                         inbox_row("paused", T0, seq=2)])
    try:
        rig.adapter.start()
        rig.append(b"null")
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "paused"')
    assert not any("clock ahead" in t for t in texts)


NAIVE_STAMPS = ["2026-11-18T20:09:10", "2026-11-18", "2026-11-18 20:09:10"]


def _naive_row(stamp):
    return _line(_row("paused", received_at=stamp))


@pytest.mark.parametrize("stamp", NAIVE_STAMPS)
def test_timezone_naive_received_at_before_start_does_not_crash_start(tmp_path, stamp):
    """Bedrock F58-1: _note_first_receipt compared a naive receipt with the aware clock (TypeError)."""
    rig = Rig(tmp_path)
    rig.append(b"null", b"[]", _naive_row(stamp))
    try:
        rig.adapter.start()
        texts = rig.texts()
        rig.append(_line(_row("paused", LATER + timedelta(seconds=5), seq=4)))
        later = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing" (last heard 30 s ago; since 2026-11-18T20:09:00Z)')
    assert later[0].startswith('HA still reports "paused"')


@pytest.mark.parametrize("stamp", NAIVE_STAMPS)
def test_timezone_naive_received_at_appended_after_start_does_not_crash_answer(tmp_path, stamp):
    rig, base = _started(tmp_path)
    try:
        rig.append(b"null", _naive_row(stamp), b"123")
        texts = rig.texts()
        rig.append(_line(_row("paused", LATER + timedelta(seconds=5), seq=4)))
        later = rig.texts()
    finally:
        rig.close()
    # The naive row is quarantined by the kernel (as an offset stamp without Z is), so the reading stays "playing".
    assert texts[0] == base[0]
    assert texts[0].startswith('HA still reports "playing" (last heard 30 s ago')
    assert later[0].startswith('HA still reports "paused"')


def test_receipt_time_rejects_naive_and_keeps_aware_stamps():
    from datetime import timezone
    from guppi.r0 import adapter as A

    for stamp in NAIVE_STAMPS:
        assert A._receipt_time(stamp) is None
    assert A._receipt_time("2026-11-18T20:09:10.000000Z") == LATER.replace(tzinfo=timezone.utc)
    assert A._receipt_time("2026-11-18T20:09:10+00:00") == LATER
    assert A._oldest_receipt([None, [], 5, "x", {"received_at": "2026-11-18"}]) is None


def test_persisted_naive_first_receipt_is_ignored(tmp_path):
    """A samples file whose first_receipt is timezone-naive must not poison the aware comparison later."""
    rig = Rig(tmp_path)
    rig.adapter.start()
    rig.adapter.close()
    samples = rig.trial / "clock-samples.json"
    data = json.loads(samples.read_text())
    assert "first_receipt" in data
    data["first_receipt"] = "2026-11-18T20:00:00"
    samples.write_text(json.dumps(data))
    samples.chmod(0o600)
    clock = DualClock(NOW)
    adapter = Adapter(rig.trial, clock=clock, monotonic=clock.monotonic, gate_path=rig.adapter.gate_path)
    try:
        adapter.start()
        assert adapter._first_receipt is None or adapter._first_receipt.utcoffset() is not None
        rig.append(_naive_row("2026-11-18T20:09:10"))
        texts = [line.text for line in adapter.answer().lines]
    finally:
        adapter.close()
    assert texts[0].startswith('HA still reports "playing"')


EXTREME_OFFSET_STAMPS = ["0001-01-01T00:00:00+05:00", "9999-12-31T23:59:59-05:00"]


def test_receipt_time_returns_none_for_offset_stamps_outside_the_utc_range():
    """GUPPI Auditor: an offset stamp whose UTC value is outside years 1..9999 cannot be saved by fmt_utc."""
    from datetime import timezone
    from guppi.r0 import adapter as A

    for stamp in EXTREME_OFFSET_STAMPS:
        assert A._receipt_time(stamp) is None
    offset = A._receipt_time("2026-11-18T15:09:10-05:00")
    assert offset == LATER and offset.utcoffset().total_seconds() == 0 and offset.tzinfo == timezone.utc


@pytest.mark.parametrize("stamp", EXTREME_OFFSET_STAMPS)
def test_extreme_offset_received_at_before_start_does_not_crash_start(tmp_path, stamp):
    rig = Rig(tmp_path, [inbox_row("playing", T0, seq=2)])
    rig.append(b"null", _line(_row("paused", received_at=stamp)))
    try:
        rig.adapter.start()
        texts = rig.texts()
        rig.append(_line(_row("paused", LATER + timedelta(seconds=5), seq=4)))
        later = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing"')
    assert later[0].startswith('HA still reports "paused"')


@pytest.mark.parametrize("stamp", EXTREME_OFFSET_STAMPS)
def test_extreme_offset_received_at_appended_after_start_does_not_crash_answer(tmp_path, stamp):
    rig = Rig(tmp_path, [inbox_row("playing", T0, seq=2)])
    try:
        rig.adapter.start()
        rig.append(_line(_row("paused", received_at=stamp)), b"[]")
        texts = rig.texts()
        rig.append(_line(_row("paused", LATER + timedelta(seconds=5), seq=4)))
        later = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith('HA still reports "playing"')
    assert later[0].startswith('HA still reports "paused"')


def test_inbox_holding_only_an_extreme_future_offset_row_does_not_crash_start(tmp_path):
    """With no older row, the extreme stamp becomes the first receipt and is saved with fmt_utc."""
    rig = Rig(tmp_path, [_row("paused", received_at="9999-12-31T23:59:59-05:00")])
    try:
        rig.adapter.start()
        texts = rig.texts()
    finally:
        rig.close()
    assert texts[0].startswith("no current reading")
