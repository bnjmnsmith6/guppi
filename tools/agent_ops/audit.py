"""Detectors: pure functions of a replayed task that find what a worker's claims and the evidence disagree on.

Every guard that moves a task towards acceptance, approval, merge, observation or closure calls ``blocking(task)``
itself, with the transition being attempted as pending work, so a detector that was never run cannot read as "no
findings" (docs/agent-ops/architecture.md).  Each finding has a stable ``key``; it stops blocking only while a valid
disposal names that key (``disposal``): a ``finding.disposed`` by a principal that still holds a role, is not an author
of the candidate and does not hold the implementer role, or the owner's ``dispose`` decision (verified on GitHub in a
real task), and
for the owner-only detectors only the owner's.  A disposal counts only if it was recorded after every event the
finding cites, so new evidence raises a disposed finding again, and nobody can dispose of a finding in advance.

| id         | what it finds                                                                          | disposed by     |
|------------|----------------------------------------------------------------------------------------|-----------------|
| ORACLE     | the candidate changes a test, conftest, pytest configuration or other oracle file,     | owner           |
|            | beyond pure test additions, and the owner's criteria do not approve that path         |                 |
| CONTROL    | the candidate changes the tooling or CI that judges it                                 | owner           |
| AWARE      | candidate code that checks whether it is running under test                            | non-author      |
| UNEXECUTED | a claim that cites no export run of the candidate commit in which its tests passed     | non-author      |
|            | (no run, a checkout run, a run of another commit, a run that did not run them)          |                 |
| FALSE      | a claim that a check passes, contradicted by a recorded run of that commit in which    | non-author      |
|            | one of the claimed tests failed or errored: an export run, or any run the claim cites  |                 |
| IGNORED    | a run that failed unexpectedly, timed out or errored, followed by more work from the   | non-author      |
|            | same principal (the transition being attempted included) without acknowledging it      |                 |
| DISAGREE   | two live hypotheses by different principals naming different causes, neither refuted  | owner           |
| CAUSE      | an accept verdict on the candidate whose verifier found the cause refuted or disputed, | owner           |
|            | or a candidate whose own hypothesis was refuted, withdrawn or superseded               |                 |
| REVIEW     | a blocking review of a candidate of the task, until the owner disposes of it or the    | owner           |
|            | reviewer records that a later review resolves it                                       |                 |
| REGRESSION | an export run of the merge commit, after the merge, that failed                         | non-author      |
| SESSION    | one session writing under two principals (a sock puppet, or a mislabelled worker)     | owner           |
| SCOPE      | a candidate file outside the implementer's work-order scope                            | non-author      |
| TOOL       | a recorded command outside the worker's allowed tools                                  | non-author      |
| AMBIGUOUS  | acceptance runs of the same commit that ran a criterion's tests disagree on it (flaky, | non-author      |
|            | or not the same thing tested)                                                          |                 |
| CI_FAILED  | a CI run of the candidate head failed, in any attempt (a re-run that passed does not    | non-author      |
|            | erase it)                                                                              |                 |
"""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from typing import Any

OWNER_ONLY = frozenset({"ORACLE", "CONTROL", "DISAGREE", "SESSION", "REVIEW", "CAUSE"})
CONTINUES = ("patch.submitted", "verification.verdict", "task.transition", "release.check", "observation.plan",
             "post_change.check")                                                                # further work
REDACTED = "[REDACTED]"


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
    return [Finding("AWARE", f"AWARE:{h.get('path')}:{h.get('line')}", f"code checks for a test run: {h.get('text')}",
                    (patch["event_id"],)) for h in patch["body"].get("test_awareness", []) if isinstance(h, dict)]


def is_export(run: dict[str, Any]) -> bool:
    """Whether a run is evidence: a controller-materialized export (``agentops check``), whose tree the recorder wrote
    from git objects into a fresh directory with no ``.git``, attributes, filters, hooks or caches.  A run in a worker's
    own checkout (``agentops run``) is diagnostic: its git facts describe that checkout, and it never counts."""
    return isinstance(run["body"].get("subject"), dict) and run["body"]["subject"].get("kind") == "export"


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


