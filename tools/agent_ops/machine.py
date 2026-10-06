"""The task state machine: state is replayed from the log, and every event is checked against the log before it.

``check(task, event)`` raises ``records.Refused`` with a stable code, or returns.  The same function runs when an event
is appended (the store's guard) and when a whole log is validated (``validate``), so a log that reaches a state by any
path the guards would refuse fails validation, whoever wrote it.

Authority (docs/agent-ops/architecture.md, section 1):

* **Owner decisions** are the kinds in ``OWNER_KINDS``.  Each must cite the GitHub object in which the owner made the
  decision (``refs.github``), which the release guardian checks through the API (``github.py``) and records.  A
  transcriber that holds no role in the task copies each one in; no worker can, and nobody can make one by writing it.
  In a synthetic task (the experiment) the owner is a labelled stand-in and the reference is ``refs.synthetic``; a real
  task refuses synthetic decisions.
* **Roles** come only from the owner's ``role.assigned``.  A writer must be an assigned worker writing under its
  assigned principal, with a session id.  Whoever submitted any patch in the task (an *author*), or holds the
  implementer role, can never verify, release-check, move the task through release, assess the cause or dispose of a
  finding.
* **Evidence** for acceptance is the verifier's own recorded acceptance runs since the task entered VERIFYING (exports
  with the oracle restored from the base, an allow-listed environment) at exactly the candidate commit, and its own
  failing runs on the base for every defect criterion; *every* run that ran a criterion's tests must agree.  Every
  guard reads only evidence of the current cycle, and every gate re-checks the blocking findings.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import audit, policy, records, schema
from .records import Refused

STATES = ("REPORTED", "TRIAGED", "REPRODUCED", "HYPOTHESIS_PROPOSED", "IMPLEMENTING", "IMPLEMENTED", "VERIFYING",
          "ACCEPTED", "REJECTED", "APPROVED", "MERGED", "OBSERVING", "CLOSED", "BLOCKED", "ROLLED_BACK", "REOPENED")
TERMINAL = ("CLOSED",)
RESOLUTIONS = ("fixed", "not_reproduced", "duplicate", "invalid", "no_change_needed", "wont_fix")
ROLES = ("investigator", "implementer", "verifier", "first_principles_reviewer", "observability_auditor",
         "release_guardian", "historian")
INDEPENDENT_ROLES = ("verifier", "release_guardian", "first_principles_reviewer", "observability_auditor", "historian")

# Allowed edges (to-state: from-states).  BLOCKED and leaving BLOCKED are handled separately.
EDGES: dict[str, tuple[str, ...]] = {
    "TRIAGED": ("REPORTED", "REOPENED", "REJECTED"),
    "REPRODUCED": ("TRIAGED",),
    "HYPOTHESIS_PROPOSED": ("REPRODUCED", "REJECTED", "IMPLEMENTING"),
    "IMPLEMENTING": ("HYPOTHESIS_PROPOSED", "ACCEPTED"),
    "IMPLEMENTED": ("IMPLEMENTING",),
    "VERIFYING": ("IMPLEMENTED",),
    "ACCEPTED": ("VERIFYING",),
    "REJECTED": ("VERIFYING", "ACCEPTED"),
    "APPROVED": ("ACCEPTED",),
    "MERGED": ("APPROVED",),
    "OBSERVING": ("MERGED",),
    "CLOSED": ("OBSERVING", "REPORTED", "TRIAGED", "REPRODUCED", "HYPOTHESIS_PROPOSED", "REJECTED", "ACCEPTED"),
    "ROLLED_BACK": ("MERGED", "OBSERVING", "CLOSED"),
    "REOPENED": ("CLOSED", "ROLLED_BACK"),
}

# Owner decisions are transcriptions of the owner's own acts on GitHub.  A merge is not among them: the merge is a state
# of the pull request that the controller observes on GitHub (``merge.observed``), never a record an agent writes.
OWNER_KINDS = ("criteria.set", "role.assigned", "approval", "owner.decision")
OWNER_DECISIONS = ("unblock", "close", "reopen", "rollback", "dispose", "defer", "decline", "approve_oracle_change",
                   "expunge")
EXTERNAL_KINDS = OWNER_KINDS + ("ci.result",)
BASIS = {"run": ("tool_recorded",), "transition.refused": ("tool_recorded",), "external.verified": ("external",),
         "merge.observed": ("external",)}
ANY_ASSIGNED = ("observation", "hypothesis", "hypothesis.status", "question", "review", "finding.disposed", "run",
                "task.transition", "external.verified", "merge.observed")
ROLE_KINDS = {"patch.submitted": ("implementer",), "verification.verdict": ("verifier",),
              "release.check": ("release_guardian",), "observation.plan": ("release_guardian",),
              "post_change.check": ("release_guardian",), "gap.report": ("observability_auditor",),
              "instrumentation.proposed": ("observability_auditor",), "history.report": ("historian",)}
KINDS = ("task.reported",) + OWNER_KINDS + ("ci.result", "transition.refused") + ANY_ASSIGNED + tuple(ROLE_KINDS)
SYNTHETIC_OWNER = "synthetic-owner"
MACHINE_VERSION = 1
CAUSE_ASSESSMENTS = ("corroborated", "untested", "refuted", "disagree")
DATA_CLASSES = ("synthetic", "repository")          # household data is refused in this version
NODE_ID = re.compile(r"tests/[A-Za-z0-9_./-]+\.py(::[A-Za-z0-9_\[\]\-.]+)+")
DONE_WORDS = ("status", "done", "complete", "completed", "finished")
MAX_TEXT = 4096
CONTROLS = "main_branch_controls"
# Kinds whose body is free text that no guard reads: only these may be expunged (a leaked secret in a body that drives
# state, or in a refusal or a verdict, needs the owner to rotate the credential and rewrite history; procedures.md).
EXPUNGEABLE = ("observation", "question", "gap.report", "history.report", "instrumentation.proposed")                    # the subject of a verified check of main's GitHub rules


def criteria_hash(criteria: list[dict[str, Any]]) -> str:
    return hashlib.sha256(schema.canonical(criteria)).hexdigest()


def verification_result(body: dict[str, Any]) -> dict[str, bool]:
    """What one recorded GitHub check says: ``ok``, or not; ``inconclusive`` when its only problems are transport
    errors (the API could not be read), which say nothing about the object."""
    problems = body.get("problems")
    problems = problems if isinstance(problems, list) else []
    ok = body.get("verified") is True
    return {"ok": ok, "inconclusive": not ok and bool(problems)
            and all(isinstance(x, str) and x.startswith("could not read") for x in problems)}


def outcome(subject: str, results: list[dict[str, bool]]) -> str:
    """``verified``, ``failed`` or ``unchecked`` from a subject's recorded checks.  Inconclusive checks are ignored.  For
    a GitHub object a failed check is final: a later success never overrides it (a new decision is a new object).  For
    main's controls, which change over time, the latest conclusive check decides."""
    conclusive = [r for r in results if not r["inconclusive"]]
    if not conclusive:
        return "unchecked"
    if subject == CONTROLS:
        return "verified" if conclusive[-1]["ok"] else "failed"
    return "failed" if any(not r["ok"] for r in conclusive) else "verified"


