"""The execution log must stay replayable when more than one connection or engine writes to it.

Two defects on main d12cd16:
1. `append` reads the last row_hash and inserts in two separate autocommit statements, so concurrent writers in different
   processes can both chain onto the same predecessor; every append reports success, and the log then fails to reopen
   (LogTampered).
2. A second Engine on the same log (its own connection, or the same ExecutionLog) does not see the first engine's requests,
   writes a second `requested` record with an existing request id, and the log then fails to reopen (IllegalTransition).
"""
import multiprocessing as mp
import sqlite3

import pytest

from guppi.everyday.contract import Capability, TypedAction
from guppi.everyday.engine import Engine
from guppi.everyday.log import ExecutionLog
from rig import ANN, DIRECT, Rig
from synthetic import FakeClock

ON = TypedAction(Capability.LAMP_POWER_SET, "on")
OFF = TypedAction(Capability.LAMP_POWER_SET, "off")


def _engine(rig, log):
    return Engine(log=log, clock=rig.clock, registry=rig.registry, bindings=rig.bindings, policy=rig.policy, actuator=rig.actuator,
                  reader=rig.reader, verifier=rig.verifier, params=rig.params)


def _rows(path):
    conn = sqlite3.connect(path)
    try:
        return [(seq, kind, rid) for seq, kind, rid in conn.execute("SELECT seq, kind, request_id FROM log ORDER BY seq")]
    finally:
        conn.close()


def _writer(path, wid, start, out):
    log = ExecutionLog(path, FakeClock())
    start.wait()
    errors = []
    for i in range(1000):
        try:
            log.append("paused", None, {"writer": wid, "i": i})
        except Exception as exc:                                   # a refused append is fine; a silent fork is not
            errors.append(f"{type(exc).__name__}: {exc}")
    log.close()
    out.put(errors)


@pytest.mark.parametrize("trial", range(3))
def test_concurrent_processes_never_fork_the_hash_chain(tmp_path, trial):
    path = str(tmp_path / "exec.db")
    ExecutionLog(path, FakeClock()).close()
    start, out = mp.Barrier(4), mp.Queue()
    procs = [mp.Process(target=_writer, args=(path, w, start, out)) for w in range(4)]
    for p in procs:
        p.start()
    errors = [e for _ in procs for e in out.get(timeout=120)]
    for p in procs:
        p.join(120)
    assert errors == []
    assert len(_rows(path)) == 4000                                # every acknowledged append is present
    log = ExecutionLog(path, FakeClock())                          # raised LogTampered when the chain forked
    assert log.verify_chain() is None
    log.close()


def test_a_second_connection_cannot_write_a_duplicate_request_id(tmp_path):
    rig = Rig(tmp_path)
    other = ExecutionLog(rig.log_path, rig.clock)
    second = _engine(rig, other)
    assert rig.engine.submit(ANN, DIRECT, ON, "k1").request_id == "r1"
    with pytest.raises(sqlite3.IntegrityError):
        second.submit(ANN, DIRECT, OFF, "k2")                     # stale engine: believes the log is still empty
    rig.log.close()
    other.close()
    assert _rows(rig.log_path) == [(1, "requested", "r1")]
    rig._engine().views()                                          # the log still reopens and replays


def test_a_second_engine_on_the_same_log_object_cannot_write_a_duplicate_request_id(tmp_path):
    rig = Rig(tmp_path)
    second = _engine(rig, rig.log)
    rig.engine.submit(ANN, DIRECT, ON, "k1")
    with pytest.raises(sqlite3.IntegrityError):
        second.submit(ANN, DIRECT, OFF, "k2")
    rig.log.close()
    assert _rows(rig.log_path) == [(1, "requested", "r1")]
    rig._engine().views()


def test_a_log_created_before_the_guard_gets_it_on_open(tmp_path):
    """A database whose schema predates the duplicate-request guard is protected once an ExecutionLog opens it."""
    path = tmp_path / "exec.db"
    ExecutionLog(path, FakeClock()).close()
    conn = sqlite3.connect(path)
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name NOT IN "
                                "('log_seq_increases', 'log_no_update', 'log_no_delete')").fetchall():
        conn.execute(f"DROP TRIGGER {name}")
    conn.commit()
    conn.close()
    first = ExecutionLog(path, FakeClock())
    body = {"key": "k1", "principal": "ann", "strength": 2, "channel": "principal_direct",
            "capability": "lamp.power.set", "param": "on", "action_hash": "h"}
    first.append("requested", "r1", body)
    with pytest.raises(sqlite3.IntegrityError):
        first.append("requested", "r1", dict(body, key="k2"))
    first.append("requested", "r2", dict(body, key="k2"))          # a new request id is still accepted
    first.close()
    assert _rows(path) == [(1, "requested", "r1"), (2, "requested", "r2")]


