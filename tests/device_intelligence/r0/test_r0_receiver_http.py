"""R0-PR2: loopback HTTP receiver (R0-TV-17, 18, 27 bind-in-use, 14 exit, 32 while ingesting).

Sockets are loopback only, and only in tests marked r0_loopback (the DI-0 hook is paused for those).  Written before the
receiver's serve loop.
"""
from __future__ import annotations

import socket
import threading
import time

import pytest

from r0_receiver_util import (BIND, T0, ensure_loopback, free_loopback_port, http_post, inbox_rows, make_trial, signed)

from guppi.r0 import kill as K
from guppi.r0 import receiver as R


def _start(paths, rec):
    ready = threading.Event()
    rec.listening = ready
    thread = threading.Thread(target=rec.serve_forever, name="r0-receiver", daemon=True)
    thread.start()
    assert ready.wait(2.0), "the receiver did not start listening"
    return thread


def _stop(rec, thread, timeout=3.0):
    rec.shutdown()
    thread.join(timeout)
    assert not thread.is_alive(), "the receiver thread did not exit"


@pytest.mark.r0_loopback
def test_r0_tv_17_loopback_accepts_a_signed_push(tmp_path):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(paths, rec)
    try:
        status, body_out, headers = http_post(BIND, port, *signed())
        assert status == 204 and body_out == b""
        assert rec.inbox_count() == 1
        rows = inbox_rows(paths["inbox"])
        assert rows[0]["state"] == "playing"
    finally:
        _stop(rec, thread)


@pytest.mark.r0_loopback
def test_r0_tv_17_outbound_connect_from_the_receiver_is_not_used(tmp_path, monkeypatch):
    """Runtime half of R0-TV-17: a loopback request works even if connect/getaddrinfo would raise."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)

    import socket as socket_mod
    original_connect = socket_mod.socket.connect

    def guarded_connect(self, address):
        # The test client may connect to the receiver; the receiver process/thread must not.
        if threading.current_thread().name == "r0-receiver":
            raise AssertionError("receiver attempted socket.connect(%r)" % (address,))
        return original_connect(self, address)

    monkeypatch.setattr(socket_mod.socket, "connect", guarded_connect)
    thread = _start(paths, rec)
    try:
        status, body_out, _ = http_post(BIND, port, *signed())
        assert status == 204 and body_out == b""
        assert rec.inbox_count() == 1
    finally:
        _stop(rec, thread)


@pytest.mark.r0_loopback
@pytest.mark.parametrize("kind", ["accept", "drop", "kill"])
def test_r0_tv_18_response_is_the_same_for_accept_drop_and_kill(tmp_path, kind):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    if kind == "kill":
        # KILL set after from_config and before serve: no 5s grace. The process must exit
        # without accepting. Connection refused is the stop, not a different HTTP body.
        K.request_stop(paths["trial"])
        rec.listening = threading.Event()
        thread = threading.Thread(target=rec.serve_forever, name="r0-receiver", daemon=True)
        thread.start()
        rec.listening.wait(1.0)
        with pytest.raises(OSError):
            http_post(BIND, port, *signed(), timeout=1.0)
        thread.join(5.0)
        assert not thread.is_alive()
        assert rec.inbox_count() == 0
        return
    thread = _start(paths, rec)
    try:
        if kind == "drop":
            raw, headers = signed()
            headers = ["v1=" + "00" * 32]
        else:
            raw, headers = signed()
        status, body_out, _ = http_post(BIND, port, raw, headers)
        assert status == 204
        assert body_out == b""
    finally:
        _stop(rec, thread)


@pytest.mark.r0_loopback
def test_r0_tv_14_kill_exits_the_server_within_5_seconds(tmp_path):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(paths, rec)
    try:
        status, _, _ = http_post(BIND, port, *signed())
        assert status == 204 and rec.inbox_count() == 1
        started = time.monotonic()
        K.request_stop(paths["trial"])
        thread.join(5.0)
        elapsed = time.monotonic() - started
        assert not thread.is_alive(), "the receiver did not exit after KILL"
        assert elapsed <= 5.0
        assert K.status_answer(paths["trial"]) == "R0 is stopped by the owner; no current reading"
    finally:
        rec.shutdown()
        thread.join(2.0)


@pytest.mark.r0_loopback
def test_r0_tv_32_kill_while_ingesting_stops_within_5s_and_does_not_append(tmp_path):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(paths, rec)
    try:
        before = rec.inbox_count()
        for seq in range(1, 4):
            http_post(BIND, port, *signed(seq=seq, sent_at="2026-11-18T19:29:59.000000Z"))
        mid = rec.inbox_count()
        assert mid >= before + 1
        started = time.monotonic()
        K.request_stop(paths["trial"])
        # A burst after the KILL entry appears must not grow the inbox.
        for seq in range(10, 16):
            try:
                http_post(BIND, port, *signed(seq=seq, sent_at="2026-11-18T19:29:59.000000Z"), timeout=1.0)
            except OSError:
                break
        thread.join(5.0)
        elapsed = time.monotonic() - started
        assert not thread.is_alive()
        assert elapsed <= 5.0
        after = rec.inbox_count()
        # No record written after KILL.  A request that was already mid-verify before KILL may have finished;
        # anything started after request_stop must not have been stored.  We sample the inbox after the stop.
        # The mid count is the last count we observed before creating KILL; after may equal mid, never mid + burst.
        assert after <= mid
        assert after < mid + 6
        assert K.adapter_must_stop(paths["trial"]) is True
    finally:
        rec.shutdown()
        thread.join(2.0)


@pytest.mark.r0_loopback
def test_r0_tv_27_bound_socket_is_the_configured_address(tmp_path):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port, bind=BIND)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(paths, rec)
    try:
        host, bound_port = rec.bound_address()
        assert host == BIND
        assert bound_port == port
        assert host not in {"0.0.0.0", "::"}
    finally:
        _stop(rec, thread)


@pytest.mark.r0_loopback
def test_header_name_is_collected_case_insensitively(tmp_path):
    """PR1 deviation 6: urllib sends X-guppi-r0-sig; the receiver must accept any case."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(paths, rec)
    try:
        raw, headers = signed()
        # Send the header with a lowercase name via a raw socket, not http_post's canonical title case.
        import socket
        msg = (
            f"POST /guppi-r0 HTTP/1.1\r\nHost: {BIND}:{port}\r\nContent-Length: {len(raw)}\r\n"
            f"x-guppi-r0-sig: {headers[0]}\r\n\r\n"
        ).encode() + raw
        with socket.create_connection((BIND, port), timeout=2.0) as s:
            s.sendall(msg)
            s.recv(256)
        assert rec.inbox_count() == 1
    finally:
        _stop(rec, thread)


