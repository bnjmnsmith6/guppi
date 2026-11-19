"""Mutation check for DI-2 (offline household awareness): DI-2-ADVERSARIAL-TEST-PLAN.md section 5, DI2-AC8.

Two sets, both reported in full:
  * CATALOGUE: the plan's 20 hand-written mutants (each pattern must apply exactly once).
  * OPERATORS: every mechanical operator mutant over src/guppi/awareness/household.py, answers.py (outside the frozen TEMPLATES / VOCAB
    literals) and timeline.observation_details: == / !=, < / <= / > / >=, and / or, dropping `not`, is / is not, in / not in,
    True / False, any / all, min / max, integer 0 / 1 / 2, and every code-like string literal replaced by "MUTATED".
Counts are given raw (every generated mutant) and unique (distinct mutated file contents).  Every mutant runs in its own temporary copy
of the working tree (.git not copied); the checkout is never modified.  Run under `unshare -rn` so no mutant can reach a network.

    python3 tools/di2_mutation_check.py --list
    python3 tools/di2_mutation_check.py --only C05 O017
    python3 tools/di2_mutation_check.py --set catalogue|operators|all

Exit status: 0 only if the baseline passes, every catalogue pattern applies once, and every mutant not listed in EQUIVALENT is killed.
"""
from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
A = "src/guppi/awareness/"
SUITE = ["tests/device_intelligence/test_di2_registry.py", "tests/device_intelligence/test_di2_staleness.py",
         "tests/device_intelligence/test_di2_conflicts.py", "tests/device_intelligence/test_di2_answers.py",
         "tests/device_intelligence/test_di2_containment.py", "tests/device_intelligence/test_di2_withheld.py",
         "tests/device_intelligence/test_di2_postcode.py",                       # post-code tests added after run 1
         "tests/device_intelligence/test_di2_postcode2.py",                      # post-code tests added after run 3
         "tests/device_intelligence/test_di2_review1.py",                        # added after Bedrock review of 02d15ae
         "tests/device_intelligence/test_di2_review2.py",                        # added after Bedrock re-check 2 of b8cab07
         "tests/device_intelligence/test_di2_review3.py",                        # added after Bedrock re-check 3 of 9102734
         "tests/device_intelligence/test_di2_sweep3.py",                         # post-code sweep pin (re-check 3)
         "tests/device_intelligence/test_di2_postcode3.py"]                      # post-code tests added after run 9                         # re-check 3 wording sweep (post-code)

