"""Review finding 2 (CENTRAL CHANGE #5): derived state must not silently become authoritative after a restart.

The reviewer altered a derived observation in the database file, reopened it, and the kernel served the false value as
KNOWN and actionable while the ledger's hash chain still verified.  Now:

* nothing derived is persisted: derived tables are per-connection (TEMP) and restored from the ledger at every open,
  from ``derivation`` records that hold the full content of every derivation, written in the same transaction;
* opening refuses a ledger that fails ``PRAGMA integrity_check``, whose schema differs from the installed one, or whose hash
  chain is broken, and refuses derivation records that are malformed, misplaced, or name another event, raw, source,
  receipt time or mapping than the evidence they derive;
* opening then RECONCILES: every restored derivation whose adapter is installed is re-derived from the raw evidence and
  must equal its record, or the open is refused.  One whose adapter is not installed stays unverified: projections resting
  on it carry DERIVATION_UNVERIFIED and are not actionable until ``install_adapter`` re-derives it (and refuses, and stops
  the kernel, if it does not reproduce).  That is what catches the reviewer's attack carried into the ledger itself: an
  edited record with the unkeyed hash chain recomputed;
* ``rebuild_into`` is the same reconciliation, with every derivation required to reproduce.

What remains (pinned below as LIMIT tests): the ledger is not authenticated, so whoever can write the file can append a
forged PAYLOAD, which is evidence like any other, and can suppress a genuine reading with a record claiming its adapter
was absent (visible as a quarantined payload, never a false value).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from fractions import Fraction

import pytest

from guppi.kernel import EvidenceKernel, Reason, Status, store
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
    """The derived value now lives in the ledger's derivation record; changing it there without recomputing the chain is
    caught by the chain (recomputing it is caught by reconciliation: see the next tests)."""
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


def rewrite_and_rechain(db_path, seq, body):
    """The chain has no key: rewrite a row, then recompute every digest and link from it to the tail, as anyone could."""
    attacker = raw_connection(db_path)
    trigger = attacker.execute("SELECT sql FROM sqlite_master WHERE name = 'ledger_no_update'").fetchone()[0]
    attacker.execute("DROP TRIGGER ledger_no_update")
    attacker.execute("UPDATE ledger SET body = ? WHERE seq = ?", (body, seq))
    prev = attacker.execute("SELECT row_hash FROM ledger WHERE seq = ?", (seq - 1,)).fetchone()[0]
    for s, at_us, kind, source_id, row_body in attacker.execute("SELECT seq, at_us, kind, source_id, body FROM ledger WHERE seq >= ? ORDER BY seq",
                                                                (seq,)).fetchall():
        digest = store._sha256(row_body)
        prev = store.row_hash(prev, s, at_us, kind, source_id, digest)
        attacker.execute("UPDATE ledger SET body_sha256 = ?, prev_hash = (SELECT row_hash FROM ledger WHERE seq = ?), row_hash = ? WHERE seq = ?",
                         (digest, s - 1, prev, s))
    attacker.execute(trigger)
    attacker.close()


def forge_setpoint(db_path, value):
    """Change the thermostat's recorded setpoint (only the thermostat reports one) in its derivation record, and rechain."""
    conn = raw_connection(db_path)
    raw_seq = conn.execute("SELECT seq FROM ledger WHERE kind = 'raw' ORDER BY seq LIMIT 1").fetchone()[0]
    record = json.loads(conn.execute("SELECT body FROM ledger WHERE seq = ?", (raw_seq + 1,)).fetchone()[0])
    conn.close()
    for observation in record["entries"][0]["observations"]:
        if observation[6] == '{"t":"n","v":"22"}':
            observation[6] = observation[8] = f'{{"t":"n","v":"{value}"}}'
    rewrite_and_rechain(db_path, raw_seq + 1, canon_json(record))


def setpoint(kernel, world, now):
    return kernel.project(world.ids.zone, world.ids.setpoint, now=now)


