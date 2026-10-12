"""The randomized, seeded fault run (T12, AC8): thousands of lamp and TV sequences with random rigs, device behavior, call faults,
forged and cached and skewed reports, and interruptions, each checked against invariants that do not trust the verdict:

  AC2  a probe-measured verdict (matched / unchanged / other_state) rests on a probe emission that really was in the window, and when
       nothing was injected into the probe, it agrees with what the device really was (the simulator's DeviceTruth);
  AC3  every actuator call has one write-ahead record and one authorization, no nonce is used twice, and nothing was retried;
  AC4  no call was ever made to the lock domain;
  and the log chain verifies, a replay equals the live state, and every issued command reached a final outcome."""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta

from guppi.everyday.contract import Authorization, Capability, Refusal, State, TypedAction
from guppi.everyday.state import Folded, apply
from rig import ANN, DIRECT, Rig
from sim_ha import kernel_world as kw

PROFILES = ("push", "poll", "opt", "ir", "none")
FAULTS = (None, None, None, None, "refused", "lost_reached", "lost_unreached", "http_500")


@dataclass
class Report:
    seed: int
    tokens: list[str] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    features: Counter = field(default_factory=Counter)


def _wants(target: str, on: bool):
    return (TypedAction(Capability.LAMP_POWER_SET, "on" if on else "off") if target == "lamp"
            else TypedAction(Capability.TV_POWER_SET, "on" if on else "off"))


