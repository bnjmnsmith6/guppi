"""Read-only access to the kernel's evidence for the expectation layer, through the kernel's public interface only.

``EvidenceKernel.project`` places every observation it considered for a target in exactly one bucket, so its bucket ids
enumerate the target's observations as of ``upto_seq``; ``EvidenceKernel.explain`` gives each one's row and provenance.
Nothing here writes, and nothing reaches into the kernel's tables: if this module needed more than those two calls, that
would be a finding about the kernel's interface (docs/experiments/02-expectation-contract.md, central-change ledger).
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from guppi.kernel import EvidenceKernel, ProvenanceChain, Reason
from guppi.kernel.contract import dec_value, from_us

from .contract import InputRef

# Not admissible evidence at ``upto_seq``: an interpretation of the raw that a later one replaced, or one whose mapping
# has been revoked.  Every other exclusion (superseded *report*, expired, duplicate, ...) concerns using an observation for
# the present state, not whether it is evidence about its own sample, so those observations stay candidates.
INADMISSIBLE = frozenset({Reason.SUPERSEDED_INTERPRETATION, Reason.MAPPING_REVOKED})


def _codes(value: Any) -> tuple[str, ...]:
    return tuple(json.loads(value) if isinstance(value, str) else value)


def _when(us: int | None) -> datetime | None:
    return None if us is None else from_us(us)


def input_ref(chain: ProvenanceChain, name: str = "") -> InputRef:
    obs, interp, raw = chain.observation, chain.interpretation, chain.raw
    mapping = (chain.mapping or {}).get("body", {}).get("mapping", {})
    return InputRef(
        name=name, obs_id=obs["obs_id"], raw_seq=raw["seq"], payload_sha256=raw["body_sha256"],
        interpretation_seq=interp["at_seq"], interpretation_verified=bool(interp["verified"]), mapping_id=obs["mapping_id"],
        mapping_revision=mapping.get("revision"), adapter_sha256=interp["adapter_sha256"], source_id=obs["source_id"],
        resource_id=obs["resource_id"], property=obs["property"], value=dec_value(obs["value"]), unit=obs["unit"],
        reported_value=dec_value(obs["reported_value"]), reported_unit=obs["reported_unit"], time_basis=obs["time_basis"],
        observed_at=_when(obs["observed_at_us"]), observed_at_raw=obs["observed_at_raw"],
        observed_earliest=_when(obs["observed_earliest_us"]), observed_latest=_when(obs["observed_latest_us"]),
        received_at=from_us(obs["received_at_us"]), quality=obs["quality"], reasons=_codes(obs["reasons"]),
        uncertainties=_codes(obs["uncertainties"]),
    )


def observations(kernel: EvidenceKernel, resource_id: str, prop: str, *, now: datetime, upto_seq: int) -> list[InputRef]:
    """Every admissible observation of (resource, property) known at ``upto_seq``, valid or not, oldest evidence first."""
    projection = kernel.project(resource_id, prop, now=now, upto_seq=upto_seq)
    skip = {obs_id for obs_id, reason in projection.excluded if reason in INADMISSIBLE}
    refs = [input_ref(kernel.explain(obs_id)) for obs_id in projection.bucket_ids() if obs_id not in skip]
    return sorted(refs, key=lambda r: (r.raw_seq, r.interpretation_seq, r.obs_id))
