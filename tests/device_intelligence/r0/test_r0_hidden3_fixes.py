"""Hidden set 3 fixes on the adapter branch (#35): C45, C47/C48, and pins for the spec clarifications C49 to C53.

C28 (spec 1.1 wording for an unlisted state) is OPEN, blocked on the M1 freeze (HH-44): see the C28 section below.

Bedrock ran hidden set 3 once on the frozen R0 heads and published only case outcomes and symptoms.  These tests are written
from those symptoms and the R0 spec; no hidden case or harness was read.  C02 (oversize reply) is on the receiver branch
(test_r0_receiver_hidden3.py).

Offline, fixture-exception only.  Never writes the live gate.  A passing test is not authorization.
"""
from __future__ import annotations

import ast
import io
import json
import os
import re
from datetime import timedelta
from pathlib import Path

import pytest

import m1_answers as answers
from guppi.r0 import __main__ as cli
from guppi.r0 import defaults as D
from guppi.r0 import erase as E
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
from guppi.r0.adapter import GONE_ANSWER, SYMLINK_REFUSAL, Adapter, AdapterRefused
from guppi.r0.ha import push
from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox
from r0_helpers import ENTITY, REPO, THROWAWAY_KEY, FakeOpener, make_base

R0_SRC = REPO / "src" / "guppi" / "r0"
SPEC = REPO / "docs" / "integration" / "R0-TV-READONLY-SPEC.md"
DECISIONS = REPO / "docs" / "integration" / "R0-DECISION-LOG.md"
PACKAGE = R0_SRC / "ha" / "guppi_r0_package.yaml"
OTHER_WORDING = "a state other than playing, paused or idle"


# --------------------------------------------------------------------------- C45: spec 4.3 static rule

# Spec 4.3: "R0 modules additionally may not use getattr, setattr, exec, eval or importlib".  hasattr, delattr and __import__
# are the same dynamic-access family and are banned here too (stricter than the spec; none is used).
BANNED_NAMES = frozenset({"getattr", "setattr", "hasattr", "delattr", "exec", "eval", "__import__"})


def _r0_modules() -> list[Path]:
    files = sorted(R0_SRC.rglob("*.py"))
    assert len(files) >= 14, files
    return files


