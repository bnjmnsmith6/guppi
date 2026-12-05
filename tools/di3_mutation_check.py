"""Mutation check for DI-3 (offline observation tracking): DI-3-ADVERSARIAL-TEST-PLAN.md section 5, DI3-AC7.

Two sets, both reported in full:
  * CATALOGUE: the plan's 12 hand-written mutants (each pattern must apply exactly once).
  * OPERATORS: every mechanical operator mutant over src/guppi/awareness/tracking.py outside the TRACK_TEMPLATES literal:
    == / !=, < / <= / > / >=, and / or, dropping `not`, is / is not, in / not in, True / False, any / all, min / max,
    integer 0 / 1 / 2, and every code-like string literal replaced by "MUTATED".
Low-inode design (the box is short of inodes): ONE scratch copy of src/ and tests/ (no .git) under $TMPDIR; mutants run one at a
time, each overwriting tracking.py in the copy and restoring it afterwards; the checkout is never modified.  Each run gets its own
--basetemp inside the copy, deleted afterwards.  A mutant is KILLED only when pytest exits 1 with a real FAILED test; exit 2,
collection errors, syntax errors or exit 1 with only ERRORs are GLOBAL and not kills.  Run under `unshare -rn`.

    python3 tools/di3_mutation_check.py [--set catalogue|operators|all] [--only C05 O017] [--list]
Exit status 0 only if the baseline passes, every catalogue pattern applies once, and every mutant is killed."""
from __future__ import annotations

import argparse
import ast
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL = "src/guppi/awareness/tracking.py"
SUITE = ["tests/device_intelligence/test_di3_silence.py", "tests/device_intelligence/test_di3_followups.py",
         "tests/device_intelligence/test_di3_power.py", "tests/device_intelligence/test_di3_containment.py",
         "tests/device_intelligence/test_di3_postcode.py",                        # post-code, after mutation run 1
         "tests/device_intelligence/test_di3_delta1_postcode.py",                 # post-code, fix round 1 (O158, O225, O066, O076, O207)
         "tests/device_intelligence/test_di3_delta1.py",                         # fix round 1, red first
         "tests/device_intelligence/test_di3_delta2.py",                          # delta 2, red first (empty cut; Cast "playing" early)
         "tests/device_intelligence/test_di3_delta3.py", "tests/device_intelligence/test_di3_delta4.py",                          # delta 3, red first (S1 contract)
         "tests/device_intelligence/test_di3_heldback.py"]    # held-back set last: the log names a visible killer whenever one exists
PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-rfE"]
SWAP_OPS = {"==": ["!="], "!=": ["=="], "<": ["<="], "<=": ["<"], ">": [">="], ">=": [">"]}
SWAP_NAMES = {"and": ["or"], "or": ["and"], "True": ["False"], "False": ["True"], "any": ["all"], "all": ["any"], "min": ["max"], "max": ["min"]}
CODE_STRING = re.compile(r"^[rbu]?['\"]([A-Z][A-Z0-9_]*|supporting|conflicting|excluded|media_state|power|measured)['\"]$")

CATALOGUE = [
    ("C01 refused steps counted as silent",
     "                                 len(later), sum(", "                                 len(later) + sum(1 for s in refused if s.index > after), sum("),
    ("C02 SILENT from the kernel's STALE verdict, not arrival",
     '            verdict = "REPORTING" if last.index == latest else "SILENT"\n',
     '            verdict = "SILENT" if fresh.get(sid) is not None and fresh[sid].verdict == "STALE" else "REPORTING"\n'),
    ("C03 sibling list dropped", "tuple(sorted(sib.items())),", "(),"),
    ("C04 a hub assumption classified as same device",
     '        return "HUB_ASSUMPTION"\n', '        return "SAME_DEVICE"\n'),
    ("C05 a media session may be a separate device",
     '    if target[1] == MEDIA:\n        return "MEDIA_SESSION"\n', ''),
    ("C06 the same device treated as separate",
     '    return "SAME_DEVICE" if dev == commanded else "SEPARATE_DEVICE"\n', '    return "SEPARATE_DEVICE"\n'),
    ("C07 the receipt bound dropped (principle 3)",
     "                    if det.received_at is None or det.received_at < step.received_at:\n", "                    if False:\n"),
    ("C08 outcome set from the evidence",
     "            out.append(Followup(c.target, at, c.at, step.index, commanded, resources, evidence, tuple(items)))\n",
     "            out.append(Followup(c.target, at, c.at, step.index, commanded, resources, evidence, tuple(items),\n"
     "                                \"VERIFIED\" if evidence == \"SEPARATE_DEVICE_AFTER\" else UNVERIFIED))\n"),
    ("C09 media devices counted for power",
     "    devs = tuple(sorted(devices))\n", "    devs = tuple(sorted(devices | {m.device_id for m in media if m.device_id}))\n"),
    ("C10 assumed supporting observations counted",
     '            if det.placement != "supporting" or _basis(det) != "MEASURED":\n', '            if det.placement != "supporting":\n'),
    ("C11 unverified roots counted",
     "            if dev is not None and verified.get(det.source_id) == dev:\n", "            if dev is not None:\n"),
    ("C12 'Outcome unverified' summary dropped",
     "        out.append(line(_SUMMARY[fu.evidence], None, names=", "        0 and out.append(line(_SUMMARY[fu.evidence], None, names="),
]


