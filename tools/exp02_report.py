"""Experiment 02 report: recompute every number from scratch, without relying on anyone's narrative.

Builds Milestone A's worlds from the committed fixtures, evaluates the declared expectation, and prints:

1. B-F2-1: the regression fixture's 64 samples by segment and outcome, next to plain arithmetic over the fixture's own columns;
2. B-F2-2: the synthetic W-to-kW frames, their outcomes and standings, and the kernel's projection;
3. the withheld validation cases: contract conformance (expected vs actual) and detection quality (truth vs actual), per
   category, as first reported and with known error-budget violations reported separately, and every disagreement in full;
4. B-F2-5: the eligibility gate over every answer at every frame's receipt, in the documented, approve-first and split
   worlds, by reason, with the closed kernel limit.

    python3 tools/exp02_report.py              # markdown to stdout
    python3 tools/exp02_report.py --json out   # also write every withheld row (expected, actual record, verdict) as JSON

Exit status 0 only if: B-F2-1 holds (7 of 7 in-range silent-change samples contradicted; of the 34 controls, exactly 24
evaluated and consistent and 10 unevaluable, none contradicted); B-F2-2 holds; the withheld file matches its pre-registered
sha256; the current run reproduces the preserved first run's outcomes and labels; every withheld row conforms to the
declared contract or is an investigated discrepancy (IV-06); there is no in-scope false positive or false negative; and
B-F2-5 holds (4.: the frame-32 voltage and current the kernel serves are denied as contradicted; no answer the kernel does
not authorise is eligible; nothing about 2E90B4 is denied while actionable except by its own marks; every contradiction
names its basis, the implicated observation and the assessment).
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

import bf25_support as B                                                     # noqa: E402
import exp02_support as E                                                    # noqa: E402
from guppi.domains.electrical import REAL_POWER_PCT_OF_NAMEPLATE          # noqa: E402
from guppi.eligibility import Denial, gate, gate_all                          # noqa: E402
from guppi.expectations import Outcome, Standing, observation_key, standing  # noqa: E402


def bf2_1() -> bool:
    world, receipts, _ = E.documented_world()
    assessments = E.assess(world.kernel)
    joined = E.fixture_join([a for a in assessments if a.expectation_id == REAL_POWER_PCT_OF_NAMEPLATE.expectation_id], receipts)
    rows = Counter((s["segment"], "in range" if s["pwr_count"] <= 255 else "out of range", a.outcome.value,
                    ",".join(sorted({w.value for _, w, _ in a.unevaluable}))) for s, a in joined)
    arithmetic = Counter((s["segment"], s["documented_meaning_w"] > Fraction(s["apparent_power_va"]) + 25) for s, _ in joined)
    print("## B-F2-1: regression fixture (64 samples), % binding\n")
    print("| Segment | PWR | Outcome | Unevaluable reason | Samples |\n|---|---|---|---|---|")
    for key, n in sorted(rows.items()):
        print(f"| {' | '.join(key)} | {n} |")
    print("\nPlain arithmetic over the fixture's columns (documented_meaning_w > apparent_power_va + 25):")
    for (segment, flagged), n in sorted(arithmetic.items()):
        print(f"- {segment}: {'violates' if flagged else 'holds'}: {n}")
    evaluated = sum(n for (seg, _, out, _), n in rows.items() if seg == "control" and out != "unevaluable")
    unevaluable = sum(n for (seg, _, out, _), n in rows.items() if seg == "control" and out == "unevaluable")
    print(f"\nControls: {evaluated} evaluated ({rows[('control', 'in range', 'consistent', '')]} consistent), "
          f"{unevaluable} unevaluable (neither flagged nor passed)")
    ok = rows[("silent_change", "in range", "contradicted", "")] == 7 and \
        rows[("control", "in range", "consistent", "")] == 24 == evaluated and unevaluable == 10 and \
        not any(seg == "control" and out == "contradicted" for seg, _, out, _ in rows)
    print(f"\nB-F2-1 holds: {ok}\n")
    return ok


def bf2_2() -> bool:
    world, receipts, ids = E.documented_world()
    E.operator_split(world, receipts, ids)
    frames = E.kilowatt_frames()
    seqs = E.deliver(world, frames)
    assessments = E.assess(world.kernel)
    kw = [a for a in assessments if a.subject.raw_seq in seqs]
    truth = {(seq, t["at"]): t for seq, f in zip(seqs, frames) for t in f["truth"]}
    print("## B-F2-2: the device silently switches PWR from W to kW (watts mapping, power_w binding)\n")
    print("| Interpreted (W) | True (W) | V x I (VA) | Outcome | Standing | Corroborates |\n|---|---|---|---|---|---|")
    for a in kw:
        t = truth[(a.subject.raw_seq, a.subject.observed_at)]
        print(f"| {a.lhs} | {t['true_power_w']} | {float(a.rhs):.1f} | {a.outcome.value} | "
              f"{standing(observation_key(a.subject), assessments).value} | {a.corroborates} |")
    p = world.kernel.project(E.D1, "power_w", now=frames[-1]["received_at"])
    print(f"\nProjection power_w: {p.status.value}, estimate {p.estimate}, uncertainties "
          f"{[u.value for u in p.uncertainties]}, actionable {p.actionable}")
    ok = len(kw) == 15 and all(a.outcome is Outcome.CONSISTENT and not a.corroborates for a in kw) and \
        all(standing(observation_key(a.subject), assessments) is Standing.UNCORROBORATED for a in kw) and not p.actionable
    print(f"\nB-F2-2 holds: {ok}\n")
    return ok


def withheld(out: Path | None) -> bool:
    if not E.WITHHELD.exists():
        print("## Withheld validation\n\nNo withheld cases file.\n")
        return False
    digest = hashlib.sha256(E.WITHHELD.read_bytes()).hexdigest()
    registered = E.WITHHELD_MANIFEST.read_text().split()[0] if E.WITHHELD_MANIFEST.exists() else None
    rows = E.run_withheld()
    print("## Withheld validation\n")
    print(f"cases.json sha256 {digest}; pre-registered {registered}; match: {digest == registered}\n")
    cats = sorted({r["category"] for r in rows})
    first = json.loads(E.FIRST_RUN.read_text())["rows"]
    same = [(f["case"], f["frame"], f["age"], f["got"][0], tuple(f["got"][1]), f["quality"]) for f in first] == \
           [(r["case"], r["frame"], r["age"], r["got"][0], r["got"][1], r["first_run_quality"]) for r in rows]
    print(f"Outcomes and first-run labels identical to the preserved first run ({E.FIRST_RUN.name}): {same}\n")

    def table(label: str, keys: tuple[str, ...]) -> None:
        print("| Category | Rows | Conform to contract | " + " | ".join(keys) + " |\n" + "|---" * (3 + len(keys)) + "|")
        for c in [*cats, None]:
            sel = [r for r in rows if c is None or r["category"] == c]
            q = Counter(r[label] for r in sel)
            print(f"| {c or '**all**'} | {len(sel)} | {sum(r['conforms'] for r in sel)} | " + " | ".join(str(q[k]) for k in keys) + " |")

    print("### As first reported\n")
    table("first_run_quality", ("TP", "FP", "FP_outside_applicability", "FN", "FN_unidentifiable", "TN", "UNEVALUABLE_wrong",
                                "UNEVALUABLE_correct"))
    print("\n### In scope, with known error-budget violations reported separately (owner decision 5)\n")
    table("quality", ("TP", "FP", "FN", "FN_unidentifiable", "TN", "UNEVALUABLE_wrong", "UNEVALUABLE_correct", "NO_ASSESSMENT",
                      "OUTSIDE_BUDGET_CONTRADICTED", "OUTSIDE_BUDGET_CONSISTENT", "OUTSIDE_BUDGET_UNEVALUABLE",
                      "OUTSIDE_BUDGET_NO_ASSESSMENT"))
    budget = [r for r in rows if r["known_violation"] == "error_budget"]
    print(f"\nSamples with a known violation of the error_budget assumption (excluded from every in-scope count): {len(budget)}")
    for r in budget:
        err = E.stated_measurement_error(r["truth"])
        print(f"- {r['case']} {r['frame']}@{r['age']}: {r['got'][0]}; stated device measurement error "
              f"{'none' if err is None else f'{float(err):g} W'}. {(r['truth'] or {}).get('note', '')}")
    meaning = Counter(r["quality"] for r in rows if r["known_violation"] == "declared_meaning")
    print(f"\nSamples whose declared meaning (approved_scalings or nameplate_context) is known wrong, kept in the detection "
          f"counts because detecting them is the expectation's job: {sum(meaning.values())} {dict(sorted(meaning.items()))}")
    bad = [r for r in rows if not r["conforms"]]
    print(f"\nRows that do not conform to the declared contract: {len(bad)} "
          f"({sum((r['case'], r['frame'], r['age']) in E.KNOWN_DISCREPANCIES for r in bad)} investigated and explained)")
    for r in bad:
        a = r["actual"]
        print(f"- {r['case']} {r['frame']}@{r['age']} ({r['category']}): expected {r['want']}, got {r['got']}, binding ok "
              f"{r['binding_ok']}; lhs {None if a is None else a.lhs}, rhs {None if a is None else a.rhs}; "
              f"expected lhs {None if r['expected'] is None else r['expected'].get('lhs_w')}, "
              f"rhs {None if r['expected'] is None else r['expected'].get('rhs_w')}")
        if (r["case"], r["frame"], r["age"]) in E.KNOWN_DISCREPANCIES:
            print(f"  explained: {E.KNOWN_DISCREPANCIES[(r['case'], r['frame'], r['age'])]}")
    fn = [r for r in rows if r["quality"] in ("FN", "FN_unidentifiable", "FP")]
    print(f"\nFalse positives and false negatives: {len(fn)}")
    for r in fn:
        print(f"- {r['quality']}: {r['case']} {r['frame']}@{r['age']} ({r['category']}): {(r['truth'] or {}).get('note', '')}")
    if out is not None:
        out.write_text(json.dumps([{**{k: v for k, v in r.items() if k != "actual"},
                                    "actual": None if r["actual"] is None else r["actual"].record(session=False)} for r in rows],
                                  indent=1, default=str))
    unexplained = [r for r in bad if (r["case"], r["frame"], r["age"]) not in E.KNOWN_DISCREPANCIES]
    ok = digest == registered and same and not unexplained and not any(r["quality"] in ("FP", "FN") for r in rows)
    print(f"\nWithheld validation holds: {ok}\n")
    return ok


def bf2_5() -> bool:
    """The gate over every answer, at each frame's receipt (+1 s), in three worlds, under the experiment's plan."""
    print(f"## B-F2-5: the eligibility gate (plan {B.PLAN.plan_id} v{B.PLAN.version}, {B.PLAN.digest[:12]})\n")
    ok = True
    documented, _, _ = E.documented_world()
    online, _, horizon = B.online_world()
    split, _, _, _ = B.split_world()
    worlds = (("documented (traffic released after approval)", documented.kernel, {}),
              ("approve-first (each frame interpreted on arrival, asked at that horizon)", online.kernel, horizon),
              ("after the operator's split (head)", split.kernel, {}))
    print("| World | Answers | Kernel actionable | Eligible | Actionable but denied | Denial reasons (count of answers) |\n|---|---|---|---|---|---|")
    lifts = 0
    for label, k, upto in worlds:
        tally: Counter = Counter()
        reasons: Counter = Counter()
        for n in B.FRAMES:
            for e in gate_all(k, now=B.received(n), plan=B.PLAN, upto_seq=upto.get(n)):
                tally["answers"] += 1
                tally["actionable"] += e.kernel_actionable
                tally["eligible"] += e.eligible
                if e.eligible and not e.kernel_actionable:
                    ok = False                                                          # G-1
                if e.kernel_actionable and not e.eligible:
                    tally["denied"] += 1
                    reasons.update(c.value for c in e.codes)
                    if e.resource_id == E.D2 and e.codes - {Denial.MEANING_UNCORROBORATED, Denial.VALUE_NOT_VALIDATED}:
                        ok = False                                                      # isolation: 2E90B4 had no anomaly
                for f in e.findings:
                    lifts += "lifted for the answer by rule 9" in f.detail
                    if f.code is Denial.CONTRADICTED and (f.basis is None or f.implicated is None or f.assessment is None):
                        ok = False                                                      # every contradiction names what it rests on
        print(f"| {label} | {tally['answers']} | {tally['actionable']} | {tally['eligible']} | {tally['denied']} | "
              f"{', '.join(f'{c} {m}' for c, m in sorted(reasons.items())) or 'none'} |")
    print(f"\nRule-9 lifts met in these worlds: {lifts} (the fixture has none; tests/eligibility/test_gate_rule9.py covers them)")
    print("\nThe kernel limit, closed (documented world, frame 32, asked at receipt + 1 s):\n")
    print("| Target | Kernel status | Kernel actionable | Eligible | Reasons |\n|---|---|---|---|---|")
    for prop in (B.VOLTAGE, B.CURRENT):
        e = gate(documented.kernel, E.D1, prop, now=B.received(32), plan=B.PLAN)
        print(f"| {prop} | {e.kernel_status.value} | {e.kernel_actionable} | {e.eligible} | {', '.join(sorted(c.value for c in e.codes))} |")
        ok = ok and e.kernel_actionable and e.codes == {Denial.CONTRADICTED}
    print(f"\nB-F2-5 holds: {ok}\n")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()
    results = [bf2_1(), bf2_2(), withheld(args.json), bf2_5()]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
