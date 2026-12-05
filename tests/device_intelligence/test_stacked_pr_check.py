"""Stacked-PR landing guard (tools/stacked_pr_check.py), offline.

On 2026-11-24 #38 (base agent/di2-spec) merged 24 seconds after its base #36 merged into main, so the code landed on the
spec branch and not on main.  Agent branches cannot be deleted (ruleset), so GitHub never retargets a stacked PR by
itself.  The guard warns on any pull request whose base is not main, and fails once that base is already in main.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "stacked_pr_check.py"


def _tool():
    spec = importlib.util.spec_from_file_location("stacked_pr_check", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeGit:
    """Refs and ancestry of a tiny history: main at m1; agent/spec at s1 (not in main) and agent/impl on top of it.
    Real git is not run: the DI offline guard refuses subprocesses in tests/device_intelligence/."""

    def __init__(self):
        self.refs = {"refs/heads/main": "m1", "refs/heads/agent/spec": "s1", "refs/heads/agent/impl": "i1"}
        self.ancestry = {("m1", "s1"), ("m1", "i1"), ("s1", "i1")}
        self.calls = []

    def merge_spec(self):
        self.refs["refs/heads/main"] = "m2"
        self.ancestry |= {("m1", "m2"), ("s1", "m2")}

    def __call__(self, repo, *args):
        self.calls.append(args)
        if args[:4] == ("rev-parse", "-q", "--verify", "--end-of-options"):
            ref = args[4].removesuffix("^{commit}")
            return (0, self.refs[ref]) if ref in self.refs else (1, "")
        if args[:2] == ("merge-base", "--is-ancestor"):
            a, b = args[2], args[3]
            return (0, "") if a == b or (a, b) in self.ancestry else (1, "")
        raise AssertionError(f"unexpected git call {args}")


@pytest.fixture
def repo():
    return FakeGit()


def test_base_main_passes_silently(repo, capsys):
    assert _tool().main(["ci", "--repo", ".", "--base", "main", "--main-ref", "main"], git=repo) == 0
    assert capsys.readouterr().out == ""


def test_stacked_base_not_yet_in_main_warns_but_passes(repo, capsys):
    assert _tool().main(["ci", "--repo", ".", "--base", "agent/spec", "--main-ref", "main"], git=repo) == 0
    out = capsys.readouterr().out
    assert out.startswith("::warning::") and "agent/spec" in out and "retarget" in out


def test_stacked_base_already_in_main_fails(repo, capsys):
    repo.merge_spec()
    assert _tool().main(["ci", "--repo", ".", "--base", "agent/spec", "--main-ref", "main"], git=repo) == 1
    out = capsys.readouterr().out
    assert "::error::" in out and "already in main" in out


def test_base_ref_found_under_origin(repo, capsys):
    repo.merge_spec()
    repo.refs = {"refs/remotes/origin/agent/spec": "s1", "refs/remotes/origin/main": "m2"}   # no local branches at all
    assert _tool().main(["ci", "--repo", ".", "--base", "agent/spec"], git=repo) == 1
    assert ("merge-base", "--is-ancestor", "s1", "m2") in repo.calls


def test_unknown_base_ref_warns_and_passes(repo, capsys):
    assert _tool().main(["ci", "--repo", ".", "--base", "agent/gone", "--main-ref", "main"], git=repo) == 0
    assert "::warning::" in capsys.readouterr().out


@pytest.mark.parametrize("base", ["", "-x", "main..x", "a b", "--upload-pack=x"])
def test_odd_base_names_are_refused(repo, base):
    assert _tool().main(["ci", "--repo", ".", "--base", base, "--main-ref", "main"], git=repo) == 2


def _prs(tmp_path, prs):
    p = tmp_path / "prs.json"
    p.write_text(json.dumps(prs))
    return p


def test_plan_lists_the_retarget_order(tmp_path, capsys):
    prs = [
        {"number": 36, "headRefName": "agent/di2-spec", "baseRefName": "main", "isDraft": True},
        {"number": 38, "headRefName": "agent/di2-household", "baseRefName": "agent/di2-spec", "isDraft": True},
        {"number": 34, "headRefName": "agent/r0-pr1-followup", "baseRefName": "main", "isDraft": False},
    ]
    assert _tool().main(["plan", "--prs", str(_prs(tmp_path, prs))]) == 1
    out = capsys.readouterr().out
    assert "#38" in out and "#36" in out and "retarget #38 to main" in out.lower()
    assert "#34" not in out


def test_plan_names_a_base_that_is_no_open_pr(tmp_path, capsys):
    prs = [{"number": 31, "headRefName": "agent/r0-tv-receiver", "baseRefName": "agent/old", "isDraft": False}]
    assert _tool().main(["plan", "--prs", str(_prs(tmp_path, prs))]) == 1
    assert "no open pull request" in capsys.readouterr().out


def test_plan_all_on_main_passes(tmp_path, capsys):
    prs = [{"number": 39, "headRefName": "agent/di2-spec", "baseRefName": "main", "isDraft": False}]
    assert _tool().main(["plan", "--prs", str(_prs(tmp_path, prs))]) == 0
    assert "every open pull request targets main" in capsys.readouterr().out


def test_plan_refuses_malformed_input(tmp_path):
    assert _tool().main(["plan", "--prs", str(_prs(tmp_path, {"number": 1}))]) == 2
    assert _tool().main(["plan", "--prs", str(_prs(tmp_path, [{"number": 1}]))]) == 2
