"""Separation and common-response cases (specification section 8): reading a case file, deciding whether it is in force
for a sample, and judging it with gain-free ratio intervals.

A case is evaluation context, not ledger evidence: its payloads are decoded with the adapters the ledger pinned for the
named mapping revisions, its identity is derived from those payloads, and its rules run in the registered order S-1, S-8,
S-2, S-3, S-6, S-4, S-5 (S-7 for a common-response case).  The first failure decides.  Pure, apart from reading the
``EvidenceView``.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Iterable

from . import parameters as P
from .evidence import EvidenceView, Proposal
from .instruments import checked_adapter, cw3_header, decode, meter_identity, utc

H = Fraction(1, 2)                                                   # half a count, or half a watt
NO_PAYLOADS = "S-1:no_payloads"                                      # an otherwise well-formed case without payloads
SUBJECT, REFERENCE = "subject", "reference"
QUANTITY_UNIT = {"power": "PWR_count", "current": "IC_count", "voltage": "VL_count"}


@dataclass(frozen=True)
class Verdict:
    sha256: str
    kind: str                         # separation or common_response
    instrument: str | None            # the perturbed instrument
    element: str | None
    result: str                       # passes, fails, unverifiable, not_in_force, asserted (no payloads)
    rule: str                         # the rule that decided

    def label(self) -> str:
        return f"{self.result}:{self.rule}"


@dataclass
class _Read:
    """A decoded case: CW-3 samples (instant -> {quantity: count}), meter readings (end -> watts), identity and receipts."""
    samples: dict[datetime, dict[str, Fraction]]
    readings: dict[datetime, Fraction]
    fv: str
    meter_fw: str
    meter_boot: int
    meter_dev: str
    last_subject_receipt: datetime
    last_reference_receipt: datetime
    last_subject_sq: int | None
    subject_payloads: tuple[tuple[datetime, tuple[datetime, ...]], ...]      # (receipt, sample instants) per CW-3 payload


def _unverifiable(sha: str, case: dict, rule: str) -> Verdict:
    return Verdict(sha, case.get("kind", "?"), case.get("perturbed"), case.get("element"), "unverifiable", rule)


def _read(view: EvidenceView, adapters: dict, case: dict, resource_id: str) -> tuple[_Read | None, str]:
    """S-1: decode with the pinned adapters and derive the case's identity from its payloads."""
    try:
        subj, ref = case["subject"], case["reference"]
        p_subj = view.proposal_named(subj["source_id"], subj["schema_version"], subj["revision"])
        p_ref = view.proposal_named(ref["source_id"], ref["schema_version"], ref["revision"])
        payloads = case["payloads"]
    except (KeyError, TypeError, ValueError, AttributeError):
        return None, "S-1:format"
    if not isinstance(payloads, list) or not isinstance(subj, dict) or not isinstance(ref, dict):
        return None, "S-1:format"
    if case.get("format") != "guppi.bf23.case/1" or case.get("resource_id") != resource_id or p_subj is None or p_ref is None:
        return None, "S-1:identity"
    a_subj = checked_adapter(adapters, p_subj.adapter_ref, p_subj.adapter_sha256)
    a_ref = checked_adapter(adapters, p_ref.adapter_ref, p_ref.adapter_sha256)
    if a_subj is None or a_ref is None:
        return None, "S-1:adapter"
    if payloads == []:
        return None, NO_PAYLOADS
    samples: dict[datetime, dict[str, Fraction]] = {}
    readings: dict[datetime, Fraction] = {}
    fvs, fws, boots, devs = set(), set(), set(), set()
    last_s = last_r = None
    last_sq = None
    subject_payloads = []
    for entry in payloads:
        try:
            body = base64.b64decode(entry["b64"], validate=True)
            received = utc(entry["received_at"])
            role = entry["source"]
        except Exception:
            return None, "S-1:format"
        if role == SUBJECT:
            header = cw3_header(body)
            parsed = decode(a_subj, body)
            if header is None or parsed is None or header.device != subj.get("device"):
                return None, "S-1:identity"
            fvs.add(header.fv)
            instants = {claim.observed_at for claim in parsed.claims if claim.observed_at is not None}
            for claim in parsed.claims:
                if claim.resource_id != resource_id:
                    return None, "S-1:identity"
                for quantity, unit in QUANTITY_UNIT.items():
                    if claim.unit == unit and claim.observed_at is not None and isinstance(claim.value, Fraction):
                        samples.setdefault(claim.observed_at, {})[quantity] = claim.value
            subject_payloads.append((received, tuple(sorted(instants))))
            if last_s is None or received >= last_s:
                last_s, last_sq = received, header.sq
        elif role == REFERENCE:
            parsed = decode(a_ref, body)
            ident = meter_identity(parsed)
            if ident is None or ident.dev != ref.get("device"):
                return None, "S-1:identity"
            fws.add(ident.fw)
            boots.add(ident.boot)
            devs.add(ident.dev)
            for claim in parsed.claims:
                if claim.resource_id != resource_id:
                    return None, "S-1:identity"
                if claim.property == "meter_power_w" and claim.observed_at is not None and isinstance(claim.value, Fraction):
                    readings[claim.observed_at] = claim.value
            last_r = received if last_r is None or received > last_r else last_r
        else:
            return None, "S-1:format"
    if len(fvs) != 1 or len(fws) != 1 or len(boots) != 1 or last_s is None or last_r is None:
        return None, "S-1:identity"
    return _Read(samples, readings, fvs.pop(), fws.pop(), boots.pop(), devs.pop(), last_s, last_r, last_sq,
                 tuple(sorted(subject_payloads))), ""


