"""B-F2-3: the defects the implementation review found, one test each, built from the scenario the reviewer reported.

Each test follows the registered text (specification version 1), not the withheld cases, which had not been run when these
were fixed:
* A-6: a window whose readings all equal R continues a frozen run, even when it holds two distinct payloads;
* A-8 (E-1 "guard valid"): the CW-3 neighbours are checked for any valid guard, not only a running or idle one;
* E-1 / I-11: an input whose mapping is not valid at its sample time is approval_not_in_force;
* S-1: a case without payloads is an assertion (separation_missing, level asserted), never case_unverifiable;
* S-9: S-1's format checks run before S-8, so an expired malformed case is still case_unverifiable;
* S-8: the restart scan starts at the case's end, so payloads appended to a case cannot hide a restart;
* a CW-3 frame with an out-of-range TB is no clock, never a crash;
* I-9: R-5 reads the earliest receipt of a retransmitted reading, as A-4 does;
* the fixed harness answers an off-plan reference with the registered refusal (C-4);
* R-5's decisive path through the engine (values_derived), and the declared late-start echo mode;
* the LIMIT probe of section 9 under E-1's evaluation order.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import bf23_support as B
import bf23_world as W
from guppi.corroboration import independence
from guppi.corroboration import parameters as P
from guppi.corroboration.instruments import cw3_header
from guppi.expectations import Outcome, Standing

LATER = timedelta(minutes=10)


def _query(s):
    instant = s.inst.sample_instants(s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=3))[0]
    return instant, W.next_minute(instant)


def _redeclare(s, cases, version=2):
    shas = [s.world.context.add_case(c) for c in cases]
    s.world.context.register_declaration(B.declaration(s.resource, s.meter_source, shas, version=version), s.kernel.last_seq)
    return shas


# --------------------------------------------------------------------------- A-6

def test_a_frozen_run_continues_through_a_window_sent_twice_with_the_same_value():
    s = W.scenario()
    instant, t_r = _query(s)

    def freeze(p):
        if t_r - timedelta(minutes=3) <= p["end"] <= t_r:
            p = W.with_meter(p, pw=1849)
            if p["end"] == t_r - timedelta(minutes=2):
                again = W.with_meter(p, seq=W.meter_json(p["payload"])["seq"] + 100000)
                return [p, dict(again, received_at=p["received_at"] + timedelta(seconds=3))]
        return p
    W.extend(s, 30, reference=freeze)
    _, a = W.ask(s, instant)
    assert a.outcome is Outcome.UNEVALUABLE and "reference_not_live" in a.codes and not a.corroborates


# --------------------------------------------------------------------------- A-8

def test_a_valid_guard_that_is_not_running_still_has_its_neighbours_checked():
    """The last sample of a frame, starting (RS = 1), at a horizon that has the meter's next reading but not the next frame."""
    s = W.scenario()
    frame = W.frames(s, s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=12))[0]
    instant = frame["instants"][-1]
    t_r = W.next_minute(instant)
    W.extend(s, 30, subject=lambda p: dict(p, payload=W.rewrite_frame(
        p["payload"], sample=lambda age, v: dict(v, RS="1") if age == 0 else v)) if p["instants"] == frame["instants"] else p)
    raws = s.kernel.events("raw")
    reading = max(e["seq"] for e in raws if e["source_id"] == s.meter_source and e["at"] <= t_r + timedelta(seconds=75))
    later_frames = [e for e in raws if e["source_id"] == B.SUBJECT_SOURCE and e["seq"] <= reading and e["at"] > frame["received_at"]]
    assert later_frames == []                                                  # the after-neighbour is not known yet
    _, a = W.ask(s, instant, upto_seq=reading, now=t_r + timedelta(minutes=2))
    assert set(a.codes) == {"outside_applicability:load_constancy", "steadiness_unverified"}


# --------------------------------------------------------------------------- E-1 / I-11: validity at the sample time

