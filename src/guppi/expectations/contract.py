"""The expectation contract: what a declared expectation is, and what evaluating one may say.

Pure vocabulary and data, like the evidence contract (``guppi.kernel.contract``) it builds on.  No I/O, no SQLite, and no
knowledge of any source, domain or property name: an expectation names properties as data, and this module never does.

Two levels, kept apart on purpose (docs/experiments/02-expectation-contract.md, "Two levels, five words"):

* an **Outcome** is what one evaluation of one expectation found: CONSISTENT, CONTRADICTED or UNEVALUABLE;
* a **Standing** is what all assessments together say about one observation's interpretation: CONTRADICTED,
  UNCORROBORATED, UNEVALUABLE, or (reserved) CORROBORATED.

A sample can pass a check (CONSISTENT) while its meaning is still unconfirmed (UNCORROBORATED).  One status cannot hold both.

Detection is not diagnosis: an assessment has no cause field.  A CONTRADICTED outcome implicates every input and every
assumption, and lists the explanations the relation cannot tell apart.
"""
from __future__ import annotations

import enum
import hashlib
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from typing import Any

from guppi.kernel.contract import canon_json, to_us


# --------------------------------------------------------------------------- vocabulary

class Outcome(str, enum.Enum):
    """What one evaluation of one expectation found."""
    CONSISTENT = "consistent"          # inputs present, valid, aligned; the relation held within its tolerance (a necessary condition only)
    CONTRADICTED = "contradicted"      # inputs as above; the relation was violated: they cannot all be right under the assumptions
    UNEVALUABLE = "unevaluable"        # the relation could not be evaluated: neither a pass nor a failure; always carries a reason


class Standing(str, enum.Enum):
    """What all assessments together say about one observation's interpretation.  Derived on demand, never stored."""
    CONTRADICTED = "contradicted"      # some evaluable assessment including it was CONTRADICTED: an unresolved anomaly
    UNCORROBORATED = "uncorroborated"  # not contradicted; consistent with some check, but no check could corroborate it
    UNEVALUABLE = "unevaluable"        # no assessment including it could be evaluated
    CORROBORATED = "corroborated"      # reserved: a two-sided relation between independent sources agreed (B-F2-3); unreachable here


class Sidedness(str, enum.Enum):
    """Which violations a relation can detect."""
    UPPER_BOUND = "upper_bound"        # CONTRADICTED iff lhs > rhs + tolerance: blind to an lhs that is too low
    LOWER_BOUND = "lower_bound"        # CONTRADICTED iff lhs < rhs - tolerance: blind to an lhs that is too high
    TWO_SIDED = "two_sided"            # CONTRADICTED iff |lhs - rhs| > tolerance


class Alignment(str, enum.Enum):
    """Which observations may be evaluated together."""
    CO_SAMPLED = "co_sampled"          # same source, resource, raw payload and interpretation, identical event-time interval


class Independence(str, enum.Enum):
    """What agreement among the inputs can establish."""
    SAME_PAYLOAD = "same_payload"      # one payload of one source: internal consistency only, never corroboration


class Why(str, enum.Enum):
    """Stable reason codes of the expectation layer.  The kernel's own codes (``guppi.kernel.Reason``) are kept as they are."""
    # -- why an assessment is UNEVALUABLE
    INPUT_MISSING = "input_missing"                  # no observation of a required property overlaps the subject's event time
    INPUT_NOT_CO_SAMPLED = "input_not_co_sampled"    # some overlap the subject's event time or share its payload; none is the same sample
    INPUT_INVALID = "input_invalid"                  # the subject or a co-sampled input is stored invalid by the kernel
    INPUT_AMBIGUOUS = "input_ambiguous"              # more than one co-sampled candidate for one input
    UNIT_MISMATCH = "unit_mismatch"                  # an input is not in the unit the declaration requires
    CONTEXT_MISSING = "context_missing"              # a declared context parameter was not supplied for this resource
    CONTEXT_INVALID = "context_invalid"              # supplied, but not an exact number inside the range the declaration allows
    # -- uncertainty carried by an evaluable assessment
    INTERNAL_CONSISTENCY_ONLY = "internal_consistency_only"   # the inputs share one payload: a common-mode failure can pass unseen
    ONE_SIDED = "one_sided"                          # a pass says nothing about errors on the side the relation cannot see
    CONTEXT_ASSUMED = "context_assumed"              # a declared parameter, not evidence, entered the relation


