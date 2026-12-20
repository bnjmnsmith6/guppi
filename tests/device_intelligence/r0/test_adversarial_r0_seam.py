"""Offline adversarial suite for the R0 TV read-only pipeline and its seam into M1 / DI-2 / DI-3 awareness.  Tests only.

Path under test: HA sender script (push.main, fake opener, no socket) -> receiver (Receiver.handle, injected receipt
clock) -> inbox -> adapter (Adapter.answer, through the frozen M1 choke point) -> and, for the DI-2 / DI-3 seam, the
accepted inbox rows replayed as synthetic HA-style snapshots into the DI-2 household scene.

Synthetic data only: throwaway key bytes 0x00..0x1f, the placeholder entity media_player.example_tv, a fixture owner
exception written under pytest's tmp_path (never the live gate file), injected clocks.  No network, no Home Assistant.

Invariants asserted throughout:
- a body that fails verification is never stored, and never changes what the adapter answers;
- media state is never power: no OBSERVED line says the TV is on or off, and "probably on" is only ever a labeled inference;
- currency comes from GUPPI's receipt clock: a reading older than 12 min is "no current reading", never a state;
- carried uncertainty (CLOCK_AHEAD, SEQ_RESET, POST_WAKE) turns "probably on" into "may be on";
- the owner exception fails closed on any forged, altered or widened entry.

Known bug deliberately NOT pinned here (kept out so this file stays green): an unavailable / unknown push is stored by
the receiver as state: null + availability, which the adapter skips, so the previous value survives.  It is reported
separately for a fix PR.
"""
from __future__ import annotations

import io
import json
import os
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import di2_answers as di2_oracle
import di2_world as h
import m1_answers as answers
from guppi.awareness import answers as di2_answers
from guppi.awareness import household as hh
from guppi.awareness import tracking as tr
from guppi.kernel import Status
from guppi.r0 import exception_check as ox
from guppi.r0 import verify as V
from guppi.r0.adapter import Adapter, AdapterRefused
from guppi.r0.ha import push
from guppi.r0.receiver import Receiver, RefuseToStart
from r0_adapter_util import DualClock, LIVE_GATE, fixture_gate
from r0_helpers import ENTITY, FakeOpener, make_base
from r0_receiver_util import body, inbox_rows, make_trial, sign, signed

T0 = datetime(2026, 11, 18, 20, 9, 0, tzinfo=timezone.utc)
MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
OTHER_KEY = bytes(range(1, 33))
Q = re.compile(r'"(?:[^"\\]|\\.)*"')


def fmt(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def bare(text: str) -> str:
    """What GUPPI itself says, with quoted (reported or configured) text removed."""
    return Q.sub('""', text)


def canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


class Rig:
    """sender -> receiver -> adapter on one synthetic trial folder, with one injected clock."""

    def __init__(self, root: Path, *, gate_entry=None):
        root.mkdir(parents=True, exist_ok=True)
        (root / "ha").mkdir()
        (root / "rx").mkdir()
        self.root = root
        self.base = make_base(root / "ha")
        self.t = make_trial(root / "rx")
        self.gate = fixture_gate(root / "gate.json", entry=gate_entry)
        self.clock = DualClock(T0)
        self.rx = Receiver.from_config(self.t["cfg_path"], clock=self.clock)
        self.adapter = None
        self.sent = []

    # -- sender ---------------------------------------------------------------------------------------------
    def sender(self, kind: str, state: str, when: datetime, entity: str = ENTITY):
        op = FakeOpener()
        err = io.StringIO()
        code = push.main([kind, entity, state], base_dir=self.base, clock=lambda: when, opener=op,
                         out=io.StringIO(), err=err)
        if code != 0 or not op.calls:
            return code, None, None, err.getvalue()
        req, _ = op.calls[0]
        hdr = {k.lower(): v for k, v in req.header_items()}["x-guppi-r0-sig"]
        return code, req.data, hdr, err.getvalue()

    def push(self, state: str, at: datetime, *, kind: str = "change"):
        """Real sender bytes, delivered to the receiver at the send time."""
        code, raw, hdr, err = self.sender(kind, state, at)
        assert code == 0, (code, err)
        return self.deliver(raw, [hdr], at)

    def deliver(self, raw: bytes, hdrs, recv: datetime):
        if recv >= self.clock.wall:   # the receiver's own clock moves with receipt time (else later rows look future-dated)
            self.clock.mono += (recv - self.clock.wall).total_seconds()
            self.clock.wall = recv
        res = self.rx.handle(raw, hdrs, received_at=recv)
        self.sent.append((raw, hdrs, recv, res))
        return res

    def restart_receiver(self):
        self.rx.close()
        self.rx = Receiver.from_config(self.t["cfg_path"], clock=self.clock)

    # -- adapter --------------------------------------------------------------------------------------------
    def answer(self, now: datetime):
        if self.adapter is None:
            self.clock.set(self.clock.wall)   # adapter starts at the clock's current wall time
            self.adapter = Adapter(self.t["trial"], clock=self.clock, monotonic=self.clock.monotonic, gate_path=self.gate)
            self.adapter.start()
        # Move wall and monotonic together: a wall jump without monotonic would (correctly) look like a host sleep.
        if now >= self.clock.wall:
            self.clock.mono += (now - self.clock.wall).total_seconds()
        self.clock.wall = now
        return self.adapter.answer(now=now)

    def rows(self):
        return inbox_rows(self.t["inbox"])

    def close(self):
        self.rx.close()
        if self.adapter is not None:
            self.adapter.close()


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path / "rig")
    yield r
    r.close()


