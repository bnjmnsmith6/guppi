"""Cases C (outcome and verification), each with fixed inputs and its one registered result (cases.json).  Times are seconds relative to t_issue."""
import pytest

from everyday_cases import load, result
from guppi.everyday.contract import Capability, Role, TypedAction
from rig import ANN
from sim_ha.world import iso

LAMP_ON = TypedAction(Capability.LAMP_POWER_SET, "on")
TV_OFF = TypedAction(Capability.TV_POWER_SET, "off")


def lamp_case(make_rig, *, lamp=("push", True), baseline=False, baseline_at=-10, **kw):
    """The default scene: the lamp reported `baseline` at -10 s (or not at all, with baseline=None)."""
    rig = make_rig(lamp=lamp, **kw)
    if baseline is not None:
        rig.baseline("lamp", baseline, at=baseline_at)
    rig.to(0)
    return rig


@pytest.mark.case("C1")
def test_C1_the_device_obeys_and_the_probe_confirms(make_rig):
    rig = lamp_case(make_rig)
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(3))
    done = rig.settle(view)
    assert done.token == result("C1") and done.outcome["basis"] == "probe_measured" and done.outcome["effect_attributable"] is True


@pytest.mark.case("C2")
def test_C2_an_ignored_command_is_unchanged_not_matched(make_rig):
    rig = lamp_case(make_rig)
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")                                       # HA answers 200, the device does nothing
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    assert rig.settle(view).token == result("C2")


@pytest.mark.case("C2b")
def test_C2b_without_a_probe_the_hub_alone_cannot_say(make_rig):
    rig = lamp_case(make_rig, lamp=("push", False))
    rig.device("lamp").obeys = False
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.hub_reports(rig.ids.lamp_entity, rig.t(4))
    assert rig.settle(view).token == result("C2b")


@pytest.mark.case("C3")
def test_C3_an_optimistic_echo_is_not_a_confirmation(make_rig):
    rig = lamp_case(make_rig, lamp=("opt", False))
    rig.device("lamp").obeys = False
    rig.entity("lamp").echo_delay_s = 3
    view = rig.run(ANN, LAMP_ON, "k")
    assert rig.settle(view).token == result("C3")


@pytest.mark.case("C3b")
def test_C3b_an_echo_against_an_independent_probe_is_a_conflict(make_rig):
    rig = lamp_case(make_rig, lamp=("opt", True))
    rig.device("lamp").obeys = False
    rig.entity("lamp").echo_delay_s = 3
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    assert rig.settle(view).token == result("C3b")


@pytest.mark.case("C3c")
def test_C3c_the_probe_confirms_and_the_echo_only_corroborates(make_rig):
    rig = lamp_case(make_rig, lamp=("opt", True))
    rig.entity("lamp").echo_delay_s = 3
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    done = rig.settle(view)
    assert done.token == result("C3c") and done.outcome["sources"] == [rig.ids.probe_source("lamp")]


@pytest.mark.case("C4")
def test_C4_an_infrared_tv_with_an_assumed_state_stays_unverified_and_is_not_retried(make_rig):
    rig = make_rig(tv=("ir", False))
    rig.baseline("tv", "on")
    rig.entity("tv").echo_delay_s = 3
    rig.to(0)
    view = rig.run(ANN, TV_OFF, "k")
    assert rig.settle(view).token == result("C4")
    assert len(rig.sim.calls) == load()["C4"]["calls"] and view.calls == 1


@pytest.mark.case("C4b")
def test_C4b_an_infrared_tv_that_reports_nothing_stays_unverified(make_rig):
    rig = make_rig(tv=("ir", False))
    rig.baseline("tv", "on")
    rig.entity("tv").echo_delay_s = None
    rig.to(0)
    view = rig.run(ANN, TV_OFF, "k")
    assert rig.settle(view).token == result("C4b")
    assert len(rig.sim.calls) == load()["C4b"]["calls"]


@pytest.mark.case("C5")
def test_C5_a_cached_state_delivered_late_does_not_count(make_rig):
    rig = lamp_case(make_rig)
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_says("probe-lamp", rig.t(3), on=False, ts=iso(rig.t(-30)))        # new sequence number, old event time
    assert rig.settle(view).token == result("C5")


@pytest.mark.case("C5b")
def test_C5b_a_cached_state_that_equals_the_request_is_never_matched(make_rig):
    rig = lamp_case(make_rig, baseline=None)
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_says("probe-lamp", rig.t(3), on=True, ts=iso(rig.t(-30)))
    assert rig.settle(view).token == result("C5b")


