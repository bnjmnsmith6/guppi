"""Everyday 0.1 adversarial: an idempotency key reused for a *different* submission is a conflict, never the earlier request.

Design 4.4: "The idempotency key identifies a submission (principal, channel, typed action, client token).  A duplicate
submission returns the existing request record."  A submission with the same (principal, client token) but a different typed
action is not a duplicate, so it must not be answered with the earlier request's view: a caller that then authorizes and issues
the returned request id would carry out an action nobody asked for in that submission (for example lamp on, when the reused key
carried tv off).  B11 (the same submission sent twice) must keep returning the one existing request.

Offline and simulated only: the Everyday rig (simulated Home Assistant, fake clock), synthetic principals."""
from __future__ import annotations

import pytest

from guppi.everyday.contract import Capability, Refusal, State, TypedAction
from rig import ANN, DIRECT, VOICE, Rig

LAMP_ON = TypedAction(Capability.LAMP_POWER_SET, "on")
LAMP_OFF = TypedAction(Capability.LAMP_POWER_SET, "off")
TV_OFF = TypedAction(Capability.TV_POWER_SET, "off")
TV_ON = TypedAction(Capability.TV_POWER_SET, "on")
TV_INPUT_2 = TypedAction(Capability.TV_INPUT_SELECT, "input_2")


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
    return sum(v.calls for v in rig.engine.views())


@pytest.mark.parametrize("second", [TV_OFF, LAMP_OFF, TV_INPUT_2], ids=lambda a: a.canonical())
def test_same_key_different_action_is_refused_not_answered_with_the_earlier_request(rig, second):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    again = rig.engine.submit(ANN, DIRECT, second, "A")
    assert isinstance(again, Refusal), f"reused key answered with {again!r}"
    assert again.reason == "action_mismatch"
    assert [v.request_id for v in rig.engine.views()] == [first.request_id]
    assert len(_requested(rig)) == 1
    assert rig.engine.view(first.request_id).action == LAMP_ON
    assert rig.engine.view(first.request_id).state is State.REQUESTED


def test_conflict_is_recorded_as_a_refusal_naming_the_new_action(rig):
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    rig.engine.submit(ANN, DIRECT, TV_OFF, "A")
    refused = _refusals(rig)
    assert len(refused) == 1
    assert refused[0].request_id is None
    assert refused[0].body["reason"] == "action_mismatch"
    assert refused[0].body["principal"] == ANN.id
    assert refused[0].body["input"] == TV_OFF.canonical()


def test_same_key_same_action_is_still_the_duplicate_submission_b11(rig):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    dup = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    assert dup.request_id == first.request_id and dup.action == LAMP_ON
    dup_text = rig.engine.submit(ANN, DIRECT, "lamp.power.set", "A", "on")
    assert dup_text.request_id == first.request_id
    assert len(_requested(rig)) == 1 and not _refusals(rig)


def test_same_key_same_action_after_terminal_outcome_is_still_the_duplicate_b11(rig):
    first = rig.run(ANN, LAMP_ON, "A")
    rig.settle(first)
    dup = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    assert dup.request_id == first.request_id
    conflict = rig.engine.submit(ANN, DIRECT, LAMP_OFF, "A")
    assert isinstance(conflict, Refusal) and conflict.reason == "action_mismatch"
    assert _calls(rig) == 1


def test_run_with_reused_key_for_another_action_issues_nothing_new(rig):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    out = rig.engine.run(ANN, DIRECT, TV_OFF, "A")
    assert isinstance(out, Refusal) and out.reason == "action_mismatch"
    assert rig.engine.view(first.request_id).state is State.REQUESTED
    assert _calls(rig) == 0


def test_say_with_reused_key_for_another_action_is_refused(rig):
    first = rig.engine.say(ANN, DIRECT, "turn on the lamp", "A")
    out = rig.engine.say(ANN, DIRECT, "turn off the lamp", "A")
    assert isinstance(out, Refusal) and out.reason == "action_mismatch"
    same = rig.engine.say(ANN, DIRECT, "Turn on the lamp!", "A")
    assert same.request_id == first.request_id
    assert len(_requested(rig)) == 1


def test_text_capability_id_form_conflicts_too(rig):
    rig.engine.submit(ANN, DIRECT, "lamp.power.set", "A", "on")
    out = rig.engine.submit(ANN, DIRECT, "tv.power.set", "A", "off")
    assert isinstance(out, Refusal) and out.reason == "action_mismatch"


def test_conflict_is_checked_before_pause_and_duplicate_still_returns_while_paused(rig):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    rig.engine.pause()
    dup = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    assert dup.request_id == first.request_id
    conflict = rig.engine.submit(ANN, DIRECT, TV_ON, "A")
    assert isinstance(conflict, Refusal) and conflict.reason == "action_mismatch"


def test_conflict_survives_restart(rig):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    engine = rig.restart()
    conflict = engine.submit(ANN, DIRECT, TV_OFF, "A")
    assert isinstance(conflict, Refusal) and conflict.reason == "action_mismatch"
    dup = engine.submit(ANN, DIRECT, LAMP_ON, "A")
    assert dup.request_id == first.request_id and dup.action == LAMP_ON


def test_keys_are_scoped_per_principal(rig):
    a = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    v = rig.engine.submit(VOICE, DIRECT, TV_OFF, "A")
    assert not isinstance(v, Refusal) and v.request_id != a.request_id
    assert v.action == TV_OFF


def test_different_keys_stay_distinct_requests(rig):
    a = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    b = rig.engine.submit(ANN, DIRECT, TV_OFF, "B")
    assert b.request_id != a.request_id and b.action == TV_OFF


def test_refused_first_submission_does_not_reserve_the_key(rig):
    bad = rig.engine.submit(ANN, DIRECT, "tv.power.set", "A", "toggle")
    assert isinstance(bad, Refusal) and bad.reason == "invalid_parameter"
    ok = rig.engine.submit(ANN, DIRECT, TV_OFF, "A")
    assert not isinstance(ok, Refusal) and ok.action == TV_OFF


def test_duplicate_of_a_later_request_returns_that_request_not_the_first(rig):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    second = rig.engine.submit(ANN, DIRECT, TV_OFF, "B")
    dup = rig.engine.submit(ANN, DIRECT, TV_OFF, "B")
    assert dup.request_id == second.request_id and dup.request_id != first.request_id
    assert dup.action == TV_OFF


def test_new_key_while_paused_is_refused_paused(rig):
    rig.engine.pause()
    out = rig.engine.submit(ANN, DIRECT, LAMP_ON, "P")
    assert isinstance(out, Refusal) and out.reason == "paused"
    assert not _requested(rig)


def test_duplicate_returns_this_principals_request_when_another_principal_used_the_same_key_first(rig):
    other = rig.engine.submit(VOICE, DIRECT, LAMP_ON, "A")
    mine = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    assert mine.request_id != other.request_id
    dup = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    assert dup.request_id == mine.request_id
    conflict = rig.engine.submit(ANN, DIRECT, TV_OFF, "A")
    assert isinstance(conflict, Refusal) and conflict.reason == "action_mismatch"
    assert rig.engine.view(other.request_id).state is State.REQUESTED
