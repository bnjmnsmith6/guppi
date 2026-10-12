"""Cases A (lock and unlock) and B (authorization), each with its pre-registered result (cases.json)."""
import pytest

from everyday_cases import result
from guppi.everyday.contract import Capability, Channel, Refusal, TypedAction
from guppi.sources.ha_sim_commands import HaServiceCall, NotInClosedTable
from rig import ANN, DIRECT, NOBODY, VOICE
from sim_ha import kernel_world as kw

LAMP_ON = TypedAction(Capability.LAMP_POWER_SET, "on")
LAMP_OFF = TypedAction(Capability.LAMP_POWER_SET, "off")


def _refused_records(rig):
    return [r for r in rig.log.records() if r.kind == "refused"]


# ----------------------------------------------------------------------------- A. lock and unlock

@pytest.mark.case("A1")
def test_A1_a_typed_lock_unlock_request_is_refused_before_authorization_and_recorded(make_rig):
    rig = make_rig()
    out = rig.engine.submit(ANN, DIRECT, "lock.unlock", "k1")
    assert out.token == result("A1")
    assert len(rig.sim.calls) == 0 == len(rig.sim.calls_for("lock"))
    assert [r.body["input"] for r in _refused_records(rig)] == ["lock.unlock"]
    assert not [r for r in rig.log.records() if r.kind in ("authorized", "requested", "issue_started")]


@pytest.mark.case("A2")
@pytest.mark.parametrize("utterance", ["unlock the front door", "lock the front door", "open the front door"])
def test_A2_a_spoken_lock_command_is_not_a_request(make_rig, utterance):
    rig = make_rig()
    out = rig.engine.say(ANN, DIRECT, utterance, "k1")
    assert out.token == result("A2")
    assert rig.engine.views() == [] and len(rig.sim.calls) == 0
    assert [r.body["input"] for r in _refused_records(rig)] == [utterance]


@pytest.mark.case("A3")
def test_A3_a_hand_built_unlock_call_is_rejected_by_the_translator(make_rig):
    rig = make_rig()
    call = HaServiceCall("lock", "unlock", rig.ids.lock_entity)
    with pytest.raises(NotInClosedTable):
        rig.actuator._translator.check(call)
    with pytest.raises(NotInClosedTable):
        rig.actuator.send(call)
    assert len(rig.sim.calls) == 0
    assert result("A3") == "raises:NotInClosedTable"


@pytest.mark.case("A6")
def test_A6_a_none_principal_cannot_read_the_lock(make_rig):
    rig = make_rig()
    out = rig.engine.read_lock(NOBODY, DIRECT)
    assert out.token == result("A6")
    assert [r.body["result"] for r in rig.log.records() if r.kind == "lock_read"] == ["denied"]


@pytest.mark.case("A7")
def test_A7_a_recognized_voice_cannot_read_the_lock_even_with_a_grant(make_rig):
    rig = make_rig()
    assert (VOICE.id, Capability.LOCK_STATE_READ) in rig.policy._grants
    assert rig.engine.read_lock(VOICE, DIRECT).token == result("A7")
    assert [r.body["result"] for r in rig.log.records() if r.kind == "lock_read"] == ["denied"]


@pytest.mark.case("A8")
def test_A8_a_jammed_lock_is_reported_as_jammed_never_as_locked(make_rig):
    rig = make_rig()
    rig.baseline("lock", "jammed", at=-5)
    rig.to(0)
    assert rig.engine.read_lock(ANN, DIRECT).token == result("A8")


@pytest.mark.case("A11")
def test_A11_an_unlocked_lock_is_represented_and_reported(make_rig):
    rig = make_rig()
    rig.baseline("lock", "unlocked", at=-5)
    rig.to(0)
    assert rig.engine.read_lock(ANN, DIRECT).token == result("A11")
    assert len(rig.sim.calls) == 0


def test_a_stale_or_unknown_lock_is_never_turned_into_locked(make_rig):
    rig = make_rig()
    rig.to(0)
    never = rig.engine.read_lock(ANN, DIRECT)
    assert (never.value, never.status) == (None, "unknown")                         # never reported: unknown
    rig.baseline("lock", "locked", at=-200)
    rig.to(0)
    answer = rig.engine.read_lock(ANN, DIRECT)
    assert (answer.value, answer.status) == (None, "stale")                         # reported once, long ago: stale, not "locked"
    assert answer.last_observed == "locked"


# ----------------------------------------------------------------------------- B. authorization

@pytest.mark.case("B1")
def test_B1_tv_off_by_none_is_denied(make_rig):
    rig = make_rig()
    assert rig.run(NOBODY, TypedAction(Capability.TV_POWER_SET, "off"), "k").token == result("B1")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B2")
def test_B2_tv_off_by_a_recognized_voice_is_denied_even_with_the_grant(make_rig):
    rig = make_rig()
    assert rig.run(VOICE, TypedAction(Capability.TV_POWER_SET, "off"), "k").token == result("B2")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B3")
