#!/usr/bin/env python3
"""Stacked-PR landing guard.  Offline: reads git refs or a saved PR list, never the network.

Agent branches cannot be deleted (the agent-branches ruleset), so GitHub never retargets a stacked pull request when its
base merges.  On 2026-11-24 #38 (base agent/di2-spec) merged 24 seconds after its base #36 merged into main, and the code
landed on the spec branch, not on main (#39 carried it over).  Rule (docs/agent-ops/procedures.md, "Stacked pull
requests"): retarget a stacked pull request to main before its base merges.

  ci   --base <base branch name> [--repo .] [--main-ref <ref>]
       base main: silent, exit 0.  Another base: a ::warning:: annotation, exit 0.  That base already contained in main
       (so a merge now would land on a dead branch): ::error::, exit 1.  An unusable base name: exit 2.
  plan --prs <file>   (the output of: gh pr list --state open --json number,headRefName,baseRefName,isDraft)
       Lists every open pull request whose base is not main and the retarget each needs.  Exit 1 if there is one,
       0 if every open pull request targets main, 2 for malformed input.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")


def _usable(name: str) -> bool:
    return bool(_BRANCH.fullmatch(name)) and ".." not in name and not name.endswith((".", "/", ".lock"))


def _git(repo: str, *args: str) -> tuple[int, str]:
    done = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    return done.returncode, done.stdout.strip()


def _resolve(git, repo: str, ref: str) -> str | None:
    for candidate in (f"refs/remotes/origin/{ref}", f"refs/heads/{ref}", ref):
        rc, out = git(repo, "rev-parse", "-q", "--verify", "--end-of-options", f"{candidate}^{{commit}}")
        if rc == 0:
            return out
    return None


def _ci(args, git) -> int:
    base = args.base
    if not _usable(base):
        print(f"::error::unusable base branch name {base!r}")
        return 2
    if base == "main":
        return 0
    main_ref = args.main_ref or "main"
    base_sha, main_sha = _resolve(git, args.repo, base), _resolve(git, args.repo, main_ref)
    if base_sha and main_sha:
        inside = git(args.repo, "merge-base", "--is-ancestor", base_sha, main_sha)[0] == 0
        if inside:
            print(f"::error::this pull request merges into {base}, which is already in main; a merge now lands on a "
                  f"dead branch. Change the base to main first (docs/agent-ops/procedures.md, Stacked pull requests).")
            return 1
    print(f"::warning::this pull request merges into {base}, not main. Before {base} merges, retarget this pull "
          f"request to main (docs/agent-ops/procedures.md, Stacked pull requests).")
    return 0


def _plan(args) -> int:
    try:
        with open(args.prs, encoding="utf-8") as fh:
            prs = json.load(fh)
        if not isinstance(prs, list):
            raise ValueError("not a list")
        rows = [(int(p["number"]), str(p["headRefName"]), str(p["baseRefName"])) for p in prs]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"malformed PR list: {exc}")
        return 2
    by_head = {head: number for number, head, _ in rows}
    stacked = [(n, h, b) for n, h, b in sorted(rows) if b != "main"]
    if not stacked:
        print("every open pull request targets main")
        return 0
    for number, _head, base in stacked:
        if base in by_head:
            print(f"#{number} is stacked on #{by_head[base]} ({base}): retarget #{number} to main before "
                  f"#{by_head[base]} merges")
        else:
            print(f"#{number} merges into {base}, which is no open pull request's branch: retarget #{number} to main")
    return 1


def main(argv=None, git=_git) -> int:
    """git(repo, *args) -> (returncode, stdout); tests pass a fake (the DI offline guard refuses subprocesses)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    ci = sub.add_parser("ci")
    ci.add_argument("--base", required=True)
    ci.add_argument("--repo", default=".")
    ci.add_argument("--main-ref", default=None)
    plan = sub.add_parser("plan")
    plan.add_argument("--prs", required=True)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:          # argparse refuses e.g. a base that starts with '-'
        return 2 if exc.code else 0
    return _ci(args, git) if args.cmd == "ci" else _plan(args)


if __name__ == "__main__":
    sys.exit(main())
