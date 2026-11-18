"""R0-PR1: no secrets in the repo (spec test R0-TV-21) and the withheld-set commitment (spec section 8.1).  Written before the
package and sender exist."""
from __future__ import annotations

import json
import re

from r0_helpers import FIXTURES, GOLDEN, REPO, THROWAWAY_KEY

COMMITMENT = json.loads((FIXTURES / "withheld_commitment.json").read_text())
SPEC = (REPO / "docs" / "integration" / "R0-TV-READONLY-SPEC.md").read_text()
JWT = re.compile("ey" + r"J[A-Za-z0-9_-]{8,}\.ey" + r"J[A-Za-z0-9_-]{8,}")
PEM = re.compile("-----BEGIN " + r"[A-Z ]*PRIVATE KEY")
HEX64 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
ALLOWED_HEX = {THROWAWAY_KEY.hex(), GOLDEN["signature_header"][3:], COMMITMENT["sha256"]}
PIN = re.compile(r"--hash=sha256:([0-9a-f]{64})")
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules"}


def _r0_files():
    roots = [REPO / "src" / "guppi" / "r0", REPO / "tests" / "device_intelligence" / "r0"]
    files = [p for r in roots for p in r.rglob("*") if p.is_file() and not set(p.parts) & SKIP_DIRS]
    files += sorted((REPO / "docs" / "integration").glob("R0-TV-*.md"))
    return files


def test_r0_tv_21_scan_covers_the_r0_files():
    names = {p.name for p in _r0_files()}
    assert {"push.py", "guppi_r0_package.yaml", "verify.py", "ha_lint.py", "sender_golden.json", "R0-TV-READONLY-SPEC.md"} <= names


def test_r0_tv_21_no_tokens_keys_or_unknown_hex_in_r0_files():
    problems = []
    for p in _r0_files():
        text = p.read_bytes().decode("utf-8", "replace")
        if JWT.search(text):
            problems.append((p.name, "jwt-like token"))
        if PEM.search(text):
            problems.append((p.name, "private key block"))
        package_hashes = set(PIN.findall(text)) if p.name == "requirements-r0-optional.txt" else set()   # public wheel hashes
        for h in HEX64.findall(text):
            if h.lower() not in ALLOWED_HEX | package_hashes:
                problems.append((p.name, "unknown 64-hex value " + h[:8]))
    assert problems == []


def test_r0_tv_21_the_only_key_is_the_labelled_throwaway():
    assert GOLDEN["throwaway_key_hex"] == bytes(range(32)).hex()
    assert "THROWAWAY" in GOLDEN["_note"]


def test_r0_tv_21_no_key_or_secrets_files_anywhere_in_the_repo():
    bad = [p for p in REPO.rglob("*") if not set(p.relative_to(REPO).parts) & SKIP_DIRS and p.is_file()
           and (p.suffix in (".key", ".pem") or p.name in ("secrets.yaml", "r0.key", "receiver.key", "seq.json"))]
    assert bad == []


def test_r0_tv_21_scanner_catches_a_planted_value():
    planted = "ab" * 32
    assert HEX64.findall("key = '" + planted + "'") == [planted] and planted not in ALLOWED_HEX
    assert JWT.search("ey" + "JhbGciOiJIUzI1NiJ9.ey" + "JzdWIiOiIxMjM0NTY3ODkwIn0.x")
    assert PEM.search("-----BEGIN " + "RSA PRIVATE KEY-----")


def test_withheld_commitment_matches_the_spec():
    assert COMMITMENT["sha256"] == "9cd4948783f90384facb4826555291cae086b9f660723c4cf63117535c71bcd9"
    assert COMMITMENT["cases"] == 15 and COMMITMENT["set"] == "WH-01..WH-15" and COMMITMENT["run_in"] == "R0-PR3"
    assert COMMITMENT["sha256"] in SPEC and "WH-01 to WH-15 (15 cases)" in SPEC


def test_r0_tv_21_package_hashes_are_allowed_only_as_pins_in_the_requirements_file():
    text = (REPO / "tests" / "device_intelligence" / "r0" / "optional" / "requirements-r0-optional.txt").read_text()
    assert len(PIN.findall(text)) == 3 and len(HEX64.findall(text)) == 3
