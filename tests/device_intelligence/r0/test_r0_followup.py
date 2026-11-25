"""R0 follow-up (after #31 / #35): carried should-fixes and mutation survivors.

Written by GUPPI Lead's builder from the repo and Bedrock's delta-r3.md / hidden4-results.md outcome text only; no hidden case,
harness or probe file was opened.  Offline and synthetic: no socket, no Home Assistant, no device, no household data.  A passing
test authorizes nothing.

* S1 (delta-r3): receiver.lock is opened through the held trial-folder handle (``O_NOFOLLOW`` folder open first), so a folder
  swapped to a symlink between the K-R0-8 check and the lock gets nothing written through the link.  Red first.
* S2 (delta-r3): ``python -m guppi.r0 check-home`` is a go-live check that refuses when the home folder (or ~/guppi-r0) resolves
  through a symlink, where K-R0-9 would refuse every start.  Red first.
* H4-32 (hidden set 4): spec 3.4 says what the code does: a ``host_only_cidrs`` of the wrong JSON type is ``config``; a string or
  list of strings that does not parse, does not narrow, or is empty is ``bind``.  The spec sentence is red first; the behaviour
  pins pass before and after (no code change for H4-32).
* K-R0-8 dangling symlink and K-R0-9 intermediate walk: ``_symlinked_trial_path`` alone flags a dangling link (``is_dir()`` is not
  what refuses it), and the intermediate-folder walk alone flags a symlinked middle folder when the parent-realpath check is
  neutralised (hidden4 M02 / M10, survivors on the full suite because the realpath check also catches them).
* Adapter survivors: ``_require_live_entry`` refuses cleanly (AdapterRefused, never TypeError) when the gate loses its entry
  after start; every reserved governance write on the kernel instance refuses, with and without ``on_refuse``; and
  ``_remember_end`` ignores an entry with no trial end.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

from r0_adapter_util import DualClock, T0 as AT0, fixture_gate, inbox_row, write_inbox
from r0_helpers import REPO
from r0_receiver_util import T0, make_trial

from guppi.kernel import EvidenceKernel
from guppi.r0 import __main__ as r0_cli
from guppi.r0 import adapter as A
from guppi.r0 import receiver as R

SPEC = REPO / "docs" / "integration" / "R0-TV-READONLY-SPEC.md"
RESERVED_TEXT = "governance writes are reserved on the R0 kernel"
MISSING_TEXT = "owner exception is missing or invalid"


# --------------------------------------------------------------------------- S1: lock through the held folder

def _swap_to_link(paths, tmp_path):
    trial = paths["trial"]
    real = tmp_path / "trial-real"
    os.rename(trial, real)
    trial.symlink_to(real, target_is_directory=True)
    return real


def test_s1_a_folder_swapped_to_a_symlink_after_the_check_gets_no_lock_file_through_the_link(tmp_path, monkeypatch):
    """The swap lands between ``_symlinked_trial_path`` (simulated as passing) and the lock: nothing is created in the target."""
    paths = make_trial(tmp_path)
    real = _swap_to_link(paths, tmp_path)
    monkeypatch.setattr(R, "_symlinked_trial_path", lambda trial_dir: False)
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    assert sorted(os.listdir(real)) == []                     # no receiver.lock through the link
    assert not paths["erasures"].exists()


def test_s1_trial_lock_never_creates_a_lock_through_a_symlinked_folder(tmp_path):
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(R.RefuseToStart) as info:
        with R.trial_lock(link):
            pass
    assert info.value.word == "lock"
    assert sorted(os.listdir(real)) == []


def test_s1_the_lock_is_still_exclusive_and_lives_in_the_trial_folder(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        assert (paths["trial"] / R.LOCK_NAME).is_file() and not (paths["trial"] / R.LOCK_NAME).is_symlink()
        with pytest.raises(R.RefuseToStart) as info:
            R.Receiver.from_config(paths["cfg_path"], now=T0)
        assert info.value.word == "lock"
        with pytest.raises(R.RefuseToStart) as info:
            with R.trial_lock(paths["trial"]):
                pass
        assert info.value.word == "lock"
    finally:
        rec.close()
    with R.trial_lock(paths["trial"]):                         # released on close
        pass


def test_s1_a_missing_trial_folder_still_refuses_the_lock(tmp_path):
    with pytest.raises(R.RefuseToStart) as info:
        with R.trial_lock(tmp_path / "absent"):
            pass
    assert info.value.word == "lock"
    assert not (tmp_path / "absent").exists()


# --------------------------------------------------------------------------- S2: go-live home check

def _check_home(home: Path, monkeypatch, capsys):
    """In process (the DI-0 offline guard refuses subprocesses): the CLI's exit code and stdout with HOME set to ``home``."""
    monkeypatch.setenv("HOME", str(home))
    code = r0_cli.main(["check-home"])
    return code, capsys.readouterr().out.strip()


