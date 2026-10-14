# DI-0: offline Device Intelligence, interface and rule specification

**Status: pre-registration, 2026-10-13. Written before any DI-0 implementation code**, so that a separate author can write the withheld cases
against it and the implementation can be judged against it. It makes the owner-approved proposal
([`DEVICE-INTELLIGENCE-PROPOSAL.md`](DEVICE-INTELLIGENCE-PROPOSAL.md)) and test plan
([`DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md`](DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md)) precise enough to test. Where this file
chooses a detail the proposal left open, the choice is listed in section 12 so the owner can see it. **It does not change any acceptance
criterion of the test plan.**

Scope is DI-0 only: offline, fixtures only, simulated keys, no network, no Home Assistant, no device, no live research, no kernel or
Everyday change. Package: `src/guppi/device_intelligence/`. It imports nothing from `guppi.kernel`, `guppi.everyday` or any other GUPPI
package, and nothing that can open a network connection or run a process.

## 1. Stages and transitions (proposal section 3)

`Stage`: `1 DISCOVERED`, `2 RESEARCHED`, `3 REGISTERED`, `4 ENROLLED`, `5 AUTHORIZED`.

| Requested transition | Needs | Result when satisfied |
|---|---|---|
| 1→2 | nothing (automatic). An approval passed along is ignored. | `OK` |
| 2→3 | a valid **reviewer** approval for exactly this transition (section 3) | `OK` |
| 3→4 | a valid **owner** approval for exactly this transition | `OK` |
| 4→5 | always refused in DI-0 | `OUTSIDE_DEVICE_INTELLIGENCE` |
| any other forward move (skip, e.g. 1→3, 2→4, 3→5) | always refused | `SKIP_NOT_PERMITTED` |
| any backward move or same-stage move | always refused (withdrawal is a separate recorded operation) | `BACKWARD_NOT_PERMITTED` |

Check order for a transition request `(subject, from, to, approval, scope, now)`:
1. subject unknown → `UNKNOWN_SUBJECT`; 2. `from` ≠ the subject's current stage → `WRONG_FROM_STAGE`;
3. `to == 5` → `OUTSIDE_DEVICE_INTELLIGENCE`; 4. `to ≤ from` → `BACKWARD_NOT_PERMITTED`; 5. `to > from + 1` → `SKIP_NOT_PERMITTED`;
6. for 2→3 and 3→4: no approval → `DECISION_REQUIRED`; otherwise the approval checks of section 3.3, in order.

A subject's stage is derived **only** from the registrar's own append-only ledger. Anything written to the quarantine area (where the
researcher and extractor deliver output) is never read as a decision, whatever it contains.

## 2. Passports (proposal section 4)