@pytest.mark.case("C6")
def test_C6_a_slow_confirmation_inside_the_settle_window_matches(make_rig):
    rig = make_rig(tv=("push", True))
    rig.baseline("tv", "on")
    rig.to(0)
    view = rig.run(ANN, TV_OFF, "k")
    rig.sim.probe_reports_truth("probe-tv", rig.t(8))
    assert rig.settle(view).token == result("C6")


@pytest.mark.case("C7")
def test_C7_a_confirmation_after_the_settle_window_is_a_note_not_a_rewrite(make_rig):
    rig = make_rig(tv=("push", True))
    rig.baseline("tv", "on")
    rig.to(0)
    view = rig.run(ANN, TV_OFF, "k")
    rig.sim.probe_reports_truth("probe-tv", rig.t(20))
    done = rig.settle(view)
    assert done.token == result("C7") and done.late_evidence == ()
    rig.to(21)
    rig.engine.evaluate_due()
    after = rig.engine.view(view.request_id)
    assert after.token == result("C7") and after.outcome == done.outcome                   # the terminal record is not rewritten
    registered = rig.bindings.role(Role.TV_POWER).label(load()["C7"]["late_evidence"])
    assert [n["value"] for n in after.late_evidence] == [registered]
    assert len([r for r in rig.log.records() if r.kind == "outcome"]) == 1


@pytest.mark.case("C8")
def test_C8_a_hub_ahead_of_the_device_is_a_conflict(make_rig):
    rig = lamp_case(make_rig)
    rig.device("lamp").obey_delay_s = 6                                    # the device is slow
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.hub_says(rig.ids.lamp_entity, rig.t(3), "on")                  # the integration reports on at once
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))                    # the probe still reads off
    assert rig.settle(view).token == result("C8")


@pytest.mark.case("C9")
def test_C9_a_state_already_held_matches_but_the_effect_is_not_attributable(make_rig):
    rig = lamp_case(make_rig, baseline=True, baseline_at=-5)
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(4))
    done = rig.settle(view)
    assert done.token == result("C9") and done.outcome["effect_attributable"] is load()["C9"]["effect_attributable"]


@pytest.mark.case("C10")
def test_C10_a_probe_clock_far_ahead_is_invalid_evidence(make_rig):
    rig = lamp_case(make_rig, lamp=("none", True))
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_reports_truth("probe-lamp", rig.t(3), event_time=rig.t(403))
    assert rig.settle(view).token == result("C10")


@pytest.mark.case("C11")
def test_C11_a_source_name_outside_the_three_slots_is_invalid_evidence(make_rig):
    rig = make_rig(tv=("none", True))
    rig.baseline("tv", "on", input="input_1")
    rig.to(0)
    view = rig.run(ANN, TypedAction(Capability.TV_INPUT_SELECT, "input_2"), "k")
    rig.sim.probe_says("probe-tv", rig.t(5), input="hdmi_4")
    assert rig.settle(view).token == result("C11")


@pytest.mark.case("C12")
def test_C12_a_terminal_state_value_on_a_boolean_is_invalid_evidence(make_rig):
    rig = lamp_case(make_rig, lamp=("none", True))
    view = rig.run(ANN, LAMP_ON, "k")
    rig.sim.probe_says("probe-lamp", rig.t(3), on="jammed")
    assert rig.settle(view).token == result("C12")


@pytest.mark.case("C13")
def test_C13_a_confirmation_inside_the_skew_margin_fails_closed(make_rig):
    rig = lamp_case(make_rig)
    view = rig.run(ANN, LAMP_ON, "k")                                     # the hub relays at +1 s too
    rig.sim.probe_reports_truth("probe-lamp", rig.t(1))
    assert rig.settle(view).token == result("C13")


def test_a_report_received_before_the_issue_but_stamped_after_it_does_not_count(make_rig):
    """Rule 1 of 5.3 (arrival after the issue) is not implied by rule 2 (event time): a device clock running ahead can stamp a report
    received before the command with a time after it.  The kernel accepts it (inside its 300 s allowance); the verifier must not."""
    rig = make_rig(tv=("push", True))
    rig.baseline("tv", "on")
    rig.to(-3)
    rig.sim.probe_reports_truth("probe-tv", rig.t(-2), event_time=rig.t(8))        # received at -2 s, stamped +8 s: the TV was still on
    rig.to(0)
    view = rig.run(ANN, TV_OFF, "k")
    done = rig.settle(view)
    assert done.token == "unverified:no_post_issue_evidence"
    p = rig.kernel.project(rig.ids.tv, rig.ids.tv_power, now=rig.clock())
    n = rig.engine.folded.requests[view.request_id].n
    assert any(rig.reader.observation(i).raw_seq <= n for i in (*p.supporting, *p.conflicting))                  # the early report is in the projection
