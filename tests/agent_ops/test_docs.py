"""The contract documents stay in step with the code: edges, refusal codes and event kinds."""
from __future__ import annotations

import re
from pathlib import Path

from agent_ops import machine

DOCS = Path(__file__).resolve().parents[2] / "docs" / "agent-ops"
TOOLS = Path(__file__).resolve().parents[2] / "tools" / "agent_ops"


def _block(doc: str, name: str) -> dict[str, str]:
    text = (DOCS / doc).read_text()
    body = re.search(rf"```{name}\n(.*?)```", text, re.S).group(1)
    return dict(line.split(": ", 1) for line in body.strip().splitlines())


def test_the_documented_edges_are_the_machines():
    documented = {to: tuple(s.strip() for s in frm.split(",")) for to, frm in _block("state-machine.md", "edges").items()}
    assert documented == machine.EDGES


def test_every_refusal_code_is_documented_and_every_documented_code_exists():
    code = set(re.findall(r'_refuse\("([a-z_]+)"', (TOOLS / "machine.py").read_text()))
    for module in ("records.py", "machine.py"):
        code |= set(re.findall(r'Refused\("([a-z_]+)"', (TOOLS / module).read_text()))
    assert set(_block("state-machine.md", "codes")) == code


def test_the_documented_kinds_are_the_machines():
    assert list(_block("event-schema.md", "kinds")) == list(machine.KINDS)