def dynamic_access(source: str) -> list[str]:
    """Every banned name, attribute or importlib import in one module's AST, as 'line:what'."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            found.append(f"{node.lineno}:{node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in BANNED_NAMES:
            found.append(f"{node.lineno}:.{node.attr}")
        elif isinstance(node, ast.Import):
            found += [f"{node.lineno}:import {a.name}" for a in node.names if a.name.split(".")[0] == "importlib"]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "importlib":
            found.append(f"{node.lineno}:from {node.module}")
    return found


def test_c45_no_r0_module_uses_getattr_setattr_exec_eval_or_importlib():
    problems = {str(p.relative_to(REPO)): dynamic_access(p.read_text()) for p in _r0_modules()}
    assert {k: v for k, v in problems.items() if v} == {}


@pytest.mark.parametrize("snippet", [
    "x = getattr(o, 'a', None)\n", "setattr(o, 'a', 1)\n", "hasattr(o, 'a')\n", "delattr(o, 'a')\n", "exec('1')\n",
    "eval('1')\n", "__import__('os')\n", "import importlib\n", "from importlib import import_module\n",
    "import importlib.util\n", "g = getattr\n", "import builtins\nbuiltins.getattr(o, 'a')\n",
])
def test_c45_the_scan_catches_each_banned_form(snippet):
    assert dynamic_access(snippet), snippet


def test_c45_the_scan_passes_plain_attribute_access():
    assert dynamic_access("exc.word == 'lock'\nre.compile('x')\nimport json\n") == []


def test_c45_lock_refusal_is_read_by_direct_attribute():
    """The replaced getattr(exc, 'word', None): RefuseToStart always carries .word."""
    exc = R.RefuseToStart("lock")
    assert exc.word == "lock"


def test_c45_carried_code_text_keeps_the_same_phrases():
    """The replaced getattr(code, 'value', str(code)) at INF_CARRIED: strings and kernel reasons give the same text."""
    from guppi.awareness import explain as ex
    from guppi.kernel import Reason
    from guppi.r0.adapter import _carried_text
    for flag in ("CLOCK_AHEAD", "SEQ_RESET", "POST_WAKE"):
        assert _carried_text(flag) == flag
        assert ex._phrase(_carried_text(flag)) == ex._phrase(flag)
    assert ex._phrase(_carried_text("CLOCK_AHEAD")) == "clock ahead"
    for reason in Reason:
        assert _carried_text(reason) is reason                      # a str-based reason passes unchanged, as before
        assert ex._phrase(_carried_text(reason)) == ex._phrase(reason)


# --------------------------------------------------------------------------- C47 / C48: spec 3.2 step 1 argv shape

def _run(base, argv):
    opener = FakeOpener()
    err = io.StringIO()
    code = push.main(argv, base_dir=base, clock=lambda: T0, opener=opener, out=io.StringIO(), err=err)
    return code, err.getvalue(), opener


def test_c48_argv_is_exactly_kind_entity_state():
    assert push.check_argv(["change", ENTITY, "playing"]) == ("change", ENTITY, "playing")
    assert push.check_argv(["heartbeat", ENTITY, "idle"]) == ("heartbeat", ENTITY, "idle")
    for argv in (["change", "playing"], ["heartbeat", "idle"], ["change", ENTITY, "playing", "x"], [], ["change"]):
        with pytest.raises(push.Refused) as info:
            push.check_argv(argv)
        assert (info.value.word, info.value.code) == ("argv", push.EXIT_ARGV)
    assert push.EXIT_ARGV == 2


def test_c48_the_two_argument_spec_drift_form_is_refused_as_argv_and_sends_nothing(tmp_path):
    code, err, opener = _run(make_base(tmp_path), ["change", "playing"])
    assert (code, err, opener.calls) == (2, "argv\n", [])


@pytest.mark.parametrize("how", ["missing", "empty", "short", "long", "group_readable", "symlink"])
def test_c47_three_argument_call_with_a_bad_key_is_refused_on_the_key(tmp_path, how):
    """Hidden set 3 C47: with the right argv shape, a bad key file gives exit 3 and the word 'key', and nothing is sent."""
    key = {"missing": None, "empty": b"", "short": THROWAWAY_KEY[:31], "long": THROWAWAY_KEY + b"x"}.get(how, THROWAWAY_KEY)
    base = make_base(tmp_path, key=key, key_mode=0o640 if how == "group_readable" else 0o600)
    if how == "symlink":
        real = tmp_path / "elsewhere.key"
        real.write_bytes(THROWAWAY_KEY)
        os.chmod(real, 0o600)
        (base / "r0.key").unlink()
        (base / "r0.key").symlink_to(real)
    code, err, opener = _run(base, ["change", ENTITY, "playing"])
    assert (code, err, opener.calls) == (push.EXIT_KEY, "key\n", [])
    assert push.EXIT_KEY == 3
    assert not (base / "seq.json").exists()


def test_c47_the_key_is_checked_before_config_and_entity(tmp_path):
    base = make_base(tmp_path, key=b"", config="not json")
    code, err, opener = _run(base, ["change", "media_player.someone_else", "playing"])
    assert (code, err, opener.calls) == (3, "key\n", [])


def _spec_section(start: str, end: str) -> str:
    text = SPEC.read_text()
    return text[text.index(start):text.index(end)]


def test_c48_spec_3_2_step_1_names_the_three_argument_form():
    section = _spec_section("### 3.2 The chosen sender", "### 3.3 Receiver")
    assert "exactly `[kind, entity, state]`" in section
    assert "exactly `[kind, state]`" not in section


def test_c48_spec_3_2_commands_match_the_shipped_package():
    """The spec's HA example and the shipped package must call push.py the same way (the drift Bedrock found)."""
    section = _spec_section("### 3.2 The chosen sender", "### 3.3 Receiver")
    shipped = json.loads(PACKAGE.read_text())["shell_command"]
    for name, command in shipped.items():
        assert f'{name}: "{command}"' in re.sub(r":\s+\"", ': "', section), (name, command)
        # argv after push.py: kind, entity, and the single rendered states(...) template (one argument once rendered)
        assert re.fullmatch(r"python3 -I -S /config/guppi_r0/push\.py (change|heartbeat) media_player\.example_tv "
                            r"\{\{ states\('media_player\.example_tv'\) \}\}", command), command


# --------------------------------------------------------------------------- C28: spec 1.1 wording for an unlisted state

def _session(tmp_path, rows):
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows)
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    return adapter, trial


