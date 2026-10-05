"""tests/agent_ops: the development-only agent-operations foundation (tools/agent_ops).  It is importable as ``agent_ops``
with tools/ on the path; nothing here touches the GUPPI runtime."""
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
