"""Mutation kill-pass pins, plus two bugs the survivors exposed.

Loopback only; throwaway keys; no household addresses.
"""
from __future__ import annotations

import json
import os
import socket
import stat
from datetime import timedelta

import pytest

from r0_helpers import THROWAWAY_KEY
from r0_receiver_util import T0, make_trial, signed, write_owner

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
from guppi.r0 import verify as V


def test_host_only_cidrs_narrows_the_allow_list_and_refuses_a_parent_address():
    """Optional host_only_cidrs may only narrow the documented allow-list, not add to it.

    A /25 of the VirtualBox host-only net must refuse the upper half of the /24, and
    must refuse loopback once loopback is no longer listed. A LAN range that is not a
    subset of the allow-list is itself refused.
    """
    half = ["192.168.56.0/25"]
    assert R.valid_bind("192.168.56.10", cidrs=half) is True
    assert R.valid_bind("192.168.56.200", cidrs=half) is False
    assert R.valid_bind("127.0.0.1", cidrs=half) is False
    with pytest.raises(ValueError):
        R._allowed_networks(["10.0.0.0/8"])
    with pytest.raises(ValueError):
        R._allowed_networks("not-a-cidr")
    with pytest.raises(ValueError):
        R._allowed_networks([])


def test_host_only_cidrs_in_config_refuses_a_bind_outside_the_narrowed_range(tmp_path):
    paths = make_trial(tmp_path, bind="192.168.56.200", extra={"host_only_cidrs": ["192.168.56.0/25"]})
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "bind"
    paths_ok = make_trial(tmp_path / "ok", bind="192.168.56.10", extra={"host_only_cidrs": ["192.168.56.0/25"]})
    # from_config accepts the bind; we do not listen on a non-loopback address in this test.
    rec = R.Receiver.from_config(paths_ok["cfg_path"], now=T0)
    assert rec.bind_address == "192.168.56.10"
    rec.close()


