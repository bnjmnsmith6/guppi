"""Red tests for Bedrock's re-check 3 of the R0 adapter (#33 at 677082d, #35 at a3004c1).

Blockers: erase-trial must stop a running adapter, no false sleep after a
restart, "since" resets on an outage, and the adapter.py scan fails closed.

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.
"""
from __future__ import annotations

import shutil
from datetime import timedelta

import pytest

from guppi.r0 import erase as E
from guppi.r0.adapter import Adapter
from guppi.r0.erase import erase_trial
from guppi.r0.kill import STOPPED_ANSWER, request_stop
from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox


def _texts(expl):
    return [line.text for line in expl.lines]


def _tids(expl):
    return [line.template for line in expl.lines]


def _adapter(tmp_path, rows, *, now=None, clock=None, entry=None, start=True):
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows)
    gate = fixture_gate(tmp_path / "gate.json", entry=entry)
    clock = clock or DualClock(now or T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    if start:
        adapter.start()
    return adapter, clock, trial


def _no_reading(result):
    """A stopped/erased result: a plain string that never shows a reading."""
    assert isinstance(result, str), result
    assert "no current reading" in result
    assert "playing" not in result
    assert "HA still reports" not in result


# --------------------------------------------------------------------------- blocker 1: erase-trial stops a running adapter


def test_answer_stop_erase_answer_on_the_same_instance_gives_no_reading_and_no_folder(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    first = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "probably on" in " ".join(_texts(first)).lower()
    request_stop(trial)
    assert adapter.answer() == STOPPED_ANSWER
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    assert not trial.exists()
    clock.advance(seconds=20)
    _no_reading(adapter.answer())
    assert not trial.exists(), "the same instance recreated the erased trial folder"
    clock.advance(minutes=2)
    _no_reading(adapter.answer())
    adapter.start()
    assert not trial.exists()
    adapter.close()


def test_erase_without_an_answer_in_between_still_stops_the_same_instance(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(seconds=20)
    _no_reading(adapter.answer())
    assert not trial.exists()
    adapter.close()


def test_erase_leaves_a_persistent_stop_marker_outside_the_erased_folder(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    adapter.close()
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    marker = E.tombstone_path(trial)
    assert marker.parent == trial.parent
    assert marker.exists()
    assert E.is_erased(trial)
    # The marker holds no TV data.
    text = marker.read_text()
    assert "playing" not in text and "media_player" not in text


def test_a_restarted_adapter_after_erase_refuses_and_never_recreates_the_folder(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    gate = adapter.gate_path
    adapter.close()
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(minutes=1)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    restarted.start()
    assert not trial.exists()
    _no_reading(restarted.answer())
    assert not trial.exists()
    restarted.close()


def test_a_receiver_recreating_the_folder_after_erase_does_not_restart_reading(tmp_path):
    """Even if something recreates the folder with fresh rows, the erase marker keeps the adapter stopped."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(seconds=30)
    write_inbox(trial, [inbox_row("playing", clock.wall - timedelta(seconds=5))])
    _no_reading(adapter.answer())
    assert not (trial / "r0-kernel.sqlite").exists()
    assert not (trial / "clock-samples.json").exists()
    assert not (trial / "ingested-receipts.json").exists()
    adapter.close()


def test_a_folder_deleted_under_a_running_adapter_is_never_read_from_the_open_db(tmp_path):
    """No marker (deleted by hand): the open kernel must not answer from a deleted DB."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    shutil.rmtree(trial)
    clock.advance(seconds=20)
    result = adapter.answer()
    if not isinstance(result, str):
        assert "UNK_R0_NO_CURRENT" in _tids(result)
        assert "probably on" not in " ".join(_texts(result)).lower()
    else:
        _no_reading(result)
    assert not trial.exists(), "the running adapter recreated a deleted trial folder"
    adapter.close()


def test_a_db_swapped_under_a_running_adapter_is_refused(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    db = trial / "r0-kernel.sqlite"
    moved = tmp_path / "moved.sqlite"
    db.rename(moved)
    db.write_bytes(b"")
    clock.advance(seconds=20)
    result = adapter.answer()
    if not isinstance(result, str):
        assert "probably on" not in " ".join(_texts(result)).lower()
        assert "HA still reports" not in " ".join(_texts(result))
    else:
        _no_reading(result)
    adapter.close()


# --------------------------------------------------------------------------- blocker 2: no false sleep after a restart


def _restart_after(tmp_path, gap_s, *, slept_s=0, path="answer"):
    """First process answers at T0+10 s; a second process starts gap_s later with a push 20 s old.

    Monotonic advances with the wall clock except for slept_s seconds of host sleep.
    """
    clock = DualClock(T0 + timedelta(seconds=10), mono=1000.0)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], clock=clock, start=False)
    adapter.answer()
    gate = adapter.gate_path
    adapter.close()
    later = T0 + timedelta(seconds=10 + gap_s)
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("playing", later - timedelta(seconds=20), seq=2)])
    clock2 = DualClock(later, mono=1000.0 + gap_s - slept_s)
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    if path == "start":
        restarted.start()
    expl = restarted.answer()
    restarted.close()
    return expl


@pytest.mark.parametrize("gap_s", [30, 59, 61, 120, 600])
@pytest.mark.parametrize("path", ["answer", "start"])
def test_a_restart_with_no_sleep_and_a_fresh_push_shows_the_reading(tmp_path, gap_s, path):
    expl = _restart_after(tmp_path, gap_s, path=path)
    assert "UNK_R0_NO_CURRENT" not in _tids(expl), _texts(expl)
    assert "HA still reports" in _texts(expl)[0]


@pytest.mark.parametrize("path", ["answer", "start"])
def test_a_real_nine_minute_sleep_across_a_restart_is_still_caught(tmp_path, path):
    """9 min of sleep inside a 10 min gap: the 20 s old push is after the wake, so it is current, but a
    push from before the sleep is not."""
    clock = DualClock(T0 + timedelta(seconds=10), mono=1000.0)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], clock=clock, start=False)
    adapter.answer()
    gate = adapter.gate_path
    adapter.close()
    later = T0 + timedelta(seconds=10 + 540)
    clock2 = DualClock(later, mono=1000.0)  # monotonic did not move: the whole gap was sleep
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    if path == "start":
        restarted.start()
    expl = restarted.answer()
    assert "UNK_R0_NO_CURRENT" in _tids(expl), _texts(expl)
    assert "probably on" not in " ".join(_texts(expl)).lower()
    restarted.close()


