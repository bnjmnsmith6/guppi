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
HIDDEN_CHARS = re.compile("[\u00ad\u061c\u180e\u200b-\u200f\u2060-\u2064\ufeff\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
_SENSITIVE_QUERY = re.compile(r"(?i)(token|key|secret|pass|pwd|auth|sig|cred|session|code)")
_URL_IN_TEXT = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s\"'<>]+")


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


def _redact_one_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        netloc = parts.netloc
        if "@" in netloc:                                  # userinfo: drop it whole (review fix R6)
            netloc = "REDACTED@" + netloc.rsplit("@", 1)[1]
        query = parts.query.replace(";", "&")
        pairs = parse_qsl(query, keep_blank_values=True)
        fragment = parts.fragment
        if "=" in fragment:
            fragment = urlencode([(k, "REDACTED" if _SENSITIVE_QUERY.search(k) else v)
                                  for k, v in parse_qsl(fragment, keep_blank_values=True)], safe="/:")
    except ValueError:
        return "[UNPARSEABLE URL REDACTED]"
    clean = [(k, "REDACTED" if _SENSITIVE_QUERY.search(k) else v) for k, v in pairs]
    q = urlencode(clean, safe="/:") if pairs else parts.query
    return urlunsplit((parts.scheme, netloc, parts.path, q, fragment))


def redact_url(text: str) -> str:
    """Credential-like parts of every URL in the text replaced with ``REDACTED``: query and fragment values whose names suggest a
    credential, and any userinfo (DI-0-SPEC 4.5; widened by review fix R6)."""
    if not isinstance(text, str):
        return text
    if looks_like_url(text) and "://" not in text:
        return _redact_one_url(text)
    return _URL_IN_TEXT.sub(lambda m: _redact_one_url(m.group(0)), text)