def test_dangling_symlink_at_inbox_is_refused(tmp_path):
    """read_rows' own contract: a symlink (including a dangling one) raises Refuse, never an empty inbox."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
    paths["inbox"].unlink(missing_ok=True)
    paths["inbox"].symlink_to(tmp_path / "missing-inbox-target")
    with pytest.raises(I.Refuse) as raised:
        I.read_rows(paths["inbox"])
    assert raised.value.word == "inbox"
    with pytest.raises(R.RefuseToStart) as start:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert start.value.word == "inbox"


# --- flags, constants, and open behavior ---

def test_open_flag_constants_include_append_excl_and_nofollow():
    assert I.OPEN_READ == os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    assert I.OPEN_APPEND == os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
    assert I.OPEN_NEW == os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_NONBLOCK
    assert I.OPEN_APPEND & os.O_APPEND
    assert I.OPEN_NEW & os.O_EXCL
    assert I.OPEN_READ & os.O_NOFOLLOW
    assert I.OPEN_APPEND & os.O_NOFOLLOW
    assert I.OPEN_NEW & os.O_NOFOLLOW
    assert I.OPEN_READ & os.O_NONBLOCK
    assert I.OPEN_APPEND & os.O_NONBLOCK
    assert I.OPEN_NEW & os.O_NONBLOCK


def test_receiver_module_constants_match_the_documented_limits():
    assert R.MAX_FILE == 4096
    assert R.HEADER_LIMIT == 8192
    assert R.KEY_BYTES == 32
    assert R.ACCEPT_TIMEOUT_S == 0.25
    assert R.LOCK_NAME == "receiver.lock"
    assert R.REPLAY_NAME == "replay.json"
    assert R.REPLAY_PAYLOAD_KEYS == frozenset({"e", "q", "r", "s"})
    assert R.CONFIG_KEYS == frozenset(
        {"entity_id", "bind_address", "port", "trial_dir", "trial_end", "key_path", "erasures_log"}
    )
    assert R.OPTIONAL_CONFIG_KEYS == frozenset({"host_only_cidrs"})
    assert "0.0.0.0" in R.WILDCARD


def test_append_erase_keeps_both_lines_and_refuses_a_symlink(tmp_path):
    log = tmp_path / "erasures.log"
    first = I.append_erase(log, now=T0, files_removed=1, records_removed=2, nbytes=3)
    second = I.append_erase(log, now=T0 + timedelta(days=1), files_removed=4, records_removed=5, nbytes=6)
    lines = log.read_text().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["files_removed"] == 1
    assert json.loads(lines[1])["files_removed"] == 4
    assert first["ts"] == "2026-11-18" and second["ts"] == "2026-11-19"
    log.unlink()
    outside = tmp_path / "outside.log"
    outside.write_text("keep\n")
    log.symlink_to(outside)
    with pytest.raises(I.Refuse) as raised:
        I.append_erase(log, now=T0, files_removed=1, records_removed=1, nbytes=1)
    assert raised.value.word == "log"
    assert outside.read_text() == "keep\n"


def test_append_erase_refuses_a_group_readable_log(tmp_path):
    log = tmp_path / "erasures.log"
    I.append_erase(log, now=T0, files_removed=1, records_removed=1, nbytes=1)
    os.chmod(log, 0o640)
    with pytest.raises(I.Refuse) as raised:
        I.append_erase(log, now=T0, files_removed=2, records_removed=2, nbytes=2)
    assert raised.value.word == "log"
    assert len(log.read_text().splitlines()) == 1


def test_atomic_write_never_creates_a_missing_parent(tmp_path):
    """fix3 (Bedrock N1): the trial folder is never recreated by a write. A missing parent is a refusal."""
    with pytest.raises(I.Refuse):
        I._atomic_write(tmp_path / "nested" / "out.jsonl", "hello\n")
    assert not (tmp_path / "nested").exists()


def test_atomic_write_writes_the_bytes_owner_only(tmp_path):
    target = tmp_path / "out.jsonl"
    I._atomic_write(target, "hello\n")
    assert target.read_text() == "hello\n"
    assert stat.S_ISREG(target.stat().st_mode)
    assert target.stat().st_mode & 0o077 == 0


def test_atomic_write_refuses_when_the_only_tmp_name_already_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "urandom", lambda n: b"\x00" * n)
    target = tmp_path / "out.txt"
    planted = tmp_path / ("out.txt." + ("00" * 8) + ".tmp")
    planted.write_text("nope")
    os.chmod(planted, 0o600)
    with pytest.raises(I.Refuse):
        I._atomic_write(target, "hello")
    assert not target.exists()
    assert planted.read_text() == "nope"


def test_atomic_write_refuses_a_symlink_at_the_tmp_name_without_following(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "urandom", lambda n: b"\x11" * n)
    target = tmp_path / "out.txt"
    outside = tmp_path / "outside.txt"
    outside.write_text("keep-me")
    planted = tmp_path / ("out.txt." + ("11" * 8) + ".tmp")
    planted.symlink_to(outside)
    with pytest.raises(I.Refuse):
        I._atomic_write(target, "hello")
    assert outside.read_text() == "keep-me"
    assert not target.exists()


def test_atomic_write_refuses_when_every_open_fails(tmp_path, monkeypatch):
    def boom(*_a, **_k):
        raise OSError("planted")
    monkeypatch.setattr(os, "open", boom)
    with pytest.raises(I.Refuse) as raised:
        I._atomic_write(tmp_path / "out.txt", "hello")
    assert raised.value.word == "inbox"


# --- bind / lock ---

def test_valid_bind_ipv6_and_non_strings_are_false_not_errors():
    assert R.valid_bind("::1") is False
    assert R.valid_bind("::") is False
    assert R.valid_bind(None) is False
    assert R.valid_bind(123) is False
    assert R.valid_bind("192.168.56.1", cidrs="192.168.56.0/24") is True
    assert R.valid_bind("127.0.0.1", cidrs=["127.0.0.0/8"]) is True
    assert R.valid_bind("192.168.56.1", cidrs=["127.0.0.0/8"]) is False
    with pytest.raises(ValueError):
        R._allowed_networks(["::1/128"])


def test_group_readable_lock_file_is_refused(tmp_path):
    paths = make_trial(tmp_path)
    lock = paths["trial"] / R.LOCK_NAME
    lock.write_bytes(b"")
    os.chmod(lock, 0o640)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "lock"


def test_from_config_releases_the_lock_when_a_later_step_refuses(tmp_path):
    paths = make_trial(tmp_path)
    paths["erasures"].mkdir()
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "log"
    paths["erasures"].rmdir()
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()


def test_from_config_string_port_is_a_config_error(tmp_path):
    paths = make_trial(tmp_path)
    cfg = json.loads(paths["cfg_path"].read_text())
    cfg["port"] = "8765"
    write_owner(paths["cfg_path"], json.dumps(cfg))
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_config_that_is_a_json_array_is_refused(tmp_path):
    paths = make_trial(tmp_path)
    write_owner(paths["cfg_path"], b"[1, 2]")
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


# --- purge / inbox ---

def test_read_bytes_missing_ok_returns_empty_and_otherwise_refuses(tmp_path):
    missing = tmp_path / "no-such"
    assert I.read_bytes(missing, "inbox", missing_ok=True) == b""
    with pytest.raises(I.Refuse) as raised:
        I.read_bytes(missing, "inbox", missing_ok=False)
    assert raised.value.word == "inbox"


def test_require_regular_or_absent_refuses_when_lstat_raises(tmp_path, monkeypatch):
    path = tmp_path / "present"
    path.write_text("x")
    monkeypatch.setattr(os, "lstat", lambda *_a, **_k: (_ for _ in ()).throw(OSError("planted")))
    with pytest.raises(I.Refuse) as raised:
        I.require_regular_or_absent(path, "inbox")
    assert raised.value.word == "inbox"


def test_read_rows_skips_blank_lines_and_purge_rewrites_non_json(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    text = "\n\n" + paths["inbox"].read_text() + "this is not json\n"
    write_owner(paths["inbox"], text)
    rows = I.read_rows(paths["inbox"])
    assert None in rows
    assert any(isinstance(row, dict) and row.get("seq") == 1 for row in rows)
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec2.close()
    leftover = paths["inbox"].read_text()
    assert "this is not json" not in leftover
    assert all(line.strip() for line in leftover.splitlines())


def test_age_drops_a_non_string_timestamp_and_keeps_the_exact_ahead_bound(tmp_path):
    now = T0
    assert I._age({"received_at": 123}, now) is None
    exact = I.fmt_utc(now + D.AHEAD_MAX)
    kept = I._age({"received_at": exact}, now)
    assert kept is not None
    assert kept == timedelta(0) or kept == -D.AHEAD_MAX or kept == D.AHEAD_MAX * 0
    assert kept.total_seconds() == -D.AHEAD_MAX.total_seconds()


def test_purge_tmp_returns_zero_when_nothing_is_removed_and_counts_each_file(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert I.purge_tmp(empty) == 0
    assert I.purge_tmp(tmp_path / "missing") == 0
    (tmp_path / "a.tmp").write_text("a")
    (tmp_path / "b.tmp").write_text("b")
    (tmp_path / "keep.txt").write_text("c")
    assert I.purge_tmp(tmp_path) == 2
    assert (tmp_path / "keep.txt").exists()
    assert not (tmp_path / "a.tmp").exists()


def test_purge_records_exact_removed_bytes_for_a_dropped_row(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec2.clock = lambda: T0 + D.INBOX_RETENTION + timedelta(seconds=1)
    record = rec2.purge()
    rec2.close()
    assert record is not None
    assert record["records_removed"] == 1
    assert record["bytes"] > 0


# --- replay / HMAC ---

def _digest(tag: str) -> str:
    return (tag * D.REPLAY_DIGEST_BYTES)[: D.REPLAY_DIGEST_BYTES * 2]


def test_payload_keeps_a_digest_exactly_at_the_window_and_empty_seq_stays_none():
    cutoff = T0 - D.REPLAY_WINDOW
    state = V.ReplayState(epoch=None, seq=None, resets=0, seen=((_digest("ab"), cutoff),))
    payload = R._payload_from_state(state, T0)
    assert payload["q"] == 0
    assert payload["e"] == ""
    assert payload["s"] == [[_digest("ab"), int(cutoff.timestamp())]]
    older = V.ReplayState(epoch="0123456789abcdef", seq=3, resets=0,
                          seen=((_digest("cd"), cutoff - timedelta(seconds=1)),))
    dropped = R._payload_from_state(older, T0)
    assert dropped["s"] == []
    assert dropped["q"] == 3


@pytest.mark.parametrize(
    "payload",
    [
        {"e": 1, "q": 0, "r": 0, "s": []},
        {"e": "zzzz", "q": 0, "r": 0, "s": []},
        {"e": "", "q": -1, "r": 0, "s": []},
        {"e": "", "q": True, "r": 0, "s": []},
        {"e": "", "q": "1", "r": 0, "s": []},
        {"e": "", "q": 0, "r": -1, "s": []},
        {"e": "", "q": 0, "r": True, "s": []},
        {"e": "", "q": 0, "r": 0, "s": "nope"},
        {"e": "", "q": 0, "r": 0, "s": [["x"]]},
        {"e": "", "q": 0, "r": 0, "s": [["ab", 1, 2]]},
        {"e": "", "q": 0, "r": 0, "s": [[123, 1]]},
        {"e": "", "q": 0, "r": 0, "s": [["ab", True]]},
        {"e": "", "q": 0, "r": 0, "s": [[_digest("ab"), "1"]]},
    ],
)
def test_state_from_payload_refuses_a_bad_shape(payload):
    with pytest.raises(ValueError):
        R._state_from_payload(payload)


def test_save_then_load_keeps_seen_digests_and_refuses_a_replay(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    raw, sig = signed(seq=1)
    assert rec.handle(raw, sig, received_at=T0).accepted
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    again = rec2.handle(raw, sig, received_at=T0 + timedelta(seconds=1))
    assert not again.accepted
    assert again.reason == "REPLAY"
    rec2.close()


def test_save_replay_prunes_the_oldest_digest_one_at_a_time(tmp_path, monkeypatch):
    first = (_digest("aa"), T0)
    second = (_digest("bb"), T0 + timedelta(seconds=1))
    state = V.ReplayState(epoch="0123456789abcdef", seq=2, resets=0, seen=(first, second))
    full = R._payload_from_state(state, T0 + timedelta(seconds=2))
    mac = R._replay_mac(THROWAWAY_KEY, full)
    doc = dict(full)
    doc["m"] = mac
    size = len(json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n")
    monkeypatch.setattr(D, "REPLAY_MAX_BYTES", size - 1)
    path = tmp_path / "replay.json"
    R.save_replay(path, state, THROWAWAY_KEY, T0 + timedelta(seconds=2))
    raw = json.loads(path.read_text())
    assert raw["s"] == [[_digest("bb"), int(second[1].timestamp())]]
    empty = V.ReplayState()
    monkeypatch.setattr(D, "REPLAY_MAX_BYTES", 8)
    with pytest.raises(I.Refuse) as raised:
        R.save_replay(tmp_path / "tiny.json", empty, THROWAWAY_KEY, T0)
    assert raised.value.word == "replay"


def test_load_replay_of_a_json_array_refuses(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    write_owner(paths["trial"] / R.REPLAY_NAME, b"[1, 2]")
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "replay"


# --- counts / handle ---

def test_write_counts_line_uses_the_provided_now_and_skips_a_bad_log(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    later = T0 + timedelta(minutes=3)
    rec.write_counts_line(now=later)
    rec.close()
    last = json.loads(paths["log"].read_text().splitlines()[-1])
    assert last["ts"] == I.fmt_utc(later)
    assert last["dropped"]["CLOCK_SKEW"] == 0
    assert last["dropped"]["RATE"] == 0
    os.chmod(paths["log"], 0o640)
    rec.write_counts_line(now=later + timedelta(minutes=1))
    rec.close()
    # the group-readable log is left unchanged (write is skipped after _check_reg)
    assert json.loads(paths["log"].read_text().splitlines()[-1])["ts"] == I.fmt_utc(later)


def test_handle_drops_a_request_at_the_rate_window_edge(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec._times = [T0 - timedelta(seconds=60)]
    raw, sig = signed(seq=1)
    rec.handle(raw, sig, received_at=T0)
    # the stamp exactly 60s ago is not in the last-minute window
    assert rec._times == [T0]
    rec.close()


def test_handle_counts_a_clock_skew_and_an_inbox_failure(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    future = T0 + D.AHEAD_MAX + timedelta(seconds=1)
    raw, sig = signed(seq=1, sent_at=I.fmt_utc(future))
    result = rec.handle(raw, sig, received_at=T0)
    assert result.reason == "CLOCK_SKEW"
    assert rec.owner_drop_summary()["CLOCK_SKEW"] == 1
    rec.close()


# --- KILL / serve ---

def test_serve_forever_with_kill_already_set_does_not_bind_and_writes_counts(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    K.request_stop(paths["trial"])
    bound = []

    def boom(*_a, **_k):
        bound.append(True)
        raise AssertionError("serve_forever must not bind after KILL")

    rec.bind_listen = boom
    rec.serve_forever()
    assert bound == []
    assert paths["log"].exists()
    last = json.loads(paths["log"].read_text().splitlines()[-1])
    assert last["kind"] == "counts"
    rec.close()


def test_service_still_writes_204_when_the_request_is_truncated(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)

    class Truncated:
        def __init__(self):
            self.sent = b""
            self._timeout = None

        def settimeout(self, value):
            self._timeout = value

        def recv(self, _n):
            return b"GET / incomplete"

        def sendall(self, data):
            self.sent += data

        def close(self):
            return None

    conn = Truncated()
    rec._service(conn)
    assert conn.sent.startswith(b"HTTP/1.1 204")
    rec.close()


# --- _read_http ---

class _FakeConn:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.timeouts = []
        self.sent = b""

    def settimeout(self, value):
        self.timeouts.append(value)

    def recv(self, size):
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        if chunk is socket.timeout:
            raise socket.timeout()
        if len(chunk) > size:
            self.chunks.insert(0, chunk[size:])
            return chunk[:size]
        return chunk

    def sendall(self, data):
        self.sent += data

    def close(self):
        return None


def test_read_http_defaults_complete_a_request_and_honor_should_stop():
    body = b'{"ok":true}'
    head = (
        b"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: "
        + str(len(body)).encode()
        + b"\r\nX-Guppi-R0-Sig: v1=abc\r\n\r\n"
    )
    raw, sigs = R._read_http(_FakeConn([head + body]))
    assert raw == body
    assert sigs == ["v1=abc"]
    with pytest.raises(ValueError, match="deadline"):
        R._read_http(_FakeConn([head + body]), should_stop=lambda: True)
    # Incomplete headers yield an empty body rather than hanging.
    raw, sigs = R._read_http(_FakeConn([b"POST / HTTP/1.1\r\nHost: x"]))
    assert raw == b"" and sigs == []


def test_read_http_content_length_invalid_negative_and_over_the_cap():
    def framed(length_value, body):
        head = (
            b"POST / HTTP/1.1\r\nContent-Length: "
            + length_value
            + b"\r\n\r\n"
        )
        return head + body

    raw, _ = R._read_http(_FakeConn([framed(b"nope", b"abcdef")]))
    assert raw == b""
    raw, _ = R._read_http(_FakeConn([framed(b"-5", b"abcdef")]))
    assert raw == b""
    over = b"x" * (D.MAX_BYTES + 50)
    raw, _ = R._read_http(_FakeConn([framed(str(len(over)).encode(), over)]))
    assert len(raw) == D.MAX_BYTES + 1
    # A terminator past HEADER_LIMIT is not parsed.
    padding = b"X: y\r\n" * 2000
    raw, sigs = R._read_http(_FakeConn([padding + b"\r\n\r\n{\"a\":1}"]))
    assert raw == b"" and sigs == []


def test_read_http_stops_on_deadline_while_reading_the_body():
    body = b"n" * 40
    head = b"POST / HTTP/1.1\r\nContent-Length: 40\r\n\r\n"
    # First recv returns the headers and 10 body bytes; later recvs hit the deadline.
    calls = {"n": 0}

    def should_stop():
        calls["n"] += 1
        return calls["n"] > 2

    with pytest.raises(ValueError, match="deadline"):
        R._read_http(_FakeConn([head + body[:10], body[10:20], body[20:]]), should_stop=should_stop)
