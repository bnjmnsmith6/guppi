"""R0-PR2: key and config loading, refuse-to-start, bind-address rules (R0-TV-15 receiver half, R0-TV-27).

Written before `guppi.r0.receiver`.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta

import pytest

from r0_helpers import ENTITY, THROWAWAY_KEY
from r0_receiver_util import T0, make_trial, write_owner

from guppi.r0 import receiver as R


def test_r0_tv_15_loads_a_well_formed_config(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.entity_id == ENTITY
    assert rec.bind_address == "127.0.0.1"
    assert rec.key == THROWAWAY_KEY
    assert rec.trial_dir == paths["trial"]


@pytest.mark.parametrize("how", ["missing", "empty", "wrong_mode", "symlink", "directory", "wrong_size"])
def test_r0_tv_15_bad_key_refuses_to_start(tmp_path, how):
    paths = make_trial(tmp_path, key=None if how == "missing" else THROWAWAY_KEY)
    key_path = paths["key_path"]
    if how == "empty":
        write_owner(key_path, b"")
    elif how == "wrong_mode":
        os.chmod(key_path, 0o644)
    elif how == "symlink":
        real = tmp_path / "real.key"
        write_owner(real, THROWAWAY_KEY)
        key_path.unlink()
        key_path.symlink_to(real)
    elif how == "directory":
        key_path.unlink()
        key_path.mkdir()
        os.chmod(key_path, 0o700)
    elif how == "wrong_size":
        write_owner(key_path, b"\x00" * 16)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "key"


def test_r0_tv_15_two_entities_refuse_to_start(tmp_path):
    paths = make_trial(tmp_path, extra={"entity_id": [ENTITY, "media_player.other"]})
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_r0_tv_15_entity_ids_field_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path, extra={"entity_ids": [ENTITY, "media_player.other"]})
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_r0_tv_15_wrong_mode_config_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path, config_mode=0o644)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_r0_tv_15_unknown_config_key_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path, extra={"attributes": True})
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_r0_tv_15_expired_trial_refuses_and_purges(tmp_path):
    """Section 5: after trial end plus 7 days, the receiver refuses to run and purges."""
    paths = make_trial(tmp_path, trial_end="2026-11-18")
    # One inbox record dated well before expiry, so purge has work to do.
    write_owner(paths["inbox"], json.dumps({"received_at": "2026-11-18T19:30:00.000000Z", "state": "playing"}) + "\n", 0o600)
    expired_at = T0 + timedelta(days=8)  # 2026-11-26, more than 7 days after 2026-11-18
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=expired_at)
    assert raised.value.word == "expired"
    assert paths["inbox"].exists() is False or paths["inbox"].read_text() == ""
    assert paths["erasures"].exists()
    line = json.loads(paths["erasures"].read_text().splitlines()[-1])
    assert line["kind"] == "erase" and line["records_removed"] >= 1
    assert "state" not in line and "entity_id" not in line and "playing" not in json.dumps(line)


@pytest.mark.parametrize("bind", ["0.0.0.0", "::", "::0", "255.255.255.255", "127.0.0.1/32", "localhost", ""])
def test_r0_tv_27_wildcard_or_non_literal_refuses_to_start(tmp_path, bind):
    paths = make_trial(tmp_path, bind=bind)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "bind"


def test_r0_tv_27_a_configured_loopback_address_is_accepted(tmp_path):
    paths = make_trial(tmp_path, bind="127.0.0.1")
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.bind_address == "127.0.0.1"
    assert rec.port == 8765


def test_r0_tv_27_listen_address_must_match_config(tmp_path):
    """Refuses to start if asked to listen on any address other than the configured one (never 0.0.0.0)."""
    paths = make_trial(tmp_path, bind="127.0.0.1")
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    with pytest.raises(R.RefuseToStart) as raised:
        rec.bind_listen("0.0.0.0", rec.port)
    assert raised.value.word == "bind"
    with pytest.raises(R.RefuseToStart) as raised:
        rec.bind_listen("127.0.0.2", rec.port)
    assert raised.value.word == "bind"


def test_r0_tv_27_port_bounds(tmp_path):
    for port in (0, -1, 65536, 100000):
        paths = make_trial(tmp_path / str(port), port=port)
        with pytest.raises(R.RefuseToStart) as raised:
            R.Receiver.from_config(paths["cfg_path"], now=T0)
        assert raised.value.word in {"bind", "config"}


def test_refuse_to_start_does_not_include_the_key_or_entity_in_the_message(tmp_path):
    paths = make_trial(tmp_path, key=b"")
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    text = str(raised.value)
    assert THROWAWAY_KEY.hex() not in text
    assert ENTITY not in text
