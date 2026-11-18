"""R0 Path A (PR #32): CODEOWNERS covers the gate exception, the spec states the merge rule honestly, and the spec holds
no real entity id (Bedrock re-check 2, must-fixes 8-12).  Docs-only checks; nothing here authorizes anything live."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODEOWNERS = ROOT / ".github" / "CODEOWNERS"
SPEC = ROOT / "docs" / "integration" / "R0-TV-READONLY-SPEC.md"
OWNER = "@bnjmnsmith6"

# The owner's real TV object id is owner data.  Only its length and the first 12 hex digits of its sha256 (lowercase,
# spaces and hyphens folded to "_") are kept here, never the id itself.
_REAL_ID_LEN = 12
_REAL_ID_SHA256_12 = "3a2a77169a04"


def _holds_token_hash(text: str, length: int, prefix: str) -> bool:
    folded = re.sub(r"[ \t-]+", "_", text.lower())
    for token in re.findall(r"[a-z0-9_]+", folded):
        for i in range(len(token) - length + 1):
            if hashlib.sha256(token[i:i + length].encode()).hexdigest()[:12] == prefix:
                return True
    return False


def _owner_rules():
    rules = []
    for line in CODEOWNERS.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            pattern, *owners = line.split()
            rules.append((pattern, owners))
    return rules


def _owners_for(path: str):
    """GitHub semantics for these anchored patterns: the last matching rule wins."""
    found = None
    for pattern, owners in _owner_rules():
        anchored = pattern.lstrip("/")
        if (pattern.endswith("/") and path.startswith(anchored)) or path == anchored:
            found = owners
    return found


def test_codeowners_lives_at_dot_github_and_names_only_the_owner():
    assert CODEOWNERS.is_file()
    assert all(owners == [OWNER] for _, owners in _owner_rules())


def test_codeowners_covers_every_gate_exception_file_explicitly():
    """MF10: gate file, checker, its tests, spec, gate-exception guide, preview workflow and CODEOWNERS itself."""
    required = (
        "docs/integration/di-enrollment-gate.json",
        "tools/r0_gate_exception.py",
        "tests/device_intelligence/test_r0_owner_exceptions.py",
        "docs/integration/R0-TV-READONLY-SPEC.md",
        "docs/integration/R0-TV-GATE-EXCEPTION.md",
        "docs/integration/r0-gate-exception-readonly.workflow.yml",
        ".github/CODEOWNERS",
    )
    explicit = {pattern.lstrip("/") for pattern, _ in _owner_rules()}
    for path in required:
        assert path in explicit, path
        assert _owners_for(path) == [OWNER], path


def _section_4_3():
    text = SPEC.read_text()
    start = text.index("### 4.3 Registration")
    return " ".join(text[start:text.index("\n### ", start + 5)].split())


def test_spec_states_the_merge_rule_honestly():
    """MF8: Write role can technically merge; the control is GUPPI Lead's rule; the GitHub control is a suggestion."""
    s = _section_4_3()
    for need in ("Write role", "technically", "GUPPI Lead's standing rule never to merge", "not a GitHub setting",
                 "Restrict updates", "bypass list", "Suggestion only", "ASSUMPTION"):
        assert need in s, need


def test_spec_requires_owner_words_source_and_the_merge_order():
    """MF9 / MF11."""
    s = _section_4_3()
    for need in ("`owner_words_source`", "directly", "relayed",
                 "No entry pull request opens before", "never pushes to the entry branch",
                 "never opens the entry pull request himself", "not the setup yes",
                 "checks `expires_on` itself", "red on `main` and on every pull request"):
        assert need in s, need


def test_hashed_check_detects_a_planted_id():
    planted = "example_tv_x"
    prefix = hashlib.sha256(planted.encode()).hexdigest()[:12]
    assert _holds_token_hash("media_player.example_tv_x and Example TV-X", len(planted), prefix)
    assert not _holds_token_hash("media_player.example_tv", len(planted), prefix)


def test_spec_holds_no_real_object_id():
    """MF12: the spec uses the placeholder only (hashed check, no literal)."""
    text = SPEC.read_text()
    assert "media_player.example_tv" in text
    assert not _holds_token_hash(text, _REAL_ID_LEN, _REAL_ID_SHA256_12)
