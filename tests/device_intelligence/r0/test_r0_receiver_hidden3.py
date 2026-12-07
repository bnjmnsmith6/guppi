"""Hidden set 3, C02 (spec 3.3: a constant 204 for every outcome), on the receiver branch (#31).

An oversize body (more than 1024 bytes) is dropped as TOO_LARGE.  The receiver reads at most 1025 body bytes.  If it then
closes the connection with the rest of the body still unread, the kernel answers with a TCP reset (RST) instead of a normal
close, and the client can lose the 204 or see "connection reset".  That is a reply a sender can tell apart from every other
drop.  These tests send real oversize bodies over loopback and require the exact same 204 bytes, with a normal close, every time.

Offline: loopback only, marked r0_loopback.  Written red first (Bedrock hidden set 3, C02).
"""
from __future__ import annotations

import socket
import threading

import pytest

from r0_receiver_util import BIND, T0, ensure_loopback, free_loopback_port, make_trial, signed

from guppi.r0 import receiver as R

EXPECTED = b"HTTP/1.1 204 No Content\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


def _start(rec):
    ready = threading.Event()
    rec.listening = ready
    thread = threading.Thread(target=rec.serve_forever, name="r0-receiver", daemon=True)
    thread.start()
    assert ready.wait(2.0), "the receiver did not start listening"
    return thread


def _stop(rec, thread):
    rec.shutdown()
    thread.join(3.0)
    assert not thread.is_alive()


def _exchange(port: int, raw: bytes, sigs: list[str]) -> tuple[bytes, str | None]:
    """Send one full request like a normal client (all bytes, then read).  Returns (reply bytes, error name or None)."""
    head = ["POST /guppi-r0 HTTP/1.1", f"Host: {BIND}:{port}", f"Content-Length: {len(raw)}", "Content-Type: application/json"]
    head += ["X-Guppi-R0-Sig: " + s for s in sigs]
    req = ("\r\n".join(head) + "\r\n\r\n").encode() + raw
    reply = b""
    with socket.create_connection((BIND, port), timeout=3.0) as s:
        try:
            s.sendall(req)
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    return reply, None
                reply += chunk
        except OSError as exc:
            return reply, type(exc).__name__


@pytest.mark.r0_loopback
@pytest.mark.parametrize("size", [1025, 1100, 2048, 4096, 16384, 65536])
def test_c02_oversize_body_gets_the_same_full_204_and_a_normal_close(tmp_path, size):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    try:
        results = []
        for i in range(5):
            raw = (b'{"pad":"' + b"x" * size + b'"}')[:size]
            results.append(_exchange(port, raw, ["v1=" + "ab" * 32]))
        assert results == [(EXPECTED, None)] * 5, results
        assert rec.counts["dropped"].get("TOO_LARGE", 0) == 5
        assert rec.inbox_count() == 0
    finally:
        _stop(rec, thread)


@pytest.mark.r0_loopback
def test_c02_reply_bytes_are_identical_for_accept_small_drop_and_oversize_drop(tmp_path):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    try:
        ok_raw, ok_sigs = signed()
        accepted = _exchange(port, ok_raw, ok_sigs)
        bad_sig = _exchange(port, ok_raw, ["v1=" + "00" * 32])
        oversize = _exchange(port, b"y" * 3000, ok_sigs)
        assert accepted == bad_sig == oversize == (EXPECTED, None)
        assert rec.inbox_count() == 1
    finally:
        _stop(rec, thread)


@pytest.mark.r0_loopback
def test_c02_draining_is_bounded_and_the_receiver_keeps_serving(tmp_path):
    """A declared length far above the drain cap, with the client stopping early, does not wedge the receiver: it answers 204,
    stores nothing, and the next signed push is accepted."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    try:
        head = (f"POST /guppi-r0 HTTP/1.1\r\nHost: {BIND}:{port}\r\nContent-Length: 10000000\r\n"
                "Content-Type: application/json\r\n\r\n").encode()
        with socket.create_connection((BIND, port), timeout=3.0) as s:
            s.sendall(head + b"z" * 2000)
            s.shutdown(socket.SHUT_WR)
            reply = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                reply += chunk
        assert reply == EXPECTED
        ok_raw, ok_sigs = signed()
        assert _exchange(port, ok_raw, ok_sigs) == (EXPECTED, None)
        assert rec.inbox_count() == 1
    finally:
        _stop(rec, thread)


def test_c02_drain_cap_is_a_fixed_bounded_constant():
    from guppi.r0 import defaults as D
    assert D.DRAIN_MAX_BYTES == 64 * 1024
    assert D.MAX_BYTES < D.DRAIN_MAX_BYTES
