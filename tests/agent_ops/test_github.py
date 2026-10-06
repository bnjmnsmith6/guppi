"""The read-only GitHub checks, against a fake API shaped like the real responses (no network)."""
from __future__ import annotations

import copy
import urllib.error

import pytest

from agent_ops import github, machine

OWNER, AGENT = "the-owner", "agent-bot"
HEAD, MAIN_PARENT, MERGE = "a" * 40, "b" * 40, "c" * 40

BASE = {
    "/repos/o/r": {"full_name": "o/r", "private": True},
    "/repos/o/r/pulls/7": {"user": {"login": AGENT}, "merged": True, "merge_commit_sha": MERGE,
                           "merged_by": {"login": OWNER}, "base": {"ref": "main"}, "head": {"sha": HEAD}},
    "/repos/o/r/pulls/7/reviews/11": {"user": {"login": OWNER}, "state": "APPROVED", "commit_id": HEAD},
    f"/repos/o/r/commits/{MERGE}": {"sha": MERGE, "parents": [{"sha": MAIN_PARENT}, {"sha": HEAD}]},
    "/repos/o/r/actions/runs/99": {"path": ".github/workflows/tests.yml", "head_sha": HEAD, "event": "pull_request",
                                   "status": "completed", "conclusion": "success", "run_attempt": 1},
    "/repos/o/r/actions/runs/99/attempts/1": {"conclusion": "success"},
    "/repos/o/r/rules/branches/main": [
        {"type": "pull_request", "parameters": {"required_approving_review_count": 1, "require_code_owner_review": True,
                                                "dismiss_stale_reviews_on_push": True,
                                                "require_last_push_approval": True}},
        {"type": "non_fast_forward"}],
}


def client(**patch):
    data = copy.deepcopy(BASE)
    for path, change in patch.items():
        path = path.replace("__", "/")
        if change is None:
            data.pop(path, None)
        elif isinstance(data.get(path), dict):
            data[path].update(change)
        else:
            data[path] = change

    def fetch(path):
        if path not in data:
            raise LookupError(path)
        return copy.deepcopy(data[path])
    return github.GitHub("o/r", fetch=fetch)


def approval(gh, head=HEAD):
    return github.verify_approval(gh, pr=7, review_id=11, head_sha=head, owner_login=OWNER)


def merge(gh):
    return github.observe_merge(gh, pr=7, owner_login=OWNER)


def test_a_genuine_owner_approval_verifies_and_the_merge_is_observed_without_a_problem():
    gh = client()
    assert approval(gh)["verified"]
    assert merge(gh) == {"merged": True, "merge_commit": MERGE, "head": HEAD, "base": "main", "merged_by": OWNER,
                         "problems": []}
    assert github.verify_ci_run(gh, run_id=99, head_sha=HEAD)["verified"]
    assert github.main_branch_controls(gh)["verified"]


@pytest.mark.parametrize("patch,needle", [
    ({"__repos__o__r__pulls__7__reviews__11": {"state": "COMMENTED"}}, "not 'APPROVED'"),
    ({"__repos__o__r__pulls__7__reviews__11": {"user": {"login": AGENT}}}, "is not the owner"),
    ({"__repos__o__r__pulls__7__reviews__11": {"commit_id": "d" * 40}}, "different commit"),
    ({"__repos__o__r__pulls__7": {"user": {"login": OWNER}}}, "agent_acts_as_owner"),
    ({"__repos__o__r__pulls__7__reviews__11": None}, "does not exist"),
])
def test_approval_problems_are_reported(patch, needle):
    r = approval(client(**patch))
    assert not r["verified"] and any(needle in p for p in r["problems"]), r


@pytest.mark.parametrize("error,inconclusive", [
    (urllib.error.HTTPError("/x", 404, "Not Found", {}, None), False),
    (urllib.error.HTTPError("/x", 410, "Gone", {}, None), False),
    (urllib.error.HTTPError("/x", 503, "Unavailable", {}, None), True),
    (urllib.error.URLError("temporary failure in name resolution"), True),
    (TimeoutError("timed out"), True),
])
def test_a_missing_object_is_conclusive_and_a_transport_error_is_not(error, inconclusive):
    """FC-AUTH-03: a decision citing an object that does not exist fails; GitHub being unreachable decides nothing."""
    def fetch(path):
        if path == "/repos/o/r":
            return {"full_name": "o/r"}
        raise error
    r = approval(github.GitHub("o/r", fetch=fetch))
    assert not r["verified"] and machine.verification_result(r)["inconclusive"] is inconclusive, r


