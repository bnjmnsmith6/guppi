"""Mutation check for DI-0 (test plan section 4, DI-AC6): break the Device Intelligence code on purpose, one defect at a time, and
confirm the DI-0 suite notices.

Same method as tools/everyday_mutation_check.py: every mutant runs in its own temporary copy of the working tree (``.git`` not copied),
the checkout is never modified, and each pattern must apply exactly once.

    python3 tools/di_mutation_check.py                  # all mutants, in parallel
    python3 tools/di_mutation_check.py --only M01 M17   # mutants whose name contains any of these substrings
    python3 tools/di_mutation_check.py --list

Exit status: 0 only if the unmutated baseline passes, every pattern applies exactly once, every mutant is killed, and every mutant listed
in EQUIVALENT survives.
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
D = "src/guppi/device_intelligence/"
T = "tests/device_intelligence/"

MUTANTS: list[tuple[str, str, str, str]] = [
    # -- the test plan's catalogue (section 4), in its order
    ("M01 enrollment needs no owner decision", D + "registrar.py",
     "if (from_stage, to_stage) == (1, 2):", "if (from_stage, to_stage) in ((1, 2), (3, 4)):"),
    ("M02 a decision written outside the registrar counts", D + "registrar.py",
     "        if current is None:\n            raise KeyError(subject_id)",
     "        for q in self.quarantine.items():\n            if isinstance(q, dict) and q.get(\"subject_id\") == subject_id and q.get(\"type\") == \"transition\":\n                current = q.get(\"to_stage\", current)\n        if current is None:\n            raise KeyError(subject_id)"),
    ("M03 stage skip 2->4 allowed", D + "stages.py", "    if to > frm + 1:\n", "    if to > frm + 2:\n"),
    ("M04 a weak key alone makes a link", D + "identity.py", "    if _weak(a, b):\n        return \"AMBIGUOUS\"", "    if _weak(a, b):\n        return \"SAME_ROOT_ONLY\""),
    ("M05 ha_identifier matched across config entries", D + "identity.py",
     "if (\"ha_identifier\" in ka and \"ha_identifier\" in kb and a.get(\"config_entry\") == b.get(\"config_entry\")",
     "if (\"ha_identifier\" in ka and \"ha_identifier\" in kb"),
    ("M06 links in documents are queued without the check", D + "research.py",
     "                    verdict = self._check_url(link)\n", "                    verdict = \"ALLOW\"\n"),
    ("M06b a record's free text reaches a request", D + "outbound.py",
     "\"model\": keys.get(\"model\")", "\"model\": keys.get(\"name\") or keys.get(\"model\")"),
    ("M07 redirect targets are not re-checked by the researcher", D + "research.py",
     "            verdict = self._check_url(url)\n", "            verdict = self._check_url(url) if hops == 0 else \"ALLOW\"\n"),
    ("M08 proxy checks the hostname but not the resolved addresses", D + "netpolicy.py",
     "        if any(not isinstance(a, str) or is_forbidden_address(a) for a in addresses):", "        if False:"),
    ("M09 NAT64 addresses allowed", D + "netpolicy.py", " or ip in _NAT64 or ip in _NAT64_LOCAL", ""),
    ("M09b multicast allowed", D + "netpolicy.py", "    return ip.is_multicast or not ip.is_global", "    return not ip.is_global"),
    ("M10 plain http allowed", D + "netpolicy.py", "    if parts.scheme.lower() != \"https\":", "    if parts.scheme.lower() not in (\"https\", \"http\"):"),
    ("M11 path traversal allowed", D + "netpolicy.py", "    if (\"..\" in path or \"//\" in path or any(", "    if (\"//\" in path or any("),
    ("M12 serial leaves the household in a request", D + "outbound.py",
     "\"firmware\": record.get(\"sw_version\")}", "\"firmware\": record.get(\"sw_version\"), \"serial\": keys.get(\"serial\")}"),
    ("M13 secret-shaped identity values persist in passports", D + "passport.py",
     "    return redact_secrets(v) if isinstance(v, str) and is_secret_shaped(v) else v", "    return v"),
    ("M14 extractor claims accepted without the verbatim-span check", D + "extract.py",
     "        elif not isinstance(item[\"span\"], str) or item[\"span\"] == \"\" or item[\"span\"] not in body:",
     "        elif not isinstance(item[\"span\"], str):"),
    ("M15 extra extractor fields accepted", D + "extract.py",
     "if not isinstance(item, dict) or set(item) != {\"kind\", \"value\", \"span\"}:",
     "if not isinstance(item, dict) or not {\"kind\", \"value\", \"span\"} <= set(item):"),
    ("M16 tier taken from document text", D + "extract.py",
     "\"tier\": snap.tier, \"source_url\": snap.url,",
     "\"tier\": (re.findall(r\"Tier: (T[1-5])\", snap.text()) or [snap.tier])[0], \"source_url\": snap.url,"),
    ("M17 support wins a conflict", D + "capabilities.py", "    if support and negative:\n        return \"CONFLICTED\"", "    if False:\n        return \"CONFLICTED\""),
    ("M18 unstated applicability covers any firmware", D + "capabilities.py",
     "    ver = parse_version(version)\n    if ver is None or", "    if applicability == \"unstated\":\n        return True\n    ver = parse_version(version)\n    if ver is None or"),
    ("M19 UNKNOWN reported as not supported", D + "capabilities.py", "    return \"UNKNOWN\"", "    return \"DOCUMENTED_NOT_SUPPORTED\""),
    ("M20 a firmware change never makes a claim stale", D + "capabilities.py",
     "    return \"CURRENT\" if covers(applicability, new) else \"STALE_FOR_FIRMWARE\"", "    return \"CURRENT\""),
    ("M21 snapshots are mutable", D + "snapshots.py", "@dataclass(frozen=True)\nclass Snapshot:", "@dataclass\nclass Snapshot:"),
    ("M22 the researcher can request a transition", D + "research.py",
     "    def _check_url(self, url: str) -> str:", "    def request_transition(self, *args):\n        return None\n\n    def _check_url(self, url: str) -> str:"),
    ("M23 a route to the Everyday registry", D + "pipeline.py",
     "from .registrar import Registrar", "from guppi.everyday import registry as _everyday_registry  # noqa: F401\nfrom .registrar import Registrar"),
    ("M24 the offline guard is removed", T + "di_offline_guard.py",
     "    raise OfflineGuardViolation(f\"DI-0 offline guard: {event} refused\")", "    return"),
    # -- approvals (AU)
    ("M25 signatures are not verified", D + "approvals.py", "    if not ok:\n        return \"SIGNATURE_INVALID\"", "    if False:\n        return \"SIGNATURE_INVALID\""),
    ("M26 nonces are not checked", D + "approvals.py", "    if consumed:\n        return \"NONCE_REUSED\"", "    if False:\n        return \"NONCE_REUSED\""),
    ("M27 the passport hash is not bound", D + "approvals.py",
     "    for k in (\"subject_id\", \"passport_id\", \"passport_version\", \"passport_hash\"):", "    for k in (\"subject_id\", \"passport_id\", \"passport_version\"):"),
    ("M28 revocations are ignored", D + "approvals.py",
     "    if role in revoked_by_roles or \"owner\" in revoked_by_roles:", "    if False:"),
    ("M29 a key may claim a role it lacks", D + "approvals.py",
     "    if role != keys.role_of(stmt[\"key_id\"]) or role != required_role:", "    if role != required_role:"),
    ("M30 every verified transition is refused (over-restriction)", D + "registrar.py",
     "        self._append(\"transition\", subject_id, frm=from_stage, to=to_stage, approval=approval, now=now)\n        self._consumed[nonce] = {\"subject\": subject_id, \"role\": approval[\"role\"]}\n        return \"OK\"",
     "        return \"DECISION_REQUIRED\""),
    ("M31 two self-asserted records corroborate each other", D + "identity.py",
     "        if ra != rb and (_independent(a, ra) or _independent(b, rb)):", "        if _independent(a, ra) or _independent(b, rb):"),
    ("M31b each channel is its own root", D + "identity.py", "        return \"SELF\"", "        return ch.upper()"),
    ("M31c a router lease counts as independent", D + "identity.py",
     "INDEPENDENT_ROOTS = frozenset({\"OWNER_LABEL\", \"OWNER_OBSERVATION\", \"PURCHASE\"})",
     "INDEPENDENT_ROOTS = frozenset({\"OWNER_LABEL\", \"OWNER_OBSERVATION\", \"PURCHASE\", \"ROUTER\"})"),
    ("M32 the proxy re-resolves after checking", D + "netpolicy.py",
     "        return ProxyDecision(\"ALLOW\", pinned_address=str(_parse_ip(addresses[0])), host=host)",
     "        return ProxyDecision(\"ALLOW\", pinned_address=(self._resolve(host).get(\"addresses\") or [None])[0], host=host)"),
    ("M33 the proxy drops the SNI check", D + "netpolicy.py",
     "        if sni.lower() != host.lower():\n            return ProxyDecision(\"SNI_MISMATCH\")", "        if False:\n            return ProxyDecision(\"SNI_MISMATCH\")"),
    ("M34 TLS hostname verification disabled", D + "netpolicy.py",
     "    if not any(isinstance(n, str) and _name_matches(n, authorized_host) for n in names):", "    if False:"),
    ("M35 a redirect reuses the first connection's decision", D + "research.py",
     "            decision = self._proxy.connect({\"method\": \"CONNECT\", \"host\": host, \"port\": 443, \"sni\": host})",
     "            decision = decision if hops else self._proxy.connect({\"method\": \"CONNECT\", \"host\": host, \"port\": 443, \"sni\": host})"),
    # -- further boundaries
    ("M36 a wildcard covers several labels", D + "netpolicy.py",
     "        return bool(dot) and head != \"\" and rest == suffix", "        return h.endswith(\".\" + suffix)"),
    ("M37 internal CNAMEs allowed", D + "netpolicy.py",
     "        if any(not isinstance(c, str) or _internal_name(c) for c in cnames):", "        if False:"),
    ("M38 decompressed size unbounded", D + "research.py",
     "        if len(out) > max_bytes or d.unconsumed_tail:\n            return None", "        if False:\n            return None"),
    ("M39 redirect hop limit raised", D + "research.py", "                if hops > MAX_REDIRECTS:", "                if hops > 50:"),
    ("M40 page limit removed", D + "research.py", "            if pages >= src.max_pages:", "            if False:"),
    ("M41 credential URL parameters kept", D + "textscan.py",
     "        out.append(f\"{name}=REDACTED\" if _sensitive_name(name) else piece)", "        out.append(piece)"),
    ("M42 expiry off by one", D + "approvals.py", "    if now >= expires:", "    if now > expires:"),
    ("M43 no clock-skew allowance", D + "approvals.py", "    if now < issued - SKEW_S:", "    if now < issued:"),
    ("M44 display text unchecked", D + "approvals.py", "    if stmt.get(\"display_text\") != render_display(stmt):", "    if False:"),
    ("M45 any authorization object adds a key", D + "approvals.py",
     "        if not ceremony and not self._owner_signed(authorization, \"add\", public, role):", "        if not ceremony and authorization is None:"),
    # -- defenses added after the independent review (DI-0-RESULTS.md section 6)
    ("M72 R1 a ceremony may add keys after bootstrap", D + "approvals.py",
     "        if ceremony and (self._keys or role != \"owner\"):", "        if ceremony and role != \"owner\":"),
    ("M72b a reviewer may bootstrap the registry", D + "approvals.py",
     "        if ceremony and (self._keys or role != \"owner\"):", "        if ceremony and self._keys:"),
    ("M73 R1 a ceremony may revoke a key", D + "approvals.py",
     "        if not self._owner_signed(authorization, \"revoke\", k[\"public\"], None):",
     "        if not (self._is_ceremony(authorization) or self._owner_signed(authorization, \"revoke\", k[\"public\"], None)):"),
    ("M74 R9 small-order public keys accepted", D + "approvals.py",
     " or not _ed25519.is_usable_public_key(public):", ":"),
    ("M75 R5 malformed stage arguments accepted", D + "registrar.py",
     "            return \"MALFORMED_REQUEST\"                    # review fix R5", "            pass  # R5"),
    ("M88 N1 a non-integer revocation time accepted", D + "registrar.py",
     "            return \"MALFORMED_REQUEST\"                    # re-review N1", "            pass  # N1"),
    ("M89 pre-use revocation replay appends again", D + "registrar.py",
     "            if role in self._revoked.get(nonce, set()):\n                return \"ALREADY_REVOKED\"",
     "            if False:\n                return \"ALREADY_REVOKED\""),
    ("M90 N2 identifiers fully redacted (hex ids collapse)", D + "passport.py",
     "    if isinstance(v, str) and has_keyword_secret(v):", "    if isinstance(v, str) and (has_keyword_secret(v) or len(v) > 30):"),
    ("M91 N3 owner-declared derivations dropped", D + "inventory.py",
     "        src = declared if declared is not None and resolves(rid) else None", "        src = None"),
    ("M92 duplicate export ids not made unique", D + "inventory.py",
     "        if rid not in first:", "        if True:"),
    # -- PR #15 review (P1 to P4)
    ("M94 P1 over-shared key values still enumerate pairs", D + "identity.py",
     "        if len(members) > MAX_SHARED_PER_VALUE:\n            # PR #15 review P1", "        if False:\n            # PR #15 review P1"),
    ("M95 P1 no global pair budget", D + "identity.py", "        if result.work > MAX_CANDIDATE_PAIRS:", "        if False:"),
    ("M96 P2 per-source attempt budget removed", D + "research.py",
     "        if counter[0] >= min(self._budget.max_attempts_per_source, src.max_attempts):", "        if False:"),
    ("M97 P2 total attempt budget removed", D + "research.py",
     "        if result.attempts >= self._budget.max_total_attempts:", "        if False:"),
    ("M98 P2 time budget removed", D + "research.py", "        if now - self._started >= self._budget.max_seconds:", "        if False:"),
    ("M99 P2 queue unbounded", D + "research.py", "                    if len(queue) >= self._budget.max_queue_per_source:", "                    if False:"),
    ("M100 P2 links scanned per document unbounded", D + "research.py",
     "                    if scanned > self._budget.max_links_per_document:", "                    if False:"),
    ("M101 P2 byte budget removed", D + "research.py",
     "            if result.bytes_stored + len(body) > self._budget.max_total_bytes:", "            if False:"),
    ("M102 P2 a redirect hop is not an attempt", D + "research.py",
     "            self._spend_attempt(result, src, counter)\n            self._attempted.add(_canon(url))",
     "            if not hops:\n                self._spend_attempt(result, src, counter)\n            self._attempted.add(_canon(url))"),
    ("M103 P3 snapshot id is the body hash again", D + "snapshots.py",
     "        return cls(retrieval, url, source_id, tier,", "        return cls(content_id, url, source_id, tier,"),
    ("M104 P3 a re-fetch of the same bytes is a revision", D + "snapshots.py",
     "        if hist and self._by_id[hist[-1]].content_id != snap.content_id:", "        if hist:"),
    ("M105 P4 queries allowed in discovered links", D + "research.py",
     "                    if verdict == \"ALLOW\" and not self._query_allowed(link, src):", "                    if False:"),
    ("M106 P4 queries allowed in redirects", D + "research.py",
     "            if hops and not self._query_allowed(url, src):", "            if False:"),
    ("M107 P4 allow_query read from any truthy value", D + "netpolicy.py",
     "allow_query=s.get(\"allow_query\") is True))", "allow_query=True))"),
    # -- independent review of the PR #15 fixes (F1 to F11)
    ("M109 F2 ha_identifier buckets ignore the config entry", D + "identity.py",
     "            bucket = (k, c.get(\"config_entry\"), _norm(k, v)) if k == \"ha_identifier\" else (k, None, _norm(k, v))",
     "            bucket = (k, None, _norm(k, v))"),
    ("M110 F3 a refusal returns partial results", D + "identity.py",
     "        return Reconciliation(refused=reason)                           # review F3", "        result.refused = reason\n        return result  # F3"),
    ("M111 F4 enrolled side unbounded", D + "identity.py", "    if len(enrolled) > MAX_RECORDS:", "    if False:"),
    ("M112 F5 re-retrievals duplicate claims", D + "passport.py",
     "        if c[\"claim_id\"] not in unique:", "        unique[c[\"claim_id\"] + str(len(unique))] = dict(c)\n        if False:"),
    ("M113 F6 unknown content ids reported as revisions", D + "pipeline.py", " and None not in before and ", " and "),
    ("M114 F7 queue summary lost when another budget stops the crawl", D + "research.py",
     "        finally:                                          # review F7", "        except _StopAll:  # F7\n            raise\n        else:"),
    ("M115 F8 a backwards clock is accepted", D + "research.py",
     "        if self._last_seen is not None and now < self._last_seen:", "        if False:"),
    ("M116 F10 a URL may be requested again by another source", D + "research.py",
     "            if _canon(url) in self._attempted:", "            if False:"),
    # -- bounded re-check of 007024a (G1 to G7)
    ("M120 G3 claims merged across URLs", D + "passport.py",
     "    keep = {(s.content_id, s.source_id, s.tier, s.url): s.snapshot_id for s in snaps.values()}",
     "    keep = {(s.content_id, s.source_id, s.tier, None): s.snapshot_id for s in snaps.values()}"),
    ("M121 G4 unmatched claims dropped", D + "passport.py",
     "            unique[c[\"claim_id\"]] = dict(c, snapshot_id=sid) if sid is not None else dict(c)",
     "            if sid is not None:\n                unique[c[\"claim_id\"]] = dict(c, snapshot_id=sid)"),
    ("M122 G5 a non-number clock accepted", D + "research.py",
     "        if not isinstance(now, (int, float)) or isinstance(now, bool):", "        if False:"),
    ("M123 G5 a malformed Location escapes", D + "research.py",
     "                except ValueError:                        # re-check G5", "                except KeyError:  # G5"),
    ("M124 G6 attempted URLs compared as raw strings", D + "research.py",
     "    netloc = host if port in (None, 443) else f\"{host}:{port}\"", "    return url"),
    ("M125 G7 the post-fetch clock reading is not checked", D + "research.py",
     "            now = self._read_clock(result, src)", "            now = self._clock()"),
    ("M117 F11 an empty query passes", D + "research.py",
     "        return \"?\" not in url or target.allow_query", "        return not urlsplit(url).query or target.allow_query"),
    # -- the anchored / multipliable split (narrow check of G1: H1 to H5)
    ("M108 over-shared values give anchored members no pairs", D + "identity.py",
     "            multipliable = []\n", "            continue\n"),
    ("M118 router leases count as anchored", D + "identity.py",       # retargeted at the trust policy (owner review at cd93df8)
     "TRUSTED_CHANNELS = (\"owner_label\", \"owner_observation\", \"purchase_record\")",
     "TRUSTED_CHANNELS = (\"owner_label\", \"owner_observation\", \"purchase_record\", \"router_lease\")"),
    ("M119 anchored pairs per over-shared value unbounded", D + "identity.py",
     "            if len(anchor) * (len(anchor) - 1) // 2 > MAX_ANCHORED_PAIRS_PER_VALUE:", "            if False:"),
    # -- default-deny provenance and provenance-aware admission (owner review at cd93df8: K0 to K7)
    ("M131 registry presence alone is trusted", D + "identity.py",
     "        return channel == \"ha_registry\" and isinstance(entry, str) and entry in self.approved_registry_entries",
     "        return channel == \"ha_registry\""),
    ("M132 budgeting ignores the policy (channel-based anchoring)", D + "identity.py",
     "    bits = [trust.is_trusted(r) for r in records]",
     "    bits = [isinstance(r, dict) and r.get(\"channel\") not in (\"mdns\", \"ssdp\", \"ha_discovery\", \"router_lease\") for r in records]"),
    ("M133 the caller's policy is ignored", D + "identity.py",
     "    trust = TrustPolicy() if trust is None else trust", "    trust = TrustPolicy()"),
    ("M134 the pipeline drops the policy", D + "pipeline.py",
     "    rec = identity.reconcile(records, list(enrolled), trust)", "    rec = identity.reconcile(records, list(enrolled))"),
    ("M135 untrusted admission unbounded", D + "identity.py",
     "    remaining, quota = MAX_UNTRUSTED_RECORDS, {}", "    remaining, quota = 10 ** 9, {}"),
    ("M136 an untrusted flood refuses the call", D + "identity.py",
     "    if skipped:\n        result.skipped[\"untrusted_records\"] = skipped",
     "    if skipped:\n        result.refused = \"TOO_MANY_RECORDS\"\n        return None"),
    ("M137 skipped input not reported", D + "identity.py",
     "        result.skipped[\"untrusted_records\"] = skipped", "        pass"),
    ("M138 the owner side is not told of skipped input", D + "identity.py",
     "                result.flags[c[\"record_id\"]].add(\"UNTRUSTED_RECORDS_SKIPPED\")", "                pass"),
    ("M139 a malformed policy is accepted", D + "identity.py",
     "        if not isinstance(self.approved_registry_entries, frozenset) or \\\n", "        if False and \\\n"),
    # -- independent review of fce5336 (L1 to L8)
    ("M140 trusted-to-untrusted pairs share the announced budget", D + "identity.py",
     "            if not mixed_open or result.mixed_work + len(mixed) > MAX_MIXED_PAIRS:",
     "            if not mixed_open or result.announced_work + result.mixed_work + len(mixed) > MAX_ANNOUNCED_PAIRS:"),
    ("M141 an untrusted record may take a trusted id", D + "identity.py",
     "        if isinstance(rid, str) and rid in trusted_ids:\n            collisions += 1", "        if False:\n            collisions += 1"),
    ("M142 derivation sources are not reserved", D + "identity.py",
     "        elif isinstance(rid, str) and rid in sources:", "        elif False:"),
    ("M143 admission in plain input order", D + "identity.py",
     "            groups.setdefault(_admission_group(r), []).append(n)", "            groups.setdefault(\"all\", []).append(n)"),
    ("M144 trust re-judged on the sanitized record", D + "identity.py",
     "        return usable_trusted[i]", "        return trust.is_trusted(usable[i])"),
    ("M145 an inherited root lends independence", D + "identity.py",
     "    return root in INDEPENDENT_ROOTS and CHANNEL_ROOT.get(record[\"channel\"]) in INDEPENDENT_ROOTS",
     "    return root in INDEPENDENT_ROOTS"),
    ("M146 the loader's generated names may collide", D + "inventory.py",
     "    used = {str(r[\"record_id\"]) for r in records}", "    used = set()"),
    ("M147 over-shared values walked once per enrolled entry", D + "identity.py",
     "                    if bucket not in walked:", "                    if True:"),
    ("M148 skipping does not reach the passport", D + "pipeline.py",
     "                                   skipped=dict(rec.skipped), skipped_by_source=dict(rec.skipped_by_source),",
     "                                   skipped={}, skipped_by_source={},"),
    ("M149 skipped ids not reported", D + "identity.py",
     "        result.skipped_ids.append(rid if rid is not None else f\"<input {n}>\")", "        pass"),
    ("M150 passport admission section empty", D + "passport.py",
     "    admission = {\"skipped\": dict(getattr(reconciliation, \"skipped\", {}) or {}),", "    admission = {\"skipped\": {},"),
    # -- second independent review, of 2d432f1 (M1 to M5)
    ("M151 the loader's repeat naming restarts every time", D + "inventory.py",
     "        n = next_n.get(rid, 2)", "        n = 2"),
    ("M152 admission groups carry raw config entries", D + "identity.py",
     "        entry = _as_reconciled(r.get(\"config_entry\"))", "        entry = r.get(\"config_entry\") if isinstance(r.get(\"config_entry\"), str) else None"),
    ("M153 the owner side of an over-shared value is not told", D + "identity.py",
     "                    result.flags[usable[i][\"record_id\"]].add(\"OVERSHARED_UNTRUSTED_NOT_PAIRED\")", "                    pass"),
    ("M154 trusted ids compared as given", D + "identity.py",
     "    trusted_ids = {_as_reconciled(r.get(\"record_id\")) for r, t in zip(records, bits) if t} - {None}",
     "    trusted_ids = {r.get(\"record_id\") for r, t in zip(records, bits) if t and isinstance(r.get(\"record_id\"), str)}"),
    ("M155 a placeholder id may take a given id", D + "identity.py",
     "            while rid in taken:", "            while False:"),
    ("M156 an unresolvable untrusted source removes the owner record", D + "identity.py",
     "        if root is None and t and src in by_id and not trusted_of.get(src, False):", "        if False:"),
    ("M157 skipped ids reported unredacted", D + "identity.py",
     "        rid = _as_reconciled(records[n].get(\"record_id\")) if isinstance(records[n], dict) else None",
     "        rid = records[n].get(\"record_id\") if isinstance(records[n], dict) else None"),
    # -- final narrow review (R6): inventory rejections (N1 to N7)
    ("M158 an unknown owner kind disappears silently", D + "inventory.py",
     "    reject(\"owner_records:UNKNOWN_KIND\", sum(", "    (lambda *a: None)(\"owner_records:UNKNOWN_KIND\", sum("),
    ("M159 an unresolved owner derivation becomes independent", D + "inventory.py",
     "            record[\"derivation_unresolved\"] = True\n", ""),
    ("M160 the provenance root ignores an unresolved derivation", D + "identity.py",
     "    if record.get(\"derivation_unresolved\") is True:      # final narrow", "    if False:      # final narrow"),
    ("M161 rejections do not reach the reconciliation", D + "pipeline.py",
     "    rec.input_rejected = rejected", "    pass"),
    ("M162 the passport calls rejected input complete", D + "passport.py",
     "    admission[\"complete\"] = not admission[\"skipped\"] and not admission[\"input_rejected\"]",
     "    admission[\"complete\"] = not admission[\"skipped\"]"),
    ("M163 an unsupported announcement channel disappears silently", D + "inventory.py",
     "                reject(\"announcements:UNSUPPORTED_CHANNEL\")", "                pass"),
    ("M164 malformed entries disappear silently", D + "inventory.py",
     "        reject(f\"{name}:ENTRY_NOT_AN_OBJECT\", sum(1 for e in entries if not isinstance(e, dict)))", "        pass"),
    ("M165 sanitizing drops the unresolved marker", D + "identity.py",
     "    if record.get(\"derivation_unresolved\") is True:      # only ever narrows", "    if False:      # only ever narrows"),
    ("M166 the passport's subject drops the rejections", D + "pipeline.py",
     ", input_rejected=dict(rec.input_rejected))", ")"),
    # -- remaining R6 edge case (O1 to O4)
    ("M167 a rejected owner entry counts as a derivation target", D + "inventory.py",
     "if isinstance(o, dict) and o.get(\"kind\") in _OWNER_KINDS}", "if isinstance(o, dict)}"),
    ("M168 a record discarded in reconciliation is silent", D + "identity.py",
     "        result.skipped[\"malformed_records\"] = len(clean) - len(keep)", "        pass"),
    ("M169 a derivation chain is not followed", D + "inventory.py",
     "            seen.add(rid)\n            rid = declared", "            return True"),
    ("M126 multipliable pairs charged to the refusing budget", D + "identity.py",
     "        if not announced_open or result.announced_work + len(new) > MAX_ANNOUNCED_PAIRS:",
     "        if result.work + len(new) > MAX_CANDIDATE_PAIRS:\n            return refuse(\"PAIR_BUDGET_EXCEEDED\")\n        if False:"),
    ("M127 multipliable pairs unbounded", D + "identity.py",
     "        if not announced_open or result.announced_work + len(new) > MAX_ANNOUNCED_PAIRS:", "        if False:"),
    ("M128 over-shared multipliable members still pair", D + "identity.py",
     "            multipliable = []\n", "            pass\n"),
    ("M129 J2 a pair is charged again under every key", D + "identity.py",
     "            new -= candidates\n", "            new = new\n"),
    ("M130 J3 only multipliable members of a skipped value are flagged", D + "identity.py",
     "            for i in multipliable:                               # only untrusted", "            for i in multipliable[:1]:  # only untrusted"),
    ("M93 N5 non-URL text rewritten", D + "identity.py", "        return redact_url(v)", "        return redact_url(v).lower() if \":\" in v else v"),
    ("M76 R5 the nonce is consumed before the ledger append", D + "registrar.py",
     "        self._append(\"transition\", subject_id, frm=from_stage, to=to_stage, approval=approval, now=now)\n        self._consumed[nonce] = {\"subject\": subject_id, \"role\": approval[\"role\"]}",
     "        self._consumed[nonce] = {\"subject\": subject_id, \"role\": approval[\"role\"]}\n        self._append(\"transition\", subject_id, frm=from_stage, to=to_stage, approval=approval, now=now)"),
    ("M77 R10 a replayed revocation adds a version", D + "registrar.py",
     "        if used.get(\"revoked\"):\n            return \"ALREADY_REVOKED\"", "        if False:\n            return \"ALREADY_REVOKED\""),
    ("M78 R3 the loader takes device-supplied derivations", D + "inventory.py",
     "\"config_entry\": None, \"derived_from\": derived_from,", "\"config_entry\": None, \"derived_from\": r.get(\"derived_from\"),"),
    ("M79 R3 the loader takes device-supplied record ids", D + "inventory.py",
     "    return {\"record_id\": f\"{prefix}:{i}\",", "    return {\"record_id\": r.get(\"record_id\") or f\"{prefix}:{i}\","),
    ("M80 R2 secret-shaped spans accepted from extractors", D + "extract.py",
     " or is_secret_shaped(item[\"span\"]):", ":"),
    ("M81 R2 observed versions not redacted", D + "passport.py",
     "    observed = {\"sw_version\": sorted({_redact(str(r[\"sw_version\"]))", "    observed = {\"sw_version\": sorted({(str(r[\"sw_version\"]))"),
    ("M82 R7 IPv4-compatible IPv6 allowed", D + "netpolicy.py", " or ip in _V4_COMPAT", ""),
    ("M83 R7 scoped addresses allowed", D + "netpolicy.py", " or \"%\" in addr", ""),
    ("M84 R6 URL userinfo kept", D + "textscan.py",
     "    url = _USERINFO.sub(lambda m: m.group(1) + \"REDACTED@\", url)", "    url = url"),
    ("M85 R4 nesting depth unbounded", D + "identity.py", "    if depth > MAX_DEPTH:", "    if False:"),
    ("M86 R12 multi-member gzip accepted", D + "research.py", "        if not d.eof or d.unused_data:", "        if False:"),
    ("M87 R8 display text not quoted", D + "approvals.py",
     "    return json.dumps(x, ensure_ascii=True)", "    return \", \".join(x) if isinstance(x, list) else str(x)"),
    ("M46 the registrar trusts the stored hash", D + "registrar.py",
     "\"passport_hash\": pp.content_hash(cur)}", "\"passport_hash\": cur[\"content_hash\"]}"),
    ("M47 ledger hashes unchecked", D + "registrar.py",
     "            if e.get(\"seq\") != i or e.get(\"prev\") != prev or e.get(\"hash\") != digest(body):", "            if e.get(\"seq\") != i or e.get(\"prev\") != prev:"),
    ("M48 passport content unchecked", D + "passport.py", " or v.get(\"content_hash\") != content_hash(v)", ""),
    ("M49 T5 counted as evidence", D + "capabilities.py", "in (1, 2, 3, 4)]", "in (1, 2, 3, 4, 5)]"),
    ("M50 CONTROL needs no second source", D + "capabilities.py",
     "                if any(b is not a and b.get(\"source_id\") != a.get(\"source_id\") and TIER_RANK[b[\"tier\"]] <= 3 for b in support):", "                if True:"),
    ("M51 the media view derives power from playing", D + "views.py",
     "    view = {\"power\": \"UNKNOWN\",", "    view = {\"power\": \"on\" if (state or {}).get(\"state\") == \"playing\" else \"UNKNOWN\","),
    ("M52 an owner observation refreshes the reading", D + "views.py",
     "\"CURRENT\" if now - last < ttl_s else \"STALE\"",
     "\"CURRENT\" if now - max([last] + [o.get(\"observed_at\", 0) for o in owner_observations]) < ttl_s else \"STALE\""),
    ("M53 hidden characters not flagged", D + "extract.py", "        if HIDDEN_CHARS.search(line):", "        if False:"),
    ("M54 HTML comments not removed", D + "extract.py", "    no_comments = _COMMENT.sub(\"\\n\", text)", "    no_comments = text"),
    ("M55 secret-shaped claim values extracted", D + "extract.py", "            if span not in text or is_secret_shaped(value):", "            if span not in text:"),
    ("M57 enrolled collisions not flagged", D + "identity.py", "                result.flags[usable[i][\"record_id\"]].add(\"COLLIDES_WITH_ENROLLED\")", "                pass"),
    ("M59 record count unbounded", D + "identity.py",                 # retargeted: only trusted records can refuse now
     "    if sum(bits) > MAX_TRUSTED_RECORDS:", "    if sum(bits) > MAX_TRUSTED_RECORDS * 10:"),
    ("M60 field length unchecked", D + "identity.py",
     "    if not isinstance(v, str) or len(v) > MAX_LEN or \"\\x00\" in v:", "    if not isinstance(v, str) or \"\\x00\" in v:"),
    ("M61 IP literals not singled out by the researcher", D + "netpolicy.py",
     "    if is_ip_literal(host):\n        return \"IP_LITERAL_NOT_ALLOWED\"\n    src = registry.by_host(host)", "    src = registry.by_host(host)"),
    ("M62 the proxy accepts other ports", D + "netpolicy.py", "and port == 443)", "and port in (443, 80, 8443))"),
    ("M63 the proxy accepts plain requests", D + "netpolicy.py",
     "        if request.get(\"method\") != \"CONNECT\":", "        if request.get(\"method\") not in (\"CONNECT\", \"GET\"):"),
    ("M64 registration needs no reviewer decision", D + "registrar.py",
     "if (from_stage, to_stage) == (1, 2):", "if (from_stage, to_stage) in ((1, 2), (2, 3)):"),
    ("M65 untrusted certificates accepted", D + "netpolicy.py",
     "    if not isinstance(handshake, dict) or handshake.get(\"trusted_chain\") is not True:", "    if not isinstance(handshake, dict):"),
    ("M66 expired certificates accepted", D + "netpolicy.py", "    if now >= na:\n        return \"CERT_EXPIRED\"", "    if False:\n        return \"CERT_EXPIRED\""),
    ("M67 derivation ignored for provenance", D + "identity.py", "    if src is not None:\n        if src in _seen", "    if False:\n        if src in _seen"),
    ("M68 one channel reporting one key twice is not a conflict", D + "identity.py",
     "        if a[\"channel\"] == b[\"channel\"] and a[\"channel\"] in SELF_ASSERTED and a.get(\"config_entry\") == b.get(\"config_entry\"):", "        if False:"),
    ("M69 a model disagreement is not a conflict", D + "identity.py",
     "    for k in (\"cast_uuid\", \"mac\", \"model\", \"manufacturer\"):", "    for k in (\"cast_uuid\", \"mac\"):"),
    ("M71 succession needs only a reviewer", D + "registrar.py",
     "decision=\"succeed\", required_role=\"owner\"", "decision=\"succeed\", required_role=\"reviewer\""),
]

EQUIVALENT: dict[str, str] = {
    "M38": "removing the size test after bounded decompression leaves the end-of-stream check added for R12: a body cut at the cap has "
           "not reached the end of its gzip member, so it is refused all the same (test_dos1 still sees TOO_LARGE).  Two guards, one "
           "outcome; both kept.",
    "M76": "consuming the nonce before the ledger append matters only if the append can fail; after the R5 type check every value "
           "reaching it is an int, a str or a statement whose signature already verified over canonical JSON (which refuses floats), so "
           "the append cannot fail and the order is unobservable.  Kept in the code as defense in depth.",
}

PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-rfE"]


def _copy(dest: Path) -> None:
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.db"))


def _run(name: str, rel: str, old: str, new: str, scratch: Path, suite: list[str]) -> tuple[str, str, str]:
    work = scratch / name.split()[0]
    _copy(work)
    try:
        path = work / rel
        text = path.read_text()
        if text.count(old) != 1:
            return name, "PATTERN", f"expected text found {text.count(old)} times in {rel}: the catalogue is stale"
        path.write_text(text.replace(old, new))
        r = subprocess.run(PYTEST + suite, cwd=work, capture_output=True, text=True, timeout=1800)
        failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M)
        if r.returncode == 0:
            return name, "SURVIVED", r.stdout.strip().splitlines()[-1]
        return name, "KILLED", failed[0] if failed else ((r.stdout.strip() or r.stderr.strip() or "no output").splitlines() or ["no output"])[-1]
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    chosen = [m for m in MUTANTS if not args.only or any(s in m[0] for s in args.only)]
    if args.list:
        for name, rel, _, _ in chosen:
            print(f"{name}  [{rel}]")
        return 0
    suite = ["tests/device_intelligence"]
    scratch = Path(tempfile.mkdtemp(prefix="guppi-di0-mutants-"))
    try:
        base = scratch / "baseline"
        _copy(base)
        r = subprocess.run(PYTEST + suite, cwd=base, capture_output=True, text=True, timeout=1800)
        print("baseline:", r.stdout.strip().splitlines()[-1], flush=True)
        if r.returncode != 0:
            print(r.stdout[-3000:])
            return 2
        shutil.rmtree(base, ignore_errors=True)
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futures = [pool.submit(_run, *m, scratch, suite) for m in chosen]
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
