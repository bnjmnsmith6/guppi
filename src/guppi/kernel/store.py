"""SQLite persistence for the evidence ledger; per-connection tables derived from it.

Guarantees, and their honest limits
-----------------------------------
* Only the LEDGER is persisted.  Everything derived from it (resources, sources, mappings and their status,
  interpretations, observations) lives in this connection's TEMP schema: restored from the ledger at every open,
  invisible to other connections and processes, and never written to the file as tables.  Interpretations are restored
  from ``derivation`` records - the full content of each derivation, appended to the ledger in the same transaction that
  produced it.  Those records ARE persisted derived content, protected only as well as the rest of the ledger, so the
  kernel does not trust them as restored: it re-derives each from its raw payload before treating it as verified (see
  ``EvidenceKernel``), and one it cannot yet re-derive blocks action.
* The ledger is append-only: BEFORE UPDATE / BEFORE DELETE triggers abort.  SQLite's ``INSERT OR REPLACE`` deletes
  conflicting rows *without* firing delete triggers unless ``recursive_triggers`` is ON, so the pragma is set on every
  connection, and a trigger refuses any explicit ``seq`` that does not strictly increase.  An append that a planted
  trigger silently discards is noticed (the row must be there afterwards).
* The ledger is hash-chained (``prev_hash`` / ``row_hash``), so editing or deleting a row is detected by ``verify_chain``
  unless the chain is recomputed from that row onwards, and the kernel refuses to open a ledger that fails it, fails
  ``PRAGMA integrity_check``, or whose schema (tables, indexes, triggers) differs from what this module installs.  That is
  tamper-EVIDENCE against naive edits only.  It is NOT authentication: the chain has no key, so whoever can write the
  file can append rows that verify, rewrite any row and recompute the chain after it, or delete the tail if they also
  lower ``sqlite_sequence``.  Re-deriving records catches a rewritten or appended derivation of a genuine payload; a
  rewritten or forged PAYLOAD, derived honestly, is indistinguishable from evidence.  Detecting that needs a key or a
  head hash anchored outside the file; both are out of scope here (a decision for the reviewer).
* WAL is deliberately not used.  The research report requires SQLite >= 3.51.3 for a WAL-reset fix; the
  runtime here may be older, and this experiment has no concurrency need, so the rollback journal is forced.
"""
from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .contract import canon_json

SCHEMA_VERSION = 6          # 2: event-time bounds; 3: the value as reported; 4: only the ledger is persisted, with derivation records;
                            # 5: boolean / enum values validated per value, code tables, adapter identity recorded at proposal;
                            # 6: an approved meaning that cannot run quarantines (records derived under 5 need not reproduce)
GENESIS = "0" * 64

LEDGER_KINDS = (
    "raw", "resource_registered", "source_registered",
    "mapping_proposed", "mapping_approved", "mapping_approval_denied", "mapping_revoked", "reinterpret", "derivation",
)

_LEDGER_DDL = """
CREATE TABLE ledger(
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    at_us       INTEGER NOT NULL,
    kind        TEXT    NOT NULL,
    source_id   TEXT,
    body        BLOB    NOT NULL,
    body_sha256 TEXT    NOT NULL,
    prev_hash   TEXT    NOT NULL,
    row_hash    TEXT    NOT NULL
);
CREATE INDEX ledger_kind_source ON ledger(kind, source_id);
CREATE TRIGGER ledger_seq_increases BEFORE INSERT ON ledger
    WHEN NEW.seq > 0 AND NEW.seq <= COALESCE((SELECT MAX(seq) FROM ledger), 0)
    BEGIN SELECT RAISE(ABORT, 'ledger seq must strictly increase'); END;

CREATE TRIGGER ledger_no_update BEFORE UPDATE ON ledger BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER ledger_no_delete BEFORE DELETE ON ledger BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
"""

