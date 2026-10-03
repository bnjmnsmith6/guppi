"""The evidence contract: the envelope every source speaks and every consumer reads.

Pure vocabulary and data.  No I/O, no SQLite, and no knowledge of any particular source.
Everything a *new* source needs to say about itself must be expressible with the types in
this module; if it is not, that is a finding about the contract, not a reason to special-case.

Conventions
-----------
* Times are timezone-aware ``datetime`` at the API and integer UTC microseconds in storage
  (ISO-8601 text sorts wrongly across fractional seconds).
* Numeric values are exact ``fractions.Fraction``.  Floats never enter the evidence store
  because conversion arithmetic must not move a value across a tolerance boundary.
* Every enum value is a stable string so stored rows and reports stay readable.
"""
from __future__ import annotations

import enum
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
from typing import Any, Mapping, Protocol, Sequence

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_ONE_US = timedelta(microseconds=1)


def to_us(dt: datetime) -> int:
    """Aware datetime -> integer UTC microseconds (exact; no float arithmetic)."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("naive datetime has no defined instant")
    return (dt - EPOCH) // _ONE_US


def from_us(us: int) -> datetime:
    return EPOCH + timedelta(microseconds=us)


# --------------------------------------------------------------------------- vocabulary

class Status(str, enum.Enum):
    """What the kernel is willing to say about one (resource, property).

    Missing, false, stale and unknown are different states and must never be conflated.
    """
    KNOWN = "known"          # fresh evidence agrees
    ESTIMATED = "estimated"  # fresh evidence agrees, but every supporting claim is declared an estimate
    STALE = "stale"          # valid evidence exists but every claim has outlived its validity
    DISPUTED = "disputed"    # fresh claims contradict each other; no winner is chosen
    INVALID = "invalid"      # evidence arrived, but none of it is admissible
    UNKNOWN = "unknown"      # nothing admissible has ever been observed


class TimeBasis(str, enum.Enum):
    """How an observation's *event* time is known.  Ingestion (receipt) time is always known and is a different thing."""
    DEVICE_CLOCK = "device_clock"          # the source stated an instant on its own clock
    RECEIPT_BOUNDED = "receipt_bounded"    # the source could only say how long before receipt; GUPPI bounds it with its own receipt clock
    NONE = "none"                          # no usable event time (the observation is invalid)


class Quality(str, enum.Enum):
    VALID = "valid"
    INVALID = "invalid"


class Disposition(str, enum.Enum):
    INTERPRETED = "interpreted"
    QUARANTINED = "quarantined"


class Basis(str, enum.Enum):
    MEASURED = "measured"
    ESTIMATED = "estimated"


class ValueType(str, enum.Enum):
    NUMBER = "number"
    BOOLEAN = "boolean"
    ENUM = "enum"


