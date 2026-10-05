#!/usr/bin/env python3
"""Replay every withheld case with tests/bf23_support.replay (never evaluate) and compare the kernel's ledger with the
generator's model of it: last_seq after every step, the refused governance steps, and every observation the kernel
derived from every payload the case ingests (property, value, validity, event time).

Run from the repository root:  python3 <OUT>/check_cases.py [case id ...]
"""
from __future__ import annotations

import json
import sys
import time
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = ["src", "tests", str(HERE)]

import bf23_support as B                               # noqa: E402
import generator as G                                  # noqa: E402
from bf23core import iso, from_us                      # noqa: E402


def dec(text):
    d = json.loads(text)
    if d["t"] == "n":
        return Fraction(d["v"])
    return d["v"]


def check(case_obj, data) -> list[str]:
    problems = []
    t0 = time.time()
    world = B.replay(data)
    el = time.time() - t0
    L = case_obj.L
    if world.seqs != L.step_seqs:
        for i, (a, b) in enumerate(zip(world.seqs, L.step_seqs)):
            if a != b:
                problems.append(f"step {i} ({data['steps'][i]['op']}): kernel last_seq {a}, model {b}")
                break
        if len(world.seqs) != len(L.step_seqs):
            problems.append("step count differs")
    refused = sorted(world.notes.get("refused", {}))
    if refused != sorted(case_obj.intended_refusals):
        problems.append(f"refused steps {world.notes.get('refused')} != intended {case_obj.intended_refusals}")
    kobs = {}
    for e in world.kernel.events("derivation"):
        for ent in e["body"]["entries"]:
            kobs[ent["raw_seq"]] = (ent["interpretation"][4], [(o[4], o[5], dec(o[6]), o[16] == "valid", o[10]) for o in ent["observations"]])
    base_n = getattr(L, "std_raw_count", 0)
    for r in L.raws[base_n:]:
        disp, ko = kobs.get(r.seq, (None, None))
        if ko is None:
            problems.append(f"raw {r.seq}: no derivation in the kernel")
            continue
        if (disp == "quarantined") != (r.quarantine is not None):
            problems.append(f"raw {r.seq}: kernel {disp}, model quarantine={r.quarantine}")
            continue
        mine = sorted((o.resource, o.prop, o.value if not isinstance(o.value, int) else o.value, o.valid,
                       None if o.t is None else int((o.t - G.C.EPOCH0).total_seconds() * 1_000_000)) for o in r.obs
                      if o.prop in ("state", "power_w", "power_pct_of_nameplate", "current_a", "line_voltage_v", "meter_power_w",
                                    "nameplate_input_w"))
        theirs = sorted(x for x in ko if x[1] in ("state", "power_w", "power_pct_of_nameplate", "current_a", "line_voltage_v",
                                                  "meter_power_w", "nameplate_input_w"))
        if [m[:4] + (m[4],) for m in mine] != [t[:4] + (t[4],) for t in theirs]:
            problems.append(f"raw {r.seq} ({r.source}): observations differ\n  model {mine[:4]}\n  kernel {theirs[:4]}")
    print(f"{data['id']}: replay {el:.2f}s, {len(data['steps'])} steps, last_seq {world.seqs[-1] if world.seqs else '-'}, "
          f"{'OK' if not problems else str(len(problems)) + ' problems'}")
    return problems


def main(ids):
    built = G.build_all()
    bad = 0
    for case_obj in built:
        data = case_obj.data
        if ids and data["id"] not in ids:
            continue
        probs = check(case_obj, data)
        for p in probs[:6]:
            print("   ", p)
        bad += bool(probs)
    print("cases with problems:", bad)
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
