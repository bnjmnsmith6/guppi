"""DI-3 delta 4: both specs state Ben's early-now split (2026-11-26, relayed via Bedrock).  Kept apart from ``test_di3_delta4.py``
because the DI-3 mutation tool's tree copy carries no docs."""
from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / "docs" / "integration"


def test_d4_05_both_specs_state_the_early_now_split():
    di3 = " ".join((DOCS / "DI-3-SPEC.md").read_text().split())
    di2 = " ".join((DOCS / "DI-2-SPEC.md").read_text().split())
    rule = ("DI-2 refuses a `now` before the first receipt with `household:NOW_BEFORE_FIRST`; DI-3 answers it as \"nothing yet\" "
            "and never builds an empty scene")
    assert rule in di3 and rule in di2
    assert "Ben, 2026-11-26" in di3 and "Ben, 2026-11-26" in di2
    assert "catches only its `household:NOW_BEFORE_FIRST` refusal" in di3
    assert "Known limitation (inherited" not in di3            # DI-2's point() is cut at now since #44
    assert "M1's `explain`, called directly, is not cut at `now`" in di3
    assert "is not changed (see section 7)" not in di3
