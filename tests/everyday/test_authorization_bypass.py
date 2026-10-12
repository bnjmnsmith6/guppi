"""Regression for the AC3 bypass found in the independent review of PR #10.

`Engine.issue()` used the nonce, expiry and action hash of a caller-supplied Authorization, and `state.apply()` accepted `issue_started`
from any state, so a principal who passed the strength and grant policy could cause an actuator call that had no recorded authorization
for that request.  The recorded `authorized` event is the only source of truth for an authorization; an external object may only
repeat it exactly; and the lifecycle fold refuses a transition whose predecessor is wrong.

Written before the fix and shown failing on the head it was found in (see the acceptance report, section 4)."""
from dataclasses import replace
from datetime import timedelta

import pytest

from guppi.everyday import state as st
from guppi.everyday.contract import Authorization, Capability, State, TypedAction
from guppi.everyday.log import ExecutionLog
from rig import ANN, DIRECT, NOBODY, VOICE

LAMP_ON = TypedAction(Capability.LAMP_POWER_SET, "on")


def fabricated(rig, request_id, action=LAMP_ON, **changes):
    now = rig.clock()
    base = Authorization(request_id, action.digest(), "f" * 16, now, now + timedelta(seconds=30), "sim-policy-1")
    return replace(base, **changes)


def no_issue_recorded(rig, request_id):
    kinds = rig.kinds(request_id)
    return "issue_started" not in kinds and len(rig.sim.calls) == 0


# ----------------------------------------------------------------------------- fabricated: no recorded authorization exists

def test_a_fabricated_authorization_cannot_issue_a_request_that_was_never_authorized(make_rig):
    rig = make_rig()
    req = rig.engine.submit(ANN, DIRECT, LAMP_ON, "k")                              # REQUESTED, authorize() never called
    out = rig.engine.issue(req.request_id, authorization=fabricated(rig, req.request_id))
    assert out.token == "Refusal(no_authorization)"
    assert no_issue_recorded(rig, req.request_id) and "authorized" not in rig.kinds(req.request_id)


def test_a_fabricated_authorization_with_a_different_nonce_cannot_replace_the_recorded_one(make_rig):
    rig = make_rig()
    req = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    out = rig.engine.issue(req.request_id, authorization=fabricated(rig, req.request_id))
    assert out.token == "Refusal(authorization_mismatch)" and no_issue_recorded(rig, req.request_id)


# ----------------------------------------------------------------------------- borrowed from another request

def test_an_unused_authorization_borrowed_from_another_request_cannot_issue_a_request_that_has_none(make_rig):
    rig = make_rig()
    donor = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "donor").request_id)
    thief = rig.engine.submit(ANN, DIRECT, LAMP_ON, "thief")                        # same action, never authorized
    out = rig.engine.issue(thief.request_id, authorization=donor.authorization)
    assert out.token == "Refusal(no_authorization)" and no_issue_recorded(rig, thief.request_id)
    # the donor's authorization was not burned: it still issues its own request, once
    assert rig.engine.issue(donor.request_id).state is State.COMMAND_ISSUED and len(rig.sim.calls) == 1


def test_an_unused_authorization_borrowed_from_another_request_cannot_replace_one_the_request_already_has(make_rig):
    rig = make_rig()
    donor = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "donor").request_id)
    other = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "other").request_id)
    out = rig.engine.issue(other.request_id, authorization=donor.authorization)
    assert out.token == "Refusal(authorization_mismatch)" and no_issue_recorded(rig, other.request_id)
    assert rig.engine.issue(donor.request_id).state is State.COMMAND_ISSUED and len(rig.sim.calls) == 1


# ----------------------------------------------------------------------------- altered copies of the recorded authorization

@pytest.mark.parametrize("field", ["request_id", "nonce", "issued_at", "expires_at", "policy_version"])
def test_an_altered_copy_of_the_recorded_authorization_is_refused(make_rig, field):
    rig = make_rig()
    req = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    real = req.authorization
    altered = {"request_id": "r99", "nonce": "0" * 16, "issued_at": real.issued_at + timedelta(seconds=1),
               "expires_at": real.expires_at + timedelta(hours=1), "policy_version": "other"}[field]
    rig.to(-600 + 31)                                                                # the real window has passed; an altered expiry would revive it
    out = rig.engine.issue(req.request_id, authorization=replace(real, **{field: altered}))
    assert out.token == "Refusal(authorization_mismatch)" and no_issue_recorded(rig, req.request_id)


def test_the_recorded_authorization_alone_still_issues_and_a_faithful_copy_is_accepted(make_rig):
    rig = make_rig()
    req = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    assert rig.engine.issue(req.request_id, authorization=req.authorization).state is State.COMMAND_ISSUED and len(rig.sim.calls) == 1


