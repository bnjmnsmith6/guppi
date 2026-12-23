"""The request interpreter port (design 3.5): a deterministic phrase grammar, no language model.  An utterance that matches no
supported intent is not a request.  There is no phrase for any lock command and none for "try again"."""
from __future__ import annotations

import re

from .contract import Capability, TypedAction
from .lookup import League, TimeScope, Topic

_NOISE = re.compile(r"[^\w\s]")
_ROOM = r"(?:living room )?"

_TV_POWER = re.compile(rf"turn (on|off) the {_ROOM}(?:tv|television)")
_TV_INPUT = re.compile(rf"(?:switch|set|change) the {_ROOM}(?:tv|television) to (?:input|hdmi) ([123])")
_LAMP = re.compile(rf"turn (on|off) the {_ROOM}(?:lamp|light)")
_LOCK_READ = re.compile(r"(?:is the front door (?:locked|unlocked)|is the front door lock locked|what(?: is|s) the (?:state|status) of the front door(?: lock)?)")
_LOOKUP = re.compile(r"when is the (ufc|nfl|nba) (?:fight|game|match)(?: (today|tomorrow|this week))?")


def normalise(utterance: str) -> str:
    if isinstance(utterance, str):                                   # read the text itself: a subclass may override lower() or split()
        utterance = str.__str__(utterance)
    return " ".join(str.split(_NOISE.sub(" ", str.lower(utterance))))


def interpret(utterance: str) -> "TypedAction | tuple[Topic, League, TimeScope] | None":
    text = normalise(utterance)
    if m := _TV_POWER.fullmatch(text):
        return TypedAction(Capability.TV_POWER_SET, m.group(1))
    if m := _TV_INPUT.fullmatch(text):
        return TypedAction(Capability.TV_INPUT_SELECT, f"input_{m.group(1)}")
    if m := _LAMP.fullmatch(text):
        return TypedAction(Capability.LAMP_POWER_SET, m.group(1))
    if _LOCK_READ.fullmatch(text):
        return TypedAction(Capability.LOCK_STATE_READ, None)
    if m := _LOOKUP.fullmatch(text):
        scope = (m.group(2) or "today").replace(" ", "_")
        return (Topic.SPORTS_SCHEDULE, League(m.group(1)), TimeScope(scope))
    return None