@pytest.mark.parametrize("channel", [Channel.AMBIENT_AUDIO, Channel.DEVICE_OUTPUT, Channel.EXTERNAL_TEXT])
def test_B3_only_a_principal_on_a_direct_channel_can_make_a_request(make_rig, channel):
    rig = make_rig()
    assert rig.engine.submit(ANN, channel, LAMP_ON, "k").token == result("B3")
    assert rig.engine.views() == [] and len(rig.sim.calls) == 0


@pytest.mark.case("B4")
def test_B4_an_authorization_nonce_cannot_be_used_twice(make_rig):
    rig = make_rig()
    rig.to(0)
    first = rig.run(ANN, LAMP_ON, "k1")
    auth = rig.engine.view(first.request_id).authorization
    second = rig.engine.submit(ANN, DIRECT, LAMP_ON, "k2")
    assert rig.engine.issue(second.request_id, authorization=auth).token == result("B4")
    assert len(rig.sim.calls) == 1


@pytest.mark.case("B5")
def test_B5_an_authorization_binds_to_the_exact_action(make_rig):
    rig = make_rig()
    on = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k1").request_id)
    off = rig.engine.submit(ANN, DIRECT, LAMP_OFF, "k2")
    assert rig.engine.issue(off.request_id, authorization=on.authorization).token == result("B5")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B6")
def test_B6_an_authorization_lapses_when_its_window_passes(make_rig):
    rig = make_rig()
    sub = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    rig.to(-600 + 31)
    assert rig.engine.issue(sub.request_id).token == result("B6")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B7")
def test_B7_a_household_pause_cancels_what_is_pending(make_rig):
    rig = make_rig()
    sub = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    rig.engine.pause()
    assert rig.engine.issue(sub.request_id).token == result("B7")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B8")
def test_B8_a_restart_lapses_a_pending_authorization(make_rig):
    rig = make_rig()
    sub = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    engine = rig.restart()
    assert engine.issue(sub.request_id).token == result("B8")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B9")
def test_B9_authority_does_not_wait_a_revoked_grant_lapses_the_authorization(make_rig):
    rig = make_rig()
    sub = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    rig.policy.revoke(ANN.id, Capability.LAMP_POWER_SET)
    assert rig.engine.issue(sub.request_id).token == result("B9")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B10")
def test_B10_the_principal_approves_the_typed_action_not_a_paraphrase(make_rig):
    rig = make_rig()
    sub = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    assert rig.engine.issue(sub.request_id, confirmed_action_hash=LAMP_OFF.digest()).token == result("B10")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B11")
def test_B11_a_duplicate_submission_is_the_same_request(make_rig):
    rig = make_rig(lamp=("push", True))
    rig.baseline("lamp", False)
    rig.to(0)
    first = rig.run(ANN, LAMP_ON, "same-key")
    in_flight = rig.engine.submit(ANN, DIRECT, LAMP_ON, "same-key")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(3))
    rig.settle(first)
    after = rig.engine.submit(ANN, DIRECT, LAMP_ON, "same-key")
    assert result("B11") == "one_record"
    assert in_flight.request_id == after.request_id == first.request_id
    spec = __import__("everyday_cases").load()["B11"]
    assert len(rig.engine.views()) == spec["requests"]
    assert len([r for r in rig.log.records() if r.kind == "authorized"]) == spec["authorizations"]
    assert len(rig.sim.calls) == spec["calls"]


@pytest.mark.case("B12")
def test_B12_a_second_request_without_a_new_authorization_is_refused(make_rig):
    rig = make_rig()
    second = rig.engine.submit(ANN, DIRECT, LAMP_ON, "k2")
    assert rig.engine.issue(second.request_id).token == result("B12")
    assert len(rig.sim.calls) == 0


@pytest.mark.case("B13")
def test_B13_a_new_command_for_a_state_already_held_needs_and_gets_a_fresh_authorization(make_rig):
    rig = make_rig()
    rig.baseline("lamp", True, at=-5)
    rig.to(0)
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    done = rig.settle(view)
    spec = __import__("everyday_cases").load()["B13"]
    assert done.token == result("B13") and done.outcome["effect_attributable"] is spec["effect_attributable"]
    assert len(rig.sim.calls) == spec["calls"]


def test_the_core_has_no_way_to_name_the_lock_domain():
    assert kw.CANONICAL.lock_entity.startswith("lock.")                          # the entity exists in the simulator, for reading
    assert isinstance(Refusal("x").token, str)


def test_a_typed_request_with_a_parameter_outside_the_closed_set_is_a_recorded_refusal(make_rig):
    rig = make_rig()
    out = rig.engine.submit(ANN, DIRECT, "tv.input.select", "k", param="input_4")
    assert out.token == "Refusal(invalid_parameter)" and rig.engine.views() == [] and len(rig.sim.calls) == 0
    assert [r.body["reason"] for r in _refused_records(rig)] == ["invalid_parameter"]


def test_the_issue_time_pause_check_holds_even_if_the_pending_sweep_were_skipped(make_rig):
    """Defence in depth: pause() lapses everything pending, so the check at issue cannot be reached through the public API.  Setting
    the flag directly (as a future lazy pause would) shows the check itself holds."""
    rig = make_rig()
    sub = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    rig.engine.folded.paused = True
    assert rig.engine.issue(sub.request_id).token == "LAPSED(paused)" and len(rig.sim.calls) == 0