@pytest.mark.parametrize("push_age_s,current", [(20, True), (59, True), (90, False), (300, False)])
def test_a_reboot_with_unknown_monotonic_uses_the_wall_clock_age_of_the_push(tmp_path, push_age_s, current):
    """After a reboot monotonic restarts, so the gap cannot be split into sleep and uptime.  A push younger
    than 60 s cannot predate a 60 s sleep, so it is shown; an older one is not."""
    clock = DualClock(T0 + timedelta(seconds=10), mono=50_000.0)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], clock=clock, start=False)
    adapter.answer()
    gate = adapter.gate_path
    adapter.close()
    later = T0 + timedelta(minutes=10)
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("playing", later - timedelta(seconds=push_age_s), seq=2)])
    clock2 = DualClock(later, mono=30.0)
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    expl = restarted.answer()
    assert ("UNK_R0_NO_CURRENT" not in _tids(expl)) is current, _texts(expl)
    restarted.close()


def test_samples_without_a_saved_monotonic_are_treated_like_a_reboot(tmp_path):
    clock = DualClock(T0 + timedelta(seconds=10), mono=1000.0)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], clock=clock, start=False)
    adapter.answer()
    gate = adapter.gate_path
    adapter.close()
    samples = trial / "clock-samples.json"
    samples.unlink()
    samples.write_text('{"last_wall":"2026-11-18T20:09:10.000000Z","woke_at":null}\n')
    samples.chmod(0o600)
    later = T0 + timedelta(minutes=10)
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("playing", later - timedelta(seconds=90), seq=2)])
    clock2 = DualClock(later, mono=1600.0)
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    expl = restarted.answer()
    assert "UNK_R0_NO_CURRENT" in _tids(expl), _texts(expl)
    restarted.close()


# --------------------------------------------------------------------------- blocker 3: "since" resets on an outage


@pytest.mark.parametrize("gap_state", ["unavailable", "unknown", "none", None])
def test_since_resets_after_an_outage_row(tmp_path, gap_state):
    rows = [
        inbox_row("playing", T0, seq=1),
        inbox_row(gap_state, T0 + timedelta(minutes=5), seq=2),
        inbox_row("playing", T0 + timedelta(minutes=10), seq=3),
        inbox_row("playing", T0 + timedelta(minutes=15), seq=4),
    ]
    now = T0 + timedelta(minutes=16)
    adapter, clock, trial = _adapter(tmp_path, rows, now=now)
    text = adapter.answer(now=now).lines[0].text
    assert "since 2026-11-18T20:19:00Z" in text, text
    assert "since 2026-11-18T20:09:00Z" not in text
    adapter.close()


