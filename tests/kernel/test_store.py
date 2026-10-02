"""The ledger store: append-only, byte-exact, hash-chained, durable, never WAL; derived tables per connection, never persisted."""
from __future__ import annotations

import sqlite3

import pytest

from guppi.kernel import store

HOSTILE_BYTES = [
    b"",
    b"plain ascii",
    b"\x00\x01\x02 NUL and control bytes \xff\xfe",              # not valid UTF-8
    b"  leading and trailing whitespace \r\n\t ",
    b'{"v": 1, "v": 2}',                                          # duplicate JSON keys: preserved, not "fixed"
    b'{"v": NaN}',                                                # not valid JSON by spec: preserved verbatim
    "0é中\U0001f600".encode("utf-8"),
    bytes(range(256)),
]


@pytest.fixture
def conn(db_path):
    c = store.connect(db_path)
    yield c
    c.close()


def _append(conn, n=1, kind="raw", source_id="s", body=b"x", at_us=1_000_000):
    seqs = []
    for i in range(n):
        with store.transaction(conn):
            seqs.append(store.append(conn, at_us=at_us + i, kind=kind, source_id=source_id, body=body))
    return seqs


def _seed_every_table(conn):
    """One row in the ledger and in every derived table, so triggers have something to fire on."""
    with store.transaction(conn):
        s = store.append(conn, at_us=1, kind="resource_registered", source_id=None, body=b"{}")
        conn.execute("INSERT INTO resource VALUES ('r', ?, '{}')", (s,))
        conn.execute("INSERT INTO source VALUES ('s', ?, 'd')", (s,))
        conn.execute("INSERT INTO mapping VALUES (?, 's', '1', 'a', 'h', '{}')", (s,))
        conn.execute("INSERT INTO mapping_status VALUES (?, ?, 'proposed', NULL)", (s, s))
        conn.execute("INSERT INTO interpretation(at_seq, raw_seq, mapping_id, adapter_sha256, disposition, reasons, declared_version, unmapped, verified, skew_us) "
                     "VALUES (?, ?, ?, 'h', 'interpreted', '[]', NULL, '{}', 1, 0)", (s, s, s))
        conn.execute("INSERT INTO observation(interp_id, raw_seq, at_seq, source_id, mapping_id, resource_id, property, value, unit, reported_value, "
                     "reported_unit, observed_at_us, observed_at_raw, observed_earliest_us, observed_latest_us, time_basis, received_at_us, quality, "
                     "reasons, uncertainties, ttl_seconds, basis) "
                     "VALUES (1, ?, ?, 's', ?, 'r', 'p', '{}', NULL, '{}', NULL, 1, NULL, 1, 1, 'device_clock', 1, 'valid', '[]', '[]', 60, 'measured')", (s, s, s))
    return s


# ------------------------------------------------------------------ raw evidence is preserved exactly

@pytest.mark.parametrize("payload", HOSTILE_BYTES, ids=lambda b: f"{len(b)}b-{abs(hash(b)) % 997}")
def test_payload_round_trips_byte_exact(conn, payload):
    (seq,) = _append(conn, body=payload)
    stored = conn.execute("SELECT body, body_sha256 FROM ledger WHERE seq=?", (seq,)).fetchone()
    assert stored[0] == payload and type(stored[0]) is bytes
    assert stored[1] == store._sha256(payload)
    assert store.verify_chain(conn) is None


def test_ledger_survives_close_and_reopen(db_path):
    c1 = store.connect(db_path)
    _append(c1, n=4, body=b"\xff persisted")
    before = c1.execute(f"SELECT {store.LEDGER_COLUMNS} FROM ledger ORDER BY seq").fetchall()
    c1.close()
    c2 = store.connect(db_path)
    assert c2.execute(f"SELECT {store.LEDGER_COLUMNS} FROM ledger ORDER BY seq").fetchall() == before
    assert store.verify_chain(c2) is None
    _append(c2)                                                    # the chain continues across sessions
    assert store.verify_chain(c2) is None
    c2.close()


def test_unknown_schema_version_is_refused_rather_than_guessed(db_path):
    store.connect(db_path).close()
    raw = sqlite3.connect(db_path)
    raw.execute("PRAGMA user_version = 99")
    raw.commit()
    raw.close()
    with pytest.raises(store.StoreError):
        store.connect(db_path)


# ------------------------------------------------------------------ append-only is enforced by the database

def test_update_and_delete_are_blocked_on_the_ledger(conn):
    _seed_every_table(conn)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE ledger SET rowid = rowid")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM ledger")
    assert conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 1


@pytest.mark.parametrize("table", store.DERIVED_TABLES)
def test_derived_tables_are_per_connection_and_never_persisted(db_path, table):
    """Review finding 2: derived state edited in the file became authoritative after a restart.  Derived tables are now TEMP:
    nothing derived is ever written to the file, another connection cannot see or edit them, and each open starts empty
    (the kernel rebuilds them from the ledger)."""
    first = store.connect(db_path)
    _seed_every_table(first)
    assert first.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 1
    other = sqlite3.connect(db_path)
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        other.execute(f"SELECT * FROM {table}")
    other.close()
    first.close()
    reopened = store.connect(db_path)
    assert reopened.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert {r[0] for r in reopened.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} == {"ledger", "sqlite_sequence"}
    reopened.close()


def test_insert_or_replace_cannot_overwrite_a_ledger_row(conn):
    _append(conn, n=3, body=b"original")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("INSERT OR REPLACE INTO ledger(seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash) "
                     "VALUES (1, 0, 'raw', 's', x'BB', 'x', 'x', 'x')")
    assert conn.execute("SELECT body FROM ledger WHERE seq=1").fetchone()[0] == b"original"
    assert store.verify_chain(conn) is None