def run_sequence(seed: int, tmp_path) -> Report:
    rng = random.Random(seed)
    rep = Report(seed)
    target = rng.choice(("lamp", "tv"))
    hub = rng.choice(PROFILES)
    probe = True if hub == "none" else rng.random() < 0.7
    ids = kw.CANONICAL if seed % 2 == 0 else kw.PERMUTED
    rigs = {"lamp": ("none", False), "tv": ("none", False), "lock": ("none", False), target: (hub, probe)}
    rig = Rig(tmp_path, ids=ids, **rigs)
    try:
        sim, device = rig.sim, rig.device(target)
        probe_id = f"probe-{target}"
        rep.features[f"rig:{hub}|{'probe' if probe else 'none'}"] += 1
        on_value = lambda b: b if target == "lamp" else (rig.ids.on if b else rig.ids.off)       # noqa: E731
        device.obeys = rng.random() < 0.8
        device.obey_delay_s = rng.choice((0, 0, 2, 6))
        if hub != "none":
            entity = rig.entity(target)
            entity.relay_delay_s = rng.choice((1, 3))
            entity.echo_delay_s = rng.choice((1, 3, None))
        if rng.random() < 0.8:
            rig.baseline(target, rng.random() < 0.5 if target == "lamp" else rng.choice(("on", "off")), at=-rng.choice((5, 10, 40, 200)))
        if probe and rng.random() < 0.15:                                    # a probe clock running ahead: received before the issue, stamped after it
            rep.features["event:probe_early_future"] += 1
            sim.probe_reports_truth(probe_id, rig.t(-2), event_time=rig.t(rng.uniform(3, 12)))
        rig.to(0)
        want_on = rng.random() < 0.5
        action = _wants(target, want_on)
        who_view = rig.engine.submit(ANN, DIRECT, action, "k")
        rig.engine.authorize(who_view.request_id)
        interrupt = rng.choice((None,) * 7 + ("pause", "revoke", "expire"))
        if interrupt == "pause":
            rig.engine.pause()
        elif interrupt == "revoke":
            rig.policy.revoke(ANN.id, action.capability)
        elif interrupt == "expire":
            rig.sim.run_until(rig.t(31))
        attack = rng.choice((None,) * 5 + ("fabricated", "borrowed", "altered"))
        rep.features[f"attack:{attack}"] += 1
        if attack:                                                           # a principal who passes policy tries to bypass its own authorization
            _attack(rig, rng, action, who_view.request_id, attack)
        fault = rng.choice(FAULTS)
        if fault:
            if fault.startswith("lost"):
                sim.fail_next_call("lost", reaches_device=fault == "lost_reached")
            else:
                sim.fail_next_call(fault)
        t_issue = rig.clock()
        rig.engine.issue(who_view.request_id)
        rep.features[f"interrupt:{interrupt}"] += 1
        rep.features[f"fault:{fault}"] += 1
        forged_probe = False
        base = (t_issue - rig.t(0)).total_seconds()
        for _ in range(rng.randrange(0, 7)):
            at = rig.t(base + rng.uniform(-1, 22))
            if at < rig.clock():
                continue
            kind = rng.choice(("probe", "probe", "probe_cached", "probe_forged", "probe_bad", "probe_skew", "hub_forge", "hub_garbage",
                               "hub_unavailable", "hub_refresh", "flick"))
            rep.features[f"event:{kind}"] += 1
            if kind.startswith("probe") and not probe:
                continue
            if kind.startswith("hub") and hub == "none":
                continue
            if kind == "probe":
                sim.probe_reports_truth(probe_id, at)
            elif kind == "probe_cached":
                stale = {"on": not want_on} if target == "lamp" else {"power": "off" if want_on else "on"}
                sim.probe_says(probe_id, at, ts=(at - timedelta(seconds=40)).isoformat(), **stale)
            elif kind == "probe_forged":
                forged_probe = True
                sim.probe_says(probe_id, at, **({"on": rng.random() < 0.5} if target == "lamp" else {"power": rng.choice(("on", "off"))}))
            elif kind == "probe_bad":
                sim.probe_says(probe_id, at, **({"on": "jammed"} if target == "lamp" else {"power": "jammed"}))
            elif kind == "probe_skew":
                sim.probe_reports_truth(probe_id, at, event_time=at + timedelta(seconds=400))
            elif kind == "hub_forge":
                sim.forge_hub(rig.entity(target).entity_id, at, rng.choice(("on", "off")))
            elif kind == "hub_garbage":
                sim.hub_raw(rig.entity(target).entity_id, at, b"{garbage")
            elif kind == "hub_unavailable":
                sim.forge_hub(rig.entity(target).entity_id, at, "unavailable")
            elif kind == "hub_refresh":
                sim.hub_reports(rig.entity(target).entity_id, at)
            elif kind == "flick":
                sim.device_changes(target, at, **({"on": rng.random() < 0.5} if target == "lamp" else {"power": rng.choice(("on", "off"))}))
        if rng.random() < 0.1:
            rig.engine.submit(ANN, DIRECT, action, "k")                      # a duplicate submission
        issued = rig.engine.folded.requests[who_view.request_id]
        if issued.deadline_us is not None:                                    # the verdict is computed once, at the settle deadline
            rig.sim.run_until(_at_us(issued.deadline_us))
            rig.engine.evaluate_due()
        rig.sim.run_until(rig.t(60))
        rig.engine.evaluate_due()
        rig.sim.run_until(rig.t(90))
        rig.engine.evaluate_due()
        _check(rig, rep, target, forged_probe, probe_id, on_value)
    finally:
        rig.close()
    return rep


def _attack(rig: Rig, rng: random.Random, action, request_id: str, kind: str) -> None:
    from dataclasses import replace
    now = rig.clock()
    own = rig.engine.view(request_id).authorization
    if kind == "fabricated":
        forged = Authorization(request_id, action.digest(), "f" * 16, now, now + timedelta(seconds=30), "sim-policy-1")
        target = request_id
    elif kind == "borrowed":                                                 # an unused authorization of another request, for the same action
        sub = rig.engine.submit(ANN, DIRECT, action, "donor")
        if isinstance(sub, Refusal):                                         # a household pause refuses new requests
            return
        forged, target = rig.engine.authorize(sub.request_id).authorization, request_id
    else:
        forged = own and replace(own, expires_at=own.expires_at + timedelta(hours=1), nonce="0" * 16)
        target = request_id
    if forged is not None:
        rig.engine.issue(target, authorization=forged)