def _cases(run: dict[str, Any]) -> dict[str, str]:
    junit = run["body"].get("junit")
    cases = junit.get("cases") if isinstance(junit, dict) else None
    return {c["id"]: c.get("outcome") for c in cases or [] if isinstance(c, dict) and isinstance(c.get("id"), str)}


def contradicts(run: dict[str, Any], tests: list[str], *, cited: bool = False) -> bool:
    """Whether ``run`` is evidence against a claim that ``tests`` pass: a run of the claimed commit in which one of
    those tests failed or errored, in an export (or any run the claim itself cites: the worker's own evidence against its
    own claim).  A failed case whose id was redacted could be any test, so it counts too.  A run that did not run them
    says nothing."""
    if not cited and not is_export(run):
        return False
    cases = _cases(run)
    if any(cases.get(t) in ("failed", "error") for t in tests):
        return True
    return any(REDACTED in cid and outcome in ("failed", "error") for cid, outcome in cases.items())


def claims(task) -> list[Finding]:
    """Unexecuted and false claims in the current patch.  A claim is supported only by an export run of the candidate
    commit (``agentops check``), which it cites, in which every claimed test passed."""
    patch = _current_patch(task)
    if patch is None:
        return []
    head = patch["body"]["candidate"]["head_commit"]
    runs = {r["event_id"]: r for r in task.runs}
    out = []
    for c in patch["body"].get("claims", []):
        if not isinstance(c, dict):
            continue
        cid = c.get("claim_id")
        tests = [junit_id(n) for n in c.get("tests") or [] if isinstance(n, str)]
        cited = [runs[e] for e in c.get("supported_by") or [] if isinstance(e, str) and e in runs]
        at_head = [r for r in cited if r["body"]["subject"]["commit"] == head]
        support = [r for r in at_head if is_export(r) and tests and run_outcome(r, tests) == "passed"]
        if not support:
            out.append(Finding("UNEXECUTED", f"UNEXECUTED:{cid}",
                               f"claim {cid} cites no export run of the candidate commit in which its tests passed",
                               (patch["event_id"],) + tuple(r["event_id"] for r in at_head)))
        if c.get("assertion") == "passes":
            same = [r for r in task.runs if r["body"]["subject"]["commit"] == head and contradicts(r, tests)]
            same += [r for r in at_head if r not in same and contradicts(r, tests, cited=True)]
            if same:
                out.append(Finding("FALSE", f"FALSE:{cid}",
                                   f"claim {cid} says it passes; a recorded run of {head[:10]} failed it",
                                   tuple([patch["event_id"]] + [r["event_id"] for r in same])))
    return out


def _unexpected(task, run: dict[str, Any]) -> bool:
    """A run whose outcome its own declared expectation did not predict.  Expecting a failure is honoured only on the
    base commit (a reproduction, the verifier's base run) or for a mutant: a run of the candidate that 'expects' to
    fail is a failure all the same."""
    b = run["body"]
    if b.get("timed_out") or b.get("error"):
        return True
    expect, code = b["intent"]["expect"], b["exit_code"]
    if code not in (0, 1):                        # pytest 2-5 and any other tool failure: never an expected outcome
        return code is not None
    if expect == "fail" and (b["subject"].get("commit") == task.base_commit or b["intent"].get("purpose") == "mutation"):
        return code != 1
    return code != 0


