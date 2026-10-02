"""Review finding 2 (CENTRAL CHANGE #5): derived state must not silently become authoritative after a restart.

The reviewer altered a derived observation in the database file, reopened it, and the kernel served the false value as
KNOWN and actionable while the ledger's hash chain still verified.  Now:

* nothing derived is persisted: derived tables are per-connection (TEMP) and rebuilt from the ledger at every open,
  from ``derivation`` records that hold the full content of every derivation, written in the same transaction;
* opening refuses a ledger that fails ``PRAGMA integrity_check``, whose schema differs from the installed one, or whose hash
  chain is broken, and refuses malformed or misplaced derivation records;
* ``rebuild_into`` reconciles the records with the raw evidence by re-deriving them.

What remains (pinned below as LIMIT tests): the ledger is not authenticated, so rows APPENDED by someone with write
access verify like any others.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from fractions import Fraction

import pytest

from guppi.kernel import EvidenceKernel, Status, store
from guppi.kernel.contract import canon_json
from guppi.kernel.store import DerivedStateMismatch, LedgerTampered
from synthetic import build_world, thermostat_payload


@pytest.fixture
def history(db_path, clock, ids):
    """A thermostat reading of 24.5 C (and a zone-sensor reading), then the kernel is shut down."""
    world = build_world(db_path, clock, ids)
    world.s1()
    world.s2("75.2", "F")
    adapters, now = world.kernel._adapters, world.clock.now
    world.kernel.close()
    return world, adapters, now


def raw_connection(db_path):
    return sqlite3.connect(db_path, isolation_level=None)


def temperature(kernel, world, now):
    return kernel.project(world.ids.zone, world.ids.temperature, now=now)


def last_derivation(db_path):
    return raw_connection(db_path).execute("SELECT seq, body FROM ledger WHERE kind = 'derivation' ORDER BY seq DESC LIMIT 1").fetchone()


# ------------------------------------------------------------------ the reviewer's attack, and every way left to edit history in place

def test_the_reviewers_attack_finds_no_derived_state_on_disk_and_the_truth_survives_a_restart(history, db_path):
    world, adapters, now = history
    attacker = raw_connection(db_path)
    with pytest.raises(sqlite3.OperationalError, match="no such"):
        attacker.execute("DROP TRIGGER observation_no_update")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        attacker.execute("UPDATE observation SET value = '{\"t\":\"n\",\"v\":\"30\"}'")
    attacker.close()
    k = EvidenceKernel(db_path, world.clock, adapters)
    p = temperature(k, world, now)
    assert p.status is Status.KNOWN and p.value_range == (24, Fraction(49, 2)) and p.actionable


def test_editing_the_recorded_derivation_instead_is_refused_at_open(history, db_path):
    """The derived value now lives in the ledger's derivation record; changing it there breaks the hash chain."""
    world, adapters, now = history
    seq, body = last_derivation(db_path)
    record = json.loads(body)
    record["entries"][0]["observations"][0][6] = '{"t":"n","v":"30"}'
    attacker = raw_connection(db_path)
    trigger = attacker.execute("SELECT sql FROM sqlite_master WHERE name = 'ledger_no_update'").fetchone()[0]
    attacker.execute("DROP TRIGGER ledger_no_update")
    attacker.execute("UPDATE ledger SET body = ? WHERE seq = ?", (canon_json(record), seq))
    attacker.execute(trigger)                                                                   # put the guard back: no trace in the schema
    attacker.close()
    with pytest.raises(LedgerTampered, match="hash chain fails at seq"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_a_dropped_append_only_trigger_is_refused_at_open(history, db_path):
    world, adapters, _ = history
    raw_connection(db_path).execute("DROP TRIGGER ledger_no_delete")
    with pytest.raises(LedgerTampered, match="schema object missing or altered: trigger ledger_no_delete"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_an_extra_trigger_left_in_the_file_is_refused_at_open(history, db_path):
    """It would fire on the kernel's own writes during the next run."""
    world, adapters, _ = history
    raw_connection(db_path).execute("CREATE TRIGGER sneaky AFTER INSERT ON ledger BEGIN SELECT 1; END")
    with pytest.raises(LedgerTampered, match="unexpected schema object: trigger sneaky"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_an_index_that_disagrees_with_its_table_is_refused_at_open(history, db_path):
    """Rows, hash chain and schema text all intact, but the (kind, source) index no longer lists the rows: queries that use it
    would silently see fewer payloads.  Only a full integrity check notices."""
    world, adapters, _ = history
    attacker = raw_connection(db_path)
    index = attacker.execute("SELECT sql FROM sqlite_master WHERE name = 'ledger_kind_source'").fetchone()[0]
    attacker.execute("PRAGMA writable_schema = ON")
    attacker.execute("UPDATE sqlite_master SET sql = ? WHERE name = 'ledger_kind_source'", (index + " WHERE 0",))
    attacker.close()
    attacker = raw_connection(db_path)
    attacker.execute("REINDEX ledger_kind_source")                                             # now an empty b-tree
    attacker.execute("PRAGMA writable_schema = ON")
    attacker.execute("UPDATE sqlite_master SET sql = ? WHERE name = 'ledger_kind_source'", (index,))
    attacker.close()
    assert store.verify_chain(store_connection := sqlite3.connect(db_path)) is None
    store_connection.close()
    with pytest.raises(LedgerTampered, match="integrity_check"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_analyze_statistics_are_harmless(history, db_path):
    world, adapters, now = history
    raw_connection(db_path).execute("ANALYZE")
    assert temperature(EvidenceKernel(db_path, world.clock, adapters), world, now).status is Status.KNOWN


# ------------------------------------------------------------------ appended rows: structure is checked; content needs reconciliation

def _append(db_path, kind, body):
    conn = store.connect(db_path)
    with store.transaction(conn):
        seq = store.append(conn, at_us=0, kind=kind, source_id=None, body=canon_json(body))
    conn.close()
    return seq


def test_a_derivation_record_that_does_not_follow_its_event_is_refused(history, db_path):
    world, adapters, _ = history
    seq, body = last_derivation(db_path)
    _append(db_path, "derivation", json.loads(body))                                           # a replay of an old record, out of place
    with pytest.raises(DerivedStateMismatch, match="does not directly follow"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_a_reinterpretation_without_its_record_is_refused(history, db_path):
    world, adapters, _ = history
    raw_seq = raw_connection(db_path).execute("SELECT MAX(seq) FROM ledger WHERE kind = 'raw'").fetchone()[0]
    _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw_seq]})
    with pytest.raises(DerivedStateMismatch, match="has no derivation record"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_a_malformed_derivation_record_is_refused(history, db_path):
    world, adapters, _ = history
    raw_seq = raw_connection(db_path).execute("SELECT MAX(seq) FROM ledger WHERE kind = 'raw'").fetchone()[0]
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw_seq]})
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": 0,
                                    "entries": [{"raw_seq": raw_seq, "fingerprints": {}, "interpretation": [1, 2], "observations": []}]})
    with pytest.raises(DerivedStateMismatch, match="malformed"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_LIMIT_a_forged_but_well_formed_appended_derivation_passes_open_and_is_caught_only_by_reconciliation(history, db_path):
    """The ledger has no key: whoever can write the file can append rows that verify - a forged payload just as easily as a
    forged derivation.  Opening checks structure, not truth.  Re-deriving from the evidence (rebuild_into) catches a forged
    derivation of a genuine payload; nothing in the file can catch a forged payload.  Pinned until a key or an external head
    anchor is approved."""
    world, adapters, now = history
    conn = sqlite3.connect(db_path)
    raw_seq = conn.execute("SELECT seq FROM ledger WHERE kind = 'raw' ORDER BY seq LIMIT 1").fetchone()[0]
    genuine = json.loads(conn.execute("SELECT body FROM ledger WHERE kind = 'derivation' AND seq = ?", (raw_seq + 1,)).fetchone()[0])
    conn.close()
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw_seq]})
    forged = genuine["entries"][0]
    forged["interpretation"][0] = event
    for observation in forged["observations"]:
        observation[1] = event
        if observation[5] == world.ids.temperature:
            observation[6] = '{"t":"n","v":"30"}'
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": genuine["skew_us"], "entries": [forged]})
    k = EvidenceKernel(db_path, world.clock, adapters)
    assert temperature(k, world, now).status is Status.DISPUTED                               # the forgery is believed (30 vs the sensor's 24)
    with pytest.raises(DerivedStateMismatch, match="does not reproduce its record"):
        k.rebuild_into(":memory:")


