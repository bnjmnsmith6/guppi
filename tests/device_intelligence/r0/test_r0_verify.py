"""R0-PR1: the receiver-side verifier as pure functions (spec section 3.3; tests R0-TV-5, 6, 7, 8, 9, 13, 28 and the verification
order).  Written before `guppi.r0.verify`."""
from __future__ import annotations

import ast
import hashlib
import hmac
import json
from datetime import timedelta

import pytest

from r0_helpers import ENTITY, GOLDEN, REPO, THROWAWAY_KEY, parse_utc

from guppi.r0 import verify as V

T0 = parse_utc("2026-11-18T19:30:00.000000Z")
CFG = V.Config(entity_id=ENTITY, key=THROWAWAY_KEY)
FIELDS = {"format": "guppi.ha-tv-push/2", "entity_id": ENTITY, "state": "playing", "kind": "change", "epoch": "0123456789abcdef",
          "seq": 1, "sent_at": "2026-11-18T19:29:59.000000Z"}


def canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sign(raw: bytes, key: bytes = THROWAWAY_KEY) -> list[str]:
    return ["v1=" + hmac.new(key, raw, hashlib.sha256).hexdigest()]


def body(**over) -> bytes:
    d = dict(FIELDS)
    for k, v in over.items():
        if v is ...:
            d.pop(k)
        else:
            d[k] = v
    return canon(d)


def check(raw, headers=None, *, state=None, at=T0, cfg=CFG, requests_last_minute=0, **kw):
    return V.verify(raw, sign(raw) if headers is None else headers, cfg=cfg, received_at=at,
                    state=V.ReplayState() if state is None else state, requests_last_minute=requests_last_minute, **kw)


def test_valid_push_accepted():
    v = check(body())
    assert v.accepted and v.reason is None
    r = v.reading
    assert (r.entity_id, r.state, r.kind, r.epoch, r.seq, r.received_at, r.flags) == (ENTITY, "playing", "change", "0123456789abcdef", 1, T0, ())
    assert r.sent_at == parse_utc(FIELDS["sent_at"])


def test_golden_sender_body_verifies():
    raw = GOLDEN["body"].encode()
    v = V.verify(raw, [GOLDEN["signature_header"]], cfg=CFG, received_at=parse_utc(GOLDEN["now_utc"]), state=V.ReplayState(),
                 requests_last_minute=0)
    assert v.accepted and v.reading.seq == 42


# ---- R0-TV-5 ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("entity", ["media_player.other_tv", "media_player.example_tv2", "MEDIA_PLAYER.EXAMPLE_TV", "light.example_tv",
                                    "media_player.example_tv ", ""])
def test_r0_tv_5_other_entity_dropped(entity):
    v = check(body(entity_id=entity))
    assert (v.accepted, v.reason, v.reading) == (False, "ENTITY_NOT_ALLOWED", None)


# ---- R0-TV-6 ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("over", [dict(attributes={}), dict(last_updated="2026-11-18T19:29:59Z"), dict(last_changed="x"),
                                  dict(media_title="x"), dict(state=...), dict(seq=...), dict(epoch=...), dict(sent_at=...),
                                  dict(kind=...), dict(format=...), dict(entity_id=...)], ids=str)
def test_r0_tv_6_extra_or_missing_key(over):
    v = check(body(**over))
    assert (v.accepted, v.reason) == (False, "KEYS")


@pytest.mark.parametrize("raw", [b"[]", b"1", b'"x"', b"null"])
def test_r0_tv_6_non_object_is_keys(raw):
    assert check(raw).reason == "KEYS"


def test_wrong_format_version():
    assert check(body(format="guppi.ha-tv-push/1")).reason == "FORMAT"


# ---- R0-TV-7 ----------------------------------------------------------------------------------------------------------------