def test_a_sample_taken_before_its_mapping_became_valid_is_approval_not_in_force():
    """Revision 2 of the CW-3 mapping is valid from V; the first frame received after V carries samples taken before V.
    The kernel interprets it under revision 2 (validity is by receipt), but the sample time lies outside revision 2."""
    s = W.scenario()
    frame = W.frames(s, s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=12))[0]
    valid_from = frame["received_at"] - timedelta(seconds=1)
    version = "2"
    rev1 = s.world.mapping_ids[(B.SUBJECT_SOURCE, version, 1)]
    s.world.clock.set(s.delivered_to)
    s.kernel.revoke_mapping(rev1, actor=B.CW3_ACTOR, rationale="superseded by revision 2")
    B.approve(s.world, B.SUBJECT_SOURCE, "cw3_v2", [s.inst.device], actor=B.CW3_ACTOR, revision=2, valid_from=valid_from,
              cases=B.cw3_bench_cases(s.inst.device, version), rationale="bench B-1, revision 2")
    W.extend(s, 30)
    instant = frame["instants"][0]
    assert instant < valid_from
    _, a = W.ask(s, instant)
    assert a.outcome is Outcome.UNEVALUABLE and "approval_not_in_force" in a.codes and "input_missing" not in a.codes


# --------------------------------------------------------------------------- S-1: a case without payloads

def test_a_case_without_payloads_is_an_assertion_not_unverifiable():
    s = W.scenario()
    instant, _ = _query(s)
    cases = [dict(s.cases[0], payloads=[])] + s.cases[1:]
    _redeclare(s, cases)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    assert a.level == "asserted" and not a.corroborates
    assert set(a.codes) == {"reference_not_admissible", "independence_asserted", "separation_missing:subject.current_sensor"}
    assert "asserted:S-1:no_payloads" in {v for _, v in a.cases}


# --------------------------------------------------------------------------- S-9: S-1 before S-8

def test_a_malformed_case_is_unverifiable_even_when_a_restart_has_expired_it():
    s = W.scenario()
    instant, _ = _query(s)
    malformed = dict(s.cases[0], kappa="1/4")
    _redeclare(s, s.cases + [malformed])
    hello = s.delivered_to + timedelta(minutes=2)
    W.extend(s, 30, extra=[{"role": "subject", "received_at": hello, "payload": s.inst.hello(hello)}])
    _, a = W.ask(s, instant)
    verdicts = [v for _, v in a.cases]
    assert verdicts.count("unverifiable:S-1:kappa") == 1 and verdicts.count("not_in_force:S-8:restart") == 5
    assert "case_unverifiable" in a.codes and a.level == "undetermined"


# --------------------------------------------------------------------------- S-8: the scan starts at the case's end

def test_payloads_appended_to_a_case_cannot_hide_a_restart_after_it():
    s = W.scenario()
    instant = s.inst.sample_instants(s.subject_from + timedelta(minutes=16), s.subject_from + timedelta(minutes=19))[0]
    hello = s.delivered_to + timedelta(minutes=2)
    W.extend(s, 15, extra=[{"role": "subject", "received_at": hello, "payload": s.inst.hello(hello)}])
    appended = [{"source": "subject" if e["source_id"] == B.SUBJECT_SOURCE else "reference", "received_at": W.iso(e["at"]),
                 "b64": W.b64(e["body"])} for e in s.kernel.events("raw") if e["at"] > hello]     # the H frame left out
    assert appended
    _redeclare(s, [dict(c, payloads=c["payloads"] + appended) for c in s.cases])
    W.extend(s, 20)
    result, a = W.ask(s, instant)
    assert [v for _, v in a.cases] == ["not_in_force:S-8:restart"] * 5
    assert not a.corroborates and result.standing is not Standing.CORROBORATED


# --------------------------------------------------------------------------- an out-of-range TB

def test_a_frame_with_an_out_of_range_clock_is_no_clock_and_no_crash():
    payload = B.encode_frame("R", [("ID", "7C41D9"), ("SQ", "999"), ("FV", "20000"), ("TB", "F" * 16), ("CY", "1")], [])
    header = cw3_header(payload)
    assert header is not None and header.tb is None
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30, extra=[{"role": "subject", "received_at": s.delivered_to + timedelta(minutes=1), "payload": payload}])
    _, a = W.ask(s, instant)
    assert a is not None


# --------------------------------------------------------------------------- I-9: the earliest receipt