def test_the_reviewers_attack_carried_into_the_ledger_with_the_chain_recomputed_is_refused_at_open(history, db_path):
    """The derived value now lives in a ledger record, and the unkeyed chain can be recomputed after editing it.  Reconciliation
    at open re-derives the record from the raw payload, which the edit did not touch, and refuses the file."""
    world, adapters, now = history
    forge_setpoint(db_path, 35)
    assert store.verify_chain(raw_connection(db_path)) is None                                  # the chain itself is consistent again
    with pytest.raises(DerivedStateMismatch, match="does not reproduce its record"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_without_its_adapter_a_rechained_edit_is_served_only_as_unverified_and_installing_the_adapter_stops_the_kernel(history, db_path):
    world, adapters, now = history
    forge_setpoint(db_path, 35)
    cold = EvidenceKernel(db_path, world.clock, {})
    p = setpoint(cold, world, now)
    assert (p.status, p.estimate, p.actionable) == (Status.KNOWN, 35, False)                   # visible, but authorises nothing
    assert Reason.DERIVATION_UNVERIFIED in p.uncertainties
    with pytest.raises(DerivedStateMismatch, match="does not reproduce its record"):
        cold.install_adapter(world.ids.adapter1, adapters[world.ids.adapter1])
    with pytest.raises(DerivedStateMismatch):                                                   # and the kernel answers nothing more
        setpoint(cold, world, now)
    with pytest.raises(DerivedStateMismatch):
        cold.ingest(world.ids.s1, thermostat_payload(now))


def test_a_genuine_history_reopened_without_adapters_is_verified_as_soon_as_they_are_installed(history, db_path):
    world, adapters, now = history
    cold = EvidenceKernel(db_path, world.clock, {})
    assert not setpoint(cold, world, now).actionable and cold.unverified_derivations()
    cold.install_adapter(world.ids.adapter1, adapters[world.ids.adapter1])
    p = setpoint(cold, world, now)
    assert (p.status, p.estimate, p.actionable, p.uncertainties) == (Status.KNOWN, 22, True, ())
    warm = EvidenceKernel(db_path, world.clock, adapters)
    assert warm.unverified_derivations() == [] and setpoint(warm, world, now) == p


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


@pytest.mark.parametrize("name", ["sqliteXstat_evil", "sqlite_stat1"])
def test_a_trigger_named_like_the_statistics_tables_is_refused_too(history, db_path, name):
    """Found by the implementation review: the exemption for ANALYZE's tables once matched any object whose name looked like
    them (a LIKE pattern, '_' being a wildcard), so a planted trigger survived the check."""
    world, adapters, _ = history
    attacker = raw_connection(db_path)
    attacker.execute("PRAGMA writable_schema = ON")
    ddl = f"CREATE TRIGGER {name} BEFORE INSERT ON ledger WHEN NEW.kind = 'derivation' BEGIN SELECT RAISE(ABORT, 'no'); END"
    if name.startswith("sqlite_"):                                                        # the reserved prefix needs writable_schema
        attacker.execute("INSERT INTO sqlite_master(type, name, tbl_name, rootpage, sql) VALUES ('trigger', ?, 'ledger', 0, ?)", (name, ddl))
    else:
        attacker.execute(ddl)
    attacker.close()
    with pytest.raises(LedgerTampered, match=f"unexpected schema object: trigger {name}"):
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


def test_an_unverified_quarantine_blocks_action_too_because_it_may_hide_a_reading(db_path, clock, ids):
    """The thermostat's newest payload was quarantined by its adapter (unknown firmware).  Reopened with only the zone sensor's
    adapter, that decision cannot be re-derived: a false record could be hiding a reading that would dispute the sensor."""
    world = build_world(db_path, clock, ids)
    world.s2("75.2", "F")
    quarantined = world.kernel.ingest(ids.s1, thermostat_payload(clock.now, fw="2"))
    adapters = world.kernel._adapters
    world.kernel.close()
    k = EvidenceKernel(db_path, clock, {ids.adapter2: adapters[ids.adapter2]})
    p = k.project(ids.zone, ids.temperature, now=clock.now)
    assert (p.status, p.estimate, p.quarantined_raw_seqs, p.actionable) == (Status.KNOWN, 24, (quarantined.raw_seq,), False)
    assert set(p.uncertainties) == {Reason.DERIVATION_UNVERIFIED, Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE}
    k.install_adapter(ids.adapter1, adapters[ids.adapter1])                             # the quarantine is now verified ...
    p = k.project(ids.zone, ids.temperature, now=clock.now)                             # ... but the payload is still unreadable
    assert p.uncertainties == (Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE,) and not p.actionable


def forged_reinterpretation(db_path, world, edit):
    """Append a reinterpretation of the first thermostat payload and a well-formed record for it, copied from the genuine one
    and passed through ``edit`` - exactly what a forger with write access to the file can do."""
    conn = raw_connection(db_path)
    raw_seq = conn.execute("SELECT seq FROM ledger WHERE kind = 'raw' ORDER BY seq LIMIT 1").fetchone()[0]
    genuine = json.loads(conn.execute("SELECT body FROM ledger WHERE seq = ?", (raw_seq + 1,)).fetchone()[0])
    conn.close()
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw_seq]})
    entry = genuine["entries"][0]
    entry["interpretation"][0] = event
    for observation in entry["observations"]:
        observation[1] = event
    record = {"v": 1, "event_seq": event, "skew_us": genuine["skew_us"], "entries": [entry]}
    edit(record)
    _append(db_path, "derivation", record)
    return raw_seq, event


