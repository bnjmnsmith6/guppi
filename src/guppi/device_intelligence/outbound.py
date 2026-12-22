"""What may leave the household in a research request (proposal section 6.2; DI-0-SPEC section 5)."""
from __future__ import annotations

import re
from collections import deque
from urllib.parse import quote

_TOKEN = re.compile(r"^[a-z0-9][a-z0-9 ._+-]{0,63}$")
DROPPED: deque = deque(maxlen=1000)   # a bounded log of dropped tokens: the field name and the reason, never the value


def outbound_tokens(record: dict) -> dict[str, str]:
    if not isinstance(record, dict):
        return {}
    keys = record.get("keys")
    keys = keys if isinstance(keys, dict) else {}
    raw = {"manufacturer": keys.get("manufacturer"), "model": keys.get("model"), "firmware": record.get("sw_version")}
    out = {}
    for name, value in raw.items():
        if value is None:
            continue
        v = value.lower() if isinstance(value, str) else None
        if v is not None and _TOKEN.match(v) and v == v.strip():
            out[name] = v
        else:
            DROPPED.append({"field": name, "reason": "TOKEN_NOT_ALLOWED"})
    return out


def fill_template(template: str, tokens: dict[str, str]) -> str | None:
    """The template with each placeholder replaced by its percent-encoded token, or ``None`` if a placeholder has no token."""
    if not isinstance(template, str) or not isinstance(tokens, dict):
        return None
    out = template
    for name in re.findall(r"\{([a-z]+)\}", template):
        if name not in ("manufacturer", "model", "firmware") or name not in tokens:
            return None
        value = tokens[name]
        if not isinstance(value, (str, bytes)):
            return None
        out = out.replace("{" + name + "}", quote(value, safe=""))
    return out
