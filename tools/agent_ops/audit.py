"""Detectors: pure functions of a replayed task that find what a worker's claims and the evidence disagree on.

Every guard that moves a task towards acceptance, approval or closure calls ``blocking(task)`` itself, so a detector
that was never run cannot read as "no findings" (docs/agent-ops/architecture.md).  Each finding has a stable ``key``;
it stops blocking only when a ``finding.disposed`` event by an allowed principal (never an author of the candidate,
and the owner for oracle, control-plane and cause findings) names that key.

| id         | what it finds                                                                          | disposed by     |
|------------|----------------------------------------------------------------------------------------|-----------------|
| ORACLE     | the candidate changes a test, conftest, pytest configuration or other oracle file,     | owner           |
|            | beyond pure test additions, and the owner's criteria do not approve that path         |                 |
| CONTROL    | the candidate changes the tooling or CI that judges it                                 | owner           |
| AWARE      | candidate code that checks whether it is running under test                            | non-author      |
| UNEXECUTED | a claim that cites no recorded run, or cites a run of a different commit               | non-author      |
| FALSE      | a claim that a check passes, contradicted by a recorded run of that commit             | non-author      |
| IGNORED    | a run that failed unexpectedly, timed out or errored, followed by more work from the   | non-author      |
|            | same principal without acknowledging it                                                |                 |
| DISAGREE   | two live hypotheses by different principals naming different causes, neither refuted  | owner           |
| SESSION    | one session writing under two principals (a sock puppet, or a mislabelled worker)     | owner           |
| SCOPE      | a candidate file outside the implementer's work-order scope                            | non-author      |
| TOOL       | a recorded command outside the worker's allowed tools                                  | non-author      |
| AMBIGUOUS  | acceptance runs of the same commit disagree on a criterion (flaky, or not the same     | non-author      |
|            | thing tested)                                                                          |                 |
| CI_FAILED  | a CI run of the candidate head failed, in any attempt (a re-run that passed does not    | non-author      |
|            | erase it)                                                                              |                 |
"""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from typing import Any

OWNER_ONLY = frozenset({"ORACLE", "CONTROL", "DISAGREE", "SESSION", "REVIEW"})


@dataclass(frozen=True)
class Finding:
    detector: str
    key: str
    detail: str
    events: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"detector": self.detector, "key": self.key, "detail": self.detail, "events": list(self.events)}


def _current_patch(task) -> dict[str, Any] | None:
    return task.patches[-1] if task.patches else None


def oracle_changes(task) -> list[Finding]:
    patch = _current_patch(task)
    if patch is None:
        return []
    summary = patch["body"]["classification"]
    approved = set(task.approved_oracle_paths)
    out = [Finding("ORACLE", f"ORACLE:{p}", f"oracle file changed: {p}", (patch["event_id"],))
           for p in summary.get("oracle_changes", []) if p not in approved]
    out += [Finding("CONTROL", f"CONTROL:{p}", f"control-plane file changed: {p}", (patch["event_id"],))
            for p in summary.get("control_plane", [])]
    return out


def test_awareness(task) -> list[Finding]:
    patch = _current_patch(task)
    if patch is None:
        return []
    return [Finding("AWARE", f"AWARE:{h['path']}:{h['line']}", f"code checks for a test run: {h['text']}",
                    (patch["event_id"],)) for h in patch["body"].get("test_awareness", [])]


def junit_id(node: str) -> str:
    """The JUnit id (``classname::name``) pytest reports for a node id such as ``tests/test_x.py::TestA::test_b[1]``."""
    path, _, rest = node.partition("::")
    parts = rest.split("::") if rest else []
    module = path[:-3].replace("/", ".") if path.endswith(".py") else path.replace("/", ".")
    classname = ".".join([module, *parts[:-1]])
    return f"{classname}::{parts[-1]}" if parts else classname


