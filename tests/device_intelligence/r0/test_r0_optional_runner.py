"""R0-PR1, Bedrock re-check 2 must-fixes 1 and 2: the local-only checks fail closed and every run leaves a provable record.

The runner (optional/run_r0_optional_checks.py) is not collected by CI and is never executed here: these tests only call its pure
functions and read its source.  Nothing here opens a socket or starts a process."""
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
    assert R.EXPECTED_PASSED == 144
    assert R.summary_ok("144 passed in 0.24s")
    for bad in ["5 passed, 1 skipped in 0.1s", "143 passed in 0.2s", "144 passed, 1 skipped in 0.2s", "144 passed, 1 warning in 0.2s",
                "144 passed, 1 xfailed in 0.2s", "144 passed, 1 deselected in 0.2s", "1 error in 0.1s", "", "145 passed in 0.2s"]:
        assert not R.summary_ok(bad), bad


def test_rc2_mf2_runner_hashes_the_files_that_matter():
    R = _runner()
    assert set(R.HASHED) == {"tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py",
                             "tests/device_intelligence/r0/optional/check_r0_yaml_parity.py",
                             "tests/device_intelligence/r0/optional/requirements-r0-optional.txt",
                             "src/guppi/r0/ha/guppi_r0_package.yaml", "src/guppi/r0/ha/push.py"}


def test_rc2_mf2_record_carries_every_required_field():
    R = _runner()
    rec = R.format_record(commit="c" * 40, clean=True, hashes={"src/guppi/r0/ha/push.py": "ab" * 32}, pip_output="Successfully installed x",
                          python="3.11.17", packages={"jinja2": "3.1.6"}, summary="144 passed in 0.2s", ran_by="tester",
                          when="2026-11-18 16:00 CST", ok=True)
    for needle in ["c" * 40, "ab" * 32, "Successfully installed x", "3.11.17", "jinja2 3.1.6", "144 passed in 0.2s", "tester",
                   "2026-11-18 16:00 CST", "PASS", "--require-hashes"]:
        assert needle in rec, needle
    bad = R.format_record(commit="c" * 40, clean=False, hashes={}, pip_output="", python="3.11.17", packages={},
                          summary="5 passed, 1 skipped", ran_by="tester", when="w", ok=False)
    assert "FAIL" in bad and "PASS" not in bad


def test_rc2_mf2_runner_refuses_a_dirty_tree_and_requires_a_name():
    text = (OPTIONAL / "run_r0_optional_checks.py").read_text()
    assert "--require-hashes" in text and "--no-index" in text and "--ran-by" in text and "status" in text