# C28 is OPEN (fix round 8, 2026-11-19).  Round 7 added the template OBS_R0_MEDIA_OTHER to M1 (explain.py, TEMPLATES.json and
# the m1_answers.py hash pin).  M1 is frozen under HH-44, so that was reverted byte-for-byte to c0398f0.  An R0-owned line
# cannot replace it: every line of an adapter Explanation is checked against M1's frozen template oracle
# (test_r0_adapter.py::test_r0_tv_3_unlisted_states_are_stored_as_other_with_no_raw_value calls m1_answers.conforms), and an
# id that is not in the frozen TEMPLATES.json fails it.  Changing that test is a test-oracle change.  Until Ben or GUPPI Lead
# decides, an unlisted state reads as at c0398f0 ('HA still reports "other" ...'), never "TV off" and never the raw value.

# First 128 bits of each file's sha256 at c0398f0 (a full 64-hex value would trip R0-TV-21's secret scan).
M1_FROZEN_AT_C0398F0 = {
    "src/guppi/awareness/explain.py": "90daedde373829973ce5e5b20fd71d6f",
    "tests/device_intelligence/fixtures/m1/TEMPLATES.json": "8a45671cf199080fb546cff5b60d3142",
    "tests/device_intelligence/m1_answers.py": "f46c6ae8778c852a7c7dae946bf24578",
}


def test_hh_44_m1_files_are_byte_identical_to_c0398f0():
    import hashlib
    for rel, want in M1_FROZEN_AT_C0398F0.items():
        got = hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
        assert got[:32] == want, rel
    assert "OBS_R0_MEDIA_OTHER" not in answers.FROZEN_TEMPLATES


@pytest.mark.parametrize("state", ["off", "standby", "on", "foo_bar", "other"])
def test_c28_open_an_unlisted_state_still_never_reads_as_tv_off_or_its_raw_value(tmp_path, state):
    adapter, _ = _session(tmp_path, [inbox_row(state, T0)])
    expl = adapter.answer(now=T0 + timedelta(minutes=1))
    answers.conforms(expl)
    text = " ".join(line.text for line in expl.lines)
    assert "tv off" not in text.lower()
    assert state == "other" or f'"{state}"' not in text
    assert expl.lines[0].template == "OBS_R0_MEDIA" and 'HA still reports "other"' in expl.lines[0].text
    assert "INF_MEDIA_ON" not in [line.template for line in expl.lines]


@pytest.mark.parametrize("state", ["playing", "paused", "idle", "buffering"])
def test_c28_listed_states_keep_their_quoted_value(tmp_path, state):
    adapter, _ = _session(tmp_path, [inbox_row(state, T0)])
    expl = adapter.answer(now=T0 + timedelta(minutes=1))
    answers.conforms(expl)
    assert f'HA still reports "{state}"' in expl.lines[0].text
    assert OTHER_WORDING not in " ".join(line.text for line in expl.lines)


# --------------------------------------------------------------------------- C49: erase without a prior stop refuses

def test_c49_erase_without_a_prior_stop_refuses_and_does_not_stop_first(tmp_path, capsys):
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", T0)])
    log = tmp_path / "erasures.log"
    assert cli.main(["erase-trial", str(trial), "--erasures-log", str(log)]) == 2
    assert "requires K2 first" in capsys.readouterr().err
    assert trial.is_dir() and (trial / "inbox.jsonl").exists()
    assert not (trial / K.KILL_NAME).exists(), "erase must not create a KILL (it refuses; it does not stop first)"
    assert not E.tombstone_path(trial).exists()
    assert not log.exists()


def test_c49_spec_6_says_erase_without_stop_refuses():
    section = _spec_section("## 6. Kill switch", "## 7. Threat model")
    assert "without a prior K2" in section and "refuses" in section


# --------------------------------------------------------------------------- C50: rename or swap with no KILL counts as stopped

def test_c50_adapter_folder_renamed_with_no_kill_answers_stopped_and_no_reading(tmp_path):
    adapter, trial = _session(tmp_path, [inbox_row("playing", T0)])
    assert "playing" in " ".join(line.text for line in adapter.answer(now=T0 + timedelta(seconds=10)).lines)
    os.rename(trial, tmp_path / "trial-renamed")
    result = adapter.answer(now=T0 + timedelta(seconds=20))
    assert result == GONE_ANSWER
    assert not (tmp_path / "trial-renamed" / K.KILL_NAME).exists()


