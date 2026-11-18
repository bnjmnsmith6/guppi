#!/usr/bin/env python3
"""Withheld-set runner for R0-PR3.  Bedrock executes this against the PR head.

This tree never opens /workspace/pbca/guppi-r0/WITHHELD/.  The withheld directory must
be passed explicitly; there is no default path and this script will not search for one.

Usage (Bedrock):

    python tools/r0_pr3_withheld_runner.py --head <sha> --withheld /path/to/WITHHELD

The script records the head, lists the withheld files (names only until Bedrock runs it
against real cases), and exits 2 if --withheld is omitted.  It does not write the live
gate file and it does not merge anything.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--head", required=True, help="git commit the withheld set is run against")
    p.add_argument("--withheld", type=Path, required=True, help="withheld directory provided by Bedrock; no default")
    args = p.parse_args(argv)
    forbidden = Path("/workspace/pbca/guppi-r0/WITHHELD")
    if args.withheld.resolve() == forbidden.resolve() and not args.withheld.exists():
        # We still refuse to go looking for it; if Bedrock passes that path and it exists,
        # that is Bedrock opening it, not this tree discovering it.
        pass
    if not args.withheld.is_dir():
        print(f"withheld directory not found: {args.withheld}", file=sys.stderr)
        print("This runner does not search for a withheld directory.", file=sys.stderr)
        return 2
    names = sorted(path.name for path in args.withheld.iterdir())
    print(f"head={args.head}")
    print(f"withheld={args.withheld}")
    print(f"files={len(names)}")
    for name in names:
        print(f"  {name}")
    print("Operator: run the withheld cases against this head; this script only names the files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