def test_r0_tv_7_signature_header_cases():
    raw = body()
    good = sign(raw)[0]
    other_key = sign(raw, b"\x02" * 32)[0]
    over_other_bytes = sign(body(state="paused"))[0]
    assert check(raw, []).reason == "SIG_HEADER"
    assert check(raw, [good, good]).reason == "SIG_HEADER"                   # two headers, even identical
    assert check(raw, [good.upper().replace("V1=", "v1=")]).reason == "SIG_HEADER"   # uppercase hex
    assert check(raw, ["v2=" + good[3:]]).reason == "SIG_HEADER"             # wrong version
    assert check(raw, [good[:-1]]).reason == "SIG_HEADER"                    # 63 hex
    assert check(raw, [good + "0"]).reason == "SIG_HEADER"
    assert check(raw, [" " + good]).reason == "SIG_HEADER"
    assert check(raw, [good + "\n"]).reason == "SIG_HEADER"
    assert check(raw, ["sha256=" + good[3:]]).reason == "SIG_HEADER"
    assert check(raw, [other_key]).reason == "BAD_SIG"
    assert check(raw, [over_other_bytes]).reason == "BAD_SIG"
    assert check(raw + b" ", [good]).reason == "BAD_SIG"                     # same JSON meaning, other bytes


def test_r0_tv_7_compare_is_constant_time(monkeypatch):
    seen = []
    monkeypatch.setattr(V, "_compare", lambda a, b: seen.append((a, b)) or hmac.compare_digest(a, b))
    raw = body()
    assert check(raw).accepted
    assert len(seen) == 1 and seen[0][0] == seen[0][1] == sign(raw)[0][3:]


def test_r0_tv_7_signature_checked_before_any_parse(monkeypatch):
    """Spec 3.3 step 5: nothing is parsed before the signature check."""
    parsed = []
    real = json.loads
    monkeypatch.setattr(V.json, "loads", lambda *a, **k: parsed.append(1) or real(*a, **k))
    assert check(b"{not json", ["v1=" + "0" * 64]).reason == "BAD_SIG"
    assert check(body(), ["v1=" + "0" * 64]).reason == "BAD_SIG"
    assert parsed == []


# ---- R0-TV-8 ----------------------------------------------------------------------------------------------------------------

def test_r0_tv_8_replay_and_sequence():
    s0 = V.ReplayState()
    a = check(body(seq=5), state=s0)
    assert a.accepted
    s1 = a.state
    assert check(body(seq=5), state=s1).reason == "REPLAY"                                     # same body
    assert check(body(seq=5, kind="heartbeat"), state=s1).reason == "REPLAY"                   # same seq, other body
    assert check(body(seq=4, sent_at="2026-11-18T19:29:59.500000Z"), state=s1).reason == "REPLAY"
    b = check(body(seq=6), state=s1)
    assert b.accepted and b.reading.flags == ()


def test_r0_tv_8_new_epoch_once_then_refused():
    s1 = check(body(seq=9)).state
    r = check(body(epoch="fedcba9876543210", seq=1), state=s1)
    assert r.accepted and r.reading.flags == ("SEQ_RESET",)
    again = check(body(epoch="1111111111111111", seq=1), state=r.state)
    assert (again.accepted, again.reason, again.detail) == (False, "REPLAY_SECOND_EPOCH", "second_epoch")
    assert check(body(epoch="fedcba9876543210", seq=2), state=r.state).accepted     # the new epoch continues normally


def test_r0_tv_8_first_epoch_is_not_a_reset():
    assert check(body(seq=1000)).reading.flags == ()