def test_r5_reads_the_earliest_receipt_of_a_retransmitted_reading(monkeypatch):
    s = W.scenario()
    instant, t_r = _query(s)
    first = {}

    def twice(p):
        if p["end"] == t_r - timedelta(minutes=2):                          # an R-5 pair window (120 s sampling)
            first["at"] = p["received_at"]
            return [p, dict(p, received_at=p["received_at"] + timedelta(seconds=25))]
        return p
    W.extend(s, 30, reference=twice)
    seen = []
    real = independence.r5_judge
    monkeypatch.setattr(independence, "r5_judge", lambda samples, pairs: seen.append(pairs) or real(samples, pairs))
    W.ask(s, instant)
    [pairs] = seen
    [(end, _, received, _)] = [x for x in pairs if x[0] == t_r - timedelta(minutes=2)]
    assert received == first["at"]


# --------------------------------------------------------------------------- the harness and C-4

def test_the_harness_answers_an_off_plan_reference_with_the_registered_refusal():
    case = {"format": "guppi.bf23.withheld_case/1", "id": "OFF-PLAN", "category": "refusal", "summary": "", "base": "standard",
            "steps": [{"op": "register_source", "source_id": "rm1-spare", "description": "a spare meter"}],
            "case_files": [], "declarations": [], "plans": [],
            "queries": [{"after_step": 0, "now": B.iso(B.STANDARD_END + timedelta(hours=1)), "resource": B.R1,
                         "subject_instant": "2026-09-14T11:58:30Z", "binding": "pct", "reference_source": "rm1-spare",
                         "plan": "standard"}]}
    world = B.replay(case)
    got = B.evaluate(world, case, case["queries"][0])
    assert got == {"outcome": "refused", "corroborates": False, "level": None, "codes": ["reference_not_in_plan"], "standing": None}
    on_plan = dict(case["queries"][0], reference_source=B.STANDARD_METER_SOURCE[B.R1])
    assert B.evaluate(world, case, on_plan)["outcome"] != "refused"


# --------------------------------------------------------------------------- R-5 through the engine

def _echo_world_10w(rule, minutes=40):
    s = W.scenario(nameplate_device=1000, nameplate_plan=1000)
    samples = s.inst.sample_instants(W.T0, s.subject_from + timedelta(minutes=minutes + 5))
    begin = s.meter_from

    def echo(p):
        if p["end"] - timedelta(seconds=s.meter_inst.o_m) < begin:
            return p
        return W.with_meter(p, pw=rule(s, samples, p["end"]))
    W.extend(s, minutes, reference=echo)
    return s


def _lagged(d):
    def rule(s, samples, end):
        return 10 * W.count_at(s, [t for t in samples if t < end][-1 - d])
    return rule


def test_an_exact_echo_at_ten_watts_per_count_is_values_derived_through_the_engine():
    """Decisive at 10 W per count: wherever step 1 passes and R-5 has 8 pairs, the echo is shared_lineage by values_derived."""
    for lag in (0, 5):
        s = _echo_world_10w(_lagged(lag))
        decisive = 0
        for instant in s.inst.sample_instants(s.delivered_to - timedelta(minutes=24), s.delivered_to - timedelta(minutes=4)):
            _, a = W.ask(s, instant)
            assert not a.corroborates and a.outcome is Outcome.UNEVALUABLE, (lag, instant, a.codes)
            if "values_derived" in a.codes:
                decisive += 1
                assert a.level == "shared_lineage"
        assert decisive >= 1, lag


def test_an_echo_started_just_now_corroborates_in_its_declared_mode():
    """Fewer than k of the n R-5 pairs are echoed: section 9 declares it (firmware_data_path_identity)."""
    s = W.scenario()
    instant, t_r = _query(s)
    samples = s.inst.sample_instants(W.T0, s.subject_from + timedelta(minutes=40))
    begin = t_r - timedelta(minutes=2)

    def echo(p):
        if p["end"] < begin:
            return p
        return W.with_meter(p, pw=25 * W.count_at(s, [t for t in samples if t < p["end"]][-1]))
    W.extend(s, 30, reference=echo)
    _, a = W.ask(s, instant)
    assert (a.outcome, a.corroborates, a.level) == (Outcome.CONSISTENT, True, "evidenced"), a.codes
    assert "firmware_data_path_identity" in a.accepted_common_modes and "values_derived" not in a.codes