def _periods(case: dict) -> dict[str, tuple[datetime, datetime]] | None:
    try:
        out = {name: (utc(a), utc(b)) for name, (a, b) in case["periods"].items()}
    except Exception:
        return None
    return out if all(a < b for a, b in out.values()) else None


def in_force(view: EvidenceView, adapters: dict, case: dict, read: _Read, *, subject_instant: datetime,
             subject_received: datetime, subject_mapping: Proposal, reference_received: datetime,
             reference_mapping: Proposal, device: str, periods: dict) -> str | None:
    """S-8: None if the case is in force for this sample, else the expiry signal found."""
    end = max(b for _, b in periods.values())
    if not end < subject_instant <= end + timedelta(seconds=P.CASE_MAX_AGE_S):
        return "age"
    subj, ref = case["subject"], case["reference"]
    if (subject_mapping.source_id, subject_mapping.schema_version, subject_mapping.revision) != \
            (subj["source_id"], str(subj["schema_version"]), int(subj["revision"])) or not view.approved(subject_mapping.mapping_id):
        return "mapping_change"
    if (reference_mapping.source_id, reference_mapping.schema_version, reference_mapping.revision) != \
            (ref["source_id"], str(ref["schema_version"]), int(ref["revision"])) or not view.approved(reference_mapping.mapping_id):
        return "mapping_change"
    # The CW-3: its frames received after the case ended (its last period end, or its last subject payload if earlier), up
    # to the subject's frame.  Payloads a case carries after its periods never move that start (section 8: they are ignored).
    start = min(end, read.last_subject_receipt)
    previous_sq = read.last_subject_sq
    # The receipt-gap chain starts from the case's last subject payload that carries a sample inside a period: payloads
    # outside every period are ignored (section 8), so appended payloads cannot move it.  Every ledger frame received after
    # it is gap-checked against the one before.
    in_period = [received for received, instants in read.subject_payloads
                 if any(a <= t <= b for t in instants for a, b in periods.values())]
    anchor = max(in_period, default=start)
    previous_receipt = anchor
    frames = sorted((r for r in view.raws.values() if r.source_id == subject_mapping.source_id and r.received_at <= subject_received),
                    key=lambda r: (r.received_at, r.seq))
    for raw in frames:
        header = cw3_header(raw.body)
        if header is None or header.device != device:
            continue
        after = raw.received_at > start                                 # restart signals count only after the case ended
        if after and (header.ftype == "H" or header.reset_reason):
            return "restart"
        if after and header.sq == 0 and previous_sq != 65535:
            return "restart"
        if raw.received_at > anchor:
            if (raw.received_at - previous_receipt).total_seconds() > P.CASE_FRAME_GAP_S:
                return "restart"
            previous_receipt = raw.received_at
        if after and header.fv != read.fv:
            return "firmware_change"
        previous_sq = header.sq
    if (subject_received - previous_receipt).total_seconds() > P.CASE_FRAME_GAP_S:
        return "restart"
    # The RM-1: readings of the reference source received after the case ended, up to the candidate.
    adapter = checked_adapter(adapters, reference_mapping.adapter_ref, reference_mapping.adapter_sha256)
    start = min(end, read.last_reference_receipt)
    readings = sorted((r for r in view.raws.values() if r.source_id == reference_mapping.source_id
                       and start < r.received_at <= reference_received), key=lambda r: (r.received_at, r.seq))
    for raw in readings:
        ident = meter_identity(decode(adapter, raw.body)) if adapter is not None else None
        if ident is None:
            continue
        if ident.dev != read.meter_dev:
            return "device_change"
        if ident.boot != read.meter_boot:
            return "restart"
        if ident.fw != read.meter_fw:
            return "firmware_change"
    return None