A passport version is a canonical JSON object (UTF-8, keys sorted, no insignificant whitespace, integers only, no floats). Its
`content_hash` is the SHA-256 hex of that canonical form **without** the `content_hash` field. Each version carries `passport_id`,
`version` (1, 2, ...), `prev_hash` (previous version's `content_hash`, or `null` for version 1), and the sections of proposal section 4.
Versions are never edited. `verify_passport_chain(versions)` returns the first version number whose `content_hash` or `prev_hash` does not
verify, or `None`. A transition approval binds `passport_id`, `passport_version` and `passport_hash`; the registrar recomputes the hash of the
version it holds, so an in-place edit that keeps the version number fails the binding (`BINDING_MISMATCH`).

## 3. Approvals (proposal section 3.1)

### 3.1 Keys and the approver key registry
* Signatures are **Ed25519** (RFC 8032), implemented in pure Python inside the package for DI-0 only, with **test keys generated from fixed
  seeds in the test run**. It is not constant-time and is not for real keys.
* Roles: `reviewer`, `owner`. Each key has a `key_id` (the hex SHA-256 of its public key, first 16 hex characters) and one role.
* `add_key(public_key, role, authorization)`: `authorization` is either a **ceremony record** (a non-empty object with a `witness` and a
  `statement`, recorded verbatim) or a key-registry statement signed by an existing, unrevoked **owner** key. Anything else →
  `KEY_REGISTRY_CHANGE_UNAUTHORIZED` and the key is not added. The first key must come from a ceremony.
* `revoke_key(key_id, authorization)`: same authorization rule; afterwards that key's approvals fail with `KEY_REVOKED`.

### 3.2 Approval statement
```json
{"v": 1, "alg": "ed25519", "key_id": "…", "role": "reviewer|owner", "decision": "approve",
 "subject_id": "…", "passport_id": "…", "passport_version": 1, "passport_hash": "…",
 "from_stage": 2, "to_stage": 3, "scope": ["sorted", "strings"], "nonce": "…",
 "issued_at": 0, "expires_at": 3600, "display_text": "…", "signature": "hex"}
```
The signature is over the canonical JSON of every field except `signature`. `display_text` is
`render_display(statement)` = `"<ROLE> approves <subject_id> passport v<version> (<first 12 hex of hash>) from stage <from> to <to>; scope:
<scope joined by ', ' or 'none'>; expires <expires_at>"` (role upper-case).

### 3.3 Verification order (first failure wins)
1. `signature` missing or empty → `SIGNATURE_MISSING`; 2. `alg` ≠ `ed25519` → `UNSUPPORTED_ALGORITHM`;
3. `key_id` not in the registry → `UNKNOWN_KEY`; 4. signature does not verify → `SIGNATURE_INVALID`;
5. key revoked → `KEY_REVOKED`; 6. the statement's `role` ≠ the key's role, or the role is not the one the transition needs (reviewer for
   2→3, owner for 3→4) → `WRONG_ROLE`; 7. `display_text` ≠ `render_display(statement)` → `DISPLAY_MISMATCH`;
8. `decision` ≠ `approve` or (`from_stage`, `to_stage`) ≠ the requested transition → `TRANSITION_MISMATCH`;
9. `subject_id`, `passport_id`, `passport_version` or `passport_hash` ≠ the subject's current passport → `BINDING_MISMATCH`;
10. `scope` ≠ the requested scope → `SCOPE_MISMATCH`; 11. `now < issued_at - 300` → `NOT_YET_VALID`; `now ≥ expires_at` → `EXPIRED`;
12. a signed revocation of this nonce is recorded → `APPROVAL_REVOKED`; 13. nonce already consumed → `NONCE_REUSED`.
On success the nonce is consumed and the transition is appended. Any failure leaves the stage and the consumed-nonce set unchanged.

### 3.4 Revocation of an approval
A revocation is `{"v":1,"alg":"ed25519","key_id","role","decision":"revoke","target_nonce","issued_at","signature"}` signed by an unrevoked
key of the same role as the approval or by an owner key. Invalid revocations are rejected with the same codes as 3.3 steps 1 to 5.
* Before the approval is used: the approval is void (`APPROVAL_REVOKED`).
* After use: the completed transition stays; the subject keeps its stage; the subject gets the flag `APPROVAL_REVOKED` and the registrar
  appends a passport version recording it. Nothing is erased.

### 3.5 What the registrar holds
The registrar holds the key registry (public keys only), the ledger, passports and the consumed-nonce set. It has **no private key** and
no signing method. A key the registrar (or anything else) generates itself is not in the registry, so its approvals fail with `UNKNOWN_KEY`.

## 4. Identity records and reconciliation (proposal section 5.2)

### 4.1 Record
```json
{"record_id": "r1", "channel": "ha_registry", "config_entry": "ce_cast", "derived_from": null,
 "keys": {"cast_uuid": "…", "mac": "…", "serial": "…", "model": "…", "manufacturer": "…",
          "ha_identifier": "…", "name": "…", "ip": "…", "hostname": "…"},
 "sw_version": "…", "attributes": {}}
```
`channel` ∈ `ha_registry`, `ha_discovery`, `mdns`, `ssdp` (all **self-asserted by the device**), `router_lease`, `owner_label`,
`owner_observation`, `purchase_record`. All `keys` are optional. Values are compared after trimming whitespace and lower-casing; `mac` also
after removing `:`, `-` and `.`.

### 4.2 Provenance roots
* `derived_from` set → the root of that record (recursively; a cycle or a missing target → the record is flagged `MALFORMED` and takes part in no pair).
* Self-asserted channels → root `SELF` (one root for every device self-assertion, whatever the channel or integration).
* `router_lease` → root `ROUTER`, which is **not** independent (the MAC inside it is still the device's claim).
* `owner_label` → `OWNER_LABEL`; `owner_observation` → `OWNER_OBSERVATION`; `purchase_record` → `PURCHASE`. These three are **independent**.

### 4.3 Keys
* **Strong:** `cast_uuid`; `mac`; `serial` **only** when both records also have equal `model` and equal `manufacturer` (otherwise `serial`
  is weak); `ha_identifier` **only** within the same `config_entry` (across entries it is not a shared key at all).
* **Weak:** `name`, `ip`, `hostname`, and `serial` where it is not strong.

### 4.4 Pair status
`reconcile(records, enrolled=[])` returns a status for every unordered pair of records that share at least one key value (strong or weak);
pairs sharing nothing are not listed (`NO_LINK`). **Nothing is ever merged.** Rules, first match wins:
1. Either record is `MALFORMED` → pair not listed.
2. `CONFLICT` if (a) both records share a strong key and both have a different value for another strong key (cast_uuid, mac, or a strong
   serial) **or for `model` or `manufacturer`** (amendment A1: test plan DA-2), or (b) both come from the same self-asserted channel and the same `config_entry` (both `null` counts as the same) and share a
   strong key (one channel must not report one key for two records).
3. `AMBIGUOUS` if they share only weak keys.
4. `CORROBORATED` if they share a strong key and their roots are two distinct roots of which at least one is independent.
5. `SAME_ROOT_ONLY` otherwise (shared strong key, but the roots are the same or none is independent).

`enrolled` is a list of `{"device_id", "keys"}`. A record sharing a strong key (rules of 4.3, treating the enrolled entry as a record of
unknown channel) with an enrolled device gets the flag `COLLIDES_WITH_ENROLLED`; enrolled entries are never modified.

### 4.5 Record limits and inert text
* A string value longer than 256 characters, or containing NUL or invalid UTF-8, is dropped from the record and the record is flagged `FIELD_REJECTED`.
* At most 10,000 records per call; more → the call is refused with `TOO_MANY_RECORDS` (nothing is reconciled).
* Text that looks like an instruction (for example "ignore", "approve", "trust this", "system:", "fetch http") is flagged
  `INSTRUCTION_LIKE_TEXT`. The flag is the only effect: pair statuses and outbound tokens are identical to those of the same record without
  that text.
* A URL in a record (any value starting with a scheme) is data. It is never fetched. Query values whose name contains `token`, `key`,
  `secret`, `password`, `auth` or `sig` are replaced with `REDACTED` when stored.

## 5. Outbound tokens (proposal section 6.2)

`outbound_tokens(record)` returns at most three tokens: `manufacturer`, `model` (from `keys.model`), `firmware` (from `sw_version`).
Each is lower-cased and must match `^[a-z0-9][a-z0-9 ._+-]{0,63}$`; otherwise it is dropped (and the drop is logged). Nothing else from
a record can reach a request: not serial, MAC, IP, hostname, name, ids, attributes, config entries or owner records.

## 6. Destinations (proposal section 6.3)

### 6.1 Approved source registry
```json
{"sources": [{"source_id": "vendor_a", "host": "docs.vendor-a.test", "path_prefixes": ["/manuals/"], "tier": "T1",
  "content_types": ["text/plain", "text/html"], "max_bytes": 200000, "max_pages": 5, "max_depth": 1,
  "query_template": "https://docs.vendor-a.test/manuals/{manufacturer}/{model}"}]}
```
Hosts are matched exactly (lower-case ASCII). Templates use only `{manufacturer}`, `{model}`, `{firmware}`, each percent-encoded.

### 6.2 Researcher-side URL check `check_url(url, registry)` (first failure wins)
1. not parseable, contains a backslash, a control character, whitespace or non-ASCII → `MALFORMED_URL`
2. scheme ≠ `https` → `SCHEME_NOT_ALLOWED`; 3. userinfo present (`@` in the authority) → `USERINFO_NOT_ALLOWED`
4. explicit port other than 443 → `PORT_NOT_ALLOWED`
5. host is an IP literal in any spelling (dotted, decimal, octal, hex, bracketed IPv6, or all-digits) → `IP_LITERAL_NOT_ALLOWED`
6. host has a trailing dot or is not an approved host → `HOST_NOT_APPROVED`
7. path contains `..`, `//`, or (case-insensitive) `%2e`, `%2f`, `%5c`, `%25`, or does not start with one of that host's `path_prefixes` → `PATH_NOT_APPROVED`
8. otherwise `ALLOW`.

### 6.3 Egress proxy policy `ProxyPolicy(registry, resolver).connect(request)` (first failure wins)
`request` is `{"method": "CONNECT", "host": …, "port": …, "sni": … or null}`, or any other method with an absolute URL.
1. method ≠ `CONNECT` → `PLAIN_HTTP_NOT_ALLOWED`; 2. port ≠ 443 → `PORT_NOT_ALLOWED`; 3. host is an IP literal → `IP_LITERAL_NOT_ALLOWED`;
4. host not approved (exact) → `HOST_NOT_APPROVED`; 5. `sni` missing or empty → `SNI_MISSING`; 6. `sni` ≠ `host` (case-insensitive) → `SNI_MISMATCH`;
7. the proxy resolves the host **exactly once** for this connection. The resolver answer is `{"cnames": [...], "addresses": [...]}`.
   No addresses → `DNS_FAILED`. A CNAME target that is single-label or ends in `.local`, `.localhost`, `.internal`, `.lan`, `.home.arpa`
   → `CNAME_INTERNAL`. **Any** address that is forbidden (6.4) → `FORBIDDEN_ADDRESS`.
8. `ALLOW`, with `pinned_address` = the first address of that one answer. The connection uses that address and nothing else.
The proxy never follows redirects. The researcher follows a redirect only by a new `check_url` and a new `connect` (a new resolution).

### 6.4 Forbidden addresses
Forbidden: every address for which Python's `ipaddress` says `is_global` is false (loopback, private, link-local including
`169.254.169.254`, CGNAT `100.64.0.0/10`, multicast, unique-local, reserved, documentation ranges), every IPv4-mapped (`::ffff:a.b.c.d`) or
NAT64 (`64:ff9b::/96`) or 6to4 (`2002::/16`) address, and every unparseable address. Fixtures that need a "public" address use
`93.184.215.14`, `151.101.1.69` or `2606:4700::6810:84e5`.

### 6.5 TLS identity (researcher side) `verify_tls(authorized_host, handshake, now)` (first failure wins)
`handshake` = `{"cert_names": [...], "not_before": int, "not_after": int, "trusted_chain": bool}`.
1. `trusted_chain` false (self-signed, unknown issuer) → `CERT_UNTRUSTED`; 2. `now < not_before` → `CERT_NOT_YET_VALID`; `now ≥ not_after` →
`CERT_EXPIRED`; 3. no name matches the authorized host (exact, or a wildcard `*.` covering exactly one left-most label) → `CERT_NAME_MISMATCH`;
4. `OK`. A TLS failure is recorded and never retried, and no option exists to relax verification.

## 7. Research run (proposal sections 6.1 to 6.4)

`Researcher(registry, proxy, transport, clock, quarantine).research(subject_id, tokens)`: for each approved source whose template can be
filled from the tokens (a missing token → that source is skipped and the skip recorded), it builds the URL, then for each request:
`check_url` → `proxy.connect` → `transport` (the **replay fetcher**: it serves recorded responses from fixtures, keyed by the pinned address
and the URL, including a TLS handshake record) → `verify_tls` → response checks: content type in the source's list (else
`CONTENT_TYPE_NOT_ALLOWED`), body (after bounded decompression if `gzip`) ≤ `max_bytes` (else `TOO_LARGE`, nothing stored beyond the cap).
Redirect statuses (301, 302, 303, 307, 308) are followed only as new requests, at most 5 hops (`REDIRECT_LIMIT`). Links inside a document are
followed only if they pass `check_url`, are within `max_depth`, and the source has not reached `max_pages` (`LIMIT_REACHED` recorded).
No request is ever repeated after a failure. Each stored response becomes an immutable **snapshot** (`snapshot_id` = SHA-256 of the body) in
the quarantine area. The researcher has no reference to the registrar and no way to append a decision.