def test_c50_receiver_folder_renamed_or_swapped_with_no_kill_counts_as_killed(tmp_path):
    held_dir = tmp_path / "trial"
    held_dir.mkdir()
    fd = os.open(held_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert not K.is_killed(held_dir, dir_fd=fd)
        os.rename(held_dir, tmp_path / "moved")
        assert K.is_killed(held_dir, dir_fd=fd)                      # missing path, no KILL anywhere
        held_dir.mkdir()
        assert K.is_killed(held_dir, dir_fd=fd)                      # a different folder at the path, no KILL
        assert not (held_dir / K.KILL_NAME).exists() and not (tmp_path / "moved" / K.KILL_NAME).exists()
    finally:
        os.close(fd)


def test_c50_spec_0_7_and_6_say_a_rename_or_swap_counts_as_stopped():
    principles = _spec_section("## 0. Principles", "## 1. Scope")
    kill = _spec_section("## 6. Kill switch", "## 7. Threat model")
    for section in (principles, kill):
        assert "renamed, moved, removed or replaced" in section and "counts as stopped" in section


# --------------------------------------------------------------------------- C51: a symlinked trial folder itself is refused

def test_c51_a_symlinked_trial_folder_itself_is_refused_at_start_and_answer(tmp_path):
    real = tmp_path / "trial-real"
    write_inbox(real, [inbox_row("playing", T0)])
    link = tmp_path / "trial"
    link.symlink_to(real, target_is_directory=True)
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(T0)
    adapter = Adapter(link, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    with pytest.raises(AdapterRefused, match=re.escape(SYMLINK_REFUSAL)):
        adapter.start()
    with pytest.raises(AdapterRefused, match=re.escape(SYMLINK_REFUSAL)):
        adapter.answer(now=T0 + timedelta(seconds=10))
    assert not (real / "r0-kernel.sqlite").exists()


def test_c51_decision_b_names_the_trial_folder_itself():
    text = DECISIONS.read_text()
    entry = text[text.index("K-R0-7"):]
    assert "trial folder itself" in entry and "symlink" in entry


# --------------------------------------------------------------------------- C52: the second-epoch channel

def test_c52_second_epoch_is_written_to_receiver_log_at_once_and_shown_in_answers(tmp_path):
    from r0_receiver_util import T0 as RX_T0, make_trial, signed
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=RX_T0)
    try:
        assert rec.handle(*signed(epoch="0123456789abcdef", seq=1), received_at=RX_T0).accepted
        assert rec.handle(*signed(epoch="fedcba9876543210", seq=1, sent_at="2026-11-18T19:29:59.000000Z"),
                          received_at=RX_T0).accepted
        third = rec.handle(*signed(epoch="aaaaaaaaaaaaaaaa", seq=1, sent_at="2026-11-18T19:29:59.000000Z"), received_at=RX_T0)
        assert third.reason == "REPLAY_SECOND_EPOCH"
        rows = [json.loads(x) for x in paths["log"].read_text().splitlines()]
        assert rows and rows[-1]["kind"] == "counts" and rows[-1]["dropped"]["REPLAY_SECOND_EPOCH"] == 1
        gate = fixture_gate(tmp_path / "gate.json")
        clock = DualClock(RX_T0)
        adapter = Adapter(paths["trial"], clock=clock, monotonic=clock.monotonic, gate_path=gate)
        adapter.start()
        expl = adapter.answer(now=RX_T0 + timedelta(minutes=1))
        lines = [line for line in expl.lines if line.template == "NOTE_R0_SECOND_EPOCH"]
        assert len(lines) == 1 and "r0 erase-trial" in lines[0].text
        adapter.close()
    finally:
        rec.close()


def test_c52_spec_3_3_step_10_names_the_channel():
    section = _spec_section("### 3.3 Receiver", "### 3.4 Transport")
    assert "NOTE_R0_SECOND_EPOCH" in section and "receiver.log" in section


# --------------------------------------------------------------------------- C53: the host-only range

def test_c53_the_offline_bind_range_is_loopback_plus_virtualbox_default_host_only():
    assert D.HOST_ONLY_CIDRS == ("127.0.0.0/8", "192.168.56.0/24")
    for good in ("192.168.56.1", "192.168.56.254", "127.0.0.1"):
        assert R.valid_bind(good), good
    for bad in ("192.168.56.0", "192.168.56.255", "192.168.57.1", "192.168.1.10", "10.0.0.1", "0.0.0.0", "172.16.0.1",
                "255.255.255.255", "224.0.0.1", "::1"):
        assert not R.valid_bind(bad), bad
    assert R.valid_bind("192.168.56.5", cidrs="192.168.56.0/29")
    assert not R.valid_bind("192.168.56.9", cidrs="192.168.56.0/29")
    assert not R.valid_bind("192.168.56.5", cidrs="192.168.0.0/16")    # host_only_cidrs may only narrow


def test_c53_spec_3_4_gives_the_range():
    section = _spec_section("### 3.4 Transport", "## 4. Into GUPPI")
    assert "192.168.56.0/24" in section and "127.0.0.0/8" in section and "host_only_cidrs" in section
