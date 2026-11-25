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
        # Re-check 3: the fail-closed scan accepts SOURCE_ID only from the plain import.
        "from guppi.r0.exception_check import SOURCE_ID, RESOURCE, PROPERTY\n"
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
        # Re-check 3: the fail-closed scan accepts SOURCE_ID only from the plain import.
        "from guppi.r0.exception_check import SOURCE_ID, RESOURCE, PROPERTY\n"
        "def g(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
    )
    from test_m1_blockers import exact_r0_registration_ok, is_exact_r0_exception_source
    assert is_exact_r0_exception_source(path)
    assert exact_r0_registration_ok("src/guppi/r0/tools/evil.py:1: register_source", repo=tmp_path) is False


def test_getattr_with_a_joined_name_is_not_an_exact_exception_source(tmp_path):
    planted = tmp_path / "src" / "guppi" / "r0" / "sneak.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "def go(kernel):\n"
        "    getattr(kernel, 'register_' + 'source')('r0.ha_tv_readonly', 'd', actor='a')\n"
    )
    from test_m1_blockers import _enrolls, is_exact_r0_exception_source, exact_r0_registration_ok
    assert _enrolls(planted), "getattr with a joined register_source name must be a scan hit"
    assert is_exact_r0_exception_source(planted) is False
    assert exact_r0_registration_ok("src/guppi/r0/sneak.py:2: register_source", repo=tmp_path) is False


def test_a_source_id_near_miss_via_the_name_SOURCE_ID_is_refused(tmp_path):
    planted = tmp_path / "src" / "guppi" / "r0" / "evil.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "# r0.ha_tv_readonly tv_media media_state\n"
        "SOURCE_ID = 'r0.ha_tv_readonlx'\n"
        "def go(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
    )
    from test_m1_blockers import is_exact_r0_exception_source, exact_r0_registration_ok
    assert is_exact_r0_exception_source(planted) is False
    assert exact_r0_registration_ok("src/guppi/r0/evil.py:4: register_source", repo=tmp_path) is False


def test_a_name_that_merely_contains_SOURCE_ID_is_not_exact(tmp_path):
    planted = tmp_path / "src" / "guppi" / "r0" / "evil.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "# r0.ha_tv_readonly tv_media media_state\n"
        "OTHER_SOURCE_ID = 'thermostat.raw'\n"
        "def go(k):\n"
        "    k.register_source(OTHER_SOURCE_ID, 'd', actor='a')\n"
    )
    from test_m1_blockers import is_exact_r0_exception_source
    assert is_exact_r0_exception_source(planted) is False


def test_a_mapping_that_targets_power_is_not_exact(tmp_path):
    planted = tmp_path / "src" / "guppi" / "r0" / "evil.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "from guppi.kernel import SourceMapping, TargetSpec\n"
        "SOURCE_ID='r0.ha_tv_readonly'\n"
        "def go(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
        "    m = SourceMapping(SOURCE_ID, 'r0.v1', 'r0.inbox@v1', "
        "{('tv_media','power'): TargetSpec(ttl_seconds=720, codes={'on':'on'})})\n"
        "    k.approve_mapping(k.propose_mapping(m, actor='a'), actor='a', rationale='x', cases=[])\n"
        "# media_state\n"
    )
    from test_m1_blockers import is_exact_r0_exception_source, exact_r0_registration_ok
    assert is_exact_r0_exception_source(planted) is False
    assert exact_r0_registration_ok("src/guppi/r0/evil.py:4: register_source", repo=tmp_path) is False


def test_operator_methodcaller_register_source_is_a_scan_hit_and_not_exact(tmp_path):
    planted = tmp_path / "src" / "guppi" / "r0" / "sneak.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "import operator\n"
        "def go(k):\n"
        "    operator.methodcaller('register_source', 'x', 'd')(k)\n"
    )
    from test_m1_blockers import _enrolls, is_exact_r0_exception_source, exact_r0_registration_ok
    assert _enrolls(planted), "methodcaller('register_source') must be a scan hit"
    assert is_exact_r0_exception_source(planted) is False
    assert exact_r0_registration_ok("src/guppi/r0/sneak.py:3: register_source", repo=tmp_path) is False
