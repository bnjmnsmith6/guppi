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
# Pinned here, not in a file beside the JSON (Bedrock #24 re-check ADV-79b): changing the wording means editing this line too.
FROZEN_SHA256 = "8a45671cf199080fb546cff5b60d31429d48aafcb495ffb21a0ab6cf1f90decb"
_RAW = FROZEN.read_bytes()
if hashlib.sha256(_RAW).hexdigest() != FROZEN_SHA256:
    raise AssertionError("TEMPLATES.json does not match the sha256 pinned in m1_answers.py")
_DOC = json.loads(_RAW)
FROZEN_TEMPLATES = {tid: (kind, text) for tid, (kind, text) in _DOC["templates"].items()}
FROZEN_VOCAB = {slot: tuple(words) for slot, words in _DOC["vocab"].items()}

QUOTED = r'"(?:[^"\\\x00-\x1f]|\\.)*"'
NUMBER = r"\d+(?:\.\d+)?"
SLOT_PATTERNS = {
    "name": QUOTED, "value": QUOTED, "entity": QUOTED, "text": QUOTED,
    "age": r"(?:\d+ (?:s|min|h) ago|age unknown)",
    "time": r"(?:\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z|time unknown)",
    "since": r"(?:\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z|time unknown)",
    "n": r"\d+", "roots": r"\d+", "watts": NUMBER, "threshold": NUMBER,
}
VOCAB_SLOTS = tuple(FROZEN_VOCAB)
# Words that may never appear in template text (outside quoted slots), with the only allowed exceptions.  No exemption for
# "independent" any more: it may not appear anywhere.
BANNED = [r"\bconfirm", r"\bverif", r"\bindependent", r"\bis on\b", r"\bis off\b", r"\bis \{value\}", r"\bworked\b", r"\bsucceed",
          r"\bbecause\b", r"\bcaused?\b", r"\bturned (?:on|off)\b", r"\bswitched\b", r"\bpowered (?:on|off)\b", r"\blikely\b",
          r"\bcertain(?:ly)?\b", r"\bdefinitely\b"]
ALLOWED = {"INF_MEDIA_ON": [r"nothing has confirmed"], "INF_MEDIA_MAYBE": [r"nothing has confirmed"],
           "INF_DRAW_ON": [r"not confirmed"], "INF_DRAW_OFF": [r"not confirmed"],
           "INF_DRAW_MAYBE_ON": [r"not confirmed"], "INF_DRAW_MAYBE_OFF": [r"not confirmed"]}
DRAW_LINES = {"INF_DRAW_ON": "on", "INF_DRAW_MAYBE_ON": "on", "INF_DRAW_OFF": "off", "INF_DRAW_MAYBE_OFF": "off"}
STRONG = ("INF_MEDIA_ON", "INF_DRAW_ON", "INF_DRAW_OFF")          # "probably": never with anything carried
WEAK_ONLY_WHEN_CARRIED = ("INF_DRAW_MAYBE_ON", "INF_DRAW_MAYBE_OFF")
SUGGESTIONS = ("INF_MEDIA_ON", "INF_MEDIA_MAYBE", *DRAW_LINES)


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
    if tid == "DISPUTED":                                         # Bedrock #24 re-check ADV-80: a dispute needs two reports
        assert int(g["n"]) >= 2, m.string
    if tid in (*DRAW_LINES, "NOTE_DRAW_UNCLEAR"):
        w, t = Fraction(g["watts"]), Fraction(g["threshold"])
        assert t >= 1 and w >= 0, m.string                           # ADV-72: the threshold floor is 1 W
        ok = t / 2 < w < 2 * t if tid == "NOTE_DRAW_UNCLEAR" else (w >= 2 * t if DRAW_LINES[tid] == "on" else 2 * w <= t)
        assert ok, m.string


def conforms(expl) -> None:
    """Every line matches its FROZEN template exactly, with sane slot values; no other line text is possible.  Structure too
    (Bedrock #24 re-check): the hub-export note directly follows every agreement line and nowhere else; a "probably" line never
    carries anything; a weak draw line, and a "may be on" from "playing", always do; the uncalibrated note appears exactly once
    when any suggestion is shown, and never otherwise."""
    tids = [line.template for line in expl.lines]
    values = {}
    for i, line in enumerate(expl.lines):
        kind, _ = FROZEN_TEMPLATES[line.template]
        assert line.kind == kind, line
        m = template_regex(line.template).fullmatch(line.text)
        assert m, line.text
        _check_values(line.template, m)
        values[i] = m.groupdict()
    nxt = tids[1:] + [None]
    prev = [None] + tids[:-1]
    for i, tid in enumerate(tids):
        if tid == "OBS_AGREE":
            assert nxt[i] == "NOTE_ONE_EXPORT", tids
        if tid == "NOTE_ONE_EXPORT":
            assert prev[i] == "OBS_AGREE", tids
        if tid in STRONG:
            assert nxt[i] != "INF_CARRIED", tids
        if tid in WEAK_ONLY_WHEN_CARRIED or (tid == "INF_MEDIA_MAYBE" and values[i].get("value") == '"playing"'):
            assert nxt[i] == "INF_CARRIED", tids
    assert tids.count("NOTE_RULE_OF_THUMB") == (1 if any(t in SUGGESTIONS for t in tids) else 0), tids


_answer = answer


def answer(tmp_path, schedule, **kw):  # noqa: F811 - every scenario is checked against the template set
    expl, sc, world = _answer(tmp_path, schedule, **kw)
    conforms(expl)
    return expl, sc, world
