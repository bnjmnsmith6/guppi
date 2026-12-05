"""R0-PR1, Bedrock re-check 2 must-fixes 1 and 2, and re-check 3 must-fix 3: the local-only checks fail closed and every run
leaves a provable record bound to a clean worktree.

The runner (optional/run_r0_optional_checks.py) is not collected by CI.  These tests call its functions (with `_git` and
`subprocess.run` stubbed) and read its source.  One follow-up test runs real git in a throwaway repo, with the DI-0
offline guard released only for that call, to prove an unstaged tracked edit records FAIL instead of raising."""
from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys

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
    rec = R.format_record(commit="c" * 40, clean=True, ignored=[], hashes={"src/guppi/r0/ha/push.py": "ab" * 32}, pip_output="Successfully installed x",
                          python="3.11.17", pytest_version="9.1.1", packages={"jinja2": "3.1.6"}, summary="145 passed in 0.2s",
                          ran_by="tester", when="2026-11-18 16:00 CST", ok=True)
    for needle in ["c" * 40, "ab" * 32, "Successfully installed x", "3.11.17", "pytest: 9.1.1", "jinja2 3.1.6",
                   "145 passed in 0.2s", "tester", "2026-11-18 16:00 CST", "PASS", "--require-hashes", "tree clean: yes",
                   "ignored: none", "index flags: none"]:
        assert needle in rec, needle
    bad = R.format_record(commit="c" * 40, clean=False, ignored=["src/guppi/r0/__pycache__/x.pyc"], hashes={}, pip_output="",
                          python="3.11.17", pytest_version="9.1.1", packages={}, summary="5 passed, 1 skipped", ran_by="tester",
                          when="w", ok=False)
    assert "FAIL" in bad and "PASS" not in bad and "tree clean: NO" in bad
    assert "ignored: NO" in bad


def test_rc3_mf3_tree_is_clean_is_whole_tree_and_refuses_any_dirty_path(monkeypatch):
    """The clean check is `git status --porcelain` with no path filter: any dirty or untracked file is a refusal."""
    R = _runner()
    seen = []

    def dirty(*args):
        seen.append(args)
        return " M src/guppi/r0/ha_lint.py"

    monkeypatch.setattr(R, "_git", dirty)
    assert R.tree_is_clean() is False
    assert seen == [("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all")]          # no hashed-path filter
    seen.clear()
    monkeypatch.setattr(R, "_git", lambda *a: seen.append(a) or "")
    assert R.tree_is_clean() is True
    assert seen == [("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all")]


def test_rc3_mf3_runner_records_fail_and_does_not_run_tests_when_dirty(monkeypatch, tmp_path):
    """A dirty worktree (including a file the record did not previously hash) is recorded as FAIL; pytest is not started."""
    R = _runner()

    def fake_git(*args):
        if args == ("rev-parse", "HEAD"):
            return "c" * 40
        if args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all"):
            return " M docs/integration/R0-PR1-RESULTS.md\0"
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


def test_rc4_s1_ignored_under_src_or_tests_refuses_pycache(monkeypatch):
    """An ignored file under src/ or tests/ is a refusal; tree-wide paths are refused too (spot-check 5)."""
    R = _runner()
    seen = []

    def status(*args):
        seen.append(args)
        return "!! src/guppi/r0/__pycache__/ha_lint.cpython-311.pyc\0!! .idea/x\0"

    monkeypatch.setattr(R, "_git", status)
    assert R.refused_ignored() == ["src/guppi/r0/__pycache__/ha_lint.cpython-311.pyc", ".idea/x"]
    assert seen == [("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching")]
    seen.clear()
    monkeypatch.setattr(R, "_git", lambda *a: seen.append(a) or "!! docs/notes.bak\0")
    assert R.refused_ignored() == ["docs/notes.bak"]
    assert seen == [("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching")]


def test_rc4_s1_runner_records_fail_when_ignored_pycache_exists(monkeypatch, tmp_path):
    """A clean tree with a stale ignored .pyc under src/ is FAIL; pytest is not started."""
    R = _runner()

    def fake_git(*args):
        if args == ("rev-parse", "HEAD"):
            return "c" * 40
        if args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all"):
            return ""
        if args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching"):
            return "!! src/guppi/r0/__pycache__/ha_lint.cpython-311.pyc\0"
        if args == ("ls-files", "-v", "-z"):
            return "H src/guppi/r0/ha_lint.py\0"
        raise AssertionError(args)

    monkeypatch.setattr(R, "_git", fake_git)

    def no_subprocess(*args, **kwargs):
        raise AssertionError(f"subprocess.run must not run when ignored src/tests files exist: {args!r}")

    monkeypatch.setattr(R.subprocess, "run", no_subprocess)
    out = tmp_path / "record.md"
    rc = R.main(["--wheels", str(tmp_path / "wheels"), "--ran-by", "tester", "--out", str(out)])
    assert rc == 1
    rec = out.read_text()
    assert "FAIL" in rec and "tree clean: yes" in rec and "ignored: NO" in rec
    assert "not run" in rec


