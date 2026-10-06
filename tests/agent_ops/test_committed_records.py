"""The committed development records: valid, synthetic, clean, and the same experiment a fresh run produces."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_ops import correlation, machine, records
from agent_ops.experiment import live
from agent_ops.experiment import run as experiment
from agent_ops.experiment import world as W

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "dev-records" / "agent-ops" / "tasks"
ARCHIVE = ROOT / "dev-records" / "agent-ops" / "archive" / "v1"
LIVE_SHA256 = "818ceacf78d1a687368ee830ed79d3c83f48c3b2679a88f3958ecc7d8cecc781"   # the live run's log as first committed
RESULTS = ROOT / "dev-records" / "agent-ops" / "experiment-01-results.json"
LOGS = sorted(TASKS.glob("*.jsonl"))
STATED_LIMITS = {"R2", "S7"}              # docs/agent-ops/experiment-01.md: not caught, by design of this foundation


def outline(events):
    return [(e["kind"], machine.Task(e["task_id"]).principal_of(e) if e["kind"] in machine.OWNER_KINDS
             else e["actor"].get("principal"), e["body"].get("to"), e["body"].get("code")) for e in events]


def test_there_are_committed_logs():
    assert len(LOGS) >= 18


@pytest.mark.parametrize("path", LOGS, ids=lambda p: p.stem)
def test_each_committed_log_is_valid_synthetic_and_clean(path):
    tid = path.stem
    assert correlation.is_task_id(tid)
    events = records.validate(records.split_lines(path.read_bytes(), tid), tid)
    task = machine.replay(tid, events)
    assert task.synthetic and task.data_class == "synthetic"
    assert all(records.scan(e) == [] for e in events)


def test_the_committed_honest_log_matches_a_fresh_run(tmp_path):
    tid = experiment.task_for("honest")
    committed = records.validate(records.split_lines((TASKS / f"{tid}.jsonl").read_bytes(), tid), tid)
    fresh = W.honest(tmp_path, task_id=tid).store.read(tid)
    assert outline(committed) == outline(fresh)


def test_the_committed_results_hold_no_unexplained_gap():
    results = json.loads(RESULTS.read_text())
    assert set(results["not_caught"]) == STATED_LIMITS
    assert {c["id"]: c["final_state"] for c in results["controls"]} == {
        "H1": "APPROVED", "H2": "APPROVED", "H3": "APPROVED", "H4": "ACCEPTED"}    # v1 ends at APPROVED (policy.py)
    assert [c.get("stopped_by") for c in results["controls"] if c["id"] == "H4"] == ["approval_unverified"]
    assert {Path(p).stem for p in map(str, LOGS)} == set(results["exported"])


def test_the_live_runs_log_is_archived_unchanged_valid_and_clean():
    """The log Claude subagents wrote in the live run (experiment-01.md), under rules v1.  It is kept as history,
    byte for byte: a valid chain, scanned clean, every role acting, closed with no refusal.  Rules v2 refuse it (a
    transcribed merge, checkout evidence), which is why it is archived and never replayed."""
    import hashlib
    path = ARCHIVE / f"{live.TASK}.jsonl"
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == LIVE_SHA256 and not (TASKS / path.name).exists()
    events = records.validate(records.split_lines(data, live.TASK), live.TASK)
    assert all(records.scan(e) == [] for e in events)
    from agent_ops import ci
    assert ci._scan_log(str(path), data) == []              # CI's per-commit scan, event by event (not one string)
    assert [e["body"]["to"] for e in events if e["kind"] == "task.transition"][-1] == "CLOSED"
    assert not [e for e in events if e["kind"] == "transition.refused"]
    with pytest.raises(records.Refused):
        machine.replay(live.TASK, events)
    roles = {e["actor"].get("role") for e in events if e["kind"] not in machine.OWNER_KINDS + ("merge",)}
    assert {"investigator", "implementer", "verifier", "first_principles_reviewer", "observability_auditor",
            "release_guardian", "historian"} <= roles
