"""Differential oracle and structural invariants over seeded random histories.

The oracle below is a deliberately naive re-implementation of the projection rule table (see ``kernel/project.py``'s
docstring), written with plain loops over plain tuples: it never touches SQL, the ledger, or the kernel's
data structures.  Scenarios go through the real ingest path, so the oracle also checks interpretation, storage and
loading, not just the final arithmetic.  Everything is seeded; a failure prints the seed that reproduces it.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

import pytest

from guppi.kernel import Reason, Status
from guppi.kernel.contract import to_us
from synthetic import (
    CANONICAL, PERMUTED, T0, FakeClock, add_estimate_source, add_thermostat_clone, build_world, send, thermostat_payload, zone_line,
)

TOLERANCE = Fraction(1, 2)
CELSIUS = ["20.0", "20.2", "20.4", "20.5", "21.0", "24.5"]
KINDS = ["valid", "out_of_range", "no_timestamp", "naive_timestamp", "ahead_of_receipt"]
KIND_WEIGHTS = [70, 8, 8, 7, 7]
OFFSETS = [0, 0, 0, 10, 30, 100, 250, 500]


@dataclass
class Ev:
    src: str
    valid: bool
    observed_us: int | None
    effective_us: int
    value: Fraction | None
    ttl: int
    basis: str
    obs_id: int
    raw_seq: int


def fahrenheit(celsius: str) -> str:
    f = Fraction(celsius) * 9 / 5 + 32
    return format(Decimal(f.numerator) / Decimal(f.denominator), "f")


# ------------------------------------------------------------------ the oracle (independent of the kernel's code)

def oracle(events: list[Ev], now_us: int) -> dict:
    excluded: dict[int, str] = {}
    live = []
    for e in events:
        if e.effective_us > now_us:
            excluded[e.obs_id] = "observed_after_now"
        else:
            live.append(e)
    claims, bad_sources = [], []
    for src in sorted({e.src for e in live}):
        mine = [e for e in live if e.src == src]
        newest = max(e.effective_us for e in mine)
        for e in mine:
            if e.effective_us < newest:
                excluded[e.obs_id] = "superseded"
        top = sorted([e for e in mine if e.effective_us == newest], key=lambda e: e.obs_id)
        if not any(e.valid for e in top):
            for e in top:
                excluded[e.obs_id] = "latest_invalid"
            bad_sources.append(src)
            continue
        seen: list[Fraction] = []
        for e in top:
            if not e.valid:
                excluded[e.obs_id] = "invalid"
            elif e.value in seen:
                excluded[e.obs_id] = "duplicate"
            else:
                seen.append(e.value)
                claims.append(e)
    fresh_ids = {e.obs_id for e in claims if now_us - e.observed_us < e.ttl * 1_000_000}
    fresh = [e for e in claims if e.obs_id in fresh_ids]
    old = [e for e in claims if e.obs_id not in fresh_ids]
    for e in old:
        excluded[e.obs_id] = "ttl_expired"
    out = {"excluded": excluded, "supporting": set(), "conflicting": set(), "has_invalid_source": bool(bad_sources),
           "estimate": None, "range": None, "agreeing": 0, "last": None}
    rank = lambda e: (-e.observed_us, e.src, e.obs_id)         # noqa: E731
    if fresh:
        values = [e.value for e in fresh]
        out["range"] = (min(values), max(values))
        if max(values) - min(values) > TOLERANCE:
            out["status"], out["conflicting"], out["range"] = "disputed", {e.obs_id for e in fresh}, (min(values), max(values))
        else:
            out["status"] = "estimated" if all(e.basis == "estimated" for e in fresh) else "known"
            out["supporting"], out["agreeing"] = {e.obs_id for e in fresh}, len({e.src for e in fresh})
            out["estimate"] = min(fresh, key=rank).value
    elif old:
        last = min(old, key=rank)
        out["status"], out["last"] = "stale", (last.value, last.observed_us, Fraction(now_us - last.observed_us, 1_000_000))
    elif bad_sources:
        out["status"] = "invalid"
    else:
        out["status"] = "unknown"
    return out


# ------------------------------------------------------------------ scenario generation (through the real ingest path)

def make_scenario(seed: int, ids):
    rng = random.Random(seed)
    clock = FakeClock(T0 + timedelta(seconds=1000))
    world = build_world(":memory:", clock, ids)
    add_thermostat_clone(world, "tstat-c1")
    add_estimate_source(world, "model-1")
    sources = {"s1": (ids.s1, "thermo", 300, "measured"), "s2": (ids.s2, "line", 600, "measured"),
               "c1": ("tstat-c1", "thermo", 300, "measured"), "m1": ("model-1", "line", 600, "estimated")}
    events: list[Ev] = []
    for _ in range(rng.randint(5, 16)):
        clock.advance(seconds=rng.randint(0, 90))
        key = rng.choice(sorted(sources))
        source_id, wire, ttl, basis = sources[key]
        kind = rng.choices(KINDS, KIND_WEIGHTS)[0]
        celsius = rng.choice(CELSIUS)
        at = clock.now - timedelta(seconds=rng.choice(OFFSETS))
        receipt_us = to_us(clock.now)
        value, observed_us, valid = Fraction(celsius), to_us(at), kind == "valid"
        if wire == "thermo":
            if kind == "out_of_range":
                payload = thermostat_payload(at, temp_c=9999)
            elif kind == "no_timestamp":
                payload = thermostat_payload(at, temp_c=float(celsius), omit=("ts",))
            elif kind == "naive_timestamp":
                payload = thermostat_payload(at, temp_c=float(celsius))
                stamp = at.isoformat().replace("+00:00", "Z")
                payload = payload.replace(stamp.encode(), stamp.replace("Z", "").encode())
            elif kind == "ahead_of_receipt":
                at = clock.now + timedelta(hours=2)
                payload, observed_us = thermostat_payload(at, temp_c=float(celsius)), to_us(at)
            else:
                payload = thermostat_payload(at, temp_c=float(celsius))
        else:
            if kind == "out_of_range":
                payload = zone_line(at, "9999", "F")
            elif kind in ("no_timestamp", "naive_timestamp"):
                payload = zone_line(None, fahrenheit(celsius), "F")
            elif kind == "ahead_of_receipt":
                at = clock.now + timedelta(hours=2)
                payload, observed_us = zone_line(at, fahrenheit(celsius), "F"), to_us(at)
            else:
                payload = zone_line(at, fahrenheit(celsius), "F")
        receipt = world.kernel.ingest(source_id, payload)
        trusted_time = valid or kind == "out_of_range"                       # invalid for its value, but the claimed time is sound
        events.append(Ev(source_id, valid, observed_us if valid else None, observed_us if trusted_time else receipt_us,
                         value if valid else None, ttl, basis, receipt.observation_ids[0], receipt.raw_seq))
    return rng, world, events


def check_invariants(world, p):
    assert p.bucket_ids() == [r[0] for r in world.kernel._conn.execute(
        "SELECT obs_id FROM observation WHERE resource_id=? AND property=? AND at_seq<=? ORDER BY obs_id", (p.resource_id, p.property, p.upto_seq))]
    assert (p.estimate is not None) == (p.status in (Status.KNOWN, Status.ESTIMATED))
    assert (p.last_observed is not None) == (p.status is Status.STALE)
    if p.status is Status.DISPUTED:
        assert len(p.conflicting) >= 2 and p.supporting == () and p.estimate is None
    elif p.status in (Status.KNOWN, Status.ESTIMATED):
        assert p.supporting and p.conflicting == () and p.value_range is not None and p.agreeing_sources >= 1
        assert p.value_range[0] <= p.estimate <= p.value_range[1]
    else:
        assert p.supporting == () and p.conflicting == () and p.agreeing_sources == 0
    ledger = {r[0] for r in world.kernel._conn.execute("SELECT obs_id FROM observation")}
    assert set(p.bucket_ids()) <= ledger                                                           # every cited id exists
    assert p.uncertainties == ()                                                                   # every time here is an instant (F1 adds nothing)
    assert p.actionable == (p.status is Status.KNOWN)


@pytest.mark.parametrize("chunk", range(10))
def test_projection_matches_the_independent_oracle_over_random_histories(chunk):
    checked = 0
    seen = set()
    for seed in range(chunk * 30, chunk * 30 + 30):
        ids = CANONICAL if seed % 2 == 0 else PERMUTED
        rng, world, events = make_scenario(seed, ids)
        horizons = sorted({events[-1].raw_seq, events[len(events) // 2].raw_seq, events[0].raw_seq})
        for horizon in horizons:
            known_events = [e for e in events if e.raw_seq <= horizon]
            for delta in (-300, 0, 100, 350, 700, 2500):
                now = world.clock.now + timedelta(seconds=delta)
                p = world.kernel.project(ids.zone, ids.temperature, now=now, upto_seq=horizon)
                want = oracle(known_events, to_us(now))
                ctx = f"seed={seed} horizon={horizon} delta={delta}"
                assert p.status.value == want["status"], ctx
                assert set(p.supporting) == want["supporting"], ctx
                assert set(p.conflicting) == want["conflicting"], ctx
                assert {obs: reason.value for obs, reason in p.excluded} == want["excluded"], ctx
                assert p.agreeing_sources == want["agreeing"], ctx
                assert p.value_range == want["range"], ctx
                assert p.estimate == want["estimate"], ctx
                assert (Reason.LATEST_INVALID in p.reasons) == want["has_invalid_source"], ctx
                if want["last"] is not None:
                    value, observed_at, age = p.last_observed
                    assert (value, to_us(observed_at), age) == want["last"], ctx
                check_invariants(world, p)
                seen.add(p.status)
                checked += 1
        world.kernel.close()
    assert checked == 30 * 3 * 6                                                                   # 30 histories x 3 horizons x 6 query instants, none skipped
    assert seen


def test_the_random_histories_actually_reach_every_status():
    """Guards the oracle test against passing vacuously: across the seeds it uses, every status must occur."""
    reached = set()
    for seed in range(0, 300, 3):
        ids = CANONICAL if seed % 2 == 0 else PERMUTED
        _, world, events = make_scenario(seed, ids)
        for delta in (-300, 0, 100, 350, 700, 2500):
            reached.add(world.kernel.project(ids.zone, ids.temperature, now=world.clock.now + timedelta(seconds=delta)).status)
        world.kernel.close()
    assert reached == set(Status), f"statuses never reached: {set(Status) - reached}"


@pytest.mark.parametrize("seed", range(25))
def test_every_history_rebuilds_identically_from_its_ledger(seed):
    ids = CANONICAL if seed % 2 == 0 else PERMUTED
    _, world, events = make_scenario(1000 + seed, ids)
    rebuilt = world.kernel.rebuild_into(":memory:")
    for table in ("interpretation", "observation", "mapping_status"):
        assert rebuilt._conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall() == world.kernel._conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
    for delta in (0, 400):
        now = world.clock.now + timedelta(seconds=delta)
        assert rebuilt.project_all(now=now) == world.kernel.project_all(now=now)


@pytest.mark.parametrize("seed", range(25))
def test_the_ledger_is_only_ever_extended_never_changed(seed):
    """Ingesting more evidence can never alter, reorder or remove a row that was already there."""
    ids = CANONICAL if seed % 2 == 0 else PERMUTED
    rng, world, events = make_scenario(2000 + seed, ids)
    kernel = world.kernel
    snapshot = lambda: kernel._conn.execute("SELECT seq, at_us, kind, source_id, body, body_sha256, prev_hash, row_hash FROM ledger ORDER BY seq").fetchall()     # noqa: E731
    derived = lambda: {t: kernel._conn.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall() for t in ("interpretation", "observation")}                      # noqa: E731
    before, derived_before = snapshot(), derived()
    for i in range(10):
        world.clock.advance(seconds=rng.randint(0, 60))
        send(world, rng.choice([ids.s1, "tstat-c1"]), temp_c=float(rng.choice(CELSIUS)))
    after, derived_after = snapshot(), derived()
    assert after[:len(before)] == before and len(after) == len(before) + 20                        # untouched prefix; each ingest appends its raw row...
    assert [row[2] for row in after[len(before):]] == ["raw", "derivation"] * 10                      # ...then the record of what was derived from it
    for table, rows in derived_before.items():
        assert derived_after[table][:len(rows)] == rows, f"{table} rows were altered"
    assert kernel.verify_chain() is None
