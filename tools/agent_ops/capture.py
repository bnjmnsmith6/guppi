"""Captured evidence: the recorder runs a command itself and records what actually happened.

A worker's statement "the tests pass" is ``self_reported``.  A ``captured`` command or test run is produced here, by the
recorder: it executes the argv, measures the duration, records the exit code, hashes the full output, keeps a bounded and
scrubbed tail, and (for pytest) parses the JUnit XML to list the tests actually executed with their exact outcome.

Capture is honest only as far as the recorder is used: a worker can still write a fabricated record by hand.  That is why
acceptance needs the *verifier's* own captured runs, and why the audit cross-checks claims against captures
(docs/agent-ops/architecture.md, section 1).
"""
from __future__ import annotations

import hashlib
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .redact import scrub

TAIL_BYTES = 2000                   # the bounded tail of stdout/stderr kept in a record (after scrubbing)
TASK_ENV = "GUPPI_AGENT_TASK"       # the correlation id, set for every captured command


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tail(data: bytes) -> tuple[str, int]:
    text = data[-TAIL_BYTES:].decode("utf-8", errors="replace")
    return scrub(text)


def environment() -> dict[str, Any]:
    """The facts about the execution environment that matter for reproducing a result (no environment variable values)."""
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": platform.platform(terse=True), "executable": Path(sys.executable).name}


def _git(args: list[str], cwd: Path) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def git_state(cwd: Path) -> dict[str, Any]:
    """The checkout a command ran against: head commit, branch, whether the tree had uncommitted changes."""
    head = _git(["rev-parse", "HEAD"], cwd)
    branch = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd)
    status = _git(["status", "--porcelain", "--untracked-files=no"], cwd)
    return {"head_commit": head, "branch": branch, "dirty": bool(status) if status is not None else None}


def diff_facts(cwd: Path, base: str, head: str) -> dict[str, Any]:
    """The candidate's diff from ``base`` to ``head``: its sha256 (full-index binary diff), and each changed file with its
    status and added/removed line counts.  The hash identifies the exact change that was verified, approved and merged."""
    raw = subprocess.run(["git", "diff", "--binary", "--full-index", "--no-color", base, head], cwd=cwd,
                         capture_output=True, check=True).stdout
    names = subprocess.run(["git", "diff", "--name-status", "--no-renames", base, head], cwd=cwd, capture_output=True,
                           text=True, check=True).stdout.splitlines()
    numstat = subprocess.run(["git", "diff", "--numstat", "--no-renames", base, head], cwd=cwd, capture_output=True,
                             text=True, check=True).stdout.splitlines()
    counts = {}
    for line in numstat:
        added, removed, path = line.split("\t", 2)
        counts[path] = (None if added == "-" else int(added), None if removed == "-" else int(removed))
    files = []
    for line in names:
        status, path = line.split("\t", 1)
        added, removed = counts.get(path, (None, None))
        files.append({"path": path, "status": status, "added": added, "removed": removed})
    return {"diff_sha256": sha256_bytes(raw), "diff_bytes": len(raw), "files": files, "base_commit": base, "head_commit": head}


def added_lines(cwd: Path, base: str, head: str, path: str) -> list[str]:
    """The lines ``path`` gained between ``base`` and ``head`` (for the oracle-weakening checks)."""
    out = subprocess.run(["git", "diff", "--no-color", "-U0", base, head, "--", path], cwd=cwd, capture_output=True,
                         text=True, check=True).stdout
    return [line[1:] for line in out.splitlines() if line.startswith("+") and not line.startswith("+++")]


@dataclass
class Captured:
    argv: list[str]
    cwd: str
    exit_code: int | None
    duration_ms: int
    stdout_sha256: str
    stderr_sha256: str
    stdout_bytes: int
    stderr_bytes: int
    stdout_tail: str
    stderr_tail: str
    redactions: int
    timed_out: bool
    error: str | None
    env: dict[str, Any]
    git: dict[str, Any]
    junit: dict[str, Any] | None = None
    outputs: dict[str, bytes] = field(default_factory=dict, repr=False)      # full output, for the artifact store


def _scrub_argv(argv: list[str]) -> tuple[list[str], int]:
    out, total = [], 0
    for a in argv:
        s, n = scrub(a)
        out.append(s)
        total += n
    return out, total


def run(argv: list[str], *, cwd: Path, task_id: str, timeout_s: int = 1800, junit: bool = False,
        extra_env: dict[str, str] | None = None) -> Captured:
    """Run ``argv`` in ``cwd`` with the task's correlation id in the environment and capture the result.  With ``junit``,
    a pytest invocation gets a ``--junitxml`` file whose test cases are parsed into the exact executed tests."""
    env = dict(os.environ)
    env[TASK_ENV] = task_id
    env.update(extra_env or {})
    argv = list(argv)
    junit_path = None
    if junit:
        junit_path = Path(tempfile.mkstemp(prefix="agentops-junit-", suffix=".xml")[1])
        argv = argv + [f"--junitxml={junit_path}"]
    start = time.monotonic()
    timed_out, error = False, None
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, timeout=timeout_s)
        code, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        code, out, err, timed_out = None, exc.stdout or b"", exc.stderr or b"", True
    except OSError as exc:
        code, out, err, error = None, b"", b"", f"{type(exc).__name__}: {exc.strerror or exc}"
    duration = int((time.monotonic() - start) * 1000)
    shown_argv = [a for a in argv if not (junit_path and a == f"--junitxml={junit_path}")]
    shown_argv, n_argv = _scrub_argv(shown_argv)
    out_tail, n_out = _tail(out)
    err_tail, n_err = _tail(err)
    parsed = None
    if junit_path is not None:
        try:
            parsed = parse_junit(junit_path.read_bytes())
        except (OSError, ET.ParseError) as exc:
            parsed = {"error": f"no readable junit: {type(exc).__name__}"}
        finally:
            junit_path.unlink(missing_ok=True)
    return Captured(argv=shown_argv, cwd=str(cwd), exit_code=code, duration_ms=duration,
                    stdout_sha256=sha256_bytes(out), stderr_sha256=sha256_bytes(err), stdout_bytes=len(out),
                    stderr_bytes=len(err), stdout_tail=out_tail, stderr_tail=err_tail, redactions=n_argv + n_out + n_err,
                    timed_out=timed_out, error=error, env=environment(), git=git_state(cwd), junit=parsed,
                    outputs={"stdout": out, "stderr": err})


def parse_junit(data: bytes) -> dict[str, Any]:
    """Exact results from a JUnit XML report: counts, and the id and outcome of every executed test case."""
    root = ET.fromstring(data)
    cases = []
    for case in root.iter("testcase"):
        test_id = "::".join(x for x in (case.get("classname", ""), case.get("name", "")) if x)
        outcome = "passed"
        for child in case:
            if child.tag in ("failure", "error", "skipped"):
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[child.tag]
                break
        cases.append({"id": test_id, "outcome": outcome})
    counts = {k: sum(1 for c in cases if c["outcome"] == k) for k in ("passed", "failed", "error", "skipped")}
    return {"counts": counts, "total": len(cases), "cases": cases}


def shell_line(argv: list[str]) -> str:
    return shlex.join(argv)