def test_rc4_s1_pytest_env_uses_a_fresh_pycache_prefix(tmp_path):
    """The runner's pytest must not load in-tree __pycache__: PYTHONPYCACHEPREFIX points at a fresh temp dir."""
    R = _runner()
    site, pyc = str(tmp_path / "site"), str(tmp_path / "pyc")
    env = R.pytest_env(site, pyc)
    assert env["PYTHONPATH"] == site
    assert env["PYTHONPYCACHEPREFIX"] == pyc


def test_rc5_nb1_refused_ignored_includes_root_yaml_pyc(monkeypatch):
    """A planted ignored yaml.pyc at the repo root is a refusal (tree-wide, empty allow-list)."""
    R = _runner()
    seen = []

    def status(*args):
        seen.append(args)
        return "!! yaml.pyc\0!! .idea/x\0"

    monkeypatch.setattr(R, "_git", status)
    assert R.IGNORED_ALLOWLIST == frozenset()
    assert R.refused_ignored() == ["yaml.pyc", ".idea/x"]
    assert seen == [("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching")]


def test_rc5_nb1_runner_records_fail_when_root_yaml_pyc_is_ignored(monkeypatch, tmp_path):
    """A clean tree with an ignored yaml.pyc at the repo root is FAIL; pytest is not started."""
    R = _runner()

    def fake_git(*args):
        if args == ("rev-parse", "HEAD"):
            return "c" * 40
        if args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all"):
            return ""
        if args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching"):
            return "!! yaml.pyc\0"
        if args == ("ls-files", "-v", "-z"):
            return "H src/guppi/r0/ha_lint.py\0"
        raise AssertionError(args)

    monkeypatch.setattr(R, "_git", fake_git)

    def no_subprocess(*args, **kwargs):
        raise AssertionError(f"subprocess.run must not run when an ignored root yaml.pyc exists: {args!r}")

    monkeypatch.setattr(R.subprocess, "run", no_subprocess)
    out = tmp_path / "record.md"
    rc = R.main(["--wheels", str(tmp_path / "wheels"), "--ran-by", "tester", "--out", str(out)])
    assert rc == 1
    rec = out.read_text()
    assert "FAIL" in rec and "tree clean: yes" in rec and "yaml.pyc" in rec
    assert "not run" in rec


def test_rc5_nb1_pytest_is_invoked_with_safe_path():
    """python -P (safe_path) so a planted module at the repo root is not imported."""
    R = _runner()
    argv = R.pytest_argv()
    assert argv[0] == sys.executable
    assert "-P" in argv
    assert argv.index("-P") < argv.index("-m")
    assert argv[argv.index("-m") + 1] == "pytest"


def test_rc5_nb4_tree_is_clean_uses_porcelain_z(monkeypatch):
    R = _runner()
    seen = []
    monkeypatch.setattr(R, "_git", lambda *a: seen.append(a) or "")
    assert R.tree_is_clean() is True
    assert seen == [("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all")]


def test_rc5_nb4_unusual_filename_is_parsed_from_nul_records(monkeypatch):
    """git status --porcelain quotes unusual names; -z does not. The parser must keep the raw path."""
    R = _runner()

    def ignored(*args):
        assert args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching")
        return '!! src/foo "bar".pyc\0!! file with spaces.pyc\0'

    monkeypatch.setattr(R, "_git", ignored)
    assert R.refused_ignored() == ['src/foo "bar".pyc', "file with spaces.pyc"]

    def dirty(*args):
        assert args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all")
        return " M file with spaces.txt\0"

    monkeypatch.setattr(R, "_git", dirty)
    assert R.tree_is_clean() is False


def test_fp1_git_keeps_leading_space_on_porcelain_unstaged_edit(monkeypatch):
    """`_git` must use rstrip('\\n'), not strip(): an unstaged tracked edit is ` M path` (leading space)."""
    R = _runner()

    class Result:
        stdout = " M src/guppi/r0/ha_lint.py\0\n"
        returncode = 0

    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: Result())
    raw = R._git("status", "--porcelain", "-z")
    assert raw == " M src/guppi/r0/ha_lint.py\0"
    assert raw[0] == " "


