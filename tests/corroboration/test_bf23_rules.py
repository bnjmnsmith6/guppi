"""B-F2-3 rule by rule: the pure arithmetic of discrimination and R-5, and the case rules S-1 to S-8 one failure at a time
(specification sections 6 to 8).  These tests exist so that each pre-registered mutant (tools/mutation_check.py, prefix C)
has a test that notices it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fractions import Fraction as F

import pytest

import bf23_support as B
import bf23_world as W
from bf23_sim import Perturbation, Segment
from guppi.corroboration import EvaluationContext, parameters as P
from guppi.corroboration.engine import discrimination
from guppi.corroboration.independence import r5_judge
from guppi.expectations import Outcome, Standing
from guppi.sources.reference_meter import ReferenceMeterAdapter

LATER = timedelta(minutes=10)
MEANINGS = [("25 W per count", F(25)), ("1 W per count", F(1)), ("1000 W per count", F(1000)), ("1 % of NP", F(25))]


def _query(s):
    instant = s.inst.sample_instants(s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=3))[0]
    return instant, W.next_minute(instant)


def _run(**kw):
    s = W.scenario(**kw)
    instant, _ = _query(s)
    W.extend(s, 30)
    return s, instant


# --------------------------------------------------------------------------- D-1, D-2 (pure)

def test_discrimination_rescalings_at_their_own_quantum():
    q, lhs, R = F(2272, 100), 40 * F(2272, 100), F(951)
    ok, detail = discrimination(lhs, R, q, F(40), [])
    assert not ok and ("k=11/10", "not_contradicted") in detail and ("k=9/10", "contradicted") in detail


def test_discrimination_needs_both_endpoints():
    q = F(25)
    assert discrimination(F(1850), F(1850), q, F(74), MEANINGS)[0]
    ok, detail = discrimination(F(425), F(400), q, F(17), [])        # 1.1 x lhs is contradicted, 0.9 x lhs is not
    assert not ok and detail == [("k=9/10", "not_contradicted"), ("k=11/10", "contradicted")]


def test_discrimination_of_a_zero_lhs_and_of_close_alternatives():
    assert discrimination(F(0), F(10), F(25), F(0), MEANINGS) == (False, [("lhs", "zero")])
    ok, detail = discrimination(F(74 * 24), F(1776), F(24), F(74), MEANINGS)
    assert not ok and ("alt:25 W per count", "not_discriminating") in detail
    ok, detail = discrimination(F(1850), F(1850), F(25), F(74), MEANINGS)
    assert ok and ("alt:25 W per count", "equivalent_here") in detail and ("alt:1 W per count", "excluded_by_s_min") in detail


# --------------------------------------------------------------------------- R-5 (pure)

T0 = datetime(2026, 9, 20, 10, 0, 30, tzinfo=timezone.utc)
COUNTS = [74, 75, 73, 76, 74, 77, 75, 72, 78, 74, 76, 73, 75, 77, 74, 76, 72, 75, 78, 73, 74, 76, 75, 77, 73, 74, 76, 75, 72, 77]


def _series(delay=5, batch=5):
    """Samples every 120 s at second 30, ``batch`` to a frame, each frame received ``delay`` s after its last sample."""
    out = []
    for i, c in enumerate(COUNTS):
        instant = T0 + timedelta(seconds=120 * i)
        last = T0 + timedelta(seconds=120 * (i - i % batch + batch - 1))
        out.append((instant, last + timedelta(seconds=delay), F(c)))
    return out


def _pairs(samples, value, first=12):
    """The 8 latest aligned pairs, ending at sample ``first + 7``: window end = instant + 30 s."""
    rows = []
    for i in range(first + 7, first - 1, -1):
        instant, received, _ = samples[i]
        end = instant + timedelta(seconds=30)
        rows.append((end, F(value(samples, i, end)), end + timedelta(seconds=4), instant))
    return rows


def _latest(samples, at):
    known = sorted((x for x in samples if x[1] <= at), key=lambda x: (x[1], x[0]), reverse=True)
    return known[0][2]


@pytest.mark.parametrize("echo", ["aligned", "lag5", "lag9", "latest_at_end", "latest_at_start"])
def test_r5_derives_every_exact_echo_of_one_hypothesis(echo):
    """Two samples to a frame, so a latest-value echo changes at every pair (decisive) and matches no sample lag."""
    samples = _series(batch=2)
    value = {"aligned": lambda s, i, end: 25 * s[i][2],
             "lag5": lambda s, i, end: 25 * s[i - 5][2],
             "lag9": lambda s, i, end: 25 * s[i - 9][2],
             "latest_at_end": lambda s, i, end: 25 * _latest(s, end),
             "latest_at_start": lambda s, i, end: 25 * _latest(s, end - timedelta(seconds=60))}[echo]
    assert r5_judge(samples, _pairs(samples, value)) == "values_derived"


def test_r5_passes_genuine_readings_and_refuses_indecisive_ones():
    samples = _series()
    latest = lambda s, i, end: 25 * _latest(s, end)                                        # noqa: E731
    assert r5_judge(samples, _pairs(samples, latest)) == "r5_undetermined"      # five to a frame: the echo barely changes
    genuine = lambda s, i, end: [1849, 1857, 1838, 1861, 1846, 1880, 1851, 1830][i % 8]       # noqa: E731
    assert r5_judge(samples, _pairs(samples, genuine)) is None
    alternating = lambda s, i, end: 1849 + i % 2                                             # noqa: E731
    assert r5_judge(samples, _pairs(samples, alternating)) == "r5_undetermined"


def test_r5_latest_value_echo_needs_the_rank_span_from_the_window_start():
    """An echo emitted at its window's start: in windows where a frame lands before the window's end, only the span from
    the start finds it (the pairs below include such windows)."""
    samples = _series(batch=2)
    value = lambda s, i, end: 25 * _latest(s, end - timedelta(seconds=60))                   # noqa: E731
    pairs = _pairs(samples, value, first=13)
    late = [p for p in pairs if any(p[0] - timedelta(seconds=62) < x[1] <= p[0] for x in samples)]
    assert len(late) >= 2
    assert r5_judge(samples, pairs) == "values_derived"


def test_r5_is_wired_into_the_engine():
    s = W.scenario()
    begin = s.meter_from
    samples = s.inst.sample_instants(W.T0, s.subject_from + timedelta(minutes=70))
    W.extend(s, 60, reference=lambda p: W.with_meter(p, pw=25 * W.count_at(s, [t for t in samples if t < p["end"]][-1]))
             if p["end"] >= begin else p)
    codes = [set(W.ask(s, i)[1].codes) for i in s.inst.sample_instants(begin + timedelta(minutes=20), begin + timedelta(minutes=55))]
    assert any({"r5_undetermined", "values_derived"} & c for c in codes)


# --------------------------------------------------------------------------- S-1, S-2 (case identity and periods)

def _with_case(s, case):
    sha = s.world.context.add_case(case)
    s.world.context.register_declaration(dict(s.declaration, version=2, cases=sorted(s.declaration["cases"] + [sha])), s.kernel.last_seq)


def _unverifiable(s, instant, rule_prefix):
    _, a = W.ask(s, instant)
    assert a.level == "undetermined" and "case_unverifiable" in a.codes, a.codes
    assert any(v.startswith(f"unverifiable:{rule_prefix}") for _, v in a.cases), a.cases


def test_a_case_read_with_an_unpinned_adapter_does_not_verify():
    s, instant = _run()
    ctx = s.context()
    other = dict(ctx.adapters)
    other["rm1@1"] = ReferenceMeterAdapter({"RM-00417": B.R2, "RM-00418": B.R1})
    from guppi.corroboration import SubjectRef, standing_at
    r = standing_at(s.kernel, s.resource, SubjectRef(B.SUBJECT_SOURCE, s.subject_property, instant), now=s.delivered_to + timedelta(hours=1),
                    upto_seq=s.kernel.last_seq, plan=s.plan_digest,
                    context=EvaluationContext(plans=ctx.plans, declarations=ctx.declarations, cases=ctx.cases, adapters=other))
    a = r.cross_assessments[0]
    assert "case_unverifiable" in a.codes and all(v.startswith("unverifiable:S-1:adapter") for _, v in a.cases)


def test_a_case_with_two_firmware_versions_or_another_device_does_not_verify():
    s, instant = _run()
    case = s.cases[0]
    entries = list(case["payloads"])
    i = next(k for k, e in enumerate(entries) if e["source"] == "subject")
    payload = W.B.base64.b64decode(entries[i]["b64"])
    entries[i] = dict(entries[i], b64=W.b64(W.rewrite_frame(payload, header=lambda h: dict(h, FV="20001"))))
    _with_case(s, dict(case, payloads=entries))
    _unverifiable(s, instant, "S-1:identity")
    s2, instant2 = _run()
    _with_case(s2, dict(s2.cases[0], subject=dict(s2.cases[0]["subject"], device="2E90B4")))
    _unverifiable(s2, instant2, "S-1:identity")


def test_short_periods_do_not_verify():
    s, instant = _run()
    case = s.cases[0]
    periods = {n: [a, W.iso(W.B._at(a) + timedelta(seconds=360))] for n, (a, b) in case["periods"].items()}
    _with_case(s, dict(case, periods=periods))
    _unverifiable(s, instant, "S-2:length")


def test_a_case_without_enough_payloads_does_not_verify():
    s, instant = _run()
    case = s.cases[0]
    _with_case(s, dict(case, payloads=case["payloads"][:6]))
    _unverifiable(s, instant, "S-2:members")


def test_cases_below_the_reading_floor_do_not_verify():
    s, instant = _run(level=900.0, step=1400.0)
    _, a = W.ask(s, instant)
    assert "case_unverifiable" in a.codes and any(v == "unverifiable:S-2:floor" for _, v in a.cases)


# --------------------------------------------------------------------------- S-3 to S-7 (the ratio checks)

def test_a_baseline_that_moves_between_a1_and_a2_does_not_verify():
    step_at = W.T0 + timedelta(minutes=11)
    schedule = [Segment(B.T_TRAFFIC - timedelta(hours=1), step_at, "running", 1850.0),
                Segment(step_at, W.END + timedelta(days=5), "running", 2100.0)]
    s = W.scenario(schedule=schedule)
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    assert "case_unverifiable" in a.codes and any(v == "unverifiable:S-3" for _, v in a.cases)


def test_a_case_whose_perturbation_never_happened_does_not_verify():
    s, instant = _run(perturb=(True, True, False, True))
    _, a = W.ask(s, instant)
    assert any(v == "unverifiable:S-4" for _, v in a.cases) and "case_unverifiable" in a.codes


def test_a_subject_case_that_also_moved_the_other_property_does_not_verify():
    start = W.T0                                                # case 0: the subject's CT, during B
    extra = [Perturbation("cw3.vt", start + B.PERIOD, start + 2 * B.PERIOD, F(3, 20))]
    s, instant = _run(extra_perturbations=extra)
    _, a = W.ask(s, instant)
    assert any(v == "unverifiable:S-5" for _, v in a.cases)


def test_a_small_common_response_step_does_not_verify():
    s, instant = _run(step=2050.0)
    _, a = W.ask(s, instant)
    assert any(v == "unverifiable:S-7:step" for _, v in a.cases)


# --------------------------------------------------------------------------- S-8 (more expiry signals)

def test_a_meter_firmware_change_expires_the_cases():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30, reference=lambda p: W.with_meter(p, fw="1.3.0"))
    assert all(v == "not_in_force:S-8:firmware_change" for _, v in W.ask(s, instant)[1].cases)


def test_a_hello_frame_expires_the_cases_whatever_its_sequence_number():
    s = W.scenario()
    instant, _ = _query(s)
    hello = W.rewrite_frame(s.inst.hello(s.delivered_to + timedelta(minutes=2)), header=lambda h: dict(h, SQ="7"))
    W.extend(s, 30, extra=[{"role": "subject", "received_at": s.delivered_to + timedelta(minutes=2), "payload": hello}])
    assert all(v == "not_in_force:S-8:restart" for _, v in W.ask(s, instant)[1].cases)


# --------------------------------------------------------------------------- Standing from B-F2-1 (C-3)

def test_a_b_f2_1_contradiction_makes_the_subject_contradicted():
    s = W.scenario()
    instant, _ = _query(s)

    def low_current(p):
        if instant not in p["instants"]:
            return p
        age = int((p["instants"][-1] - instant).total_seconds()) // 5
        return dict(p, payload=W.rewrite_frame(p["payload"], sample=lambda a, v: dict(v, IC="300") if a == age else v))
    W.extend(s, 30, subject=low_current)
    result, a = W.ask(s, instant)
    assert result.standing is Standing.CONTRADICTED
    assert any(x.outcome is Outcome.CONTRADICTED for x in result.b_f2_1_assessments)


def test_the_import_scan_follows_guppi_modules_one_level():
    """I-3: an adapter module that imports a guppi.* helper module, which in turn holds the partner's code, shares code."""
    import sys
    from types import ModuleType
    from guppi.corroboration.evidence import Proposal
    from guppi.corroboration.independence import adapters_shared
    from guppi.kernel.interpret import adapter_identity, module_sha256
    from guppi.sources import compressor_monitor
    helper, adapter_module = ModuleType("guppi.bf23_probe_helper"), ModuleType("bf23_probe_adapter")
    helper.parse = compressor_monitor.parse_frame
    adapter_module.helper = helper
    sys.modules.update({helper.__name__: helper, adapter_module.__name__: adapter_module})
    try:
        probe = Proposal(1, "x", {"targets": []}, "0", {"classes": [["bf23_probe_adapter", "Probe"]],
                                                         "module_source_sha256": {"bf23_probe_adapter": "1" * 64}}, "a")
        cw3_adapter = B.adapters()["cw3@1"]
        cw3 = Proposal(2, "y", {"targets": []}, module_sha256(cw3_adapter), adapter_identity(cw3_adapter), "a")
        assert ("I-3", "adapter_shared") in adapters_shared(probe, cw3)
    finally:
        for name in (helper.__name__, adapter_module.__name__):
            sys.modules.pop(name, None)


