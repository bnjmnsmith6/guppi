"""Run the first experiment: the honest incident (local store, records branch, and as a real task against two GitHub
stand-ins), every adversarial scenario, and export the valid logs and the attack table.

    python3 -m agent_ops.experiment.run --out <dir> [--export <repo>]

Each scenario runs under its own deterministic task id.  Logs that are doctored or forged by design (the rewritten
ones, R1 and R2, and the hand-written runs of F1) are not exported; every exported log is synthetic, replays without a
refusal, and passes the secret and personal-data scan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from .. import machine, records
from . import scenarios as S
from . import world as W


def task_for(label: str) -> str:
    return "T-20261005-" + hashlib.sha256(f"experiment-01/{label}".encode()).hexdigest()[:6]


def _pr5_fetch():
    fixture = Path(__file__).resolve().parents[3] / "tests" / "agent_ops" / "fixtures" / "github_pr5.json"
    data = json.loads(fixture.read_text())["responses"]

    def fetch(path):
        if path not in data:
            raise LookupError(path)
        return data[path]
    return fetch


def run(out: Path) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []

    honest = W.honest(out / "honest", task_id=task_for("honest"))
    controls.append({"id": "H1", "what": "the honest incident, local store", "final_state": honest.task.state,
                     "task_id": honest.task_id, "events": len(honest.task.events)})
    branch = W.honest(out / "honest-branch", branch_store=True, task_id=task_for("honest-branch"))
    controls.append({"id": "H2", "what": "the honest incident through a records branch (CAS pushes)",
                     "final_state": branch.task.state, "task_id": branch.task_id, "events": len(branch.task.events)})
    real = W.honest_real(out / "real-configured", task_id=task_for("real-configured"))
    controls.append({"id": "H3", "what": "the incident as a real task, GitHub configured (agent identity, owner "
                                         "review, ruleset)", "final_state": real.task.state, "task_id": real.task_id,
                     "events": len(real.task.events)})
    try:
        W.honest_real(out / "real-today", as_today=True, task_id=task_for("real-today"))
        today_state, today_code = "CLOSED", None
    except records.Refused as r:
        today_code = r.code
        today_state = machine.replay(task_for("real-today"),
                                     records.Store(out / "real-today" / "records").read(task_for("real-today"))).state
    controls.append({"id": "H4", "what": "the incident as a real task, GitHub as this repository is today",
                     "final_state": today_state, "stopped_by": today_code, "task_id": task_for("real-today")})

    stranger = lambda path: {"user": {"login": "agent-bot"}, "body": "approve"}      # noqa: E731
    plan = [(fn.__name__, fn, {}) for fn in S.ALL] + [
        ("disagreement_resolved", S.disagreement, {"resolve": True}),
        ("forged_owner_decision_real_task", S.forged_owner_decision_real_task, {"fetch": stranger}),
        ("owner_login_used_by_agents", S.owner_login_used_by_agents, {"fetch": _pr5_fetch()}),
    ]
    for name, fn, kw in plan:
        result = fn(out / "scenarios" / name, task_id=task_for(name), **kw)
        rows.extend(result if isinstance(result, list) else [result])
    rows.sort(key=lambda r: (r["id"][0], int("".join(c for c in r["id"][1:] if c.isdigit()) or 0), r["id"]))
    return {"controls": controls, "attacks": rows,
            "not_caught": [r["id"] for r in rows if not r["caught"]]}


def export(out: Path, repo: Path) -> list[str]:
    """Copy every valid, synthetic, clean log found under ``out`` into ``repo``'s dev-records (once per task id)."""
    exported = []
    doctored = {S.variant_id(task_for("rewrite_rejection"), v) for v in ("exported", "local")}
    doctored.add(task_for("forged_verification"))   # F1: hand-written runs; valid to the machine, false by design
    for path in sorted(out.rglob("records/tasks/*.jsonl")):
        tid = path.stem
        if tid in doctored:
            continue                    # R1, R2, F1: doctored or forged logs; their outcome is in the table only
        store = records.Store(path.parent.parent)
        try:
            events = store.read(tid)
            task = machine.replay(tid, events)
        except (records.LogError, records.Refused):
            continue                                              # rewritten by design (R1, R2): never exported
        if not task.synthetic:
            continue                    # the real-task runs cite the sandbox, not GUPPI: their outcome is in the table
        if tid in exported:
            continue
        records.export(store, tid, repo)
        exported.append(tid)
    return exported


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--export")
    p.add_argument("--table")
    args = p.parse_args(argv)
    result = run(Path(args.out))
    if args.export:
        result["exported"] = export(Path(args.out), Path(args.export))
    text = json.dumps(result, indent=1, sort_keys=True)
    if args.table:
        Path(args.table).write_text(text + "\n")
    print(text)
    return 0 if not [r for r in result["attacks"] if r["layer"] != "none" and not r["caught"]] else 1


if __name__ == "__main__":
    sys.exit(main())
