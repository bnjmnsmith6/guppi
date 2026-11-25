"""DI-2 (offline household awareness): the template oracle.  Test code only.

Reads the hand-frozen fixtures/di2/TEMPLATES.json (sha256 pinned here, not beside it), never answers.py's own table.  M1 lines inside
a DI-2 answer are checked against M1's frozen oracle (m1_answers).  Structure is checked too: the short answer agrees with the lines,
every conflict head is followed by its sides, inferred sides never stand alone, room answers end with the caveat, and every
media-state change is followed by the media note."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import m1_answers as m1

FROZEN = Path(__file__).parent / "fixtures" / "di2" / "TEMPLATES.json"
FROZEN_SHA256 = "e68620ac3716616f47af951713239f2e18cf0dfb8f3dcd51bf272b411148ad40"      # amended for HH-21d, HH-21f/21g, then HH-21h (see _amended)
_RAW = FROZEN.read_bytes()
if hashlib.sha256(_RAW).hexdigest() != FROZEN_SHA256:
    raise AssertionError("fixtures/di2/TEMPLATES.json does not match the sha256 pinned in di2_answers.py")
_DOC = json.loads(_RAW)
FROZEN_TEMPLATES = {tid: (kind, text) for tid, (kind, text) in _DOC["templates"].items()}
FROZEN_VOCAB = {slot: tuple(words) for slot, words in _DOC["vocab"].items()}
M1_VOCAB = m1.FROZEN_VOCAB

Q = m1.QUOTED
ISO = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
SLOT_PATTERNS = {
    "name": Q, "value": Q, "entity": Q, "device": Q, "other": Q, "room": Q, "before": Q, "after": Q,
    "entities": rf"{Q}(?:, {Q})*",
    "age": m1.SLOT_PATTERNS["age"], "time": m1.SLOT_PATTERNS["time"], "since": ISO, "now": ISO,
    "n": r"\d+", "current": r"\d+", "total": r"\d+",
}
M1_VOCAB_SLOTS = {"why": "why", "reason": "reason"}
BANNED = m1.BANNED
ALLOWED = {"HH_SHORT_PROBABLY": [r"nothing has confirmed"], "HH_SHORT_MAYBE": [r"nothing has confirmed"],
           "HH_SIDE_INFERRED": [r"not confirmed"], "HH_NOTE_MEDIA": [r"turned on or off"],
           "HH_REG_FEEDS": [r"not verified"],             # added after the code (disclosed): a negated phrase, not a claim
           "HH_REG_HINT_INFERRED": [r"not confirmed"]}    # added after Bedrock review (B-S3): the inference moved to its own line
CONFLICT_HEADS = ("HH_CONF_SOURCES", "HH_CONF_READING", "HH_CONF_SUGGESTIONS",
                  "HH_CONF_SOURCES_ASSUMED", "HH_CONF_READING_ASSUMED")                        # last two: after Bedrock re-check 3
SIDES = ("HH_SIDE_REPORT", "HH_SIDE_POINT", "HH_SIDE_POINT_DISPUTED", "HH_SIDE_INFERRED",
         "HH_SIDE_POINT_NONE", "HH_SIDE_ASSUMED", "HH_SIDE_POINT_ASSUMED", "HH_SIDE_UNREADABLE",      # last four: after Bedrock review
         "HH_SIDE_POINT_DISPUTED_ASSUMED")                                                           # after Bedrock re-check 3
CHANGES = ("HH_CHG_FIRST", "HH_CHG_VALUE", "HH_CHG_ASSUMED", "HH_CHG_RECOVERED", "HH_CHG_STALE", "HH_CHG_DISPUTED", "HH_CHG_UNKNOWN", "HH_CHG_INVALID",
           "HH_CHG_VALUE_ASSUMED", "HH_CHG_STALE_ASSUMED", "HH_CHG_UNKNOWN_ASSUMED", "HH_CHG_INVALID_ASSUMED")    # last four: re-check 3
M1_PROBABLY = ("INF_MEDIA_ON", "INF_DRAW_ON", "INF_DRAW_OFF")
M1_MAYBE = ("INF_MEDIA_MAYBE", "INF_DRAW_MAYBE_ON", "INF_DRAW_MAYBE_OFF")


def template_regex(tid: str) -> re.Pattern:
    _, text = FROZEN_TEMPLATES[tid]
    out, pos = [], 0
    for m in re.finditer(r"\{(\w+)\}", text):
        out.append(re.escape(text[pos:m.start()]))
        slot = m.group(1)
        if slot in SLOT_PATTERNS:
            out.append(f"(?P<{slot}>{SLOT_PATTERNS[slot]})")
        elif slot in FROZEN_VOCAB or slot in M1_VOCAB_SLOTS:
            words = FROZEN_VOCAB.get(slot) or M1_VOCAB[M1_VOCAB_SLOTS[slot]]
            out.append(f"(?P<{slot}>" + "|".join(re.escape(v) for v in sorted(words, key=len, reverse=True)) + ")")
        else:
            raise AssertionError(f"template {tid} uses an unregistered slot {slot}")
        pos = m.end()
    out.append(re.escape(text[pos:]))
    return re.compile("".join(out))


def banned_in_templates() -> list[str]:
    out = []
    for tid, (_, text) in FROZEN_TEMPLATES.items():
        bare = text
        for allowed in ALLOWED.get(tid, ()):
            bare = re.sub(allowed, "", bare)
        out += [f"{tid}: {b}" for b in BANNED if re.search(b, bare, re.IGNORECASE)]
    return out


def line_ok(line) -> dict:
    """One line, DI-2 or M1, matches its frozen template exactly; returns the slot values."""
    if line.template in FROZEN_TEMPLATES:
        kind, _ = FROZEN_TEMPLATES[line.template]
        assert line.kind == kind, line
        m = template_regex(line.template).fullmatch(line.text)
        assert m, line.text
        g = m.groupdict()
        if line.template in ("HH_FRESH_DEVICE", "HH_FRESH_DEVICE_ASSUMED"):
            assert 0 <= int(g["current"]) <= int(g["total"]) and int(g["total"]) >= 1, line.text
        if line.template == "HH_REG_DEVICE":
            assert int(g["n"]) == len(re.findall(Q, g["entities"])) >= 1, line.text
        if line.template in ("HH_SHORT_PROBABLY", "HH_SHORT_MAYBE", "HH_SHORT_REPORTED", "HH_SHORT_REPORTED_UNCERTAIN",
                             "HH_SHORT_STALE", "HH_SHORT_ASSUMED", "HH_SHORT_STALE_ASSUMED"):
            assert g["value"] in ('"on"', '"off"'), line.text
        return g
    assert line.template in m1.FROZEN_TEMPLATES, line.template
    kind, _ = m1.FROZEN_TEMPLATES[line.template]
    assert line.kind == kind, line
    m = m1.template_regex(line.template).fullmatch(line.text)
    assert m, line.text
    m1._check_values(line.template, m)
    return m.groupdict()


def lines_ok(lines) -> list[dict]:
    vals = [line_ok(x) for x in lines]
    tids = [x.template for x in lines]
    for i, tid in enumerate(tids):
        if tid in CONFLICT_HEADS:
            assert i + 1 < len(tids) and tids[i + 1] in SIDES, tids
        if tid in SIDES:
            assert i > 0 and (tids[i - 1] in CONFLICT_HEADS or tids[i - 1] in SIDES), tids
        if tid in CHANGES and vals[i].get("prop") == "media state":
            assert i + 1 < len(tids) and tids[i + 1] == "HH_NOTE_MEDIA", tids
        if tid == "HH_NOTE_MEDIA":
            assert i > 0 and tids[i - 1] in CHANGES and vals[i - 1].get("prop") == "media state", tids
    return vals


def is_on_ok(ans) -> None:
    """The short answer agrees with the lines it summarizes."""
    line_ok(ans.short)
    assert ans.short.kind == "ANSWER"
    lines_ok(ans.lines)
    tids = [x.template for x in ans.lines]
    conflict = any(t in CONFLICT_HEADS for t in tids) or any(t in ("DISPUTED", "CROSSCHECK") for t in tids)
    s = ans.short.template
    if s != "HH_SHORT_NO_POWER":
        assert (s in ("HH_SHORT_CONFLICT", "HH_SHORT_CONFLICT_ASSUMED")) == conflict, (s, tids)
    if s == "HH_SHORT_PROBABLY":
        assert any(t in M1_PROBABLY for t in tids), tids
    if s == "HH_SHORT_MAYBE":
        assert any(t in M1_MAYBE for t in tids) and not any(t in M1_PROBABLY for t in tids), tids
    # after Bedrock re-check 4 (HH-21h, D-DI2-5): when a supporting value is not measured, DI-2's measured-only line replaces M1's OBS_*
    if s in ("HH_SHORT_REPORTED", "HH_SHORT_REPORTED_UNCERTAIN"):
        assert any(t in ("OBS_REPORTED", "OBS_AGREE", "OBS_SAME_DEVICE", "HH_M1_OBS_MEASURED") for t in tids), tids
    if s == "HH_SHORT_STALE":
        assert "STALE" in tids, tids
    if s == "HH_SHORT_STALE_ASSUMED":                   # HH-21h: a stale hub assumption is never shown with M1's OBSERVED STALE line
        assert "HH_M1_STALE_ASSUMED" in tids, tids
    for i, t in enumerate(tids):                        # HH-21h: the assumption line sits directly under its measured-only line
        if t == "HH_M1_OBS_ASSUMED":
            assert i > 0 and tids[i - 1] in ("HH_M1_OBS_MEASURED", "HH_M1_OBS_MEDIA_MEASURED"), tids
        if t in ("HH_M1_OBS_MEASURED", "HH_M1_OBS_MEDIA_MEASURED"):
            assert i + 1 < len(tids) and tids[i + 1] == "HH_M1_OBS_ASSUMED", tids


def changes_ok(ans) -> None:
    line_ok(ans.short)
    assert ans.short.template in ("HH_ROOM_HEAD", "HH_ROOM_HEAD_ASSUMED", "HH_ROOM_NONE", "HH_ROOM_UNSURE")
    lines_ok(ans.lines)
    tids = [x.template for x in ans.lines]
    # after Bedrock re-check 3 (spec 4.4): heading and caveat name the hub's assumptions when any change line is ESTIMATED
    assumed = any(x.template in CHANGES and x.kind == "ESTIMATED" for x in ans.lines)
    caveat = "HH_ROOM_CAVEAT_ASSUMED" if assumed else "HH_ROOM_CAVEAT"
    assert tids and tids[-1] == caveat and sum(t.startswith("HH_ROOM_CAVEAT") for t in tids) == 1, tids
    changed, refused = any(t in CHANGES for t in tids), "HH_ROOM_REFUSED" in tids
    # decision D-DI2-1 (spec section 10, after Bedrock review): a quiet window with a refused snapshot is never "no change"
    expected = ("HH_ROOM_HEAD_ASSUMED" if assumed else "HH_ROOM_HEAD") if changed else "HH_ROOM_UNSURE" if refused else "HH_ROOM_NONE"
    assert ans.short.template == expected, (ans.short.template, tids)
    assert not any(t.startswith("INF_") or t == "HH_SIDE_INFERRED" for t in tids), tids