def test_r0_tv_8_identical_body_replay_window_is_48h():
    raw = body(seq=3)
    s = check(raw).state
    # a new receiver run would accept seq 3 again from a fresh state only; within one state the hash bars it for 48 h
    s_epochless = V.ReplayState(epoch=None, seq=None, seen=s.seen, resets=0)
    assert check(raw, state=s_epochless, at=T0 + timedelta(hours=47)).reason == "REPLAY"
    late = check(raw, state=s_epochless, at=T0 + timedelta(hours=48, seconds=1))
    assert late.reason == "CLOCK_SKEW"          # hash forgotten after 48 h; a body that old is past the skew window either way,
    #                                             and a future-dated body is refused at most 10 min ahead (must-fix 5)
    pruned = check(body(seq=4, sent_at="2026-11-20T19:30:00.000000Z"), state=s,
                   at=parse_utc("2026-11-20T19:30:01.000000Z")).state
    assert all(h != V.body_digest(THROWAWAY_KEY, raw) for h, _ in pruned.seen)


def test_r0_tv_8_hash_bars_replay_even_without_seq_state():
    raw = body(seq=3)
    s = check(raw).state
    blank = V.ReplayState(epoch=None, seq=None, seen=s.seen, resets=0)
    assert check(raw, state=blank, at=T0 + timedelta(seconds=30)).reason == "REPLAY"


def test_dropped_bodies_do_not_advance_state():
    s1 = check(body(seq=5)).state
    for raw, hdr in [(body(seq=6, entity_id="media_player.x"), None), (body(seq=6), ["v1=" + "0" * 64]),
                     (body(seq=6, sent_at="2026-11-18T19:00:00.000000Z"), None)]:
        assert check(raw, hdr, state=s1).state == s1


# ---- R0-TV-9 ----------------------------------------------------------------------------------------------------------------

def test_r0_tv_9_clock():
    old = check(body(sent_at="2026-11-18T19:19:59.999999Z"))
    assert (old.accepted, old.reason) == (False, "CLOCK_SKEW")
    edge = check(body(sent_at="2026-11-18T19:20:00.000000Z"))
    assert edge.accepted                                                      # exactly 10 min is still in
    ahead = check(body(sent_at="2026-11-18T19:32:00.000000Z"))
    assert ahead.accepted and ahead.reading.flags == ("CLOCK_AHEAD",) and ahead.reading.received_at == T0
    near = check(body(sent_at="2026-11-18T19:31:00.000000Z"))
    assert near.accepted and near.reading.flags == ()                         # exactly 60 s ahead is not flagged


def test_flags_combine_in_a_fixed_order():
    s1 = check(body(seq=9)).state
    r = check(body(epoch="fedcba9876543210", seq=1, sent_at="2026-11-18T19:35:00.000000Z"), state=s1)
    assert r.reading.flags == ("SEQ_RESET", "CLOCK_AHEAD")


def test_windows_are_parameters():
    cfg = V.Config(entity_id=ENTITY, key=THROWAWAY_KEY, skew_past=timedelta(minutes=1))
    assert check(body(sent_at="2026-11-18T19:28:00.000000Z"), cfg=cfg).reason == "CLOCK_SKEW"


# ---- R0-TV-13 ---------------------------------------------------------------------------------------------------------------

def test_r0_tv_13_too_large_rate_and_not_json():
    big = body(state="p" * 2000)
    assert check(big).reason == "TOO_LARGE"
    assert check(b"x" * 1025, ["v1=" + "0" * 64]).reason == "TOO_LARGE"
    assert check(b"x" * 1024, ["v1=" + "0" * 64]).reason == "BAD_SIG"
    assert check(body(), requests_last_minute=30).reason == "RATE"
    assert check(body(), requests_last_minute=29).accepted
    assert check(b"{not json").reason == "NOT_JSON"


def test_r0_tv_13_rate_is_checked_before_hmac(monkeypatch):
    monkeypatch.setattr(V.hmac, "new", lambda *a, **k: pytest.fail("HMAC computed for a rate-limited request"))
    assert check(body(), ["v1=" + "0" * 64], requests_last_minute=30).reason == "RATE"
    assert check(b"x" * 2000, ["v1=" + "0" * 64]).reason == "TOO_LARGE"
    assert check(body(), ["bad"]).reason == "SIG_HEADER"


