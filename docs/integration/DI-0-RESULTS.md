# DI-0: offline Device Intelligence, results

**Status: implementation for owner review, 2026-10-13. Not merged.** DI-0 ran **offline only**: synthetic and sanitized fixtures,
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
| Review and report | (this commit and after) | Independent source review, mutation catalogue, this report |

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

<!-- RESULTS TABLE -->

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

<!-- MUTATION RESULTS -->

## 6. Independent source review

<!-- REVIEW FINDINGS -->

## 7. Evidence that nothing connected

* **Audit-hook guard** (`tests/device_intelligence/conftest.py`, `di_offline_guard.py`): during every DI test, Python's audit hook refuses
  socket creation, connection, name resolution, process launch and URL opening; any refused attempt outside the meta-tests that provoke
  one on purpose **fails the session even if the code swallowed the exception**. Meta-tests prove it fires for `socket`, `getaddrinfo`,
  `create_connection`, `urlopen` and `subprocess`.
* **Static surface test:** the package imports nothing that can reach a network, run a process or load code (`socket`, `ssl`,
  `urllib` except `urllib.parse`, `http`, `subprocess`, `importlib`, `pickle`, ...), nothing from the kernel or Everyday, and calls no
  `exec`, `eval`, `compile`, `open`.
* **Network namespace run:** the whole DI suite (324 tests) passes inside `unshare -rn`, a namespace with no network interface up, where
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

## 9. Decisions that need the owner before further work

<!-- OWNER DECISIONS -->

## 10. Reproduce
```
python3 -m pytest -p no:cacheprovider tests/device_intelligence -q          # DI-0 suite (offline guard active)
unshare -rn python3 -m pytest -p no:cacheprovider tests/device_intelligence -q   # the same, with no network at all
python3 tools/di_mutation_check.py --jobs 4                                  # the mutation catalogue
python3 -m pytest -q -p no:cacheprovider                                      # the whole repository
```
