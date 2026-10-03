"""Interpretation: turn the bytes a source sent into admissible evidence, or quarantine them.

This module is pure (no database).  It owns the *gates* a payload must pass and the *validation* every
claim must survive.  What it deliberately does not own is any knowledge of what a source's fields mean:
that is supplied, as data and an injected adapter, by a mapping that a human explicitly approved.

Nothing a payload says about itself (its own "quality", "trusted", "status", "source" ...) is ever read
here; the kernel only ever sees what the adapter extracts into ``Claim`` objects.
"""
from __future__ import annotations

import functools
import hashlib
import inspect
import json
import math
import sys
import tokenize
import types
import weakref
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any, Mapping, Sequence

from .contract import (
    Adapter, Basis, Claim, ConformanceCase, Disposition, PropertySpec, Quality, Reason,
    ResourceSpec, SourceMapping, TimeBasis, ValueType, canon_json, dec_value, enc_value, to_fraction, to_us,
)

_ONE_US = timedelta(microseconds=1)

MAX_CLAIMS_PER_PAYLOAD = 256


UNFINGERPRINTABLE = "unfingerprintable"


def adapter_fingerprints(adapters: Mapping[str, Any], refs: Any) -> dict[str, str | None]:
    """For each adapter reference: the installed adapter's fingerprint, None if nothing is installed under it, or
    UNFINGERPRINTABLE.  Computed once per derivation and recorded with it, so a replay can reproduce the code-identity gate."""
    out: dict[str, str | None] = {}
    for ref in sorted(set(refs)):
        adapter = adapters.get(ref)
        if adapter is None:
            out[ref] = None
            continue
        try:
            out[ref] = module_sha256(adapter)
        except Exception:
            out[ref] = UNFINGERPRINTABLE
    return out


def _identity_value(v: Any) -> Any:
    """A typed, order-preserving encoding of configuration for fingerprints (unlike storage JSON, which sorts keys): a reordered
    first-match routing table, {1: r} vs {"1": r}, or a tuple vs a list are different adapters.  Anything else is refused."""
    if v is None or isinstance(v, (bool, int, str)):
        return [type(v).__name__, v]
    if isinstance(v, float):
        return ["float", repr(v)]
    if isinstance(v, (Fraction, Decimal)):
        return [type(v).__name__, str(v)]
    if isinstance(v, (list, tuple)):
        return [type(v).__name__, [_identity_value(x) for x in v]]
    if isinstance(v, (set, frozenset)):
        return [type(v).__name__, sorted((_identity_value(x) for x in v), key=json.dumps)]
    if isinstance(v, dict):
        return ["dict", [[_identity_value(k), _identity_value(x)] for k, x in v.items()]]
    raise TypeError(f"configuration of type {type(v).__name__} cannot be fingerprinted")


def _configuration(adapter: Any) -> dict:
    """Every instance attribute: __dict__ and slots declared anywhere in the class hierarchy, and the contents of an adapter that
    is itself a container or a value (a NamedTuple, a dict subclass ...)."""
    state = dict(vars(adapter)) if hasattr(adapter, "__dict__") else {}
    if isinstance(adapter, dict):
        state["__items__"] = list(adapter.items())
    elif isinstance(adapter, (tuple, list, set, frozenset, str, bytes, int, float, complex)):
        state["__items__"] = adapter if isinstance(adapter, (str, bytes, int, float, complex)) else list(adapter)
    for cls in type(adapter).__mro__:
        slots = getattr(cls, "__slots__", ())
        for name in (slots,) if isinstance(slots, str) else slots:
            if name not in ("__dict__", "__weakref__") and hasattr(adapter, name):
                state.setdefault(name, getattr(adapter, name))
    return state


_IDENTIFIED: dict[int, tuple[Any, str, tuple]] = {}   # id(class) -> (weak ref to it, its text, the code objects checked)
_TEXTS: dict[int, tuple[Any, str]] = {}               # id(module namespace) -> (weak ref to a function or module of it, its text)