def test_rate_counter_helper():
    times = [T0 - timedelta(seconds=s) for s in (1, 30, 59.999, 60, 61, 120)]
    assert V.requests_in_last_minute(times, T0) == 3


# ---- R0-TV-28 ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("raw", [
    b'{"entity_id":"media_player.example_tv","entity_id":"media_player.other","epoch":"0123456789abcdef","format":"guppi.ha-tv-push/2",'
    b'"kind":"change","sent_at":"2026-11-18T19:29:59.000000Z","seq":1,"state":"playing"}',
    b'{"entity_id":"media_player.example_tv","epoch":"0123456789abcdef","format":"guppi.ha-tv-push/2","kind":"change",'
    b'"sent_at":"2026-11-18T19:29:59.000000Z","seq":1,"state":"off","state":"playing"}',
    b'{"entity_id":"media_player.example_tv","epoch":"0123456789abcdef","format":"guppi.ha-tv-push/2","kind":"change",'
    b'"sent_at":"2026-11-18T19:29:59.000000Z","seq":NaN,"state":"playing"}',
    b'{"entity_id":"media_player.example_tv","epoch":"0123456789abcdef","format":"guppi.ha-tv-push/2","kind":"change",'
    b'"sent_at":"2026-11-18T19:29:59.000000Z","seq":Infinity,"state":"playing"}',
    b"\xef\xbb\xbf" + b'{"a":1}', b'{"a":"\xff"}', b"",
], ids=["dup-entity", "dup-state", "nan", "infinity", "bom", "bad-utf8", "empty"])
def test_r0_tv_28_strict_json(raw):
    assert check(raw).reason == "NOT_JSON"


@pytest.mark.parametrize("seq", [True, False, 1.0, "1", None, -1, 2 ** 53, [1], {"n": 1}])
def test_r0_tv_28_seq_strict_int(seq):
    assert check(body(seq=seq)).reason == "TYPES"


def test_r0_tv_28_seq_bounds_accepted():
    assert check(body(seq=0)).accepted and check(body(seq=2 ** 53 - 1)).accepted


@pytest.mark.parametrize("over", [dict(epoch="0123456789ABCDEF"), dict(epoch="0123456789abcde"), dict(epoch=12), dict(kind="toggle"),
                                  dict(kind=1), dict(sent_at="2026-11-18T19:29:59Z"), dict(sent_at="2026-11-18 19:29:59.000000Z"),
                                  dict(sent_at="2026-11-18T19:29:59.000000+00:00"), dict(sent_at="2026-13-18T19:29:59.000000Z"),
                                  dict(sent_at=0), dict(state=1), dict(state=None), dict(entity_id=None), dict(format=2)], ids=str)
def test_other_types(over):
    expected = "FORMAT" if "format" in over else "TYPES"
    assert check(body(**over)).reason == expected


# ---- states (spec 1.1 and 3.3 step 9) ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("state,stored,availability", [
    ("playing", "playing", None), ("paused", "paused", None), ("idle", "idle", None), ("buffering", "buffering", None),
    ("off", "other", None), ("standby", "other", None), ("on", "other", None), ("some_new_state", "other", None),
    ("unavailable", None, "unavailable"), ("unknown", None, "unknown"),
])
def test_state_storage(state, stored, availability):
    r = check(body(state=state)).reading
    assert (r.state, r.availability, r.raw_other) == (stored, availability, None)


def test_raw_other_only_on_owner_opt_in():
    cfg = V.Config(entity_id=ENTITY, key=THROWAWAY_KEY, store_raw_other=True)
    assert check(body(state="standby"), cfg=cfg).reading.raw_other == "standby"
    assert check(body(state="playing"), cfg=cfg).reading.raw_other is None


@pytest.mark.parametrize("state", ["Playing", "play ing", "", "a" * 33, "x-y", "pläying"])
def test_state_shape(state):
    assert check(body(state=state)).reason == "STATE_SHAPE"