def test_since_still_spans_heartbeats_and_plain_changes(tmp_path):
    rows = [
        inbox_row("playing", T0, seq=1),
        inbox_row("paused", T0 + timedelta(minutes=5), seq=2),
        inbox_row("playing", T0 + timedelta(minutes=10), seq=3),
        inbox_row("playing", T0 + timedelta(minutes=15), seq=4),
    ]
    now = T0 + timedelta(minutes=16)
    adapter, clock, trial = _adapter(tmp_path, rows, now=now)
    text = adapter.answer(now=now).lines[0].text
    assert "since 2026-11-18T20:19:00Z" in text, text
    adapter.close()


# --------------------------------------------------------------------------- blocker 4: the adapter.py scan fails closed

from r0_helpers import REPO  # noqa: E402

_ADP = "src/guppi/r0/adapter.py"
_SPEC = "TargetSpec(ttl_seconds=MEDIA_TTL, codes={'on': 'on'})"


def _ci_unexpected(repo):
    from test_m1_blockers import registration_hits, exact_r0_registration_ok
    return [h for h in registration_hits(repo) if not exact_r0_registration_ok(h, repo=repo)]


def _tree_with_adapter(tmp_path, extra=""):
    repo = tmp_path / "tree"
    path = repo / _ADP
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((REPO / _ADP).read_text() + extra)
    return repo


def _plant(repo, rel, text):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_the_real_adapter_passes_the_fail_closed_scan(tmp_path):
    assert _ci_unexpected(_tree_with_adapter(tmp_path)) == []


_ADAPTER_BYPASSES = {
    # Bedrock re-check 3, r3a-r3d (exact shapes)
    "r3a-key-in-variable": (
        "\n_POWER_KEY = (RESOURCE, 'power')\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, {_POWER_KEY: " + _SPEC + "})\n"
        "    kernel.propose_mapping(m, actor=ACTOR)\n"),
    "r3b-dict-unpack": (
        "\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, {(RESOURCE, PROPERTY): " + _SPEC
        + ", **{(RESOURCE, 'power'): " + _SPEC + "}})\n    kernel.propose_mapping(m, actor=ACTOR)\n"),
    "r3c-dict-call": (
        "\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, dict([((RESOURCE, 'power'), " + _SPEC + ")]))\n"
        "    kernel.propose_mapping(m, actor=ACTOR)\n"),
    "r3d-near-miss-in-if-true": (
        "\ndef _extra_reg(kernel):\n    if True:\n        SOURCE_ID = 'r0.ha_tv_readonlx'\n"
        "    kernel.register_source(SOURCE_ID, 'd', actor=ACTOR)\n"),
    # same classes, other spellings
    "dict-keyword-call": (
        "\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, dict(power=" + _SPEC + "))\n"),
    "table-from-getattr": (
        "\ndef _extra_map(kernel, o):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, getattr(o, 'table'))\n"),
    "table-from-vars": (
        "\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, vars()['t'])\n"),
    "targets-keyword-name": (
        "\n_T = {(RESOURCE, PROPERTY): " + _SPEC + "}\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, targets=_T)\n"),
    "kwargs-unpack-into-mapping": (
        "\ndef _extra_map(kernel, kw):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, **kw)\n"),
    "star-args-into-mapping": (
        "\ndef _extra_map(kernel, a):\n"
        "    m = SourceMapping(*a)\n"),
    "key-element-local-name": (
        "\n_P = 'power'\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, {(RESOURCE, _P): " + _SPEC + "})\n"),
    "key-element-joined": (
        "\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, {(RESOURCE, ''.join(['po', 'wer'])): " + _SPEC + "})\n"),
    "key-element-concat": (
        "\ndef _extra_map(kernel):\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, {(RESOURCE, 'po' + 'wer'): " + _SPEC + "})\n"),
    "mapping-alias-reference": (
        "\n_SM = SourceMapping\ndef _extra_map(kernel):\n"
        "    m = _SM(SOURCE_ID, SCHEMA, ADAPTER_REF, {(RESOURCE, 'power'): " + _SPEC + "})\n"),
    "replace-targets": (
        "\ndef _extra_map(kernel, m):\n"
        "    return replace(m, targets={(RESOURCE, 'power'): " + _SPEC + "})\n"),
    "targets-attribute-write": (
        "\ndef _extra_map(kernel, m):\n"
        "    m.targets[(RESOURCE, 'power')] = " + _SPEC + "\n"),
    "resource-rebound-in-try": (
        "\ndef _extra_map(kernel):\n    try:\n        PROPERTY = 'power'\n    except Exception:\n        pass\n"
        "    m = SourceMapping(SOURCE_ID, SCHEMA, ADAPTER_REF, {(RESOURCE, PROPERTY): " + _SPEC + "})\n"),
    "source-id-for-loop": (
        "\ndef _extra_reg(kernel):\n    for SOURCE_ID in ('r0.ha_tv_readonlx',):\n"
        "        kernel.register_source(SOURCE_ID, 'd', actor=ACTOR)\n"),
    "source-id-walrus": (
        "\ndef _extra_reg(kernel):\n    if (SOURCE_ID := 'r0.ha_tv_readonlx'):\n"
        "        kernel.register_source(SOURCE_ID, 'd', actor=ACTOR)\n"),
    "source-id-global-rebind": (
        "\ndef _extra_reg(kernel):\n    global SOURCE_ID\n    SOURCE_ID = 'r0.ha_tv_readonlx'\n"),
    "source-id-with-as": (
        "\ndef _extra_reg(kernel, cm):\n    with cm as SOURCE_ID:\n"
        "        kernel.register_source(SOURCE_ID, 'd', actor=ACTOR)\n"),
    "source-id-reimported-elsewhere": (
        "\nfrom os import sep as SOURCE_ID  # noqa\n"),
    "register-star-args": (
        "\ndef _extra_reg(kernel, a):\n    kernel.register_source(*a)\n"),
    "register-kwargs": (
        "\ndef _extra_reg(kernel, kw):\n    kernel.register_source(SOURCE_ID, **kw)\n"),
    "register-dynamic-first-arg": (
        "\ndef _extra_reg(kernel):\n    kernel.register_source('.'.join(['r0', 'ha_tv_readonlx']), 'd', actor=ACTOR)\n"),
}


