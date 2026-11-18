# R0-PR1 results: HA sender and signing (offline)

**Status: proposed, 2026-11-18 America/Chicago.** This builds R0-PR1 as scoped in
[`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md) section 9, on `main` at `4b39b35`.

**What was used:**
- Offline only: synthetic fixtures and throwaway test keys.
- No Home Assistant, network, Mac, VM or household data.

**Not wired into GUPPI:**
- no receiver
- no kernel registration
- the gate file is untouched

**This authorizes nothing live.**

**Owner choices.** The owner confirmed "Defaults OK for all 14 GUPPI setup choices" (2026-11-18, 1:45 PM CT), so C1 to C14 are
the spec's section 10 defaults.
- The ones this PR uses are in `src/guppi/r0/defaults.py`: C4 heartbeat 5 min, C8 raw unlisted states off, and the receiver
  limits.
- The C14 gate-file `owner_exceptions` entry is still the owner's to write, and this PR does not add it.

## 1. What is in it

| File | What |
|---|---|
| `src/guppi/r0/ha/guppi_r0_package.yaml` | The HA package. It is written as JSON, which is also valid YAML:<br>- two fixed `shell_command`s, `python3 /config/guppi_r0/push.py <kind> {{ states('media_player.example_tv') }}`<br>- one automation: `mode: queued`, `max: 10`, a state trigger with `to: null`, a `/5` time_pattern heartbeat, and `condition: trigger` routing<br>- no `data`, `variables`, `response_variable` or `target`, and no other template<br>Placeholders only. |
| `src/guppi/r0/ha/push.py` | The sender, standard library only, copied to HA as one file:<br>- argv must be exactly `[kind, state]`<br>- the key (32 bytes) and the config come from owner-only, non-symlink files<br>- its own locked, fsynced counter, with epoch plus seq<br>- the body bytes are built once, signed with a true HMAC-SHA256, and those same bytes are sent<br>- one POST, 5 s timeout, no retry, no proxy, no redirects<br>- prints only one fixed word on failure |
| `src/guppi/r0/verify.py` | The receiver-side verifier as pure functions, following spec 3.3's order. Nothing is parsed before the signature check. |
| `src/guppi/r0/ha_lint.py` | The package lint (R0-TV-24, and the static half of R0-TV-25) and the render model used by the chain fixture |
| `src/guppi/r0/defaults.py` | The owner-choice defaults, in one place |
| `tests/device_intelligence/r0/fixtures/sender_golden.json` | The golden template → rendered command → argv → exact body bytes and signature. The body was written by hand and the signature computed outside `push.py` before `push.py` existed. Throwaway key: bytes 0x00..0x1f |
| `tests/device_intelligence/r0/fixtures/withheld_commitment.json` | Bedrock's withheld set WH-01..WH-15, sha256 `9cd49487…1bcd9`. Not read; it runs in R0-PR3 |

## 2. Spec test map

| Spec id | Test(s) |
|---|---|
| R0-TV-5 | `test_r0_verify.py::test_r0_tv_5_other_entity_dropped` |
| R0-TV-6 | `test_r0_tv_6_extra_or_missing_key`, `test_r0_tv_6_non_object_is_keys`, `test_wrong_format_version` |
| R0-TV-7 | `test_r0_tv_7_signature_header_cases`, `test_r0_tv_7_compare_is_constant_time`, `test_r0_tv_7_signature_checked_before_any_parse` |
| R0-TV-8 | `test_r0_tv_8_*` (replay, sequence, one new epoch, `second_epoch`, the 48 h hash window), `test_dropped_bodies_do_not_advance_state`, `test_replay_hash_kept_for_exactly_the_window` |
| R0-TV-9 | `test_r0_tv_9_clock`, `test_flags_combine_in_a_fixed_order`, `test_windows_are_parameters` |
| R0-TV-13 | `test_r0_tv_13_too_large_rate_and_not_json`, `test_r0_tv_13_rate_is_checked_before_hmac`, `test_rate_counter_helper`, `test_rate_window_edges` |
| R0-TV-15 (sender half) | `test_r0_sender.py::test_bad_key_refused_without_sending`, `test_symlinked_key_refused`, `test_key_directory_refused`, `test_bad_config_refused_without_sending` |
| R0-TV-21 | `test_r0_secrets_and_commitment.py::test_r0_tv_21_*` |
| R0-TV-24 | `test_r0_ha_package.py::test_r0_tv_24_*` (the shipped package is clean; 20 named rule mutations each fire) |
| R0-TV-25 | `test_r0_tv_25_only_the_exact_function_call_form_passes` (18 bad templates), `test_r0_tv_25_no_variable_can_reach_the_command`, `test_r0_tv_25_a_render_that_is_not_one_clean_token_sends_nothing` (see deviation 1) |
| R0-TV-26 | `test_r0_tv_26_golden_body_and_signature`, `test_r0_tv_26_signed_bytes_are_the_sent_bytes`, `test_r0_tv_26_the_body_is_built_once`, `test_r0_tv_26_sent_at_and_seq_come_from_the_script`, `test_r0_tv_26_template_to_request_chain`; plus the argv, counter, send and quiet-output tests |
| R0-TV-28 | `test_r0_tv_28_strict_json` (duplicate keys, NaN, Infinity, BOM, bad UTF-8, empty), `test_r0_tv_28_seq_strict_int`, `test_r0_tv_28_seq_bounds_accepted`, `test_other_types`, `test_sent_at_needs_six_fraction_digits` |
| Section 8.1 | `test_withheld_commitment_matches_the_spec` |

**Test counts:**
- 253 R0 tests.
- 16 of them were added after the mutation pass, marked in the files.
- The red-first commit `3f8cb0c` came before any implementation.

## 3. Mutation pass

The mutator was mechanical, AST-based and kept outside the repo. It applied every applicable mutation in the signing and validation
functions of `push.py` and `verify.py`:
- comparison swaps
- and/or flips
- dropped `not`
- integer constants ±1
- `if` forced true or false
- `raise` or `return _drop(...)` replaced by `pass`
- dropped keyword arguments
- dropped call statements

Each mutant ran the R0 tests under `unshare -rn`.

**First run:**
- 269 mutants: 233 killed (1 by timeout), 36 survived.
- Some survivors were a runner artifact: the dropped-keyword mutations on `json.dumps(...).encode()` hit the outer call, so they were
  never applied. The runner was fixed and those mutants re-ran.
- The real gaps found were:
  - a key with only the other-execute bit set
  - the config size boundary
  - an invalid IPv4 octet
  - port bounds
  - a symlinked counter file
  - duplicate keys in the counter file
  - seq 0
  - truncating a longer old counter file
  - fsync
  - rate window edges
  - a 1-digit fraction in `sent_at`
  - the exact 48 h replay boundary
- 16 tests were added for those gaps.

**Final run:** 269 mutants, **254 killed** (one of them by timeout: a dropped `os.close` holds the lock, so the next run blocks),
**15 survived, all judged equivalent**:

| Survivor | Why it is equivalent |
|---|---|
| `os.read` buffer sizes ±1 (4: `read_owner_only` and `next_seq`, each +1 and −1) | Files are size-checked first and are far smaller than the buffer |
| `read_owner_only` drops `os.close` | A descriptor leak in a short-lived process, with no observable effect |
| `ensure_ascii` dropped in `build_body` | Every field is regex-limited to ASCII, and `.encode("ascii")` follows |
| `sort_keys` dropped in the counter file | The counter file's key order is never compared |
| `ftruncate(fd, 0)` → `ftruncate(fd, 1)` | The kept byte is always `{`, which the write overwrites |
| Request `method="POST"` dropped | urllib uses POST when `data` is set |
| `response.close()` dropped | No observable effect in a one-shot process |
| `headers[0]` → `headers[-1]` (2) | Only reached when there is exactly one header |
| Default `requests_last_minute` 0 → ±1 (2) | A default parameter; the receiver always passes it |
| `resets += 1` → `+= 2` | Only `resets >= 1` is ever tested |

## 4. Deviations from the spec (decided here, recorded)

1. **R0-TV-25's runtime half is not in CI.**
   - Jinja2 is not a CI dependency, and the offline rules forbid installing it.
   - In CI:
     - an exact-form lint: the only Jinja is the two literal `states('<entity>')` calls
     - no data, variables or response anywhere
     - `push.py` refuses any render that is not one well-shaped token
   - The runtime shadowing check (data `{"states": ...}` must make the render fail) stays a go-live check on the owner's real
     instance, as spec section 11 step 5 already lists.
2. **The package is JSON-in-YAML.** The spec showed block-style YAML. JSON is valid YAML and lets the standard library lint exactly
   what HA loads. A local cross-check with PyYAML 6.0.3 (`yaml.safe_load == json.loads`) agreed; it is not in CI.
3. **No template in the automation.** The spec's sketch routed on `{{ trigger.id == 'change' }}`; the package uses HA's
   `condition: trigger` instead, so the automation has zero templates.
4. **Additions beyond the spec:**
   - Config checks: the URL must be `http://<IPv4>:<port>/path` and not unspecified or multicast; the entity must be one
     `media_player`.
   - The sender uses no proxy and follows no redirects.
   - A damaged counter file fails closed instead of minting a new epoch.
   - Failure words: `argv`, `key`, `config`, `seq`, `send`, `error`, each with its own exit code.
5. **Test location.** The tests live in `tests/device_intelligence/r0/`, not `tests/r0/`. The existing test
   `tests/everyday/test_cases_integrity.py` (F8) allows a later milestone to add test files only under `tests/device_intelligence/`,
   and it was not edited. A side effect is that every R0 test also runs under the DI-0 offline audit hook (no socket, process or URL
   open).
6. **Header case.** urllib sends `X-guppi-r0-sig`. HTTP header names are case-insensitive, so the receiver (R0-PR2) must collect
   that header case-insensitively.
7. **RATE is computed by the receiver.** The verifier takes the trailing-minute count as an input
   (`requests_in_last_minute` helper). The receiver keeps the request times (R0-PR2).

## 5. Assumptions still needing go-live checks (spec section 11)

- `python3` is on the PATH of HA's `homeassistant` container.
- HA renders `shell_command` templates with action data as variables, so data can shadow `states` but cannot make it callable.
  The runtime shadowing test is repeated once on the real instance.
- HA loads the JSON-form package as YAML.
- HA backups include `/config`, so they include `r0.key`. Add-ons that map `/config` can read it.
- The HA container can reach the host-only address, and only the host and HA VM are on that network.

## 6. Known limits

- The render model in `ha_lint.render_model` is a model of HA's rendering, valid only for the exact form the lint enforces.
- The verifier holds replay state in memory. Persistence across receiver runs and SEQ_RESET wording are R0-PR2 and R0-PR3.
- The secret scan covers R0 files for tokens, PEM blocks and unknown 64-hex values, and the whole repo for key and secrets
  filenames. Synthetic JWTs already in DI tests are outside its scope.
- Mutation coverage is limited to `push.py` and `verify.py` signing and validation. The lint is covered by its named rule mutations
  instead.
