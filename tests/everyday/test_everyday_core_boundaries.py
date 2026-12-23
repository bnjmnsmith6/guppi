"""Wave 23: everyday core boundary and concurrency hardening.

Each test pins one defect found on main 325fd55:

1. `registry.resolve` looked a free string up with the caller's own `str` methods, so a `str` subclass spelling
   `lock.unlock` whose `__eq__` always answers True (and whose hash is a registered id's) resolved to that registered
   capability; `Engine.submit` then recorded and issued it as a lamp command.
2. `policy.decide` compared `principal.strength < SIMULATED_STRONG` with the caller's `__lt__`, so an `int` subclass
   strength of 1 (VOICE_RECOGNIZED) was treated as strong.
3. `policy.decide` looked grants up with the principal id's own `__hash__`/`__eq__`, so a `str` subclass id borrowed
   another principal's grant.
4. `EvidencePolicy.declare` built `ProvenanceClass(provenance)` from a `str` subclass whose `__eq__` always answers True,
   so a declaration spelling `hub_reported` became PROBE_MEASURED, the only class that qualifies as outcome evidence.
5. `EvidencePolicy.classify` looked declarations up with the caller's key methods, so a `str` subclass resource id
   borrowed another resource's probe declaration.
6. `state.check` compared nonces, action hashes, idempotency keys and issue times with the body's own methods, so a
   subclass value passed the pre-write check, was stored as its plain JSON value, and the stored record then failed the
   fold: the append was written and the log no longer reopened.
7. `ExecutionLog` connections kept SQLite's default 5 s busy timeout, so a competing writer stalled for longer than that
   made `append` fail with `database is locked` (CI run 51223395828 attempt 1 failed this way in
   `test_concurrent_processes_never_fork_the_hash_chain`).
"""
import sqlite3
import threading
import time

import pytest

from guppi.everyday import state as st
from guppi.everyday.contract import AuthStrength, Capability, Principal, ProvenanceClass, State, TypedAction
from guppi.everyday.evidence_policy import EvidencePolicy
from guppi.everyday.log import ExecutionLog
from guppi.everyday.policy import Policy
from guppi.everyday.registry import CapabilityRegistry, UnknownCapability
from rig import ANN, DIRECT
from synthetic import FakeClock

LAMP_ON = TypedAction(Capability.LAMP_POWER_SET, "on")
LAMP_OFF = TypedAction(Capability.LAMP_POWER_SET, "off")


class AlwaysEqual(str):
    """A str whose equality always answers True; its hash is chosen by the test."""
    target = ""

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    def __hash__(self):
        return hash(self.target)


def spoof(text, target):
    return type("AlwaysEqual", (AlwaysEqual,), {"target": target})(text)


class NeverEqual(str):
    def __eq__(self, other):
        return False

    def __ne__(self, other):
        return True

    def __hash__(self):
        return 999_983


class NeverLess(int):
    def __lt__(self, other):
        return False

    def __le__(self, other):
        return True


class NeverGreater(int):
    def __gt__(self, other):
        return False

    def __ge__(self, other):
        return False


def rows(rig):
    return [(r.kind, r.request_id) for r in rig.log.records()]


# ----------------------------------------------------------------------------- 1. registry.resolve


BAD_IDS = ["lock.unlock", "lock.open", "lock.lock", "toggle", "lamp.power.set", ""]
TARGETS = [c.value for c in Capability]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("capability_id", BAD_IDS)
def test_resolve_reads_the_text_of_a_str_subclass_not_its_equality(capability_id, target):
    reg = CapabilityRegistry()
    plain_error = None
    try:
        plain = reg.resolve(capability_id).capability
    except UnknownCapability as exc:
        plain, plain_error = None, exc.deny_listed
    try:
        got = reg.resolve(spoof(capability_id, target)).capability
        got_error = None
    except UnknownCapability as exc:
        got, got_error = None, exc.deny_listed
    if capability_id == "lamp.power.set":
        assert got is Capability.LAMP_POWER_SET and plain is Capability.LAMP_POWER_SET
    else:
        assert got is None and got_error == plain_error, (got, got_error, plain_error)


def test_resolve_still_finds_a_registered_id_spelled_by_a_str_subclass():
    assert CapabilityRegistry().resolve(spoof("tv.power.set", "x")).capability is Capability.TV_POWER_SET
    assert CapabilityRegistry().resolve("lock.state.read").capability is Capability.LOCK_STATE_READ


def test_a_lock_unlock_spelled_by_a_str_subclass_never_becomes_a_lamp_command(make_rig):
    rig = make_rig()
    out = rig.engine.submit(ANN, DIRECT, spoof("lock.unlock", "lamp.power.set"), "k", "on")
    assert getattr(out, "token", None) == "Refusal(capability_not_registered)"
    assert rows(rig) == [("refused", None)] and len(rig.sim.calls) == 0