# --------------------------------------------------------------------------- the LIMIT probe (section 9) under E-1

def test_the_limit_probe_meter_is_never_a_reference_under_e1():
    """An unmarked meter on the CW-3's power_w writes no meter_power_w, so E-1 stops at step 1 with input_missing; section 9
    expects target_shared, which needs step 2 (recorded as PR-3).  Either way it never corroborates or contradicts."""
    bench = [replace(c, expect=tuple(replace(e, property="power_w") for e in c.expect))
             for c in B.meter_bench_cases(B.STANDARD_METER[B.R2])]
    s = W.scenario(resource=B.R2, level=1600.0, step=2200.0, meter_source="rm1-probe", meter_template="rm1_on_power_w",
                   cases=False, declare=False, meter_cases=bench)
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    assert (a.outcome, a.codes, a.level, a.corroborates) == (Outcome.UNEVALUABLE, ("input_missing",), None, False)


# =========================================================================== the robustness lens

def _repeat_last_sample(payload: bytes, delta: int, altered_first: bool) -> bytes:
    """The frame with its newest sample item repeated at the same age, PWR changed by ``delta`` counts in the copy."""
    from guppi.sources.compressor_monitor import parse_frame
    frame = parse_frame(payload)
    samples = [(age, list(v.items())) for age, v in frame.samples]
    i = next(n for n, (age, _) in enumerate(samples) if age == 0)
    copy = (0, [(k, str(int(v) + delta) if k == "PWR" else v) for k, v in samples[i][1]])
    samples.insert(i if altered_first else i + 1, copy)
    return B.encode_frame(frame.ftype, list(frame.header.items()), samples)


def test_two_values_at_the_subject_instant_in_one_payload_are_ambiguous_whatever_their_order():
    for altered_first in (False, True):
        s = W.scenario()
        frame = W.frames(s, s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=12))[0]
        W.extend(s, 30, subject=lambda p: dict(p, payload=_repeat_last_sample(p["payload"], 9, altered_first))
                 if p["instants"] == frame["instants"] else p)
        result, a = W.ask(s, frame["instants"][-1])
        assert (a.outcome, a.codes, a.corroborates) == (Outcome.UNEVALUABLE, ("input_ambiguous",), False), altered_first
        assert result.standing is not Standing.CORROBORATED and result.standing is not Standing.CONTRADICTED


def _with_declaration(**fields):
    s = W.scenario()
    instant, _ = _query(s)
    s.world.context.register_declaration(dict(s.declaration, version=2, **fields), s.kernel.last_seq)
    W.extend(s, 30)
    return W.ask(s, instant)[1]


def test_shared_elements_accept_the_physical_element_names_of_section_2():
    a = _with_declaration(shared_elements=["cw3.ct"])
    assert a.level == "shared_lineage" and not a.corroborates
    assert [c for c in a.codes if c.startswith("shared_element")] == ["shared_element:subject.current_sensor"]
    a = _with_declaration(shared_elements=["rm.vt"])
    assert [c for c in a.codes if c.startswith("shared_element")] == ["shared_element:reference.voltage_sense"]


def test_an_unrecognised_shared_element_entry_fails_closed():
    for entries in (["the ct"], [{"element": "ct"}], None, "cw3.ct"):
        a = _with_declaration(shared_elements=entries)
        assert a.level == "shared_lineage" and not a.corroborates, entries
        assert {f"shared_element:{i}.{e}" for i in ("subject", "reference") for e in P.ELEMENTS} <= set(a.codes), entries


def test_lineage_names_given_as_one_string_still_name_the_partner():
    lineage = [{"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": "rm1-7c41d9", "lineage": "fitted"},
               {"source_id": "rm1-7c41d9", "schema_version": "1", "revision": 1, "names": [], "lineage": "bench"}]
    a = _with_declaration(calibration_lineage=lineage)
    assert "circular_calibration" in a.codes and not a.corroborates


