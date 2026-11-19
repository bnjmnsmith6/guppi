"""Bedrock #29 re-check 3 should-fixes S2 and S3, applied on the R0-PR2 receiver.

S2: the counts line (or an owner summary) must show how many readings were dropped for CLOCK_SKEW and for RATE,
even when those counts are zero.
S3: the receiver must list every currently retained accepted reading (seq, kind, state, receipt time) in order.
Go-live check 4 on #29 records that list; it must work without taking the receiver lock.

Written before the counts line always included those two reasons and before list_accepted existed.
"""
from __future__ import annotations

import json
from datetime import timedelta

from r0_receiver_util import T0, make_trial, signed

from guppi.r0 import inbox as I
from guppi.r0 import receiver as R


def test_s2_counts_line_always_shows_clock_skew_and_rate_even_when_zero(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*signed(seq=1), received_at=T0).accepted
    rec.write_counts_line(now=T0)
    rec.close()
    line = json.loads(paths["log"].read_text().splitlines()[-1])
    assert line["kind"] == "counts"
    assert line["dropped"]["CLOCK_SKEW"] == 0
    assert line["dropped"]["RATE"] == 0


def test_s2_counts_line_shows_clock_skew_and_zero_rate(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    skew = rec.handle(*signed(seq=1, sent_at="2026-11-18T19:19:00.000000Z"), received_at=T0)
    assert skew.reason == "CLOCK_SKEW"
    rec.write_counts_line(now=T0)
    rec.close()
    line = json.loads(paths["log"].read_text().splitlines()[-1])
    assert line["dropped"]["CLOCK_SKEW"] == 1
    assert line["dropped"]["RATE"] == 0


def test_s2_owner_summary_on_one_run_reports_both_drop_counts(tmp_path):
    """A single run that hits both reasons reports both counts on the counts line."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    # Skew arrives a minute earlier so it does not count toward the RATE window at T0.
    skew_at = T0 - timedelta(seconds=61)
    rec.handle(*signed(seq=1, sent_at="2026-11-18T19:18:00.000000Z"), received_at=skew_at)
    for seq in range(2, 32):
        assert rec.handle(*signed(seq=seq, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0).accepted, seq
    rate = rec.handle(*signed(seq=32, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert rate.reason == "RATE"
    rec.write_counts_line(now=T0)
    rec.close()
    line = json.loads(paths["log"].read_text().splitlines()[-1])
    assert line["dropped"]["CLOCK_SKEW"] == 1
    assert line["dropped"]["RATE"] == 1
    # Owner-facing summary (same numbers).
    # After close the object still holds in-memory counts from that run.
    summary = rec.owner_drop_summary()
    assert summary == {"CLOCK_SKEW": 1, "RATE": 1}


def test_s3_list_accepted_is_every_reading_in_receipt_order(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1, kind="change", state="playing"), received_at=T0)
    rec.handle(*signed(seq=2, kind="heartbeat", state="playing", sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    rec.handle(*signed(seq=3, kind="change", state="idle", sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    rec.handle(*signed(seq=4, sent_at="2026-11-18T19:19:00.000000Z"), received_at=T0)  # CLOCK_SKEW, not stored
    listed = rec.list_accepted()
    rec.close()
    assert listed == [
        {"seq": 1, "kind": "change", "state": "playing", "received_at": "2026-11-18T19:30:00.000000Z"},
        {"seq": 2, "kind": "heartbeat", "state": "playing", "received_at": "2026-11-18T19:30:00.000000Z"},
        {"seq": 3, "kind": "change", "state": "idle", "received_at": "2026-11-18T19:30:00.000000Z"},
    ]
    # The same list is available from the inbox path (go-live check 4, without the receiver lock).
    assert I.list_accepted(paths["inbox"]) == listed


def test_s3_list_accepted_works_while_the_receiver_holds_the_lock(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1, kind="change", state="playing"), received_at=T0)
    listed = I.list_accepted(paths["inbox"])
    assert listed == [
        {"seq": 1, "kind": "change", "state": "playing", "received_at": "2026-11-18T19:30:00.000000Z"},
    ]
    rec.close()
