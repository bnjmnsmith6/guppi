"""R0-PR1: the HA package (automation + fixed shell_command) and its lint (spec section 3.2; tests R0-TV-24 and R0-TV-25).

The package is written as JSON, which is also valid YAML, so the standard library can parse exactly what HA will load (CI installs
only pytest and pyflakes).  Written before `guppi.r0.ha_lint` and the package file."""
from __future__ import annotations

import copy
import io
import json
import re
import shlex

import pytest

from r0_helpers import GOLDEN, REPO, FakeOpener, headers_lower, make_base, parse_utc

from guppi.r0 import ha_lint as L
from guppi.r0.ha import push

PACKAGE = REPO / "src" / "guppi" / "r0" / "ha" / "guppi_r0_package.yaml"
TEXT = PACKAGE.read_text()
DOC = L.load_package(TEXT)


def problems(doc):
    return L.lint(doc)


def mutated(fn):
    d = copy.deepcopy(DOC)
    fn(d)
    return problems(d)


def auto(d):
    return d["automation"][0]


# ---- R0-TV-24: the shipped package is clean ---------------------------------------------------------------------------------

def test_r0_tv_24_shipped_package_passes_lint():
    assert problems(DOC) == []
    assert L.check_text(TEXT) == []


def test_r0_tv_24_shape_facts():
    a = auto(DOC)
    assert a["mode"] == "queued" and a["max"] == 10
    state_trigger = [t for t in a["triggers"] if t["trigger"] == "state"]
    assert state_trigger == [{"trigger": "state", "entity_id": "media_player.example_tv", "to": None, "id": "change"}]
    assert [t for t in a["triggers"] if t["trigger"] == "time_pattern"] == [{"trigger": "time_pattern", "minutes": "/5", "id": "heartbeat"}]
    assert set(DOC["shell_command"]) == {"guppi_r0_change", "guppi_r0_heartbeat"}


def test_r0_tv_24_the_file_is_strict_json_and_ascii():
    with pytest.raises(ValueError):
        L.load_package('{"a": 1, "a": 2}')
    with pytest.raises(ValueError):
        L.load_package("shell_command:\n  x: y\n")
    assert TEXT.isascii() and "\t" not in TEXT


@pytest.mark.parametrize("text,needle", [
    ('{"x": "!secret r0_key"}', "!secret"), ('{"x": "!include a.yaml"}', "!include"), ('{"x": "http://192.0.2.10:1/"}', "url"),
    ('{"x": "\\u00e9"}', "ascii"), ('{"x":\t1}', "tab"), ('{"x": "10.0.0.5"}', "address"),
])
def test_r0_tv_24_text_rules(text, needle):
    assert any(needle in p for p in L.check_text(text if needle != "ascii" else text.replace("\\u00e9", "\u00e9")))


# ---- R0-TV-24: each rule fires on its mutation ------------------------------------------------------------------------------

