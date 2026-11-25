"""R0-PR2 test fixtures.

R0-TV-17 needs a loopback listen socket.  R0 tests live under tests/device_intelligence/, so the DI-0 offline audit hook would
otherwise refuse every bind.  Tests marked r0_loopback pause that hook for the duration of the test only; every other R0 test
keeps the hook.  The receiver itself is still forbidden from making outbound connections (test_r0_receiver_guards.py).
"""
from __future__ import annotations

import pytest

from di_offline_guard import _state


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "r0_loopback: allow a loopback listen socket (R0-TV-17); the DI-0 offline hook is paused for this test only",
    )


@pytest.fixture(autouse=True)
def _r0_loopback_window(request):
    if request.node.get_closest_marker("r0_loopback") is None:
        yield
        return
    previous = _state["active"]
    _state["active"] = None
    try:
        yield
    finally:
        _state["active"] = previous


import r0_db_guard


@pytest.fixture(scope="session", autouse=True)
def _r0_db_connect_hook():
    r0_db_guard.install()
    yield
    r0_db_guard.uninstall()


@pytest.fixture(autouse=True)
def _r0_test_home(tmp_path_factory, monkeypatch):
    """Spec 316 puts erase lines in ~/guppi-r0/erasures.log.  Every R0 test gets its own temporary HOME,
    so no test ever writes the real one."""
    home = tmp_path_factory.mktemp("r0home")
    monkeypatch.setenv("HOME", str(home))
    yield home