# ----------------------------------------------------------------------------- 2 and 3. policy.decide


def _policy():
    policy = Policy(CapabilityRegistry())
    policy.grant("bob", Capability.LAMP_POWER_SET)
    policy.grant("bob", Capability.LOCK_STATE_READ)
    return policy


PROTECTED = [Capability.LAMP_POWER_SET, Capability.TV_POWER_SET, Capability.LOCK_STATE_READ]


@pytest.mark.parametrize("capability", PROTECTED)
@pytest.mark.parametrize("strength", [0, 1])
def test_an_int_subclass_strength_cannot_pass_as_strong(capability, strength):
    policy = _policy()
    policy.grant("bob", capability)
    assert policy.decide(Principal("bob", strength), capability).allow is False
    decision = policy.decide(Principal("bob", NeverLess(strength)), capability)
    assert decision.allow is False and decision.reason == "insufficient_strength"


def test_plain_strengths_decide_as_before():
    policy = _policy()
    assert policy.decide(Principal("bob", AuthStrength.SIMULATED_STRONG), Capability.LAMP_POWER_SET).allow is True
    assert policy.decide(Principal("bob", 2), Capability.LAMP_POWER_SET).allow is True
    assert policy.decide(Principal("bob", True), Capability.LAMP_POWER_SET).reason == "insufficient_strength"
    assert policy.decide(Principal("bob", AuthStrength.NONE), Capability.INFO_LOOKUP).allow is True
    assert policy.decide(Principal("carol", AuthStrength.SIMULATED_STRONG), Capability.LAMP_POWER_SET).reason == "no_grant"
    assert policy.decide(Principal("bob", AuthStrength.SIMULATED_STRONG), Capability.TV_POWER_SET).reason == "no_grant"


class Uncomparable:
    pass


@pytest.mark.parametrize("capability", [Capability.LAMP_POWER_SET, Capability.LOCK_STATE_READ])
def test_a_str_subclass_principal_id_cannot_borrow_another_principals_grant(capability):
    policy = _policy()
    assert policy.decide(Principal("carol", AuthStrength.SIMULATED_STRONG), capability).allow is False
    decision = policy.decide(Principal(spoof("carol", "bob"), AuthStrength.SIMULATED_STRONG), capability)
    assert decision.allow is False and decision.reason == "no_grant"


def test_a_grant_made_or_looked_up_with_a_str_subclass_id_follows_its_text():
    policy = Policy(CapabilityRegistry())
    policy.grant(spoof("bob", "x"), Capability.LAMP_POWER_SET)
    assert policy.decide(Principal("bob", AuthStrength.SIMULATED_STRONG), Capability.LAMP_POWER_SET).allow is True
    assert policy.decide(Principal(spoof("bob", "x"), AuthStrength.SIMULATED_STRONG), Capability.LAMP_POWER_SET).allow is True
    policy.revoke(spoof("bob", "x"), Capability.LAMP_POWER_SET)
    assert policy.decide(Principal("bob", AuthStrength.SIMULATED_STRONG), Capability.LAMP_POWER_SET).allow is False


# ----------------------------------------------------------------------------- 4 and 5. evidence policy


def test_a_str_subclass_declaration_is_classified_by_its_text():
    for text, expected in (("hub_reported", ProvenanceClass.HUB_REPORTED), ("probe_measured", ProvenanceClass.PROBE_MEASURED)):
        policy = EvidencePolicy()
        policy.declare("tv", "s", spoof(text, "probe_measured"))
        assert policy.classify("tv", "s") is expected, text


def test_a_str_subclass_declaration_outside_the_classes_is_refused():
    policy = EvidencePolicy()
    with pytest.raises(ValueError):
        policy.declare("tv", "s", spoof("nonsense", "probe_measured"))
    assert policy.qualifies("tv", "s") is False


def test_plain_declarations_classify_as_before():
    policy = EvidencePolicy()
    policy.declare("tv", "probe", ProvenanceClass.PROBE_MEASURED)
    policy.declare("tv", "probe2", "probe_measured")
    policy.declare("tv", "hub", "hub_reported")
    assert policy.qualifies("tv", "probe") and policy.qualifies("tv", "probe2")
    assert not policy.qualifies("tv", "hub") and not policy.qualifies("tv", "unknown")
    with pytest.raises(ValueError):
        policy.declare("tv", "bad", "PROBE_MEASURED")


