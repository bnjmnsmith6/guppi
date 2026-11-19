"""K-R0-8 (GUPPI Lead): the receiver refuses to start when the trial folder itself is a symlink, like the adapter.

Red first on the receiver branch (#31).  Before K-R0-8 the receiver started on a symlinked trial folder and wrote
receiver.lock into the folder the link pointed at.  Offline, synthetic; no socket is opened.
"""
from __future__ import annotations

import os

import pytest

from r0_receiver_util import T0, make_trial

from guppi.r0 import receiver as R


def _link_trial(paths, tmp_path, *, dangling=False):
    trial = paths["trial"]
    real = tmp_path / "trial-real"
    os.rename(trial, real)
    target = tmp_path / "missing-trial" if dangling else real
    trial.symlink_to(target, target_is_directory=True)
    return real


def test_k_r0_8_symlinked_trial_folder_is_refused_and_nothing_is_written(tmp_path):
    paths = make_trial(tmp_path)
    real = _link_trial(paths, tmp_path)
    before = sorted(os.listdir(real))
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"
    assert sorted(os.listdir(real)) == before == []       # no receiver.lock, replay.json or log through the link
    assert not paths["erasures"].exists()


def test_k_r0_8_dangling_symlinked_trial_folder_is_refused(tmp_path):
    paths = make_trial(tmp_path)
    _link_trial(paths, tmp_path, dangling=True)
    with pytest.raises(R.RefuseToStart) as info:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert info.value.word == "config"


def test_k_r0_8_the_held_folder_is_opened_without_following_a_symlink(tmp_path):
    """Closes the window between the check and the open: _open_dir itself refuses a symlink (O_NOFOLLOW)."""
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(R.RefuseToStart) as info:
        R._open_dir(link)
    assert info.value.word == "config"
    fd = R._open_dir(real)
    os.close(fd)


def test_k_r0_8_a_plain_trial_folder_still_starts(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
