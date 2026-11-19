"""Run the R0-PR1 local-only checks and append a provable record (Bedrock PR1 re-check 2, must-fixes 1 and 2).

    python tests/device_intelligence/r0/optional/run_r0_optional_checks.py --wheels DIR --ran-by NAME [--pip-python PY] [--out FILE]

What it does, in order (run it offline, e.g. under `unshare -rn`):
1. Refuses unless the whole worktree is clean (`git -c status.showUntrackedFiles=all status --porcelain -z
   --untracked-files=all`, so a user's `status.showUntrackedFiles=no` cannot hide an untracked file) and `git status
   --porcelain -z --untracked-files=all --ignored=matching` lists no ignored path except the empty allow-list (none today).  It also refuses when
   `git ls-files -v -z` shows any assume-unchanged or skip-worktree flag.  `_git` uses rstrip('\\n') so a leading space on an
   unstaged tracked edit is kept.  It also hashes the check
   files, the requirements, the package, push.py, ha_lint.py, defaults.py and this runner.  Pytest is run with
   python -P (safe_path, so a planted module at the repo root is not imported) and PYTHONPYCACHEPREFIX in a fresh temp
   dir, so in-tree __pycache__ is not loaded.
2. Installs the three pinned packages from local wheels only: `pip install --no-index --require-hashes --find-links DIR
   --target <temp> -r requirements-r0-optional.txt`.  A hash mismatch or a missing wheel stops the run.
3. Runs both check files with this interpreter's pytest and requires the summary to be exactly "145 passed" (no skip, xfail,
   deselect, warning or error).  A missing package is a collection error, never a skip.
4. Appends a record to docs/integration/R0-PR1-OPTIONAL-RUNS.md (or --out): commit, whether the tree is clean, sha256 of the hashed
   files, the pip output, Python, pytest and package versions, the summary line, who ran it and when, and PASS or FAIL.  A FAIL is
   recorded too.
Exit 0 only on PASS.  Not collected by pytest (the name does not start with test_)."""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from importlib import metadata
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
OPTIONAL = "tests/device_intelligence/r0/optional"
CHECKS = [f"{OPTIONAL}/check_r0_jinja_runtime.py", f"{OPTIONAL}/check_r0_yaml_parity.py"]
REQUIREMENTS = f"{OPTIONAL}/requirements-r0-optional.txt"
HASHED = CHECKS + [REQUIREMENTS, f"{OPTIONAL}/run_r0_optional_checks.py",
                  "src/guppi/r0/ha/guppi_r0_package.yaml", "src/guppi/r0/ha/push.py",
                  "src/guppi/r0/ha_lint.py", "src/guppi/r0/defaults.py"]
PACKAGES = ["jinja2", "markupsafe", "pyyaml"]
EXPECTED_PASSED = 145
SUMMARY_RE = re.compile(r"(\d+) passed in [0-9.]+s(?: \([0-9:]+\))?")


def summary_ok(summary: str) -> bool:
    """True only for exactly EXPECTED_PASSED passes and nothing else (no skip, xfail, deselect, warning or error)."""
    m = SUMMARY_RE.fullmatch(summary.strip().strip("=").strip())
    return bool(m) and int(m.group(1)) == EXPECTED_PASSED


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def format_record(*, commit, clean, ignored, hashes, pip_output, python, pytest_version, packages, summary, ran_by, when, ok, index_flags=()) -> str:
    ignored_txt = "none" if not ignored else "NO " + ", ".join(repr(p) for p in ignored)
    flags_txt = "none" if not index_flags else "NO " + ", ".join(repr(p) for p in index_flags)
    lines = [f"## Run {when}: {'PASS' if ok else 'FAIL'}", "",
             f"- Commit: `{commit}` (tree clean: {'yes' if clean else 'NO'}; ignored: {ignored_txt}; index flags: {flags_txt})",
             f"- Ran by: {ran_by}",
             f"- Python: {python}",
             f"- pytest: {pytest_version}",
             f"- Packages: {', '.join(f'{k} {v}' for k, v in sorted(packages.items())) or 'none installed'}",
             f"- Summary: `{summary}` (required: exactly `{EXPECTED_PASSED} passed`)",
             "- sha256:"]
    lines += [f"  - `{h}`  {name!r}" for name, h in sorted(hashes.items())]
    lines += ["- `pip install --no-index --require-hashes` output:", "", "```", pip_output.strip(), "```", ""]
    return "\n".join(lines) + "\n"


def _git(*args) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=True).stdout.rstrip("\n")


IGNORED_ALLOWLIST: frozenset[str] = frozenset()  # empty: every ignored path is a refusal


# Force a complete listing regardless of the user's git config. `status.showUntrackedFiles=no`
# would otherwise hide an untracked conftest.py and let the runner record a false PASS.
_STATUS_CONFIG = ("-c", "status.showUntrackedFiles=all")
_STATUS_BASE = ("status", "--porcelain", "-z", "--untracked-files=all")


