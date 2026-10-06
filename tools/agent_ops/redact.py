"""Secret and personal-data detection for development records.

Records are committed to the repository, so nothing that looks like a credential or household data may enter them.

* **Known values first.** At start-up the recorder collects the values (8 characters or more) of environment variables
  whose names look like credentials (``TOKEN``, ``SECRET``, ``KEY``, ...).  Any occurrence of such a value, raw or in
  base64, hex or percent-encoded form, is a finding.  The values are held in memory only.
* **Patterns second.** Known token prefixes, PEM headers, ``Authorization`` schemes, URL user-info, and ``name=value``
  pairs whose name contains a credential word (``GITHUB_TOKEN=...`` included).
* **Personal data** (``find_pii``): e-mail addresses (except an allow-list of no-reply and example domains), private
  and link-local IP addresses, and MAC addresses.

Two behaviours, both fail-safe:

* captured text (command arguments, output tails) is **scrubbed** with ``scrub`` before it is placed in an event;
* every event is **scanned** by ``find_secrets`` and ``find_pii`` before it is sealed, and an event with a finding is
  refused.  The refusal record names only JSON paths and detector names, never the value (records.py).

A scanner error, nesting deeper than ``MAX_DEPTH`` or a string longer than ``MAX_STRING`` is itself a finding (fail
closed).  No pattern set proves that no secret can pass: a credential with no recognisable shape, held in no environment
variable, is invisible.  That limit is stated in docs/agent-ops/procedures.md.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import urllib.parse
from typing import Any, Iterable

REDACTED = "[REDACTED]"
MAX_DEPTH = 32
MAX_STRING = 64 * 1024

_CRED_WORDS = r"(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|client[_-]?secret|credentials?)"

# a value that names a credential's state, or stands in for one, rather than being one
_NOT_A_VALUE = {"required", "optional", "enabled", "disabled", "expired", "invalid", "missing", "present", "provided",
                "none", "null", "true", "false", "redacted", "hidden", "masked", "unset", "empty", "string", "number",
                "boolean", "integer", "default", "unknown", "revoked", "rotated", "pending"}
# a complete pytest node id, JUnit case id or parametrized test name, whose parameters may read like assignments
_TEST_ID = re.compile(r"(?:[\w./-]+(?:\.py)?::[\w.:]+|test\w*)(?:\[[^\]\s]*\])?")
# a value that is code, not a credential: a call such as _source_tokens() or getpass.getpass() (a lower-case identifier
# that is not itself credential-shaped, with one argument list), or a dotted reference such as os.environ[ or self.token
# that is not credential-shaped either
_CALL = re.compile(r"(?P<name>[a-z_][A-Za-z0-9_.]*)\([^()]*\)")
# a placeholder that stands in for a value, matched in full: $VAR, ${VAR}, %(name)s, <value>, {{ template }}, when the
# name in it is not itself credential-shaped ($PGPASS is a reference; $ecretPass99 is a password)
_PLACEHOLDER = re.compile(r"\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|%\([A-Za-z_]\w*\)[sd]|<[A-Za-z_][\w .-]*>|\{\{[^{}]+\}\}")
_REFERENCE = re.compile(r"[a-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+[(\[]?")


def _credential_like(value: str) -> bool:
    """A value that could be a credential: letters with a digit, mixed case, a base64 symbol, or 16 characters or more.
    "endpoint", "enabled", "expired" or "123456" are not; "Hunter2Secret" and "s3cr3t" are."""
    letters = any(c.isalpha() for c in value)
    return (letters and any(c.isdigit() for c in value)) or (any(c.islower() for c in value) and
                                                             any(c.isupper() for c in value)) \
        or any(c in "/+=" for c in value) or len(value) >= 16


class _Filtered:
    """A pattern whose matches are kept only where ``keep(match)`` holds (``search`` and ``subn`` as for a regex)."""

    def __init__(self, pattern: re.Pattern[str], keep):
        self.pattern, self.keep = pattern, keep

    def search(self, text: str):
        return next((m for m in self.pattern.finditer(text) if self.keep(m)), None)

    def subn(self, repl: str, text: str) -> tuple[str, int]:
        n = 0

        def sub(m: re.Match[str]) -> str:
            nonlocal n
            if self.keep(m):
                n += 1
                return repl
            return m.group(0)
        return self.pattern.sub(sub, text), n


# (name, pattern).  Order matters only for reporting.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("google_oauth", re.compile(r"\bya29\.[0-9A-Za-z_-]{20,}")),
    ("anthropic_or_openai_key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}")),
    ("xai_key", re.compile(r"\bxai-[A-Za-z0-9_-]{20,}")),
    ("other_vendor_token", re.compile(r"\b(?:glpat-|hf_|npm_|pypi-|sk_live_|rk_live_)[A-Za-z0-9_-]{16,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    # a scheme and a credential-like value (prose such as "basic functionality" or "token verification" is not one):
    # Bearer with any long value; Basic and Token with a value holding a digit; an Authorization header
    ("auth_scheme", re.compile(r"\b[Bb]earer\s+[A-Za-z0-9._~+/=-]{16,}"
                               r"|\b(?:Basic|Token)\s+(?=[A-Za-z0-9._~+/=-]*\d)[A-Za-z0-9._~+/=-]{12,}"
                               r"|(?i:\bauthorization\b)\s*[:=]\s*(?:[A-Za-z]+\s+)?[A-Za-z0-9._~+/=-]{8,}")),
    ("url_userinfo", re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://(?!git@)[^\s/@]+@")),
    # name=value or name: value, with a credential-shaped value (see _credential_like); never the "::" of a pytest
    # node id, nor a "[name=value]" test parameter, nor a call such as "tokens = _source_tokens()".  The value's extent
    # never depends on reading a quoting dialect: a quoted value is taken as it stands only when it holds no quote
    # character and no backslash and its closing quote is followed by a boundary (whitespace, , ; ) ] } or the end);
    # anything else after an opening quote is ambiguous and runs to the end of the line (fail closed: over-redaction,
    # never a guess); a bare value runs to the next whitespace, less trailing , ; ]
    ("assignment", _Filtered(re.compile(r"(?i)(?P<key>\b[A-Za-z0-9_.-]*" + _CRED_WORDS + r"[A-Za-z0-9_]*)['\"]?\s*"
                                        r"(?:=|:(?!:))\s*(?!\[REDACTED\])(?!:)"
                                        r"(?:(?P<q>['\"])(?P<quoted>[^\n'\"\\]*)(?P=q)(?=[\s,;)\]}]|\Z)"
                                        r"|['\"](?P<open>[^\n]*)"
                                        r"|(?P<value>[^\s'\"]\S*?)(?=[,;\]]*(?:\s|\Z)))"),
                             lambda m: _assignment(m))),
)

def _assignment(m: re.Match[str]) -> bool:
    """Whether a ``name=value`` match holds a credential.  When the name ends in the credential word itself
    (``password``, ``MYSQL_PWD``, ``api_key``), any value of six characters or more does, unless it names a state
    (``required``, ``expired``) or stands in for one (``$VAR``, ``<value>``); when the word is inside a longer name
    (``token_count``, ``password_reset``), only a credential-shaped value does.  Never a call (``_source_tokens()``) or
    a dotted reference that is not credential-shaped, a placeholder matched in full, or a parameter inside a complete
    test id.  The value is what the pattern spans, its surrounding quotes set aside; a subscript such as
    ``os.environ["TOKEN"]`` is judged by the reference before it."""
    raw = m.group("quoted") if m.group("q") else m.group("open") if m.group("open") is not None else m.group("value")
    value = (raw or "").strip().strip("'\"")
    if len(value) < 6:
        return False
    start = max(m.string.rfind(c, 0, m.start()) for c in " \t\n\r") + 1
    token = re.match(r"\S*", m.string[start:]).group(0)
    head = re.match(r"[^'\",;\]\s]*", value).group(0)
    call = _CALL.fullmatch(value)
    subscript = head.endswith(("[", "(")) and _REFERENCE.fullmatch(head) and not _credential_like(head)
    if _TEST_ID.fullmatch(token) or (call and not _credential_like(call.group("name"))) \
            or (_REFERENCE.fullmatch(value) and not _credential_like(value)) or subscript:
        return False
    if re.search(_CRED_WORDS + r"$", m.group("key"), re.I):
        placeholder = _PLACEHOLDER.fullmatch(value) and not _credential_like(re.sub(r"[^A-Za-z0-9]", "", value))
        return value.rstrip(".!?:").lower() not in _NOT_A_VALUE and not placeholder
    return _credential_like(value)


# Field names whose presence alone is refused in a record body (a value of exactly REDACTED is allowed).
SENSITIVE_KEYS = re.compile(r"(?i)^[a-z0-9_.-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
                            r"client[_-]?secret|credentials?|cookie|authorization)$")

# Command-line flags whose following argument is a credential.
SECRET_FLAGS = frozenset({"--password", "--passwd", "--token", "--api-key", "--apikey", "--secret", "--client-secret",
                          "--auth", "--access-key", "--private-key"})

# A variable holds a credential when a word of its name is a credential word (TOKEN, SECRET, PASSWORD, KEY, ...) or ends
# in one (PGPASSWORD, NGROK_AUTHTOKEN), and it is not an id, a URL, a path, a socket or git's own configuration
# (GIT_CONFIG_KEY_0 names a configuration key, not a secret), nor the shell's working directory (PWD, OLDPWD).
_SECRET_WORDS = {"TOKEN", "TOKENS", "SECRET", "SECRETS", "PASSWORD", "PASSWD", "PASS", "PWD", "KEY", "APIKEY", "AUTH",
                 "CREDENTIAL", "CREDENTIALS", "CRED", "CREDS", "COOKIE", "PAT", "PRIVATE", "PASSPHRASE", "SSHPASS"}
_SECRET_ENDINGS = ("PASSWORD", "PASSWD", "PASSPHRASE", "TOKEN", "SECRET", "APIKEY")
_NOT_SECRET = re.compile(r"(?i)(?:_(?:ID|URL|URI|FILE|PATH|DIR|NAME|HOST|PORT|TYPE|MODE|SOCK)$|^GIT_CONFIG_|^(?:OLD)?PWD$)")


def _secret_var(name: str) -> bool:
    words = [w for w in re.split(r"[^A-Za-z0-9]+", name.upper()) if w]
    return not _NOT_SECRET.search(name) and any(w in _SECRET_WORDS or w.endswith(_SECRET_ENDINGS) for w in words)


def _path_like(value: str) -> bool:
    """An absolute path (GOOGLE_APPLICATION_CREDENTIALS names a file; the file is the secret, not its name)."""
    return bool(re.fullmatch(r"/[\w.@-]+(?:/[\w.@-]+)+/?", value))
OWN_VARS = ("GUPPI_AGENT_",)          # the tooling's own identity variables (worker, session, task): not credentials
_known: list[tuple[str, str]] | None = None


def _encodings(value: str) -> Iterable[str]:
    """The value raw, in hex (both cases), percent-encoded (both cases of the escapes) and in standard and URL-safe
    base64 at each alignment."""
    raw = value.encode()
    seen: set[str] = set()
    forms = [value, raw.hex(), raw.hex().upper()]
    for q in (urllib.parse.quote(value, safe=""), urllib.parse.quote(value)):      # the default keeps "/"
        if q != value:
            forms += [q, re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), q)]
    for offset in range(3):                      # base64 of the value at each alignment, without the unstable edges
        for enc in (base64.b64encode, base64.urlsafe_b64encode):
            b = enc(b"\0" * offset + raw).decode()
            start = (offset * 4 + 2) // 3 + (1 if offset else 0)
            core = b[start:len(b) - 3]
            if len(core) >= 8:
                forms.append(core)
    for f in forms:
        if f not in seen:
            seen.add(f)
            yield f


def load_known_values(env: dict[str, str] | None = None, extra: Iterable[str] = ()) -> int:
    """Collect credential values from the environment (and ``extra``) once; returns how many forms are held."""
    global _known
    env = dict(os.environ) if env is None else env
    values = {v for k, v in env.items() if _secret_var(k) and len(v) >= 8 and not k.startswith(OWN_VARS)
              and not _path_like(v)}
    values.update(v for v in extra if len(v) >= 8)
    _known = [(form, "known_value") for v in sorted(values) for form in _encodings(v)]
    return len(_known)


def _known_values() -> list[tuple[str, str]]:
    if _known is None:
        load_known_values()
    return _known or []


def scrub(text: str) -> tuple[str, int]:
    """``text`` with every known value and credential-shaped substring replaced by ``[REDACTED]``, and the count."""
    count = 0
    for form, _ in _known_values():
        if form in text:
            count += text.count(form)
            text = text.replace(form, REDACTED)
    for _, pattern in PATTERNS:
        text, n = pattern.subn(REDACTED, text)
        count += n
    text, n = scrub_pii(text)
    return text, count + n


# A credential word in a name followed by an assignment ("password=", "api_key:", "--db-token="): in a field that must
# not carry free text (a test id, an argv element, an environment value), its presence alone makes the field suspicious,
# whatever follows, so the field is omitted whole rather than its value guessed at.  "::" (a pytest node id) is not one.
_CRED_ASSIGNMENT = re.compile(r"(?i)[A-Za-z0-9_.-]*" + _CRED_WORDS + r"[A-Za-z0-9_.-]*['\"]?\s*(?:=|:(?!:))")
_CRED_FLAG = re.compile(r"(?i)-{1,2}[A-Za-z0-9_.-]*" + _CRED_WORDS + r"[A-Za-z0-9_.-]*")
_PLAIN = re.compile(r"[A-Za-z0-9_.,:/+= -]{0,200}")


def suspicious(text: str) -> bool:
    """Whether a structured field may carry a credential: a known value, a pattern find_secrets reports, or a credential
    word assigned anything at all."""
    return any(form in text for form, _ in _known_values()) or bool(_string_findings(text)) \
        or bool(_CRED_ASSIGNMENT.search(text))


def minimize(text: str) -> tuple[str, int]:
    """A structured field (a test id, an argv element) as it may be recorded: unchanged, or replaced whole by
    ``[REDACTED]`` when it is suspicious.  Never partly redacted: a guess at where a value ends is what this avoids."""
    return (REDACTED, 1) if suspicious(text) else (text, 0)


def safe_value(value: str) -> Any:
    """An environment value as it may be recorded: a short, plain value (letters, digits and ``_.,:/+= -``, no
    credential word assigned) as it is; anything else only as its sha256."""
    if _PLAIN.fullmatch(value) and not suspicious(value):
        return value
    return {"sha256": hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()}


def scrub_argv(argv: list[str]) -> tuple[list[str], int]:
    """A command line as it may be recorded: a flag naming a credential keeps its name and loses its value (``--token
    X`` and ``--token=X`` alike), and any other element that is suspicious is replaced whole."""
    out, total, hide_next = [], 0, False
    for a in argv:
        if hide_next:
            out.append(REDACTED)
            total += 1
            hide_next = False
            continue
        flag, eq, _val = a.partition("=")
        if flag in SECRET_FLAGS or _CRED_FLAG.fullmatch(flag):
            if eq:
                out.append(f"{flag}={REDACTED}")
                total += 1
            else:
                out.append(a)
                hide_next = True
            continue
        a, n = minimize(a)
        out.append(a)
        total += n
    return out, total


def _string_findings(value: str) -> list[str]:
    found = [name for form, name in _known_values() if form in value]
    found += [name for name, pattern in PATTERNS if pattern.search(value)]
    return found


def find_secrets(value: Any, path: str = "$") -> list[tuple[str, str]]:
    """(json path, detector name) for every credential-shaped string, known value or sensitive key in ``value``.
    Fails closed: an error, excessive nesting or an oversized string is reported as a finding."""
    try:
        return _find(value, path, 0, _secret_hits)
    except Exception as exc:                     # noqa: BLE001 - fail closed on any scanner failure
        return [(path, f"scanner_error:{type(exc).__name__}")]


def _secret_hits(value: str, path: str) -> list[tuple[str, str]]:
    return [(path, n) for n in _string_findings(value)]


_PLAIN_KEY = re.compile(r"[a-z][a-z0-9_]{0,31}")


def _segment(key: str) -> str:
    """A dict key as it may appear in a reported path: a plain lower-case field name that itself holds nothing
    sensitive, or the placeholder ``<key>`` (a refusal record must never echo what it refused)."""
    if _PLAIN_KEY.fullmatch(key) and not _string_findings(key) and not _pii_hits(key, ""):
        return key
    return "<key>"


def _find(value: Any, path: str, depth: int, hits) -> list[tuple[str, str]]:
    if depth > MAX_DEPTH:
        return [(path, "too_deep")]
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            return [(path, "string_too_long")]
        return hits(value, path)
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for k, v in value.items():
            key = str(k)
            seg = _segment(key)
            if hits is _secret_hits and SENSITIVE_KEYS.match(key) and v not in (None, REDACTED):
                found.append((f"{path}.{seg}", "sensitive_key"))
            found.extend(_find(key, f"{path}.<key>", depth + 1, hits))
            found.extend(_find(v, f"{path}.{seg}", depth + 1, hits))
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            found.extend(_find(v, f"{path}[{i}]", depth + 1, hits))
    return found


# -- personal data ------------------------------------------------------------------------------------------------------

EMAIL_ALLOW = re.compile(r"(?i)^(?:noreply@anthropic\.com|[^@]+@users\.noreply\.github\.com|[^@]+@example\.(?:com|org|net|invalid)"
                         r"|git@[a-z0-9.-]+)$")                    # git@host is a git remote, not a person
PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("private_ipv4", re.compile(r"\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168|169\.254)\.\d{1,3}\.\d{1,3}\b")),
    ("mac_address", re.compile(r"\b[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}\b")),
    ("link_local_ipv6", re.compile(r"(?i)\bfe80::[0-9a-f:]+")),
)


def _pii_hits(value: str, path: str) -> list[tuple[str, str]]:
    out = []
    for name, pattern in PII_PATTERNS:
        for m in pattern.finditer(value):
            if name == "email" and EMAIL_ALLOW.match(m.group(0)):
                continue
            out.append((path, name))
            break
    return out


def find_pii(value: Any, path: str = "$") -> list[tuple[str, str]]:
    try:
        return _find(value, path, 0, _pii_hits)
    except Exception as exc:                     # noqa: BLE001
        return [(path, f"scanner_error:{type(exc).__name__}")]


def scrub_pii(text: str) -> tuple[str, int]:
    count = 0
    for name, pattern in PII_PATTERNS:
        def repl(m: re.Match[str]) -> str:
            nonlocal count
            if name == "email" and EMAIL_ALLOW.match(m.group(0)):
                return m.group(0)
            count += 1
            return f"[{name.upper()}]"
        text = pattern.sub(repl, text)
    return text, count
