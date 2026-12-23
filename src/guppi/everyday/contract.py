"""Everyday 0.1 vocabulary: a closed capability set, typed actions, requests, authorizations, outcomes (design 3, 4, 5).

Pure data.  No I/O, no vendor, no clock.  Nothing here can name a lock *command*: the capability enum has no such member and
a free string is turned into a member only by lookup."""
from __future__ import annotations

import enum
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping


class Capability(str, enum.Enum):
    """The closed set (3.2).  There is no toggle and no lock command."""
    TV_POWER_SET = "tv.power.set"
    TV_INPUT_SELECT = "tv.input.select"
    LAMP_POWER_SET = "lamp.power.set"
    LOCK_STATE_READ = "lock.state.read"
    INFO_LOOKUP = "info.lookup"


class Kind(str, enum.Enum):
    COMMAND = "command"
    READ = "read"
    LOOKUP = "lookup"


class Role(str, enum.Enum):
    """The logical thing a capability acts on or reads.  Which kernel resource and property it is comes from a binding."""
    TV_POWER = "tv.power"
    TV_INPUT = "tv.input"
    LAMP_POWER = "lamp.power"
    LOCK_STATE = "lock.state"


class AuthStrength(enum.IntEnum):
    NONE = 0
    VOICE_RECOGNIZED = 1          # exists to prove D3: it never satisfies a consequential rule
    SIMULATED_STRONG = 2          # a simulation of the shape, not authentication; no credential stands behind it


class Channel(str, enum.Enum):
    PRINCIPAL_DIRECT = "principal_direct"
    AMBIENT_AUDIO = "ambient_audio"
    DEVICE_OUTPUT = "device_output"
    EXTERNAL_TEXT = "external_text"


class ProvenanceClass(str, enum.Enum):
    """5.2: where a state report comes from.  Only PROBE_MEASURED can qualify as outcome evidence."""
    PROBE_MEASURED = "probe_measured"
    HUB_REPORTED = "hub_reported"


class State(str, enum.Enum):
    """4.1."""
    REQUESTED = "requested"
    REFUSED = "refused"
    DENIED = "denied"
    AUTHORIZED = "authorized"
    LAPSED = "lapsed"
    ISSUE_STARTED = "issue_started"
    COMMAND_ISSUED = "command_issued"
    ISSUE_FAILED = "issue_failed"
    ISSUE_UNKNOWN = "issue_unknown"
    RECONCILING = "reconciling"
    OUTCOME_OBSERVED = "outcome_observed"
    OUTCOME_UNVERIFIED = "outcome_unverified"


TERMINAL = frozenset({State.REFUSED, State.DENIED, State.LAPSED, State.OUTCOME_OBSERVED, State.OUTCOME_UNVERIFIED})

REFUSAL_REASONS = ("capability_not_registered", "unsupported_request", "unsupported_capability", "not_a_principal_channel", "paused",
                   "not_a_command", "no_authorization", "nonce_consumed", "action_mismatch", "lookup_not_allowed", "invalid_parameter", "authorization_mismatch",
                   "insufficient_strength")
LAPSE_REASONS = ("window_expired", "paused", "restart", "grant_revoked")
UNVERIFIED_REASONS = ("evidence_invalid", "evidence_stale", "source_blocked", "assumed_state_only", "hub_report_only",
                      "no_post_issue_evidence")
VERDICTS = ("matched", "unchanged", "other_state", "conflicting")


class InvalidParameter(ValueError):
    """A parameter outside the closed set of a capability (for example a TV input slot that does not exist)."""


PARAMS: Mapping[Capability, tuple[str | None, ...]] = {
    Capability.TV_POWER_SET: ("on", "off"),
    Capability.TV_INPUT_SELECT: ("input_1", "input_2", "input_3"),
    Capability.LAMP_POWER_SET: ("on", "off"),
    Capability.LOCK_STATE_READ: (None,),
    Capability.INFO_LOOKUP: (None,),
}