# --------------------------------------------------------------------------- survivors of the first mutation run (C03, C05, C41)

def test_a_starting_state_is_outside_applicability_even_when_its_neighbours_agree():
    """A-7 on its own: three starting samples in a row, so the neighbours (A-8) agree with the guard."""
    s = W.scenario()
    instant, _ = _query(s)
    around = {instant - timedelta(seconds=P.SUBJECT_PERIOD_S), instant, instant + timedelta(seconds=P.SUBJECT_PERIOD_S)}

    def starting(p):
        ages = {int((p["instants"][-1] - t).total_seconds()) // 5 for t in around if t in p["instants"]}
        if not ages:
            return p
        return dict(p, payload=W.rewrite_frame(p["payload"], sample=lambda a, v: dict(v, RS="1") if a in ages else v))
    W.extend(s, 30, subject=starting)
    _, a = W.ask(s, instant)
    assert set(a.codes) == {"outside_applicability:load_constancy"}


def test_a_neighbour_state_not_yet_received_leaves_steadiness_unverified():
    """A-8: the subject is its frame's last sample, and the horizon ends before the next frame arrives."""
    s = W.scenario()
    frames = W.frames(s, s.subject_from, s.subject_from + timedelta(minutes=30))
    instant = frames[1]["instants"][-1]
    W.extend(s, 30)
    next_frame = frames[2]["received_at"]
    t_r = W.next_minute(instant)
    horizon = max(e["seq"] for e in s.kernel.events("raw") if e["at"] < next_frame)
    assert all(e["at"] > t_r + timedelta(minutes=1) for e in s.kernel.events("raw") if e["seq"] == horizon)
    _, a = W.ask(s, instant, upto_seq=horizon, now=s.delivered_to + timedelta(hours=1))
    assert set(a.codes) == {"steadiness_unverified"}


def test_a_declaration_without_a_common_response_case_is_asserted():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    separation = [W.B.canonical_sha256(c) for c in s.cases if c["kind"] == "separation"]
    s.world.context.register_declaration(dict(s.declaration, version=2, cases=sorted(separation)), s.kernel.last_seq)
    _, a = W.ask(s, instant)
    assert a.level == "asserted" and "common_response_missing" in a.codes