UNEVALUABLE_REASONS = frozenset({Why.INPUT_MISSING, Why.INPUT_NOT_CO_SAMPLED, Why.INPUT_INVALID, Why.INPUT_AMBIGUOUS,
                                 Why.UNIT_MISMATCH, Why.CONTEXT_MISSING, Why.CONTEXT_INVALID})


def _bound(value: object) -> bool:
    """A declared range bound: None (unbounded) or an exact, finite number (an ``int`` other than ``bool``, a ``Fraction``, or a
    finite ``Decimal``).  A float (NaN and +/-inf included), ``bool``, string or bytes bound is refused: NaN compares False with
    everything, so it would silently lift the bound, and a string would crash the comparison."""
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, Fraction)):
        return True
    return type(value).__module__ == "decimal" and type(value).__name__ == "Decimal" and value.is_finite()


# --------------------------------------------------------------------------- declarations

@dataclass(frozen=True)
class ObservedInput:
    """A name in the relation, bound to a property of the assessed resource and the unit it must be in."""
    name: str
    property: str
    unit: str


@dataclass(frozen=True)
class ContextInput:
    """A declared parameter of the assessed resource (a value supplied with the evaluation, not evidence).  A supplied value
    must be an exact number (``int`` or ``Fraction``) within [minimum, maximum] (inclusive; None: unbounded on that side)."""
    name: str
    unit: str
    description: str
    minimum: Fraction | None = None
    maximum: Fraction | None = None

    def __post_init__(self) -> None:
        if not _bound(self.minimum) or not _bound(self.maximum):
            raise ValueError("context minimum and maximum must be None or an exact finite number")


@dataclass(frozen=True)
class Term:
    """``coefficient`` times the product of the named inputs (an empty product is 1)."""
    coefficient: Fraction
    factors: tuple[str, ...] = ()


@dataclass(frozen=True)
class Assumption:
    code: str
    statement: str


@dataclass(frozen=True)
class Expectation:
    """A falsifiable, versioned claim about co-sampled observations of one resource: ``lhs`` compared with ``rhs``.

    A changed relation, tolerance, assumption or binding is a new ``version``, never an edit; ``digest`` makes that checkable.
    """
    expectation_id: str
    version: int
    statement: str
    subject: str                              # the observed input whose interpretation each assessment is about
    inputs: tuple[ObservedInput, ...]
    context: tuple[ContextInput, ...]
    lhs: tuple[Term, ...]
    rhs: tuple[Term, ...]
    unit: str                                 # the unit lhs and rhs are compared in
    sidedness: Sidedness
    tolerance: Fraction                       # in ``unit``; never negative
    tolerance_rationale: str
    assumptions: tuple[Assumption, ...]
    applicability: str
    not_distinguished: tuple[str, ...]        # the explanations a CONTRADICTED outcome cannot tell apart
    alignment: Alignment = Alignment.CO_SAMPLED
    independence: Independence = Independence.SAME_PAYLOAD

    def __post_init__(self) -> None:
        names = [i.name for i in self.inputs] + [c.name for c in self.context]
        if len(set(names)) != len(names):
            raise ValueError("input and context names must be distinct")
        if len({i.property for i in self.inputs}) != len(self.inputs):
            raise ValueError("each observed input must bind a different property")
        if not all(isinstance(t.coefficient, Fraction) for t in (*self.lhs, *self.rhs)):
            raise ValueError("term coefficients must be exact Fractions")
        if self.subject not in {i.name for i in self.inputs}:
            raise ValueError("the subject must be one of the observed inputs")
        used = {f for term in (*self.lhs, *self.rhs) for f in term.factors}
        if used != set(names):
            raise ValueError(f"every input must be used by the relation, and only declared inputs: {sorted(used ^ set(names))}")
        if not (isinstance(self.sidedness, Sidedness) and isinstance(self.alignment, Alignment)
                and isinstance(self.independence, Independence)):
            raise ValueError("sidedness, alignment and independence must be members of their declared vocabularies")
        if not isinstance(self.tolerance, Fraction) or self.tolerance < 0:
            raise ValueError("tolerance must be a non-negative Fraction")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise ValueError("versions start at 1 and must be integers")

    def record(self) -> dict:
        """The canonical, JSON-ready declaration."""
        term = lambda t: [str(t.coefficient), list(t.factors)]                     # noqa: E731
        return {
            "expectation_id": self.expectation_id, "version": self.version, "statement": self.statement, "subject": self.subject,
            "inputs": [[i.name, i.property, i.unit] for i in self.inputs],
            "context": [[c.name, c.unit, c.description, None if c.minimum is None else str(c.minimum),
                         None if c.maximum is None else str(c.maximum)] for c in self.context],
            "lhs": [term(t) for t in self.lhs], "rhs": [term(t) for t in self.rhs], "unit": self.unit,
            "sidedness": self.sidedness.value, "tolerance": str(self.tolerance), "tolerance_rationale": self.tolerance_rationale,
            "assumptions": [[a.code, a.statement] for a in self.assumptions], "applicability": self.applicability,
            "not_distinguished": list(self.not_distinguished), "alignment": self.alignment.value,
            "independence": self.independence.value,
        }

    @property
    def digest(self) -> str:
        return hashlib.sha256(canon_json(self.record())).hexdigest()

    @property
    def can_corroborate(self) -> bool:
        """Only a two-sided relation between independent sources could corroborate.  No independence other than
        SAME_PAYLOAD exists in this slice, so this is False for every expectation that can be declared."""
        return self.sidedness is Sidedness.TWO_SIDED and self.independence is not Independence.SAME_PAYLOAD


