"""Second test-only mutation kill pass. Behavioral pins only. No product-src changes.

Loopback is not required here. Throwaway keys; example entity only.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from r0_helpers import THROWAWAY_KEY
from r0_receiver_util import T0, make_trial, signed, write_owner

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import receiver as R


def _digest(tag: str) -> str:
    return (tag * D.REPLAY_DIGEST_BYTES)[: D.REPLAY_DIGEST_BYTES * 2]


def test_lock_symlink_is_refused_without_following(tmp_path):
    paths = make_trial(tmp_path)
    outside = tmp_path / "outside.lock"
    outside.write_bytes(b"keep")
    os.chmod(outside, 0o600)
    lock = paths["trial"] / R.LOCK_NAME
    lock.symlink_to(outside)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "lock"
    assert outside.read_bytes() == b"keep"


def test_acquire_lock_opens_with_rdwr_creat_nofollow_and_nonblock(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    seen = {}
    real = os.open

    def wrapped(path, flags, mode=0o777, *a, **k):
        if Path(path).name == R.LOCK_NAME:
            seen["flags"] = flags
            seen["mode"] = mode
        return real(path, flags, mode, *a, **k)

    monkeypatch.setattr(os, "open", wrapped)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
    flags = seen["flags"]
    assert flags & os.O_RDWR
    assert flags & os.O_CREAT
    assert flags & os.O_NOFOLLOW
    assert flags & os.O_NONBLOCK
    assert seen["mode"] == 0o600


def test_allowed_networks_refuses_an_ipv6_constant(monkeypatch):
    monkeypatch.setattr(D, "HOST_ONLY_CIDRS", ("::1/128",))
    with pytest.raises(ValueError):
        R._allowed_networks(None)


def test_valid_bind_of_a_list_is_false_not_a_type_error():
    assert R.valid_bind(["127.0.0.1"]) is False
    assert R.valid_bind("0.0.0.0") is False


def test_config_array_of_required_key_names_is_still_refused(tmp_path):
    """A JSON array whose values are the required key names must not be treated as a config object."""
    paths = make_trial(tmp_path)
    write_owner(paths["cfg_path"], json.dumps(sorted(R.CONFIG_KEYS)))
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_payload_seq_zero_loads_as_no_sequence_and_first_body_is_accepted(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
    payload = {"e": "", "q": 0, "r": 0, "s": []}
    mac = R._replay_mac(THROWAWAY_KEY, payload)
    write_owner(paths["trial"] / R.REPLAY_NAME, json.dumps({**payload, "m": mac}))
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2._state.seq is None
    assert rec2.handle(*signed(seq=1), received_at=T0).accepted is True
    rec2.close()


def test_hand_edited_replay_mac_is_refused(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    path = paths["trial"] / R.REPLAY_NAME
    doc = json.loads(path.read_text())
    doc["m"] = "00" * 32
    write_owner(path, json.dumps(doc))
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "replay"


def test_owner_drop_summary_is_zero_when_nothing_has_been_dropped(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.owner_drop_summary() == {"CLOCK_SKEW": 0, "RATE": 0}
    rec.close()


def test_replay_mac_changes_when_the_key_or_payload_changes():
    payload = {"e": "", "q": 0, "r": 0, "s": []}
    a = R._replay_mac(THROWAWAY_KEY, payload)
    b = R._replay_mac(bytes(range(1, 33)), payload)
    c = R._replay_mac(THROWAWAY_KEY, {"e": "", "q": 1, "r": 0, "s": []})
    assert a != b and a != c
    assert len(a) == 64


def test_write_204_swallows_a_send_error():
    class Boom:
        def sendall(self, _data):
            raise OSError("planted")

    R._write_204(Boom())


def test_release_lock_of_none_is_a_no_op():
    R._release_lock(None)


def test_list_accepted_skips_non_objects_and_rows_missing_keys(tmp_path):
    path = tmp_path / "inbox.jsonl"
    good = {"seq": 1, "kind": "change", "state": "playing", "received_at": "2026-11-18T19:30:00.000000Z"}
    path.write_text("\n" + json.dumps(good) + "\n[1]\n" + json.dumps({"seq": 2}) + "\n")
    os.chmod(path, 0o600)
    listed = I.list_accepted(path)
    assert listed == [good]


def test_state_from_payload_refuses_a_stamp_that_fromtimestamp_cannot_hold():
    with pytest.raises(ValueError):
        R._state_from_payload({"e": "", "q": 0, "r": 0, "s": [[_digest("ab"), 2**63]]})


def test_inbox_max_seq_ignores_other_epochs_and_bad_rows(tmp_path):
    path = tmp_path / "inbox.jsonl"
    rows = [
        {"epoch": "other", "seq": 9},
        {"epoch": "0123456789abcdef", "seq": 2},
        {"epoch": "0123456789abcdef", "seq": "nope"},
        "skip",
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    os.chmod(path, 0o600)
    assert R._inbox_max_seq(path, None) is None
    assert R._inbox_max_seq(path, "0123456789abcdef") == 2


def test_read_http_retries_after_a_header_timeout_and_keeps_both_sig_headers():
    body = b'{"ok":true}'
    head = (
        b"POST / HTTP/1.1\r\nContent-Length: "
        + str(len(body)).encode()
        + b"\r\nX-Guppi-R0-Sig: v1=one\r\nX-Guppi-R0-Sig: v1=two\r\n\r\n"
    )
    import socket
    from test_r0_receiver_mut_kill import _FakeConn
    raw, sigs = R._read_http(_FakeConn([socket.timeout, head + body]))
    assert raw == body
    assert sigs == ["v1=one", "v1=two"]
