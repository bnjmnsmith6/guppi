"""A kernel process that is killed with SIGKILL - no cleanup, no exception handling, no flushed buffers - at a chosen point.

Run by tests/test_process_kill.py as ``python3 tests/kill_worker.py <db path> <mode>``.  It builds the synthetic world on a
file database, ingests a few readings, prints ``ready``, shrinks SQLite's page cache to one page (so that a transaction writes
changed pages into the database file before it commits, and a kill inside it leaves a *hot* journal that recovery must roll
back), and then, depending on ``mode``:

* ``after-raw``     - the next ingest commits its raw payload, and the process dies before deriving anything;
* ``mid-derivation``- the next ingest dies inside the derivation transaction, after its derivation record was written but
                      before the transaction commits (SQLite's rollback journal is left behind, "hot");
* ``mid-revocation``- a revocation dies inside its transaction, after its ledger event was written;
* ``loop``          - ingests forever, one reading a second of fake time, until the parent kills it at an arbitrary moment.
"""
from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from guppi.kernel import store  # noqa: E402
from synthetic import build_world  # noqa: E402


def die() -> None:
    sys.stdout.flush()
    os.kill(os.getpid(), signal.SIGKILL)


def main(db_path: str, mode: str) -> None:
    world = build_world(db_path)
    for setpoint in (21, 22):
        world.clock.advance(seconds=1)
        world.s1(setpoint_c=setpoint)
    print("ready", flush=True)
    world.kernel._conn.execute("PRAGMA cache_size = 1")
    world.clock.advance(seconds=1)
    if mode == "after-raw":
        world.kernel._derive_entry = lambda *a, **kw: die()
        world.s1(setpoint_c=30)
    elif mode == "mid-derivation":
        append = store.append

        def append_then_die(conn, *, kind, **kw):
            seq = append(conn, kind=kind, **kw)
            if kind == "derivation":
                die()
            return seq
        store.append = append_then_die
        world.s1(setpoint_c=30)
    elif mode == "mid-revocation":
        append = store.append

        def append_then_die(conn, *, kind, **kw):
            seq = append(conn, kind=kind, **kw)
            if kind == "mapping_revoked":
                die()
            return seq
        store.append = append_then_die
        world.kernel.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="about to be cut off")
    elif mode == "loop":
        setpoint = 5
        while True:
            world.clock.advance(seconds=1)
            setpoint = 5 + (setpoint - 4) % 30
            world.s1(setpoint_c=setpoint)
    raise SystemExit(f"mode {mode!r} should not have returned")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