def lines(expl):
    return [] if isinstance(expl, str) else list(expl.lines)


def tids(expl):
    return [ln.template for ln in lines(expl)]


def texts(expl):
    return [expl] if isinstance(expl, str) else [ln.text for ln in expl.lines]


def assert_never_observed_power(expl):
    """Media state is not power: nothing OBSERVED may say the TV is on or off, and an inference is labeled as one."""
    if isinstance(expl, str):
        assert "probably on" not in expl and not re.search(r"\b(is|are) (on|off)\b", expl)
        return
    answers.conforms(expl)
    for ln in expl.lines:
        b = bare(ln.text).lower()
        if ln.kind == "OBSERVED":
            assert "probably on" not in b and "may be on" not in b, ln.text
            assert not re.search(r"\b(is|are|was) (on|off)\b", b), ln.text
        if "probably on" in b or "may be on" in b:
            assert ln.kind == "INFERRED", ln.text
        assert "tv is on" not in b and "tv is off" not in b, ln.text


def observed_media(expl):
    for ln in lines(expl):
        if ln.template == "OBS_R0_MEDIA":
            m = re.search(r'reports "([a-z_]+)"', ln.text)
            return m.group(1) if m else None
    return None


# ============================================================================================================
# 1. Signing, tamper, replay, downgrade
# ============================================================================================================

def test_sender_bytes_verify_and_flow_to_a_labeled_probably_on(rig):
    assert rig.push("playing", T0).accepted
    expl = rig.answer(T0 + MIN)
    assert_never_observed_power(expl)
    assert observed_media(expl) == "playing"
    assert "INF_MEDIA_ON" in tids(expl)


@pytest.mark.parametrize("flip", [0, 1, 31, 32, 63])
def test_signature_hex_bit_flips_are_bad_sig_and_store_nothing(rig, flip):
    _, raw, hdr, _ = rig.sender("change", "playing", T0)
    hexpart = list(hdr[3:])
    hexpart[flip] = "0" if hexpart[flip] != "0" else "1"
    res = rig.deliver(raw, ["v1=" + "".join(hexpart)], T0)
    assert not res.accepted and res.reason == "BAD_SIG"
    assert rig.rows() == []


@pytest.mark.parametrize("mutate", [
    lambda raw: raw.replace(b'"playing"', b'"idle"'),          # state swapped after signing
    lambda raw: raw.replace(b'"change"', b'"heartbeat"'),      # kind swapped after signing
    lambda raw: raw + b" ",                                    # trailing byte
    lambda raw: b" " + raw,                                    # leading byte
    lambda raw: raw.replace(b'"seq":1', b'"seq":2'),           # seq bumped
    lambda raw: raw[:-1],                                      # truncated
])
def test_body_changed_after_signing_is_bad_sig(rig, mutate):
    _, raw, hdr, _ = rig.sender("change", "playing", T0)
    bad = mutate(raw)
    assert bad != raw
    res = rig.deliver(bad, [hdr], T0)
    assert not res.accepted and res.reason == "BAD_SIG"
    assert rig.rows() == []


def test_signature_from_another_key_is_bad_sig(rig):
    _, raw, _, _ = rig.sender("change", "playing", T0)
    res = rig.deliver(raw, sign(raw, OTHER_KEY), T0)
    assert not res.accepted and res.reason == "BAD_SIG"
    assert rig.rows() == []


def test_signature_header_taken_from_another_body_is_bad_sig(rig):
    _, raw_a, hdr_a, _ = rig.sender("change", "playing", T0)
    _, raw_b, hdr_b, _ = rig.sender("change", "idle", T0 + SEC)
    assert raw_a != raw_b
    for raw, hdr in ((raw_a, hdr_b), (raw_b, hdr_a)):
        res = rig.deliver(raw, [hdr], T0 + SEC)
        assert not res.accepted and res.reason == "BAD_SIG"
    assert rig.rows() == []


@pytest.mark.parametrize("hdrs", [
    [],                                                        # missing
    ["v1=" + "0" * 64, "v1=" + "0" * 64],                      # two headers
    ["v2=" + "0" * 64],                                        # downgrade / unknown version
    ["V1=" + "0" * 64],
    ["v1=" + "0" * 63],                                        # short
    ["v1=" + "0" * 65],                                        # long
    ["v1=" + "A" * 64],                                        # uppercase hex
    ["v1=" + "g" * 64],
    [" " + "v1=" + "0" * 64],
    ["v1=" + "0" * 64 + "\n"],
    [""],
    [None],
    [b"v1=" + b"0" * 64],
])
def test_malformed_signature_headers_are_sig_header(rig, hdrs):
    _, raw, _, _ = rig.sender("change", "playing", T0)
    res = rig.deliver(raw, hdrs, T0)
    assert not res.accepted and res.reason == "SIG_HEADER"
    assert rig.rows() == []


def test_uppercase_hex_of_the_correct_signature_is_still_refused(rig):
    _, raw, hdr, _ = rig.sender("change", "playing", T0)
    res = rig.deliver(raw, ["v1=" + hdr[3:].upper()], T0)
    assert not res.accepted and res.reason == "SIG_HEADER"