def test_malformed_declaration_fields_never_crash_and_never_corroborate():
    for fields in ({"cases": None}, {"calibration_lineage": None}, {"calibration_lineage": ["bench"]},
                   {"calibration_lineage": [{"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": [1]}]}):
        a = _with_declaration(**fields)
        assert a.outcome is Outcome.UNEVALUABLE and not a.corroborates and a.level in ("undetermined", "asserted"), fields


def test_malformed_case_files_are_unverifiable_never_a_crash():
    s = W.scenario()
    instant, _ = _query(s)
    odd_revision = dict(s.cases[0], subject=dict(s.cases[0]["subject"], revision="one"))
    _redeclare(s, s.cases + [odd_revision, ["not", "a", "case"]])
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    labels = [v for _, v in a.cases]
    assert "unverifiable:S-1:format" in labels and "unverifiable:S-1:digest" in labels
    assert "case_unverifiable" in a.codes and a.level == "undetermined"


def test_a_plan_with_a_reference_that_is_not_a_source_id_is_invalid():
    from guppi.corroboration import EvaluationContext, SubjectRef, standing_at
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    odd = dict(s.plan, references=[s.meter_source, None])
    plans = dict(s.world.context.plans)
    plans[B.canonical_sha256(odd)] = (odd, 0)
    plans[B.canonical_sha256([1, 2])] = ([1, 2], 0)                          # not a plan at all, anywhere in the context
    ctx = EvaluationContext(plans=plans, declarations=dict(s.world.context.declarations), cases=dict(s.world.context.cases),
                            adapters=B.adapters())
    subject = SubjectRef(B.SUBJECT_SOURCE, s.subject_property, instant)
    ask = lambda digest: standing_at(s.kernel, s.resource, subject, now=s.delivered_to + timedelta(hours=1),   # noqa: E731
                                     upto_seq=s.kernel.last_seq, plan=digest, context=ctx)
    assert ask(B.canonical_sha256(odd)).refused in ("plan_invalid", "plan_superseded")
    assert ask(B.canonical_sha256([1, 2])).refused == "plan_invalid"


def test_context_content_swapped_under_its_digest_counts_for_nothing():
    from guppi.corroboration import EvaluationContext, SubjectRef, standing_at
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    c = s.world.context
    sha0 = B.canonical_sha256(s.cases[0])
    cases = dict(c.cases, **{sha0: dict(s.cases[0], provenance="edited after the declaration named it")})
    ctx = EvaluationContext(plans=dict(c.plans), declarations=dict(c.declarations), cases=cases, adapters=B.adapters())
    subject = SubjectRef(B.SUBJECT_SOURCE, s.subject_property, instant)
    now = s.delivered_to + timedelta(hours=1)
    r = standing_at(s.kernel, s.resource, subject, now=now, upto_seq=s.kernel.last_seq, plan=s.plan_digest, context=ctx)
    [a] = r.cross_assessments
    assert (sha0, "unverifiable:S-1:digest") in a.cases and not a.corroborates
    swapped_plan = {s.plan_digest: (dict(s.plan, nameplate=dict(s.plan["nameplate"], value="2400")), c.plans[s.plan_digest][1])}
    ctx = EvaluationContext(plans=dict(c.plans, **swapped_plan), declarations=dict(c.declarations), cases=dict(c.cases),
                            adapters=B.adapters())
    assert standing_at(s.kernel, s.resource, subject, now=now, upto_seq=s.kernel.last_seq, plan=s.plan_digest,
                       context=ctx).refused == "plan_not_registered"
    [(dkey, (decl, seq))] = list(c.declarations.items())
    ctx = EvaluationContext(plans=dict(c.plans), declarations={dkey: (dict(decl, accepted_common_modes=[]), seq)}, cases=dict(c.cases),
                            adapters=B.adapters())
    [a] = standing_at(s.kernel, s.resource, subject, now=now, upto_seq=s.kernel.last_seq, plan=s.plan_digest,
                      context=ctx).cross_assessments
    assert a.level == "undetermined" and "lineage_undeclared" in a.codes        # no declaration in force


