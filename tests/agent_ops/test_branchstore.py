"""The canonical log on a records-only branch: compare-and-swap appends, rewrite detection, refusals that reach the
remote, and the honest incident run end to end through it."""
from __future__ import annotations

import os
import subprocess
import threading

import pytest

from agent_ops import branchstore, machine, records
from agent_ops.experiment import sandbox
from agent_ops.experiment import world as W

T = "T-20261005-abcdef"
A = {"worker_id": "w", "principal": "p", "worker_type": "script", "role": "x"}
GIT_ID = {"GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@example.invalid", "GIT_COMMITTER_NAME": "x",
          "GIT_COMMITTER_EMAIL": "x@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "PATH": os.environ["PATH"]}


@pytest.fixture()
def origin(tmp_path):
    sb = sandbox.create(tmp_path / "sandbox")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(sb.path), str(bare)], check=True)
    return bare


def store(tmp_path, origin, name):
    return branchstore.BranchStore(str(origin), tmp_path / name)


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, env=GIT_ID).stdout


def test_writers_on_separate_clones_race_into_one_linear_chain(tmp_path, origin):
    writers = [store(tmp_path, origin, f"clone{i}") for i in range(3)]
    errors = []

    def work(i):
        try:
            for j in range(5):
                writers[i].append(T, kind="observation", actor=A, basis="self_reported", body={"i": i, "j": j})
        except Exception as exc:                                       # noqa: BLE001
            errors.append(repr(exc))

    threads = [threading.Thread(target=work, args=(i,)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    events = writers[0].read(T)
    assert [e["seq"] for e in events] == list(range(15))
    assert sorted((e["body"]["i"], e["body"]["j"]) for e in events) == [(i, j) for i in range(3) for j in range(5)]
    # one commit per event, each with its anchor trailer; the branch differs from main only by the log
    log = git("--git-dir", str(origin), "log", "--format=%(trailers:key=Agent-Log-Head,valueonly)",
              f"main..{branchstore.BRANCH_PREFIX}{T}").split()
    assert sorted(log, key=lambda s: int(s.split(":")[0])) == [f"{e['seq']}:{e['event_id']}" for e in events]
    changed = git("--git-dir", str(origin), "diff", "--name-only", "main", f"{branchstore.BRANCH_PREFIX}{T}").split()
    assert changed == [f"dev-records/agent-ops/tasks/{T}.jsonl"]


def _rewrite_tip(tmp_path, origin, drop_last):
    clone = tmp_path / "rewriter"
    git("clone", "-q", "-b", branchstore.BRANCH_PREFIX + T, str(origin), str(clone))
    p = clone / "dev-records" / "agent-ops" / "tasks" / f"{T}.jsonl"
    p.write_text("".join(p.read_text().splitlines(keepends=True)[:-drop_last]))
    git("-C", str(clone), "commit", "-qam", "tidy", "--amend")
    git("-C", str(clone), "push", "-qf", "origin", "HEAD")


def test_a_rewritten_records_branch_is_refused_by_every_reader(tmp_path, origin):
    early, late = store(tmp_path, origin, "early"), store(tmp_path, origin, "late")
    for i in range(4):
        early.append(T, kind="observation", actor=A, basis="self_reported", body={"i": i})
    for i in range(4, 6):
        late.append(T, kind="observation", actor=A, basis="self_reported", body={"i": i})
    _rewrite_tip(tmp_path, origin, drop_last=2)                       # removes the two events 'early' never read
    for reader in (early, late, store(tmp_path, origin, "fresh")):
        with pytest.raises(branchstore.Rewritten):
            reader.read(T)
    with pytest.raises(branchstore.Rewritten):
        early.append(T, kind="observation", actor=A, basis="self_reported", body={"i": 9})


def test_a_whole_branch_rebuilt_from_main_is_caught_only_by_a_reader_that_saw_it_before(tmp_path, origin):
    """The stated limit: a branch re-created from main with every commit append-only looks valid to a reader that
    never saw it.  A reader that saw an earlier tip refuses it.  Push CI refuses a push that does not extend the
    previous tip, but a branch deleted and created again has no previous tip to compare with."""
    seen = store(tmp_path, origin, "seen")
    for i in range(3):
        seen.append(T, kind="observation", actor=A, basis="self_reported", body={"i": i})
    git("--git-dir", str(origin), "update-ref", "-d", f"refs/heads/{branchstore.BRANCH_PREFIX}{T}")
    rebuilt = store(tmp_path, origin, "rebuilder")
    for i in (0, 2):                                                   # event 1 is gone
        rebuilt.append(T, kind="observation", actor=A, basis="self_reported", body={"i": i})
    assert len(store(tmp_path, origin, "fresh").read(T)) == 2        # not caught by a fresh reader
    with pytest.raises(branchstore.Rewritten):
        seen.read(T)


def test_a_refusal_reaches_the_remote_before_it_is_raised(tmp_path, origin):
    s = store(tmp_path, origin, "w")
    s.append(T, kind="observation", actor=A, basis="self_reported", body={"i": 0})

    def guard(events, event):
        raise records.Refused("self_approval", "no")

    with pytest.raises(records.Refused):
        s.append(T, kind="verification.verdict", actor=A, basis="self_reported", body={"verdict": "accept"},
                 guard=guard)
    other = store(tmp_path, origin, "other")
    assert other.read(T)[-1]["kind"] == "transition.refused"


def test_a_decision_on_a_stale_view_is_refused(tmp_path, origin):
    a, b = store(tmp_path, origin, "a"), store(tmp_path, origin, "b")
    first = a.append(T, kind="observation", actor=A, basis="self_reported", body={"i": 0})
    b.append(T, kind="review", actor=A, basis="self_reported", body={"lens": "x"})          # a gate-relevant event
    with pytest.raises(records.Refused) as exc:
        a.append(T, kind="verification.verdict", actor=A, basis="self_reported", body={"verdict": "accept"},
                 based_on=first["event_id"])
    assert exc.value.code == "stale_view"
    ok = a.append(T, kind="observation", actor=A, basis="self_reported", body={"i": 1},
                  based_on=a.read(T)[-1]["event_id"])
    assert ok["refs"]["based_on"]


def test_the_honest_incident_closes_through_the_records_branch(tmp_path, merges_enabled):
    w = W.honest(tmp_path, branch_store=True)
    task = machine.replay(W.TASK, w.store.read(W.TASK))
    assert task.state == "CLOSED"
    origin = tmp_path / "origin.git"
    changed = git("--git-dir", str(origin), "diff", "--name-only", "main",
                  f"{branchstore.BRANCH_PREFIX}{W.TASK}").split()
    assert changed == [f"dev-records/agent-ops/tasks/{W.TASK}.jsonl"]