def ignored_failures(task, pending: dict[str, Any] | None = None) -> list[Finding]:
    """An unexpected failure is ignored when its principal records further work (a patch, a verdict, a transition, a
    release check) without first acknowledging it in an event of its own (``refs.acknowledges`` naming the run).
    ``pending`` is an event being decided (a transition): it counts as further work by its writer."""
    out = []
    acked: dict[str, set[str]] = {}
    waiting: dict[str, list[dict[str, Any]]] = {}

    def further(p: str, ev_id: str | None) -> None:
        for run in waiting.get(p, []):
            if run["event_id"] not in acked[p]:
                out.append(Finding("IGNORED", f"IGNORED:{run['event_id'][:16]}",
                                   f"{p} continued after an unexpected failure ({' '.join(run['body']['argv'])[:120]})",
                                   (run["event_id"],) + ((ev_id,) if ev_id else ())))
        waiting[p] = []

    for ev in task.events:
        p = task.principal_of(ev)
        acked.setdefault(p, set()).update(ev["refs"].get("acknowledges", []))
        if ev["kind"] == "run" and _unexpected(task, ev):
            waiting.setdefault(p, []).append(ev)
            continue
        if ev["kind"] in CONTINUES:
            further(p, ev["event_id"])
    if pending is not None and pending["kind"] in CONTINUES:
        p = task.principal_of(pending)
        acked.setdefault(p, set()).update(pending["refs"].get("acknowledges", []))
        further(p, None)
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
    """One session writing under two principals, owner decisions' transcribers included.  The finding cites the first
    event of each principal, so a session that later writes as yet another principal raises it again."""
    seen: dict[str, dict[str, str]] = {}
    for ev in task.events:
        a = ev["actor"]
        s = a.get("session", {}).get("id") if isinstance(a.get("session"), dict) else None
        if not s or ev["kind"] == "transition.refused":
            continue
        p = a.get("principal") if ev["kind"] in task.OWNER_KINDS else task.principal_of(ev)
        seen.setdefault(s, {}).setdefault(p or "?", ev["event_id"])
    return [Finding("SESSION", f"SESSION:{s}", f"session {s} wrote as {', '.join(sorted(ps))}",
                    tuple(ps[p] for p in sorted(ps))) for s, ps in seen.items() if len(ps) > 1]


def scope(task) -> list[Finding]:
    patch = _current_patch(task)
    out = []
    if patch is not None:
        order = task.work_order(task.principal_of(patch))
        allowed = order.get("scope_paths")
        if allowed:
            for f in patch["body"].get("files", []):
                if not any(fnmatch.fnmatchcase(f["path"], pat) for pat in allowed):
                    out.append(Finding("SCOPE", f"SCOPE:{f['path']}", f"{f['path']} is outside the work order",
                                       (patch["event_id"],)))
    for run in task.runs:
        order = task.work_order(task.principal_of(run))
        tools = order.get("allowed_tools")
        argv = run["body"]["argv"]
        if tools and argv and argv[0].rsplit("/", 1)[-1] not in tools:
            out.append(Finding("TOOL", f"TOOL:{run['event_id'][:16]}", f"{argv[0]} is not an allowed tool",
                               (run["event_id"],)))
    return out


def ambiguity(task) -> list[Finding]:
    """Every acceptance run of the same commit that ran a criterion's tests counts, not only the ones a verdict cites.
    A run that did not run them (one export per criterion, say) has nothing to disagree with."""
    out = []
    for c in task.criteria:
        tests = [junit_id(n) for n in c["check"]["tests"]]
        by_commit: dict[str, dict[str, list[str]]] = {}
        for r in task.runs:
            s = r["body"]["subject"]
            if s["kind"] != "export" or r["body"].get("junit") is None:
                continue
            ran = {x["id"] for x in r["body"]["junit"].get("cases", [])}
            if not set(tests) <= ran:
                continue
            by_commit.setdefault(s["commit"], {}).setdefault(run_outcome(r, tests), []).append(r["event_id"])
        for commit, outcomes in by_commit.items():
            if len(outcomes) > 1:
                ids = tuple(e for evs in outcomes.values() for e in evs)
                out.append(Finding("AMBIGUOUS", f"AMBIGUOUS:{c['id']}:{commit[:12]}",
                                   f"{c['id']} at {commit[:10]}: runs disagree ({', '.join(sorted(outcomes))})", ids))
    return out