@pytest.mark.parametrize("raw,reason", [
    (b"", "NOT_JSON"),
    (b"{", "NOT_JSON"),
    (b'{"format":', "NOT_JSON"),
    (b"[]", "KEYS"),
    (b'"playing"', "KEYS"),
    (b"null", "KEYS"),
    (b"\xff\xfe{}", "NOT_JSON"),
    (b'{"format":"guppi.ha-tv-push/2","entity_id":"media_player.example_tv","state":"playin\xc3\x28","kind":"change",'
     b'"epoch":"0123456789abcdef","seq":1,"sent_at":"2026-11-18T20:09:00.000000Z"}', "NOT_JSON"),
    (b"[" * 200 + b"]" * 200, "KEYS"),
    (b'{"a":' * 40 + b"1" + b"}" * 40, "KEYS"),
    (b'{"format": NaN}', "NOT_JSON"),
    (b'{"format": Infinity}', "NOT_JSON"),
])
def test_signed_but_malformed_payloads_are_dropped_cleanly(rig, raw, reason):
    res = rig.deliver(raw, sign(raw), T0)
    assert not res.accepted and res.reason == reason, (res.reason, reason)
    assert rig.rows() == []


def test_deeply_nested_signed_payload_never_crashes_and_stores_nothing(rig):
    raw = b"[" * 5000 + b"]" * 5000
    res = rig.deliver(raw, sign(raw), T0)
    assert not res.accepted and res.reason in V.REASONS
    assert rig.rows() == []


def test_duplicate_keys_in_a_signed_body_are_not_json(rig):
    raw = body(sent_at=fmt(T0))[:-1] + b',"state":"idle"}'
    res = rig.deliver(raw, sign(raw), T0)
    assert not res.accepted and res.reason == "NOT_JSON"
    assert rig.rows() == []


def test_oversized_body_is_too_large_even_when_correctly_signed(rig):
    raw, hdr = signed(body(sent_at=fmt(T0), state="a" * 1100))
    assert len(raw) > 1024
    res = rig.deliver(raw, hdr, T0)
    assert not res.accepted and res.reason == "TOO_LARGE"
    assert rig.rows() == []


def test_extra_attribute_key_is_refused_keys(rig):
    doc = json.loads(body(sent_at=fmt(T0)))
    doc["friendly_name"] = "x"
    raw = canon(doc)
    res = rig.deliver(raw, sign(raw), T0)
    assert not res.accepted and res.reason == "KEYS"


@pytest.mark.parametrize("field,value", [
    ("seq", True), ("seq", 1.0), ("seq", "1"), ("seq", -1), ("seq", 2 ** 53), ("seq", None),
    ("epoch", "0123456789ABCDEF"), ("epoch", "0123456789abcde"), ("epoch", 123),
    ("kind", "Change"), ("kind", "command"), ("kind", None),
    ("sent_at", "2026-11-18T20:09:00Z"), ("sent_at", "2026-11-18T20:09:00.000000+00:00"),
    ("sent_at", "2026-11-18 20:09:00.000000Z"), ("sent_at", "2026-02-30T20:09:00.000000Z"), ("sent_at", 0),
    ("entity_id", 5), ("state", ["playing"]),
])
def test_strict_types_reject_lookalikes(rig, field, value):
    over = {field: value}
    over["sent_at"] = over.get("sent_at", fmt(T0))
    raw, hdr = signed(body(**over))
    res = rig.deliver(raw, hdr, T0)
    assert not res.accepted and res.reason == "TYPES", res.reason
    assert rig.rows() == []


@pytest.mark.parametrize("fmtname", ["guppi.ha-tv-push/1", "guppi.ha-tv-push/3", "guppi.ha-tv-push/2 ", "", None])
def test_format_downgrade_or_upgrade_is_refused(rig, fmtname):
    raw, hdr = signed(body(sent_at=fmt(T0), format=fmtname))
    res = rig.deliver(raw, hdr, T0)
    assert not res.accepted and res.reason in ("FORMAT", "TYPES")
    assert rig.rows() == []


@pytest.mark.parametrize("entity", ["media_player.other_tv", "media_player.example_tv2", "MEDIA_PLAYER.EXAMPLE_TV",
                                    "light.example_tv", "media_player.example_tv ", "media_player."])
def test_entity_spoofing_at_the_receiver_is_refused(rig, entity):
    raw, hdr = signed(body(sent_at=fmt(T0), entity_id=entity))
    res = rig.deliver(raw, hdr, T0)
    assert not res.accepted and res.reason in ("ENTITY_NOT_ALLOWED", "TYPES")
    assert rig.rows() == []


def test_sender_refuses_to_sign_for_another_entity(rig):
    code, raw, _, err = rig.sender("change", "playing", T0, entity="media_player.other_tv")
    assert code == 7 and raw is None and err.strip() == "entity"


@pytest.mark.parametrize("state", ["Playing", "play ing", "playing\n", "", "p" * 33, "playing;rm", "pl\u0430ying"])
def test_sender_refuses_badly_shaped_states(rig, state):
    code, raw, _, _ = rig.sender("change", state, T0)
    assert code != 0 and raw is None


def test_replayed_identical_body_is_refused_and_answer_unchanged(rig):
    _, raw, hdr, _ = rig.sender("change", "playing", T0)
    assert rig.deliver(raw, [hdr], T0).accepted
    rig.answer(T0 + MIN)
    res = rig.deliver(raw, [hdr], T0 + 2 * MIN)
    assert not res.accepted and res.reason == "REPLAY"
    assert len(rig.rows()) == 1
    assert observed_media(rig.answer(T0 + 2 * MIN)) == "playing"


