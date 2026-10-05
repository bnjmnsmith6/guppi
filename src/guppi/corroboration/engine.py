"""One cross-source assessment: a subject sample against one reference source (specification sections 4 to 7 and 11).

The order of evaluation is the registered one: (1) evaluability, with each rule checked only when its inputs exist (E-1);
(2) admissibility (I-1 to I-10); (3) the two-sided relation (T-1); (4) discrimination (D-1, D-2); (5) the residuals (C-2).
The first failing step decides an UNEVALUABLE outcome and lists every failing code of that step.  Exact arithmetic
throughout; read-only.
"""
from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timedelta
from fractions import Fraction

from guppi.expectations import InputRef, Outcome
from guppi.kernel import Quality
from guppi.kernel.contract import to_us

from . import parameters as P
from .contract import CrossAssessment, SubjectRef
from .evidence import EvidenceView, Proposal
from .independence import assess as assess_independence, declaration_cases, declaration_in_force
from .instruments import checked_adapter, cw3_header, decode, meter_identity

PROPERTY_OF_BINDING = {"pct": "power_pct_of_nameplate", "w": "power_w"}
BINDING_OF_PROPERTY = {v: k for k, v in PROPERTY_OF_BINDING.items()}
VALID = Quality.VALID.value
MINUTE = timedelta(seconds=P.REFERENCE_WINDOW_S)


def _valid(ref: InputRef) -> bool:
    return ref.quality == VALID


def _earliest_per_payload(refs: list[InputRef]) -> list[InputRef]:
    """Identical payloads (a retransmission) collapse to the earliest received."""
    best: dict[str, InputRef] = {}
    for r in refs:
        if r.payload_sha256 not in best or r.received_at < best[r.payload_sha256].received_at:
            best[r.payload_sha256] = r
    return sorted(best.values(), key=lambda r: (r.received_at, r.raw_seq))


def resolve_subject(view: EvidenceView, resource_id: str, subject: SubjectRef) -> tuple[InputRef | None, str | None]:
    """E-3: the subject sample, or the code that says why there is none to assess."""
    refs = view.of_source(resource_id, subject.property, subject.source_id)
    at = [r for r in refs if r.observed_at == subject.observed_at]
    if not at:
        bounded = [r for r in refs if r.observed_at is None and r.observed_latest is not None and subject.observed_at <= r.observed_latest
                   and (r.observed_earliest is None or r.observed_earliest <= subject.observed_at)]
        return (bounded[0], "receipt_bounded") if bounded else (None, "input_missing")
    kept = _earliest_per_payload(at)
    chosen = kept[0]
    raws = {r.raw_seq for r in kept}                       # every value the kept payloads carry, not one per payload
    if len({str(r.value) for r in at if r.raw_seq in raws}) > 1:
        return chosen, "input_ambiguous"
    if not _valid(chosen):
        return chosen, "input_invalid"
    return chosen, None


def next_minute(at: datetime) -> datetime:
    floor = at.replace(second=0, microsecond=0)
    return floor + MINUTE


def _on_grid(at: datetime) -> bool:
    return at.second == 0 and at.microsecond == 0


def _reading(view: EvidenceView, resource_id: str, source: str, end: datetime) -> list[InputRef]:
    return _earliest_per_payload([r for r in view.of_source(resource_id, "meter_power_w", source) if r.observed_at == end])


def _live(r: InputRef) -> bool:
    late = (r.received_at - r.observed_at).total_seconds()
    return late <= P.LIVE_AFTER_END_S and -late <= P.LIVE_BEFORE_END_S


def _valid_at(mapping: Proposal | None, at: datetime | None) -> bool:
    """E-1: the mapping's declared validity [valid_from, valid_until) contains the input's sample time."""
    if mapping is None or at is None:
        return False
    lo, hi = mapping.mapping.get("valid_from_us"), mapping.mapping.get("valid_until_us")
    return (lo is None or lo <= to_us(at)) and (hi is None or to_us(at) < hi)


