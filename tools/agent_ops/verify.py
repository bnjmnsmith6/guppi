"""What CI checks independently of the log: the claims a log makes are re-derived, never trusted.

* ``replay_acceptance``: re-runs every criterion's tests against the base and the current candidate, each materialized
  with the task's oracle and run isolated, and reports every criterion whose outcome is not what acceptance requires
  (a defect criterion fails on the base and passes on the candidate; a preserve criterion passes on both).  A log
  whose verifier runs were hand-written passes the state machine; it does not pass this.
* ``recompute_candidate``: the candidate's code tree and change classes, recomputed from git and compared with what
  the patch event recorded.
* ``verify_external``: every owner decision, approval, merge and CI result in a real task, checked through the GitHub
  API (github.py).  A synthetic task has none to check, and says so.
* ``check_committed``: committed logs only grow (byte prefix, or an owner-approved expunge), hold only regular
  data files, and replay without a refusal.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import audit, capture, change, machine, records


def _outcomes(repo: Path, commit: str, oracle_ref: str, tests: list[str], task_id: str) -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="agentops-replay-") as tmp:
        dest = Path(tmp) / "tree"
        change.materialize(repo, commit, dest, oracle_ref)
        c = capture.run([sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests], cwd=dest,
                        task_id=task_id, junit=True, isolate=True)
    cases = {x["id"]: x["outcome"] for x in (c.junit or {}).get("cases", [])}
    return {t: cases.get(audit.junit_id(t), "missing") for t in tests}


def replay_acceptance(repo: Path, task: machine.Task) -> list[dict[str, Any]]:
    """Problems found by re-running the criteria; empty when the candidate meets every criterion."""
    cand = task.candidate
    if cand is None or not task.criteria:
        return []
    tests = sorted({t for c in task.criteria for t in (c.get("check") or {}).get("tests") or []})
    base = _outcomes(repo, task.base_commit, task.oracle_ref, tests, task.task_id)
    head = _outcomes(repo, cand["head_commit"], task.oracle_ref, tests, task.task_id)
    problems = []
    for c in task.criteria:
        ts = c["check"]["tests"]
        on_base = {base[t] for t in ts}
        on_head = {head[t] for t in ts}
        if on_head != {"passed"}:
            problems.append({"criterion": c["id"], "problem": f"{c['id']} does not pass on the candidate in CI's replay"})
        if c["type"] == "defect" and "failed" not in on_base:
            problems.append({"criterion": c["id"], "problem": f"{c['id']} does not fail on the base in CI's replay"})
        if c["type"] == "preserve" and on_base != {"passed"}:
            problems.append({"criterion": c["id"], "problem": f"{c['id']} does not pass on the base in CI's replay"})
    return problems


def recompute_candidate(repo: Path, task: machine.Task) -> list[str]:
    """Differences between the recorded candidate and what git says about it."""
    problems = []
    for patch in task.patches:
        cand = patch["body"]["candidate"]
        try:
            ident = change.candidate_identity(repo, cand["base_commit"], cand["head_commit"])
            cls = change.classify(repo, cand["base_commit"], cand["head_commit"])["summary"]
        except subprocess.CalledProcessError:
            problems.append(f"seq {patch['seq']}: the candidate's commits are not in the repository")
            continue
        if ident["code_tree"] != cand["code_tree"]:
            problems.append(f"seq {patch['seq']}: recorded code tree differs from the commit's")
        if cls != patch["body"]["classification"]:
            problems.append(f"seq {patch['seq']}: recorded change classes differ from git's")
    return problems


def verify_external(task: machine.Task, gh) -> list[dict[str, Any]]:
    """Each external event of a real task, checked through the GitHub API."""
    from . import github
    if task.synthetic:
        return []
    out = []
    for ev in task.events:
        if ev["kind"] not in machine.EXTERNAL_KINDS:
            continue
        ref = ev["refs"].get("github") or {}
        kind, body = ev["kind"], ev["body"]
        if kind == "approval":
            r = github.verify_approval(gh, pr=ref.get("pr", 0), review_id=ref.get("id", 0),
                                       head_sha=(body.get("candidate") or {}).get("head_commit", ""))
        elif kind == "merge":
            r = github.verify_merge(gh, pr=ref.get("pr", 0), merge_sha=body.get("merge_commit", ""),
                                    approved_head=body.get("approved_head", ""))
        elif kind == "ci.result":
            r = github.verify_ci_run(gh, run_id=body.get("run_id", 0), head_sha=body.get("head_sha", ""))
        else:
            r = github.verify_comment(gh, comment_id=ref.get("id", 0), task_id=task.task_id)
        out.append({"event_id": ev["event_id"], "seq": ev["seq"], "kind": kind, **r})
    return out


def check_committed(repo: Path, base: str, head: str, tasks_dir: Path = records.EXPORT_DIR) -> list[str]:
    """CI's check of committed task logs between ``base`` and ``head``."""
    problems = []
    listing = change._git(repo, "ls-tree", "-r", head, "--", "dev-records")
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        mode = meta.split(" ")[0]
        if mode != "100644":
            problems.append(f"{path}: mode {mode} (only regular, non-executable files are allowed in dev-records)")
        if not path.endswith((".jsonl", ".json", ".md")):
            problems.append(f"{path}: not a data file")
    for status, path in change.changed_files(repo, base, head):
        if not path.startswith(f"{tasks_dir.as_posix()}/") or not path.endswith(".jsonl"):
            continue
        task_id = Path(path).stem
        new = change._git(repo, "cat-file", "blob", f"{head}:{path}", text=False) if status != "D" else b""
        if status == "D":
            problems.append(f"{path}: a committed task log was deleted")
            continue
        if status == "M":
            old = change._git(repo, "cat-file", "blob", f"{base}:{path}", text=False)
            try:
                events = records.validate(records.split_lines(new, task_id), task_id)
            except records.LogError as exc:
                problems.append(f"{path}: {exc}")
                continue
            approved = {e["body"].get("event_id") for e in events if e["kind"] == "owner.decision"
                        and e["body"].get("decision") == "expunge"}
            if not records.append_only_with_expunges(old, new, approved):
                problems.append(f"{path}: the committed log was rewritten, not extended")
        try:
            events = records.validate(records.split_lines(new, task_id), task_id)
            machine.replay(task_id, events)
        except (records.LogError, records.Refused) as exc:
            problems.append(f"{path}: {exc}")
    return problems