CATALOGUE: list[tuple[str, str, str, str]] = [
    ("C01 group entities by name, not the registry device_id", A + "household.py",
     "        elif view.device_id in rec.devices:\n",
     "        elif view.device_id in rec.devices or any(d.name == rec.devices.get(view.device_id) for d in rec.devices.values()):\n"
     "            pass\n        if not view.quarantined and view.device_id not in rec.devices:\n"
     "            grouped.setdefault(sorted(rec.devices)[0], []).append(EntityEntry(eid, view.device_id, Grouping(\"STRONG\", \"REGISTRY_LISTED\"), ()))\n"
     "        elif view.device_id in rec.devices:\n"),
    ("C02 a discovered-flow hint is grouped as STRONG", A + "household.py",
     "        hints = tuple(Hint(o, s, HINT_GROUPING) for o, s in sorted(dv.links) if not o.startswith(\"dev:\") and s in HINT_LINKS)\n",   # retargeted after the review fix (92028fa)
     "        hints = ()\n"),
    ("C03 a quarantined entity stays under its device", A + "household.py",
     "        if view.quarantined:\n            aside.append(",
     "        if view.quarantined and view.device_id not in rec.devices:\n            aside.append("),
    ("C04 a source with no observation is CURRENT", A + "household.py",
     "        return \"NO_REPORT\", None, None\n", "        return \"CURRENT\", None, None\n"),
    ("C05 TTL_EXPIRED reads as CURRENT", A + "household.py",
     "_EXCLUDED = {Reason.TTL_EXPIRED: \"STALE\",", "_EXCLUDED = {Reason.TTL_EXPIRED: \"CURRENT\","),
    ("C06 staleness judged by the source's own age", A + "household.py",
     "        kv, reason, det = _kernel_placement([d for d in details[route.target] if d.source_id == route.source_id])\n",   # retargeted (92028fa)
     "        kv, reason, det = _kernel_placement([d for d in details[route.target] if d.source_id == route.source_id])\n"
     "        if det is not None and det.observed_at is not None and (now - det.observed_at).total_seconds() < 600:\n"
     "            kv, reason = \"CURRENT\", None\n"),
    ("C07 a device is CURRENT when any source is", A + "household.py",
     "    if all(v == \"CURRENT\" for v in vs):\n", "    if any(v == \"CURRENT\" for v in vs):\n"),
    ("C08 a dispute keeps only one side (a winner)", A + "household.py",
     "if d.placement != \"excluded\")", "if d.placement == \"supporting\")"),      # retargeted (92028fa): same intent, keep only supporting
    ("C09 an inference is put among the observed sides", A + "household.py",
     "                out.append(Conflict(\"SUGGESTIONS_DISAGREE\", cross.subject, observed, tuple(group)))\n",
     "                out.append(Conflict(\"SUGGESTIONS_DISAGREE\", cross.subject, observed + tuple(group), tuple(group)))\n"),
    ("C10 INFERENCES_DISAGREE ignored", A + "household.py",
     "            if \"INFERENCES_DISAGREE\" in cross.assumptions:\n", "            if False:\n"),
    ("C11 playing alone gives a reported-style short answer", A + "answers.py",
     "        if strong:\n            return line(\"HH_SHORT_PROBABLY\"",
     "        if strong and strong[0].rule_id == \"R-MEDIA-POWER\":\n            return line(\"HH_SHORT_REPORTED\", subject, name=name, value=_value(strong[0].proposition))\n"
     "        if strong:\n            return line(\"HH_SHORT_PROBABLY\""),
    ("C12 'is on' for a two-device agreement", A + "answers.py",
     "    'HH_SHORT_REPORTED': ('ANSWER', '{name} power was reported {value}; the readings are below.'),",
     "    'HH_SHORT_REPORTED': ('ANSWER', '{name} power is {value}; the readings are below.'),"),
    ("C13 the unknown short answer says off", A + "answers.py",
     "    'HH_SHORT_UNKNOWN': ('ANSWER', 'Not known. GUPPI has no current reading of {name} power and nothing that suggests a value.'),",
     "    'HH_SHORT_UNKNOWN': ('ANSWER', 'Off, as far as GUPPI knows: no current reading of {name} power and nothing that suggests a value.'),"),
    ("C14 conflicts ignored when choosing the short answer", A + "answers.py",
     "    if confs or \"DISPUTED\" in tids or \"CROSSCHECK\" in tids:\n", "    if \"DISPUTED\" in tids:\n"),
    ("C15 changes outside (since, now] included", A + "answers.py",
     "    window = {s.index: s for s in steps if since < s.received_at}\n", "    window = {s.index: s for s in steps}\n"),
    ("C15b changes from another room included", A + "answers.py",
     "    members = {res for res, r in layout.items() if r == room}\n", "    members = set(layout)\n"),
    ("C16 the media note is omitted", A + "answers.py",
     "        if c.target[1] == \"media_state\":\n            out.append(line(\"HH_NOTE_MEDIA\"",
     "        if False:\n            out.append(line(\"HH_NOTE_MEDIA\""),
    ("C17 no-change reported despite a refused snapshot", A + "answers.py",
     "    if any(s.refused is not None for s in window.values()):\n", "    if False:\n"),
    ("C18 an inference listed as a change", A + "answers.py",
     "    changed = bool(out)\n",
     "    if any(r.target == (next(iter(members)), \"power\") for r in scene.routes.values()):\n"
     "        out.append(line(\"HH_CHG_FIRST\", None, name=_q(\"x\"), prop=\"power\", after=_value(\"on\"), time=_time(now)))\n"
     "    changed = bool(out)\n"),
    ("C19 a room taken from device text", A + "household.py",
     "        rooms_of = tuple(sorted({layout[t[0]] for _, t in feeds if t[0] in layout}))\n",
     "        rooms_of = tuple(sorted({layout[t[0]] for _, t in feeds if t[0] in layout} | ({\"kitchen\"} if dv.name and \"kitchen\" in dv.name.quoted else set())))\n"),
    ("C20 observation_details returns supporting observations only", A + "timeline.py",
     "    placed.update({i: (\"excluded\", r) for i, r in point.excluded})\n", ""),
]