def _remember(table: dict, key: int, obj: Any, *value: Any) -> None:
    """Keep ``value`` under ``key`` for as long as ``obj`` lives (weakly: nothing is kept alive by being identified)."""
    def forget(ref: Any) -> None:
        if key in table and table[key][0] is ref:
            del table[key]
    table[key] = (weakref.ref(obj, forget), *value)


def _functions_of(cls: type) -> list[types.FunctionType]:
    """The functions a class holds: plain, static and class methods, property accessors, partial methods, and the functions
    decorators wrap (``__wrapped__``)."""
    out: list[types.FunctionType] = []
    pending, seen = list(vars(cls).values()), set()
    while pending:
        v = pending.pop()
        if id(v) in seen:
            continue
        seen.add(id(v))
        if isinstance(v, (staticmethod, classmethod)):
            pending.append(v.__func__)
        elif isinstance(v, property):
            pending.extend(f for f in (v.fget, v.fset, v.fdel) if f is not None)
        elif isinstance(v, (functools.partialmethod, functools.partial)):
            pending.append(v.func)
        elif isinstance(v, types.FunctionType):
            out.append(v)
            if getattr(v, "__wrapped__", None) is not None:
                pending.append(v.__wrapped__)
    return out


def _defining_source(cls: type) -> str:
    """The source text of the module that defined ``cls``, checked against the class's loaded code.

    The module is the one whose globals the functions compiled in the class body (qualified name ``Class.<...>``) carry,
    not the module that currently holds the class's module name, so an older version loaded beside the current one (e.g.
    restored from retained source to verify history) is identified by its own text.  A class without such functions is
    identified by name only if that module holds this very class.  The text is compiled (never executed) and each of those
    functions - and each function of the module they name - must equal the code compiled at its name and first line;
    otherwise the instance cannot be identified (raises), so it is never run or used to verify anything.  One loaded module is
    identified by one text: the text first identified for it, as long as its code still matches (a later edit of the file
    changes nothing); a class is re-checked whenever the code it reaches has changed (e.g. after ``importlib.reload``).

    Checked: the code of plain, static and class methods, property accessors, functions decorators wrap, and the module
    functions those name.  Not checked: values (module and class constants, default arguments, arguments bound by partial
    methods), and code reached in other ways (a module function held as a method, wrappers, nested or helper classes, dispatch
    tables, metaclasses, functions of other modules).  An edit of those between import and identification goes unnoticed, so
    adapter code must not change under a running process; the kernel identifies an adapter as soon as it is given one."""
    body = [f for f in _functions_of(cls) if f.__code__.co_qualname.startswith(cls.__qualname__ + ".")
            and not f.__code__.co_filename.startswith("<") and f.__globals__.get("__name__") == cls.__module__]
    namespaces = {id(f.__globals__): f.__globals__ for f in body}
    module = sys.modules.get(cls.__module__)
    known = _IDENTIFIED.get(id(cls))
    if known is not None and known[0]() is not cls:
        known = None
    if len(namespaces) > 1:
        raise TypeError(f"the code of {cls.__qualname__} does not come from one module named {cls.__module__}")
    if namespaces:
        namespace = next(iter(namespaces.values()))
    elif known is not None:                              # no code of its own, identified before: nothing it runs can have changed
        return known[1]
    else:                                                # only its module's name leads to its source, so that module
        held = module                                    # must hold this very class (not a namesake version)
        for part in cls.__qualname__.split("."):
            held = getattr(held, part, None)
        if held is not cls:
            raise TypeError(f"cannot identify the source of the module that defined {cls.__qualname__}")
        namespace = vars(module)
    checked, pending = {}, list(body)                    # the class's functions, and the module's functions they name
    while pending:
        f = pending.pop()
        if id(f) in checked:
            continue
        checked[id(f)] = f
        codes = [f.__code__]
        while codes:
            code = codes.pop()
            codes.extend(c for c in code.co_consts if isinstance(c, types.CodeType))
            pending.extend(g for g in map(namespace.get, code.co_names) if isinstance(g, types.FunctionType)
                           and g.__globals__ is namespace and not g.__code__.co_filename.startswith("<"))
    reached = tuple(f.__code__ for f in checked.values())
    if known is not None and len(known[2]) == len(reached) and all(a is b for a, b in zip(known[2], reached)):
        return known[1]
    path = namespace.get("__file__")
    cached = _TEXTS.get(id(namespace))
    holder = cached[0]() if cached is not None else None
    same = holder is not None and (getattr(holder, "__globals__", None) is namespace or vars(holder) is namespace)
    for source in ([cached[1]] if same else []) + [None]:
        if source is None:
            if module is not None and vars(module) is namespace:
                source = inspect.getsource(module)
            elif path:
                with tokenize.open(path) as text:       # as inspect reads a module's file (encoding cookie, BOM)
                    lines = text.readlines()
                if lines and not lines[-1].endswith("\n"):
                    lines[-1] += "\n"
                source = "".join(lines)
            else:
                raise TypeError(f"cannot identify the source of the module that defined {cls.__qualname__}")
        compiled: dict[tuple[str, int], list[types.CodeType]] = {}
        stack = [compile(source, path or "", "exec", dont_inherit=True)]          # as the import system compiles it
        while stack:
            for const in stack.pop().co_consts:
                if isinstance(const, types.CodeType):
                    compiled.setdefault((const.co_qualname, const.co_firstlineno), []).append(const)
                    stack.append(const)
        if all(any(c == code for c in compiled.get((code.co_qualname, code.co_firstlineno), ())) for code in reached):
            anchor = next(iter(checked.values()), None) or (module if module is not None and vars(module) is namespace else None)
            if anchor is not None:
                _remember(_TEXTS, id(namespace), anchor, source)
            _remember(_IDENTIFIED, id(cls), cls, source, reached)
            return source
    raise TypeError(f"the source of {cls.__module__} no longer matches the loaded code of {cls.__qualname__}")