class Reason(str, enum.Enum):
    """Stable reason codes.  A refusal or exclusion always carries one; none is ever silent."""
    # -- payload-level: why a payload was quarantined (zero observations are created)
    UNREGISTERED_SOURCE = "unregistered_source"
    NO_APPROVED_MAPPING = "no_approved_mapping"
    ADAPTER_UNAVAILABLE = "adapter_unavailable"
    ADAPTER_CODE_CHANGED = "adapter_code_changed"
    SCHEMA_VERSION_UNKNOWN = "schema_version_unknown"
    ADAPTER_ERROR = "adapter_error"
    OUTSIDE_MAPPING_VALIDITY = "outside_mapping_validity"   # a mapping for this version exists, but not for when the payload was received
    UNINTERPRETED = "uninterpreted"          # raw is safe in the ledger; derivation has not (yet) run
    # -- claim-level: why a single observation was stored as invalid
    TARGET_NOT_AUTHORIZED = "target_not_authorized"
    MISSING_TIMESTAMP = "missing_timestamp"
    TIMESTAMP_NAIVE = "timestamp_naive"
    TIMESTAMP_AHEAD_OF_RECEIPT = "timestamp_ahead_of_receipt"
    UNIT_NOT_ACCEPTED = "unit_not_accepted"
    VALUE_TYPE_MISMATCH = "value_type_mismatch"
    VALUE_NOT_FINITE = "value_not_finite"
    VALUE_OUT_OF_RANGE = "value_out_of_range"
    ENUM_NOT_ALLOWED = "enum_not_allowed"
    CODE_NOT_IN_TABLE = "code_not_in_table"              # a device code the mapping's (versioned) code table does not define
    # -- projection-level: why an observation sits in the "excluded" bucket, or a note on the result
    SUPERSEDED = "superseded"
    SUPERSEDED_INTERPRETATION = "superseded_interpretation"
    DUPLICATE = "duplicate"
    MAPPING_REVOKED = "mapping_revoked"
    OBSERVED_AFTER_NOW = "observed_after_now"
    TTL_EXPIRED = "ttl_expired"
    LATEST_INVALID = "latest_invalid"
    INVALID = "invalid"
    UNDECLARED_TARGET = "undeclared_target"
    QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE = "quarantined_payloads_from_mapped_source"
    FRESHNESS_UNCERTAIN = "freshness_uncertain"          # also an exclusion: might still be within its validity window, might not
    # -- uncertainty: carried in StateProjection.uncertainties when an answer rests on something not fully established
    EVENT_TIME_BOUNDED = "event_time_bounded"            # the event time is an interval derived from receipt, not an instant
    ORDER_UNCERTAIN = "order_uncertain"                  # which of a source's disagreeing reports is newest cannot be established
    MEANING_UNCORROBORATED = "meaning_uncorroborated"    # the source reported it; nothing independent confirms what it physically means
    DERIVATION_UNVERIFIED = "derivation_unverified"      # restored from a ledger record this process has not re-derived from the evidence
    VALUE_NOT_VALIDATED = "value_not_validated"          # a boolean or enum value the approval's independent evidence never exercised


class GovernanceError(Exception):
    """A registration / approval / revocation request was refused."""


class ConformanceFailure(GovernanceError):
    """A mapping did not reproduce independently known values."""

    def __init__(self, failures: Sequence[str]):
        super().__init__("; ".join(failures) or "conformance failed")
        self.failures = tuple(failures)


# --------------------------------------------------------------------------- the envelope

@dataclass(frozen=True)
class Claim:
    """What a source asserts, in kernel vocabulary, before the kernel has judged it.

    An adapter produces claims; it never decides whether they are trustworthy.
    """
    resource_id: str
    property: str
    value: Any
    unit: str | None = None
    observed_at: datetime | None = None      # timezone-aware instant on the source's clock, or None when it has none
    observed_at_raw: str | None = None       # the time exactly as the source wrote it, for audit
    # A source without a usable clock may say only "this happened at least this long before you received it" (e.g. a sample's
    # age within a batch).  The kernel then bounds the event time with its own receipt clock; it never turns that into an instant.
    # At most one of observed_at / before_receipt may be given.
    before_receipt: timedelta | None = None


@dataclass(frozen=True)
class ParsedPayload:
    claims: Sequence[Claim]
    unmapped: Mapping[str, Any] = field(default_factory=dict)   # fields seen but not mapped; preserved, never promoted


class Adapter(Protocol):
    """Operator-installed code that knows one source's wire format.

    The kernel never imports an adapter; it is injected at runtime and pinned, when its mapping is proposed, by a fingerprint of
    its class, its source and its configuration.  It must not change its own state: its configuration is part of its identity.
    """

    def declared_version(self, payload: bytes) -> str | None:
        """Pure probe: the schema/firmware version the payload says it is, or None."""

    def parse(self, payload: bytes) -> ParsedPayload:
        """Wire bytes -> claims.  Must not make trust decisions."""