def _watts(r: InputRef) -> Fraction | None:
    v = r.value if isinstance(r.value, Fraction) else r.reported_value
    return v if isinstance(v, Fraction) else None


def _captured(context, declaration: dict | None) -> set[str]:
    """sha256 of every payload captured by a case the pair's declaration lists."""
    out = set()
    for sha in declaration_cases(declaration):
        case = context.cases.get(sha) if isinstance(sha, str) else None
        payloads = case.get("payloads") if isinstance(case, dict) else None
        for entry in payloads if isinstance(payloads, list) else []:
            try:
                out.add(hashlib.sha256(base64.b64decode(entry["b64"])).hexdigest())
            except Exception:
                continue
    return out


def _quantum(mapping: Proposal, resource_id: str, prop: str, nameplate: Fraction) -> Fraction | None:
    target = mapping.targets().get((resource_id, prop))
    if target is None or "PWR_count" not in target.get("accepted_units", {}):
        return None
    scale = Fraction(target["accepted_units"]["PWR_count"][0])
    return scale * nameplate / 100 if prop == "power_pct_of_nameplate" else scale


def discrimination(lhs: Fraction, R: Fraction, q_s: Fraction, count: Fraction | None,
                   meanings: list[tuple[str, Fraction]]) -> tuple[bool, list[tuple[str, str]]]:
    """D-1 and D-2: whether agreement could have told the declared alternatives and the rescalings by s_min apart.  Each
    rescaling is tested at its own quantum, T(R, max(q_s, k q_s)); each alternative (watts per count) is classified by
    k_alt = count x w / lhs.  Pure; returns (discriminating, the verdict for each hypothesis)."""
    if lhs == 0:
        return False, [("lhs", "zero")]
    ok, detail = True, []
    for k in (1 - P.S_MIN, 1 + P.S_MIN):
        excluded = abs(k * lhs - R) > P.tolerance(R, max(q_s, k * q_s))
        detail.append((f"k={k}", "contradicted" if excluded else "not_contradicted"))
        ok = ok and excluded
    for label, w in meanings if count is not None else ():
        k_alt = count * w / lhs
        verdict = "equivalent_here" if k_alt == 1 else "excluded_by_s_min" if abs(k_alt - 1) >= P.S_MIN else "not_discriminating"
        detail.append((f"alt:{label}", verdict))
        ok = ok and verdict != "not_discriminating"
    return ok, detail


