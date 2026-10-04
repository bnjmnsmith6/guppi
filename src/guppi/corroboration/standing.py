"""Standing, from one function only (specification section 11, C-3 and C-4).

``standing_at`` evaluates a registered plan itself, at one ``upto_seq`` and one ``now``, with the plan's one nameplate: every
B-F2-1 binding it lists and every reference source it names.  No mixed horizon, mixed context or omitted entry can occur.
It refuses a plan that is not in force or could have been fitted to the readings.  Nothing here reaches B-F2-5: the
eligibility gate never imports this package and never sees its output (C-5).
"""
from __future__ import annotations

from datetime import datetime
from fractions import Fraction

from guppi.domains.electrical import BINDINGS
from guppi.expectations import ContextValue, Outcome, Standing, evaluate, observation_key
from guppi.kernel import EvidenceKernel

from . import parameters as P
from .contract import EvaluationContext, StandingResult, SubjectRef
from .engine import BINDING_OF_PROPERTY, assess_pair, resolve_subject
from .evidence import EvidenceView
from .independence import digest_matches

B_F2_1 = {x.digest: x for x in BINDINGS}


def _plan_problem(plan: dict, resource_id: str, subject: SubjectRef) -> str | None:
    try:
        nameplate = Fraction(plan["nameplate"]["value"])
        ok = (plan.get("format") == "guppi.bf23.plan/1" and plan.get("resource_id") == resource_id
              and plan.get("parameters") == P.DIGEST and plan.get("subject_source") == subject.source_id
              and set(plan["b_f2_3"]) <= {P.relation_digest(b) for b in P.RELATIONS}
              and set(plan["b_f2_1"]) <= set(B_F2_1)
              and P.NAMEPLATE_RANGE_W[0] <= nameplate <= P.NAMEPLATE_RANGE_W[1]
              and plan["nameplate"].get("unit") == "W" and isinstance(plan.get("references"), list)
              and all(isinstance(r, str) for r in plan["references"]))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return "plan_invalid"
    if not ok:
        return "plan_invalid"
    binding = BINDING_OF_PROPERTY.get(subject.property)
    if binding is None or P.relation_digest(binding) not in plan["b_f2_3"]:
        return "plan_invalid"
    return None


def standing_at(kernel: EvidenceKernel, resource_id: str, subject: SubjectRef, *, now: datetime, upto_seq: int, plan: str,
                context: EvaluationContext, reference_source: str | None = None) -> StandingResult:
    """The subject sample's Standing under a registered plan (digest ``plan``), with every assessment it rests on."""
    view = EvidenceView(kernel, upto_seq=upto_seq, now=now)
    registered = context.plans.get(plan)
    if registered is None or registered[1] > view.upto_seq or not digest_matches(plan, registered[0]):
        return StandingResult(None, "plan_not_registered")                 # not registered, or not the content registered
    the_plan, at_seq = registered
    if not isinstance(the_plan, dict):
        return StandingResult(None, "plan_invalid")
    rivals = [(seq, i) for i, (d, (p, seq)) in enumerate(context.plans.items())
              if seq <= view.upto_seq and isinstance(p, dict) and digest_matches(d, p)
              and p.get("resource_id") == the_plan.get("resource_id") and p.get("subject_source") == the_plan.get("subject_source")]
    mine = next(i for i, d in enumerate(context.plans) if d == plan)
    if max(rivals) != (at_seq, mine):
        return StandingResult(None, "plan_superseded")
    readings = [r for r in view.observations(resource_id, "meter_power_w") if r.raw_seq <= at_seq]
    if readings:
        return StandingResult(None, "plan_after_reading")
    problem = _plan_problem(the_plan, resource_id, subject)
    if problem is not None:
        return StandingResult(None, problem)
    if reference_source is not None and reference_source not in the_plan["references"]:
        return StandingResult(None, "reference_not_in_plan")
    latest = view.latest_receipt()
    if latest is not None and now < latest:
        return StandingResult(None, "now_before_horizon")

    cross = tuple(assess_pair(view, context, plan=the_plan, plan_digest=plan, resource_id=resource_id, subject=subject,
                              reference_source=ref) for ref in sorted(the_plan["references"]))
    nameplate = ContextValue(Fraction(the_plan["nameplate"]["value"]), "W", the_plan["nameplate"].get("provenance", ""))
    b_f2_1 = []
    for digest in sorted(the_plan["b_f2_1"]):
        x = B_F2_1[digest]
        context_values = {"nameplate_w": nameplate} if any(c.name == "nameplate_w" for c in x.context) else {}
        b_f2_1.extend(evaluate(kernel, x, resource_id=resource_id, now=now, context=context_values, upto_seq=view.upto_seq))
    subj, _ = resolve_subject(view, resource_id, subject)
    if subj is None:
        return StandingResult(Standing.UNEVALUABLE, None, cross, tuple(b_f2_1), None)
    key = observation_key(subj)
    involved_1 = [a for a in b_f2_1 if any(observation_key(r) == key for r in a.implicates())]
    involved_3 = [a for a in cross if a.admissible and any(observation_key(r) == key for r in a.implicates())]
    if any(a.outcome is Outcome.CONTRADICTED for a in involved_1 + involved_3):
        standing = Standing.CONTRADICTED
    elif any(a.corroborates and a.subject is not None and observation_key(a.subject) == key for a in involved_3):
        standing = Standing.CORROBORATED
    elif any(a.outcome is Outcome.CONSISTENT for a in involved_1 + involved_3):
        standing = Standing.UNCORROBORATED
    else:
        standing = Standing.UNEVALUABLE
    return StandingResult(standing, None, cross, tuple(b_f2_1), subj)