def _frac(x: Any, what: str) -> Fraction:
    try:
        return x if isinstance(x, Fraction) else Fraction(x)
    except (ValueError, TypeError, ZeroDivisionError) as exc:
        raise ValueError(f"{what}: not an exact number: {x!r}") from exc


@dataclass(frozen=True)
class PropertySpec:
    """The domain's definition of one property of one resource (what 'temperature' means here)."""
    value_type: ValueType
    canonical_unit: str | None = None
    lo: Fraction | None = None               # inclusive physical/logical bounds in canonical units
    hi: Fraction | None = None
    enum_values: tuple[str, ...] = ()
    tolerance: Fraction = Fraction(0)        # two numeric claims "agree" iff max - min <= tolerance
    max_ttl_seconds: int = 300               # evidence older than this is stale; a mapping may only shorten it
    # Enum meanings that can influence a consequential decision: approving a mapping for this property needs independent
    # evidence for each of them that the mapping can produce.  None (the default) means every meaning does.  Both states of a
    # boolean always do.  A meaning outside this set that the evidence never exercised is accepted but stays VALUE_NOT_VALIDATED.
    consequential_values: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "value_type", ValueType(self.value_type))
        for name in ("lo", "hi"):
            v = getattr(self, name)
            if v is not None:
                object.__setattr__(self, name, _frac(v, name))
        object.__setattr__(self, "tolerance", _frac(self.tolerance, "tolerance"))
        object.__setattr__(self, "enum_values", tuple(self.enum_values))
        if self.tolerance < 0:
            raise ValueError("tolerance must be >= 0")
        if not isinstance(self.max_ttl_seconds, int) or isinstance(self.max_ttl_seconds, bool) or self.max_ttl_seconds <= 0:
            raise ValueError("max_ttl_seconds must be a positive int")
        if self.lo is not None and self.hi is not None and self.lo > self.hi:
            raise ValueError("lo > hi")
        if self.value_type is ValueType.ENUM and not self.enum_values:
            raise ValueError("enum property needs enum_values")
        if self.value_type is not ValueType.NUMBER and (self.canonical_unit is not None or self.lo is not None or self.hi is not None):
            raise ValueError("only number properties carry a unit or bounds")
        if self.value_type is not ValueType.ENUM and self.enum_values:
            raise ValueError("only enum properties carry enum_values")
        if self.consequential_values is not None:
            object.__setattr__(self, "consequential_values", tuple(self.consequential_values))
            if self.value_type is not ValueType.ENUM:
                raise ValueError("only enum properties carry consequential_values (both boolean states always are)")
            if not set(self.consequential_values) <= set(self.enum_values):
                raise ValueError("consequential_values must be enum values")

    def consequential(self) -> frozenset:
        """The values whose meaning approval must establish with independent evidence."""
        if self.value_type is ValueType.BOOLEAN:
            return frozenset({True, False})
        if self.value_type is ValueType.ENUM:
            return frozenset(self.enum_values if self.consequential_values is None else self.consequential_values)
        return frozenset()


@dataclass(frozen=True)
class ResourceSpec:
    """A thing in the household whose identity must survive renames and adapter swaps."""
    resource_id: str
    resource_type: str
    display_name: str
    properties: Mapping[str, PropertySpec]

    def __post_init__(self) -> None:
        if not self.resource_id or not self.resource_type:
            raise ValueError("resource_id and resource_type are required")
        if not self.properties:
            raise ValueError("a resource declares at least one property")


