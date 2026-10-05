"""Secret detection for development records.

Records are committed to the repository, so nothing that looks like a credential may enter them. Two fail-safe behaviours:

* **refuse**: ``find_secrets`` lists every credential-shaped substring in a value (recursively through dicts and lists), and
  the recorder refuses to write an event that contains one.  Nothing is silently scrubbed from a structured field: a
  worker that put a token in a field must see the refusal.
* **scrub**: free-form captured text (command arguments and the bounded output tails) is scrubbed with ``scrub`` *before* it
  is placed in an event, and the event records how many substitutions were made.  The scrubbed text is then checked again
  by ``find_secrets``, so a pattern ``scrub`` missed but ``find_secrets`` catches still refuses the write.

The patterns are deliberately broad (false positives cost a refusal, false negatives leak a secret).  They are not a proof
that no secret can pass: a credential with no recognisable shape is invisible to any pattern.  That limit is stated in
docs/agent-ops/procedures.md.
"""
from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

# (name, pattern).  Order matters only for reporting.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("anthropic_or_openai_key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}")),
    ("url_credentials", re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@")),
    ("assignment", re.compile(r"(?i)\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
                              r"client[_-]?secret)\b\s*[:=]\s*(?!\[REDACTED\])['\"]?[^\s'\",;]{6,}")),
)

# Field names whose presence alone is refused in a record body, whatever the value (a value of exactly REDACTED is allowed).
SENSITIVE_KEYS = re.compile(r"(?i)^(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
                            r"client[_-]?secret|credentials?|cookie|authorization)$")


def scrub(text: str) -> tuple[str, int]:
    """``text`` with every credential-shaped substring replaced by ``[REDACTED]``, and the number of replacements."""
    count = 0
    for _, pattern in PATTERNS:
        text, n = pattern.subn(REDACTED, text)
        count += n
    return text, count


def find_secrets(value: Any, path: str = "$") -> list[tuple[str, str]]:
    """(json path, pattern name) for every credential-shaped string or sensitive key in ``value``."""
    found: list[tuple[str, str]] = []
    if isinstance(value, str):
        for name, pattern in PATTERNS:
            if pattern.search(value):
                found.append((path, name))
    elif isinstance(value, dict):
        for k, v in value.items():
            key = str(k)
            if SENSITIVE_KEYS.match(key) and v not in (None, REDACTED):
                found.append((f"{path}.{key}", "sensitive_key"))
            found.extend(find_secrets(key, f"{path}.<a key>"))                  # a key can itself be a secret (never echoed)
            found.extend(find_secrets(v, f"{path}.{key}"))
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            found.extend(find_secrets(v, f"{path}[{i}]"))
    return found
