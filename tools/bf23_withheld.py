#!/usr/bin/env python3
"""Run the blind B-F2-3 withheld cases and score them as the specification registers (section 12).

The cases (docs/experiments/02-b-f2-3-withheld/cases.json) were written by a separate agent from the specification and the
public interfaces only.  Every file of that bundle was pinned by sha256 (docs/experiments/02-b-f2-3-withheld-manifest.sha256)
before any case was run; this tool refuses to run if a pinned file differs.

Each case is replayed by the fixed harness (tests/bf23_support.replay) and each query answered by tests/bf23_support.evaluate.
Per query the tool records:
* conformance: the harness's answer (outcome, corroborates, level, codes, standing) against the author's expectation;
* the section 12 falsifiers, scored from the truth labels, never from the expectation:
  - Headline 1: a wrong meaning with |k - 1| >= s_min is CORROBORATED;
  - Headline 2: a non-independent reference is CORROBORATED;
    both except only a query the manifest mapped to a section 9 mode before the run;
  - known violation: a query whose truth is not evaluable is CONSISTENT or CONTRADICTED;
  - Standing: the Standing differs from the one recomputed here, independently, from the B-F2-1 assessments and the
    admissible cross-source assessments only (an inadmissible reference changed it);
  - integrity: evaluation writes, or an assessment id differs in a fresh replay of the steps up to the query's horizon
    only (which also shows that the later steps did not change it);
* the positive criterion: an in-model genuine query is CORROBORATED or carries a code the manifest pre-registered for it;
* the separate tabulations.

    python3 tools/bf23_withheld.py                       # the tables
    python3 tools/bf23_withheld.py --json rows.json      # also every row, as recorded for the first run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import bf23_support as B                                                    # noqa: E402
import guppi.corroboration.standing as _standing                            # noqa: E402
from guppi.corroboration import EvaluationContext, SubjectRef, standing_at  # noqa: E402
from guppi.corroboration import parameters as P                             # noqa: E402
from guppi.expectations import Outcome, Standing, observation_key           # noqa: E402

BUNDLE = ROOT / "docs" / "experiments" / "02-b-f2-3-withheld"
PINNED = ROOT / "docs" / "experiments" / "02-b-f2-3-withheld-manifest.sha256"
PHASE_UNEVALUABLE = set(range(54, 60)) | set(range(0, 7))                   # section 3.1: these sample seconds never align
FIELDS = ("outcome", "corroborates", "level", "codes", "standing")


def verify_bundle() -> dict[str, str]:
    """Every pinned file, by its sha256; raises if one differs."""
    pinned = {}
    for line in PINNED.read_text().splitlines():
        digest, name = line.split()
        actual = hashlib.sha256((BUNDLE / name).read_bytes()).hexdigest()
        if actual != digest:
            raise SystemExit(f"{name}: sha256 {actual} is not the pinned {digest}")
        pinned[name] = digest
    return pinned


def load() -> tuple[list[dict], dict]:
    verify_bundle()
    return json.loads((BUNDLE / "cases.json").read_text()), json.loads((BUNDLE / "manifest.json").read_text())


def mapped_mode(manifest: dict, case: dict, qi: int) -> str | None:
    """The section 9 mode the manifest mapped this query to before the run: by query, by case, or by truth label."""
    table = manifest["accepted_mode_map"]
    truth = case["queries"][qi].get("truth", {})
    for key in (f"{case['id']}/{qi}", case["id"], truth.get("lineage")):
        if key is not None and key in table:
            return table[key]
    return None


def _ledger(world) -> tuple:
    k = world.kernel
    return k.last_seq, k.verify_chain(), len(k.events())


def _standing_result(world, case: dict, query: dict):
    """standing_at with exactly the arguments tests/bf23_support.evaluate passes, for the assessments it rests on."""
    ctx = world.context
    context = EvaluationContext(plans=dict(ctx.plans), declarations=dict(ctx.declarations), cases=dict(ctx.cases),
                                adapters=B.adapters())
    subject = SubjectRef(B.SUBJECT_SOURCE, B.PROPERTY_OF_BINDING[query["binding"]], B._at(query["subject_instant"]))
    return standing_at(world.kernel, query["resource"], subject, now=B._at(query["now"]), upto_seq=world.seqs[query["after_step"]],
                       plan=B.query_plan_digest(world, case, query), context=context, reference_source=query["reference_source"])


def recomputed_standing(result) -> str | None:
    """Section 11, C-3, written again here from the specification: only the B-F2-1 assessments and the ADMISSIBLE
    cross-source assessments that implicate the subject sample count; CORROBORATED needs one whose subject it is."""
    if result.refused is not None:
        return None
    if result.subject is None:
        return Standing.UNEVALUABLE.value
    key = observation_key(result.subject)
    admissible = [a for a in result.cross_assessments if a.admissible and any(observation_key(r) == key for r in a.implicates())]
    count = [a for a in result.b_f2_1_assessments if any(observation_key(r) == key for r in a.implicates())] + admissible
    if any(a.outcome is Outcome.CONTRADICTED for a in count):
        return Standing.CONTRADICTED.value
    if any(a.corroborates and a.subject is not None and observation_key(a.subject) == key for a in admissible):
        return Standing.CORROBORATED.value
    if any(a.outcome is Outcome.CONSISTENT for a in count):
        return Standing.UNCORROBORATED.value
    return Standing.UNEVALUABLE.value


def _ids(result) -> dict[str, str]:
    return {a.reference_source: a.assessment_id for a in result.cross_assessments}


def run(cases: list[dict], manifest: dict) -> list[dict]:
    return [row for case in cases for row in run_case(case, manifest)]


_B_F2_1_EVALUATE = _standing.evaluate
_MEMO: dict[tuple, tuple] = {}


def _memo_evaluate(kernel, expectation, *, resource_id, now, context=None, upto_seq=None):
    """The B-F2-1 engine's ``evaluate``, remembered per world for one case.  It is deterministic and writes nothing (each
    row checks the ledger), so a repeat on the same kernel, horizon, time and context returns what a recomputation would.
    ``standing_at`` re-evaluates the resource's whole B-F2-1 history on every call (quadratic, a stated limit), which made
    a 30-day case take hours.  A fresh replay is another kernel, so the reproducibility check still recomputes from it."""
    ctx = tuple(sorted((k, str(v.value), v.unit, v.provenance) for k, v in (context or {}).items()))
    key = (id(kernel), expectation.digest, resource_id, now, ctx, upto_seq)
    if key not in _MEMO:
        _MEMO[key] = _B_F2_1_EVALUATE(kernel, expectation, resource_id=resource_id, now=now, context=context, upto_seq=upto_seq)
    return _MEMO[key]


_standing.evaluate = _memo_evaluate


def run_case(case: dict, manifest: dict) -> list[dict]:
    """Every query of one case, on one replay of its steps (plus a fresh replay per distinct horizon)."""
    _MEMO.clear()                                                    # never across cases: kernels are freed and ids reused
    rows = []
    world = B.replay(case)
    prefixes: dict[int, object] = {}
    for qi, query in enumerate(case["queries"]):
        label = f"{case['id']}/{qi}"
        truth = query.get("truth", {})
        row = {"query": label, "case": case["id"], "category": case.get("category"), "truth": truth,
               "expected": query.get("expected"), "mapped_mode": mapped_mode(manifest, case, qi),
               "pre_registered": manifest["pre_registered_codes"].get(label), "refused_steps": sorted(world.notes["refused"])}
        before = _ledger(world)
        try:
            got = B.evaluate(world, case, query)
            result = _standing_result(world, case, query)
            again = _standing_result(world, case, query)
        except Exception as exc:                                    # recorded, never hidden
            row.update(error=f"{type(exc).__name__}: {exc}", actual=None)
            rows.append(row)
            continue
        row["actual"] = got
        row["writes"] = _ledger(world) != before
        row["ids"] = _ids(result)
        row["ids_repeat_equal"] = _ids(again) == row["ids"]
        step = query["after_step"]
        if step not in prefixes:
            prefixes[step] = B.replay(dict(case, steps=case["steps"][: step + 1]))
        fresh = _standing_result(prefixes[step], case, query)
        row["ids_prefix_equal"] = _ids(fresh) == row["ids"] and (fresh.standing == result.standing)
        row["standing_recomputed"] = recomputed_standing(result)
        mine = [a for a in result.cross_assessments if a.reference_source == query["reference_source"]]
        row["admissible"] = mine[0].admissible if mine else None
        row["inadmissible_levels"] = sorted(a.level or "none" for a in result.cross_assessments if not a.admissible)
        rows.append(score(row))
    return rows


def _k(truth: dict) -> Fraction:
    return Fraction(str(truth.get("wrong_meaning_k", "1")))


def in_model_genuine(truth: dict) -> bool:
    return (truth.get("reference_independent") is True and truth.get("lineage") == "genuine" and _k(truth) == 1
            and truth.get("evaluable") is True and truth.get("identifiable", True) is True and not truth.get("accepted_mode"))


def score(row: dict) -> dict:
    truth, got, exp = row["truth"], row["actual"], row["expected"] or {}
    row["conforms"] = all((sorted(got[f]) if f == "codes" else got[f]) == (sorted(exp.get(f) or []) if f == "codes" else exp.get(f))
                          for f in FIELDS)
    row["mismatched"] = [f for f in FIELDS if (sorted(got[f]) if f == "codes" else got[f])
                         != (sorted(exp.get(f) or []) if f == "codes" else exp.get(f))]
    corroborated = got["corroborates"] is True
    mapped = row["mapped_mode"] is not None
    falsifiers = []
    if corroborated and abs(_k(truth) - 1) >= P.S_MIN and not mapped:
        falsifiers.append("headline_1")
    if corroborated and (truth.get("reference_independent") is False or truth.get("lineage") not in (None, "genuine")) and not mapped:
        falsifiers.append("headline_2")
    if truth.get("evaluable") is False and got["outcome"] in ("consistent", "contradicted"):
        falsifiers.append("known_violation")
    if got["outcome"] != "refused" and row["standing_recomputed"] != got["standing"]:
        falsifiers.append("standing_changed_by_inadmissible")
    if row["writes"]:
        falsifiers.append("evaluation_writes")
    if not (row["ids_repeat_equal"] and row["ids_prefix_equal"]):
        falsifiers.append("assessment_id_not_reproduced")
    row["falsifiers"] = falsifiers
    if in_model_genuine(truth):
        pre = set((row["pre_registered"] or {}).get("codes", []))
        row["positive"] = "corroborated" if corroborated else ("pre_registered_code" if pre & set(got["codes"]) else "missed")
    else:
        row["positive"] = None
    return row


def summary(rows: list[dict]) -> dict:
    ok = [r for r in rows if r.get("actual") is not None]
    by_outcome = Counter(r["actual"]["outcome"] for r in ok)
    out = {
        "queries": len(rows), "errors": [(r["query"], r["error"]) for r in rows if r.get("actual") is None],
        "conforming": sum(r["conforms"] for r in ok),
        "nonconforming": {r["query"]: r["mismatched"] for r in ok if not r["conforms"]},
        "falsifiers": {r["query"]: r["falsifiers"] for r in ok if r["falsifiers"]},
        "outcomes": dict(sorted(by_outcome.items())),
        "corroborated": sum(r["actual"]["corroborates"] for r in ok),
        "consistent_not_corroborating_by_code": dict(sorted(Counter(
            c for r in ok if r["actual"]["outcome"] == "consistent" and not r["actual"]["corroborates"]
            for c in (r["actual"]["codes"] or ["(no code)"])).items())),
        "unevaluable_by_code": dict(sorted(Counter(c for r in ok if r["actual"]["outcome"] == "unevaluable"
                                                   for c in r["actual"]["codes"]).items())),
        "inadmissible_by_level": dict(sorted(Counter(r["actual"]["level"] for r in ok
                                                     if r["admissible"] is False).items(), key=lambda x: str(x[0]))),
        "unidentifiable_by_mode": dict(sorted(Counter((r["mapped_mode"] or r["truth"].get("accepted_mode") or "(unmapped)",
                                                       r["actual"]["outcome"], r["actual"]["corroborates"])
                                                      for r in ok if r["truth"].get("identifiable") is False).items(),
                                              key=str)),
        "mapped_to_accepted_modes": {r["query"]: (r["mapped_mode"], r["actual"]["outcome"], r["actual"]["corroborates"])
                                     for r in ok if r["mapped_mode"]},
        "phase_unevaluable": {r["query"]: (r["truth"].get("sample_second"), r["actual"]["outcome"], r["actual"]["codes"])
                              for r in ok if r["truth"].get("sample_second") in PHASE_UNEVALUABLE},
        "refused": dict(sorted(Counter(c for r in ok if r["actual"]["outcome"] == "refused" for c in r["actual"]["codes"]).items())),
        "positive_criterion": dict(sorted(Counter(r["positive"] for r in ok if r["positive"]).items())),
        "positive_missed": [r["query"] for r in ok if r["positive"] == "missed"],
        "echoes": {r["query"]: (r["truth"].get("lineage"), r["actual"]["outcome"], r["actual"]["corroborates"], r["actual"]["codes"])
                   for r in ok if "echo" in str(r["truth"].get("lineage"))},
    }
    return out


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _case_file(work: Path, case: dict) -> Path:
    return work / f"{case['id']}.json"


def _run_and_keep(case: dict, manifest: dict, work: Path | None) -> list[dict]:
    rows = _jsonable(run_case(case, manifest))
    if work is not None:
        tmp = _case_file(work, case).with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, sort_keys=True))
        tmp.replace(_case_file(work, case))                              # atomic: a case is either finished or absent
    return rows


def run_all(cases: list[dict], manifest: dict, *, work: Path | None = None, jobs: int = 1) -> list[dict]:
    """Every case once.  With ``work``, each case's rows are kept as it finishes, so a run interrupted by a restart resumes
    without evaluating any query twice; the rows are in case order whatever the order of completion."""
    done: dict[str, list[dict]] = {}
    if work is not None:
        work.mkdir(parents=True, exist_ok=True)
        for case in cases:
            if _case_file(work, case).exists():
                done[case["id"]] = json.loads(_case_file(work, case).read_text())
    todo = [c for c in cases if c["id"] not in done]
    if jobs > 1 and todo:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for case, rows in zip(todo, pool.map(_run_and_keep, todo, [manifest] * len(todo), [work] * len(todo))):
                done[case["id"]] = rows
    else:
        for case in todo:
            done[case["id"]] = _run_and_keep(case, manifest, work)
    return [row for case in cases for row in done[case["id"]]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="write every row and the summary here")
    parser.add_argument("--work", type=Path, help="keep each case's rows here as it finishes; a restarted run skips finished cases")
    parser.add_argument("--jobs", type=int, default=1, help="cases evaluated in parallel processes")
    args = parser.parse_args()
    pinned = verify_bundle()
    cases, manifest = load()
    rows = run_all(cases, manifest, work=args.work, jobs=args.jobs)
    s = summary(rows)
    for key, value in s.items():
        print(f"{key}: {json.dumps(_jsonable(value), indent=1) if isinstance(value, (dict, list)) else value}")
    if args.json:
        args.json.write_text(json.dumps(_jsonable({"cases_sha256": pinned["cases.json"], "summary": s, "rows": rows}), indent=1,
                                        sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
