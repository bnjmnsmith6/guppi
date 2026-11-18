"""R0-PR3 / R0-TV-22: the enrollment scan is repo-wide (every Python file outside tests/).

Only the exact R0 owner-exception registration is allowed, and never under tools/.
A registration that does not match the exception exactly fails CI.  After expiry, the
live-gate checker (PR #30) fails CI.  This file never writes the live gate.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from r0_helpers import REPO
from test_m1_blockers import registration_hits, exact_r0_registration_ok


def test_r0_tv_22_the_scan_covers_every_python_file_outside_tests():
    # tools/ and src/ scripts are in scope; tests/ is not; the kernel API itself is not a registration.
    hits = registration_hits(REPO)
    tools = [h for h in hits if "/tools/" in h.replace("\\", "/") or h.startswith("tools/")]
    assert tools == [], f"a registration from tools/ fails CI: {tools}"
    # Any remaining hit must be the exact R0 exception in the adapter.
    for h in hits:
        assert exact_r0_registration_ok(h), h


def test_r0_tv_22_a_non_exact_registration_is_rejected(tmp_path):
    planted = tmp_path / "src_like.py"
    planted.write_text("def g(k):\n    k.register_source('other.source', 'd', actor='a')\n")
    from test_m1_blockers import _enrolls, is_exact_r0_exception_source
    hits = _enrolls(planted)
    assert hits
    assert not is_exact_r0_exception_source(planted)


def test_r0_tv_22_a_tools_registration_is_rejected(tmp_path):
    planted = tmp_path / "tools_like.py"
    planted.write_text("def g(k):\n    k.register_source('r0.ha_tv_readonly', 'd', actor='a')\n")
    from test_m1_blockers import _enrolls
    assert _enrolls(planted)
    # even the exact source id is not allowed under tools/
    from test_m1_blockers import allowed_registration
    assert not allowed_registration(planted, under_tools=True)


def test_r0_tv_22_expiry_is_checked_against_the_real_chicago_date():
    import json
    import sys
    sys.path.insert(0, str(REPO / "tools"))
    import r0_gate_exception as ox
    gate = json.loads((REPO / "docs" / "integration" / "di-enrollment-gate.json").read_text())
    ox.validate_gate(gate, today=ox.today_chicago())  # no entry: ok; an expired entry would fail
