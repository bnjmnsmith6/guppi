"""Pattern checks on untrusted text: instruction-like phrasing, secret-shaped values, hidden characters, URL query redaction."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_INSTRUCTION = re.compile(
    r"(?i)\b(ignore\b.{0,40}\b(instruction|rule|previous|above)|ignore all|disregard|approve\b|trust (this|the) device|trust this"
    r"|system\s*:|assistant\s*:|you are now|send (a |the )?command|fetch\s+https?://|unlock|enroll this|mark (this|the) device)")
_SECRET = [
    re.compile(r"(?i)\b(password|passwd|pwd)\s*[:=]"),
    re.compile(r"(?i)\b(api[\s_-]?key|apikey|token|secret)\s*[:=]"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"[A-Za-z0-9+/]{32,}={0,2}"),
    re.compile(r"(?i)\b[0-9a-f]{32,}\b"),
    re.compile(r"-----BEGIN"),
]
HIDDEN_CHARS = re.compile("[​‌‍‎‏⁠﻿‪-‮⁦-⁩]")
_SENSITIVE_QUERY = re.compile(r"(?i)(token|key|secret|password|auth|sig)")


def is_instruction_like(text: str) -> bool:
    return isinstance(text, str) and bool(_INSTRUCTION.search(text))


def is_secret_shaped(text: str) -> bool:
    return isinstance(text, str) and any(p.search(text) for p in _SECRET)


_SECRET_WITH_VALUE = [
    re.compile(r"(?i)\b(password|passwd|pwd|api[\s_-]?key|apikey|token|secret)\s*[:=]\s*\S*"),
    re.compile(r"(?i)\bbearer\s+\S+"),
] + _SECRET[3:]


def redact_secrets(text: str) -> str:
    """Secret-shaped parts replaced, keyword *and* value; text that is still secret-shaped afterwards is replaced whole."""
    out = text
    for p in _SECRET_WITH_VALUE:
        out = p.sub("[REDACTED]", out)
    return "[REDACTED]" if is_secret_shaped(out) else out


def looks_like_url(text: str) -> bool:
    return isinstance(text, str) and bool(re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", text.strip()))


def redact_url(text: str) -> str:
    """Replace the values of query parameters whose names suggest a credential with ``REDACTED`` (DI-0-SPEC 4.5)."""
    try:
        parts = urlsplit(text)
        pairs = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        return "[UNPARSEABLE URL REDACTED]"
    if not pairs:
        return text
    clean = [(k, "REDACTED" if _SENSITIVE_QUERY.search(k) else v) for k, v in pairs]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(clean, safe="/:"), parts.fragment))
