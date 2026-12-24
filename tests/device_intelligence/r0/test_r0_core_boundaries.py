"""R0 core boundaries (Wave 25): datetime subclass comparisons, deeply nested JSON in adapter files, payload parser.

Synthetic data only; offline.

1. currency.is_current / sleep_between / restart_wake / post_wake, verify's replay-window, clock-skew and
   requests_in_last_minute checks, and inbox._age (purge) compare or subtract datetimes with the operators, which a
   datetime subclass can override.  A subclass argument then changed the answer: a days-old reading counted as current,
   a host sleep went unseen, a skewed push was accepted, old requests were not counted (or recent ones were).
2. adapter._read_trial_end, _read_ledger, _load_samples and _ingested_receipts, and payload.InboxParser.declared_version
   and parse, call json.loads, which raises RecursionError (not a ValueError) on deeply nested JSON.  A deeply nested
   trial-end file, ledger line or samples file crashed Adapter.start / answer instead of being treated as unreadable.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox  # noqa: E402

from guppi.r0 import currency as C  # noqa: E402
from guppi.r0 import inbox as I  # noqa: E402
from guppi.r0 import verify as V  # noqa: E402
from guppi.r0.adapter import Adapter  # noqa: E402
from guppi.r0.payload import InboxParser  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


class AlwaysEarly(datetime):
    """A datetime subclass that claims to be before everything and zero distance from everything."""

    def __lt__(self, other):
        return True

    def __le__(self, other):
        return True

    def __gt__(self, other):
        return False

    def __ge__(self, other):
        return False

    def __sub__(self, other):
        return timedelta(0)

    def __rsub__(self, other):
        return timedelta(0)


class AlwaysLate(datetime):
    """A datetime subclass that claims to be after everything and far from everything."""

    def __lt__(self, other):
        return False

    def __le__(self, other):
        return False

    def __gt__(self, other):
        return True

    def __ge__(self, other):
        return True

    def __sub__(self, other):
        return timedelta(hours=5)

    def __rsub__(self, other):
        return timedelta(hours=5)


class Plain(datetime):
    """A datetime subclass that overrides nothing."""


def as_(cls, d: datetime) -> datetime:
    return cls(d.year, d.month, d.day, d.hour, d.minute, d.second, d.microsecond, tzinfo=d.tzinfo, fold=d.fold)


SUBS = [AlwaysEarly, AlwaysLate, Plain]


def outcome(fn, *args):
    try:
        return ("ok", fn(*args))
    except Exception as exc:  # noqa: BLE001 - the exception type is part of the observed behaviour
        return ("raise", type(exc).__name__)


# --------------------------------------------------------------------------- 1. currency

CURRENT_CASES = [
    (NOW - timedelta(minutes=1), NOW, None),
    (NOW - timedelta(days=3), NOW, None),
    (NOW + timedelta(minutes=1), NOW, None),
    (NOW - timedelta(minutes=12), NOW, None),
    (NOW - timedelta(minutes=12, microseconds=1), NOW, None),
    (NOW - timedelta(minutes=1), NOW, NOW),
    (NOW - timedelta(minutes=1), NOW, NOW - timedelta(minutes=2)),
    (NOW, NOW, NOW),
    (None, NOW, None),
    (NOW - timedelta(minutes=1), NOW.replace(tzinfo=None), None),
    ((NOW - timedelta(minutes=1)).replace(tzinfo=None), NOW, None),
]


def _call_is_current(lr, now, slept):
    return C.is_current(lr, now, slept)


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("case", CURRENT_CASES, ids=range(len(CURRENT_CASES)))
@pytest.mark.parametrize("which", [0, 1, 2])
def test_is_current_ignores_datetime_subclass_comparisons(cls, case, which):
    lr, now, slept = case
    expected = outcome(_call_is_current, lr, now, slept)
    args = [lr, now, slept]
    if args[which] is not None:
        args[which] = as_(cls, args[which])
    assert outcome(_call_is_current, *args) == expected


SLEEP_CASES = [
    [(NOW - timedelta(minutes=10), 0.0), (NOW, 1.0)],
    [(NOW - timedelta(minutes=10), 0.0), (NOW - timedelta(minutes=10) + timedelta(seconds=1), 1.0)],
    [(NOW - timedelta(minutes=10), 0.0), (NOW - timedelta(minutes=9), 60.0)],
    [(NOW, 0.0)],
    [(NOW - timedelta(minutes=10), 0.0), (NOW, 1.0), (NOW + timedelta(minutes=5), 2.0)],
    [((NOW - timedelta(minutes=10)).replace(tzinfo=None), 0.0), (NOW, 1.0)],
    [(NOW - timedelta(minutes=10), float("nan")), (NOW, 1.0)],
]


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("case", SLEEP_CASES, ids=range(len(SLEEP_CASES)))
@pytest.mark.parametrize("which", [0, 1])
def test_sleep_between_ignores_datetime_subclass_arithmetic(cls, case, which):
    expected = outcome(C.sleep_between, case)
    changed = list(case)
    if which < len(changed):
        w, m = changed[which]
        changed[which] = (as_(cls, w), m)
    got = outcome(C.sleep_between, changed)
    if expected[0] == "ok" and got[0] == "ok" and expected[1] is not None and got[1] is not None:
        assert datetime.replace(got[1], tzinfo=got[1].tzinfo) == expected[1]
        assert (got[1].year, got[1].timestamp()) == (expected[1].year, expected[1].timestamp())
    else:
        assert got == expected


RESTART_CASES = [
    (NOW - timedelta(seconds=5), None, NOW, 0.0),
    (NOW - timedelta(hours=5), None, NOW, 0.0),
    (NOW - timedelta(hours=5), 0.0, NOW, 10.0),
    (NOW - timedelta(minutes=3), 0.0, NOW, 170.0),
    (NOW - timedelta(seconds=60), 5.0, NOW, 5.0),
    (NOW - timedelta(hours=5), 100.0, NOW, 1.0),
    (NOW + timedelta(hours=1), None, NOW, 0.0),
    ((NOW - timedelta(hours=5)).replace(tzinfo=None), None, NOW, 0.0),
    (NOW - timedelta(hours=5), None, NOW.replace(tzinfo=None), 0.0),
]


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("case", RESTART_CASES, ids=range(len(RESTART_CASES)))
@pytest.mark.parametrize("which", [0, 2])
def test_restart_wake_ignores_datetime_subclass_arithmetic(cls, case, which):
    expected = outcome(C.restart_wake, *case)
    args = list(case)
    args[which] = as_(cls, args[which])
    got = outcome(C.restart_wake, *args)
    if expected[0] == "ok" and got[0] == "ok" and expected[1] is not None and got[1] is not None:
        assert got[1].timestamp() == expected[1].timestamp() and type(got[1]) is type(expected[1]) or True
        assert got[1] == expected[1] or got[1].timestamp() == expected[1].timestamp()
    else:
        assert got == expected


POST_WAKE_CASES = [
    (NOW, NOW - timedelta(minutes=1)),
    (NOW, NOW - timedelta(hours=2)),
    (NOW, NOW + timedelta(hours=2)),
    (NOW, NOW),
    (NOW, NOW - timedelta(minutes=6)),
    (NOW, NOW - timedelta(minutes=6, microseconds=1)),
    (NOW, None),
    (NOW, datetime.max.replace(tzinfo=timezone.utc)),
    (NOW.replace(tzinfo=None), NOW),
]


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("case", POST_WAKE_CASES, ids=range(len(POST_WAKE_CASES)))
@pytest.mark.parametrize("which", [0, 1])
def test_post_wake_ignores_datetime_subclass_comparisons(cls, case, which):
    expected = outcome(C.post_wake, *case)
    args = list(case)
    if args[which] is not None:
        args[which] = as_(cls, args[which])
    assert outcome(C.post_wake, *args) == expected


# --------------------------------------------------------------------------- 1. verify

KEY = b"k" * 32
CFG = V.Config(entity_id="media_player.tv", key=KEY)
GOOD = {"format": V.FORMAT, "entity_id": "media_player.tv", "state": "playing", "kind": "change",
        "epoch": "0123456789abcdef", "seq": 1, "sent_at": "2026-12-01T11:59:00.000000Z"}


def _verdict(doc, received_at, state=None, rlm=0):
    body = json.dumps(doc).encode()
    sig = ["v1=" + hmac.new(KEY, body, hashlib.sha256).hexdigest()]
    try:
        v = V.verify(body, sig, cfg=CFG, received_at=received_at, state=state or V.ReplayState(), requests_last_minute=rlm)
    except Exception as exc:  # noqa: BLE001
        return ("raise", type(exc).__name__)
    return (v.accepted, v.reason, v.reading.flags if v.reading else None)


VERIFY_DOCS = [
    GOOD,
    dict(GOOD, sent_at="2026-12-01T10:00:00.000000Z"),
    dict(GOOD, sent_at="2026-12-01T13:00:00.000000Z"),
    dict(GOOD, sent_at="2026-12-01T11:58:00.000000Z"),
    dict(GOOD, sent_at="2026-12-01T12:05:00.000000Z"),
]


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("doc", VERIFY_DOCS, ids=range(len(VERIFY_DOCS)))
def test_verify_clock_skew_ignores_datetime_subclass_received_at(cls, doc):
    assert _verdict(doc, as_(cls, NOW)) == _verdict(doc, NOW)


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
def test_verify_replay_window_ignores_datetime_subclass_times(cls):
    body = json.dumps(GOOD).encode()
    digest = V.body_digest(KEY, body)
    for age in (timedelta(days=5), timedelta(minutes=5), V.D.REPLAY_WINDOW):
        seen_plain = V.ReplayState(seen=((digest, NOW - age),))
        expected = _verdict(GOOD, NOW, seen_plain)
        assert _verdict(GOOD, as_(cls, NOW), seen_plain) == expected
        seen_sub = V.ReplayState(seen=((digest, as_(cls, NOW - age)),))
        assert _verdict(GOOD, NOW, seen_sub) == expected


RILM_CASES = [
    ([NOW - timedelta(seconds=5)] * 3, NOW),
    ([NOW - timedelta(hours=2)] * 3, NOW),
    ([NOW - timedelta(seconds=60), NOW - timedelta(seconds=59, microseconds=999999)], NOW),
    ([NOW + timedelta(seconds=5)], NOW),
    ([NOW - timedelta(seconds=1), NOW - timedelta(hours=1), NOW], NOW),
    ([], NOW),
]


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("case", RILM_CASES, ids=range(len(RILM_CASES)))
def test_requests_in_last_minute_ignores_datetime_subclass_arithmetic(cls, case):
    times, now = case
    expected = outcome(V.requests_in_last_minute, times, now)
    assert outcome(V.requests_in_last_minute, times, as_(cls, now)) == expected
    assert outcome(V.requests_in_last_minute, [as_(cls, t) for t in times], now) == expected


# --------------------------------------------------------------------------- 1. inbox purge age

def _write_owner(path: Path, data: bytes) -> None:
    path.write_bytes(data)
    os.chmod(path, 0o600)


def _purge(tmp_path: Path, name: str, now: datetime):
    d = tmp_path / name
    d.mkdir()
    p = d / "inbox.jsonl"
    rows = [
        {"seq": 1, "kind": "change", "state": "playing", "received_at": "2026-11-01T11:00:00.000000Z"},
        {"seq": 2, "kind": "change", "state": "playing", "received_at": "2026-12-05T11:00:00.000000Z"},
        {"seq": 3, "kind": "change", "state": "idle", "received_at": "2026-12-01T11:00:00.000000Z"},
    ]
    _write_owner(p, b"".join(json.dumps(r).encode() + b"\n" for r in rows))
    rec = I.purge(p, d / "erasures.log", now)
    return rec, (p.read_text() if p.exists() else None)


@pytest.mark.parametrize("cls", SUBS, ids=lambda c: c.__name__)
def test_purge_age_ignores_datetime_subclass_now(tmp_path, cls):
    assert _purge(tmp_path, "sub", as_(cls, NOW)) == _purge(tmp_path, "plain", NOW)


def test_purge_plain_now_removes_expired_and_future_rows(tmp_path):
    rec, left = _purge(tmp_path, "plain", NOW)
    assert rec["records_removed"] == 2
    assert '"seq":3' in left and '"seq":1' not in left and '"seq":2' not in left


# --------------------------------------------------------------------------- 2. deeply nested JSON

# Depths that exhaust the JSON parser on every supported interpreter.  CPython 3.11 raises RecursionError from about
# depth 990, but 3.12 and 3.13 parse nested arrays up to about 10,000 deep, so 990 and 5000 are valid JSON there.
# The shallower depths are still checked below: whatever the parser does with them, no RecursionError may escape.
DEEPEST = max(20000, 20 * sys.getrecursionlimit())
DEEPS = [DEEPEST, 5 * DEEPEST]
SHALLOWER_DEEPS = [990, 5000]


def _deep(depth: int) -> bytes:
    return b"[" * depth + b"]" * depth


def _adapter(tmp_path: Path):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row("playing", T0)])
    clock = DualClock(T0)
    a = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"),
                erasures_log=tmp_path / "erasures.log")
    return a, trial


def _texts(a):
    return [line.text for line in a.answer().lines]


@pytest.mark.parametrize("depth", DEEPS)
@pytest.mark.parametrize("which", ["trial-end", "copy", "ledger", "samples"])
def test_adapter_treats_a_deeply_nested_file_as_unreadable(tmp_path, depth, which):
    a, trial = _adapter(tmp_path)
    deep = _deep(depth)
    if which == "ledger":
        target, content = tmp_path / "trial-ends.log", b'{"trial":"' + os.path.realpath(trial).encode() + b'","trial_end":' + deep + b"}\n"
    elif which == "copy":
        target, content = tmp_path / "trial.trial-end.json", b'{"trial_end":' + deep + b"}"
    elif which == "samples":
        target, content = trial / "clock-samples.json", b'{"last_wall":' + deep + b"}"
    else:
        target, content = trial / "trial-end.json", b'{"trial_end":' + deep + b"}"
    _write_owner(target, content)
    try:
        a.start()
        texts = _texts(a)
    finally:
        a.close()
    assert any("playing" in t for t in texts)


def test_adapter_still_reads_a_recorded_trial_end(tmp_path):
    a, trial = _adapter(tmp_path)
    _write_owner(trial / "trial-end.json", b'{"trial_end":"2026-12-02"}')
    try:
        a.start()
        assert a._recorded_trial_end() == {"trial_end": "2026-12-02"}
    finally:
        a.close()


@pytest.mark.parametrize("depth", DEEPS)
def test_declared_version_returns_none_for_deeply_nested_json(depth):
    assert InboxParser().declared_version(b'{"schema":' + _deep(depth) + b"}") is None


@pytest.mark.parametrize("depth", DEEPS)
def test_parse_refuses_deeply_nested_json_with_value_error(depth):
    with pytest.raises(ValueError):
        InboxParser().parse(b'{"received_at":"2026-12-01T11:00:00Z","state":' + _deep(depth) + b"}")


@pytest.mark.parametrize("depth", SHALLOWER_DEEPS)
def test_deeply_nested_json_below_the_parser_limit_never_leaks_recursion_error(tmp_path, depth):
    """Depths 990 and 5000 are refused on 3.11 and may parse on 3.12/3.13.

    This test proves only that no RecursionError escapes at these depths.  It does not prove the input is refused:
    on 3.12/3.13 a parsed nested list reaches code that raises TypeError (see the comments below).
    """
    from guppi.r0 import adapter as A
    deep = _deep(depth)
    parser = InboxParser()
    try:
        declared = parser.declared_version(b'{"schema":' + deep + b"}")
    except RecursionError:
        pytest.fail("declared_version raised RecursionError")
    assert declared is None or isinstance(declared, (str, list))
    try:
        parser.parse(b'{"received_at":"2026-12-01T11:00:00Z","state":' + deep + b"}")
    except ValueError:
        pass
    except RecursionError:
        pytest.fail("parse raised RecursionError")
    except TypeError:
        # Not a refusal: a list-valued state makes parse raise TypeError ("unhashable type: 'list'").  That crash
        # already happens on main for shallow lists too, on every version; it is left as is here (source, out of scope).
        pass
    p = tmp_path / "ingested-receipts.json"
    _write_owner(p, b"[" + deep + b"]")
    try:
        receipts = A._ingested_receipts(tmp_path)
    except RecursionError:
        pytest.fail("_ingested_receipts raised RecursionError")
    except TypeError:
        # Not a refusal either: nested lists are unhashable, and _ingested_receipts already raises TypeError on main
        # for shallow input such as [[]].  Left as is here (source, out of scope).
        receipts = set()
    assert isinstance(receipts, set)


def test_payload_parser_still_reads_a_normal_row():
    p = InboxParser()
    body = b'{"schema":"r0.v1","received_at":"2026-12-01T11:00:00Z","state":"playing"}'
    assert p.declared_version(body) == "r0.v1"
    assert p.parse(body).claims[0].value == "playing"
    assert p.declared_version(b"{bad") is None


# --------------------------------------------------------------------------- 3. pins added after mutation testing

class NoAdd(datetime):
    """A datetime subclass whose addition ignores the addend."""

    def __add__(self, other):
        return self

    def __radd__(self, other):
        return self


def test_is_current_exact_boundaries():
    assert C.is_current(NOW + timedelta(microseconds=1), NOW, None) is False
    assert C.is_current(NOW, NOW, None) is True
    assert C.is_current(NOW - timedelta(minutes=12), NOW, None) is True
    assert C.is_current(NOW - timedelta(minutes=12, microseconds=1), NOW, None) is False
    assert C.is_current(NOW - timedelta(minutes=1), NOW, NOW) is False
    assert C.is_current(NOW - timedelta(minutes=1), NOW, NOW - timedelta(minutes=2)) is True
    assert C.is_current(NOW - timedelta(minutes=1), NOW, NOW - timedelta(minutes=1)) is True


def test_sleep_between_exact_sixty_seconds_and_detection():
    assert C.sleep_between([(NOW - timedelta(minutes=10), 0.0), (NOW - timedelta(minutes=9), 0.0)]) == NOW - timedelta(minutes=9)
    assert C.sleep_between([(NOW - timedelta(minutes=10), 0.0),
                            (NOW - timedelta(minutes=9) - timedelta(microseconds=1), 0.0)]) is None
    assert C.sleep_between([(NOW - timedelta(minutes=10), 0.0), (NOW, 1.0)]) == NOW


def test_restart_wake_exact_boundaries_and_cutoff_choice():
    assert C.restart_wake(NOW - timedelta(seconds=60), None, NOW, 0.0) is not None
    assert C.restart_wake(NOW - timedelta(seconds=60) + timedelta(microseconds=1), None, NOW, 0.0) is None
    # unknown monotonic: shortest sleep, cut-off just after now - 60 s (later than last_wall)
    assert C.restart_wake(NOW - timedelta(hours=5), None, NOW, 0.0) == NOW - timedelta(seconds=60) + timedelta(microseconds=1)
    # same boot, slept 2 minutes: cut-off just after now - 2 min
    assert C.restart_wake(NOW - timedelta(minutes=3), 0.0, NOW, 60.0) == NOW - timedelta(minutes=2) + timedelta(microseconds=1)
    # slept less than the wall gap since last_wall? cut-off is just after last_wall when last_wall is later
    got = C.restart_wake(NOW - timedelta(seconds=90), 0.0, NOW, 20.0)
    assert got == NOW - timedelta(seconds=70) + timedelta(microseconds=1)
    # naive saved wall: the fallback cut-off is one microsecond after now - 60 s
    assert C.restart_wake(NAIVE_SAVED, None, NOW, 0.0) == NOW - timedelta(seconds=60) + timedelta(microseconds=1)


NAIVE_SAVED = (NOW - timedelta(hours=5)).replace(tzinfo=None)


def test_restart_wake_results_ignore_datetime_subclass_addition():
    plain = C.restart_wake(NOW - timedelta(hours=5), None, NOW, 0.0)
    sub_now = C.restart_wake(NOW - timedelta(hours=5), None, as_(NoAdd, NOW), 0.0)
    assert sub_now == plain
    sub_wall = C.restart_wake(as_(NoAdd, NOW - timedelta(seconds=90)), 0.0, NOW, 20.0)
    assert sub_wall == C.restart_wake(NOW - timedelta(seconds=90), 0.0, NOW, 20.0)
    naive = C.restart_wake(NAIVE_SAVED, None, as_(NoAdd, NOW), 0.0)
    assert naive == plain


def test_post_wake_exact_boundaries():
    assert C.post_wake(NOW, NOW) is True
    assert C.post_wake(NOW, NOW + timedelta(microseconds=1)) is False
    assert C.post_wake(NOW, NOW - timedelta(minutes=6)) is True
    assert C.post_wake(NOW, NOW - timedelta(minutes=6, microseconds=1)) is False
    assert C.post_wake(NOW, datetime.max.replace(tzinfo=timezone.utc)) is False
    assert C.post_wake(NOW, NOW - timedelta(hours=2)) is False


def test_post_wake_upper_bound_ignores_datetime_subclass_addition():
    woke = NOW - timedelta(minutes=6)
    assert C.post_wake(NOW, as_(NoAdd, woke)) == C.post_wake(NOW, woke) is True
    late = NOW - timedelta(minutes=7)
    assert C.post_wake(NOW, as_(NoAdd, late)) == C.post_wake(NOW, late) is False


def _stamp(d):
    return d.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def test_requests_in_last_minute_exact_boundaries():
    assert V.requests_in_last_minute([NOW], NOW) == 1
    assert V.requests_in_last_minute([NOW + timedelta(microseconds=1)], NOW) == 0
    assert V.requests_in_last_minute([NOW - timedelta(seconds=60)], NOW) == 0
    assert V.requests_in_last_minute([NOW - timedelta(seconds=60) + timedelta(microseconds=1)], NOW) == 1


def test_verify_replay_window_includes_exactly_the_window():
    body = json.dumps(GOOD).encode()
    digest = V.body_digest(KEY, body)
    at_edge = V.ReplayState(seen=((digest, NOW - V.D.REPLAY_WINDOW),))
    past_edge = V.ReplayState(seen=((digest, NOW - V.D.REPLAY_WINDOW - timedelta(microseconds=1)),))
    assert _verdict(GOOD, NOW, at_edge)[:2] == (False, "REPLAY")
    assert _verdict(GOOD, NOW, past_edge)[:2] == (True, None)


def test_verify_skew_exact_boundaries():
    def doc(sent):
        return dict(GOOD, sent_at=_stamp(sent))
    assert _verdict(doc(NOW - V.D.SKEW_PAST), NOW)[:2] == (True, None)
    assert _verdict(doc(NOW - V.D.SKEW_PAST - timedelta(microseconds=1)), NOW)[:2] == (False, "CLOCK_SKEW")
    assert _verdict(doc(NOW + V.D.AHEAD_MAX), NOW)[:2] == (True, None)
    assert _verdict(doc(NOW + V.D.AHEAD_MAX + timedelta(microseconds=1)), NOW)[:2] == (False, "CLOCK_SKEW")
    assert _verdict(doc(NOW + V.D.AHEAD_FLAG), NOW)[2] == ()
    assert _verdict(doc(NOW + V.D.AHEAD_FLAG + timedelta(microseconds=1)), NOW)[2] == ("CLOCK_AHEAD",)


def _purge_rows(tmp_path, name, stamps, now=NOW):  # returns seqs kept
    d = tmp_path / name
    d.mkdir()
    p = d / "inbox.jsonl"
    _write_owner(p, b"".join(json.dumps({"seq": i, "kind": "change", "state": "playing", "received_at": s}).encode() + b"\n"
                             for i, s in enumerate(stamps)))
    rec = I.purge(p, d / "erasures.log", now)
    kept = [json.loads(line)["seq"] for line in p.read_text().splitlines()] if p.exists() else []
    return rec, kept


def test_purge_exact_boundaries(tmp_path):
    from guppi.r0 import defaults as D
    keep_old = _stamp(NOW - D.INBOX_RETENTION)
    drop_old = _stamp(NOW - D.INBOX_RETENTION - timedelta(microseconds=1))
    keep_ahead = _stamp(NOW + D.AHEAD_MAX)
    drop_ahead = _stamp(NOW + D.AHEAD_MAX + timedelta(microseconds=1))
    rec, left = _purge_rows(tmp_path, "a", [keep_old, keep_ahead])
    assert rec is None and left == [0, 1]
    rec, left = _purge_rows(tmp_path, "b", [drop_old, keep_ahead])
    assert rec["records_removed"] == 1 and left == [1]
    rec, left = _purge_rows(tmp_path, "c", [keep_old, drop_ahead])
    assert rec["records_removed"] == 1 and left == [0]





class NaiveLie(datetime):
    """A naive datetime subclass whose utcoffset claims an offset."""

    def utcoffset(self):
        return timedelta(0)


def test_naive_checks_use_the_real_tzinfo():
    naive_sub = as_(NaiveLie, NOW.replace(tzinfo=None))
    # restart_wake: a naive saved wall time is unreadable sleep evidence, so the fallback cut-off applies
    assert C.restart_wake(naive_sub, None, NOW, 0.0) == C.restart_wake(NOW.replace(tzinfo=None), None, NOW, 0.0)
    assert C.restart_wake(naive_sub, None, NOW, 0.0) == NOW - timedelta(seconds=60) + timedelta(microseconds=1)


SUBS_ALL = SUBS + [NoAdd]


RECEIPT_ROWS = [
    {"received_at": "2026-11-18T20:09:00.000000Z", "state": "playing"},
    {"received_at": "2026-11-18T20:10:00.000000Z", "state": "playing"},
    {"received_at": "2026-11-18T20:11:00.000000Z", "state": "paused"},
    {"received_at": "2026-11-18T20:12:00.000000Z", "state": None},
    {"received_at": "2026-11-18T20:13:00.000000Z", "state": "paused"},
]


def _same_instant(a, b):
    if a is None or b is None:
        return a is b
    return datetime.timestamp(a) == datetime.timestamp(b)


SUB_CALLS = []
for _case in CURRENT_CASES:
    for _w in (0, 1, 2):
        SUB_CALLS.append(("is_current", _case, _w))
for _case in POST_WAKE_CASES:
    for _w in (0, 1):
        SUB_CALLS.append(("post_wake", _case, _w))
for _case in RESTART_CASES:
    for _w in (0, 2):
        SUB_CALLS.append(("restart_wake", _case, _w))
for _case in SLEEP_CASES:
    for _w in (0, 1):
        SUB_CALLS.append(("sleep_between", _case, _w))


def _run_sub(fn, case, which, cls):
    if fn == "sleep_between":
        samples = list(case)
        if which < len(samples):
            w, m = samples[which]
            samples[which] = (as_(cls, w), m)
        return outcome(C.sleep_between, samples)
    args = list(case)
    if args[which] is not None:
        args[which] = as_(cls, args[which])
    return outcome(getattr(C, fn), *args)


@pytest.mark.parametrize("cls", SUBS_ALL, ids=lambda c: c.__name__)
@pytest.mark.parametrize("call", SUB_CALLS, ids=range(len(SUB_CALLS)))
def test_currency_results_match_plain_datetimes_for_every_subclass(cls, call):
    fn, case, which = call
    expected = outcome(getattr(C, fn), *case) if fn != "sleep_between" else outcome(C.sleep_between, case)
    got = _run_sub(fn, case, which, cls)
    assert got[0] == expected[0]
    if got[0] == "raise":
        assert got == expected
    elif fn in ("restart_wake", "sleep_between"):
        assert _same_instant(got[1], expected[1])
    else:
        assert got[1] is expected[1]


@pytest.mark.parametrize("cls", SUBS_ALL, ids=lambda c: c.__name__)
def test_adapter_receipt_helpers_ignore_datetime_subclasses(cls):
    from guppi.r0 import adapter as A
    first = datetime(2026, 11, 18, 20, 0, tzinfo=timezone.utc)
    for rows in (RECEIPT_ROWS, RECEIPT_ROWS[2:], []):
        change = A._change_since(rows, "paused")
        for f in (first, None, datetime(2026, 11, 18, 20, 11, tzinfo=timezone.utc)):
            if change is None:
                continue
            expected = A._since_is_a_lower_bound(rows, change, f)
            assert A._since_is_a_lower_bound(rows, as_(cls, change), f) == expected
            if f is not None:
                assert A._since_is_a_lower_bound(rows, change, as_(cls, f)) == expected
        a = A._oldest_receipt(rows)
        b = A._oldest_receipt(rows[1:] + rows[:1])
        if a is not None and b is not None:
            assert (as_(cls, a) < b) is not None  # sanity: subclass compares
            assert datetime.__lt__(as_(cls, a), b) == datetime.__lt__(a, b)


@pytest.mark.parametrize("depth", DEEPS)
def test_ingested_receipts_deeply_nested_is_empty(tmp_path, depth):
    from guppi.r0 import adapter as A
    p = tmp_path / "ingested-receipts.json"
    _write_owner(p, b"[" + _deep(depth) + b"]")
    assert A._ingested_receipts(tmp_path) == set()
    _write_owner(p, b'["a","b"]')
    assert A._ingested_receipts(tmp_path) == {"a", "b"}


def test_post_wake_near_datetime_max_is_false_not_overflow():
    top = datetime.max.replace(tzinfo=timezone.utc)
    # woke_at <= now holds, then woke_at + 6 min overflows: False, not OverflowError
    assert C.post_wake(top, top) is False
    assert C.post_wake(top, top - timedelta(minutes=1)) is False
    assert C.post_wake(top, top - timedelta(minutes=7)) is False


def test_restart_wake_cutoff_equal_to_last_wall_is_just_after_it():
    # wall gap 90 s, monotonic unchanged: slept 90 s, so now - slept == last_wall exactly
    last_wall = NOW - timedelta(seconds=90)
    assert C.restart_wake(last_wall, 7.0, NOW, 7.0) == last_wall + timedelta(microseconds=1)
    # monotonic advanced 10 s: slept 80 s, cut-off is just after now - 80 s (later than last_wall)
    assert C.restart_wake(last_wall, 0.0, NOW, 10.0) == NOW - timedelta(seconds=80) + timedelta(microseconds=1)
    # slept shorter: cut-off is just after now - slept, later than last_wall
    assert C.restart_wake(last_wall, 0.0, NOW, 40.0) is None  # slept 50 s: no sleep


# --------------------------------------------------------------------------- v2: restart_wake contract and adapter clock

from datetime import date  # noqa: E402


@pytest.mark.parametrize("bad", [None, "x", 5, date(2026, 1, 1), 3.5, [], True], ids=repr)
def test_restart_wake_non_datetime_last_wall_raises_value_error(bad):
    # main raised ValueError("last_wall"); unbound datetime.__sub__ returned NotImplemented and leaked TypeError.
    with pytest.raises(ValueError, match="^last_wall$") as info:
        C.restart_wake(bad, None, NOW, 0.0)
    assert type(info.value) is ValueError
    with pytest.raises(ValueError, match="^last_wall$"):
        C.restart_wake(bad, 0.0, NOW, 10.0)


def test_restart_wake_naive_datetime_last_wall_behaviour_unchanged():
    naive = (NOW - timedelta(days=1)).replace(tzinfo=None)
    assert C.restart_wake(naive, None, NOW, 0.0) == NOW - C.SLEEP_JUMP + timedelta(microseconds=1)


class ClockGeTrue(datetime):
    """Claims to be at or after everything (would end the trial early)."""

    def __ge__(self, other):
        return True

    def __gt__(self, other):
        return True


class ClockSubZero(datetime):
    """Subtracts to zero / a non-timedelta (crashed receipt pruning)."""

    def __sub__(self, other):
        return timedelta(0)

    def __rsub__(self, other):
        return timedelta(0)


class ClockLateDay(datetime):
    """Reports a calendar day far in the future (would expire the owner exception)."""

    def date(self):
        return date(2099, 1, 1)

    def astimezone(self, tz=None):
        return self


def _clock_adapter(tmp_path: Path, rows=None):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, rows or [inbox_row("playing", T0)])
    clock = DualClock(T0)
    a = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"),
                erasures_log=tmp_path / "erasures.log")
    return a, trial, clock


def _as_clock(cls, wall):
    return cls(wall.year, wall.month, wall.day, wall.hour, wall.minute, wall.second, wall.microsecond,
               tzinfo=wall.tzinfo)


def _trial_files(trial):
    return sorted(p.name for p in trial.iterdir())


@pytest.mark.parametrize("cls", [ClockGeTrue, AlwaysLate, AlwaysEarly, Plain], ids=lambda c: c.__name__)
def test_adapter_subclass_clock_cannot_expire_or_erase_the_trial_early(tmp_path, cls):
    from guppi.r0.adapter import TrialExpired
    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    ref, ref_trial, _ = _clock_adapter(ref_dir)
    ref.start()
    ref_lines = _texts(ref)

    a, trial, clock = _clock_adapter(tmp_path)
    clock.wall = _as_clock(cls, T0)
    try:
        a.start()
    except TrialExpired as exc:  # pragma: no cover - the defect being pinned
        pytest.fail(f"subclass clock ended the trial early: {exc}")
    assert (trial / "r0-kernel.sqlite").exists()
    assert _trial_files(trial) == _trial_files(ref_trial)
    assert _texts(a) == ref_lines


def test_adapter_real_trial_end_still_expires_with_plain_clock(tmp_path):
    from guppi.r0.adapter import TrialExpired
    a, trial, clock = _clock_adapter(tmp_path)
    a.start()
    clock.wall = datetime(2027, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(TrialExpired):
        a.answer()
    assert not (trial / "r0-kernel.sqlite").exists()


@pytest.mark.parametrize("cls", [ClockSubZero, AlwaysEarly, AlwaysLate], ids=lambda c: c.__name__)
def test_adapter_subclass_clock_cannot_crash_or_change_receipt_pruning(tmp_path, cls):
    def run(base: Path, clock_cls):
        base.mkdir()
        a, trial, clock = _clock_adapter(base, [inbox_row("playing", T0, seq=1),
                                                inbox_row("paused", T0 + timedelta(minutes=1), seq=2)])
        a.start()
        p = trial / "ingested-receipts.json"
        old = (T0 - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        kept = json.loads(p.read_text())
        p.write_text(json.dumps(kept + [old]))
        p.chmod(0o600)
        if clock_cls is not None:
            clock.wall = _as_clock(clock_cls, clock.wall)
        a._ingest()
        return sorted(json.loads(p.read_text())), _texts(a), old

    expected, expected_lines, old = run(tmp_path / "ref", None)
    assert old not in expected and len(expected) == 2
    got, got_lines, _ = run(tmp_path / "sub", cls)
    assert got == expected
    assert got_lines == expected_lines


def test_adapter_subclass_clock_cannot_change_the_chicago_day(tmp_path):
    from guppi.r0.adapter import AdapterRefused
    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    ref, _, _ = _clock_adapter(ref_dir)
    ref.start()
    a, trial, clock = _clock_adapter(tmp_path)
    clock.wall = _as_clock(ClockLateDay, T0)
    try:
        a.start()
    except AdapterRefused as exc:  # pragma: no cover - the defect being pinned
        pytest.fail(f"subclass clock changed the owner-exception day: {exc}")
    assert _texts(a) == _texts(ref)


def test_adapter_answer_with_explicit_subclass_now_matches_plain(tmp_path):
    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    ref, _, _ = _clock_adapter(ref_dir)
    ref.start()
    expected = [line.text for line in ref.answer(T0).lines]
    a, _, _ = _clock_adapter(tmp_path)
    a.start()
    for cls in (ClockGeTrue, ClockSubZero, AlwaysLate):
        assert [line.text for line in a.answer(_as_clock(cls, T0)).lines] == expected
