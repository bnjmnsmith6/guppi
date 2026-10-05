"""Read-only views of the ledger at one knowledge horizon, through the kernel's public interface (specification section 7).

Every read is filtered to seq <= ``upto_seq``: ``EvidenceKernel.events`` reads to the head and ``explain`` returns approvals
regardless of seq, so neither is used unfiltered.  Observations come from ``project`` (which enumerates every observation of a
target as of ``upto_seq``) and ``explain``, as in ``guppi.expectations.evidence``, except that observations whose mapping
is no longer approved are kept: B-F2-3 reads them alike everywhere and reports ``approval_not_in_force`` where it matters
(E-1).  Nothing here writes.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from guppi.expectations import InputRef
from guppi.expectations.evidence import input_ref
from guppi.kernel import EvidenceKernel, Reason


@dataclass(frozen=True)
class Raw:
    seq: int
    source_id: str
    received_at: datetime
    body: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


@dataclass(frozen=True)
class Proposal:
    """A ``mapping_proposed`` event: the mapping (as recorded), its pinned adapter fingerprint and identity."""
    mapping_id: int
    source_id: str
    mapping: dict
    adapter_sha256: str
    adapter_identity: dict
    actor: str

    @property
    def schema_version(self) -> str:
        return self.mapping["schema_version"]

    @property
    def revision(self) -> int:
        return self.mapping.get("revision", 1)

    @property
    def adapter_ref(self) -> str:
        return self.mapping["adapter_ref"]

    def targets(self) -> dict[tuple[str, str], dict]:
        return {(t["resource_id"], t["property"]): t for t in self.mapping["targets"]}


class EvidenceView:
    """The ledger as known at ``upto_seq``, read once and cached for one evaluation."""

    def __init__(self, kernel: EvidenceKernel, *, upto_seq: int, now: datetime):
        self.kernel = kernel
        self.upto_seq = min(upto_seq, kernel.last_seq)
        self.now = now
        self._observations: dict[tuple[str, str], list[InputRef]] = {}
        events = [e for e in kernel.events() if e["seq"] <= self.upto_seq]
        self.raws: dict[int, Raw] = {e["seq"]: Raw(e["seq"], e["source_id"], e["at"], e["body"]) for e in events if e["kind"] == "raw"}
        self.proposals: dict[int, Proposal] = {}
        self.approvals: dict[int, dict] = {}                 # mapping id -> its (latest) mapping_approved event body, with seq
        self.revoked: dict[int, int] = {}                    # mapping id -> seq of its revocation
        for e in events:
            body = e["body"]
            if e["kind"] == "mapping_proposed":
                self.proposals[e["seq"]] = Proposal(e["seq"], e["source_id"], body["mapping"], body["adapter_sha256"],
                                                    body["adapter_identity"], body["actor"])
            elif e["kind"] == "mapping_approved":
                self.approvals[body["mapping_id"]] = dict(body, seq=e["seq"])
            elif e["kind"] == "mapping_revoked":
                self.revoked[body["mapping_id"]] = e["seq"]

    # ------------------------------------------------------------------ governance

    def approved(self, mapping_id: int | None) -> bool:
        return mapping_id in self.approvals and mapping_id not in self.revoked

    def proposal(self, mapping_id: int | None) -> Proposal | None:
        return self.proposals.get(mapping_id)

    def proposal_named(self, source_id: str, schema_version: str, revision: int) -> Proposal | None:
        found = [p for p in self.proposals.values()
                 if (p.source_id, p.schema_version, p.revision) == (source_id, str(schema_version), int(revision))]
        return found[0] if len(found) == 1 else None

    def proposals_of(self, source_id: str) -> list[Proposal]:
        return [p for p in self.proposals.values() if p.source_id == source_id]

    def approval_case_hashes(self, source_id: str | None = None) -> set[str]:
        """Payload sha256 of every conformance case of every approval (of one source, or of all) known here."""
        out = set()
        for mapping_id, body in self.approvals.items():
            p = self.proposals.get(mapping_id)
            if p is not None and (source_id is None or p.source_id == source_id):
                out |= {c["payload_sha256"] for c in body.get("cases", [])}
        return out

    def raw_hashes(self, source_id: str) -> set[str]:
        return {r.sha256 for r in self.raws.values() if r.source_id == source_id}

    # ------------------------------------------------------------------ observations

    def observations(self, resource_id: str, prop: str) -> list[InputRef]:
        """Every observation of (resource, property) in the latest interpretation of its raw known here, valid or not,
        whatever its mapping's status now, oldest evidence first."""
        key = (resource_id, prop)
        if key not in self._observations:
            projection = self.kernel.project(resource_id, prop, now=self.now, upto_seq=self.upto_seq)
            skip = {obs_id for obs_id, reason in projection.excluded if reason is Reason.SUPERSEDED_INTERPRETATION}
            chains = [self.kernel.explain(obs_id) for obs_id in projection.bucket_ids() if obs_id not in skip]
            if Reason.UNDECLARED_TARGET in projection.reasons:
                latest: dict[int, int] = {}
                for c in chains:
                    latest[c.raw["seq"]] = max(latest.get(c.raw["seq"], 0), c.interpretation["at_seq"])
                chains = [c for c in chains if c.interpretation["at_seq"] == latest[c.raw["seq"]]]
            chains.sort(key=lambda c: (c.raw["seq"], c.interpretation["at_seq"], c.observation["obs_id"]))
            ordinal: dict[tuple[int, int], int] = {}
            refs = []
            for c in chains:
                group = (c.raw["seq"], c.interpretation["at_seq"])
                refs.append(input_ref(c, ordinal=ordinal.get(group, 0)))
                ordinal[group] = ordinal.get(group, 0) + 1
            self._observations[key] = refs
        return self._observations[key]

    def of_source(self, resource_id: str, prop: str, source_id: str) -> list[InputRef]:
        return [r for r in self.observations(resource_id, prop) if r.source_id == source_id]

    def raw(self, seq: int) -> Raw | None:
        return self.raws.get(seq)

    def latest_receipt(self) -> datetime | None:
        return max((r.received_at for r in self.raws.values()), default=None)


def any_value(refs: list[InputRef]) -> Any:
    return refs[0].value if refs else None
