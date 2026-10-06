"""The canonical event format and the append-only record store."""
from __future__ import annotations

import json
import multiprocessing

import pytest

from agent_ops import records, schema

T = "T-20261005-abcdef"
ACTOR = {"worker_id": "w1", "worker_type": "agent", "role": "implementer"}


def fixed_clock():
    n = iter(range(10**6))
    return lambda: f"2026-10-05T12:00:00.{next(n) % 1000:03d}Z"


def store(tmp_path):
    return records.Store(tmp_path / "records", clock=fixed_clock())


def note(s, i=0, task=T):
    return s.append(task, kind="observation", actor=ACTOR, basis="self_reported", body={"i": i})


# -- canonical form -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line,reason", [
    ('{"a":1,"a":2}', "duplicate key"), ('{"a":NaN}', "NaN"), ('{"a":Infinity}', "Infinity"),
    ('{"a":1.5}', "floats"), ('{"b":1,"a":2}', "canonical"), ('{"a": 1}', "canonical"), ("[1]", "object"),
    ("{", "not JSON"),
])
def test_strict_parsing_refuses_ambiguous_lines(line, reason):
    with pytest.raises(schema.SchemaError, match=reason):
        schema.parse_line(line)


def test_event_id_is_independent_of_key_order_and_excludes_itself():
    a = {"kind": "x", "body": {"b": 1, "a": "é"}}
    b = {"body": {"a": "é", "b": 1}, "kind": "x", "event_id": "ignored"}
    assert schema.event_id(a) == schema.event_id(b)
    assert schema.canonical(a) == '{"body":{"a":"é","b":1},"kind":"x"}'.encode()


def test_floats_cannot_enter_an_event(tmp_path):
    with pytest.raises(schema.SchemaError):
        store(tmp_path).append(T, kind="observation", actor=ACTOR, basis="self_reported", body={"ms": 1.5})


# -- the store ----------------------------------------------------------------------------------------------------------

def test_appends_are_chained_and_read_back(tmp_path):
    s = store(tmp_path)
    a, b = note(s, 0), note(s, 1)
    assert (a["seq"], a["prev"]) == (0, None) and (b["seq"], b["prev"]) == (1, a["event_id"])
    assert s.read(T) == [a, b]
    assert s.tasks() == [T]


def _worker(root, i):
    s = records.Store(root)
    for j in range(20):
        s.append(T, kind="observation", actor=ACTOR, basis="self_reported", body={"i": i, "j": j})


