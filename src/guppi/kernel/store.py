"""SQLite persistence for the evidence ledger and the tables derived from it.

Guarantees, and their honest limits
-----------------------------------
* Every table is append-only: BEFORE UPDATE / BEFORE DELETE triggers abort.  SQLite's
  ``INSERT OR REPLACE`` deletes conflicting rows *without* firing delete triggers unless
  ``recursive_triggers`` is ON, so the pragma is set on every connection, and the ledger also carries a
  trigger that refuses any explicit ``seq`` that does not strictly increase.
* The ledger is hash-chained (``prev_hash`` / ``row_hash``) so tampering by someone who can drop triggers
  is *detected* by ``verify_chain`` (including deletion of the tail, via ``sqlite_sequence``).
  That makes it tamper-resistant and tamper-evident.  It is NOT tamper-proof: whoever can rewrite the whole
  file and recompute the chain can forge history.  Anchoring the head hash elsewhere is out of scope.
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

SCHEMA_VERSION = 3          # 2: observations carry event-time bounds, a time basis and uncertainties; 3: the value as reported
GENESIS = "0" * 64

LEDGER_KINDS = (
    "raw", "resource_registered", "source_registered",
    "mapping_proposed", "mapping_approved", "mapping_approval_denied", "mapping_revoked", "reinterpret",
)

_DDL = """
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

-- everything below is DERIVED from the ledger and can be rebuilt from it
CREATE TABLE resource(
    resource_id TEXT PRIMARY KEY,
    at_seq      INTEGER NOT NULL REFERENCES ledger(seq),
    spec        TEXT    NOT NULL
);
CREATE TABLE source(
    source_id   TEXT PRIMARY KEY,
    at_seq      INTEGER NOT NULL REFERENCES ledger(seq),
    description TEXT    NOT NULL
);
CREATE TABLE mapping(
    mapping_id     INTEGER PRIMARY KEY REFERENCES ledger(seq),
    source_id      TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    adapter_ref    TEXT NOT NULL,
    adapter_sha256 TEXT NOT NULL,
    spec           TEXT NOT NULL
);
CREATE TABLE mapping_status(
    mapping_id INTEGER NOT NULL REFERENCES mapping(mapping_id),
    at_seq     INTEGER NOT NULL REFERENCES ledger(seq),
    status     TEXT    NOT NULL CHECK (status IN ('proposed', 'approved', 'revoked')),
    PRIMARY KEY (mapping_id, at_seq)
);
CREATE TABLE interpretation(            -- the derivation "activity" (PROV-lite): what was decided about a raw, by which mapping
    interp_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at_seq           INTEGER NOT NULL REFERENCES ledger(seq),
    raw_seq          INTEGER NOT NULL REFERENCES ledger(seq),
    mapping_id       INTEGER REFERENCES mapping(mapping_id),
    adapter_sha256   TEXT,
    disposition      TEXT NOT NULL CHECK (disposition IN ('interpreted', 'quarantined')),
    reasons          TEXT NOT NULL,
    declared_version TEXT,
    unmapped         TEXT NOT NULL
);
CREATE INDEX interpretation_raw ON interpretation(raw_seq);
CREATE TABLE observation(               -- typed claims; quality is judged by the kernel, never by the source
    obs_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    interp_id       INTEGER NOT NULL REFERENCES interpretation(interp_id),
    raw_seq         INTEGER NOT NULL REFERENCES ledger(seq),
    at_seq          INTEGER NOT NULL REFERENCES ledger(seq),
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

DERIVED_TABLES = ("resource", "source", "mapping", "mapping_status", "interpretation", "observation")
ALL_TABLES = ("ledger", *DERIVED_TABLES)


class StoreError(Exception):
    pass


class LedgerTampered(StoreError):
    pass


def _install(conn: sqlite3.Connection) -> None:
    script = [_DDL]
    for t in ALL_TABLES:
        script.append(f"CREATE TRIGGER {t}_no_update BEFORE UPDATE ON {t} BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END;")
        script.append(f"CREATE TRIGGER {t}_no_delete BEFORE DELETE ON {t} BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END;")
    conn.executescript("\n".join(script))
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def connect(path: str | Path) -> sqlite3.Connection:
    """Open (creating if empty) a ledger database with every integrity pragma set."""
    conn = sqlite3.connect(str(path), isolation_level=None)        # we manage transactions explicitly
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA recursive_triggers = ON")                  # without this INSERT OR REPLACE bypasses delete triggers
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = DELETE")                 # never WAL here (see module docstring)
    has_ledger = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ledger'").fetchone()
    if not has_ledger:
        _install(conn)
    else:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            raise StoreError(f"unsupported schema version {version} (expected {SCHEMA_VERSION})")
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


def _tail(conn: sqlite3.Connection) -> tuple[int, str]:
    row = conn.execute("SELECT seq, row_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
    return (row[0], row[1]) if row else (0, GENESIS)


def _highest_seq_ever(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'ledger'").fetchone()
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
    conn.execute(
        "INSERT INTO ledger(seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash) VALUES (?,?,?,?,?,?,?,?)",
        (seq, at_us, kind, source_id, body, body_sha, tail_hash, row_hash(tail_hash, seq, at_us, kind, source_id, body_sha)),
    )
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
