"""Everyday 0.1 adversarial: a caller with the same principal id but a weaker AuthStrength must not be handed a stronger
caller's request by repeating its idempotency key.

Design 3.5: a Principal is "id plus an AuthStrength", and TV and lamp commands "need SIMULATED_STRONG"; NONE and
VOICE_RECOGNIZED are denied.  Design 4.4: the idempotency key identifies a submission (principal, channel, typed action, client
token), and only "a duplicate submission returns the existing request record".  Authorization and issue use the strength recorded
on the request (the original submitter's), so a weaker caller that repeats the same key and action and receives the pending
request can run() it, and the command is issued under the strong authority it never presented.  A weaker caller repeating a key is
not a duplicate submission: it is refused, and the earlier request is left untouched.  B11 (the same submission sent twice, by
the same principal at the same strength) must keep returning the one existing request.

Also included: the auditor's five pins for idempotency-conflict mutants that survived tests/everyday after PR #57
(weak-strength caller, lock read and unsupported action reusing a key with a different action, untrusted channel reading by key,
and the channel recorded on a conflict refusal).

Offline and simulated only: the Everyday rig (simulated Home Assistant, fake clock), synthetic principals."""
from __future__ import annotations

import pytest

from guppi.everyday.contract import AuthStrength, Capability, Channel, Principal, Refusal, State, TypedAction
from rig import ANN, DIRECT, Rig

ON = TypedAction(Capability.LAMP_POWER_SET, "on")
OFF = TypedAction(Capability.LAMP_POWER_SET, "off")
LOCK = TypedAction(Capability.LOCK_STATE_READ)

ANN_NONE = Principal("ann", AuthStrength.NONE)
ANN_VOICE = Principal("ann", AuthStrength.VOICE_RECOGNIZED)
WEAKER = [ANN_NONE, ANN_VOICE]
WEAKER_IDS = ["none", "voice_recognized"]


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    r.close()


def _requested(rig):
    return [r for r in rig.log.records() if r.kind == "requested"]


def _refusals(rig):
    return [r for r in rig.log.records() if r.kind == "refused"]


def _calls(rig):
    return len(rig.sim.calls)


def _is_refusal(x):
    assert isinstance(x, Refusal), f"weaker caller was answered with {x!r}"
    return x