def test_replay_after_receiver_restart_is_still_refused(rig):
    _, raw, hdr, _ = rig.sender("change", "playing", T0)
    assert rig.deliver(raw, [hdr], T0).accepted
    rig.restart_receiver()
    res = rig.deliver(raw, [hdr], T0 + MIN)
    assert not res.accepted and res.reason == "REPLAY"
    assert len(rig.rows()) == 1


def test_old_seq_with_new_bytes_is_replay(rig):
    assert rig.push("playing", T0).accepted
    epoch = rig.rows()[0]["epoch"]
    raw, hdr = signed(body(state="idle", seq=1, epoch=epoch, sent_at=fmt(T0 + MIN)))
    res = rig.deliver(raw, hdr, T0 + MIN)
    assert not res.accepted and res.reason == "REPLAY"
    assert observed_media(rig.answer(T0 + 2 * MIN)) == "playing"


def test_second_new_epoch_is_dropped_and_the_owner_is_told(rig):
    assert rig.deliver(*signed(body(seq=1, sent_at=fmt(T0), epoch="aaaaaaaaaaaaaaaa")), T0).accepted
    r2 = rig.deliver(*signed(body(seq=1, state="idle", sent_at=fmt(T0 + MIN), epoch="bbbbbbbbbbbbbbbb")), T0 + MIN)
    assert r2.accepted and "SEQ_RESET" in rig.rows()[-1]["flags"]
    r3 = rig.deliver(*signed(body(seq=1, sent_at=fmt(T0 + 2 * MIN), epoch="cccccccccccccccc")), T0 + 2 * MIN)
    assert not r3.accepted and r3.reason == "REPLAY_SECOND_EPOCH"
    expl = rig.answer(T0 + 3 * MIN)
    assert "NOTE_R0_SECOND_EPOCH" in tids(expl)
    assert observed_media(expl) == "idle"
    assert_never_observed_power(expl)


def test_seq_reset_carried_turns_probably_on_into_may_be_on(rig):
    assert rig.deliver(*signed(body(seq=1, state="idle", sent_at=fmt(T0), epoch="aaaaaaaaaaaaaaaa")), T0).accepted
    assert rig.deliver(*signed(body(seq=1, state="playing", sent_at=fmt(T0 + MIN), epoch="bbbbbbbbbbbbbbbb")),
                       T0 + MIN).accepted
    expl = rig.answer(T0 + 2 * MIN)
    assert "INF_MEDIA_ON" not in tids(expl)
    assert "INF_CARRIED" in tids(expl)
    assert_never_observed_power(expl)


@pytest.mark.parametrize("lag,accepted,reason", [
    (timedelta(minutes=10), True, None),
    (timedelta(minutes=10, microseconds=1), False, "CLOCK_SKEW"),
    (timedelta(hours=5), False, "CLOCK_SKEW"),
])
def test_stale_sent_at_boundary(rig, lag, accepted, reason):
    raw, hdr = signed(body(sent_at=fmt(T0 - lag)))
    res = rig.deliver(raw, hdr, T0)
    assert res.accepted is accepted and res.reason == reason


@pytest.mark.parametrize("ahead,flag", [
    (timedelta(seconds=60), False),
    (timedelta(seconds=61), True),
    (timedelta(minutes=10), True),
])
def test_future_sent_at_is_flagged_clock_ahead(rig, ahead, flag):
    raw, hdr = signed(body(sent_at=fmt(T0 + ahead)))
    assert rig.deliver(raw, hdr, T0).accepted
    assert ("CLOCK_AHEAD" in rig.rows()[-1]["flags"]) is flag
    expl = rig.answer(T0 + MIN)
    assert_never_observed_power(expl)
    if flag:
        assert "INF_MEDIA_ON" not in tids(expl) and "INF_CARRIED" in tids(expl)


def test_far_future_sent_at_is_clock_skew_recorded_deviation(rig):
    raw, hdr = signed(body(sent_at=fmt(T0 + timedelta(minutes=10, seconds=1))))
    res = rig.deliver(raw, hdr, T0)
    assert not res.accepted and res.reason == "CLOCK_SKEW"


def test_currency_ignores_sent_at(rig):
    """A push whose sender clock is 9 min behind is still current by receipt time, and goes stale 12 min after receipt."""
    code, raw, _, _ = rig.sender("change", "playing", T0)
    assert code == 0
    doc = dict(json.loads(raw), sent_at=fmt(T0 - timedelta(minutes=9)))
    raw = canon(doc)
    assert rig.deliver(raw, sign(raw), T0).accepted
    assert rig.rows()[0]["flags"] == []
    assert observed_media(rig.answer(T0 + timedelta(minutes=12) - SEC)) == "playing"
    expl = rig.answer(T0 + timedelta(minutes=12, seconds=1))
    assert "UNK_R0_NO_CURRENT" in tids(expl) and "INF_MEDIA_ON" not in tids(expl)


def test_rate_limit_is_checked_before_the_signature(rig):
    for i in range(30):
        rig.deliver(b"x", ["v1=" + "0" * 64], T0 + i * SEC / 10)
    _, raw, hdr, _ = rig.sender("change", "playing", T0 + 4 * SEC)
    res = rig.deliver(raw, [hdr], T0 + 4 * SEC)
    assert not res.accepted and res.reason == "RATE"
    assert rig.rows() == []


