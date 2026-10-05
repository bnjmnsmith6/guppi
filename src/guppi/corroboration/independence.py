"""Independence, established from evidence (specification section 7, I-1 to I-10).

Each check reads the ledger as known at the assessment's horizon (``EvidenceView``), the pair's IndependenceDeclaration in
force and its case files.  A failing check adds a code; the level is the weakest any code implies, and only ``evidenced``
is admissible.  Different source identifiers alone establish nothing.
"""
from __future__ import annotations

import hashlib
import sys
from datetime import datetime, timedelta
from fractions import Fraction
from types import ModuleType

from guppi.expectations import InputRef
from guppi.kernel.contract import canon_json

from . import parameters as P
from .derivation import decisive, values_derived
from .evidence import EvidenceView, Proposal
from .separation import REFERENCE, SUBJECT, Verdict, judge

LEVEL_OF_CODE = {
    "same_source": "same_source",
    "common_response_failed": "different_measurand",
    "shared_element": "shared_lineage", "adapter_shared": "shared_lineage", "target_shared": "shared_lineage",
    "circular_calibration": "shared_lineage", "payload_shared": "shared_lineage", "values_derived": "shared_lineage",
    "lineage_undeclared": "undetermined", "case_unverifiable": "undetermined", "r5_undetermined": "undetermined",
    "separation_missing": "asserted", "common_response_missing": "asserted",
}


def level(codes: list[str]) -> str:
    """The weakest level any failing check implies (I-10); ``evidenced`` when none fails."""
    levels = [LEVEL_OF_CODE[c.split(":")[0]] for c in codes]
    return min(levels, key=P.LEVELS.index) if levels else P.REQUIRED_INDEPENDENCE


def digest_matches(key: str, value) -> bool:
    """A context entry counts only under the sha256 of its own canonical form: content swapped under a digest is not it."""
    try:
        return hashlib.sha256(canon_json(value)).hexdigest() == key
    except Exception:
        return False


INVALID_DECLARATION: dict = {"invalid": "an entry claiming the pair is not a valid IndependenceDeclaration"}


def declaration_in_force(context, resource_id: str, subject_source: str, reference_source: str, upto_seq: int) -> dict | None:
    """C-6: the highest version registered at or before ``upto_seq`` for the pair.  Only an IndependenceDeclaration counts:
    an object of the section 13 format, with an integer version, stored under its own digest.  Fail closed: if any entry
    registered by then claims the pair but is not one, the pair's declaration is ``INVALID_DECLARATION`` (no lineage, no
    verifiable case), never an older version."""
    claims = [(key, d) for key, (d, seq) in context.declarations.items()
              if seq <= upto_seq and isinstance(d, dict)
              and (d.get("resource_id"), d.get("subject_source"), d.get("reference_source")) == (resource_id, subject_source, reference_source)]
    if not claims:
        return None
    if any(d.get("format") != "guppi.bf23.independence/1" or type(d.get("version")) is not int or not digest_matches(key, d)
           for key, d in claims):
        return INVALID_DECLARATION
    return max((d for _, d in claims), key=lambda d: d["version"])


def declaration_cases(declaration: dict | None) -> list:
    """The case digests a declaration lists; a field of the wrong type lists none (and lists only what it can name)."""
    cases = (declaration or {}).get("cases")
    return list(cases) if isinstance(cases, list) else []


def _lineage(declaration: dict | None) -> tuple[list[dict], bool]:
    """The lineage entries, each with its names as a list of strings, and whether any entry is malformed.  A malformed
    entry (not an object, or names that are neither a string nor a list of strings) fails closed: no mapping's lineage counts
    as declared, but every name it carries is still read against the partner."""
    entries = (declaration or {}).get("calibration_lineage")
    if entries is None:
        return [], False
    if not isinstance(entries, list):
        return [], True
    out, malformed = [], False
    for e in entries:
        if not isinstance(e, dict):
            malformed = True
            continue
        names = e.get("names", [])
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list):
            malformed, names = True, [names]
        elif not all(isinstance(n, str) for n in names):
            malformed = True
        out.append(dict(e, names=[str(n) for n in names]))
    return out, malformed


