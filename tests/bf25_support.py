"""Support for B-F2-5 (the eligibility gate): the declared assessment plan for the CW-3 power law, and the worlds it is tested in.

Nothing here changes Milestone A's or the first slice's support; both are only read.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import exp02_support as E
import s3_support as S
from guppi.domains.electrical import REAL_POWER_PCT_OF_NAMEPLATE, REAL_POWER_W
from guppi.eligibility import AssessmentPlan, PlanEntry, Requirement  # noqa: F401  (also used by the tests through this module)
from guppi.sources import compressor_monitor as cw3

PCT, W = REAL_POWER_PCT_OF_NAMEPLATE, REAL_POWER_W
POWER_PCT, POWER_W, VOLTAGE, CURRENT = "power_pct_of_nameplate", "power_w", "line_voltage_v", "current_a"
FRAMES = sorted(S.RECEIVED)


def cw3_plan(*, context: dict | None = None, required: frozenset[str] | None = None, version: int = 1) -> AssessmentPlan:
    """The experiment's plan: the power law in both bindings on both compressors, each binding with only its declared context
    (the operator's nameplate goes to the % binding of 7C41D9; 2E90B4 has none).  It requires an evaluable assessment of every
    supporting observation of real power (by its own binding), and of voltage and current (by either binding: a sample carries
    the % reading or the W reading, not both): a reading the law could not check is never treated as a pass.  ``required``
    narrows the required properties (for tests of the plan's role)."""
    context = E.CONTEXT if context is None else context
    needs = frozenset({POWER_PCT, POWER_W, VOLTAGE, CURRENT}) if required is None else required
    entries, requirements = [], []
    for resource in (E.D1, E.D2):
        for x in (PCT, W):
            entries.append(PlanEntry(x, resource, dict(context.get(resource, {})) if x is PCT else {}))
        for prop, any_of in ((POWER_PCT, {PCT}), (POWER_W, {W}), (VOLTAGE, {PCT, W}), (CURRENT, {PCT, W})):
            if prop in needs:
                requirements.append(Requirement(resource, prop, frozenset(x.expectation_id for x in any_of)))
    return AssessmentPlan("exp02.cw3.power_law", version, tuple(entries), tuple(requirements))


PLAN = cw3_plan()


def received(n: int, seconds: int = 1) -> datetime:
    return S.RECEIVED[n] + timedelta(seconds=seconds)


def online_world() -> tuple[S.World, dict[int, Any], dict[int, int]]:
    """Meanings approved *before* the traffic, each frame interpreted as it arrives (the documented world releases the traffic
    afterwards, all at once).  Returns the world, the receipts, and the knowledge horizon right after each frame's ingest."""
    clock = S.FakeClock()
    world = S.build_world(":memory:", clock)
    world.kernel.install_adapter(cw3.ADAPTER_REF, cw3.CompressorMonitorAdapter())
    S.register_everything(world.kernel)
    clock.set(min(S.RECEIVED.values()) - timedelta(minutes=5))
    S.approve_both_versions(world.kernel)
    receipts, horizon = {}, {}
    for entry in S.TIMELINE:
        clock.set(S.RECEIVED[entry["n"]])
        receipts[entry["n"]] = world.kernel.ingest(cw3.SOURCE_ID, S.PAYLOAD[entry["n"]])
        horizon[entry["n"]] = world.kernel.last_seq
    return world, receipts, horizon


def split_world() -> tuple[S.World, dict[int, Any], dict[str, int], int]:
    """Milestone A's operator split applied to the documented world.  Returns it with the horizon just before the split."""
    world, receipts, ids = E.documented_world()
    believed_at = E.operator_split(world, receipts, ids)
    return world, receipts, ids, believed_at


def withheld_world(case: dict, t0: datetime) -> tuple[S.World, list[datetime], "AssessmentPlan"]:
    """A withheld case's world, built exactly as ``exp02_support.run_withheld_case`` builds it, with the plan its context implies:
    (world, the receipt time of each of its frames, plan)."""
    world, receipts, ids = E.documented_world()
    if case["world"] == "watts":
        E.operator_split(world, receipts, ids)
    frames = [E.encode_withheld_frame(f, t0) for f in case["frames"]]
    for f in frames:
        world.clock.set(f["received_at"])
        world.kernel.ingest(cw3.SOURCE_ID, f["payload"])
    context = {}
    if "nameplate_w" in case.get("context", {}):
        context = {E.D1: {"nameplate_w": E.ContextValue(E.Fraction(case["context"]["nameplate_w"]), "W", f"withheld case {case['id']}")}}
    return world, [f["received_at"] for f in frames], cw3_plan(context=context)


def temperature_at_most(ids: Any, limit: int):
    """A synthetic one-input expectation for the thermostat world of Milestone A: temperature <= limit (an upper bound).  Used to
    put assessments, contradictions and corroboration claims on a target that two sources report."""
    from fractions import Fraction
    from guppi.expectations import Assumption, Expectation, ObservedInput, Sidedness, Term
    return Expectation(
        expectation_id="test.temperature_at_most", version=1, statement=f"temperature <= {limit}", subject="T",
        inputs=(ObservedInput("T", ids.temperature, ids.canonical_unit),), context=(), lhs=(Term(Fraction(1), ("T",)),), rhs=(),
        unit=ids.canonical_unit, sidedness=Sidedness.UPPER_BOUND, tolerance=Fraction(limit), tolerance_rationale="a test bound",
        assumptions=(Assumption("test_only", "a synthetic bound for tests"),), applicability="tests only",
        not_distinguished=("the reading is wrong", "the bound is wrong"))
