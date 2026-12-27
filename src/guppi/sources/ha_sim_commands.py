"""The closed table from a typed action to one single-entity Home Assistant service call (design 2.1, 3.4).

Nothing outside the table can be translated and nothing about a lock is in it: an unlock call built by hand is rejected here, and
the core cannot construct one at all.  Every call names exactly one entity.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from guppi.everyday.contract import ActuatorLost, ActuatorUnreachable, Capability, TypedAction


class NotInClosedTable(Exception):
    pass


class TransportRefused(Exception):
    """The connection was refused before anything was sent."""


class TransportLost(Exception):
    """The connection dropped during the call."""


class TransportHttpError(Exception):
    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


@dataclass(frozen=True)
class HaServiceCall:
    domain: str
    service: str
    entity_id: str                       # exactly one entity, never a list
    data: tuple = ()


# (capability, parameter) -> (domain, service); the parameter of a source selection is the slot, resolved to the vendor's name below
TABLE: Mapping[tuple[Capability, str], tuple[str, str]] = {
    (Capability.TV_POWER_SET, "on"): ("media_player", "turn_on"),
    (Capability.TV_POWER_SET, "off"): ("media_player", "turn_off"),
    (Capability.TV_INPUT_SELECT, "input_1"): ("media_player", "select_source"),
    (Capability.TV_INPUT_SELECT, "input_2"): ("media_player", "select_source"),
    (Capability.TV_INPUT_SELECT, "input_3"): ("media_player", "select_source"),
    (Capability.LAMP_POWER_SET, "on"): ("light", "turn_on"),
    (Capability.LAMP_POWER_SET, "off"): ("light", "turn_off"),
}
ALLOWED_SERVICES = frozenset(TABLE.values())


class HaCommandTranslator:
    def __init__(self, *, tv_entity: str, lamp_entity: str, tv_sources: Mapping[str, str]):
        self.tv_entity, self.lamp_entity, self.tv_sources = tv_entity, lamp_entity, dict(tv_sources)

    def translate(self, action: TypedAction) -> HaServiceCall:
        try:
            domain, service = TABLE[(action.capability, action.param)]
        except KeyError:
            raise NotInClosedTable(f"{action.capability.value}({action.param}) is not in the table") from None
        if domain == "light":
            return HaServiceCall(domain, service, self.lamp_entity)
        data = (("source", self.tv_sources[action.param]),) if service == "select_source" else ()
        return HaServiceCall(domain, service, self.tv_entity, data)

    def check(self, call: HaServiceCall) -> HaServiceCall:
        """Accept only a call that ``translate`` can produce: the service on *its* entity, with exactly the data the table sends."""
        # Every field must be an exact built-in: a str or tuple subclass can override equality and compare equal to anything allowed.
        if type(call) is not HaServiceCall or type(call.domain) is not str or type(call.service) is not str \
                or type(call.entity_id) is not str or type(call.data) is not tuple:
            raise NotInClosedTable(f"{call!r} is not an exact HaServiceCall of built-in str and tuple fields")
        if (call.domain, call.service) not in ALLOWED_SERVICES \
                or call.entity_id not in (self.tv_entity, self.lamp_entity):
            raise NotInClosedTable(f"{call.domain}.{call.service} on {call.entity_id!r}")
        entity = self.lamp_entity if call.domain == "light" else self.tv_entity
        if call.service == "select_source":
            data_ok = len(call.data) == 1 and type(call.data[0]) is tuple and len(call.data[0]) == 2 \
                and type(call.data[0][0]) is str and type(call.data[0][1]) is str \
                and any(call.data == (("source", name),) for name in self.tv_sources.values())
        else:
            data_ok = call.data == ()
        if call.entity_id != entity or not data_ok:
            raise NotInClosedTable(f"{call.domain}.{call.service} on {call.entity_id!r} with {call.data!r}")
        return call


class Transport(Protocol):
    def call_service(self, domain: str, service: str, entity_id: str, data: Mapping[str, Any]) -> list: ...


class HaSimActuator:
    """The Actuator port for the simulated hub.  It performs one call per ``execute`` and never retries."""

    def __init__(self, translator: HaCommandTranslator, transport: Transport):
        self._translator, self._transport = translator, transport

    def execute(self, action: TypedAction) -> None:
        self.send(self._translator.translate(action))

    def send(self, call: HaServiceCall) -> None:
        call = self._translator.check(call)
        try:
            self._transport.call_service(call.domain, call.service, call.entity_id, dict(call.data))
        except (TransportRefused, TransportHttpError) as exc:
            raise ActuatorUnreachable(str(exc)) from exc
        except TransportLost as exc:
            raise ActuatorLost(str(exc)) from exc