@dataclass(frozen=True)
class TargetSpec:
    """How one source may write one (resource, property): accepted units and conversions, TTL, basis."""
    accepted_units: Mapping[str, tuple[Fraction, Fraction]] = field(default_factory=dict)   # unit -> (scale, offset); canonical = scale*x + offset; "" = unitless
    ttl_seconds: int | None = None
    basis: Basis = Basis.MEASURED
    # The operator's declaration that this field's meaning is not independently checked while the source runs (e.g. it has
    # changed silently before).  Its observations are stored as the source reported them, marked MEANING_UNCORROBORATED,
    # and never make an answer actionable unless an agreeing source without this mark supports the same answer.
    requires_corroboration: bool = False
    # For an enum target whose source reports finite, documented device codes: wire code (as text) -> enum label.  Decoding is
    # then reviewable, versioned data in the mapping (like a unit conversion), each code is validated on its own, and a code the
    # table does not define is stored as invalid (CODE_NOT_IN_TABLE) rather than guessed.
    codes: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "basis", Basis(self.basis))
        units = {}
        for unit, pair in dict(self.accepted_units).items():
            scale, offset = pair
            scale, offset = _frac(scale, "scale"), _frac(offset, "offset")
            if scale == 0:
                raise ValueError(f"unit {unit!r}: scale must be non-zero")
            units[unit] = (scale, offset)
        object.__setattr__(self, "accepted_units", units)
        if self.ttl_seconds is not None and (not isinstance(self.ttl_seconds, int) or isinstance(self.ttl_seconds, bool) or self.ttl_seconds <= 0):
            raise ValueError("ttl_seconds must be a positive int or None")
        if not isinstance(self.requires_corroboration, bool):
            raise ValueError("requires_corroboration must be a bool")
        codes = dict(self.codes)
        if not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in codes.items()):
            raise ValueError("codes maps non-empty code text to a non-empty label")
        object.__setattr__(self, "codes", codes)


@dataclass(frozen=True)
class SourceMapping:
    """The meaning of one source at one schema version, expressed purely as data.

    ``targets`` is an allow-list: a claim about anything else is stored as invalid
    (``TARGET_NOT_AUTHORIZED``), so a mapping can never widen its own authority.
    """
    source_id: str
    schema_version: str
    adapter_ref: str
    targets: Mapping[tuple[str, str], TargetSpec]
    # Longest the source can take to deliver a payload after assembling it.  Only with this declared can a receipt-bounded
    # event time have a lower bound; without it the earliest possible time is unknown, so such evidence is never certainly fresh.
    max_delivery_delay_seconds: int | None = None
    # Which revision of GUPPI's understanding of this schema version this is.  The source's own version marker says nothing
    # about whether a field's meaning changed (finding F2), so meaning is versioned separately, by the operator.
    revision: int = 1
    # The receipt-time period [valid_from, valid_until) this meaning is asserted for, on GUPPI's own clock (None: open).
    # Lets an operator who has *found* a change of meaning split the history; it detects nothing by itself.
    valid_from: datetime | None = None
    valid_until: datetime | None = None

    def __post_init__(self) -> None:
        if not (self.source_id and self.schema_version and self.adapter_ref):
            raise ValueError("source_id, schema_version and adapter_ref are required")
        if not self.targets:
            raise ValueError("a mapping must target at least one (resource, property)")
        d = self.max_delivery_delay_seconds
        if d is not None and (not isinstance(d, int) or isinstance(d, bool) or d < 0):
            raise ValueError("max_delivery_delay_seconds must be a non-negative int or None")
        if not isinstance(self.revision, int) or isinstance(self.revision, bool) or self.revision < 1:
            raise ValueError("revision must be a positive int")
        for bound in (self.valid_from, self.valid_until):
            if bound is not None and (not isinstance(bound, datetime) or bound.utcoffset() is None):
                raise ValueError("validity bounds must be timezone-aware datetimes or None")
        if self.valid_from is not None and self.valid_until is not None and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")

    def valid_at(self, received_us: int) -> bool:
        return ((self.valid_from is None or to_us(self.valid_from) <= received_us)
                and (self.valid_until is None or received_us < to_us(self.valid_until)))

    def overlaps(self, other: "SourceMapping") -> bool:
        lo = max(-1 << 62 if m.valid_from is None else to_us(m.valid_from) for m in (self, other))
        hi = min(1 << 62 if m.valid_until is None else to_us(m.valid_until) for m in (self, other))
        return lo < hi


