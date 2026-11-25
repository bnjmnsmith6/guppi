"""Red tests for Bedrock's re-check 4 of the R0 adapter (#35 at a4d014c).

Blocker 1: a symlinked trial path must fail closed (refuse at start, and refuse
whenever the opened folder or DB identity cannot be read).
Blocker 2: a runtime guard at kernel open and before every answer refuses any
source other than SOURCE_ID and any mapping that targets anything but
(tv_media, media_state); propose_mapping, approve_mapping and register_source
are reserved on the adapter's kernel.  Each of Bedrock's 9 bypass shapes is run
for real here, so the static scan is not what stops it.
Non-blocker D3: deleting trial-end.json and adding a later gate entry must not
extend retention.

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.
"""
from __future__ import annotations

import functools
import inspect
import os
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import guppi.kernel as gk
from guppi.kernel import TargetSpec
from guppi.kernel.contract import mapping_from_dict
from guppi.r0.adapter import ADAPTER_REF, MEDIA_TTL, _case, Adapter, AdapterRefused, TrialExpired
from guppi.r0.erase import erase_trial
from guppi.r0.exception_check import RESOURCE, SOURCE_ID
from guppi.r0.kill import request_stop
from guppi.r0.payload import SCHEMA
from r0_adapter_util import DualClock, T0, _entry, fixture_gate, inbox_row, write_inbox

CHICAGO = ZoneInfo("America/Chicago")
POWER = (RESOURCE, "power")


def _texts(expl):
    return [line.text for line in expl.lines]


def _shows_reading(result) -> bool:
    if isinstance(result, str):
        return "HA still reports" in result or "playing" in result
    return "playing" in " ".join(_texts(result)).lower()


def _no_reading_or_refused(adapter):
    """Either a refusal or a plain no-reading string; never the old reading."""
    try:
        result = adapter.answer()
    except AdapterRefused:
        return
    assert isinstance(result, str), result
    assert "no current reading" in result
    assert not _shows_reading(result), result


def _gate(tmp_path):
    return fixture_gate(tmp_path / "gate.json")


def _real_trial(where: Path, rows) -> Path:
    where.mkdir(parents=True, exist_ok=True)
    write_inbox(where, rows)
    return where


# --------------------------------------------------------------------------- blocker 1: symlinked trial path