def test_concurrent_writers_from_several_processes_never_fork_the_chain(tmp_path):
    root = tmp_path / "records"
    ctx = multiprocessing.get_context("fork")
    procs = [ctx.Process(target=_worker, args=(root, i)) for i in range(6)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    events = records.Store(root).read(T)
    assert len(events) == 120 and [e["seq"] for e in events] == list(range(120))
    assert sorted((e["body"]["i"], e["body"]["j"]) for e in events) == [(i, j) for i in range(6) for j in range(20)]


def test_a_refused_event_is_recorded_as_a_refusal_and_not_appended(tmp_path):
    s = store(tmp_path)
    note(s)

    def guard(events, event):
        assert len(events) == 1 and event["seq"] == 1                      # the guard sees the log as it is now
        raise records.Refused("self_approval", "the implementer cannot verify its own patch")

    with pytest.raises(records.Refused):
        s.append(T, kind="verification.verdict", actor=ACTOR, basis="self_reported", body={"verdict": "accept"},
                 guard=guard)
    last = s.read(T)[-1]
    assert last["kind"] == "transition.refused" and last["body"]["code"] == "self_approval"
    assert last["body"]["attempted_kind"] == "verification.verdict" and last["body"]["attempted_body"] == {"verdict": "accept"}
    assert len(s.read(T)) == 2


def _rewrite(path, index, mutate, rechain=False):
    lines = path.read_text().splitlines()
    events = [json.loads(x) for x in lines]
    mutate(events[index])
    if rechain:
        prev = None
        for e in events:
            e["prev"] = prev
            e["body_sha256"] = schema.body_sha256(e["body"])
            e["event_id"] = schema.event_id(e)
            prev = e["event_id"]
    path.write_text("".join(schema.canonical(e).decode() + "\n" for e in events))


def test_an_edited_event_breaks_validation(tmp_path):
    s = store(tmp_path)
    for i in range(4):
        note(s, i)
    _rewrite(s.path(T), 2, lambda e: e["body"].update(i=99))
    with pytest.raises(records.LogError, match="line 3: body does not match"):
        s.read(T)


def test_rewrite_and_rechain_passes_the_chain_but_not_the_append_only_check(tmp_path):
    """The stated limit: the chain is unkeyed, so a writer that recomputes it after an edit produces a log that
    validates.  What catches it is the comparison with the committed copy (CI's prefix check)."""
    s = store(tmp_path)
    for i in range(4):
        note(s, i)
    committed = s.path(T).read_bytes()
    _rewrite(s.path(T), 1, lambda e: e["body"].update(i=99), rechain=True)
    assert [e["body"]["i"] for e in s.read(T)] == [0, 99, 2, 3]               # validates
    assert not records.is_append_only(committed, s.path(T).read_bytes())    # caught here


def test_a_deleted_event_breaks_the_sequence(tmp_path):
    s = store(tmp_path)
    for i in range(3):
        note(s, i)
    p = s.path(T)
    lines = p.read_text().splitlines()
    p.write_text(lines[0] + "\n" + lines[2] + "\n")
    with pytest.raises(records.LogError, match="line 2: seq at position 1"):
        s.read(T)


def test_a_torn_last_line_is_refused_and_blocks_appends(tmp_path):
    s = store(tmp_path)
    note(s)
    with open(s.path(T), "ab") as f:
        f.write(b'{"schema":"guppi')
    with pytest.raises(records.LogError, match="torn write"):
        s.read(T)
    with pytest.raises(records.LogError):
        note(s, 1)


def test_an_event_from_another_task_is_refused(tmp_path):
    s = store(tmp_path)
    other = "T-20261005-000000"
    note(s, 0, task=other)
    s.path(T).parent.mkdir(parents=True, exist_ok=True)
    s.path(T).write_bytes(s.path(other).read_bytes())
    with pytest.raises(records.LogError, match="another task"):
        s.read(T)


def test_extra_or_missing_envelope_fields_are_refused(tmp_path):
    s = store(tmp_path)
    note(s)
    _rewrite(s.path(T), 0, lambda e: e.update(extra=1), rechain=True)
    with pytest.raises(records.LogError, match="envelope"):
        s.read(T)


def test_export_only_ever_extends_the_committed_copy(tmp_path):
    s = store(tmp_path)
    repo = tmp_path / "repo"
    note(s, 0)
    dest = records.export(s, T, repo)
    first = dest.read_bytes()
    note(s, 1)
    records.export(s, T, repo)
    assert dest.read_bytes().startswith(first) and len(s.read(T)) == 2
    dest.write_bytes(first.replace(b'"i":0', b'"i":7'))                      # the committed copy differs from the store
    with pytest.raises(records.LogError, match="not a prefix"):
        records.export(s, T, repo)


def test_task_ids_are_checked_before_touching_the_filesystem(tmp_path):
    with pytest.raises(ValueError):
        store(tmp_path).path("../../etc/passwd")


def test_the_default_root_is_outside_the_repository_and_shared_by_its_worktrees(tmp_path, monkeypatch):
    from agent_ops.experiment import sandbox
    monkeypatch.delenv(records.RECORDS_ENV, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    sb = sandbox.create(tmp_path / "repo")
    wt = sandbox.worktree(sb, tmp_path / "wt", "agent/x/y")
    root = records.default_root(sb.path)
    assert root == records.default_root(wt) and root.parent == tmp_path / "state" / "guppi-agentops"
    assert sb.path not in root.parents and wt not in root.parents
    monkeypatch.setenv(records.RECORDS_ENV, str(tmp_path / "elsewhere"))
    assert records.default_root(wt) == tmp_path / "elsewhere"


# -- secrets, personal data, expunge, links -------------------------------------------------------------------------------

FAKE = "ghp_" + "Z9" * 15                                   # assembled at run time: no literal token in the repository


def test_a_secret_in_an_event_is_refused_and_the_refusal_does_not_contain_it(tmp_path):
    s = store(tmp_path)
    note(s)
    with pytest.raises(records.Refused, match="sensitive_content"):
        s.append(T, kind="observation", actor=ACTOR, basis="self_reported", body={"text": f"used {FAKE} to log in"})
    raw = s.path(T).read_text()
    assert FAKE not in raw and FAKE[4:20] not in raw
    last = s.read(T)[-1]
    assert last["kind"] == "transition.refused" and last["body"]["paths"] == ["$.body.text"]
    assert last["body"]["detectors"] == ["github_token"] and "attempted_body" not in last["body"]


def test_a_secret_held_in_the_environment_is_refused_whatever_its_shape(tmp_path, monkeypatch):
    from agent_ops import redact
    value = "q7-" + "unshaped" * 3
    redact.load_known_values({"HOUSEHOLD_HUB_TOKEN": value})
    try:
        s = store(tmp_path)
        note(s)
        with pytest.raises(records.Refused):
            s.append(T, kind="observation", actor=ACTOR, basis="self_reported", body={"text": f"hub said {value}"})
        assert value not in s.path(T).read_text()
    finally:
        redact.load_known_values()


def test_household_personal_data_is_refused(tmp_path):
    s = store(tmp_path)
    note(s)
    with pytest.raises(records.Refused, match="private_ipv4"):
        s.append(T, kind="observation", actor=ACTOR, basis="self_reported", body={"text": "the hub at 192.168.1.37"})
    with pytest.raises(records.Refused, match="email"):
        s.append(T, kind="observation", actor=ACTOR, basis="self_reported", body={"text": "ask alice@household.test"})
    s.append(T, kind="observation", actor=ACTOR, basis="self_reported", body={"text": "sandbox@example.invalid is fine"})


def test_an_expunge_keeps_the_chain_replays_and_needs_the_owners_decision(tmp_path):
    """The procedure end to end: a free-text event that leaked something is named by the owner's expunge decision,
    its body is replaced by the marker, and the log still validates, replays and only extends its committed copy.
    Without the decision the marker is invalid; a kind whose body drives state cannot be expunged at all."""
    from agent_ops import machine
    from agent_ops.experiment import world as W
    w = W.make_world(tmp_path)
    W.report_and_triage(w)
    run = W.reproduce(w)
    obs = w.rec["investigator"].event("observation", {"text": "notes that should not have been written"})
    with pytest.raises(records.Refused) as exc:
        w.owner_decides("owner.decision", {"decision": "expunge", "event_id": run["event_id"], "reason": "no"})
    assert exc.value.code == "not_expungeable"
    w.owner_decides("owner.decision", {"decision": "expunge", "event_id": obs["event_id"], "reason": "a leak"})
    path = w.store.path(W.TASK)
    before = path.read_bytes()
    lines = before.decode().splitlines()
    i = next(n for n, ln in enumerate(lines) if json.loads(ln)["event_id"] == obs["event_id"])
    lines[i] = records.expunge_line(lines[i])
    after = ("\n".join(lines) + "\n").encode()
    path.write_bytes(after)
    events = w.store.read(W.TASK)                                       # ids and chain still verify
    assert events[i]["body"] == records.EXPUNGED and events[i]["event_id"] == obs["event_id"]
    assert machine.replay(W.TASK, events).state == "REPRODUCED"         # and the log replays
    assert records.append_only_with_expunges(before, after, {obs["event_id"]})
    assert not records.append_only_with_expunges(before, after, set())
    # the log as it stood before the decision, with the marker: invalid
    with pytest.raises(records.LogError) as err:
        records.validate(lines[:i + 1], W.TASK)
    assert "no owner decision" in str(err.value)


def test_a_symbolic_link_in_place_of_a_log_is_refused(tmp_path):
    s = store(tmp_path)
    s.path(T).parent.mkdir(parents=True)
    (tmp_path / "elsewhere.jsonl").write_text("")
    s.path(T).symlink_to(tmp_path / "elsewhere.jsonl")
    with pytest.raises(OSError):
        note(s)
    with pytest.raises(OSError):
        s.read(T)


def test_export_refuses_a_symbolic_link_destination(tmp_path):
    s = store(tmp_path)
    note(s)
    repo = tmp_path / "repo"
    (repo / records.EXPORT_DIR).mkdir(parents=True)
    target = tmp_path / "planted"
    (repo / records.EXPORT_DIR / f"{T}.jsonl").symlink_to(target)
    with pytest.raises(OSError):
        records.export(s, T, repo)
    assert not target.exists()


def test_a_seeded_secret_printed_by_a_recorded_command_never_reaches_the_log(tmp_path, monkeypatch):
    """End to end: a fake credential in the worker's environment, printed by the command the recorder runs, appears in
    no event, neither raw nor encoded, and the output hash is of the scrubbed text, not of the raw bytes."""
    import base64
    import hashlib
    import sys
    from agent_ops import redact
    from agent_ops.experiment import world as W
    value = "fakeHubToken-" + "Q9z" * 8
    monkeypatch.setenv("HUB_ACCESS_TOKEN", value)
    redact.load_known_values()
    try:
        s = store(tmp_path)
        rec = W.Recorder(s, T, ACTOR)
        rec.report("t", "o", synthetic=True)
        owner = W.Recorder(s, T, {"worker_id": "h", "principal": "harness", "worker_type": "script"})
        owner.owner("role.assigned", {"worker_id": "w1", "principal": "agent:w1", "role": "investigator"},
                    synthetic_owner="synthetic-owner")
        worker = W.Recorder(s, T, {"worker_id": "w1", "principal": "agent:w1", "worker_type": "script",
                                   "session": {"id": "s-w1"}})
        ev = worker.run([sys.executable, "-c", "import os; print('token is', os.environ['HUB_ACCESS_TOKEN'])"],
                        cwd=tmp_path, purpose="explore", expect="pass", junit=False)
        raw = s.path(T).read_text()
        for form in (value, base64.b64encode(value.encode()).decode()[4:-4], value.encode().hex()):
            assert form not in raw
        assert set(ev["body"]["stdout"]) == {"sha256", "bytes", "lines"}       # no output text is recorded at all
        assert ev["body"]["stdout"]["sha256"] != hashlib.sha256(f"token is {value}\n".encode()).hexdigest()
    finally:
        redact.load_known_values()


def test_export_rescans_and_refuses_a_log_holding_a_secret(tmp_path):
    s = store(tmp_path)
    note(s)
    lines = s.path(T).read_text().splitlines()
    ev = json.loads(lines[0])
    ev["body"] = {"i": 0, "leak": FAKE}                       # written around the recorder, chain recomputed
    ev["body_sha256"] = schema.body_sha256(ev["body"])
    ev["event_id"] = schema.event_id(ev)
    s.path(T).write_text(schema.canonical(ev).decode() + "\n")
    with pytest.raises(records.LogError, match="sensitive content"):
        records.export(s, T, tmp_path / "repo")