# Section 2's physical element names, and the I-7 spellings, for each (instrument, element) slot.
SLOT_NAMES = {"cw3.ct": ("subject", "current_sensor"), "cw3.vt": ("subject", "voltage_sense"),
              "rm.ct": ("reference", "current_sensor"), "rm.vt": ("reference", "voltage_sense")}


def declared_shared(declaration: dict | None) -> set[tuple[str, str]]:
    """The slots the declaration admits are shared.  An entry that names no slot, or a field of the wrong type, fails
    closed: every slot is shared."""
    every = {(i, e) for i in P.INSTRUMENTS for e in P.ELEMENTS}
    entries = (declaration or {}).get("shared_elements", [])
    if not isinstance(entries, list):
        return every
    out: set[tuple[str, str]] = set()
    for entry in entries:
        if not isinstance(entry, str):
            return every
        if entry in SLOT_NAMES:
            out.add(SLOT_NAMES[entry])
        elif entry in P.ELEMENTS:
            out |= {(i, entry) for i in P.INSTRUMENTS}
        elif entry.count(".") == 1 and tuple(entry.split(".")) in every:
            out.add(tuple(entry.split(".")))
        else:
            return every
    return out


# --------------------------------------------------------------------------- R-2: adapters


def _generic(name: str) -> bool:
    return any(name == g or name.startswith(g + ".") for g in P.GENERIC_MODULES)


def _references(module_name: str) -> set[str]:
    """The modules an identity module's globals come from (module objects, and the modules of functions and classes)."""
    module = sys.modules.get(module_name)
    out: set[str] = set()
    if module is None:
        return out
    for value in vars(module).values():
        if isinstance(value, ModuleType):
            out.add(value.__name__)
        else:
            name = getattr(value, "__module__", None)
            if isinstance(name, str):
                out.add(name)
    return out


def _reach(modules: set[str]) -> set[str]:
    """I-3: everything the identity modules' globals reach, and what the guppi.* modules they import reach in turn
    (generic helpers excluded)."""
    direct = set().union(*(_references(m) for m in modules)) if modules else set()
    second = set()
    for name in direct - modules:
        if name.startswith("guppi.") and not _generic(name):
            second |= _references(name)
    return direct | second


def adapters_shared(a: Proposal, b: Proposal) -> list[str]:
    codes = []
    ia, ib = a.adapter_identity, b.adapter_identity
    classes_a = {tuple(c) for c in ia.get("classes", [])}
    classes_b = {tuple(c) for c in ib.get("classes", [])}
    hashes_a, hashes_b = ia.get("module_source_sha256", {}), ib.get("module_source_sha256", {})
    if classes_a & classes_b or set(hashes_a.values()) & set(hashes_b.values()):           # I-2
        codes.append(("I-2", "adapter_shared"))
    modules_a, modules_b = set(hashes_a), set(hashes_b)
    if _reach(modules_a) & modules_b or _reach(modules_b) & modules_a:                         # I-3
        codes.append(("I-3", "adapter_shared"))
    return codes


# --------------------------------------------------------------------------- R-5: values not derived


def _count(ref: InputRef) -> Fraction | None:
    value = ref.reported_value
    return value if isinstance(value, Fraction) else None


def _on_grid(at: datetime) -> bool:
    return at.second == 0 and at.microsecond == 0


