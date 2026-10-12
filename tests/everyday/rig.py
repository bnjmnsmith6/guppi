"""A complete simulated household for the case tests: simulator + kernel harness + policy + engine, on one fake clock.

Times are seconds relative to t_issue = 0 (design 7.2).  The clock starts 600 s before, so baselines can be placed at -10 s, -200 s, ..."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from guppi.everyday.contract import AuthStrength, Bindings, Capability, Channel, Params, Principal
from guppi.everyday.engine import Engine
from guppi.everyday.kernel_reader import KernelReader
from guppi.everyday.log import ExecutionLog
from guppi.everyday.policy import Policy
from guppi.everyday.registry import CapabilityRegistry
from guppi.everyday.verify import Verifier
from guppi.sources.ha_sim_commands import HaSimActuator
from sim_ha import kernel_world as kw
from synthetic import FakeClock

T_ISSUE = datetime(2026, 10, 12, 10, 0, 0, tzinfo=timezone.utc)
ANN = Principal("ann", AuthStrength.SIMULATED_STRONG)
VOICE = Principal("voice", AuthStrength.VOICE_RECOGNIZED)
NOBODY = Principal("guest", AuthStrength.NONE)
DIRECT = Channel.PRINCIPAL_DIRECT


class Rig:
    def __init__(self, tmp_path, *, lamp=("push", True), tv=("push", True), lock=("push", False), ids: kw.EdIds = kw.CANONICAL,
                 supported: frozenset | None = None, lookup_factory=None, actuator_factory=None, grant_ann: bool = True):
        self.tmp_path, self.ids = tmp_path, ids
        self.clock = FakeClock(T_ISSUE - timedelta(seconds=600))
        self.world = kw.build(tmp_path / "evidence.db", self.clock, ids, {"lamp": lamp, "tv": tv, "lock": lock})
        self.sim, self.kernel = self.world.sim, self.world.kernel
        self.registry = CapabilityRegistry()
        self.policy = Policy(self.registry)
        if grant_ann:
            for cap in Capability:
                self.policy.grant(ANN.id, cap)
                self.policy.grant(VOICE.id, cap)               # a grant alone must never be enough for a recognized voice (D3)
        self.bindings: Bindings = kw.bindings(ids, supported)
        self.params = Params()
        self.reader = KernelReader(self.kernel)
        self.verifier = Verifier(self.reader, self.world.policy, self.bindings, self.params)
        self.actuator = actuator_factory(self) if actuator_factory else HaSimActuator(kw.translator(ids), self.sim)
        self.lookup = lookup_factory(self.clock) if lookup_factory else None
        self.log_path = tmp_path / "exec.db"
        self.log = None
        self.engine = self._engine()

    def _engine(self) -> Engine:
        self.log = ExecutionLog(self.log_path, self.clock)
        return Engine(log=self.log, clock=self.clock, registry=self.registry, bindings=self.bindings, policy=self.policy, actuator=self.actuator,
                      reader=self.reader, verifier=self.verifier, params=self.params, lookup=self.lookup)

    def restart(self) -> Engine:
        """The process restarts: a new engine over the same execution log and the same evidence ledger."""
        self.log.close()
        self.engine = self._engine()
        return self.engine

    def close(self) -> None:
        self.log.close()
        self.kernel.close()

    # ----- time
    def t(self, seconds: float) -> datetime:
        return T_ISSUE + timedelta(seconds=seconds)

    def to(self, seconds: float) -> None:
        self.sim.run_until(self.t(seconds))

    def entity(self, name: str):
        return self.sim.entities[{"lamp": self.ids.lamp_entity, "tv": self.ids.tv_entity, "lock": self.ids.lock_entity}[name]]

    def device(self, name: str):
        return self.sim.devices[name]

    # ----- the world before the command
    def baseline(self, name: str, value, at: float = -10, **truth) -> None:
        """Set the device's truth and have every source that exists for it report it at `at` seconds (the pre-issue baseline)."""
        d = self.device(name)
        d.truth.update({"on": value} if name == "lamp" else {"power": value, **truth} if name == "tv" else {"state": value})
        e = self.entity(name) if self._has_hub(name) else None
        if e is not None:
            e.state, e.attributes = d.hub_state()
            self.sim.hub_reports(e.entity_id, self.t(at), event_time=self.t(at))
        if self._has_probe(name):
            self.sim.at(self.t(at), lambda n=name, ev=self.t(at): self.sim.emit_probe(f"probe-{n}", ev))

    def _has_hub(self, name: str) -> bool:
        """Whether GUPPI has a hub *source* for this resource (the Home Assistant entity itself always exists)."""
        return self.entity(name).profile != "none"

    def _has_probe(self, name: str) -> bool:
        return f"probe-{name}" in self.sim.probes

    # ----- doing things
    def run(self, who: Principal, action, key: str):
        return self.engine.run(who, DIRECT, action, key)

    def settle(self, view):
        """Run the world to the request's settle deadline, then evaluate: the verdict is computed once, there."""
        deadline = self.engine.folded.requests[view.request_id].deadline_us
        self.sim.run_until(datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=deadline))
        self.engine.evaluate_due()
        return self.engine.view(view.request_id)

    def kinds(self, request_id: str) -> list[str]:
        return [r.kind for r in self.log.records() if r.request_id == request_id]