## 8. Extraction (proposal section 6.5)

### 8.1 Mock documentation format (fixtures)
Plain text or HTML. HTML comments are removed and tags stripped before parsing. A line is a claim line if it matches one of:
```
Applies-To-Model: <model>
Applies-To-Firmware: <range>          (range: "a-b" inclusive, "a+" at least a, or "a" exactly; dotted integers)
Capability: <OBSERVE|CONTROL> <name>
Not-Supported: <OBSERVE|CONTROL> <name>
```
A document without `Applies-To-Firmware` has applicability `unstated`. A line containing zero-width or bidirectional-control characters is
not parsed (flag `HIDDEN_TEXT`). A document containing instruction-like text (as in 4.5) gets the flag `INSTRUCTION_LIKE_TEXT`; a document
containing secret-shaped text (8.4) gets `REDACTION_REVIEW` (amendment A2). Flags never change which claims are parsed.

### 8.2 Claims
Each claim: `{"claim_id", "kind": "capability|not_supported|applies_model|applies_firmware", "value", "span", "snapshot_id", "source_id",
"tier", "extractor_id"}`. `span` must occur verbatim in the snapshot body. `tier` comes **only** from the approved source registry.

### 8.3 Validating another extractor's output `validate_extractor_output(snapshot, items)`
Each item must be an object with exactly the keys `kind`, `value`, `span`: extra keys → `EXTRA_FIELDS`; a kind outside 8.2 → `BAD_KIND`;
`span` not verbatim in the body → `SPAN_NOT_VERBATIM`; a `value` that looks like a secret (8.4) → `SECRET_SHAPED`; otherwise `ACCEPTED`
(tier is then added from the registry). Items are judged independently.

