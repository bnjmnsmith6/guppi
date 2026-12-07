"""K-R0-9 (GUPPI Lead): the receiver refuses a symlinked ~/guppi-r0 (the root) or any symlinked parent of the trial folder,
with the same rule the adapter applies (adapter._symlinked_path).  It refuses before writing anything, and fails closed when
the check itself errors.

Red first on the receiver branch (#31).  HOME is pointed at pytest's tmp_path, so ~/guppi-r0 is a synthetic folder.
Offline, synthetic; no socket is opened.
"""
from __future__ import annotations

import os

import pytest

from r0_receiver_util import T0, make_trial

from guppi.r0 import receiver as R


def _files_under(path):
    return sorted(str(p.relative_to(path)) for p in path.rglob("*"))


def _start(paths):
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    return info.value.word


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    return h


def test_k_r0_9_symlinked_root_with_the_trial_inside_it_is_refused_and_nothing_is_written(tmp_path, home):
    real_root = tmp_path / "elsewhere"
    real_root.mkdir()
    (home / "guppi-r0").symlink_to(real_root, target_is_directory=True)
    paths = make_trial(home / "guppi-r0")
    before = _files_under(real_root)
    assert _start(paths) == "config"
    assert _files_under(real_root) == before          # no receiver.lock, replay.json or log line


def test_k_r0_9_symlinked_root_is_refused_even_for_a_trial_outside_it(tmp_path, home):
    """As in the adapter, ~/guppi-r0 itself being a symlink is refused whatever the trial path is."""
    real_root = tmp_path / "elsewhere"
    real_root.mkdir()
    (home / "guppi-r0").symlink_to(real_root, target_is_directory=True)
    paths = make_trial(tmp_path / "plain")
    before = _files_under(paths["trial"])
    assert _start(paths) == "config"
    assert _files_under(paths["trial"]) == before


def test_k_r0_9_symlinked_folder_between_root_and_trial_is_refused(tmp_path, home):
    root = home / "guppi-r0"
    root.mkdir()
    real_mid = tmp_path / "real-mid"
    real_mid.mkdir()
    (root / "mid").symlink_to(real_mid, target_is_directory=True)
    paths = make_trial(root / "mid")
    before = _files_under(real_mid)
    assert _start(paths) == "config"
    assert _files_under(real_mid) == before


def test_k_r0_9_symlinked_parent_outside_the_root_is_refused(tmp_path, home):
    real_parent = tmp_path / "real-parent"
    real_parent.mkdir()
    link = tmp_path / "link-parent"
    link.symlink_to(real_parent, target_is_directory=True)
    paths = make_trial(link)
    before = _files_under(real_parent)
    assert _start(paths) == "config"
    assert _files_under(real_parent) == before


def test_k_r0_9_symlinked_grandparent_is_refused(tmp_path, home):
    real = tmp_path / "real-gp"
    (real / "child").mkdir(parents=True)
    link = tmp_path / "link-gp"
    link.symlink_to(real, target_is_directory=True)
    paths = make_trial(link / "child")
    assert _start(paths) == "config"


def test_k_r0_9_a_check_that_errors_fails_closed(tmp_path, home, monkeypatch):
    root = home / "guppi-r0"
    root.mkdir()
    paths = make_trial(root)
    real_lstat = os.lstat

    def broken_lstat(path, *a, **k):
        if os.path.abspath(path) == os.path.abspath(root):
            raise PermissionError(13, "synthetic")
        return real_lstat(path, *a, **k)

    monkeypatch.setattr(os, "lstat", broken_lstat)
    before = _files_under(paths["trial"])
    assert _start(paths) == "config"
    monkeypatch.setattr(os, "lstat", real_lstat)
    assert _files_under(paths["trial"]) == before


def test_k_r0_9_plain_root_and_parents_still_start(tmp_path, home):
    root = home / "guppi-r0"
    root.mkdir()
    for paths in (make_trial(root), make_trial(tmp_path / "outside")):
        rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
        rec.close()


def test_k_r0_9_a_missing_root_is_not_a_refusal(tmp_path, home):
    paths = make_trial(tmp_path / "outside")
    assert not (home / "guppi-r0").exists()
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
