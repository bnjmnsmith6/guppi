"""Strict calendar-date reading for R0 trial dates (docs/integration/R0-TV-READONLY-SPEC.md, section 5 / C5).

One reading of `trial_end`: exactly `YYYY-MM-DD` in ASCII digits, then `datetime.date.fromisoformat`.  Every text this
accepts is read to the same date by `date.fromisoformat`, which is what the adapter uses on the gate entry, so the
receiver and the adapter cannot read one accepted text as two different days.  Anything else is refused.
"""
from __future__ import annotations

import re
from datetime import date

_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)


def parse_trial_end(text) -> date:
    """Return the calendar date, or raise ValueError for anything but an exact ASCII `YYYY-MM-DD`."""
    if type(text) is not str or not _ISO_DAY.fullmatch(text):
        raise ValueError("trial_end")
    return date.fromisoformat(text)