# ------------------------------------------------------------------ while the kernel runs

def test_other_connections_cannot_see_or_edit_the_running_kernels_derived_state(world, db_path):
    """Derived and governance tables live in the kernel's own connection: another process cannot tamper with the mapping the
    kernel derives with, so it cannot launder a false derivation into the ledger."""
    world.s1()
    other = raw_connection(db_path)
    for table in store.DERIVED_TABLES:
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            other.execute(f"SELECT * FROM {table}")
    other.close()


def test_a_foreign_append_while_the_kernel_runs_stops_the_next_write(world, db_path):
    world.s1()
    _append(db_path, "mapping_revoked", {"actor": "intruder", "mapping_id": world.mapping_ids["s1"], "rationale": "x"})
    with pytest.raises(LedgerTampered, match="changed under this kernel"):
        world.s1()


def test_raw_bytes_swapped_under_a_running_kernel_are_refused_when_read_back(world, db_path):
    receipt = world.s1()
    attacker = raw_connection(db_path)
    trigger = attacker.execute("SELECT sql FROM sqlite_master WHERE name = 'ledger_no_update'").fetchone()[0]
    attacker.execute("DROP TRIGGER ledger_no_update")
    attacker.execute("UPDATE ledger SET body = ? WHERE seq = ?", (thermostat_payload(world.clock.now, temp_c=30.0), receipt.raw_seq))
    attacker.execute(trigger)
    attacker.close()
    with pytest.raises(LedgerTampered, match="fails its hash"):
        world.kernel.reinterpret([receipt.raw_seq], actor="operator")


