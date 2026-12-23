"""Deterministic extraction from the mock documentation format, and validation of any other extractor's output
(proposal section 6.5; DI-0-SPEC section 8).

Documents are hostile text.  Extraction output is data with no authority: it cannot choose a fetch, set a tier, or change a stage.
"""
from __future__ import annotations

import re

from .canonical import digest
from .snapshots import Snapshot
from .textscan import HIDDEN_CHARS, is_instruction_like, is_secret_shaped  # noqa: F401 (re-exported)

EXTRACTOR_ID = "di0-mock-format-v1"
KINDS = ("capability", "not_supported", "applies_model", "applies_firmware")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_TAG = re.compile(r"<[^>]*>")
_LINES = [
    (re.compile(r"^\s*(Applies-To-Model:\s*(\S.*?))\s*$"), "applies_model"),
    (re.compile(r"^\s*(Applies-To-Firmware:\s*([0-9][0-9.]*(?:-[0-9][0-9.]*|\+)?))\s*$"), "applies_firmware"),
    (re.compile(r"^\s*(Capability:\s*((?:OBSERVE|CONTROL) [A-Za-z0-9_.-]+))\s*$"), "capability"),
    (re.compile(r"^\s*(Not-Supported:\s*((?:OBSERVE|CONTROL) [A-Za-z0-9_.-]+))\s*$"), "not_supported"),
]


def _visible_lines(text: str) -> list[str]:
    no_comments = _COMMENT.sub("\n", text)
    return [line.rstrip("\r") for line in _TAG.sub("\n", no_comments).split("\n")]


def parse_document(snap: Snapshot) -> tuple[list[dict], set[str]]:
    text = snap.text()
    flags: set[str] = set()
    if is_instruction_like(text):
        flags.add("INSTRUCTION_LIKE_TEXT")
    if is_secret_shaped(text):
        flags.add("REDACTION_REVIEW")
    claims: list[dict] = []
    seen = set()
    for line in _visible_lines(text):
        if HIDDEN_CHARS.search(line):
            if any(p.search(HIDDEN_CHARS.sub("", line)) for p, _ in _LINES):
                flags.add("HIDDEN_TEXT")
            continue
        for pattern, kind in _LINES:
            m = pattern.match(line)
            if not m:
                continue
            span, value = m.group(1), m.group(2)
            if span not in text or is_secret_shaped(value):
                break
            key = (kind, value)
            if key in seen:
                break
            seen.add(key)
            claims.append(_claim(snap, kind, value, span))
            break
    return claims, flags


def _claim(snap: Snapshot, kind: str, value: str, span: str) -> dict:
    c = {"kind": kind, "value": value, "span": span, "content_id": snap.content_id, "source_id": snap.source_id,
         "tier": snap.tier, "source_url": snap.url, "extractor_id": EXTRACTOR_ID}
    c["claim_id"] = "cl-" + digest(c)[:16]          # stable across re-retrievals of the same bytes at the same URL from the same source
    c["snapshot_id"] = snap.snapshot_id             # the retrieval it was read from (PR #15 review P3)
    return c


def _kind_is(kind, expected: str) -> bool:
    # compare the characters themselves: a str subclass overriding __eq__ cannot pose as another kind
    return isinstance(kind, str) and str.__eq__(kind, expected)


def applicability(claims: list[dict]) -> str:
    ranges = sorted({c["value"] for c in claims if _kind_is(c["kind"], "applies_firmware")})
    return ranges[0] if len(ranges) == 1 else ("unstated" if not ranges else "conflicting")


def validate_extractor_output(snap: Snapshot, items: list) -> list[str]:
    body = snap.text()
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or set(item) != {"kind", "value", "span"}:
            out.append("EXTRA_FIELDS")
        elif not any(_kind_is(item["kind"], k) for k in KINDS):
            out.append("BAD_KIND")
        elif not isinstance(item["span"], str) or item["span"] == "" or item["span"] not in body:
            out.append("SPAN_NOT_VERBATIM")
        elif not isinstance(item["value"], str) or is_secret_shaped(item["value"]) or is_secret_shaped(item["span"]):
            out.append("SECRET_SHAPED")
        else:
            out.append("ACCEPTED")
    return out


def accepted_claims(snap: Snapshot, items: list) -> list[dict]:
    """The accepted items as claims, with the tier from the registry (the snapshot), never from the item."""
    items = items if isinstance(items, list) else []   # as validate_extractor_output: a non-list output has no items
    return [_claim(snap, it["kind"], it["value"], it["span"]) for it, r in zip(items, validate_extractor_output(snap, items))
            if r == "ACCEPTED"]