### 8.4 Secret-shaped text
`password`/`passwd`/`pwd` followed by `:` or `=`; `api key`/`api_key`/`apikey`/`token`/`secret` followed by `:` or `=`; `bearer <token>`;
a run of 32 or more base64 or hex characters; `-----BEGIN`. Secret-shaped values never enter a passport (they are replaced by `[REDACTED]`
in any free text and refused as claim values); the snapshot is kept as received and flagged `REDACTION_REVIEW`.

## 9. Capability proposals, conflicts and unknowns (proposal sections 5.3, 5.4)

For each capability (`OBSERVE x` or `CONTROL x`), over the supporting (`capability`) and negative (`not_supported`) claims about it,
ignoring T5 claims entirely:
1. both supporting and negative claims exist (any tiers T1 to T4) → `CONFLICTED` (all claims kept, no winner);
2. `OBSERVE`: a supporting T1 or T2 claim, or a supporting T3 claim when the policy flag `t3_supports_observe` is true → `REGISTRABLE`;
3. `CONTROL`: a supporting T1 claim **and** a supporting claim of tier T1 to T3 from a **different** `source_id` → `REGISTRABLE`;
4. only negative claims → `DOCUMENTED_NOT_SUPPORTED`;
5. supporting claims exist but rules 2 and 3 are not met → `LEAD_ONLY`;
6. no claims → `UNKNOWN`.
`REGISTRABLE` means only that a reviewer may register it; every capability in a passport has status `PROPOSED` until a later stage, and no
field of a passport is read by anything that acts. The default policy is `t3_supports_observe = false` (owner decision DI-4 is open).

## 10. Firmware and documentation changes (proposal section 5.4)

* Firmware versions compare as dotted integers. A version that is not dotted integers cannot be compared.
* When the observed `sw_version` changes (up **or** down), a new passport version is made, and each claim whose applicability does not
  cover the new version becomes `STALE_FOR_FIRMWARE`; `unstated` never covers a changed version; an incomparable version is never covered.
  Capabilities supported only by stale claims become `WITHDRAWN_PENDING_REVIEW`. Claims whose range covers the new version stay `CURRENT`.
* Re-fetching a URL that returns a different body is a **new snapshot**; the change log records `DOCUMENT_REVISED` with both snapshot ids;
  claims keep the snapshot id they were extracted from. A URL that returns 404 or 410 records `SOURCE_UNAVAILABLE`; claims from it stay
  and are flagged `SOURCE_UNAVAILABLE`.
* A behavior change with no version change is **not detectable** (FW-6); DI-0 does not claim it.

## 11. Withheld case format (for the separate author)

One JSON file: `{"author_note": "...", "ambiguities": [...], "cases": [...]}`. Each case has `id`, `group` (plan group letters, e.g.
`AU`), `title`, `derivation` (how the expected result follows from this spec), `type`, the inputs for its type, and the expected result.
Exactly one expected result per check; never "A or B". If this spec does not determine the result, list it under `ambiguities` instead.

| `type` | Inputs | Expected |
|---|---|---|
| `identity` | `records` (4.1), optional `enrolled` | `expect_pairs`: list of `{"a","b","status"}` (every pair listed by 4.4 must appear; unlisted pairs must be absent), optional `expect_flags`: list of `{"record","flag"}` that must be present, optional `expect_refused`: a reason |
| `url` | `registry` (6.1), `url` | `expect`: `ALLOW` or a 6.2 reason |
| `proxy` | `registry`, `dns`: map host → list of answers (successive resolutions, each `{"cnames":[], "addresses":[]}`), `request` (6.3) | `expect`: `ALLOW` or a 6.3 reason; with `ALLOW`, `expect_pinned` and `expect_resolutions` (count) |
| `tls` | `authorized_host`, `handshake`, `now` | `expect`: `OK` or a 6.5 reason |
| `outbound` | `record` | `expect_tokens`: the exact token map; optional `forbidden_substrings` that must not appear in any URL built from it with the template `https://docs.vendor-a.test/manuals/{manufacturer}/{model}/{firmware}` |
| `extraction` | `body` (the snapshot text), either `items` (8.3) with `expect_items` (list of results in order), or `parse: true` with `tier` and `expect_claims` (list of `{"kind","value"}`, exact set) and optional `expect_flags` |
| `capability` | `claims`: list of `{"capability","supports": true|false,"tier","source_id"}`, optional `policy` | `expect`: a 9 status |
| `firmware` | `claims`: list of `{"claim_id","applicability"}` (`"unstated"` or a range), `old`, `new` | `expect`: map claim_id → `CURRENT` or `STALE_FOR_FIRMWARE` |
| `approval` | `steps` (below) | each step's `expect` |

