"""R0-PR3 / R0-TV-22: the enrollment scan is repo-wide (every Python file outside tests/).

Only the exact R0 owner-exception registration is allowed, and never under tools/.
A registration that does not match the exception exactly fails CI.  After expiry, the
live-gate checker (PR #30) fails CI.  This file never writes the live gate.
"""
from __future__ import annotations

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


def test_a_tools_hit_is_never_ok():
    from test_m1_blockers import exact_r0_registration_ok
    assert exact_r0_registration_ok("tools/r0_gate_exception.py:1: register_source") is False


def test_a_non_exact_file_under_r0_is_not_ok():
    from test_m1_blockers import exact_r0_registration_ok
    # currency.py is in src/guppi/r0/ but does not register the exception source
    assert exact_r0_registration_ok("src/guppi/r0/currency.py:1: register_source") is False


def test_allowed_registration_rejects_an_otherwise_exact_tools_file(tmp_path):
    planted = tmp_path / "tools_like.py"
    planted.write_text(
        "SOURCE_ID = 'r0.ha_tv_readonly'\n"
        "RESOURCE = 'tv_media'\n"
        "PROPERTY = 'media_state'\n"
        "def g(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
    )
    from test_m1_blockers import allowed_registration, is_exact_r0_exception_source
    assert is_exact_r0_exception_source(planted)
    assert allowed_registration(planted, under_tools=True) is False
    assert allowed_registration(planted, under_tools=False) is True


def test_registration_hits_includes_tools_on_a_tmp_tree(tmp_path):
    repo = tmp_path / "tree"
    (repo / "src" / "guppi" / "r0").mkdir(parents=True)
    (repo / "tools").mkdir()
    (repo / "src" / "guppi" / "r0" / "ok.py").write_text("# no registration\n")
    (repo / "tools" / "evil.py").write_text("def g(k):\n    k.register_source('other.source', 'd', actor='a')\n")
    from test_m1_blockers import registration_hits
    hits = registration_hits(repo)
    assert any(h.startswith("tools/evil.py:") for h in hits), hits


def test_a_tools_subdir_under_r0_is_never_ok(tmp_path):
    path = tmp_path / "src" / "guppi" / "r0" / "tools" / "evil.py"
    path.parent.mkdir(parents=True)
    path.write_text(
        "SOURCE_ID = 'r0.ha_tv_readonly'\n"
        "RESOURCE = 'tv_media'\n"
        "PROPERTY = 'media_state'\n"
        "def g(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
    )
    from test_m1_blockers import exact_r0_registration_ok, is_exact_r0_exception_source
    assert is_exact_r0_exception_source(path)
    assert exact_r0_registration_ok("src/guppi/r0/tools/evil.py:1: register_source", repo=tmp_path) is False