def _setpoint_35(record):
    for observation in record["entries"][0]["observations"]:
        if observation[6] == '{"t":"n","v":"22"}':
            observation[6] = observation[8] = '{"t":"n","v":"35"}'


def test_a_forged_but_well_formed_appended_derivation_is_refused_at_open(history, db_path):
    world, adapters, now = history
    forged_reinterpretation(db_path, world, _setpoint_35)
    with pytest.raises(DerivedStateMismatch, match="does not reproduce its record"):
        EvidenceKernel(db_path, world.clock, adapters)
    cold = EvidenceKernel(db_path, world.clock, {})                                             # without the adapter: shown, not trusted
    p = setpoint(cold, world, now)
    assert (p.estimate, p.actionable) == (35, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties
    assert (cold.last_seq - 1, p.supporting and cold.explain(p.supporting[0]).raw["seq"]) in cold.unverified_derivations()


def test_LIMIT_a_forged_payload_appended_with_write_access_is_evidence_like_any_other(history, db_path):
    """The ledger has no key: a forger who can write the file can append a payload and derive it honestly.  Every check passes,
    because the derivation is true to the payload; only authenticating the ledger (a key, or a head anchored outside the file)
    could tell.  Pinned until that is decided."""
    world, adapters, now = history
    now = world.clock.advance(seconds=10)
    forger = EvidenceKernel(db_path, world.clock, adapters)
    forger.ingest(world.ids.s1, thermostat_payload(now, setpoint_c=35))
    forger.close()
    k = EvidenceKernel(db_path, world.clock, adapters)
    assert k.rebuild_into(":memory:") is not None and k.unverified_derivations() == []
    p = setpoint(k, world, now)
    assert (p.estimate, p.actionable) == (35, True)


@pytest.mark.parametrize("edit, problem", [
    (lambda r: r.update(v=2), "unknown version"),
    (lambda r: r.update(entries=[]), "does not cover exactly the raws"),
    (lambda r: r.update(entries=r["entries"] * 2), "does not cover exactly the raws"),
    (lambda r: r.update(skew_us="300"), "malformed"),
    (lambda r: r["entries"][0].update(fingerprints=[1]), "malformed"),
    (lambda r: r["entries"][0]["interpretation"].__setitem__(0, 1), "does not name its event"),          # backdated
    (lambda r: r["entries"][0]["observations"][0].__setitem__(1, 1), "does not name its event"),
    (lambda r: r["entries"][0]["observations"][0].__setitem__(2, "src.someone.else"), "does not name its event"),   # another source
    (lambda r: r["entries"][0]["observations"][0].__setitem__(15, 0), "does not name its event"),                  # another receipt time
    (lambda r: r["entries"][0]["observations"][0].__setitem__(3, 1), "does not name its event"),
    (lambda r: [r["entries"][0]["interpretation"].__setitem__(2, 1)] + [o.__setitem__(3, 1) for o in r["entries"][0]["observations"]],
     "which was not proposed for its source"),
], ids=["version", "no-entries", "extra-entries", "skew-type", "fingerprints-type", "backdated-interpretation", "backdated-observation",
        "other-source", "other-receipt-time", "other-mapping-on-observation", "mapping-of-another-source"])
def test_a_record_inconsistent_with_the_evidence_it_names_is_refused_at_open_without_any_adapter(history, db_path, edit, problem):
    """Everything about a record that can be checked without adapter code is checked at every open: a forger cannot backdate
    a derivation into an earlier knowledge horizon or attribute it to another source, even where it cannot be re-derived."""
    world, _, _ = history
    forged_reinterpretation(db_path, world, edit)
    with pytest.raises(DerivedStateMismatch, match=problem):
        EvidenceKernel(db_path, world.clock, {})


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
    with pytest.raises(LedgerTampered, match="another writer has appended"):
        world.s1()


def test_an_append_silently_discarded_by_a_trigger_planted_while_the_kernel_runs_is_refused(world, db_path):
    """Opening refuses a planted trigger; one planted after open is caught by the append itself, so no receipt is ever issued
    for evidence that was not written."""
    world.s1()
    attacker = raw_connection(db_path)
    attacker.execute("CREATE TRIGGER swallow BEFORE INSERT ON ledger BEGIN SELECT RAISE(IGNORE); END")
    attacker.close()
    rows = world.kernel.last_seq
    with pytest.raises(LedgerTampered, match="did not take effect"):
        world.s1()
    assert raw_connection(db_path).execute("SELECT MAX(seq) FROM ledger").fetchone()[0] == rows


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
    raw_seq = strict.last_seq - 1                                    # reproduced under its own setting; this kernel's would decide otherwise
    assert lenient_rebuild.unverified_derivations() == [(raw_seq, raw_seq)]


def test_a_reading_admitted_only_under_a_laxer_skew_setting_is_not_actionable_for_a_stricter_kernel(db_path, clock, ids):
    """The skew setting a record carries is not authenticated: a record claiming a lax setting would admit a reading from a
    clock running ahead.  A kernel re-derives under its own setting too, and does not vouch for what that would reject."""
    world = build_world(db_path, clock, ids)
    world.kernel.close()
    lax = EvidenceKernel(db_path, clock, world.kernel._adapters, max_future_skew_s=7200)
    receipt = lax.ingest(ids.s1, thermostat_payload(clock.now + timedelta(hours=1), setpoint_c=30))
    assert lax.project(ids.zone, ids.setpoint, now=clock.now + timedelta(hours=1)).actionable
    lax.close()
    strict = EvidenceKernel(db_path, clock, world.kernel._adapters)                                # default: 300 s
    p = strict.project(ids.zone, ids.setpoint, now=clock.now + timedelta(hours=1))
    assert (p.status, p.estimate, p.actionable) == (Status.KNOWN, 30, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties
    assert strict.unverified_derivations() == [(receipt.raw_seq, receipt.raw_seq)]


def test_LIMIT_reconciliation_trusts_the_gate_inputs_a_record_carries(history, db_path):
    """A forged record that claims the adapter was not installed reproduces exactly (the gate quarantines), so reconciliation
    accepts it, and the genuine reading is superseded.  It is at least not silent: the projection names the quarantined payload."""
    world, adapters, now = history
    conn = sqlite3.connect(db_path)
    raw_seq = conn.execute("SELECT seq FROM ledger WHERE kind = 'raw' ORDER BY seq LIMIT 1").fetchone()[0]
    genuine = json.loads(conn.execute("SELECT body FROM ledger WHERE seq = ?", (raw_seq + 1,)).fetchone()[0])
    conn.close()
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw_seq]})
    absent = {ref: None for ref in genuine["entries"][0]["fingerprints"]}
    forged = {"raw_seq": raw_seq, "fingerprints": absent,
              "interpretation": [event, raw_seq, None, None, "quarantined", '["adapter_unavailable"]', None, "{}"], "observations": []}
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": genuine["skew_us"], "entries": [forged]})
    k = EvidenceKernel(db_path, world.clock, adapters)
    k.rebuild_into(":memory:")                                                                  # accepted: the forgery reproduces
    setpoint = k.project(world.ids.zone, world.ids.setpoint, now=now)
    assert setpoint.status is Status.UNKNOWN and setpoint.quarantined_raw_seqs == (raw_seq,)