@pytest.mark.r0_loopback
def test_bind_oserror_refuses_and_closes_the_socket(tmp_path, monkeypatch):
    """A failed bind is RefuseToStart('bind'), not an uncaught OSError. The socket is closed."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, bind="127.0.0.1", port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    closed = {"n": 0}
    orig_close = socket.socket.close

    def boom(self, _addr):
        raise OSError("planned bind failure")

    def close(self):
        closed["n"] += 1
        orig_close(self)

    monkeypatch.setattr(socket.socket, "bind", boom)
    monkeypatch.setattr(socket.socket, "close", close)
    with pytest.raises(R.RefuseToStart) as raised:
        rec.bind_listen("127.0.0.1", port)
    assert raised.value.word == "bind"
    assert rec._listen is None
    assert closed["n"] >= 1


@pytest.mark.r0_loopback
def test_getsockname_mismatch_refuses_and_does_not_listen(tmp_path, monkeypatch):
    """If the kernel reports a different address than the config after bind, refuse and close; do not listen."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, bind="127.0.0.1", port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    closed = {"n": 0}
    orig_getsockname = socket.socket.getsockname
    orig_close = socket.socket.close

    def lie(self):
        _host, port_ = orig_getsockname(self)
        return ("0.0.0.0", port_)

    def close(self):
        closed["n"] += 1
        orig_close(self)

    monkeypatch.setattr(socket.socket, "getsockname", lie)
    monkeypatch.setattr(socket.socket, "close", close)
    with pytest.raises(R.RefuseToStart) as raised:
        rec.bind_listen("127.0.0.1", port)
    assert raised.value.word == "bind"
    assert rec._listen is None
    assert closed["n"] >= 1