def _members(read: _Read, period: tuple[datetime, datetime]) -> tuple[list[dict], list[Fraction]]:
    a, b = period
    o_s, o_m, w = (timedelta(seconds=x) for x in (P.SUBJECT_CLOCK_OFFSET_S, P.REFERENCE_CLOCK_OFFSET_S, P.REFERENCE_WINDOW_S))
    samples = [v for t, v in sorted(read.samples.items()) if a + o_s <= t <= b - o_s]
    readings = [v for t, v in sorted(read.readings.items()) if a <= t - w - o_m and t + o_m <= b]
    return samples, readings


def _mean(values: Iterable[Fraction]) -> Fraction:
    values = list(values)
    return sum(values, Fraction(0)) / len(values)


def _interval(num: Fraction, den: Fraction, delta: Fraction) -> tuple[Fraction, Fraction] | None:
    try:
        return P.ratio_interval(num, den, delta, H)
    except ValueError:
        return None


def judge(view: EvidenceView, adapters: dict, sha: str, case: dict, *, resource_id: str, device: str,
          subject_instant: datetime, subject_received: datetime, subject_mapping: Proposal, reference_received: datetime,
          reference_mapping: Proposal) -> Verdict:
    """One case for one sample, in the registered order; the first failing rule decides."""
    kind = case.get("kind")
    read, why = _read(view, adapters, case, resource_id)
    if read is None and why != NO_PAYLOADS:
        return _unverifiable(sha, case, why)
    periods = _periods(case)
    if periods is None:
        return _unverifiable(sha, case, "S-1:periods")
    names = ("A1", "B", "A2") if kind == "separation" else ("A", "B") if kind == "common_response" else None
    if names is None or set(periods) != set(names):
        return _unverifiable(sha, case, "S-1:periods")
    if kind == "separation":
        element, instrument = case.get("element"), case.get("perturbed")
        try:
            kappa = Fraction(case.get("kappa"))
        except (TypeError, ValueError):
            return _unverifiable(sha, case, "S-1:kappa")
        if element not in P.ELEMENTS or instrument not in P.INSTRUMENTS or kappa != P.PERTURBATION[element]:
            return _unverifiable(sha, case, "S-1:kappa")
    if read is None:                                                   # S-1: an assertion, neither evidence nor a failure
        return Verdict(sha, kind, case.get("perturbed"), case.get("element"), "asserted", NO_PAYLOADS)
    expired = in_force(view, adapters, case, read, subject_instant=subject_instant, subject_received=subject_received,
                       subject_mapping=subject_mapping, reference_received=reference_received,
                       reference_mapping=reference_mapping, device=device, periods=periods)
    if expired is not None:
        return Verdict(sha, kind, case.get("perturbed"), case.get("element"), "not_in_force", f"S-8:{expired}")
    # S-2: period lengths, members, the reading floor
    members = {}
    for name in names:
        a, b = periods[name]
        if (b - a).total_seconds() < P.CASE_MIN_PERIOD_S:
            return _unverifiable(sha, case, "S-2:length")
        samples, readings = _members(read, periods[name])
        samples = [s for s in samples if "power" in s]
        if len(samples) < P.CASE_MIN_SUBJECT_SAMPLES or len(readings) < P.CASE_MIN_REFERENCE_WINDOWS:
            return _unverifiable(sha, case, "S-2:members")
        if any(r < P.CASE_MIN_READING_W for r in readings):
            return _unverifiable(sha, case, "S-2:floor")
        members[name] = (samples, readings)
    d = P.case_deltas()
    delta = {(SUBJECT, "power"): d["subject_power"], (REFERENCE, "power"): d["reference_power"],
             (SUBJECT, "current"): d["subject_current"], (SUBJECT, "voltage"): d["subject_voltage"]}

    def mean(name: str, instrument: str, quantity: str) -> Fraction | None:
        samples, readings = members[name]
        if instrument == REFERENCE:
            return _mean(readings)
        values = [s[quantity] for s in samples if quantity in s]
        return _mean(values) if values else None

    if kind == "common_response":                                      # S-7
        intervals, points = {}, []
        for instrument in (SUBJECT, REFERENCE):
            a, b = mean("A", instrument, "power"), mean("B", instrument, "power")
            iv = _interval(b, a, delta[(instrument, "power")])
            if iv is None:
                return _unverifiable(sha, case, "S-7:interval")
            intervals[instrument] = iv
            points.append(b / a)
        if not any(p >= P.CASE_STEP or p <= 1 / P.CASE_STEP for p in points):
            return _unverifiable(sha, case, "S-7:step")
        (lo1, hi1), (lo2, hi2) = intervals[SUBJECT], intervals[REFERENCE]
        if max(lo1, lo2) <= min(hi1, hi2):
            return Verdict(sha, kind, None, None, "passes", "S-7")
        return Verdict(sha, kind, None, None, "fails", "S-7")

    other = REFERENCE if instrument == SUBJECT else SUBJECT
    for inst in (SUBJECT, REFERENCE):                                  # S-3
        a1, a2 = mean("A1", inst, "power"), mean("A2", inst, "power")
        iv = _interval(a2, a1, delta[(inst, "power")])
        if iv is None or not iv[0] <= 1 <= iv[1]:
            return _unverifiable(sha, case, "S-3")

    def ratio(inst: str, quantity: str) -> tuple[Fraction, Fraction] | None:
        a1, a2, b = (mean(n, inst, quantity) for n in ("A1", "A2", "B"))
        if a1 is None or a2 is None or b is None:
            return None
        return _interval(b, (a1 + a2) / 2, delta[(inst, quantity)])

    iv = ratio(other, "power")                                         # S-6
    if iv is None:
        return _unverifiable(sha, case, "S-6:interval")
    if not iv[0] <= 1 <= iv[1]:
        return Verdict(sha, kind, instrument, element, "fails", "S-6")
    moved = lambda v: v is not None and (v[0] > 1 if kappa > 0 else v[1] < 1)        # noqa: E731
    if not moved(ratio(instrument, "power")):                          # S-4
        return _unverifiable(sha, case, "S-4")
    if instrument == SUBJECT:
        if not moved(ratio(SUBJECT, P.MOVES[element])):
            return _unverifiable(sha, case, "S-4")
        still = ratio(SUBJECT, P.STAYS[element])                       # S-5
        if still is None or not still[0] <= 1 <= still[1]:
            return _unverifiable(sha, case, "S-5")
    return Verdict(sha, kind, instrument, element, "passes", "S-4")
