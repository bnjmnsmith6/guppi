"""Mutation kill-pass pins, plus two bugs the survivors exposed.

Loopback only; throwaway keys; no household addresses.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from r0_receiver_util import T0, make_trial, write_owner

from guppi.r0 import inbox as I
from guppi.r0 import receiver as R


def test_host_only_cidrs_narrows_the_allow_list_and_refuses_a_parent_address():
    """Optional host_only_cidrs may only narrow the documented allow-list, not add to it.

    A /25 of the VirtualBox host-only net must refuse the upper half of the /24, and
    must refuse loopback once loopback is no longer listed. A LAN range that is not a
    subset of the allow-list is itself refused.
    """
    half = ["192.168.56.0/25"]
    assert R.valid_bind("192.168.56.10", cidrs=half) is True
    assert R.valid_bind("192.168.56.200", cidrs=half) is False
    assert R.valid_bind("127.0.0.1", cidrs=half) is False
    with pytest.raises(ValueError):
        R._allowed_networks(["10.0.0.0/8"])
    with pytest.raises(ValueError):
        R._allowed_networks("not-a-cidr")
    with pytest.raises(ValueError):
        R._allowed_networks([])


def test_host_only_cidrs_in_config_refuses_a_bind_outside_the_narrowed_range(tmp_path):
    paths = make_trial(tmp_path, bind="192.168.56.200", extra={"host_only_cidrs": ["192.168.56.0/25"]})
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "bind"
    paths_ok = make_trial(tmp_path / "ok", bind="192.168.56.10", extra={"host_only_cidrs": ["192.168.56.0/25"]})
    # from_config accepts the bind; we do not listen on a non-loopback address in this test.
    rec = R.Receiver.from_config(paths_ok["cfg_path"], now=T0)
    assert rec.bind_address == "192.168.56.10"
    rec.close()


def test_dangling_symlink_at_inbox_is_refused(tmp_path):
    """read_rows' own contract: a symlink (including a dangling one) raises Refuse, never an empty inbox."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
    paths["inbox"].unlink(missing_ok=True)
    paths["inbox"].symlink_to(tmp_path / "missing-inbox-target")
    with pytest.raises(I.Refuse) as raised:
        I.read_rows(paths["inbox"])
    assert raised.value.word == "inbox"
    with pytest.raises(R.RefuseToStart) as start:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert start.value.word == "inbox"