def test_insert_or_replace_is_blocked_by_the_seq_guard_even_if_recursive_triggers_are_off(conn):
    """Defence in depth: SQLite's REPLACE skips delete triggers unless recursive_triggers=ON, so the ledger has a second guard."""
    _append(conn, n=2, body=b"original")
    conn.execute("PRAGMA recursive_triggers = OFF")
    with pytest.raises(sqlite3.DatabaseError, match="strictly increase"):
        conn.execute("INSERT OR REPLACE INTO ledger(seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash) "
                     "VALUES (1, 0, 'raw', 's', x'BB', 'x', 'x', 'x')")
    assert conn.execute("SELECT body FROM ledger WHERE seq=1").fetchone()[0] == b"original"


def test_foreign_keys_are_enforced_among_derived_tables(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO mapping_status VALUES (12345, 1, 'proposed', NULL)")         # no such mapping


def test_mapping_status_vocabulary_is_closed(conn):
    s = _seed_every_table(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO mapping_status VALUES (?, ?, 'trusted', NULL)", (s, s + 1))


def test_a_failed_transaction_leaves_no_trace(conn):
    with pytest.raises(RuntimeError):
        with store.transaction(conn):
            store.append(conn, at_us=1, kind="raw", source_id="s", body=b"never committed")
            raise RuntimeError("crash mid-transaction")
    assert conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 0
    assert store.verify_chain(conn) is None


def test_unknown_ledger_kind_is_refused(conn):
    with pytest.raises(store.StoreError):
        with store.transaction(conn):
            store.append(conn, at_us=1, kind="trusted_by_fiat", source_id=None, body=b"")


# ------------------------------------------------------------------ tamper evidence (triggers can be dropped; the chain still notices)

def _drop_ledger_triggers(conn):
    for name in ("ledger_no_update", "ledger_no_delete", "ledger_seq_increases"):
        conn.execute(f"DROP TRIGGER {name}")


def test_pristine_chain_verifies(conn):
    _append(conn, n=6)
    assert store.verify_chain(conn) is None


def test_editing_a_body_is_detected_after_triggers_are_dropped(conn):
    _append(conn, n=5)
    _drop_ledger_triggers(conn)
    conn.execute("UPDATE ledger SET body = x'00' WHERE seq = 3")
    assert store.verify_chain(conn) == 3


def test_editing_body_and_its_digest_is_still_detected(conn):
    _append(conn, n=5)
    _drop_ledger_triggers(conn)
    forged = b"forged"
    conn.execute("UPDATE ledger SET body = ?, body_sha256 = ? WHERE seq = 3", (forged, store._sha256(forged)))
    assert store.verify_chain(conn) == 3


def test_rewriting_a_whole_row_consistently_breaks_the_next_link(conn):
    _append(conn, n=5)
    _drop_ledger_triggers(conn)
    seq, at_us, kind, source_id, _, _, prev_hash, _ = conn.execute(f"SELECT {store.LEDGER_COLUMNS} FROM ledger WHERE seq=3").fetchone()
    forged = b"forged"
    forged_sha = store._sha256(forged)
    conn.execute("UPDATE ledger SET body=?, body_sha256=?, row_hash=? WHERE seq=3",
                 (forged, forged_sha, store.row_hash(prev_hash, seq, at_us, kind, source_id, forged_sha)))
    assert store.verify_chain(conn) == 4


def test_deleting_a_middle_row_is_detected(conn):
    _append(conn, n=5)
    _drop_ledger_triggers(conn)
    conn.execute("DELETE FROM ledger WHERE seq = 3")
    assert store.verify_chain(conn) == 3


def test_truncating_the_tail_is_detected_and_blocks_further_appends(conn):
    _append(conn, n=5)
    _drop_ledger_triggers(conn)
    conn.execute("DELETE FROM ledger WHERE seq = 5")
    assert store.verify_chain(conn) == 5
    with pytest.raises(store.LedgerTampered):
        with store.transaction(conn):
            store.append(conn, at_us=9, kind="raw", source_id="s", body=b"would reuse seq 5")


def test_copy_row_requires_an_unbroken_chain(conn, tmp_path):
    _append(conn, n=3)
    rows = conn.execute(f"SELECT {store.LEDGER_COLUMNS} FROM ledger ORDER BY seq").fetchall()
    other = store.connect(tmp_path / "copy.db")
    with store.transaction(other):
        store.copy_row(other, rows[0])
        with pytest.raises(store.LedgerTampered):
            store.copy_row(other, rows[2])                         # skipping seq 2
        store.copy_row(other, rows[1])
        store.copy_row(other, rows[2])
    assert store.verify_chain(other) is None
    other.close()


# ------------------------------------------------------------------ runtime facts the report depends on

def test_diagnostics_record_the_environment_and_integrity(conn):
    _append(conn, n=2)
    d = store.diagnostics(conn)
    assert d["sqlite_version"] == sqlite3.sqlite_version
    assert d["foreign_keys"] is True and d["recursive_triggers"] is True
    assert d["integrity_check"] == "ok" and d["chain_first_bad_seq"] is None
    assert d["last_seq"] == 2 and d["schema_version"] == store.SCHEMA_VERSION


def test_wal_is_never_used_even_if_the_file_was_created_in_wal_mode(db_path):
    """The report's SQLite WAL-reset fix needs >= 3.51.3.  This runtime may be older, so WAL is avoided outright."""
    pre = sqlite3.connect(db_path)
    assert pre.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
    pre.close()
    c = store.connect(db_path)
    assert store.diagnostics(c)["journal_mode"] == "delete"
    c.close()
