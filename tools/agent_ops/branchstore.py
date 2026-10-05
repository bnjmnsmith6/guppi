"""The canonical task log: one records-only branch per task, appended by compare-and-swap pushes.

A task's log is ``dev-records/agent-ops/tasks/<task-id>.jsonl`` on the branch ``agent-ops/records/<task-id>`` of the
remote (``origin``), created from the remote's main branch when the first event is written.  The branch tip is the
only authority.  Code branches never carry records, so recording never moves a candidate's head and never becomes part
of the change it judges (docs/agent-ops/architecture.md, section 2).

Every append, from any worker on any machine, follows the same steps:

1. take a local lock (two writers on one machine wait for each other);
2. fetch the records branch into a private bare cache, **without force**: if the branch was rewritten since this cache
   last saw it, the fetch is refused and so is the append (the recorder never follows a rewritten log);
3. validate the whole log and decide (``records.decide``: scan, stale-view check, guard), exactly as the local store;
4. commit the log with one more line, on top of the tip just fetched, with the trailers ``Agent-Task`` and
   ``Agent-Log-Head: <seq>:<event_id>``;
5. push the commit to the records branch without force.  The server refuses a push that is not a fast-forward, so two
   writers can never both extend the same tip: the loser re-fetches and repeats from step 3 (its guard now sees the
   winner's event), a bounded number of times.

Refusals are pushed the same way before they are raised, so a refused attempt reaches the remote too.

The remote may be a local bare repository (the experiment) or GitHub.  Pushing to GitHub needs the owner to allow
``agent-ops/records/**`` for the worker's identity; a worker that may only push its own branch submits through the inbox
path instead (docs/agent-ops/architecture.md; not built in this foundation).
"""
from __future__ import annotations

import fcntl
import os
import random
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import records, schema
from .change import SAFE_ENV, SAFE_GIT
from .correlation import is_task_id

BRANCH_PREFIX = "agent-ops/records/"
LOG_DIR = records.EXPORT_DIR.as_posix()


class LostRace(RuntimeError):
    """Every retry found a newer tip: re-read the log and decide again."""


class Rewritten(records.LogError):
    """The records branch no longer extends what this cache saw before: someone rewrote the log."""