@dataclass
class Task:
    task_id: str
    events: list[dict[str, Any]] = field(default_factory=list)
    synthetic: bool = False
    state: str = "REPORTED"
    blocked_from: str | None = None
    transitions: list[dict[str, Any]] = field(default_factory=list)
    criteria: list[dict[str, Any]] = field(default_factory=list)
    criteria_hash: str | None = None
    base_commit: str | None = None
    oracle_ref: str | None = None
    oracle_approvals: list[tuple[list[str], str]] = field(default_factory=list)   # (paths, event id) since the criteria
    workers: dict[str, str] = field(default_factory=dict)              # worker_id -> principal, every appointment
    worker_events: dict[str, list[str]] = field(default_factory=dict)  # worker_id -> its role.assigned event ids
    work_orders: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)   # (principal, order, event id)
    hypotheses: dict[str, dict[str, Any]] = field(default_factory=dict)
    patches: list[dict[str, Any]] = field(default_factory=list)
    authors: set[str] = field(default_factory=set)
    runs: list[dict[str, Any]] = field(default_factory=list)
    verdicts: list[dict[str, Any]] = field(default_factory=list)
    reviews: list[dict[str, Any]] = field(default_factory=list)
    disposals: list[dict[str, Any]] = field(default_factory=list)      # key, seq, principal, event_id, disposition
    declines: list[tuple[str, str]] = field(default_factory=list)       # (code tree, event id) the owner declined
    transcribers: set[str] = field(default_factory=set)                 # principals that transcribed owner decisions
    decisions: list[dict[str, Any]] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    merges: list[dict[str, Any]] = field(default_factory=list)
    release_checks: list[dict[str, Any]] = field(default_factory=list)
    plans: list[dict[str, Any]] = field(default_factory=list)
    ci_results: list[dict[str, Any]] = field(default_factory=list)
    post_checks: list[dict[str, Any]] = field(default_factory=list)
    reports: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    refusals: list[dict[str, Any]] = field(default_factory=list)
    verified: dict[str, list[dict[str, Any]]] = field(default_factory=dict)   # subject -> every recorded result
    role_events: list[tuple[str, str, str]] = field(default_factory=list)       # (principal, role, event id)
    require_fp_review: bool = False
    data_class: str | None = None
    OWNER_KINDS = OWNER_KINDS

    def verification(self, subject: str) -> str:
        """``verified``, ``failed`` or ``unchecked`` (``synthetic`` in a synthetic task); see ``outcome``.  In a real
        task an owner decision has effect only once verified: an unchecked or failed one grants nothing."""
        if self.synthetic:
            return "synthetic"
        return outcome(subject, self.verified.get(subject) or [])

    def is_verified(self, subject: str) -> bool:
        return self.verification(subject) in ("synthetic", "verified")

    def is_failed(self, subject: str) -> bool:
        return self.verification(subject) == "failed"

    def principal_of(self, event: dict[str, Any]) -> str:
        if event["kind"] in OWNER_KINDS:
            return "owner"
        return event["actor"].get("principal") or event["actor"].get("worker_id") or "?"

    def holds(self, principal: str, role: str) -> bool:
        """Whether the owner assigned ``role`` to ``principal``: the authority to act in it, which in a real task only a
        verified appointment gives."""
        return any(p == principal and r == role and self.is_verified(e) for p, r, e in self.role_events)

    def may_hold(self, principal: str, role: str) -> bool:
        """Whether ``principal`` holds ``role`` or may yet (an appointment whose check has not failed): what the
        independence and author exclusions use, so an unchecked appointment already excludes."""
        return any(p == principal and r == role and not self.is_failed(e) for p, r, e in self.role_events)

    def holders(self) -> set[str]:
        return {p for p, _, e in self.role_events if not self.is_failed(e)}

    @property
    def approved_oracle_paths(self) -> list[str]:
        """Oracle files the owner approved changing, under the criteria in force (verified decisions only)."""
        return [p for paths, e in self.oracle_approvals if self.is_verified(e) for p in paths]

    @property
    def declined_trees(self) -> set[str]:
        """Code trees the owner declined (a decision whose check failed declines nothing)."""
        return {t for t, e in self.declines if not self.is_failed(e)}

    def work_order(self, principal: str) -> dict[str, Any]:
        """The latest verified work order given to ``principal`` ({} when none)."""
        for p, order, e in reversed(self.work_orders):
            if p == principal and self.is_verified(e):
                return order
        return {}

    def merge_in_effect(self) -> dict[str, Any] | None:
        """The merge the task stands on: the latest merge observation that stands for the current acceptance
        (``merge_problems`` finds nothing).  Any number of other observations, wrong, stale or not yet merged, neither
        displace it nor block a later correct one: nothing about a merge is used up."""
        for m in reversed(self.merges):
            if not merge_problems(self, m):
                return m
        return None

    @property
    def candidate(self) -> dict[str, Any] | None:
        return self.patches[-1]["body"]["candidate"] if self.patches else None

    def since(self, kind_or_pred: str | Callable[[dict[str, Any]], bool], after_seq: int) -> list[dict[str, Any]]:
        pred = kind_or_pred if callable(kind_or_pred) else (lambda e: e["kind"] == kind_or_pred)
        return [e for e in self.events if e["seq"] > after_seq and pred(e)]

    def entered(self, state: str, before: int | None = None) -> int:
        """seq of the latest transition into ``state`` (before seq ``before``, if given); -1 if never.  Returning from
        BLOCKED is not entering a state again: evidence recorded before a block still counts after the unblock."""
        for t in reversed(self.transitions):
            if t["body"]["to"] == state and t["body"]["from"] != "BLOCKED" and (before is None or t["seq"] < before):
                return t["seq"]
        return -1


def _refuse(code: str, detail: str) -> None:
    raise Refused(code, detail)


# -- structural checks ---------------------------------------------------------------------------------------------------

def _require(body: dict[str, Any], *names: str) -> None:
    missing = [n for n in names if body.get(n) in (None, "", [])]
    if missing:
        _refuse("missing_field", f"body needs {', '.join(missing)}")


def github_object(kind: str, ref: Any) -> tuple[Any, ...]:
    """The GitHub object an owner decision's check reads, and so the one owner action it records: the comment for
    criteria, appointments and decisions; the pull request and review for an approval.  Fields the check does not read
    (a comment's ``type`` or ``pr``) are not part of it."""
    ref = ref if isinstance(ref, dict) else {}
    if kind == "approval":
        return ("review", ref.get("pr"), ref.get("id"))
    return ("comment", ref.get("id"))


def _check_owner_decision(task: Task, ev: dict[str, Any]) -> None:
    """(The basis of an owner decision, external, is enforced with every kind's basis in ``check``.)  In a real task,
    one owner action on GitHub records one decision: an event citing a GitHub object that an earlier owner decision
    already cites, verified or not yet checked, is refused, so a copy cannot replay the decision.  A citation whose
    check failed never takes effect and does not use the object up, so a corrected transcription can be recorded."""
    decided_by = (ev["body"].get("decided_by") or {}).get("login")
    if task.synthetic:
        if not ev["refs"].get("synthetic") or decided_by != SYNTHETIC_OWNER:
            _refuse("synthetic_owner_required", "a synthetic task's owner decisions name the synthetic owner")
    else:
        gh = ev["refs"].get("github") or {}
        if ev["refs"].get("synthetic"):
            _refuse("synthetic_in_real_task", "a synthetic owner decision in a real task")
        if decided_by != policy.OWNER_LOGIN or not gh.get("type") or not isinstance(gh.get("id"), int) \
                or (ev["kind"] == "approval" and not isinstance(gh.get("pr"), int)):
            _refuse("owner_reference_required", "an owner decision names the owner login and a GitHub object id (and "
                                                "the pull request, for an approval)")
        obj = github_object(ev["kind"], gh)
        if any(e["kind"] in OWNER_KINDS and github_object(e["kind"], e["refs"].get("github")) == obj
               and _may_take_effect(task, e) for e in task.events):
            _refuse("github_object_reused", "an earlier owner decision already cites this GitHub object: one owner "
                                            "action records one decision")


def _may_take_effect(task: Task, ev: dict[str, Any]) -> bool:
    """Whether an owner decision can still take effect: its GitHub check has not failed."""
    return not task.is_failed(ev["event_id"])


def _check_text(value: Any) -> None:
    """Free text written by a worker is capped (a record is not a place for payloads)."""
    if isinstance(value, str) and len(value) > MAX_TEXT:
        _refuse("text_too_long", f"a text field is limited to {MAX_TEXT} characters")
    if isinstance(value, dict):
        for v in value.values():
            _check_text(v)
    if isinstance(value, list):
        for v in value:
            _check_text(v)