@dataclass(frozen=True)
class ExpectedObservation:
    resource_id: str
    property: str
    value: Any                   # canonical value: Fraction | bool | str
    observed_at: datetime | None           # the instant, for a source with a clock
    before_receipt: timedelta | None = None  # or, for a source without one, how long before receipt


@dataclass(frozen=True)
class ConformanceCase:
    """A payload whose true meaning is independently known (e.g. confirmed by a reference instrument)."""
    payload: bytes
    received_at: datetime
    expect: tuple[ExpectedObservation, ...]
    provenance: str = ""         # where the independent values came from (instrument, person, record); required to approve


# --------------------------------------------------------------------------- results

@dataclass(frozen=True)
class StateProjection:
    """A derived, replaceable answer.  Every observation it considered is in exactly one bucket."""
    resource_id: str
    property: str
    status: Status
    estimate: Any                             # Fraction | bool | str | None; presentational only
    unit: str | None
    value_range: tuple[Fraction, Fraction] | None
    agreeing_sources: int
    supporting: tuple[int, ...]               # observation ids
    conflicting: tuple[int, ...]
    excluded: tuple[tuple[int, Reason], ...]
    last_observed: tuple[Any, datetime, Fraction] | None    # (value, latest possible event time, minimum age in s) - STALE only
    reasons: tuple[Reason, ...]
    quarantined_raw_seqs: tuple[int, ...]
    now: datetime
    upto_seq: int
    uncertainties: tuple[Reason, ...] = ()
    observed_window: tuple[datetime | None, datetime] | None = None   # (earliest, latest) possible event time of the evidence relied on
    actionable: bool = False     # KNOWN and free of any uncertainty that blocks action; necessary (not sufficient) for later authorisation

    def bucket_ids(self) -> list[int]:
        return sorted([*self.supporting, *self.conflicting, *(i for i, _ in self.excluded)])


@dataclass(frozen=True)
class IngestReceipt:
    raw_seq: int
    disposition: Disposition | None          # None only if derivation did not run
    reasons: tuple[Reason, ...]
    observation_ids: tuple[int, ...]


@dataclass(frozen=True)
class QuarantineEntry:
    raw_seq: int
    source_id: str
    received_at: datetime
    reasons: tuple[Reason, ...]
    payload: bytes
    payload_sha256: str


@dataclass(frozen=True)
class ProvenanceChain:
    """observation -> interpretation (the derivation activity) -> raw -> source -> mapping -> approval."""
    observation: dict
    interpretation: dict
    raw: dict
    source_registration: dict | None
    mapping: dict | None
    approvals: tuple[dict, ...]


# --------------------------------------------------------------------------- canonical encoding

def canon_json(obj: Any) -> bytes:
    """Deterministic JSON.  NaN/Infinity are refused rather than written."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def to_fraction(v: Any) -> Fraction | None:
    """Exact numeric value of an int / finite float / Fraction / finite Decimal; None for anything else (incl. bool)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, Fraction):
        return v
    if isinstance(v, int):
        return Fraction(v)
    if isinstance(v, float):
        return Fraction(repr(v)) if math.isfinite(v) else None
    if isinstance(v, Decimal):
        return Fraction(v) if v.is_finite() else None
    return None


def enc_value(v: Any) -> str:
    """Tagged, lossless text form of a claimed or canonical value (also used for invalid values we cannot type)."""
    if isinstance(v, bool):
        d = {"t": "b", "v": v}
    elif (f := to_fraction(v)) is not None:
        d = {"t": "n", "v": str(f)}
    elif isinstance(v, str):
        d = {"t": "s", "v": v}
    else:                                      # never repr(): addresses and hash order would make a record unreproducible
        try:
            text = canon_json(v).decode("ascii")[:200]
        except Exception:                      # not JSON (or hostile): name its type, deterministically
            text = f"<{type(v).__module__}.{type(v).__qualname__}>"
        d = {"t": "x", "v": text}
    return canon_json(d).decode("ascii")


