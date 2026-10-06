"""What v1 disables, under the owner's hard stop after the final round's verification (architecture.md section 17).

The final round's verification confirmed majors in merge observation (V2-MERGE-01 to 03, V2-INTEGRATION-01), in the
recording of command lines and environment values (V2-RECORDS-01, 02), and in the open log archive (V2-INTEGRATION-02).
The owner directed that a capability with an open major be disabled in v1, not patched.  These tests run with v1's
defaults (no switch turned on) and pin that each capability is off and fails closed with a typed result."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from agent_ops import ci, machine, policy, records, schema
from agent_ops.experiment import world as W

ROOT = Path(__file__).resolve().parents[2]


def test_the_v1_defaults_are_what_the_documents_say():
    assert policy.MERGE_OBSERVATION_ENABLED is False
    live = ROOT / "dev-records" / "agent-ops" / "archive" / "v1" / "T-20261005-11e0a1.jsonl"
    assert policy.ARCHIVED_LOGS == {"dev-records/agent-ops/archive/v1/T-20261005-11e0a1.jsonl":
                                    hashlib.sha256(live.read_bytes()).hexdigest()}


@pytest.fixture(scope="module")
def approved(tmp_path_factory):
    """The honest incident in v1: it ends at APPROVED, and the owner has merged in the sandbox."""
    w = W.honest(tmp_path_factory.mktemp("v1"))
    assert w.task.state == "APPROVED"
    W.owner_merges(w)
    return w


def _copy(tmp_path, w: W.World) -> records.Store:
    store = records.Store(tmp_path / "records")
    store.path(W.TASK).parent.mkdir(parents=True, exist_ok=True)
    store.path(W.TASK).write_bytes(w.store.path(W.TASK).read_bytes())
    return store


@pytest.mark.parametrize("body", [{}, {"head": ["x"]}, "observed", None, [], 7])
def test_any_merge_record_is_a_typed_refusal_when_written(tmp_path, approved, body):
    """No writer and no body gets a merge record into a v1 log: the refusal comes before the body is read."""
    store = _copy(tmp_path, approved)
    for role in ("release_guardian", "implementer"):
        with pytest.raises(records.Refused) as exc:
            store.append(W.TASK, kind="merge.observed", actor=W.actor(role), basis="external", body=body, refs={},
                         guard=machine.guard)
        assert exc.value.code in ("merge_disabled", "guard_error"), exc.value.code
    assert not machine.replay(W.TASK, store.read(W.TASK)).merges


@pytest.mark.parametrize("body", [{"head": ["x"]}, [], None, "observed", 7])
def test_a_hand_written_merge_record_is_a_typed_refusal_on_replay(tmp_path, approved, body):
    """V2-MERGE-01: a merge.observed whose body was not an object crashed replay and CI.  In v1 the kind is refused
    before its body is read, so replay raises Refused, never AttributeError (CI reports a refusal as a problem)."""
    store = _copy(tmp_path, approved)
    events = store.read(W.TASK)
    ev = records.seal(lambda: "2026-10-05T13:00:00.000Z", W.TASK, events, kind="merge.observed",
                      actor=W.actor("release_guardian"), basis="external", body=body, refs={}, origin=None, repo=None)
    with store.path(W.TASK).open("ab") as f:
        f.write(schema.canonical(ev) + b"\n")
    with pytest.raises(records.Refused) as exc:
        machine.replay(W.TASK, store.read(W.TASK))
    assert exc.value.code == "merge_disabled"


def test_merged_is_a_typed_refusal(tmp_path, approved):
    store = _copy(tmp_path, approved)
    with pytest.raises(records.Refused) as exc:
        W.Recorder(store, W.TASK, W.actor("release_guardian")).transition("APPROVED", "MERGED", "the owner merged")
    assert exc.value.code == "merge_disabled" and "ends at APPROVED" in exc.value.detail


def test_no_argument_text_and_no_environment_value_reach_a_record(approved):
    """V2-RECORDS-01, 02: every run of the honest incident records the program name and placeholders, and no
    environment value but the task id."""
    runs = [e for e in approved.store.read(W.TASK) if e["kind"] == "run"]
    assert runs
    for r in runs:
        assert set(r["body"]["argv"][1:]) <= {"[OMITTED]"}
        assert all(v is None for k, v in r["body"]["env"]["vars"].items() if k != "GUPPI_AGENT_TASK")


def test_an_unpinned_archived_log_fails_ci(tmp_path):
    """V2-INTEGRATION-02: CI accepted any rule-violating log placed under archive/v<N>/.  v1 accepts only the logs
    policy.py pins by sha256; anything else there is a problem, whatever it holds."""
    import subprocess
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    import shutil
    shutil.copytree(ROOT / "tools" / "agent_ops", repo / "tools" / "agent_ops",
                    ignore=shutil.ignore_patterns("__pycache__"))
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": "/usr/bin:/bin"}

    def git(*a):
        return subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True, env=env).stdout
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "main with the validator")
    base = git("rev-parse", "HEAD").strip()
    forged = repo / "dev-records" / "agent-ops" / "archive" / "v2" / "T-20261007-0a0b0c.jsonl"
    forged.parent.mkdir(parents=True)
    forged.write_text("")                                   # any content: it is not pinned
    git("add", "-A")
    git("commit", "-qm", "an archive")
    report = ci.check(repo, base, "HEAD")
    assert not report["ok"] and any("not an archived log pinned in policy.py" in p for p in report["problems"])


def test_a_hand_written_non_object_body_of_another_kind_never_passes_ci(tmp_path, approved):
    """Residual (stated, not fixed under the hard stop): records.validate does not require an event's body to be an
    object, so a hand-written log whose task.transition body is a list makes replay raise rather than refuse.  It
    never passes: replay, and so CI, fails.  The proposed fix (refuse a non-object body in records.validate) is the
    owner's to decide."""
    store = _copy(tmp_path, approved)
    events = store.read(W.TASK)
    ev = records.seal(lambda: "2026-10-05T13:00:00.000Z", W.TASK, events, kind="task.transition",
                      actor=W.actor("release_guardian"), basis="self_reported", body=[], refs={}, origin=None,
                      repo=None)
    with store.path(W.TASK).open("ab") as f:
        f.write(schema.canonical(ev) + b"\n")
    with pytest.raises(Exception):
        machine.replay(W.TASK, store.read(W.TASK))