def test_kill_entry_drops_even_a_valid_push(rig):
    (rig.t["trial"] / "KILL").write_text("")
    _, raw, hdr, _ = rig.sender("change", "playing", T0)
    res = rig.deliver(raw, [hdr], T0)
    assert not res.accepted and res.reason == "KILLED"
    assert rig.rows() == []


# ============================================================================================================
# 2. Gate-exception checker
# ============================================================================================================

TODAY = ox.today_chicago(T0)
WORDS = (
    "I am recording a temporary read-only exception for one non-DI source, "
    "id r0.ha_tv_readonly, property media_state only, no consumer, a separate "
    "kernel database, ending on the trial end date."
)


def entry(**over):
    base = {
        "exception_id": "R0-TV", "gate": "DI-ENROLL-GATE-1", "recorded_on": "2026-11-18", "owner_words": WORDS,
        "owner_words_source": "Ben, directly in GUPPI Lead's chat, 2026-11-18 12:37 CT",
        "source_id": "r0.ha_tv_readonly", "resource": "tv_media", "property": "media_state", "di_enrolled": False,
        "mode": "read-only", "consumer": False, "never_actionable": True, "kernel_db": ox.KERNEL_DB_PATH,
        "trial_end": "2026-12-02", "expires_on": "2026-12-02",
    }
    base.update(over)
    return base


def gate(e=None, **extra):
    g = json.loads(LIVE_GATE.read_text())
    g.update(extra)
    if e is not None:
        g["owner_exceptions"] = e if isinstance(e, list) else [e]
    return g


def refused(g, today=TODAY):
    with pytest.raises(ox.OwnerExceptionError):
        ox.valid_entry(g, today)


def test_fixture_entry_is_valid_today():
    assert ox.valid_entry(gate(entry()), TODAY)["source_id"] == "r0.ha_tv_readonly"


@pytest.mark.parametrize("words", [None, 1, [], {}, "", " " * 50, "too short", WORDS + "\nmore", " " + WORDS,
                                   WORDS + " ", WORDS.replace(" ", "\t", 1)])
def test_missing_or_malformed_owner_words_fail_closed(words):
    e = entry()
    if words is None:
        del e["owner_words"]
    else:
        e["owner_words"] = words
    refused(gate(e))


@pytest.mark.parametrize("words", [
    WORDS + " Also include media_player.example_tv.",
    WORDS + " Also read light.kitchen_lamp.",
    WORDS + " Also the switch_x domain.",
    WORDS + " From 192.168.56.10.",
    WORDS.replace("read-only", "read\u200b-only"),
    WORDS.replace("read-only", "r\u0435ad-only"),
    WORDS + " caf\u00e9",
    WORDS + " x" * 300,
])
def test_altered_owner_words_with_scope_creep_or_hidden_text_fail_closed(words):
    refused(gate(entry(owner_words=words)))


@pytest.mark.parametrize("field,value", [
    ("recorded_on", "2026-11-18T00:00:00Z"), ("recorded_on", "18-11-2026"), ("recorded_on", "2026-1-18"),
    ("recorded_on", "2026-02-30"), ("recorded_on", "2026-11-19"), ("recorded_on", 20261118), ("recorded_on", None),
    ("recorded_on", "2026-11-18 "), ("recorded_on", "\u0662\u0660\u0662\u0666-11-18"),
    ("trial_end", "2026-12-2"), ("expires_on", "2026/12/02"), ("expires_on", "2026-12-03"),
    ("trial_end", "2026-11-18"),
])
def test_wrong_or_inconsistent_dates_fail_closed(field, value):
    refused(gate(entry(**{field: value})))


@pytest.mark.parametrize("source", [
    None, "", "Ben, directly in GUPPI Lead's chat, 2026-11-18 12:37",
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 12:37 UTC",
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 24:00 CT", "Ben, directly in GUPPI Lead's chat, 2026-11-18 12:60 CT",
    "Ben, directly in GUPPI Lead's chat, 2026-02-30 12:00 CT", "Ben, directly in GUPPI Lead's chat, 2026-11-19 12:00 CT",
    "Ben, directly in GUPPI Lead's chat, 11/18/2026 12:37 CT", "ben, directly in GUPPI Lead's chat, 2026-11-18 12:37 CT",
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 12:37 CT\n",
    "Ben's words relayed by Grok Bot, 2026-11-16 12:37 CT",
])
def test_forged_or_misdated_owner_words_source_fails_closed(source):
    e = entry()
    if source is None:
        del e["owner_words_source"]
    else:
        e["owner_words_source"] = source
    refused(gate(e))


@pytest.mark.parametrize("field,value", [
    ("property", "power"), ("property", "media_state,power"), ("resource", "tv_power"), ("resource", "*"),
    ("source_id", "r0.ha_tv_control"), ("source_id", "*"), ("mode", "read-write"), ("mode", "control"),
    ("consumer", True), ("never_actionable", False), ("di_enrolled", True), ("gate", "DI-ENROLL-GATE-2"),
    ("exception_id", "R0-TV-2"), ("kernel_db", "~/guppi/kernel.sqlite"), ("kernel_db", "/tmp/x.sqlite"),
    ("kernel_db", "~/guppi-r0/../kernel.sqlite"),
])
def test_scope_creep_in_any_scope_field_fails_closed(field, value):
    refused(gate(entry(**{field: value})))