@dataclass(frozen=True)
class ContextValue:
    """A declared parameter for one resource, with where it came from."""
    value: Fraction
    unit: str
    provenance: str


# --------------------------------------------------------------------------- assessments

@dataclass(frozen=True)
class InputRef:
    """One observation an assessment used (or found unusable), with the provenance needed to find and re-check it.

    ``obs_id`` is a session-local handle into the kernel's derived tables.  The stable reference is the ledger-anchored
    rest: raw payload (seq and sha256), interpretation seq, mapping, resource, property, event-time interval and ``ordinal``
    (the claim's position among that interpretation's observations of the same property, in derivation order).
    """
    name: str
    obs_id: int
    ordinal: int
    raw_seq: int
    payload_sha256: str
    interpretation_seq: int
    interpretation_verified: bool
    mapping_id: int
    mapping_revision: int | None
    adapter_sha256: str | None
    source_id: str
    resource_id: str
    property: str
    value: Any                                # the mapping's interpretation when valid; as reported when invalid
    unit: str | None
    reported_value: Any
    reported_unit: str | None
    time_basis: str
    observed_at: datetime | None              # the instant the source claimed, if any
    observed_at_raw: str | None               # the source's own statement of the time, as reported
    observed_earliest: datetime | None        # admissible event-time bounds (None earliest: unbounded)
    observed_latest: datetime | None
    received_at: datetime
    quality: str
    reasons: tuple[str, ...]                  # the kernel's reason codes, as stored
    uncertainties: tuple[str, ...]            # the kernel's uncertainty codes, as stored

    def record(self, *, session: bool = True) -> dict:
        t = lambda d: None if d is None else to_us(d)                               # noqa: E731
        v = lambda x: str(x) if isinstance(x, Fraction) else x                      # noqa: E731
        out = {
            "name": self.name, "ordinal": self.ordinal, "raw_seq": self.raw_seq, "payload_sha256": self.payload_sha256,
            "interpretation_seq": self.interpretation_seq, "interpretation_verified": self.interpretation_verified,
            "mapping_id": self.mapping_id, "mapping_revision": self.mapping_revision, "adapter_sha256": self.adapter_sha256,
            "source_id": self.source_id, "resource_id": self.resource_id, "property": self.property,
            "value": v(self.value), "unit": self.unit, "reported_value": v(self.reported_value), "reported_unit": self.reported_unit,
            "time_basis": self.time_basis, "observed_at_us": t(self.observed_at), "observed_at_raw": self.observed_at_raw,
            "observed_earliest_us": t(self.observed_earliest),
            "observed_latest_us": t(self.observed_latest), "received_at_us": t(self.received_at), "quality": self.quality,
            "reasons": list(self.reasons), "uncertainties": list(self.uncertainties),
        }
        if session:
            out["obs_id"] = self.obs_id
        return out


