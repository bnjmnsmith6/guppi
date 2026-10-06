"""tests/agent_ops: the development-only agent-operations foundation (tools/agent_ops).  It is importable as ``agent_ops``
with tools/ on the path; nothing here touches the GUPPI runtime."""
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


@pytest.fixture()
def merges_enabled(monkeypatch):
    """Merge observation is disabled in v1 (policy.py); tests of the dormant implementation turn it on."""
    from agent_ops import policy
    monkeypatch.setattr(policy, "MERGE_OBSERVATION_ENABLED", True)
