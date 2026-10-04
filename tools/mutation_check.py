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
X = "src/guppi/expectations/"
G = "src/guppi/eligibility/"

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
    ("M08 ingest: adapter code identity not checked", K + "interpret.py",
     "        if sha is not None and sha == cand.pinned_sha256:", "        if sha is not None:"),
    ("M21 ingest: booleans coerced from truthy values", K + "interpret.py",
     "        if not isinstance(value, bool):\n            reasons.append(Reason.VALUE_TYPE_MISMATCH)\n            return reasons, None\n        return reasons, value",
     "        return reasons, bool(value)"),
    ("M22 ingest: unit match is case-insensitive", K + "interpret.py", "        pair = target.accepted_units.get(unit)",
     "        pair = {k.lower(): v for k, v in target.accepted_units.items()}.get(unit.lower())"),
    ("M23 ingest: timestamps ahead of receipt accepted", K + "interpret.py", "            if observed_at_us > received_us + max_future_skew_us:", "            if False:"),
    # -- governance
    ("M09 governance: approval skips conformance", K + "kernel.py",
     "            failures, coverage = run_conformance(mapping, adapter, cases, self._resources(), self._skew_us)", "            failures, coverage = [], {}"),
    ('M10 governance: proposed mappings are trusted', K + 'kernel.py',
     '            if row and row[0] == "approved":\n                mapping = mapping_from_dict(json.loads(spec))\n                recorded = json.loads(row[1])',
     '            if row and row[0] in ("approved", "proposed"):\n                mapping = mapping_from_dict(json.loads(spec))\n                recorded = json.loads(row[1] or "{}")'),
    ("M11 ingest: raw not committed before derivation", K + "kernel.py",
     '            seq = store.append(self._conn, at_us=at_us, kind="raw", source_id=source_id, body=payload)\n'
     "        self._replay.raws.add(seq)\n        with self._writing():\n            verdict, entry",
     '            seq = store.append(self._conn, at_us=at_us, kind="raw", source_id=source_id, body=payload)\n'
     "            self._replay.raws.add(seq)\n            verdict, entry"),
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
     "            elif any(_same(r.value, k.value) and (r.lo, r.hi, r.ttl_seconds, r.basis) == (k.lo, k.hi, k.ttl_seconds, k.basis)\n"
     "                     and set(r.uncertainties) == set(k.uncertainties) for k in kept):",
     "            elif False:"),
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
    ('M46 F1: uncertain freshness does not block action', K + 'project.py',
     '_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED, Reason.DERIVATION_UNVERIFIED,\n',
     '_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.MEANING_UNCORROBORATED, Reason.DERIVATION_UNVERIFIED,\n'),
    ('M47 F1: uncertain order does not block action', K + 'project.py',
     '_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED, Reason.DERIVATION_UNVERIFIED,\n',
     '_BLOCKS_ACTION = frozenset({Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED, Reason.DERIVATION_UNVERIFIED,\n'),
    # -- F2: meaning (CENTRAL CHANGE #3)
    ('M48 F2: an uncorroborated meaning does not block action', K + 'project.py',
     '_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED, Reason.DERIVATION_UNVERIFIED,\n',
     '_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.DERIVATION_UNVERIFIED,\n'),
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
    ("M63 coverage: a scaled unit exercised only at zero counts as covered", K + "interpret.py",
     "            elif offset == 0 and distinct == {0}:", "            elif False:"),
    ("M80 coverage: an offset unit approved on a single reading", K + "interpret.py",
     "            elif offset != 0 and len(distinct) < 2:", "            elif False:"),
    ('M64 coverage: a missing unit is not normalised to the unitless unit', K + 'interpret.py',
     'seen.append((key, claim.unit or "", ',
     'seen.append((key, claim.unit, '),
    ('M65 fingerprint: adapter configuration not part of its identity', K + 'interpret.py',
     '"configuration": _identity_value(_configuration(adapter))}',
     '"configuration": None}'),
    ('M81 fingerprint: the class is not part of the identity (only module text)', K + 'interpret.py',
     '        classes.append([cls.__module__, cls.__qualname__])',
     '        classes.append([cls.__module__])'),
    ("M82 fingerprint: slot-held configuration not seen", K + "interpret.py",
     '            if name not in ("__dict__", "__weakref__") and hasattr(adapter, name):', "            if False:"),
    ("M83 fingerprint: configuration order erased (sorted like storage JSON)", K + "interpret.py",
     '        return ["dict", [[_identity_value(k), _identity_value(x)] for k, x in v.items()]]',
     '        return ["dict", sorted([[_identity_value(k), _identity_value(x)] for k, x in v.items()], key=json.dumps)]'),
    ("M84 approval: the fingerprint is not re-checked after the conformance run", K + "kernel.py",
     '                    failures.append("the adapter changed its own state while being exercised; an adapter must be stateless")', "                    pass"),
    # -- review finding 2: derived state cannot become authoritative after a restart (CENTRAL CHANGE #5)
    ("M66 open: startup integrity checks skipped", K + "kernel.py",
     "            problems = store.startup_problems(self._conn)", "            problems = []"),
    ("M67 open: PRAGMA integrity_check skipped", K + "store.py",
     'problems = [f"integrity_check: {r[0]}" for r in conn.execute("PRAGMA integrity_check") if r[0] != "ok"]', "problems = []"),
    ("M68 open: extra schema objects (e.g. a planted trigger) accepted", K + "store.py",
     '    problems += [f"unexpected schema object: {obj[0]} {obj[1]}" for obj in sorted(actual - expected, key=str)]\n', ""),
    ("M70 open: a derivation record need not follow its event", K + "kernel.py",
     "        if event != seq - 1 or not (event in replay.raws or event in replay.reinterprets):",
     "        if not (event in replay.raws or event in replay.reinterprets):"),
    ("M71 open: a reinterpretation without its record is accepted", K + "kernel.py",
     '        return [f"reinterpret event {e} has no derivation record" for e in sorted(set(self.reinterprets) - self.recorded)]', "        return []"),
    ("M108 open: a record of an unknown version is restored", K + "kernel.py",
     '        if not isinstance(data, dict) or data.get("v") != DERIVATION_VERSION:', "        if not isinstance(data, dict):"),
    ("M109 open: a record need not cover exactly its event's raws", K + "kernel.py",
     '        if not isinstance(entries, list) or [e.get("raw_seq") if isinstance(e, dict) else None for e in entries] != raw_seqs:',
     "        if not isinstance(entries, list):"),
    ("M101 open: restored rows need not name their event, raw, source and receipt time", K + "kernel.py",
     "            if interpretation[:2] != [event, raw_seq] or any(", "            if False and any("),
    ("M102 open: a restored row may name a mapping of another source", K + "kernel.py",
     "            if interpretation[2] is not None and not self._conn.execute(", "            if False and not self._conn.execute("),
    ("M103 open: a record's gate inputs are not type-checked", K + "kernel.py", "        if type(skew_us) is not int or skew_us < 0:", "        if False:"),
    ('M94 open: restored derivations are trusted without being re-derived', K + 'kernel.py',
     '                self._insert_entry(entry, verified=False, skew_us=skew_us)',
     '                self._insert_entry(entry, verified=True, skew_us=skew_us)'),
    ("M95 open: no reconciliation at open", K + "kernel.py",
     "            problems = self._replay.unrecorded() or self._reconcile()\n            if problems:\n                raise store.DerivedStateMismatch(problems)\n            self._head",
     "            problems = self._replay.unrecorded()\n            if problems:\n                raise store.DerivedStateMismatch(problems)\n            self._head"),
    ('M104 open: installing an adapter does not reconcile what it can now re-derive', K + 'kernel.py',
     '        self._adapters[adapter_ref] = adapter\n        self._reconcile_pending()',
     '        self._adapters[adapter_ref] = adapter'),
    ('M105 open: a kernel that found a false record keeps answering', K + 'kernel.py',
     '        except store.StoreError as exc:\n            self._failed = exc\n            raise',
     '        except store.StoreError:\n            raise'),
    ("M107 ledger: an append silently discarded is not noticed", K + "store.py", "    if inserted != 1 or _tail(conn)[0] != seq:", "    if False:"),
    ("M72 running: a foreign append to the ledger goes unnoticed by a writer", K + "kernel.py",
     "            if self._read_only or store.tail(self._conn) != self._head:", "            if False:"),
    ("M85 running: a reader answers from state frozen at open (no catch-up)", K + "kernel.py",
     "        if store.tail(self._conn) == self._head:\n            return\n", "        return\n"),
    ("M86 running: rows caught up with are not verified", K + "kernel.py",
     "                    raise store.LedgerTampered(f\"seq {seq}, appended by another writer, fails verification\")", "                    pass"),
    ("M87 running: a kernel that followed another writer may still write", K + "kernel.py",
     "        self._head, self._read_only = (seq0, prev), True", "        self._head = (seq0, prev)"),
    ("M73 running: raw bytes read back for reinterpretation are not re-verified", K + "kernel.py",
     "                _, raw_at_us, _, raw_source, raw_body = store.read_verified(self._conn, raw_seq, self._seen.get(raw_seq))",
     '                raw_at_us, raw_source, raw_body = self._conn.execute("SELECT at_us, source_id, body FROM ledger WHERE seq = ?", (raw_seq,)).fetchone()'),
    ("M74 reconcile: a re-derivation that differs from its record is accepted", K + "kernel.py",
     "            if derive(pending.skew_us) != recorded:", "            if False:"),
    ("M75 reconcile: recorded adapter fingerprints ignored (today's adapters used)", K + "kernel.py",
     "fingerprints=fingerprints, skew_us=skew_us, adapters=adapters)[1])", "fingerprints=None, skew_us=skew_us, adapters=adapters)[1])"),
    ("M76 reconcile: recorded skew setting ignored", K + "kernel.py",
     "            if derive(pending.skew_us) != recorded:", "            if derive(self._skew_us) != recorded:"),
    ("M99 reconcile: governance read as of now, not as of the derivation's event", K + "kernel.py",
     "only_mapping=pending.mapping_id, upto=event,", "only_mapping=pending.mapping_id, upto=_NOW,"),
    ("M100 reconcile: a reading admitted only under the record's laxer skew setting is verified", K + "kernel.py",
     "            if pending.skew_us == self._skew_us or derive(self._skew_us) == recorded:", "            if True:"),
    ("M88 reconcile: archived adapter versions ignored", K + "kernel.py", "            if fp in archive and adapter_fingerprints({ref: archive[fp]}, [ref])[ref] == fp:", "            if False:"),
    ("M89 open: the ANALYZE exemption matches by pattern again", K + "store.py",
     'if not (r[0] == "table" and r[1] in _ANALYZE_TABLES)}', 'if not r[1].startswith("sqlite_stat")}'),
    ("M90 running: read-back trusts the file's own (recomputable) hashes instead of the ones verified at open", K + "store.py",
     "    if verified_row_hash is None or row_hash(prev_hash, seq, at_us, kind, source_id, _sha256(body)) != verified_row_hash:",
     "    if _sha256(body) != row[5] or row_hash(prev_hash, seq, at_us, kind, source_id, row[5]) != row[7]:"),
    ("M110 running: a rebuild copies rows other than the ones this kernel verified", K + "kernel.py",
     "                    if self._seen.get(row[0]) != row[7]:", "                    if False:"),
    ("M91 storage: untyped values recorded with repr()", K + "contract.py",
     'text = canon_json(v).decode("ascii")[:200]', "text = repr(v)[:200]"),
    ("M92 ingest: text SQLite cannot store is passed through", K + "interpret.py",
     "        if not all(_storable(t) for t in (c.resource_id, c.property, c.unit, c.observed_at_raw) if isinstance(t, str)):", "        if False:"),
    ("M93 authorization: unreadable evidence judged by a payload's first interpretation, not its latest", K + 'project.py',
     'LEFT JOIN interpretation i ON i.interp_id = (SELECT MAX(i2.interp_id) FROM interpretation i2',
     'LEFT JOIN interpretation i ON i.interp_id = (SELECT MIN(i2.interp_id) FROM interpretation i2'),
    ('M77 authorization: payloads received but never interpreted do not count', K + 'project.py',
     "WHERE l.kind = 'raw' AND l.source_id = :sid AND l.seq <= :upto\n",
     "WHERE l.kind = 'raw' AND l.source_id = :sid AND l.seq <= :upto AND i.interp_id IS NOT NULL\n"),
    ("M78 ledger: truncation check reads the TEMP sqlite_sequence (the bug found while building #5)", K + "store.py",
     "SELECT seq FROM main.sqlite_sequence WHERE name = 'ledger'", "SELECT seq FROM sqlite_sequence WHERE name = 'ledger'"),
    ("M79 reconcile: problems found but the rebuild is kept", K + "kernel.py",
     "other._reconcile(archive=archive, strict=True)\n                if problems:\n                    raise store.DerivedStateMismatch(problems)\n",
     "other._reconcile(archive=archive, strict=True)\n"),
    ('M96 projection: an unverified derivation does not block action', K + 'project.py',
     'Reason.MEANING_UNCORROBORATED, Reason.DERIVATION_UNVERIFIED,\n',
     'Reason.MEANING_UNCORROBORATED,\n'),
    ("M97 authorization: an unverified derivation of a mapped source's payload does not count", K + 'project.py',
     '            unverified = unverified or bool(not_verified)',
     '            pass'),
    ('M98 authorization: the answer is not checked against the answer without unverified observations', K + 'project.py',
     '    if not unverified and any(not r.verified and r.latest_interpretation for r in rows):',
     '    if False:'),
    # -- round 4: validated values, authorization of unreadable evidence, adapter retention (CENTRAL CHANGES #6-#8)
    ('M111 values: an unvalidated value does not block action', K + 'project.py',
     '                            Reason.VALUE_NOT_VALIDATED, Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE})',
     '                            Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE})'),
    ('M112 authorization: an uninterpreted relevant payload does not block action', K + 'project.py',
     '                            Reason.VALUE_NOT_VALIDATED, Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE})',
     '                            Reason.VALUE_NOT_VALIDATED})'),
    ('M113 coverage: one boolean state is enough', K + 'interpret.py',
     '            for state in sorted(spec.consequential() - seen):',
     '            for state in ():'),
    ('M114 coverage: consequential enum meanings need no evidence', K + 'interpret.py',
     '            for label in sorted(spec.consequential() - seen):',
     '            for label in ():'),
    ('M115 coverage: consequential device codes need no evidence', K + 'interpret.py',
     '                if label in spec.consequential() and code not in validated.get((rid, prop), set()):',
     '                if False:'),
    ('M116 values: a value the evidence never exercised is not marked', K + 'interpret.py',
     '            uncertainties.append(Reason.VALUE_NOT_VALIDATED)        # trusted only once independent evidence exercised it',
     '            pass'),
    ('M117 values: a code the table does not define is given a meaning', K + 'interpret.py',
     '        if key not in target.codes:\n            reasons.append(Reason.CODE_NOT_IN_TABLE)\n            return reasons, None\n        value = target.codes[key]',
     '        value = target.codes.get(key, next(iter(target.codes.values())))'),
    ('M118 values: a code is validated by its label (another code with the same label counts)', K + 'interpret.py',
     '    return code_key(value) if target.codes else enc_value(canonical)',
     '    return enc_value(canonical)'),
    ('M119 values: a code table may decode to labels the property does not define', K + 'kernel.py',
     '            if unknown:\n',
     '            if False:\n'),
    ('M120 values: an agreeing validated source no longer corroborates', K + 'project.py',
     '                uncertain.difference_update(marks)',
     '                pass'),
    ('M121 authorization: a verified report after now supersedes unreadable evidence', K + 'project.py',
     '                and r.lo is not None and r.hi <= now_us:',
     '                and r.lo is not None:'),
    ('M122 authorization: the skew bound ignores the allowance a derivation was made under', K + 'project.py',
     '       MAX(:skew, COALESCE((SELECT MAX(i3.skew_us) FROM interpretation i3 WHERE i3.raw_seq = l.seq AND i3.at_seq <= :upto), 0))\n',
     '       :skew\n'),
    ('M123 authorization: expired unreadable evidence still blocks', K + 'project.py',
     ' and now_us - bound < max_ttl_us',
     ''),
    ('M124 authorization: superseded unreadable evidence still blocks', K + 'project.py',
     '    return not (newest_verified_us is not None and newest_verified_us > bound) and ',
     '    return '),
    ('M125 authorization: an uninterpreted payload never blocks', K + 'project.py',
     '            if unread:\n                uninterpreted.append(seq)',
     '            if False:\n                uninterpreted.append(seq)'),
    ('M126 retention: archived versions are ignored by reconciliation', K + 'kernel.py',
     '{**self._archive, **(archive or {})}',
     '(archive or {})'),
    ('M127 retention: the adapter identity is not recorded with the proposal', K + 'kernel.py',
     '                                                                "adapter_identity": identity}, source_id=mapping.source_id)',
     '                                                                "adapter_identity": None}, source_id=mapping.source_id)'),
    ('M128 retention: restoring an archived version does not verify its history', K + 'kernel.py',
     '        self._archive[fingerprint] = adapter\n        self._reconcile_pending()',
     '        self._archive[fingerprint] = adapter'),
    ("M129 authorization: a restored derivation is bounded by this kernel's skew, not the one it was made under", K + 'kernel.py',
     '                self._insert_entry(entry, verified=False, skew_us=skew_us)',
     '                self._insert_entry(entry, verified=False, skew_us=self._skew_us)'),
    ('M130 authorization: evidence the projection excludes (revoked, unauthorised) supersedes unreadable evidence', K + 'project.py',
     'r.mapping_status == "approved" and Reason.TARGET_NOT_AUTHORIZED not in r.reasons \\',
     'True \\'),
    ('M131 authorization: a source revoked without replacement still blocks', K + 'project.py',
     '        if (resource_id, prop) in m.targets and status and status[0] == "approved":',
     '        if (resource_id, prop) in m.targets:'),
    ("M132 authorization: any approved source's unreadable payloads block every target", K + 'project.py',
     '        if (resource_id, prop) in m.targets and status and status[0] == "approved":',
     '        if status and status[0] == "approved":'),
    ('M133 values: an uncorroborated source counts as clean for an unvalidated one (mixed marks vouch for each other)', K + 'project.py',
     '            questioned = {r.source_id for r in basis_rows if marks.intersection(r.uncertainties)}',
     '            questioned = {r.source_id for r in basis_rows if Reason.VALUE_NOT_VALIDATED in r.uncertainties}'),
    ("M134 values: a newest undefined code from one source does not block another's answer", K + 'project.py',
     '        if undecodable:\n            uncertain.add(Reason.VALUE_NOT_VALIDATED)',
     '        if False:\n            uncertain.add(Reason.VALUE_NOT_VALIDATED)'),
    ('M135 coverage: a case that did not reproduce still validates its values', K + 'interpret.py',
     '            continue                                                     # a case that did not reproduce validates nothing',
     '            pass'),
    ('M136 values: target names that collide when joined are accepted', K + 'kernel.py',
     '        if len(set(joined)) != len(joined):',
     '        if False:'),
    ('M137 ingest: a claim value that cannot be encoded fails the ingest', K + 'interpret.py',
     '    except Exception:\n        return Verdict(Disposition.QUARANTINED, (Reason.ADAPTER_ERROR,), cand.mapping_id, sha, seen_version)    # e.g. a value too large to encode',
     '    except ZeroDivisionError:\n        return Verdict(Disposition.QUARANTINED, (Reason.ADAPTER_ERROR,), cand.mapping_id, sha, seen_version)'),
    ("M138 retention: an archived version is run on new evidence when its mapping's pinned version is not installed", K + 'kernel.py',
     '            fingerprints = adapter_fingerprints(self._adapters, {c.mapping.adapter_ref for c in candidates})',
     '            adapters = {**{c.mapping.adapter_ref: self._archive[c.pinned_sha256] for c in candidates if c.pinned_sha256 in self._archive}, **self._adapters}\n            fingerprints = adapter_fingerprints(adapters, {c.mapping.adapter_ref for c in candidates})'),
    ("M139 retention: a class's code is identified by whatever module holds its name", K + 'interpret.py',
     '        digest = hashlib.sha256(_defining_source(cls).encode("utf-8")).hexdigest()',
     '        digest = hashlib.sha256(inspect.getsource(sys.modules[cls.__module__]).encode("utf-8")).hexdigest()'),
    ('M140 retention: an archived version is not re-fingerprinted before use', K + 'kernel.py',
     '            if fp in archive and adapter_fingerprints({ref: archive[fp]}, [ref])[ref] == fp:',
     '            if fp in archive:'),
    ('M141 retention: every recorded fingerprint counts as waiting, installed or not', K + 'kernel.py',
     '            for ref, fp in pending.missing:',
     '            for ref, fp in pending.entry["fingerprints"].items():'),
    ('M142 retention: a recorded identity is not checked against its fingerprint', K + 'kernel.py',
     '            if hashlib.sha256(canon_json(data.get("adapter_identity"))).hexdigest() != data["adapter_sha256"]:',
     '            if False:'),
    ('M143 values: one unmarked row lets its own source corroborate its marked one', K + 'project.py',
     '            if any(r.source_id not in questioned for r in basis_rows):',
     '            if any(not marks.intersection(r.uncertainties) for r in basis_rows):'),
    ("M144 values: every target inherits the values validated for any target", K + 'kernel.py',
     '                validated = {t: frozenset(recorded.get(f"{t[0]}.{t[1]}", ())) for t in mapping.targets}',
     '                validated = {t: frozenset(v for vs in recorded.values() for v in vs) for t in mapping.targets}'),
    ("M145 coverage: a boolean's false state needs no evidence", K + 'contract.py',
     '            return frozenset({True, False})',
     '            return frozenset({True})'),
    ('M146 relevance: a newer report counts from its latest possible time', K + 'project.py',
     '            newest[r.source_id] = max(newest.get(r.source_id, r.lo), r.lo)',
     '            newest[r.source_id] = max(newest.get(r.source_id, r.hi), r.hi)'),
    ('M147 relevance: a report exactly at the bound counts as newer', K + 'project.py',
     '    return not (newest_verified_us is not None and newest_verified_us > bound) and now_us - bound < max_ttl_us',
     '    return not (newest_verified_us is not None and newest_verified_us >= bound) and now_us - bound < max_ttl_us'),
    ('M148 relevance: a payload is judged by its first interpretation, not its latest', K + 'project.py',
     'LEFT JOIN interpretation i ON i.interp_id = (SELECT MAX(i2.interp_id) FROM interpretation i2 WHERE i2.raw_seq = l.seq AND i2.at_seq <= :upto)',
     'LEFT JOIN interpretation i ON i.interp_id = (SELECT MIN(i2.interp_id) FROM interpretation i2 WHERE i2.raw_seq = l.seq AND i2.at_seq <= :upto)'),
    ('M149 relevance: a merely proposed mapping makes its source a reader of the target', K + 'project.py',
     '        if (resource_id, prop) in m.targets and status and status[0] == "approved":',
     '        if (resource_id, prop) in m.targets and status and status[0] in ("approved", "proposed"):'),
    ("M150 retention: the identity omits each module's source hash", K + 'interpret.py',
     '    return {"classes": classes, "module_source_sha256": sources, "configuration": _identity_value(_configuration(adapter))}',
     '    return {"classes": classes, "module_source_sha256": {}, "configuration": _identity_value(_configuration(adapter))}'),
    ("M151 retention: the identity covers only the adapter's own class, not its bases", K + 'interpret.py',
     '        if cls is object or cls.__module__ in ("builtins", "typing", "abc"):',
     '        if cls is not type(adapter):'),
    ("M152 retention: adapter_versions never reports a version as archived", K + 'kernel.py',
     '"archived": sha in self._archive and adapter_fingerprints({ref: self._archive[sha]}, [ref])[ref] == sha}',
     '"archived": False}'),
    ("M153 retention: a module's text is trusted to be the code that is loaded", K + 'interpret.py',
     '        if all(any(c == code for c in compiled.get((code.co_qualname, code.co_firstlineno), ())) for code in reached):',
     '        if True:'),
    ("M154 retention: a class without functions takes the text of whatever module holds its name", K + 'interpret.py',
     '        if held is not cls:\n            raise TypeError',
     '        if False:\n            raise TypeError'),
    ('M155 authorization: the counterfactual compares the answer but not its uncertainties or actionability', K + 'project.py',
     '    return p.status, p.estimate, p.value_range, p.supporting, p.conflicting, p.last_observed, p.uncertainties, p.actionable',
     '    return p.status, p.estimate, p.value_range, p.supporting, p.conflicting, p.last_observed'),
    ('M156 values: reports at one instant collapse whatever their marks', K + 'project.py',
     ' and set(r.uncertainties) == set(k.uncertainties) for k in kept):', ' for k in kept):'),
    ('M157 values: only an undefined code blocks, not an undefined label or a value of the wrong type', K + 'project.py',
     '_MEANING_DEFECTS = frozenset({Reason.CODE_NOT_IN_TABLE, Reason.ENUM_NOT_ALLOWED, Reason.VALUE_TYPE_MISMATCH,',
     '_MEANING_DEFECTS = frozenset({Reason.CODE_NOT_IN_TABLE, Reason.UNIT_NOT_ACCEPTED, '),
    ('M158 coverage: a conformance value that cannot be encoded escapes as an exception', K + 'interpret.py',
     '        except Exception as exc:                                         # e.g. a value too large to encode: the case fails, recorded',
     '        except ZeroDivisionError as exc:'),
    ('M159 ingest: an approved meaning that cannot run does not stop the others from guessing', K + 'interpret.py',
     '    if absent or changed or not runnable:', '    if not runnable:'),
    ('M160 retention: the defining module is taken from any function the class holds', K + 'interpret.py',
     '    body = [f for f in _functions_of(cls) if f.__code__.co_qualname.startswith(cls.__qualname__ + ".")',
     '    body = [f for f in _functions_of(cls)[-1:] if True'),
    ('M161 retention: only the first class of each module in the hierarchy is checked', K + 'interpret.py',
     '        classes.append([cls.__module__, cls.__qualname__])\n        digest =',
     '        classes.append([cls.__module__, cls.__qualname__])\n        if cls.__module__ in sources:\n            continue\n        digest ='),
    ('M162 retention: property accessors are not compared', K + 'interpret.py',
     '        elif isinstance(v, property):', '        elif False:'),
    ('M163 retention: functions decorators wrap are not compared', K + 'interpret.py',
     '            if getattr(v, "__wrapped__", None) is not None:', '            if False:'),
    ('M164 retention: module functions the class calls are not compared', K + 'interpret.py',
     '            pending.extend(g for g in map(namespace.get, code.co_names)', '            pending.extend(g for g in map(namespace.get, ())'),
    ('M165 retention: a class is re-identified from its file at every use', K + 'interpret.py',
     '    if known is not None and len(known[2]) == len(reached) and all(a is b for a, b in zip(known[2], reached)):',
     '    if False:'),
    ('M166 retention: install does not identify an adapter at once', K + 'kernel.py',
     '        adapter_fingerprints({adapter_ref: adapter}, [adapter_ref])     # identify it now, as loaded (later file edits change nothing)\n',
     ''),
    ('M167 retention: a retained file is read as UTF-8 regardless of its encoding declaration', K + 'interpret.py',
     '        with tokenize.open(path) as text:', '        with open(path, encoding="utf-8") as text:'),
    ('M168 authorization: the counterfactual ignores which evidence supports or contradicts the answer', K + 'project.py',
     'p.value_range, p.supporting, p.conflicting, p.last_observed, p.uncertainties, p.actionable',
     'p.value_range, p.last_observed, p.uncertainties, p.actionable'),
    ("M169 relevance: an unverified record's own (stricter) skew allowance is trusted", K + 'project.py',
     'MAX(:skew, COALESCE((SELECT MAX(i3.skew_us) FROM interpretation i3 WHERE i3.raw_seq = l.seq AND i3.at_seq <= :upto), 0))',
     'COALESCE((SELECT MAX(i3.skew_us) FROM interpretation i3 WHERE i3.raw_seq = l.seq AND i3.at_seq <= :upto), :skew)'),
    ('M170 relevance: a verified report counts as superseding before it has surely happened', K + 'project.py',
     '                and r.lo is not None and r.hi <= now_us:', '                and r.lo is not None and r.lo <= now_us:'),
    ('M171 relevance: what was readable is judged by interpretations made after the horizon', K + 'project.py',
     'WHERE i2.raw_seq = l.seq AND i2.at_seq <= :upto)', 'WHERE i2.raw_seq = l.seq)'),
    ('M172 values: a value nobody gave a meaning blocks other sources even after it has expired', K + 'project.py',
     '_MEANING_DEFECTS.intersection(r.reasons) and now_us - r.hi < r.ttl_seconds * 1_000_000 for r in newest)',
     '_MEANING_DEFECTS.intersection(r.reasons) for r in newest)'),
    ('M173 retention: a retained file without a final newline is read differently from inspect', K + 'interpret.py',
     '                if lines and not lines[-1].endswith("\\n"):\n                    lines[-1] += "\\n"', '                pass'),
    ('M174 restart: restored values are not decoded at open', K + 'kernel.py',
     '                self._check_restored(entry, event)\n', ''),
    ("M175 relevance: a later record narrows the window an earlier derivation of the payload opened", K + 'project.py',
     'MAX(:skew, COALESCE((SELECT MAX(i3.skew_us) FROM interpretation i3 WHERE i3.raw_seq = l.seq AND i3.at_seq <= :upto), 0))', 'MAX(:skew, COALESCE(i.skew_us, 0))'),
    ("M176 restart: a restored valid claim's value need not fit its property", K + 'kernel.py',
     "                if not ok:\n                    raise ValueError", "                if False:\n                    raise ValueError"),
    ('M177 restart: restored times and TTLs need not be integers', K + 'kernel.py',
     "            if not (all(o[i] is None or type(o[i]) is int for i in (10, 12, 13)) and type(o[19]) is int and o[19] > 0):",
     "            if False:"),
    ('M178 restart: restored number text is parsed whatever its form', K + 'kernel.py',
     ' and not (isinstance(data["v"], str) and _NUMBER_TEXT.fullmatch(data["v"])):', ' and False:'),
    ('M179 restart: restored interpretation reasons are not decoded', K + 'kernel.py',
     "        [Reason(x) for x in json.loads(interpretation[5])]\n", ""),
    ('M180 projection: reports that differ in TTL or basis collapse as repeats', K + 'project.py',
     "(r.lo, r.hi, r.ttl_seconds, r.basis) == (k.lo, k.hi, k.ttl_seconds, k.basis)", "(r.lo, r.hi) == (k.lo, k.hi)"),
    ('M181 restart: re-deriving a gate-3 quarantine requires the adapters recorded as installed', K + 'kernel.py',
     "            return dict(self._adapters), []                               # gate 3 quarantines: no adapter code runs\n", ""),
    ('M182 retention: configuration held as container contents is not part of the identity', K + 'interpret.py',
     '    if isinstance(adapter, dict):\n        state["__items__"]', '    if False:\n        state["__items__"]'),
    ('M183 retention: one loaded module may be identified by two texts', K + 'interpret.py',
     "    for source in ([cached[1]] if same else []) + [None]:", "    for source in [None]:"),
    ('M184 values: a value in a unit nobody accepted does not block other sources', K + 'project.py',
     "                              Reason.UNIT_NOT_ACCEPTED})", "                              })"),
    ('M185 retention: a cached identity is returned although the code it reaches has changed (reload)', K + 'interpret.py',
     '    if known is not None and len(known[2]) == len(reached) and all(a is b for a, b in zip(known[2], reached)):',
     '    if known is not None:'),
    ('M186 restart: gate 3 looks up the adapters it will not run', K + 'interpret.py',
     "            runnable.append((cand, adapters.get(cand.mapping.adapter_ref), sha))",
     "            runnable.append((cand, adapters[cand.mapping.adapter_ref], sha))"),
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
    # -- Experiment 02: the expectation contract and engine (outside the kernel), and the declared electrical expectation
    ("E01 expectations: a relation exactly at its bound is contradicted (<= instead of <)", X + "engine.py",
     "return (Outcome.CONTRADICTED if margin < 0 else", "return (Outcome.CONTRADICTED if margin <= 0 else"),
    ("E02 expectations: upper-bound margin with the wrong sign", X + "engine.py",
     "        margin = rhs + tolerance - lhs", "        margin = lhs + tolerance - rhs"),
    ("E03 expectations: a second reading of the subject for the same sample is not ambiguous", X + "engine.py",
     "        if inp.name == x.subject:                     # another reading of the subject for the same sample: which one is it?\n"
     "            if len(candidates) > 1:",
     "        if inp.name == x.subject:                     # another reading of the subject for the same sample: which one is it?\n"
     "            if False:"),
    ("E04 expectations: an ambiguous input is resolved by taking the first candidate", X + "engine.py",
     "            continue\n        if len(candidates) > 1:", "            continue\n        if False:"),
    ("E05 expectations: inputs from another payload of the same instant are paired", X + "engine.py",
     "    return (a.source_id, a.resource_id, a.raw_seq, a.interpretation_seq, a.observed_at, a.observed_earliest, a.observed_latest) == \\\n"
     "           (b.source_id, b.resource_id, b.raw_seq, b.interpretation_seq, b.observed_at, b.observed_earliest, b.observed_latest)",
     "    return (a.source_id, a.resource_id, a.observed_at, a.observed_earliest, a.observed_latest) == \\\n"
     "           (b.source_id, b.resource_id, b.observed_at, b.observed_earliest, b.observed_latest)"),
    ("E06 expectations: an observation without usable event time overlaps everything", X + "engine.py",
     "    if a.observed_latest is None or b.observed_latest is None:\n        return False",
     "    if a.observed_latest is None or b.observed_latest is None:\n        return True"),
    ("E07 expectations: inputs the kernel holds invalid are used", X + "engine.py", '        if ref.quality != "valid":', "        if False:"),
    ("E08 expectations: input units not checked", X + "engine.py",
     "        elif ref.unit != declared[name].unit or not isinstance(ref.value, Fraction):", "        elif not isinstance(ref.value, Fraction):"),
    ("E09 expectations: context range not checked", X + "engine.py",
     "        elif (c.minimum is not None and supplied.value < c.minimum) or (c.maximum is not None and supplied.value > c.maximum):",
     "        elif False:"),
    ("E10 expectations: context exactness and provenance not checked", X + "engine.py",
     "        elif not isinstance(supplied, ContextValue) or isinstance(supplied.value, bool) or \\\n"
     "                not isinstance(supplied.value, (int, Fraction)) or not isinstance(supplied.provenance, str) or not supplied.provenance:",
     "        elif False:"),
    ("E25 expectations: a context without a stated provenance is used", X + "engine.py",
     " or not isinstance(supplied.provenance, str) or not supplied.provenance:", ":"),
    ("E26 expectations: declarations outside the declared vocabularies are accepted (the reserved CORROBORATED becomes reachable)",
     X + "contract.py",
     "            raise ValueError(\"sidedness, alignment and independence must be members of their declared vocabularies\")",
     "            pass"),
    ("E11 expectations: a pass is not marked one-sided", X + "engine.py", "            layer.add(Why.ONE_SIDED.value)", "            pass"),
    ("E12 expectations: an unverified derivation is not reported", X + "engine.py",
     "        kernel_uncertainties.add(Reason.DERIVATION_UNVERIFIED.value)", "        pass"),
    ("E13 expectations: explanations listed on every outcome, not only on a contradiction", X + "engine.py",
     "not_distinguished=x.not_distinguished if outcome is Outcome.CONTRADICTED else (),", "not_distinguished=x.not_distinguished,"),
    ("E14 expectations: knowledge time ignored (always the whole ledger)", X + "engine.py",
     "    upto = kernel.last_seq if upto_seq is None else min(upto_seq, kernel.last_seq)", "    upto = kernel.last_seq"),
    ("E15 expectations: evaluation before the evidence was received is allowed", X + "engine.py",
     "    if late:\n        raise ValueError", "    if False:\n        raise ValueError"),
    ("E16 expectations: one payload's signals can corroborate each other", X + "contract.py",
     "return self.sidedness is Sidedness.TWO_SIDED and self.independence is not Independence.SAME_PAYLOAD",
     "return self.sidedness is Sidedness.TWO_SIDED"),
    ("E17 expectations: a contradiction does not dominate standing", X + "contract.py",
     "        return Standing.CONTRADICTED\n", "        return Standing.UNCORROBORATED\n"),
    ("E18 expectations: duplicate records share an identity", X + "contract.py",
     "ref.property, ref.ordinal, t(ref.observed_at)", "ref.property, t(ref.observed_at)"),
    ("E19 expectations: a revoked meaning is still evidence", X + "evidence.py",
     "INADMISSIBLE = frozenset({Reason.SUPERSEDED_INTERPRETATION, Reason.MAPPING_REVOKED})",
     "INADMISSIBLE = frozenset({Reason.SUPERSEDED_INTERPRETATION})"),
    ("E20 expectations: superseded interpretations are still evidence", X + "evidence.py",
     "INADMISSIBLE = frozenset({Reason.SUPERSEDED_INTERPRETATION, Reason.MAPPING_REVOKED})",
     "INADMISSIBLE = frozenset({Reason.MAPPING_REVOKED})"),
    ("E21 expectations: undeclared targets keep superseded interpretations", X + "evidence.py",
     "    if Reason.UNDECLARED_TARGET in projection.reasons:", "    if False:"),
    ("E22 domains: allowance 26 W instead of the declared 25 W", "src/guppi/domains/electrical.py",
     "ALLOWANCE_W = Fraction(25)", "ALLOWANCE_W = Fraction(26)"),
    ("E23 domains: the % binding forgets the nameplate's divisor", "src/guppi/domains/electrical.py",
     'lhs=(Term(Fraction(1, 100), ("P_pct", "nameplate_w")),),', 'lhs=(Term(Fraction(1, 10), ("P_pct", "nameplate_w")),),'),
    ("E24 domains: the % binding accepts any nameplate", "src/guppi/domains/electrical.py",
     "minimum=Fraction(1), maximum=NAMEPLATE_MAXIMUM_W),),", "minimum=None, maximum=None),),"),
    # --------------------------------------------------------------------- B-F2-5: the eligibility gate (outside the kernel)
    ("G01 eligibility: a kernel denial is not reported (G-1 rests on the decision type alone)", G + "core.py",
     "    if not projection.actionable:                                        # G-1", "    if False:"),
    ("G02 eligibility: the decision type accepts an eligible answer the kernel does not authorise", G + "contract.py",
     "        if self.eligible and not self.kernel_actionable:", "        if False:"),
    ("G03 eligibility: the marks on supporting observations are ignored", G + "core.py",
     "            if mark.value in b.uncertainties:", "            if False:"),
    ("G04 eligibility: marks read from the projection, so a rule-9 lift passes", G + "core.py",
     "            if mark.value in b.uncertainties:", "            if mark in projection.uncertainties:"),
    ("G05 eligibility: only the meaning mark is read (an unvalidated value lifted by rule 9 passes)", G + "core.py",
     "MARKS = (Reason.MEANING_UNCORROBORATED, Reason.VALUE_NOT_VALIDATED)", "MARKS = (Reason.MEANING_UNCORROBORATED,)"),
    ("G06 eligibility: a contradiction denies only the observation it implicates (a newer sample resolves it)", G + "core.py",
     "                if (o.resource_id, o.property, o.source_id, o.mapping_id) != (b.resource_id, b.property, b.source_id, b.mapping_id):",
     "                if _key(o) != _key(b):"),
    ("G07 eligibility: a later contradiction denies earlier answers (the lineage's time bound dropped)", G + "core.py",
     "                if o.observed_earliest is not None and b.observed_latest is not None and o.observed_earliest > b.observed_latest:",
     "                if False:"),
    ("G08 eligibility: an UNEVALUABLE required assessment counts as coverage", G + "core.py",
     "            if a.outcome is Outcome.UNEVALUABLE:\n                findings.append",
     "            if False:\n                findings.append"),
    ("G09 eligibility: a missing required assessment is not reported", G + "core.py", "        if not covering:", "        if False:"),
    ("G10 eligibility: assessments from another knowledge horizon are accepted", G + "core.py",
     "        elif a.upto_seq != projection.upto_seq:", "        elif False:"),
    ("G11 eligibility: assessments of another version of an applied expectation are accepted", G + "core.py",
     "        if entry is None or (entry.expectation.version, entry.expectation.digest) != (a.expectation_version, a.expectation_digest):",
     "        if entry is None:"),
    ("G12 eligibility: the evaluation context is not compared", G + "core.py",
     "        elif a.outcome is not Outcome.UNEVALUABLE and _context(a.context) != _context(entry.context.items()):", "        elif False:"),
    ("G13 eligibility: an assessment's numbers are not re-derived from its inputs", G + "core.py",
     "    if (lhs, rhs, margin) != (a.lhs, a.rhs, a.margin):", "    if False:"),
    ("G14 eligibility: an assessment evaluated before its evidence arrived is accepted", G + "core.py",
     "    if any(i.received_at > a.evaluated_at for i in a.inputs):", "    if False:"),
    ("G15 eligibility: an assessment may describe a supporting observation differently than the evidence", G + "core.py",
     "                    elif evidence_record(i) != evidence_record(b):", "                    elif False:"),
    ("G16 eligibility: two different assessments of one subject are not ambiguous", G + "core.py",
     "        if len(group) > 1:", "        if False:"),
    ("G17 eligibility: an assessment that does not bear on the answer can deny it (rejections are not isolated)", G + "core.py",
     "        if a.resource_id != r or p not in reads:", "        if False:"),
    ("G18 eligibility: plan entries evaluated at the instant asked about (the engine refuses hindsight)", G + "core.py",
     "        at = max([self.now, *(ref.received_at for prop in sorted(entry.reads) for ref in self.refs(entry.resource_id, prop))])",
     "        at = self.now"),
    ("G19 eligibility: gate ignores the knowledge horizon asked for", G + "core.py",
     "    upto = kernel.last_seq if upto_seq is None else min(upto_seq, kernel.last_seq)\n    reader = _Reader(kernel, now=now, upto=upto)\n    projection",
     "    upto = kernel.last_seq\n    reader = _Reader(kernel, now=now, upto=upto)\n    projection"),
]

# Mutants that cannot change behaviour, with the reason.  They are still run, to keep the claim checked.
EQUIVALENT = {
    "M46": "a KNOWN answer never carries FRESHNESS_UNCERTAIN (freshness-uncertain claims never support an answer), so removing it "
           "from the action-blocking set changes nothing; the entry is defence in depth",
    "M165": "the per-module text cache (M183) yields the same text and the same check; the per-class entry only spares recompiling "
            "a module's text at every fingerprint (one per derivation), a cost, not an outcome",
    "M178": "the canonical round trip (enc_value(dec_value(text)) == text) refuses every number text the kernel would not write, "
            "with or without the pattern; the pattern only spares the cost of parsing a huge exponent form before refusing it",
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
        return name, "KILLED", failed[0] if failed else ((r.stdout.strip() or r.stderr.strip() or "no output").splitlines() or ["no output"])[-1]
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