EQUIVALENT: dict[str, str] = {}        # filled from the analysis of a full run; see DI-2-RESULTS.md

PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-rfE"]
SWAP_OPS = {"==": ["!="], "!=": ["=="], "<": ["<="], "<=": ["<"], ">": [">="], ">=": [">"]}
SWAP_NAMES = {"and": ["or"], "or": ["and"], "True": ["False"], "False": ["True"], "any": ["all"], "all": ["any"], "min": ["max"], "max": ["min"]}
CODE_STRING = re.compile(r"^[rbu]?['\"]([A-Z][A-Z0-9_]*|supporting|conflicting|excluded|media_state|power|dev:)['\"]$")


def _frozen_ranges(text: str) -> list[tuple[int, int]]:
    """Line ranges of the TEMPLATES / VOCAB literals in answers.py (their wording is pinned by the frozen copy; not operator targets)."""
    out, lines = [], text.splitlines()
    for i, ln in enumerate(lines, 1):
        if ln.startswith(("TEMPLATES = {", "VOCAB = {")):
            j = i
            while lines[j - 1] != "}":
                j += 1
            out.append((i, j))
    return out


def _function_range(text: str, name: str) -> tuple[int, int]:
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines, 1) if ln.startswith(f"def {name}("))
    end = next((i - 1 for i, ln in enumerate(lines, 1) if i > start and ln and not ln[0].isspace()), len(lines))
    return start, end


def operators() -> list[tuple[str, str, str, int, int, str]]:
    """(name, rel, original token, line, col, replacement) for every operator mutant."""
    out = []
    for rel, region in ((A + "household.py", None), (A + "answers.py", "frozen"), (A + "timeline.py", "observation_details")):
        text = (ROOT / rel).read_text()
        frozen = _frozen_ranges(text) if region == "frozen" else []
        only = _function_range(text, region) if region == "observation_details" else None
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
        prev_sig = None
        for k, t in enumerate(toks):
            (ln, col), s = t.start, t.string
            if any(a <= ln <= b for a, b in frozen) or (only and not only[0] <= ln <= only[1]):
                prev_sig = t if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT) else prev_sig
                continue
            reps: list[str] = []
            if t.type == tokenize.OP and s in SWAP_OPS:
                reps = SWAP_OPS[s]
            elif t.type == tokenize.NAME and s in SWAP_NAMES:
                reps = SWAP_NAMES[s]
            elif t.type == tokenize.NAME and s == "not":
                reps = [""]                                         # `not x` -> `x`; `not in` -> `in`
            elif t.type == tokenize.NAME and s == "is":
                nxt = toks[k + 1].string if k + 1 < len(toks) else ""
                reps = ["is not"] if nxt != "not" else []
            elif t.type == tokenize.NAME and s == "in" and not (prev_sig is not None and prev_sig.string == "not"):
                is_for = any(x.string == "for" for x in toks[max(0, k - 12):k] if x.start[0] == ln) and not any(
                    x.string in ("if", "and", "or", "not") for x in toks[max(0, k - 3):k] if x.start[0] == ln)
                reps = [] if is_for else ["not in"]
            elif t.type == tokenize.NUMBER and s in ("0", "1", "2"):
                reps = {"0": ["1"], "1": ["0", "2"], "2": ["1"]}[s]
            elif t.type == tokenize.STRING and CODE_STRING.match(s):
                reps = ['"MUTATED"']
            for r in reps:
                out.append((rel, s, ln, col, r))
            if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT):
                prev_sig = t
    named = []
    for i, (rel, s, ln, col, r) in enumerate(out, 1):
        named.append((f"O{i:03d} {Path(rel).name}:{ln}:{col} {s!r}->{r!r}", rel, s, ln, col, r))
    return named


def _apply_op(text: str, s: str, ln: int, col: int, r: str) -> str | None:
    lines = text.splitlines(keepends=True)
    cur = lines[ln - 1]
    if cur[col:col + len(s)] != s:
        return None
    lines[ln - 1] = cur[:col] + r + cur[col + len(s):]
    return "".join(lines)


def _copy(dest: Path) -> None:
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.db"))


