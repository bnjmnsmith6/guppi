"""Genuine process termination: a kernel process is killed with SIGKILL, and a fresh process recovers the file.

Earlier crash tests raised an exception inside one process.  These do not: the worker (tests/kill_worker.py) is a separate
Python process killed by the operating system, with no cleanup, at a chosen point or at an arbitrary moment, leaving SQLite's
rollback journal ("hot") behind when the kill lands inside a transaction.  The journal mode is the one the store always uses,
DELETE.  Recovery must hold every time:

* the file opens (integrity check, schema, hash chain, and reconciliation of every derivation), and no hot journal remains
  (a journal whose header was never synced can be left behind; SQLite ignores it);
* nothing committed is lost, and nothing uncommitted half-exists: a transaction cut off is rolled back whole;
* every raw payload either has its derivation or is visibly uninterpreted - and an uninterpreted payload blocks action on the
  targets its source is mapped to until an explicit reinterpret repairs it;
* the recovered kernel can write again.

The arbitrary-moment test is not deterministic about *where* the kill lands (that is its point); its assertions hold for every
landing point.
"""
from __future__ import annotations

import signal
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest

from guppi.kernel import EvidenceKernel, Reason, Status
from synthetic import CANONICAL as IDS, FakeClock, thermostat_payload, world_adapters

WORKER = Path(__file__).parent / "kill_worker.py"
JOURNAL_MAGIC = bytes.fromhex("d9d505f920a163d7")             # SQLite rollback-journal header


def hot_journal(db_path) -> bool:
    """A rollback journal recovery must play back: valid header, at least one original page recorded (the database file was
    already modified by the transaction that was cut off)."""
    journal = Path(f"{db_path}-journal")
    if not journal.exists():
        return False
    header = journal.read_bytes()[:12]
    return header[:8] == JOURNAL_MAGIC and int.from_bytes(header[8:12], "big") > 0


def killed(db_path, mode, after_s=None):
    """Run the worker until it is killed (by itself at the chosen point, or by us after ``after_s`` seconds)."""
    proc = subprocess.Popen([sys.executable, str(WORKER), str(db_path), mode], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "ready", proc.stderr.read()
    if after_s is not None:
        time.sleep(after_s)
        proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=60)
    assert proc.returncode == -signal.SIGKILL, proc.stderr.read()


def recover(db_path):
    """Open the file in this (different) process and check what must hold after any kill."""
    clock = FakeClock()
    k = EvidenceKernel(db_path, clock, world_adapters(IDS))
    assert not hot_journal(db_path)                                             # a hot journal was rolled back at open
    assert k.verify_chain() is None and k.unverified_derivations() == []
    raws = [e["seq"] for e in k.events("raw")]
    derived = {e["body"]["event_seq"] for e in k.events("derivation")}
    uninterpreted = [e.raw_seq for e in k.quarantine_inspect() if e.reasons == (Reason.UNINTERPRETED,)]
    assert sorted(set(raws) - derived) == uninterpreted                         # derived, or visibly not
    assert uninterpreted in ([], raws[-1:])                                     # only the payload in flight can be cut off
    assert k.rebuild_into(":memory:") is not None                               # the whole history still reconciles
    clock.set(k.events("raw")[-1]["at"] + timedelta(seconds=1))
    return k, uninterpreted


def setpoint(k):
    return k.project(IDS.zone, IDS.setpoint, now=k._clock.now)


def test_killed_after_the_raw_committed_the_payload_survives_uninterpreted_and_blocks_action_until_repaired(tmp_path):
    db = tmp_path / "k.db"
    killed(db, "after-raw")
    k, uninterpreted = recover(db)
    assert len(uninterpreted) == 1 and k.events("raw")[-1]["body"] == thermostat_payload(k.events("raw")[-1]["at"], setpoint_c=30)
    p = setpoint(k)
    assert (p.estimate, p.actionable) == (22, False) and Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in p.uncertainties
    k.reinterpret(uninterpreted, actor="operator")
    assert (setpoint(k).estimate, setpoint(k).actionable) == (30, True)


def test_killed_inside_the_derivation_transaction_the_half_written_derivation_is_rolled_back_whole(tmp_path):
    db = tmp_path / "k.db"
    killed(db, "mid-derivation")
    assert hot_journal(db)                                                      # the file holds part of a transaction never committed
    k, uninterpreted = recover(db)
    assert len(uninterpreted) == 1 and k.events()[-1]["kind"] == "raw"          # the derivation record it had written is gone
    assert not setpoint(k).actionable
    k.reinterpret(uninterpreted, actor="operator")
    assert setpoint(k).estimate == 30 and setpoint(k).actionable


def test_killed_inside_a_governance_transaction_the_decision_never_happened(tmp_path):
    db = tmp_path / "k.db"
    killed(db, "mid-revocation")
    assert hot_journal(db)
    k, uninterpreted = recover(db)
    assert uninterpreted == [] and k.events("mapping_revoked") == []
    s1 = next(m for m in (e["seq"] for e in k.events("mapping_proposed")) if k.mapping_status(m) == "approved" and
              k.events()[m - 1]["source_id"] == IDS.s1)
    assert k.mapping_status(s1) == "approved"
    assert k.ingest(IDS.s1, thermostat_payload(k._clock.now, setpoint_c=24)).reasons == ()       # and it writes again


@pytest.mark.parametrize("after_s", [0.0, 0.03, 0.1, 0.25, 0.6])
def test_killed_at_an_arbitrary_moment_the_file_always_recovers(tmp_path, after_s):
    db = tmp_path / "k.db"
    killed(db, "loop", after_s)
    k, uninterpreted = recover(db)
    if uninterpreted:
        assert not setpoint(k).actionable
        k.reinterpret(uninterpreted, actor="operator")
    p = setpoint(k)
    assert p.status is Status.KNOWN and p.actionable
    assert k.ingest(IDS.s1, thermostat_payload(k._clock.now, setpoint_c=24)).reasons == ()
