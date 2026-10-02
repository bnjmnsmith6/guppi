"""EvidenceKernel: the public face of the evidence contract.

Everything that happens is first an append to the ledger.  Interpretation rows and typed observations are *derived*:
each derivation is recorded in full in the ledger (a ``derivation`` record, in the same transaction), and the derived
tables live only in this connection's memory.  Opening a kernel verifies the ledger (integrity, schema, hash chain),
restores every derived table from the records, and then RECONCILES: it re-derives each restored derivation from the raw
evidence, with the governance in force at that point of the ledger, and requires it to equal its record (a mismatch
refuses the open).  A derivation that cannot be re-derived yet - its adapter is not installed - stays restored but
unverified: projections that rest on it carry DERIVATION_UNVERIFIED and are not actionable until ``install_adapter``
supplies the adapter and the derivation reproduces.  So a derived value is never served as actionable after a restart
unless this process has reproduced it from the evidence.  ``rebuild_into`` is the same reconciliation into a fresh file,
with every derivation required to reproduce.  A running kernel catches up with rows another connection appended before it
answers (reconciling them too), and from then on only reads.  Projections are computed on demand and never stored.  The
kernel never imports a source: adapters are injected by the caller.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from . import store
from .contract import (
    Adapter, Basis, ConformanceCase, ConformanceFailure, GovernanceError, IngestReceipt, ProvenanceChain, Quality,
    QuarantineEntry, Reason, ResourceSpec, SourceMapping, StateProjection, ValueType, canon_json, dec_value, enc_value,
    from_us, mapping_from_dict, mapping_to_dict, resource_to_dict, to_us,
)
from .interpret import Candidate, Verdict, adapter_fingerprints, adapter_identity, interpret_payload, module_sha256, run_conformance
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


DERIVATION_VERSION = 1
_NOW = 1 << 62                              # "as of now": a ledger position beyond any real one
_INTERPRETATION_INSERT = ("INSERT INTO interpretation(at_seq, raw_seq, mapping_id, adapter_sha256, disposition, reasons, declared_version, unmapped, "
                          "verified, skew_us) VALUES (?,?,?,?,?,?,?,?,?,?)")
_OBSERVATION_INSERT = ("INSERT INTO observation(interp_id, raw_seq, at_seq, source_id, mapping_id, resource_id, property, value, unit, reported_value, "
                       "reported_unit, observed_at_us, observed_at_raw, observed_earliest_us, observed_latest_us, time_basis, received_at_us, quality, "
                       "reasons, uncertainties, ttl_seconds, basis) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")


@dataclass
class _Pending:
    """A derivation restored from its record and not yet re-derived from the evidence by this process."""
    record_seq: int
    skew_us: int
    mapping_id: int | None                  # the reinterpretation's mapping, if it named one
    entry: dict
    missing: list = field(default_factory=list)      # (adapter ref, fingerprint) it is waiting for, as of the last reconciliation


@dataclass
class _Replay:
    """What restoring derived tables from the ledger has seen so far (kept for catching up with later rows)."""
    raws: set[int] = field(default_factory=set)
    reinterprets: dict[int, tuple[list[int], int | None]] = field(default_factory=dict)     # event -> (raw seqs, mapping id)
    recorded: set[int] = field(default_factory=set)
    pending: dict[tuple[int, int], _Pending] = field(default_factory=dict)                 # (event, raw seq) -> restored, unverified

    def unrecorded(self) -> list[str]:
        return [f"reinterpret event {e} has no derivation record" for e in sorted(set(self.reinterprets) - self.recorded)]


_NUMBER_TEXT = re.compile(r"-?[0-9]{1,1000}(/[0-9]{1,1000})?")


def _canonical_value(text: Any) -> Any:
    """Decode a value text written by ``enc_value``, refusing anything it would not have written (so no costly or failing parse
    of foreign text: exponent forms, zero denominators, untagged JSON)."""
    data = json.loads(text)
    if not isinstance(data, dict) or set(data) != {"t", "v"} or data["t"] not in ("n", "b", "s", "x") \
            or data["t"] == "n" and not (isinstance(data["v"], str) and _NUMBER_TEXT.fullmatch(data["v"])):
        raise ValueError(f"not a value the kernel writes: {str(text)[:80]!r}")
    value = dec_value(text)
    if enc_value(value) != text and data["t"] != "x":
        raise ValueError(f"not a value the kernel writes: {str(text)[:80]!r}")
    return value


class EvidenceKernel:
    def __init__(self, db_path: str | Path, clock: Callable[[], datetime], adapters: Mapping[str, Adapter] | None = None,
                 *, max_future_skew_s: int = 300, archived_adapters: Sequence[Adapter] = ()):
        """Open a ledger.  Refuses (LedgerTampered) a file that fails PRAGMA integrity_check, whose schema differs from the one this
        kernel installs, or whose hash chain is broken.  Then restores all derived state from the ledger's derivation records
        (DerivedStateMismatch if one is malformed, misplaced, or inconsistent with the evidence it names) and reconciles it: every
        derivation whose adapters are available is re-derived from the raw evidence and must equal its record
        (DerivedStateMismatch otherwise); the rest stay unverified - visible, but blocking action - until their adapters are
        installed.  Nothing derived is read from the file except through a record that is re-derived before it is trusted.

        ``archived_adapters``: older adapter versions kept so that history derived with them can still be re-derived (see
        ``install_archived_adapter``).  They are matched by fingerprint and used only for that, never to interpret anything new."""
        self._archive: dict[str, Adapter] = {self._fingerprint(archived): archived for archived in archived_adapters}
        self._registered: dict[str, tuple[int, Any]] = {}            # resource id -> (registered at, spec): immutable once registered
        self._conn = store.connect(db_path)
        self._clock = clock
        self._adapters: dict[str, Adapter] = dict(adapters or {})
        adapter_fingerprints(self._adapters, self._adapters)              # identify each now, as loaded
        self._skew_us = max_future_skew_s * 1_000_000
        self._replay = _Replay()
        self._seen: dict[int, str] = {}              # seq -> row hash as verified when this process first read or wrote the row
        self._failed: Exception | None = None         # set when the ledger is found inconsistent while running: answer nothing more
        try:
            self._conn.execute("BEGIN")                                 # one snapshot: what is verified is what is restored
            problems = store.startup_problems(self._conn)
            if problems:
                raise store.LedgerTampered("refusing to open: " + "; ".join(problems))
            for seq, at_us, kind, source_id, body, rhash in self._conn.execute(
                    "SELECT seq, at_us, kind, source_id, CASE WHEN kind = 'raw' THEN NULL ELSE body END, row_hash FROM ledger ORDER BY seq").fetchall():
                self._seen[seq] = rhash
                self._apply(seq, at_us, kind, source_id, body, replay=self._replay)
            problems = self._replay.unrecorded() or self._reconcile()
            if problems:
                raise store.DerivedStateMismatch(problems)
            self._head = store.tail(self._conn)
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.close()
            raise
        self._read_only = False             # set once another writer is seen: the ledger has a single writer

    def close(self) -> None:
        self._conn.close()

    def install_adapter(self, adapter_ref: str, adapter: Adapter) -> None:
        """Make operator-installed adapter code available at runtime.  Installing grants nothing: a mapping must still be approved,
        and an instance whose code or configuration differs from the one pinned at proposal is never run (ADAPTER_CODE_CHANGED).
        Restored derivations this adapter can now re-derive are reconciled: those that reproduce become verified; one that does
        not raises DerivedStateMismatch, and the kernel then refuses to answer or write (its ledger holds a false record)."""
        self._check_usable()
        adapter_fingerprints({adapter_ref: adapter}, [adapter_ref])     # identify it now, as loaded (later file edits change nothing)
        self._adapters[adapter_ref] = adapter
        self._reconcile_pending()

    def install_archived_adapter(self, adapter: Adapter) -> str:
        """Restore an older adapter version so that history derived with it can be re-derived, and return its fingerprint.

        Retention: every adapter version an approved mapping pinned is identified, immutably, by its fingerprint, and the ledger
        keeps its identity (``adapter_versions``): class, per-module source hashes and the full configuration.  Restoring it means
        rebuilding that code with that configuration and supplying it here (or as ``archived_adapters`` at open).  It is matched
        by fingerprint - anything else is simply never used - and serves only to verify history: it is never run on new evidence.
        Derivations that reproduce become verified; one that does not stops the kernel, as with ``install_adapter``."""
        self._check_usable()
        fingerprint = self._fingerprint(adapter)
        self._archive[fingerprint] = adapter
        self._reconcile_pending()
        return fingerprint

    @staticmethod
    def _fingerprint(adapter: Adapter) -> str:
        try:
            return module_sha256(adapter)
        except Exception as exc:
            raise GovernanceError(f"cannot fingerprint adapter: {exc}") from exc

    def _reconcile_pending(self) -> None:
        if not self._replay.pending:
            return
        try:
            problems = self._reconcile()
            if problems:
                raise store.DerivedStateMismatch(problems)
        except store.StoreError as exc:
            self._failed = exc
            raise

    def adapter_versions(self) -> list[dict]:
        """Every adapter version a proposal pinned: its reference, immutable fingerprint and the identity the ledger recorded,
        whether it is available here (installed under its reference, or archived), and how many restored derivations are still
        waiting for it.  A version that is missing leaves exactly those derivations unverified (DERIVATION_UNVERIFIED)."""
        self._sync()
        waiting: dict[tuple[str, str], int] = {}
        for pending in self._replay.pending.values():
            for ref, fp in pending.missing:
                waiting[(ref, fp)] = waiting.get((ref, fp), 0) + 1
        installed = adapter_fingerprints(self._adapters, [r[0] for r in self._conn.execute("SELECT DISTINCT adapter_ref FROM mapping")])
        out: dict[tuple[str, str], dict] = {}
        for mapping_id, ref, sha in self._conn.execute("SELECT mapping_id, adapter_ref, adapter_sha256 FROM mapping ORDER BY mapping_id"):
            entry = out.setdefault((ref, sha), {
                "adapter_ref": ref, "fingerprint": sha, "mapping_ids": [],
                "identity": json.loads(store.read_verified(self._conn, mapping_id, self._seen.get(mapping_id))[4]).get("adapter_identity"),
                "installed": installed.get(ref) == sha, "waiting_derivations": waiting.get((ref, sha), 0),
                "archived": sha in self._archive and adapter_fingerprints({ref: self._archive[sha]}, [ref])[ref] == sha})
            entry["mapping_ids"].append(mapping_id)
        return list(out.values())

    # ------------------------------------------------------------------ small helpers

    def _now_us(self) -> int:
        return to_us(self._clock())

    @contextmanager
    def _writing(self) -> Iterator[None]:
        """A write transaction.  The ledger has a single writer: a kernel that finds rows it did not write (or has caught up with
        them for a read) refuses to write, because interleaved writers would break the raw-then-record order the ledger relies on."""
        self._check_usable()
        with store.transaction(self._conn):
            if self._read_only or store.tail(self._conn) != self._head:
                self._read_only = True
                raise store.LedgerTampered("another writer has appended to this ledger; this kernel no longer writes")
            yield
            appended = self._conn.execute("SELECT seq, row_hash FROM ledger WHERE seq > ? ORDER BY seq", (self._head[0],)).fetchall()
        self._seen.update(appended)
        self._head = appended[-1] if appended else self._head

    def _check_usable(self) -> None:
        if self._failed is not None:
            raise self._failed

    def _sync(self) -> None:
        """Before answering: replay rows another connection appended since this kernel last read or wrote, verifying and
        reconciling each, so an answer never claims a ledger horizon its derived state does not reflect.  Having seen another
        writer, this kernel only reads; having found a row it cannot accept, it answers nothing more."""
        self._check_usable()
        if store.tail(self._conn) == self._head:
            return
        seq0, prev = self._head
        self._conn.execute("BEGIN")                                       # derived (TEMP) tables only: all of it, or none of it
        try:
            rows = self._conn.execute(f"SELECT {store.LEDGER_COLUMNS} FROM ledger WHERE seq > ? ORDER BY seq", (seq0,)).fetchall()
            for seq, at_us, kind, source_id, body, body_sha, prev_hash, rhash in rows:
                if seq != seq0 + 1 or prev_hash != prev or hashlib.sha256(body).hexdigest() != body_sha or \
                        store.row_hash(prev_hash, seq, at_us, kind, source_id, body_sha) != rhash:
                    raise store.LedgerTampered(f"seq {seq}, appended by another writer, fails verification")
                self._seen[seq] = rhash
                self._apply(seq, at_us, kind, source_id, body, replay=self._replay)
                seq0, prev = seq, rhash
            problems = self._replay.unrecorded() or self._reconcile()
            if problems:
                raise store.DerivedStateMismatch(problems)
        except BaseException as exc:
            self._conn.execute("ROLLBACK")
            if isinstance(exc, Exception):
                self._failed = exc
            raise
        self._conn.execute("COMMIT")
        self._head, self._read_only = (seq0, prev), True

    def _event(self, kind: str, body: Mapping[str, Any], *, source_id: str | None = None) -> tuple[int, int, bytes]:
        at_us, payload = self._now_us(), canon_json(body)
        return store.append(self._conn, at_us=at_us, kind=kind, source_id=source_id, body=payload), at_us, payload

    def _status(self, mapping_id: int, upto: int = _NOW) -> str | None:
        row = self._conn.execute("SELECT status FROM mapping_status WHERE mapping_id = ? AND at_seq <= ? ORDER BY at_seq DESC LIMIT 1",
                                 (mapping_id, upto)).fetchone()
        return row[0] if row else None

    def _mapping(self, mapping_id: int) -> tuple[SourceMapping, str]:
        row = self._conn.execute("SELECT spec, adapter_sha256 FROM mapping WHERE mapping_id = ?", (mapping_id,)).fetchone()
        if not row:
            raise GovernanceError(f"no mapping {mapping_id}")
        return mapping_from_dict(json.loads(row[0])), row[1]

    def _resources(self, upto: int = _NOW) -> dict[str, ResourceSpec]:
        return load_resources(self._conn, upto)

    def _approved_candidates(self, source_id: str, upto: int = _NOW) -> list[Candidate]:
        """The mappings approved for a source as of ledger position ``upto`` (governance is replayed bitemporally), each with
        the boolean and enum values its approval's evidence validated."""
        out = []
        for mapping_id, spec, sha in self._conn.execute("SELECT mapping_id, spec, adapter_sha256 FROM mapping WHERE source_id = ? AND mapping_id <= ? "
                                                        "ORDER BY mapping_id", (source_id, upto)):
            row = self._conn.execute("SELECT status, validated FROM mapping_status WHERE mapping_id = ? AND at_seq <= ? ORDER BY at_seq DESC LIMIT 1",
                                     (mapping_id, upto)).fetchone()
            if row and row[0] == "approved":
                mapping = mapping_from_dict(json.loads(spec))
                recorded = json.loads(row[1])
                validated = {t: frozenset(recorded.get(f"{t[0]}.{t[1]}", ())) for t in mapping.targets}
                out.append(Candidate(mapping_id, mapping, sha, validated))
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
        with self._writing():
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
        with self._writing():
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
        joined = [f"{rid}.{prop}" for rid, prop in mapping.targets]
        if len(set(joined)) != len(joined):                  # the approval's coverage map names each target this way
            raise GovernanceError(f"targets whose names are ambiguous when joined: {sorted({j for j in joined if joined.count(j) > 1})}")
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
            if target.codes and spec.value_type is not ValueType.ENUM:
                raise GovernanceError(f"target {rid}.{prop}: only enum targets carry a code table")
            unknown = sorted(set(target.codes.values()) - set(spec.enum_values))
            if unknown:
                raise GovernanceError(f"target {rid}.{prop}: the code table decodes to {unknown}, which the property does not define")
        for (other_spec,) in self._conn.execute("SELECT spec FROM mapping WHERE source_id = ? AND schema_version = ?", (mapping.source_id, mapping.schema_version)):
            if mapping_from_dict(json.loads(other_spec)).revision == mapping.revision:
                raise GovernanceError(f"revision {mapping.revision} of {mapping.source_id!r} schema {mapping.schema_version!r} already exists: "
                                      "a revision names one meaning, so a changed meaning needs a new revision")
        try:
            identity = adapter_identity(adapter)
            sha = module_sha256(adapter)
        except Exception as exc:
            raise GovernanceError(f"cannot fingerprint adapter {mapping.adapter_ref!r}: {exc}") from exc
        with self._writing():
            seq, at_us, body = self._event("mapping_proposed", {"actor": actor, "mapping": mapping_to_dict(mapping), "adapter_sha256": sha,
                                                                "adapter_identity": identity}, source_id=mapping.source_id)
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
            try:
                if module_sha256(adapter) != pinned:
                    failures.append("the adapter changed its own state while being exercised; an adapter must be stateless")
            except Exception as exc:
                failures.append(f"cannot fingerprint adapter: {exc}")
        cases_sha = _cases_sha256(cases)
        if failures:
            with self._writing():
                self._event("mapping_approval_denied", {"mapping_id": mapping_id, "actor": actor, "rationale": rationale, "cases_sha256": cases_sha,
                                                        "cases": [_case_record(c) for c in cases], "coverage": coverage, "failures": failures},
                            source_id=mapping.source_id)
            raise ConformanceFailure(failures)
        for other_id, other_spec in self._conn.execute("SELECT mapping_id, spec FROM mapping WHERE source_id = ? AND mapping_id != ?", (mapping.source_id, mapping_id)):
            other = mapping_from_dict(json.loads(other_spec))
            if other.schema_version == mapping.schema_version and other.overlaps(mapping) and self._status(other_id) == "approved":
                raise GovernanceError(f"mapping {other_id} is already approved for {mapping.source_id!r} schema {mapping.schema_version!r} "
                                      "over an overlapping validity period; revoke it or narrow the periods first")
        with self._writing():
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
        with self._writing():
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
        with self._writing():
            seq = store.append(self._conn, at_us=at_us, kind="raw", source_id=source_id, body=payload)
        self._replay.raws.add(seq)
        with self._writing():
            verdict, entry = self._derive_entry(seq, seq, at_us, source_id, payload, only_mapping=None)
            obs_ids = self._insert_entry(entry, verified=True, skew_us=self._skew_us)
            self._record(seq, [entry])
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
        with self._writing():
            seq, at_us, body = self._event("reinterpret", {"actor": actor, "mapping_id": mapping_id, "raw_seqs": seqs})
            entries = []
            for raw_seq in seqs:
                _, raw_at_us, _, raw_source, raw_body = store.read_verified(self._conn, raw_seq, self._seen.get(raw_seq))
                entry = self._derive_entry(raw_seq, seq, raw_at_us, raw_source, raw_body, only_mapping=mapping_id)[1]
                self._insert_entry(entry, verified=True, skew_us=self._skew_us)
                entries.append(entry)
            self._record(seq, entries)
        self._replay.reinterprets[seq] = (seqs, mapping_id)
        self._replay.recorded.add(seq)
        return seq

    # ------------------------------------------------------------------ derivation, its records, and rebuilding from them

    def _record(self, event_seq: int, entries: list[dict]) -> None:
        """Append the full content of a derivation to the ledger (same transaction as the derivation itself)."""
        body = {"v": DERIVATION_VERSION, "event_seq": event_seq, "skew_us": self._skew_us, "entries": entries}
        store.append(self._conn, at_us=self._now_us(), kind="derivation", source_id=None, body=canon_json(body))

    def _apply(self, seq: int, at_us: int, kind: str, source_id: str | None, body: bytes | None, *, replay: _Replay | None = None) -> None:
        """Derive the tables for one ledger event.  Live, only governance events come through here; during a replay every event
        does, and a derivation record restores its recorded content, unverified, for ``_reconcile`` to re-derive."""
        if kind == "raw":
            if replay is not None:
                replay.raws.add(seq)
            return
        data = json.loads(body)
        if kind == "resource_registered":
            self._conn.execute("INSERT INTO resource(resource_id, at_seq, spec) VALUES (?,?,?)",
                               (data["spec"]["resource_id"], seq, canon_json(data["spec"]).decode("ascii")))
        elif kind == "source_registered":
            self._conn.execute("INSERT INTO source(source_id, at_seq, description) VALUES (?,?,?)", (source_id, seq, data["description"]))
        elif kind == "mapping_proposed":
            if hashlib.sha256(canon_json(data.get("adapter_identity"))).hexdigest() != data["adapter_sha256"]:
                raise store.DerivedStateMismatch([f"mapping proposal {seq}: its recorded adapter identity does not hash to its fingerprint"])
            m = data["mapping"]
            self._conn.execute("INSERT INTO mapping(mapping_id, source_id, schema_version, adapter_ref, adapter_sha256, spec) VALUES (?,?,?,?,?,?)",
                               (seq, m["source_id"], m["schema_version"], m["adapter_ref"], data["adapter_sha256"], canon_json(m).decode("ascii")))
            self._conn.execute("INSERT INTO mapping_status(mapping_id, at_seq, status) VALUES (?,?, 'proposed')", (seq, seq))
        elif kind == "mapping_approved":
            validated = {t: c["validated"] for t, c in data["coverage"].items() if "validated" in c}
            self._conn.execute("INSERT INTO mapping_status(mapping_id, at_seq, status, validated) VALUES (?,?, 'approved', ?)",
                               (data["mapping_id"], seq, canon_json(validated).decode("ascii")))
        elif kind == "mapping_revoked":
            self._conn.execute("INSERT INTO mapping_status(mapping_id, at_seq, status) VALUES (?,?, 'revoked')", (data["mapping_id"], seq))
        elif kind == "reinterpret" and replay is not None:
            replay.reinterprets[seq] = (list(data["raw_seqs"]), data["mapping_id"])
        elif kind == "derivation":
            if replay is None:
                raise store.DerivedStateMismatch(["a derivation record is only ever replayed"])
            self._replay_record(seq, data, replay)
        # mapping_approval_denied is audit-only: nothing is derived from it

    def _replay_record(self, seq: int, data: Any, replay: _Replay) -> None:
        """Restore one derivation record, unverified.  Everything that can be checked without adapter code is checked here: its
        place (directly after the payload or reinterpretation it derives), that it covers exactly that event's raws, its gate
        inputs' types, and that every restored row names the event, the raw, the raw's source and receipt time, and a mapping of
        that source that existed then, and that every value in it decodes.  Whether the content is TRUE is for ``_reconcile``:
        re-deriving it from the evidence."""
        def refuse(problem: str) -> None:
            raise store.DerivedStateMismatch([f"derivation record {seq}: {problem}"])

        if not isinstance(data, dict) or data.get("v") != DERIVATION_VERSION:
            refuse(f"unknown version {data.get('v') if isinstance(data, dict) else None!r}")
        event, entries, skew_us = data.get("event_seq"), data.get("entries"), data.get("skew_us")
        if event != seq - 1 or not (event in replay.raws or event in replay.reinterprets):
            refuse("does not directly follow the payload or reinterpretation it derives")
        raw_seqs, mapping_id = ([event], None) if event in replay.raws else replay.reinterprets[event]
        if not isinstance(entries, list) or [e.get("raw_seq") if isinstance(e, dict) else None for e in entries] != raw_seqs:
            refuse(f"does not cover exactly the raws of event {event}")
        if type(skew_us) is not int or skew_us < 0:
            refuse("is malformed (skew setting)")
        for entry in entries:
            raw_seq, fingerprints = entry["raw_seq"], entry.get("fingerprints")
            raw = self._conn.execute("SELECT at_us, source_id FROM ledger WHERE seq = ? AND kind = 'raw'", (raw_seq,)).fetchone()
            if raw is None:
                refuse(f"derives seq {raw_seq}, which is not a raw payload")
            if not isinstance(fingerprints, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str)) for k, v in fingerprints.items()):
                refuse(f"content for raw {raw_seq} is malformed (adapter fingerprints)")
            interpretation, observations = entry.get("interpretation"), entry.get("observations")
            if not isinstance(interpretation, list) or len(interpretation) != 8 or not isinstance(observations, list) \
                    or not all(isinstance(o, list) and len(o) == 21 for o in observations):
                refuse(f"content for raw {raw_seq} is malformed (wrong shape)")
            if interpretation[:2] != [event, raw_seq] or any(o[:4] != [raw_seq, event, raw[1], interpretation[2]] or o[15] != raw[0]
                                                             for o in observations):
                refuse(f"content for raw {raw_seq} does not name its event, its raw, the raw's source and receipt time, and its mapping")
            if interpretation[2] is not None and not self._conn.execute(
                    "SELECT 1 FROM mapping WHERE mapping_id = ? AND source_id = ? AND mapping_id < ?", (interpretation[2], raw[1], event)).fetchone():
                refuse(f"content for raw {raw_seq} names mapping {interpretation[2]!r}, which was not proposed for its source before event {event}")
            try:
                self._check_restored(entry, event)
                self._insert_entry(entry, verified=False, skew_us=skew_us)
            except (sqlite3.Error, TypeError, ValueError, KeyError, ArithmeticError) as exc:
                refuse(f"content for raw {raw_seq} is malformed ({exc!r})")
            replay.pending[(event, raw_seq)] = _Pending(seq, skew_us, mapping_id, entry)
        replay.recorded.add(event)

    def _check_restored(self, entry: Mapping[str, Any], event: int) -> None:
        """Every value a projection reads from a restored record must have the type the kernel itself writes (or a projection
        would fail on it, unrelated verified evidence included): canonical value text, integer times and TTLs, known reasons,
        and, for a valid claim, a value of its property's type.  Raises ValueError (or TypeError) otherwise."""
        interpretation = entry["interpretation"]
        [Reason(x) for x in json.loads(interpretation[5])]
        json.loads(interpretation[7])
        for o in entry["observations"]:
            values = [_canonical_value(o[6]), _canonical_value(o[8])]
            Quality(o[16]), Basis(o[20])
            reasons, uncertainties = json.loads(o[17]), json.loads(o[18])
            [Reason(x) for x in [*reasons, *uncertainties]]
            if not (all(o[i] is None or type(o[i]) is int for i in (10, 12, 13)) and type(o[19]) is int and o[19] > 0):
                raise ValueError("times and TTL must be integers")
            if o[16] == Quality.VALID.value:
                if o[4] not in self._registered:
                    row = self._conn.execute("SELECT at_seq FROM resource WHERE resource_id = ?", (o[4],)).fetchone()
                    if row is not None:
                        self._registered[o[4]] = (row[0], load_resources(self._conn, row[0]).get(o[4]))
                at_seq, resource = self._registered.get(o[4], (None, None))
                spec = resource.properties.get(o[5]) if resource is not None and at_seq <= event else None
                kind = None if spec is None else spec.value_type
                ok = (kind is ValueType.NUMBER and type(values[0]) is Fraction or kind is ValueType.BOOLEAN and type(values[0]) is bool
                      or kind is ValueType.ENUM and type(values[0]) is str and values[0] in spec.enum_values)
                if not ok:
                    raise ValueError(f"a valid claim's value does not fit {o[4]}.{o[5]}")

    def _reconcile(self, *, archive: Mapping[str, Adapter] | None = None, strict: bool = False) -> list[str]:
        """Re-derive each restored, unverified derivation from its raw evidence - with the governance in force at its event, the
        adapters that ran then (installed here, or in ``archive`` by fingerprint) and the gate inputs its record carries - and
        mark it verified when it equals its record.  Returns the problems: a derivation that does not reproduce (always), and,
        if ``strict``, one whose adapters are not available.  A derivation that reproduces only under a skew setting other than
        this kernel's own, and would come out differently under it, stays unverified: its outcome rests on a setting this
        process does not apply."""
        problems: list[str] = []
        for (event, raw_seq), pending in sorted(self._replay.pending.items()):
            fingerprints = pending.entry["fingerprints"]
            source_id = self._conn.execute("SELECT source_id FROM ledger WHERE seq = ?", (raw_seq,)).fetchone()[0]
            adapters, missing = self._adapters_that_ran(source_id, pending.mapping_id, event, raw_seq, fingerprints,
                                                        {**self._archive, **(archive or {})})
            pending.missing = missing
            if missing:
                if strict:
                    problems.append(f"raw {raw_seq} (record {pending.record_seq}): re-deriving it needs "
                                    + ", ".join(f"adapter {ref!r} with fingerprint {fp[:12]}" for ref, fp in missing))
                continue
            _, received_us, _, source_id, payload = store.read_verified(self._conn, raw_seq, self._seen.get(raw_seq))
            derive = lambda skew_us: canon_json(self._derive_entry(                                               # noqa: E731
                raw_seq, event, received_us, source_id, payload, only_mapping=pending.mapping_id, upto=event,
                fingerprints=fingerprints, skew_us=skew_us, adapters=adapters)[1])
            recorded = canon_json(pending.entry)
            if derive(pending.skew_us) != recorded:
                problems.append(f"raw {raw_seq} (record {pending.record_seq}): re-deriving it from the evidence does not reproduce its record")
                continue
            del self._replay.pending[(event, raw_seq)]
            if pending.skew_us == self._skew_us or derive(self._skew_us) == recorded:
                self._conn.execute("UPDATE interpretation SET verified = 1 WHERE at_seq = ? AND raw_seq = ?", (event, raw_seq))
        return problems

    def _adapters_that_ran(self, source_id: str, only_mapping: int | None, upto: int, raw_seq: int, recorded: Mapping[str, Any],
                           archive: Mapping[str, Adapter]) -> tuple[dict[str, Adapter], list[tuple[str, str]]]:
        """The adapters a re-derivation must RUN (recorded as installed and matching the pin), found by fingerprint among those
        installed here and the archived versions supplied - each re-fingerprinted now, so a version changed since it was supplied
        is never used - and the (reference, fingerprint) of those found nowhere.  Adapters recorded as absent or changed need no
        code: the gates reproduce that from the record, and an approved meaning valid for the payload that could not run
        quarantines it without running anything (so a forged "absent" can suppress a reading, never invent one)."""
        candidates = self._candidates(source_id, only_mapping, upto)
        received_us = self._conn.execute("SELECT at_us FROM ledger WHERE seq = ?", (raw_seq,)).fetchone()[0]
        if any(c.mapping.valid_at(received_us) and recorded.get(c.mapping.adapter_ref) != c.pinned_sha256 for c in candidates):
            return dict(self._adapters), []                               # gate 3 quarantines: no adapter code runs
        needed = {c.mapping.adapter_ref: c.pinned_sha256 for c in candidates if recorded.get(c.mapping.adapter_ref) == c.pinned_sha256}
        installed = adapter_fingerprints(self._adapters, needed)
        adapters, missing = dict(self._adapters), []
        for ref, fp in sorted(needed.items()):
            if installed.get(ref) == fp:
                continue
            if fp in archive and adapter_fingerprints({ref: archive[fp]}, [ref])[ref] == fp:
                adapters[ref] = archive[fp]
            else:
                missing.append((ref, fp))
        return adapters, missing

    def _candidates(self, source_id: str, only_mapping: int | None, upto: int = _NOW) -> list[Candidate]:
        candidates = self._approved_candidates(source_id, upto)
        return candidates if only_mapping is None else [c for c in candidates if c.mapping_id == only_mapping]

    def _insert_entry(self, entry: Mapping[str, Any], *, verified: bool, skew_us: int) -> list[int]:
        interp_id = self._conn.execute(_INTERPRETATION_INSERT, (*entry["interpretation"], int(verified), skew_us)).lastrowid
        return [self._conn.execute(_OBSERVATION_INSERT, (interp_id, *o)).lastrowid for o in entry["observations"]]

    def _derive_entry(self, raw_seq: int, event_seq: int, received_us: int, source_id: str, payload: bytes, *, only_mapping: int | None,
                      upto: int = _NOW, fingerprints: Mapping[str, Any] | None = None, skew_us: int | None = None,
                      adapters: Mapping[str, Adapter] | None = None) -> tuple[Verdict, dict]:
        """Interpret one raw against the governance in force at ledger position ``upto`` and return the verdict and the record
        entry (exactly the values to insert).  Pure with respect to the database: nothing is written."""
        candidates = self._candidates(source_id, only_mapping, upto)
        if fingerprints is None:                                          # live: what is installed now, recorded so a replay can reproduce the gates
            fingerprints = adapter_fingerprints(self._adapters, {c.mapping.adapter_ref for c in candidates})
        registered = self._conn.execute("SELECT 1 FROM source WHERE source_id = ? AND at_seq <= ?", (source_id, upto)).fetchone()
        verdict = interpret_payload(
            payload, source_registered=bool(registered), candidates=candidates, adapters=self._adapters if adapters is None else adapters,
            fingerprints=fingerprints, resources=self._resources(upto), received_us=received_us,
            max_future_skew_us=self._skew_us if skew_us is None else skew_us,
        )
        entry = {
            "raw_seq": raw_seq,
            "fingerprints": dict(sorted(fingerprints.items())),
            "interpretation": [event_seq, raw_seq, verdict.mapping_id, verdict.adapter_sha256, verdict.disposition.value,
                               canon_json([r.value for r in verdict.reasons]).decode("ascii"), verdict.declared_version,
                               canon_json(dict(verdict.unmapped)).decode("ascii")],
            "observations": [[raw_seq, event_seq, source_id, verdict.mapping_id, d.resource_id, d.property, d.value_text, d.unit,
                              d.reported_text, d.reported_unit, d.observed_at_us, d.observed_at_raw, d.observed_earliest_us,
                              d.observed_latest_us, d.time_basis.value, received_us, d.quality.value,
                              canon_json([r.value for r in d.reasons]).decode("ascii"), canon_json([r.value for r in d.uncertainties]).decode("ascii"),
                              d.ttl_seconds, d.basis.value] for d in verdict.observations],
        }
        return verdict, entry

    # ------------------------------------------------------------------ read

    @property
    def last_seq(self) -> int:
        """The ledger horizon this kernel's derived state reflects (rows appended by another writer are caught up with first)."""
        self._sync()
        return self._head[0]

    def mapping_status(self, mapping_id: int) -> str | None:
        """'proposed' | 'approved' | 'revoked' (None if there is no such mapping)."""
        self._sync()
        return self._status(mapping_id)

    def events(self, kind: str | None = None) -> list[dict]:
        """Read-only audit view of the ledger.  Raw payload bodies are returned as bytes; governance bodies as parsed JSON."""
        self._sync()
        sql, args = "SELECT seq, at_us, kind, source_id, body FROM ledger WHERE seq <= ?", (self._head[0],)
        if kind is not None:
            sql, args = sql + " AND kind = ?", (*args, kind)
        return [{"seq": seq, "at": from_us(at_us), "kind": k, "source_id": sid, "body": body if k == "raw" else json.loads(body)}
                for seq, at_us, k, sid, body in self._conn.execute(sql + " ORDER BY seq", args)]

    def project(self, resource_id: str, prop: str, *, now: datetime, upto_seq: int | None = None) -> StateProjection:
        return _project(self._conn, resource_id, prop, now=now, upto_seq=self.last_seq if upto_seq is None else min(upto_seq, self.last_seq),
                        max_future_skew_us=self._skew_us)

    def project_all(self, *, now: datetime, upto_seq: int | None = None) -> list[StateProjection]:
        upto = self.last_seq if upto_seq is None else min(upto_seq, self.last_seq)
        return [_project(self._conn, rid, prop, now=now, upto_seq=upto, max_future_skew_us=self._skew_us)
                for rid, res in sorted(load_resources(self._conn, upto).items()) for prop in sorted(res.properties)]

    def quarantine_inspect(self, source_id: str | None = None) -> list[QuarantineEntry]:
        """Read-only view of everything not trusted: quarantined payloads and raws whose derivation has not run."""
        self._sync()
        sql = ("SELECT l.seq, l.source_id, l.at_us, l.body, l.body_sha256, i.interp_id, i.reasons FROM ledger l "
               "LEFT JOIN interpretation i ON i.interp_id = (SELECT MAX(interp_id) FROM interpretation WHERE raw_seq = l.seq) "
               "WHERE l.kind = 'raw' AND l.seq <= ? AND (i.interp_id IS NULL OR i.disposition = 'quarantined')")
        args: tuple = (self._head[0],)
        if source_id is not None:
            sql, args = sql + " AND l.source_id = ?", (*args, source_id)
        out = []
        for seq, sid, at_us, body, sha, interp_id, reasons in self._conn.execute(sql + " ORDER BY l.seq", args):
            codes = (Reason.UNINTERPRETED,) if interp_id is None else tuple(Reason(r) for r in json.loads(reasons))
            out.append(QuarantineEntry(seq, sid, from_us(at_us), codes, body, sha))
        return out

    def explain(self, obs_id: int) -> ProvenanceChain:
        """Walk observation -> interpretation -> raw -> source registration -> mapping -> approvals."""
        self._sync()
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

    def unverified_derivations(self) -> list[tuple[int, int]]:
        """(event seq, raw seq) of each derivation restored from the ledger that this process has not reproduced from the evidence:
        its adapter is not installed, or it reproduces only under a skew setting this kernel does not apply.  Projections that
        rest on one carry DERIVATION_UNVERIFIED and are not actionable."""
        self._sync()
        return [(e, r) for e, r in self._conn.execute("SELECT at_seq, raw_seq FROM interpretation WHERE verified = 0 ORDER BY at_seq, raw_seq")]

    def rebuild_into(self, db_path: str | Path, *, archived_adapters: Sequence[Adapter] = ()) -> "EvidenceKernel":
        """Reconcile with the evidence into a fresh database: copy ONLY the ledger, restore every derivation record and re-derive
        each from the raw payloads, requiring every one to reproduce (the reconciliation every open performs, but with no
        derivation allowed to stay unverified for want of its adapter).  All or nothing: on any problem nothing is kept (a target
        file this call created is removed) and DerivedStateMismatch lists every derivation it cannot reproduce.
        ``rebuild_into(':memory:')`` is a dry run.  It needs, for every adapter that actually ran, the same code and
        configuration (same fingerprint): the installed one, or an older version archived here or passed in ``archived_adapters``.

        What it cannot check: the gate inputs a record carries are recorded by the kernel but, like every appended row, not
        authenticated.  A record claiming an adapter was absent reproduces (a forged one can suppress a reading, not invent one);
        one made under another skew setting reproduces but stays unverified if this kernel's setting would decide otherwise."""
        self._sync()
        archive = {self._fingerprint(a): a for a in archived_adapters}
        created = str(db_path) != ":memory:" and not Path(db_path).exists()
        other = None
        try:
            other = EvidenceKernel(db_path, self._clock, self._adapters, max_future_skew_s=self._skew_us // 1_000_000,
                                   archived_adapters=[*self._archive.values(), *archive.values()])   # the rebuilt kernel keeps them
            if other.last_seq:
                raise GovernanceError("rebuild target must be an empty database")
            with store.transaction(other._conn):
                for row in self._conn.execute(f"SELECT {store.LEDGER_COLUMNS} FROM ledger WHERE seq <= ? ORDER BY seq", (self._head[0],)).fetchall():
                    if self._seen.get(row[0]) != row[7]:
                        raise store.LedgerTampered(f"seq {row[0]} is not the row this kernel verified")
                    store.copy_row(other._conn, row)                     # checks the chain continues and the row's own hash
                    other._seen[row[0]] = row[7]
                    other._apply(*row[:5], replay=other._replay)
                problems = other._replay.unrecorded() or other._reconcile(archive=archive, strict=True)
                if problems:
                    raise store.DerivedStateMismatch(problems)
            other._head = store.tail(other._conn)
            return other
        except BaseException:
            if other is not None:
                other.close()
            if created:
                for leftover in (Path(db_path), Path(f"{db_path}-journal")):
                    if leftover.exists():
                        os.remove(leftover)
            raise
