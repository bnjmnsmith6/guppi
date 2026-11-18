"""DI-1 / M1 (offline awareness), PR 4: build a Scene from the simulated household and ask for an explanation.  Test code only."""
from __future__ import annotations

import copy
from fractions import Fraction

import m1_world as w
from guppi.awareness import explain as ex
from guppi.awareness import infer as inf
from guppi.awareness import replay as rp
from m1_scenes import routes

LINKS = (inf.Link("R-MEDIA-POWER", ("tv_a", "media_state"), ("tv_a", "power")),
         inf.Link("R-DRAW", ("tv_a", "draw_w"), ("tv_a", "power"), threshold=Fraction(15)))


def no_power_sources(manifest=None):
    """The TCL anchor household: nothing is mapped to the TV's power."""
    m = copy.deepcopy(manifest or w.load_manifest())
    m["sources"] = [s for s in m["sources"] if (s["target"]["resource"], s["target"]["property"]) != ("tv_a", "power")]
    return m


def scene(tmp_path, schedule, *, manifest=None, links=LINKS):
    tmp_path.mkdir(parents=True, exist_ok=True)
    world = w.build(tmp_path / "k.db", manifest or w.load_manifest())
    r = routes(world)
    steps = rp.replay(world.kernel, world.clock.at, schedule, r)
    names = {res["id"]: res["name"] for res in world.manifest["resources"]}
    specs = {(res["id"], prop): spec for res in world.manifest["resources"] for prop, spec in res["properties"].items()}
    return world, ex.Scene(world.kernel, names, r, tuple(links), steps, specs=specs)


def answer(tmp_path, schedule, *, now=None, resource="tv_a", manifest=None, links=LINKS):
    world, sc = scene(tmp_path, schedule, manifest=manifest, links=links)
    at = now or sc.steps[-1].received_at
    return ex.explain(sc, resource, now=at), sc, world


def texts(expl) -> list[str]:
    return [line.text for line in expl.lines]


def templates(expl) -> list[str]:
    return [line.template for line in expl.lines]


# --------------------------------------------------------------------------- D3: the template oracle, FROZEN (Bedrock PR #23 must-fix 6)
# The oracle reads tests/device_intelligence/fixtures/m1/TEMPLATES.json (hash-pinned), never explain.py's own table, so wording that
# drifts in the code fails here.  It also checks slot values, not only shape.

import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
from pathlib import Path  # noqa: E402

FROZEN = Path(__file__).parent / "fixtures" / "m1" / "TEMPLATES.json"
_RAW = FROZEN.read_bytes()
if hashlib.sha256(_RAW).hexdigest() != (FROZEN.parent / "TEMPLATES.sha256").read_text().split()[0]:
    raise AssertionError("TEMPLATES.json does not match TEMPLATES.sha256")
_DOC = json.loads(_RAW)
FROZEN_TEMPLATES = {tid: (kind, text) for tid, (kind, text) in _DOC["templates"].items()}
FROZEN_VOCAB = {slot: tuple(words) for slot, words in _DOC["vocab"].items()}

QUOTED = r'"(?:[^"\\\x00-\x1f]|\\.)*"'
NUMBER = r"\d+(?:\.\d+)?"
SLOT_PATTERNS = {
    "name": QUOTED, "value": QUOTED, "entity": QUOTED, "text": QUOTED,
    "age": r"(?:\d+ (?:s|min|h) ago|age unknown)",
    "time": r"(?:\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z|time unknown)",
    "n": r"\d+", "roots": r"\d+", "watts": NUMBER, "threshold": NUMBER,
}
VOCAB_SLOTS = tuple(FROZEN_VOCAB)
# Words that may never appear in template text (outside quoted slots), with the only allowed exceptions.  No exemption for
# "independent" any more: it may not appear anywhere.
BANNED = [r"\bconfirm", r"\bverif", r"\bindependent", r"\bis on\b", r"\bis off\b", r"\bis \{value\}", r"\bworked\b", r"\bsucceed",
          r"\bbecause\b", r"\bcaused?\b", r"\bturned (?:on|off)\b", r"\bswitched\b", r"\bpowered (?:on|off)\b", r"\blikely\b",
          r"\bcertain(?:ly)?\b", r"\bdefinitely\b"]
ALLOWED = {"INF_MEDIA_ON": [r"nothing has confirmed"], "INF_MEDIA_MAYBE": [r"nothing has confirmed"],
           "INF_DRAW_ON": [r"not confirmed"], "INF_DRAW_OFF": [r"not confirmed"]}


def template_regex(tid: str) -> re.Pattern:
    _, text = FROZEN_TEMPLATES[tid]
    out, pos = [], 0
    for m in re.finditer(r"\{(\w+)\}", text):
        out.append(re.escape(text[pos:m.start()]))
        slot = m.group(1)
        if slot in SLOT_PATTERNS:
            out.append(f"(?P<{slot}>{SLOT_PATTERNS[slot]})")
        elif slot in VOCAB_SLOTS:
            out.append(f"(?P<{slot}>" + "|".join(re.escape(v) for v in sorted(FROZEN_VOCAB[slot], key=len, reverse=True)) + ")")
        else:
            raise AssertionError(f"template {tid} uses an unregistered slot {slot}")
        pos = m.end()
    out.append(re.escape(text[pos:]))
    return re.compile("".join(out))


def _check_values(tid: str, m: re.Match) -> None:
    from fractions import Fraction
    g = m.groupdict()
    if tid == "OBS_AGREE":
        assert int(g["n"]) >= int(g["roots"]) >= 2, m.string
    if tid == "OBS_SAME_DEVICE":
        assert int(g["n"]) >= 2, m.string
    if tid == "INF_MEDIA_ON":
        assert g["value"] == '"playing"', m.string
    if tid == "INF_MEDIA_MAYBE":
        assert g["value"] in ('"playing"', '"paused"', '"buffering"'), m.string
    if tid in ("INF_DRAW_ON", "INF_DRAW_OFF", "NOTE_DRAW_UNCLEAR"):
        w, t = Fraction(g["watts"]), Fraction(g["threshold"])
        assert t > 0 and w >= 0, m.string
        assert {"INF_DRAW_ON": w >= 2 * t, "INF_DRAW_OFF": 2 * w <= t, "NOTE_DRAW_UNCLEAR": t / 2 < w < 2 * t}[tid], m.string


def conforms(expl) -> None:
    """Every line matches its FROZEN template exactly, with sane slot values; no other line text is possible."""
    for line in expl.lines:
        kind, _ = FROZEN_TEMPLATES[line.template]
        assert line.kind == kind, line
        m = template_regex(line.template).fullmatch(line.text)
        assert m, line.text
        _check_values(line.template, m)


_answer = answer


def answer(tmp_path, schedule, **kw):  # noqa: F811 - every scenario is checked against the template set
    expl, sc, world = _answer(tmp_path, schedule, **kw)
    conforms(expl)
    return expl, sc, world