# ------------------------------------------------------------------ several connections on one ledger: one writer, readers follow it

def test_a_second_kernel_follows_what_the_writer_derived_and_does_not_write(history, db_path):
    """Derived state is per connection, so a reader must catch up with the writer's records before answering - never answer
    from state frozen at open while claiming the newer horizon - and, having seen another writer, it must not write."""
    world, adapters, now = history
    writer = EvidenceKernel(db_path, world.clock, adapters)
    reader = EvidenceKernel(db_path, world.clock, adapters)
    now = world.clock.advance(seconds=10)
    writer.ingest(world.ids.s1, thermostat_payload(now, temp_c=30.0, setpoint_c=21))
    p = reader.project(world.ids.zone, world.ids.setpoint, now=now)
    assert (p.status, p.estimate, p.upto_seq, p.quarantined_raw_seqs) == (Status.KNOWN, 21, writer.last_seq, ())
    assert reader.quarantine_inspect() == writer.quarantine_inspect() == []
    with pytest.raises(LedgerTampered, match="another writer"):
        reader.ingest(world.ids.s1, thermostat_payload(now))


def test_a_reader_reconciles_what_it_follows_and_stops_at_a_false_record(history, db_path):
    world, adapters, now = history
    reader = EvidenceKernel(db_path, world.clock, adapters)
    forged_reinterpretation(db_path, world, _setpoint_35)
    with pytest.raises(DerivedStateMismatch, match="does not reproduce its record"):
        setpoint(reader, world, now)
    with pytest.raises(DerivedStateMismatch):                                                   # it does not retry its way past it
        setpoint(reader, world, now)