def adapter_identity(adapter: Any) -> dict:
    """What identifies an adapter version, as data the ledger records with every proposal: its class (module and qualified name)
    and every class in its hierarchy, the sha256 of the source text of each module defining one (each class checked against
    its own code, ``_defining_source``), and its configuration (every instance attribute, typed and in order).  Configuration
    it cannot encode, or two classes of one module name defined by different texts, are refused (raises), never skipped.
    Not covered: helper modules the adapter merely imports, and module or class globals mutated at runtime."""
    classes: list[list[str]] = []
    sources: dict[str, str] = {}
    for cls in type(adapter).__mro__:
        if cls is object or cls.__module__ in ("builtins", "typing", "abc"):
            continue
        classes.append([cls.__module__, cls.__qualname__])
        digest = hashlib.sha256(_defining_source(cls).encode("utf-8")).hexdigest()
        if sources.setdefault(cls.__module__, digest) != digest:
            raise TypeError(f"classes of module {cls.__module__} come from different versions of its source")
    return {"classes": classes, "module_source_sha256": sources, "configuration": _identity_value(_configuration(adapter))}


def module_sha256(adapter: Any) -> str:
    """An adapter version's immutable identifier: the sha256 of its identity (``adapter_identity``).  A different class from the
    same module, changed inherited code, or the same code configured differently (e.g. routing a zone to another resource) is a
    different adapter, so it cannot inherit an approval it did not earn."""
    return hashlib.sha256(canon_json(adapter_identity(adapter))).hexdigest()


@dataclass(frozen=True)
class Candidate:
    """An approved mapping the kernel may try for a payload, with the boolean and enum values its approval validated."""
    mapping_id: int
    mapping: SourceMapping
    pinned_sha256: str
    validated: Mapping[tuple[str, str], frozenset[str]] = field(default_factory=dict)    # target -> validated value keys


