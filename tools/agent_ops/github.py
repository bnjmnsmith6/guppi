"""Read-only checks of the GitHub facts that carry real authority: the owner's review, the merge, and CI runs.

A record of an approval or a merge is a claim anyone with write access to the log can make.  What makes it true is the
GitHub object it cites, read back through the API with a read-only token:

* an **approval** cites a pull-request review, which must be ``APPROVED``, authored by the owner login in ``policy``,
  and bound to the approved head commit; and the pull request must *not* be authored under the owner's login, because
  then GitHub cannot tell the owner from the agent that opened it (and GitHub refuses self-approval anyway);
* a **merge** cites the pull request, which must be merged by the owner, into main, with the approved head as its head
  commit and the recorded merge commit as its merge (a squash merge has one parent, so what the merge brought in is
  checked separately, by comparing trees: ``change.merge_matches``);
* a **CI result** cites a workflow run, which must come from the repository's own workflow file, for the named commit,
  and say how it concluded.

Every check returns ``{"verified": bool, "problems": [...], "facts": {...}}`` and never raises on a failed check, so a
failure is reported, not skipped.  The client uses only ``urllib``; tests inject a fake ``fetch``.  The token, when one
is given, is sent as a header and never stored or recorded.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable

from . import policy

API = "https://api.github.com"
AGENT_AS_OWNER = ("agent_acts_as_owner: the pull request is authored under the owner's login, so GitHub cannot distinguish "
                  "the owner's approval or merge from the agent's own action")
Fetch = Callable[[str], Any]


class GitHub:
    def __init__(self, repo: str, *, token: str | None = None, fetch: Fetch | None = None, api: str = API):
        self.repo = repo
        self._token = token
        self._fetch = fetch or self._http
        self.api = api
        self._readable: bool | None = None          # whether the repository itself can be read (_repository_readable)

    def _http(self, path: str) -> Any:
        req = urllib.request.Request(f"{self.api}{path}", headers={
            "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": f"Bearer {self._token}"} if self._token else {})})
        with urllib.request.urlopen(req, timeout=30) as resp:          # read-only GET
            return json.load(resp)

    def get(self, path: str) -> Any:
        return self._fetch(f"/repos/{self.repo}{path}")


def _result(problems: list[str], facts: dict[str, Any]) -> dict[str, Any]:
    return {"verified": not problems, "problems": problems, "facts": facts}


def _login(obj: Any) -> str | None:
    return obj.get("login") if isinstance(obj, dict) else None


def _repository_readable(gh: GitHub) -> bool:
    """Whether the repository itself can be read (once per client).  GitHub answers 404, not 403, to a request that
    may not see a private repository, so a 404 means "does not exist" only when this holds."""
    if getattr(gh, "_readable", None) is None:
        try:
            gh.get("")
            gh._readable = True
        except Exception:
            gh._readable = False
    return gh._readable


def _safe(gh: GitHub, path: str, problems: list[str]) -> Any:
    """``path``'s object, or None with the problem noted.  An object that does not exist (404 or 410; LookupError from
    a stand-in) in a repository that can be read is a conclusive problem: a decision citing it can never be verified.
    Anything else (network, timeout, 5xx, permission, or a repository this client cannot see) is a transport error,
    "could not read", which leaves the check inconclusive."""
    try:
        return gh.get(path)
    except (urllib.error.HTTPError, LookupError) as exc:
        code = exc.code if isinstance(exc, urllib.error.HTTPError) else 404
        if code in (404, 410) and _repository_readable(gh):
            problems.append(f"{path} does not exist (HTTP {code})")
        else:
            problems.append(f"could not read {path}: HTTP {code}")
        return None
    except Exception as exc:                                         # network, timeout: reported, not raised
        problems.append(f"could not read {path}: {type(exc).__name__}")
        return None


def verify_approval(gh: GitHub, *, pr: int, review_id: int, head_sha: str,
                    owner_login: str = policy.OWNER_LOGIN) -> dict[str, Any]:
    problems: list[str] = []
    pull = _safe(gh, f"/pulls/{pr}", problems)
    review = _safe(gh, f"/pulls/{pr}/reviews/{review_id}", problems)
    facts: dict[str, Any] = {"pr": pr, "review_id": review_id}
    if pull is not None:
        facts["pr_author"] = _login(pull.get("user"))
        if facts["pr_author"] == owner_login:
            problems.append(AGENT_AS_OWNER)
    if review is not None:
        facts.update(review_author=_login(review.get("user")), state=review.get("state"),
                     commit_id=review.get("commit_id"))
        if review.get("state") != "APPROVED":
            problems.append(f"review state is {review.get('state')!r}, not 'APPROVED'")
        if facts["review_author"] != owner_login:
            problems.append(f"review author {facts['review_author']!r} is not the owner")
        if review.get("commit_id") != head_sha:
            problems.append("the review is bound to a different commit than the approved head")
    return _result(problems, facts)


class Unobservable(Exception):
    """The pull request could not be read, or GitHub's answer is not one a merge observation can hold."""