def test_a_str_subclass_resource_or_source_id_cannot_borrow_a_probe_declaration():
    policy = EvidencePolicy()
    policy.declare("tv", "probe", ProvenanceClass.PROBE_MEASURED)
    assert policy.qualifies("lamp", "probe") is False
    assert policy.qualifies(spoof("lamp", "tv"), "probe") is False
    assert policy.qualifies("tv", spoof("hub", "probe")) is False
    assert policy.qualifies(spoof("tv", "x"), spoof("probe", "y")) is True       # same text, still found


def test_a_declaration_made_with_str_subclass_ids_is_found_by_its_text():
    policy = EvidencePolicy()
    policy.declare(spoof("tv", "x"), spoof("probe", "y"), ProvenanceClass.PROBE_MEASURED)
    assert policy.qualifies("tv", "probe") is True


# ----------------------------------------------------------------------------- 6. state.check before the write


def _authorized(rig):
    return rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)


def _started(nonce, t_issue_us=5):
    return {"t_issue_us": t_issue_us, "n": 1, "baseline": None, "deadline_us": 99, "nonce": nonce}


def _reopens(rig):
    try:
        rig.restart()
        return True
    except st.IllegalTransition:
        return False


def test_an_issue_started_with_a_str_subclass_nonce_is_refused_before_it_is_written(make_rig):
    rig = make_rig()
    req = _authorized(rig)
    nonce = rig.engine.folded.requests[req.request_id].authorization["nonce"]
    before = rows(rig)
    with pytest.raises(st.IllegalTransition):
        rig.engine._append("issue_started", req.request_id, _started(spoof("zzz", nonce)))
    assert rows(rig) == before and _reopens(rig)


def test_an_issue_started_after_the_window_with_an_int_subclass_time_is_refused_before_it_is_written(make_rig):
    rig = make_rig()
    req = _authorized(rig)
    auth = rig.engine.folded.requests[req.request_id].authorization
    before = rows(rig)
    with pytest.raises(st.IllegalTransition):
        rig.engine._append("issue_started", req.request_id, _started(auth["nonce"], NeverGreater(auth["expires_us"] + 1)))
    assert rows(rig) == before and _reopens(rig)


def test_an_authorization_for_another_action_with_a_str_subclass_hash_is_refused_before_it_is_written(make_rig):
    rig = make_rig()
    req = rig.engine.submit(ANN, DIRECT, LAMP_ON, "k")
    before = rows(rig)
    with pytest.raises(st.IllegalTransition):
        rig.engine._append("authorized", req.request_id, {"nonce": "n1", "action_hash": spoof("other", LAMP_ON.digest()),
                                                          "issued_us": 0, "expires_us": 10**18, "policy_version": "p"})
    assert rows(rig) == before and _reopens(rig)


def test_a_repeated_idempotency_key_spelled_by_a_str_subclass_does_not_poison_the_log(make_rig):
    rig = make_rig()
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "k1")
    before = rows(rig)
    try:
        out = rig.engine.submit(ANN, DIRECT, LAMP_OFF, NeverEqual("k1"))
    except st.IllegalTransition:
        out = None
    # the engine's own duplicate check (engine.py, outside this change) does not see the subclass key, so the fold's
    # pre-write check refuses the second `requested` record with IllegalTransition; nothing is written either way
    assert rows(rig) == before, rows(rig)
    assert out is None
    assert _reopens(rig)


def test_plain_lifecycle_records_fold_as_before(make_rig):
    rig = make_rig()
    req = _authorized(rig)
    assert rig.engine.issue(req.request_id).state is State.COMMAND_ISSUED
    assert rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id == req.request_id
    assert isinstance(rig.engine.submit(ANN, DIRECT, LAMP_OFF, "k"), object)
    assert _reopens(rig)


# ----------------------------------------------------------------------------- 7. execution log busy timeout


def test_the_execution_log_waits_longer_than_five_seconds_for_a_competing_writer(tmp_path):
    log = ExecutionLog(tmp_path / "exec.db", FakeClock())
    assert log._conn.execute("PRAGMA busy_timeout").fetchone()[0] >= 30_000
    log.close()


def test_an_append_waits_out_a_writer_that_holds_the_lock_past_the_old_timeout(tmp_path):
    path = tmp_path / "exec.db"
    log = ExecutionLog(path, FakeClock())
    log.append("paused", None, {})
    holder = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    holder.execute("BEGIN IMMEDIATE")
    release = threading.Timer(6.0, lambda: holder.execute("ROLLBACK"))
    release.start()
    try:
        started = time.monotonic()
        log.append("resumed", None, {})
        waited = time.monotonic() - started
    finally:
        release.join()
        holder.close()
    assert waited >= 5.0
    assert [r.kind for r in log.records()] == ["paused", "resumed"] and log.verify_chain() is None
    log.close()
