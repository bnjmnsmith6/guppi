"""Lint for the R0 Home Assistant package (docs/integration/R0-TV-READONLY-SPEC.md, section 3.2; test R0-TV-24 and the static half
of R0-TV-25).

The package is JSON, which is also valid YAML, so it is parsed here exactly, with the standard library.  The lint enforces:
- top level is exactly `shell_command` and `automation`; exactly two shell commands and one automation
- each command is literally `python3 -I -S /config/guppi_r0/push.py <kind> <entity> {{ states('<entity>') }}` (isolated Python;
  the same entity literal in argv and in the template): the function-call form only (a
  data value cannot shadow a callable; the attribute form could be shadowed by nested data), no variable, filter, statement or
  comment, and the same single media_player entity everywhere
- mode `queued` with max 10 (single would drop a change during a heartbeat; restart would kill a send in flight)
- one state trigger with `to: null` (state changes only, attribute-only changes never fire) and one time_pattern heartbeat
- no `data`, `variables`, `response_variable` or `target` anywhere; the only actions are the two shell commands; no other template
The lint returns a list of problems; an empty list means clean.
"""
from __future__ import annotations

import json
import re

from . import defaults as D

COMMAND_RE = re.compile(r"python3 -I -S /config/guppi_r0/push\.py (change|heartbeat) (media_player\.[a-z0-9_]{1,64}) "
                        r"\{\{ states\('(media_player\.[a-z0-9_]{1,64})'\) \}\}")
COMMANDS = {"guppi_r0_change": "change", "guppi_r0_heartbeat": "heartbeat"}
FORBIDDEN_KEYS = {"data", "data_template", "variables", "response_variable", "target", "service_data", "continue_on_error"}
AUTOMATION_KEYS = {"id", "alias", "description", "mode", "max", "triggers", "conditions", "actions"}
IPV4_RE = re.compile(r"(?<![0-9.])\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![0-9.])")
# WH-14: a pasted secret in any string field (description, alias, or otherwise). 64-hex, long hex (32+), or long base64.
_HEX_SECRET = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{32,}(?![0-9a-fA-F])")
_B64_SECRET = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/_-]{40,}={0,2}(?![A-Za-z0-9+/=_-])")


