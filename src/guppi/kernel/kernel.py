"""EvidenceKernel: the public face of the evidence contract.

Everything that happens is first an append to the ledger.  Interpretation rows and typed observations are
*derived* from the ledger by ``_apply`` and can be rebuilt from it alone (``rebuild_into``); projections are
computed on demand and never stored.  The kernel never imports a source: adapters are injected by the caller.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from . import store
from .contract import (
    Adapter, ConformanceCase, ConformanceFailure, GovernanceError, IngestReceipt, ProvenanceChain,
    QuarantineEntry, Reason, ResourceSpec, SourceMapping, StateProjection, ValueType, canon_json,
    from_us, mapping_from_dict, mapping_to_dict, resource_to_dict, to_us,
)
from .interpret import Candidate, Verdict, interpret_payload, module_sha256, run_conformance
from .project import load_resources, project as _project


def _case_record(case: ConformanceCase) -> dict:
    """What an approval rested on, kept in the ledger: where the independent values came from, and which payload they describe."""
    return {"provenance": case.provenance, "payload_sha256": hashlib.sha256(case.payload).hexdigest(),
            "received_at_us": to_us(case.received_at), "expected": len(case.expect)}


def _cases_sha256(cases: Sequence[ConformanceCase]) -> str:
    h = hashlib.sha256()
    for c in cases:
        h.update(canon_json([hashlib.sha256(c.payload).hexdigest(), to_us(c.received_at), c.provenance,
                             [[e.resource_id, e.property, str(e.value), None if e.observed_at is None else to_us(e.observed_at),
                               None if e.before_receipt is None else e.before_receipt // timedelta(microseconds=1)] for e in c.expect]]))
    return h.hexdigest()


class EvidenceKernel:
    def __init__(self, db_path: str | Path, clock: Callable[[], datetime], adapters: Mapping[str, Adapter] | None = None,
                 *, max_future_skew_s: int = 300):
        self._conn = store.connect(db_path)
        self._clock = clock
        self._adapters: dict[str, Adapter] = dict(adapters or {})
        self._skew_us = max_future_skew_s * 1_000_000

    def close(self) -> None:
        self._conn.close()

    def install_adapter(self, adapter_ref: str, adapter: Adapter) -> None:
        """Make operator-installed adapter code available at runtime.  Installing grants nothing: a mapping must still be approved,
        and an instance whose code or configuration differs from the one pinned at proposal is never run (ADAPTER_CODE_CHANGED)."""
        self._adapters[adapter_ref] = adapter

    # ------------------------------------------------------------------ small helpers

    def _now_us(self) -> int:
        return to_us(self._clock())

    def _event(self, kind: str, body: Mapping[str, Any], *, source_id: str | None = None) -> tuple[int, int, bytes]:
        at_us, payload = self._now_us(), canon_json(body)
        return store.append(self._conn, at_us=at_us, kind=kind, source_id=source_id, body=payload), at_us, payload

    def _status(self, mapping_id: int) -> str | None:
        row = self._conn.execute("SELECT status FROM mapping_status WHERE mapping_id = ? ORDER BY at_seq DESC LIMIT 1", (mapping_id,)).fetchone()
        return row[0] if row else None

    def _mapping(self, mapping_id: int) -> tuple[SourceMapping, str]:
        row = self._conn.execute("SELECT spec, adapter_sha256 FROM mapping WHERE mapping_id = ?", (mapping_id,)).fetchone()
        if not row:
            raise GovernanceError(f"no mapping {mapping_id}")
        return mapping_from_dict(json.loads(row[0])), row[1]

    def _resources(self) -> dict[str, ResourceSpec]:
        return load_resources(self._conn, 1 << 62)

    def _approved_candidates(self, source_id: str) -> list[Candidate]:
        out = []
        for mapping_id, spec, sha in self._conn.execute("SELECT mapping_id, spec, adapter_sha256 FROM mapping WHERE source_id = ? ORDER BY mapping_id", (source_id,)):
            if self._status(mapping_id) == "approved":
                out.append(Candidate(mapping_id, mapping_from_dict(json.loads(spec)), sha))
        return out

    @staticmethod
    def _require(actor: str, rationale: str | None = "-") -> None:
        if not actor or not actor.strip() or not rationale or not rationale.strip():
            raise GovernanceError("an actor (and, where asked, a rationale) is required")

    # ------------------------------------------------------------------ governance

    def register_resource(self, spec: ResourceSpec, actor: str) -> int:
        self._require(actor)
        encoded = canon_json(resource_to_dict(spec)).decode("ascii")
        existing = self._conn.execute("SELECT at_seq, spec FROM resource WHERE resource_id = ?", (spec.resource_id,)).fetchone()
        if existing:
            if existing[1] != encoded:
                raise GovernanceError(f"resource {spec.resource_id!r} is already registered with a different spec (identity is immutable)")
            return existing[0]
        with store.transaction(self._conn):
            seq, at_us, body = self._event("resource_registered", {"actor": actor, "spec": resource_to_dict(spec)})
            self._apply(seq, at_us, "resource_registered", None, body)
        return seq

    def register_source(self, source_id: str, description: str, actor: str) -> int:
        self._require(actor)
        if not source_id:
            raise GovernanceError("source_id is required")
        existing = self._conn.execute("SELECT at_seq, description FROM source WHERE source_id = ?", (source_id,)).fetchone()
        if existing:
            if existing[1] != description:
                raise GovernanceError(f"source {source_id!r} is already registered with a different description")
            return existing[0]
        with store.transaction(self._conn):
            seq, at_us, body = self._event("source_registered", {"actor": actor, "description": description}, source_id=source_id)
            self._apply(seq, at_us, "source_registered", source_id, body)
        return seq

    def propose_mapping(self, mapping: SourceMapping, actor: str) -> int:
        """Propose what a source's fields mean.  Proposing grants nothing: the mapping must still be approved."""
        self._require(actor)
        if not self._conn.execute("SELECT 1 FROM source WHERE source_id = ?", (mapping.source_id,)).fetchone():
            raise GovernanceError(f"source {mapping.source_id!r} is not registered: identity comes before meaning")
        adapter = self._adapters.get(mapping.adapter_ref)
        if adapter is None:
            raise GovernanceError(f"no adapter installed as {mapping.adapter_ref!r}")
        resources = self._resources()
        for (rid, prop), target in mapping.targets.items():
            spec = resources.get(rid).properties.get(prop) if rid in resources else None
            if spec is None:
                raise GovernanceError(f"target {rid}.{prop} is not a declared resource property")
            if target.ttl_seconds is not None and target.ttl_seconds > spec.max_ttl_seconds:
                raise GovernanceError(f"target {rid}.{prop}: ttl {target.ttl_seconds}s exceeds the property's {spec.max_ttl_seconds}s (a mapping may only shorten it)")
            if spec.value_type is ValueType.NUMBER and not target.accepted_units:
                raise GovernanceError(f"target {rid}.{prop}: a numeric target must declare its accepted units")
            if spec.value_type is not ValueType.NUMBER and target.accepted_units:
                raise GovernanceError(f"target {rid}.{prop}: only numeric targets carry units")
        for (other_spec,) in self._conn.execute("SELECT spec FROM mapping WHERE source_id = ? AND schema_version = ?", (mapping.source_id, mapping.schema_version)):
            if mapping_from_dict(json.loads(other_spec)).revision == mapping.revision:
                raise GovernanceError(f"revision {mapping.revision} of {mapping.source_id!r} schema {mapping.schema_version!r} already exists: "
                                      "a revision names one meaning, so a changed meaning needs a new revision")
        try:
            sha = module_sha256(adapter)
        except Exception as exc:
            raise GovernanceError(f"cannot fingerprint adapter {mapping.adapter_ref!r}: {exc}") from exc
        with store.transaction(self._conn):
            seq, at_us, body = self._event("mapping_proposed", {"actor": actor, "mapping": mapping_to_dict(mapping), "adapter_sha256": sha},
                                           source_id=mapping.source_id)
            self._apply(seq, at_us, "mapping_proposed", mapping.source_id, body)
        return seq

    def approve_mapping(self, mapping_id: int, actor: str, rationale: str, cases: Sequence[ConformanceCase]) -> int:
        """Establish meaning explicitly.  Requires reproducing independently known values; otherwise the attempt is recorded and refused."""
        self._require(actor, rationale)
        cases = tuple(cases)
        if not cases:
            raise GovernanceError("approval requires at least one conformance case of independently known values")
        if not all(isinstance(c.provenance, str) and c.provenance.strip() for c in cases):
            raise GovernanceError("every conformance case must state the provenance of its independently known values")
        mapping, pinned = self._mapping(mapping_id)
        if self._status(mapping_id) != "proposed":
            raise GovernanceError(f"mapping {mapping_id} is {self._status(mapping_id)!r}, not 'proposed'")
        adapter = self._adapters.get(mapping.adapter_ref)
        failures: list[str] = []
        if adapter is None:
            failures.append(f"adapter {mapping.adapter_ref!r} is not installed")
        else:
            try:
                if module_sha256(adapter) != pinned:
                    failures.append("adapter code changed since the mapping was proposed")
            except Exception as exc:
                failures.append(f"cannot fingerprint adapter: {exc}")
        coverage: dict = {}
        if not failures:
            failures, coverage = run_conformance(mapping, adapter, cases, self._resources(), self._skew_us)
        cases_sha = _cases_sha256(cases)
        if failures:
            with store.transaction(self._conn):
                self._event("mapping_approval_denied", {"mapping_id": mapping_id, "actor": actor, "rationale": rationale, "cases_sha256": cases_sha,
                                                        "cases": [_case_record(c) for c in cases], "coverage": coverage, "failures": failures},
                            source_id=mapping.source_id)
            raise ConformanceFailure(failures)
        for other_id, other_spec in self._conn.execute("SELECT mapping_id, spec FROM mapping WHERE source_id = ? AND mapping_id != ?", (mapping.source_id, mapping_id)):
            other = mapping_from_dict(json.loads(other_spec))
            if other.schema_version == mapping.schema_version and other.overlaps(mapping) and self._status(other_id) == "approved":
                raise GovernanceError(f"mapping {other_id} is already approved for {mapping.source_id!r} schema {mapping.schema_version!r} "
                                      "over an overlapping validity period; revoke it or narrow the periods first")
        with store.transaction(self._conn):
            seq, at_us, body = self._event("mapping_approved", {"mapping_id": mapping_id, "actor": actor, "rationale": rationale, "revision": mapping.revision,
                                                                "cases_sha256": cases_sha, "case_count": len(cases),
                                                                "cases": [_case_record(c) for c in cases], "coverage": coverage}, source_id=mapping.source_id)
            self._apply(seq, at_us, "mapping_approved", mapping.source_id, body)
        return seq

    def revoke_mapping(self, mapping_id: int, actor: str, rationale: str) -> int:
        self._require(actor, rationale)
        mapping, _ = self._mapping(mapping_id)
        if self._status(mapping_id) not in ("proposed", "approved"):
            raise GovernanceError(f"mapping {mapping_id} is already {self._status(mapping_id)!r}")
        with store.transaction(self._conn):
            seq, at_us, body = self._event("mapping_revoked", {"mapping_id": mapping_id, "actor": actor, "rationale": rationale}, source_id=mapping.source_id)
            self._apply(seq, at_us, "mapping_revoked", mapping.source_id, body)
        return seq

    # ------------------------------------------------------------------ observe

    def ingest(self, source_id: str, payload: bytes) -> IngestReceipt:
        """Commit the raw bytes first (evidence before interpretation), then derive.  A crash between the two leaves the raw visible as UNINTERPRETED."""
        if not isinstance(source_id, str) or not source_id:
            raise ValueError("source_id must be a non-empty string")
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            raise TypeError("payload must be bytes")
        payload = bytes(payload)
        at_us = self._now_us()
        with store.transaction(self._conn):
            seq = store.append(self._conn, at_us=at_us, kind="raw", source_id=source_id, body=payload)
        with store.transaction(self._conn):
            verdict, obs_ids = self._derive_raw(seq, seq, at_us, source_id, payload, only_mapping=None)
        return IngestReceipt(seq, verdict.disposition, verdict.reasons, tuple(obs_ids))

    def reinterpret(self, raw_seqs: Sequence[int], *, actor: str, mapping_id: int | None = None) -> int:
        """Explicitly re-derive raws (e.g. after a mapping is approved).  Creates NEW interpretations; nothing is edited."""
        self._require(actor)
        seqs = sorted(set(raw_seqs))
        if not seqs:
            raise GovernanceError("no raw sequence numbers given")
        for s in seqs:
            row = self._conn.execute("SELECT kind, source_id, at_us FROM ledger WHERE seq = ?", (s,)).fetchone()
            if not row or row[0] != "raw":
                raise GovernanceError(f"seq {s} is not a raw payload")
            if mapping_id is not None:
                mapping, _ = self._mapping(mapping_id)
                if self._status(mapping_id) != "approved":
                    raise GovernanceError(f"mapping {mapping_id} is not approved")
                if row[1] != mapping.source_id:
                    raise GovernanceError(f"seq {s} came from {row[1]!r}, mapping {mapping_id} is for {mapping.source_id!r}")
                if not mapping.valid_at(row[2]):
                    raise GovernanceError(f"seq {s} was received outside mapping {mapping_id}'s validity period")
        with store.transaction(self._conn):
            seq, at_us, body = self._event("reinterpret", {"actor": actor, "mapping_id": mapping_id, "raw_seqs": seqs})
            self._apply(seq, at_us, "reinterpret", None, body)
        return seq

    # ------------------------------------------------------------------ derivation (a pure function of ledger events, in seq order)

    def _apply(self, seq: int, at_us: int, kind: str, source_id: str | None, body: bytes) -> None:
        if kind == "raw":
            self._derive_raw(seq, seq, at_us, source_id, body, only_mapping=None)
            return
        data = json.loads(body)
        if kind == "resource_registered":
            self._conn.execute("INSERT INTO resource(resource_id, at_seq, spec) VALUES (?,?,?)",
                               (data["spec"]["resource_id"], seq, canon_json(data["spec"]).decode("ascii")))
        elif kind == "source_registered":
            self._conn.execute("INSERT INTO source(source_id, at_seq, description) VALUES (?,?,?)", (source_id, seq, data["description"]))
        elif kind == "mapping_proposed":
            m = data["mapping"]
            self._conn.execute("INSERT INTO mapping(mapping_id, source_id, schema_version, adapter_ref, adapter_sha256, spec) VALUES (?,?,?,?,?,?)",
                               (seq, m["source_id"], m["schema_version"], m["adapter_ref"], data["adapter_sha256"], canon_json(m).decode("ascii")))
            self._conn.execute("INSERT INTO mapping_status(mapping_id, at_seq, status) VALUES (?,?, 'proposed')", (seq, seq))
        elif kind in ("mapping_approved", "mapping_revoked"):
            self._conn.execute("INSERT INTO mapping_status(mapping_id, at_seq, status) VALUES (?,?,?)",
                               (data["mapping_id"], seq, "approved" if kind == "mapping_approved" else "revoked"))
        elif kind == "reinterpret":
            for raw_seq in data["raw_seqs"]:
                raw_at_us, raw_source, raw_body = self._conn.execute("SELECT at_us, source_id, body FROM ledger WHERE seq = ?", (raw_seq,)).fetchone()
                self._derive_raw(raw_seq, seq, raw_at_us, raw_source, raw_body, only_mapping=data["mapping_id"])
        # mapping_approval_denied is audit-only: nothing is derived from it

    def _derive_raw(self, raw_seq: int, event_seq: int, received_us: int, source_id: str, payload: bytes,
                    *, only_mapping: int | None) -> tuple[Verdict, list[int]]:
        candidates = self._approved_candidates(source_id)
        if only_mapping is not None:
            candidates = [c for c in candidates if c.mapping_id == only_mapping]
        verdict = interpret_payload(
            payload, source_registered=bool(self._conn.execute("SELECT 1 FROM source WHERE source_id = ?", (source_id,)).fetchone()),
            candidates=candidates, adapters=self._adapters, resources=self._resources(),
            received_us=received_us, max_future_skew_us=self._skew_us,
        )
        cur = self._conn.execute(
            "INSERT INTO interpretation(at_seq, raw_seq, mapping_id, adapter_sha256, disposition, reasons, declared_version, unmapped) VALUES (?,?,?,?,?,?,?,?)",
            (event_seq, raw_seq, verdict.mapping_id, verdict.adapter_sha256, verdict.disposition.value,
             canon_json([r.value for r in verdict.reasons]).decode("ascii"), verdict.declared_version, canon_json(dict(verdict.unmapped)).decode("ascii")))
        interp_id, obs_ids = cur.lastrowid, []
        for d in verdict.observations:
            obs = self._conn.execute(
                "INSERT INTO observation(interp_id, raw_seq, at_seq, source_id, mapping_id, resource_id, property, value, unit, reported_value, reported_unit, "
                "observed_at_us, observed_at_raw, observed_earliest_us, observed_latest_us, time_basis, received_at_us, quality, reasons, uncertainties, "
                "ttl_seconds, basis) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (interp_id, raw_seq, event_seq, source_id, verdict.mapping_id, d.resource_id, d.property, d.value_text, d.unit,
                 d.reported_text, d.reported_unit, d.observed_at_us,
                 d.observed_at_raw, d.observed_earliest_us, d.observed_latest_us, d.time_basis.value, received_us, d.quality.value,
                 canon_json([r.value for r in d.reasons]).decode("ascii"), canon_json([r.value for r in d.uncertainties]).decode("ascii"),
                 d.ttl_seconds, d.basis.value))
            obs_ids.append(obs.lastrowid)
        return verdict, obs_ids

    # ------------------------------------------------------------------ read

    @property
    def last_seq(self) -> int:
        return self._conn.execute("SELECT COALESCE(MAX(seq), 0) FROM ledger").fetchone()[0]

    def mapping_status(self, mapping_id: int) -> str | None:
        """'proposed' | 'approved' | 'revoked' (None if there is no such mapping)."""
        return self._status(mapping_id)

    def events(self, kind: str | None = None) -> list[dict]:
        """Read-only audit view of the ledger.  Raw payload bodies are returned as bytes; governance bodies as parsed JSON."""
        sql, args = "SELECT seq, at_us, kind, source_id, body FROM ledger", ()
        if kind is not None:
            sql, args = sql + " WHERE kind = ?", (kind,)
        return [{"seq": seq, "at": from_us(at_us), "kind": k, "source_id": sid, "body": body if k == "raw" else json.loads(body)}
                for seq, at_us, k, sid, body in self._conn.execute(sql + " ORDER BY seq", args)]

    def project(self, resource_id: str, prop: str, *, now: datetime, upto_seq: int | None = None) -> StateProjection:
        return _project(self._conn, resource_id, prop, now=now, upto_seq=self.last_seq if upto_seq is None else upto_seq)

    def project_all(self, *, now: datetime, upto_seq: int | None = None) -> list[StateProjection]:
        upto = self.last_seq if upto_seq is None else upto_seq
        return [_project(self._conn, rid, prop, now=now, upto_seq=upto)
                for rid, res in sorted(load_resources(self._conn, upto).items()) for prop in sorted(res.properties)]

    def quarantine_inspect(self, source_id: str | None = None) -> list[QuarantineEntry]:
        """Read-only view of everything not trusted: quarantined payloads and raws whose derivation has not run."""
        sql = ("SELECT l.seq, l.source_id, l.at_us, l.body, l.body_sha256, i.interp_id, i.reasons FROM ledger l "
               "LEFT JOIN interpretation i ON i.interp_id = (SELECT MAX(interp_id) FROM interpretation WHERE raw_seq = l.seq) "
               "WHERE l.kind = 'raw' AND (i.interp_id IS NULL OR i.disposition = 'quarantined')")
        args: tuple = ()
        if source_id is not None:
            sql, args = sql + " AND l.source_id = ?", (source_id,)
        out = []
        for seq, sid, at_us, body, sha, interp_id, reasons in self._conn.execute(sql + " ORDER BY l.seq", args):
            codes = (Reason.UNINTERPRETED,) if interp_id is None else tuple(Reason(r) for r in json.loads(reasons))
            out.append(QuarantineEntry(seq, sid, from_us(at_us), codes, body, sha))
        return out

    def explain(self, obs_id: int) -> ProvenanceChain:
        """Walk observation -> interpretation -> raw -> source registration -> mapping -> approvals."""
        c = self._conn
        c.row_factory = sqlite3.Row
        try:
            obs = c.execute("SELECT * FROM observation WHERE obs_id = ?", (obs_id,)).fetchone()
            if obs is None:
                raise KeyError(f"no observation {obs_id}")
            interp = c.execute("SELECT * FROM interpretation WHERE interp_id = ?", (obs["interp_id"],)).fetchone()
            raw = c.execute("SELECT seq, at_us, kind, source_id, body_sha256, row_hash FROM ledger WHERE seq = ?", (obs["raw_seq"],)).fetchone()
            src = c.execute("SELECT l.seq, l.at_us, l.body FROM source s JOIN ledger l ON l.seq = s.at_seq WHERE s.source_id = ?", (obs["source_id"],)).fetchone()
            mapping = c.execute("SELECT l.seq, l.at_us, l.body FROM mapping m JOIN ledger l ON l.seq = m.mapping_id WHERE m.mapping_id = ?", (obs["mapping_id"],)).fetchone()
            approvals = [dict(r) for r in c.execute(
                "SELECT seq, at_us, kind, body FROM ledger WHERE kind IN ('mapping_approved', 'mapping_approval_denied', 'mapping_revoked') ORDER BY seq")]
        finally:
            c.row_factory = None
        mine = tuple({**a, "body": json.loads(a["body"])} for a in approvals if json.loads(a["body"])["mapping_id"] == obs["mapping_id"])
        evt = lambda r: None if r is None else {"seq": r["seq"], "at": from_us(r["at_us"]), "body": json.loads(r["body"])}   # noqa: E731
        return ProvenanceChain(
            observation={**dict(obs), "reasons": json.loads(obs["reasons"])}, interpretation={**dict(interp), "reasons": json.loads(interp["reasons"])},
            raw={**dict(raw), "received_at": from_us(raw["at_us"])}, source_registration=evt(src), mapping=evt(mapping), approvals=mine)

    # ------------------------------------------------------------------ integrity

    def verify_chain(self) -> int | None:
        return store.verify_chain(self._conn)

    def diagnostics(self) -> dict:
        return store.diagnostics(self._conn)

    def rebuild_into(self, db_path: str | Path) -> "EvidenceKernel":
        """Copy ONLY the ledger into a fresh database and re-derive everything from it, in seq order."""
        other = EvidenceKernel(db_path, self._clock, self._adapters, max_future_skew_s=self._skew_us // 1_000_000)
        if other.last_seq:
            raise GovernanceError("rebuild target must be an empty database")
        for row in self._conn.execute(f"SELECT {store.LEDGER_COLUMNS} FROM ledger ORDER BY seq").fetchall():
            seq, at_us, kind, source_id, body = row[:5]
            with store.transaction(other._conn):
                store.copy_row(other._conn, row)
                other._apply(seq, at_us, kind, source_id, body)
        return other