@dataclass(frozen=True)
class TypedAction:
    """The exact thing a principal approves (3.5): never a paraphrase."""
    capability: Capability
    param: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.capability, Capability):
            raise InvalidParameter(f"not a capability: {self.capability!r}")
        if isinstance(self.param, str):
            object.__setattr__(self, "param", str.__str__(self.param))     # judged and kept by its text, not by a subclass's methods
        allowed = PARAMS[self.capability]
        if not any(self.param is p or (type(self.param) is str and type(p) is str and str.__eq__(self.param, p)) for p in allowed):
            raise InvalidParameter(f"{self.capability.value}: parameter {self.param!r} is outside {PARAMS[self.capability]}")

    def canonical(self) -> str:
        return json.dumps({"capability": self.capability.value, "param": self.param}, sort_keys=True, separators=(",", ":"))

    def digest(self) -> str:
        return hashlib.sha256(self.canonical().encode()).hexdigest()


@dataclass(frozen=True)
class Principal:
    id: str
    strength: AuthStrength = AuthStrength.NONE


@dataclass(frozen=True)
class ResourceBinding:
    """Where a role lives in the evidence kernel, and how a parameter value is spelled there (vendor-blind: the names come from config)."""
    resource_id: str
    property: str
    labels: Mapping[str, Any] = field(default_factory=dict)

    def label(self, value: str) -> Any:
        return self.labels.get(value, value)


@dataclass(frozen=True)
class Bindings:
    roles: Mapping[Role, ResourceBinding]
    supported: frozenset                       # the capabilities this household's devices support (D14)

    def role(self, role: Role) -> ResourceBinding:
        return self.roles[role]


@dataclass(frozen=True)
class Params:
    """O-12: simulation parameters for tests.  They are not approved real-world security settings."""
    auth_window_s: int = 30
    settle_s: Mapping[Capability, int] = field(default_factory=lambda: {
        Capability.TV_POWER_SET: 15, Capability.TV_INPUT_SELECT: 15, Capability.LAMP_POWER_SET: 5})
    eps_s: int = 2
    eval_tick_s: int = 60            # advisory (O-12): the composition calls Engine.evaluate_due() this often; the core has no timer of its own


@dataclass(frozen=True)
class Authorization:
    """Bound to the exact action, single use, with an expiry window (3.5)."""
    request_id: str
    action_hash: str
    nonce: str
    issued_at: datetime
    expires_at: datetime
    policy_version: str


@dataclass(frozen=True)
class Refusal:
    reason: str

    @property
    def token(self) -> str:
        return f"Refusal({self.reason})"


@dataclass(frozen=True)
class Outcome:
    """5.3.  `kind` is 'observed' or 'unverified'; `detail` is a verdict or an unverified reason."""
    kind: str
    detail: str
    effect_attributable: bool = True
    annotations: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    basis: str | None = None

    @property
    def token(self) -> str:
        return self.detail if self.kind == "observed" else f"unverified:{self.detail}"

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "detail": self.detail, "effect_attributable": self.effect_attributable,
                "annotations": list(self.annotations), "sources": list(self.sources), "basis": self.basis}


@dataclass(frozen=True)
class StateAnswer:
    """5.4: a typed answer to a read; never turns a stale or invalid lock into 'locked'."""
    value: str | None
    status: str
    last_observed: str | None
    uncertainties: tuple[str, ...]
    gap_note: bool = False

    @property
    def token(self) -> str:
        return f"StateAnswer({'none' if self.value is None else self.value},{self.status})"


@dataclass(frozen=True)
class Denied:
    reason: str

    @property
    def token(self) -> str:
        return "denied"


class ActuatorUnreachable(Exception):
    """The call failed before any acknowledgment (connection refused, an error status): ISSUE_FAILED."""


class ActuatorLost(Exception):
    """The connection was lost during the call, so it is not known whether the device was told: ISSUE_UNKNOWN."""