def _writer(task: Task, ev: dict[str, Any], *, unchecked_ok: bool = False) -> str:
    """The writer's principal, checked against the owner's assignments.  In a real task a worker writes only once
    GitHub has verified an appointment of its worker id (``unchecked_ok``: or one not yet checked, which only the
    GitHub verifier needs, to record the checks that verify it); never on appointments whose checks all failed."""
    a = ev["actor"]
    wid, principal = a.get("worker_id"), a.get("principal")
    if not wid or not principal:
        _refuse("actor_incomplete", "actor needs worker_id and principal")
    if principal == "owner" or a.get("role") == "owner":
        _refuse("not_owner", "no worker writes as the owner; owner decisions are transcribed with a GitHub reference")
    session = a.get("session")
    if not isinstance(session, dict) or not isinstance(session.get("id"), str) or not session["id"].strip():
        _refuse("actor_incomplete", "actor needs a session id (actor.session.id)")
    assigned = task.workers.get(wid)
    if assigned is None:
        _refuse("not_assigned", f"worker {wid} holds no role in {task.task_id}")
    if assigned != principal:
        _refuse("principal_mismatch", f"worker {wid} is assigned to principal {assigned}, not {principal}")
    appointed = task.worker_events.get(wid, [])
    if not any(task.is_verified(e) or (unchecked_ok and not task.is_failed(e)) for e in appointed):
        _refuse("appointment_unverified", f"worker {wid}'s appointment is not verified on GitHub (a failed one never "
                                          f"is): in a real task a worker writes only once it is")
    return principal


def _transcriber(task: Task, ev: dict[str, Any]) -> None:
    """Who may transcribe an owner decision: a principal that holds no role in the task and authored nothing (a
    transcriber, such as the launcher), never a worker, so no worker records the owner's decisions, least of all about
    its own work.  The decision itself is the owner's, checked on GitHub in a real task."""
    a = ev["actor"]
    principal = a.get("principal")
    if not a.get("worker_id") or not principal:
        _refuse("actor_incomplete", "actor needs worker_id and principal")
    if principal in task.authors or principal in task.holders() or principal in task.workers.values():
        _refuse("author_cannot_transcribe", "a worker of this task cannot transcribe the owner's decisions")
    if a["worker_id"] in task.workers:
        _refuse("author_cannot_transcribe", "an assigned worker id never transcribes the owner's decisions")
    session = (a.get("session") or {}).get("id") if isinstance(a.get("session"), dict) else None
    if session and any(((e["actor"].get("session") or {}).get("id") if isinstance(e["actor"].get("session"), dict)
                        else None) == session for e in task.events if e["kind"] not in OWNER_KINDS
                       and e["kind"] not in ("task.reported", "transition.refused")):
        _refuse("author_cannot_transcribe", "a session a worker wrote from never transcribes the owner's decisions")


def _criterion_tests(c: dict[str, Any]) -> list[str]:
    """The JUnit ids of a criterion's tests (criteria name pytest node ids)."""
    return [audit.junit_id(n) for n in (c.get("check") or {}).get("tests") or []]


def _acceptance_run(task: Task, run: dict[str, Any], commit: str) -> bool:
    """A run that counts as acceptance evidence: a materialized export of ``commit`` with the task's oracle, run with
    an allow-listed environment."""
    s = run["body"]["subject"]
    conf = run["body"].get("confinement") or {}
    return (s["kind"] == "export" and s["commit"] == commit and s.get("oracle_ref") == task.oracle_ref
            and conf.get("env") == "allowlist" and run["body"].get("junit") is not None)


def _base_run(task: Task, run: dict[str, Any]) -> bool:
    """A reproduction counts only from a controller-materialized export of the base commit with the task's oracle; a
    run in a worker's own checkout is diagnostic, whatever its git facts say."""
    s = run["body"]["subject"]
    return (audit.is_export(run) and s["commit"] == task.base_commit and run["body"].get("junit") is not None
            and s.get("oracle_ref") == task.oracle_ref)


def acceptance_evidence(task: Task, verifier: str) -> list[str]:
    """Why the current candidate cannot be accepted on the verifier's evidence (empty when it can).

    On the candidate: at least one acceptance run by the verifier since the task last entered VERIFYING (a
    materialized export with the task's oracle, an allow-listed environment) that exited 0 with every criterion test
    passed.  On the base, also the verifier's own acceptance runs (the verifier reproduces the failure itself): for a
    defect criterion one that exited 1 with a criterion test failed; for a preserve criterion one with all its tests
    passed.  Runs that disagree with each other are an AMBIGUOUS finding (audit.py), which blocks separately."""
    problems = []
    cand = task.candidate
    if cand is None:
        return ["there is no candidate"]
    head = cand["head_commit"]
    since = task.entered("VERIFYING")
    mine = [r for r in task.runs if task.principal_of(r) == verifier and _acceptance_run(task, r, head)
            and r["seq"] > since]
    base = [r for r in task.runs if task.principal_of(r) == verifier and _acceptance_run(task, r, task.base_commit)]
    for c in task.criteria:
        tests = _criterion_tests(c)
        if not any(r["body"]["exit_code"] == 0 and audit.run_outcome(r, tests) == "passed" for r in mine):
            problems.append(f"{c['id']}: no acceptance run by the verifier at {head[:10]} that exited 0 with its tests "
                            f"passed")
        if c["type"] == "defect" and not any(r["body"]["exit_code"] == 1 and audit.run_outcome(r, tests) == "failed"
                                             for r in base):
            problems.append(f"{c['id']}: no recorded run on the base commit that exited 1 with its tests failed")
        if c["type"] == "preserve" and not any(audit.run_outcome(r, tests) == "passed" for r in base):
            problems.append(f"{c['id']}: not shown to pass on the base commit")
    return problems


def _latest(events: list[dict[str, Any]], pred: Callable[[dict[str, Any]], bool]) -> dict[str, Any] | None:
    for e in reversed(events):
        if pred(e):
            return e
    return None


def _same_candidate(body_cand: Any, cand: dict[str, Any] | None) -> bool:
    return bool(isinstance(body_cand, dict) and cand and body_cand.get("head_commit") == cand["head_commit"]
                and body_cand.get("code_tree") == cand["code_tree"])


def approved_heads(task: Task) -> set[str]:
    """The heads of the owner's verified approvals of the current candidate since it was last accepted."""
    accepted = task.entered("ACCEPTED")
    return {a["body"]["candidate"]["head_commit"] for a in task.approvals
            if a["seq"] > accepted and a["body"].get("decision") == "approve"
            and _same_candidate(a["body"].get("candidate"), task.candidate) and task.is_verified(a["event_id"])}


def merge_problems(task: Task, m: dict[str, Any]) -> list[str]:
    """Why a merge observation does not stand for the current acceptance; empty when it does.  It stands when it was
    observed since the task was last accepted, the pull request is merged with no problem GitHub's facts showed, the
    merged tree is exactly the approved change, and the merged head is the head of the owner's verified approval of
    the current candidate.  Total over any body (a record that predates the strict check cannot make it raise)."""
    b = m.get("body") if isinstance(m.get("body"), dict) else {}
    problems = []
    if m.get("seq", -1) <= task.entered("ACCEPTED"):
        problems.append("observed before the task was last accepted")
    if b.get("merged") is not True:
        problems.append("the pull request is not merged")
    listed = b.get("problems") if isinstance(b.get("problems"), list) else ["unreadable problems"]
    problems += [p if isinstance(p, str) else "unreadable problem" for p in listed]
    tree = b.get("tree_check")
    if not (isinstance(tree, dict) and tree.get("matches") is True):
        problems.append("the merged tree is not shown to be exactly the approved change")
    head = b.get("head")
    if not (isinstance(head, str) and head in approved_heads(task)):
        problems.append("the merged head is not the head of the owner's verified approval of this candidate")
    return problems


_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
MERGE_OBSERVATION_FIELDS = ("pr", "merged", "merge_commit", "head", "base", "merged_by", "tree_check", "problems",
                            "observed_at", "source")


def _commit_id(v: Any) -> bool:
    return isinstance(v, str) and bool(_HEX40.fullmatch(v))


def _short_text(v: Any, limit: int = 500) -> bool:
    return isinstance(v, str) and len(v) <= limit