def test_a_reader_refuses_to_follow_a_row_that_does_not_verify(history, db_path):
    world, adapters, now = history
    reader = EvidenceKernel(db_path, world.clock, adapters)
    conn = sqlite3.connect(db_path, isolation_level=None)
    tail_seq, tail_hash = conn.execute("SELECT seq, row_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
    conn.execute("INSERT INTO ledger(seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash) VALUES (?,?,?,?,?,?,?,?)",
                 (tail_seq + 1, 0, "raw", world.ids.s1, b"x", "not the sha", tail_hash, "not the hash"))
    conn.close()
    with pytest.raises(LedgerTampered, match="fails verification"):
        reader.project(world.ids.zone, world.ids.temperature, now=now)


@pytest.mark.parametrize("relink", ["own-hashes", "successor-link-too", "whole-chain-to-the-tail"])
def test_raw_bytes_rewritten_with_their_hashes_recomputed_are_still_refused_when_read_back(world, db_path, relink):
    """However much of the unkeyed chain the forger recomputes, the row no longer matches the hash this kernel verified when it
    opened the file or wrote the row - and recomputing up to the tail also moves the tail, which stops the next write."""
    receipt = world.s1()
    world.s2("75.2", "F")
    forged = thermostat_payload(world.clock.now, temp_c=35.0)
    if relink == "whole-chain-to-the-tail":
        rewrite_and_rechain(db_path, receipt.raw_seq, forged)
    else:
        attacker = raw_connection(db_path)
        seq, at_us, kind, source_id, prev_hash = attacker.execute(
            "SELECT seq, at_us, kind, source_id, prev_hash FROM ledger WHERE seq = ?", (receipt.raw_seq,)).fetchone()
        trigger = attacker.execute("SELECT sql FROM sqlite_master WHERE name = 'ledger_no_update'").fetchone()[0]
        attacker.execute("DROP TRIGGER ledger_no_update")
        digest = store._sha256(forged)
        rhash = store.row_hash(prev_hash, seq, at_us, kind, source_id, digest)
        attacker.execute("UPDATE ledger SET body = ?, body_sha256 = ?, row_hash = ? WHERE seq = ?", (forged, digest, rhash, seq))
        if relink == "successor-link-too":
            attacker.execute("UPDATE ledger SET prev_hash = ? WHERE seq = ?", (rhash, seq + 1))
        attacker.execute(trigger)
        attacker.close()
    with pytest.raises(LedgerTampered, match="fails its hash|another writer"):
        world.kernel.reinterpret([receipt.raw_seq], actor="operator")


def test_a_rebuild_copies_only_the_rows_this_kernel_verified(world, tmp_path, db_path):
    """A rebuild from a running kernel names the real problem when the file changed under it, rather than reconciling (or, if
    the forgery were self-consistent, accepting) rows it never verified."""
    receipt = world.s1()
    world.s2("75.2", "F")
    rewrite_and_rechain(db_path, receipt.raw_seq, thermostat_payload(world.clock.now, temp_c=35.0))
    with pytest.raises(LedgerTampered, match=f"seq {receipt.raw_seq} is not the row this kernel verified"):
        world.kernel.rebuild_into(tmp_path / "rebuilt.db")
    assert not (tmp_path / "rebuilt.db").exists()


# ------------------------------------------------------------------ reconciliation with every adapter version that ran

def test_reconciliation_accepts_older_adapter_versions_by_fingerprint(world, tmp_path):
    """The prescribed path after ADAPTER_CODE_CHANGED: re-install with a new configuration, revoke, approve a new revision.  Two
    configurations ran under one reference; a rebuild needs both, so the older one is supplied as an archived version."""
    from dataclasses import replace
    from guppi.sources.zone_sensor import ZoneSensorAdapter
    from synthetic import zone_sensor_cases, zone_sensor_mapping
    k, ids = world.kernel, world.ids
    world.s2("75.2", "F")
    old = k._adapters[ids.adapter2]
    k.install_adapter(ids.adapter2, ZoneSensorAdapter(zones={"upstairs": ids.zone, "loft": ids.zone}, property=ids.temperature))
    assert world.s2("75.2", "F").reasons[0].value == "adapter_code_changed"
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="adapter reconfigured")
    revised = k.propose_mapping(replace(zone_sensor_mapping(ids), revision=2), actor="operator")
    k.approve_mapping(revised, actor="operator", rationale="re-validated", cases=zone_sensor_cases(ids))
    world.s2("75.2", "F")
    with pytest.raises(DerivedStateMismatch, match="needs adapter"):
        k.rebuild_into(tmp_path / "without.db")
    rebuilt = k.rebuild_into(tmp_path / "with.db", archived_adapters=[old])
    assert rebuilt.project_all(now=world.clock.now) == k.project_all(now=world.clock.now)


