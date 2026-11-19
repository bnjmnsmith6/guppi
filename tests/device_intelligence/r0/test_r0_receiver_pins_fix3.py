"""Pins for three mutation survivors Bedrock spot-applied by hand at b3f0e7a (#457, #514, and the `last_own = -1 -> 0`
gap) and the N5 counts.

Label correction (fix4, Bedrock fix3 delta): the `last_own = -1 -> 0` gap was labelled "#201" in Bedrock's b3f0e7a
recheck, but the mutator's own #201 is a different mutant (int+1 inside the -1, giving -2), which is an equivalent no-op.
The real one-row gap at 0 is the one pinned here.

Each test passes on the receiver and fails on the named hand-applied mutant. Throwaway keys; example entity only.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from r0_receiver_util import T0, inbox_rows, make_trial, signed, write_owner

from guppi.r0 import inbox as I
from guppi.r0 import receiver as R

EPOCH_A = "0123456789abcdef"
# make_trial's trial_end 2026-12-02 plus 7 days is Chicago midnight 2026-12-09 (06:00 UTC).
ERASE_AT = I.parse_utc("2026-12-09T06:00:00.000000Z")


def _at(minutes: int):
    return T0 + timedelta(minutes=minutes)


def _signed_at(seq: int, when):
    return signed(epoch=EPOCH_A, seq=seq, sent_at=I.fmt_utc(when - timedelta(seconds=1)))


def _erase_lines(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def test_pin_last_own_zero_restoring_the_first_start_file_after_exactly_one_push_refuses(tmp_path):
    """`last_own = -1` -> 0 (formerly mislabelled "#201"): one foreign row at inbox index 0 must still count as newer
    than an empty file. The mutator's #201 (-1 -> -2) is an equivalent no-op and needs no pin."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    replay = paths["trial"] / R.REPLAY_NAME
    first_start = replay.read_bytes()
    raw, sig = _signed_at(1, _at(1))
    assert rec.handle(raw, sig, received_at=_at(1)).accepted
    rec.close()
    write_owner(replay, first_start)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=_at(2))
    assert raised.value.word == "replay"
    assert len(inbox_rows(paths["inbox"])) == 1, "the replayed body must not get a second row"


def test_pin_457_missing_replay_with_only_a_counts_log_refuses(tmp_path):
    """#457 (history check at start removed): start, stop with no push, delete replay.json, start -> refuse."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.write_counts_line(now=T0)
    rec.close()
    assert paths["log"].stat().st_size > 0
    assert not paths["inbox"].exists()
    (paths["trial"] / R.REPLAY_NAME).unlink()
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=_at(1))
    assert raised.value.word == "replay"
    assert not (paths["trial"] / R.REPLAY_NAME).exists(), "a refused start must not write a fresh replay.json"


def test_pin_514_replay_only_expiry_purge_writes_one_erase_line(tmp_path):
    """#514 (`files_removed or records` -> `and`): a purge that removes only replay.json still writes a line."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
    replay = paths["trial"] / R.REPLAY_NAME
    size = replay.stat().st_size
    assert size > 0 and not paths["inbox"].exists()
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=ERASE_AT)
    assert raised.value.word == "expired"
    assert not replay.exists()
    assert _erase_lines(paths["erasures"]) == [
        {"ts": "2026-12-09", "kind": "erase", "files_removed": 1, "records_removed": 0, "bytes": size}]


def test_pin_n5_expiry_purge_counts_records_files_and_bytes(tmp_path):
    """N5: the expiry erase line counts both files, every inbox row, and the bytes of both."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*_signed_at(1, _at(1)), received_at=_at(1)).accepted
    assert rec.handle(*_signed_at(2, _at(2)), received_at=_at(2)).accepted
    rec.close()
    replay = paths["trial"] / R.REPLAY_NAME
    total = replay.stat().st_size + paths["inbox"].stat().st_size
    before = _erase_lines(paths["erasures"])
    with pytest.raises(R.RefuseToStart):
        R.Receiver.from_config(paths["cfg_path"], now=ERASE_AT)
    assert _erase_lines(paths["erasures"])[len(before):] == [
        {"ts": "2026-12-09", "kind": "erase", "files_removed": 2, "records_removed": 2, "bytes": total}]
    assert not replay.exists() and not paths["inbox"].exists()