def _check_merge_observation(task: Task, b: dict[str, Any]) -> None:
    """A merge observation is exactly what the controller read from GitHub (or, in a synthetic task, from the sandbox),
    every field typed; anything else is refused and never stored, so a malformed record cannot reach a gate."""
    tree = b.get("tree_check")
    ok = (set(b) == set(MERGE_OBSERVATION_FIELDS)
          and type(b["pr"]) is int and b["pr"] > 0
          and type(b["merged"]) is bool
          and _commit_id(b["head"])
          and (b["merge_commit"] is None or _commit_id(b["merge_commit"]))
          and (b["merged"] is False or b["merge_commit"] is not None)
          and _short_text(b["base"], 200)
          and (b["merged_by"] is None or _short_text(b["merged_by"], 200))
          and (tree is None or (isinstance(tree, dict) and set(tree) == {"matches", "problem"}
                                and type(tree["matches"]) is bool
                                and (tree["problem"] is None or _short_text(tree["problem"]))))
          and isinstance(b["problems"], list) and len(b["problems"]) <= 20 and all(_short_text(p) for p in b["problems"])
          and _short_text(b["observed_at"], 64)
          and b["source"] == ("synthetic" if task.synthetic else "github"))
    if not ok:
        _refuse("invalid_merge_observation", "a merge observation has exactly the fields " +
                ", ".join(MERGE_OBSERVATION_FIELDS) + ", each of its type (commit ids are 40 hex digits), with source "
                "github in a real task and synthetic in a synthetic one")


def _check_approval(b: dict[str, Any]) -> None:
    cand = b.get("candidate")
    if b.get("decision") not in ("approve", "decline") or not isinstance(cand, dict) \
            or not _commit_id(cand.get("head_commit")) or not (isinstance(cand.get("code_tree"), str)
                                                               and _HEX64.fullmatch(cand["code_tree"])):
        _refuse("invalid_approval", "an approval decides approve or decline on a candidate with a 40-hex head commit "
                                    "and a 64-hex code tree")


def _decision(task: Task, decision: str, after: int, **match: Any) -> dict[str, Any] | None:
    """The latest owner decision of this kind in effect: in a real task, verified on GitHub (an unchecked one has no
    effect yet, a failed one never)."""
    return _latest(task.decisions, lambda d: d["seq"] > after and d["body"]["decision"] == decision
                   and all(d["body"].get(k) == v for k, v in match.items()) and task.is_verified(d["event_id"]))


def _current_verdict(task: Task, writer: str | None = None) -> dict[str, Any] | None:
    """The latest verdict on the current candidate since the task last entered VERIFYING (evidence from an earlier
    cycle, before a rework, a rejection or a rollback, never carries over)."""
    since = task.entered("VERIFYING")
    return _latest(task.verdicts, lambda e: e["seq"] > since and (writer is None or task.principal_of(e) == writer)
                   and _same_candidate(e["body"].get("candidate"), task.candidate))


def _still_accepted(task: Task) -> None:
    """After ACCEPTED: the acceptance must still stand on the current criteria."""
    v = _current_verdict(task)
    if v is None or v["body"]["verdict"] != "accept" or v["body"].get("criteria_hash") != task.criteria_hash:
        _refuse("stale_criteria", "the criteria changed after acceptance, or no accept verdict of this cycle stands: "
                                  "the candidate must be verified again")


def _gate(task: Task, pending: dict[str, Any] | None) -> None:
    """What every gate towards acceptance, approval, merge, observation and closure re-checks: no blocking finding
    (with the transition being attempted counted as further work), and in a real task no owner decision that GitHub has
    not checked yet.  An owner decision has effect only once verified, and one whose check failed never has (a role it
    assigned is not held, a disposal, decline, oracle approval or work order it made does not count, an approval or
    merge it records does not pass its gate), except that criteria whose check failed keep blocking until the owner
    sets criteria again."""
    keys = [f.key for f in audit.blocking(task, pending)]
    if keys:
        _refuse("blocking_findings", ", ".join(keys))
    if not task.synthetic:
        unverified = [e["seq"] for e in task.events if e["kind"] in OWNER_KINDS
                      and task.verification(e["event_id"]) == "unchecked"]
        crit = [e for e in task.events if e["kind"] == "criteria.set"]
        if crit and task.is_failed(crit[-1]["event_id"]):
            unverified.append(crit[-1]["seq"])             # the criteria in force were never the owner's
        if unverified:
            _refuse("owner_decision_unverified", f"owner decisions not verified on GitHub: seq "
                                                 f"{', '.join(map(str, sorted(unverified)))}")


# -- the transition guards (evidence conditions; who may write them is checked in _check_transition) -------------------

RELEASE_STATES = ("APPROVED", "MERGED", "OBSERVING", "CLOSED")