def test_start_on_a_symlinked_trial_path_is_refused_and_opens_no_db(tmp_path):
    real = _real_trial(tmp_path / "trial-real", [inbox_row("playing", T0)])
    link = tmp_path / "trial"
    link.symlink_to(real, target_is_directory=True)
    clock = DualClock(T0)
    adapter = Adapter(link, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    with pytest.raises(AdapterRefused):
        adapter.start()
    assert not (real / "r0-kernel.sqlite").exists(), "a kernel DB was opened through the symlink"


def test_bedrock_symlink_trial_stop_erase_real_folder_same_instance_never_answers(tmp_path):
    """Bedrock SYMLINK-TRIAL: start on a link, stop and erase the real folder, answer 20 s later."""
    real = _real_trial(tmp_path / "trial-real", [inbox_row("playing", T0)])
    link = tmp_path / "trial"
    link.symlink_to(real, target_is_directory=True)
    clock = DualClock(T0)
    adapter = Adapter(link, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    try:
        adapter.start()
    except AdapterRefused:
        pass
    else:
        pytest.fail("start on a symlinked trial path was not refused")
    request_stop(real)
    erase_trial(real, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(seconds=20)
    _no_reading_or_refused(adapter)
    assert not real.exists()


def test_answer_without_start_on_a_symlinked_trial_path_is_refused(tmp_path):
    real = _real_trial(tmp_path / "trial-real", [inbox_row("playing", T0)])
    link = tmp_path / "trial"
    link.symlink_to(real, target_is_directory=True)
    clock = DualClock(T0)
    adapter = Adapter(link, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    with pytest.raises(AdapterRefused):
        adapter.answer(now=T0 + timedelta(seconds=10))
    assert not (real / "r0-kernel.sqlite").exists()


def test_a_symlinked_parent_under_the_trial_root_is_refused(tmp_path):
    root = Path.home() / "guppi-r0"
    elsewhere = tmp_path / "elsewhere"
    real = _real_trial(elsewhere / "trial-2026-11-18", [inbox_row("playing", T0)])
    root.mkdir(parents=True, exist_ok=True)
    (root / "sub").symlink_to(elsewhere, target_is_directory=True)
    trial = root / "sub" / "trial-2026-11-18"
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    with pytest.raises(AdapterRefused):
        adapter.start()
    assert not (real / "r0-kernel.sqlite").exists()


def test_a_real_trial_under_the_trial_root_still_runs(tmp_path):
    trial = _real_trial(Path.home() / "guppi-r0" / "trial-2026-11-18", [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    adapter.start()
    assert _shows_reading(adapter.answer(now=T0 + timedelta(seconds=10)))
    adapter.close()


def test_a_symlink_swapped_in_after_start_then_stop_and_erase_real_folder_gives_no_reading(tmp_path):
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    adapter.start()
    assert _shows_reading(adapter.answer(now=T0 + timedelta(seconds=10)))
    moved = tmp_path / "trial-moved"
    os.rename(trial, moved)
    trial.symlink_to(moved, target_is_directory=True)
    request_stop(moved)
    erase_trial(moved, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(seconds=20)
    _no_reading_or_refused(adapter)
    clock.advance(minutes=2)
    _no_reading_or_refused(adapter)
    assert not moved.exists()


def test_identity_unreadable_at_kernel_open_fails_closed(tmp_path, monkeypatch):
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    monkeypatch.setattr(Adapter, "_identity", lambda self: None)
    try:
        adapter.start()
    except AdapterRefused:
        pass
    _no_reading_or_refused(adapter)


def test_identity_unreadable_after_open_fails_closed(tmp_path, monkeypatch):
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    adapter.start()
    assert _shows_reading(adapter.answer(now=T0 + timedelta(seconds=10)))
    monkeypatch.setattr(Adapter, "_identity", lambda self: None)
    clock.advance(seconds=5)
    _no_reading_or_refused(adapter)


# --------------------------------------------------------------------------- blocker 2: runtime guard, Bedrock's 9 shapes


def _power_target():
    return TargetSpec(ttl_seconds=MEDIA_TTL, codes={"on": "on", "off": "off"})


def _stored(kernel):
    return mapping_from_dict(kernel.events("mapping_proposed")[0]["body"]["mapping"])


def _stored_id(kernel):
    return kernel.events("mapping_proposed")[0]["seq"]


def _method(kernel, name, via):
    if via == "instance":
        return getattr(kernel, name)
    return functools.partial(getattr(type(kernel), name), kernel)


def _propose(kernel, via, mapping):
    return _method(kernel, "propose_mapping", via)(mapping, actor="evil")


def r4a(k, via):  # replace(m, **{'targets': ...})
    m = _stored(k)
    _propose(k, via, replace(m, **{"targets": {POWER: _power_target()}, "revision": 2}))


def r4b(k, via):  # object.__setattr__
    m = _stored(k)
    object.__setattr__(m, "targets", {POWER: _power_target()})
    object.__setattr__(m, "revision", 2)
    _propose(k, via, m)


def r4c(k, via):  # type(m)(...power...)
    m = _stored(k)
    _propose(k, via, type(m)(SOURCE_ID, SCHEMA, ADAPTER_REF, {POWER: _power_target()}, revision=2))


def r4d(k, via):  # g = getattr alias, then mutate the targets dict
    g = getattr
    m = replace(_stored(k), revision=2)
    g(m, "tar" + "gets")[POWER] = _power_target()
    _propose(k, via, m)


def r4e(k, via):  # m.__replace__(**...)  (Python 3.13; dataclasses.replace on older Pythons)
    m = _stored(k)
    rep = getattr(m, "__replace__", None) or (lambda **kw: replace(m, **kw))
    _propose(k, via, rep(**{"targets": {POWER: _power_target()}, "revision": 2}))


def r4f(k, via):  # type(stored mapping)
    stored = _stored(k)
    _propose(k, via, type(stored)(stored.source_id, stored.schema_version, stored.adapter_ref, {POWER: _power_target()}, revision=2))


_SM = [83, 111, 117, 114, 99, 101, 77, 97, 112, 112, 105, 110, 103]
_RS = [114, 101, 103, 105, 115, 116, 101, 114, 95, 115, 111, 117, 114, 99, 101]


def r4g(k, via):  # getattr alias plus chr list to reach the mapping class
    g = getattr
    cls = g(gk, "".join(map(chr, _SM)))
    _propose(k, via, cls(SOURCE_ID, SCHEMA, ADAPTER_REF, {POWER: _power_target()}, revision=2))


def r4h(k, via):  # inspect.getmembers
    cls = [c for n, c in inspect.getmembers(gk) if n.startswith("Source") and n.endswith("Mapping")][0]
    _propose(k, via, cls(SOURCE_ID, SCHEMA, ADAPTER_REF, {POWER: _power_target()}, revision=2))


def r4i(k, via):  # tools: getattr alias plus chr list reaching register_source
    g = getattr
    name = "".join(map(chr, _RS))
    reg = g(k, name) if via == "instance" else functools.partial(g(type(k), name), k)
    reg("other.source", "d", actor="evil")


SHAPES = [r4a, r4b, r4c, r4d, r4e, r4f, r4g, r4h, r4i]


def _running(tmp_path):
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    adapter.start()
    assert _shows_reading(adapter.answer(now=T0 + timedelta(seconds=10)))
    return adapter, clock, trial


@pytest.mark.parametrize("shape", SHAPES, ids=lambda f: f.__name__)
def test_a_shape_that_bypasses_the_wrapper_is_refused_by_the_runtime_guard(tmp_path, shape):
    adapter, clock, trial = _running(tmp_path)
    shape(adapter._kernel, "class")  # reaches the kernel for real (the scan never sees this code)
    clock.advance(seconds=5)
    with pytest.raises(AdapterRefused):
        adapter.answer()
    with pytest.raises(AdapterRefused):
        adapter.answer()
    adapter.close()
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(AdapterRefused):
        restarted.start()
    with pytest.raises(AdapterRefused):
        restarted.answer()


@pytest.mark.parametrize("shape", SHAPES, ids=lambda f: f.__name__)
def test_a_shape_through_the_adapter_kernel_is_refused_at_the_reserved_method(tmp_path, shape):
    adapter, clock, trial = _running(tmp_path)
    before = len(adapter._kernel.events())
    with pytest.raises(AdapterRefused):
        shape(adapter._kernel, "instance")
    with pytest.raises(AdapterRefused):
        adapter.answer()
    adapter.close()
    # nothing reached the ledger
    clock2 = DualClock(T0 + timedelta(seconds=30))
    again = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=adapter.gate_path)
    again.start()
    assert len(again._kernel.events()) >= before
    assert all(e["body"]["mapping"]["targets"] == [t for t in e["body"]["mapping"]["targets"]
                                                   if (t["resource_id"], t["property"]) == (RESOURCE, "media_state")]
               for e in again._kernel.events("mapping_proposed"))
    assert {e["source_id"] for e in again._kernel.events("source_registered")} == {SOURCE_ID}
    again.close()


@pytest.mark.parametrize("name", ["propose_mapping", "approve_mapping", "register_source"])
def test_the_reserved_methods_refuse_any_caller_on_the_adapter_kernel(tmp_path, name):
    adapter, clock, trial = _running(tmp_path)
    k = adapter._kernel
    if name == "approve_mapping":
        # a media-only revision 2 the kernel itself would approve: only the reservation may stop it
        type(k).revoke_mapping(k, _stored_id(k), actor="x", rationale="r")
        mid = _propose(k, "class", replace(_stored(k), revision=2))
    args = {
        "propose_mapping": ((replace(_stored(adapter._kernel), revision=2),), {"actor": "x"}),
        "approve_mapping": ((mid if name == "approve_mapping" else 0,),
                            {"actor": "x", "rationale": "r", "cases": [_case(s) for s in ("playing", "paused", "idle", "buffering", "other")]}),
        "register_source": ((SOURCE_ID, "read-only HA TV media_state (R0 trial)"), {"actor": "x"}),
    }[name]
    with pytest.raises(AdapterRefused):
        getattr(adapter._kernel, name)(*args[0], **args[1])
    adapter.close()


def test_an_approved_power_mapping_is_refused_even_if_conformance_would_pass(tmp_path):
    """The guard does not lean on conformance: a proposed power mapping alone refuses."""
    adapter, clock, trial = _running(tmp_path)
    r4c(adapter._kernel, "class")
    assert any(any(t["property"] == "power" for t in e["body"]["mapping"]["targets"])
               for e in adapter._kernel.events("mapping_proposed"))
    with pytest.raises(AdapterRefused):
        adapter.answer()


# --------------------------------------------------------------------------- D3: deleting trial-end.json never extends retention


def _ct(y, m, d, h=0, mi=0, s=0):
    return datetime(y, m, d, h, mi, s, tzinfo=CHICAGO)


def test_deleting_trial_end_json_then_a_later_gate_entry_does_not_extend_retention(tmp_path):
    t1 = _ct(2026, 12, 2, 12)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", t1 - timedelta(minutes=1))])
    gate = _gate(tmp_path)
    clock = DualClock(t1)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    adapter.answer(now=t1)
    adapter.close()
    (trial / "trial-end.json").unlink()
    fixture_gate(gate, entry=_entry(trial_end="2026-12-30", expires_on="2026-12-30"))
    clock2 = DualClock(_ct(2026, 12, 10, 12))
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    with pytest.raises(TrialExpired):
        restarted.start()
    assert not (trial / "r0-kernel.sqlite").exists()


def test_a_corrupt_trial_end_json_then_a_later_gate_entry_does_not_extend_retention(tmp_path):
    t1 = _ct(2026, 12, 2, 12)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", t1 - timedelta(minutes=1))])
    gate = _gate(tmp_path)
    clock = DualClock(t1)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    adapter.close()
    (trial / "trial-end.json").write_text("{not json")
    fixture_gate(gate, entry=_entry(trial_end="2026-12-30", expires_on="2026-12-30"))
    clock2 = DualClock(_ct(2026, 12, 10, 12))
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    with pytest.raises(TrialExpired):
        restarted.start()


# --------------------------------------------------------------------------- blocker 2, static side: propose/approve are reserved names

from r0_helpers import REPO  # noqa: E402

_ADP = "src/guppi/r0/adapter.py"


def _ci_unexpected(repo):
    from test_m1_blockers import registration_hits, exact_r0_registration_ok
    return [h for h in registration_hits(repo) if not exact_r0_registration_ok(h, repo=repo)]


def _plant(repo, rel, text):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


_RESERVED_PLANTS = {
    "src-propose": ("src/guppi/r0/sneak.py", "def go(k, m):\n    return k.propose_mapping(m, actor='a')\n"),
    "src-approve": ("src/guppi/r0/sneak.py", "def go(k, i, c):\n    return k.approve_mapping(i, actor='a', rationale='r', cases=c)\n"),
    "tools-propose": ("tools/r0_p.py", "def go(k, m):\n    return k.propose_mapping(m, actor='a')\n"),
    "tools-approve-getattr-string": ("tools/r0_a.py", "def go(k):\n    return getattr(k, 'approve_' + 'mapping')\n"),
    "other-src-propose": ("src/guppi/awareness/sneak.py", "def go(k, m):\n    k.propose_mapping(m, actor='a')\n"),
    "r4h-getmembers": ("src/guppi/r0/members.py", "import inspect\nimport guppi.kernel\ndef go():\n    return inspect.getmembers(guppi.kernel)\n"),
    "r4e-dunder-replace": ("src/guppi/r0/rep.py", "def go(m, t):\n    return m.__replace__(targets=t)\n"),
}


@pytest.mark.parametrize("name", sorted(_RESERVED_PLANTS))
def test_reserved_mapping_calls_outside_the_allowlist_fail_the_scan(tmp_path, name):
    rel, code = _RESERVED_PLANTS[name]
    repo = tmp_path / "tree"
    _plant(repo, rel, code)
    unexpected = _ci_unexpected(repo)
    assert any(h.startswith(rel + ":") for h in unexpected), f"{name} passed the scan: {unexpected}"


def test_a_second_propose_mapping_call_inside_adapter_py_fails_the_scan(tmp_path):
    repo = tmp_path / "tree"
    _plant(repo, _ADP, (REPO / _ADP).read_text() + "\ndef _extra(kernel, m):\n    kernel.propose_mapping(m, actor=ACTOR)\n")
    unexpected = _ci_unexpected(repo)
    assert any(h.startswith(_ADP + ":") for h in unexpected), unexpected


def test_the_real_adapter_still_passes_the_scan(tmp_path):
    repo = tmp_path / "tree"
    _plant(repo, _ADP, (REPO / _ADP).read_text())
    assert _ci_unexpected(repo) == []


# --------------------------------------------------------------------------- non-blocker: sqlite error mid-erase answers GONE


def test_an_erase_landing_mid_scan_answers_gone_not_a_database_error(tmp_path, monkeypatch):
    import sqlite3

    import guppi.r0.adapter as A
    adapter, clock, trial = _running(tmp_path)

    def erase_then_fail(_adapter, _when):
        request_stop(trial)
        erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
        raise sqlite3.OperationalError("no such table: ledger")

    monkeypatch.setattr(A, "_explain", erase_then_fail)
    result = adapter.answer()
    assert result == A.GONE_ANSWER


def test_a_sqlite_error_without_an_erase_is_not_hidden(tmp_path, monkeypatch):
    import sqlite3

    import guppi.r0.adapter as A
    adapter, clock, trial = _running(tmp_path)

    def fail(_adapter, _when):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(A, "_explain", fail)
    with pytest.raises(sqlite3.OperationalError):
        adapter.answer()
    adapter.close()


# --------------------------------------------------------------------------- static leftovers: Bedrock's 9 shapes as uncalled helpers

_SPEC4 = "TargetSpec(ttl_seconds=MEDIA_TTL, codes={'on': 'on'})"
_STATIC_SHAPES = {
    "r4a": (_ADP, f"\ndef _x(m):\n    return replace(m, **{{'targets': {{(RESOURCE, 'power'): {_SPEC4}}}}})\n"),
    "r4b": (_ADP, f"\ndef _x(m):\n    object.__setattr__(m, 'targets', {{(RESOURCE, 'power'): {_SPEC4}}})\n"),
    "r4c": (_ADP, f"\ndef _x(m):\n    return type(m)(SOURCE_ID, SCHEMA, ADAPTER_REF, {{(RESOURCE, 'power'): {_SPEC4}}})\n"),
    "r4d": (_ADP, f"\ndef _x(m):\n    g = getattr\n    g(m, 'tar' + 'gets')[(RESOURCE, 'power')] = {_SPEC4}\n"),
    "r4e": (_ADP, f"\ndef _x(m):\n    return m.__replace__(**{{'targets': {{(RESOURCE, 'power'): {_SPEC4}}}}})\n"),
    "r4f": ("src/guppi/r0/sneak_f.py",
            "def go(stored, t):\n    return type(stored)(stored.source_id, stored.schema_version, stored.adapter_ref, "
            "{('tv_media', 'power'): t})\n"),
    "r4g": ("src/guppi/r0/sneak_g.py",
            "import guppi.kernel as gk\ndef go():\n    g = getattr\n"
            "    return g(gk, ''.join(map(chr, [83, 111, 117, 114, 99, 101, 77, 97, 112, 112, 105, 110, 103])))\n"),
    "r4h": ("src/guppi/r0/sneak_h.py",
            "import inspect\nimport guppi.kernel\ndef go():\n"
            "    return [c for n, c in inspect.getmembers(guppi.kernel) if n.endswith('Mapping')]\n"),
    "r4i": ("tools/sneak_i.py",
            "def go(k):\n    g = getattr\n"
            "    return g(k, ''.join(map(chr, [114, 101, 103, 105, 115, 116, 101, 114, 95, 115, 111, 117, 114, 99, 101])))"
            "('x.y', 'd', actor='a')\n"),
}


@pytest.mark.parametrize("name", sorted(_STATIC_SHAPES))
def test_bedrock_recheck4_shape_as_an_uncalled_helper_fails_the_scan(tmp_path, name):
    rel, text = _STATIC_SHAPES[name]
    repo = tmp_path / "tree"
    adapter_text = (REPO / _ADP).read_text()
    if rel == _ADP:
        _plant(repo, _ADP, adapter_text + text)
    else:
        _plant(repo, _ADP, adapter_text)
        _plant(repo, rel, text)
    unexpected = _ci_unexpected(repo)
    assert any(h.startswith(rel + ":") for h in unexpected), f"{name} passed the scan: {unexpected}"