def r5(view: EvidenceView, resource_id: str, subject_source: str, subject_property: str, reference_source: str,
       t_r: datetime) -> str | None:
    """I-9: None if the reference's values are not derived from the subject's; else the code."""
    by_instant: dict[datetime, InputRef] = {}
    for s in view.of_source(resource_id, subject_property, subject_source):
        if s.observed_at is not None and _count(s) is not None:
            if s.observed_at not in by_instant or s.received_at < by_instant[s.observed_at].received_at:
                by_instant[s.observed_at] = s
    samples = sorted(by_instant.values(), key=lambda s: s.observed_at)
    windows: dict[datetime, list[InputRef]] = {}
    for r in view.of_source(resource_id, "meter_power_w", reference_source):
        if r.observed_at is not None and _on_grid(r.observed_at) and r.observed_at <= t_r:
            windows.setdefault(r.observed_at, []).append(r)
    margin = P.CONTAINMENT_MARGIN_S
    pairs = []
    for end in sorted(windows, reverse=True):
        readings: dict[str, InputRef] = {}
        for r in sorted(windows[end], key=lambda r: r.received_at):        # the earliest receipt of each payload, as in A-4
            readings.setdefault(r.payload_sha256, r)
        if len(readings) != 1:
            continue
        reading = next(iter(readings.values()))
        value = reading.value if isinstance(reading.value, Fraction) else reading.reported_value
        if not isinstance(value, Fraction):
            continue
        aligned = [s for s in samples if timedelta(seconds=margin) <= end - s.observed_at <= timedelta(seconds=60 - margin)]
        if not aligned:
            continue
        pairs.append((end, value, reading.received_at, aligned[-1]))
        if len(pairs) == P.R5_PAIRS:
            break
    if len(pairs) < P.R5_PAIRS:
        return "r5_undetermined"
    return r5_judge([(x.observed_at, x.received_at, _count(x)) for x in samples],
                    [(end, value, received, sample.observed_at) for end, value, received, sample in pairs])


def r5_judge(samples: list[tuple[datetime, datetime, Fraction]], pairs: list[tuple[datetime, Fraction, datetime, datetime]]) -> str | None:
    """The pure part of I-9.  ``samples``: (instant, received, count) of every subject sample of the device, by instant;
    ``pairs``: (window end, reading, received, aligned sample's instant), latest first.  Hypotheses: ``aligned``; ``rankL``,
    every count that was the L-th most recent received sample at some instant from the window's start (less o_m) to the
    reading's receipt; ``lagL``, the sample L positions before the aligned one, by instant."""
    by_instant = sorted(samples, key=lambda x: x[0])
    position = {x[0]: i for i, x in enumerate(by_instant)}
    ordered = sorted(samples, key=lambda x: (x[1], x[0]), reverse=True)
    rows = []
    for end, value, received, instant in pairs:
        by: dict[str, list[Fraction]] = {"aligned": [by_instant[position[instant]][2]]}
        start = end - timedelta(seconds=P.REFERENCE_WINDOW_S + P.REFERENCE_CLOCK_OFFSET_S)
        instants = [start] + sorted({x[1] for x in samples if start < x[1] <= received})
        for lag in P.R5_RANK_LAGS:
            found: list[Fraction] = []
            for at in instants:
                known = [x for x in ordered if x[1] <= at]
                if len(known) > lag and known[lag][2] not in found:
                    found.append(known[lag][2])
            if found:
                by[f"rank{lag}"] = found
        here = position[instant]
        for lag in P.R5_SAMPLE_LAGS:
            if here - lag >= 0:
                by[f"lag{lag}"] = [by_instant[here - lag][2]]
        rows.append((value, by))
    if not decisive([v for v, _ in rows], distinct=P.R5_DISTINCT):
        return "r5_undetermined"
    if values_derived(rows, required=P.R5_REQUIRED, rho=P.R5_ROUNDING_W) is not None:
        return "values_derived"
    return None


# --------------------------------------------------------------------------- all checks