def assess_pair(view: EvidenceView, context, *, plan: dict, plan_digest: str, resource_id: str, subject: SubjectRef,
                reference_source: str) -> CrossAssessment:
    binding = BINDING_OF_PROPERTY[subject.property]
    relation = P.RELATIONS[binding]
    nameplate = Fraction(plan["nameplate"]["value"])
    base = dict(relation_id=relation["relation_id"], relation_digest=P.relation_digest(binding), plan_digest=plan_digest,
                parameters_digest=P.DIGEST, resource_id=resource_id, reference_source=reference_source,
                evaluated_at=view.now, upto_seq=view.upto_seq)

    def unevaluable(codes, subj=None, ref=None, level=None, independence=(), cases=()) -> CrossAssessment:
        return CrossAssessment(**base, subject=subj, reference=ref, outcome=Outcome.UNEVALUABLE, codes=tuple(sorted(set(codes))),
                               level=level, corroborates=False, independence=tuple(independence), cases=tuple(cases))

    # ---------------------------------------------------------------- step 1: evaluability (E-1)
    subj, code = resolve_subject(view, resource_id, subject)
    if code is not None:
        return unevaluable([code], subj)
    codes: list[str] = []
    t_s = subj.observed_at
    raw = view.raw(subj.raw_seq)
    header = cw3_header(raw.body) if raw is not None else None
    device = header.device if header is not None else ""
    if header is not None and header.tb is not None and (header.tb - subj.received_at).total_seconds() > P.SUBJECT_CLOCK_OFFSET_S:
        codes.append("outside_applicability:clock_offset_bounds")                          # A-1
    t_r = next_minute(t_s)
    aligned = P.CONTAINMENT_MARGIN_S <= (t_r - t_s).total_seconds() <= P.REFERENCE_WINDOW_S - P.CONTAINMENT_MARGIN_S
    if not aligned:
        codes.append("not_aligned")                                                         # A-3
    states = view.of_source(resource_id, "state", subject.source_id)
    guard = [g for g in states if (g.raw_seq, g.interpretation_seq, g.observed_at) == (subj.raw_seq, subj.interpretation_seq, t_s)]
    if not guard:
        codes.append("input_missing")                                                       # A-7
    elif len({str(g.value) for g in guard}) > 1:
        codes.append("input_ambiguous")
    elif not _valid(guard[0]):
        codes.append("input_invalid")
    else:
        if guard[0].value not in P.GUARD_STATES:
            codes.append("outside_applicability:load_constancy")
        state = guard[0].value                                                              # A-8, for any valid guard
        instants = sorted({s.observed_at for s in states if s.observed_at is not None})
        before = [t for t in instants if t < t_s]
        after = [t for t in instants if t > t_s]
        for neighbour in ((before[-1] if before else None), (after[0] if after else None)):
            if neighbour is None:
                codes.append("steadiness_unverified")
            elif any(str(s.value) != str(state) for s in states if s.observed_at == neighbour):
                codes.append("outside_applicability:load_constancy")
    declaration = declaration_in_force(context, resource_id, subject.source_id, reference_source, view.upto_seq)
    calibration = view.approval_case_hashes() | _captured(context, declaration)

    def i11(ref: InputRef) -> None:
        if not view.approved(ref.mapping_id) or not _valid_at(view.proposal(ref.mapping_id), ref.observed_at):
            codes.append("approval_not_in_force")
        if not ref.interpretation_verified:
            codes.append("derivation_unverified")
        if ref.payload_sha256 in calibration:
            codes.append("calibration_sample")

    i11(subj)
    cand = None
    if aligned:                                                                             # A-4 with A-2
        found = _reading(view, resource_id, reference_source, t_r)
        if not found:
            off_grid = [r for r in view.of_source(resource_id, "meter_power_w", reference_source)
                        if r.observed_at is not None and t_r - MINUTE < r.observed_at < t_r and not _on_grid(r.observed_at)]
            codes.append("reference_off_grid" if off_grid else "input_missing")
        elif len(found) > 1:
            codes.append("input_ambiguous")
        elif not _valid(found[0]):
            codes.append("input_invalid")
        elif found[0].unit != "W":
            codes.append("unit_mismatch")
        else:
            cand = found[0]
            R = _watts(cand)
            if not _live(cand):                                                             # A-5
                codes.append("reference_not_live")
            run, end = 0, t_r                                                               # A-6
            while True:
                here = _reading(view, resource_id, reference_source, end)
                if not here or {_watts(r) for r in here} != {R}:                            # no reading, or another value
                    break
                run += 1
                if run >= P.FROZEN_RUN:                                                     # enough to decide
                    break
                end -= MINUTE
            if run >= P.FROZEN_RUN:
                codes.append("reference_not_live")
            for neighbour_end in (t_r - MINUTE, t_r + MINUTE):                              # A-9
                n = _reading(view, resource_id, reference_source, neighbour_end)
                if len(n) != 1 or not _live(n[0]) or _watts(n[0]) is None:
                    codes.append("steadiness_unverified")
                elif abs(_watts(n[0]) - R) > P.step_bound(R):
                    codes.append("outside_applicability:load_constancy")
            i11(cand)
    if codes:
        return unevaluable(codes, subj, cand)

    # ---------------------------------------------------------------- step 2: admissibility (I-1 to I-10, E-2)
    subject_mapping, reference_mapping = view.proposal(subj.mapping_id), view.proposal(cand.mapping_id)
    ref_raw = view.raw(cand.raw_seq)
    adapter = checked_adapter(dict(context.adapters), reference_mapping.adapter_ref, reference_mapping.adapter_sha256)
    ident = meter_identity(decode(adapter, ref_raw.body)) if adapter is not None and ref_raw is not None else None
    level, failing, verdicts = assess_independence(
        view, context, resource_id=resource_id, subject=subj, reference=cand, subject_mapping=subject_mapping,
        reference_mapping=reference_mapping, subject_device=device, reference_device=ident.dev if ident else None,
        t_s=t_s, t_r=t_r)
    case_labels = [(v.sha256, v.label()) for v in verdicts]
    if level != P.REQUIRED_INDEPENDENCE:
        return unevaluable(["reference_not_admissible", f"independence_{level}"] + [c for _, c in failing], subj, cand, level,
                           failing, case_labels)

    # ---------------------------------------------------------------- step 3: the relation (T-1)
    lhs = subj.value * nameplate / 100 if binding == "pct" else subj.value
    R = _watts(cand)
    q_s = _quantum(subject_mapping, resource_id, subject.property, nameplate)
    if q_s is None:
        return unevaluable(["unit_mismatch"], subj, cand, level, failing, case_labels)
    T = P.tolerance(R, q_s)
    gap = abs(lhs - R)
    numbers = dict(lhs=lhs, rhs=R, tolerance=T, margin=T - gap)
    if gap > T:
        return CrossAssessment(**base, subject=subj, reference=cand, outcome=Outcome.CONTRADICTED, codes=(), level=level,
                               corroborates=False, independence=(), cases=tuple(case_labels),
                               not_distinguished=tuple(relation["not_distinguished"]), **numbers)

    # ---------------------------------------------------------------- step 4: discrimination (D-0 to D-2)
    meanings = [(f"{w} W per count", Fraction(w)) for w in P.ALTERNATIVE_W_PER_COUNT]
    meanings.append(("1 % of the plan NP per count", nameplate / 100))
    for p in sorted(view.proposals_of(subject.source_id), key=lambda p: p.mapping_id):
        if p.mapping_id in view.approvals:                                  # approved at or before upto_seq
            for prop in PROPERTY_OF_BINDING.values():
                w = _quantum(p, resource_id, prop, nameplate)
                if w is not None:
                    meanings.append((f"revision {p.schema_version}/{p.revision} {prop}", w))
    count = subj.reported_value if isinstance(subj.reported_value, Fraction) else None
    discriminating, detail = discrimination(lhs, R, q_s, count, meanings)
    out_codes: list[str] = [] if discriminating else ["not_discriminating"]

    # ---------------------------------------------------------------- step 5: residuals (C-2)
    a_s, a_r = view.approvals.get(subj.mapping_id, {}), view.approvals.get(cand.mapping_id, {})
    if a_s.get("actor") is not None and a_s.get("actor") == a_r.get("actor"):
        out_codes.append("residual_occurred:same_actor")
    if binding == "pct":
        claims = [c for c in view.of_source(resource_id, "nameplate_input_w", subject.source_id)
                  if c.observed_at is not None and c.observed_at <= t_s]
        if claims:
            latest = max(claims, key=lambda c: (c.observed_at, c.received_at, c.raw_seq))
            value = latest.value if isinstance(latest.value, Fraction) else latest.reported_value
            if value != nameplate:
                out_codes.append("residual_occurred:nameplate_claim_differs")
    corroborates = not out_codes
    return CrossAssessment(**base, subject=subj, reference=cand, outcome=Outcome.CONSISTENT, codes=tuple(sorted(out_codes)),
                           level=level, corroborates=corroborates, discrimination=tuple(detail), cases=tuple(case_labels),
                           accepted_common_modes=tuple(m for m, _ in P.ACCEPTED_COMMON_MODES) if corroborates else (), **numbers)