def test_a_recorded_authorization_still_lapses_by_its_recorded_window_whatever_is_presented(make_rig):
    rig = make_rig()
    req = rig.engine.authorize(rig.engine.submit(ANN, DIRECT, LAMP_ON, "k").request_id)
    rig.to(-600 + 31)
    assert rig.engine.issue(req.request_id).token == "LAPSED(window_expired)" and len(rig.sim.calls) == 0


# ----------------------------------------------------------------------------- missing, denied, or the wrong principal

def test_a_denied_request_cannot_be_issued_with_a_fabricated_authorization(make_rig):
    rig = make_rig()
    req = rig.engine.authorize(rig.engine.submit(VOICE, DIRECT, LAMP_ON, "k").request_id)
    assert req.token == "denied"
    out = rig.engine.issue(req.request_id, authorization=fabricated(rig, req.request_id))
    assert out.token == "denied" and no_issue_recorded(rig, req.request_id)
    nobody = rig.engine.authorize(rig.engine.submit(NOBODY, DIRECT, LAMP_ON, "n").request_id)
    assert rig.engine.issue(nobody.request_id, authorization=fabricated(rig, nobody.request_id)).token == "denied"
    assert len(rig.sim.calls) == 0


def test_a_missing_authorization_is_refused(make_rig):
    rig = make_rig()
    req = rig.engine.submit(ANN, DIRECT, LAMP_ON, "k")
    assert rig.engine.issue(req.request_id).token == "Refusal(no_authorization)" and no_issue_recorded(rig, req.request_id)


# ----------------------------------------------------------------------------- the lifecycle fold refuses illegal transitions

def _requested(log, rid="r1", action=LAMP_ON):
    log.append("requested", rid, {"key": "k", "principal": "ann", "strength": 2, "channel": "principal_direct",
                                  "capability": action.capability.value, "param": action.param, "action_hash": action.digest()})


def _authorized(log, rid="r1", nonce="n1", action=LAMP_ON, expires_us=10**18):
    log.append("authorized", rid, {"nonce": nonce, "action_hash": action.digest(), "issued_us": 0, "expires_us": expires_us, "policy_version": "p"})


def _started(nonce="n1", t_issue_us=5):
    return {"t_issue_us": t_issue_us, "n": 1, "baseline": None, "deadline_us": 99, "nonce": nonce}


def fold(log):
    f = st.Folded()
    for rec in log.records():
        st.apply(f, rec)
    return f


def test_issue_started_cannot_follow_requested(tmp_path, make_rig):
    rig = make_rig()
    log = ExecutionLog(tmp_path / "x.db", rig.clock)
    _requested(log)
    log.append("issue_started", "r1", _started())
    with pytest.raises(st.IllegalTransition):
        fold(log)


@pytest.mark.parametrize("make", [
    pytest.param(lambda log: log.append("issue_started", "r1", _started(nonce="other")), id="a-nonce-the-request-was-not-given"),
    pytest.param(lambda log: log.append("issue_started", "r1", _started(t_issue_us=10**19)), id="after-the-recorded-window"),
    pytest.param(lambda log: (log.append("issue_started", "r1", _started()), log.append("issue_started", "r1", _started())), id="twice"),
    pytest.param(lambda log: log.append("command_issued", "r1", {}), id="command-issued-without-issue-started"),
    pytest.param(lambda log: log.append("outcome", "r1", {"kind": "observed", "detail": "matched", "annotations": []}), id="outcome-without-issue"),
])
def test_other_illegal_transitions_after_authorization_are_refused(tmp_path, make_rig, make):
    rig = make_rig()
    log = ExecutionLog(tmp_path / "x.db", rig.clock)
    _requested(log)
    _authorized(log)
    make(log)
    with pytest.raises(st.IllegalTransition):
        fold(log)


def test_a_nonce_consumed_by_another_request_cannot_be_used_again(tmp_path, make_rig):
    rig = make_rig()
    log = ExecutionLog(tmp_path / "x.db", rig.clock)
    _requested(log, "r1")
    _authorized(log, "r1", "shared")
    log.append("issue_started", "r1", _started("shared"))
    _requested(log, "r2")
    _authorized(log, "r2", "shared")
    log.append("issue_started", "r2", _started("shared"))
    with pytest.raises(st.IllegalTransition):
        fold(log)


def test_a_tampered_log_with_a_forged_issue_makes_the_engine_refuse_to_start(make_rig):
    """Fail closed: an engine will not run over a log whose lifecycle is impossible."""
    rig = make_rig()
    _requested(rig.log, "r1")
    rig.log.append("issue_started", "r1", _started())
    with pytest.raises(st.IllegalTransition):
        rig.restart()


def test_the_engine_never_appends_a_record_the_fold_would_refuse(make_rig):
    rig = make_rig()
    req = rig.engine.submit(ANN, DIRECT, LAMP_ON, "k")
    with pytest.raises(st.IllegalTransition):
        rig.engine._append("issue_started", req.request_id, _started())
    assert "issue_started" not in rig.kinds(req.request_id) and rig.engine.view(req.request_id).state is State.REQUESTED
