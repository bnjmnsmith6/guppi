"""The task correlation id and how it travels.

One id, ``T-YYYYMMDD-xxxxxx`` (six lowercase hex digits), names a task or incident.  It travels through:

* the environment variable ``GUPPI_AGENT_TASK`` (set for every captured command and test run);
* a branch named ``agent/<task-id>/<slug>`` when the worker may choose its branch;
* the commit trailer ``Agent-Task: <task-id>``;
* the PR body line ``Agent-Task: <task-id>``;
* CI, which extracts it from those places (``extract``) and prints it in the job summary;
* every event of the task (``task_id``).

Only a string matching ``TASK_ID`` exactly is ever accepted from a branch name, trailer or PR body, so nothing a worker
writes there can inject text into CI output or a record.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone

TASK_ID = re.compile(r"T-\d{8}-[0-9a-f]{6}")
TASK_ENV = "GUPPI_AGENT_TASK"
TRAILER = "Agent-Task"
BRANCH_PREFIX = "agent/"

_TRAILER_LINE = re.compile(rf"^{TRAILER}:\s*(\S+)\s*$", re.M)
_BRANCH = re.compile(rf"^{BRANCH_PREFIX}({TASK_ID.pattern})(?:/|$)")


def new_task_id(now: datetime | None = None, token: str | None = None) -> str:
    """A fresh id for today (UTC).  ``token`` (six hex digits) makes it deterministic for tests."""
    now = now or datetime.now(timezone.utc)
    token = token if token is not None else secrets.token_hex(3)
    task_id = f"T-{now:%Y%m%d}-{token}"
    if not is_task_id(task_id):
        raise ValueError(f"not a task id: {task_id!r}")
    return task_id


def is_task_id(value: object) -> bool:
    return isinstance(value, str) and TASK_ID.fullmatch(value) is not None


def branch_name(task_id: str, slug: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")[:40] or "work"
    if not is_task_id(task_id):
        raise ValueError(f"not a task id: {task_id!r}")
    return f"{BRANCH_PREFIX}{task_id}/{slug}"


def trailer(task_id: str) -> str:
    if not is_task_id(task_id):
        raise ValueError(f"not a task id: {task_id!r}")
    return f"{TRAILER}: {task_id}"


def from_branch(branch: str | None) -> str | None:
    m = _BRANCH.match(branch or "")
    return m.group(1) if m else None


def from_text(text: str | None) -> list[str]:
    """Every well-formed ``Agent-Task:`` line in a commit message or PR body (malformed values are ignored)."""
    return [v for v in _TRAILER_LINE.findall(text or "") if is_task_id(v)]


def extract(*, branch: str | None = None, commit_message: str | None = None, pr_body: str | None = None,
            env_value: str | None = None) -> dict:
    """The task id a CI run belongs to, from every place it may travel, with any disagreement made visible.

    Returns ``{"task_id": <id or None>, "sources": {source: id}, "conflict": bool}``.  A run whose sources name different
    tasks has no task id (``conflict`` true) rather than an arbitrary one."""
    sources: dict[str, str] = {}
    if (b := from_branch(branch)) is not None:
        sources["branch"] = b
    for name, text in (("commit_trailer", commit_message), ("pr_body", pr_body)):
        ids = sorted(set(from_text(text)))
        if len(ids) == 1:
            sources[name] = ids[0]
        elif len(ids) > 1:
            sources[name] = "conflict:" + ",".join(ids)
    if is_task_id(env_value):
        sources["env"] = env_value
    values = set(sources.values())
    conflict = len(values) > 1 or any(v.startswith("conflict:") for v in values)
    return {"task_id": None if conflict or not values else values.pop(), "sources": sources, "conflict": conflict}