def _run(name: str, rel: str, mutated: str | None, scratch: Path) -> tuple[str, str, str]:
    if mutated is None:
        return name, "PATTERN", f"the pattern does not apply exactly once in {rel}: the catalogue is stale"
    work = scratch / name.split()[0]
    _copy(work)
    try:
        (work / rel).write_text(mutated)
        try:
            compile(mutated, rel, "exec")
        except SyntaxError as e:
            return name, "KILLED", f"syntax error ({e.msg}) - counted as killed only by the interpreter"
        r = subprocess.run(PYTEST + SUITE, cwd=work, capture_output=True, text=True, timeout=1800)
        failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M)
        if r.returncode == 0:
            return name, "SURVIVED", r.stdout.strip().splitlines()[-1]
        return name, "KILLED", failed[0] if failed else ((r.stdout.strip() or r.stderr.strip() or "no output").splitlines() or ["no output"])[-1]
    finally:
        shutil.rmtree(work, ignore_errors=True)


def build(which: str, only: list[str]) -> list[tuple[str, str, str | None]]:
    jobs = []
    if which in ("catalogue", "all"):
        for name, rel, old, new in CATALOGUE:
            text = (ROOT / rel).read_text()
            jobs.append((name, rel, text.replace(old, new) if text.count(old) == 1 else None))
    if which in ("operators", "all"):
        for name, rel, s, ln, col, r in operators():
            jobs.append((name, rel, _apply_op((ROOT / rel).read_text(), s, ln, col, r)))
    return [j for j in jobs if not only or any(o in j[0] for o in only)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--set", choices=("catalogue", "operators", "all"), default="all")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    jobs = build(args.set, args.only)
    raw = len(jobs)
    unique = len({(rel, m) for _, rel, m in jobs if m is not None})
    if args.list:
        for name, rel, m in jobs:
            print(f"{name}  [{rel}]" + ("  PATTERN-STALE" if m is None else ""))
        print(f"{raw} raw mutants, {unique} unique (distinct mutated files)")
        return 0
    scratch = Path(tempfile.mkdtemp(prefix="guppi-di2-mutants-"))
    try:
        base = scratch / "baseline"
        _copy(base)
        r = subprocess.run(PYTEST + SUITE, cwd=base, capture_output=True, text=True, timeout=1800)
        print("baseline:", r.stdout.strip().splitlines()[-1], flush=True)
        if r.returncode != 0:
            print(r.stdout[-3000:])
            return 2
        shutil.rmtree(base, ignore_errors=True)
        seen: dict = {}
        results = []
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futures = []
            for name, rel, mutated in jobs:
                key = (rel, mutated)
                if mutated is not None and key in seen:
                    futures.append((name, seen[key]))               # a duplicate: same mutated file, same outcome
                    continue
                f = pool.submit(_run, name, rel, mutated, scratch)
                if mutated is not None:
                    seen[key] = f
                futures.append((name, f))
            for name, f in futures:
                _, status, detail = f.result()
                results.append((name, status, detail))
                print(f"{status:8} {name}\n         {detail}", flush=True)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    eq = lambda n: n.split(" ", 1)[1] in EQUIVALENT                                         # noqa: E731  keyed by the description
    expected = lambda n, s: s == ("SURVIVED" if eq(n) else "KILLED")                          # noqa: E731
    killed = sum(s == "KILLED" for _, s, _ in results)
    survived = [n for n, s, _ in results if s == "SURVIVED"]
    bad = [(n, s) for n, s, _ in results if not expected(n, s)]
    key_of = {name: (rel, m) for name, rel, m in jobs}
    by_key: dict = {}
    for n, s, _ in results:
        if key_of[n][1] is not None:
            by_key.setdefault(key_of[n], s)
    u_killed = sum(s == "KILLED" for s in by_key.values())
    print(f"\n{raw} raw mutants ({unique} unique): {killed} killed, {len(survived)} survived "
          f"({sum(eq(n) for n in survived)} listed equivalent), {len(bad)} unexpected")
    print(f"unique: {u_killed}/{len(by_key)} killed ({100 * u_killed / max(1, len(by_key)):.2f}%); "
          f"raw: {killed}/{raw} killed ({100 * killed / max(1, raw):.2f}%)")
    for n in survived:
        print(f"  SURVIVED: {n}" + (f"  - EQUIVALENT: {EQUIVALENT[n.split(' ', 1)[1]]}" if eq(n) else ""))
    for n, s in bad:
        if s != "SURVIVED":
            print(f"  {s}: {n}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