# ------------------------------------------------------------------ what an adapter hands over cannot break derivation or reproducibility

class _Opaque:
    pass


class OddAdapter:
    """Approved, then misbehaves: an untyped object as a value, or text SQLite cannot store."""

    def __init__(self, zone: str, prop: str, mode: str):
        self.zone, self.prop, self.mode = zone, prop, mode

    def declared_version(self, payload):
        return "\ud800" if payload == b"bad-version" else "1"

    def parse(self, payload):
        from guppi.kernel import Claim, ParsedPayload
        from synthetic import T0
        if payload == b"opaque":
            return ParsedPayload([Claim(self.zone, self.prop, _Opaque(), None, T0, "T0")])
        if payload == b"bad-text":
            return ParsedPayload([Claim(self.zone, self.prop, True, None, T0, "\ud800")])
        return ParsedPayload([Claim(self.zone, self.prop, payload == b"on", None, T0, "T0")])


def _odd(world):
    from guppi.kernel import ConformanceCase, ExpectedObservation, SourceMapping, TargetSpec
    from synthetic import T0
    k, ids = world.kernel, world.ids
    k.install_adapter("odd@1", OddAdapter(ids.zone, ids.fan_on, "x"))
    k.register_source("odd", "misbehaving adapter", actor="operator")
    mapping_id = k.propose_mapping(SourceMapping("odd", "1", "odd@1", {(ids.zone, ids.fan_on): TargetSpec({})}), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[ConformanceCase(payload, T0, (ExpectedObservation(ids.zone, ids.fan_on, state, T0),),
                                                                                       provenance="looked at the fan")
                                                                       for payload, state in ((b"ok", False), (b"on", True))])
    return k


def test_an_untyped_value_is_recorded_deterministically_so_reconciliation_reproduces_it(world):
    k = _odd(world)
    receipt = k.ingest("odd", b"opaque")
    (value,) = k._conn.execute("SELECT value FROM observation WHERE obs_id = ?", receipt.observation_ids).fetchone()
    assert "0x" not in value and "_Opaque" in value                                         # a type name, never an address
    k.rebuild_into(":memory:")


@pytest.mark.parametrize("payload", [b"bad-version", b"bad-text"])
def test_text_sqlite_cannot_store_quarantines_instead_of_crashing_after_the_raw_commits(world, payload):
    k = _odd(world)
    receipt = k.ingest("odd", payload)
    assert receipt.disposition.value == "quarantined" and k.quarantine_inspect()[-1].raw_seq == receipt.raw_seq
    k.reinterpret([receipt.raw_seq], actor="operator")                                       # a repair batch is not poisoned either
