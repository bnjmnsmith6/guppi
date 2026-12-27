"""The capability registry (3.2, 3.4): a closed set, and a lock that can be read and never commanded.

``NEVER_REGISTERED`` is the one place in ``src/`` where the names of lock commands may appear (boundary test 3).  A request that
names one is refused, recorded, before authorization."""
from __future__ import annotations

from dataclasses import dataclass

from .contract import Capability, Kind, Role

NEVER_REGISTERED = frozenset({"lock.unlock", "lock.open", "lock.lock"})


class RegistrationError(Exception):
    """A capability that must never exist, or one that contradicts the closed set."""


class UnknownCapability(Exception):
    def __init__(self, capability_id: str, *, deny_listed: bool):
        super().__init__(capability_id)
        self.capability_id = capability_id
        self.deny_listed = deny_listed


@dataclass(frozen=True)
class CapabilitySpec:
    capability: Capability
    kind: Kind
    role: Role | None
    sensitive: bool                  # unclassified means sensitive (VISION section 2 proposal; O-2)
    consequential: bool


BUILTIN = (
    CapabilitySpec(Capability.TV_POWER_SET, Kind.COMMAND, Role.TV_POWER, sensitive=True, consequential=True),
    CapabilitySpec(Capability.TV_INPUT_SELECT, Kind.COMMAND, Role.TV_INPUT, sensitive=True, consequential=True),
    CapabilitySpec(Capability.LAMP_POWER_SET, Kind.COMMAND, Role.LAMP_POWER, sensitive=True, consequential=True),
    CapabilitySpec(Capability.LOCK_STATE_READ, Kind.READ, Role.LOCK_STATE, sensitive=True, consequential=False),     # D2: door-lock state is sensitive
    CapabilitySpec(Capability.INFO_LOOKUP, Kind.LOOKUP, None, sensitive=False, consequential=False),
)


class CapabilityRegistry:
    def __init__(self) -> None:
        self._specs: dict[Capability, CapabilitySpec] = {}
        for spec in BUILTIN:
            self.register(spec)

    def register(self, spec: CapabilitySpec) -> None:
        if spec.capability.value in NEVER_REGISTERED:
            raise RegistrationError(f"{spec.capability.value} is never registered")
        if spec.role is Role.LOCK_STATE and spec.kind is not Kind.READ:
            raise RegistrationError("the front-door lock can be read and never commanded (E, VISION section 8)")
        if spec.capability.value.startswith("lock.") and spec.capability is not Capability.LOCK_STATE_READ:
            raise RegistrationError(f"{spec.capability.value}: the lock family has exactly one member, the state read")
        if spec.kind is Kind.COMMAND and not spec.consequential:
            raise RegistrationError("every command is consequential until the owner classifies it (VISION section 8)")
        if spec.capability in self._specs:
            raise RegistrationError(f"{spec.capability.value} is already registered")
        self._specs[spec.capability] = spec

    def resolve(self, capability_id: str) -> CapabilitySpec:
        """A free string becomes a registered capability only by lookup; anything else is refused.  The lookup reads the
        string's text, never a `str` subclass's own `__eq__`/`__hash__`, so `lock.unlock` spelled by a subclass stays refused."""
        if isinstance(capability_id, str):
            capability_id = str.__str__(capability_id)
        if capability_id in NEVER_REGISTERED:
            raise UnknownCapability(capability_id, deny_listed=True)
        try:
            return self._specs[Capability(capability_id)]
        except (ValueError, KeyError):
            raise UnknownCapability(capability_id, deny_listed=False) from None

    def spec(self, capability: Capability) -> CapabilitySpec:
        return self._specs[capability]

    def capabilities(self) -> frozenset:
        return frozenset(self._specs)
