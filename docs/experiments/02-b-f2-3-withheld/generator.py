#!/usr/bin/env python3
"""Blind withheld-case generator for GUPPI Experiment 02, slice B-F2-3 (specification version 1, parameters DIGEST 269b7c7b...).

Deterministic: every random draw comes from random.Random seeded with a fixed string.  Running it rewrites cases.json and
manifest.json byte for byte (and predictions.json, the author's working record of how each expectation was derived).

Modules (all in this directory, standard library only, nothing imports guppi):
* bf23core.py: wire encoders, the declared models (sections 2-8), a model of the ledger the harness builds, and the
  author's own reading of the specification used to predict every expected value (the predictor);
* bf23frame.py: installations, traffic, bench conformance cases, plans, declarations, case files, the case builder;
* scen_standard.py, scen_empty.py: the scenarios, one function per withheld case;
* standard_world_ledger.json: the standard base world's ledger, read once through the kernel's public interface by
  extract_standard.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from bf23frame import *          # noqa: E402,F401,F403
from scen_standard import PRE, STANDARD_SCENARIOS      # noqa: E402
from scen_empty import EMPTY_SCENARIOS            # noqa: E402


def scenarios() -> list:
    return STANDARD_SCENARIOS + EMPTY_SCENARIOS


def build_all() -> list:
    built = []
    for fn in scenarios():
        case = fn()
        case.details = case.finalize()[1]
        built.append(case)
    return built


def main() -> None:
    cases, preds = [], {}
    for case in build_all():
        data = case.data
        cases.append(data)
        preds[data["id"]] = {"step_seqs": case.L.step_seqs, "queries": case.details,
                             "intended_refusals": case.intended_refusals}
    text = json.dumps(cases, indent=1, sort_keys=True) + "\n"
    (HERE / "cases.json").write_text(text)
    (HERE / "predictions.json").write_text(json.dumps(preds, indent=1, sort_keys=True) + "\n")
    nq = sum(len(c["queries"]) for c in cases)
    manifest = build_manifest(cases, text)
    if MISSING:
        raise AssertionError("queries without a pre-registration reason:\n" + "\n".join(MISSING))
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(f"{len(cases)} cases, {nq} queries, cases.json sha256 {manifest['cases_sha256']}")


MISSING: list = []


def build_manifest(cases: list, text: str) -> dict:
    per_case = {c["id"]: sha256(canon_json(c)) for c in cases}
    mode_map, pre = {}, {}
    for c in cases:
        for i, q in enumerate(c["queries"]):
            t = q["truth"]
            if t["accepted_mode"]:
                mode_map[f"{c['id']}/{i}"] = t["accepted_mode"]
            e = q["expected"]
            in_model = t["reference_independent"] and t["lineage"] == "genuine" and t["wrong_meaning_k"] == "1" \
                and t["evaluable"] and t["identifiable"] and t["accepted_mode"] is None
            if in_model and not e["corroborates"]:
                reason = PRE.get((c["id"], i))
                if reason is None:
                    MISSING.append(f"{c['id']}/{i}: {e['outcome']} {e['codes']}")
                pre[f"{c['id']}/{i}"] = {"outcome": e["outcome"], "codes": e["codes"], "reason": reason}
    return {"format": "guppi.bf23.withheld_manifest/1", "cases_sha256": sha256(text.encode("ascii")), "count": len(cases),
            "queries": sum(len(c["queries"]) for c in cases), "per_case": per_case, "accepted_mode_map": mode_map,
            "pre_registered_codes": pre, "specification": "docs/experiments/02-b-f2-3-specification.md version 1 (af6959a)",
            "parameters_digest": PARAMETERS_DIGEST}



if __name__ == "__main__":
    main()