# ------------------------------------------------------------------ the bug: weaker caller, same key, same action
@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_repeating_a_pending_request_is_refused_not_handed_it(rig, weak):
    first = rig.engine.submit(ANN, DIRECT, ON, "A")
    out = _is_refusal(rig.engine.submit(weak, DIRECT, ON, "A"))
    assert out.reason == "insufficient_strength"
    assert rig.engine.view(first.request_id).state is State.REQUESTED
    assert len(_requested(rig)) == 1


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_run_on_an_authorized_request_issues_nothing(rig, weak):
    first = rig.engine.submit(ANN, DIRECT, ON, "A")
    assert rig.engine.authorize(first.request_id).state is State.AUTHORIZED
    out = _is_refusal(rig.engine.run(weak, DIRECT, ON, "A"))
    assert out.reason == "insufficient_strength"
    again = rig.engine.view(first.request_id)
    assert again.state is State.AUTHORIZED and again.calls == 0
    assert _calls(rig) == 0
    # the strong principal's own request is still issuable afterwards: the refusal did not touch it
    assert rig.engine.issue(first.request_id).state is State.COMMAND_ISSUED
    assert _calls(rig) == 1


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_run_on_a_pending_request_neither_authorizes_nor_issues(rig, weak):
    first = rig.engine.submit(ANN, DIRECT, ON, "A")
    out = _is_refusal(rig.engine.run(weak, DIRECT, ON, "A"))
    assert out.reason == "insufficient_strength"
    again = rig.engine.view(first.request_id)
    assert again.state is State.REQUESTED and again.authorization is None and again.calls == 0
    assert not [r for r in rig.log.records() if r.kind in ("authorized", "denied", "issue_started")]
    assert _calls(rig) == 0


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_say_repeating_the_key_is_refused(rig, weak):
    first = rig.engine.say(ANN, DIRECT, "turn on the lamp", "A")
    rig.engine.authorize(first.request_id)
    out = _is_refusal(rig.engine.say(weak, DIRECT, "turn on the lamp", "A"))
    assert out.reason == "insufficient_strength"
    assert rig.engine.view(first.request_id).state is State.AUTHORIZED


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_text_capability_form_is_refused_too(rig, weak):
    rig.engine.submit(ANN, DIRECT, "lamp.power.set", "A", "on")
    out = _is_refusal(rig.engine.submit(weak, DIRECT, "lamp.power.set", "A", "on"))
    assert out.reason == "insufficient_strength"


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_refusal_is_recorded_and_the_request_is_unchanged(rig, weak):
    first = rig.engine.submit(ANN, DIRECT, ON, "A")
    before = rig.engine.view(first.request_id)
    rig.engine.submit(weak, DIRECT, ON, "A")
    refused = _refusals(rig)
    assert len(refused) == 1
    assert refused[0].request_id is None
    assert refused[0].body == {"reason": "insufficient_strength", "principal": "ann", "channel": "principal_direct",
                               "input": ON.canonical()}
    assert rig.engine.view(first.request_id) == before


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_is_refused_after_restart(rig, weak):
    first = rig.engine.submit(ANN, DIRECT, ON, "A")
    engine = rig.restart()                                   # restart lapses the pending request; the key still names it
    out = _is_refusal(engine.submit(weak, DIRECT, ON, "A"))
    assert out.reason == "insufficient_strength"
    dup = engine.submit(ANN, DIRECT, ON, "A")
    assert dup.request_id == first.request_id


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_is_refused_while_paused(rig, weak):
    rig.engine.submit(ANN, DIRECT, ON, "A")
    rig.engine.pause()
    out = _is_refusal(rig.engine.submit(weak, DIRECT, ON, "A"))
    assert out.reason == "insufficient_strength"


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_is_refused_after_the_terminal_outcome(rig, weak):
    first = rig.run(ANN, ON, "A")
    rig.settle(first)
    out = _is_refusal(rig.engine.submit(weak, DIRECT, ON, "A"))
    assert out.reason == "insufficient_strength"
    assert _calls(rig) == 1


def test_none_caller_repeating_a_voice_recognized_request_is_refused(rig):
    rig.engine.submit(ANN_VOICE, DIRECT, ON, "A")
    out = _is_refusal(rig.engine.submit(ANN_NONE, DIRECT, ON, "A"))
    assert out.reason == "insufficient_strength"


# ------------------------------------------------------------------ unchanged: same strength, and a stronger caller
@pytest.mark.parametrize("who", [ANN, ANN_VOICE, ANN_NONE], ids=["strong", "voice_recognized", "none"])
def test_same_strength_duplicate_is_still_the_same_request_b11(rig, who):
    first = rig.engine.submit(who, DIRECT, ON, "A")
    dup = rig.engine.submit(Principal(who.id, who.strength), DIRECT, ON, "A")
    assert not isinstance(dup, Refusal) and dup.request_id == first.request_id
    assert len(_requested(rig)) == 1 and not _refusals(rig)


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_stronger_caller_repeating_a_weaker_request_still_gets_that_request_which_stays_denied(rig, weak):
    # not a downgrade: the request keeps the strength it was recorded with, so run() is denied and nothing is issued
    first = rig.engine.submit(weak, DIRECT, ON, "A")
    dup = rig.engine.submit(ANN, DIRECT, ON, "A")
    assert not isinstance(dup, Refusal) and dup.request_id == first.request_id
    out = rig.engine.run(ANN, DIRECT, ON, "A")
    assert out.token == "denied"
    assert _calls(rig) == 0