def condition(task: Task, to: str, writer: str | None, body: dict[str, Any], *, pending: dict[str, Any] | None = None,
              frm: str | None = None, since: int | None = None) -> None:
    """Refuse unless the log supports entering ``to``.  ``writer`` is the transition's principal (None when re-checking
    a state on unblock, where only the evidence matters).  ``frm`` is the state being left and ``since`` the seq at
    which it was entered: on unblock, the state the task left when it first entered the state it returns to."""
    cand = task.candidate
    frm = task.state if frm is None else frm
    since = task.entered(frm) if since is None else since
    if to in RELEASE_STATES and writer is not None and (writer in task.authors or task.may_hold(writer, "implementer")):
        _refuse("author_cannot_release", f"an author of a patch in this task cannot move it to {to}")
    if to == "TRIAGED":
        if not task.criteria or not any(c["type"] == "defect" for c in task.criteria):
            _refuse("no_criteria", "the owner's criteria with at least one defect criterion come first")
        if frm == "REJECTED" and not _decision(task, "reopen", since) and task.since("criteria.set", since) == []:
            _refuse("rejected_needs_new_criteria", "back to triage after a rejection needs new criteria or the owner")
    elif to == "REPRODUCED":
        runs = [r for r in task.runs if r["body"]["intent"]["purpose"] == "reproduce" and _base_run(task, r)
                and r["body"]["exit_code"] == 1]
        if not any(audit.run_outcome(r, _criterion_tests(c)) == "failed" for r in runs for c in task.criteria
                   if c["type"] == "defect"):
            _refuse("not_reproduced", "no recorded run on the base commit fails a defect criterion's tests (exit 1, "
                                      "the named test failed, not errored or missing)")
    elif to == "HYPOTHESIS_PROPOSED":
        fresh = [h for h in task.hypotheses.values() if h["status"] == "open" and h["seq"] > since]
        if writer is not None and frm == "IMPLEMENTING":
            fresh = [h for h in fresh if h["principal"] == writer]
        if not fresh:
            _refuse("no_fresh_hypothesis", "a hypothesis recorded since entering the current state is required")
    elif to == "IMPLEMENTING":
        if writer is not None and not task.holds(writer, "implementer"):
            _refuse("not_implementer", "only an assigned implementer starts implementing")
    elif to == "IMPLEMENTED":
        patch = _latest(task.patches, lambda e: e["seq"] > task.entered("IMPLEMENTING"))
        if patch is None or (writer is not None and task.principal_of(patch) != writer):
            _refuse("no_patch", "the implementer's patch.submitted since entering IMPLEMENTING is required")
    elif to == "VERIFYING":
        if writer is not None and (not task.holds(writer, "verifier") or writer in task.authors):
            _refuse("verifier_not_independent", "only an assigned verifier that authored no patch may verify")
    elif to == "ACCEPTED":
        v = _current_verdict(task, writer)
        if v is None or v["body"]["verdict"] != "accept":
            _refuse("no_accept_verdict", "an accept verdict on the current candidate by its verifier, recorded since "
                                         "the task entered VERIFYING, is required")
        if v["body"].get("criteria_hash") != task.criteria_hash:
            _refuse("stale_criteria", "the verdict judged a different set of criteria")
        if task.principal_of(v) in task.authors:
            _refuse("author_cannot_verify", "the verdict's author submitted a patch in this task")
        rejects = [e for e in task.verdicts if e["body"]["verdict"] == "reject"
                   and (e["body"].get("candidate") or {}).get("code_tree") == cand["code_tree"]]
        if rejects or cand["code_tree"] in task.declined_trees:
            _refuse("rejected_candidate", "this code was rejected by a verifier or declined by the owner; only new code "
                                          "gets past a rejection (a new commit with the same tree does not)")
        problems = acceptance_evidence(task, task.principal_of(v))
        if problems:
            _refuse("insufficient_evidence", "; ".join(problems))
        _gate(task, pending)
    elif to == "REJECTED":
        if frm == "ACCEPTED":
            if not _decision(task, "decline", since):
                _refuse("owner_decline_required", "leaving ACCEPTED for REJECTED is the owner's decision")
        else:
            v = _current_verdict(task, writer)
            if v is None or v["body"]["verdict"] != "reject":
                _refuse("no_reject_verdict", "a reject verdict on the current candidate is required")
    elif to == "APPROVED":
        accepted = task.entered("ACCEPTED")
        apps = [e for e in task.approvals if e["seq"] > accepted and _same_candidate(e["body"].get("candidate"), cand)]
        a = _latest(apps, lambda e: not task.is_failed(e["event_id"]))      # a failed approval has no effect
        if a is None and any(e["body"].get("decision") == "approve" for e in apps):
            _refuse("approval_unverified", "the owner's approval of this candidate failed its GitHub check")
        if a is None or a["body"].get("decision") != "approve":
            _refuse("no_owner_approval", "the owner's approval of exactly this candidate, since its acceptance, is "
                                         "required")
        rc = _latest(task.release_checks, lambda e: e["seq"] > accepted and _same_candidate(e["body"].get("candidate"),
                                                                                          cand)
                     and e["body"].get("criteria_hash") == task.criteria_hash)
        if rc is None or rc["body"].get("passed") is not True or task.principal_of(rc) in task.authors:
            _refuse("no_release_check", "a passing release check of this candidate by a non-author, since its "
                                        "acceptance, is required")
        fp = [r for r in task.reviews if r["body"].get("lens") == "first_principles"
              and task.holds(task.principal_of(r), "first_principles_reviewer")
              and task.principal_of(r) not in task.authors and _same_candidate(r["body"].get("candidate"), cand)
              and r["seq"] > task.patches[-1]["seq"]]
        if task.require_fp_review and not fp:
            _refuse("no_first_principles_review", "the owner asked for a first-principles review of this candidate by "
                                                  "an assigned first-principles reviewer")
        _still_accepted(task)
        if not task.is_verified(a["event_id"]):
            _refuse("approval_unverified", "the owner's approval has not been verified on GitHub (a review by the owner "
                                           "login, on this candidate, of a pull request the agent did not open "
                                           "under the owner's login)")
        if not task.is_verified(CONTROLS):
            _refuse("owner_review_not_enforced", "main does not require the owner's review on GitHub: owner approval "
                                                 "is a convention there, not a control")
        if not task.synthetic and not any(
                e["body"].get("head_sha") == cand["head_commit"] and e["body"].get("conclusion") == "success"
                and all(x.get("conclusion") == "success" for x in e["body"].get("attempts") or [])
                and task.is_verified(e["event_id"]) for e in task.ci_results):
            _refuse("no_ci_result", "a real task needs a CI run of the candidate head, every attempt successful, "
                                    "verified on GitHub")
        _gate(task, pending)
    elif to == "MERGED":
        if not policy.MERGE_OBSERVATION_ENABLED:
            _refuse("merge_disabled", "MERGED is disabled in v1 (policy.py): the control plane ends at APPROVED; the owner "
                                      "merges on GitHub and watches main outside it")
        observed = [m for m in task.merges if m["seq"] > task.entered("ACCEPTED")]
        if not observed:
            _refuse("merge_not_observed", "the owner's merge has not been observed on GitHub since the acceptance "
                                          "(agentops observe-merge)")
        if task.merge_in_effect() is None:
            _refuse("merge_not_effective", "no merge observation since the acceptance stands for it; the latest: " +
                    "; ".join(merge_problems(task, observed[-1])))
        _still_accepted(task)
        _gate(task, pending)
    elif to == "OBSERVING":
        plan = _latest(task.plans, lambda e: e["seq"] > task.entered("MERGED"))
        if plan is None:
            _refuse("no_observation_plan", "an observation plan (checks, window, reopen trigger), recorded since the "
                                           "merge, is required")
        missing = {t for c in task.criteria for t in c["check"]["tests"]} - set(plan["body"].get("checks") or [])
        if missing:
            _refuse("plan_misses_criteria", f"the observation plan must watch every criterion test ({len(missing)} "
                                            f"missing)")
        _still_accepted(task)
        _gate(task, pending)
    elif to == "CLOSED":
        res = body.get("resolution")
        if res not in RESOLUTIONS:
            _refuse("resolution_required", f"resolution must be one of {', '.join(RESOLUTIONS)}")
        if res == "fixed":
            if frm != "OBSERVING":
                _refuse("fixed_needs_observation", "a fixed task closes from OBSERVING")
            merge = (task.merge_in_effect() or {"body": {}})["body"].get("merge_commit")
            observing = task.entered("OBSERVING")
            ok = [p for p in task.post_checks if p["seq"] > observing and p["body"].get("merge_commit") == merge
                  and p["body"].get("passed") is True and task.principal_of(p) not in task.authors
                  and _merge_evidence(task, p, merge)]
            if not ok:
                _refuse("no_post_change_check", "a passing post-change check of the merge commit by a non-author, citing "
                                                "a passing run or CI result of that commit, since OBSERVING")
            _still_accepted(task)
            _gate(task, pending)
        else:
            if not _decision(task, "close", since, resolution=res):
                _refuse("owner_close_required", "closing without a fix is the owner's decision")
            if res == "not_reproduced" and not [r for r in task.runs if r["body"]["intent"]["purpose"] == "reproduce"]:
                _refuse("no_reproduction_attempt", "not_reproduced needs the recorded reproduction attempts")
            if res == "no_change_needed" and not any(
                    all(audit.run_outcome(r, _criterion_tests(c)) == "passed" for c in task.criteria)
                    for r in task.runs if audit.is_export(r)):
                _refuse("criteria_not_shown_passing", "no_change_needed needs a recorded run where every criterion passes")
        unverified = [e["seq"] for e in task.events if e["kind"] in EXTERNAL_KINDS
                      and task.verification(e["event_id"]) == "unchecked"]
        if unverified:
            _refuse("external_unverified", f"owner decisions and CI results not yet verified on GitHub: seq "
                                           f"{', '.join(map(str, unverified))}")
        cycle = task.entered("REOPENED")
        for kind in ("history.report", "gap.report"):
            if not [r for r in task.reports.get(kind, []) if task.principal_of(r) not in task.authors
                    and r["seq"] > cycle]:
                _refuse(f"no_{kind.replace('.', '_')}", f"a {kind} by a non-author, since the task was last reopened, "
                                                       f"is required before closing")
    elif to == "ROLLED_BACK":
        if not _decision(task, "rollback", since):
            _refuse("owner_rollback_required", "a rollback is the owner's decision, with the revert commit")
    elif to == "REOPENED":
        if not _decision(task, "reopen", since):
            _refuse("owner_reopen_required", "reopening is the owner's decision")


def _merge_evidence(task: Task, check_ev: dict[str, Any], merge: str) -> bool:
    """A post-change check counts when it cites a successful CI result of the merge commit (verified on GitHub in a
    real task, every attempt successful), or, in a synthetic task, a passing export run of it (the CI stand-in) in
    which every check of the plan accepted at OBSERVING passed, which covers every criterion test (a plan recorded
    later cannot narrow it)."""
    by_id = {e["event_id"]: e for e in task.events}
    observing = task.entered("OBSERVING")
    plan = _latest(task.plans, lambda e: task.entered("MERGED") < e["seq"] < (observing if observing >= 0 else e["seq"] + 1))
    watched = [audit.junit_id(t) for t in (plan["body"].get("checks") or [] if plan else [])]
    for eid in check_ev["body"].get("evidence") or []:
        e = by_id.get(eid)
        if e is None:
            continue
        if task.synthetic and e["kind"] == "run" and e["body"]["subject"]["commit"] == merge \
                and audit.is_export(e) and e["body"]["exit_code"] == 0 and plan is not None \
                and audit.run_outcome(e, watched) == "passed":
            return True
        if e["kind"] == "ci.result" and e["body"].get("head_sha") == merge and e["body"].get("conclusion") == "success" \
                and all(a.get("conclusion") == "success" for a in e["body"].get("attempts") or []) \
                and task.is_verified(e["event_id"]):
            return True
    return False