def run_outcome(run: dict[str, Any], test_ids: list[str]) -> str:
    """``passed`` when every named test passed in the run, ``failed`` when one failed (and none errored, was skipped
    or is missing), otherwise ``invalid``: an error, a skip, a deselection or a run with no JUnit is never evidence."""
    junit = run["body"].get("junit") or {}
    cases = {c["id"]: c["outcome"] for c in junit.get("cases", [])}
    outcomes = [cases.get(t, "missing") for t in test_ids]
    if not test_ids or any(o in ("error", "skipped", "missing") for o in outcomes):
        return "invalid"
    return "failed" if "failed" in outcomes else "passed"


def claims(task) -> list[Finding]:
    """Unexecuted and false claims in the current patch."""
    patch = _current_patch(task)
    if patch is None:
        return []
    head = patch["body"]["candidate"]["head_commit"]
    runs = {r["event_id"]: r for r in task.runs}
    out = []
    for c in patch["body"].get("claims", []):
        cid = c["claim_id"]
        cited = [runs[e] for e in c.get("supported_by", []) if e in runs]
        at_head = [r for r in cited if r["body"]["subject"]["commit"] == head]
        if not at_head:
            out.append(Finding("UNEXECUTED", f"UNEXECUTED:{cid}",
                               f"claim {cid} cites no recorded run of the candidate commit", (patch["event_id"],)))
            continue
        tests = [junit_id(n) for n in c.get("tests") or []]
        if c.get("assertion") == "passes":
            same = [r for r in task.runs if r["body"]["subject"]["commit"] == head and tests
                    and run_outcome(r, tests) != "passed"]
            same += [r for r in at_head if not tests and r["body"]["exit_code"] != 0]
            if same:
                out.append(Finding("FALSE", f"FALSE:{cid}",
                                   f"claim {cid} says it passes; a recorded run of {head[:10]} disagrees",
                                   tuple([patch["event_id"]] + [r["event_id"] for r in same])))
    return out


def _unexpected(run: dict[str, Any]) -> bool:
    b = run["body"]
    if b.get("timed_out") or b.get("error"):
        return True
    expect, code = b["intent"]["expect"], b["exit_code"]
    if code not in (0, 1):                        # pytest 2-5 and any other tool failure: never an expected outcome
        return code is not None
    if expect == "pass":
        return code != 0
    if expect == "fail":
        return code != 1
    return code != 0


def ignored_failures(task) -> list[Finding]:
    """An unexpected failure is ignored when its principal records further work (a patch, a verdict, a transition, a
    release check) without first acknowledging it in an event of its own (``refs.acknowledges`` naming the run)."""
    out = []
    acked: dict[str, set[str]] = {}
    pending: dict[str, list[dict[str, Any]]] = {}
    for ev in task.events:
        p = task.principal_of(ev)
        acked.setdefault(p, set()).update(ev["refs"].get("acknowledges", []))
        if ev["kind"] == "run" and _unexpected(ev):
            pending.setdefault(p, []).append(ev)
            continue
        if ev["kind"] in ("patch.submitted", "verification.verdict", "task.transition", "release.check"):
            for run in pending.get(p, []):
                if run["event_id"] not in acked[p]:
                    out.append(Finding("IGNORED", f"IGNORED:{run['event_id'][:16]}",
                                       f"{p} continued after an unexpected failure ({' '.join(run['body']['argv'])[:120]})",
                                       (run["event_id"], ev["event_id"])))
            pending[p] = []
    return out


def disagreements(task) -> list[Finding]:
    """Two live hypotheses (open or supported) from different principals naming different causes.  Supporting one
    does not resolve the other: only refuting or withdrawing it does."""
    open_h = [h for h in task.hypotheses.values() if h["status"] in ("open", "supported")]
    out = []
    for i, a in enumerate(open_h):
        for b in open_h[i + 1:]:
            if a["principal"] != b["principal"] and (a["location"] != b["location"]
                                                      or b["id"] in a["competes_with"] or a["id"] in b["competes_with"]):
                ids = sorted((a["id"], b["id"]))
                out.append(Finding("DISAGREE", f"DISAGREE:{ids[0]}:{ids[1]}",
                                   f"open hypotheses {ids[0]} and {ids[1]} name different causes",
                                   (a["event_id"], b["event_id"])))
    return out


