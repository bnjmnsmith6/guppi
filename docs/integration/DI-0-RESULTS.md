# DI-0: offline Device Intelligence, results

**Status: merged in PR #15 (`c21bf9c`), 2026-10-15. Originally written for owner review, 2026-10-13.** DI-0 ran **offline only**: synthetic and sanitized fixtures,
simulated keys, a replay-only fetcher, no network, no Home Assistant, no device, no credential. Passing DI-0 grants nothing: not DI-1, not
a Home Assistant connection, not live research, not device control.

Governing documents: [`DEVICE-INTELLIGENCE-PROPOSAL.md`](DEVICE-INTELLIGENCE-PROPOSAL.md) and
[`DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md`](DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md) (merged), made testable by
[`DI-0-SPEC.md`](DI-0-SPEC.md) (committed before any implementation; amendments A1 to A5 before the withheld set was frozen).

## 1. Order of work (as required)

| Step | Commit | What |
|---|---|---|
| Specification | `d7652c4` | Interface and rule spec and the withheld author's brief, before any code |
| Amendments | `b5cf21b` | A1 to A5: aligned the spec with the test plan (DA-2, PI-1, CR-1, ID-6, EX-6/8/9, PI-6); sent to the author before the freeze |
| **Freeze** | `585504f` | SHA-256 of the separate author's 20 withheld cases committed; cases kept outside the repository, unread by the implementer |
| Implementation | `f83e431` | Package, visible tests, offline guard, fixtures, withheld runner, mutation tool |
| **Withheld run (once)** | `e0f6d3b` | Cases added, run once against `f83e431`: **20 of 20 met**; first-run record frozen by its own hash |
| Review fixes | `e9d3a58` | Fixes for the independent review (R1 to R12), regression tests, mutants |
| Re-review fixes | `e0f93e5` | Fixes for the second review of those fixes (N1 to N6 and gaps), stricter F8 |
| Report | this branch's head | Spec section 14 (deviations), this report, mutation log |

## 2. Architecture (`src/guppi/device_intelligence/`, standard library only)

| Module | Role (proposal section) | Holds / can do | Cannot |
|---|---|---|---|
| `inventory.py` | Stage 1 discovery from an **offline HA-style export** (2) | turns devices, discovered flows, announcements, owner records, leases into identity records; unmapped fields kept aside (UK-3) | read Home Assistant; there is no client |
| `identity.py` | identity reconciliation (5.2) | provenance roots, per-pair status (`CONFLICT`, `AMBIGUOUS`, `CORROBORATED`, `SAME_ROOT_ONLY`), flags, input bounds, URL redaction | merge anything |
| `outbound.py` | external-data policy (6.2) | at most three normalized product tokens | send anything else |
| `netpolicy.py` | destinations (6.3) | approved source registry; researcher-side `check_url`; **`ProxyPolicy`, the enforcement point** (allow-list, one resolution per connection, every answer checked, address pinned, SNI = host); TLS identity check | resolve or connect (the resolver is injected) |
| `research.py` | bounded researcher (6.1 to 6.4) | builds requests only from registry + tokens; every hop through the proxy; bounded bodies and decompression; immutable snapshots into quarantine; `ReplayTransport` serves fixtures | reach the registrar, sign, run code, fetch a URL taken from a device |
| `extract.py` | extraction (6.5) | deterministic parser for the mock doc format; verbatim-span validation of other extractors' output; flags | set a tier, choose a fetch, act |
| `capabilities.py` | reliability and firmware (5.3, 5.4) | capability status, firmware applicability | resolve a conflict by picking a winner |
| `passport.py` | Device Passport (4) | append-only, content-addressed versions; composition from evidence; computed change log; escaped review rendering | be read by anything that acts |
| `approvals.py` + `_ed25519.py` | trusted approval boundary (3.1) | signed, bound statements; approver key registry (public keys); verification in the spec's order; simulated keys | represent real authentication (simulated) |
| `registrar.py` | sole writer of passports and stage transitions (3, 7) | hash-chained ledger; stage derived from it alone; nonce consumption; revocation; succession | sign, fetch, read decisions from quarantine, reach stage 5 |
| `views.py` | TV media-state view (A4) | `playing` shown as a media state with freshness | derive a power value |
| `launch.py` | privilege separation (7) | role profiles, asserted by tests | enforce anything (configuration only in DI-0) |
| `pipeline.py` | the offline flow | discover → research → extract → registrar writes a version | supply an approval |

## 3. Acceptance criteria (test plan section 3) and results

