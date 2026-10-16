"""DI-0 offline guard (test plan section 1, DI-AC4).

A process-wide audit hook (``sys.addaudithook``; it cannot be removed once installed) refuses every socket creation, connection, name
resolution, process launch and URL open while a Device Intelligence test runs.  A refused attempt raises inside the code that made it,
and is also recorded: code that swallows the exception (a researcher that records failures, say) still fails the session at the end,
because any recorded attempt outside the meta-tests that provoke one on purpose is an error.
"""
from __future__ import annotations

import sys

import pytest

from di_offline_guard import ATTEMPTS, _state  # noqa: F401  (installs the audit hook on import)


def pytest_configure(config):
    config.addinivalue_line("markers", "offline_guard_meta: a test that provokes the offline guard on purpose")


@pytest.fixture(autouse=True)
def _offline_guard(request):
    _state["active"] = request.node.nodeid
    _state["meta"] = request.node.get_closest_marker("offline_guard_meta") is not None
    try:
        yield
    finally:
        _state["active"] = None
        _state["meta"] = False


def pytest_sessionfinish(session, exitstatus):
    unexpected = [a for a in ATTEMPTS if not a[2]]
    if unexpected:
        for test_id, event, _ in unexpected:
            sys.stderr.write(f"\nDI-0 offline guard: {test_id} attempted {event}\n")
        session.exitstatus = 1
