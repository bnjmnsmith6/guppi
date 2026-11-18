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
    return world, ex.Scene(world.kernel, names, r, tuple(links), steps)


def answer(tmp_path, schedule, *, now=None, resource="tv_a", manifest=None, links=LINKS):
    world, sc = scene(tmp_path, schedule, manifest=manifest, links=links)
    at = now or sc.steps[-1].received_at
    return ex.explain(sc, resource, now=at), sc, world


def texts(expl) -> list[str]:
    return [line.text for line in expl.lines]


def templates(expl) -> list[str]:
    return [line.template for line in expl.lines]


# --------------------------------------------------------------------------- D3: the template oracle, independent of explain.py's renderer

import re  # noqa: E402

QUOTED = r'"(?:[^"\\\x00-\x1f]|\\.)*"'
SLOT_PATTERNS = {
    "name": QUOTED, "value": QUOTED, "entity": QUOTED, "text": QUOTED,
    "age": r"(?:\d+ (?:s|min|h) ago|age unknown)",
    "time": r"(?:\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z|time unknown)",
    "n": r"\d+", "roots": r"\d+", "watts": r"-?\d+(?:\.\d+)?", "threshold": r"-?\d+(?:\.\d+)?",
}
VOCAB_SLOTS = ("prop", "reason", "why", "code", "other", "word")
# Words that may never appear in template text (outside quoted slots), with the only allowed exceptions.
BANNED = [r"\bconfirm", r"\bverif", r"\bindependent", r"\bis on\b", r"\bis off\b", r"\bis \{value\}", r"\bworked\b", r"\bsucceed",
          r"\bbecause\b", r"\bcaused?\b", r"\bturned (?:on|off)\b", r"\bswitched\b", r"\bpowered (?:on|off)\b", r"\blikely\b",
          r"\bcertain(?:ly)?\b", r"\bdefinitely\b"]
ALLOWED = {"INF_MEDIA_ON": [r"nothing has confirmed"], "INF_DRAW": [r"not confirmed"], "OBS_IS": [r"\bis \{value\}", r"\bindependent"]}


def template_regex(tid: str) -> re.Pattern:
    _, text = ex.TEMPLATES[tid]
    out, pos = [], 0
    for m in re.finditer(r"\{(\w+)\}", text):
        out.append(re.escape(text[pos:m.start()]))
        slot = m.group(1)
        if slot in SLOT_PATTERNS:
            out.append(SLOT_PATTERNS[slot])
        elif slot in VOCAB_SLOTS:
            out.append("(?:" + "|".join(re.escape(v) for v in sorted(ex.VOCAB[slot], key=len, reverse=True)) + ")")
        else:
            raise AssertionError(f"template {tid} uses an unregistered slot {slot}")
        pos = m.end()
    out.append(re.escape(text[pos:]))
    return re.compile("".join(out))


def conforms(expl) -> None:
    """Every line matches its registered template exactly, and no other line text is possible."""
    for line in expl.lines:
        kind, _ = ex.TEMPLATES[line.template]
        assert line.kind == kind, line
        assert template_regex(line.template).fullmatch(line.text), line.text


_answer = answer


def answer(tmp_path, schedule, **kw):  # noqa: F811 - every scenario is checked against the template set
    expl, sc, world = _answer(tmp_path, schedule, **kw)
    conforms(expl)
    return expl, sc, world
