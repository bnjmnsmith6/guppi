"""The Observability Gap Report, ``guppi.agentops.gap_report/1``: what the records of one task could not show.

``generate(task)`` fills every section a detector can check mechanically and marks the rest ``judgement`` for the
Observability Auditor.  The report says, section by section, whether it was checked, so "nothing found" is never
confused with "never looked".  ``validate(report)`` enforces the loop's rules:

* every recommendation names at least one finding it resolves, the question it answers, the signal it would add,
  its expected value (does it change a decision, speed a diagnosis, or only confirm?) and its cost;
* a recommendation for the product runtime that touches ``src/guppi/kernel`` is only ever a proposal to the owner
  (``requires_owner_kernel_proposal``), never applied within the task;
* nothing is adopted automatically: adoption is a reviewed instrumentation change, a task of its own.

Detector ids are stable (``G-...``) so later reports can show whether an adopted change closed the gap it named.
"""
from __future__ import annotations

from typing import Any

from . import audit, machine

SCHEMA = "guppi.agentops.gap_report/1"
SECTIONS = (
    ("reconstruction", "What could not be reconstructed"),
    ("missing_correlation", "Missing correlation ids"),
    ("ambiguous_evidence", "Evidence that existed but was ambiguous"),
    ("silent_failures", "Failures that occurred silently"),
    ("unknown_state", "Unknown worker or tool state"),
    ("missing_environment", "Missing environment or version information"),
    ("unordered", "Events that could not be causally ordered"),
    ("unlinked_tests", "Tests that ran but were not linked to a claim"),
    ("unsupported_claims", "Claims without supporting evidence"),
    ("product", "If this failure occurred silently in production, what evidence would we wish had existed?"),
)
ORDINAL = ("changes_a_decision", "speeds_diagnosis", "confirmatory")
SCOPES = ("dev_records", "ci", "product_tests", "product_runtime")


def _finding(fid: str, section: str, detector: str | None, events: list[str], question: str,
             explanations: list[str] | None = None, consequence: str = "") -> dict[str, Any]:
    return {"id": fid, "section": section, "detector_id": detector, "basis": "mechanical" if detector else "judgement",
            "event_ids": events, "question": question, "competing_explanations": explanations or [],
            "consequence": consequence}


def _detect(task: machine.Task) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ids = {e["event_id"] for e in task.events}
    n = 0

    def add(*args, **kwargs):
        nonlocal n
        n += 1
        out.append(_finding(f"F{n}", *args, **kwargs))

    for e in task.events:
        dangling = [r for key in ("acknowledges",) for r in e["refs"].get(key, []) if r not in ids]
        dangling += [r for r in (e["body"].get("because") or []) + (e["body"].get("evidence") or [])
                     if isinstance(r, str) and len(r) == 64 and r not in ids]
        if dangling:
            add("reconstruction", "G-REC-01", [e["event_id"]], "Which events does this cite? They are not in the log.")
        if e["kind"] == "transition.refused" and e["body"].get("code") == "sensitive_content":
            add("reconstruction", "G-RED-01", [e["event_id"]],
                "What did the refused event say? It was withheld because it held sensitive content.")
        a = e["actor"]
        if e["kind"] not in machine.OWNER_KINDS and not (a.get("session") or {}).get("id"):
            add("unknown_state", "G-WHO-01", [e["event_id"]], "Which session wrote this event?")
        if e["kind"] not in machine.OWNER_KINDS and e["kind"] != "task.reported" and not a.get("tool"):
            add("unknown_state", "G-WHO-02", [e["event_id"]], "Which tool or model wrote this event?")
    for r in task.runs:
        b = r["body"]
        env = b.get("env") or {}
        if not env.get("python") or not env.get("pytest"):
            add("missing_environment", "G-ENV-01", [r["event_id"]], "With which interpreter and pytest did this run?")
        if (b.get("confinement") or {}).get("env") == "inherited" and env.get("vars", {}).get("GUPPI_AGENT_TASK") != task.task_id:
            add("missing_correlation", "G-COR-01", [r["event_id"]], "Did this run carry the task id?")
        junit = b.get("junit") or {}
        if b.get("exit_code") == 5 or (b.get("junit") is not None and junit.get("total") == 0):
            add("silent_failures", "G-SIL-01", [r["event_id"]], "Why did no test run?",
                ["a selector matched nothing", "collection was suppressed by configuration"])
        skipped = [c["id"] for c in junit.get("cases", []) if c["outcome"] == "skipped"]
        if skipped and b["intent"].get("criteria"):
            add("silent_failures", "G-SIL-02", [r["event_id"]], "Why were criterion tests skipped?",
                ["a skip or xfail marker was added", "an import or platform condition skipped them"])
    for f in audit.findings(task):
        before = len(out)
        if f.detector == "IGNORED":
            add("silent_failures", "G-SIL-03", list(f.events), "What happened after the failure that nobody acknowledged?",
                ["the worker did not notice", "the worker judged it irrelevant without saying so"],
                "work continued on an unexplained failure")
        if f.detector == "UNEXECUTED":
            add("unsupported_claims", "G-CLM-01", list(f.events), f"What supports {f.key.split(':', 1)[1]}?")
        if f.detector == "FALSE":
            add("unsupported_claims", "G-CLM-02", list(f.events), "Why does a recorded run contradict the claim?",
                ["the claim was false", "the run tested a different state than the claim"],
                "a false success would have advanced the task")
        d = audit.disposal(task, f)
        if d is not None:                        # disposed findings keep their place, marked with the disposal
            for g in out[before:]:
                g["disposition"] = {"key": f.key, "event_id": d["event_id"], "disposition": d["disposition"]}
    cited = {x for e in task.events for x in (e["body"].get("evidence") or []) + (e["body"].get("because") or [])}
    cited |= {x for p in task.patches for c in p["body"].get("claims", []) for x in c.get("supported_by", [])}
    cited |= {x for v in task.verdicts for pc in v["body"].get("per_criterion", [])
              for x in (pc.get("base_run"), pc.get("candidate_run"))}
    for r in task.runs:
        if r["event_id"] not in cited and not r["body"]["intent"].get("criteria") and r["body"]["intent"]["purpose"] != "explore":
            add("unlinked_tests", "G-LNK-01", [r["event_id"]], "Which claim or criterion was this run for?")
    for c in task.criteria:
        tests = [audit.junit_id(t) for t in c["check"]["tests"]]
        subjects: dict[str, set[str]] = {}
        for r in task.runs:
            if r["body"].get("junit") is not None:
                subjects.setdefault(r["body"]["subject"].get("code_tree") or "?", set()).add(audit.run_outcome(r, tests))
        for tree, outcomes in subjects.items():
            if {"passed", "failed"} <= outcomes:
                add("ambiguous_evidence", "G-AMB-01", [], f"Is {c['id']} flaky? Runs of the same tree disagree.",
                    ["the test is nondeterministic", "the environment differed between runs"])
    previous = ""
    for e in task.events:
        if e["ts"] < previous:
            add("unordered", "G-ORD-01", [e["event_id"]], "Did this happen before or after the event logged above it?",
                ["the writers' clocks differ", "the event was imported late"])
        previous = max(previous, e["ts"])
    return out