def test_weaker_caller_with_a_fresh_key_still_creates_its_own_request_and_is_denied_b1(rig):
    rig.engine.submit(ANN, DIRECT, ON, "A")
    own = rig.engine.submit(ANN_NONE, DIRECT, ON, "B")
    assert not isinstance(own, Refusal) and own.request_id != "r1"
    assert rig.engine.run(ANN_NONE, DIRECT, ON, "C").token == "denied"
    assert _calls(rig) == 0


def test_other_principal_id_with_weak_strength_gets_its_own_request(rig):
    first = rig.engine.submit(ANN, DIRECT, ON, "A")
    other = rig.engine.submit(Principal("guest", AuthStrength.NONE), DIRECT, ON, "A")
    assert not isinstance(other, Refusal) and other.request_id != first.request_id


# ------------------------------------------------------------------ ordering relative to the other submission checks
@pytest.mark.parametrize("ch", [c for c in Channel if c is not Channel.PRINCIPAL_DIRECT])
def test_untrusted_channel_is_refused_as_channel_before_the_strength_check(rig, ch):
    rig.engine.submit(ANN, DIRECT, ON, "A")
    out = rig.engine.submit(ANN_NONE, ch, ON, "A")
    assert isinstance(out, Refusal) and out.reason == "not_a_principal_channel"


@pytest.mark.parametrize("weak", WEAKER, ids=WEAKER_IDS)
def test_weaker_caller_with_a_different_action_is_still_the_action_conflict(rig, weak):
    rig.engine.submit(ANN, DIRECT, ON, "A")
    out = rig.engine.submit(weak, DIRECT, OFF, "A")
    assert isinstance(out, Refusal) and out.reason == "action_mismatch"


def test_weaker_caller_with_an_invalid_parameter_is_still_invalid_parameter(rig):
    rig.engine.submit(ANN, DIRECT, ON, "A")
    out = rig.engine.submit(ANN_NONE, DIRECT, "lamp.power.set", "A", "toggle")
    assert isinstance(out, Refusal) and out.reason == "invalid_parameter"


# ------------------------------------------------------------------ auditor pins for PR #57 survivors
def _mismatch(x):
    assert isinstance(x, Refusal) and x.reason == "action_mismatch", x


def test_weak_caller_conflict(rig):                         # A05
    rig.engine.submit(ANN, DIRECT, ON, "A")
    _mismatch(rig.engine.submit(Principal("ann", AuthStrength.NONE), DIRECT, OFF, "A"))


def test_non_command_reusing_a_command_key(rig):            # A06, A19
    rig.engine.submit(ANN, DIRECT, ON, "A")
    _mismatch(rig.engine.submit(ANN, DIRECT, LOCK, "A"))


def test_unsupported_action_reusing_a_key(rig):             # A07
    rig.engine.submit(ANN, DIRECT, ON, "A")
    object.__setattr__(rig.engine._bindings, "supported", frozenset({Capability.LAMP_POWER_SET}))
    _mismatch(rig.engine.submit(ANN, DIRECT, TypedAction(Capability.TV_POWER_SET, "off"), "A"))


@pytest.mark.parametrize("ch", [c for c in Channel if c is not Channel.PRINCIPAL_DIRECT])
def test_non_principal_channel_never_sees_a_request(rig, ch):   # A14
    rig.engine.submit(ANN, DIRECT, ON, "A")
    for a in (ON, OFF):
        out = rig.engine.submit(ANN, ch, a, "A")
        assert isinstance(out, Refusal) and out.reason == "not_a_principal_channel", out


def test_conflict_record_is_exact(rig):                     # A10
    rig.engine.submit(ANN, DIRECT, ON, "A")
    rig.engine.submit(ANN, DIRECT, OFF, "A")
    assert rig.log.records()[-1].body == {"reason": "action_mismatch", "principal": "ann", "channel": "principal_direct",
                                          "input": OFF.canonical()}
