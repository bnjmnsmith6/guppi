"""The Incident Historian's report, ``guppi.agentops.history/1``, generated from the log alone.

It answers the mission's questions in order: what was believed first, what evidence changed the belief, what the
cause turned out to be (and how sure: supported by a recorded run, or only asserted), what attempts failed, which
tests now prevent recurrence, and what remains unknown.  Failed attempts and refusals are part of the history, never
left out of it.
"""
from __future__ import annotations

from typing import Any

from . import audit, machine

SCHEMA = "guppi.agentops.history/1"


def _verification(task: machine.Task, event_id: str) -> str:
    if task.synthetic:
        return "not applicable (synthetic task)"
    results = task.verified.get(event_id) or []
    return "verified" if results and all(results) else ("failed" if results else "not verified")


def _texts(events: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    """Every string in ``field`` of any body, with where it was said, first occurrence only."""
    seen: set[str] = set()
    out = []
    for e in events:
        values = e["body"].get(field) if isinstance(e["body"], dict) else None
        for v in values if isinstance(values, list) else []:
            if isinstance(v, str) and v not in seen:
                seen.add(v)
                out.append({"seq": e["seq"], "kind": e["kind"], "text": v})
    return out


def generate(task: machine.Task) -> dict[str, Any]:
    events = task.events
    by_id = {e["event_id"]: e for e in events}
    hyps = [e for e in events if e["kind"] == "hypothesis"]
    first = hyps[0]["body"] if hyps else None

    def cited(eid: str) -> dict[str, Any]:
        e = by_id[eid]
        out = {"seq": e["seq"], "kind": e["kind"]}
        if e["kind"] == "run":                    # an isolated acceptance run and an exploratory checkout run differ
            out.update(subject=e["body"]["subject"].get("kind"),
                       environment=(e["body"].get("confinement") or {}).get("env"))
        return out

    changes = [{"seq": e["seq"], "hypothesis_id": e["body"]["hypothesis_id"], "status": e["body"]["status"],
                "by": task.principal_of(e), "because": [cited(b) for b in e["body"].get("because") or [] if b in by_id]}
               for e in events if e["kind"] == "hypothesis.status"]
    supported = [h for h in task.hypotheses.values() if h["status"] == "supported"]
    open_h = [h for h in task.hypotheses.values() if h["status"] == "open"]
    failed = ([{"seq": e["seq"], "what": "verdict reject", "by": task.principal_of(e), "reason": e["body"].get("reason")}
               for e in task.verdicts if e["body"]["verdict"] == "reject"]
              + [{"seq": e["seq"], "what": f"refused {e['body'].get('attempted_kind')}", "code": e["body"]["code"],
                  "by": e["actor"].get("principal") or e["actor"].get("worker_id")} for e in task.refusals]
              + [{"seq": e["seq"], "what": "run failed unexpectedly", "argv": " ".join(e["body"]["argv"])[:160]}
                 for e in task.runs if audit._unexpected(task, e)])
    findings = audit.findings(task)
    disposed = []
    for f in findings:
        d = audit.disposal(task, f)
        if d is not None:
            disposed.append({"key": f.key, "disposition": d["disposition"], "by": d["principal"], "seq": d["seq"]})
    reported = events[0]["body"] if events and events[0]["kind"] == "task.reported" else {}
    cand = task.candidate
    merge = task.merges[-1]["body"] if task.merges else None
    closed = [t for t in task.transitions if t["body"]["to"] == "CLOSED"]
    added = sorted({p for e in task.patches for p in e["body"]["classification"].get("test_additions") or []})
    return {
        "schema": SCHEMA,
        "task_id": task.task_id,
        "log_head": {"seq": events[-1]["seq"], "event_id": events[-1]["event_id"]} if events else None,
        "state": task.state,
        "symptom": reported.get("observation"),
        "initial_belief": {"hypothesis_id": first["hypothesis_id"], "claim": first["claim"], "cause": first["cause"]}
        if first else None,
        "belief_changes": changes,
        "cause": [{"hypothesis_id": h["id"], "location": h["location"], "basis": "supported by a recorded run"}
                  for h in supported] or None,
        "unresolved_hypotheses": [h["id"] for h in open_h],
        "failed_attempts": sorted(failed, key=lambda f: f["seq"]),
        "outcome": {"candidate": {"head_commit": cand["head_commit"], "code_tree": cand["code_tree"]} if cand else None,
                    "merge_commit": merge["merge_commit"] if merge else None,
                    "post_change_checks": [{"seq": p["seq"], "passed": p["body"].get("passed")} for p in task.post_checks],
                    "resolution": closed[-1]["body"].get("resolution") if closed else None},
        "timeline": [{"seq": t["seq"], "from": t["body"]["from"], "to": t["body"]["to"], "by": task.principal_of(t)}
                     for t in task.transitions],
        "owner_decisions": [{"seq": e["seq"], "kind": e["kind"], "verification": _verification(task, e["event_id"])}
                            for e in events if e["kind"] in machine.OWNER_KINDS],
        "recurrence_checks": {
            "criterion_tests": sorted({t for c in task.criteria for t in c["check"]["tests"]}),
            "tests_added_by_the_change": added,
            "watched_after_merge": sorted({t for p in task.plans for t in p["body"].get("checks") or []}),
            "note": "criterion tests that already existed when the regression was introduced did not prevent it on "
                    "their own; they prevent recurrence only where CI runs them and a failure blocks the merge"},
        "open_findings": [f.key for f in audit.blocking(task)],
        "disposed_findings": disposed,
        "uncertainties": _texts(events, "uncertainties"),
        "blind_spots": _texts(events, "blind_spots"),
        "unresolved_questions": [{"seq": e["seq"], "kind": e["kind"], "text": e["body"].get("text")}
                                 for e in events if e["kind"] == "question"] + _texts(events, "unresolved_questions"),
    }
