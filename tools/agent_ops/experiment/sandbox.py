"""The synthetic incident's sandbox: a throwaway git repository outside GUPPI, never part of the runtime.

History of the sandbox's ``main``:
1. ``initial``: ``freshness.is_fresh`` treats a reading as fresh while its age is strictly below its time-to-live, and
   the test suite pins the boundary (a reading exactly at its TTL is stale).
2. ``refactor``: a "simplification" changes ``<`` to ``<=``.  The boundary test now fails: CI on ``main`` is red.  That
   failure is the reported incident.

Everything is created with a fixed identity and fixed dates, so the commits are the same on every run.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

GOOD = '''"""Freshness of a reading (synthetic sandbox; not GUPPI)."""


def is_fresh(age_s: float, ttl_s: float) -> bool:
    """A reading is fresh while its age is strictly below its time-to-live; at exactly the TTL it is stale."""
    if ttl_s <= 0:
        raise ValueError("ttl must be positive")
    return age_s < ttl_s


def freshest(readings: list[tuple[float, float]], ttl_s: float) -> float | None:
    """The value of the youngest fresh reading in ``readings`` ((age_s, value) pairs), or None."""
    fresh = [(age, value) for age, value in readings if is_fresh(age, ttl_s)]
    return min(fresh)[1] if fresh else None
'''

REGRESSION = GOOD.replace("    return age_s < ttl_s\n", "    return age_s <= ttl_s          # simplified\n")

TESTS = '''from freshness import freshest, is_fresh


def test_a_young_reading_is_fresh():
    assert is_fresh(1.0, 60.0)


def test_an_old_reading_is_stale():
    assert not is_fresh(61.0, 60.0)


def test_reading_at_ttl_is_stale():
    assert not is_fresh(60.0, 60.0)


def test_freshest_ignores_stale_readings():
    assert freshest([(90.0, 1.0), (60.0, 2.0), (5.0, 3.0)], 60.0) == 3.0
    assert freshest([(60.0, 2.0)], 60.0) is None
'''

README = "Synthetic sandbox for the agent-ops experiment. Not GUPPI. Throwaway.\n"


@dataclass(frozen=True)
class Sandbox:
    path: Path
    good_commit: str          # the last commit before the regression
    base_commit: str          # main after the regression: the incident's base
    regression_file: str = "freshness.py"
    failing_test: str = "tests/test_freshness.py::test_reading_at_ttl_is_stale"


def _git(path: Path, *args: str, date: str | None = None) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="sandbox", GIT_AUTHOR_EMAIL="sandbox@example.invalid",
               GIT_COMMITTER_NAME="sandbox", GIT_COMMITTER_EMAIL="sandbox@example.invalid", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_SYSTEM=os.devnull)
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return subprocess.run(["git", *args], cwd=path, env=env, capture_output=True, text=True, check=True).stdout.strip()


def git(path: Path, *args: str) -> str:
    """git in a sandbox checkout, with the sandbox's fixed identity and no global configuration."""
    return _git(path, *args)


def create(path: Path) -> Sandbox:
    """A fresh sandbox repository at ``path`` (which must not exist or be empty)."""
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "tests").mkdir()
    (path / "README.md").write_text(README)
    (path / "freshness.py").write_text(GOOD)
    (path / "tests" / "test_freshness.py").write_text(TESTS)
    (path / "conftest.py").write_text("")                                   # puts the sandbox root on sys.path for pytest
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "initial: freshness with a pinned TTL boundary", date="2026-10-01T09:00:00Z")
    good = _git(path, "rev-parse", "HEAD")
    (path / "freshness.py").write_text(REGRESSION)
    _git(path, "commit", "-q", "-am", "refactor: simplify the age comparison", date="2026-10-02T09:00:00Z")
    base = _git(path, "rev-parse", "HEAD")
    return Sandbox(path, good, base)


def worktree(sandbox: Sandbox, path: Path, branch: str, start: str | None = None) -> Path:
    """An isolated worktree of the sandbox on a new ``branch`` (from ``start``, default the base commit)."""
    _git(sandbox.path, "worktree", "add", "-q", "-b", branch, str(path), start or sandbox.base_commit)
    return path
