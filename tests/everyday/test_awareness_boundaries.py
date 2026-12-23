"""Wave 21 (offline): boundary hardening of the awareness modules.  Synthetic data only; no network, no devices.

Each test pins one caller-input boundary that failed open on main 325fd55:

1. ``snapshot.validate`` read a caller-built tree through overridable methods (``dict.get``, ``len``, ``str`` methods), so a
   ``dict`` / ``list`` / ``str`` subclass could present a snapshot that is not marked synthetic, too large, of an unknown format, or
   without a snapshot id.
2. ``household.check_layout`` read the layout through ``rooms.items()`` and checked room labels with ``str.strip`` / ``len``, so a
   ``dict`` subclass could hide malformed entries and a ``str`` subclass could pass a blank or over-long room label.
3. ``answers.changes`` looked the room up with ``room in layout.values()``, so a ``str`` subclass whose ``__eq__`` returns True named
   a room that is not in the reviewed layout.
4. Time comparisons (``household.upto``, ``answers.changes`` since/now, ``replay`` backwards receipts, ``snapshot`` captured after
   receipt) used the operands' own comparison methods, so a ``datetime`` subclass could skip the cut, the since-after-now refusal,
   the BACKWARDS refusal, or the CAPTURED_AFTER_RECEIPT flag.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "device_intelligence"))

import di2_world as d  # noqa: E402
import m1_world as w  # noqa: E402
from m1_scenes import routes  # noqa: E402

from guppi.awareness import answers as an  # noqa: E402
from guppi.awareness import household as hh  # noqa: E402
from guppi.awareness import replay as rp  # noqa: E402
from guppi.awareness import snapshot as sn  # noqa: E402

UTC = timezone.utc


class EvilStr(str):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    def __hash__(self):
        return hash(str(self))


class BlankStr(str):
    def strip(self, *args):
        return "x"


class ShortLenStr(str):
    def __len__(self):
        return 1


class FlatDT(datetime):
    """A datetime subclass whose own comparisons claim it is never before or after anything."""

    def __gt__(self, other):
        return False

    def __lt__(self, other):
        return False

    def __ge__(self, other):
        return True

    def __le__(self, other):
        return True


def flat(t: datetime) -> FlatDT:
    return FlatDT(t.year, t.month, t.day, t.hour, t.minute, t.second, t.microsecond, tzinfo=t.tzinfo)


def tree(**changes) -> dict:
    t = json.loads(d.snap(d.fresh_all(d.at(0))))
    t.update(changes)
    return t


def refused(fn) -> str | None:
    try:
        fn()
    except sn.SnapshotRefused as e:
        return e.code
    return None


_n = iter(range(10_000))


def scene(tmp_path, schedule=None):
    if schedule is None:
        schedule = [(d.at(0), d.snap(d.fresh_all(d.at(0)))), (d.at(60), d.snap(d.fresh_all(d.at(60), media="paused"), sid="s2"))]
    return d.scene(tmp_path / f"w{next(_n)}", schedule)


def world(tmp_path):
    p = tmp_path / f"r{next(_n)}"
    p.mkdir(parents=True, exist_ok=True)
    return w.build(p / "k.db", d.manifest())


# --------------------------------------------------------------------------- 1. snapshot.validate subclass spoofing


def test_snapshot_plain_refusals_hold_on_plain_trees():
    assert refused(lambda: sn.validate(tree(synthetic=False))) == "snapshot:NOT_MARKED_SYNTHETIC"
    assert refused(lambda: sn.validate(tree(format="other"))) == "snapshot:FORMAT_UNKNOWN"
    assert refused(lambda: sn.validate(tree(snapshot_id=""))) == "snapshot:MISSING_FIELD"
    assert refused(lambda: sn.validate(tree(discovered=[{}] * 2001))) == "snapshot:TOO_LARGE"
    assert refused(lambda: sn.validate(tree(_note="a" * 300))) == "snapshot:TOO_LARGE"


def test_snapshot_dict_subclass_get_cannot_mark_a_non_synthetic_tree_synthetic():
    class GetLies(dict):
        def get(self, key, default=None):
            if key == "synthetic":
                return True
            return dict.get(self, key, default)

    assert refused(lambda: sn.validate(GetLies(tree(synthetic=False)))) == "snapshot:NOT_MARKED_SYNTHETIC"


def test_snapshot_dict_subclass_get_cannot_hide_an_unknown_format():
    class GetLies(dict):
        def get(self, key, default=None):
            if key == "format":
                return sn.FORMAT
            return dict.get(self, key, default)

    assert refused(lambda: sn.validate(GetLies(tree(format="other")))) == "snapshot:FORMAT_UNKNOWN"


def test_snapshot_list_subclass_len_cannot_hide_too_many_entries():
    class LenLies(list):
        def __len__(self):
            return 0

    assert refused(lambda: sn.validate(tree(discovered=LenLies([{}] * 2001)))) == "snapshot:TOO_LARGE"


def test_snapshot_str_subclass_len_cannot_hide_over_long_text():
    assert refused(lambda: sn.validate(tree(_note=ShortLenStr("a" * 300)))) == "snapshot:TOO_LARGE"


def test_snapshot_str_subclass_eq_cannot_pass_an_unknown_format():
    assert refused(lambda: sn.validate(tree(format=EvilStr("other")))) == "snapshot:FORMAT_UNKNOWN"


def test_snapshot_str_subclass_bool_cannot_pass_an_empty_snapshot_id():
    class TrueStr(str):
        def __bool__(self):
            return True

    assert refused(lambda: sn.validate(tree(snapshot_id=TrueStr("")))) == "snapshot:MISSING_FIELD"


def test_snapshot_list_subclass_iter_cannot_hide_a_malformed_assumed_state():
    class IterHides(list):
        def __iter__(self):
            return iter(())

    bad = [{"entity_id": "light.lamp_c", "state": "on", "attributes": {"assumed_state": "yes"}}]
    plain = sn.validate(tree(states=bad))
    hidden = sn.validate(tree(states=IterHides(bad)))
    assert plain.counts.get("states:ASSUMED_STATE_MALFORMED") == 1 and "light.lamp_c" in plain.dropped
    assert hidden.counts == plain.counts and hidden.dropped == plain.dropped


def test_snapshot_valid_caller_tree_is_unchanged_and_not_mutated():
    t = tree()
    before = json.dumps(t, sort_keys=True)
    s = sn.validate(t, received_at=d.at(0))
    assert json.dumps(t, sort_keys=True) == before
    assert s.snapshot_id == "s" and len(s.devices) == 6 and len(s.states) == 7 and s.flags == frozenset()


def test_snapshot_shared_subtrees_in_a_caller_tree_stay_accepted():
    shared = {"note": "x"}
    s = sn.validate(tree(owner_records=[shared, dict(shared)]))
    assert len(s.owner_records) == 2


# --------------------------------------------------------------------------- 2. household.check_layout


def test_layout_dict_subclass_items_cannot_hide_malformed_entries(tmp_path):
    s = scene(tmp_path)

    class ItemsHide(dict):
        def items(self):
            return [("tv_a", "living room")]

    bad = ItemsHide(dict(d.layout(), bogus=123))
    with pytest.raises(ValueError, match=hh.LAYOUT_INVALID):
        hh.check_layout(s, bad)
    with pytest.raises(ValueError, match=hh.LAYOUT_INVALID):
        hh.registry(s, ItemsHide(dict(d.layout(), tv_a="   ")))


def test_layout_plain_refusals_hold(tmp_path):
    s = scene(tmp_path)
    for rooms in ([], {"nope": "x"}, {"tv_a": "   "}, {"tv_a": "a" * 65}, {"tv_a": 5}, {5: "x"}):
        with pytest.raises(ValueError, match=hh.LAYOUT_INVALID):
            hh.check_layout(s, rooms)


def test_layout_str_subclass_strip_cannot_pass_a_blank_room(tmp_path):
    s = scene(tmp_path)
    with pytest.raises(ValueError, match=hh.LAYOUT_INVALID):
        hh.check_layout(s, {"tv_a": BlankStr("   ")})


def test_layout_str_subclass_len_cannot_pass_an_over_long_room(tmp_path):
    s = scene(tmp_path)
    with pytest.raises(ValueError, match=hh.LAYOUT_INVALID):
        hh.check_layout(s, {"tv_a": ShortLenStr("a" * 100)})


def test_layout_valid_layout_is_returned_as_a_plain_equal_dict(tmp_path):
    import collections
    s = scene(tmp_path)
    for rooms in (d.layout(), collections.OrderedDict(d.layout())):
        out = hh.check_layout(s, rooms)
        assert type(out) is dict and out == d.layout()


# --------------------------------------------------------------------------- 3. answers.changes room lookup


def test_changes_str_subclass_room_cannot_name_an_unlisted_room(tmp_path):
    s = scene(tmp_path)
    with pytest.raises(ValueError, match="household:ROOM_UNKNOWN"):
        an.changes(s, d.layout(), "attic", since=d.at(0), now=d.at(120))
    with pytest.raises(ValueError, match="household:ROOM_UNKNOWN"):
        an.changes(s, d.layout(), EvilStr("attic"), since=d.at(0), now=d.at(120))


def test_changes_listed_room_still_answers_for_plain_and_subclass_str(tmp_path):
    class PlainSub(str):
        pass

    s = scene(tmp_path)
    a = an.changes(s, d.layout(), "living room", since=d.at(0), now=d.at(120))
    b = an.changes(s, d.layout(), PlainSub("living room"), since=d.at(0), now=d.at(120))
    assert a.short.text == b.short.text and a.short.text.startswith('Reported changes in "living room"')


# --------------------------------------------------------------------------- 4. datetime subclass comparisons


def test_upto_datetime_subclass_cannot_skip_the_cut_at_now(tmp_path):
    s = scene(tmp_path)
    assert len(hh.upto(s, d.at(30)).steps) == 1
    assert len(hh.upto(s, flat(d.at(30))).steps) == 1
    with pytest.raises(ValueError, match=hh.NOW_BEFORE_FIRST):
        hh.upto(s, d.at(-60))
    with pytest.raises(ValueError, match=hh.NOW_BEFORE_FIRST):
        hh.upto(s, flat(d.at(-60)))


def test_changes_datetime_subclass_since_after_now_is_refused(tmp_path):
    s = scene(tmp_path)
    with pytest.raises(ValueError, match="since must not be after now"):
        an.changes(s, d.layout(), "living room", since=d.at(300), now=d.at(120))
    with pytest.raises(ValueError, match="since must not be after now"):
        an.changes(s, d.layout(), "living room", since=flat(d.at(300)), now=d.at(120))
    with pytest.raises(ValueError, match="since must not be after now"):
        an.changes(s, d.layout(), "living room", since=d.at(300), now=flat(d.at(120)))


def test_replay_datetime_subclass_cannot_skip_the_backwards_refusal(tmp_path):
    wd = world(tmp_path)
    steps = rp.replay(wd.kernel, wd.clock.at, [(d.at(60), d.snap(d.fresh_all(d.at(60)))),
                                              (flat(d.at(0)), d.snap(d.fresh_all(d.at(0)), sid="s2"))], routes(wd))
    assert steps[1].refused == rp.BACKWARDS and steps[1].ingested == ()


def test_replay_plain_backwards_and_forward_receipts_unchanged(tmp_path):
    wd = world(tmp_path)
    steps = rp.replay(wd.kernel, wd.clock.at, [(d.at(60), d.snap(d.fresh_all(d.at(60)))),
                                              (d.at(0), d.snap(d.fresh_all(d.at(0)), sid="s2")),
                                              (d.at(90), d.snap(d.fresh_all(d.at(90)), sid="s3"))], routes(wd))
    assert [s.refused for s in steps] == [None, rp.BACKWARDS, None]


def test_snapshot_datetime_subclass_received_at_keeps_captured_after_receipt_flag():
    late = tree(captured_at=d.at(600).isoformat())
    assert sn.validate(late, received_at=d.at(0)).flags == frozenset({"snapshot:CAPTURED_AFTER_RECEIPT"})
    assert sn.validate(late, received_at=flat(d.at(0))).flags == frozenset({"snapshot:CAPTURED_AFTER_RECEIPT"})
    assert sn.validate(late, received_at=flat(d.at(900))).flags == frozenset()


def test_other_timezones_compare_by_instant(tmp_path):
    s = scene(tmp_path)
    chicago = timezone(timedelta(hours=-6))
    assert len(hh.upto(s, d.at(30).astimezone(chicago)).steps) == 1
    assert len(hh.upto(s, flat(d.at(30)).astimezone(chicago)).steps) == 1
