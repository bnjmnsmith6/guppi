"""T3: the execution log is append-only and hash-chained, in its own store (F3), and a replay reproduces state (F4)."""
import sqlite3

import pytest

from guppi.everyday.log import ExecutionLog, LogTampered
from guppi.everyday.state import Folded, apply
from synthetic import FakeClock


def _log(tmp_path, clock=None):
    return ExecutionLog(tmp_path / "exec.db", clock or FakeClock())


def _fill(log):
    log.append("requested", "r1", {"key": "k1", "principal": "ann", "strength": 2, "channel": "principal_direct",
                                   "capability": "lamp.power.set", "param": "on", "action_hash": "h"})
    log.append("authorized", "r1", {"nonce": "n1", "expires_us": 100, "action_hash": "h"})
    log.append("issue_started", "r1", {"t_issue_us": 5, "n": 3, "baseline": None, "deadline_us": 9, "nonce": "n1"})
    log.append("command_issued", "r1", {})
    log.append("outcome", "r1", {"kind": "observed", "detail": "matched", "annotations": []})


def test_the_log_is_chained_and_append_only(tmp_path):
    log = _log(tmp_path)
    _fill(log)
    assert log.verify_chain() is None and [r.kind for r in log.records()][0] == "requested"
    conn = sqlite3.connect(tmp_path / "exec.db")
    for sql in ("UPDATE log SET kind = 'x' WHERE seq = 1", "DELETE FROM log WHERE seq = 2", "INSERT OR REPLACE INTO log(seq, at_us, kind, body, prev_hash, row_hash) VALUES (2, 0, 'x', '{}', '', '')"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql)


@pytest.mark.case("F3")
@pytest.mark.parametrize("tamper", [
    "UPDATE log SET body = '{\"key\":\"k2\"}' WHERE seq = 1",                        # edit
    "DELETE FROM log WHERE seq = 3",                                                  # delete
    "UPDATE log SET at_us = at_us + 1 WHERE seq = 2",                                 # edit a timestamp
    "UPDATE log SET kind = 'denied' WHERE seq = 2",                                   # rewrite a kind
], ids=["edit", "delete", "timestamp", "kind"])
def test_tampering_with_a_record_fails_chain_verification(tmp_path, tamper):
    log = _log(tmp_path)
    _fill(log)
    log.close()
    conn = sqlite3.connect(tmp_path / "exec.db")
    for trigger in ("log_no_update", "log_no_delete"):                              # tamper-resistant, not tamper-proof
        conn.execute(f"DROP TRIGGER {trigger}")
    conn.execute(tamper)
    conn.commit()
    conn.close()
    with pytest.raises(LogTampered):
        _log(tmp_path)


@pytest.mark.case("F3")
def test_reordering_records_fails_chain_verification(tmp_path):
    log = _log(tmp_path)
    _fill(log)
    log.close()
    conn = sqlite3.connect(tmp_path / "exec.db")
    for trigger in ("log_no_update", "log_no_delete"):
        conn.execute(f"DROP TRIGGER {trigger}")
    conn.execute("UPDATE log SET seq = 99 WHERE seq = 2")
    conn.execute("UPDATE log SET seq = 2 WHERE seq = 3")
    conn.execute("UPDATE log SET seq = 3 WHERE seq = 99")
    conn.commit()
    conn.close()
    with pytest.raises(LogTampered):
        _log(tmp_path)


@pytest.mark.case("F4")
def test_replay_reproduces_every_state_and_verdict(tmp_path):
    log = _log(tmp_path)
    live = Folded()
    _fill(log)
    for rec in log.records():
        apply(live, rec)
    log.close()
    again = Folded()
    for rec in _log(tmp_path).records():
        apply(again, rec)
    assert again.dump() == live.dump()
    assert again.requests["r1"].token == "matched" and again.consumed == {"n1"} and again.requests["r1"].calls == 1


def test_the_log_is_not_the_evidence_ledger(tmp_path):
    from guppi.kernel import EvidenceKernel
    log = _log(tmp_path)
    _fill(log)
    k = EvidenceKernel(tmp_path / "evidence.db", FakeClock())
    before = k.last_seq
    _log(tmp_path).append("requested", "r2", {"key": "k2", "principal": "ann", "strength": 2, "channel": "principal_direct",
                                             "capability": "lamp.power.set", "param": "on", "action_hash": "h"})
    assert k.last_seq == before and k.verify_chain() is None
    k.close()
