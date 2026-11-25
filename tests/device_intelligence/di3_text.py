"""DI-3 (offline observation tracking): the frozen-template oracle.  Test code only.  Reads the hand-frozen fixtures/di3/TEMPLATES.json
(sha256 pinned here), never the renderer's own table, and checks every rendered line against it."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

FILE = Path(__file__).parent / "fixtures" / "di3" / "TEMPLATES.json"
SHA256 = "ccc4e88a5bad886b210c3731a0ab50240cf99725920c43be9d52918eca872504"
QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')
FORBIDDEN = ("worked", "succeeded", "confirmed", "verified that", "turned on", "turned off", "is on", "is off", "failed", "offline")


def frozen() -> dict:
    raw = FILE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == SHA256, "fixtures/di3/TEMPLATES.json changed without updating its pin"
    return json.loads(raw)


def bare(text: str) -> str:
    """What GUPPI itself says: quoted (untrusted or configured) text removed."""
    return QUOTED.sub('""', text)


def line_ok(x) -> None:
    table = frozen()
    tags, vocab = table["templates"], table["vocab"]
    assert x.template in tags, x.template
    kind, text = tags[x.template]
    assert x.kind == kind, (x.template, x.kind)
    slots = dict(x.slots)
    assert set(re.findall(r"\{(\w+)\}", text)) == set(slots), (x.template, sorted(slots))
    for k, v in slots.items():
        if k in vocab:
            assert v in vocab[k], (x.template, k, v)
    assert x.text == re.sub(r"\{(\w+)\}", lambda m: slots[m.group(1)], text), x.template
    said = bare(x.text).lower()
    for word in FORBIDDEN:
        assert not re.search(r"\b" + re.escape(word) + r"\b", said), (x.template, word)
    if "assum" in said and x.kind == "OBSERVED":
        raise AssertionError(f"{x.template}: an OBSERVED line talks about an assumption")


def lines_ok(lines) -> list:
    for x in lines:
        line_ok(x)
    return [x.template for x in lines]