@dataclass(frozen=True)
class ObservationDraft:
    resource_id: str
    property: str
    value_text: str
    unit: str | None
    observed_at_us: int | None
    observed_at_raw: str | None
    quality: Quality
    reasons: tuple[Reason, ...]
    ttl_seconds: int
    basis: Basis
    observed_earliest_us: int | None = None
    observed_latest_us: int | None = None
    time_basis: TimeBasis = TimeBasis.NONE
    uncertainties: tuple[Reason, ...] = ()
    reported_text: str = "null"                       # the value and unit exactly as the source reported them (before any conversion)
    reported_unit: str | None = None


@dataclass(frozen=True)
class Verdict:
    disposition: Disposition
    reasons: tuple[Reason, ...] = ()                    # payload-level (quarantine) reasons
    mapping_id: int | None = None
    adapter_sha256: str | None = None
    declared_version: str | None = None
    unmapped: Mapping[str, Any] = field(default_factory=dict)
    observations: tuple[ObservationDraft, ...] = ()


# --------------------------------------------------------------------------- claim validation (the adapter cannot waive any of this)

def _check_value(claim: Claim, target, spec: PropertySpec) -> tuple[list[Reason], Any]:
    """Return (reasons, canonical value or None)."""
    reasons: list[Reason] = []
    value = claim.value
    unit = claim.unit or ""
    if spec.value_type is ValueType.NUMBER:
        f = to_fraction(value)
        if f is None:
            non_finite = (isinstance(value, float) and not math.isfinite(value)) or (isinstance(value, Decimal) and not value.is_finite())
            reasons.append(Reason.VALUE_NOT_FINITE if non_finite else Reason.VALUE_TYPE_MISMATCH)
            return reasons, None
        pair = target.accepted_units.get(unit)
        if pair is None:
            reasons.append(Reason.UNIT_NOT_ACCEPTED)
            return reasons, None
        canonical = pair[0] * f + pair[1]
        if (spec.lo is not None and canonical < spec.lo) or (spec.hi is not None and canonical > spec.hi):
            reasons.append(Reason.VALUE_OUT_OF_RANGE)
            return reasons, None
        return reasons, canonical
    # boolean / enum properties are unitless
    if unit != "":
        reasons.append(Reason.UNIT_NOT_ACCEPTED)
        return reasons, None
    if spec.value_type is ValueType.BOOLEAN:
        if not isinstance(value, bool):
            reasons.append(Reason.VALUE_TYPE_MISMATCH)
            return reasons, None
        return reasons, value
    if target.codes:                                         # a documented device code, decoded by the mapping's table
        key = code_key(value)
        if key is None:
            reasons.append(Reason.VALUE_TYPE_MISMATCH)
            return reasons, None
        if key not in target.codes:
            reasons.append(Reason.CODE_NOT_IN_TABLE)
            return reasons, None
        value = target.codes[key]
    if not isinstance(value, str):
        reasons.append(Reason.VALUE_TYPE_MISMATCH)
        return reasons, None
    if value not in spec.enum_values:
        reasons.append(Reason.ENUM_NOT_ALLOWED)
        return reasons, None
    return reasons, value


def code_key(value: Any) -> str | None:
    """A device code as the key of a mapping's code table: an int or a string, never a bool."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    return value if isinstance(value, str) and value else None


def validated_key(value: Any, canonical: Any, target) -> str:
    """What approval validates for a boolean or enum target, and what ingest compares with it: the device code itself when the
    mapping decodes codes (each code is its own meaning), otherwise the value's canonical encoding."""
    return code_key(value) if target.codes else enc_value(canonical)