# ---- verification order (spec 3.3) ------------------------------------------------------------------------------------------

def test_order_killed_first():
    assert check(b"x" * 5000, [], killed=True, requests_last_minute=999).reason == "KILLED"


def test_order_full_chain():
    """Each body fails two checks; the earlier one in the spec's order must win."""
    bad_sig = ["v1=" + "0" * 64]
    assert check(b"x" * 5000, [], requests_last_minute=99).reason == "RATE"
    assert check(b"x" * 5000, []).reason == "TOO_LARGE"
    assert check(b"{", []).reason == "SIG_HEADER"
    assert check(b"{", bad_sig).reason == "BAD_SIG"
    assert check(b'{"a":1,"a":2}').reason == "NOT_JSON"
    assert check(body(format="x", extra=1)).reason == "KEYS"
    assert check(body(format="x", seq=True)).reason == "FORMAT"
    assert check(body(seq=True, entity_id="media_player.x")).reason == "TYPES"
    assert check(body(entity_id="media_player.x", state="BAD")).reason == "ENTITY_NOT_ALLOWED"
    s = check(body(seq=5)).state
    assert check(body(seq=5, state="BAD"), state=s).reason == "STATE_SHAPE"
    assert check(body(seq=5, sent_at="2026-11-18T19:00:00.000000Z"), state=s).reason == "REPLAY"


def test_config_hides_the_key():
    assert THROWAWAY_KEY.hex() not in repr(CFG) and repr(THROWAWAY_KEY) not in repr(CFG)


@pytest.mark.parametrize("kw", [dict(key=b""), dict(key=b"\x00" * 31), dict(key="text"), dict(entity_id="light.x"),
                                dict(entity_id="media_player.Bad"), dict(entity_id=["media_player.a"])], ids=str)
def test_config_refuses_bad_values(kw):
    args = dict(entity_id=ENTITY, key=THROWAWAY_KEY) | kw
    with pytest.raises(ValueError):
        V.Config(**args)


# ---- static -----------------------------------------------------------------------------------------------------------------

def test_verifier_is_pure_and_offline():
    tree = ast.parse((REPO / "src" / "guppi" / "r0" / "verify.py").read_text())
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:                     # the only relative import allowed: the owner-choice defaults
                assert node.module is None and [a.name for a in node.names] == ["defaults"]
            else:
                mods.add(node.module.split(".")[0])
    assert mods <= {"__future__", "dataclasses", "datetime", "hashlib", "hmac", "json", "re", "typing"}, mods
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not calls & {"open", "exec", "eval", "compile", "__import__", "getattr", "setattr", "print"}


# ---- added after the mutation pass (each kills a surviving mutant; disclosed in the PR) -------------------------------------

def test_rate_window_edges():
    assert V.requests_in_last_minute([T0], T0) == 1                             # a request at the same instant counts
    assert V.requests_in_last_minute([T0 + timedelta(hours=1)], T0) == 0       # a future timestamp never counts


def test_sent_at_needs_six_fraction_digits():
    assert check(body(sent_at="2026-11-18T19:29:59.5Z")).reason == "TYPES"


def test_replay_hash_kept_for_exactly_the_window():
    raw = body(seq=3)
    s = check(raw).state
    blank = V.ReplayState(epoch=None, seq=None, seen=s.seen, resets=0)
    assert check(raw, state=blank, at=T0 + timedelta(hours=48)).reason == "REPLAY"


# ---- Bedrock PR1 re-check must-fixes (red first) ----------------------------------------------------------------------------

def test_mf3_compare_is_hmac_compare_digest():
    assert V._compare is hmac.compare_digest


def test_mf4_rate_count_is_required():
    raw = body()
    with pytest.raises(TypeError):
        V.verify(raw, sign(raw), cfg=CFG, received_at=T0, state=V.ReplayState())