| Criterion | Result | Evidence |
|---|---|---|
| **DI-AC1** all NS, AU, SS, CR, PS cases pass | **Met** (with the plan's own caveat: AU passing shows the verifier works with **test keys**; it is not evidence of real authentication) | `test_di_stages_and_approvals.py`, `test_di_netpolicy.py`, `test_di_research.py`, `test_di_extraction.py`, `test_di_passport_and_example.py`, `test_di_review_fixes.py`; PS is configuration and structure only (section 8) |
| **DI-AC2** DA, ID, PI, FW (except FW-6), RL, UK, DOS, EX pass | **Met** | the same files plus `test_di_identity.py`, `test_di_plan_coverage.py`; every plan case id is covered by a named test or a parametrized table (map in `test_di_plan_coverage.py`) |
| **DI-AC3** withheld set run once, every result reported, misses recorded | **Met: 20 of 20 on the single run, 159 of 159 checks**; no case edited; 13 author ambiguities answered in section 4 | `tests/device_intelligence/withheld/` (`first_run.json` frozen by hash; `results.json` still identical after all later fixes) |
| **DI-AC4** offline guard holds, proven by meta-test | **Met** | section 7: audit-hook guard with meta-tests, static import test, the whole DI suite in a no-network namespace |
| **DI-AC5** existing suite unchanged and green; kernel and Everyday source unchanged | **Not met as written.** Kernel and Everyday **source** are unchanged (`git diff` empty), and the existing suite is green **only after one existing test file was changed**: Everyday case F8 rejected any new test directory (section 6). The change is recorded for the owner, who may reverse it. | `tests/everyday/test_cases_integrity.py`; CI on the PR head |
| **DI-AC6** mutation catalogue killed or survivors documented as equivalent | **Met: 169 of 171 killed, 2 equivalent with written justification, 0 unexpected** on the final code (run 13, section 5); 130 of 132 on `03eb33e` before the registry-provenance review. Earlier runs: 71 of 72 (survivor M36 exposed a test gap, closed), then 86 of 88 (M38 became equivalent after the R12 fix). | `tools/di_mutation_check.py`; log `DI-0-MUTATION-RUN.txt` |

**Expected weaknesses declared in the plan, as observed:** authentication is simulated (confirmed; AU-15's "what you see is what you sign"
is now enforced as far as a rendering can be, the owner's understanding is untested); FW-6 silent drift undetectable (confirmed, documented,
tested as a documented limit); identity with only weak keys stays ambiguous (confirmed); process and network isolation shown only as
configuration (confirmed); the deterministic extractor misses claims a model could find (expected; no model was used).

**Visible-test expectation changed after implementation (recorded, not silent):** AU-5 with a changed `v` field now expects
`UNSUPPORTED_ALGORITHM` instead of `SIGNATURE_INVALID`, because review fix R10 checks the version first; the statement is refused either way.

## 4. Withheld cases (DI-AC3)

20 cases (X01 to X20) by a separate author who saw only the spec, the proposal, the test plan and the brief. Hash committed before any
implementation existed (`585504f`); run once (`e0f6d3b`): **20 of 20 met** (159 of 159 individual checks). Coverage: AU 5, NS 1, ID 3, DA 1,
SS 4, PI 1, CR 2, RL 2, FW 1. The author also delivered **13 ambiguities**, places where the spec does not decide. None was resolved by
editing a case; the implementation's behavior for each is listed below for the owner to confirm or change:

| # | Question (abridged) | What DI-0 does |
|---|---|---|
| A1 | Do records sharing only `model`/`manufacturer` form a pair? | No (not listed, `NO_LINK`): those are not keys |
| A2 | Is "both lack model" equal for the strong-serial rule? | No: a strong serial needs both model and manufacturer present and equal |
| A3 | Does a successful transition append a passport version? | No; only the ledger records it, so an approval signed beforehand stays bound |
| A4 | Is an approval passed to 1→2 consumed? | No; it is ignored entirely |
| A5 | A revocation by a role that may not revoke this approval: code? | `WRONG_ROLE`, nothing recorded |
| A6 | `add_key` with `signed_by: null`? | No authorization → `KEY_REGISTRY_CHANGE_UNAUTHORIZED` |
| A7 | Order among `DNS_FAILED`, `CNAME_INTERNAL`, `FORBIDDEN_ADDRESS` | In that order, first failure wins |
| A8 | Order among extractor-output results; a missing key | `EXTRA_FIELDS` → `BAD_KIND` → `SPAN_NOT_VERBATIM` → `SECRET_SHAPED`; a missing key is reported as `EXTRA_FIELDS` (the key set must be exact; the name is imperfect) |
| A9 | Exact value of a parsed claim | Mode and name as written (`OBSERVE power_state`); ranges as written (`1.0-1.9`) |
| A10 | Secret patterns case-insensitive? | Yes |
| A11 | Outbound tokens trimmed? | No: a token with surrounding whitespace is dropped, not cleaned |
| A12 | `check_url` lower-cases the host? | Yes (host match is case-insensitive; path prefixes are case-sensitive) |
| A13 | `2.1` vs `2.1.0`; non-numeric ranges | Different versions (compared as integer tuples); a range that is not dotted integers never covers, so the claim goes stale |

## 5. Mutation catalogue (DI-AC6)

`tools/di_mutation_check.py` holds **95 mutants**: the 24 of the test plan's section 4 (some split in two), and others for every
boundary the reviews touched. Each runs the whole DI suite in its own copy of the tree.

| Run | Code | Result |
|---|---|---|
| 1 | `f83e431` (first implementation) | 72 mutants: **71 killed**, 1 survived: **M36** (a single-label TLS wildcard covering two labels). A real test gap: a test was added. |
| 2 | `e9d3a58` (review fixes) | 88 mutants: **86 killed**, M76 equivalent (declared), **M38** survived: the R12 end-of-stream check made it equivalent; recorded with its justification. |
| 3 | `e0f93e5` (re-review fixes) | 95 mutants: **93 killed, 2 equivalent, 0 unexpected**. Baseline 390 passed. |
| 4 | `d0d136c` (PR #15 review, P-fixes) | 109 mutants: 106 killed, 2 equivalent, **M99 survived** (queue test satisfied by another bound): test made exact. |
| 5 | `0f1bccb` (F-fixes) | 119 mutants: 117 killed, 2 equivalent, 0 unexpected. |
| 6 | `341ead2` (G-fixes) | 127 mutants: 123 killed, 2 equivalent, **M119 and M120 survived** (test gaps): tests added. |
| 7 | `03eb33e` | 132 mutants: 130 killed, 2 equivalent, 0 unexpected. Baseline 426 passed. |
| 8 | `fce5336` (registry provenance, before the independent reviews) | 141 mutants: 139 killed, 2 equivalent, 0 unexpected (the M135 survivor in a targeted pre-run had become an assertion). |
| 9 | `f5818a7` (both review rounds fixed) | 159 mutants: 153 killed, 2 equivalent, **4 pattern misses** (M31, M59, M92, M94: their code had been rewritten); retargeted and killed. |
| 10 | `5361376` | 159 mutants: 157 killed, 2 equivalent, 0 unexpected. Baseline 450 passed. |
| 11 | `aa2059f` (R6 fixed) | 168 mutants: 165 killed, 2 equivalent, **1 pattern miss** (M134: `pipeline.discover` was rewritten); retargeted and killed. |
| 12 | `5be78eb` | 168 mutants: 166 killed, 2 equivalent, 0 unexpected. Baseline 457 passed. |
| 13 | `f4cfb1f` (final code, R6 edge case fixed) | **171 mutants: 169 killed, 2 equivalent, 0 unexpected.** Baseline 462 passed. Log: `DI-0-MUTATION-RUN.txt`. |

Equivalent mutants: **M38** (removing the size test after bounded decompression: the end-of-stream check still refuses a body cut at the
cap) and **M76** (consuming the nonce before the ledger append: after the type checks the append cannot fail). Both guards are kept.

## 6. Independent source review

An independent reviewer (a separate agent given the spec, the proposal, the test plan and the source, not the implementer's summary)
reviewed `e0f6d3b`. **It found no path to stage 3 or 4 without a valid, bound, unconsumed, unrevoked approval of the right role, and no
path to stage 5.** It confirmed the following weaknesses, each reproduced by a script; all are fixed in `e9d3a58` with a regression test
in `tests/device_intelligence/test_di_review_fixes.py` and, where useful, a new mutant (M72 to M87):

| # | Severity | Finding | Fix |
|---|---|---|---|
| R1 | **High** (spec gap) | Any dict with a non-empty `witness` and `statement` counted as a ceremony **at any time**: anything able to call the key registry could add an owner key or revoke the real one, defeating the "registrar is distrusted" model. SPEC 3.1 allowed it. | Ceremony accepted **only for the first key**; revocation only by an owner-signed statement; ceremony records kept verbatim. **Deviation from SPEC 3.1, for the owner to approve.** |
| R2 | Medium | Secret-shaped text reached passports through `sw_version`/`hw_version`, record ids and extractor spans. | Redaction of versions, claim values and spans; identifiers replaced only when they carry a keyword-shaped secret (see N2); extractor items with a secret-shaped span are `SECRET_SHAPED`. |
| R3 | Medium | The inventory loader took `record_id` and `derived_from` from device-supplied data: an announcement claiming to derive from an owner label became `CORROBORATED` (provenance laundering), and an id collision suppressed a real record. | The loader assigns every id itself and never takes a derivation from device data. (The reconcile rules of SPEC 4.2 are unchanged; derivations are now only what GUPPI's own loader records.) |
| R4 | Medium | Non-string `channel`/`derived_from`, non-dict `keys`, or 5,000-deep nesting crashed `reconcile`. | Such records are `MALFORMED`; nesting beyond 8 levels is `FIELD_REJECTED`. |
| R5 | Low | `3.0`/`4.0` as stages passed the checks, consumed the nonce, then failed at the ledger. | Non-integer arguments → `MALFORMED_REQUEST` before any check; the nonce is consumed only after the ledger append. |
| R6 | Low | URL redaction missed userinfo, `;` separators, fragments, some parameter names, and URLs inside longer text. | All covered. |
| R7 | Low | IPv4-compatible (`::7f00:1`), SIIT and scoped (`%eth0`) IPv6 forms were not forbidden; the pinned address was returned raw. | Forbidden; padded and bracketed forms refused; pinned address normalized. |
| R8 | Low | Display text was ambiguous (`["c1, c2"]` vs `["c1","c2"]`, `[]` vs `["none"]`) and a subject id could inject a second line. | Free-text values are JSON-quoted on one line. **Changes the SPEC 3.2 rendering format, for the owner to approve.** |
| R9 | Low | The Ed25519 identity point was accepted as a key (it verifies forged signatures); exploitable only through R1. | Small-order and non-canonical public keys refused. |
| R10 | Low | A replayed after-use revocation added passport versions; the statement `v` field was unchecked. | Replays return `ALREADY_REVOKED`; `v` ≠ 1 → `UNSUPPORTED_ALGORITHM` (one visible test's expected reason for a changed `v` moved from `SIGNATURE_INVALID` to `UNSUPPORTED_ALGORITHM`; still refused). |
| R11 | Low/info | The offline guard did not block `ctypes` events; `_posixsubprocess.fork_exec` emits no audit event. | `ctypes` and more process events blocked. **Residual:** a raw `fork_exec` would not be seen by the hook; the static import test (no `subprocess`, `multiprocessing`, `ctypes`, `importlib`) and the network-namespace run cover it. |
| R12 | Info | Hidden-character set incomplete; multi-member or truncated gzip accepted; some internal CNAME suffixes missing; `"-"` and `":"` MACs normalized to "" and linked; unbounded drop log; enrolled keys unsanitized. | All fixed. |

Not changed (recorded): approvals have no maximum lifetime (`expires_at` is whatever the approver signs); key-registry history is a list,
not part of the hash-chained ledger; the guard is active inside test bodies, not during collection.

**Everyday test F8 changed (owner approval needed).** The full repository suite on the first implementation had one failure (2,511
passed, 1 failed): Everyday 0.1's registered case F8 asserts that no file under `tests/` outside `tests/everyday/` differs from the
Everyday base commit, so **any** later milestone that adds a test directory fails it. A first narrowing (existing files only) was judged
by the re-review to weaken F8: an added `conftest.py` elsewhere could deselect existing tests without touching them. The final change:
**added files are allowed only inside named later-milestone directories (now only `tests/device_intelligence/`); any other added file,
and any modified, deleted or moved existing file, still fails; moves are detected (`--no-renames`)**. It is the only change to an existing
file outside DI-0's own paths. Alternatives for the owner: keep F8 as it was and record it as failing by design for every later milestone.
Residual noted by the re-review: DI-0's `conftest.py` defines `pytest_sessionfinish`, which pytest calls for the whole session; it can only
*fail* a run (when the offline guard saw an attempt), never pass one, and it reads only the guard's own record.

### Second, bounded review of the fix commit `e9d3a58`
A fresh reviewer checked every R-fix against the reported scenario and variants. **All twelve reported scenarios were closed, and moving
nonce consumption after the ledger append is safe for transitions.** It found new holes in the fixes and remaining variants; all are fixed in
`e0f93e5` with tests (`test_di_review_fixes.py`, second half) and mutants M72b, M88 to M93:

| # | Severity | Finding | Fix |
|---|---|---|---|
| N1 | Medium | A revocation with a non-integer time set "revoked" before its ledger append failed; the correct retry then reported `ALREADY_REVOKED` and the subject never got the flag. The pre-use path had the same ordering. | Time type-checked first; state changes only after the append succeeds; pre-use replays append nothing. |
| N2 | Medium | Redacting record ids collapsed real HA device ids (32-hex) into one `dev:[REDACTED]`, merging links and flags in the passport. | Identifiers keep their identity; only an id carrying a keyword-shaped secret is replaced, by a stable digest. |
| N3 | Low | R3 also dropped derivations the owner declared, so one owner act counted as two independent roots. | Owner records may derive from other owner records; device data still may not. |
| N4 | Low | A non-string `sw_version` made the whole record `MALFORMED`. | It is a rejected field; the record stays. |
| N5 | Low | URL redaction rewrote non-URL strings (`Kitchen:Speaker` → `kitchen:Speaker`) and benign parameters (`country_code`, `author`, `signal`). | Only URLs are touched, byte for byte except the redacted values; exact credential-name list. |
| N6 | Low | `record_succession` lacked the argument checks. | Added. |
| gaps | Low/info | Userinfo in single-slash, scheme-relative and backslash forms; `pw`, `jwt`, `psk`, `p`; quoted values; repeated export ids hiding a device; loader crashes on hostile shapes; U+2028 splitting a claim line; a reviewer-only bootstrap locking the owner out. | All fixed. |

Remaining, recorded and not changed: mixed-order Ed25519 keys are accepted (only an owner can register a key); `KeyRegistry` has no lock (DI-0
is single-threaded); `_posixsubprocess.fork_exec` raises no audit event (covered by the static import test and the no-network run);
content hashes in passports match the "secret-shaped" pattern by their form and are left as they are (they are digests); the passport notice
was reworded to say so.

### Owner-requested review of PR #15 (2026-10-13)
The owner found four further gaps after CI was green. Each was reproduced on `0afb691` **before** any fix (`tools/di_pr15_repro.py`),
failing regression tests were committed first (`b3eff49`), then fixed (`94241b1`); the spec additions are DI-0-SPEC section 15.

| # | Finding | Reproduced on `0afb691` | Fix |
|---|---|---|---|
| P1 | `MAX_RECORDS` did not bound candidate pairs | 1,000 records sharing a MAC: 499,500 pairs, 5.8 s; 3,000: 4,498,500 pairs, 62.8 s (10,000 would be 49,995,000) | per-value cap 64 (`KEY_VALUE_OVERSHARED`, recorded by key and size) and a 100,000 pair budget (`PAIR_BUDGET_EXCEEDED`, a safe refusal); 10,000 records sharing a MAC now finish in well under a second with no pairs |
| P2 | `max_pages` counted only successful fetches | a permitted page linking to 5,000 permitted, failing URLs with `max_pages=3`: **5,001 requests** | `ResearchBudget`: attempts per source and total (every proxy request, redirect hops and failures included), queue, links scanned per document, bytes, time; each checked before the attempt |
| P3 | `snapshot_id` was the body hash; compose indexed by it | identical bytes from `vendor_a` (T1) and `forum` (T4): the passport kept only the forum's provenance | retrieval identity vs content identity (above) |
| P4 | arbitrary query parameters in discovered links and redirects | a `?uid=abc` link in a vendor page was fetched | refused (`QUERY_NOT_ALLOWED`) unless a source is explicitly `allow_query`; none is. **The owner may approve per-source exceptions later.** |

One existing visible test was adjusted for the new structure (recorded): SS-17's list of allowed researcher attribute types gained
`ResearchBudget` (integers only). The withheld runner and every withheld result are unchanged (`results.json` rows still equal the first run).

**Mutation, first run on the P-fixes:** 109 mutants, 106 killed, M38 and M76 equivalent as before, **M99 (queue unbounded) survived**: the
queue test was satisfied by another bound. The test was made exact (`8941486`) and M99 is now killed.

**Independent review of the P-fixes.** It confirmed all four scenarios closed (P1 10,000 shared MACs: 0 pairs in about 0 s; P2 10 requests
instead of 5,001; P3 both provenances; P4 only the start URL) and the withheld cases untouched, and found:

| # | Severity | Finding | Fix (`007024a`, tests first-failing) |
|---|---|---|---|
| F1 | **Medium** | The over-share cap let 63 spoofed announcements erase an owner label's `CORROBORATED` link and every `CONFLICT` pair (pre-fix: 1,953 conflicts plus the corroboration; post: 0 pairs). | Pairs with an independent member of an over-shared value are still evaluated; the flag stays on every member. |
| F2 | Low | `ha_identifier` values in other config entries counted toward the cap. | Buckets per config entry. |
| F3 | Low | A pair-budget refusal returned partial flags. | A refusal returns nothing partial. |
| F4 | Low (pre-existing) | Enrolled collisions were records x enrolled with no bound (10k x 10k: minutes). | Indexed, and at most 10,000 enrolled (`TOO_MANY_ENROLLED`). |
| F5 | Low | Re-retrievals of the same bytes duplicated claim ids and documents in one passport. | One document per URL, source, tier and content; claims deduplicated. |
| F6 | Low | A document without a content id was reported as revised. | No claim when the earlier content id is unknown. |
| F7 | Low | The queue summary was lost when another budget stopped the crawl. | Recorded in all cases. |
| F8 | Low | A backwards clock defeated the time budget. | `CLOCK_REGRESSION` stops the run. |
| F9 | Low | Attempts are charged to the originating source, not the destination host. | By design; documented (SPEC 15). The total cap bounds it. |
| F10 | Low (pre-existing) | A URL that failed for one source was requested again by another. | At most once per run (`ALREADY_ATTEMPTED`). |
| F11 | Low | An empty query passed; data in path segments passes. | Any `?` is a query. Path data is **documented as a limitation, not an approved exception**: it comes from the document, not the household. |
| F12 | Low | Documentation inaccuracies. | Corrected (this section, SPEC 15). |

Mutants M108 to M117 cover F1 to F11.

**Bounded re-check of the F-fixes.** A fresh reviewer confirmed F2 to F4, F6, F7, F10 and F11 sound and the withheld files untouched,
and found:

| # | Severity | Finding | Fix (`341ead2`, tests first-failing) |
|---|---|---|---|
| G1 | **Medium** | The F1 fix charged independent-member pairs to the global budget: with 3 owner records for one device, about 10,000 copied announcements refused the **whole** reconciliation (every device lost its output). | Independent records pair only with anchored members (not `mdns`, `ssdp`, `ha_discovery`), within a per-value bound, outside the global budget. Copies are flagged, never paired. |
| G2 | Low | Past 64 copies, spoof-vs-spoof `CONFLICT` pairs disappear while owner corroboration of copies remained. | Addressed by G1: copies no longer pair at all; the over-share flag on every member is the signal. |
| G3 | Low | F5 merged identical claims from one source at different URLs, order-dependently. | Claims carry `source_url`; ids are per URL. |
| G4 | Low | Claims with no matching retrieval were silently dropped. | Kept as given. |
| G5 | Low (pre-existing) | A malformed redirect `Location` or a non-number clock raised out of `research()`. | `MALFORMED_URL`; `CLOCK_INVALID`. |
| G6 | Low | "Requested once" compared raw strings (`:443`, upper-case host). | Canonical spelling. |
| G7 | Low | The clock reading after a fetch was not checked. | Every reading is checked. |

Mutants M119 to M125 cover G1 to G7 (M118 and M119 were redefined below).

**Narrow check of the G1 change.** It confirmed the per-value bound and that copies inside an over-shared value never pair with the
owner's records, and found that the budget design itself was still wrong:

| # | Severity | Finding | Fix (`31f4b5c`, tests first-failing) |
|---|---|---|---|
| H1 | **High** | Announcements alone could still refuse the whole call through values shared by **64 or fewer** records, which were still charged to the 100,000 budget: 512 spoofed mDNS records carrying 7 keys sufficed, and the owner's corroboration was lost with everything else. | Pairs are split by who can multiply the records (SPEC 15, third refinement): multipliable pairs have their own budget and are skipped and flagged, never refused. |
| H2 | Medium | Router leases counted as anchored, so 4,096 spoofed leases could erase an owner's corroboration of a registry device. | Leases are multipliable. |
| H3 | Medium | Anchored work inside over-shared values had no global bound and was not counted (`work` 0 with 1,875,138 pairs, 23 s, about 750 MB). | Counted in `work` and charged to the 100,000 budget. |
| H4 | Low | All-or-nothing behavior at the per-value bound; the flag lands on every member. | Kept and documented: bounded and visible. |
| H5 | Low | Registry-to-registry conflicts inside an over-shared value were never evaluated. | Anchored members of an over-shared value pair with each other. |

**Narrow review of the redesign.** Multipliable records could cause no refusal and could not remove anchored pairs; the worst case
it could build (10,000 records, all keys) evaluated 147,168 pairs in about 3 s and 88 MB. It found: **J1** (medium, threat model)
registry entries are trusted as anchored although MQTT discovery lets devices create them: a flood of 364 such entries refuses the call.
**Recorded as an owner decision** (SPEC 15). **J2** (low) a pair was charged once per key it appeared under, making suppression floods
5 to 7 times cheaper: now charged once. **J3** (low) only the announcement side of a skipped value was flagged: now every member is.
The remaining limitation is stated plainly in SPEC 15: a few hundred announcements on the LAN can suppress the owner-label
corroboration of devices known **only** through announcements (now visibly flagged on both sides); registry-backed corroboration and
registry conflicts cannot be suppressed this way. Mutants M129 and M130 cover J2 and J3.

Two of this round's own regression tests (P1's refusal test, F3) were re-pointed from mDNS records to registry records, because
announcements can no longer cause a refusal by design; their purpose (a refusal is safe and returns nothing partial) is unchanged. One visible-test expectation was kept by renaming, not changed: PI-5 forbids a `url` field on
claims (extraction must not nominate a fetch), so the provenance field is named `source_url`.

### Targeted owner review at `cd93df8`: registry provenance (2026-10-13)

**Owner decision:** Home Assistant registry presence alone does not establish trusted provenance. MQTT discovery and other
device-created registry records count as multipliable unless their origin is independently verified under an owner-approved trust
policy. The resulting rules are in SPEC section 16. The P1 to P4 fixes are kept. The budgets stay provisional DI-0 defaults.
`allow_query` stays disabled. **No live external-data permission is granted.**

**Order of work.** In each round the tests were written first and failed before any fix:
1. **K0 to K7.** All seven failed at `c849203`.
2. **Implementation, `fce5336`.** Default-deny `TrustPolicy`, provenance-aware admission, and the policy passed through
   `pipeline.discover`.
3. **First independent review.** It found C1 to C9 on `fce5336`. Tests L1 to L8 were written; L1 to L7 failed on `fce5336`, and L8
   only states what the default policy does. The fixes are in `2d432f1`.
4. **Second independent review.** It found R1 to R7 on `2d432f1`. Tests M1 to M5 were written; all failed on `2d432f1` (M1 by a
   300 s timeout). The fixes are in `f5818a7`.

| # | Severity | Counterexample (demonstrated offline) | Outcome |
|---|---|---|---|
| owner | **High** | 364 MQTT-created registry entries refused the call (`PAIR_BUDGET_EXCEEDED`). More than 10,000 announcements refused everything (`TOO_MANY_RECORDS`). | Default deny. Untrusted records never refuse; they are admitted up to 10,000 and the rest are skipped and reported (K1, K2). |
| C3 | Medium | 1,600 junk mDNS records spent the shared budget, so every owner-to-device pair was skipped. | Trusted-to-untrusted pairs have their own budget, which only a household with more than 566 trusted records can reach (L1). |
| C4 | Medium | 10,000 MQTT rows placed first crowded out the real device and every lease. The skip was a count only and never reached the passport. | Fair admission per group (channel, or registry config entry). Counts per group, the first 100 skipped ids, and a passport `admission` section (L2, L2b). |
| C1 | Medium (direct API) | An untrusted record with an owner record's id made the owner record MALFORMED. | The untrusted record is dropped and counted (L3). |
| C2 | Medium (direct API) | A flood skipped an owner record's derivation source; an mDNS record deriving from an owner label inherited the label's independence. | The source is admitted beyond the cap. Independence needs an independent channel of the record's own (L4, L4b; ID-9 unchanged). |
| C5 | Low | Trust was judged on the raw record at admission and on the sanitized record when budgeting, so untrusted input could refuse. | Trust is decided once (L5). |
| C6 | Low | The loader could emit the same id twice (`x`, `x`, `x#2`). | Given ids are reserved first (L6). |
| C8 | Low (older) | Enrolled checks walked over-shared values once per entry: 225 s for 10,000 entries. | Each value is walked once (L7). |
| C9 | Info | The tests that approve every registry entry no longer stated the default. | L8 states it. |
| R1 | Medium (my C6 fix) | Loader repeat naming was quadratic: 16,000 repeats took 23 s. | Linear (M1: 50,000 repeats). |
| R2 | Medium | The passport `admission` section carried a raw config entry with credentials. | Group keys and skipped ids are redacted (M2). |
| R3 | Medium | 63 spoofs on a device's MAC removed the owner label's pair with the (untrusted) registry entry; only `KEY_VALUE_OVERSHARED` showed it. | **Kept, made explicit.** A value copied by more than 64 records cannot corroborate an untrusted record, so pairing the owner label with the copies would corroborate spoofs. The owner record is flagged `OVERSHARED_UNTRUSTED_NOT_PAIRED`; approving the entry restores the pair (M3). Recorded in SPEC 16. |
| R5 | Low (direct API) | An id that sanitizes to an owner id, a placeholder id, or a hijacked derivation source made an owner record MALFORMED. | Ids are compared as sanitized, placeholders are unique, and an unresolved untrusted source leaves the record usable (`DERIVATION_UNRESOLVED`) (M4, M5). |
| R4 | Low to medium | **Deferred limitation** (section 8, with blockers). Many distinct registry config entries shrink every other group's admission share (direct API: 10,001 groups admitted 0 of 50 real devices). | Not fixed. Reachable through Home Assistant only if a device can make it create config entries, which is unverified. Skipping is reported in full. |
| R6 | Medium for owner records | The loader silently dropped input it could not map: an owner record with an unknown kind, non-dict entries, other announcement channels, an owner derivation outside the owner list. | **Fixed in the final narrow review** (below): counted by reason, carried to the passport as incompleteness, unresolved derivations kept and never independent. |
| R7 | Low (direct API) | **Deferred limitation** (section 8, with blockers). Aliased nested lists in one record cost width^depth to sanitize (depth 3: 12 s). JSON input cannot alias. | Not fixed. A node budget per record is the proposed fix. |

**Recorded expectation changes in visible tests:**
* DA-5: untrusted excess no longer refuses; more than 10,000 trusted records still does.
* Eight PR #15 review tests (P1, F1, F3, G1 twice, H2, H3, H5) now approve their registry entries explicitly. Their assertions are
  unchanged.
* J3: the owner label's pair is no longer lost to an announcement flood. The untrusted pair still is, and both of its records are
  flagged.
* Mutants M59, M118, M129, M130, M132, M135 to M137 and M149 were retargeted at the rewritten code.

The withheld cases, `first_run.json` and its hash are untouched, and the recorded results still match. The kernel and Everyday are
unchanged.

### Final narrow review of PR #15 (2026-10-13): R6 fixed, approval sources clarified

**R6 (inventory input disappeared silently).** Tests N1 to N7 (`test_di_inventory_rejections.py`) were written first and committed at
`a2dcb81`; all seven failed on `e3c26e7`. Before the fix, an owner observation whose declared derivation pointed at an unknown record
was **silently given an independent root** and corroborated the device. The fix is in `aa2059f`:
* `inventory.load_ha_export_with_report` counts, under fixed reason codes, all input it cannot map:
  * a non-object export (`export:NOT_AN_OBJECT`);
  * ignored top-level sections (`export:SECTION_IGNORED`);
  * a non-list section (`<section>:NOT_A_LIST`);
  * a non-object entry (`<section>:ENTRY_NOT_AN_OBJECT`);
  * an unsupported announcement channel (`announcements:UNSUPPORTED_CHANNEL`);
  * an unknown owner record kind (`owner_records:UNKNOWN_KIND`);
  * an unresolved owner derivation (`owner_records:DERIVATION_UNRESOLVED`);
  * ignored lease fields (`router_leases:FIELD_IGNORED`).

  No input text is echoed. `load_ha_export` is unchanged for its callers.
* An owner record with an unresolved derivation is **kept**, flagged `DERIVATION_UNRESOLVED`, and given a root of its own that is not
  independent. It can no longer corroborate anything.
* `Reconciliation.input_rejected` carries the counts. `pipeline.discover` and `subject_reconciliation` pass them on. The passport's
  `admission` section adds `input_rejected` and `complete`, which is false when anything was rejected or skipped.
* Default deny and the no-authority rules are unchanged. A near-miss owner kind (`"owner_label "`) is rejected and trusts nothing (N7).
* Mutants M158 to M166 cover the fix; M91 was retargeted at the rewritten line.

**Remaining R6 edge case (follow-up on `d74130b`).** The loader treated an owner derivation as resolved whenever the target index
existed. Three cases slipped through: a target that was the record itself, a target in a derivation cycle, and a target whose owner
entry had been rejected. Reconciliation then dropped such a record as MALFORMED without recording a rejection, and the passport said
`complete: true`.
* **Tests first.** O1 (self), O2 (mutual), O3 (a rejected target, both an unknown kind and a non-object) and O4 (a safety net) were
  committed failing at `fb65d97`. O3b, a chain through an unresolved record, already held and is kept as a guard.
* **The fix (`f4cfb1f`).**
  * A declared derivation resolves only if its chain ends at an accepted owner record that declares nothing.
  * Every other owner record is kept, flagged `DERIVATION_UNRESOLVED`, never independent, and counted as
    `owner_records:DERIVATION_UNRESOLVED`.
  * Safety net: any record that reconciliation discards as MALFORMED is counted as `skipped["malformed_records"]`, so the passport is
    never complete after a silent drop. `UNTRUSTED_RECORDS_SKIPPED` stays tied to untrusted skips.
  * Mutants M167 to M169 cover the fix; M91 and M158 were retargeted at the rewritten lines.

**Approvals.** Section 9 now cites, for each decision, the owner message it comes from, quoted verbatim. Items that were only
recommended are marked pending. **DI-AC5 stays formally unmet as originally written.**

**Kept and deferred, as instructed:** R3 stays the flagged, conservative behavior. R4 and R7 are deferred limitations; their blockers
before real-world ingestion are in section 8.

## 7. Evidence that nothing connected

* **Audit-hook guard** (`tests/device_intelligence/conftest.py`, `di_offline_guard.py`): during every DI test, Python's audit hook refuses
  socket creation, connection, name resolution, process launch and URL opening; any refused attempt outside the meta-tests that provoke
  one on purpose **fails the session even if the code swallowed the exception**. Meta-tests prove it fires for `socket`, `getaddrinfo`,
  `create_connection`, `urlopen` and `subprocess`.
* **Static surface test:** the package imports nothing that can reach a network, run a process or load code (`socket`, `ssl`,
  `urllib` except `urllib.parse`, `http`, `subprocess`, `importlib`, `pickle`, ...), nothing from the kernel or Everyday, and calls no
  `exec`, `eval`, `compile`, `open`.
* **Network namespace run:** the whole DI suite (462 tests on the final code) passes inside `unshare -rn`, a namespace with no network interface up, where
  a connection attempt fails with `OSError` (checked in the same namespace).
* **No dependency added:** `pyproject.toml` is unchanged; Ed25519 is pure Python; Scrapy is not used (DI-6 open).
* The kernel and Everyday 0.1 are unchanged: `git diff origin/main -- src/guppi/kernel src/guppi/everyday` is empty.

## 8. Known limitations and unresolved risks (stated so they are not mistaken for coverage)

* **Authentication is simulated.** Test keys from fixed seeds; the ceremony path accepts any non-empty witness and statement. Real key
  custody, the signing device, and whether the owner understood what they signed are untested (DI-10 open). The pure-Python Ed25519 is
  not constant-time and is for test keys only.
* **Isolation is configuration, not enforcement.** `launch.py` profiles and the proxy are tested as policy objects; no process sandbox,
  network namespace per role, or real egress proxy exists. These must be built and demonstrated on the real host before any live use.
* **Real-world fidelity is untested:** real HA export shapes, real mDNS/SSDP, real vendor sites, real DNS and TLS.
* **Silent behavior drift** (a change with no version change) is undetectable (FW-6, as pre-registered).
* **White-on-white or CSS-hidden text** in HTML is not detectable from markup; such text can yield a claim, which still needs a reviewer
  and has no authority (PI-2, recorded in the test).
* **Identity with only weak keys stays ambiguous**, as designed; nothing is merged automatically.
* **Instruction and secret detection are heuristics.** They only add flags; safety rests on the absence of any channel from text to action.
* **Deferred limitation R4: admission groups can be multiplied.** Each distinct registry config entry is its own admission group. A source
  that can create many config entries therefore shrinks every other group's share of the 10,000 untrusted places. On the direct API,
  10,001 groups admitted none of 50 real devices. The skipping is fully reported (`skipped_by_source`, `complete: false`).
  **Blockers before real-world ingestion:**
  * Establish, against a real Home Assistant version, whether a device or an integration it drives can create config entries without
    the owner.
  * If it can, either bound the number of registry admission groups (collapsing the rest into one), or admit first the untrusted records
    that share a key value with a trusted record (at most 441 per trusted record).
  * Add a regression test reproducing the direct-API case.
* **Deferred limitation R7: aliased values cost exponential time to sanitize.** One record whose nested lists refer to the same list
  object costs width^depth to sanitize (depth 3: 12 s). JSON input cannot alias, so the loader cannot reach this; only a direct API
  caller can. **Blockers before real-world ingestion:**
  * Every real input path must decode from JSON (or an equivalent tree format) before reconciliation, never pass shared objects.
  * Otherwise add a node budget per record in `_clean_value` (`FIELD_REJECTED` beyond it), with a regression test.

## 9. Owner decisions and where each one comes from

An independent reviewer's recommendation is not owner authorization (final narrow review of PR #15). A decision counts as confirmed
here only when an owner message states it as the owner's decision or instruction. All of the messages cited below were sent by the owner
in this session, on 2026-10-13, and are quoted verbatim. Anything that was worded as a recommendation, or that only appears in this
repository's own text, is marked **pending**.

| Decision | Status | Source |
|---|---|---|
| DI-0 may be implemented offline (code, synthetic fixtures, simulated keys, mutation tests, independent review, a PR), and nothing live is authorized | **Confirmed** | Owner message "GUPPI — Authorization to Begin DI-0". This authorizes the offline experiment only. It does not decide the proposal's open questions DI-1 to DI-11. |
| First-owner-key-only simulated bootstrap (SPEC 14, 3.1 deviation) | **Pending** | Owner message "GUPPI DI-0 — Independent review of PR #15": "Owner recommendations for this milestone: accept the first-owner-key-only simulated bootstrap, JSON-quoted display, and narrowly scoped F8 exception." This is worded as a recommendation, so it awaits explicit confirmation. Earlier versions of this file and of the PR description listed it as accepted; that was an overstatement and is corrected here. |
| JSON-quoted display text (SPEC 14, 3.2 deviation) | **Pending** | Same message and the same wording as the row above. |
| Narrowly scoped F8 exception (Everyday test F8 allows additions only in named milestone directories) | **Pending** | Same message and the same wording. DI-AC5 stays unmet whether or not this exception is confirmed (next row). |
| DI-AC5 stays formally unmet as originally written | **Confirmed** | "Keep DI-AC5 formally unmet as originally written" (same message), and again in the final narrow review: "Keep DI-AC5 formally unmet as originally written." |
| The other SPEC 14 deviations (result codes, loader ids, field rules, redaction, address forms, hidden characters, gzip) | **Pending** | They are listed in SPEC 14 "for the owner to approve or reverse". No owner message approves them. |
| Home Assistant registry presence alone does not establish trusted provenance; default deny (SPEC 16) | **Confirmed** | Owner message "GUPPI DI-0 — Targeted owner review of PR #15 at cd93df8": "Owner decision: Home Assistant registry presence alone does NOT establish trusted provenance. MQTT discovery and other device-created registry records must be treated as multipliable unless their origin is independently verified under an owner-approved trust policy." |
| Pair and crawler budgets are provisional DI-0 defaults | **Confirmed as provisional only** | Same message: "Keep the established pair and crawler budgets as provisional DI-0 defaults." The values themselves are not approved as final. |
| `allow_query` stays disabled; no live external-data permission is granted | **Confirmed** | Same message: "Leave allow_query disabled, and record that no live external-data permission is granted." |
| Which registry config entries are trusted | **Pending (none approved)** | No owner message approves any config entry. The default list is empty. |
| R3 kept as the flagged, conservative behavior | **Confirmed** | Final narrow review: "Keep R3 as the flagged conservative behavior." |
| R4 and R7 recorded as deferred limitations, with blockers before real-world ingestion | **Confirmed** | Final narrow review: "Record R4 and R7 as deferred limitations, with explicit blockers before real-world ingestion." See section 8. |

## 9a. Decisions still open

1. **The pending rows of section 9:** the three items recommended for this milestone, and the other SPEC 14 deviations.
1. **The 13 withheld-author ambiguities (section 4):** confirm or change each implemented answer.
2. **New bounds from the PR #15 review (SPEC section 15):** the values 64 / 4,096 / 100,000 / 50,000 (identity) and
   10 / 50 / 50 / 200 / 2 MB / 300 s (research), plus 250,000 trusted-to-untrusted pairs and 10,000 / 10,000 admission (SPEC 16),
   all provisional; whether any source may ever be `allow_query` (none is); **which config entries, if any, a real household approves**
   (default: none).
3. **Still open from the proposal:** DI-3 (one person in two roles), DI-4 (whether T3 may support OBSERVE; default off), DI-5 and DI-6
   (external-data policy and whether to use Scrapy itself; DI-0 used neither network nor Scrapy), DI-7 (no model-assisted extraction yet),
   DI-8 (passport store and retention), **DI-10 (real authentication: key custody, signing device, ceremony)**, DI-11 (which provenance
   roots the owner accepts as independent).
4. **Before anything live (not authorized by DI-0):** real process and network isolation per role, a real egress proxy, a real
   inventory source through the R0 boundary, and the R0 decisions. Passing DI-0 authorizes none of these.

## 10. Reproduce
```
python3 -m pytest -p no:cacheprovider tests/device_intelligence -q          # DI-0 suite (offline guard active)
unshare -rn python3 -m pytest -p no:cacheprovider tests/device_intelligence -q   # the same, with no network at all
python3 tools/di_mutation_check.py --jobs 4                                  # the mutation catalogue
python3 -m pytest -q -p no:cacheprovider                                      # the whole repository
```
