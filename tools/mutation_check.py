"""Mutation check: break the code on purpose, one defect at a time, and confirm the test suite notices each one.

Every mutant runs in its own temporary copy of the working tree; the checkout itself is never modified.  ``.git`` is not
copied, so the ledger/freeze-diff test skips inside the copies: a mutant must be killed by a *behavioural* test, not by the
bookkeeping test that notices any kernel edit.

    python3 tools/mutation_check.py                  # all mutants, in parallel (one worker per CPU)
    python3 tools/mutation_check.py --only F1 M13    # mutants whose name contains any of these substrings
    python3 tools/mutation_check.py --list           # print the catalogue and exit
    python3 tools/mutation_check.py --jobs 1         # serial

Exit status: 0 only if the unmutated baseline passes, every mutant applies exactly once, every mutant is killed, and every
mutant listed in EQUIVALENT survives (a mutant claimed to be equivalent that a test kills means the claim is wrong).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
K = "src/guppi/kernel/"
S3 = "src/guppi/sources/compressor_monitor.py"

# (name, file, exact text that must occur exactly once, replacement)
MUTANTS: list[tuple[str, str, str, str]] = [
    # -- the ledger
    ("M01 ledger: recursive_triggers pragma dropped (the second guard must still hold)", K + "store.py",
     'conn.execute("PRAGMA recursive_triggers = ON")', "None"),
    ("M02 ledger: seq-increase trigger disabled", K + "store.py",
     "WHEN NEW.seq > 0 AND NEW.seq <= COALESCE((SELECT MAX(seq) FROM ledger), 0)", "WHEN 0"),
    ("M03 ledger: UPDATE no longer blocked on the ledger", K + "store.py",
     "CREATE TRIGGER ledger_no_update BEFORE UPDATE ON ledger BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;\n", ""),
    ("M04 ledger: verify_chain always reports intact", K + "store.py",
     '"""Return the first seq at which the ledger fails verification, or None when it is intact."""',
     '"""Return the first seq at which the ledger fails verification, or None when it is intact."""\n    return None'),
    # -- ingest gates and claim validation
    ("M05 ingest: a missing timestamp silently becomes the receipt time", K + "interpret.py",
     "reasons.append(Reason.MISSING_TIMESTAMP)", "time_basis, earliest, latest = TimeBasis.DEVICE_CLOCK, received_us, received_us"),
    ("M06 ingest: mapping allow-list not enforced", K + "interpret.py", "    if target is None or spec is None:", "    if spec is None:"),
    ("M07 ingest: schema version ignored", K + "interpret.py", "            if declared == cand.mapping.schema_version:", "            if True:"),
    ("M08 ingest: adapter code identity not checked", K + "interpret.py", "        if sha != cand.pinned_sha256:", "        if False:"),
    ("M21 ingest: booleans coerced from truthy values", K + "interpret.py",
     "        if not isinstance(value, bool):\n            reasons.append(Reason.VALUE_TYPE_MISMATCH)\n            return reasons, None\n        return reasons, value",
     "        return reasons, bool(value)"),
    ("M22 ingest: unit match is case-insensitive", K + "interpret.py", "        pair = target.accepted_units.get(unit)",
     "        pair = {k.lower(): v for k, v in target.accepted_units.items()}.get(unit.lower())"),
    ("M23 ingest: timestamps ahead of receipt accepted", K + "interpret.py", "            if observed_at_us > received_us + max_future_skew_us:", "            if False:"),
    # -- governance
    ("M09 governance: approval skips conformance", K + "kernel.py",
     "            failures, coverage = run_conformance(mapping, adapter, cases, self._resources(), self._skew_us)", "            failures, coverage = [], {}"),
    ("M10 governance: proposed mappings are trusted", K + "kernel.py",
     '            if self._status(mapping_id) == "approved":\n                out.append(', '            if self._status(mapping_id) in ("approved", "proposed"):\n                out.append('),
    ("M11 ingest: raw not committed before derivation", K + "kernel.py",
     '        with self._writing():\n            seq = store.append(self._conn, at_us=at_us, kind="raw", source_id=source_id, body=payload)\n'
     "        with self._writing():\n            verdict, obs_ids",
     '        with self._writing():\n            seq = store.append(self._conn, at_us=at_us, kind="raw", source_id=source_id, body=payload)\n'
     "            verdict, obs_ids"),
    # -- projection (the original rule table)
    ("M12 projection: disputes resolved instead of reported", K + "project.py", "        if _disagree(values, spec):", "        if False:"),
    ("M13 projection: TTL boundary off by one (<= instead of <)", K + "project.py", "now_us - r.lo < ttl_us", "now_us - r.lo <= ttl_us"),
    ("M14 projection: an older valid reading masks a newer invalid one", K + "project.py",
     "newest = [r for r in candidates if not any(_newer(o, r) for o in candidates)]",
     "newest = [r for r in candidates if not any(_newer(o, r) for o in candidates if o.quality is Quality.VALID)]"),
    ("M15 projection: pairwise (chained) tolerance instead of set-level", K + "project.py",
     "        return max(values) - min(values) > spec.tolerance",
     "        vs = sorted(values)\n        return any(b - a > spec.tolerance for a, b in zip(vs, vs[1:]))"),
    ("M16 projection: duplicates not collapsed", K + "project.py",
     "            elif any(_same(r.value, k.value) and (r.lo, r.hi) == (k.lo, k.hi) for k in kept):", "            elif False:"),
    ("M17 projection: superseded interpretations still counted", K + "project.py", "        if not r.latest_interpretation:", "        if False:"),
    ("M18 projection: revoked mappings still trusted", K + "project.py", '        elif r.mapping_status != "approved":', "        elif False:"),
    ("M19 projection: agreeing values averaged into the estimate", K + "project.py", "estimate=preferred(fresh).value,",
     "estimate=(sum(r.value for r in fresh) / len(fresh) if spec.value_type is ValueType.NUMBER else preferred(fresh).value),"),
    ("M20 projection: unauthorised claims influence status", K + "project.py", "        elif Reason.TARGET_NOT_AUTHORIZED in r.reasons:", "        elif False:"),
    ("M24 projection: stale data reports its last value as the estimate", K + "project.py",
     "        return result(Status.STALE, [last], last_observed=", "        return result(Status.STALE, [last], estimate=last.value, last_observed="),
    ("M25 projection (F3): invalid rows ordered by receipt time - the pre-CENTRAL-CHANGE-#1 rule", K + "project.py",
     "        return self.latest_us is None or bool(_TIME_DEFECTS.intersection(self.reasons))",
     "        return self.latest_us is None or self.quality is Quality.INVALID"),
    # -- F1: receipt-bounded event time (CENTRAL CHANGE #2)
    ("M35 F1: a clockless claim's window collapsed to an invented instant", K + "interpret.py",
     "                earliest = latest - mapping.max_delivery_delay_seconds * 1_000_000", "                earliest = latest"),
    ("M36 F1: receipt time used as the event time (offsets ignored)", K + "interpret.py",
     "time_basis, latest = TimeBasis.RECEIPT_BOUNDED, received_us - offset_us", "time_basis, latest = TimeBasis.RECEIPT_BOUNDED, received_us"),
    ("M37 F1: an offset after receipt accepted", K + "interpret.py", "        if offset_us < 0:", "        if False:"),
    ("M38 F1: freshness judged on the latest possible time (optimistic)", K + "project.py",
     "        if r.lo is not None and now_us - r.lo < ttl_us and not r.may_postdate_now:", "        if now_us - r.hi < ttl_us and not r.may_postdate_now:"),
    ("M39 F1: overlapping windows ordered by their latest bound (invented order)", K + "project.py",
     "    return a.lo is not None and a.lo > b.hi", "    return a.hi > b.hi"),
    ("M40 F1: one payload's own offsets not used to order its samples", K + "project.py",
     "        return a.hi > b.hi                  # one payload", "        return a.lo is not None and a.lo > b.hi  # one payload"),
    ("M41 F1: uncertain order not flagged", K + "project.py", "                order_uncertain_sources.add(sid)", "                pass"),
    ("M42 F1: a possibly-current claim cannot contradict", K + "project.py", "        contenders = fresh + unsure", "        contenders = fresh"),
    ("M43 F1: a report that may postdate the query instant supersedes older ones", K + "project.py",
     "    if a.may_postdate_now:\n        return False", "    if False:\n        return False"),
    ("M44 F1: a report that may postdate the query instant is dropped (the pre-review rule)", K + "project.py",
     "        elif r.lo is not None and r.lo > now_us:", "        elif r.hi > now_us:"),
    ("M45 F1: a bounded event time not recorded as an uncertainty", K + "interpret.py",
     "            uncertainties.append(Reason.EVENT_TIME_BOUNDED)", "            pass"),
    ("M46 F1: uncertain freshness does not block action", K + "project.py",
     "_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED})",
     "_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.MEANING_UNCORROBORATED})"),
    ("M47 F1: uncertain order does not block action", K + "project.py",
     "_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED})",
     "_BLOCKS_ACTION = frozenset({Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED})"),
    # -- F2: meaning (CENTRAL CHANGE #3)
    ("M48 F2: an uncorroborated meaning does not block action", K + "project.py",
     "_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED})",
     "_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN})"),
    ("M49 F2: validity period ignored at ingest", K + "interpret.py",
     "    matches = [m for m in matches if m[0].mapping.valid_at(received_us)]", "    matches = [m for m in matches if True]"),
    ("M50 F2: overlapping validity periods allowed", K + "kernel.py", "other.overlaps(mapping) and ", ""),
    ("M51 F2: provenance of conformance values not required", K + "kernel.py",
     "        if not all(isinstance(c.provenance, str) and c.provenance.strip() for c in cases):", "        if False:"),
    ("M52 F2: a revision number may be reused", K + "kernel.py",
     "            if mapping_from_dict(json.loads(other_spec)).revision == mapping.revision:", "            if False:"),
    ("M53 F2: requires_corroboration not applied", K + "interpret.py", "        if target.requires_corroboration:", "        if False:"),
    ("M54 F2: any second source corroborates, even an uncorroborated one", K + "project.py",
     "            if any(r.source_id not in questioned for r in basis_rows):", "            if len({r.source_id for r in basis_rows}) > 1:"),
    ("M55 F2: reinterpret ignores the validity period", K + "kernel.py", "                if not mapping.valid_at(row[2]):", "                if False:"),
    ("M56 F2: a conformance case that expects nothing is accepted", K + "interpret.py", "        if not case.expect:", "        if False:"),
    ("M57 F2: the reported value is overwritten by the interpretation", K + "interpret.py",
     "reported_text=enc_value(claim.value)", "reported_text=value_text"),
    # -- review finding 1: approval must be covered by evidence (CENTRAL CHANGE #4)
    ("M61 coverage: an unexercised target does not block approval", K + "interpret.py",
     'failures.append(f"coverage: {rid}.{prop} is not exercised by any case; approving it would establish a meaning nothing checked")', "pass"),
    ("M62 coverage: an unexercised unit does not block approval", K + "interpret.py",
     'failures.append(f"coverage: {rid}.{prop} accepts unit {unit!r} but no case exercises it")', "pass"),
    ("M63 coverage: a unit exercised only at zero counts as covered", K + "interpret.py",
     "            elif all(to_fraction(v) == 0 for v in values):", "            elif False:"),
    ("M64 coverage: a missing unit is not normalised to the unitless unit", K + "interpret.py",
     '.setdefault(claim.unit or "", [])', ".setdefault(claim.unit, [])"),
    ("M65 fingerprint: adapter configuration not part of its identity", K + "interpret.py",
     'config = canon_json(dict(vars(adapter)) if hasattr(adapter, "__dict__") else {})', 'config = b""'),
    # -- review finding 2: derived state cannot become authoritative after a restart (CENTRAL CHANGE #5)
    ("M66 open: startup integrity checks skipped", K + "kernel.py",
     "            problems = store.startup_problems(self._conn)", "            problems = []"),
    ("M67 open: PRAGMA integrity_check skipped", K + "store.py",
     'problems = [f"integrity_check: {r[0]}" for r in conn.execute("PRAGMA integrity_check") if r[0] != "ok"]', "problems = []"),
    ("M68 open: extra schema objects (e.g. a planted trigger) accepted", K + "store.py",
     '    problems += [f"unexpected schema object: {obj[0]} {obj[1]}" for obj in sorted(actual - expected, key=str)]\n', ""),
    ("M70 open: a derivation record need not follow its event", K + "kernel.py",
     "        elif event != seq - 1 or expected is None:", "        elif expected is None:"),
    ("M71 open: a reinterpretation without its record is accepted", K + "kernel.py",
     '        self.problems += [f"reinterpret event {e} has no derivation record" for e in sorted(set(self.reinterprets) - self.recorded)]', "        pass"),
    ("M72 running: a foreign append to the ledger goes unnoticed", K + "kernel.py",
     "            if store.tail(self._conn) != self._head:", "            if False:"),
    ("M73 running: raw bytes read back for reinterpretation are not re-verified", K + "kernel.py",
     "                _, raw_at_us, _, raw_source, raw_body = store.read_verified(self._conn, raw_seq)",
     '                raw_at_us, raw_source, raw_body = self._conn.execute("SELECT at_us, source_id, body FROM ledger WHERE seq = ?", (raw_seq,)).fetchone()'),
    ("M74 reconcile: a re-derivation that differs from its record is accepted", K + "kernel.py",
     "            if canon_json(redone) != canon_json(entry):", "            if False:"),
    ("M75 reconcile: recorded adapter fingerprints ignored (today's adapters used)", K + "kernel.py",
     'fingerprints=entry.get("fingerprints") or {}, skew_us=', "fingerprints=None, skew_us="),
    ("M76 reconcile: recorded skew setting ignored", K + "kernel.py", 'skew_us=data.get("skew_us"))[2]', "skew_us=None)[2]"),
    ("M77 projection: received-but-uninterpreted payloads not surfaced", K + "project.py",
     "      AND NOT EXISTS (SELECT 1 FROM interpretation i3 WHERE i3.raw_seq = l.seq AND i3.at_seq <= :upto)", "      AND 0"),
    ("M78 ledger: truncation check reads the TEMP sqlite_sequence (the bug found while building #5)", K + "store.py",
     "SELECT seq FROM main.sqlite_sequence WHERE name = 'ledger'", "SELECT seq FROM sqlite_sequence WHERE name = 'ledger'"),
    ("M79 reconcile: problems found but the rebuild is kept", K + "kernel.py",
     "                if replay.problems:\n                    raise store.DerivedStateMismatch(replay.problems)\n", ""),
    # -- the unfamiliar source's adapter and mapping (domain-owned, outside the kernel)
    ("M27 S3: device epoch off by a year", S3, "CW_EPOCH = datetime(2016, 7, 1, tzinfo=timezone.utc)", "CW_EPOCH = datetime(2017, 7, 1, tzinfo=timezone.utc)"),
    ("M28 S3: discharge temperature offset wrong", S3,
     '"discharge_temp_c": TargetSpec({"TD_count": (Fraction(1, 2), -20)})', '"discharge_temp_c": TargetSpec({"TD_count": (Fraction(1, 2), -10)})'),
    ("M29 S3: wrong CRC polynomial", S3, "^ 0x1021) & 0xFFFF", "^ 0x8005) & 0xFFFF"),
    ("M30 S3: saturated PWR reported as a reading", S3, "if text == str(PWR_SATURATED):", "if False:"),
    ("M31 S3: version probe reports minor instead of major", S3, "// 10000) if found else None", "// 100) if found else None"),
    ("M32 S3: firmware-2 power taken as 25 W per count", S3,
     'per_device["power_pct_of_nameplate"] = TargetSpec({"PWR_count": (1, 0)}, **uncorroborated)',
     'per_device["power_pct_of_nameplate"] = TargetSpec({"PWR_count": (25, 0)}, **uncorroborated)'),
    ("M33 S3: frames without a terminator accepted", S3, r'if not payload.endswith((b"\r\n", b"\n")):', "if False:"),
    ("M34 S3: undocumented items promoted instead of kept as unmapped", S3, "unmapped.setdefault(key, []).append(text)",
     "claims.append(Claim(resource, key.lower(), _count(text), None, stamp(age)[0], None))"),
    ("M58 S3 (F2): PWR's meaning not declared uncorroborated", S3,
     "    uncorroborated = dict(requires_corroboration=True)", "    uncorroborated = dict(requires_corroboration=False)"),
    ("M59 S3 (F1): clockless sample offsets dropped", S3, "return None, offset, ", "return None, timedelta(0), "),
    ("M60 S3 (F2): the operator's corrected PWR meaning cannot be selected", S3,
     'power_prop = "power_w" if major == 1 else self.v2_power_property', 'power_prop = "power_w" if major == 1 else "power_pct_of_nameplate"'),
]

# Mutants that cannot change behaviour, with the reason.  They are still run, to keep the claim checked.
EQUIVALENT = {
    "M46": "a KNOWN answer never carries FRESHNESS_UNCERTAIN (freshness-uncertain claims never support an answer), so removing it "
           "from the action-blocking set changes nothing; the entry is defence in depth",
}

PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-rfE"]


def _copy(dest: Path) -> None:
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.db"))


def _run(name: str, rel: str, old: str, new: str, scratch: Path) -> tuple[str, str, str]:
    work = scratch / name.split()[0]
    _copy(work)
    try:
        path = work / rel
        text = path.read_text()
        if text.count(old) != 1:
            return name, "PATTERN", f"expected text found {text.count(old)} times in {rel}: the catalogue is stale"
        path.write_text(text.replace(old, new))
        r = subprocess.run(PYTEST, cwd=work, capture_output=True, text=True, timeout=900)
        failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M)
        if r.returncode == 0:
            return name, "SURVIVED", r.stdout.strip().splitlines()[-1]
        return name, "KILLED", failed[0] if failed else r.stdout.strip().splitlines()[-1]
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", default=[], help="run only mutants whose name contains one of these substrings")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    chosen = [m for m in MUTANTS if not args.only or any(s in m[0] for s in args.only)]
    if args.list:
        for name, rel, _, _ in chosen:
            print(f"{name}  [{rel}]")
        return 0

    scratch = Path(tempfile.mkdtemp(prefix="guppi-mutants-"))
    try:
        base = scratch / "baseline"
        _copy(base)
        r = subprocess.run(PYTEST, cwd=base, capture_output=True, text=True, timeout=900)
        print("baseline:", r.stdout.strip().splitlines()[-1], flush=True)
        if r.returncode != 0:
            print(r.stdout[-3000:])
            return 2
        shutil.rmtree(base, ignore_errors=True)
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futures = [pool.submit(_run, *m, scratch) for m in chosen]
            results = []
            for f in futures:
                results.append(f.result())
                name, status, detail = results[-1]
                print(f"{status:8} {name}\n         {detail}", flush=True)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    expected = lambda n, s: s == ("SURVIVED" if n.split()[0] in EQUIVALENT else "KILLED")      # noqa: E731
    killed = sum(s == "KILLED" for _, s, _ in results)
    equivalent = [n for n, s, _ in results if n.split()[0] in EQUIVALENT and s == "SURVIVED"]
    bad = [(n, s) for n, s, _ in results if not expected(n, s)]
    print(f"\n{len(results)} mutants: {killed} killed, {len(equivalent)} equivalent (survived as expected), {len(bad)} unexpected")
    for n in equivalent:
        print(f"  EQUIVALENT: {n} - {EQUIVALENT[n.split()[0]]}")
    for n, s in bad:
        print(f"  {s}: {n}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