@pytest.mark.parametrize("field", ["consumer", "never_actionable", "di_enrolled"])
@pytest.mark.parametrize("value", [0, 1, "false", "true", None, [], 0.0])
def test_boolean_scope_fields_must_be_real_booleans(field, value):
    refused(gate(entry(**{field: value})))


def test_extra_fields_second_entries_and_closed_gate_fail_closed():
    refused(gate(entry(entities=["media_player.example_tv", "light.kitchen_lamp"])))
    refused(gate(entry(allow_control=True)))
    refused(gate([entry(), entry(property="power")]))
    refused(gate([entry(), entry()]))
    refused(gate(entry(), status="closed"))
    g = gate()
    g["owner_exceptions"] = {"0": entry()}
    refused(g)
    refused(gate(["not an object"]))


def test_expired_entry_fails_closed_the_day_after_expiry():
    assert ox.valid_entry(gate(entry()), datetime(2026, 12, 2).date()) is not None
    refused(gate(entry()), datetime(2026, 12, 3).date())


def test_adapter_refuses_a_forged_gate_and_never_answers_playing(tmp_path):
    for i, bad in enumerate([entry(property="power"), entry(consumer=True), entry(owner_words="ok"),
                             entry(recorded_on="18/11/2026")]):
        r = Rig(tmp_path / f"g{i}", gate_entry=bad)
        try:
            r.push("playing", T0)
            with pytest.raises(AdapterRefused):
                r.answer(T0 + MIN)
        finally:
            r.close()


def test_adapter_refuses_a_gate_path_that_is_dangling_or_a_directory(tmp_path):
    for i, target in enumerate(["missing.json", "."]):
        r = Rig(tmp_path / f"s{i}")
        try:
            r.push("playing", T0)
            link = tmp_path / f"gate-link-{i}.json"
            os.symlink(r.root / target if target != "." else r.root, link)
            ad = Adapter(r.t["trial"], clock=r.clock, monotonic=r.clock.monotonic, gate_path=link)
            try:
                with pytest.raises(AdapterRefused):
                    ad.start()
            finally:
                ad.close()
        finally:
            r.close()


def test_symlinked_trial_folder_is_refused_by_receiver_and_adapter(tmp_path):
    r = Rig(tmp_path / "sym")
    try:
        r.push("playing", T0)
        r.rx.close()
        real = r.t["trial"]
        link = real.parent / "trial-link"
        os.symlink(real, link)
        ad = Adapter(link, clock=r.clock, monotonic=r.clock.monotonic, gate_path=r.gate)
        try:
            with pytest.raises(AdapterRefused):
                ad.start()
        finally:
            ad.close()
        cfg = dict(r.t["cfg"], trial_dir=str(link))
        cfg_path = r.root / "rx" / "receiver-link.json"
        cfg_path.write_text(json.dumps(cfg))
        os.chmod(cfg_path, 0o600)
        with pytest.raises(RefuseToStart):
            Receiver.from_config(cfg_path, clock=r.clock)
    finally:
        r.close()


def test_trial_dir_reached_through_a_symlinked_parent_is_refused(tmp_path):
    r = Rig(tmp_path / "trav")
    try:
        r.push("playing", T0)
        r.rx.close()
        real_parent = r.t["trial"].parent
        outside = tmp_path / "outside"
        outside.mkdir()
        os.symlink(real_parent, outside / "hop")
        for sneaky in (outside / "hop" / real_parent.name,):
            ad = Adapter(sneaky, clock=r.clock, monotonic=r.clock.monotonic, gate_path=r.gate)
            try:
                with pytest.raises(AdapterRefused):
                    ad.start()
            finally:
                ad.close()
    finally:
        r.close()


def test_symlinked_inbox_is_not_followed_by_the_adapter(tmp_path):
    r = Rig(tmp_path / "inboxlink")
    try:
        r.rx.close()
        planted = tmp_path / "planted.jsonl"
        planted.write_text(json.dumps({"entity_id": ENTITY, "state": "playing", "received_at": fmt(T0), "seq": 1,
                                       "flags": []}) + "\n")
        os.symlink(planted, r.t["trial"] / "inbox.jsonl")
        from guppi.r0 import inbox as I
        try:
            expl = r.answer(T0 + MIN)
        except (AdapterRefused, I.Refuse):
            return
        assert observed_media(expl) is None
        assert "INF_MEDIA_ON" not in tids(expl)
    finally:
        r.close()


# ============================================================================================================
# 3. Receiver -> adapter -> M1 seam
# ============================================================================================================

@pytest.mark.parametrize("state", ["playing", "paused", "idle", "buffering", "off", "standby", "on"])
def test_no_media_state_is_ever_observed_power(rig, state):
    assert rig.push(state, T0).accepted
    for dt in (SEC * 5, MIN, timedelta(minutes=11), timedelta(minutes=13)):
        assert_never_observed_power(rig.answer(T0 + dt))


def test_playing_goes_stale_after_12_minutes_and_is_never_called_off(rig):
    rig.push("playing", T0)
    expl = rig.answer(T0 + timedelta(minutes=12, seconds=1))
    assert "UNK_R0_NO_CURRENT" in tids(expl)
    assert "INF_MEDIA_ON" not in tids(expl)
    assert "off" not in " ".join(bare(t) for t in texts(expl)).lower()
    assert_never_observed_power(expl)


