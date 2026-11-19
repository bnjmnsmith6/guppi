"""CLI for `r0 stop` and `r0 erase-trial` (spec section 6).

Usage:

    python -m guppi.r0 stop TRIAL_DIR
    python -m guppi.r0 erase-trial TRIAL_DIR [--erasures-log PATH]

Does not write the live gate.  Authorizes nothing live.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    stop = sub.add_parser("stop", help="K2: create a KILL file in the trial directory")
    stop.add_argument("trial_dir", type=Path)
    erase = sub.add_parser("erase-trial", help="after K2, delete the trial directory and write an erase record")
    erase.add_argument("trial_dir", type=Path)
    erase.add_argument("--erasures-log", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.cmd == "stop":
        from .kill import request_stop
        request_stop(args.trial_dir)
        return 0
    from .erase import EraseTrialError, EraseTrialFailed, erase_trial
    try:
        record = erase_trial(args.trial_dir, erasures_log=args.erasures_log)
    except EraseTrialFailed as exc:
        print(f"erase failed: {exc}", file=sys.stderr)
        return 1
    except EraseTrialError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(
        f"erased files={record.get('files_removed')} records={record.get('records_removed')} "
        f"bytes={record.get('bytes')} ts={record.get('ts')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
