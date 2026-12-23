"""The offline DI-0 flow, stage by stage, each role doing only its own part (proposal sections 3, 7).

discover (records from an offline export) → research (replay fetcher behind the proxy policy) → extract (deterministic) → the registrar
writes a passport version.  Stage 1→2 is automatic; 2→3 and 3→4 still need verified approvals through ``Registrar.request_transition``;
nothing here can supply one.
"""
from __future__ import annotations

from . import extract, identity, inventory, outbound
from . import passport as pp
from .registrar import Registrar
from .research import Researcher, ResearchResult

TV_QUESTIONS = ("OBSERVE power_state", "OBSERVE standby_representation", "OBSERVE off_representation")


def discover(export: dict, enrolled=(), trust: identity.TrustPolicy | None = None) -> identity.Reconciliation:
    records, rejected = inventory.load_ha_export_with_report(export)
    try:
        it = iter(enrolled)
    except TypeError:
        enrolled = []                                    # not iterable (None, int, ...): reconcile treats a non-list enrolled as none
    else:
        enrolled = list(it)                              # generators are materialized, as before; errors raised mid-iteration propagate
    rec = identity.reconcile(records, enrolled, trust)
    rec.input_rejected = rejected                        # final narrow review R6: nothing the loader could not map disappears silently
    return rec


def subject_records(seed_id: str, rec: identity.Reconciliation) -> list[dict]:
    """The seed record and every record that has a listed pair with it.  Listing is not merging: statuses travel with the passport."""
    linked = {x for pair in rec.pairs for x in pair if seed_id in pair}
    return [r for r in rec.records if r["record_id"] == seed_id or r["record_id"] in linked]


def subject_reconciliation(seed_id: str, rec: identity.Reconciliation) -> identity.Reconciliation:
    """The part of a reconciliation a passport is written from, with what admission skipped (review C4: it was dropped here)."""
    return identity.Reconciliation(pairs={p: s for p, s in rec.pairs.items() if seed_id in p},
                                   flags={k: v for k, v in rec.flags.items()}, records=subject_records(seed_id, rec),
                                   skipped=dict(rec.skipped), skipped_by_source=dict(rec.skipped_by_source),
                                   overshared=list(rec.overshared), input_rejected=dict(rec.input_rejected))


def research(researcher: Researcher, subject_id: str, seed: dict) -> ResearchResult:
    return researcher.research(subject_id, outbound.outbound_tokens(seed))


def extract_all(result: ResearchResult) -> tuple[list[dict], dict[str, set[str]]]:
    claims, flags = [], {}
    for s in result.snapshots:
        c, f = extract.parse_document(s)
        claims.extend(c)
        flags[s.snapshot_id] = f
    return claims, flags


def write_passport(registrar: Registrar, subject_id: str, rec: identity.Reconciliation, seed_id: str, result: ResearchResult,
                   *, all_snapshots=None, questions=TV_QUESTIONS, policy=None) -> dict:
    """Compose sections from the evidence and have the registrar write them: version 1 for a new subject, else the next version with
    a computed change log."""
    sub = subject_reconciliation(seed_id, rec)
    snaps = list(all_snapshots) if all_snapshots is not None else result.snapshots
    claims = []
    for s in snaps:
        claims.extend(extract.parse_document(s)[0])
    unavailable = [e["url"] for e in result.events if e["event"] == "SOURCE_UNAVAILABLE"]
    try:
        prev = registrar.passport_version(subject_id)
    except KeyError:
        prev = None
    previous_sections = prev["sections"] if prev else None
    sections = pp.compose(sub.records, sub, claims, snapshots=snaps, unavailable_urls=unavailable, previous=previous_sections,
                          policy=policy, questions=questions)
    if prev is None:
        return registrar.new_subject(subject_id, sections)
    doc_changes = [c for c in registrar_document_changes(prev["sections"], sections)]
    return registrar.append_passport_version(subject_id, sections, pp.change_log(previous_sections, sections, doc_changes))


def registrar_document_changes(old: dict, new: dict) -> list[dict]:
    old_by_url = {}
    for d in old["documents"]:
        old_by_url.setdefault((d["url"], d["source_id"]), set()).add(d.get("content_id"))
    out: list[dict] = []
    for d in new["documents"]:
        before = old_by_url.get((d["url"], d["source_id"]))
        if before is not None and None not in before and d.get("content_id") not in before:   # review F6: unknown -> no claim        # a re-fetch of the same bytes is not a revision
            out.append({"kind": "DOCUMENT_REVISED", "url": d["url"], "old": sorted(before), "new": d["content_id"]})
        if "SOURCE_UNAVAILABLE" in d["flags"]:
            out.append({"kind": "SOURCE_UNAVAILABLE", "url": d["url"], "snapshot_id": d["snapshot_id"]})
    return out