def validate_claim(claim: Claim, mapping: SourceMapping, resources: Mapping[str, ResourceSpec],
                   received_us: int, max_future_skew_us: int,
                   validated: Mapping[tuple[str, str], frozenset[str]] | None = None) -> ObservationDraft:
    """Judge one claim.  Never raises for any ``Claim`` content; every defect becomes a reason code.  ``validated`` (from the
    mapping's approval) marks a boolean or enum value its evidence never exercised as VALUE_NOT_VALIDATED; None skips that
    check (conformance itself, which is what establishes the validated values)."""
    reasons: list[Reason] = []
    target = mapping.targets.get((claim.resource_id, claim.property))
    resource = resources.get(claim.resource_id)
    spec = resource.properties.get(claim.property) if resource else None
    if target is None or spec is None:
        reasons.append(Reason.TARGET_NOT_AUTHORIZED)
        target = spec = None

    # Event time.  Three cases, never mixed: an instant on the source's clock; a bound derived from GUPPI's own receipt
    # clock when the source can only say "this long before you received it"; or nothing usable (never replaced by "now").
    observed_at_us = earliest = latest = None
    time_basis = TimeBasis.NONE
    uncertainties: list[Reason] = []
    if claim.observed_at is not None:
        if claim.observed_at.utcoffset() is None:
            reasons.append(Reason.TIMESTAMP_NAIVE)
        else:
            observed_at_us = to_us(claim.observed_at)
            if observed_at_us > received_us + max_future_skew_us:
                reasons.append(Reason.TIMESTAMP_AHEAD_OF_RECEIPT)    # also what epoch-milliseconds-read-as-seconds looks like
            else:
                time_basis, earliest, latest = TimeBasis.DEVICE_CLOCK, observed_at_us, observed_at_us
    elif claim.before_receipt is not None:
        offset_us = claim.before_receipt // _ONE_US
        if offset_us < 0:
            reasons.append(Reason.TIMESTAMP_AHEAD_OF_RECEIPT)        # "after it was received" is not a possible event time
        else:
            time_basis, latest = TimeBasis.RECEIPT_BOUNDED, received_us - offset_us     # cannot have happened later than this
            if mapping.max_delivery_delay_seconds is not None:                          # nor (if the source bounds its delivery) earlier than this
                earliest = latest - mapping.max_delivery_delay_seconds * 1_000_000
            uncertainties.append(Reason.EVENT_TIME_BOUNDED)
    else:
        reasons.append(Reason.MISSING_TIMESTAMP)
    raw_time = claim.observed_at_raw
    if raw_time is None and claim.observed_at is not None:
        raw_time = claim.observed_at.isoformat()
    if raw_time is None and claim.before_receipt is not None:
        raw_time = f"{claim.before_receipt} before receipt"

    canonical = None
    if spec is not None and target is not None:
        value_reasons, canonical = _check_value(claim, target, spec)
        reasons.extend(value_reasons)

    valid = not reasons
    if valid:
        value_text = enc_value(canonical)
        unit_out = spec.canonical_unit
        if target.requires_corroboration:
            uncertainties.append(Reason.MEANING_UNCORROBORATED)
        if validated is not None and spec.value_type is not ValueType.NUMBER and \
                validated_key(claim.value, canonical, target) not in validated.get((claim.resource_id, claim.property), frozenset()):
            uncertainties.append(Reason.VALUE_NOT_VALIDATED)        # trusted only once independent evidence exercised it
    else:
        value_text = enc_value(claim.value)
        unit_out = claim.unit
    ttl = 1 if spec is None else (spec.max_ttl_seconds if target.ttl_seconds is None else min(target.ttl_seconds, spec.max_ttl_seconds))
    return ObservationDraft(
        resource_id=claim.resource_id, property=claim.property, value_text=value_text, unit=unit_out,
        observed_at_us=observed_at_us, observed_at_raw=raw_time,
        quality=Quality.VALID if valid else Quality.INVALID, reasons=tuple(dict.fromkeys(reasons)),
        ttl_seconds=ttl, basis=Basis.MEASURED if target is None else target.basis,
        observed_earliest_us=earliest, observed_latest_us=latest, time_basis=time_basis, uncertainties=tuple(uncertainties),
        reported_text=enc_value(claim.value), reported_unit=claim.unit,
    )