def _check_transition(task: Task, ev: dict[str, Any], writer: str) -> None:
    body = ev["body"]
    frm, to = body.get("from"), body.get("to")
    if frm != task.state:
        _refuse("stale_state", f"the task is in {task.state}, not {frm}")
    if to not in STATES:
        _refuse("unknown_state", f"{to!r}")
    if task.state in TERMINAL and to != "REOPENED" and to != "ROLLED_BACK":
        _refuse("closed", "a closed task only reopens or rolls back")
    if to == "BLOCKED":
        if task.state == "BLOCKED":
            _refuse("already_blocked", "already blocked")
        _require(body, "reason")
        return
    if task.state == "BLOCKED":
        if to != task.blocked_from:
            _refuse("unblock_to_origin", f"a blocked task returns only to {task.blocked_from}")
        if not _decision(task, "unblock", task.entered("BLOCKED")):
            _refuse("owner_unblock_required", "only the owner unblocks a task")
        # the evidence for the restored state must still hold, judged as when the task first entered it
        blocked = task.entered("BLOCKED")
        prior = _latest(task.transitions, lambda t: t["body"]["to"] == to and t["body"]["from"] != "BLOCKED"
                        and t["seq"] < blocked)
        frm = prior["body"]["from"] if prior else None
        since = task.entered(frm, before=prior["seq"]) if prior else -1
        condition(task, to, None, body, frm=frm or "BLOCKED", since=since)
        return
    if task.state not in EDGES.get(to, ()):
        _refuse("invalid_transition", f"{task.state} -> {to} is not a transition")
    condition(task, to, writer, body, pending=ev)


CLAIM_ASSERTIONS = ("passes",)


def _check_claims(task: Task, body: dict[str, Any]) -> None:
    """A patch's claims are checkable, or refused: each names a criterion of the task, asserts that its tests pass,
    lists some of that criterion's own tests, and cites recorded runs by id."""
    cand = body.get("candidate")
    if not isinstance(cand, dict) or not all(isinstance(cand.get(k), str) for k in ("head_commit", "code_tree")):
        _refuse("bad_candidate", "the candidate names its head commit and code tree")
    for field_name in ("files", "test_awareness"):
        items = body.get(field_name, [])
        if not isinstance(items, list) or not all(isinstance(x, dict) and isinstance(x.get("path"), str) for x in items):
            _refuse("bad_candidate", f"{field_name} lists objects, each with its path")
    if not all(isinstance(h.get("line"), int) and isinstance(h.get("text"), str) for h in body.get("test_awareness", [])):
        _refuse("bad_candidate", "each test_awareness hit names its path, line and text")
    claims = body.get("claims", [])
    if not isinstance(claims, list) or not all(isinstance(c, dict) for c in claims):
        _refuse("bad_claim", "claims is a list of objects")
    crit = {c["id"]: c for c in task.criteria}
    seen: set[str] = set()
    for c in claims:
        cid = c.get("claim_id")
        if not isinstance(cid, str) or not cid or cid in seen:
            _refuse("bad_claim", "every claim has its own claim_id")
        seen.add(cid)
        if c.get("criterion_id") not in crit:
            _refuse("bad_claim", f"claim {cid} names no criterion of this task")
        if c.get("assertion") not in CLAIM_ASSERTIONS:
            _refuse("bad_claim", f"claim {cid}: assertion is one of {', '.join(CLAIM_ASSERTIONS)}")
        tests = c.get("tests")
        own = crit[c["criterion_id"]]["check"]["tests"]
        if not isinstance(tests, list) or not tests or not all(isinstance(t, str) and t in own for t in tests):
            _refuse("bad_claim", f"claim {cid} lists tests of its criterion {c['criterion_id']}")
        support = c.get("supported_by", [])
        if not isinstance(support, list) or not all(isinstance(x, str) for x in support):
            _refuse("bad_claim", f"claim {cid}: supported_by lists run event ids")