class BranchStore:
    def __init__(self, remote: str, state_dir: Path, *, base_branch: str = "main",
                 clock: Callable[[], str] = records.now_ts, retries: int = 12):
        self.remote = remote
        self.state = Path(state_dir)
        self.cache = self.state / "cache.git"
        self.base_branch = base_branch
        self.clock = clock
        self.retries = retries
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not (self.cache / "HEAD").exists():
            subprocess.run(["git", "init", "-q", "--bare", str(self.cache)], check=True, capture_output=True,
                           env={**os.environ, **SAFE_ENV})

    # -- git plumbing in the private cache ------------------------------------------------------------------------

    def _git(self, *args: str, stdin: bytes | None = None, env: dict[str, str] | None = None,
             check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *SAFE_GIT, "--git-dir", str(self.cache), *args], input=stdin,
                              capture_output=True, check=check, env={**os.environ, **SAFE_ENV, **(env or {})})

    def branch(self, task_id: str) -> str:
        if not is_task_id(task_id):
            raise ValueError("not a task id")
        return BRANCH_PREFIX + task_id

    def _path(self, task_id: str) -> str:
        return f"{LOG_DIR}/{task_id}.jsonl"

    def _fetch(self, task_id: str) -> str | None:
        """The remote tip of the task's records branch (None if it does not exist yet).  The tip must descend from the
        tip this cache saw last; otherwise the branch was rewritten and ``Rewritten`` is raised."""
        branch = f"refs/heads/{self.branch(task_id)}"
        incoming, seen = f"refs/incoming/{task_id}", f"refs/records/{task_id}"
        r = self._git("fetch", "-q", "--no-tags", self.remote, f"+{branch}:{incoming}", check=False)
        if r.returncode != 0:
            if not self._git("ls-remote", "--heads", self.remote, branch, check=False).stdout.strip():
                old = self._git("rev-parse", "--verify", "-q", seen, check=False).stdout.decode().strip()
                if old:
                    raise Rewritten(f"{task_id}: the records branch was deleted after this recorder read it")
                return None
            raise records.LogError(f"{task_id}: fetching the records branch failed")
        new = self._git("rev-parse", incoming).stdout.decode().strip()
        old = self._git("rev-parse", "--verify", "-q", seen, check=False).stdout.decode().strip()
        if old and self._git("merge-base", "--is-ancestor", old, new, check=False).returncode != 0:
            raise Rewritten(f"{task_id}: the records branch no longer extends what this recorder read before "
                            f"(it was rewritten)")
        if old != new:
            self._check_history(task_id, old or None, new)
        self._git("update-ref", seen, new)
        return new

    def _check_history(self, task_id: str, old: str | None, new: str) -> None:
        """Every commit after ``old`` (or, for a first read, every commit of the branch) must only append to its
        parent's log.  A commit that rewrote or truncated the log is found whoever reads it, whatever they saw."""
        if old is None:
            self._base_tip()
            old = self._git("merge-base", new, f"refs/base/{self.base_branch}", check=False).stdout.decode().strip()
        span = f"{old}..{new}" if old else new
        commits = self._git("rev-list", "--reverse", "--first-parent", span).stdout.decode().split()
        for c in commits:
            parent = self._git("rev-parse", "--verify", "-q", f"{c}^1", check=False).stdout.decode().strip()
            before = self._log_at(parent, task_id) if parent else b""
            if not self._log_at(c, task_id).startswith(before):
                raise Rewritten(f"{task_id}: commit {c[:12]} on the records branch does not only append to the log")

    def _base_tip(self) -> str:
        self._git("fetch", "-q", "--no-tags", self.remote, f"+refs/heads/{self.base_branch}:refs/base/{self.base_branch}")
        return self._git("rev-parse", f"refs/base/{self.base_branch}").stdout.decode().strip()

    def _log_at(self, commit: str, task_id: str) -> bytes:
        r = self._git("cat-file", "blob", f"{commit}:{self._path(task_id)}", check=False)
        return r.stdout if r.returncode == 0 else b""

    def _commit(self, parent: str, task_id: str, data: bytes, event: dict[str, Any]) -> str:
        blob = self._git("hash-object", "-w", "--stdin", stdin=data).stdout.decode().strip()
        with tempfile.TemporaryDirectory(prefix="agentops-index-") as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            self._git("read-tree", parent, env=env)
            self._git("update-index", "--add", "--cacheinfo", f"100644,{blob},{self._path(task_id)}", env=env)
            tree = self._git("write-tree", env=env).stdout.decode().strip()
        message = (f"agent-ops: {task_id} seq {event['seq']} {event['kind']}\n\n"
                   f"Agent-Task: {task_id}\nAgent-Log-Head: {event['seq']}:{event['event_id']}\n")
        ident = {"GIT_AUTHOR_NAME": "agentops recorder", "GIT_AUTHOR_EMAIL": "agentops@example.invalid",
                 "GIT_COMMITTER_NAME": "agentops recorder", "GIT_COMMITTER_EMAIL": "agentops@example.invalid",
                 "GIT_AUTHOR_DATE": event["ts"], "GIT_COMMITTER_DATE": event["ts"]}
        return self._git("commit-tree", tree, "-p", parent, "-m", message, env=ident).stdout.decode().strip()

    def _push(self, commit: str, task_id: str) -> bool:
        r = self._git("push", "-q", "--porcelain", self.remote, f"{commit}:refs/heads/{self.branch(task_id)}",
                      check=False)
        if r.returncode == 0:
            self._git("update-ref", f"refs/records/{task_id}", commit)
            return True
        return False

    # -- the store interface ----------------------------------------------------------------------------------------

    def read(self, task_id: str) -> list[dict[str, Any]]:
        tip = self._fetch(task_id)
        if tip is None:
            return []
        return records.validate(records.split_lines(self._log_at(tip, task_id), task_id), task_id)

    def read_bytes(self, task_id: str) -> bytes:
        tip = self._fetch(task_id)
        return b"" if tip is None else self._log_at(tip, task_id)

    def tip(self, task_id: str) -> str | None:
        return self._fetch(task_id)

    def append(self, task_id: str, *, kind: str, actor: dict[str, Any], basis: str, body: dict[str, Any],
               refs: dict[str, Any] | None = None, origin: dict[str, Any] | None = None,
               repo: dict[str, Any] | None = None, guard: records.Guard | None = None,
               based_on: str | None = None) -> dict[str, Any]:
        lock = self.state / f"{self.branch(task_id).replace('/', '_')}.lock"
        with open(lock, "a") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            for attempt in range(self.retries):
                if attempt:
                    time.sleep(random.uniform(0, min(2.0, 0.05 * 2 ** attempt)))    # jittered back-off after a lost race
                tip = self._fetch(task_id)
                parent = tip or self._base_tip()
                data = self._log_at(parent, task_id) if tip else b""
                events = records.validate(records.split_lines(data, task_id), task_id)
                record, refusal = records.decide(self.clock, task_id, events, kind=kind, actor=actor, basis=basis,
                                                 body=body, refs=refs or {}, origin=origin, repo=repo, guard=guard,
                                                 based_on=based_on)
                commit = self._commit(parent, task_id, data + schema.canonical(record) + b"\n", record)
                if self._push(commit, task_id):
                    if refusal is not None:
                        raise refusal
                    return record
            raise LostRace(f"{task_id}: {self.retries} attempts each found a newer tip")
