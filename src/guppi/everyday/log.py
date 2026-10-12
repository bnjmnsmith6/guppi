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
        self._conn = sqlite3.connect(str(path), isolation_level=None)
        if not self._conn.execute("SELECT name FROM sqlite_master WHERE name = 'log'").fetchone():
            self._conn.executescript(SCHEMA)
        bad = self.verify_chain()
        if bad is not None:
            self._conn.close()
            raise LogTampered(f"the execution log fails its hash chain at seq {bad}")

    def append(self, kind: str, request_id: str | None, body: Mapping[str, Any]) -> Record:
        text = canonical(body)
        at_us = to_us(self._clock())
        row = self._conn.execute("SELECT row_hash FROM log ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row[0] if row else GENESIS
        rhash = _hash(prev, at_us, kind, request_id, text)
        cur = self._conn.execute("INSERT INTO log(at_us, kind, request_id, body, prev_hash, row_hash) VALUES (?,?,?,?,?,?)",
                                 (at_us, kind, request_id, text, prev, rhash))
        return Record(cur.lastrowid, at_us, kind, request_id, json.loads(text), rhash)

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