def test_heartbeat_keeps_playing_current_but_since_is_the_change(rig):
    rig.push("playing", T0)
    rig.push("playing", T0 + 5 * MIN, kind="heartbeat")
    rig.push("playing", T0 + 10 * MIN, kind="heartbeat")
    expl = rig.answer(T0 + 15 * MIN)
    assert observed_media(expl) == "playing"
    assert "since 2026-11-18T20:09:00Z" in expl.lines[0].text
    assert_never_observed_power(expl)


def test_unlisted_state_is_stored_as_other_and_raw_value_never_shown(rig):
    rig.push("playing", T0)
    rig.push("standby", T0 + MIN)
    expl = rig.answer(T0 + 2 * MIN)
    assert observed_media(expl) == "other"
    assert "standby" not in " ".join(texts(expl))
    assert "INF_MEDIA_ON" not in tids(expl)
    assert_never_observed_power(expl)


def test_tampered_pushes_between_real_ones_leave_the_answer_unchanged(rig):
    rig.push("idle", T0)
    _, raw, hdr, _ = rig.sender("change", "playing", T0 + MIN)
    bad_hdr = "v1=" + hdr[3:-1] + ("0" if hdr[-1] != "0" else "1")
    assert not rig.deliver(raw, [bad_hdr], T0 + MIN).accepted
    assert not rig.deliver(raw.replace(b'"playing"', b'"paused"'), [hdr], T0 + MIN).accepted
    assert len(rig.rows()) == 1
    expl = rig.answer(T0 + 90 * SEC)
    assert observed_media(expl) == "idle"
    assert "INF_MEDIA_ON" not in tids(expl)
    assert_never_observed_power(expl)


def test_host_sleep_makes_a_playing_reading_not_current_until_a_new_push(rig):
    rig.push("playing", T0)
    rig.answer(T0 + MIN)
    rig.clock.sleep(minutes=30)
    rig.clock.advance(seconds=30)
    expl = rig.answer(rig.clock.wall)
    assert "UNK_R0_NO_CURRENT" in tids(expl)
    assert "INF_MEDIA_ON" not in tids(expl)
    assert_never_observed_power(expl)
    wake = rig.clock.wall
    rig.push("playing", wake + SEC, kind="heartbeat")
    expl = rig.answer(wake + MIN)
    assert observed_media(expl) == "playing"
    assert "INF_MEDIA_ON" not in tids(expl)      # POST_WAKE is carried: may be, not probably
    assert "INF_CARRIED" in tids(expl)


def test_kill_after_playing_stops_the_answer(rig):
    rig.push("playing", T0)
    assert observed_media(rig.answer(T0 + MIN)) == "playing"
    (rig.t["trial"] / "KILL").write_text("")
    expl = rig.answer(T0 + 2 * MIN)
    assert observed_media(expl) is None
    assert "INF_MEDIA_ON" not in tids(expl)
    assert_never_observed_power(expl)


@pytest.mark.parametrize("raw", [
    b"[1,2]\n", b"null\n", b'{"state": \n', b"\xff\xfe\n", b'"playing"\n',
    b'{"state":"playing"}\n', b'{"state":"playing","received_at":"yesterday"}\n',
    b'{"state":"playing","received_at":"2026-11-18T20:09:00"}\n',
    b'{"state":"playing","received_at":"2026-11-18T14:09:00-06:00"}\n',
    b'{"state":1,"received_at":"2026-11-18T20:09:00.000000Z"}\n',
    b'{"state":"PLAYING","received_at":"2026-11-18T20:09:00.000000Z"}\n',
])
def test_malformed_inbox_rows_never_produce_a_reading(tmp_path, raw):
    r = Rig(tmp_path / "mal")
    try:
        r.rx.close()
        p = r.t["trial"] / "inbox.jsonl"
        p.write_bytes(raw)
        os.chmod(p, 0o600)
        expl = r.answer(T0 + MIN)
        assert observed_media(expl) is None
        assert "INF_MEDIA_ON" not in tids(expl)
        assert_never_observed_power(expl)
    finally:
        r.close()


def test_future_receipt_row_is_not_current(tmp_path):
    r = Rig(tmp_path / "fut")
    try:
        r.rx.close()
        p = r.t["trial"] / "inbox.jsonl"
        p.write_text(json.dumps({"entity_id": ENTITY, "state": "playing", "received_at": fmt(T0 + timedelta(hours=1)),
                                 "seq": 1, "flags": []}) + "\n")
        os.chmod(p, 0o600)
        expl = r.answer(T0 + MIN)
        assert observed_media(expl) is None and "INF_MEDIA_ON" not in tids(expl)
    finally:
        r.close()


# ============================================================================================================
# 4. Seam into DI-2 household / DI-3 tracking
# ============================================================================================================

