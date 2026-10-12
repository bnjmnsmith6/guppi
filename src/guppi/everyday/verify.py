"""The outcome verifier (design 5.3): a verdict from evidence, never from the actuator's acknowledgment.

An observation qualifies as outcome evidence for a command issued at (N, t_issue) only if all four hold:
  1. it arrived after the issue (raw_seq > N);
  2. its event time is after the issue by a margin (earliest > t_issue + eps), so a cached state delivered late does not count;
  3. its source is classified PROBE_MEASURED for that resource (5.2), so the hub's own report, an optimistic echo and a forged
     state never count;
  4. it is in the supporting set of a KNOWN projection (not ESTIMATED, STALE, INVALID or DISPUTED).
The verdict is computed once, at the settle deadline.  Later evidence only adds a note."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from guppi.kernel import Reason, StateProjection, Status

from .contract import Bindings, Capability, Outcome, Params, ProvenanceClass, ResourceBinding, Role
from .evidence_policy import EvidencePolicy
from .kernel_reader import KernelReader, Observed
from .log import to_us
from .state import Req

ROLE_OF = {Capability.TV_POWER_SET: Role.TV_POWER, Capability.TV_INPUT_SELECT: Role.TV_INPUT, Capability.LAMP_POWER_SET: Role.LAMP_POWER}


class Verifier:
    def __init__(self, reader: KernelReader, evidence: EvidencePolicy, bindings: Bindings, params: Params):
        self._reader, self._evidence, self._bindings, self._params = reader, evidence, bindings, params

    def binding(self, capability: Capability) -> ResourceBinding:
        return self._bindings.role(ROLE_OF[capability])

    def baseline(self, capability: Capability, now: datetime) -> Any:
        """The value the resource held just before the command, if the kernel knew it (KNOWN only); otherwise None."""
        b = self.binding(capability)
        proj = self._reader.project(b.resource_id, b.property, now=now)
        return proj.estimate if proj.status is Status.KNOWN else None

    def _observations(self, proj: StateProjection) -> tuple[list[Observed], list[Observed]]:
        return ([self._reader.observation(i) for i in proj.supporting], [self._reader.observation(i) for i in proj.conflicting])

    def _post_issue(self, req: Req, o: Observed) -> bool:
        return (req.n is not None and o.raw_seq > req.n and o.earliest_us is not None
                and o.earliest_us > req.t_issue_us + self._params.eps_s * 1_000_000)

    def _qualifying(self, req: Req, b: ResourceBinding, proj: StateProjection, supporting: list[Observed]) -> list[Observed]:
        if proj.status is not Status.KNOWN:
            return []
        return [o for o in supporting if o.valid and self._post_issue(req, o) and self._evidence.qualifies(b.resource_id, o.source_id)]

    def verdict(self, req: Req, now: datetime) -> Outcome:
        capability = Capability(req.capability)
        b = self.binding(capability)
        want = b.label(req.param)
        proj = self._reader.project(b.resource_id, b.property, now=now)
        supporting, conflicting = self._observations(proj)
        post = [o for o in supporting + conflicting if self._post_issue(req, o)]
        notes = tuple(req.annotations)
        if proj.status is Status.INVALID:
            return Outcome("unverified", "evidence_invalid", annotations=notes)
        if proj.status is Status.DISPUTED and post:
            return Outcome("observed", "conflicting", annotations=notes, sources=tuple(sorted({o.source_id for o in post})))
        qualifying = self._qualifying(req, b, proj, supporting)
        if qualifying:
            latest = max(qualifying, key=lambda o: (o.earliest_us, o.obs_id))
            sources = tuple(sorted({o.source_id for o in qualifying}))
            basis = ProvenanceClass.PROBE_MEASURED.value
            if latest.value == want:
                return Outcome("observed", "matched", effect_attributable=req.baseline != want, annotations=notes, sources=sources, basis=basis)
            if req.baseline is not None and latest.value == req.baseline:
                return Outcome("observed", "unchanged", annotations=notes, sources=sources, basis=basis)
            return Outcome("observed", "other_state", annotations=notes, sources=sources, basis=basis)
        if proj.status is Status.STALE:
            return Outcome("unverified", "evidence_stale", annotations=notes)
        if Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in proj.reasons:
            return Outcome("unverified", "source_blocked", annotations=notes)
        if post:
            if all(o.basis == "estimated" for o in post):
                return Outcome("unverified", "assumed_state_only", annotations=notes)
            return Outcome("unverified", "hub_report_only", annotations=notes)
        return Outcome("unverified", "no_post_issue_evidence", annotations=notes)

    def late_evidence(self, req: Req, now: datetime) -> dict[str, Any] | None:
        """Qualifying evidence that arrived after the verdict was recorded: a note, never a rewrite."""
        b = self.binding(Capability(req.capability))
        proj = self._reader.project(b.resource_id, b.property, now=now)
        supporting, _ = self._observations(proj)
        qualifying = self._qualifying(req, b, proj, supporting)
        if not qualifying:
            return None
        latest = max(qualifying, key=lambda o: (o.earliest_us, o.obs_id))
        return {"value": latest.value, "sources": sorted({o.source_id for o in qualifying}), "seen_at_us": to_us(now)}