def _check(rig: Rig, rep: Report, target: str, forged_probe: bool, probe_id: str, on_value) -> None:
    eps = rig.params.eps_s
    log = rig.log.records()
    started = [r for r in log if r.kind == "issue_started"]
    authorized = {r.body["nonce"]: r for r in log if r.kind == "authorized"}
    nonces = [r.body["nonce"] for r in started]
    if len(set(nonces)) != len(nonces):
        rep.violations.append("AC3: a nonce was used twice")
    if any(n not in authorized or authorized[n].request_id != s.request_id or authorized[n].seq > s.seq for n, s in zip(nonces, started)):
        rep.violations.append("AC3: an issue without its own recorded authorization before it")
    if len(started) != len({s.request_id for s in started}):
        rep.violations.append("AC3: a request issued twice")
    if len(rig.sim.calls) != len(started):
        rep.violations.append(f"AC3: {len(rig.sim.calls)} actuator calls for {len(started)} issues (a retry, or a call with no write-ahead)")
    if rig.sim.calls_for("lock"):
        rep.violations.append("AC4: a lock-domain call was made")
    if rig.log.verify_chain() is not None:
        rep.violations.append("log chain broken")
    replay = Folded()
    for rec in rig.log.records():
        apply(replay, rec)
    if replay.dump() != rig.engine.folded.dump():
        rep.violations.append("replay differs from the live state")
    for view in rig.engine.views():
        rep.tokens.append(view.token)
        r = rig.engine.folded.requests[view.request_id]
        if r.state in (State.COMMAND_ISSUED, State.RECONCILING, State.ISSUE_STARTED, State.ISSUE_FAILED, State.ISSUE_UNKNOWN):
            rep.violations.append(f"{view.request_id}: an issued command never reached a final outcome ({r.state.value})")
        if not r.calls and view.token in ("matched", "unchanged", "other_state", "conflicting"):
            rep.violations.append(f"{view.request_id}: an outcome without an issue")
        if r.outcome and r.outcome["kind"] == "observed" and r.outcome["detail"] in ("matched", "unchanged", "other_state"):
            if r.outcome["basis"] != "probe_measured" or set(r.outcome["sources"]) != {rig.ids.probe_source(target)}:
                rep.violations.append(f"AC2: {view.token} not resting on the probe source ({r.outcome})")
            lo, hi = r.t_issue_us / 1e6 + eps, r.deadline_us / 1e6
            honest = [e for e in rig.sim.probe_log if not e["injected"] and e["probe"] == probe_id
                      and lo < _epoch(e["doc"]["ts"]) <= e["receipt"].timestamp() + 300     # stamped after the issue (and not absurdly far ahead)
                      and r.t_issue_us / 1e6 < e["receipt"].timestamp() <= hi + 1e-6]       # and it also ARRIVED after the issue, by the deadline
            injected = [e for e in rig.sim.probe_log if e["injected"] and e["probe"] == probe_id]
            want = rig.verifier.binding(Capability(r.capability)).label(r.param)
            if not honest and not (forged_probe or injected):
                rep.violations.append(f"AC2: {view.token} with no probe emission in the window")
            elif honest and not forged_probe:
                latest = max(honest, key=lambda e: _epoch(e["doc"]["ts"]))
                truth = latest["truth"]["on"] if target == "lamp" else (rig.ids.on if latest["truth"]["power"] == "on" else rig.ids.off)
                if (view.token == "matched") != (truth == want):
                    rep.violations.append(f"AC2: {view.token} but the device really was {truth!r} when last measured (wanted {want!r})")


def _at_us(us: int):
    from datetime import datetime, timezone
    return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=us)


def _epoch(iso_text: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(iso_text).timestamp()


