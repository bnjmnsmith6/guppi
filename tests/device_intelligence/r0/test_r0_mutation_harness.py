"""Re-check 5: the R0-PR3 mutation harness counts only real test failures as kills.

Loads tools/r0_pr3_mutation.py by path (src never imports tools/).  Synthetic pytest output only.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from r0_helpers import REPO

_SPEC = importlib.util.spec_from_file_location("r0_pr3_mutation_tool", REPO / "tools" / "r0_pr3_mutation.py")


def _tool():
    saved = sys.argv[:]
    sys.argv = [saved[0]]
    try:
        mod = importlib.util.module_from_spec(_SPEC)
        _SPEC.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


AST_PIN = "tests/device_intelligence/r0/test_r0_exception_check.py::test_src_validator_is_ast_equal_to_the_tools_copy_at_a92754d"


def test_clean_pass_is_a_survivor():
    assert _tool().classify(0, "310 passed")[0] == "survived"


def test_exit_2_and_other_exits_are_global_not_killed():
    t = _tool()
    assert t.classify(2, "ImportError while loading conftest")[0] == "global"
    assert t.classify(4, "")[0] == "global"
    assert t.classify(-9, "")[0] == "global"


def test_errors_only_is_global():
    out = "ERROR tests/x.py::test_a - FileNotFoundError: [Errno 2] No such file or directory: '/t/pytest-of-box/pytest-3'\n301 passed, 9 errors"
    assert _tool().classify(1, out)[:2] == ("global", "exit 1, errors only")


def test_tmp_race_failures_only_is_global():
    out = ("FAILED tests/x.py::test_a - FileNotFoundError: [Errno 2] No such file or directory: "
           "'/t/pytest-of-box/pytest-3/test_a0'\n1 failed, 309 passed")
    assert _tool().classify(1, out)[0] == "global"


def test_only_the_ast_equality_pin_failing_is_global():
    out = f"FAILED {AST_PIN} - AssertionError: assert {{...}} == {{...}}\n1 failed, 309 passed"
    status, reason, tests = _tool().classify(1, out)
    assert (status, reason) == ("global", "only global tests failed")
    assert tests == [AST_PIN]


def test_a_real_failure_alongside_the_pin_is_a_kill():
    out = (f"FAILED {AST_PIN} - AssertionError\n"
           "FAILED tests/x.py::test_refuses - Failed: DID NOT RAISE <class 'AdapterRefused'>\n2 failed")
    status, reason, tests = _tool().classify(1, out)
    assert (status, reason) == ("killed", "behavioural")
    assert tests == ["tests/x.py::test_refuses"]


def test_run_tests_gives_each_worker_its_own_basetemp_and_removes_it(tmp_path, monkeypatch):
    t = _tool()
    seen = {}

    class _Proc:
        returncode = 0
        stdout = "1 passed"
        stderr = ""

    def fake_run(cmd, cwd, **kwargs):
        seen["inner"] = cmd[-1]
        seen["tmpdir"] = kwargs["env"]["TMPDIR"]
        (Path(cwd) / ".pytest-tmp").mkdir()
        return _Proc()

    monkeypatch.setattr(t.subprocess, "run", fake_run)
    assert t.run_tests(tmp_path)[0] == "survived"
    assert f"--basetemp {tmp_path / '.pytest-tmp'}" in seen["inner"]
    assert seen["tmpdir"] == str(tmp_path / ".tmp")
    assert not (tmp_path / ".pytest-tmp").exists()
    assert not (tmp_path / ".tmp").exists()