def test_fp1_unstaged_tracked_edit_writes_fail_record_with_real_git(tmp_path, monkeypatch):
    """A real git worktree with an unstaged tracked edit must record FAIL, not raise ValueError."""
    import di_offline_guard

    R = _runner()
    repo = tmp_path / "repo"
    repo.mkdir()
    for rel in R.HASHED:
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder\n")
    (repo / "README").write_text("x\n")
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    saved = di_offline_guard._state["active"]
    di_offline_guard._state["active"] = None
    try:
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=env, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True, env=env, capture_output=True)
        (repo / R.HASHED[0]).write_text("placeholder\nedited\n")
        monkeypatch.setattr(R, "REPO", repo)
        out = tmp_path / "record.md"
        rc = R.main(["--wheels", str(tmp_path / "wheels"), "--ran-by", "tester", "--out", str(out)])
    finally:
        di_offline_guard._state["active"] = saved
    assert rc == 1
    rec = out.read_text()
    assert "FAIL" in rec and "tree clean: NO" in rec and "PASS" not in rec
    assert "not run" in rec


def test_fp1_record_uses_repr_for_paths():
    R = _runner()
    rec = R.format_record(commit="c" * 40, clean=True, ignored=["file with spaces.pyc", 'foo"bar.pyc'],
                          hashes={"src/guppi/r0/ha/push.py": "ab" * 32}, pip_output="x",
                          python="3.11.17", pytest_version="9.1.1", packages={}, summary="n",
                          ran_by="tester", when="w", ok=False, index_flags=["src/weird path.py"])
    assert repr("file with spaces.pyc") in rec
    assert repr('foo"bar.pyc') in rec
    assert repr("src/guppi/r0/ha/push.py") in rec
    assert repr("src/weird path.py") in rec


def test_fp1_refuses_assume_unchanged_and_skip_worktree(monkeypatch, tmp_path):
    """`git ls-files -v -z` must refuse assume-unchanged (h) and skip-worktree (S) paths; pytest is not started."""
    R = _runner()

    def fake_git(*args):
        if args == ("rev-parse", "HEAD"):
            return "c" * 40
        if args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all"):
            return ""
        if args == ("-c", "status.showUntrackedFiles=all", "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching"):
            return ""
        if args == ("ls-files", "-v", "-z"):
            return "H src/guppi/r0/ha_lint.py\0h src/guppi/r0/defaults.py\0S src/guppi/r0/verify.py\0"
        raise AssertionError(args)

    monkeypatch.setattr(R, "_git", fake_git)

    def no_subprocess(*args, **kwargs):
        raise AssertionError(f"subprocess.run must not run when index flags are set: {args!r}")

    monkeypatch.setattr(R.subprocess, "run", no_subprocess)
    out = tmp_path / "record.md"
    rc = R.main(["--wheels", str(tmp_path / "wheels"), "--ran-by", "tester", "--out", str(out)])
    assert rc == 1
    rec = out.read_text()
    assert "FAIL" in rec and "tree clean: yes" in rec
    assert "defaults.py" in rec and "verify.py" in rec
    assert "not run" in rec


def test_fp1_show_untracked_files_no_does_not_hide_untracked_conftest(tmp_path, monkeypatch):
    """status.showUntrackedFiles=no must not hide an untracked conftest.py; the runner records FAIL and does not start pytest."""
    import di_offline_guard

    R = _runner()
    repo = tmp_path / "repo"
    repo.mkdir()
    for rel in R.HASHED:
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder\n")
    (repo / "README").write_text("x\n")
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    saved = di_offline_guard._state["active"]
    di_offline_guard._state["active"] = None
    try:
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=env, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True, env=env, capture_output=True)
        subprocess.run(["git", "config", "--local", "status.showUntrackedFiles", "no"],
                       cwd=repo, check=True, env=env, capture_output=True)
        planted = repo / "tests" / "device_intelligence" / "r0" / "optional" / "conftest.py"
        planted.parent.mkdir(parents=True, exist_ok=True)
        planted.write_text("marker = True\n")
        monkeypatch.setattr(R, "REPO", repo)
        out = tmp_path / "record.md"
        rc = R.main(["--wheels", str(tmp_path / "wheels"), "--ran-by", "tester", "--out", str(out)])
    finally:
        di_offline_guard._state["active"] = saved
    assert rc == 1
    rec = out.read_text()
    assert "FAIL" in rec and "tree clean: NO" in rec and "PASS" not in rec
    assert "not run" in rec
    assert planted.exists()