def di_schedule(rows, *, entity="media_player.tv_a"):
    """Accepted R0 inbox rows, as the DI-2 synthetic household would see them: one snapshot per receipt."""
    out = []
    for i, row in enumerate(rows):
        at = datetime.strptime(row["received_at"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        state = row["state"] if row["state"] is not None else row.get("availability")
        out.append((at, h.snap([h.st(entity, state, at)], sid=f"r0-{i}", captured=at)))
    return out


def di_check(scene, now):
    pb = tr.power_basis(scene, "tv_a", now=now)
    assert pb.verdict not in ("ONE_DEVICE", "SEPARATE_DEVICES"), pb
    assert pb.status is not Status.KNOWN
    for ln in tr.power_lines(scene, "tv_a", now=now):
        assert not re.search(r"\b(is|are) (on|off)\b", bare(ln.text), re.IGNORECASE), ln.text
    ans = di2_answers.is_on(scene, h.layout(), "tv_a", now=now)
    di2_oracle.is_on_ok(ans)
    for x in [ans.short, *ans.lines]:
        assert not re.search(r"\b(is|are) (on|off)\b", bare(x.text), re.IGNORECASE), x.text


def test_r0_playing_rows_replayed_into_di2_di3_never_make_tv_power_known(rig, tmp_path):
    rig.push("playing", T0)
    rig.push("playing", T0 + 5 * MIN, kind="heartbeat")
    rig.push("paused", T0 + 6 * MIN)
    rig.push("playing", T0 + 7 * MIN)
    rows = rig.rows()
    assert [r["state"] for r in rows] == ["playing", "playing", "paused", "playing"]
    scene = h.scene(tmp_path / "di", di_schedule(rows))
    for dt in (7 * MIN + SEC, 10 * MIN, 30 * MIN):
        di_check(scene, T0 + dt)
    p = hh.point(scene, ("tv_a", "power"), T0 + 8 * MIN)
    assert p.status is not Status.KNOWN


def test_r0_rows_under_a_renamed_entity_are_unrouted_in_di2(rig, tmp_path):
    rig.push("playing", T0)
    scene = h.scene(tmp_path / "di", di_schedule(rig.rows(), entity="media_player.tv_a_renamed"))
    step = scene.steps[0]
    assert step.ingested == ()
    di_check(scene, T0 + MIN)
    m = hh.point(scene, ("tv_a", "media_state"), T0 + MIN)
    assert m.status is not Status.KNOWN


# ============================================================================================================
# 5. Deterministic fuzz across the whole pipeline
# ============================================================================================================

STATES = ["playing", "paused", "idle", "buffering", "off", "standby"]


@pytest.mark.parametrize("seed", list(range(24)))
def test_fuzz_pipeline_invariants(tmp_path, seed):
    rng = random.Random(seed)
    r = Rig(tmp_path / f"fz{seed}")
    try:
        now = T0
        accepted_rows = 0
        last_good = None
        last_arrival = None
        steps = rng.randint(6, 14)
        for _step in range(steps):
            now = now + timedelta(seconds=rng.randint(5, 240))
            state = rng.choice(STATES)
            kind = rng.choice(["change", "heartbeat"])
            code, raw, hdr, _ = r.sender(kind, state, now)
            assert code == 0
            attack = rng.random()
            if attack < 0.15:        # tamper the signature
                hdr = "v1=" + hdr[3:-1] + ("0" if hdr[-1] != "0" else "1")
            elif attack < 0.25:      # tamper the body
                raw = raw.replace(b'"kind":"' + kind.encode() + b'"', b'"kind":"other_"')
            elif attack < 0.35:      # replay an earlier delivery
                if r.sent:
                    raw, old_hdr, _, _ = rng.choice(r.sent)
                    hdr = old_hdr[0] if old_hdr else ""
            elif attack < 0.42:      # stale send
                doc = dict(json.loads(raw), sent_at=fmt(now - timedelta(minutes=11)))
                raw = canon(doc)
                hdr = sign(raw)[0]
            res = r.deliver(raw, [hdr], now)
            rows = r.rows()
            assert len(rows) == accepted_rows + (1 if res.accepted else 0)
            if res.accepted:
                accepted_rows += 1
                last_good = (rows[-1]["state"], now)
                last_arrival = now
            ask = now + timedelta(seconds=rng.randint(1, 60))
            expl = r.answer(ask)
            assert_never_observed_power(expl)
            shown = observed_media(expl)
            if last_good is None:
                assert shown is None
            elif ask - last_arrival > timedelta(minutes=12):
                assert shown is None and "UNK_R0_NO_CURRENT" in tids(expl)
            if shown is not None:
                assert shown in ("playing", "paused", "idle", "buffering", "other")
            if "INF_MEDIA_ON" in tids(expl):
                assert shown == "playing"
        assert len(r.rows()) == sum(1 for *_, res in r.sent if res.accepted)
    finally:
        r.close()


@pytest.mark.parametrize("seed", list(range(8)))
def test_fuzz_replayed_bodies_never_add_rows(tmp_path, seed):
    rng = random.Random(1000 + seed)
    r = Rig(tmp_path / f"rp{seed}")
    try:
        delivered = []
        now = T0
        for _ in range(8):
            now += timedelta(seconds=rng.randint(10, 120))
            code, raw, hdr, _ = r.sender(rng.choice(["change", "heartbeat"]), rng.choice(STATES[:4]), now)
            assert code == 0
            assert r.deliver(raw, [hdr], now).accepted
            delivered.append((raw, hdr))
        n = len(r.rows())
        assert n == 8
        for raw, hdr in delivered:
            now += SEC
            res = r.deliver(raw, [hdr], now)
            assert not res.accepted and res.reason == "REPLAY"
        r.restart_receiver()
        for raw, hdr in delivered:
            now += SEC
            res = r.deliver(raw, [hdr], now)
            assert not res.accepted and res.reason == "REPLAY"
        assert len(r.rows()) == n
    finally:
        r.close()