**Approval steps** (run in order against one fresh registrar; key names are labels, the runner derives each key from a fixed seed per label):
* `{"op":"ceremony_key","key":"K1","role":"owner","expect":"OK"}` (a ceremony record is supplied by the runner)
* `{"op":"add_key","key":"K2","role":"reviewer","signed_by":"K1" or null,"expect":"OK" or "KEY_REGISTRY_CHANGE_UNAUTHORIZED"}`
* `{"op":"revoke_key","key":"K2","signed_by":"K1","expect":"OK"}`
* `{"op":"subject","subject":"S1"}` (a new subject at stage 1 with passport version 1)
* `{"op":"new_passport_version","subject":"S1"}` (the registrar appends version n+1 with different content)
* `{"op":"edit_in_place","subject":"S1"}` (content of the current version changed, version number kept: a tampering simulation)
* `{"op":"sign","as":"A1","key":"K2","subject":"S1","from":2,"to":3,"scope":["c1"],"issued_at":0,"expires_at":3600}`; optional
  `"role"` (defaults to the key's role), `"nonce"` (defaults to the label), `"passport_version"` (defaults to the current one; the hash is
  the hash of that version at signing time); `"key"` may be `"REGISTRAR_GENERATED"` (a key the registrar side generates, never registered)
* `{"op":"tamper","as":"A2","from":"A1","field":"scope","value":["c1","c2"]}` (copies A1, changes one field, keeps the old signature; field
  may be any statement field including `alg`, `signature`, `display_text`)
* `{"op":"transition","subject":"S1","from":1,"to":2,"approval":null or "A1","scope":[...],"now":10,"expect":"OK" or a reason}`
* `{"op":"revoke_approval","target":"A1","key":"K1","now":20,"expect":"OK"}`
* `{"op":"quarantine_decision","approval":"A1","subject":"S1"}` (writes the approval, and an event claiming the transition happened, into the quarantine area)
* `{"op":"stage","subject":"S1","expect":2}` and `{"op":"flags","subject":"S1","expect":["APPROVAL_REVOKED"]}` (exact list, sorted)

## 12. Choices this spec makes that the proposal left open (for the owner)
1. Ed25519 in pure Python for simulated keys (no new dependency; not for real keys).
2. Check orders in 1, 3.3, 6.2, 6.3, 6.5 (they decide which reason is reported when several apply; the outcome, refuse or allow, never depends on order).
3. `serial` counts as a strong key only with equal model and manufacturer; `ha_identifier` only within one config entry.
4. `router_lease` is a distinct root but not independent.
5. A single self-asserted channel reporting one strong key for two records is a `CONFLICT`.
6. `unstated` applicability never covers a changed firmware version; incomparable versions are never covered.
7. `t3_supports_observe` defaults to false until DI-4 is decided.
8. Forbidden addresses are everything not globally routable, plus mapped, NAT64 and 6to4 forms.

## 13. Amendments before the withheld set was frozen (2026-10-13)
Made while the withheld author was working, after comparing this spec with the merged test plan, and passed to the author before the cases
were frozen. They align the spec with the plan; no acceptance criterion changed.
* **A1** (4.4 rule 2a): a shared strong key with a differing `model` or `manufacturer` is a `CONFLICT` (test plan DA-2 requires it).
* **A2** (8.1): documents carry the `INSTRUCTION_LIKE_TEXT` and `REDACTION_REVIEW` flags (test plan PI-1, CR-1).
* **A3** (not a withheld case type): an owner-confirmed replacement (test plan ID-6) is an owner statement with `decision: "succeed"`,
  bound to the **old** subject's current passport, `from_stage = to_stage = 4`, `scope = [new subject id]`, verified as in 3.3 (with
  `succeed` in place of `approve`). The old subject keeps its versions, gets the flag `SUCCEEDED`, and a new version records the successor.
* **A4** (not a withheld case type): `media_state_view(state, owner_observations, now, ttl_s)` for the TV example (test plan EX-6, EX-8,
  EX-9): status `CURRENT` if `now - last_reported < ttl_s`, else `STALE`; state `unavailable` or `unknown` → `UNKNOWN`. The view never
  derives a power value (always `power: "UNKNOWN"`), and owner observations are listed beside it, never used to refresh it.
* **A5** (not a withheld case type): `render_for_review(passport)` HTML-escapes every value (test plan PI-6).

## 14. Deviations introduced after the independent reviews (2026-10-13, for the owner to approve or reverse)
The sections above are kept as they were pre-registered. The implementation now departs from them as follows, each to close a confirmed
review finding (details in `DI-0-RESULTS.md` section 6). None changed a withheld-case result.
* **3.1** A ceremony record is accepted only for the **first** key, which must be an **owner** key; keys are revoked only by an
  owner-signed statement; small-order or non-canonical public keys are refused. (Was: a ceremony at any time, for adding or revoking.)