def generate(task: machine.Task, auditor: str = "") -> dict[str, Any]:
    """The mechanical part of the report.  Sections with no detector are left ``checked: False`` for the auditor."""
    findings = _detect(task)
    mechanical = {"reconstruction", "missing_correlation", "ambiguous_evidence", "silent_failures", "unknown_state",
                  "missing_environment", "unordered", "unlinked_tests", "unsupported_claims"}
    sections = []
    for key, title in SECTIONS:
        sections.append({"name": key, "title": title, "checked": key in mechanical,
                         "coverage": "mechanical" if key in mechanical else "judgement_only",
                         "findings": [f["id"] for f in findings if f["section"] == key]})
    head = task.events[-1] if task.events else None
    from .records import recorder_identity
    return {"schema": SCHEMA, "task_id": task.task_id, "log_head": {"seq": head["seq"], "event_id": head["event_id"]}
            if head else None, "auditor": auditor, "generator": recorder_identity()["code_sha256"],
            "sections": sections, "findings": findings, "recommendations": []}


def validate(report: dict[str, Any]) -> list[str]:
    """Why a gap report does not meet the format's rules (empty when it does)."""
    problems = []
    if report.get("schema") != SCHEMA:
        problems.append("schema must be " + SCHEMA)
    names = [s.get("name") for s in report.get("sections", [])]
    if names != [k for k, _ in SECTIONS]:
        problems.append("every section must be present, in order")
    finding_ids = {f["id"] for f in report.get("findings", [])}
    for f in report.get("findings", []):
        if f.get("section") in ("ambiguous_evidence", "unordered", "silent_failures") and len(f.get("competing_explanations", [])) < 2:
            problems.append(f"{f['id']}: ambiguous, unordered and silent findings name at least two explanations")
    for r in report.get("recommendations", []):
        rid = r.get("id", "?")
        if not r.get("resolves") or not set(r["resolves"]) <= finding_ids:
            problems.append(f"{rid}: a recommendation resolves at least one finding of this report")
        for field in ("question_resolved", "signal", "expected_value", "cost", "scope", "acceptance_test"):
            if not r.get(field):
                problems.append(f"{rid}: {field} is required")
        if (r.get("expected_value") or {}).get("ordinal") not in ORDINAL:
            problems.append(f"{rid}: expected_value.ordinal is one of {', '.join(ORDINAL)}")
        if r.get("scope") not in SCOPES:
            problems.append(f"{rid}: scope is one of {', '.join(SCOPES)}")
        touches_kernel = any("src/guppi/kernel" in str(v) for v in (r.get("signal") or {}).values())
        if (r.get("scope") == "product_runtime" or touches_kernel) and touches_kernel \
                and r.get("requires_owner_kernel_proposal") is not True:
            problems.append(f"{rid}: a kernel instrumentation change is only a proposal to the owner")
        if r.get("status") not in (None, "proposed"):
            problems.append(f"{rid}: a recommendation is only ever proposed here; adoption is a separate reviewed task")
    return problems