@dataclass(frozen=True)
class Assessment:
    """A deviation (consistency) assessment: whether a declared relation held among specific observations.

    Never a causal hypothesis.  Derived on demand from the ledger and the declaration, like a projection; never authoritative.
    """
    expectation_id: str
    expectation_version: int
    expectation_digest: str
    resource_id: str
    subject: InputRef
    outcome: Outcome
    inputs: tuple[InputRef, ...]                          # every observation gathered (co-sampled), the subject first
    context: tuple[tuple[str, ContextValue], ...]
    lhs: Fraction | None
    rhs: Fraction | None
    tolerance: Fraction
    margin: Fraction | None                               # how far inside (>= 0) or outside (< 0) the declared bound
    unit: str
    unevaluable: tuple[tuple[str, Why, str], ...]         # (input name, reason, detail), UNEVALUABLE only
    uncertainties: tuple[str, ...]                        # kernel codes of the inputs, and expectation-layer codes (``Why``)
    assumptions: tuple[str, ...]                          # the codes relied on
    not_distinguished: tuple[str, ...]                    # CONTRADICTED only: the explanations this detection cannot tell apart
    corroborates: bool                                    # CONSISTENT and the expectation can corroborate; never true in this slice
    evaluated_at: datetime
    upto_seq: int
    kind: str = "deviation"                               # the research report's assessment kinds: never "causal_hypothesis" here

    def record(self, *, session: bool = True) -> dict:
        n = lambda x: None if x is None else str(x)                                 # noqa: E731
        return {
            "kind": self.kind, "expectation_id": self.expectation_id, "expectation_version": self.expectation_version,
            "expectation_digest": self.expectation_digest, "resource_id": self.resource_id,
            "subject": self.subject.name, "outcome": self.outcome.value, "inputs": [i.record(session=session) for i in self.inputs],
            "context": [[name, str(c.value), c.unit, c.provenance] for name, c in self.context],
            "lhs": n(self.lhs), "rhs": n(self.rhs), "tolerance": str(self.tolerance), "margin": n(self.margin), "unit": self.unit,
            "unevaluable": [[name, why.value, detail] for name, why, detail in self.unevaluable],
            "uncertainties": list(self.uncertainties), "assumptions": list(self.assumptions),
            "not_distinguished": list(self.not_distinguished), "corroborates": self.corroborates,
            "evaluated_at_us": to_us(self.evaluated_at), "upto_seq": self.upto_seq,
        }

    @property
    def assessment_id(self) -> str:
        """sha256 of the canonical record without session-local handles.  Equal for an equal ledger, declaration, context,
        evaluation time, ``upto_seq`` and verification state (an input re-derived by this process and one restored unverified
        are different epistemic states, so they give different ids)."""
        return hashlib.sha256(canon_json(self.record(session=False))).hexdigest()

    def implicates(self) -> tuple[InputRef, ...]:
        """Every observation the outcome is about: all inputs gathered, the subject included."""
        return self.inputs


def observation_key(ref: InputRef) -> tuple:
    """A ledger-anchored identity for one observation (stable across reopen and rebuild, unlike ``obs_id``)."""
    t = lambda d: None if d is None else to_us(d)                                   # noqa: E731
    return (ref.raw_seq, ref.interpretation_seq, ref.resource_id, ref.property, ref.ordinal, t(ref.observed_at),
            t(ref.observed_earliest), t(ref.observed_latest))


def standing(key: tuple, assessments: Any) -> Standing:
    """What the given assessments together say about the observation with ``observation_key`` == ``key``.

    CONTRADICTED beats everything; CORROBORATED needs a corroborating CONSISTENT outcome whose *subject* is this observation
    (impossible in this slice; a corroborating relation corroborates its subject sample only, never its other inputs);
    a CONSISTENT outcome alone leaves the interpretation UNCORROBORATED; with no evaluable assessment it is UNEVALUABLE.
    """
    involved = [a for a in assessments if any(observation_key(r) == key for r in a.implicates())]
    if any(a.outcome is Outcome.CONTRADICTED for a in involved):
        return Standing.CONTRADICTED
    if any(a.outcome is Outcome.CONSISTENT and a.corroborates and observation_key(a.subject) == key for a in involved):
        return Standing.CORROBORATED
    if any(a.outcome is Outcome.CONSISTENT for a in involved):
        return Standing.UNCORROBORATED
    return Standing.UNEVALUABLE