def _status_z(*extra: str) -> list[tuple[str, str]]:
    """Parse `git status --porcelain -z --untracked-files=all` plus optional flags, with showUntrackedFiles=all.
    Paths are unquoted; rename/copy yields two paths."""
    raw = _git(*_STATUS_CONFIG, *_STATUS_BASE, *extra)
    entries: list[tuple[str, str]] = []
    parts = raw.split("\0")
    i = 0
    while i < len(parts):
        rec = parts[i]
        i += 1
        if rec == "":
            continue
        if len(rec) < 3 or rec[2] != " ":
            raise ValueError(f"unexpected porcelain -z record: {rec!r}")
        status, path = rec[:2], rec[3:]
        if status[0] in "RC":
            orig = parts[i] if i < len(parts) else ""
            i += 1
            entries.append((status, path))
            if orig:
                entries.append((status, orig))
        else:
            entries.append((status, path))
    return entries


def tree_is_clean() -> bool:
    """True only when forced `git status --porcelain -z --untracked-files=all` (no path filter) is empty."""
    return _status_z() == []


def refused_ignored() -> list[str]:
    """Ignored paths not on the empty allow-list (from `git status --porcelain -z --untracked-files=all --ignored=matching`)."""
    return [path for status, path in _status_z("--ignored=matching") if status == "!!" and path not in IGNORED_ALLOWLIST]


def hidden_index_flags() -> list[str]:
    """Tracked paths marked assume-unchanged or skip-worktree (`git ls-files -v -z`). Normal cached entries are `H`."""
    bad = []
    for rec in _git("ls-files", "-v", "-z").split("\0"):
        if rec == "":
            continue
        if len(rec) < 3 or rec[1] != " ":
            raise ValueError(f"unexpected ls-files -v -z record: {rec!r}")
        tag, path = rec[0], rec[2:]
        if tag != "H":
            bad.append(path)
    return bad


def pytest_env(site: str, pyc: str) -> dict:
    """Pytest environment: packages from `site`, bytecode only under `pyc` (never in-tree __pycache__)."""
    return dict(os.environ, PYTHONPATH=site, PYTHONPYCACHEPREFIX=pyc)


def pytest_argv() -> list[str]:
    """python -P (safe_path) so a planted module at the repo root is not imported."""
    return [sys.executable, "-P", "-m", "pytest", "-q", "-p", "no:cacheprovider"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--wheels", required=True, help="directory holding the three pinned wheels")
    ap.add_argument("--ran-by", required=True, help="who ran it (recorded)")
    ap.add_argument("--pip-python", default=sys.executable, help="a Python with pip, same version as this one")
    ap.add_argument("--out", default=str(REPO / "docs" / "integration" / "R0-PR1-OPTIONAL-RUNS.md"))
    a = ap.parse_args(argv)

    commit = _git("rev-parse", "HEAD")
    clean = tree_is_clean()
    ignored = refused_ignored() if clean else []
    index_flags = hidden_index_flags() if clean else []
    hashes = {name: sha256(REPO / name) for name in HASHED}
    when = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    python = sys.version.split()[0]
    try:
        import pytest as _pytest
        pytest_version = _pytest.__version__
    except Exception:
        pytest_version = "unavailable"
    packages, summary, pip_output = {}, "not run", "not run (tree dirty)"
    if clean and ignored:
        pip_output = "not run (ignored files present)"
    elif clean and index_flags:
        pip_output = "not run (assume-unchanged or skip-worktree flags present)"
    pip_ok = False
    if clean and not ignored and not index_flags:
        with tempfile.TemporaryDirectory(prefix="r0-optional-") as site:
            pip = subprocess.run([a.pip_python, "-m", "pip", "install", "--no-index", "--require-hashes",
                                  "--find-links", a.wheels, "--target", site, "-r", REQUIREMENTS],
                                 cwd=REPO, capture_output=True, text=True)
            pip_output = f"exit {pip.returncode}\n{pip.stdout}{pip.stderr}"
            pip_ok = pip.returncode == 0
            if pip_ok:
                for name in PACKAGES:
                    dist = next(metadata.distributions(name=name, path=[site]), None)
                    if dist is not None:
                        packages[name] = dist.version
                with tempfile.TemporaryDirectory(prefix="r0-pyc-") as pyc:
                    env = pytest_env(site, pyc)
                    run = subprocess.run([*pytest_argv(), *CHECKS],
                                         cwd=REPO, env=env, capture_output=True, text=True)
                    tail = [ln for ln in run.stdout.splitlines() if ln.strip()]
                    summary = tail[-1].strip().strip("=").strip() if tail else f"no output (exit {run.returncode})"
                    if run.returncode != 0:
                        summary += f" [exit {run.returncode}]"
    ok = clean and not ignored and not index_flags and pip_ok and summary_ok(summary)
    record = format_record(commit=commit, clean=clean, ignored=ignored, index_flags=index_flags, hashes=hashes, pip_output=pip_output,
                           python=python, pytest_version=pytest_version, packages=packages, summary=summary,
                           ran_by=a.ran_by, when=when, ok=ok)
    out = Path(a.out)
    if not out.exists():
        out.write_text("# R0-PR1 local-only check runs\n\nAppended by `tests/device_intelligence/r0/optional/run_r0_optional_checks.py`."
                       " Each run names the commit it ran at; the sha256 values let anyone confirm the files are unchanged at a"
                       " later commit.\n\n")
    with out.open("a") as f:
        f.write(record)
    print(record)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