def observe_merge(gh: GitHub, *, pr: int, owner_login: str = policy.OWNER_LOGIN) -> dict[str, Any]:
    """What GitHub says about pull request ``pr``: whether it is merged, its merge commit and head, the branch it went
    into, who merged it, and the problems those facts show for the owner's merge (not merged, merged by someone else,
    into another branch, or opened under the owner's login, so that GitHub cannot tell the owner's merge from an
    agent's).  Raises ``Unobservable`` when the pull request cannot be read or the answer is malformed: an observation
    is never recorded from a guess.  The merged tree is checked by the caller (``change.merge_matches``)."""
    problems: list[str] = []
    pull = _safe(gh, f"/pulls/{pr}", problems)
    if not isinstance(pull, dict):
        raise Unobservable("; ".join(problems) or f"pull request {pr}: not an object")
    head = (pull.get("head") or {}).get("sha") if isinstance(pull.get("head"), dict) else None
    merged = pull.get("merged")
    merge_commit = pull.get("merge_commit_sha") if merged is True else None
    base = (pull.get("base") or {}).get("ref") if isinstance(pull.get("base"), dict) else None
    hexes = [v for v in (head, merge_commit) if v is not None]
    if not isinstance(merged, bool) or not all(isinstance(v, str) and len(v) == 40
                                               and all(c in "0123456789abcdef" for c in v) for v in hexes) \
            or head is None or (merged and merge_commit is None) or not isinstance(base, str):
        raise Unobservable(f"pull request {pr}: GitHub's answer is not a pull request a merge observation can hold")
    merged_by = _login(pull.get("merged_by")) if merged else None
    if _login(pull.get("user")) == owner_login:
        problems.append(AGENT_AS_OWNER)
    if not merged:
        problems.append("the pull request is not merged")
    elif merged_by != owner_login:
        problems.append(f"merged by {merged_by!r}, not the owner")
    if base != "main":
        problems.append(f"merged into {base!r}, not main")
    return {"merged": merged, "merge_commit": merge_commit, "head": head, "base": base[:200],
            "merged_by": merged_by[:200] if isinstance(merged_by, str) else None, "problems": problems}


def verify_ci_run(gh: GitHub, *, run_id: int, head_sha: str,
                  workflow: str = ".github/workflows/tests.yml") -> dict[str, Any]:
    """A CI result: the repository's own workflow, for the named commit, completed; with every attempt's conclusion,
    since a re-run reuses the run id and the run shows only the latest attempt."""
    problems: list[str] = []
    run = _safe(gh, f"/actions/runs/{run_id}", problems)
    facts: dict[str, Any] = {"run_id": run_id}
    if run is not None:
        path = (run.get("path") or "").split("@", 1)[0]
        facts.update(path=path, head_sha=run.get("head_sha"), event=run.get("event"), status=run.get("status"),
                     conclusion=run.get("conclusion"), run_attempt=run.get("run_attempt", 1))
        if path != workflow:
            problems.append(f"run comes from {path!r}, not {workflow!r}")
        if run.get("head_sha") != head_sha:
            problems.append("run is for a different commit")
        if run.get("status") != "completed":
            problems.append(f"run is {run.get('status')!r}, not completed")
        attempts = []
        for n in range(1, int(run.get("run_attempt") or 1) + 1):
            a = _safe(gh, f"/actions/runs/{run_id}/attempts/{n}", problems)
            if a is not None:
                attempts.append({"n": n, "conclusion": a.get("conclusion")})
        facts["attempts"] = attempts
    return _result(problems, facts)


def main_branch_controls(gh: GitHub, branch: str = "main") -> dict[str, Any]:
    """Whether GitHub itself enforces owner review on ``branch`` (rulesets readable with read access).  When it does not,
    owner approval is a convention here, not a control, and the release check says so."""
    problems: list[str] = []
    rules = _safe(gh, f"/rules/branches/{branch}", problems)
    facts: dict[str, Any] = {"branch": branch}
    if rules is not None:
        pr_rules = [r.get("parameters") or {} for r in rules if r.get("type") == "pull_request"]
        count = max((p.get("required_approving_review_count", 0) for p in pr_rules), default=0)
        facts.update(rule_types=sorted({r.get("type") for r in rules}), required_approvals=count,
                     code_owner_review=any(p.get("require_code_owner_review") for p in pr_rules),
                     dismiss_stale=any(p.get("dismiss_stale_reviews_on_push") for p in pr_rules),
                     last_push_approval=any(p.get("require_last_push_approval") for p in pr_rules))
        if count < 1:
            problems.append(f"{branch} does not require an approving review: owner approval is a convention, not a control")
        if "non_fast_forward" not in facts["rule_types"]:
            problems.append(f"force pushes to {branch} are not blocked")
    return _result(problems, facts)


def decision_line(kind: str, body: dict[str, Any]) -> str:
    """The line an owner's comment carries for one decision: ``Agent-Decision: <kind> <sha256>``, the hash of the
    transcribed body without its reason (the owner may word the reason freely)."""
    import hashlib
    from . import schema
    core = {k: v for k, v in body.items() if k not in ("reason", "decided_by")}
    return f"Agent-Decision: {kind} {hashlib.sha256(schema.canonical(core)).hexdigest()}"


def verify_comment(gh: GitHub, *, comment_id: int, task_id: str, kind: str | None = None,
                   body: dict[str, Any] | None = None, owner_login: str = policy.OWNER_LOGIN) -> dict[str, Any]:
    """An owner decision made in an issue or pull-request comment: authored by the owner, naming the task, and
    carrying the decision line of exactly the transcribed decision (``decision_line``), so one comment cannot verify
    a different decision."""
    problems: list[str] = []
    comment = _safe(gh, f"/issues/comments/{comment_id}", problems)
    facts: dict[str, Any] = {"comment_id": comment_id}
    if comment is not None:
        facts["author"] = _login(comment.get("user"))
        if facts["author"] != owner_login:
            problems.append(f"comment author {facts['author']!r} is not the owner")
        text = comment.get("body") or ""
        if task_id not in text:
            problems.append("the comment does not name the task")
        if kind is not None and body is not None and decision_line(kind, body) not in text:
            problems.append("the comment does not carry this decision's Agent-Decision line")
    return _result(problems, facts)