# ------------------------------------------------------------------ reconciliation reproduces histories that depended on what was installed

def test_a_history_with_a_restart_before_the_adapters_were_installed_reconciles(db_path, clock, ids):
    """Restarted without adapters, one payload was quarantined (adapter unavailable); after installing them the next was
    interpreted.  Re-deriving with every adapter installed must reproduce BOTH decisions: the record says what was installed."""
    first = build_world(db_path, clock, ids)
    adapters = first.kernel._adapters
    first.s1()
    first.kernel.close()
    cold = EvidenceKernel(db_path, clock, {})
    cold.ingest(ids.s1, thermostat_payload(clock.now))
    for ref, adapter in adapters.items():
        cold.install_adapter(ref, adapter)
    clock.advance(seconds=10)
    cold.ingest(ids.s1, thermostat_payload(clock.now))
    dispositions = [e["body"]["entries"][0]["interpretation"][4] for e in cold.events("derivation")]
    assert dispositions == ["interpreted", "quarantined", "interpreted"]
    assert cold.rebuild_into(":memory:").events() == cold.events()


def test_a_history_derived_under_a_different_skew_setting_reconciles(db_path, clock, ids):
    world = build_world(db_path, clock, ids)
    world.kernel.close()
    strict = EvidenceKernel(db_path, clock, world.kernel._adapters, max_future_skew_s=60)
    strict.ingest(ids.s1, thermostat_payload(clock.now + timedelta(seconds=120)))           # ahead of receipt by more than 60 s: invalid
    lenient_rebuild = EvidenceKernel(db_path, clock, world.kernel._adapters).rebuild_into(":memory:")   # default skew is 300 s
    assert lenient_rebuild.events() == strict.events()
    row = lenient_rebuild._conn.execute("SELECT quality FROM observation WHERE property = ?", (ids.temperature,)).fetchone()
    assert row == ("invalid",)