def test_an_h_frame_without_a_reset_reason_is_a_restart():
    s = W.scenario()
    instant, _ = _query(s)
    at = s.delivered_to + timedelta(minutes=2)
    hello = W.rewrite_frame(s.inst.hello(at), header=lambda h: {**{k: v for k, v in h.items() if k != "RR"}, "SQ": "7"})
    header = cw3_header(hello)
    assert (header.ftype, header.reset_reason, header.sq) == ("H", False, 7)       # only the H rule can see it
    W.extend(s, 30, extra=[{"role": "subject", "received_at": at, "payload": hello}])
    _, a = W.ask(s, instant)
    assert [v for _, v in a.cases] == ["not_in_force:S-8:restart"] * 5 and not a.corroborates


# =========================================================================== the check of the fix commits

def test_a_malformed_lineage_entry_fails_closed_and_still_names_the_partner():
    for names, level, code in ((["rm1-7c41d9", 5], "shared_lineage", "circular_calibration"),
                               ({"partner": "rm1-7c41d9"}, "undetermined", "lineage_undeclared")):
        lineage = [{"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": ["bench B-1"], "lineage": "b"},
                   {"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": names, "lineage": "fitted"},
                   {"source_id": "rm1-7c41d9", "schema_version": "1", "revision": 1, "names": ["bench M-1"], "lineage": "b"}]
        a = _with_declaration(calibration_lineage=lineage)
        assert not a.corroborates and a.level == level and code in a.codes, names


def test_a_lineage_entry_that_is_not_an_object_leaves_the_lineage_undeclared():
    lineage = list(B.declaration(B.R1, "rm1-7c41d9", [])["calibration_lineage"]) + ["fitted against the meter"]
    a = _with_declaration(calibration_lineage=lineage)
    assert not a.corroborates and a.level == "undetermined" and "lineage_undeclared" in a.codes


def test_an_entry_claiming_the_pair_that_is_not_a_declaration_never_lets_an_older_version_stand():
    s = W.scenario()
    instant, _ = _query(s)
    s.world.context.register_declaration(dict(s.declaration, version="2", shared_elements=["current_sensor"]), s.kernel.last_seq)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    assert not a.corroborates and a.level == "undetermined"
    assert {"lineage_undeclared", "case_unverifiable"} <= set(a.codes)


def test_a_later_plan_whose_content_does_not_match_its_digest_still_supersedes():
    from guppi.corroboration import EvaluationContext, SubjectRef, standing_at
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    c = s.world.context
    later = dict(s.plan, nameplate=dict(s.plan["nameplate"], value="2400"))
    plans = dict(c.plans, **{"0" * 64: (later, c.plans[s.plan_digest][1] + 1)})
    ctx = EvaluationContext(plans=plans, declarations=dict(c.declarations), cases=dict(c.cases), adapters=B.adapters())
    r = standing_at(s.kernel, s.resource, SubjectRef(B.SUBJECT_SOURCE, s.subject_property, instant),
                    now=s.delivered_to + timedelta(hours=1), upto_seq=s.kernel.last_seq, plan=s.plan_digest, context=ctx)
    assert r.refused == "plan_superseded"


def test_a_declaration_listing_something_that_is_not_a_digest_never_crashes():
    a = _with_declaration(cases=sorted(B.declaration(B.R1, "rm1-7c41d9", [])["cases"]) + [["not", "a", "digest"]])
    assert a.outcome is Outcome.UNEVALUABLE and not a.corroborates and "case_unverifiable" in a.codes


def test_payloads_appended_to_a_case_cannot_hide_a_receipt_gap_after_it():
    """20 minutes without a CW-3 frame after the cases (a restart by S-8's gap rule), then the cases re-declared with the
    ledger payloads received after the gap appended."""
    s = W.scenario()
    instant = s.inst.sample_instants(s.subject_from + timedelta(minutes=36), s.subject_from + timedelta(minutes=40))[0]
    gap_end = s.delivered_to + timedelta(minutes=20)
    W.extend(s, 30, subject=lambda p: None if p["received_at"] < gap_end else p)
    appended = [{"source": "subject" if e["source_id"] == B.SUBJECT_SOURCE else "reference", "received_at": W.iso(e["at"]),
                 "b64": W.b64(e["body"])} for e in s.kernel.events("raw") if e["at"] >= gap_end]
    assert any(p["source"] == "subject" for p in appended)
    _redeclare(s, [dict(c, payloads=c["payloads"] + appended) for c in s.cases])
    W.extend(s, 20)
    _, a = W.ask(s, instant)
    assert [v for _, v in a.cases] == ["not_in_force:S-8:restart"] * 5 and not a.corroborates