_DERIVED_DDL = """
-- DERIVED from the ledger, per connection (TEMP), rebuilt at every open; never persisted
CREATE TEMP TABLE resource(
    resource_id TEXT PRIMARY KEY,
    at_seq      INTEGER NOT NULL,
    spec        TEXT    NOT NULL
);
CREATE TEMP TABLE source(
    source_id   TEXT PRIMARY KEY,
    at_seq      INTEGER NOT NULL,
    description TEXT    NOT NULL
);
CREATE TEMP TABLE mapping(
    mapping_id     INTEGER PRIMARY KEY,
    source_id      TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    adapter_ref    TEXT NOT NULL,
    adapter_sha256 TEXT NOT NULL,
    spec           TEXT NOT NULL
);
CREATE TEMP TABLE mapping_status(
    mapping_id INTEGER NOT NULL REFERENCES mapping(mapping_id),
    at_seq     INTEGER NOT NULL,
    status     TEXT    NOT NULL CHECK (status IN ('proposed', 'approved', 'revoked')),
    validated  TEXT,                         -- approved: per boolean / enum target, the values its evidence validated (JSON)
    PRIMARY KEY (mapping_id, at_seq)
);
CREATE TEMP TABLE interpretation(            -- the derivation "activity" (PROV-lite): what was decided about a raw, by which mapping
    interp_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at_seq           INTEGER NOT NULL,
    raw_seq          INTEGER NOT NULL,
    mapping_id       INTEGER REFERENCES mapping(mapping_id),
    adapter_sha256   TEXT,
    disposition      TEXT NOT NULL CHECK (disposition IN ('interpreted', 'quarantined')),
    reasons          TEXT NOT NULL,
    declared_version TEXT,
    unmapped         TEXT NOT NULL,
    verified         INTEGER NOT NULL CHECK (verified IN (0, 1)),  -- 1: derived, or re-derived from the evidence, by this process
    skew_us          INTEGER NOT NULL          -- the future-skew allowance it was derived under (bounds how late its claims can be timed)
);
CREATE INDEX interpretation_raw ON interpretation(raw_seq);
CREATE TEMP TABLE observation(               -- typed claims; quality is judged by the kernel, never by the source
    obs_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    interp_id       INTEGER NOT NULL REFERENCES interpretation(interp_id),
    raw_seq         INTEGER NOT NULL,
    at_seq          INTEGER NOT NULL,
    source_id       TEXT    NOT NULL,
    mapping_id      INTEGER NOT NULL REFERENCES mapping(mapping_id),
    resource_id     TEXT    NOT NULL,
    property        TEXT    NOT NULL,
    value           TEXT    NOT NULL,        -- the mapping's interpretation (canonical) when valid; as reported when invalid
    unit            TEXT,
    reported_value  TEXT    NOT NULL,        -- what the source said, before any interpretation
    reported_unit   TEXT,
    observed_at_us  INTEGER,                 -- the instant the source's clock claimed, if any (kept even when it is the defect)
    observed_at_raw TEXT,
    observed_earliest_us INTEGER,            -- admissible event-time bounds: equal for a device-clock instant; NULL earliest = unbounded
    observed_latest_us   INTEGER,
    time_basis      TEXT    NOT NULL CHECK (time_basis IN ('device_clock', 'receipt_bounded', 'none')),
    received_at_us  INTEGER NOT NULL,        -- ingestion time on GUPPI's own clock: when GUPPI observed the data, not when it happened
    quality         TEXT    NOT NULL CHECK (quality IN ('valid', 'invalid')),
    reasons         TEXT    NOT NULL,
    uncertainties   TEXT    NOT NULL,
    ttl_seconds     INTEGER NOT NULL,
    basis           TEXT    NOT NULL
);
CREATE INDEX observation_target ON observation(resource_id, property);
"""

DERIVED_TABLES = ("resource", "source", "mapping", "mapping_status", "interpretation", "observation")    # TEMP, per connection


class StoreError(Exception):
    pass


class LedgerTampered(StoreError):
    pass