def dec_value(text: str) -> Any:
    d = json.loads(text)
    t = d["t"]
    if t == "n":
        return Fraction(d["v"])
    if t in ("b", "s"):
        return d["v"]
    return None


# --------------------------------------------------------------------------- (de)serialisation of declarations

def property_to_dict(p: PropertySpec) -> dict:
    return {
        "value_type": p.value_type.value, "canonical_unit": p.canonical_unit,
        "lo": None if p.lo is None else str(p.lo), "hi": None if p.hi is None else str(p.hi),
        "enum_values": list(p.enum_values), "tolerance": str(p.tolerance), "max_ttl_seconds": p.max_ttl_seconds,
        "consequential_values": None if p.consequential_values is None else list(p.consequential_values),
    }


def property_from_dict(d: Mapping[str, Any]) -> PropertySpec:
    return PropertySpec(
        value_type=ValueType(d["value_type"]), canonical_unit=d["canonical_unit"],
        lo=None if d["lo"] is None else Fraction(d["lo"]), hi=None if d["hi"] is None else Fraction(d["hi"]),
        enum_values=tuple(d["enum_values"]), tolerance=Fraction(d["tolerance"]), max_ttl_seconds=d["max_ttl_seconds"],
        consequential_values=d.get("consequential_values"),
    )


def resource_to_dict(r: ResourceSpec) -> dict:
    return {"resource_id": r.resource_id, "resource_type": r.resource_type, "display_name": r.display_name,
            "properties": {k: property_to_dict(v) for k, v in sorted(r.properties.items())}}


def resource_from_dict(d: Mapping[str, Any]) -> ResourceSpec:
    return ResourceSpec(d["resource_id"], d["resource_type"], d["display_name"],
                        {k: property_from_dict(v) for k, v in d["properties"].items()})


def target_to_dict(t: TargetSpec) -> dict:
    return {"accepted_units": {u: [str(s), str(o)] for u, (s, o) in sorted(t.accepted_units.items())},
            "ttl_seconds": t.ttl_seconds, "basis": t.basis.value, "requires_corroboration": t.requires_corroboration,
            "codes": dict(sorted(t.codes.items()))}


def target_from_dict(d: Mapping[str, Any]) -> TargetSpec:
    return TargetSpec({u: (Fraction(s), Fraction(o)) for u, (s, o) in d["accepted_units"].items()},
                      d["ttl_seconds"], Basis(d["basis"]), d.get("requires_corroboration", False), d.get("codes", {}))


def mapping_to_dict(m: SourceMapping) -> dict:
    return {"source_id": m.source_id, "schema_version": m.schema_version, "adapter_ref": m.adapter_ref, "revision": m.revision,
            "max_delivery_delay_seconds": m.max_delivery_delay_seconds,
            "valid_from_us": None if m.valid_from is None else to_us(m.valid_from),
            "valid_until_us": None if m.valid_until is None else to_us(m.valid_until),
            "targets": [{"resource_id": r, "property": p, **target_to_dict(t)} for (r, p), t in sorted(m.targets.items())]}


def mapping_from_dict(d: Mapping[str, Any]) -> SourceMapping:
    bound = lambda k: None if d.get(k) is None else from_us(d[k])          # noqa: E731
    return SourceMapping(d["source_id"], d["schema_version"], d["adapter_ref"],
                         {(t["resource_id"], t["property"]): target_from_dict(t) for t in d["targets"]},
                         max_delivery_delay_seconds=d.get("max_delivery_delay_seconds"), revision=d.get("revision", 1),
                         valid_from=bound("valid_from_us"), valid_until=bound("valid_until_us"))