def test_mf4_rate_limit_one():
    cfg = V.Config(entity_id=ENTITY, key=THROWAWAY_KEY, rate_per_minute=1)
    assert check(body(), cfg=cfg, requests_last_minute=1).reason == "RATE"
    assert check(body(), cfg=cfg, requests_last_minute=0).accepted


def test_mf4_one_reset_is_counted_once():
    s1 = check(body(seq=9)).state
    assert s1.resets == 0
    r = check(body(epoch="fedcba9876543210", seq=1), state=s1)
    assert r.state.resets == 1


def test_mf4_constants_pinned():
    from guppi.r0 import defaults as D
    assert (D.MAX_BYTES, D.RATE_PER_MINUTE, D.HEARTBEAT_MINUTES, D.STORE_RAW_OTHER) == (1024, 30, 5, False)
    assert (D.SKEW_PAST, D.AHEAD_FLAG, D.AHEAD_MAX, D.REPLAY_WINDOW) == (timedelta(minutes=10), timedelta(seconds=60),
                                                                         timedelta(minutes=10), timedelta(hours=48))
    assert (D.CURRENT_FOR, D.INBOX_RETENTION, D.DB_DELETE_AFTER_TRIAL) == (timedelta(minutes=12), timedelta(hours=48), timedelta(days=7))
    assert V.SEQ_LIMIT == 2 ** 53 and V.FORMAT == "guppi.ha-tv-push/2"
    assert V.KEYS == {"format", "entity_id", "state", "kind", "epoch", "seq", "sent_at"}
    assert V.KINDS == {"change", "heartbeat"} and V.RECORDED == {"playing", "paused", "idle", "buffering"}
    assert V.NO_VALUE == {"unavailable", "unknown"}
    c = V.Config(entity_id=ENTITY, key=THROWAWAY_KEY)
    assert (c.max_bytes, c.rate_per_minute, c.skew_past, c.ahead, c.ahead_max, c.replay_window, c.store_raw_other) == (
        1024, 30, timedelta(minutes=10), timedelta(seconds=60), timedelta(minutes=10), timedelta(hours=48), False)


def test_mf5_future_bound():
    edge = check(body(sent_at="2026-11-18T19:40:00.000000Z"))
    assert edge.accepted and edge.reading.flags == ("CLOCK_AHEAD",)               # exactly 10 min ahead: kept, flagged
    over = check(body(sent_at="2026-11-18T19:40:00.000001Z"))
    assert (over.accepted, over.reason) == (False, "CLOCK_SKEW")
    week = check(body(sent_at="2026-11-25T19:30:00.000000Z"))
    assert week.reason == "CLOCK_SKEW"


def test_mf5_future_dated_body_cannot_replay_after_the_hash_window():
    """Bedrock probe F2: a body dated days ahead used to pass, and replay on fresh state after 48 h."""
    raw = body(sent_at="2026-11-25T19:30:00.000000Z")
    assert check(raw).reason == "CLOCK_SKEW"
    assert check(raw, at=T0 + timedelta(hours=49)).reason == "CLOCK_SKEW"


# ---- mutation pass 2 (module constants) -------------------------------------------------------------------------------------

def test_mut2_reasons_are_the_spec_order_and_drop_refuses_unknown_reasons():
    assert V.REASONS == ("KILLED", "RATE", "TOO_LARGE", "SIG_HEADER", "BAD_SIG", "NOT_JSON", "KEYS", "FORMAT", "TYPES",
                         "ENTITY_NOT_ALLOWED", "STATE_SHAPE", "REPLAY", "REPLAY_SECOND_EPOCH", "CLOCK_SKEW")
    with pytest.raises(ValueError):
        V._drop("NOT_A_REASON", V.ReplayState())


@pytest.mark.parametrize("entity", ["media_player." + "a" * 65, "media_player.a.b", "media_playerxexample_tv"])
def test_mut2_config_refuses_bad_entity(entity):
    with pytest.raises(ValueError):
        V.Config(entity_id=entity, key=THROWAWAY_KEY)
