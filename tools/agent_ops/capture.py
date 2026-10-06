"""Captured evidence: the recorder runs a command itself and records what actually happened.

A worker's statement "the tests pass" is ``self_reported``.  A ``captured`` command or test run is produced here, by the
recorder: it executes the argv, measures the duration, records the exit code, hashes the scrubbed output (no output,
argument or environment value is recorded as text), and (for pytest) parses the JUnit XML to list the tests actually
executed with their exact outcome.

Capture is honest only as far as the recorder is used: a worker can still write a fabricated record by hand.  That is why
acceptance needs the *verifier's* own captured runs, and why the audit cross-checks claims against captures
(docs/agent-ops/architecture.md, section 1).
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .change import SAFE_ENV, SAFE_GIT
from .redact import recorded_argv, recorded_test_id, scrub

TASK_ENV = "GUPPI_AGENT_TASK"       # the correlation id, set for every captured command
_TASK_ID = re.compile(r"T-[0-9]{8}-[0-9a-f]{6}")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize(text: str, cwd: Path | None = None) -> str:
    """Replace the checkout path, the home directory and the host name with placeholders (never recorded)."""
    for value, label in ((str(cwd) if cwd else "", "<WT>"), (str(Path.home()), "<HOME>"), (platform.node(), "<HOST>")):
        if value and len(value) > 1:
            text = text.replace(value, label)
    return text


def _digest(data: bytes, cwd: Path | None = None) -> tuple[str, int]:
    """What a record keeps of a command's output: no text, only the sha256 of the scrubbed, normalized output (not of
    the raw bytes, which would let a short secret be brute-forced) and its line count.  Records are structured and
    secret-minimized: raw output is never persisted, so no redaction pattern stands between a credential the command
    printed and the record."""
    full = normalize(scrub(data.decode("utf-8", errors="replace"))[0], cwd)
    return sha256_bytes(full.encode("utf-8")), data.count(b"\n")


# Environment variables that change test outcomes: a short, plain value is recorded as it is, anything else only as its
# sha256.  Every other variable is represented only by a hash of the sorted names, never by its value.
OUTCOME_VARS = ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "PYTHONHASHSEED", "PYTHONWARNINGS", "PYTHONSTARTUP",
                "PYTHONDONTWRITEBYTECODE", "TZ", "LANG", "LC_ALL", "CI", TASK_ENV)
# The only variables an isolated (acceptance) run inherits.  Everything else, credentials included, is dropped, and so
# is anything that changes test selection (PYTEST_ADDOPTS) or the import path (PYTHONPATH).
ISOLATED_KEEP = ("PATH", "SYSTEMROOT")

PYTEST_EXIT = {0: "all tests passed", 1: "some tests failed", 2: "interrupted", 3: "internal error", 4: "usage error",
               5: "no tests collected"}


def _version(dist: str) -> str | None:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return None


def environment(env: dict[str, str] | None = None) -> dict[str, Any]:
    """The facts about the execution environment that can change a result: interpreter, platform, git and pytest
    versions, a hash of the installed distributions, and which outcome-affecting variables are set.  v1 records no
    variable's value (null), except the task id in GUPPI_AGENT_TASK when it is one: a value can carry a credential no
    vocabulary recognises (``PYTEST_ADDOPTS="--db-password ..."``)."""
    env = dict(os.environ) if env is None else env
    dists = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions() if d.metadata["Name"])
    git = _git(["--version"], Path.cwd())
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": platform.platform(terse=True), "executable": Path(sys.executable).name,
            "virtualenv": sys.prefix != sys.base_prefix, "git": git, "pytest": _version("pytest"),
            "packages_sha256": sha256_bytes("\n".join(dists).encode()), "packages": len(dists),
            "vars": {k: env[k] if k == TASK_ENV and _TASK_ID.fullmatch(env[k]) else None for k in OUTCOME_VARS if k in env},
            "var_names_sha256": sha256_bytes("\n".join(sorted(env)).encode())}


def isolated_env(env: dict[str, str], scratch: Path) -> tuple[dict[str, str], list[str]]:
    """The environment of an isolated run: an allow-list, a private HOME and TMPDIR, fixed locale, time zone and hash
    seed.  Returns it with the sorted names that were dropped (names only, never values)."""
    keep = {k: env[k] for k in ISOLATED_KEEP if k in env}
    keep.update(LANG="C.UTF-8", LC_ALL="C.UTF-8", TZ="UTC", PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1",
                HOME=str(scratch / "home"), TMPDIR=str(scratch / "tmp"))
    (scratch / "home").mkdir(mode=0o700, exist_ok=True)
    (scratch / "tmp").mkdir(mode=0o700, exist_ok=True)
    return keep, sorted(k for k in env if k not in keep)


_NET_OFF: bool | None = None


def network_off_available() -> bool:
    """Whether commands can run in a private network namespace with no interfaces (``unshare -rn``)."""
    global _NET_OFF
    if _NET_OFF is None:
        try:
            _NET_OFF = subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _NET_OFF = False
    return _NET_OFF


# With a private index (``_head_index``): settings that would let git trust anything but the files' contents are off
FRESH_INDEX_GIT = ("-c", "core.untrackedCache=false", "-c", "core.sparseCheckout=false", "-c", "core.ignoreStat=false",
                   "-c", "core.splitIndex=false")


def _git(args: list[str], cwd: Path, strip: bool = True, index: Path | None = None) -> str | None:
    env = {**os.environ, **SAFE_ENV, **({"GIT_INDEX_FILE": str(index)} if index else {})}
    try:
        r = subprocess.run(["git", *SAFE_GIT, *(FRESH_INDEX_GIT if index else ()), *args], cwd=cwd, capture_output=True,
                           text=True, timeout=60, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() if strip else r.stdout


_CACHES = ("__pycache__", ".pytest_cache")   # cleared before every recorded run (clear_byte_code)


def _cache(path: str) -> bool:
    """Whether ``path`` lies in a byte-code or pytest cache directory (a whole path component, never a substring)."""
    return any(part in _CACHES for part in Path(path.rstrip("/")).parts)
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
MAX_LISTED = 100                     # paths listed per kind; an ignored directory is one entry, never its contents


def _virtualenv(path: Path) -> bool:
    """A real virtualenv, which a run may use as its environment: ``pyvenv.cfg``, ``bin`` (or ``Scripts``) and ``lib``
    (or ``Lib``) at its root, and nothing at its root that Python could import or load from the checkout (no ``.py``,
    ``.pth``, byte code or extension module), nor a package-metadata name (``*.egg-info``, ``*.dist-info``).  A marker
    file alone does not make a directory one."""
    if path.is_symlink() or path.name.endswith((".egg-info", ".dist-info", ".egg-link", ".egg")):
        return False
    if not (path / "pyvenv.cfg").is_file() or not ((path / "bin").is_dir() or (path / "Scripts").is_dir()) \
            or not ((path / "lib").is_dir() or (path / "Lib").is_dir()):
        return False
    return not any(p.suffix in (".py", ".pth", ".pyc", ".so", ".pyd") for p in path.iterdir())


def _toplevel(cwd: Path) -> Path | None:
    """The top of the work tree ``cwd`` is in, or None when it is not in one (a git directory, or git failed)."""
    if _git(["rev-parse", "--is-inside-work-tree"], cwd) != "true":
        return None
    top = _git(["rev-parse", "--show-toplevel"], cwd)
    return Path(top) if top else None


@contextmanager
def _head_index(cwd: Path):
    """A private index file holding exactly HEAD's tree, or None when it could not be built.  The checkout is judged
    against it, never against the worker's own index, whose flags (assume-unchanged, skip-worktree), staged files and
    stat cache would otherwise decide what git reports as changed."""
    with tempfile.TemporaryDirectory(prefix="agentops-index-") as d:
        index = Path(d) / "index"
        yield index if _git(["read-tree", "HEAD"], cwd, index=index) is not None else None


def clear_byte_code(cwd: Path) -> int | None:
    """Remove the byte-code caches (``__pycache__``) and ``.pytest_cache`` of the whole checkout, wherever the run
    starts, before a recorded run, so the run cannot read byte code planted there (an isolated ``python -I`` ignores
    ``PYTHONPYCACHEPREFIX``).  Only untracked or git-ignored cache directories are removed, never a tracked file; a
    link is removed, never followed.  What is untracked is judged against HEAD (``_head_index``), so a cache file the
    worker staged is removed too.  Returns how many were removed, or None when the caches could not be listed (not in a
    work tree, or git failed): the run is then not recorded as clean."""
    top = _toplevel(cwd)
    if top is None:
        return None
    listing = ""
    with _head_index(top) as index:
        if index is None:
            return None
        for extra in ([], ["--ignored", "--exclude-standard"]):
            part = _git(["ls-files", "--others", "--directory", *extra], top, strip=False, index=index)
            if part is None:
                return None
            listing += part
    removed = 0
    for rel in listing.splitlines():
        p = top / rel.rstrip("/")
        if not _cache(rel) or not (p.exists() or p.is_symlink()) or not p.parent.resolve().is_relative_to(top.resolve()):
            continue
        if p.is_symlink() or p.is_file():
            p.unlink()
        else:
            shutil.rmtree(p)
        removed += 1
    return removed


def _checked(state: dict[str, Any], cleared: int | None) -> dict[str, Any]:
    """A checkout whose caches could not be cleared before the run is not recorded as clean."""
    if cleared is None and state.get("clean") is True:
        return {**state, "clean": None, "error": "the byte-code caches could not be cleared before the run"}
    return state


def git_state(cwd: Path) -> dict[str, Any]:
    """The checkout a command ran against: head commit, branch, tracked changes, untracked files (``stray``) and
    ignored virtualenvs (``ignored``, one entry each; see ``_virtualenv``).  ``__pycache__`` and ``.pytest_cache`` are
    left out: they are cleared before every recorded run (``clear_byte_code``), so what is there afterwards the run
    compiled from the checkout's own sources.  Every other ignored file counts as stray, since any file on
    the import path can change a test run (a package, a ``.pth``, an extension module, a sourceless ``.pyc``, package
    metadata naming a pytest plugin); files inside an ignored directory are judged one by one.  At most
    ``MAX_LISTED`` paths are listed per kind, with the totals.  ``error`` is set, and ``clean`` is None, whenever git
    could not answer (outside a work tree, or ``git status`` failed): never a clean checkout by default.  The checkout
    is compared with HEAD through a private index (``_head_index``), so nothing the worker set in its own index hides a
    change; a cache path counts as changed when HEAD tracks it."""
    head = _git(["rev-parse", "HEAD"], cwd)

    def unknown(why: str) -> dict[str, Any]:
        return {"head_commit": head, "branch": None, "modified": [], "stray": [], "stray_count": 0, "ignored": [],
                "ignored_count": 0, "clean": None, "error": why}
    if head is None:
        return unknown("not a git checkout, or git failed")
    branch = _git(["rev-parse", "--abbrev-ref", "HEAD"], cwd)
    top = _toplevel(cwd)                         # status paths are relative to the top of the checkout
    if top is None:
        return unknown("not inside a work tree (a git directory?), or git failed")
    with _head_index(top) as index:
        if index is None:
            return unknown("could not build an index of HEAD")
        return _status(head, branch, top, cwd, index, unknown)


def _status(head: str, branch: str | None, top: Path, cwd: Path, index: Path, unknown) -> dict[str, Any]:
    # attributes from the empty tree: a .gitattributes the candidate committed cannot select a filter driver here
    status = _git(["--attr-source=" + EMPTY_TREE, "-c", "core.attributesFile=/dev/null", "status", "--porcelain",
                   "--untracked-files=all", "--ignored=matching"], cwd, strip=False, index=index)
    if status is None:                           # a git older than 2.40 has no --attr-source
        status = _git(["status", "--porcelain", "--untracked-files=all", "--ignored=matching"], cwd, strip=False,
                      index=index)
    if status is None:
        return unknown("git status failed")
    modified, stray, ignored = [], [], []
    for line in status.splitlines():
        code, path = line[:2], line[3:]
        if code in ("??", "!!") and _cache(path):
            continue
        if code == "??":
            stray.append(path)
        elif code == "!!":
            if not path.endswith("/"):
                stray.append(path)
            elif _virtualenv(top / path):
                ignored.append(path)
            else:
                inside = _git(["ls-files", "--others", "--ignored", "--exclude-standard", "--", path], top, strip=False,
                              index=index)
                stray.extend(p for p in (inside or path).splitlines() if not _cache(p))
        else:
            modified.append(path)
    return {"head_commit": head, "branch": branch, "modified": sorted(modified)[:MAX_LISTED],
            "stray": sorted(stray)[:MAX_LISTED], "stray_count": len(stray), "ignored": sorted(ignored)[:MAX_LISTED],
            "ignored_count": len(ignored), "clean": not modified and not stray, "error": None}


def diff_facts(cwd: Path, base: str, head: str) -> dict[str, Any]:
    """The candidate's diff from ``base`` to ``head``: its sha256 (full-index binary diff), and each changed file with its
    status and added/removed line counts.  The hash identifies the exact change that was verified, approved and merged."""
    env = {**os.environ, **SAFE_ENV}
    plumbing = ["git", *SAFE_GIT, "diff", "--no-ext-diff", "--no-textconv", "--no-renames"]
    raw = subprocess.run([*plumbing, "--binary", "--full-index", "--no-color", base, head], cwd=cwd,
                         capture_output=True, check=True, env=env).stdout
    names = subprocess.run([*plumbing, "--name-status", base, head], cwd=cwd, capture_output=True,
                           text=True, check=True, env=env).stdout.splitlines()
    numstat = subprocess.run([*plumbing, "--numstat", base, head], cwd=cwd, capture_output=True,
                             text=True, check=True, env=env).stdout.splitlines()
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
    out = subprocess.run(["git", *SAFE_GIT, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "-U0", base, head,
                          "--", path], cwd=cwd, capture_output=True, text=True, check=True,
                         env={**os.environ, **SAFE_ENV}).stdout
    return [line[1:] for line in out.splitlines() if line.startswith("+") and not line.startswith("+++")]


@dataclass
class Captured:
    argv: list[str]
    cwd: str
    exit_code: int | None
    exit_meaning: str | None
    started_at: str
    ended_at: str
    duration_ms: int
    stdout_sha256: str
    stderr_sha256: str
    stdout_bytes: int
    stderr_bytes: int
    stdout_lines: int
    stderr_lines: int
    redactions: int
    timed_out: bool
    error: str | None
    env: dict[str, Any]
    env_dropped: list[str]
    confinement: dict[str, str]
    git: dict[str, Any]
    junit: dict[str, Any] | None = None
    outputs: dict[str, bytes] = field(default_factory=dict, repr=False)      # raw output, shown to the worker, never recorded


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def run(argv: list[str], *, cwd: Path, task_id: str, timeout_s: int = 1800, junit: bool = False,
        extra_env: dict[str, str] | None = None, isolate: bool = False) -> Captured:
    """Run ``argv`` in ``cwd`` with the task's correlation id in the environment and capture the result.  With ``junit``,
    a pytest invocation gets a ``--junitxml`` file whose test cases are parsed into the exact executed tests.

    With ``isolate`` (acceptance runs) the command gets only the allow-listed environment (``isolated_env``), a
    private HOME and TMPDIR, and, where the platform allows, no network (``unshare -rn``).  ``confinement`` records
    what was actually applied."""
    scratch = Path(tempfile.mkdtemp(prefix="agentops-run-"))
    env = dict(os.environ)
    dropped: list[str] = []
    confinement = {"env": "inherited", "net": "inherited"}
    if isolate:
        env, dropped = isolated_env(env, scratch)
        confinement["env"] = "allowlist"
        if network_off_available():
            argv = ["unshare", "-rn", *argv]
            confinement["net"] = "off"
        else:
            confinement["net"] = "unavailable"
    env[TASK_ENV] = task_id
    env.update(extra_env or {})
    env["PYTHONPYCACHEPREFIX"] = str(scratch / "pycache")   # the run writes no byte code into the checkout
    argv = list(argv)
    junit_path = None
    if junit:
        junit_path = scratch / "junit.xml"
        argv = argv + [f"--junitxml={junit_path}"]
    cleared = clear_byte_code(cwd)              # None outside a work tree (an export) or when git failed
    started_at, start = _utc(), time.monotonic()
    timed_out, error = False, None
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, timeout=timeout_s)
        code, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        code, out, err, timed_out = None, exc.stdout or b"", exc.stderr or b"", True
    except OSError as exc:
        code, out, err, error = None, b"", b"", f"{type(exc).__name__}: {exc.strerror or exc}"
    duration, ended_at = int((time.monotonic() - start) * 1000), _utc()
    shown_argv = [a for a in argv if not (junit_path and a == f"--junitxml={junit_path}")]
    if isolate and confinement["net"] == "off":
        shown_argv = shown_argv[2:]
    shown_argv, n_argv = recorded_argv(shown_argv)                  # no argument text is recorded
    out_hash, out_lines = _digest(out, cwd)
    err_hash, err_lines = _digest(err, cwd)
    parsed, outputs, n_ids = None, {"stdout": out, "stderr": err}, 0
    if junit_path is not None:
        try:
            parsed = parse_junit(junit_path.read_bytes())
            for case in parsed["cases"]:                # a test id not in the plain shape is replaced whole
                case["id"], n = recorded_test_id(normalize(case["id"], cwd))
                n_ids += n
        except (OSError, ET.ParseError) as exc:
            parsed = {"error": f"no readable junit: {type(exc).__name__}"}
        finally:
            junit_path.unlink(missing_ok=True)
    shutil.rmtree(scratch, ignore_errors=True)
    meaning = PYTEST_EXIT.get(code) if junit and code is not None else None
    return Captured(argv=shown_argv, cwd=str(cwd), exit_code=code, exit_meaning=meaning, started_at=started_at,
                    ended_at=ended_at, duration_ms=duration, stdout_sha256=out_hash,
                    stderr_sha256=err_hash, stdout_bytes=len(out), stderr_bytes=len(err), stdout_lines=out_lines,
                    stderr_lines=err_lines, redactions=n_argv + n_ids, timed_out=timed_out, error=error,
                    env=environment(env), env_dropped=dropped, confinement=confinement, git=_checked(git_state(cwd), cleared),
                    junit=parsed, outputs=outputs)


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
