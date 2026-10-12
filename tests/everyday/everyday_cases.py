"""The pre-registered Everyday 0.1 case list (T0).  tests/everyday/cases.json is the single source of the registered results;
tests read their expectations from here, so changing a result means changing the frozen file, which test_t0_manifest.py detects."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
CASES_FILE = HERE / "cases.json"
MANIFEST_FILE = HERE / "cases.sha256"
DESIGN_DOC = HERE.parents[1] / "docs" / "everyday" / "EVERYDAY-0.1-DESIGN.md"

# The closed vocabulary of a registered result token (design 7.1).  A result is one token, never an alternative.
TOKEN_PATTERNS = [
    r"matched", r"unchanged", r"other_state", r"conflicting",
    r"unverified:(evidence_invalid|evidence_stale|source_blocked|assumed_state_only|hub_report_only|no_post_issue_evidence)",
    r"Refusal\([a-z_]+\)", r"LAPSED\([a-z_]+\)", r"denied", r"StateAnswer\([a-z_]+,[a-z]+\)",
    r"raises:[A-Za-z]+", r"scan_findings:\d+", r"Unavailable\([a-z_]+\)", r"LookupResult", r"sockets:\d+",
    r"stale_with_gap", r"one_record", r"no_request_created", r"ledger_unchanged", r"field_scan_ok", r"pass",
]
_TOKEN = re.compile("^(?:" + "|".join(TOKEN_PATTERNS) + ")$")


def load() -> dict[str, dict]:
    doc = json.loads(CASES_FILE.read_text())
    return {c["id"]: c for c in doc["cases"]}


def manifest_ok() -> bool:
    expected = MANIFEST_FILE.read_text().split()[0]
    return hashlib.sha256(CASES_FILE.read_bytes()).hexdigest() == expected


def tokens(case: dict) -> list[str]:
    r = case["result"]
    return list(r.values()) if isinstance(r, dict) else [r]


def lint(cases: dict[str, dict]) -> list[str]:
    """F9: every result field is one closed-vocabulary token (or a token per named resource) with no alternative."""
    bad = []
    for cid, case in cases.items():
        for t in tokens(case):
            if not isinstance(t, str) or not _TOKEN.match(t) or re.search(r"\bor\b|either|/", t):
                bad.append(f"{cid}: {t!r}")
    return bad


def doc_case_ids() -> list[str]:
    """Case ids named in the first column of the design's section 7.2 tables."""
    text = DESIGN_DOC.read_text().split("### 7.2 Cases")[1].split("### 7.3")[0]
    return re.findall(r"^\| ([A-F]\d+[a-z]?) \|", text, re.M)


def expected(case_id: str) -> dict:
    return load()[case_id]


def result(case_id: str):
    """The registered result of a case: one token, or a token per named resource."""
    return load()[case_id]["result"]
