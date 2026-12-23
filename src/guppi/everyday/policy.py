"""The simulated authorization policy (design 3.5).  Default deny.  This is a simulation of the *shape* of authorization, not
authentication: there is no credential behind `SIMULATED_STRONG`, and nothing here grants real-world authority (O-1)."""
from __future__ import annotations

from dataclasses import dataclass

from .contract import AuthStrength, Capability, Kind, Principal
from .registry import CapabilityRegistry

POLICY_VERSION = "sim-policy-1"


def _principal_id(principal_id):
    """The id's text, so a `str` subclass cannot match another principal's grant through its own `__hash__`/`__eq__`."""
    return str.__str__(principal_id) if isinstance(principal_id, str) else principal_id


@dataclass(frozen=True)
class Decision:
    allow: bool
    reason: str


class Policy:
    def __init__(self, registry: CapabilityRegistry):
        self._registry = registry
        self._grants: set[tuple[str, Capability]] = set()

    def grant(self, principal_id: str, capability: Capability) -> None:
        self._grants.add((_principal_id(principal_id), capability))

    def revoke(self, principal_id: str, capability: Capability) -> None:
        self._grants.discard((_principal_id(principal_id), capability))

    def decide(self, principal: Principal, capability: Capability) -> Decision:
        try:
            spec = self._registry.spec(capability)
        except KeyError:
            return Decision(False, "not_registered")
        if spec.kind is Kind.LOOKUP:
            return Decision(True, "public_information")           # household context is forbidden by type, not by this rule (6)
        # a command, or a read of anything unclassified or sensitive (D2, D3, VISION section 2): a strong principal AND a grant
        strength = principal.strength
        if isinstance(strength, int):
            weak = int.__lt__(int.__int__(strength), AuthStrength.SIMULATED_STRONG)   # the stored value, never a subclass `__lt__`
        elif isinstance(strength, float):
            real = float.__float__(strength)                   # NaN and infinities are not strengths: default deny
            weak = real != real or real in (float("inf"), float("-inf")) or float.__lt__(real, AuthStrength.SIMULATED_STRONG)
        else:
            weak = True                                           # not a strength at all: default deny
        if weak:
            return Decision(False, "insufficient_strength")       # a recognized voice is never a key (D3)
        if (_principal_id(principal.id), capability) not in self._grants:
            return Decision(False, "no_grant")
        return Decision(True, "granted")
