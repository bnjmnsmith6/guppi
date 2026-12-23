"""Wave 22: boundary hardening for tools/r0_gate_exception.py and tools/stacked_pr_check.py.

Synthetic data only; offline.  The DI offline guard refuses subprocesses, so the tools are loaded in-process and their
CLI entry points are called directly.  A FIFO read that hangs is detected with a daemon thread and a join timeout.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import threading

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GATE_TOOL = ROOT / "tools" / "r0_gate_exception.py"
STACK_TOOL = ROOT / "tools" / "stacked_pr_check.py"
LIVE_GATE = ROOT / "docs" / "integration" / "di-enrollment-gate.json"
TODAY = "2026-12-22"
WORDS = "I approve the read-only TV media state trial for the stated period, nothing else."
SOURCE = "Ben, directly in chat, 2026-12-22 10:00 CT"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GATE = _load("r0_gate_exception_w22", GATE_TOOL)
STACK = _load("stacked_pr_check_w22", STACK_TOOL)


def _capture(fn):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = fn()
        except SystemExit as exc:
            code = exc.code
        except BaseException as exc:  # an escaped exception is a crash: report it as such
            return "crash", out.getvalue(), err.getvalue() + f"{type(exc).__name__}: {exc}"
    return code, out.getvalue(), err.getvalue()


class _Done:
    def __init__(self, triple):
        self.returncode, self.stdout, self.stderr = triple


def _timed(fn, timeout=10):
    box = {}

    def run():
        box["r"] = _capture(fn)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return _Done(("hung", "", ""))
    return _Done(box["r"])


def _validate(path, *extra):
    return _timed(lambda: GATE._cli(["validate", "--gate", str(path), "--today", TODAY, *extra]))


def _render(path):
    return _timed(lambda: GATE._cli(["render", "--gate", str(path), "--owner-words", WORDS, "--owner-words-source",
                                     SOURCE, "--recorded-on", TODAY, "--trial-end", "2026-12-30", "--today", TODAY]))


def _plan(path):
    return _timed(lambda: STACK.main(["plan", "--prs", str(path)]))


def _live_text() -> str:
    return LIVE_GATE.read_text()


def _entry_text() -> str:
    """The live gate with one valid (synthetic) owner_exceptions entry, built by the render dry run."""
    done = _render(LIVE_GATE)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _write(tmp_path, name, text) -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def _replace_once(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


# --------------------------------------------------------------------------- gate checker: valid inputs unchanged


def test_live_gate_still_passes():
    done = _validate(LIVE_GATE)
    assert done.returncode == 0 and done.stdout == "owner_exceptions: ok\n"


def test_valid_entry_still_passes_and_render_output_is_unchanged(tmp_path):
    text = _entry_text()
    done = _validate(_write(tmp_path, "g.json", text))
    assert done.returncode == 0 and done.stdout == "owner_exceptions: ok\n"
    again = _render(_write(tmp_path, "live.json", _live_text()))
    assert again.stdout == text


def test_symlink_to_a_regular_gate_file_still_passes(tmp_path):
    link = tmp_path / "link.json"
    link.symlink_to(LIVE_GATE)
    assert _validate(link).returncode == 0


# --------------------------------------------------------------------------- gate checker: strict JSON


def test_duplicate_status_closed_then_escaped_open_is_refused(tmp_path):
    text = _replace_once(_entry_text(), '"status": "open"', '"status": "closed", "\\u0073tatus": "open"')
    done = _validate(_write(tmp_path, "g.json", text))
    assert done.returncode == 1 and "duplicate key" in done.stderr and "Traceback" not in done.stderr


def test_duplicate_mode_control_then_read_only_is_refused(tmp_path):
    text = _replace_once(_entry_text(), '"mode": "read-only"', '"mode": "control", "mode": "read-only"')
    done = _validate(_write(tmp_path, "g.json", text))
    assert done.returncode == 1 and "duplicate key" in done.stderr


def test_duplicate_key_without_entry_is_refused(tmp_path):
    text = _replace_once(_live_text(), '"status": "open"', '"status": "open", "status": "open"')
    done = _validate(_write(tmp_path, "g.json", text))
    assert done.returncode == 1 and "duplicate key" in done.stderr


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_nan_or_infinity_is_refused(tmp_path, constant):
    text = _replace_once(_live_text(), '"owner_decision": null', f'"owner_decision": {constant}')
    done = _validate(_write(tmp_path, "g.json", text))
    assert done.returncode == 1 and "NaN or Infinity" in done.stderr


def test_deep_nesting_is_a_clean_refusal(tmp_path):
    done = _validate(_write(tmp_path, "g.json", "[" * 100000 + "]" * 100000))
    assert done.returncode == 1 and "nested too deeply" in done.stderr and "Traceback" not in done.stderr


def test_render_refuses_duplicate_keys(tmp_path):
    text = _replace_once(_live_text(), '"status": "open"', '"status": "open", "status": "open"')
    done = _render(_write(tmp_path, "g.json", text))
    assert done.returncode == 1 and "duplicate key" in done.stderr and done.stdout == ""


# --------------------------------------------------------------------------- gate checker: file type and errors


def test_fifo_gate_is_refused_without_hanging(tmp_path):
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    done = _validate(fifo)
    assert done.returncode == 1 and "regular file" in done.stderr


def test_directory_gate_is_a_clean_refusal(tmp_path):
    done = _validate(tmp_path)
    assert done.returncode == 1 and "Traceback" not in done.stderr and done.stderr.startswith("owner_exceptions: ")


def test_missing_gate_is_a_clean_refusal(tmp_path):
    done = _validate(tmp_path / "missing.json")
    assert done.returncode == 1 and "Traceback" not in done.stderr and done.stderr.startswith("owner_exceptions: ")


def test_render_fifo_gate_is_refused_without_hanging(tmp_path):
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    done = _render(fifo)
    assert done.returncode == 1 and "regular file" in done.stderr


def test_invalid_utf8_gate_is_a_clean_refusal(tmp_path):
    path = tmp_path / "g.json"
    path.write_bytes(b'{"status": "open", "x": "\xff"}')
    done = _validate(path)
    assert done.returncode == 1 and "Traceback" not in done.stderr


# --------------------------------------------------------------------------- stacked PR plan


def _prs_file(tmp_path, text, name="prs.json") -> Path:
    return _write(tmp_path, name, text)


def test_plan_normal_inputs_unchanged(tmp_path):
    ok = _plan(_prs_file(tmp_path, json.dumps([{"number": 39, "headRefName": "a", "baseRefName": "main"}])))
    assert ok.returncode == 0 and ok.stdout == "every open pull request targets main\n"
    stacked = _plan(_prs_file(tmp_path, json.dumps([
        {"number": 36, "headRefName": "agent/di2-spec", "baseRefName": "main"},
        {"number": 38, "headRefName": "agent/di2-household", "baseRefName": "agent/di2-spec"}]), "s.json"))
    assert stacked.returncode == 1
    assert stacked.stdout == "#38 is stacked on #36 (agent/di2-spec): retarget #38 to main before #36 merges\n"


def test_plan_duplicate_base_ref_name_is_malformed(tmp_path):
    text = '[{"number": 1, "headRefName": "a", "baseRefName": "x", "\\u0062aseRefName": "main"}]'
    done = _plan(_prs_file(tmp_path, text))
    assert done.returncode == 2 and "malformed PR list" in done.stdout


@pytest.mark.parametrize("number", ["true", "false", "1.0", "1.5", '"1"', "0", "-3", "null"])  # null already refused on main: pin only
def test_plan_number_must_be_a_positive_json_integer(tmp_path, number):
    text = f'[{{"number": {number}, "headRefName": "a", "baseRefName": "x"}}]'
    done = _plan(_prs_file(tmp_path, text))
    assert done.returncode == 2 and "malformed PR list" in done.stdout


@pytest.mark.parametrize("field", ["headRefName", "baseRefName"])
def test_plan_ref_names_must_be_strings(tmp_path, field):
    row = {"number": 1, "headRefName": "a", "baseRefName": "main"}
    row[field] = 5
    done = _plan(_prs_file(tmp_path, json.dumps([row])))
    assert done.returncode == 2 and "malformed PR list" in done.stdout


def test_plan_infinity_is_malformed_not_a_crash(tmp_path):
    done = _plan(_prs_file(tmp_path, '[{"number": Infinity, "headRefName": "a", "baseRefName": "x"}]'))
    assert done.returncode == 2 and "Traceback" not in done.stderr


def test_plan_deep_nesting_is_malformed_not_a_crash(tmp_path):
    done = _plan(_prs_file(tmp_path, "[" * 100000 + "1" + "]" * 100000))
    assert done.returncode == 2 and "Traceback" not in done.stderr


def test_plan_fifo_is_malformed_without_hanging(tmp_path):
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    done = _plan(fifo)
    assert done.returncode == 2 and "malformed PR list" in done.stdout


def test_plan_symlink_to_regular_file_still_works(tmp_path):
    target = _prs_file(tmp_path, json.dumps([{"number": 1, "headRefName": "a", "baseRefName": "main"}]))
    link = tmp_path / "link.json"
    link.symlink_to(target)
    assert _plan(link).returncode == 0


# --------------------------------------------------------------------------- mutation follow-ups (kill surviving mutants)

PAD = " " * 70000  # more than one 65,536-byte read chunk


def test_gate_larger_than_one_read_chunk_is_read_whole(tmp_path):
    done = _validate(_write(tmp_path, "g.json", PAD + _entry_text()))
    assert done.returncode == 0 and done.stdout == "owner_exceptions: ok\n"
    done = _render(_write(tmp_path, "live.json", PAD + _live_text()))
    assert done.returncode == 0 and done.stdout == _entry_text()


def test_plan_larger_than_one_read_chunk_is_read_whole(tmp_path):
    text = PAD + json.dumps([{"number": 38, "headRefName": "h", "baseRefName": "agent/x"}])
    done = _plan(_prs_file(tmp_path, text))
    assert done.returncode == 1 and "#38 merges into agent/x" in done.stdout


def _open_fds() -> int:
    return len(os.listdir("/proc/self/fd"))


def test_gate_reads_do_not_leak_file_descriptors(tmp_path):
    good = _write(tmp_path, "g.json", _entry_text())
    bad = _write(tmp_path, "d.json", _replace_once(_live_text(), '"status": "open"', '"status": "open", "status": "open"'))
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    for p in (good, bad, fifo, tmp_path):
        _validate(p)
    before = _open_fds()
    for _ in range(20):
        for p in (good, bad, fifo, tmp_path):
            _validate(p)
    assert _open_fds() == before


def test_plan_reads_do_not_leak_file_descriptors(tmp_path):
    good = _prs_file(tmp_path, "[]")
    bad = _prs_file(tmp_path, "[", "bad.json")
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    paths = (good, bad, fifo, tmp_path, tmp_path / "missing.json")
    for p in paths:
        _plan(p)
    before = _open_fds()
    for _ in range(20):
        for p in paths:
            _plan(p)
    assert _open_fds() == before


def _repo_with_gate(tmp_path, text) -> Path:
    target = tmp_path / "docs" / "integration" / "di-enrollment-gate.json"
    target.parent.mkdir(parents=True)
    target.write_text(text)
    return tmp_path


def test_load_and_validate_repo_reads_strictly(tmp_path):
    import datetime
    day = datetime.date(2026, 12, 22)
    GATE.load_and_validate_repo(_repo_with_gate(tmp_path / "ok", _entry_text()), day)
    dup = _replace_once(_entry_text(), '"mode": "read-only"', '"mode": "control", "mode": "read-only"')
    with pytest.raises(ValueError, match="duplicate key"):
        GATE.load_and_validate_repo(_repo_with_gate(tmp_path / "dup", dup), day)
    nan = _replace_once(_live_text(), '"owner_decision": null', '"owner_decision": NaN')
    with pytest.raises(ValueError, match="NaN or Infinity"):
        GATE.load_and_validate_repo(_repo_with_gate(tmp_path / "nan", nan), day)


def test_character_device_is_refused_without_hanging(tmp_path):
    done = _validate("/dev/zero")
    assert done.returncode == 1 and "regular file" in done.stderr
    done = _plan("/dev/zero")
    assert done.returncode == 2 and "regular file" in done.stdout


def test_directory_plan_names_the_regular_file_rule(tmp_path):
    done = _plan(tmp_path)
    assert done.returncode == 2 and "regular file" in done.stdout


def test_plan_invalid_utf8_is_malformed(tmp_path):
    path = tmp_path / "prs.json"
    path.write_bytes(b'[{"number": 1, "headRefName": "a\xff", "baseRefName": "main"}]')
    done = _plan(path)
    assert done.returncode == 2 and "malformed PR list" in done.stdout
