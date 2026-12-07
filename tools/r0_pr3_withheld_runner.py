#!/usr/bin/env python3
"""Withheld-set runner for R0-PR3.  Bedrock executes this against the PR head.

This tree never opens /workspace/pbca/guppi-r0/WITHHELD/.  The withheld directory must
be passed explicitly; there is no default path and this script will not search for one.

Usage (Bedrock):

    python tools/r0_pr3_withheld_runner.py --head <sha> --withheld /path/to/WITHHELD

Runnable cases are test_*.py, WH-*.py / wh-*.py, or *_test.py files in that directory.
They are executed with pytest against this repo (src/ on the path).  The script exits
0 if every case passed, 1 if a case failed, and 2 if the directory or cases are missing.
It does not write the live gate file and it does not merge anything.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _cases(withheld: Path) -> list[Path]:
    out = []
    for path in sorted(withheld.rglob("*.py")):
        name = path.name
        if name.startswith(("test_", "WH-", "wh-")) or name.endswith("_test.py"):
            out.append(path)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--head", required=True, help="git commit the withheld set is run against")
    p.add_argument("--withheld", type=Path, required=True, help="withheld directory provided by Bedrock; no default")
    args = p.parse_args(argv)
    if not args.withheld.is_dir():
        print(f"withheld directory not found: {args.withheld}", file=sys.stderr)
        print("This runner does not search for a withheld directory.", file=sys.stderr)
        return 2
    cases = _cases(args.withheld)
    print(f"head={args.head}")
    print(f"withheld={args.withheld}")
    print(f"cases={len(cases)}")
    for path in cases:
        print(f"  {path.relative_to(args.withheld)}")
    if not cases:
        print("no runnable cases found (expected test_*.py, WH-*.py, or *_test.py)", file=sys.stderr)
        return 2
    env = os.environ.copy()
    src = str(REPO / "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    cmd = [sys.executable, "-m", "pytest", *[str(c) for c in cases], "-q", f"--rootdir={REPO}"]
    proc = subprocess.run(cmd, cwd=str(REPO), env=env)
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