def test_a_refused_append_leaves_the_connection_usable(tmp_path):
    path = tmp_path / "exec.db"
    log = ExecutionLog(path, FakeClock())
    body = {"key": "k1", "principal": "ann", "strength": 2, "channel": "principal_direct",
            "capability": "lamp.power.set", "param": "on", "action_hash": "h"}
    log.append("requested", "r1", body)
    with pytest.raises(sqlite3.IntegrityError):
        log.append("requested", "r1", dict(body, key="k2"))
    assert not log._conn.in_transaction
    log.append("authorized", "r1", {"nonce": "n1", "expires_us": 100, "action_hash": "h"})
    assert log.verify_chain() is None and [r.kind for r in log.records()] == ["requested", "authorized"]
    log.close()


def test_the_guard_counts_only_earlier_requested_records(tmp_path):
    """Only an earlier `requested` record with the same id blocks a request; the guard is not a general request-id ban."""
    path = tmp_path / "exec.db"
    log = ExecutionLog(path, FakeClock())
    log.append("late_evidence", "r1", {"note": "a stored record that is not a request"})
    log.append("requested", "r1", {"key": "k1", "principal": "ann", "strength": 2, "channel": "principal_direct",
                                   "capability": "lamp.power.set", "param": "on", "action_hash": "h"})
    assert [r.kind for r in log.records()] == ["late_evidence", "requested"]
    log.close()


def test_append_returns_the_stored_seq(tmp_path):
    log = ExecutionLog(tmp_path / "exec.db", FakeClock())
    seqs = [log.append("paused", None, {}).seq, log.append("resumed", None, {}).seq, log.append("paused", None, {}).seq]
    assert seqs == [1, 2, 3] == [r.seq for r in log.records()]
    log.close()


def test_an_interrupt_mid_append_rolls_back_and_leaves_the_connection_usable(tmp_path, monkeypatch):
    log = ExecutionLog(tmp_path / "exec.db", FakeClock())
    log.append("paused", None, {})
    real = log._conn

    class InterruptOnce:
        fired = False

        def execute(self, sql, *args):
            if sql.startswith("INSERT") and not self.fired:
                self.fired = True
                raise KeyboardInterrupt
            return real.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(real, name)

    monkeypatch.setattr(log, "_conn", InterruptOnce())
    with pytest.raises(KeyboardInterrupt):
        log.append("resumed", None, {})
    monkeypatch.setattr(log, "_conn", real)
    assert not real.in_transaction
    log.append("resumed", None, {})
    assert [r.kind for r in log.records()] == ["paused", "resumed"] and log.verify_chain() is None
    log.close()



def test_a_commit_blocked_by_a_reader_rolls_back_and_leaves_the_connection_usable(tmp_path):
    """COMMIT needs an exclusive lock.  If another connection holds a read transaction past the busy timeout, COMMIT fails
    with SQLITE_BUSY; the append must roll back so the connection is usable again and the uncommitted row is not visible."""
    path = tmp_path / "exec.db"
    log = ExecutionLog(path, FakeClock())
    log.append("paused", None, {})
    log._conn.execute("PRAGMA busy_timeout = 100")
    reader = sqlite3.connect(path, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT COUNT(*) FROM log").fetchone()           # holds a SHARED lock
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            log.append("resumed", None, {})
        assert not log._conn.in_transaction
        assert [r.kind for r in log.records()] == ["paused"]         # the uncommitted row is not visible
    finally:
        reader.execute("ROLLBACK")
        reader.close()
    log.append("resumed", None, {})                                  # the connection is usable again
    assert [r.kind for r in log.records()] == ["paused", "resumed"] and log.verify_chain() is None
    log.close()
    check = sqlite3.connect(path)
    assert check.execute("SELECT COUNT(*) FROM log").fetchone()[0] == 2
    check.close()
