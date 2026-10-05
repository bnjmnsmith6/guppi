"""R-5's value checks, as pure functions (docs/experiments/02-b-f2-3-specification.md, section 7).

* ``values_derived``: is a reference reading a constant multiple of subject readings, to within the reference's rounding?
  An echo of PWR is ``R = round(c x n)`` for some constant ``c`` and the subject's raw count ``n`` (for example ``c`` = 25 W per
  count).  Each pair confines ``c`` to the interval ``[(R - rho)/n, (R + rho)/n]``; the readings are derived iff, under one
  pairing hypothesis, at least ``k`` intervals from distinct pairs share a point.  Exact, in fractions: an echo that rounds
  is caught by construction, whatever ``c`` is.
* ``decisive``: the test can tell only when the reference readings vary.  A reference that never changes is a constant
  multiple of a subject that never changes, whether it echoes or not.
* ``frozen_run``: the run of one value, over consecutive windows of the reference's own grid, ending at a given window.

No I/O, no kernel, no knowledge of any source or property.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Iterable, Mapping, Sequence


def stabbing_depth(intervals: Iterable[tuple[Fraction, Fraction, int]]) -> int:
    """The largest number of distinct labels whose closed intervals ``[lo, hi]`` (label = the pair they came from) share
    one point.  A label may contribute several intervals; it counts once at any point."""
    events: list[tuple[Fraction, int, int]] = []
    for lo, hi, label in intervals:
        if lo > hi:
            continue
        events.append((lo, 0, label))                   # opening before closing at the same point: closed intervals
        events.append((hi, 1, label))
    events.sort(key=lambda e: (e[0], e[1]))
    open_count: dict[int, int] = {}
    best = 0
    for _, kind, label in events:
        if kind == 0:
            open_count[label] = open_count.get(label, 0) + 1
            best = max(best, len(open_count))
        else:
            open_count[label] -= 1
            if open_count[label] == 0:
                del open_count[label]
    return best


def multiple_intervals(reference: Fraction, count: Fraction, rho: Fraction) -> tuple[Fraction, Fraction] | None:
    """The constants ``c`` for which ``|reference - c x count| <= rho``, as a closed interval, or None if no finite interval
    exists (a zero count: any ``c`` fits when the reference is within ``rho`` of 0, so it constrains nothing)."""
    if count == 0:
        return None
    a, b = (reference - rho) / count, (reference + rho) / count
    return (a, b) if a <= b else (b, a)


def values_derived(pairs: Sequence[tuple[Fraction, Mapping[str, Sequence[Fraction]]]], *, required: int, rho: Fraction) -> str | None:
    """``pairs``: one entry per reference reading, ``(R, {hypothesis: subject counts that hypothesis pairs it with})``.
    Returns the first hypothesis (in sorted order) under which at least ``required`` pairs share one constant multiple, or
    None.  A hypothesis may pair a reading with several counts (each is a candidate); the reading counts once."""
    hypotheses = sorted({h for _, by in pairs for h in by})
    for hypothesis in hypotheses:
        intervals = []
        for index, (reference, by) in enumerate(pairs):
            for count in by.get(hypothesis, ()):
                found = multiple_intervals(reference, count, rho)
                if found is not None:
                    intervals.append((found[0], found[1], index))
        if stabbing_depth(intervals) >= required:
            return hypothesis
    return None


def decisive(references: Iterable[Fraction], *, distinct: int = 3) -> bool:
    """Whether the reference readings vary enough for ``values_derived`` to tell an echo from a genuine reading."""
    return len(set(references)) >= distinct


def frozen_run(values_by_window: Sequence[Fraction | None]) -> int:
    """The length of the run of one value ending at the last window (consecutive windows of the reference's own grid, oldest
    first; None, a window with no reading, ends a run).  Only past windows count, so a later reading never changes it."""
    if not values_by_window or values_by_window[-1] is None:
        return 0
    last, run = values_by_window[-1], 0
    for value in reversed(values_by_window):
        if value != last:
            break
        run += 1
    return run
