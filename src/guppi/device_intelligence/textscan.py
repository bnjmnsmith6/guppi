"""Pattern checks on untrusted text: instruction-like phrasing, secret-shaped values, hidden characters, URL query redaction."""
from __future__ import annotations

import re
from urllib.parse import unquote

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
HIDDEN_CHARS = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u180e\u200b-\u200f\u2028\u2029\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0"
                          "\u202a-\u202e\U000e0000-\U000e007f]")
_SENSITIVE_EXACT = frozenset({"p", "pw", "pwd", "pass", "passwd", "password", "code", "sig", "jwt", "psk", "auth", "key", "secret",
                              "token", "apikey", "session", "sessionid", "sid", "otp", "pin"})
_SENSITIVE_PARTS = frozenset({"token", "secret", "password", "passwd", "pwd", "credential", "credentials", "apikey", "session",
                              "signature", "authorization", "auth", "jwt", "psk", "otp"})
_SENSITIVE_SUFFIXES = ("token", "secret", "password", "apikey", "api_key", "passwd")
# a URL: scheme plus one or more slashes or backslashes, or a scheme-relative //host form; quotes stay inside
_URL_IN_TEXT = re.compile(r"(?i)(?:\b[a-z][a-z0-9+.-]*:[/\\]+|(?<![^\s\"'(<=])//)[^\s<>]+")
# userinfo runs to the *last* @ before the path, as URL parsers read it, so a raw @ in a password leaves nothing of it behind; a ? or #
# does not end the match, which can over-redact (never under-redact) an @ in a query or fragment, as before
_USERINFO = re.compile(r"(?i)([a-z][a-z0-9+.-]*:[/\\]*|(?<![^\s\"'(<=])//)([^\s/\\<>]+@)")
_KEYWORD_SECRET = [re.compile(r"(?i)\b(password|passwd|pwd)\s*[:=]"), re.compile(r"(?i)\b(api[\s_-]?key|apikey|token|secret)\s*[:=]"),
                   re.compile(r"(?i)\bbearer\s+\S+"), re.compile(r"-----BEGIN")]


def _sensitive_name(name: str) -> bool:
    n = name.strip().lower()
    if n in _SENSITIVE_EXACT or n.endswith(_SENSITIVE_SUFFIXES):
        return True
    return any(p in _SENSITIVE_PARTS for p in re.split(r"[_\-.\[\]]+", n) if p)


def has_keyword_secret(text: str) -> bool:
    return isinstance(text, str) and any(p.search(text) for p in _KEYWORD_SECRET)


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


def _redact_params(segment: str) -> str:
    """``name=value`` pairs separated by ``&`` or ``;``: values of sensitive names replaced; everything else kept byte for byte."""
    out = []
    for piece in re.split(r"([&;])", segment):
        if piece in ("&", ";") or "=" not in piece:
            out.append(piece)
            continue
        name, _, _value = piece.partition("=")
        # a server reads the name percent-decoded (``%74oken`` is ``token``); judge both spellings, and keep the name as written
        sensitive = _sensitive_name(name) or _sensitive_name(unquote(name))
        out.append(f"{name}=REDACTED" if sensitive else piece)
    return "".join(out)


def _redact_one_url(url: str) -> str:
    url = _USERINFO.sub(lambda m: m.group(1) + "REDACTED@", url)        # userinfo in any spelling of the authority
    head, sep, frag = url.partition("#")
    base, qsep, query = head.partition("?")
    if qsep:
        head = base + "?" + _redact_params(query)
    return head + (sep + _redact_params(frag) if sep else "")


def redact_url(text: str) -> str:
    """Credential-like parts of every URL in the text replaced with ``REDACTED``: userinfo, and query or fragment values whose names
    suggest a credential (DI-0-SPEC 4.5; widened by review fix R6 and re-review N5).  Text that is not a URL is returned unchanged."""
    if not isinstance(text, str):
        return text
    return _URL_IN_TEXT.sub(lambda m: _redact_one_url(m.group(0)), text)
