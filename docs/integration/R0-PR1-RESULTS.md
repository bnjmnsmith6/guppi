# R0-PR1 results: HA sender and signing (offline)

**Status: proposed, 2026-11-18 America/Chicago.** This builds R0-PR1 as scoped in
[`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md) section 9, on `main` at `4b39b35`.

**Revised after Bedrock's red-team of head `04cd4d3` (verdict: merge after fixes).** All 9 must-fixes and the should-fixes that
belong in PR1 are applied; the table is in section 7.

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
| `src/guppi/r0/ha/guppi_r0_package.yaml` | The HA package. It is written as JSON, which is also valid YAML:<br>- two fixed `shell_command`s, `python3 -I -S /config/guppi_r0/push.py <kind> media_player.example_tv {{ states('media_player.example_tv') }}`<br>- one automation: `mode: queued`, `max: 10`, a state trigger with `to: null`, a `/5` time_pattern heartbeat, and `condition: trigger` routing<br>- no `data`, `variables`, `response_variable` or `target`, and no other template<br>Placeholders only. |
| `src/guppi/r0/ha/push.py` | The sender, standard library only, copied to HA as one file:<br>- argv must be exactly `[kind, entity, state]`, and the entity must equal config.json's<br>- the key (32 bytes) and the config come from owner-mode, non-symlink, regular files of at most 4096 bytes (checked before and after reading)<br>- its own counter: under a lock file, written to a temp file, fsynced, renamed over `seq.json`, directory fsynced; a missing file mints a new epoch, an empty or damaged one refuses<br>- the receiver URL must be a private, non-loopback, non-broadcast IPv4<br>- the body bytes are built once, signed with a true HMAC-SHA256, and those same bytes are sent<br>- one POST, 5 s timeout, no retry, no proxy, no redirects<br>- prints only one fixed word on failure<br>- run as `python3 -I -S`, so nothing planted beside it or in site directories is imported |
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
| R0-TV-7 | `test_r0_tv_7_signature_header_cases`, `test_r0_tv_7_compare_is_constant_time`, `test_mf3_compare_is_hmac_compare_digest`, `test_r0_tv_7_signature_checked_before_any_parse` |
| R0-TV-8 | `test_r0_tv_8_*` (replay, sequence, one new epoch, `second_epoch`, the 48 h hash window), `test_dropped_bodies_do_not_advance_state`, `test_replay_hash_kept_for_exactly_the_window` |
| R0-TV-9 | `test_r0_tv_9_clock`, `test_mf5_future_bound`, `test_mf5_future_dated_body_cannot_replay_after_the_hash_window`, `test_flags_combine_in_a_fixed_order`, `test_windows_are_parameters` |
| R0-TV-13 | `test_r0_tv_13_too_large_rate_and_not_json`, `test_r0_tv_13_rate_is_checked_before_hmac`, `test_rate_counter_helper`, `test_rate_window_edges` |
| R0-TV-15 (sender half) | `test_r0_sender.py::test_bad_key_refused_without_sending`, `test_symlinked_key_refused`, `test_key_directory_refused`, `test_bad_config_refused_without_sending` |
| R0-TV-21 | `test_r0_secrets_and_commitment.py::test_r0_tv_21_*` |
| R0-TV-24 | `test_r0_ha_package.py::test_r0_tv_24_*` (the shipped package is clean; 20 named rule mutations each fire) |
| R0-TV-25 | **Open until go-live.** Static half in CI: `test_r0_tv_25_only_the_exact_function_call_form_passes` (22 bad templates), `test_r0_tv_25_no_variable_can_reach_the_command`, `test_r0_tv_25_a_render_that_is_not_one_clean_token_sends_nothing`. Runtime half: `optional/check_r0_jinja_runtime.py`, run locally, not in CI (deviation 1). The go-live script in section 5 closes it |
| R0-TV-26 | `test_r0_tv_26_golden_body_and_signature`, `test_r0_tv_26_signed_bytes_are_the_sent_bytes`, `test_r0_tv_26_the_body_is_built_once`, `test_r0_tv_26_sent_at_and_seq_come_from_the_script`, `test_r0_tv_26_template_to_request_chain`; plus the argv, counter, send and quiet-output tests |
| R0-TV-28 | `test_r0_tv_28_strict_json` (duplicate keys, NaN, Infinity, BOM, bad UTF-8, empty), `test_r0_tv_28_seq_strict_int`, `test_r0_tv_28_seq_bounds_accepted`, `test_other_types`, `test_sent_at_needs_six_fraction_digits` |
| Section 8.1 | `test_withheld_commitment_matches_the_spec` |

**Test counts:**
- 329 R0 tests collected in CI (253 before the re-check fixes).
- 144 local-only optional checks in `tests/device_intelligence/r0/optional/` (not collected in CI, see deviation 1).
- Red-first commits came before each implementation: `3f8cb0c` (first build), `408dc2b` (must-fixes), and the mutation pass 2
  kill tests before `_drop`'s reason check.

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

**Final run of pass 1:** 269 mutants, 254 killed (one by timeout), 15 survived.

**Correction (Bedrock re-check).** The first version of this section called all 15 survivors equivalent. **That was wrong: 7 were
killable.** Bedrock killed each with a probe:

| Pass 1 survivor | Was it equivalent? | Now |
|---|---|---|
| `read_owner_only` drops `os.close` | No | killed by `test_mf4_no_descriptor_leaks` (counts `/proc/self/fd`) |
| `next_seq` read size `+1` → `+0` | No, a real bug: `next_seq` had no size check, so a 4097-byte counter was accepted | size checked before (fstat) and after reading; pinned by `test_mf2_*` |
| `next_seq` read size `+1` → `+2` | No, same bug | same fix; with both checks in place this mutant is now equivalent (see below) |
| `response.close()` dropped | No (observable while a reference is held) | killed by `test_mf4_response_is_closed` |
| Default `requests_last_minute` 0 → 1 | No | the argument is now required (no default); `test_mf4_rate_count_is_required`, `test_mf4_rate_limit_one` |
| Default `requests_last_minute` 0 → −1 | No | the site no longer exists |
| `resets += 1` → `+= 2` | No | killed by `test_mf4_one_reset_is_counted_once` |

The other 8 were equivalent. The `ftruncate` site no longer exists (the counter is now written to a temp file and renamed).

### Pass 2 (after the re-check)

The mutator (`mutate2.py`, shipped in Bedrock's re-check pack, relative paths) now also mutates **module level**: every int in a
top-level assignment ±1, regex and string edits, each member dropped from a set or tuple, and the `_compare = hmac.compare_digest`
binding replaced by `lambda a, b: a == b`. It covers `push.py`, `verify.py`, `defaults.py` and `ha_lint.py`'s module constants, and
adds `a - b` → `b - a` swaps inside functions.

- First pass 2 run: 494 mutants, 425 killed, **69 survived**. The new module-level operators exposed real gaps: the post-read checks
  were never exercised per file (the key length check hid them), the new counter's start value, the lock file's mode and symlink
  refusal, upper-case epochs, entity and port regex bounds, `BASE_DIR`, the unused `REASONS` tuple, and lint diagnostics.
- Kill tests were added red first (`test_mut2_*`). Two code changes: `_drop` now refuses a reason outside `REASONS`, and
  `render_model` builds the command from the matched groups (the redundant `EXPRESSION_RE` is gone).
- **Final pass 2 run: 491 mutants, 480 killed (1 by timeout), 11 survived, all equivalent:**

| Survivor | Why it is equivalent |
|---|---|
| `os.read` size `MAX_FILE + 1` → `+ 2` (2: `read_owner_only`, `next_seq`) | Any read longer than `MAX_FILE` is refused after reading, so reading 2 extra bytes refuses the same files |
| `sort_keys` dropped in the counter file | The dict is built as `epoch, seq`, already sorted, so the bytes are identical |
| `ensure_ascii` dropped in `build_body` | `True` is json's default; the bytes are identical |
| `method="POST"` dropped | urllib uses POST when `data` is set |
| `URL_RE` host `{7,15}` → `{7,16}` | No valid dotted IPv4 is 16 characters, and `ipaddress` refuses leading zeros |
| `COMMAND_RE` argv-entity group widened (3: length, `.`, unescaped `.`) | The lint and `render_model` both require the argv entity to equal the template entity, whose group is unchanged |
| `headers[0]` → `headers[-1]` (2) | Guarded by `len(headers) == 1` on the same line |

Bedrock's `MAX_FILE` 4096 → 65536 and `_compare` → `==` mutants are both killed now (`test_mf4_constants_pinned`,
`test_mf3_compare_is_hmac_compare_digest`).

## 4. Deviations from the spec (decided here, recorded)

1. **R0-TV-25's runtime half is not in CI. R0-TV-25 stays open until go-live.**
   - CI installs only pytest and pyflakes, and `.github/workflows/tests.yml` is owner-only. Adding Jinja2 to CI is an **owner
     decision**, so this PR does not do it. Bedrock suggested `pytest.importorskip`; that cannot go in CI as is, because CI fails on
     any skipped test.
   - Instead, `tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py` runs the spec's three payloads (and 11 more) against
     both commands in a Jinja2 `ImmutableSandboxedEnvironment` with an HA-like callable `states`. The file name does not match
     `test_*.py`, so CI never collects it; it runs when named explicitly, with the pinned, hash-checked packages in
     `optional/requirements-r0-optional.txt` (jinja2 3.1.6, MarkupSafe 3.0.2).
   - **Local run, 2026-11-18:** all 144 optional checks passed (Python 3.11, offline under `unshare -rn`, packages installed with
     `--no-index --require-hashes` from a download of public PyPI wheels). Shadowing data (`{"states": "paused"}` and the nested
     form) makes the render raise; `{"x": 1}` renders the real state; no data value reaches the output.
   - ASSUMPTION: the model of HA's environment. HA's real `states` is an `AllStates` object that the sandbox must treat as callable.
     The model overrides `is_safe_callable` for it. A first version without that override passed **vacuously** (the sandbox refused
     every render, so even the real state never rendered); positive controls now fail if that happens again.
   - In CI: the exact-form lint, no data or variables anywhere, and `push.py` refuses any render that is not one well-shaped token.
2. **The package is JSON-in-YAML.** JSON is valid YAML, and the standard library lints exactly that.
   - Bedrock found 4 inputs that PyYAML and json read differently: `1e3`, a `\ud83d\ude00` surrogate escape, a tab in a flow map,
     and a duplicate key.
   - The lint now refuses floats and any `\u` escape, and already refused duplicate keys and non-ASCII. A tab in a flow map fails
     the lint's own whitespace rules.
   - `optional/check_r0_yaml_parity.py` (PyYAML 6.0.2, pinned and hash-checked) checks that the shipped file parses identically,
     that each disagreement is real under PyYAML, and that the lint refuses each one. Local only, like deviation 1; passed
     2026-11-18.
   - HA's own config check is on the go-live list.
3. **No template in the automation.** The package uses HA's `condition: trigger`, not the spec's `{{ trigger.id == 'change' }}`.
4. **Additions beyond the spec:**
   - Config checks: the URL must be `http://<IPv4>:<port>/path`, the address private, not loopback, link-local, broadcast,
     unspecified or multicast; the entity must be one `media_player`.
   - The sender uses no proxy and follows no redirects.
   - **Correction:** the first version said "a damaged counter file fails closed". That was false for an empty file, which silently
     minted a new epoch (a crash between `ftruncate` and `write` could leave one). Now the counter is written atomically, a new
     epoch is minted only when `seq.json` does not exist, and an empty, oversize, non-regular or symlinked one refuses with `seq`.
     Absence is decided under the lock, so `O_EXCL` is not needed.
   - Failure words: `argv`, `key`, `config`, `seq`, `entity`, `send`, `error`, each with its own exit code.
5. **Test location.** The tests live in `tests/device_intelligence/r0/` because F8 allows new test files only there.
6. **Header case.** urllib sends `X-guppi-r0-sig`. The R0-PR2 receiver must collect every signature header case-insensitively, or
   "exactly one header" is not enforced.
7. **RATE is computed by the receiver.** The verifier takes the trailing-minute count as a **required** argument (the first version
   defaulted it to 0, which failed open).
8. **The golden fixture is hand-written.** Spec section 9 says it is "generated by the sender". Here the body was written by hand
   and the signature computed outside `push.py`, before `push.py` existed, which is stronger. The re-check changed only the
   template, rendered command and argv; the body and signature are unchanged.
9. **The future is bounded (changes spec 3.3 step 11).** The spec only flags `CLOCK_AHEAD`. Bedrock showed that a body dated 7 days
   ahead was accepted, and accepted again by a fresh receiver after the 48 h hash window. Now `sent_at` more than 10 minutes after
   receipt (`defaults.AHEAD_MAX`) is `CLOCK_SKEW`; from 60 s up to 10 min it is accepted with `CLOCK_AHEAD`. 10 minutes mirrors the
   past skew window and stays below the 12-minute currency limit (spec 4.1: two 5-minute heartbeats, C4, plus slack).
10. **The argv carries the entity.** Spec 3.2's command had only kind and state. The entity literal is now in argv, the lint requires
    it to equal the template's entity, and `push.py` refuses (`entity`, exit 7, before any counter use) unless it equals
    config.json's entity.

## 5. Assumptions and go-live checks (spec section 11)

Assumptions (from memory of HA, not checked):
- `python3` is on the PATH of HA's `homeassistant` container, and `-I -S` works there.
- HA renders `shell_command` templates with the call's action data as variables, and non-admin users can call services.
- HA accepts the plural `triggers:` / `actions:` keys and loads the JSON-form package as YAML.
- HA backups include `/config`, so they include `r0.key`. Add-ons that map `/config` can read it.
- The HA container can reach the host-only address, and only the host and HA VM are on that network.

**Go-live checks, in order (for R0-PR4; none is authorized by this PR):**
1. **Installed copy.** `sha256sum /config/guppi_r0/push.py /config/packages/guppi_r0_package.yaml` must equal the merged commit's
   `src/guppi/r0/ha/push.py` and the package with the real entity substituted (record both hashes).
2. **HA config check** (Developer Tools → YAML → Check configuration, or `ha core check`) passes with the package loaded.
3. **Shadowing script (closes R0-TV-25).** With the receiver running and its accepted-count noted, in Developer Tools → Actions
   (YAML mode), run each of these and record the result:

   ```yaml
   action: shell_command.guppi_r0_change
   data:
     states: paused
   ```

   ```yaml
   action: shell_command.guppi_r0_change
   data:
     states:
       media_player:
         <real_entity>:
           state: paused
   ```

   Expected for both: the action fails with a template error, and the receiver's accepted count and log are unchanged. Then a
   control with no `data:`: one accepted reading with the TV's real state.
   Repeat all three **once as a non-admin HA user** (a temporary dashboard button that calls the action with the same data;
   ASSUMPTION: a non-admin user can press it), then delete the button. Repeat with `shell_command.guppi_r0_heartbeat`.
   If either shadowing payload is accepted, stop: R0 does not go live.
4. The remaining spec section 11 steps.

## 6. Known limits

- **Other HA callers.** The lint sees only this package. Any automation, script, dashboard button or API client in HA can call the
  two shell commands. It cannot choose the signed content (argv is fixed; the go-live script checks data), but it can push at will:
  that burns seq numbers and can trip RATE (30/min), so real pushes drop for a minute. Detect in R0-PR2/PR3 (RATE drops are
  counted); not preventable from the sender.
- **Mode bits, not owner.** "Owner-only" checks the file mode, not the owning user. HA runs as the same user, so this guards
  against sloppy modes, not against HA or add-ons with `/config`.
- **The installed copy is not hash-checked by anything automatic.** Go-live check 1 only.
- **Planted modules.** A file-writer could plant `hmac.py` or `json.py` beside `push.py`. `-I -S` stops Python from importing them
  (Bedrock's probe F3); a file-writer can still replace `push.py` itself, which is the same trust as `r0.key`.
- The render model in `ha_lint.render_model` models HA's rendering, valid only for the exact form the lint enforces.
- The verifier holds replay state in memory. R0-PR2 must persist it (otherwise every receiver restart allows one more epoch reset
  and forgets seq and hash state), collect signature headers case-insensitively, and count invalid requests toward RATE.
- R0-PR3: a forced `change` push with an unchanged state must not reset the "since" time.
- The secret scan covers R0 files for tokens, PEM blocks and unknown 64-hex values (the three public wheel hashes are allowed only
  as `--hash=sha256:` pins in the optional requirements file), and the whole repo for key and secrets filenames.
- Mutation coverage: `push.py` and `verify.py` functions, and the module constants of those two plus `defaults.py` and `ha_lint.py`.
  The lint's functions are covered by named rule mutations instead.

## 7. Bedrock re-check must-fixes

| # | Must-fix | Done | Tests |
|---|---|---|---|
| 1 | Atomic counter; empty file refuses | temp + fsync + rename + directory fsync under `seq.lock`; empty, oversize, non-regular, symlink refuse | `test_mf1_*`, `test_counter_is_fsynced_file_and_directory`, `test_mut2_lock_*` |
| 2 | Size check in `next_seq`, post-read checks, pin 4096/4097 | fstat size before, length after, in `next_seq` and `read_owner_only` | `test_mf2_*`, `test_mut2_post_read_check_per_file` |
| 3 | Pin `_compare is hmac.compare_digest` | yes | `test_mf3_compare_is_hmac_compare_digest` |
| 4 | Correct section 3; kill the 7; required rate count; pin `MAX_FILE`; mutate module constants | section 3 corrected; pass 2 run (491 mutants, 11 equivalent survivors) | `test_mf4_*`, `test_mut2_*` |
| 5 | Bound the future | 10 min, `CLOCK_SKEW` beyond; deviation 9 | `test_mf5_*` |
| 6 | Entity in argv, must equal config | exit 7 `entity`, before the counter | `test_mf6_*`, `test_mut2_bad_*_entity_*` |
| 7 | `python3 -I` | `python3 -I -S` in both commands, lint and golden | `test_mf7_commands_run_python_isolated`, `BAD_TEMPLATES` |
| 8 | Runtime Jinja2 test, go-live script, R0-TV-25 open | local-only check (CI is an owner decision), run and passed; script in section 5 | `optional/check_r0_jinja_runtime.py` |
| 9 | PyYAML cross-check, refuse floats and `\u`, HA config check | lint refuses both; local-only cross-check, passed; go-live check 2 | `test_mf9_*`, `optional/check_r0_yaml_parity.py` |
| should | Private IPv4 receiver; fstat seq.json regular | yes | `test_should_fix_receiver_must_be_a_private_unicast_ipv4`, `test_mf1_*directory*` |

**Owner decision proposed:** add `tests/device_intelligence/r0/optional/requirements-r0-optional.txt` to CI and run the two
`check_*.py` files there, which would close the CI half of deviations 1 and 2. That edits the owner-only workflow file, so it is not
in this PR.
