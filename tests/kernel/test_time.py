"""F1 (CENTRAL CHANGE #2): event time vs ingestion time, for sources with and without a usable clock.

A generic, test-only source is used so nothing here depends on the CW-3: each payload line is either
``value,@<epoch seconds>`` (an instant on the source's clock) or ``value,<seconds>`` (no clock: "this long before you
received it").  Rules under test:

* ingestion (receipt) time records when GUPPI observed the data; it is never presented as the event time;
* a clockless claim gets an event-time *interval* - latest = receipt - offset; earliest = latest - the mapping's declared
  maximum delivery delay, or unknown if none is declared;
* freshness is judged on the whole interval, order only where the evidence establishes it.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from guppi.kernel import (
    Claim, ConformanceCase, ConformanceFailure, Disposition, ExpectedObservation, ParsedPayload, Reason, SourceMapping, Status, TargetSpec,
)
from guppi.kernel.contract import from_us, to_us
from synthetic import T0

DELAY = 120


class RelativeTimeAdapter:
    def __init__(self, resource_id: str, prop: str):
        self.resource_id, self.prop = resource_id, prop

    def declared_version(self, payload: bytes):
        return "1"

    def parse(self, payload: bytes) -> ParsedPayload:
        claims = []
        for line in payload.decode().splitlines():
            value, when = line.split(",")
            if when.startswith("@"):
                claims.append(Claim(self.resource_id, self.prop, float(value), "C", datetime.fromtimestamp(int(when[1:]), tz=timezone.utc), when))
            elif when.startswith("both"):
                claims.append(Claim(self.resource_id, self.prop, float(value), "C", T0, when, before_receipt=timedelta(0)))
            else:
                claims.append(Claim(self.resource_id, self.prop, float(value), "C", None, None, before_receipt=timedelta(seconds=int(when))))
        return ParsedPayload(claims)


def onboard(world, source="rel", delay=DELAY):
    ids, k = world.ids, world.kernel
    k.install_adapter(f"rel@{source}", RelativeTimeAdapter(ids.zone, ids.temperature))
    k.register_source(source, "test source with or without a clock", actor="operator")
    mapping = SourceMapping(source, "1", f"rel@{source}", {(ids.zone, ids.temperature): TargetSpec({"C": (1, 0)}, ttl_seconds=300)},
                            max_delivery_delay_seconds=delay)
    mapping_id = k.propose_mapping(mapping, actor="operator")
    case = ConformanceCase(b"21.5,10", T0, (ExpectedObservation(ids.zone, ids.temperature, 21.5, None, before_receipt=timedelta(seconds=10)),), provenance="reference thermometer (synthetic)")
    k.approve_mapping(mapping_id, actor="operator", rationale="reference thermometer, clockless", cases=[case])
    return mapping_id


def time_rows(world):
    cur = world.kernel._conn.execute("SELECT obs_id, observed_at_us, observed_earliest_us, observed_latest_us, time_basis, received_at_us, "
                                     "observed_at_raw, quality, reasons, uncertainties FROM observation ORDER BY obs_id")
    keys = ["obs_id", "observed_at_us", "earliest", "latest", "basis", "received", "raw", "quality", "reasons", "uncertainties"]
    return [dict(zip(keys, r)) for r in cur]


def us(seconds: float) -> int:
    return int(seconds * 1_000_000)


# ------------------------------------------------------------------ representation: an interval, never an invented instant

def test_a_clockless_claim_gets_bounds_from_the_receipt_clock_not_an_instant(world):
    onboard(world)
    world.kernel.ingest("rel", b"20.5,30")
    (row,) = time_rows(world)
    received = to_us(world.clock.now)
    assert row["observed_at_us"] is None, "no physical event instant may be invented"
    assert row["basis"] == "receipt_bounded" and row["received"] == received
    assert row["latest"] == received - us(30) and row["earliest"] == received - us(30) - us(DELAY)
    assert row["quality"] == "valid" and json.loads(row["uncertainties"]) == ["event_time_bounded"]
    assert row["raw"] == "0:00:30 before receipt"


def test_without_a_declared_delivery_bound_the_earliest_possible_time_is_unknown(world):
    onboard(world, delay=None)
    world.kernel.ingest("rel", b"20.5,0")
    (row,) = time_rows(world)
    assert row["earliest"] is None and row["latest"] == row["received"]


def test_a_device_clock_instant_is_kept_exact_and_separate_from_receipt(world):
    onboard(world)
    world.clock.advance(seconds=600)                                     # delivered ten minutes late
    world.kernel.ingest("rel", f"20.5,@{int(T0.timestamp())}".encode())
    (row,) = time_rows(world)
    assert row["basis"] == "device_clock" and row["earliest"] == row["latest"] == row["observed_at_us"] == to_us(T0)
    assert row["received"] == to_us(T0) + us(600)


def test_an_offset_after_receipt_is_impossible_and_two_time_bases_are_malformed(world):
    onboard(world)
    world.kernel.ingest("rel", b"20.5,-5")
    (row,) = time_rows(world)
    assert row["quality"] == "invalid" and json.loads(row["reasons"]) == ["timestamp_ahead_of_receipt"]
    receipt = world.kernel.ingest("rel", b"20.5,both")
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == (Reason.ADAPTER_ERROR,)


def test_a_clockless_source_can_be_approved_against_independent_values(world):
    """Conformance for a source with no clock compares the bound, not an invented instant."""
    ids, k = world.ids, world.kernel
    k.install_adapter("rel@x", RelativeTimeAdapter(ids.zone, ids.temperature))
    k.register_source("x", "clockless", actor="operator")
    mapping_id = k.propose_mapping(SourceMapping("x", "1", "rel@x", {(ids.zone, ids.temperature): TargetSpec({"C": (1, 0)})}), actor="operator")
    wrong = ConformanceCase(b"21.5,10", T0, (ExpectedObservation(ids.zone, ids.temperature, 21.5, None, before_receipt=timedelta(seconds=20)),), provenance="reference thermometer (synthetic)")
    with pytest.raises(ConformanceFailure):
        k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[wrong])
    exact_claimed = ConformanceCase(b"21.5,10", T0, (ExpectedObservation(ids.zone, ids.temperature, 21.5, T0 - timedelta(seconds=10)),), provenance="reference thermometer (synthetic)")
    with pytest.raises(ConformanceFailure):                                # an interval is not the instant at its end
        k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[exact_claimed])


# ------------------------------------------------------------------ freshness is judged on the whole interval

def test_bounded_evidence_that_is_certainly_fresh_is_known_and_says_its_time_is_bounded(world):
    onboard(world)
    r = world.kernel.ingest("rel", b"20.5,30")
    p = world.temp()
    assert p.status is Status.KNOWN and p.supporting == r.observation_ids and p.actionable
    assert p.uncertainties == (Reason.EVENT_TIME_BOUNDED,)
    assert p.observed_window == (T0 - timedelta(seconds=30 + DELAY), T0 - timedelta(seconds=30))


def test_freshness_boundaries_use_the_earliest_and_latest_possible_times(world):
    onboard(world)
    world.kernel.ingest("rel", b"20.5,0")                               # interval [T0-120, T0], ttl 300
    certainly_fresh = world.temp(now=T0 - timedelta(seconds=DELAY) + timedelta(seconds=300) - timedelta(microseconds=1))
    assert certainly_fresh.status is Status.KNOWN and certainly_fresh.actionable
    maybe = world.temp(now=T0 - timedelta(seconds=DELAY) + timedelta(seconds=300))
    assert maybe.status is Status.STALE and Reason.FRESHNESS_UNCERTAIN in maybe.uncertainties and not maybe.actionable
    gone = world.temp(now=T0 + timedelta(seconds=300))
    assert gone.status is Status.STALE and Reason.FRESHNESS_UNCERTAIN not in gone.uncertainties
    assert gone.last_observed[1] == T0                                    # reported as the *latest possible* time, with the window alongside
    assert gone.observed_window == (T0 - timedelta(seconds=DELAY), T0)


def test_without_a_delivery_bound_clockless_evidence_is_never_certainly_current(world):
    onboard(world, delay=None)
    world.kernel.ingest("rel", b"20.5,0")                               # received a moment ago, but could have been made a year ago
    p = world.temp()
    assert p.status is Status.STALE and p.uncertainties == (Reason.FRESHNESS_UNCERTAIN, Reason.EVENT_TIME_BOUNDED)
    assert not p.actionable and p.observed_window == (None, T0)


def test_a_possibly_current_claim_cannot_support_an_answer_but_can_contradict_one(world):
    onboard(world, delay=None)
    world.s2("75.2", "F")                                               # 24.0 C on a device clock, certainly fresh
    world.kernel.ingest("rel", b"24.1,0")                               # agrees: excluded as uncertain, answer stands
    agree = world.temp()
    assert agree.status is Status.KNOWN and agree.agreeing_sources == 1 and agree.actionable
    assert Reason.FRESHNESS_UNCERTAIN in dict(agree.excluded).values()
    world.kernel.ingest("rel", b"30,0")                                 # disagrees, and might be current: no answer can be established
    clash = world.temp()
    assert clash.status is Status.DISPUTED and Reason.FRESHNESS_UNCERTAIN in clash.uncertainties and not clash.actionable


# ------------------------------------------------------------------ batched and delayed

def test_a_batch_without_a_clock_is_still_ordered_by_its_own_offsets(world):
    onboard(world, delay=None)
    world.kernel.ingest("rel", b"19,60\n20,30\n21,0")
    p = world.temp(now=T0)
    assert Reason.ORDER_UNCERTAIN not in p.uncertainties                # the source established the order within the batch
    assert [r.value for _, r in p.excluded].count("superseded") == 2


def test_a_batch_with_a_bounded_delivery_is_known_from_its_newest_sample(world):
    onboard(world)
    rows = world.kernel.ingest("rel", b"19,60\n20,30\n21,0").observation_ids
    p = world.temp()
    assert p.status is Status.KNOWN and p.estimate == 21 and p.supporting == (rows[2],) and p.actionable


def test_two_clockless_payloads_whose_windows_overlap_cannot_be_ordered(world):
    onboard(world)
    world.kernel.ingest("rel", b"20,0")
    world.clock.advance(seconds=30)                                     # 30 s apart, but each could be up to 120 s old
    world.kernel.ingest("rel", b"25,0")
    p = world.temp()
    assert p.status is Status.DISPUTED and Reason.ORDER_UNCERTAIN in p.uncertainties and not p.actionable


def test_payloads_further_apart_than_the_delivery_bound_are_ordered(world):
    onboard(world)
    world.kernel.ingest("rel", b"20,0")
    world.clock.advance(seconds=DELAY + 1)
    newer = world.kernel.ingest("rel", b"25,0")
    p = world.temp()
    assert p.status is Status.KNOWN and p.estimate == 25 and p.supporting == newer.observation_ids
    assert Reason.ORDER_UNCERTAIN not in p.uncertainties


def test_same_values_with_uncertain_order_are_not_a_problem(world):
    """A clockless retransmission: same bytes, received later.  Order is unknown but it changes nothing."""
    onboard(world)
    world.kernel.ingest("rel", b"20,0")
    world.clock.advance(seconds=34)
    world.kernel.ingest("rel", b"20,0")
    p = world.temp()
    assert p.status is Status.KNOWN and p.agreeing_sources == 1 and p.uncertainties == (Reason.EVENT_TIME_BOUNDED,)


def test_a_device_clock_reading_inside_a_clockless_window_is_not_ordered_against_it(world):
    onboard(world)
    world.clock.advance(seconds=10)
    world.kernel.ingest("rel", f"20,@{int(T0.timestamp())}".encode())  # an instant: T0
    world.kernel.ingest("rel", b"26,0")                                 # somewhere in [T0+10-120, T0+10]
    p = world.temp()
    assert p.status is Status.DISPUTED and Reason.ORDER_UNCERTAIN in p.uncertainties


def test_a_late_delivered_clocked_reading_does_not_displace_a_newer_one(world):
    onboard(world)
    world.clock.advance(seconds=200)
    world.kernel.ingest("rel", f"21,@{int(T0.timestamp()) + 150}".encode())
    world.kernel.ingest("rel", f"19,@{int(T0.timestamp())}".encode())  # arrives last, but its own clock says it is older
    p = world.temp()
    assert p.status is Status.KNOWN and p.estimate == 21


def test_LIMIT_a_delivery_slower_than_declared_puts_the_true_time_outside_the_window(world):
    """The lower bound is only as good as the declared delivery bound.  If the source took longer than declared, the
    window is wrong and nothing in the payload can reveal it.  Recorded so nobody mistakes the bound for a measurement."""
    onboard(world)
    true_time = T0
    world.clock.set(T0 + timedelta(seconds=300))                         # delivered 300 s after the event, against a declared 120 s
    world.kernel.ingest("rel", b"20,0")
    p = world.temp()
    earliest, latest = p.observed_window
    assert not (earliest <= true_time <= latest)


def test_a_reading_that_certainly_postdates_the_query_instant_is_not_part_of_it(world):
    onboard(world)
    r = world.kernel.ingest("rel", b"20,0")                             # [T0-120, T0]
    p = world.temp(now=T0 - timedelta(seconds=DELAY) - timedelta(microseconds=1))
    assert p.status is Status.UNKNOWN and dict(p.excluded) == {r.observation_ids[0]: Reason.OBSERVED_AFTER_NOW}


def test_a_reading_that_may_or_may_not_have_happened_by_the_query_instant_can_contradict_but_never_support(world):
    """Asked about T0-60 after receiving a reading from somewhere in [T0-120, T0]: it may describe that instant or not exist yet."""
    onboard(world)
    r = world.kernel.ingest("rel", b"20,0")
    alone = world.temp(now=T0 - timedelta(seconds=60))
    assert alone.status is Status.STALE and not alone.actionable and Reason.FRESHNESS_UNCERTAIN in alone.uncertainties
    assert dict(alone.excluded) == {r.observation_ids[0]: Reason.FRESHNESS_UNCERTAIN}
    assert alone.last_observed[1] == T0 - timedelta(seconds=60)          # clipped: if it existed then, it was no later than then
    world.s2("86", "F", at=T0 - timedelta(seconds=90))                  # 30 C on a device clock, certainly before T0-60
    clash = world.temp(now=T0 - timedelta(seconds=60))
    assert clash.status is Status.DISPUTED and not clash.actionable


def test_a_reading_that_may_postdate_the_query_instant_cannot_displace_an_older_one(world):
    """A batch of two samples 30 s apart straddling the query instant: the newer sample may not exist yet, so the older
    one cannot be superseded by it, and their disagreement is an uncertain order, not a newest-wins."""
    onboard(world)
    rows = world.kernel.ingest("rel", b"20,30\n25,0").observation_ids  # [T0-150, T0-30] and [T0-120, T0]
    p = world.temp(now=T0 - timedelta(seconds=20))                      # the first had certainly happened; the second may not have
    assert p.status is Status.DISPUTED and p.conflicting == rows and not p.actionable
    assert Reason.ORDER_UNCERTAIN in p.uncertainties and Reason.FRESHNESS_UNCERTAIN in p.uncertainties
    later = world.temp(now=T0)                                          # once both had certainly happened, the offsets order them
    assert later.status is Status.KNOWN and later.supporting == rows[1:] and later.actionable


def test_bounded_evidence_rebuilds_identically_from_the_ledger(world, tmp_path):
    onboard(world)
    world.kernel.ingest("rel", b"19,60\n20,30\n21,0")
    world.clock.advance(seconds=45)
    world.kernel.ingest("rel", b"22,0")
    rebuilt = world.kernel.rebuild_into(tmp_path / "rebuilt.db")
    for now in (T0, T0 + timedelta(seconds=45), T0 + timedelta(seconds=400)):
        assert rebuilt.project_all(now=now) == world.kernel.project_all(now=now)
    assert from_us(time_rows(world)[0]["received"]) == T0


# ------------------------------------------------------------------ soundness against every exact-time world consistent with the evidence
#
# A bounded claim's true time is latest - d, where d is its payload's unknown delivery delay (one d per payload: the source's
# own offsets stay exact) in [0, declared bound], or [0, oo) if none is declared.  Each choice of delays is a "world" whose
# times are exact, so the independent exact-time oracle of test_invariants applies to it.  The interval projection must
# never claim more than every world supports, and must not invent a dispute that no world contains.

from itertools import product  # noqa: E402
import random  # noqa: E402
from fractions import Fraction  # noqa: E402

from guppi.kernel.contract import dec_value  # noqa: E402
from synthetic import FakeClock, build_world, CANONICAL, PERMUTED  # noqa: E402
from test_invariants import Ev, TOLERANCE, oracle  # noqa: E402

WORLD_VALUES = ["20", "20.25", "20.5", "21", "24.5", "9999"]           # 9999 is out of range: an invalid reading
TIME_DEFECTS = {"missing_timestamp", "timestamp_naive", "timestamp_ahead_of_receipt"}


def bounded_history(seed: int, ids):
    rng = random.Random(seed)
    clock = FakeClock(T0 + timedelta(seconds=1000))
    world = build_world(":memory:", clock, ids)
    onboard(world, "rel", delay=DELAY)
    onboard(world, "rel2", delay=rng.choice([None, 60, 0]))
    for _ in range(rng.randint(2, 6)):
        clock.advance(seconds=rng.choice([0, 5, 30, 90, 150, 400]))
        lines = []
        for _ in range(rng.choice([1, 1, 2, 3])):
            value = rng.choice(WORLD_VALUES)
            if rng.random() < 0.3:
                lines.append(f"{value},@{int(clock.now.timestamp()) - rng.choice([0, 20, 100, 400])}")
            else:
                lines.append(f"{value},{rng.choice([0, 0, 10, 45, 200, -5])}")          # -5: after receipt, impossible
        world.kernel.ingest(rng.choice(["rel", "rel2"]), "\n".join(lines).encode())
    return world


def observation_rows(world):
    return world.kernel._conn.execute(
        "SELECT o.obs_id, o.source_id, o.value, o.quality, o.observed_earliest_us, o.observed_latest_us, o.received_at_us, o.time_basis, "
        "o.raw_seq, o.reasons, o.ttl_seconds, o.basis FROM observation o ORDER BY o.obs_id").fetchall()


def worlds(rows, now_us: int):
    """Combinations of per-payload delays: {0, an interior point, the bound} (a long delay when unbounded), plus, for a
    payload whose window straddles ``now``, each delay that puts one of its samples exactly at ``now`` or just after it."""
    delays: dict[int, set[int]] = {}
    for _, _, _, _, earliest, latest, _, time_basis, raw_seq, reasons, _, _ in rows:
        if time_basis == "receipt_bounded" and not TIME_DEFECTS & set(json.loads(reasons)):
            span = us(5000) if earliest is None else latest - earliest
            options = delays.setdefault(raw_seq, {0, span // 3, span})
            options |= {d for d in (latest - now_us, latest - now_us - 1) if 0 <= d <= span}
    for choice in product(*(sorted(v) for v in delays.values())):
        d = dict(zip(delays, choice))
        events = []
        for obs_id, src, value, quality, earliest, latest, received, time_basis, raw_seq, reasons, ttl, basis in rows:
            if TIME_DEFECTS & set(json.loads(reasons)):
                t = received
            elif time_basis == "receipt_bounded":
                t = latest - d[raw_seq]
            else:
                t = latest
            valid = quality == "valid"
            events.append(Ev(src, valid, t if valid else None, t, dec_value(value) if valid else None, ttl, basis, obs_id, raw_seq))
        yield events


def spread(values) -> Fraction:
    return max(values) - min(values) if values else Fraction(0)


@pytest.mark.parametrize("chunk", range(4))
def test_the_interval_projection_never_claims_more_than_every_consistent_world_supports(chunk):
    checked = {"actionable": 0, "disputed": 0, "uncertain_worlds": 0}
    for seed in range(chunk * 40, chunk * 40 + 40):
        world = bounded_history(seed, CANONICAL if seed % 2 == 0 else PERMUTED)
        rows = observation_rows(world)
        for delta in (-200, -60, 0, 100, 290, 400, 2000):
            now = world.clock.now + timedelta(seconds=delta)
            all_worlds = list(worlds(rows, to_us(now)))
            p = world.temp(now=now)
            answers = [oracle(events, to_us(now)) for events in all_worlds]
            statuses = {a["status"] for a in answers}
            known_values = [v for a in answers if a["range"] and a["status"] == "known" for v in a["range"]]
            ctx = f"seed={seed} delta={delta} status={p.status.value} worlds={sorted(statuses)}"
            assert not p.actionable or p.status is Status.KNOWN, ctx
            assert not (p.status is Status.KNOWN and Reason.FRESHNESS_UNCERTAIN in p.uncertainties), ctx     # never supports an answer
            if len(all_worlds) == 1:                                    # no bounded evidence: the exact rule table applies unchanged
                assert p.status.value == answers[0]["status"] and not set(p.uncertainties) & {Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN}, ctx
            if p.actionable:                                            # every world agrees, with the projection, on a single answer
                assert statuses == {"known"} and spread(known_values + list(p.value_range)) <= TOLERANCE, ctx
                checked["actionable"] += 1
            if p.status in (Status.KNOWN, Status.ESTIMATED):
                assert "disputed" not in statuses, ctx
            if p.status is Status.DISPUTED:                             # a dispute must exist in some world, or the worlds must differ
                assert "disputed" in statuses or len(statuses) > 1 or spread(known_values) > TOLERANCE, ctx
                checked["disputed"] += 1
            if p.status is Status.STALE and Reason.FRESHNESS_UNCERTAIN not in p.uncertainties:
                assert statuses <= {"stale", "invalid"}, ctx
            if p.status is Status.INVALID:
                assert statuses <= {"invalid", "unknown"}, ctx
            if p.status is Status.UNKNOWN:
                assert statuses == {"unknown"}, ctx
            if len(statuses) > 1 or spread(known_values) > TOLERANCE:
                checked["uncertain_worlds"] += 1
        world.kernel.close()
    assert all(checked.values()), checked                                # each property was exercised, not vacuously true


# ------------------------------------------------------------------ F3 generality: the CENTRAL CHANGE #1 rule with a batched source that is not the CW-3
#
# Rule: an observation is placed at the time it claims unless that time is itself the defect.  Nothing about it is specific to
# one vendor; it only matters once a payload can carry several readings of one target, which the two original sources never did.

def test_F3_generality_a_bad_early_sample_in_any_batch_does_not_hide_newer_good_ones(world):
    onboard(world)
    t = int(T0.timestamp())
    bad, good = world.kernel.ingest("rel", f"9999,@{t - 60}\n21,@{t}".encode()).observation_ids
    p = world.temp()
    assert p.status is Status.KNOWN and p.estimate == 21 and p.actionable and dict(p.excluded)[bad] is Reason.SUPERSEDED


def test_F3_generality_a_bad_newest_sample_still_withdraws_the_source(world):
    onboard(world)
    t = int(T0.timestamp())
    world.kernel.ingest("rel", f"21,@{t - 60}\n9999,@{t}".encode())
    p = world.temp()
    assert p.status is Status.INVALID and Reason.LATEST_INVALID in p.reasons


def test_F3_generality_a_sample_whose_time_is_the_defect_is_placed_at_receipt(world):
    """Its claimed instant (an hour ahead of receipt) cannot be trusted, so it sits at receipt: newer than the good sample."""
    onboard(world)
    t = int(T0.timestamp())
    world.kernel.ingest("rel", f"21,@{t - 60}\n22,@{t + 3600}".encode())
    p = world.temp()
    assert p.status is Status.INVALID and Reason.LATEST_INVALID in p.reasons


def test_F3_generality_holds_for_a_clockless_batch_too(world):
    onboard(world)
    bad, good = world.kernel.ingest("rel", b"9999,60\n21,0").observation_ids
    p = world.temp()
    assert p.status is Status.KNOWN and p.estimate == 21 and dict(p.excluded)[bad] is Reason.SUPERSEDED
