"""The withheld-case runner, checked on cases of my own (never the withheld ones): it must reproduce known registered behavior, so that a
failure on a withheld case is about the case or the implementation and not about the runner."""
import pytest

from withheld_runner import run_case

SAMPLES = [
    ({"id": "S1", "rig": {"lamp": ["push", "probe"]}, "baseline": [{"resource": "lamp", "value": "off", "at": -10}], "principal": "strong",
      "command": "lamp.power.set:on", "events": [{"at": 3, "kind": "probe_report", "resource": "lamp"}], "expected": "matched", "expected_calls": 1}, "matched"),
    ({"id": "S2", "rig": {"lamp": ["push", "none"]}, "device": {"lamp": {"obeys": False}}, "baseline": [{"resource": "lamp", "value": "off", "at": -10}],
      "command": "lamp.power.set:on", "events": [{"at": 3, "kind": "hub_says", "resource": "lamp", "state": "on"}], "expected": "x"}, "unverified:hub_report_only"),
    ({"id": "S3", "rig": {"lamp": ["push", "probe"]}, "baseline": [{"resource": "lamp", "value": "off", "at": -10}], "device": {"lamp": {"obeys": False}},
      "command": "lamp.power.set:on", "events": [{"at": 3, "kind": "hub_says", "resource": "lamp", "state": "on"},
                                                 {"at": 4, "kind": "probe_report", "resource": "lamp"}], "expected": "x"}, "conflicting"),
    ({"id": "S4", "rig": {"lamp": ["push", "none"]}, "baseline": [{"resource": "lamp", "value": "off", "at": -10}], "fault_on_call": "refused",
      "command": "lamp.power.set:on", "expected": "x", "expected_calls": 1}, "unverified:no_post_issue_evidence"),
    ({"id": "S5", "principal": "voice", "command": "tv.power.set:off", "expected": "x", "expected_calls": 0}, "denied"),
    ({"id": "S6", "say": "unlock the front door", "expected": "x", "expected_calls": 0}, "Refusal(unsupported_request)"),
    ({"id": "S7", "rig": {"lock": ["push", "none"]}, "baseline": [{"resource": "lock", "value": "jammed", "at": -5}], "read_lock": True,
      "command": None, "expected": "x"}, "StateAnswer(jammed,known)"),
    ({"id": "S8", "rig": {"tv": ["push", "probe"]}, "baseline": [{"resource": "tv", "value": "on", "at": -10, "input": "input_1"}],
      "command": "tv.input.select:input_2", "device": {"tv": {"obey_delay_s": 0}},
      "events": [{"at": 5, "kind": "probe_report", "resource": "tv"}], "expected": "x"}, "matched"),
]


@pytest.mark.parametrize("case,token", SAMPLES, ids=[c["id"] for c, _ in SAMPLES])
def test_the_runner_reproduces_known_behavior(tmp_path, case, token):
    got = run_case(case, tmp_path)
    assert got["token"] == token
    if "expected_calls" in case:
        assert got["calls"] == case["expected_calls"]


def test_an_unknown_event_kind_is_an_error_not_a_silent_skip(tmp_path):
    with pytest.raises(ValueError):
        run_case({"id": "S9", "rig": {"lamp": ["push", "none"]}, "command": "lamp.power.set:on",
                  "events": [{"at": 1, "kind": "teleport", "resource": "lamp"}], "expected": "x"}, tmp_path)