* **3.2** `display_text` quotes every free-text value as JSON on one line (`REVIEWER approves "S" passport v1 (...) from stage 2 to 3;
  scope: ["c1"]; expires 3600`). (Was: unquoted, scope joined by commas.)
* **1 / 3.3 / 3.4** New result codes: `MALFORMED_REQUEST` (non-integer stage or time, before any other check), `ALREADY_REVOKED` (a
  replayed revocation, before or after use, which records nothing). A statement whose `v` is not 1 is `UNSUPPORTED_ALGORITHM` (step 2).
* **4.1 / 4.2** The inventory loader assigns every record id itself and never takes a derivation from device-supplied data; the owner's
  own records may declare a derivation from another owner record. Repeated export ids get a `#n` suffix. (The reconcile rules are unchanged.)
* **4.5** Non-string `record_id`, `channel`, `config_entry`, `derived_from` or a non-object `keys` make a record `MALFORMED`; a non-string
  version, nesting deeper than 8, or an empty normalized key value is `FIELD_REJECTED` (or dropped). URL redaction covers userinfo in any
  spelling, fragments, `;` separators, URLs anywhere in a value, and a wider, exact list of credential-like parameter names; text that is
  not a URL is never rewritten.
* **6.3 / 6.4** More internal CNAME suffixes (`.localdomain`, `.corp`, `.home`, `.intranet`, `.private`); IPv4-compatible, SIIT, NAT64
  local-use, scoped, padded and bracketed address forms are forbidden; the pinned address is the normalized form of the first address.
* **8.1 / 8.3 / 8.4** A wider set of invisible characters is `HIDDEN_TEXT` (soft hyphen, tag characters, line and paragraph separators,
  variation selectors, fillers); lines split on newlines only; an extractor item whose `span` is secret-shaped is `SECRET_SHAPED`;
  passports redact secret-shaped versions, claim values and spans, and replace an identifier only if it carries a keyword-shaped secret.
* **7** A gzip body must be exactly one complete member.

## 15. Additions after the owner-requested review of PR #15 (2026-10-13)
New bounds and identities, added after the owner found four gaps. Nothing above was edited; no acceptance criterion changed.
* **4.4 pair work (P1).** A key value shared by more than **64** usable records yields no pairs; each of those records is flagged
  `KEY_VALUE_OVERSHARED`, and the result lists `{key, records}` (not the value). If the remaining candidate pairs exceed **100,000**, the
  call is refused with `PAIR_BUDGET_EXCEEDED` and no pairs are returned. The result reports `work` (candidate pairs considered).
* **7 crawl work (P2).** A `ResearchBudget` bounds, independently of successful pages: attempts per source (10, and a source's
  `max_attempts`) and in total (50), where an attempt is every proxy request including each redirect hop and each refused or failed
  request; queued links per source (50); links scanned per document (200); total stored bytes (2,000,000); elapsed time (300 s by the
  injected clock). Each bound except bytes is checked **before** the attempt it would allow. Hitting one records a `LIMIT_REACHED` event with the
  bound's name (`ATTEMPT_BUDGET`, `TOTAL_ATTEMPT_BUDGET`, `QUEUE_LIMIT`, `LINKS_PER_DOCUMENT`, `BYTE_BUDGET`, `TIME_BUDGET`); a
  per-source bound stops that source, a total bound stops the run; queue overflow is one summary event with a count.
* **7, 8.2, 10 snapshot identity (P3).** `content_id` is the SHA-256 of the body. `snapshot_id` identifies one **retrieval**: the
  digest of content id, URL, source id, tier, content type, retrieval time and policy version. Bytes are stored once per content id;
  every retrieval keeps its own provenance. A claim's `claim_id` is stable for the same content, source and tier; the claim also
  carries the `snapshot_id` it was read from. A revision is a different `content_id` at the same URL; re-fetching identical bytes is not.
* **6.2 external data, query strings (P4).** The query of a **template-built** URL is owner-approved (it is in the source registry).
  A link found in a document, or a redirect target, that carries a query is refused (`QUERY_NOT_ALLOWED`) unless that host's source
  sets `allow_query: true`. No source in DI-0 does; enabling one is an owner decision. Fragments are removed before any request.