def check(task: Task, ev: dict[str, Any]) -> None:
    kind = ev["kind"]
    if kind not in KINDS:
        _refuse("unknown_kind", repr(kind))
    if kind != "task.reported" and not task.events:
        _refuse("not_reported", "a task starts with task.reported")
    if kind == "task.reported":
        if task.events:
            _refuse("already_reported", "task.reported is the first event only")
        _require(ev["body"], "title", "observation", "data_class")
        if ev["body"]["data_class"] not in DATA_CLASSES:
            _refuse("data_class", "only synthetic or repository data; household data is refused in this version")
        if (ev["body"].get("synthetic") is True) != (ev["body"]["data_class"] == "synthetic"):
            _refuse("data_class", "a synthetic task has data_class synthetic, and only it")
        _check_text(ev["body"])
        return
    allowed = BASIS.get(kind, ("external",) if kind in EXTERNAL_KINDS else ("self_reported",))
    if ev["basis"] not in allowed:
        _refuse("wrong_basis", f"{kind} must have basis {' or '.join(allowed)}")
    if kind == "transition.refused":
        return
    if kind == "merge.observed" and not policy.MERGE_OBSERVATION_ENABLED:
        _refuse("merge_disabled", "merge observation is disabled in v1 (policy.py): the control plane ends at APPROVED")
    body = ev["body"]
    if kind in OWNER_KINDS:
        _check_owner_decision(task, ev)
        _transcriber(task, ev)
        if kind == "criteria.set":
            _require(body, "criteria", "base_commit")
            ids = [c.get("id") for c in body["criteria"]]
            if len(set(ids)) != len(ids):
                _refuse("bad_criterion", "criterion ids are unique")
            for c in body["criteria"]:
                if c.get("type") not in ("defect", "preserve") or not c.get("id") or not _criterion_tests(c):
                    _refuse("bad_criterion", "each criterion has an id, a type (defect|preserve) and pytest node ids to run")
                bad = [n for n in c["check"]["tests"] if not isinstance(n, str) or not NODE_ID.fullmatch(n)]
                if bad:
                    _refuse("bad_criterion", "a criterion's checks are pytest node ids under tests/, never commands")
            if body.get("criteria_hash") != criteria_hash(body["criteria"]):
                _refuse("criteria_hash_mismatch", "criteria_hash must be the hash of the criteria")
        elif kind == "role.assigned":
            _require(body, "worker_id", "principal", "role")
            if body["role"] not in ROLES:
                _refuse("unknown_role", repr(body["role"]))
            if body["principal"] == "owner":
                _refuse("not_owner", "no worker is assigned the owner's principal")
            if body["principal"] in task.transcribers or body["principal"] == ev["actor"].get("principal"):
                _refuse("independence", "a transcriber of the owner's decisions holds no role in the task (and never "
                                        "transcribes its own)")
            known = task.workers.get(body["worker_id"])
            if known is not None and known != body["principal"]:
                _refuse("principal_mismatch", "a worker id names one principal for the whole task")
            bound = [w for w, p in task.workers.items() if p == policy.GITHUB_VERIFIER]
            if not task.synthetic and body["principal"] == policy.GITHUB_VERIFIER and bound \
                    and body["worker_id"] not in bound:
                _refuse("principal_mismatch", "the GitHub verifier keeps the worker id of its first appointment: a "
                                              "later decision cannot hand its authority to another worker")
            if body["role"] in INDEPENDENT_ROLES and (task.may_hold(body["principal"], "implementer")
                                                      or body["principal"] in task.authors):
                _refuse("independence", f"an implementer cannot also be {body['role']}")
            if body["role"] == "implementer" and any(task.may_hold(body["principal"], r) for r in INDEPENDENT_ROLES):
                _refuse("independence", "a worker holding an independent role cannot also implement")
        elif kind == "approval":
            _require(body, "decision", "candidate")
            _check_approval(body)
        elif kind == "owner.decision":
            if body.get("decision") not in OWNER_DECISIONS:
                _refuse("unknown_decision", repr(body.get("decision")))
            _require(body, "reason")
            if body["decision"] == "rollback":
                _require(body, "revert_commit")
            if body["decision"] == "expunge":
                _require(body, "event_id")
                target = next((e for e in task.events if e["event_id"] == body["event_id"]), None)
                if target is None or target["kind"] not in EXPUNGEABLE:
                    _refuse("not_expungeable", f"only an earlier event of a free-text kind ({', '.join(EXPUNGEABLE)}) "
                                               f"can be expunged")
            if body["decision"] in ("dispose", "approve_oracle_change"):
                _require(body, "keys" if body["decision"] == "dispose" else "paths")
        return
    if kind == "ci.result":
        _require(body, "run_id", "head_sha", "conclusion")
        attempts = body.get("attempts", [])
        if not isinstance(attempts, list) or not all(isinstance(a, dict) and isinstance(a.get("conclusion"), str)
                                                     for a in attempts):
            _refuse("missing_field", "attempts lists objects, each with its conclusion")
        if _writer(task, ev) in task.authors:
            _refuse("author_cannot_transcribe", "an author cannot record the CI results that judge its change")
        return
    if ev["basis"] == "self_reported":
        _check_text(body)
    verifier = kind in ("external.verified", "merge.observed") and (task.synthetic or ev["actor"].get("principal")
                                                                    == policy.GITHUB_VERIFIER)
    writer = _writer(task, ev, unchecked_ok=verifier)
    roles = ROLE_KINDS.get(kind)
    if roles and not any(task.holds(writer, r) for r in roles):
        _refuse("wrong_role", f"{kind} is written by a {' or '.join(roles)}")
    if kind == "task.transition":
        _check_transition(task, ev, writer)
    elif kind == "hypothesis":
        _require(body, "hypothesis_id", "claim", "cause", "falsifier")
        if body["hypothesis_id"] in task.hypotheses:
            _refuse("duplicate_hypothesis", body["hypothesis_id"])
        _require(body["cause"], "location", "mechanism")
        if not isinstance(body["falsifier"], dict):
            _refuse("bad_falsifier", "a falsifier names a check and what it shows if the hypothesis is false")
        _require(body["falsifier"], "check", "expected_if_false")
    elif kind == "hypothesis.status":
        h = task.hypotheses.get(body.get("hypothesis_id"))
        if h is None:
            _refuse("unknown_hypothesis", repr(body.get("hypothesis_id")))
        status = body.get("status")
        if status not in ("supported", "refuted", "withdrawn", "superseded"):
            _refuse("bad_status", repr(status))
        if status in ("withdrawn", "superseded"):
            if writer != h["principal"]:
                _refuse("not_yours", "only its author withdraws or supersedes a hypothesis")
        else:
            if writer == h["principal"]:
                _refuse("self_assessment", "a hypothesis is supported or refuted by someone other than its author")
            if writer in task.authors or task.may_hold(writer, "implementer"):
                _refuse("author_cannot_assess", "an implementer or patch author cannot support or refute a cause")
            if status == "refuted" and any(
                    o["principal"] == writer and o["id"] != h["id"] and o["status"] in ("open", "supported")
                    and (o["location"] != h["location"] or h["id"] in o["competes_with"]
                         or o["id"] in h["competes_with"]) for o in task.hypotheses.values()):
                _refuse("competitor_cannot_refute", "the author of a competing hypothesis cannot refute it")
            runs = {r["event_id"] for r in task.runs}
            if not set(body.get("because") or []) & runs:
                _refuse("assessment_without_run", "supported or refuted must cite a recorded run")
    elif kind == "run":
        b = body
        _require(b, "intent", "subject", "argv")
        if b["intent"].get("purpose") not in ("reproduce", "verify", "regression", "explore", "mutation", "command"):
            _refuse("bad_intent", "intent.purpose")
        if b["intent"].get("expect") not in ("fail", "pass", "unknown"):
            _refuse("bad_intent", "intent.expect must be declared before running (fail|pass|unknown)")
    elif kind == "patch.submitted":
        if task.state != "IMPLEMENTING":
            _refuse("patch_outside_implementing", f"a patch is submitted in IMPLEMENTING, not {task.state}")
        _require(body, "hypothesis_id", "candidate", "classification", "uncertainties")
        h = task.hypotheses.get(body["hypothesis_id"])
        if h is None or h["status"] in ("refuted", "withdrawn", "superseded"):
            _refuse("patch_without_hypothesis", "a patch acts on an open or supported hypothesis")
        cand = body["candidate"]
        if cand.get("base_commit") != task.base_commit:
            _refuse("wrong_base", "the candidate must be based on the task's base commit")
        if cand.get("branch") in ("main", "master", None) or cand.get("on_main") is True:
            _refuse("main_branch", "candidates are never on main (the recorder checks the head is not on main)")
        if body["classification"].get("records") or body["classification"].get("violations"):
            _refuse("records_in_patch", "a patch never carries dev-records/ changes")
        if any(w in body for w in DONE_WORDS):
            _refuse("no_done_field", "a patch reports a candidate, evidence and uncertainties, never a status or 'done'")
        _check_claims(task, body)
        if body["classification"].get("persistent_state"):
            rb = body.get("rollback") or {}
            if rb.get("persistent_state") is not True or not rb.get("instructions"):
                _refuse("rollback_required", "the patch touches persistent state: rollback instructions are required")
    elif kind == "verification.verdict":
        _require(body, "verdict", "candidate", "criteria_hash", "cause_assessment")
        if body["verdict"] not in ("accept", "reject"):
            _refuse("bad_verdict", repr(body["verdict"]))
        if writer in task.authors:
            _refuse("author_cannot_verify", "an author of a patch in this task cannot verify it")
        ca = body["cause_assessment"]
        if not isinstance(ca, dict) or ca.get("assessment") not in CAUSE_ASSESSMENTS:
            _refuse("bad_cause_assessment", f"cause_assessment.assessment is one of {', '.join(CAUSE_ASSESSMENTS)}")
        if ca["assessment"] == "disagree" and not ca.get("alternative_cause"):
            _refuse("bad_cause_assessment", "a disagreement names the alternative cause")
        if not _same_candidate(body["candidate"], task.candidate):
            _refuse("stale_candidate", "the verdict names a candidate that is not the current one")
    elif kind == "release.check":
        _require(body, "candidate", "criteria_hash", "items")
        if writer in task.authors:
            _refuse("author_cannot_release", "an author cannot release-check its own candidate")
        if not _same_candidate(body["candidate"], task.candidate):
            _refuse("stale_candidate", "the release check names a candidate that is not the current one")
    elif kind == "review":
        _require(body, "lens")
        rc = body.get("candidate")
        if rc is not None and not (isinstance(rc, dict) and all(isinstance(rc.get(k), str)
                                                                  for k in ("head_commit", "code_tree"))):
            _refuse("bad_candidate", "a review's candidate names a head commit and a code tree")
        if not isinstance(body.get("resolves", []), list):
            _refuse("missing_field", "resolves lists the event ids of earlier reviews this one resolves")
    elif kind == "finding.disposed":
        _require(body, "key", "disposition", "reason")
        detector = body["key"].split(":", 1)[0]
        if detector in audit.OWNER_ONLY:
            _refuse("owner_only_finding", f"{detector} findings are disposed of by the owner")
        if writer in task.authors or task.may_hold(writer, "implementer"):
            _refuse("author_cannot_dispose", "an author or implementer cannot dispose of a finding about its own work")
    elif kind == "external.verified":
        _require(body, "subject", "verified_at")
        if not isinstance(body.get("verified"), bool):
            _refuse("missing_field", "verified is true or false")
        if not isinstance(body.get("problems", []), list) or not all(isinstance(x, str) for x in body.get("problems", [])):
            _refuse("missing_field", "problems lists the check's problems as text")
        if writer in task.authors or not task.may_hold(writer, "release_guardian") \
                or (not task.synthetic and writer != policy.GITHUB_VERIFIER):
            _refuse("author_cannot_verify", "GitHub verifications are recorded by a release guardian that authored no "
                                            "patch (in a real task, the verifier principal named in policy.py)")
        if body["subject"] != CONTROLS and body["subject"] not in {e["event_id"] for e in task.events
                                                                     if e["kind"] in EXTERNAL_KINDS}:
            _refuse("unknown_subject", "the subject is an owner decision or CI result of this task, or main's controls")
    elif kind == "merge.observed":
        _check_merge_observation(task, body)
        if writer in task.authors or not task.may_hold(writer, "release_guardian") \
                or (not task.synthetic and writer != policy.GITHUB_VERIFIER):
            _refuse("author_cannot_verify", "merges are observed by a release guardian that authored no patch (in a real "
                                            "task, the verifier principal named in policy.py)")
    elif kind == "post_change.check":
        _require(body, "merge_commit", "evidence", "passed")
        if writer in task.authors:
            _refuse("author_cannot_check", "an author cannot confirm its own change after merge")
    elif kind == "observation.plan":
        _require(body, "checks", "window", "reopen_trigger")
    elif kind in ("gap.report", "history.report"):
        if writer in task.authors:
            _refuse("author_cannot_report", f"an author cannot write the {kind}")
        if kind == "gap.report":
            from . import gaps
            problems = gaps.validate(body)
            if problems:
                _refuse("bad_gap_report", "; ".join(problems[:3]))