def _no_duplicates(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def _no_floats(text):
    raise ValueError("floats are not allowed (YAML and JSON read them differently)")


def _no_constants(name):
    raise ValueError("NaN and Infinity are not allowed (they are floats, and not JSON)")


def load_package(text: str) -> dict:
    """Parse the package strictly: JSON, duplicate keys, floats and `\\u` escapes rejected (YAML reads the last two differently
    from JSON).  Raises ValueError otherwise."""
    if "\\u" in text:
        raise ValueError("\\u escapes are not allowed (YAML and JSON read surrogate pairs differently)")
    try:
        doc = json.loads(text, object_pairs_hook=_no_duplicates, parse_float=_no_floats, parse_constant=_no_constants)
    except RecursionError:
        raise ValueError("the package is nested too deeply") from None
    if not isinstance(doc, dict):
        raise ValueError("the package must be a mapping")
    return doc


def check_text(text: str) -> list[str]:
    """Text-level rules: ASCII, no tabs, no HA tags, no URLs or addresses (they belong in the owner's config.json, never here)."""
    out = []
    if not text.isascii():
        out.append("text: not ascii")
    if "\t" in text:
        out.append("text: tab character")
    for tag in ("!secret", "!include", "!env_var", "!input"):
        if tag in text:
            out.append(f"text: {tag} tag")
    if "://" in text:
        out.append("text: url in the package")
    if IPV4_RE.search(text):
        out.append("text: address in the package")
    return out


def render_model(template: str, state: str) -> str:
    """What HA renders for an exact-form command, given the entity's state.  A model, not HA: valid only because the lint
    guarantees the command is the exact form with one `states('<entity>')` call.  Anything else raises ValueError."""
    m = COMMAND_RE.fullmatch(template)
    if not m or m.group(2) != m.group(3):
        raise ValueError("not the exact command form")
    return f"python3 -I -S /config/guppi_r0/push.py {m.group(1)} {m.group(2)} {state}"


def _walk(node, path="$"):
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")


def _looks_secret(text: str) -> bool:
    return bool(_HEX_SECRET.search(text) or _B64_SECRET.search(text))


def _value_shape(value) -> str:
    """Length or kind of a value, never the value itself (so a pasted secret is not echoed)."""
    if isinstance(value, str):
        return f"length {len(value)}"
    return f"kind {type(value).__name__}"


def _child_path(path: str, key) -> str:
    if isinstance(key, str) and _looks_secret(key):
        return f"{path}.<key length {len(key)}>"
    return f"{path}.{key}"


def _secret_problems(node, path="$") -> list[str]:
    """Flag a 64-hex or long hex/base64 secret-looking string in any string field or dict key (WH-14)."""
    out: list[str] = []
    if isinstance(node, str):
        if _looks_secret(node):
            out.append(f"secret: 64-hex or secret-looking string at {path}")
    elif isinstance(node, dict):
        for k, v in node.items():
            child = _child_path(path, k)
            if isinstance(k, str) and _looks_secret(k):
                out.append(f"secret: 64-hex or secret-looking string at {child}")
            out.extend(_secret_problems(v, child))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out.extend(_secret_problems(v, f"{path}[{i}]"))
    return out


def lint(doc: dict, *, heartbeat_minutes: int = D.HEARTBEAT_MINUTES) -> list[str]:
    out: list[str] = []
    secrets = _secret_problems(doc) if isinstance(doc, (dict, list, str)) else []
    if not isinstance(doc, dict) or set(doc) != {"shell_command", "automation"}:
        return ["top-level: must be exactly shell_command and automation"] + secrets

    # -- shell commands
    commands = doc["shell_command"]
    entities = set()
    command_entities: dict[str, str] = {}
    if not isinstance(commands, dict) or set(commands) != set(COMMANDS):
        out.append("shell_command: must be exactly guppi_r0_change and guppi_r0_heartbeat")
        commands = {k: v for k, v in commands.items() if k in COMMANDS} if isinstance(commands, dict) else {}
    for name, value in commands.items():
        m = COMMAND_RE.fullmatch(value) if isinstance(value, str) else None
        if m is None:
            out.append(f"command {name}: not the exact form python3 -I -S /config/guppi_r0/push.py <kind> <entity> "
                       f"{{{{ states('<entity>') }}}}")
            continue
        if m.group(1) != COMMANDS[name]:
            out.append(f"command {name}: kind {m.group(1)} does not match the command name")
        if m.group(2) != m.group(3):
            out.append(f"command {name}: argv entity {m.group(2)} differs from the template entity {m.group(3)}")
        entities.add(m.group(3))
        command_entities[name] = m.group(3)

    # -- the automation
    autos = doc["automation"]
    if not isinstance(autos, list) or len(autos) != 1 or not isinstance(autos[0], dict):
        return out + ["automation: exactly one automation"] + secrets
    a = autos[0]
    extra = set(a) - AUTOMATION_KEYS
    for key in sorted(extra & FORBIDDEN_KEYS):
        out.append(f"automation: {key} is forbidden")
    unexpected = sorted(extra - FORBIDDEN_KEYS)
    if unexpected:
        noun = "key" if len(unexpected) == 1 else "keys"
        shapes = ", ".join(_value_shape(k) for k in unexpected)
        out.append(f"automation: unexpected keys ({len(unexpected)} {noun}, {shapes})")
    if a.get("mode") != "queued":
        out.append("mode: must be queued")
    if a.get("max") != 10 or type(a.get("max")) is not int:
        out.append("max: must be 10")
    if a.get("conditions", []) != []:
        out.append("conditions: must be empty")

    triggers = a.get("triggers")
    if not isinstance(triggers, list) or len(triggers) != 2:
        out.append("trigger: exactly one state trigger and one heartbeat")
        triggers = triggers if isinstance(triggers, list) else []
    state_triggers = [t for t in triggers if isinstance(t, dict) and t.get("trigger") == "state"]
    beats = [t for t in triggers if isinstance(t, dict) and t.get("trigger") == "time_pattern"]
    if len(state_triggers) != 1:
        out.append("trigger: exactly one state trigger")
    for t in state_triggers[:1]:
        if set(t) != {"trigger", "entity_id", "to", "id"} or "to" not in t or t["to"] is not None or t.get("id") != "change":
            out.append("trigger: the state trigger must be exactly {trigger: state, entity_id, to: null, id: change}")
        if not isinstance(t.get("entity_id"), str):
            out.append("entity: the state trigger must name exactly one entity")
        else:
            entities.add(t["entity_id"])
            for name, entity in sorted(command_entities.items()):
                if entity != t["entity_id"]:
                    out.append(f"command {name}: entity {entity} differs from the trigger entity")
    if len(beats) != 1 or beats[0] != {"trigger": "time_pattern", "minutes": f"/{heartbeat_minutes}", "id": "heartbeat"}:
        out.append(f"heartbeat: exactly one time_pattern trigger every /{heartbeat_minutes} minutes with id heartbeat")
    if len(entities) != 1 or not all(re.fullmatch(r"media_player\.[a-z0-9_]{1,64}", e) for e in entities):
        out.append(f"entity: one media_player entity everywhere, found {sorted(entities)}")

    want_actions = [{"choose": [{"conditions": [{"condition": "trigger", "id": "change"}],
                                 "sequence": [{"action": "shell_command.guppi_r0_change"}]}],
                     "default": [{"action": "shell_command.guppi_r0_heartbeat"}]}]
    for path, node in _walk(a.get("actions")):
        if isinstance(node, dict):
            for key in sorted(set(node) & FORBIDDEN_KEYS):
                out.append(f"{key}: forbidden at actions{path[1:]}")
            act = node.get("action", node.get("service"))
            if act is not None and act not in ("shell_command.guppi_r0_change", "shell_command.guppi_r0_heartbeat"):
                out.append(f"action: not one of the two R0 shell commands ({_value_shape(act)})")
        if isinstance(node, str) and ("{{" in node or "{%" in node or "{#" in node):
            out.append(f"template: no template allowed in the automation (actions{path[1:]})")
    if a.get("actions") != want_actions:
        out.append("actions: must be exactly: on trigger id change run guppi_r0_change, otherwise guppi_r0_heartbeat")
    for path, node in _walk(a):
        if isinstance(node, str) and ("{{" in node or "{%" in node or "{#" in node) and not path.startswith("$.actions"):
            out.append(f"template: no template allowed in the automation ({path})")
    return out + secrets