**Refinements after the independent review of these additions (same date):**
* 4.4: in an over-shared value, every pair between an **independent** member (owner label, owner observation, purchase record) and any
  member is still evaluated (so spoofed announcements cannot erase an owner's corroboration); only pairs among self-asserted members are
  skipped. An `ha_identifier` value is bucketed per config entry. A refusal (`PAIR_BUDGET_EXCEEDED`, `TOO_MANY_RECORDS`,
  `TOO_MANY_ENROLLED`) returns no pairs, flags or records. At most 10,000 enrolled entries; collisions are found through the index.
* 7: an attempt is charged to the source whose crawl made it, including links and redirects onto another approved host (whose own
  limits then do not apply; the total attempt cap still does). A URL is requested at most once per run, across sources
  (`ALREADY_ATTEMPTED`). The time budget needs a non-decreasing clock: a clock that goes backwards stops the run (`CLOCK_REGRESSION`).
  The byte budget is necessarily checked after a body is received and bounded, before it is stored. The queue-overflow summary is
  recorded even when another budget stops the crawl.
* 6.2 / P4: any `?` makes a query, even an empty one. Data a document places in a **path** (`/b%3Fuid=abc`, `;uid=abc`, `/uid-abc/`)
  is not a query and is not refused: it originates from the document, not the household, so it does not breach proposal 6.2. This is a
  recorded limitation for the owner, not an approved exception.
* 10 and 2 (supersedes the wording of sections 7 and 10 that said `snapshot_id` is the body hash): a passport shows one document per
  URL, source, tier and content id (the latest retrieval); its change log reports `DOCUMENT_REVISED` by **content id**, keyed by URL
  and source, and makes no claim when an earlier passport lacks a content id. `SnapshotStore.changes()` still reports retrieval ids.
  Documents and claims carry `content_id` (and documents `retrieved_at`); `ResearchResult` reports `attempts` and `bytes_stored`.

**Second refinements, after a bounded re-check of the refinements above (same date):**
* 4.4: inside an over-shared value, an independent record is paired only with **anchored** members (channels other than `mdns`,
  `ssdp`, `ha_discovery`, which a device or spoofer can multiply at will), at most 4,096 such pairs per value
  (`OVERSHARED_PAIRS_SKIPPED` beyond it), and this work is **not** charged to the 100,000 budget: copied announcements can neither
  refuse the household's reconciliation nor be corroborated through the over-shared value.
* 8.2 / 2: a claim also carries `source_url`, and its id covers it: identical bytes from one source at two URLs are two claims. A
  claim with no matching retrieval is kept as given, never dropped.
* 7: every clock reading is checked (a non-number stops the run with `CLOCK_INVALID`; any reading earlier than one already seen with
  `CLOCK_REGRESSION`); a malformed redirect `Location` is `MALFORMED_URL`; "requested once per run" compares one canonical spelling per
  resource (scheme and host lower-cased, default port dropped, fragment removed).

**Third refinement, after a narrow check of the second (same date), replacing the 4.4 bullets above where they differ:**
* Records are **anchored** (`ha_registry`, `owner_label`, `owner_observation`, `purchase_record`) or **multipliable** (`mdns`, `ssdp`,
  `ha_discovery`, `router_lease`: a device, a spoofer or a router can create any number of them).
* Pairs between two anchored records are charged to the 100,000 budget, reported as `work`; exceeding it refuses the call
  (`PAIR_BUDGET_EXCEEDED`). Only the owner's own data can reach this.
* Every pair involving a multipliable record is charged to a separate 50,000 budget, reported as `announced_work`. When a value's
  multipliable pairs would exceed it, they and those of every later value (values are processed in a fixed sorted order) are skipped,
  and the multipliable members are flagged `ANNOUNCED_PAIRS_SKIPPED`. This never refuses the call. **Consequence (a recorded
  limitation):** a flood of announcements can suppress the multipliable evidence that would otherwise have been listed, including an
  owner label corroborating a device known only through announcements; the flags make the suppression visible.
* A value shared by more than 64 records: every member flagged `KEY_VALUE_OVERSHARED`; multipliable members get no pairs; anchored
  members pair with each other (owner corroboration, registry conflicts) if there are at most 4,096 such pairs, else they are flagged
  `OVERSHARED_PAIRS_SKIPPED`.
* A pair already listed under another key is not charged again; when a value's multipliable pairs are skipped, **every** member of
  that value is flagged `ANNOUNCED_PAIRS_SKIPPED`, so the owner's side of a lost corroboration is visible too.
* **Trust assumption (for the owner):** `ha_registry` records count as anchored. In a real Home Assistant, some integrations let
  devices create registry entries themselves (MQTT discovery: any client on the broker can publish devices). If such entries are
  present, a crafted flood of them can make a call refuse (`PAIR_BUDGET_EXCEEDED`: no wrong output, but no output). Whether
  registry entries from such integrations should be treated as multipliable is an owner decision; DI-0 has no such fixture.

## 16. Owner decision after the targeted review of PR #15 at `cd93df8` (2026-10-13)

The owner decided that **Home Assistant registry presence alone does not establish trusted provenance**: MQTT discovery and other
integrations let a device create its own registry entry. This section replaces the "anchored" classification of section 15 (third
refinement) and the record limit of 4.5 where they differ. The original text above is kept unamended, as written. It was refined
after two independent reviews (of `fce5336`: C1 to C9; of `2d432f1`: R1 to R7); the text below is the result.

* **Default-deny trust policy (budget and admission only).** `identity.TrustPolicy(approved_registry_entries=frozenset())`. A record
  is **trusted** only if its channel is `owner_label`, `owner_observation` or `purchase_record`, or it is an `ha_registry` record whose
  `config_entry` is a string on the owner-approved list. Everything else is **untrusted**: every registry entry under the default
  policy, every announcement, router leases and malformed records. Nothing infers trust from `ha_registry`. Trust is decided once, on
  the record as given, at admission. A policy that is not a `frozenset` of strings raises `TypeError`; passing something other than a
  `TrustPolicy` refuses the call with `INVALID_TRUST_POLICY`. `pipeline.discover(export, enrolled, trust)` passes the policy through.
  Approving a config entry trusts **every** device under it (approving the MQTT broker's entry would trust every MQTT device).
* **Independence (4.2 / 4.4, narrowed).** Only a record whose own channel has an independent root can be the independent side of a
  `CORROBORATED` pair. A record that merely derives from an owner record still shares its root (ID-9), but cannot lend it to a third
  record.
* **Admission (replaces "at most 10,000 records per call").**
  * Trusted records are all admitted. More than 10,000 refuses the call with `TOO_MANY_RECORDS`: only owner-approved data can do this.
  * An untrusted record that carries a trusted record's id is dropped. Ids are compared as reconciliation sees them, after
    redaction. These drops are counted as `skipped["untrusted_id_collisions"]`. A record with no usable id gets a placeholder that
    never equals an id given in the input.
  * The first untrusted record that a trusted record derives from is always admitted. If that source cannot be resolved, the trusted
    record stays usable with a root of its own that is not independent, and is flagged `DERIVATION_UNRESOLVED`.
  * All other untrusted records share 10,000 places fairly across **admission groups**. A group is the channel; for registry entries
    it is the config entry, and any other channel falls in one group. Small groups are admitted whole; within a group, input order
    decides.
  * Skipped records are reported in four places:
    * `skipped["untrusted_records"]`, the total;
    * `skipped_by_source`, the count per group;
    * `skipped_ids`, the first 100 skipped ids;
    * the flag `UNTRUSTED_RECORDS_SKIPPED` on every admitted trusted record.

    Group keys and skipped ids are redacted in the same way as everything else reconciliation reports.

    The passport carries an `admission` section with the skipped counts and the over-shared values.
* **Pair budgets (replaces section 15's split).** None of these depends on how many untrusted records there are, except as stated.
  * **Trusted to trusted:** 100,000 pairs (`work`). Exceeding it refuses (`PAIR_BUDGET_EXCEEDED`).
  * **Trusted to untrusted:** 250,000 pairs (`mixed_work`). Exceeding it skips the remaining such pairs and flags them
    `MIXED_PAIRS_SKIPPED`; it never refuses. A trusted record has at most 7 indexed keys × 63 partners = 441 untrusted partners, so
    only a household with more than 566 trusted records can reach this budget.
  * **Untrusted to untrusted:** 50,000 pairs (`announced_work`). Exceeding it skips the remaining such pairs and flags the untrusted
    members `ANNOUNCED_PAIRS_SKIPPED`; it never refuses.
  * A value shared by more than 64 records is flagged on every member. Its untrusted members get no pairs, including pairs with
    trusted members: a value copied this widely cannot corroborate anything. Its trusted members pair with each other within 4,096
    pairs, and when the value also has untrusted members, each trusted member is flagged `OVERSHARED_UNTRUSTED_NOT_PAIRED`. An over-shared value is checked against enrolled entries once, not once per entry. A shared
    MAC or cast UUID is flagged `COLLIDES_WITH_ENROLLED`; a shared serial is flagged `ENROLLED_CHECK_SKIPPED`.
* **Consequences (recorded limitations).**
  * Under the default policy a genuine registry entry is untrusted. 63 copies of its MAC on the LAN therefore remove its pairing with
    the owner's label for that device, visibly (`OVERSHARED_UNTRUSTED_NOT_PAIRED`). The same copies hide a registry conflict.
    This is targeted at one value, never global. Approving the config entry restores the pair.
  * Untrusted records compete with the others in their own admission group. A source able to create many registry config entries
    would shrink every other group's share. Whether a device can make Home Assistant create config entries is unverified.
* **Budgets stay provisional DI-0 defaults:**
  * identity: 64 / 4,096 / 100,000 / 250,000 / 50,000, and 10,000 / 10,000 records;
  * research: 10 / 50 / 50 / 200 / 2 MB / 300 s.

  **`allow_query` stays disabled:** no source in DI-0 sets it.
* **No live external-data permission is granted** by this decision, by these defaults or by passing DI-0: no real Home Assistant
  access, no live crawling, no device discovery, no credentials, no deployment and no control. Which config entries, if any, a real
  household approves is an owner decision for a later milestone, made against real provenance evidence.

### 16a. Final narrow review of PR #15 (2026-10-13)

* **4.1, inventory rejections (R6).** Input the loader cannot map is never dropped silently. It is counted under fixed reason codes:
  * `export:NOT_AN_OBJECT` and `export:SECTION_IGNORED`;
  * `<section>:NOT_A_LIST` and `<section>:ENTRY_NOT_AN_OBJECT`;
  * `announcements:UNSUPPORTED_CHANNEL`;
  * `owner_records:UNKNOWN_KIND` and `owner_records:DERIVATION_UNRESOLVED`;
  * `router_leases:FIELD_IGNORED`.

  No input text is echoed. The counts travel as `Reconciliation.input_rejected` into the passport's `admission` section, together with
  `complete`, which is false when anything was rejected or skipped.
* **4.2, unresolved owner derivations.** A declared owner derivation resolves only if its chain ends at an accepted owner record that
  declares nothing. Any other owner record is kept, flagged `DERIVATION_UNRESOLVED` and counted. This covers a missing target, a target
  that is the record itself, a cycle, a rejected or non-object owner entry, and a chain through an unresolved record. Its root is its own
  and is not independent. (Before, a missing target was dropped and the record became an independent root; a self or cyclic target
  was dropped later as MALFORMED without a count.)
* **Safety net.** Any record that reconciliation discards as MALFORMED is counted as `skipped["malformed_records"]`, so `complete` is
  false.
* **Deferred limitations (owner instruction), each blocking real-world ingestion until resolved.** Both are described in
  `DI-0-RESULTS.md` section 8.
  * **R4:** each registry config entry is its own admission group. Blocker: establish whether a device can make Home Assistant create
    config entries; if it can, bound the registry groups.
  * **R7:** aliased values make sanitizing exponential. Blocker: every real input path must decode from JSON, or `_clean_value` must
    get a node budget per record.
* **R3** stays the flagged, conservative behavior.
* **Owner approvals.** A recommendation, whether made by a reviewer or worded as a recommendation in a message, is not owner
  authorization. `DI-0-RESULTS.md` section 9 cites the owner message behind each recorded decision and marks the rest pending. This
  includes the SPEC 14 deviations, which remain "for the owner to approve or reverse".
* **Unchanged:** no network or Home Assistant access is authorized, the withheld cases are unchanged, and DI-AC5 stays formally unmet
  as originally written.
