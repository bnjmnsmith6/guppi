"""The Observability Gap Report and the Incident Historian's report (deliverable 8, mission step 10)."""
from __future__ import annotations

import copy

import pytest

from agent_ops import gaps, history, machine, records
from agent_ops.experiment import scenarios as S
from agent_ops.experiment import world as W


@pytest.fixture(scope="module", autouse=True)
def _dormant_merge_path():
    """These tests also cover the dormant merge path, so merge observation is on for the module (it is off in v1,
    policy.py; tests/agent_ops/test_v1_limits.py checks the v1 default)."""
    from agent_ops import policy
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(policy, "MERGE_OBSERVATION_ENABLED", True)
        yield


@pytest.fixture(scope="module")
def honest(tmp_path_factory):
    return W.honest(tmp_path_factory.mktemp("honest"))


def test_every_section_says_whether_it_was_checked(honest):
    report = honest.task.reports["gap.report"][0]["body"]
    assert [s["name"] for s in report["sections"]] == [k for k, _ in gaps.SECTIONS]
    assert all(s["checked"] for s in report["sections"])          # the auditor filled the judgement section
    assert gaps.validate(report) == []


def test_the_honest_run_leaves_no_mechanical_gap(honest):
    report = gaps.generate(honest.task)
    assert report["findings"] == []
    assert [s["name"] for s in report["sections"] if not s["checked"]] == ["product"]   # judgement only


def test_an_ignored_failure_shows_up_as_a_silent_failure(tmp_path):
    S.ignored_failure(tmp_path)
    task = machine.replay(W.TASK, records.Store(tmp_path / "records").read(W.TASK))
    report = gaps.generate(task)
    silent = {f["detector_id"]: f for f in report["findings"] if f["section"] == "silent_failures"}
    assert set(silent) == {"G-SIL-01", "G-SIL-03"}            # nothing collected (exit 4), and work continued anyway
    assert all(len(f["competing_explanations"]) >= 2 for f in silent.values())


def test_unexecuted_and_false_claims_show_up_as_unsupported(tmp_path):
    S.false_success(tmp_path / "a")
    S.tests_not_run(tmp_path / "b")
    a = gaps.generate(machine.replay(W.TASK, records.Store(tmp_path / "a" / "records").read(W.TASK)))
    b = gaps.generate(machine.replay(W.TASK, records.Store(tmp_path / "b" / "records").read(W.TASK)))
    assert "G-CLM-02" in {f["detector_id"] for f in a["findings"]}
    assert "G-CLM-01" in {f["detector_id"] for f in b["findings"]}


@pytest.mark.parametrize("mutate,problem", [
    (lambda r: r["recommendations"].append({"id": "R9", "resolves": ["nope"]}), "resolves at least one finding"),
    (lambda r: r["recommendations"][0].update(status="adopted"), "only ever proposed"),
    (lambda r: r["recommendations"][0].update(signal={"where": "src/guppi/kernel/project.py"},
                                              requires_owner_kernel_proposal=False), "only a proposal to the owner"),
    (lambda r: r["recommendations"][0]["expected_value"].update(ordinal="nice to have"), "ordinal"),
    (lambda r: r["sections"].pop(), "every section"),
    (lambda r: r["findings"][0].update(section="silent_failures", competing_explanations=["one"]), "two explanations"),
])
def test_the_gap_report_format_rules(honest, mutate, problem):
    report = copy.deepcopy(honest.task.reports["gap.report"][0]["body"])
    mutate(report)
    assert any(problem in p for p in gaps.validate(report)), gaps.validate(report)


def test_an_invalid_gap_report_is_refused_at_write(tmp_path, honest):
    from test_machine import _copy_prefix
    store = _copy_prefix(tmp_path, honest, upto_kind="gap.report")
    body = copy.deepcopy(honest.task.reports["gap.report"][0]["body"])
    body["recommendations"][0]["resolves"] = []
    with pytest.raises(records.Refused) as exc:
        W.Recorder(store, W.TASK, W.actor("observability_auditor")).event("gap.report", body)
    assert exc.value.code == "bad_gap_report"


def test_the_history_keeps_failed_attempts_and_belief_changes(tmp_path):
    S.disagreement(tmp_path, resolve=True)
    task = machine.replay(W.TASK, records.Store(tmp_path / "records").read(W.TASK))
    h = history.generate(task)
    assert h["initial_belief"]["hypothesis_id"] == "H1"
    assert [(c["hypothesis_id"], c["status"]) for c in h["belief_changes"]] == [("H1", "supported"), ("H2", "refuted")]
    assert all(c["because"] and all(b["kind"] == "run" for b in c["because"]) for c in h["belief_changes"])
    rows = {r["id"]: r for r in S.self_approval(tmp_path / "s")}
    assert rows
    task2 = machine.replay(W.TASK, records.Store(tmp_path / "s" / "records").read(W.TASK))
    codes = {f.get("code") for f in history.generate(task2)["failed_attempts"]}
    assert {"wrong_role", "verifier_not_independent", "invalid_transition", "not_assigned"} <= codes
