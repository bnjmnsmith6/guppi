#!/usr/bin/env python3
"""Offline mutation pass for R0-PR3 (adapter, currency, scan/exception checks).

Runs under the caller's network policy (prefer ``unshare -rn``).  Does not open
WITHHELD and does not touch the live gate file.

Usage: python tools/r0_pr3_mutation.py [--repo PATH]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

MUTANTS: list[tuple[str, str, str, str]] = [
    # (id, relpath, original, mutant)
    ("C1 is_current ignores TTL", "src/guppi/r0/currency.py",
     "    if now - last_receipt > D.CURRENT_FOR:\n        return False\n",
     "    if now - last_receipt > D.CURRENT_FOR and False:\n        return False\n"),
    ("C2 is_current ignores sleep", "src/guppi/r0/currency.py",
     "    if slept_at is not None and last_receipt < slept_at:\n        return False\n",
     "    if slept_at is not None and last_receipt < slept_at and False:\n        return False\n"),
    ("C3 sleep jump 60s -> 600s", "src/guppi/r0/currency.py",
     "SLEEP_JUMP = timedelta(seconds=60)",
     "SLEEP_JUMP = timedelta(seconds=600)"),
    ("C4 post-wake window 6 -> 60 min", "src/guppi/r0/currency.py",
     "POST_WAKE_FOR = timedelta(minutes=6)",
     "POST_WAKE_FOR = timedelta(minutes=60)"),
    ("C5 is_current true when last is None", "src/guppi/r0/currency.py",
     "    if last_receipt is None or now < last_receipt:\n        return False\n",
     "    if last_receipt is None:\n        return True\n    if now < last_receipt:\n        return False\n"),
    ("C6 sleep_between needs 3 samples", "src/guppi/r0/currency.py",
     "    if len(samples) < 2:\n        return None\n",
     "    if len(samples) < 3:\n        return None\n"),
    ("C7 sleep uses wall+mono sum", "src/guppi/r0/currency.py",
     "        if wall - mono >= SLEEP_JUMP:\n",
     "        if wall + mono >= SLEEP_JUMP:\n"),
    ("C8 post_wake ignores upper bound", "src/guppi/r0/currency.py",
     "    return woke_at is not None and woke_at <= now <= woke_at + POST_WAKE_FOR",
     "    return woke_at is not None and woke_at <= now"),
    ("P1 unknown stored as other", "src/guppi/r0/payload.py",
     "    if not well_shaped(state) or state in NO_VALUE:\n        return None\n",
     "    if not well_shaped(state):\n        return None\n"),
    ("P2 never normalize to other", "src/guppi/r0/payload.py",
     "    return state if state in KNOWN_STATES else \"other\"",
     "    return state if state in KNOWN_STATES else state"),
    ("P3 drop shape check", "src/guppi/r0/payload.py",
     "    if not well_shaped(state) or state in NO_VALUE:\n        return None\n    return state if state in KNOWN_STATES else \"other\"",
     "    if state in NO_VALUE:\n        return None\n    return state if state in KNOWN_STATES else \"other\""),
    ("P4 parse accepts non-dict", "src/guppi/r0/payload.py",
     "        if not isinstance(doc, dict):\n            raise ValueError(\"payload must be a JSON object\")\n",
     "        if not isinstance(doc, dict):\n            doc = {\"state\": \"playing\", \"received_at\": \"2026-01-01T00:00:00.000000Z\"}\n"),
    ("E1 skip status-open check", "src/guppi/r0/exception_check.py",
     "    if gate.get(\"status\") != \"open\":\n        raise OwnerExceptionError('an owner_exceptions entry requires status \"open\"')\n",
     "    if False and gate.get(\"status\") != \"open\":\n        raise OwnerExceptionError('an owner_exceptions entry requires status \"open\"')\n"),
    ("E2 booleans use ==", "src/guppi/r0/exception_check.py",
     "        if isinstance(value, bool):\n            if entry[key] is not value:\n                raise OwnerExceptionError(f\"{key} must be {value!r}\")\n",
     "        if isinstance(value, bool):\n            if entry[key] != value:\n                raise OwnerExceptionError(f\"{key} must be {value!r}\")\n"),
    ("E3 allow future recorded_on", "src/guppi/r0/exception_check.py",
     "    if recorded > today:\n        raise OwnerExceptionError(\"recorded_on must not be later than today (America/Chicago)\")\n",
     "    if recorded > today and False:\n        raise OwnerExceptionError(\"recorded_on must not be later than today (America/Chicago)\")\n"),
    ("E4 allow expires != trial_end", "src/guppi/r0/exception_check.py",
     "    if expires != trial_end:\n        raise OwnerExceptionError(\"expires_on must equal trial_end\")\n",
     "    if expires != trial_end and False:\n        raise OwnerExceptionError(\"expires_on must equal trial_end\")\n"),
    ("E5 no hard cap", "src/guppi/r0/exception_check.py",
     "    if (expires - recorded).days > HARD_CAP_DAYS:\n        raise OwnerExceptionError(f\"expires_on is more than {HARD_CAP_DAYS} days after recorded_on\")\n",
     "    if False and (expires - recorded).days > HARD_CAP_DAYS:\n        raise OwnerExceptionError(f\"expires_on is more than {HARD_CAP_DAYS} days after recorded_on\")\n"),
    ("E6 missing entry is treated as valid", "src/guppi/r0/exception_check.py",
     "    entries = _entries(gate)\n    return entries[0] if entries else None",
     "    entries = _entries(gate)\n    return entries[0] if entries else {\"source_id\": SOURCE_ID}"),
    ("A1 no refuse without entry", "src/guppi/r0/adapter.py",
     "        if entry is None:\n            raise AdapterRefused(\"owner exception is missing or invalid\")\n",
     "        if entry is None:\n            return {\"source_id\": SOURCE_ID, \"trial_end\": \"2099-01-01\", \"expires_on\": \"2099-01-01\"}\n"),
    ("A2 skip kill check in answer", "src/guppi/r0/adapter.py",
     "        if K.status_answer(self.trial_dir):\n            return K.STOPPED_ANSWER\n        entry = self._require_entry()",
     "        if False and K.status_answer(self.trial_dir):\n            return K.STOPPED_ANSWER\n        entry = self._require_entry()"),
    ("A3 skip expiry", "src/guppi/r0/adapter.py",
     "        return now >= _trial_end_at(entry)",
     "        return False"),
    ("A4 ingest after kill", "src/guppi/r0/adapter.py",
     "        if K.adapter_must_stop(self.trial_dir):\n            return\n        kernel = self._open_kernel()",
     "        if False and K.adapter_must_stop(self.trial_dir):\n            return\n        kernel = self._open_kernel()"),
    ("A5 always attach POST_WAKE", "src/guppi/r0/adapter.py",
     "    if C.post_wake(adapter._now() if not adapter._samples else adapter._samples[-1][0], adapter._woke_at):\n        flags.add(\"POST_WAKE\")\n",
     "    flags.add(\"POST_WAKE\")\n"),
    ("A6 drop carried flags", "src/guppi/r0/adapter.py",
     "    if flags:\n        media = replace(media, uncertainties=tuple(sorted(set(media.uncertainties) | set(flags), key=str)))\n",
     "    if False and flags:\n        media = replace(media, uncertainties=tuple(sorted(set(media.uncertainties) | set(flags), key=str)))\n"),
    ("A7 use kernel.project directly", "src/guppi/r0/adapter.py",
     "    media = tl.observe(kernel, RESOURCE, PROPERTY, now=now, roots={SOURCE_ID: \"tv_device\"})\n",
     "    media = kernel.project(RESOURCE, PROPERTY, now=now)\n"),
    ("A8 since is last receipt", "src/guppi/r0/adapter.py",
     "                          value=ex._value(value), age=ex._age(last_receipt, now), since=ex._time(since))",
     "                          value=ex._value(value), age=ex._age(last_receipt, now), since=ex._time(last_receipt))"),
    ("A9 skip inbox purge at start", "src/guppi/r0/adapter.py",
     "        I.purge(self.inbox_path, self.erasures_log, now)\n        self._open_kernel()",
     "        self._open_kernel()"),
    ("A10 skip db delete on expiry", "src/guppi/r0/adapter.py",
     "        if self.db_path.exists():\n            size = self.db_path.stat().st_size\n            self.db_path.unlink()\n",
     "        if False and self.db_path.exists():\n            size = self.db_path.stat().st_size\n            self.db_path.unlink()\n"),
    ("A11 default gate is a tests fixture", "src/guppi/r0/adapter.py",
     "DEFAULT_GATE = Path(__file__).resolve().parents[3] / \"docs\" / \"integration\" / \"di-enrollment-gate.json\"",
     "DEFAULT_GATE = Path(__file__).resolve().parents[3] / \"tests\" / \"device_intelligence\" / \"r0\" / \"fixtures\" / \"owner_exception.json\""),
    ("A12 INF_MEDIA_ON even when carried", "src/guppi/r0/adapter.py",
     "        if i.rule_id == \"R-MEDIA-POWER\":\n            out.append(ex._line(\"INF_MEDIA_ON\", i.subject, name=name, value=ex._value(i.value)))\n        elif i.rule_id == \"R-MEDIA-POWER-WEAK\":\n",
     "        if i.rule_id in (\"R-MEDIA-POWER\", \"R-MEDIA-POWER-WEAK\"):\n            out.append(ex._line(\"INF_MEDIA_ON\", i.subject, name=name, value=ex._value(i.value)))\n        elif False:\n"),
    ("A13 skip UNK_NO_SOURCE", "src/guppi/r0/adapter.py",
     "    lines.append(ex._line(\"UNK_NO_SOURCE\", (RESOURCE, \"power\"), name=name, prop=\"power\"))\n",
     "    # skipped UNK_NO_SOURCE\n"),
    ("A14 store raw unlisted state", "src/guppi/r0/adapter.py",
     "    value = normalize_state(last[\"state\"]) or \"other\"",
     "    value = last[\"state\"]"),
    ("S1 tools registrations allowed", "tests/device_intelligence/test_m1_blockers.py",
     "    if rel.startswith(\"tools/\") or \"/tools/\" in rel:\n        return False\n",
     "    if False and (rel.startswith(\"tools/\") or \"/tools/\" in rel):\n        return False\n"),
    ("S2 exact check always true", "tests/device_intelligence/test_m1_blockers.py",
     "    return path.is_file() and is_exact_r0_exception_source(path)",
     "    return True"),
    ("S3 allowed_registration ignores tools flag", "tests/device_intelligence/test_m1_blockers.py",
     "    if under_tools:\n        return False\n    return is_exact_r0_exception_source(path)",
     "    return is_exact_r0_exception_source(path)"),
    ("E7 skip expires after recorded", "src/guppi/r0/exception_check.py",
     "    if expires <= recorded:\n        raise OwnerExceptionError(\"expires_on must be after recorded_on\")\n",
     "    if False and expires <= recorded:\n        raise OwnerExceptionError(\"expires_on must be after recorded_on\")\n"),
    ("E8 skip expired-today check", "src/guppi/r0/exception_check.py",
     "    if today > expires:\n        raise OwnerExceptionError(\"owner exception has expired\")\n",
     "    if False and today > expires:\n        raise OwnerExceptionError(\"owner exception has expired\")\n"),
    ("A15 purge after trial end, not +7 days", "src/guppi/r0/adapter.py",
     "    return datetime.combine(day, dtime.min, tzinfo=timezone.utc) + D.DB_DELETE_AFTER_TRIAL",
     "    return datetime.combine(day, dtime.min, tzinfo=timezone.utc)"),
    ("A16 ignore CLOCK_AHEAD", "src/guppi/r0/adapter.py",
     '_CARried = {"CLOCK_AHEAD": "CLOCK_AHEAD", "SEQ_RESET": "SEQ_RESET", "POST_WAKE": "POST_WAKE"}',
     '_CARried = {"SEQ_RESET": "SEQ_RESET", "POST_WAKE": "POST_WAKE"}'),
    ("A17 ignore SEQ_RESET", "src/guppi/r0/adapter.py",
     '_CARried = {"CLOCK_AHEAD": "CLOCK_AHEAD", "SEQ_RESET": "SEQ_RESET", "POST_WAKE": "POST_WAKE"}',
     '_CARried = {"CLOCK_AHEAD": "CLOCK_AHEAD", "POST_WAKE": "POST_WAKE"}'),
    ("P5 observed_at uses sent_at", "src/guppi/r0/payload.py",
     "        received = parse_utc(doc[\"received_at\"])\n        return ParsedPayload(\n            claims=(Claim(RESOURCE, PROPERTY, state, observed_at=received, observed_at_raw=doc[\"received_at\"]),)\n        )",
     "        received = parse_utc(doc.get(\"sent_at\") or doc[\"received_at\"])\n        return ParsedPayload(\n            claims=(Claim(RESOURCE, PROPERTY, state, observed_at=received, observed_at_raw=doc.get(\"sent_at\") or doc[\"received_at\"]),)\n        )"),
    ("P6 empty claims still ingest other", "src/guppi/r0/payload.py",
     "        if state is None:\n            return ParsedPayload(claims=())\n",
     "        if state is None:\n            return ParsedPayload(claims=(Claim(RESOURCE, PROPERTY, \"other\", observed_at=parse_utc(doc[\"received_at\"]), observed_at_raw=doc[\"received_at\"]),))\n"),
    ("S4 scan skips tools", "tests/device_intelligence/test_m1_blockers.py",
     '    candidates = list((repo / "src").rglob("*.py")) + list((repo / "tools").rglob("*.py")) + list(repo.glob("*.py"))',
     '    candidates = list((repo / "src").rglob("*.py")) + list(repo.glob("*.py"))'),
    ("A18 skip second-epoch notice", "src/guppi/r0/adapter.py",
     "    if _second_epoch_dropped(adapter.trial_dir):\n        return [ex._line(\"NOTE_R0_SECOND_EPOCH\", (RESOURCE, PROPERTY))]\n",
     "    if False and _second_epoch_dropped(adapter.trial_dir):\n        return [ex._line(\"NOTE_R0_SECOND_EPOCH\", (RESOURCE, PROPERTY))]\n"),
    ("A19 treat a REPLAY count as a second epoch", "src/guppi/r0/adapter.py",
     '        raw = dropped.get("REPLAY_SECOND_EPOCH")',
     '        raw = dropped.get("REPLAY")'),
    ("A20 zero REPLAY_SECOND_EPOCH counts as dropped", "src/guppi/r0/adapter.py",
     "        if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:\n            return True\n",
     "        if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:\n            return True\n"),
    ("E9 skip exact source-form match", "src/guppi/r0/exception_check.py",
     "    if not match:\n        raise OwnerExceptionError('owner_words_source must read exactly \"Ben, directly in <channel>, YYYY-MM-DD HH:MM CT\" '\n                                  'or \"Ben\\'s words relayed by <agent>, YYYY-MM-DD HH:MM CT\"')\n",
     "    if False and not match:\n        raise OwnerExceptionError('owner_words_source must read exactly \"Ben, directly in <channel>, YYYY-MM-DD HH:MM CT\" '\n                                  'or \"Ben\\'s words relayed by <agent>, YYYY-MM-DD HH:MM CT\"')\n"),
    ("E10 skip banned words in source name", "src/guppi/r0/exception_check.py",
     "    if _SOURCE_BANNED_WORDS.search(match[\"name\"]):\n        raise OwnerExceptionError(\"owner_words_source channel or agent must not say directly, relayed, not or never\")\n",
     "    if False and _SOURCE_BANNED_WORDS.search(match[\"name\"]):\n        raise OwnerExceptionError(\"owner_words_source channel or agent must not say directly, relayed, not or never\")\n"),
    ("E11 skip source-date recency", "src/guppi/r0/exception_check.py",
     "    if (recorded - said_on).days > 1:\n        raise OwnerExceptionError(\"owner_words_source date must be recorded_on or the day before (no reused old quote)\")\n",
     "    if False and (recorded - said_on).days > 1:\n        raise OwnerExceptionError(\"owner_words_source date must be recorded_on or the day before (no reused old quote)\")\n"),
]


TESTS = [
    "tests/device_intelligence/r0/test_r0_adapter.py",
    "tests/device_intelligence/r0/test_r0_enrollment_scan.py",
    "tests/device_intelligence/r0/test_r0_currency_unit.py",
    "tests/device_intelligence/r0/test_r0_payload.py",
    "tests/device_intelligence/r0/test_r0_exception_check.py",
    "tests/device_intelligence/test_r0_owner_exceptions.py",
    "tests/device_intelligence/test_m1_blockers.py::test_blocker3_nothing_in_src_enrolls_or_registers_a_source_while_the_gate_is_open",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = ap.parse_args()
    repo = args.repo.resolve()
    if len(MUTANTS) < 40:
        # pad count is checked below; we aim for 40+ unique
        pass
    print(f"mutants: {len(MUTANTS)}", flush=True)
    killed, survived, skipped = [], [], []
    for mid, rel, orig, mutant in MUTANTS:
        path = repo / rel
        original = path.read_text()
        if orig not in original:
            skipped.append((mid, "pattern not found"))
            print(f"SKIP {mid}: pattern not found", flush=True)
            continue
        path.write_text(original.replace(orig, mutant, 1))
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=no", *TESTS],
                cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
        finally:
            path.write_text(original)
        out = proc.stdout.strip().splitlines()
        tail = out[-1] if out else ""
        if proc.returncode != 0:
            killed.append(mid)
            print(f"KILL {mid}  {tail}", flush=True)
        else:
            survived.append(mid)
            print(f"LIVE {mid}  {tail}", flush=True)
    print("---")
    print(f"applied {len(MUTANTS) - len(skipped)}  killed {len(killed)}  survived {len(survived)}  skipped {len(skipped)}")
    for mid in survived:
        print(f"  survivor: {mid}")
    for mid, why in skipped:
        print(f"  skipped: {mid} ({why})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
