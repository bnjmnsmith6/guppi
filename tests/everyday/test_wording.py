"""AC12: no wording says "done" (or claims success) unless the result is `matched`, checked over every token the engine can produce."""
import re

import pytest

from guppi.everyday.contract import Capability, TypedAction
from guppi.everyday.wording import all_tokens, say

CLAIMS = re.compile(r"\b(done|success\w*|worked|completed?|finished|all set|it is (?:on|off)|is now)\b", re.I)
ACTIONS = [TypedAction(Capability.TV_POWER_SET, "off"), TypedAction(Capability.TV_INPUT_SELECT, "input_2"), TypedAction(Capability.LAMP_POWER_SET, "on")]


@pytest.mark.parametrize("action", ACTIONS, ids=lambda a: a.capability.value)
def test_AC12_only_matched_reports_success(action):
    tokens = all_tokens()
    assert len(tokens) == len(set(tokens)) >= 25
    for token in tokens:
        text = say(action, token)
        if token == "matched":
            assert text.startswith("Done.")
        else:
            assert not CLAIMS.search(text), (token, text)


def test_a_state_that_was_already_held_is_not_claimed_as_the_command_s_effect():
    text = say(ACTIONS[2], "matched", effect_attributable=False)
    assert "already" in text and not text.startswith("Done")


def test_every_vocabulary_the_engine_and_verifier_can_emit_is_worded():
    from guppi.everyday.contract import LAPSE_REASONS, REFUSAL_REASONS, UNVERIFIED_REASONS, VERDICTS
    import inspect
    from guppi.everyday import engine, verify
    source = inspect.getsource(engine) + inspect.getsource(verify)
    for reason in set(re.findall(r'_refuse(?:_request)?\((?:"|[a-z_, ]*?")([a-z_]+)"', source)) - {"x"}:
        assert reason in REFUSAL_REASONS, reason
    for reason in set(re.findall(r'lapse = "([a-z_]+)"', source)) | set(re.findall(r'"lapsed", \w+, \{"reason": "([a-z_]+)"', source)):
        assert reason in LAPSE_REASONS, reason
    for reason in set(re.findall(r'Outcome\("unverified", "([a-z_]+)"', source)):
        assert reason in UNVERIFIED_REASONS, reason
    for verdict in set(re.findall(r'Outcome\("observed", "([a-z_]+)"', source)):
        assert verdict in VERDICTS, verdict
