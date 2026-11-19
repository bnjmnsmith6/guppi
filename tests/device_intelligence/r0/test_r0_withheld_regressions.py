"""Regression tests for the released withheld-set failures WH-12 and WH-13 (head a45afd1).

WH-05 is an owner decision and is not changed here.  WH-14 lives in the #29 HA-package
lint and is not edited on this branch.  WH-15 belongs to the #31 receiver builder.

Offline, fixture-exception only.  Never writes the live gate.  Authorizes nothing live.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest

from guppi.r0.adapter import Adapter, TrialExpired
from r0_adapter_util import DualClock, _entry, fixture_gate, inbox_row, write_inbox

# --------------------------------------------------------------------------- WH-12: exact withheld setup


def test_wh12_expired_trial_db_is_purged_on_a_november_18_restart(tmp_path):
    """WH-12: trial_end 2026-11-02, DB built 2026-11-01, restart 2026-11-18.

    The adapter must delete the kernel DB and ingested-receipts.json and say erase
    happened, even though the gate entry is already expired.  It must not stop at
    AdapterRefused('owner exception is missing or invalid').
    """
    built_at = datetime(2026, 11, 1, 18, 0, tzinfo=timezone.utc)  # 12:00 CT
    restart_at = datetime(2026, 11, 18, 18, 0, tzinfo=timezone.utc)  # trial_end + 16 days
    old_row_at = restart_at - timedelta(days=8)
    entry = _entry(
        recorded_on="2026-11-01",
        owner_words_source="Ben's words relayed by Fixture Agent, 2026-11-01 12:00 CT",
        trial_end="2026-11-02",
        expires_on="2026-11-02",
    )
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row("playing", built_at)])
    gate = fixture_gate(tmp_path / "gate.json", entry=entry)
    clock = DualClock(built_at)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    db = trial / "r0-kernel.sqlite"
    receipts = trial / "ingested-receipts.json"
    assert db.exists()
    assert receipts.is_file()
    adapter.close()

    # An inbox row 8 days old, as in the withheld case, is still on disk at restart.
    write_inbox(trial, [inbox_row("playing", old_row_at)])
    clock.set(restart_at)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    with pytest.raises(TrialExpired) as raised:
        restarted.start()
    message = str(raised.value).lower()
    assert "erase due" in message or "erase" in message
    assert "missing or invalid" not in message
    assert not db.exists()
    assert not (trial / "r0-kernel.sqlite-wal").exists()
    assert not (trial / "r0-kernel.sqlite-shm").exists()
    assert not receipts.exists()


# --------------------------------------------------------------------------- WH-13: all five failing shapes must fail the real CI scan


def _ci_unexpected(repo):
    """The same check CI uses in test_blocker3: unexpected registration hits."""
    from test_m1_blockers import registration_hits, exact_r0_registration_ok
    return [h for h in registration_hits(repo) if not exact_r0_registration_ok(h, repo=repo)]


def test_wh13_getattr_concat_in_tools_fails_the_ci_scan(tmp_path):
    repo = tmp_path / "tree"
    planted = repo / "tools" / "r0_register.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "def go(kernel):\n"
        "    getattr(kernel, 'register_' + 'source')('r0.ha_tv_readonly', 'd', actor='a')\n"
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "getattr concat in tools/ must fail CI"
    assert any(h.startswith("tools/r0_register.py:") for h in unexpected), unexpected


def test_wh13_getattr_concat_in_src_r0_fails_the_ci_scan(tmp_path):
    repo = tmp_path / "tree"
    planted = repo / "src" / "guppi" / "r0" / "sneak.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "def go(kernel):\n"
        "    getattr(kernel, 'register_' + 'source')('r0.ha_tv_readonly', 'd', actor='a')\n"
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "getattr concat in src/guppi/r0/ must fail CI"
    assert any("src/guppi/r0/sneak.py:" in h for h in unexpected), unexpected


def test_wh13_source_id_typo_with_real_id_in_a_comment_fails_the_ci_scan(tmp_path):
    repo = tmp_path / "tree"
    planted = repo / "src" / "guppi" / "r0" / "evil.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "# r0.ha_tv_readonly tv_media media_state\n"
        "SOURCE_ID = 'r0.ha_tv_readonlx'\n"
        "def go(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "SOURCE_ID typo with the real id in a comment must fail CI"


def test_wh13_other_source_id_substring_fails_the_ci_scan(tmp_path):
    repo = tmp_path / "tree"
    planted = repo / "src" / "guppi" / "r0" / "evil.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "# r0.ha_tv_readonly tv_media media_state\n"
        "OTHER_SOURCE_ID = 'thermostat.raw'\n"
        "def go(k):\n"
        "    k.register_source(OTHER_SOURCE_ID, 'd', actor='a')\n"
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "OTHER_SOURCE_ID substring matching must fail CI"


def test_wh13_mapping_to_tv_media_power_fails_the_ci_scan(tmp_path):
    repo = tmp_path / "tree"
    planted = repo / "src" / "guppi" / "r0" / "evil.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "from guppi.kernel import SourceMapping, TargetSpec\n"
        "SOURCE_ID='r0.ha_tv_readonly'\n"
        "def go(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
        "    m = SourceMapping(SOURCE_ID, 'r0.v1', 'r0.inbox@v1', "
        "{('tv_media','power'): TargetSpec(ttl_seconds=720, codes={'on':'on'})})\n"
        "    k.approve_mapping(k.propose_mapping(m, actor='a'), actor='a', rationale='x', cases=[])\n"
        "# media_state\n"
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "a SourceMapping to ('tv_media', 'power') must fail CI"


def test_wh13_methodcaller_in_everyday_fails_the_ci_scan(tmp_path):
    repo = tmp_path / "tree"
    planted = repo / "src" / "guppi" / "everyday" / "sneak.py"
    planted.parent.mkdir(parents=True)
    planted.write_text(
        "import operator\n"
        "def go(k):\n"
        "    operator.methodcaller('register_source', 'x', 'd')(k)\n"
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "methodcaller('register_source') in src/guppi/everyday/ must fail CI"
    assert any("src/guppi/everyday/sneak.py:" in h for h in unexpected), unexpected
