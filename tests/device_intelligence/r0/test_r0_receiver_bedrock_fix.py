"""Bedrock red-team of PR #31 (head 1506fd6): must-fixes 1-13 and the should-fix.

These tests pin the behaviors the critique required.  Loopback only; throwaway keys; no household addresses.
"""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path

import pytest

from r0_receiver_util import T0, make_trial, signed, write_owner

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R


def test_should_fix_kill_already_set_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path)
    K.request_stop(paths["trial"])
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "killed"


def test_mf1_48h_of_heartbeats_then_restart_refuses_a_replay(tmp_path):
    """replay.json must fit 48 h of 5-minute heartbeats, survive a restart, and still refuse a replay."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    interval = timedelta(minutes=D.HEARTBEAT_MINUTES)
    n = int(D.REPLAY_WINDOW / interval)
    assert n == 576
    last_raw = last_sig = last_when = None
    for i in range(1, n + 1):
        when = T0 + (i - 1) * interval
        raw, sig = signed(kind="heartbeat", seq=i, sent_at=I.fmt_utc(when), state="playing")
        result = rec.handle(raw, sig, received_at=when)
        assert result.accepted, (i, result.reason)
        last_raw, last_sig, last_when = raw, sig, when
    size = (paths["trial"] / "replay.json").stat().st_size
    assert size <= D.REPLAY_MAX_BYTES, size
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=last_when)
    replayed = rec2.handle(last_raw, last_sig, received_at=last_when)
    assert replayed.reason == "REPLAY"
    rec2.close()


def test_mf2_missing_replay_with_history_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    replay = paths["trial"] / "replay.json"
    assert replay.is_file()
    replay.unlink()
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "replay"
    # Inbox history is still there: a silent reset would have started.
    assert paths["inbox"].is_file()


def test_mf2_older_replay_copy_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    older = (paths["trial"] / "replay.json").read_bytes()
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=2, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    rec.close()
    write_owner(paths["trial"] / "replay.json", older)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "replay"


def test_mf8_replay_digests_are_keyed_and_plain_sha256_is_absent(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    raw, sig = signed(state="paused")
    assert rec.handle(raw, sig, received_at=T0).accepted
    rec.close()
    text = (paths["trial"] / "replay.json").read_text()
    assert hashlib.sha256(raw).hexdigest() not in text
    assert "paused" not in text
    doc = json.loads(text)
    assert "t" in doc   # fix3: the save time is MAC'd with the payload
    payload = {k: doc[k] for k in ("e", "q", "r", "s", "t")}
    assert hmac_ok(rec.key, payload, doc["m"])
    assert all(len(item[0]) == D.REPLAY_DIGEST_BYTES * 2 for item in doc["s"])


def hmac_ok(key, payload, mac):
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    import hashlib as _h
    import hmac as _m
    return _m.compare_digest(mac, _m.new(key, body, _h.sha256).hexdigest())


def test_mf8_hand_edited_replay_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    path = paths["trial"] / "replay.json"
    doc = json.loads(path.read_text())
    doc["q"] = doc["q"] + 5
    write_owner(path, json.dumps(doc))
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "replay"


def test_mf9_host_only_range_refuses_lan_and_broadcast(tmp_path):
    """Enforce the documented host-only range offline. Interface membership remains a go-live check."""
    assert R.valid_bind("127.0.0.1") is True
    assert R.valid_bind("192.168.56.1") is True
    for address in ("10.77.0.5", "10.77.0.255", "10.77.0.0", "192.168.56.0", "192.168.56.255",
                    "127.0.0.0", "127.255.255.255", "0.0.0.0", "255.255.255.255", "224.0.0.1"):
        assert R.valid_bind(address) is False, address
        paths = make_trial(tmp_path / address.replace(".", "_"), bind=address)
        with pytest.raises(R.RefuseToStart) as raised:
            R.Receiver.from_config(paths["cfg_path"], now=T0)
        assert raised.value.word == "bind"


def test_mf10_second_receiver_on_the_same_folder_is_refused(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "lock"
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2.entity_id == rec.entity_id
    rec2.close()


def test_mf7_erase_line_is_date_only(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.clock = lambda: T0 + D.INBOX_RETENTION + timedelta(seconds=1)
    rec.purge()
    rec.close()
    line = json.loads(paths["erasures"].read_text().splitlines()[-1])
    assert line["ts"] == "2026-11-20"
    assert "T" not in line["ts"] and ":" not in line["ts"]


def test_mf6_future_dated_and_non_object_rows_are_purged(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    # Plant a future-dated object and a non-object line.  Start must not crash, and both must be dropped.
    rows = paths["inbox"].read_text()
    rows += json.dumps({"received_at": "2027-01-01T00:00:00.000000Z", "seq": 99, "epoch": "0123456789abcdef"}) + "\n"
    rows += "[1,2,3]\n"
    write_owner(paths["inbox"], rows)
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2.inbox_count() == 1
    rec2.close()
    assert "[1,2,3]" not in paths["inbox"].read_text()
    assert "2027-01-01" not in paths["inbox"].read_text()


def test_mf6_tmp_leftovers_and_symlink_tmp_are_unlinked_without_following(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    leftover = paths["trial"] / "inbox.jsonl.tmp"
    leftover.write_text("scratch")
    outside = tmp_path / "outside.txt"
    outside.write_text("keep-me")
    planted = paths["trial"] / "replay.json.deadbeef.tmp"
    planted.symlink_to(outside)
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec2.close()
    assert not leftover.exists()
    assert not planted.exists()
    assert outside.read_text() == "keep-me"


@pytest.mark.parametrize("name", ["key", "config", "replay", "inbox", "erasures", "lock"])
def test_mf3_symlink_at_each_path_is_refused(tmp_path, name):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    targets = {
        "key": paths["key_path"],
        "config": paths["cfg_path"],
        "replay": paths["trial"] / "replay.json",
        "inbox": paths["inbox"],
        "erasures": paths["erasures"],
        "lock": paths["trial"] / R.LOCK_NAME,
    }
    words = {"key": "key", "config": "config", "replay": "replay", "inbox": "inbox", "erasures": "log", "lock": "lock"}
    path = targets[name]
    outside = tmp_path / f"outside-{name}"
    if path.exists() or path.is_symlink():
        data = path.read_bytes() if path.is_file() else b""
        path.unlink()
        outside.write_bytes(data or b"x")
    else:
        outside.write_text("x")
    path.symlink_to(outside)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == words[name]


def test_mf12_loader_pin_seq_zero_means_no_sequence(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
    payload = {"e": "", "q": 0, "r": 0, "s": []}
    mac = R._replay_mac(open(paths["key_path"], "rb").read(), payload)
    write_owner(paths["trial"] / "replay.json", json.dumps({**payload, "m": mac}))
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2._state.epoch is None and rec2._state.seq is None and rec2._state.resets == 0
    rec2.close()


def test_ahead_max_not_skew_past_is_the_future_bound(tmp_path):
    """receiver.py must use AHEAD_MAX (10 min) at the future bound, not SKEW_PAST by typo."""
    src = Path(__file__).resolve().parents[3] / "src/guppi/r0/receiver.py"
    text = src.read_text()
    assert "D.AHEAD_MAX" in text
    assert "reading.sent_at - when > D.SKEW_PAST" not in text