MUTATIONS = {
    "mode single": (lambda d: auto(d).update(mode="single"), "mode"),
    "mode restart": (lambda d: auto(d).update(mode="restart"), "mode"),
    "mode missing": (lambda d: auto(d).pop("mode"), "mode"),
    "max 1": (lambda d: auto(d).update(max=1), "max"),
    "to playing": (lambda d: auto(d)["triggers"][0].update(to="playing"), "trigger"),
    "to missing": (lambda d: auto(d)["triggers"][0].pop("to"), "trigger"),
    "attribute trigger": (lambda d: auto(d)["triggers"][0].update(attribute="media_title"), "trigger"),
    "two entities": (lambda d: auto(d)["triggers"][0].update(entity_id=["media_player.example_tv", "media_player.b"]), "entity"),
    "other trigger entity": (lambda d: auto(d)["triggers"][0].update(entity_id="media_player.b"), "entity"),
    "heartbeat 1 min": (lambda d: auto(d)["triggers"][1].update(minutes="/1"), "heartbeat"),
    "extra trigger": (lambda d: auto(d)["triggers"].append({"trigger": "state", "entity_id": "light.x"}), "trigger"),
    "data on action": (lambda d: auto(d)["actions"][0]["default"][0].update(data={"x": 1}), "data"),
    "response_variable": (lambda d: auto(d)["actions"][0]["default"][0].update(response_variable="r"), "response_variable"),
    "variables": (lambda d: auto(d).update(variables={"states": "playing"}), "variables"),
    "control action": (lambda d: auto(d)["actions"][0]["default"].append({"action": "media_player.media_pause"}), "action"),
    "target": (lambda d: auto(d)["actions"][0]["default"][0].update(target={"entity_id": "media_player.example_tv"}), "target"),
    "second automation": (lambda d: d["automation"].append(copy.deepcopy(auto(d))), "automation"),
    "extra top-level": (lambda d: d.update(rest_command={"x": {"url": "http://192.0.2.1:1/"}}), "top-level"),
    "extra shell command": (lambda d: d["shell_command"].update(other="ls"), "shell_command"),
    "templated automation": (lambda d: auto(d)["actions"][0]["choose"][0].update(
        conditions=["{{ trigger.id == 'change' }}"]), "template"),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_r0_tv_24_rule_fires(name):
    fn, needle = MUTATIONS[name]
    found = mutated(fn)
    assert any(needle in p for p in found), (name, found)


# ---- R0-TV-25: the signing oracle (static half) -----------------------------------------------------------------------------

P = "python3 -I -S /config/guppi_r0/push.py change media_player.example_tv "
GOOD = P + "{{ states('media_player.example_tv') }}"
BAD_TEMPLATES = {
    "attribute form": P + "{{ states.media_player.example_tv.state }}",
    "variable": P + "{{ state }}",
    "variable fallback": P + "{{ state | default(states('media_player.example_tv')) }}",
    "filter": P + "{{ states('media_player.example_tv') | lower }}",
    "two expressions": P + "{{ states('media_player.example_tv') }} {{ x }}",
    "statement": P + "{% if x %}playing{% endif %}",
    "comment": P + "{{ states('media_player.example_tv') }}{# x #}",
    "attribute read": P + "{{ state_attr('media_player.example_tv', 'media_title') }}",
    "is_state": P + "{{ is_state('media_player.example_tv', 'on') }}",
    "double quotes": P + '{{ states("media_player.example_tv") }}',
    "entity from variable": P + "{{ states(entity) }}",
    "templated command name": "{{ cmd }} -I -S /config/guppi_r0/push.py change media_player.example_tv {{ states('media_player.example_tv') }}",
    "other script": GOOD.replace("/config/guppi_r0/push.py", "/config/other.py"),
    "kind mismatch": GOOD.replace(" change ", " heartbeat "),
    "extra argument": GOOD + " --key x",
    "other entity everywhere": GOOD.replace("example_tv", "other"),
    "argv entity differs from template entity": "python3 -I -S /config/guppi_r0/push.py change media_player.other {{ states('media_player.example_tv') }}",
    "templated argv entity": "python3 -I -S /config/guppi_r0/push.py change {{ entity }} {{ states('media_player.example_tv') }}",
    "no isolation flags": GOOD.replace("python3 -I -S ", "python3 "),
    "only -I": GOOD.replace("python3 -I -S ", "python3 -I "),
    "flags reordered": GOOD.replace("python3 -I -S ", "python3 -S -I "),
    "trailing space": GOOD + " ",
    "no template": P + "playing",
}


@pytest.mark.parametrize("name", sorted(BAD_TEMPLATES))
def test_r0_tv_25_only_the_exact_function_call_form_passes(name):
    found = mutated(lambda d: d["shell_command"].update(guppi_r0_change=BAD_TEMPLATES[name]))
    assert any("command" in p for p in found), (name, found)


def test_r0_tv_25_no_variable_can_reach_the_command():
    """No `data:`, `variables:` or `response_variable` anywhere, and the only Jinja in the whole package is the two exact calls."""
    blob = json.dumps(DOC)
    assert blob.count("{{") == 2 and blob.count("{%") == 0 and blob.count("{#") == 0
    assert '"data"' not in blob and '"variables"' not in blob and '"response_variable"' not in blob


@pytest.mark.parametrize("rendered", ["playing extra", "playing --key=x", "", "Playing", "pl ay", "playing\nheartbeat"])
def test_r0_tv_25_a_render_that_is_not_one_clean_token_sends_nothing(tmp_path, rendered):
    """Whatever HA's renderer returns, push.py sends only a single well-shaped state token."""
    cmd = DOC["shell_command"]["guppi_r0_change"].replace("{{ states('media_player.example_tv') }}", rendered)
    argv = shlex.split(cmd)[4:]
    opener = FakeOpener()
    code = push.main(argv, base_dir=make_base(tmp_path), clock=lambda: parse_utc(GOLDEN["now_utc"]), opener=opener,
                     out=io.StringIO(), err=io.StringIO())
    assert code == push.EXIT_ARGV and opener.calls == []


# ---- R0-TV-26 chain: template -> rendered command -> argv -> exact request ----------------------------------------------------

def test_r0_tv_26_template_to_request_chain(tmp_path):
    template = DOC["shell_command"]["guppi_r0_change"]
    assert template == GOLDEN["template"]
    rendered = L.render_model(template, GOLDEN["ha_state"])
    assert rendered == GOLDEN["rendered_command"]
    argv = shlex.split(rendered)
    assert argv[:4] == ["python3", "-I", "-S", "/config/guppi_r0/push.py"] and argv[4:] == GOLDEN["argv"]
    opener = FakeOpener()
    code = push.main(argv[4:], base_dir=make_base(tmp_path, seq=GOLDEN["seq_file_before"]),
                     clock=lambda: parse_utc(GOLDEN["now_utc"]), opener=opener, out=io.StringIO(), err=io.StringIO())
    assert code == 0
    req, timeout = opener.calls[0]
    assert req.data.decode() == GOLDEN["body"] and headers_lower(req)["x-guppi-r0-sig"] == GOLDEN["signature_header"]


def test_render_model_refuses_anything_but_the_exact_form():
    with pytest.raises(ValueError):
        L.render_model(P + "{{ state }}", "playing")


def test_heartbeat_interval_is_a_parameter():
    d = copy.deepcopy(DOC)
    auto(d)["triggers"][1]["minutes"] = "/10"
    assert any("heartbeat" in p for p in L.lint(d))
    assert L.lint(d, heartbeat_minutes=10) == []


# ---- Bedrock PR1 re-check must-fixes 7 and 9 (red first) --------------------------------------------------------------------

def test_mf7_commands_run_python_isolated():
    for name, cmd in DOC["shell_command"].items():
        assert cmd.startswith("python3 -I -S /config/guppi_r0/push.py "), name


@pytest.mark.parametrize("text", ['{"a": 1.0}', '{"a": 1e3}', '{"a": -0.5}', '{"a": 2E-1}'])
def test_mf9_floats_refused(text):
    with pytest.raises(ValueError):
        L.load_package(text)


@pytest.mark.parametrize("text", ['{"a": "\\u00e9"}', '{"a": "\\ud83d\\ude00"}', '{"\\u0061": 1}'])
def test_mf9_unicode_escapes_refused(text):
    with pytest.raises(ValueError):
        L.load_package(text)


def test_mf9_bedrock_yaml_json_differential_inputs_all_refused():
    """The 4 inputs where PyYAML and json disagree (Bedrock PR1 critique, deviation 2): each is refused before lint."""
    refused = 0
    for text in ('{"x": 1e3}', '{"x": "\\ud83d\\ude00"}', '{"x": 1, "x": 2}'):
        with pytest.raises(ValueError):
            L.load_package(text)
        refused += 1
    assert any("tab" in p for p in L.check_text('{"x":\t1}'))
    assert refused == 3


# ---- mutation pass 2 (module constants) -------------------------------------------------------------------------------------

@pytest.mark.parametrize("template", [
    "python3 -I -S /config/guppi_r0/push.py toggle media_player.example_tv {{ states('media_player.example_tv') }}",
    "python3 -I -S /config/guppi_r0/pushxpy change media_player.example_tv {{ states('media_player.example_tv') }}",
    P.replace("example_tv", "a" * 65) + "{{ states('media_player." + "a" * 65 + "') }}",
    P.replace("example_tv", "a.b") + "{{ states('media_player.a.b') }}",
    P.replace("media_player.", "media_playerx") + "{{ states('media_playerxexample_tv') }}",
])
def test_mut2_render_model_refuses_near_misses(template):
    with pytest.raises(ValueError):
        L.render_model(template, "playing")
    assert L.COMMAND_RE.fullmatch(template) is None


@pytest.mark.parametrize("key", sorted(L.FORBIDDEN_KEYS))
def test_mut2_each_forbidden_key_is_named(key):
    assert f"automation: {key} is forbidden" in mutated(lambda d: auto(d).__setitem__(key, {}))
    assert any(p.startswith(f"{key}: forbidden at actions") for p in mutated(lambda d: auto(d)["actions"][0].__setitem__(key, {})))


def test_mut2_forbidden_keys_are_pinned():
    assert L.FORBIDDEN_KEYS == {"data", "data_template", "variables", "response_variable", "target", "service_data",
                                "continue_on_error"}


# ---- Bedrock PR1 re-check 2, must-fix 4: pin the entity-equality basis ------------------------------------------------------

def test_rc2_mf4_render_model_refuses_mismatched_entities():
    template = P + "{{ states('media_player.other_tv') }}"
    assert L.COMMAND_RE.fullmatch(template) is not None              # both entities are well-formed; only equality refuses
    with pytest.raises(ValueError):
        L.render_model(template, "playing")


@pytest.mark.parametrize("argv_entity, template_entity", [
    ("media_player." + "a" * 65, "media_player." + "a" * 64),        # argv group longer than 64
    ("media_player.a.b", "media_player.ab"),                         # a dot in the argv group
    ("media_playerxab", "media_player.ab"),                          # unescaped dot in the argv group
])
def test_rc2_mf4_command_regex_argv_group_alone_is_strict(argv_entity, template_entity):
    template = f"python3 -I -S /config/guppi_r0/push.py change {argv_entity} {{{{ states('{template_entity}') }}}}"
    assert L.COMMAND_RE.fullmatch(template) is None


# ---- Bedrock PR1 re-check 2, must-fix 6: lint bodies are now mutated; pin each rule's exact problem list ---------------------

E = "media_player.example_tv"
NOT_EXACT = "not the exact form python3 -I -S /config/guppi_r0/push.py <kind> <entity> {{ states('<entity>') }}"
ACTIONS_EXACT = "actions: must be exactly: on trigger id change run guppi_r0_change, otherwise guppi_r0_heartbeat"


def _set_commands_invalid_and_trigger_light(d):
    d["shell_command"] = {"guppi_r0_change": 1, "guppi_r0_heartbeat": 1}
    auto(d)["triggers"][0]["entity_id"] = "light.x"


EXACT_PROBLEMS = {
    "extra_command": (lambda d: d["shell_command"].__setitem__("guppi_r0_extra", P + "{{ states('" + E + "') }}"),
                      ["shell_command: must be exactly guppi_r0_change and guppi_r0_heartbeat"]),
    "kind_mismatch": (lambda d: d["shell_command"].__setitem__("guppi_r0_change", GOOD.replace(" change ", " heartbeat ")),
                      ["command guppi_r0_change: kind heartbeat does not match the command name"]),
    "argv_template_mismatch": (lambda d: d["shell_command"].__setitem__(
        "guppi_r0_change", "python3 -I -S /config/guppi_r0/push.py change media_player.other_tv {{ states('" + E + "') }}"),
        ["command guppi_r0_change: argv entity media_player.other_tv differs from the template entity " + E]),
    "unexpected_key": (lambda d: auto(d).__setitem__("foo", 1), ["automation: unexpected keys (1 key, length 3)"]),
    "max_bool": (lambda d: auto(d).__setitem__("max", True), ["max: must be 10"]),
    "conditions": (lambda d: auto(d).__setitem__("conditions", [{"condition": "state"}]), ["conditions: must be empty"]),
    "triggers_not_list": (lambda d: auto(d).__setitem__("triggers", {}),
                          ["trigger: exactly one state trigger and one heartbeat", "trigger: exactly one state trigger",
                           "heartbeat: exactly one time_pattern trigger every /5 minutes with id heartbeat"]),
    "second_state_trigger": (lambda d: auto(d)["triggers"].append({"trigger": "state", "entity_id": E, "to": "x", "id": "change"}),
                             ["trigger: exactly one state trigger and one heartbeat", "trigger: exactly one state trigger"]),
    "trigger_entity_list": (lambda d: auto(d)["triggers"][0].__setitem__("entity_id", [E]),
                            ["entity: the state trigger must name exactly one entity"]),
    "trigger_entity_other": (lambda d: auto(d)["triggers"][0].__setitem__("entity_id", "media_player.other_tv"),
                             [f"command guppi_r0_change: entity {E} differs from the trigger entity",
                              f"command guppi_r0_heartbeat: entity {E} differs from the trigger entity",
                              f"entity: one media_player entity everywhere, found ['{E}', 'media_player.other_tv']"]),
    "only_trigger_entity_invalid": (_set_commands_invalid_and_trigger_light,
                                    ["command guppi_r0_change: " + NOT_EXACT, "command guppi_r0_heartbeat: " + NOT_EXACT,
                                     "entity: one media_player entity everywhere, found ['light.x']"]),
    "heartbeat_minutes": (lambda d: auto(d)["triggers"][1].__setitem__("minutes", "/7"),
                          ["heartbeat: exactly one time_pattern trigger every /5 minutes with id heartbeat"]),
    "other_action": (lambda d: auto(d)["actions"][0]["default"][0].__setitem__("action", "light.turn_on"),
                     ["action: not one of the two R0 shell commands (length 13)", ACTIONS_EXACT]),
    "template_in_actions": (lambda d: auto(d)["actions"][0]["default"][0].__setitem__("alias", "{{ 1 }}"),
                            ["template: no template allowed in the automation (actions[0].default[0].alias)", ACTIONS_EXACT]),
    "template_outside_actions": (lambda d: auto(d).__setitem__("alias", "{{ 1 }}"),
                                 ["template: no template allowed in the automation ($.alias)"]),
    "forbidden_in_actions": (lambda d: auto(d)["actions"][0]["default"][0].__setitem__("variables", {}),
                             ["variables: forbidden at actions[0].default[0]", ACTIONS_EXACT]),
}


@pytest.mark.parametrize("name", sorted(EXACT_PROBLEMS))
def test_rc2_mf6_each_lint_rule_reports_exactly(name):
    edit, want = EXACT_PROBLEMS[name]
    assert mutated(edit) == want


def test_rc2_mf6_load_package_itself_refuses_unicode_escapes():
    with pytest.raises(ValueError, match="u escapes"):
        L.load_package('{"a": "\\u0041"}')


@pytest.mark.parametrize("text", ["[]", "1", '"x"', "null"])
def test_rc2_mf6_load_package_itself_refuses_a_non_mapping(text):
    with pytest.raises(ValueError, match="mapping"):
        L.load_package(text)


# ---- WH-14: the lint itself must flag a pasted secret in any string field -----------------------------------------------

_WH14_HEX64 = "ab" * 32
_WH14_LONG_HEX = "cd" * 20  # 40 hex digits
_WH14_B64 = "A" * 44 + "=="


def test_wh14_lint_flags_a_64_hex_secret_in_description():
    d = copy.deepcopy(DOC)
    auto(d)["description"] = "note " + _WH14_HEX64
    assert any("secret" in p.lower() and "description" in p for p in problems(d))


def test_wh14_lint_flags_a_64_hex_secret_in_alias():
    d = copy.deepcopy(DOC)
    auto(d)["alias"] = "alias " + _WH14_HEX64
    assert any("secret" in p.lower() and "alias" in p for p in problems(d))


def test_wh14_lint_flags_a_secret_in_any_string_field():
    d = copy.deepcopy(DOC)
    auto(d)["id"] = _WH14_HEX64
    assert any("secret" in p.lower() and "id" in p for p in problems(d))


def test_wh14_lint_flags_long_hex_and_base64_in_description():
    d = copy.deepcopy(DOC)
    auto(d)["description"] = "note " + _WH14_LONG_HEX
    assert any("secret" in p.lower() and "description" in p for p in problems(d))
    d = copy.deepcopy(DOC)
    auto(d)["description"] = "note " + _WH14_B64
    assert any("secret" in p.lower() and "description" in p for p in problems(d))


_WH14_HEX32 = "cd" * 16  # 32 hex digits: long enough for the hex rule, too short for the 40+ base64 rule
_WH14_B64_ONLY = "Zz+/" * 11  # 44 characters; Z, z, + and / mean the hex rule cannot match


def test_wh14_lint_flags_32_hex_that_is_shorter_than_the_base64_rule():
    """A 32-hex secret must be caught even when the base64 rule (40+) does not fire."""
    d = copy.deepcopy(DOC)
    auto(d)["description"] = "note " + _WH14_HEX32
    assert len(_WH14_HEX32) == 32
    assert any("secret" in p.lower() and "description" in p for p in problems(d))
    d = copy.deepcopy(DOC)
    auto(d)["alias"] = "alias " + _WH14_HEX32
    assert any("secret" in p.lower() and "alias" in p for p in problems(d))


def test_wh14_lint_flags_base64_that_is_not_hex():
    """A long base64 string that is not hex must still be flagged (WH-14)."""
    d = copy.deepcopy(DOC)
    auto(d)["description"] = "note " + _WH14_B64_ONLY
    assert not re.fullmatch(r"[0-9a-fA-F]+", _WH14_B64_ONLY)
    assert any("secret" in p.lower() and "description" in p for p in problems(d))


def test_wh14_lint_allows_short_hex_and_short_non_hex():
    d = copy.deepcopy(DOC)
    auto(d)["description"] = "note " + "ab" * 15  # 30 hex digits, under 32
    assert not any("secret" in p.lower() for p in problems(d))
    d = copy.deepcopy(DOC)
    auto(d)["description"] = "note " + "Zz+/" * 9  # 36 characters, under 40
    assert not any("secret" in p.lower() for p in problems(d))


def test_wh14_lint_flags_a_secret_used_as_a_dict_key():
    """A 64-hex secret used as a dict key (not only as a value) must be flagged, and the value must not be echoed."""
    d = copy.deepcopy(DOC)
    auto(d)["description"] = {_WH14_HEX64: 1}
    msgs = problems(d)
    assert any("secret" in p.lower() and "description" in p for p in msgs)
    assert _WH14_HEX64 not in "\n".join(msgs)


def test_wh14_lint_messages_do_not_echo_the_offending_value():
    """Unexpected-key and action messages name the field and the value's length or kind, not the value itself."""
    d = copy.deepcopy(DOC)
    auto(d)[_WH14_HEX64] = 1
    msgs = problems(d)
    joined = "\n".join(msgs)
    assert _WH14_HEX64 not in joined
    assert any("unexpected keys" in p and "length" in p for p in msgs)

    d = copy.deepcopy(DOC)
    auto(d)["actions"][0]["default"][0]["action"] = _WH14_HEX64
    msgs = problems(d)
    joined = "\n".join(msgs)
    assert _WH14_HEX64 not in joined
    assert any("action" in p and "length" in p and "not one of the two R0 shell commands" in p for p in msgs)