def test_a_malformed_case_without_payloads_is_unverifiable_not_an_assertion():
    s = W.scenario()
    instant, _ = _query(s)
    _redeclare(s, [dict(s.cases[0], payloads=[], kappa="1/4")] + s.cases[1:])
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    assert "unverifiable:S-1:kappa" in [v for _, v in a.cases] and a.level == "undetermined"


def test_a_case_that_leaves_out_a_frame_before_its_end_is_still_in_force():
    """S-8's gap chain starts from the case's last subject payload with a sample in a period (here, the frame received after
    the period end), not from an earlier one: leaving out the frame received just before the end is no restart."""
    from guppi.corroboration import separation as SEP
    from guppi.corroboration.evidence import EvidenceView
    from guppi.corroboration.instruments import utc
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    view = EvidenceView(s.kernel, upto_seq=s.kernel.last_seq, now=s.delivered_to + timedelta(hours=1))
    case = s.cases[0]
    end = max(utc(b) for _, b in case["periods"].values())
    fewer = dict(case, payloads=[p for p in case["payloads"] if not (
        p["source"] == "subject" and end - timedelta(seconds=300) < utc(p["received_at"]) <= end)])
    assert len(fewer["payloads"]) == len(case["payloads"]) - 1
    kw = dict(subject_instant=a.subject.observed_at, subject_received=a.subject.received_at,
              subject_mapping=view.proposal(a.subject.mapping_id), reference_received=a.reference.received_at,
              reference_mapping=view.proposal(a.reference.mapping_id), device=s.inst.device)
    for c in (case, fewer):
        read, why = SEP._read(view, B.adapters(), c, s.resource)
        assert read is not None, why
        assert SEP.in_force(view, B.adapters(), c, read, periods=SEP._periods(c), **kw) is None


def test_lineage_names_given_as_one_string_count_as_one_declared_name():
    """A bare string is read as one name: lineage naming only a bench is declared, so the genuine pair still corroborates."""
    lineage = [{"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": "bench B-1", "lineage": "bench"},
               {"source_id": "rm1-7c41d9", "schema_version": "1", "revision": 1, "names": "bench M-1", "lineage": "bench"}]
    a = _with_declaration(calibration_lineage=lineage)
    assert a.corroborates and a.level == "evidenced" and "lineage_undeclared" not in a.codes


def test_the_gap_chain_starts_at_the_case_tail_frame_even_when_the_ledger_never_received_it():
    """S-8 anchors the receipt-gap chain at the case's last subject payload with a sample in a period. Here that frame,
    received after the period end, is in the case file but not in the ledger: measuring from it, the case is in force."""
    from guppi.corroboration import separation as SEP
    from guppi.corroboration.evidence import EvidenceView
    from guppi.corroboration.instruments import utc
    import base64
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    view = EvidenceView(s.kernel, upto_seq=s.kernel.last_seq, now=s.delivered_to + timedelta(hours=1))
    case = s.cases[0]
    end = max(utc(b) for _, b in case["periods"].values())
    tail = max((p for p in case["payloads"] if p["source"] == "subject"), key=lambda p: utc(p["received_at"]))
    assert utc(tail["received_at"]) > end
    body = base64.b64decode(tail["b64"])
    view.raws = {k: r for k, r in view.raws.items() if r.body != body}             # the ledger never received the tail frame
    kw = dict(subject_instant=a.subject.observed_at, subject_received=a.subject.received_at,
              subject_mapping=view.proposal(a.subject.mapping_id), reference_received=a.reference.received_at,
              reference_mapping=view.proposal(a.reference.mapping_id), device=s.inst.device)
    read, why = SEP._read(view, B.adapters(), case, s.resource)
    assert read is not None, why
    assert SEP.in_force(view, B.adapters(), case, read, periods=SEP._periods(case), **kw) is None