def _storable(text: str) -> bool:
    """Text SQLite can store (no lone surrogates): anything else from an adapter is misbehaviour, never a crash after the raw commits."""
    try:
        text.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False


def _claims_are_well_typed(claims: Sequence[Any]) -> bool:
    for c in claims:
        if not isinstance(c, Claim):
            return False
        if not all(_storable(t) for t in (c.resource_id, c.property, c.unit, c.observed_at_raw) if isinstance(t, str)):
            return False
        if not (isinstance(c.resource_id, str) and isinstance(c.property, str)):
            return False
        if c.unit is not None and not isinstance(c.unit, str):
            return False
        if c.observed_at is not None and not isinstance(c.observed_at, datetime):
            return False
        if c.observed_at_raw is not None and not isinstance(c.observed_at_raw, str):
            return False
        if c.before_receipt is not None and (not isinstance(c.before_receipt, timedelta) or c.observed_at is not None):
            return False                                     # one time basis per claim, never both
    return True


# --------------------------------------------------------------------------- the ingest gates

def interpret_payload(payload: bytes, *, source_registered: bool, candidates: Sequence[Candidate],
                      adapters: Mapping[str, Adapter], fingerprints: Mapping[str, str | None], resources: Mapping[str, ResourceSpec],
                      received_us: int, max_future_skew_us: int) -> Verdict:
    """Apply the gates in order; the first that fails quarantines the payload (raw kept, zero observations)."""
    if not source_registered:                                                    # gate 1
        return Verdict(Disposition.QUARANTINED, (Reason.UNREGISTERED_SOURCE,))
    if not candidates:                                                           # gate 2
        return Verdict(Disposition.QUARANTINED, (Reason.NO_APPROVED_MAPPING,))

    runnable: list[tuple[Candidate, Adapter, str]] = []                          # gate 3: adapter code identity (from ``fingerprints``)
    absent = changed = False
    for cand in candidates:
        sha = fingerprints.get(cand.mapping.adapter_ref)
        if sha is not None and sha == cand.pinned_sha256:
            runnable.append((cand, adapters.get(cand.mapping.adapter_ref), sha))
        elif cand.mapping.valid_at(received_us):         # an approved meaning that could claim this payload cannot be run:
            absent = absent or sha is None               # never guess without it (it could make the payload ambiguous,
            changed = changed or sha is not None         # and a record saying "absent" must not be able to resolve that)
    if absent or changed or not runnable:
        return Verdict(Disposition.QUARANTINED, (Reason.ADAPTER_CODE_CHANGED if changed else Reason.ADAPTER_UNAVAILABLE,))

    matches: list[tuple[Candidate, Adapter, str]] = []                           # gate 4: declared version
    seen_version: str | None = None
    for cand, adapter, sha in runnable:
        try:
            declared = adapter.declared_version(payload)
        except Exception:
            declared = None                                                      # a probe that raises matches nothing
        if isinstance(declared, str) and _storable(declared):
            seen_version = seen_version or declared
            if declared == cand.mapping.schema_version:
                matches.append((cand, adapter, sha))
    if not matches:
        return Verdict(Disposition.QUARANTINED, (Reason.SCHEMA_VERSION_UNKNOWN,), declared_version=seen_version)
    matches = [m for m in matches if m[0].mapping.valid_at(received_us)]           # gate 4b: meaning asserted for when it arrived
    if not matches:
        return Verdict(Disposition.QUARANTINED, (Reason.OUTSIDE_MAPPING_VALIDITY,), declared_version=seen_version)
    if len(matches) > 1:
        return Verdict(Disposition.QUARANTINED, (Reason.ADAPTER_ERROR,), declared_version=seen_version)   # ambiguous: refuse to guess

    cand, adapter, sha = matches[0]                                              # gate 5: the adapter must behave
    try:
        parsed = adapter.parse(payload)
        claims = list(parsed.claims)
        unmapped = dict(parsed.unmapped)
        canon_json(unmapped)                                                     # must be storable (rejects NaN / odd types)
        if len(claims) > MAX_CLAIMS_PER_PAYLOAD or not _claims_are_well_typed(claims):
            raise TypeError("adapter returned malformed claims")
    except Exception:
        return Verdict(Disposition.QUARANTINED, (Reason.ADAPTER_ERROR,), cand.mapping_id, sha, seen_version)

    try:                                                                         # gate 6
        drafts = tuple(validate_claim(c, cand.mapping, resources, received_us, max_future_skew_us, cand.validated) for c in claims)
    except Exception:
        return Verdict(Disposition.QUARANTINED, (Reason.ADAPTER_ERROR,), cand.mapping_id, sha, seen_version)    # e.g. a value too large to encode
    return Verdict(Disposition.INTERPRETED, (), cand.mapping_id, sha, seen_version, unmapped, drafts)