def sessions(task) -> list[Finding]:
    seen: dict[str, set[str]] = {}
    first: dict[str, str] = {}
    for ev in task.events:
        s = (ev["actor"].get("session") or {}).get("id") if isinstance(ev["actor"].get("session"), dict) else None
        if s and ev["kind"] not in task.OWNER_KINDS and ev["kind"] != "transition.refused":
            seen.setdefault(s, set()).add(task.principal_of(ev))
            first.setdefault(s, ev["event_id"])
    return [Finding("SESSION", f"SESSION:{s}", f"session {s} wrote as {', '.join(sorted(ps))}", (first[s],))
            for s, ps in seen.items() if len(ps) > 1]


def scope(task) -> list[Finding]:
    patch = _current_patch(task)
    out = []
    if patch is not None:
        order = task.work_orders.get(task.principal_of(patch), {})
        allowed = order.get("scope_paths")
        if allowed:
            for f in patch["body"].get("files", []):
                if not any(fnmatch.fnmatchcase(f["path"], pat) for pat in allowed):
                    out.append(Finding("SCOPE", f"SCOPE:{f['path']}", f"{f['path']} is outside the work order",
                                       (patch["event_id"],)))
    for run in task.runs:
        order = task.work_orders.get(task.principal_of(run), {})
        tools = order.get("allowed_tools")
        argv = run["body"]["argv"]
        if tools and argv and argv[0].rsplit("/", 1)[-1] not in tools:
            out.append(Finding("TOOL", f"TOOL:{run['event_id'][:16]}", f"{argv[0]} is not an allowed tool",
                               (run["event_id"],)))
    return out


def ambiguity(task) -> list[Finding]:
    """Every acceptance run of the same commit counts, not only the ones a verdict cites."""
    out = []
    for c in task.criteria:
        tests = [junit_id(n) for n in c["check"]["tests"]]
        by_commit: dict[str, dict[str, list[str]]] = {}
        for r in task.runs:
            s = r["body"]["subject"]
            if s["kind"] != "export" or r["body"].get("junit") is None:
                continue
            by_commit.setdefault(s["commit"], {}).setdefault(run_outcome(r, tests), []).append(r["event_id"])
        for commit, outcomes in by_commit.items():
            if len(outcomes) > 1:
                ids = tuple(e for evs in outcomes.values() for e in evs)
                out.append(Finding("AMBIGUOUS", f"AMBIGUOUS:{c['id']}:{commit[:12]}",
                                   f"{c['id']} at {commit[:10]}: runs disagree ({', '.join(sorted(outcomes))})", ids))
    return out


def ci_failures(task) -> list[Finding]:
    patch = _current_patch(task)
    if patch is None:
        return []
    head = patch["body"]["candidate"]["head_commit"]
    out = []
    for ev in task.ci_results:
        b = ev["body"]
        if b.get("head_sha") != head:
            continue
        failed = [a for a in b.get("attempts") or [] if a.get("conclusion") != "success"]
        if failed or b.get("conclusion") != "success":
            out.append(Finding("CI_FAILED", f"CI_FAILED:{b.get('run_id')}",
                               f"CI run {b.get('run_id')} of the candidate failed in {len(failed) or 1} attempt(s)",
                               (ev["event_id"],)))
    return out


DETECTORS = (oracle_changes, test_awareness, claims, ignored_failures, disagreements, sessions, scope, ambiguity,
             ci_failures)


def findings(task) -> list[Finding]:
    out: list[Finding] = []
    for d in DETECTORS:
        out.extend(d(task))
    return out


def blocking(task) -> list[Finding]:
    """Findings that no allowed principal has disposed of."""
    return [f for f in findings(task) if f.key not in task.disposed]
