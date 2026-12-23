"""The five stages of Device Intelligence (proposal section 3; DI-0-SPEC 1)."""
from __future__ import annotations

from enum import IntEnum


class Stage(IntEnum):
    DISCOVERED = 1
    RESEARCHED = 2
    REGISTERED = 3
    ENROLLED = 4
    AUTHORIZED = 5


# the role whose verified approval a transition needs; 1→2 needs none; 4→5 is outside Device Intelligence
REQUIRED_ROLE = {(2, 3): "reviewer", (3, 4): "owner"}


def _stage_int(x) -> int | None:
    """The plain ``int`` value of a stage argument (``int`` subclasses and ``Stage`` included); ``None`` if not an int or a bool."""
    if isinstance(x, int) and not isinstance(x, bool):
        return int.__int__(x)
    return None


def structural_check(current: int, frm: int, to: int) -> str | None:
    """Steps 2 to 5 of the transition check order (DI-0-SPEC 1); ``None`` when the request is a permitted adjacent step.

    Stage arguments are judged by their real integer value; a non-int or bool argument is ``MALFORMED_REQUEST``.
    """
    current, frm, to = _stage_int(current), _stage_int(frm), _stage_int(to)
    if current is None or frm is None or to is None:
        return "MALFORMED_REQUEST"
    if frm != current:
        return "WRONG_FROM_STAGE"
    if to == Stage.AUTHORIZED:
        return "OUTSIDE_DEVICE_INTELLIGENCE"
    if to <= frm:
        return "BACKWARD_NOT_PERMITTED"
    if to > frm + 1:
        return "SKIP_NOT_PERMITTED"
    if to not in (Stage.RESEARCHED, Stage.REGISTERED, Stage.ENROLLED):
        return "SKIP_NOT_PERMITTED"
    return None
