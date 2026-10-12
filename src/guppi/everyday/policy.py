"""The simulated authorization policy (design 3.5).  Default deny.  This is a simulation of the *shape* of authorization, not
authentication: there is no credential behind `SIMULATED_STRONG`, and nothing here grants real-world authority (O-1)."""
from __future__ import annotations

from dataclasses import dataclass

from .contract import AuthStrength, Capability, Kind, Principal
from .registry import CapabilityRegistry

POLICY_VERSION = "sim-policy-1"


@dataclass(frozen=True)
class Decision:
    allow: bool
    reason: str


class Policy:
    def __init__(self, registry: CapabilityRegistry):
        self._registry = registry
        self._grants: set[tuple[str, Capability]] = set()

    def grant(self, principal_id: str, capability: Capability) -> None:
        self._grants.add((principal_id, capability))

    def revoke(self, principal_id: str, capability: Capability) -> None:
        self._grants.discard((principal_id, capability))

    def decide(self, principal: Principal, capability: Capability) -> Decision:
        try:
            spec = self._registry.spec(capability)
        except KeyError:
            return Decision(False, "not_registered")
        if spec.kind is Kind.LOOKUP:
            return Decision(True, "public_information")           # household context is forbidden by type, not by this rule (6)
        # a command, or a read of anything unclassified or sensitive (D2, D3, VISION section 2): a strong principal AND a grant
        if principal.strength < AuthStrength.SIMULATED_STRONG:
            return Decision(False, "insufficient_strength")       # a recognized voice is never a key (D3)
        if (principal.id, capability) not in self._grants:
            return Decision(False, "no_grant")
        return Decision(True, "granted")
