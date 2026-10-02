"""Requirements 3 and 4: derive state without overwriting contradictions; identify stale, invalid, disputed and unknown.

Each test names the status it expects and the *evidence* it expects to see in the answer.  Every projection also
re-checks conservation: each observation lands in exactly one of supporting / conflicting / excluded.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from fractions import Fraction

import pytest

from guppi.kernel import (
    Claim, ConformanceCase, EvidenceKernel, ExpectedObservation, ParsedPayload, PropertySpec, Reason, ResourceSpec, SourceMapping,
    Status, TargetSpec,
)
from synthetic import (
    T0, FakeClock, add_estimate_source, add_thermostat_clone, build_world, send, send_line, thermostat_payload,
)


def secs(n):
    return timedelta(seconds=n)


def all_ids(world, upto=None, resource=None, prop=None):
    ids = world.ids
    rows = world.kernel._conn.execute("SELECT obs_id FROM observation WHERE resource_id=? AND property=? AND at_seq<=? ORDER BY obs_id",
                                      (resource or ids.zone, prop or ids.temperature, world.kernel.last_seq if upto is None else upto))
    return [r[0] for r in rows]


def conserved(world, p, upto=None):
    assert p.bucket_ids() == all_ids(world, upto, p.resource_id, p.property), "an observation was dropped or counted twice"
    return p


def reasons_of(p):
    return {obs: reason for obs, reason in p.excluded}


# ------------------------------------------------------------------ KNOWN

def test_a_single_fresh_source_is_known_and_cites_its_evidence(world):
    r = world.s1(temp_c=Fraction(49, 2))
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.estimate == Fraction(49, 2) and p.unit == world.ids.canonical_unit
    assert p.value_range == (Fraction(49, 2), Fraction(49, 2)) and p.agreeing_sources == 1
    assert p.supporting == (r.observation_ids[0],) and p.conflicting == () and p.excluded == ()
    assert p.last_observed is None and p.reasons == ()


def test_two_sources_that_agree_within_tolerance_are_both_listed_and_never_averaged(world):
    a = world.s1(temp_c=Fraction(49, 2))                    # 24.5 C
    b = world.s2("75.2", "F")                                # exactly 24 C; spread 0.5 == tolerance, which is inclusive
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.agreeing_sources == 2
    assert set(p.supporting) == {a.observation_ids[0], b.observation_ids[0]}
    assert p.value_range == (Fraction(24), Fraction(49, 2))
    assert p.estimate in (Fraction(24), Fraction(49, 2)) and p.estimate != Fraction(97, 4)         # a presented value, never a mean


@pytest.mark.parametrize("value", [0, 0.0])
def test_falsy_numbers_are_known_values_not_missing(world, value):
    world.s1(temp_c=value)
    p = world.temp()
    assert p.status is Status.KNOWN and p.estimate == 0 and p.estimate is not None


def test_false_is_a_known_value_not_unknown(world):
    world.s1(fan_on=False)
    p = world.kernel.project(world.ids.zone, world.ids.fan_on, now=T0)
    assert p.status is Status.KNOWN and p.estimate is False


# ------------------------------------------------------------------ STALE

def test_the_validity_window_is_exclusive_at_its_end(world):
    world.s1()
    assert world.temp(now=T0 + secs(300) - timedelta(microseconds=1)).status is Status.KNOWN
    assert world.temp(now=T0 + secs(300)).status is Status.STALE


def test_stale_is_explicit_keeps_the_last_value_apart_from_the_estimate_and_says_why(world):
    r = world.s1(temp_c=Fraction(49, 2))
    p = conserved(world, world.temp(now=T0 + secs(301)))
    assert p.status is Status.STALE and p.estimate is None and p.supporting == () and p.conflicting == ()
    value, observed_at, age = p.last_observed
    assert (value, observed_at, age) == (Fraction(49, 2), T0, Fraction(301))
    assert reasons_of(p) == {r.observation_ids[0]: Reason.TTL_EXPIRED}


def test_an_expired_source_does_not_count_when_another_is_still_fresh(world):
    world.s1()                                              # ttl 300 s
    world.clock.advance(seconds=400)
    b = world.s2("75.2")                                    # ttl 600 s
    p = conserved(world, world.temp(now=T0 + secs(450)))
    assert p.status is Status.KNOWN and p.supporting == (b.observation_ids[0],) and p.agreeing_sources == 1
    assert Reason.TTL_EXPIRED in reasons_of(p).values()


def test_stale_data_never_looks_current_at_any_later_time(world):
    world.s1()
    for later in (301, 3600, 86400, 10 * 365 * 86400):
        assert world.temp(now=T0 + secs(later)).status is Status.STALE


# ------------------------------------------------------------------ DISPUTED

def test_disagreeing_sources_are_disputed_and_nothing_is_overwritten(world):
    a = world.s1(temp_c=Fraction(49, 2))
    b = world.s2("80", "F")                                  # 26.67 C
    before = world.kernel._conn.execute("SELECT obs_id, value, quality FROM observation ORDER BY obs_id").fetchall()
    p = conserved(world, world.temp())
    assert p.status is Status.DISPUTED and p.estimate is None and p.supporting == () and p.agreeing_sources == 0
    assert set(p.conflicting) == {a.observation_ids[0], b.observation_ids[0]}
    assert world.kernel._conn.execute("SELECT obs_id, value, quality FROM observation ORDER BY obs_id").fetchall() == before


def test_no_source_wins_a_dispute_by_being_newer(world):
    world.s1(temp_c=Fraction(49, 2))
    world.clock.advance(seconds=10)
    world.s2("80", "F")                                      # newer, but the older reading is still inside its validity window
    p = conserved(world, world.temp())
    assert p.status is Status.DISPUTED and len(p.conflicting) == 2


def test_a_dispute_resolves_when_evidence_converges_and_history_still_shows_the_dispute(world):
    world.s1(temp_c=Fraction(49, 2))
    bad = world.s2("80", "F")
    during = world.kernel.last_seq
    world.clock.advance(seconds=30)
    good = world.s2("75.2", "F")
    now = conserved(world, world.temp())
    assert now.status is Status.KNOWN and now.agreeing_sources == 2
    assert reasons_of(now)[bad.observation_ids[0]] is Reason.SUPERSEDED                 # kept, labelled, not erased
    assert good.observation_ids[0] in now.supporting
    then = conserved(world, world.temp(upto_seq=during), upto=during)
    assert then.status is Status.DISPUTED and bad.observation_ids[0] in then.conflicting


def test_a_mislabelled_unit_surfaces_as_a_dispute_instead_of_being_silently_fixed(world):
    world.s1(temp_c=Fraction(49, 2))
    world.s2("24.5", "F")                                    # the sensor says F but is really reporting C
    p = conserved(world, world.temp())
    assert p.status is Status.DISPUTED and p.value_range[0] < 0 < p.value_range[1]      # 24.5 F is -4.2 C


def test_agreement_is_judged_over_the_whole_set_not_pairwise(world):
    """20.0~20.4 and 20.4~20.8 agree (tolerance 0.5) but 20.0 and 20.8 do not: pairwise chaining would call this known."""
    add_thermostat_clone(world, "tstat-b")
    add_thermostat_clone(world, "tstat-c")
    send(world, world.ids.s1, temp_c=20.0)
    send(world, "tstat-b", temp_c=20.4)
    send(world, "tstat-c", temp_c=20.8)
    p = conserved(world, world.temp())
    assert p.status is Status.DISPUTED and len(p.conflicting) == 3 and p.value_range == (Fraction(20), Fraction(104, 5))


def test_a_spread_of_exactly_the_tolerance_is_agreement(world):
    add_thermostat_clone(world, "tstat-b")
    add_thermostat_clone(world, "tstat-c")
    for src, v in ((world.ids.s1, 20.0), ("tstat-b", 20.25), ("tstat-c", 20.5)):
        send(world, src, temp_c=v)
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.agreeing_sources == 3 and p.value_range == (Fraction(20), Fraction(41, 2))


def test_the_same_source_saying_two_things_at_the_same_instant_is_a_dispute(world):
    r1 = world.s1(temp_c=20.0)
    r2 = world.s1(temp_c=23.0)
    p = conserved(world, world.temp())
    assert p.status is Status.DISPUTED and set(p.conflicting) == {r1.observation_ids[0], r2.observation_ids[0]}


def test_a_source_correcting_itself_later_is_not_a_dispute(world):
    r1 = world.s1(temp_c=20.0)
    world.clock.advance(seconds=5)
    r2 = world.s1(temp_c=23.0)
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.estimate == 23 and reasons_of(p) == {r1.observation_ids[0]: Reason.SUPERSEDED}
    assert p.supporting == (r2.observation_ids[0],)


# ------------------------------------------------------------------ where an invalid observation is placed in time (CENTRAL CHANGE #1)

def test_a_value_invalid_late_arrival_is_placed_where_it_was_observed_not_where_it_arrived(world):
    world.clock.advance(seconds=100)
    newer = world.s1(temp_c=21.0)                                      # observed T0+100
    world.clock.advance(seconds=10)
    late = world.s1(temp_c=9999, at=T0)                                # an older reading, out of range, arriving 110 s late
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.estimate == 21 and p.supporting == (newer.observation_ids[0],)
    assert reasons_of(p)[late.observation_ids[0]] is Reason.SUPERSEDED


@pytest.mark.parametrize("lines, expected", [
    (b"1790877540,upstairs,9999,F\n1790877600,upstairs,75.2,F\n", Status.KNOWN),         # worst sample is the oldest: judged by the newest
    (b"1790877540,upstairs,75.2,F\n1790877600,upstairs,9999,F\n", Status.INVALID),       # newest sample is bad: the source is currently bad
    (b"1790877540,upstairs,75.2,F\n,upstairs,75.2,F\n", Status.INVALID),                 # a sample with no usable time can only be placed at receipt
])
def test_a_batch_is_judged_by_its_newest_sample_not_by_its_worst(world, lines, expected):
    world.clock.advance(seconds=30)                                    # received strictly after its samples (equal times would hide the difference)
    world.kernel.ingest(world.ids.s2, lines)
    p = conserved(world, world.temp())
    assert p.status is expected


def test_boolean_disagreement_is_a_dispute_too(world):
    add_thermostat_clone(world, "tstat-b")
    send(world, world.ids.s1, fan_on=True)
    send(world, "tstat-b", fan_on=False)
    p = world.kernel.project(world.ids.zone, world.ids.fan_on, now=T0)
    assert p.status is Status.DISPUTED and p.value_range is None and len(p.conflicting) == 2


# ------------------------------------------------------------------ INVALID and UNKNOWN

def test_declared_but_never_observed_is_unknown_for_every_property(world):
    projections = world.kernel.project_all(now=T0)
    assert [p.property for p in projections] == sorted([world.ids.temperature, world.ids.setpoint, world.ids.fan_on])
    assert all(p.status is Status.UNKNOWN and p.estimate is None and p.last_observed is None and p.excluded == () for p in projections)


def test_a_target_that_was_never_declared_is_unknown_not_an_error(world):
    p = world.kernel.project("no.such.resource", "nothing", now=T0)
    assert p.status is Status.UNKNOWN and p.reasons == (Reason.UNDECLARED_TARGET,)
    early = world.kernel.project(world.ids.zone, world.ids.temperature, now=T0, upto_seq=0)           # before the resource existed
    assert early.status is Status.UNKNOWN and early.reasons == (Reason.UNDECLARED_TARGET,)


def test_only_invalid_evidence_means_invalid(world):
    r = world.s1(temp_c=9999)
    p = conserved(world, world.temp())
    assert p.status is Status.INVALID and p.estimate is None and Reason.LATEST_INVALID in p.reasons
    assert reasons_of(p) == {r.observation_ids[0]: Reason.LATEST_INVALID}


def test_a_newer_invalid_report_is_not_masked_by_an_older_valid_one(world):
    world.s1(temp_c=20.0)
    world.clock.advance(seconds=60)
    bad = world.s1(temp_c=9999)                              # the sensor is now emitting garbage; its last good reading is only 60 s old
    p = conserved(world, world.temp())
    assert p.status is Status.INVALID, "an older valid reading must not make a failing source look healthy"
    assert reasons_of(p)[bad.observation_ids[0]] is Reason.LATEST_INVALID


def test_a_clock_skewed_report_also_defeats_the_masking_trap(world):
    world.s1(temp_c=20.0)
    world.clock.advance(seconds=60)
    world.kernel.ingest(world.ids.s1, thermostat_payload(T0 + timedelta(hours=3)))                   # timestamp three hours ahead
    assert world.temp().status is Status.INVALID


def test_one_source_failing_does_not_disturb_another_that_is_healthy(world):
    world.s1(temp_c=9999)
    good = world.s2("75.2")
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.supporting == (good.observation_ids[0],) and Reason.LATEST_INVALID in p.reasons


def test_stale_outranks_invalid_but_the_failure_is_still_reported(world):
    world.s1(temp_c=20.0)
    world.clock.advance(seconds=400)
    world.s1(temp_c=9999)
    p = world.temp()
    assert p.status is Status.INVALID                                                            # the failing source's latest report is invalid
    world.clock.advance(seconds=1)
    old_good = world.s2("75.2", at=T0 - secs(300))                                               # valid, but 701 s old against a 600 s window
    p = conserved(world, world.temp())
    assert p.status is Status.STALE and Reason.LATEST_INVALID in p.reasons and old_good.observation_ids[0] in reasons_of(p)


def test_observations_from_after_the_query_instant_are_not_part_of_it(world):
    r = world.s1()
    p = conserved(world, world.temp(now=T0 - secs(10)))
    assert p.status is Status.UNKNOWN and reasons_of(p) == {r.observation_ids[0]: Reason.OBSERVED_AFTER_NOW}


# ------------------------------------------------------------------ order, repeats

def test_late_arrival_of_an_older_reading_does_not_displace_a_newer_one(world):
    world.clock.advance(seconds=100)
    newer = world.s1(temp_c=21.0, at=T0 + secs(100))
    older = world.s1(temp_c=20.0, at=T0)
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.estimate == 21 and reasons_of(p) == {older.observation_ids[0]: Reason.SUPERSEDED}
    assert p.supporting == (newer.observation_ids[0],)


def test_exact_repeats_collapse_without_double_counting_and_stay_on_the_record(world):
    first, second = world.s1(), world.s1()
    p = conserved(world, world.temp())
    assert p.status is Status.KNOWN and p.agreeing_sources == 1
    assert reasons_of(p) == {second.observation_ids[0]: Reason.DUPLICATE} and p.supporting == (first.observation_ids[0],)


@pytest.mark.parametrize("seed", range(8))
def test_the_answer_does_not_depend_on_arrival_order(ids, seed):
    """Same observations, shuffled arrival order => same status, value range and agreement."""
    plan = [("a", 20.0, 0), ("b", 20.2, 5), ("a", 20.1, 40), ("c", 20.4, 41), ("b", 20.3, 90), ("c", 20.2, 90), ("a", 20.0, 90)]

    def run(order):
        clock = FakeClock(T0 + secs(100))
        w = build_world(":memory:", clock, ids)
        for name in ("tstat-b", "tstat-c"):
            add_thermostat_clone(w, name)
        src = {"a": ids.s1, "b": "tstat-b", "c": "tstat-c"}
        for name, value, offset in order:
            send(w, src[name], temp_c=value, at=T0 + secs(offset))
        p = w.temp(now=T0 + secs(100))
        return (p.status, p.estimate, p.value_range, p.agreeing_sources, len(p.supporting), len(p.conflicting), sorted(r.value for _, r in p.excluded))

    shuffled = plan[:]
    random.Random(seed).shuffle(shuffled)
    assert run(shuffled) == run(plan)


# ------------------------------------------------------------------ ESTIMATED is rank-free

def test_evidence_that_is_all_estimate_is_reported_as_estimated(world):
    add_estimate_source(world, "model-1")
    r = send_line(world, "model-1", "75.2")
    p = conserved(world, world.temp())
    assert p.status is Status.ESTIMATED and p.estimate == 24 and p.supporting == (r.observation_ids[0],)


def test_an_estimate_that_agrees_with_a_measurement_is_known(world):
    add_estimate_source(world, "model-1")
    send_line(world, "model-1", "75.2")
    world.s1(temp_c=Fraction(49, 2))
    p = world.temp()
    assert p.status is Status.KNOWN and p.agreeing_sources == 2


def test_an_estimate_does_not_get_overruled_by_a_measurement_it_contradicts(world):
    """No measured-beats-estimated ranking exists: a model contradicting a sensor is itself worth knowing."""
    add_estimate_source(world, "model-1")
    send_line(world, "model-1", "90")
    world.s1(temp_c=Fraction(49, 2))
    p = conserved(world, world.temp())
    assert p.status is Status.DISPUTED and len(p.conflicting) == 2


# ------------------------------------------------------------------ enums, and nothing in the kernel is specific to temperature

class ModeAdapter:
    def declared_version(self, payload):
        return "1"

    def parse(self, payload):
        kv = dict(part.split("=", 1) for part in payload.decode().split(";") if "=" in part)
        return ParsedPayload([Claim("dev.hvac", "mode", kv["mode"], None, datetime.fromtimestamp(int(kv["t"]), tz=timezone.utc), kv["t"])])


def test_enumerations_follow_the_same_rules_and_off_is_a_value(db_path):
    clock = FakeClock()
    k = EvidenceKernel(db_path, clock, {"mode@1": ModeAdapter()})
    k.register_resource(ResourceSpec("dev.hvac", "hvac", "HVAC", {"mode": PropertySpec("enum", enum_values=("off", "cool", "heat"), max_ttl_seconds=60)}), actor="op")
    cases = [ConformanceCase(f"mode={m};t=1790877600".encode(), T0, (ExpectedObservation("dev.hvac", "mode", m, T0),), provenance="observed at the unit (synthetic)")
             for m in ("off", "cool", "heat")]                                                    # every meaning needs its own evidence
    for source in ("m1", "m2"):
        k.register_source(source, "mode source", actor="op")
        mapping = k.propose_mapping(SourceMapping(source, "1", "mode@1", {("dev.hvac", "mode"): TargetSpec({})}), actor="op")
        k.approve_mapping(mapping, actor="op", rationale="ok", cases=cases)
    k.ingest("m1", b"mode=off;t=1790877600")
    p = k.project("dev.hvac", "mode", now=T0)
    assert p.status is Status.KNOWN and p.estimate == "off"                                       # 'off' is a value, not an absence
    k.ingest("m2", b"mode=cool;t=1790877600")
    assert k.project("dev.hvac", "mode", now=T0).status is Status.DISPUTED
    clock.advance(seconds=1)
    k.ingest("m2", b"mode=heat;t=1790877601")                                                       # m2 corrects itself; m1 still says off
    assert k.project("dev.hvac", "mode", now=clock.now).status is Status.DISPUTED
    clock.advance(seconds=1)
    k.ingest("m1", b"mode=bogus;t=1790877602")                                                      # m1 is now emitting something outside the enumeration
    bad = k.project("dev.hvac", "mode", now=clock.now)
    assert bad.status is Status.KNOWN and bad.estimate == "heat" and Reason.LATEST_INVALID in bad.reasons     # m1's latest is invalid; m2 stands alone
    assert k.project("dev.hvac", "mode", now=T0 + secs(120)).status is Status.STALE


def test_projection_never_stores_anything(world):
    world.s1()
    seq, rows = world.kernel.last_seq, world.kernel._conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0]
    for _ in range(3):
        world.kernel.project_all(now=T0)
    assert world.kernel.last_seq == seq
    assert world.kernel._conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == rows


def test_a_payload_reinterpreted_into_quarantine_is_surfaced_not_silently_dropped(world):
    """Rule 8 compares with observations still standing: the superseded observations of the same raw do not hide it."""
    receipt = world.s1()
    world.kernel.install_adapter(world.ids.adapter1, object())                               # the adapter is gone (unfingerprintable stand-in)
    world.kernel.reinterpret([receipt.raw_seq], actor="operator")
    p = world.kernel.project(world.ids.zone, world.ids.setpoint, now=world.clock.now)
    assert p.status is Status.UNKNOWN and p.quarantined_raw_seqs == (receipt.raw_seq,)
