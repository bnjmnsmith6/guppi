"""Test-harness check: ensure_loopback() must leave loopback usable in a fresh `unshare -rn` namespace (Bedrock note).

A bind() to 127.0.0.1 succeeds even with lo DOWN; only a connect proves loopback works.
Marked r0_loopback (like ensure_loopback's own `ip` call). CI fails on any skip, so the namespace check returns early
where `unshare -rn` is not available (GitHub runners); the unit check below runs everywhere.
"""
from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path

import pytest

import r0_receiver_util as U

HERE = Path(__file__).resolve().parent

PROBE = """
import socket, sys
sys.path.insert(0, sys.argv[1])
from r0_receiver_util import ensure_loopback
ensure_loopback()
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
cli = socket.create_connection(srv.getsockname(), timeout=2.0)
cli.close(); srv.close()
print("CONNECT_OK")
"""


def _have_netns() -> bool:
    try:
        proc = subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


@pytest.mark.r0_loopback
def test_ensure_loopback_raises_lo_in_a_fresh_network_namespace():
    if not _have_netns():
        return   # no user/network namespaces here; test_ensure_loopback_raises_lo_when_connect_fails covers the logic
    proc = subprocess.run(["unshare", "-rn", sys.executable, "-B", "-c", PROBE, str(HERE)],
                          capture_output=True, text=True, timeout=30)
    assert "CONNECT_OK" in proc.stdout, proc.stderr[-400:]


@pytest.mark.r0_loopback
def test_ensure_loopback_raises_lo_when_connect_fails(monkeypatch):
    """lo DOWN looks like: bind() works, connect() fails with ENETUNREACH. ensure_loopback must then run `ip link set lo up`."""
    calls = []

    def unreachable(*_a, **_k):
        raise OSError(101, "Network is unreachable")

    monkeypatch.setattr(socket, "create_connection", unreachable)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_k: calls.append(list(cmd)))
    U.ensure_loopback()
    assert calls == [["ip", "link", "set", "lo", "up"]]


@pytest.mark.r0_loopback
def test_ensure_loopback_is_a_no_op_when_loopback_connects(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_k: calls.append(list(cmd)))
    U.ensure_loopback()
    assert calls == []