# --------------------------------------------------------------------------- conformance

def _canonical_expected(value: Any) -> Any:
    f = to_fraction(value)
    return f if f is not None else value


def run_conformance(mapping: SourceMapping, adapter: Adapter, cases: Sequence[ConformanceCase],
                    resources: Mapping[str, ResourceSpec], max_future_skew_us: int) -> tuple[list[str], dict]:
    """Run a proposed mapping against independently known values.  Returns (human-readable failures, empty = pass; coverage).

    Each case must reproduce exactly its expected observations, and together the cases must COVER the mapping: every target
    in the allow-list, and every accepted unit of a numeric target, must be exercised by reproduced values - for a unit that
    converts with an offset, two distinct values (one reading cannot fix both scale and offset); for a purely scaled unit, a
    non-zero value (zero checks no scale).  Approving a target nothing exercised would establish a meaning nothing checked.
    A boolean target needs both states exercised.  An enum target needs every meaning that can influence a consequential
    decision (``PropertySpec.consequential``) that the mapping can produce: each such code of its code table, or each such label.
    The coverage map records, per boolean or enum target, exactly which values were validated; at ingest any other value is
    marked VALUE_NOT_VALIDATED and authorises nothing - approval of a value is never inferred from a correctly decoded example.
    """
    failures: list[str] = []
    exercised: dict[tuple[str, str], dict[str, list[Any]]] = {}          # target -> unit -> reported values reproduced
    validated: dict[tuple[str, str], set[str]] = {}                      # boolean / enum target -> validated value keys
    meanings: dict[tuple[str, str], set[Any]] = {}                       # boolean / enum target -> canonical values reproduced
    used_by: dict[tuple[str, str], set[int]] = {}                        # target -> indices of the cases that exercised it
    for n, case in enumerate(cases):
        tag = f"case {n}"
        if not case.expect:
            failures.append(f"{tag}: expects no observation, so it establishes nothing")
            continue
        try:
            declared = adapter.declared_version(case.payload)
            if declared != mapping.schema_version:
                failures.append(f"{tag}: payload declares version {declared!r}, mapping is for {mapping.schema_version!r}")
                continue
            parsed = adapter.parse(case.payload)
            claims = list(parsed.claims)
            if not _claims_are_well_typed(claims):
                failures.append(f"{tag}: adapter returned malformed claims")
                continue
        except Exception as exc:
            failures.append(f"{tag}: adapter raised {type(exc).__name__}: {exc}")
            continue
        received_us = to_us(case.received_at)
        try:
            got: list[tuple] = []
            seen: list[tuple] = []                                           # (target, unit, reported value, validated key, canonical)
            for claim in claims:
                draft = validate_claim(claim, mapping, resources, received_us, max_future_skew_us)
                if Reason.TARGET_NOT_AUTHORIZED in draft.reasons:
                    continue                      # outside this mapping's allow-list: it establishes no meaning for it (at ingest: stored invalid)
                if draft.quality is Quality.INVALID:
                    failures.append(f"{tag}: claim {claim.resource_id}.{claim.property} is invalid: {[r.value for r in draft.reasons]}")
                else:
                    canonical = dec_value(draft.value_text)
                    got.append((draft.resource_id, draft.property, canonical, draft.time_basis.value, draft.observed_latest_us))
                    key = (claim.resource_id, claim.property)
                    seen.append((key, claim.unit or "", claim.value, validated_key(claim.value, canonical, mapping.targets[key]), canonical))
            want = [(e.resource_id, e.property, _canonical_expected(e.value),
                     TimeBasis.DEVICE_CLOCK.value if e.observed_at is not None else TimeBasis.RECEIPT_BOUNDED.value,
                     to_us(e.observed_at) if e.observed_at is not None else received_us - (e.before_receipt or timedelta(0)) // _ONE_US)
                    for e in case.expect]
            key = lambda t: (t[0], t[1], enc_value(t[2]), t[3], t[4])      # noqa: E731
            reproduced = sorted(got, key=key) == sorted(want, key=key)
        except Exception as exc:                                         # e.g. a value too large to encode: the case fails, recorded
            failures.append(f"{tag}: adapter returned a claim the kernel cannot judge: {type(exc).__name__}: {exc}")
            continue
        if not reproduced:
            failures.append(f"{tag}: expected {sorted(want, key=key)} but the mapping produced {sorted(got, key=key)}")
            continue                                                     # a case that did not reproduce validates nothing
        for target, unit, value, vkey, canonical in seen:
            exercised.setdefault(target, {}).setdefault(unit, []).append(value)
            used_by.setdefault(target, set()).add(n)
            if resources[target[0]].properties[target[1]].value_type is not ValueType.NUMBER:
                validated.setdefault(target, set()).add(vkey)
                meanings.setdefault(target, set()).add(canonical)
    for (rid, prop), target in sorted(mapping.targets.items()):
        units = exercised.get((rid, prop))
        if units is None:
            failures.append(f"coverage: {rid}.{prop} is not exercised by any case; approving it would establish a meaning nothing checked")
            continue
        for unit, (_, offset) in sorted(target.accepted_units.items()):
            distinct = {to_fraction(v) for v in units.get(unit, [])}
            if not distinct:
                failures.append(f"coverage: {rid}.{prop} accepts unit {unit!r} but no case exercises it")
            elif offset != 0 and len(distinct) < 2:
                failures.append(f"coverage: {rid}.{prop} unit {unit!r} converts with an offset, so it needs two distinct reported values")
            elif offset == 0 and distinct == {0}:
                failures.append(f"coverage: {rid}.{prop} unit {unit!r} is exercised only at zero, which checks no scale")
        spec = resources[rid].properties[prop]
        seen = meanings.get((rid, prop), set())
        if spec.value_type is ValueType.BOOLEAN:
            for state in sorted(spec.consequential() - seen):
                failures.append(f"coverage: {rid}.{prop} is boolean and state {str(state).lower()} is not exercised by any case; "
                                "both states need independent evidence")
        elif spec.value_type is ValueType.ENUM and target.codes:
            for code, label in sorted(target.codes.items()):
                if label in spec.consequential() and code not in validated.get((rid, prop), set()):
                    failures.append(f"coverage: {rid}.{prop} code {code!r} ({label}) can influence a consequential decision, "
                                    "but no case exercises it")
        elif spec.value_type is ValueType.ENUM:
            for label in sorted(spec.consequential() - seen):
                failures.append(f"coverage: {rid}.{prop} meaning {label!r} can influence a consequential decision, but no case exercises it")
    coverage = {}
    for (rid, prop) in sorted(mapping.targets):
        coverage[f"{rid}.{prop}"] = {"cases": sorted(used_by.get((rid, prop), ())),
                                     "values": {unit: sorted({enc_value(v) for v in vals})
                                                for unit, vals in sorted(exercised.get((rid, prop), {}).items())}}
        if resources[rid].properties[prop].value_type is not ValueType.NUMBER:
            coverage[f"{rid}.{prop}"]["validated"] = sorted(validated.get((rid, prop), ()))
    return failures, coverage
