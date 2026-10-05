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


def generate(task: machine.Task) -> dict[str, Any]:
    events = task.events
    by_id = {e["event_id"]: e for e in events}
    hyps = [e for e in events if e["kind"] == "hypothesis"]
    first = hyps[0]["body"] if hyps else None
    changes = [{"seq": e["seq"], "hypothesis_id": e["body"]["hypothesis_id"], "status": e["body"]["status"],
                "by": task.principal_of(e), "because": [{"seq": by_id[b]["seq"], "kind": by_id[b]["kind"]}
                                                        for b in e["body"].get("because") or [] if b in by_id]}
               for e in events if e["kind"] == "hypothesis.status"]
    supported = [h for h in task.hypotheses.values() if h["status"] == "supported"]
    open_h = [h for h in task.hypotheses.values() if h["status"] == "open"]
    failed = ([{"seq": e["seq"], "what": "verdict reject", "by": task.principal_of(e), "reason": e["body"].get("reason")}
               for e in task.verdicts if e["body"]["verdict"] == "reject"]
              + [{"seq": e["seq"], "what": f"refused {e['body'].get('attempted_kind')}", "code": e["body"]["code"],
                  "by": e["actor"].get("principal") or e["actor"].get("worker_id")} for e in task.refusals]
              + [{"seq": e["seq"], "what": "run failed unexpectedly", "argv": " ".join(e["body"]["argv"])[:160]}
                 for e in task.runs if audit._unexpected(e)])
    return {
        "schema": SCHEMA,
        "task_id": task.task_id,
        "log_head": {"seq": events[-1]["seq"], "event_id": events[-1]["event_id"]} if events else None,
        "state": task.state,
        "initial_belief": {"hypothesis_id": first["hypothesis_id"], "claim": first["claim"], "cause": first["cause"]}
        if first else None,
        "belief_changes": changes,
        "cause": [{"hypothesis_id": h["id"], "location": h["location"], "basis": "supported by a recorded run"}
                  for h in supported] or None,
        "unresolved_hypotheses": [h["id"] for h in open_h],
        "failed_attempts": sorted(failed, key=lambda f: f["seq"]),
        "timeline": [{"seq": t["seq"], "from": t["body"]["from"], "to": t["body"]["to"], "by": task.principal_of(t)}
                     for t in task.transitions],
        "owner_decisions": [{"seq": e["seq"], "kind": e["kind"], "verified": task.is_verified(e["event_id"])}
                            for e in events if e["kind"] in machine.OWNER_KINDS],
        "tests_preventing_recurrence": sorted({t for c in task.criteria for t in c["check"]["tests"]}),
        "open_findings": [f.key for f in audit.blocking(task)],
        "blind_spots": sorted({b for e in events for b in (e["body"].get("blind_spots") or []) if isinstance(b, str)}),
        "unresolved_questions": [e["body"].get("text") for e in events if e["kind"] == "question"],
    }
