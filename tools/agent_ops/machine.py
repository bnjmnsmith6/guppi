"""The task state machine: state is replayed from the log, and every event is checked against the log before it.

``check(task, event)`` raises ``records.Refused`` with a stable code, or returns.  The same function runs when an event
is appended (the store's guard) and when a whole log is validated (``validate``), so a log that reaches a state by any
path the guards would refuse fails validation, whoever wrote it.

Authority (docs/agent-ops/architecture.md, section 1):

* **Owner decisions** are the kinds in ``OWNER_KINDS``.  Each must cite the GitHub object in which the owner made the
  decision (``refs.github``), and is checked through the API in CI (``github.py``).  Any worker may *transcribe* one;
  nobody can make one by writing it.  In a synthetic task (the experiment) the owner is a labelled stand-in and the
  reference is ``refs.synthetic``; a real task refuses synthetic decisions.
* **Roles** come only from the owner's ``role.assigned``.  A writer must be an assigned worker writing under its
  assigned principal.  Whoever submitted any patch in the task (an *author*) can never verify, release-check or
  dispose of a finding about it.
* **Evidence** for acceptance is the verifier's own recorded runs in an acceptance worktree (oracle restored from the
  base, sanitized environment, nothing stray) at exactly the candidate commit, plus a failing run on the base for every
  defect criterion; *every* qualifying run must agree.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import audit, policy, schema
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

OWNER_KINDS = ("criteria.set", "role.assigned", "approval", "merge", "owner.decision")
OWNER_DECISIONS = ("unblock", "close", "reopen", "rollback", "dispose", "defer", "decline", "approve_oracle_change",
                   "expunge")
EXTERNAL_KINDS = OWNER_KINDS + ("ci.result",)
BASIS = {"run": ("tool_recorded",), "transition.refused": ("tool_recorded",), "external.verified": ("external",)}
ANY_ASSIGNED = ("observation", "hypothesis", "hypothesis.status", "question", "review", "finding.disposed", "run",
                "task.transition", "external.verified")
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
CONTROLS = "main_branch_controls"                    # the subject of a verified check of main's GitHub rules


def criteria_hash(criteria: list[dict[str, Any]]) -> str:
    return hashlib.sha256(schema.canonical(criteria)).hexdigest()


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
    approved_oracle_paths: list[str] = field(default_factory=list)
    workers: dict[str, str] = field(default_factory=dict)              # worker_id -> principal
    roles: dict[str, set[str]] = field(default_factory=dict)           # role -> principals
    work_orders: dict[str, dict[str, Any]] = field(default_factory=dict)
    hypotheses: dict[str, dict[str, Any]] = field(default_factory=dict)
    patches: list[dict[str, Any]] = field(default_factory=list)
    authors: set[str] = field(default_factory=set)
    runs: list[dict[str, Any]] = field(default_factory=list)
    verdicts: list[dict[str, Any]] = field(default_factory=list)
    reviews: list[dict[str, Any]] = field(default_factory=list)
    disposed: set[str] = field(default_factory=set)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    merges: list[dict[str, Any]] = field(default_factory=list)
    release_checks: list[dict[str, Any]] = field(default_factory=list)
    plans: list[dict[str, Any]] = field(default_factory=list)
    ci_results: list[dict[str, Any]] = field(default_factory=list)
    post_checks: list[dict[str, Any]] = field(default_factory=list)
    reports: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    refusals: list[dict[str, Any]] = field(default_factory=list)
    verified: dict[str, bool] = field(default_factory=dict)            # subject (event id or CONTROLS) -> latest result
    require_fp_review: bool = False
    data_class: str | None = None
    OWNER_KINDS = OWNER_KINDS

    def is_verified(self, subject: str) -> bool:
        """A synthetic task has nothing to verify; a real one needs a recorded, successful GitHub check."""
        return self.synthetic or self.verified.get(subject) is True

    def principal_of(self, event: dict[str, Any]) -> str:
        if event["kind"] in OWNER_KINDS:
            return "owner"
        return event["actor"].get("principal") or event["actor"].get("worker_id") or "?"

    def holds(self, principal: str, role: str) -> bool:
        return principal in self.roles.get(role, set())

    @property
    def candidate(self) -> dict[str, Any] | None:
        return self.patches[-1]["body"]["candidate"] if self.patches else None

    def since(self, kind_or_pred: str | Callable[[dict[str, Any]], bool], after_seq: int) -> list[dict[str, Any]]:
        pred = kind_or_pred if callable(kind_or_pred) else (lambda e: e["kind"] == kind_or_pred)
        return [e for e in self.events if e["seq"] > after_seq and pred(e)]

    def entered(self, state: str) -> int:
        """seq of the latest transition into ``state`` (-1 if never)."""
        for t in reversed(self.transitions):
            if t["body"]["to"] == state:
                return t["seq"]
        return -1


def _refuse(code: str, detail: str) -> None:
    raise Refused(code, detail)


# -- structural checks ---------------------------------------------------------------------------------------------------

def _require(body: dict[str, Any], *names: str) -> None:
    missing = [n for n in names if body.get(n) in (None, "", [])]
    if missing:
        _refuse("missing_field", f"body needs {', '.join(missing)}")


def _check_owner_decision(task: Task, ev: dict[str, Any]) -> None:
    if ev["basis"] != "external":
        _refuse("owner_decision_not_external", f"{ev['kind']} must cite the owner's GitHub action (basis external)")
    decided_by = (ev["body"].get("decided_by") or {}).get("login")
    if task.synthetic:
        if not ev["refs"].get("synthetic") or decided_by != SYNTHETIC_OWNER:
            _refuse("synthetic_owner_required", "a synthetic task's owner decisions name the synthetic owner")
    else:
        gh = ev["refs"].get("github") or {}
        if ev["refs"].get("synthetic"):
            _refuse("synthetic_in_real_task", "a synthetic owner decision in a real task")
        if decided_by != policy.OWNER_LOGIN or not gh.get("type") or not isinstance(gh.get("id"), int):
            _refuse("owner_reference_required", "an owner decision names the owner login and a GitHub object id")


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


def _writer(task: Task, ev: dict[str, Any]) -> str:
    """The writer's principal, checked against the owner's assignments."""
    a = ev["actor"]
    wid, principal = a.get("worker_id"), a.get("principal")
    if not wid or not principal:
        _refuse("actor_incomplete", "actor needs worker_id and principal")
    if principal == "owner" or a.get("role") == "owner":
        _refuse("not_owner", "no worker writes as the owner; owner decisions are transcribed with a GitHub reference")
    assigned = task.workers.get(wid)
    if assigned is None:
        _refuse("not_assigned", f"worker {wid} holds no role in {task.task_id}")
    if assigned != principal:
        _refuse("principal_mismatch", f"worker {wid} is assigned to principal {assigned}, not {principal}")
    return principal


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
    s = run["body"]["subject"]
    return (s["commit"] == task.base_commit and s.get("clean") is True and run["body"].get("junit") is not None
            and (s.get("oracle_ref") in (None, task.oracle_ref)))


def acceptance_evidence(task: Task, verifier: str) -> list[str]:
    """Why the current candidate cannot be accepted on the verifier's evidence (empty when it can).

    On the candidate: at least one acceptance run by the verifier (a materialized export with the task's oracle, an
    allow-listed environment) that exited 0 with every criterion test passed.  On the base: for a defect criterion a
    run that exited 1 with a criterion test failed; for a preserve criterion one with all its tests passed.  Runs that
    disagree with each other are an AMBIGUOUS finding (audit.py), which blocks separately."""
    problems = []
    cand = task.candidate
    if cand is None:
        return ["there is no candidate"]
    head = cand["head_commit"]
    mine = [r for r in task.runs if task.principal_of(r) == verifier and _acceptance_run(task, r, head)]
    base = [r for r in task.runs if _base_run(task, r)]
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


def _same_candidate(body_cand: dict[str, Any] | None, cand: dict[str, Any] | None) -> bool:
    return bool(body_cand and cand and body_cand.get("head_commit") == cand["head_commit"]
                and body_cand.get("code_tree") == cand["code_tree"])


def _blocking(task: Task) -> list[str]:
    return [f.key for f in audit.blocking(task)]


def _decision(task: Task, decision: str, after: int, **match: Any) -> dict[str, Any] | None:
    return _latest(task.decisions, lambda d: d["seq"] > after and d["body"]["decision"] == decision
                   and all(d["body"].get(k) == v for k, v in match.items()))


# -- the transition guards (evidence conditions; who may write them is checked in _check_transition) -------------------

def condition(task: Task, to: str, writer: str | None, body: dict[str, Any]) -> None:
    """Refuse unless the log supports entering ``to``.  ``writer`` is the transition's principal (None when re-checking
    a state on unblock, where only the evidence matters)."""
    cand = task.candidate
    if to == "TRIAGED":
        if not task.criteria or not any(c["type"] == "defect" for c in task.criteria):
            _refuse("no_criteria", "the owner's criteria with at least one defect criterion come first")
        if task.state == "REJECTED" and not _decision(task, "reopen", task.entered("REJECTED")) \
                and task.since("criteria.set", task.entered("REJECTED")) == []:
            _refuse("rejected_needs_new_criteria", "back to triage after a rejection needs new criteria or the owner")
    elif to == "REPRODUCED":
        runs = [r for r in task.runs if r["body"]["intent"]["purpose"] == "reproduce" and _base_run(task, r)
                and r["body"]["exit_code"] == 1]
        if not any(audit.run_outcome(r, _criterion_tests(c)) == "failed" for r in runs for c in task.criteria
                   if c["type"] == "defect"):
            _refuse("not_reproduced", "no recorded run on the base commit fails a defect criterion's tests (exit 1, "
                                      "the named test failed, not errored or missing)")
    elif to == "HYPOTHESIS_PROPOSED":
        fresh = [h for h in task.hypotheses.values() if h["status"] == "open" and h["seq"] > task.entered(task.state)]
        if writer is not None and task.state == "IMPLEMENTING":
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
        v = _latest(task.verdicts, lambda e: (writer is None or task.principal_of(e) == writer)
                    and _same_candidate(e["body"].get("candidate"), cand))
        if v is None or v["body"]["verdict"] != "accept":
            _refuse("no_accept_verdict", "an accept verdict on the current candidate by its verifier is required")
        if v["body"].get("criteria_hash") != task.criteria_hash:
            _refuse("stale_criteria", "the verdict judged a different set of criteria")
        if task.principal_of(v) in task.authors:
            _refuse("author_cannot_verify", "the verdict's author submitted a patch in this task")
        rejects = [e for e in task.verdicts if e["body"]["verdict"] == "reject"
                   and _same_candidate(e["body"].get("candidate"), cand)]
        if rejects:
            _refuse("rejected_candidate", "a verifier rejected this candidate; only a new candidate gets past a "
                                          "rejection")
        problems = acceptance_evidence(task, task.principal_of(v))
        if problems:
            _refuse("insufficient_evidence", "; ".join(problems))
        if _blocking(task):
            _refuse("blocking_findings", ", ".join(_blocking(task)))
    elif to == "REJECTED":
        if task.state == "ACCEPTED":
            if not _decision(task, "decline", task.entered("ACCEPTED")):
                _refuse("owner_decline_required", "leaving ACCEPTED for REJECTED is the owner's decision")
        else:
            v = _latest(task.verdicts, lambda e: (writer is None or task.principal_of(e) == writer)
                        and _same_candidate(e["body"].get("candidate"), cand))
            if v is None or v["body"]["verdict"] != "reject":
                _refuse("no_reject_verdict", "a reject verdict on the current candidate is required")
    elif to == "APPROVED":
        a = _latest(task.approvals, lambda e: _same_candidate(e["body"].get("candidate"), cand))
        if a is None or a["body"].get("decision") != "approve":
            _refuse("no_owner_approval", "the owner's approval of exactly this candidate is required")
        rc = _latest(task.release_checks, lambda e: _same_candidate(e["body"].get("candidate"), cand)
                     and e["body"].get("criteria_hash") == task.criteria_hash)
        if rc is None or rc["body"].get("passed") is not True or task.principal_of(rc) in task.authors:
            _refuse("no_release_check", "a passing release check of this candidate by a non-author is required")
        fp = [r for r in task.reviews if r["body"].get("lens") == "first_principles"
              and task.principal_of(r) not in task.authors and _same_candidate(r["body"].get("candidate"), cand)]
        if task.require_fp_review and not fp:
            _refuse("no_first_principles_review", "the owner asked for a first-principles review of this candidate")
        if _blocking(task):
            _refuse("blocking_findings", ", ".join(_blocking(task)))
        if not task.is_verified(a["event_id"]):
            _refuse("approval_unverified", "the owner's approval has not been verified on GitHub (a review by the owner "
                                           "login, on this candidate, of a pull request the agent did not open "
                                           "under the owner's login)")
        if not task.is_verified(CONTROLS):
            _refuse("owner_review_not_enforced", "main does not require the owner's review on GitHub: owner approval "
                                                 "is a convention there, not a control")
    elif to == "MERGED":
        a = _latest(task.approvals, lambda e: e["body"].get("decision") == "approve")
        m = _latest(task.merges, lambda e: True)
        if m is None or a is None or m["body"].get("approved_head") != a["body"]["candidate"]["head_commit"] \
                or not _same_candidate(a["body"]["candidate"], cand):
            _refuse("merge_mismatch", "the merge must merge exactly the approved head")
        if (m["body"].get("tree_check") or {}).get("matches") is not True:
            _refuse("merge_tree_mismatch", "the merged tree must equal a clean merge of the approved head onto main")
        if not task.is_verified(m["event_id"]):
            _refuse("merge_unverified", "the merge has not been verified on GitHub")
    elif to == "OBSERVING":
        plan = _latest(task.plans, lambda e: True)
        if plan is None:
            _refuse("no_observation_plan", "an observation plan (checks, window, reopen trigger) is required")
        missing = {t for c in task.criteria for t in c["check"]["tests"]} - set(plan["body"].get("checks") or [])
        if missing:
            _refuse("plan_misses_criteria", f"the observation plan must watch every criterion test ({len(missing)} "
                                            f"missing)")
    elif to == "CLOSED":
        res = body.get("resolution")
        if res not in RESOLUTIONS:
            _refuse("resolution_required", f"resolution must be one of {', '.join(RESOLUTIONS)}")
        if res == "fixed":
            if task.state != "OBSERVING":
                _refuse("fixed_needs_observation", "a fixed task closes from OBSERVING")
            merge = task.merges[-1]["body"]["merge_commit"]
            ok = [p for p in task.post_checks if p["body"].get("merge_commit") == merge and p["body"].get("passed") is True
                  and task.principal_of(p) not in task.authors and _merge_evidence(task, p, merge)]
            if not ok:
                _refuse("no_post_change_check", "a passing post-change check of the merge commit by a non-author, citing "
                                                "a passing run or CI result of that commit")
        else:
            if not _decision(task, "close", task.entered(task.state), resolution=res):
                _refuse("owner_close_required", "closing without a fix is the owner's decision")
            if res == "not_reproduced" and not [r for r in task.runs if r["body"]["intent"]["purpose"] == "reproduce"]:
                _refuse("no_reproduction_attempt", "not_reproduced needs the recorded reproduction attempts")
            if res == "no_change_needed" and not any(
                    all(audit.run_outcome(r, _criterion_tests(c)) == "passed" for c in task.criteria)
                    for r in task.runs if r["body"]["subject"].get("clean")):
                _refuse("criteria_not_shown_passing", "no_change_needed needs a recorded run where every criterion passes")
        unverified = [e["seq"] for e in task.events if e["kind"] in EXTERNAL_KINDS and not task.is_verified(e["event_id"])]
        if unverified:
            _refuse("external_unverified", f"owner decisions and CI results not yet verified on GitHub: seq "
                                           f"{', '.join(map(str, unverified))}")
        for kind in ("history.report", "gap.report"):
            if not [r for r in task.reports.get(kind, []) if task.principal_of(r) not in task.authors]:
                _refuse(f"no_{kind.replace('.', '_')}", f"a {kind} by a non-author is required before closing")
    elif to == "ROLLED_BACK":
        if not _decision(task, "rollback", task.entered(task.state)):
            _refuse("owner_rollback_required", "a rollback is the owner's decision, with the revert commit")
    elif to == "REOPENED":
        if not _decision(task, "reopen", task.entered(task.state)):
            _refuse("owner_reopen_required", "reopening is the owner's decision")


def _merge_evidence(task: Task, check_ev: dict[str, Any], merge: str) -> bool:
    """A post-change check counts when it cites a successful CI result of the merge commit (verified on GitHub in a
    real task, every attempt successful), or, in a synthetic task, a recorded passing run of it (the CI stand-in)."""
    by_id = {e["event_id"]: e for e in task.events}
    for eid in check_ev["body"].get("evidence") or []:
        e = by_id.get(eid)
        if e is None:
            continue
        if task.synthetic and e["kind"] == "run" and e["body"]["subject"]["commit"] == merge \
                and e["body"]["exit_code"] == 0:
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
        condition(task, to, None, body)               # the evidence for the restored state must still hold
        return
    if task.state not in EDGES.get(to, ()):
        _refuse("invalid_transition", f"{task.state} -> {to} is not a transition")
    condition(task, to, writer, body)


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
    body = ev["body"]
    if kind in OWNER_KINDS:
        _check_owner_decision(task, ev)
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
            known = task.workers.get(body["worker_id"])
            if known is not None and known != body["principal"]:
                _refuse("principal_mismatch", "a worker id names one principal for the whole task")
            if body["role"] in INDEPENDENT_ROLES and (task.holds(body["principal"], "implementer")
                                                      or body["principal"] in task.authors):
                _refuse("independence", f"an implementer cannot also be {body['role']}")
            if body["role"] == "implementer" and any(task.holds(body["principal"], r) for r in ("verifier",
                                                                                                "release_guardian")):
                _refuse("independence", "a verifier or release guardian cannot also implement")
        elif kind == "approval":
            _require(body, "decision", "candidate")
        elif kind == "merge":
            _require(body, "merge_commit", "approved_head")
        elif kind == "owner.decision":
            if body.get("decision") not in OWNER_DECISIONS:
                _refuse("unknown_decision", repr(body.get("decision")))
            _require(body, "reason")
            if body["decision"] == "rollback":
                _require(body, "revert_commit")
            if body["decision"] == "expunge":
                _require(body, "event_id")
            if body["decision"] in ("dispose", "approve_oracle_change"):
                _require(body, "keys" if body["decision"] == "dispose" else "paths")
        return
    if kind == "ci.result":
        _require(body, "run_id", "head_sha", "conclusion")
        return
    if ev["basis"] == "self_reported":
        _check_text(body)
    writer = _writer(task, ev)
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
        if cand.get("branch") in ("main", "master", None):
            _refuse("main_branch", "candidates are never on main")
        if body["classification"].get("records") or body["classification"].get("violations"):
            _refuse("records_in_patch", "a patch never carries dev-records/ changes")
        if any(w in body for w in DONE_WORDS):
            _refuse("no_done_field", "a patch reports a candidate, evidence and uncertainties, never a status or 'done'")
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
    elif kind == "finding.disposed":
        _require(body, "key", "disposition", "reason")
        detector = body["key"].split(":", 1)[0]
        if detector in audit.OWNER_ONLY:
            _refuse("owner_only_finding", f"{detector} findings are disposed of by the owner")
        if writer in task.authors:
            _refuse("author_cannot_dispose", "an author cannot dispose of a finding about its own work")
    elif kind == "external.verified":
        _require(body, "subject", "verified_at")
        if not isinstance(body.get("verified"), bool):
            _refuse("missing_field", "verified is true or false")
        if writer in task.authors:
            _refuse("author_cannot_verify", "an author cannot record the verification of an owner decision")
        if body["subject"] != CONTROLS and body["subject"] not in {e["event_id"] for e in task.events
                                                                     if e["kind"] in EXTERNAL_KINDS}:
            _refuse("unknown_subject", "the subject is an owner decision or CI result of this task, or main's controls")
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
    if kind == "task.reported":
        task.synthetic = body.get("synthetic") is True
        task.data_class = body.get("data_class")
    elif kind == "criteria.set":
        task.criteria = body["criteria"]
        task.criteria_hash = body["criteria_hash"]
        task.base_commit = body["base_commit"]
        task.oracle_ref = body.get("oracle_ref") or body["base_commit"]
        task.approved_oracle_paths = list(body.get("approved_oracle_paths") or [])
        task.require_fp_review = body.get("require_first_principles_review") is True
    elif kind == "role.assigned":
        task.workers[body["worker_id"]] = body["principal"]
        task.roles.setdefault(body["role"], set()).add(body["principal"])
        if body.get("work_order"):
            task.work_orders[body["principal"]] = body["work_order"]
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
        task.disposed.add(body["key"])
    elif kind == "owner.decision":
        task.decisions.append(ev)
        if body["decision"] == "dispose":
            task.disposed.update(body["keys"])
        elif body["decision"] == "approve_oracle_change":
            task.approved_oracle_paths.extend(body["paths"])
        elif body["decision"] == "defer":
            task.disposed.update(body.get("keys") or [])
    elif kind == "approval":
        task.approvals.append(ev)
    elif kind == "merge":
        task.merges.append(ev)
    elif kind == "release.check":
        task.release_checks.append(ev)
    elif kind == "observation.plan":
        task.plans.append(ev)
    elif kind == "ci.result":
        task.ci_results.append(ev)
    elif kind == "external.verified":
        task.verified[body["subject"]] = body["verified"]
    elif kind == "post_change.check":
        task.post_checks.append(ev)
    elif kind in ("gap.report", "history.report", "instrumentation.proposed"):
        task.reports.setdefault(kind, []).append(ev)


def replay(task_id: str, events: list[dict[str, Any]], *, strict: bool = True) -> Task:
    """The task as the log says it is.  With ``strict``, each event is checked against the events before it (a refused
    attempt recorded as ``transition.refused`` is itself valid) and the first violation raises ``Refused``."""
    task = Task(task_id)
    for ev in events:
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
            "authors": sorted(task.authors), "findings": [f.as_dict() for f in audit.findings(task)],
            "blocking": [f.key for f in audit.blocking(task)], "refusals": len(task.refusals),
            "owner_decisions_to_verify": [e["event_id"] for e in task.events
                                          if e["kind"] in EXTERNAL_KINDS and not task.synthetic]}
