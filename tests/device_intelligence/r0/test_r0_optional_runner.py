"""R0-PR1, Bedrock re-check 2 must-fixes 1 and 2, and re-check 3 must-fix 3: the local-only checks fail closed and every run
leaves a provable record bound to a clean worktree.

The runner (optional/run_r0_optional_checks.py) is not collected by CI.  These tests call its functions (with `_git` and
`subprocess.run` stubbed) and read its source.  Nothing here opens a socket or starts a process."""
from __future__ import annotations

import ast
import importlib.util

import pytest

from r0_helpers import REPO

OPTIONAL = REPO / "tests" / "device_intelligence" / "r0" / "optional"
CHECKS = [OPTIONAL / "check_r0_jinja_runtime.py", OPTIONAL / "check_r0_yaml_parity.py"]


def _runner():
    spec = importlib.util.spec_from_file_location("r0_optional_runner", OPTIONAL / "run_r0_optional_checks.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("path", CHECKS, ids=lambda p: p.name)
def test_rc2_mf1_checks_import_their_packages_plainly(path):
    """A missing package must be a collection error (non-zero exit), never a skip."""
    text = path.read_text()
    assert "importorskip" not in text and "pytest.skip" not in text and "skipif" not in text
    top = {ast.unparse(n) for n in ast.parse(text).body if isinstance(n, (ast.Import, ast.ImportFrom))}
    want = "import jinja2" if "jinja" in path.name else "import yaml"
    assert want in top


def test_rc2_mf1_runner_accepts_only_the_exact_expected_summary():
    R = _runner()
    assert R.EXPECTED_PASSED == 145
    assert R.summary_ok("145 passed in 0.24s")
    for bad in ["5 passed, 1 skipped in 0.1s", "144 passed in 0.2s", "145 passed, 1 skipped in 0.2s", "145 passed, 1 warning in 0.2s",
                "145 passed, 1 xfailed in 0.2s", "145 passed, 1 deselected in 0.2s", "1 error in 0.1s", "", "146 passed in 0.2s"]:
        assert not R.summary_ok(bad), bad


def test_rc2_mf2_runner_hashes_the_files_that_matter():
    R = _runner()
    assert set(R.HASHED) == {"tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py",
                             "tests/device_intelligence/r0/optional/check_r0_yaml_parity.py",
                             "tests/device_intelligence/r0/optional/requirements-r0-optional.txt",
                             "tests/device_intelligence/r0/optional/run_r0_optional_checks.py",
                             "src/guppi/r0/ha/guppi_r0_package.yaml", "src/guppi/r0/ha/push.py",
                             "src/guppi/r0/ha_lint.py", "src/guppi/r0/defaults.py"}


def test_rc2_mf2_record_carries_every_required_field():
    R = _runner()
    rec = R.format_record(commit="c" * 40, clean=True, hashes={"src/guppi/r0/ha/push.py": "ab" * 32}, pip_output="Successfully installed x",
                          python="3.11.17", pytest_version="9.1.1", packages={"jinja2": "3.1.6"}, summary="145 passed in 0.2s",
                          ran_by="tester", when="2026-11-18 16:00 CST", ok=True)
    for needle in ["c" * 40, "ab" * 32, "Successfully installed x", "3.11.17", "pytest: 9.1.1", "jinja2 3.1.6",
                   "145 passed in 0.2s", "tester", "2026-11-18 16:00 CST", "PASS", "--require-hashes", "tree clean: yes"]:
        assert needle in rec, needle
    bad = R.format_record(commit="c" * 40, clean=False, hashes={}, pip_output="", python="3.11.17", pytest_version="9.1.1",
                          packages={}, summary="5 passed, 1 skipped", ran_by="tester", when="w", ok=False)
    assert "FAIL" in bad and "PASS" not in bad and "tree clean: NO" in bad


def test_rc3_mf3_tree_is_clean_is_whole_tree_and_refuses_any_dirty_path(monkeypatch):
    """The clean check is `git status --porcelain` with no path filter: any dirty or untracked file is a refusal."""
    R = _runner()
    seen = []

    def dirty(*args):
        seen.append(args)
        return " M src/guppi/r0/ha_lint.py"

    monkeypatch.setattr(R, "_git", dirty)
    assert R.tree_is_clean() is False
    assert seen == [("status", "--porcelain")]          # no hashed-path filter
    seen.clear()
    monkeypatch.setattr(R, "_git", lambda *a: seen.append(a) or "")
    assert R.tree_is_clean() is True
    assert seen == [("status", "--porcelain")]


def test_rc3_mf3_runner_records_fail_and_does_not_run_tests_when_dirty(monkeypatch, tmp_path):
    """A dirty worktree (including a file the record did not previously hash) is recorded as FAIL; pytest is not started."""
    R = _runner()

    def fake_git(*args):
        if args == ("rev-parse", "HEAD"):
            return "c" * 40
        if args == ("status", "--porcelain"):
            return " M docs/integration/R0-PR1-RESULTS.md"
        raise AssertionError(args)

    monkeypatch.setattr(R, "_git", fake_git)

    def no_subprocess(*args, **kwargs):
        raise AssertionError(f"subprocess.run must not run on a dirty tree: {args!r}")

    monkeypatch.setattr(R.subprocess, "run", no_subprocess)
    out = tmp_path / "record.md"
    rc = R.main(["--wheels", str(tmp_path / "wheels"), "--ran-by", "tester", "--out", str(out)])
    assert rc == 1
    rec = out.read_text()
    assert "FAIL" in rec and "tree clean: NO" in rec and "PASS" not in rec
    assert "not run" in rec