class DerivedStateMismatch(StoreError):
    """Derived state cannot be (re)built consistently with the ledger's derivation records.  ``problems`` lists every one found."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems[:20]) + (f" (and {len(problems) - 20} more)" if len(problems) > 20 else ""))
        self.problems = problems


def _install(conn: sqlite3.Connection) -> None:
    conn.executescript(_LEDGER_DDL)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


_ANALYZE_TABLES = ("sqlite_stat1", "sqlite_stat2", "sqlite_stat3", "sqlite_stat4")


def _schema(conn: sqlite3.Connection) -> set[tuple]:
    """The persisted schema objects, as (type, name, table, sql).  Only the statistics TABLES that ANALYZE writes are ignored, by
    exact name: a trigger, view or index is never exempt, whatever it is called."""
    return {r for r in conn.execute("SELECT type, name, tbl_name, sql FROM main.sqlite_master") if not (r[0] == "table" and r[1] in _ANALYZE_TABLES)}


def startup_problems(conn: sqlite3.Connection) -> list[str]:
    """Everything that makes a persisted ledger unfit to serve from: page-level corruption (including an index that disagrees
    with its table), a schema that differs from what ``_install`` creates (e.g. a dropped append-only trigger, or an extra
    trigger that would fire on the kernel's own writes), and a broken hash chain."""
    problems = [f"integrity_check: {r[0]}" for r in conn.execute("PRAGMA integrity_check") if r[0] != "ok"]
    reference = sqlite3.connect(":memory:")
    try:
        _install(reference)
        expected = _schema(reference)
    finally:
        reference.close()
    actual = _schema(conn)
    problems += [f"schema object missing or altered: {obj[0]} {obj[1]}" for obj in sorted(expected - actual, key=str)]
    problems += [f"unexpected schema object: {obj[0]} {obj[1]}" for obj in sorted(actual - expected, key=str)]
    bad = verify_chain(conn)
    if bad is not None:
        problems.append(f"ledger hash chain fails at seq {bad}")
    return problems


def connect(path: str | Path) -> sqlite3.Connection:
    """Open (creating if empty) a ledger database with every integrity pragma set."""
    conn = sqlite3.connect(str(path), isolation_level=None)        # we manage transactions explicitly
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA recursive_triggers = ON")                  # without this INSERT OR REPLACE bypasses delete triggers
    conn.execute("PRAGMA temp_store = MEMORY")                     # derived state: this connection's memory only
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = DELETE")                 # never WAL here (see module docstring)
    has_ledger = conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='ledger'").fetchone()
    if not has_ledger:
        _install(conn)
    else:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            conn.close()
            raise StoreError(f"unsupported schema version {version} (expected {SCHEMA_VERSION})")
    conn.executescript(_DERIVED_DDL)                                # empty; the kernel rebuilds it from the ledger
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


# --------------------------------------------------------------------------- hash chain

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def row_hash(prev_hash: str, seq: int, at_us: int, kind: str, source_id: str | None, body_sha256: str) -> str:
    return _sha256(canon_json([prev_hash, seq, at_us, kind, source_id, body_sha256]))


def tail(conn: sqlite3.Connection) -> tuple[int, str]:
    """(seq, row_hash) of the last ledger row, or (0, GENESIS)."""
    return _tail(conn)


def _tail(conn: sqlite3.Connection) -> tuple[int, str]:
    row = conn.execute("SELECT seq, row_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
    return (row[0], row[1]) if row else (0, GENESIS)


def _highest_seq_ever(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT seq FROM main.sqlite_sequence WHERE name = 'ledger'").fetchone()     # main: TEMP has its own
    return row[0] if row else 0


def append(conn: sqlite3.Connection, *, at_us: int, kind: str, source_id: str | None, body: bytes) -> int:
    """Append one event.  Caller owns the surrounding transaction.  Returns its ledger seq."""
    if kind not in LEDGER_KINDS:
        raise StoreError(f"unknown ledger kind {kind!r}")
    tail_seq, tail_hash = _tail(conn)
    if _highest_seq_ever(conn) > tail_seq:
        raise LedgerTampered("ledger tail has been truncated; refusing to append")
    seq = tail_seq + 1
    body = bytes(body)
    body_sha = _sha256(body)
    inserted = conn.execute(
        "INSERT INTO ledger(seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash) VALUES (?,?,?,?,?,?,?,?)",
        (seq, at_us, kind, source_id, body, body_sha, tail_hash, row_hash(tail_hash, seq, at_us, kind, source_id, body_sha)),
    ).rowcount
    if inserted != 1 or _tail(conn)[0] != seq:            # e.g. a trigger planted after open that silently discards the insert
        raise LedgerTampered(f"appending seq {seq} did not take effect; refusing to continue")
    return seq


def copy_row(conn: sqlite3.Connection, row: tuple) -> None:
    """Copy one ledger row verbatim (used by rebuild).  The chain must continue unbroken."""
    seq, at_us, kind, source_id, body, body_sha, prev_hash, rhash = row
    tail_seq, tail_hash = _tail(conn)
    if seq != tail_seq + 1 or prev_hash != tail_hash:
        raise LedgerTampered(f"cannot copy seq {seq}: chain does not continue")
    if _sha256(body) != body_sha or row_hash(prev_hash, seq, at_us, kind, source_id, body_sha) != rhash:
        raise LedgerTampered(f"seq {seq} fails its own hash")
    conn.execute("INSERT INTO ledger(seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash) VALUES (?,?,?,?,?,?,?,?)", row)


LEDGER_COLUMNS = "seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash"


def read_verified(conn: sqlite3.Connection, seq: int, verified_row_hash: str | None) -> tuple:
    """One ledger row, re-checked against the row hash the caller verified when it first read or wrote that row (as part of
    the whole chain at open, or on append).  Bytes read back later therefore cannot have been swapped underneath the caller,
    however the swap recomputed the file's own digests and links.  Returns (seq, at_us, kind, source_id, body)."""
    row = conn.execute(f"SELECT {LEDGER_COLUMNS} FROM ledger WHERE seq = ?", (seq,)).fetchone()
    if row is None:
        raise LedgerTampered(f"seq {seq} is missing")
    seq, at_us, kind, source_id, body, _, prev_hash, _ = row
    if verified_row_hash is None or row_hash(prev_hash, seq, at_us, kind, source_id, _sha256(body)) != verified_row_hash:
        raise LedgerTampered(f"seq {seq} fails its hash (it is not the row verified earlier)")
    return seq, at_us, kind, source_id, body


def verify_chain(conn: sqlite3.Connection) -> int | None:
    """Return the first seq at which the ledger fails verification, or None when it is intact."""
    prev, expected = GENESIS, 1
    for seq, at_us, kind, source_id, body, body_sha, prev_hash, rhash in conn.execute(f"SELECT {LEDGER_COLUMNS} FROM ledger ORDER BY seq"):
        if seq != expected:
            return expected                                          # a row is missing here
        if prev_hash != prev or _sha256(body) != body_sha or rhash != row_hash(prev_hash, seq, at_us, kind, source_id, body_sha):
            return seq
        prev, expected = rhash, expected + 1
    if _highest_seq_ever(conn) >= expected:                          # tail rows were deleted
        return expected
    return None


def diagnostics(conn: sqlite3.Connection) -> dict:
    return {
        "sqlite_version": sqlite3.sqlite_version,
        "journal_mode": conn.execute("PRAGMA journal_mode").fetchone()[0],
        "foreign_keys": bool(conn.execute("PRAGMA foreign_keys").fetchone()[0]),
        "recursive_triggers": bool(conn.execute("PRAGMA recursive_triggers").fetchone()[0]),
        "schema_version": conn.execute("PRAGMA user_version").fetchone()[0],
        "last_seq": _tail(conn)[0],
        "chain_first_bad_seq": verify_chain(conn),
        "integrity_check": conn.execute("PRAGMA integrity_check").fetchone()[0],
    }
