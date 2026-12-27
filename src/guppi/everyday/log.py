"""The execution log (design 4.3): append-only, hash-chained, in its own store.  The evidence kernel's ledger kinds are fixed, so
the lifecycle never goes there.  Tamper-resistant (triggers) and tamper-evident (the chain), not tamper-proof."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_ONE_US = timedelta(microseconds=1)
GENESIS = "0" * 64
# How long a connection waits for another connection's lock before `database is locked`.  SQLite's default is 5 s; a competing
# writer stalled past that (a loaded CI runner) made a concurrent append fail instead of wait.
BUSY_TIMEOUT_S = 30.0

SCHEMA = """
CREATE TABLE log(
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    at_us      INTEGER NOT NULL,
    kind       TEXT    NOT NULL,
    request_id TEXT,
    body       TEXT    NOT NULL,
    prev_hash  TEXT    NOT NULL,
    row_hash   TEXT    NOT NULL
);
CREATE TRIGGER log_seq_increases BEFORE INSERT ON log
    WHEN NEW.seq > 0 AND NEW.seq <= COALESCE((SELECT MAX(seq) FROM log), 0)
    BEGIN SELECT RAISE(ABORT, 'log seq must strictly increase'); END;
CREATE TRIGGER log_no_update BEFORE UPDATE ON log BEGIN SELECT RAISE(ABORT, 'log is append-only'); END;
CREATE TRIGGER log_no_delete BEFORE DELETE ON log BEGIN SELECT RAISE(ABORT, 'log is append-only'); END;
"""

# One request id is recorded once.  A second engine on the same log has its own in-memory fold, so its own check cannot see a
# request another engine recorded; the store refuses the duplicate.  It prevents duplicate `requested` rows for the same
# request id only: a stale engine can still append other records, so this alone does not keep the log replayable.
REQUEST_ONCE = """
CREATE TRIGGER IF NOT EXISTS log_request_id_once BEFORE INSERT ON log
    WHEN NEW.kind = 'requested' AND EXISTS (SELECT 1 FROM log WHERE kind = 'requested' AND request_id = NEW.request_id)
    BEGIN SELECT RAISE(ABORT, 'a request id is recorded once'); END;
"""


class LogTampered(Exception):
    pass


def to_us(moment: datetime) -> int:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("naive datetime has no defined instant")
    return (moment - _EPOCH) // _ONE_US



def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


@dataclass(frozen=True)
class Record:
    seq: int
    at_us: int
    kind: str
    request_id: str | None
    body: Mapping[str, Any]
    row_hash: str


def _hash(prev: str, at_us: int, kind: str, request_id: str | None, body_text: str) -> str:
    return hashlib.sha256(canonical([prev, at_us, kind, request_id, body_text]).encode()).hexdigest()


class ExecutionLog:
    def __init__(self, path: str | Path, clock: Callable[[], datetime]):
        self._clock = clock
        self._conn = sqlite3.connect(str(path), isolation_level=None, timeout=BUSY_TIMEOUT_S)
        if not self._conn.execute("SELECT name FROM sqlite_master WHERE name = 'log'").fetchone():
            self._conn.executescript(SCHEMA)
        self._conn.executescript(REQUEST_ONCE)                          # also guards a log created before this trigger existed
        bad = self.verify_chain()
        if bad is not None:
            self._conn.close()
            raise LogTampered(f"the execution log fails its hash chain at seq {bad}")

    def append(self, kind: str, request_id: str | None, body: Mapping[str, Any]) -> Record:
        text = canonical(body)
        at_us = to_us(self._clock())
        # The predecessor is read and the new row written under one write lock, so another connection cannot chain onto the same
        # predecessor in between and fork the hash chain.
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            row = self._conn.execute("SELECT row_hash FROM log ORDER BY seq DESC LIMIT 1").fetchone()
            prev = row[0] if row else GENESIS
            rhash = _hash(prev, at_us, kind, request_id, text)
            cur = self._conn.execute("INSERT INTO log(at_us, kind, request_id, body, prev_hash, row_hash) VALUES (?,?,?,?,?,?)",
                                     (at_us, kind, request_id, text, prev, rhash))
            seq = cur.lastrowid
            self._conn.execute("COMMIT")
        except BaseException:
            if self._conn.in_transaction:                              # a failed COMMIT can leave the transaction open
                self._conn.execute("ROLLBACK")
            raise
        return Record(seq, at_us, kind, request_id, json.loads(text), rhash)

    def records(self) -> list[Record]:
        return [Record(seq, at_us, kind, rid, json.loads(body), rhash) for seq, at_us, kind, rid, body, rhash in
                self._conn.execute("SELECT seq, at_us, kind, request_id, body, row_hash FROM log ORDER BY seq")]

    def verify_chain(self) -> int | None:
        """The first seq whose hash or link is wrong, or None."""
        prev, expected_seq = GENESIS, None
        for seq, at_us, kind, rid, body, pre, rhash in self._conn.execute(
                "SELECT seq, at_us, kind, request_id, body, prev_hash, row_hash FROM log ORDER BY seq"):
            if (expected_seq is not None and seq != expected_seq) or pre != prev or _hash(pre, at_us, kind, rid, body) != rhash:
                return seq
            prev, expected_seq = rhash, seq + 1
        return None

    def close(self) -> None:
        self._conn.close()
