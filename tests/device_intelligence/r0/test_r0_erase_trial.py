"""r0 erase-trial (spec section 6) and the withheld-set runner.

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.  The runner is tested against a temporary synthetic
directory; it is never pointed at /workspace/pbca/guppi-r0/WITHHELD/.
"""
from __future__ import annotations

import json
import pytest

from guppi.r0 import __main__ as cli
from guppi.r0.erase import EraseTrialError, erase_trial
from guppi.r0.kill import STOPPED_ANSWER, request_stop
from r0_adapter_util import T0, inbox_row, write_inbox
from r0_helpers import REPO


def test_erase_trial_refuses_without_k2(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row("playing", T0)])
    with pytest.raises(EraseTrialError, match="K2"):
        erase_trial(trial, now=T0, erasures_log=tmp_path / "erasures.log")
    assert trial.is_dir()
    assert (trial / "inbox.jsonl").exists()


def test_erase_trial_deletes_the_directory_after_k2_and_writes_a_counts_line(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row("playing", T0)])
    (trial / "r0-kernel.sqlite").write_bytes(b"x" * 32)
    request_stop(trial)
    log = tmp_path / "erasures.log"
    record = erase_trial(trial, now=T0, erasures_log=log)
    assert not trial.exists()
    assert log.is_file()
    line = json.loads(log.read_text().strip().splitlines()[-1])
    assert line["kind"] == "erase"
    assert line["files_removed"] == record["files_removed"] >= 1
    assert line["records_removed"] >= 1
    assert "playing" not in log.read_text()
    assert "media_player" not in log.read_text()


def test_erase_trial_refuses_a_symlinked_trial_directory(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    write_inbox(real, [inbox_row("playing", T0)])
    (real / "KILL").touch()
    link = tmp_path / "trial"
    link.symlink_to(real)
    with pytest.raises(EraseTrialError, match="symlink"):
        erase_trial(link, now=T0, erasures_log=tmp_path / "erasures.log")
    assert (real / "inbox.jsonl").exists()


def test_cli_stop_and_erase_trial(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row("playing", T0)])
    assert cli.main(["stop", str(trial)]) == 0
    assert (trial / "KILL").is_file()
    log = tmp_path / "erasures.log"
    assert cli.main(["erase-trial", str(trial), "--erasures-log", str(log)]) == 0
    assert not trial.exists()
    assert log.is_file()
    # Without K2, the CLI exits 2.
    other = tmp_path / "other"
    other.mkdir()
    assert cli.main(["erase-trial", str(other), "--erasures-log", str(log)]) == 2
    assert other.is_dir()


def test_stopped_answer_has_no_stop_time_because_spec_k2_does_not_allow_it():
    """Spec K2 wording is exactly this sentence; a stop time is out of scope."""
    assert STOPPED_ANSWER == "R0 is stopped by the owner; no current reading"
    assert "since" not in STOPPED_ANSWER
    assert "at " not in STOPPED_ANSWER


def _runner():
    import importlib.util
    path = REPO / "tools" / "r0_pr3_withheld_runner.py"
    spec = importlib.util.spec_from_file_location("r0_pr3_withheld_runner", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_withheld_runner_runs_synthetic_cases(tmp_path, monkeypatch):
    runner = _runner()

    withheld = tmp_path / "WH"
    withheld.mkdir()
    (withheld / "WH-99.py").write_text("def test_ok():\n    assert True\n")
    (withheld / "notes.md").write_text("not a case\n")
    cases = runner._cases(withheld)
    assert [p.name for p in cases] == ["WH-99.py"]

    called = {}

    def fake_run(cmd, cwd, env):
        called["cmd"] = cmd
        called["cwd"] = cwd
        called["pythonpath"] = env.get("PYTHONPATH", "")
        class P:
            returncode = 0
        return P()

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    assert runner.main(["--head", "deadbeef", "--withheld", str(withheld)]) == 0
    assert called["cwd"] == str(REPO)
    assert str(withheld / "WH-99.py") in called["cmd"]
    assert "pytest" in called["cmd"]
    assert str(REPO / "src") in called["pythonpath"]


def test_withheld_runner_does_not_search_for_a_default_directory(tmp_path):
    runner = _runner()

    with pytest.raises(SystemExit):
        runner.main(["--head", "deadbeef"])
    missing = tmp_path / "does-not-exist"
    assert runner.main(["--head", "deadbeef", "--withheld", str(missing)]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert runner.main(["--head", "deadbeef", "--withheld", str(empty)]) == 2


def test_production_adapter_does_not_move_an_injected_clock():
    src = (REPO / "src" / "guppi" / "r0" / "adapter.py").read_text()
    assert "hasattr(self.clock, \"set\")" not in src
    assert "self.clock.set(" not in src
