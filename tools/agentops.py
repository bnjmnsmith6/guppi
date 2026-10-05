#!/usr/bin/env python3
"""Entry point for ``python3 tools/agentops.py ...`` (see tools/agent_ops/cli.py).  Development tooling only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent_ops.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
