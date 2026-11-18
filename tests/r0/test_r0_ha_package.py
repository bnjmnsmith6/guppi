"""R0-PR1: the HA package (automation + fixed shell_command) and its lint (spec section 3.2; tests R0-TV-24 and R0-TV-25).

The package is written as JSON, which is also valid YAML, so the standard library can parse exactly what HA will load (CI installs
only pytest and pyflakes).  Written before `guppi.r0.ha_lint` and the package file."""
from __future__ import annotations

import copy
import io
import json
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

BAD_TEMPLATES = {
    "attribute form": "python3 /config/guppi_r0/push.py change {{ states.media_player.example_tv.state }}",
    "variable": "python3 /config/guppi_r0/push.py change {{ state }}",
    "variable fallback": "python3 /config/guppi_r0/push.py change {{ state | default(states('media_player.example_tv')) }}",
    "filter": "python3 /config/guppi_r0/push.py change {{ states('media_player.example_tv') | lower }}",
    "two expressions": "python3 /config/guppi_r0/push.py change {{ states('media_player.example_tv') }} {{ x }}",
    "statement": "python3 /config/guppi_r0/push.py change {% if x %}playing{% endif %}",
    "comment": "python3 /config/guppi_r0/push.py change {{ states('media_player.example_tv') }}{# x #}",
    "attribute read": "python3 /config/guppi_r0/push.py change {{ state_attr('media_player.example_tv', 'media_title') }}",
    "is_state": "python3 /config/guppi_r0/push.py change {{ is_state('media_player.example_tv', 'on') }}",
    "double quotes": 'python3 /config/guppi_r0/push.py change {{ states("media_player.example_tv") }}',
    "entity from variable": "python3 /config/guppi_r0/push.py change {{ states(entity) }}",
    "templated command name": "{{ cmd }} /config/guppi_r0/push.py change {{ states('media_player.example_tv') }}",
    "other script": "python3 /config/other.py change {{ states('media_player.example_tv') }}",
    "kind mismatch": "python3 /config/guppi_r0/push.py heartbeat {{ states('media_player.example_tv') }}",
    "extra argument": "python3 /config/guppi_r0/push.py change {{ states('media_player.example_tv') }} --key x",
    "other entity": "python3 /config/guppi_r0/push.py change {{ states('media_player.other') }}",
    "trailing space": "python3 /config/guppi_r0/push.py change {{ states('media_player.example_tv') }} ",
    "no template": "python3 /config/guppi_r0/push.py change playing",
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
    argv = shlex.split(cmd)[2:]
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
    assert argv[:2] == ["python3", "/config/guppi_r0/push.py"] and argv[2:] == GOLDEN["argv"]
    opener = FakeOpener()
    code = push.main(argv[2:], base_dir=make_base(tmp_path, seq=GOLDEN["seq_file_before"]),
                     clock=lambda: parse_utc(GOLDEN["now_utc"]), opener=opener, out=io.StringIO(), err=io.StringIO())
    assert code == 0
    req, timeout = opener.calls[0]
    assert req.data.decode() == GOLDEN["body"] and headers_lower(req)["x-guppi-r0-sig"] == GOLDEN["signature_header"]


def test_render_model_refuses_anything_but_the_exact_form():
    with pytest.raises(ValueError):
        L.render_model("python3 /config/guppi_r0/push.py change {{ state }}", "playing")


def test_heartbeat_interval_is_a_parameter():
    d = copy.deepcopy(DOC)
    auto(d)["triggers"][1]["minutes"] = "/10"
    assert any("heartbeat" in p for p in L.lint(d))
    assert L.lint(d, heartbeat_minutes=10) == []