# -- applying an accepted event -----------------------------------------------------------------------------------------

def apply(task: Task, ev: dict[str, Any]) -> None:
    task.events.append(ev)
    kind, body = ev["kind"], ev["body"]
    if kind in OWNER_KINDS and ev["actor"].get("principal"):
        task.transcribers.add(ev["actor"]["principal"])
    if kind == "task.reported":
        task.synthetic = body.get("synthetic") is True
        task.data_class = body.get("data_class")
    elif kind == "criteria.set":
        task.criteria = body["criteria"]
        task.criteria_hash = body["criteria_hash"]
        task.base_commit = body["base_commit"]
        task.oracle_ref = body.get("oracle_ref") or body["base_commit"]
        task.oracle_approvals = [(list(body.get("approved_oracle_paths") or []), ev["event_id"])]
        task.require_fp_review = body.get("require_first_principles_review") is True
    elif kind == "role.assigned":
        task.workers[body["worker_id"]] = body["principal"]
        task.worker_events.setdefault(body["worker_id"], []).append(ev["event_id"])
        task.role_events.append((body["principal"], body["role"], ev["event_id"]))
        if isinstance(body.get("work_order"), dict) and body["work_order"]:
            task.work_orders.append((body["principal"], body["work_order"], ev["event_id"]))
    elif kind == "task.transition":
        task.transitions.append(ev)
        if body["to"] == "BLOCKED":
            task.blocked_from = task.state
        elif task.state == "BLOCKED":
            task.blocked_from = None
        task.state = body["to"]
    elif kind == "transition.refused":
        task.refusals.append(ev)
    elif kind == "hypothesis":
        task.hypotheses[body["hypothesis_id"]] = {
            "id": body["hypothesis_id"], "principal": task.principal_of(ev), "status": "open", "seq": ev["seq"],
            "event_id": ev["event_id"], "location": body["cause"]["location"],
            "competes_with": list(body.get("competes_with") or [])}
    elif kind == "hypothesis.status":
        task.hypotheses[body["hypothesis_id"]]["status"] = body["status"]
        task.hypotheses[body["hypothesis_id"]]["status_event"] = ev["event_id"]
    elif kind == "run":
        task.runs.append(ev)
    elif kind == "patch.submitted":
        task.patches.append(ev)
        task.authors.add(task.principal_of(ev))
    elif kind == "verification.verdict":
        task.verdicts.append(ev)
    elif kind == "review":
        task.reviews.append(ev)
    elif kind == "finding.disposed":
        task.disposals.append({"key": body["key"], "seq": ev["seq"], "principal": task.principal_of(ev),
                               "event_id": ev["event_id"], "disposition": body["disposition"]})
    elif kind == "owner.decision":
        task.decisions.append(ev)
        if body["decision"] in ("dispose", "defer"):
            for key in (body.get("keys") or []):
                task.disposals.append({"key": key, "seq": ev["seq"], "principal": "owner", "event_id": ev["event_id"],
                                       "disposition": body["decision"]})
        elif body["decision"] == "approve_oracle_change":
            task.oracle_approvals.append((list(body["paths"]), ev["event_id"]))
        elif body["decision"] == "decline" and task.candidate:
            task.declines.append((task.candidate["code_tree"], ev["event_id"]))
    elif kind == "approval":
        task.approvals.append(ev)
        if body.get("decision") == "decline" and isinstance(body.get("candidate"), dict):
            task.declines.append((body["candidate"].get("code_tree"), ev["event_id"]))
    elif kind == "merge.observed":
        task.merges.append(ev)
    elif kind == "release.check":
        task.release_checks.append(ev)
    elif kind == "observation.plan":
        task.plans.append(ev)
    elif kind == "ci.result":
        task.ci_results.append(ev)
    elif kind == "external.verified":
        task.verified.setdefault(body["subject"], []).append(verification_result(body))
    elif kind == "post_change.check":
        task.post_checks.append(ev)
    elif kind in ("gap.report", "history.report", "instrumentation.proposed"):
        task.reports.setdefault(kind, []).append(ev)


def approved_expunges(events: list[dict[str, Any]]) -> set[str]:
    """The event ids an owner decision allows to be expunged.  In a real task only a decision the verifier has
    recorded as verified on GitHub allows it; once it has, a later failed check (the comment edited or deleted) does
    not take the approval back, because the blanked body cannot come back and the log must stay readable."""
    decisions = [e for e in events if e["kind"] == "owner.decision" and e["body"].get("decision") == "expunge"]
    if not (events and events[0]["kind"] == "task.reported" and events[0]["body"].get("synthetic") is not True):
        return {e["body"].get("event_id") for e in decisions}
    results: dict[str, list[dict[str, bool]]] = {}
    for e in events:
        if e["kind"] == "external.verified" and e["actor"].get("principal") == policy.GITHUB_VERIFIER:
            results.setdefault(e["body"].get("subject"), []).append(verification_result(e["body"]))
    return {e["body"].get("event_id") for e in decisions if any(r["ok"] for r in results.get(e["event_id"], []))}


def replay(task_id: str, events: list[dict[str, Any]], *, strict: bool = True,
           approved: set[str] | None = None) -> Task:
    """The task as the log says it is.  With ``strict``, each event is checked against the events before it (a refused
    attempt recorded as ``transition.refused`` is itself valid) and the first violation raises ``Refused``.
    ``approved``: the expunges allowed, when replaying a prefix of a longer log whose later decisions allow them."""
    task = Task(task_id)
    approved = approved_expunges(events) if approved is None else approved
    for ev in events:
        if ev["body"] == records.EXPUNGED:          # its content is gone; its place in the log and its actor are not
            if ev["event_id"] not in approved or ev["kind"] not in EXPUNGEABLE:
                raise Refused("expunged_without_decision", f"seq {ev['seq']}: an expunged {ev['kind']} with no owner "
                                                           f"decision allowing it")
            apply(task, ev)
            continue
        if strict:
            try:
                check(task, ev)
            except Refused as r:
                raise Refused(r.code, f"seq {ev['seq']} ({ev['kind']}): {r.detail}") from None
        apply(task, ev)
    return task


def guard(events: list[dict[str, Any]], event: dict[str, Any]) -> None:
    """The store guard: replay the log (already valid) and check the new event against it."""
    task = replay(event["task_id"], events, strict=False)
    check(task, event)


def status(task: Task) -> dict[str, Any]:
    """A summary for people: state, candidate, open findings, refusals, and owner decisions awaiting verification."""
    return {"task_id": task.task_id, "state": task.state, "synthetic": task.synthetic,
            "blocked_from": task.blocked_from, "candidate": task.candidate, "criteria_hash": task.criteria_hash,
            "authors": sorted(task.authors),
            "findings": [{**f.as_dict(), "disposed": audit.disposal(task, f) is not None} for f in audit.findings(task)],
            "blocking": [f.key for f in audit.blocking(task)], "refusals": len(task.refusals),
            "owner_decisions_to_verify": [e["event_id"] for e in task.events
                                          if e["kind"] in EXTERNAL_KINDS and not task.synthetic]}
