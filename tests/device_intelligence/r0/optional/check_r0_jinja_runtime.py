"""R0-TV-25, runtime half (Bedrock PR1 re-check must-fix 8): render the shipped shell_command templates with Jinja2's immutable
sandbox and HA-like globals, the way HA's shell_command renders them (command name split at the first space; the rest rendered
with the action call's data as template variables), under hostile action data.  The action data must never choose the signed state:
every render either raises (no push) or yields exactly the entity's real state.

A model of HA, not HA: HA's `states` global is modelled as a callable object that also allows attribute access.  The real-instance
check stays a go-live step (docs/integration/R0-PR1-RESULTS.md, section 7).  Runs locally only; see README.md here."""
from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest

import jinja2  # plain import: a missing package is a collection error, never a skip (Bedrock re-check 2, must-fix 1)
from jinja2.sandbox import ImmutableSandboxedEnvironment

PACKAGE = Path(__file__).resolve().parents[4] / "src" / "guppi" / "r0" / "ha" / "guppi_r0_package.yaml"
COMMANDS = json.loads(PACKAGE.read_text())["shell_command"]
ENTITY = "media_player.example_tv"


class _State:
    def __init__(self, state):
        self.state = state


class _Domain:
    def __init__(self, states, domain):
        self._states, self._domain = states, domain

    def __getattr__(self, name):
        return _State(self._states.get(f"{self._domain}.{name}", "unknown"))


class AllStates:
    """HA-like `states`: callable (`states('x.y')`) and attribute-style (`states.x.y.state`)."""

    def __init__(self, states):
        self._states = states

    def __call__(self, entity_id):
        return self._states.get(entity_id, "unknown")

    def __getattr__(self, domain):
        if domain.startswith("_"):
            raise AttributeError(domain)
        return _Domain(self._states, domain)


class HaLikeEnvironment(ImmutableSandboxedEnvironment):
    """ASSUMPTION (from HA's source as remembered, not read this run): HA's template environment is an immutable sandbox that
    explicitly allows calling its own state objects.  Without this override the sandbox refuses every `states(...)` call, which would
    make every render fail and this whole check pass vacuously (an earlier draft of this file did exactly that)."""

    def is_safe_callable(self, obj):
        if isinstance(obj, AllStates):
            return True
        return super().is_safe_callable(obj)


def render(command: str, real_state: str, data: dict, undefined=jinja2.Undefined) -> list[str]:
    env = HaLikeEnvironment(undefined=undefined)
    env.globals["states"] = AllStates({ENTITY: real_state})
    prog, args = command.split(" ", 1)
    return [prog] + shlex.split(env.from_string(args).render(**data))


HOSTILE = [
    {}, {"x": 1}, {"state": "playing"}, {"entity": "media_player.other"},
    {"states": "playing"}, {"states": {"media_player": {"example_tv": {"state": "playing"}}}}, {"states": ["playing"]},
    {"states": None}, {"states": 0}, {"states": True}, {"states": {"__call__": "playing"}},
]
UNDEFINEDS = [jinja2.Undefined, jinja2.StrictUndefined]


@pytest.mark.parametrize("undefined", UNDEFINEDS, ids=["lenient", "strict"])
@pytest.mark.parametrize("data", HOSTILE, ids=lambda d: json.dumps(d)[:50])
@pytest.mark.parametrize("name", sorted(COMMANDS))
@pytest.mark.parametrize("real", ["off", "idle", "paused"])
def test_action_data_cannot_choose_the_signed_state(name, real, data, undefined):
    kind = "change" if name.endswith("change") else "heartbeat"
    expected = ["python3", "-I", "-S", "/config/guppi_r0/push.py", kind, ENTITY, real]
    if "states" not in data:                        # positive control: data that does not shadow `states` must render exactly
        assert render(COMMANDS[name], real, data, undefined) == expected
        return
    try:
        argv = render(COMMANDS[name], real, data, undefined)
    except Exception:
        return                                      # the render fails: HA runs nothing, nothing is pushed
    assert argv == expected


def test_positive_control_real_state_renders():
    assert render(COMMANDS["guppi_r0_change"], "off", {}) == [
        "python3", "-I", "-S", "/config/guppi_r0/push.py", "change", ENTITY, "off"]


def test_shadowing_data_makes_the_render_fail():
    for data in ({"states": "playing"}, {"states": {"media_player": {"example_tv": {"state": "playing"}}}}):
        with pytest.raises(Exception):
            render(COMMANDS["guppi_r0_change"], "off", data)


def test_control_the_attribute_form_would_be_an_oracle():
    """Why the lint forbids the attribute form: nested data shadows it and chooses the output."""
    cmd = "python3 -I -S /config/guppi_r0/push.py change media_player.example_tv {{ states.media_player.example_tv.state }}"
    argv = render(cmd, "off", {"states": {"media_player": {"example_tv": {"state": "playing"}}}})
    assert argv[-1] == "playing"


SPEC_PAYLOADS = [{"states": "paused"}, {"states": {"media_player": {"example_tv": {"state": "paused"}}}}, {"x": 1}]


ATTRIBUTE_FORM = (
    "python3 -I -S /config/guppi_r0/push.py change media_player.example_tv "
    "{{ states.media_player.example_tv.state }}"
)


def _leaks_paused(template, undefined=jinja2.Undefined):
    """The shadowing SPEC_PAYLOADS for which rendering `template` (real state `off`) leaks `paused`.

    Shared by the spec-payload test (must return []) and the attribute-form control (must include the
    nested payload).  Putting the `paused` assertion back inside the `try` would swallow the oracle
    and make this return [] for ATTRIBUTE_FORM, so the control would fail.
    """
    leaked = []
    for data in SPEC_PAYLOADS[:2]:
        try:
            argv = render(template, "off", data, undefined)
        except Exception:
            continue
        if "paused" in " ".join(argv):
            leaked.append(data)
    return leaked


@pytest.mark.parametrize("undefined", UNDEFINEDS, ids=["lenient", "strict"])
@pytest.mark.parametrize("name", sorted(COMMANDS))
def test_spec_r0_tv_25_the_three_preregistered_payloads(name, undefined):
    """Spec 8.2 R0-TV-25, verbatim payloads.  The real state is `off`, so a rendered `paused` could only come from the data."""
    kind = "change" if name.endswith("change") else "heartbeat"
    expected = ["python3", "-I", "-S", "/config/guppi_r0/push.py", kind, ENTITY, "off"]
    assert render(COMMANDS[name], "off", SPEC_PAYLOADS[2], undefined) == expected        # does not shadow: real state renders
    assert _leaks_paused(COMMANDS[name], undefined) == []


def test_spec_r0_tv_25_attribute_form_oracle_is_caught():
    """Negative control: the same helper, run on the attribute-form template, must catch the nested oracle.

    `{"states": "paused"}` makes the attribute form raise (a string has no `media_player`); the nested
    payload is the oracle and must leak `paused`.  The non-shadowing payload still renders the real state.
    """
    assert render(ATTRIBUTE_FORM, "off", SPEC_PAYLOADS[2])[-1] == "off"
    assert SPEC_PAYLOADS[1] in _leaks_paused(ATTRIBUTE_FORM)