@pytest.mark.parametrize("name", sorted(_ADAPTER_BYPASSES))
def test_an_adapter_py_bypass_fails_the_scan(tmp_path, name):
    repo = _tree_with_adapter(tmp_path, _ADAPTER_BYPASSES[name])
    unexpected = _ci_unexpected(repo)
    assert any(h.startswith(_ADP + ":") for h in unexpected), f"{name} passed the scan: {unexpected}"


_TOOLS_BYPASSES = {
    # Bedrock re-check 3 non-blocking tools/ shapes
    "r3e-vars-join": (
        "tools/r0_vars.py",
        "def go(k):\n    name = '_'.join(['register', 'source'])\n    vars(type(k))[name](k, 'x.y', 'd', actor='a')\n"),
    "r3f-import-vars-mapping": (
        "tools/r0_map.py",
        "def go(k):\n    mod = __import__('guppi.kernel', fromlist=['_'])\n"
        "    sm = vars(mod)[''.join(['Source', 'Mapping'])]\n    ts = vars(mod)['TargetSpec']\n"
        "    return sm('r0.ha_tv_readonly', 'r0.v1', 'r0.inbox@v1', {('tv_media', 'power'): ts(ttl_seconds=720, codes={'on': 'on'})})\n"),
    "vars-alone": ("tools/r0_v.py", "def go(k, n):\n    return vars(type(k))[n]\n"),
    "dunder-import-alone": ("tools/r0_i.py", "def go(n):\n    return __import__(n)\n"),
    "importlib": ("tools/r0_il.py", "import importlib\ndef go(n):\n    return importlib.import_module(n)\n"),
    "globals": ("tools/r0_g.py", "def go(n):\n    return globals()[n]\n"),
    "join-tuple": ("tools/r0_j.py", "def go(k):\n    return getattr(k, '_'.join(('register', 'source')))\n"),
    "src-vars": ("src/guppi/r0/sneak_vars.py", "def go(k, n):\n    return vars(type(k))[n]\n"),
}


@pytest.mark.parametrize("name", sorted(_TOOLS_BYPASSES))
def test_a_tools_or_src_dynamic_lookup_fails_the_scan(tmp_path, name):
    rel, code = _TOOLS_BYPASSES[name]
    repo = tmp_path / "tree"
    _plant(repo, rel, code)
    unexpected = _ci_unexpected(repo)
    assert any(h.startswith(rel + ":") for h in unexpected), f"{name} passed the scan: {unexpected}"