def assess(view: EvidenceView, context, *, resource_id: str, subject: InputRef, reference: InputRef,
           subject_mapping: Proposal, reference_mapping: Proposal, subject_device: str, reference_device: str | None,
           t_s: datetime, t_r: datetime) -> tuple[str, list[tuple[str, str]], list[Verdict]]:
    """Steps 2 of the order of evaluation (E-2): the level, every failing (check, code), and every case's verdict."""
    s_src, r_src = subject.source_id, reference.source_id
    if s_src == r_src:                                                                         # I-1
        return "same_source", [("I-1", "same_source")], []
    failing: list[tuple[str, str]] = []
    failing += adapters_shared(subject_mapping, reference_mapping)                             # I-2, I-3
    subject_targets = set().union(*(set(p.targets()) for p in view.proposals_of(s_src))) if view.proposals_of(s_src) else set()
    if set(reference_mapping.targets()) & subject_targets:                                     # I-4
        failing.append(("I-4", "target_shared"))
    if view.approval_case_hashes(s_src) & view.raw_hashes(r_src) or view.approval_case_hashes(r_src) & view.raw_hashes(s_src):
        failing.append(("I-5", "circular_calibration"))                                        # I-5
    declaration = declaration_in_force(context, resource_id, s_src, r_src, view.upto_seq)
    partners = {subject_mapping.source_id: {r_src.lower()} | ({reference_device.lower()} if reference_device else set()),
                reference_mapping.source_id: {s_src.lower(), subject_device.lower()}}
    lineage, malformed = _lineage(declaration)
    if declaration is INVALID_DECLARATION:
        failing.append(("I-7", "case_unverifiable"))                    # the evidence the pair names does not verify
    for mapping in (subject_mapping, reference_mapping):                                       # I-6
        entries = [e for e in lineage if (e.get("source_id"), str(e.get("schema_version")), e.get("revision")) ==
                   (mapping.source_id, mapping.schema_version, mapping.revision)]
        names = [n for e in (lineage if malformed else entries) for n in e.get("names", [])]
        if any(n.lower() in partners[mapping.source_id] for n in names):
            failing.append(("I-6", "circular_calibration"))
        elif malformed or not entries:
            failing.append(("I-6", "lineage_undeclared"))
    verdicts: list[Verdict] = []
    for sha in declaration_cases(declaration):                                                 # I-7
        case = context.cases.get(sha) if isinstance(sha, str) else None
        if case is None:
            verdicts.append(Verdict(str(sha), "?", None, None, "unverifiable", "S-1:missing"))
            continue
        if not isinstance(case, dict) or not digest_matches(sha, case):
            verdicts.append(Verdict(sha, "?", None, None, "unverifiable", "S-1:digest"))
            continue
        verdicts.append(judge(view, dict(context.adapters), sha, case, resource_id=resource_id, device=subject_device,
                              subject_instant=t_s, subject_received=subject.received_at, subject_mapping=subject_mapping,
                              reference_received=reference.received_at, reference_mapping=reference_mapping))
    if any(v.result == "unverifiable" for v in verdicts):
        failing.append(("I-7", "case_unverifiable"))
    declared = declared_shared(declaration) if declaration else set()
    for instrument in (SUBJECT, REFERENCE):
        for element in P.ELEMENTS:
            slot = [v for v in verdicts if v.kind == "separation" and v.instrument == instrument and v.element == element
                    and v.result in ("passes", "fails")]
            if any(v.result == "fails" for v in slot) or (instrument, element) in declared:
                failing.append(("I-7", f"shared_element:{instrument}.{element}"))
            elif not any(v.result == "passes" for v in slot):
                failing.append(("I-7", f"separation_missing:{instrument}.{element}"))
    common = [v for v in verdicts if v.kind == "common_response" and v.result in ("passes", "fails")]
    if any(v.result == "fails" for v in common):
        failing.append(("I-7", "common_response_failed"))
    elif not common:
        failing.append(("I-7", "common_response_missing"))
    if subject.payload_sha256 == reference.payload_sha256:                                    # I-8
        failing.append(("I-8", "payload_shared"))
    derived = r5(view, resource_id, s_src, subject.property, r_src, t_r)                       # I-9
    if derived is not None:
        failing.append(("I-9", derived))
    return level([c for _, c in failing]), failing, verdicts

