"""R0-PR2: inbox append, 48-hour purge at start and on append, counts-only logs and erase records
(R0-TV-19 inbox part, R0-TV-20).  Written before `guppi.r0.inbox` and the receiver.
"""
from __future__ import annotations

import json
from datetime import timedelta

from r0_helpers import ENTITY, THROWAWAY_KEY
from r0_receiver_util import T0, Clock, body, inbox_rows, make_trial, signed

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import receiver as R


def _scan_for_secrets(text: str) -> list[str]:
    problems = []
    if THROWAWAY_KEY.hex() in text:
        problems.append("key")
    if ENTITY in text:
        problems.append("entity_id")
    # A signature header or a 64-hex digest of a body must not appear in the logs.
    if "v1=" in text:
        problems.append("signature")
    raw, headers = signed()
    if raw.decode() in text or headers[0][3:] in text:
        problems.append("body_or_sig")
    for word in ("playing", "paused", "idle", "buffering"):
        if word in text:
            problems.append("state:" + word)
    return problems


def test_r0_tv_19_accepted_push_is_appended_dropped_is_not(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(), received_at=T0)
    rec.handle(body(), ["v1=" + "00" * 32], received_at=T0)  # BAD_SIG; 64-hex is computed, not a repo secret
    rows = inbox_rows(paths["inbox"])
    assert len(rows) == 1
    assert rows[0]["state"] == "playing"
    assert rows[0]["received_at"] == "2026-11-18T19:30:00.000000Z"
    assert rec.counts["accepted"] == 1
    assert rec.counts["dropped"]["BAD_SIG"] == 1


def test_r0_tv_19_purge_on_start_removes_records_older_than_48h(tmp_path):
    paths = make_trial(tmp_path)
    clock = Clock(T0 - timedelta(hours=49))
    rec = R.Receiver.from_config(paths["cfg_path"], clock=clock)
    rec.handle(*signed(seq=1, sent_at=I.fmt_utc(clock())), received_at=clock())
    clock.t = T0 - timedelta(hours=47)
    rec.handle(*signed(seq=2, sent_at=I.fmt_utc(clock())), received_at=clock())
    assert rec.inbox_count() == 2
    # A new receiver at T0 must purge the 49 h record and keep the 47 h one.
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2.inbox_count() == 1
    rows = inbox_rows(paths["inbox"])
    assert len(rows) == 1
    assert rows[0]["seq"] == 2
    line = json.loads(paths["erasures"].read_text().splitlines()[-1])
    assert line["kind"] == "erase"
    assert line["records_removed"] == 1
    assert line["bytes"] > 0
    assert "files_removed" in line and "ts" in line
    assert _scan_for_secrets(json.dumps(line)) == []


def test_r0_tv_19_purge_on_append_removes_records_older_than_48h(tmp_path):
    paths = make_trial(tmp_path)
    clock = Clock(T0 - timedelta(hours=49))
    rec = R.Receiver.from_config(paths["cfg_path"], clock=clock)
    rec.handle(*signed(seq=1, sent_at=I.fmt_utc(clock())), received_at=clock())
    clock.t = T0
    rec.handle(*signed(seq=2, sent_at=I.fmt_utc(clock())), received_at=clock())
    rows = inbox_rows(paths["inbox"])
    assert [r["seq"] for r in rows] == [2]
    line = json.loads(paths["erasures"].read_text().splitlines()[-1])
    assert line["records_removed"] == 1
    assert _scan_for_secrets(json.dumps(line)) == []


def test_r0_tv_19_purge_at_exactly_48h_keeps_the_record(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1, sent_at=I.fmt_utc(T0 - D.INBOX_RETENTION)), received_at=T0 - D.INBOX_RETENTION)
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2.inbox_count() == 1


def test_r0_tv_19_purge_just_over_48h_removes_the_record(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1, sent_at=I.fmt_utc(T0 - D.INBOX_RETENTION - timedelta(microseconds=1))),
               received_at=T0 - D.INBOX_RETENTION - timedelta(microseconds=1))
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2.inbox_count() == 0


def test_r0_tv_19_purge_with_nothing_to_remove_writes_no_erase_record(tmp_path):
    paths = make_trial(tmp_path)
    R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert not paths["erasures"].exists() or paths["erasures"].read_text() == ""


def test_r0_tv_19_clock_skew_drops_are_counted_separately_and_not_stored(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(sent_at="2026-11-18T19:19:00.000000Z"), received_at=T0)  # 11 min old
    assert rec.inbox_count() == 0
    assert rec.counts["dropped"]["CLOCK_SKEW"] == 1
    assert "CLOCK_SKEW" in rec.counts["dropped"]


def test_r0_tv_20_receiver_and_erase_logs_are_counts_only(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(), received_at=T0)
    rec.handle(body(), ["v1=" + "00" * 32], received_at=T0)
    rec.handle(*signed(sent_at="2026-11-18T19:19:00.000000Z", seq=3), received_at=T0)
    rec.write_counts_line(now=T0)
    # Force an erase record: age a copy out.
    clock = Clock(T0 + D.INBOX_RETENTION + timedelta(seconds=1))
    rec.clock = clock
    rec.handle(*signed(seq=4, sent_at=clock.t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")), received_at=clock())
    log_text = paths["log"].read_text() if paths["log"].exists() else ""
    erase_text = paths["erasures"].read_text() if paths["erasures"].exists() else ""
    assert log_text, "the receiver log must have a counts line"
    assert erase_text, "the erase log must have a record after a purge"
    assert _scan_for_secrets(log_text) == []
    assert _scan_for_secrets(erase_text) == []
    counts_line = json.loads(log_text.splitlines()[-1])
    assert counts_line["kind"] == "counts"
    assert "accepted" in counts_line and "dropped" in counts_line
    assert "CLOCK_SKEW" in counts_line["dropped"]


def test_r0_tv_20_scanner_catches_a_planted_entity_or_state(tmp_path):
    assert _scan_for_secrets('{"entity_id": "%s", "state": "playing"}' % ENTITY) != []
    assert _scan_for_secrets("v1=" + "ab" * 32) != []
    assert _scan_for_secrets(THROWAWAY_KEY.hex()) != []


def test_receiver_counts_rate_and_drops_the_31st_before_storing(tmp_path):
    """RATE is computed by the receiver (PR1 deviation 7) and checked before cryptography (spec 3.3)."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    for seq in range(1, 31):
        result = rec.handle(*signed(seq=seq, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
        assert result.reason is None, (seq, result.reason)
    result = rec.handle(*signed(seq=31, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert result.reason == "RATE" and result.status == 204
    assert rec.inbox_count() == 30
    assert rec.counts["dropped"]["RATE"] == 1
