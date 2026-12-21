"""R0 inbox: a deeply nested JSON line must be treated as a malformed (non-object) line, not crash the reader.

Synthetic data only; offline.  json.loads raises RecursionError (not a ValueError) on deeply nested input, so
read_rows let it escape: the receiver's start (replay seq / epoch checks, purge) and the adapter's start crashed
instead of failing closed.  A malformed line is already represented as None by read_rows (pinned by
test_read_rows_skips_blank_lines_and_purge_rewrites_non_json), and purge drops non-object lines.
"""
from __future__ import annotations

import json

import pytest

from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox
from r0_receiver_util import T0 as RT0, make_trial, signed, write_owner

from guppi.r0 import inbox as I
from guppi.r0.adapter import Adapter
from guppi.r0.receiver import Receiver

DEEP_LINES = [
    b"[" * 20000 + b"]" * 20000,
    b'{"a":' + b"[" * 20000 + b"]" * 20000 + b"}",
    b"[" * 5000 + b"]" * 5000,
]


@pytest.mark.parametrize("deep", DEEP_LINES, ids=["array-20000", "object-20000", "array-5000"])
def test_read_rows_returns_none_for_a_deeply_nested_line(tmp_path, deep):
    path = write_owner(tmp_path / "inbox.jsonl", b'{"a":1}\n' + deep + b'\n{"b":2}\n')
    assert I.read_rows(path) == [{"a": 1}, None, {"b": 2}]


def test_read_rows_still_returns_none_for_bad_json_and_skips_blank_lines(tmp_path):
    path = write_owner(tmp_path / "inbox.jsonl", b'{"a":1}\n\nnot json\n[]\n')
    assert I.read_rows(path) == [{"a": 1}, None, []]


def test_list_accepted_skips_a_deeply_nested_line(tmp_path):
    good = {"seq": 1, "kind": "change", "state": "playing", "received_at": "2026-11-18T19:30:00.000000Z"}
    path = write_owner(tmp_path / "inbox.jsonl", DEEP_LINES[0] + b"\n" + json.dumps(good).encode() + b"\n")
    assert I.list_accepted(path) == [good]


def test_receiver_restart_with_a_deeply_nested_inbox_line_does_not_crash_and_purges_it(tmp_path):
    paths = make_trial(tmp_path)
    rec = Receiver.from_config(paths["cfg_path"], now=RT0)
    rec.handle(*signed(seq=1), received_at=RT0)
    rec.close()
    write_owner(paths["inbox"], paths["inbox"].read_bytes() + DEEP_LINES[0] + b"\n")
    rec2 = Receiver.from_config(paths["cfg_path"], now=RT0)
    try:
        assert rec2.inbox_count() == 1
    finally:
        rec2.close()
    assert b"[[[[" not in paths["inbox"].read_bytes()


def test_append_row_with_a_deeply_nested_inbox_line_does_not_crash(tmp_path):
    paths = make_trial(tmp_path)
    rec = Receiver.from_config(paths["cfg_path"], now=RT0)
    rec.handle(*signed(seq=1), received_at=RT0)
    rec.close()
    write_owner(paths["inbox"], paths["inbox"].read_bytes() + DEEP_LINES[1] + b"\n")
    rec2 = Receiver.from_config(paths["cfg_path"], now=RT0)
    try:
        rec2.handle(*signed(seq=2), received_at=RT0)
        rows = I.read_rows(paths["inbox"])
    finally:
        rec2.close()
    assert None not in rows
    assert sorted(r["seq"] for r in rows if isinstance(r, dict)) == [1, 2]


def test_adapter_start_with_a_deeply_nested_inbox_line_does_not_crash(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    p = write_inbox(trial, [inbox_row("playing", T0)])
    with open(p, "ab") as f:
        f.write(DEEP_LINES[0] + b"\n")
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    try:
        adapter.start()
        texts = [line.text for line in adapter.answer().lines]
    finally:
        adapter.close()
    assert any("playing" in t for t in texts)