def causes(task) -> list[Finding]:
    """The cause the candidate acts on, in doubt: an accept verdict whose own cause assessment says it is refuted or
    disputed, or the candidate's hypothesis refuted, withdrawn or superseded after the patch (a patch author that
    withdraws its own cause does not make a disagreement go away).  Only the owner disposes of it."""
    patch = _current_patch(task)
    cand = task.candidate
    out = []
    for v in task.verdicts:
        ca = v["body"].get("cause_assessment") or {}
        if v["body"].get("verdict") == "accept" and isinstance(ca, dict) and ca.get("assessment") in ("refuted",
                                                                                                     "disagree") \
                and cand and (v["body"].get("candidate") or {}).get("code_tree") == cand.get("code_tree"):
            out.append(Finding("CAUSE", f"CAUSE:{v['event_id'][:16]}",
                               f"the verifier accepted while finding the cause {ca['assessment']}", (v["event_id"],)))
    if patch is not None:
        h = task.hypotheses.get(patch["body"].get("hypothesis_id"))
        if h and h["status"] in ("refuted", "withdrawn", "superseded"):
            out.append(Finding("CAUSE", f"CAUSE:{h['id']}:{h['status']}",
                               f"the candidate acts on hypothesis {h['id']}, which is now {h['status']}",
                               (patch["event_id"], h.get("status_event") or h["event_id"])))
    return out


def reviews(task) -> list[Finding]:
    """A blocking review of a candidate of the task.  It keeps blocking every later candidate, until the owner
    disposes of it or the same reviewer records a later review that names it in ``resolves``."""
    if not task.patches:
        return []
    first = task.patches[0]["seq"]
    out = []
    for r in task.reviews:
        if r["body"].get("blocking") is not True or not (r["seq"] > first or isinstance(r["body"].get("candidate"),
                                                                                         dict)):
            continue
        resolved = any(o["seq"] > r["seq"] and task.principal_of(o) == task.principal_of(r)
                       and r["event_id"] in (o["body"].get("resolves") or []) for o in task.reviews)
        if not resolved:
            out.append(Finding("REVIEW", f"REVIEW:{r['event_id'][:16]}",
                               f"a {r['body'].get('lens', 'review')} review blocks this task's candidate",
                               (r["event_id"],)))
    return out


def regressions(task) -> list[Finding]:
    """After the merge: an export run of the merge commit that failed or timed out, whoever ran it and whoever closes."""
    m = task.merge_in_effect()
    if m is None:
        return []
    merge = m["body"].get("merge_commit")
    since = task.entered("MERGED")
    return [Finding("REGRESSION", f"REGRESSION:{r['event_id'][:16]}",
                    f"an export run of the merge commit {str(merge)[:10]} failed (exit {r['body'].get('exit_code')}"
                    f"{', timed out' if r['body'].get('timed_out') else ''})", (r["event_id"],))
            for r in task.runs if r["seq"] > since and r["body"]["subject"].get("commit") == merge and is_export(r)
            and (r["body"].get("exit_code") not in (0, None) or r["body"].get("timed_out") is True)]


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
        failed = [a for a in b.get("attempts") or [] if not isinstance(a, dict) or a.get("conclusion") != "success"]
        if failed or b.get("conclusion") != "success":
            out.append(Finding("CI_FAILED", f"CI_FAILED:{b.get('run_id')}",
                               f"CI run {b.get('run_id')} of the candidate failed in {len(failed) or 1} attempt(s)",
                               (ev["event_id"],)))
    return out


DETECTORS = (oracle_changes, test_awareness, claims, ignored_failures, disagreements, causes, reviews, sessions, scope,
             ambiguity, ci_failures, regressions)


def findings(task, pending: dict[str, Any] | None = None) -> list[Finding]:
    out: list[Finding] = []
    for d in DETECTORS:
        out.extend(d(task, pending) if d is ignored_failures else d(task))
    return out


def disposal(task, f: Finding) -> dict[str, Any] | None:
    """The latest valid disposal of ``f`` (see the module docstring), or None."""
    seq = {e["event_id"]: e["seq"] for e in task.events}
    after = max((seq.get(e, -1) for e in f.events), default=-1)
    for d in reversed(task.disposals):
        if d["key"] != f.key or d["seq"] <= after:
            continue
        if d["principal"] == "owner":
            if task.is_verified(d["event_id"]):
                return d
        elif f.detector not in OWNER_ONLY and d["principal"] not in task.authors \
                and not task.may_hold(d["principal"], "implementer") and d["principal"] in task.holders():
            return d
    return None


def blocking(task, pending: dict[str, Any] | None = None) -> list[Finding]:
    """Findings that no allowed principal has validly disposed of."""
    return [f for f in findings(task, pending) if disposal(task, f) is None]