def test_s2_check_home_passes_for_a_plain_home(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    assert _check_home(home, monkeypatch, capsys) == (0, "check-home: ok (no symlink in the home folder or ~/guppi-r0)")
    assert sorted(os.listdir(home)) == []                       # the check writes nothing


def test_s2_check_home_refuses_a_home_that_resolves_through_a_symlink(tmp_path, monkeypatch, capsys):
    real = tmp_path / "real-home"
    real.mkdir()
    link = tmp_path / "home"
    link.symlink_to(real, target_is_directory=True)
    assert _check_home(link, monkeypatch, capsys) == (2, "check-home: refuse: the home folder or ~/guppi-r0 resolves through a "
                                                         "symlink, so R0 would refuse every start (K-R0-9)")
    assert sorted(os.listdir(real)) == []                       # the check writes nothing


def test_s2_check_home_refuses_a_symlinked_trial_root(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (home / "guppi-r0").symlink_to(elsewhere, target_is_directory=True)
    code, out = _check_home(home, monkeypatch, capsys)
    assert code == 2 and out.startswith("check-home: refuse:")


# --------------------------------------------------------------------------- H4-32: spec 3.4 words for host_only_cidrs

@pytest.mark.parametrize("value, word", [
    (5, "config"), ({"a": "192.168.56.0/25"}, "config"), (["192.168.56.0/25", 7], "config"), (None, "config"),
    ("not-a-cidr", "bind"), ("192.168.56.1/24", "bind"), (["192.168.57.0/24"], "bind"), ([], "bind"), ("10.0.0.0/8", "bind"),
])
def test_h4_32_host_only_cidrs_refusal_words(tmp_path, value, word):
    paths = make_trial(tmp_path, extra={"host_only_cidrs": value})
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == word
    assert sorted(os.listdir(paths["trial"])) == []


def test_h4_32_spec_3_4_states_the_split_the_code_makes():
    text = " ".join(SPEC.read_text().split())
    assert "a malformed `host_only_cidrs` is `config`" not in text
    assert ("a `host_only_cidrs` of the wrong JSON type (not a string and not a list of strings) is `config`; a string or list of "
            "strings that does not parse as an IPv4 CIDR, does not narrow those ranges, or is an empty list is `bind`") in text


# --------------------------------------------------------------------------- K-R0-8 dangling link, K-R0-9 intermediate walk

def test_k_r0_8_a_dangling_symlinked_trial_folder_is_flagged_by_the_symlink_check_itself(tmp_path):
    link = tmp_path / "trial"
    link.symlink_to(tmp_path / "missing", target_is_directory=True)
    assert R._symlinked_trial_path(link) is True
    assert R._symlinked_trial_path(tmp_path / "plain-missing") is False      # a missing entry is not a symlink


def test_k_r0_9_the_intermediate_walk_alone_flags_a_symlinked_middle_folder(tmp_path, monkeypatch):
    """With the parent-realpath check neutralised, only the walk from ~/guppi-r0 down can see the symlinked middle folder."""
    root = Path.home() / "guppi-r0"
    root.mkdir()
    real_mid = tmp_path / "real-mid"
    (real_mid / "trial-x").mkdir(parents=True)
    (root / "mid").symlink_to(real_mid, target_is_directory=True)
    monkeypatch.setattr(R.os.path, "realpath", lambda p, *a, **k: os.path.abspath(p))
    assert R._symlinked_trial_path(root / "mid" / "trial-x") is True
    (root / "plain" / "trial-y").mkdir(parents=True)
    assert R._symlinked_trial_path(root / "plain" / "trial-y") is False


# --------------------------------------------------------------------------- adapter survivors

def _started(tmp_path):
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", AT0)])
    clock = DualClock(AT0)
    adapter = A.Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"))
    adapter.start()
    return adapter


def test_require_live_entry_refuses_cleanly_when_the_gate_loses_its_entry_after_start(tmp_path):
    adapter = _started(tmp_path)
    assert not isinstance(adapter.answer(now=AT0 + timedelta(seconds=10)), str)
    gate = json.loads(adapter.gate_path.read_text())
    gate["owner_exceptions"] = []
    adapter.gate_path.write_text(json.dumps(gate))
    with pytest.raises(A.AdapterRefused) as info:
        adapter._require_live_entry()
    assert str(info.value) == MISSING_TEXT
    with pytest.raises(A.AdapterRefused) as info:
        adapter.answer(now=AT0 + timedelta(seconds=20))
    assert str(info.value) == MISSING_TEXT


@pytest.mark.parametrize("method, args", [
    ("register_source", ("x.other", "d")), ("register_resource", (None,)), ("propose_mapping", (None,)),
    ("approve_mapping", (1,)), ("revoke_mapping", (1,)),
])
def test_every_reserved_governance_write_on_the_instance_refuses_and_fails_the_adapter_closed(tmp_path, method, args):
    adapter = _started(tmp_path)
    kernel = adapter._kernel
    with pytest.raises(A.AdapterRefused) as info:
        getattr(kernel, method)(*args, actor=A.ACTOR)
    assert str(info.value) == RESERVED_TEXT
    with pytest.raises(A.AdapterRefused) as info:
        adapter.answer(now=AT0 + timedelta(seconds=10))
    assert str(info.value) == RESERVED_TEXT


def test_reserved_writes_refuse_without_an_on_refuse_callback(tmp_path):
    clock = DualClock(AT0)
    kernel = EvidenceKernel(tmp_path / "k.sqlite", clock, {A.ADAPTER_REF: A.InboxParser()})
    try:
        A._ensure_registered(kernel)
        for method in ("register_source", "register_resource", "propose_mapping", "approve_mapping", "revoke_mapping"):
            with pytest.raises(A.AdapterRefused) as info:
                getattr(kernel, method)(None)
            assert str(info.value) == RESERVED_TEXT
    finally:
        kernel.close()


def test_remember_end_ignores_an_entry_without_a_trial_end(tmp_path):
    adapter = _started(tmp_path)
    before = adapter._earliest_end
    assert before is not None and before.get("trial_end")
    adapter._remember_end(None)
    adapter._remember_end({"trial_end": None})
    adapter._remember_end({})
    assert adapter._earliest_end == before
    adapter._earliest_end = None
    adapter._remember_end({"trial_end": None})
    assert adapter._earliest_end is None


# --------------------------------------------------------------------------- mutation gaps found by the follow-up run
# (R0_MUT_ONLY=receiver.py / __main__.py on the S1 and CLI lines; see the pull request body)

def _open_fds() -> int:
    return len(os.listdir("/proc/self/fd"))


def test_s1_trial_lock_closes_its_folder_handle_after_use(tmp_path):
    paths = make_trial(tmp_path)
    before = _open_fds()
    for _ in range(3):
        with R.trial_lock(paths["trial"]):
            pass
    assert _open_fds() == before


def test_s1_a_refused_lock_leaves_no_handle_open(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        before = _open_fds()
        for _ in range(3):
            with pytest.raises(R.RefuseToStart) as info:
                with R.trial_lock(paths["trial"]):
                    pass
            assert info.value.word == "lock"
        assert _open_fds() == before
    finally:
        rec.close()


def test_a_receiver_log_that_is_a_symlink_refuses_the_start_and_is_not_followed(tmp_path):
    paths = make_trial(tmp_path)
    target = tmp_path / "elsewhere.log"
    target.write_text("")
    os.chmod(target, 0o600)
    paths["log"].symlink_to(target)
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "log"
    assert target.read_text() == ""


def test_erase_trial_cli_reports_a_failed_erase_with_exit_1(tmp_path, monkeypatch, capsys):
    from guppi.r0 import erase as E

    def failed(trial_dir, *, erasures_log=None):
        raise E.EraseTrialFailed("disk said no")
    monkeypatch.setattr(E, "erase_trial", failed)
    assert r0_cli.main(["erase-trial", str(tmp_path / "trial")]) == 1
    out = capsys.readouterr()
    assert out.err.strip() == "erase failed: disk said no" and out.out == ""


def test_erase_trial_cli_reports_a_refused_erase_with_exit_2(tmp_path, monkeypatch, capsys):
    from guppi.r0 import erase as E

    def refused(trial_dir, *, erasures_log=None):
        raise E.EraseTrialError("no KILL file: run r0 stop first")
    monkeypatch.setattr(E, "erase_trial", refused)
    assert r0_cli.main(["erase-trial", str(tmp_path / "trial")]) == 2
    out = capsys.readouterr()
    assert out.err.strip() == "no KILL file: run r0 stop first" and out.out == ""


def test_erase_trial_cli_prints_the_erase_record(tmp_path, monkeypatch, capsys):
    from guppi.r0 import erase as E
    seen = {}

    def done(trial_dir, *, erasures_log=None):
        seen["args"] = (trial_dir, erasures_log)
        return {"files_removed": 3, "records_removed": 7, "bytes": 512, "ts": "2026-11-25T12:00:00Z"}
    monkeypatch.setattr(E, "erase_trial", done)
    log = tmp_path / "erasures.log"
    assert r0_cli.main(["erase-trial", str(tmp_path / "trial"), "--erasures-log", str(log)]) == 0
    out = capsys.readouterr()
    assert out.out.strip() == "erased files=3 records=7 bytes=512 ts=2026-11-25T12:00:00Z" and out.err == ""
    assert seen["args"] == (tmp_path / "trial", log)


# --------------------------------------------------------------------------- Bedrock follow-ups review, fix round 1
# (a) S1 parent gap: a folder between ~/guppi-r0 and the trial, or ~/guppi-r0 itself, swapped to a symlink after the K-R0-9 check.

def _home_trial(tmp_path):
    """A trial folder at ~/guppi-r0/mid/trial-x (the go-live layout) and a config that names it."""
    trial = Path.home() / "guppi-r0" / "mid" / "trial-x"
    trial.mkdir(parents=True)
    os.chmod(trial, 0o700)
    paths = make_trial(tmp_path, extra={"trial_dir": str(trial)})
    return trial, paths


def _evil_copy(tmp_path, rel: str) -> Path:
    """An attacker folder laid out like ``rel`` (under ~), with an empty trial folder at the end."""
    evil = tmp_path / "evil"
    (evil / rel).mkdir(parents=True)
    return evil


def _swap(link: Path, target: Path, keep: Path) -> None:
    os.rename(link, keep)
    link.symlink_to(target, target_is_directory=True)


def _swap_after_first_check(monkeypatch, do_swap):
    real = R._symlinked_trial_path
    calls = []

    def checked(trial_dir):
        calls.append(trial_dir)
        result = real(trial_dir)
        if len(calls) == 1:
            do_swap()                                      # the race: right after the K-R0-8/9 check passed
        return result
    monkeypatch.setattr(R, "_symlinked_trial_path", checked)
    return calls


def test_s1_a_middle_folder_swapped_after_the_check_refuses_and_writes_nothing_through_the_link(tmp_path, monkeypatch):
    trial, paths = _home_trial(tmp_path)
    mid = trial.parent
    evil = _evil_copy(tmp_path, "mid-evil/trial-x")
    _swap_after_first_check(monkeypatch, lambda: _swap(mid, evil / "mid-evil", tmp_path / "mid-kept"))
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    assert sorted(os.listdir(evil / "mid-evil" / "trial-x")) == []           # no receiver.lock in the attacker's folder
    assert sorted(os.listdir(tmp_path / "mid-kept" / "trial-x")) == []


def test_s1_the_trial_root_swapped_after_the_check_refuses_and_writes_nothing_through_the_link(tmp_path, monkeypatch):
    trial, paths = _home_trial(tmp_path)
    root = Path.home() / "guppi-r0"
    evil = _evil_copy(tmp_path, "root-evil/mid/trial-x")
    _swap_after_first_check(monkeypatch, lambda: _swap(root, evil / "root-evil", tmp_path / "root-kept"))
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    assert sorted(os.listdir(evil / "root-evil" / "mid" / "trial-x")) == []


def test_s1_a_folder_opened_through_a_link_and_swapped_back_is_refused(tmp_path, monkeypatch):
    """The swap-back variant: the open goes through a link and the link is removed again before the re-check.  The held handle is
    not the folder at the path any more, so the start refuses."""
    trial, paths = _home_trial(tmp_path)
    mid = trial.parent
    evil = _evil_copy(tmp_path, "mid-evil/trial-x")
    real_open = R._open_dir

    def open_through_link(trial_dir, word="config"):
        _swap(mid, evil / "mid-evil", tmp_path / "mid-kept")
        try:
            return real_open(trial_dir, word)
        finally:
            os.unlink(mid)
            os.rename(tmp_path / "mid-kept", mid)
    monkeypatch.setattr(R, "_open_dir", open_through_link)
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    assert sorted(os.listdir(evil / "mid-evil" / "trial-x")) == []
    assert sorted(os.listdir(trial)) == []


def _two_swaps(monkeypatch, mid: Path, evil_mid: Path, kept: Path) -> dict:
    """Bedrock delta-1 S1 case 4/5: a link is swapped in for the open and kept through the identity stat (swap one), then swapped
    back out just before the K-R0-8/9 re-check (swap two), so the path check and the identity check both pass."""
    real_open, real_check = R._open_dir, R._symlinked_trial_path
    state = {"in": False, "rechecks": 0}

    def open_through_link(trial_dir, word="config"):
        _swap(mid, evil_mid, kept)
        state["in"] = True
        return real_open(trial_dir, word)

    def recheck(trial_dir):
        if state["in"]:
            os.unlink(mid)
            os.rename(kept, mid)
            state["in"] = False
            state["rechecks"] += 1
        return real_check(trial_dir)
    monkeypatch.setattr(R, "_open_dir", open_through_link)
    monkeypatch.setattr(R, "_symlinked_trial_path", recheck)
    return state


def test_s1_two_swaps_around_the_identity_check_are_refused_at_start(tmp_path, monkeypatch):
    """The held handle is walked up with '..' and each folder must be the one at the path, so a handle on the attacker's folder is
    refused even when every path check passes."""
    trial, paths = _home_trial(tmp_path)
    evil = _evil_copy(tmp_path, "mid-evil/trial-x")
    state = _two_swaps(monkeypatch, trial.parent, evil / "mid-evil", tmp_path / "mid-kept")
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    assert state["rechecks"] == 1                                            # the scenario really ran: swapped in, then back out
    assert sorted(os.listdir(evil / "mid-evil" / "trial-x")) == []           # no receiver.lock in the attacker's folder
    assert sorted(os.listdir(trial)) == []


def test_s1_two_swaps_around_the_identity_check_are_refused_by_trial_lock(tmp_path, monkeypatch):
    trial, _paths = _home_trial(tmp_path)
    evil = _evil_copy(tmp_path, "mid-evil/trial-x")
    state = _two_swaps(monkeypatch, trial.parent, evil / "mid-evil", tmp_path / "mid-kept")
    with pytest.raises(R.RefuseToStart) as info:
        with R.trial_lock(trial):
            pass
    assert info.value.word == "lock"
    assert state["rechecks"] == 1
    assert sorted(os.listdir(evil / "mid-evil" / "trial-x")) == []
    assert sorted(os.listdir(trial)) == []


def test_s1_the_upward_walk_accepts_the_real_folder_and_closes_its_handles(tmp_path):
    trial, _paths = _home_trial(tmp_path)
    before = set(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else None
    dfd = R._open_checked_dir(trial, "lock")
    try:
        assert R._held_at_path(dfd, trial)
        assert not R._held_at_path(dfd, trial.parent)                       # the handle is not its own parent
    finally:
        os.close(dfd)
    if before is not None:
        assert set(os.listdir("/proc/self/fd")) == before                    # every '..' handle of the walk was closed


def test_s1_the_upward_walk_fails_closed_when_a_folder_cannot_be_read(tmp_path, monkeypatch):
    trial, _paths = _home_trial(tmp_path)
    dfd = R._open_dir(trial, "lock")
    try:
        real_lstat = os.lstat

        def broken(p, *a, **k):
            if Path(p) == trial.parent:
                raise PermissionError(13, "denied")
            return real_lstat(p, *a, **k)
        monkeypatch.setattr(R.os, "lstat", broken)
        assert R._held_at_path(dfd, trial) is False
    finally:
        os.close(dfd)


def test_s1_the_upward_walk_stops_at_the_home_folder(tmp_path, monkeypatch):
    """The walk compares the trial folder, the folders between, ~/guppi-r0 and the home folder, and nothing above home: a folder
    above home that cannot be read does not refuse, and exactly one '..' is opened per step up to home."""
    trial, _paths = _home_trial(tmp_path)
    dfd = R._open_dir(trial, "lock")
    above = Path(os.path.abspath(Path.home())).parent
    real_lstat, real_open = os.lstat, os.open
    ups = []

    def lstat(p, *a, **k):
        if Path(p) == above:
            raise PermissionError(13, "denied")
        return real_lstat(p, *a, **k)

    def opener(p, flags, *a, **k):
        if p == "..":
            ups.append(p)
        return real_open(p, flags, *a, **k)
    monkeypatch.setattr(R.os, "lstat", lstat)
    monkeypatch.setattr(R.os, "open", opener)
    try:
        assert R._held_at_path(dfd, trial) is True
    finally:
        monkeypatch.undo()
        os.close(dfd)
    assert len(ups) == 3                    # trial-x -> mid -> guppi-r0 -> home: three steps up, none past home


def test_s1_the_path_check_fails_closed_when_the_home_folder_cannot_be_found(monkeypatch, tmp_path):
    def no_home():
        raise RuntimeError("Could not determine home directory.")
    monkeypatch.setattr(R.Path, "home", staticmethod(no_home))
    assert R._symlinked_trial_path(tmp_path / "trial") is True


def test_s1_trial_lock_refuses_a_symlinked_middle_folder_or_root(tmp_path):
    trial, _paths = _home_trial(tmp_path)
    mid = trial.parent
    evil = _evil_copy(tmp_path, "mid-evil/trial-x")
    _swap(mid, evil / "mid-evil", tmp_path / "mid-kept")
    with pytest.raises(R.RefuseToStart) as info:
        with R.trial_lock(trial):
            pass
    assert info.value.word == "lock"
    assert sorted(os.listdir(evil / "mid-evil" / "trial-x")) == []
    os.unlink(mid)
    os.rename(tmp_path / "mid-kept", mid)
    root = Path.home() / "guppi-r0"
    evil2 = _evil_copy(tmp_path / "two", "root-evil/mid/trial-x")
    _swap(root, evil2 / "root-evil", tmp_path / "root-kept")
    with pytest.raises(R.RefuseToStart) as info:
        with R.trial_lock(trial):
            pass
    assert info.value.word == "lock"
    assert sorted(os.listdir(evil2 / "root-evil" / "mid" / "trial-x")) == []


def test_s1_a_plain_home_trial_still_starts_and_locks(tmp_path):
    trial, paths = _home_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        assert (trial / R.LOCK_NAME).is_file()
    finally:
        rec.close()
    with R.trial_lock(trial):
        pass


# (b) check-home with no home folder: a clean refusal, never a traceback.

@pytest.mark.parametrize("error", [RuntimeError("Could not determine home directory."), KeyError("HOME")])
def test_s2_check_home_refuses_cleanly_when_the_home_folder_cannot_be_found(monkeypatch, capsys, error):
    def no_home(*_a, **_k):
        raise error
    monkeypatch.setattr(r0_cli.Path, "home", classmethod(no_home))
    assert r0_cli.main(["check-home"]) == 2
    out = capsys.readouterr()
    assert out.out.strip() == "check-home: refuse: the home folder cannot be found, so R0 would refuse every start"
    assert out.err == ""


def test_runbook_says_to_run_check_home_as_the_receiver_user():
    text = (REPO / "docs" / "integration" / "R0-TV-OWNER-RUNBOOK.md").read_text()
    assert "as the same user, with the same environment, that runs the receiver" in " ".join(text.split())


def test_spec_s1_bullet_covers_parent_folders():
    text = " ".join((REPO / "docs" / "integration" / "R0-TV-READONLY-SPEC.md").read_text().split())
    assert "re-checks the folders between `~/guppi-r0` and the trial folder, and `~/guppi-r0` itself, after it opens the folder" in text


def test_spec_s1_states_the_upward_walk_and_its_remaining_limit():
    text = " ".join((REPO / "docs" / "integration" / "R0-TV-READONLY-SPEC.md").read_text().split())
    assert "walks up from the folder it holds with `..` (through the handle, never by path)" in text
    assert "two swaps (a link kept through the open and the identity check, then removed before the re-check) are refused too" in text
    assert "Remaining limit, stated precisely" in text
    assert "several times" not in text


# (c) the refusal words for a trial folder that cannot be opened, pinned (decided by GUPPI Lead, Nov 25: `config` at start).

def _deny_dir_open(monkeypatch, trial: Path):
    real_open = R.os.open

    def guarded(path, flags, *a, **k):
        if str(path) == str(trial) and flags & os.O_DIRECTORY:
            raise PermissionError(13, "Permission denied", str(path))
        return real_open(path, flags, *a, **k)
    monkeypatch.setattr(R.os, "open", guarded)


def test_an_unopenable_trial_folder_refuses_config_at_start(tmp_path, monkeypatch):
    """Mode 000 / 100 (no read): the start refuses with ``config`` (was ``lock`` before S1)."""
    paths = make_trial(tmp_path)
    _deny_dir_open(monkeypatch, paths["trial"])
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    assert sorted(os.listdir(paths["trial"])) == []


def test_trial_lock_on_an_unreadable_trial_folder_refuses_lock(tmp_path, monkeypatch):
    """Mode 300 (write and search, no read): ``trial_lock`` now refuses with ``lock`` (it used to take the lock by path)."""
    paths = make_trial(tmp_path)
    _deny_dir_open(monkeypatch, paths["trial"])
    with pytest.raises(R.RefuseToStart) as info:
        with R.trial_lock(paths["trial"]):
            pass
    assert info.value.word == "lock"
    assert sorted(os.listdir(paths["trial"])) == []


@pytest.mark.parametrize("mode,start_word,lock_word", [(0o000, "config", "lock"), (0o100, "config", "lock"), (0o300, "config", "lock")])
def test_real_folder_modes_give_the_pinned_words(tmp_path, mode, start_word, lock_word):
    """The same words from a real chmod.  As root (for example inside ``unshare -r``) permission bits do not stop the owner, so
    there the folder opens and the start succeeds; the words are pinned for an ordinary user (CI) and by the two tests above.  As
    root this test is skipped, so the counts show it did not run (Bedrock delta 2 N2)."""
    if os.geteuid() == 0:
        pytest.skip("as root (for example inside unshare -r) permission bits do not stop the owner; this runs as an ordinary user in CI")
    paths = make_trial(tmp_path)
    os.chmod(paths["trial"], mode)
    try:
        with pytest.raises(R.RefuseToStart) as info:
            R.Receiver.from_config(paths["cfg_path"], now=T0)
        assert info.value.word == start_word
        with pytest.raises(R.RefuseToStart) as info:
            with R.trial_lock(paths["trial"]):
                pass
        assert info.value.word == lock_word
    finally:
        os.chmod(paths["trial"], 0o700)


def test_s1_the_re_check_refusal_leaves_no_folder_handle_open(tmp_path):
    """Mutation gap after fix round 1 (``_open_checked_dir`` closes the handle it refuses)."""
    trial, _paths = _home_trial(tmp_path)
    mid = trial.parent
    evil = _evil_copy(tmp_path, "mid-evil/trial-x")
    _swap(mid, evil / "mid-evil", tmp_path / "mid-kept")
    before = _open_fds()
    for _ in range(3):
        with pytest.raises(R.RefuseToStart):
            with R.trial_lock(trial):
                pass
    assert _open_fds() == before


def test_s1_a_trial_folder_gone_after_the_open_refuses_with_the_callers_word(tmp_path, monkeypatch):
    """Mutation gap after fix round 1: if the path cannot be stat'ed after the open, the identity check fails closed with the
    caller's word (``config`` at start, ``lock`` for ``trial_lock``), never another error."""
    trial, paths = _home_trial(tmp_path)
    real_open = R._open_dir

    def open_then_move(trial_dir, word="config"):
        fd = real_open(trial_dir, word)
        os.rename(trial, tmp_path / "moved")
        return fd
    monkeypatch.setattr(R, "_open_dir", open_then_move)
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    os.rename(tmp_path / "moved", trial)
    with pytest.raises(R.RefuseToStart) as info:
        with R.trial_lock(trial):
            pass
    assert info.value.word == "lock"


def test_n2_the_real_chmod_test_skips_as_root_rather_than_passing():
    """Bedrock delta 2 N2: as root the real-chmod test must show as skipped in the counts, never as a pass that checked nothing."""
    import ast
    import inspect
    fn = ast.parse(inspect.getsource(test_real_folder_modes_give_the_pinned_words)).body[0]
    assert not any(isinstance(n, ast.Return) for n in ast.walk(fn))
    first = fn.body[1] if isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) else fn.body[0]
    assert isinstance(first, ast.If) and "geteuid" in ast.unparse(first.test)
    assert "pytest.skip(" in ast.unparse(first.body[0])
