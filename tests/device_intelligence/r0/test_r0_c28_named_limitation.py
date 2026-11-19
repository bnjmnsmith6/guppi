"""Named limitation C28 (spec 1.1; K-R0-10, Bedrock's ruling, adopted by GUPPI Lead).

While the limitation stands, an unlisted media state is answered with M1's existing frozen wording for the stored value
`other` (the c0398f0 text, template OBS_R0_MEDIA: 'HA still reports "other" (last heard ...; since ...).').  The answer must
never say the TV is off, never claim the TV is on or off, and never show the raw HA value.  M1 is not touched.
Offline, synthetic.
"""
from __future__ import annotations

import re
from datetime import timedelta

import pytest

import m1_answers as answers
from guppi.r0.adapter import Adapter
from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox

UNLISTED = ["off", "on", "standby", "foo_bar", "power_off", "turned_on", "screen_off", "other"]
POWER_CLAIMS = [r"\btv off\b", r"\btv on\b", r"\bis (?:on|off)\b", r"\bwas (?:on|off)\b", r"\bturned (?:on|off)\b",
                r"\bswitched (?:on|off)\b", r"\bpowered (?:on|off)\b", r"\bprobably on\b", r"\bmay be on\b",
                r"\bprobably off\b", r"\bmay be off\b", r"\bpower(?:ed)? is\b"]


def _answer(tmp_path, state):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row(state, T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"))
    adapter.start()
    return adapter.answer(now=T0 + timedelta(minutes=1))


@pytest.mark.parametrize("state", UNLISTED)
def test_c28_named_limitation_no_power_claim_and_no_raw_value(tmp_path, state):
    expl = _answer(tmp_path, state)
    answers.conforms(expl)                                   # M1's frozen oracle, unchanged
    text = " ".join(line.text for line in expl.lines)
    low = text.lower()
    for pattern in POWER_CLAIMS:
        assert not re.search(pattern, low), (pattern, text)
    assert not [line for line in expl.lines if line.kind == "INFERRED"]
    assert not [line for line in expl.lines if line.template.startswith("INF_")]
    if state != "other":
        assert f'"{state}"' not in text
        assert not re.search(r"\b" + re.escape(state) + r"\b", text)
    first = expl.lines[0]
    assert first.template == "OBS_R0_MEDIA"
    assert re.fullmatch(r'HA still reports "other" \(last heard [^;]+; since [^)]+\)\.', first.text), first.text
    assert [line.template for line in expl.lines] == ["OBS_R0_MEDIA", "UNK_NO_SOURCE", "NOTE_MEDIA_SILENT"]


def test_c28_named_limitation_is_recorded_in_spec_1_1_and_k_r0_10():
    from r0_helpers import REPO
    spec = (REPO / "docs" / "integration" / "R0-TV-READONLY-SPEC.md").read_text(encoding="utf-8")
    log = (REPO / "docs" / "integration" / "R0-DECISION-LOG.md").read_text(encoding="utf-8")
    assert "Named limitation C28" in spec
    assert ("K-R0-10 (Nov 19, 2026): C28 accepted as a named limitation (spec 1.1). Decided by Bedrock under Ben's "
            "delegation; adopted by GUPPI Lead.") in log