def test_a_404_from_a_repository_the_client_cannot_see_decides_nothing():
    """V-AUTH-03: GitHub answers 404 to a request that may not see a private repository; one such run made every
    verified decision fail for good.  A 404 is conclusive only when the repository itself can be read."""
    def fetch(path):
        raise urllib.error.HTTPError(path, 404, "Not Found", {}, None)
    r = github.verify_comment(github.GitHub("o/r", fetch=fetch), comment_id=5, task_id="T-20261005-000000")
    assert not r["verified"] and machine.verification_result(r)["inconclusive"], r


@pytest.mark.parametrize("patch,needle", [
    ({"__repos__o__r__pulls__7": {"merged": False, "merge_commit_sha": None}}, "not merged"),
    ({"__repos__o__r__pulls__7": {"merged_by": {"login": AGENT}}}, "not the owner"),
    ({"__repos__o__r__pulls__7": {"base": {"ref": "dev"}}}, "not main"),
    ({"__repos__o__r__pulls__7": {"user": {"login": OWNER}}}, "agent_acts_as_owner"),
])
def test_what_github_shows_against_the_owners_merge_is_listed(patch, needle):
    r = merge(client(**patch))
    assert any(needle in p for p in r["problems"]), r


@pytest.mark.parametrize("pull", [
    {"merged": "yes"}, {"merged": True, "merge_commit_sha": None}, {"merged": True, "merge_commit_sha": "zz"},
    {"head": {"sha": ["a" * 40]}}, {"head": None}, {"base": None}, {"base": {"ref": 7}},
])
def test_an_answer_that_is_not_a_pull_request_is_unobservable(pull):
    """Nothing is recorded from a guess: a malformed answer raises, and the observation is not written."""
    with pytest.raises(github.Unobservable):
        merge(client(__repos__o__r__pulls__7=pull))


def test_an_unreadable_pull_request_is_unobservable():
    def fetch(path):
        raise urllib.error.HTTPError(path, 503, "Unavailable", {}, None)
    with pytest.raises(github.Unobservable):
        github.observe_merge(github.GitHub("o/r", fetch=fetch), pr=7)


def test_every_attempt_of_a_rerun_is_reported():
    """A re-run reuses the run id and the run shows only its latest attempt; the first, failed attempt is kept."""
    gh = client(**{"__repos__o__r__actions__runs__99": {"run_attempt": 2},
                   "__repos__o__r__actions__runs__99__attempts__1": {"conclusion": "failure"},
                   "__repos__o__r__actions__runs__99__attempts__2": {"conclusion": "success"}})
    r = github.verify_ci_run(gh, run_id=99, head_sha=HEAD)
    assert r["facts"]["attempts"] == [{"n": 1, "conclusion": "failure"}, {"n": 2, "conclusion": "success"}]


@pytest.mark.parametrize("patch,needle", [
    ({"__repos__o__r__actions__runs__99": {"path": ".github/workflows/fast.yml"}}, "not '.github/workflows/tests.yml'"),
    ({"__repos__o__r__actions__runs__99": {"head_sha": "d" * 40}}, "different commit"),
    ({"__repos__o__r__actions__runs__99": {"status": "in_progress"}}, "not completed"),
])
def test_ci_run_problems_are_reported(patch, needle):
    r = github.verify_ci_run(client(**patch), run_id=99, head_sha=HEAD)
    assert not r["verified"] and any(needle in p for p in r["problems"]), r


def test_a_workflow_path_with_a_ref_suffix_is_accepted():
    gh = client(__repos__o__r__actions__runs__99={"path": ".github/workflows/tests.yml@refs/heads/main"})
    assert github.verify_ci_run(gh, run_id=99, head_sha=HEAD)["verified"]


def test_an_unprotected_main_is_reported_as_a_convention_not_a_control():
    """The real state of this repository when the foundation was built: no ruleset, no required review."""
    r = github.main_branch_controls(client(__repos__o__r__rules__branches__main=[]))
    assert not r["verified"]
    assert any("convention, not a control" in p for p in r["problems"])
    assert any("force pushes" in p for p in r["problems"])

