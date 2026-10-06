"""Which paths are which: the classification every change is checked against.

This file is part of the control plane.  A change to it, like a change to anything else under ``tools/agent_ops/`` or
``.github/``, is reported first in every release check, and CI classifies a pull request with the copy of this file from
the merge base, not the copy in the pull request (docs/agent-ops/architecture.md).

Classes, in precedence order (a path gets the first class it matches):

* ``control_plane``: the tooling and CI that judge changes.  A pull request can edit them, so tooling can only *show* such
  an edit; only the owner's review stops it.
* ``oracle``: what decides whether behaviour is correct.  That covers the tests, every ``conftest.py``, pytest
  configuration, fixtures, and the pinned hashes and ledgers the stability tests read.  Acceptance runs restore these
  from the base commit (or an owner-approved oracle ref) before running, so a candidate cannot weaken its own judge.
* ``records``: development records.  Data only, append-only.
* ``code``: everything else.
"""
from __future__ import annotations

import fnmatch

CONTROL_PLANE = (
    "tools/agent_ops/*",
    "tools/agentops.py",
    "tools/mutation_check.py",
    "tests/agent_ops/*",
    ".github/*",
    "CODEOWNERS", "*/CODEOWNERS",
)

ORACLE = (
    "tests/*",
    "conftest.py",
    "*/conftest.py",
    # pytest's configuration files, at the root and anywhere below it (pytest 9 reads pytest.toml first)
    "pytest.toml", ".pytest.toml", "*/pytest.toml", "*/.pytest.toml",
    "pytest.ini", ".pytest.ini", "*/pytest.ini", "*/.pytest.ini",
    "tox.ini", "*/tox.ini",
    "setup.cfg", "*/setup.cfg",
    "pyproject.toml", "*/pyproject.toml",
    "docs/experiments/*.sha256",
    "docs/experiments/*.patch",
    "docs/experiments/01-evidence-contract.md",       # the central-change ledger tests/test_contract_stability.py reads
    # files that can replace or alter the test harness itself when on the import path
    "pytest.py", "*/pytest.py", "_pytest/*", "*/_pytest/*", "sitecustomize.py", "*/sitecustomize.py",
    "usercustomize.py", "*/usercustomize.py", "*.pth",
)

RECORDS = (
    "dev-records/*",
)

# Paths whose change can affect persistent state: a patch touching one must carry rollback instructions.
PERSISTENT_STATE = (
    "src/guppi/kernel/store.py",
    "*.sql",
    "src/guppi/*/migrations/*",
)

# The only file types allowed under dev-records/: data, never anything executable or importable.
RECORD_SUFFIXES = (".jsonl", ".json", ".md")

CLASSES = ("control_plane", "oracle", "records", "code")


def _match(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def classify_path(path: str) -> str:
    """The class of one repository path (POSIX, relative to the repository root)."""
    if _match(path, CONTROL_PLANE):
        return "control_plane"
    if _match(path, ORACLE):
        return "oracle"
    if _match(path, RECORDS):
        return "records"
    return "code"


def affects_persistent_state(path: str) -> bool:
    return _match(path, PERSISTENT_STATE)


def is_oracle(path: str) -> bool:
    """True for every path that judges behaviour, including control-plane tests (they judge the tooling)."""
    return _match(path, ORACLE) or path.startswith("tests/")


# The repository owner: the only login whose GitHub review approves and whose merge merges.  Agents must act under a
# different GitHub identity for this to mean anything (docs/agent-ops/procedures.md).
OWNER_LOGIN = "bnjmnsmith6"
# The principal that records GitHub verifications in a real task (the release guardian the owner's launcher starts).
# Its authority comes from this file, which only an owner-reviewed change can alter, never from a decision in a log.
GITHUB_VERIFIER = "agent:guardian"
REPOSITORY = "bnjmnsmith6/guppi"

# Merge observation (merge.observed, and MERGED and everything after it) is DISABLED in v1.  The final round's
# verification confirmed majors in it (architecture.md section 17), and under the owner's hard stop a capability with
# an open major is disabled, not patched.  v1's control plane ends at APPROVED: the owner merges on GitHub and watches
# main outside it.  The dormant implementation is kept, and tested with this switch on, for the owner to decide on.
MERGE_OBSERVATION_ENABLED = False

# Logs recorded under an earlier version of the rules, kept unchanged and never replayed: the only files CI accepts
# under dev-records/agent-ops/archive/, each pinned to its sha256.  Archiving another log is an owner-reviewed change
# to this file.
ARCHIVED_LOGS = {
    "dev-records/agent-ops/archive/v1/T-20261005-11e0a1.jsonl":
        "818ceacf78d1a687368ee830ed79d3c83f48c3b2679a88f3958ecc7d8cecc781",
}