def _frozen_range(lines):
    i = next(n for n, ln in enumerate(lines, 1) if ln.startswith("TRACK_TEMPLATES = {"))
    j = i
    while lines[j - 1] != "}":
        j += 1
    return i, j


def operators(text: str):
    a, b = _frozen_range(text.splitlines())
    toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    out, prev = [], None
    for k, t in enumerate(toks):
        (ln, col), s = t.start, t.string
        sig = t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT)
        if a <= ln <= b:
            prev = t if sig else prev
            continue
        reps = []
        if t.type == tokenize.OP and s in SWAP_OPS:
            reps = SWAP_OPS[s]
        elif t.type == tokenize.NAME and s in SWAP_NAMES:
            reps = SWAP_NAMES[s]
        elif t.type == tokenize.NAME and s == "not":
            reps = [""]
        elif t.type == tokenize.NAME and s == "is":
            reps = ["is not"] if k + 1 < len(toks) and toks[k + 1].string != "not" else []
        elif t.type == tokenize.NAME and s == "in" and not (prev is not None and prev.string == "not"):
            is_for = any(x.string == "for" for x in toks[max(0, k - 12):k] if x.start[0] == ln) and not any(
                x.string in ("if", "and", "or", "not") for x in toks[max(0, k - 3):k] if x.start[0] == ln)
            reps = [] if is_for else ["not in"]
        elif t.type == tokenize.NUMBER and s in ("0", "1", "2"):
            reps = {"0": ["1"], "1": ["0", "2"], "2": ["1"]}[s]
        elif t.type == tokenize.STRING and CODE_STRING.match(s):
            reps = ['"MUTATED"']
        for r in reps:
            out.append((s, ln, col, r))
        prev = t if sig else prev
    return [(f"O{i:03d} tracking.py:{ln}:{col} {s!r}->{r!r}", s, ln, col, r) for i, (s, ln, col, r) in enumerate(out, 1)]


def _apply(text, s, ln, col, r):
    lines = text.splitlines(keepends=True)
    cur = lines[ln - 1]
    if cur[col:col + len(s)] != s:
        return None
    lines[ln - 1] = cur[:col] + r + cur[col + len(s):]
    return "".join(lines)


def classify(rc: int, out: str) -> tuple[str, str]:
    if rc == 0:
        return "SURVIVED", (out.strip().splitlines() or ["exit 0"])[-1]
    failed = [ln[len("FAILED "):].split(" - ")[0] for ln in out.splitlines() if ln.startswith("FAILED ")]
    errors = re.findall(r"^ERROR (\S+)", out, re.M)
    if rc != 1:
        return "GLOBAL", f"exit {rc}: {errors[0] if errors else (out.strip().splitlines() or [''])[-1]}"
    if not failed:
        return "GLOBAL", "exit 1, errors only"
    return "KILLED", failed[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="all", choices=("catalogue", "operators", "all"))
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    text = (ROOT / REL).read_text()
    jobs = []
    if args.set in ("catalogue", "all"):
        jobs += [(n, text.replace(o, m) if text.count(o) == 1 else None) for n, o, m in CATALOGUE]
    if args.set in ("operators", "all"):
        jobs += [(n, _apply(text, s, ln, col, r)) for n, s, ln, col, r in operators(text)]
    jobs = [j for j in jobs if not args.only or any(o == j[0].split()[0] for o in args.only)]
    if args.list:
        print("\n".join(n for n, _ in jobs))
        return 0
    scratch = Path(tempfile.mkdtemp(prefix="di3-mut-"))
    try:
        work = scratch / "w"
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.db", "docs", "dev-records",
                                                                   "*withheld*"))          # never copied: not needed by SUITE
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(scratch))
        env.pop("PYTEST_ADDOPTS", None)

        def run(mutated):
            (work / REL).write_text(mutated)
            bt = scratch / "bt"
            try:
                try:
                    ast.parse(mutated, REL)              # syntax check without the compile() builtin (R0 scan rule)
                except SyntaxError as e:
                    return "GLOBAL", f"syntax error ({e.msg})"
                try:
                    r = subprocess.run(PYTEST + ["--basetemp", str(bt)] + SUITE, cwd=work, capture_output=True, text=True,
                                       timeout=900, env=env)
                except subprocess.TimeoutExpired:
                    return "TIMEOUT", "timeout"
                return classify(r.returncode, r.stdout)
            finally:
                shutil.rmtree(bt, ignore_errors=True)
                (work / REL).write_text(text)

        base = run(text)
        print(f"BASELINE {base[0]} {base[1]}", flush=True)
        if base[0] != "SURVIVED":
            return 1
        counts: dict = {}
        for name, mutated in jobs:
            status, detail = ("PATTERN", "pattern does not apply exactly once") if mutated is None else run(mutated)
            counts[status] = counts.get(status, 0) + 1
            print(f"{status:8} {name} | {detail}", flush=True)
        killed = counts.get("KILLED", 0)
        print(f"TOTAL {len(jobs)} " + " ".join(f"{k}={v}" for k, v in sorted(counts.items())) +
              (f" kill-rate {killed}/{len(jobs)} = {100 * killed / len(jobs):.2f}%" if jobs else ""))
        return 0 if killed == len(jobs) else 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
