# R0-PR1 results: HA sender and signing (offline)

**Status: proposed, 2026-11-18 America/Chicago.** This builds R0-PR1 as scoped in
[`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md) section 9, on `main` at `4b39b35`.

**Revised five times after Bedrock's red-team** (advice, not approval):
- Of head `04cd4d3` (verdict: merge after fixes, 9 must-fixes). Bedrock's re-check of `4d20572` found **7 closed and 2 partial**
  (must-fixes 8 and 9: the proof of the local-only checks was weak). Section 7.
- Bedrock's re-check of `4d20572` (verdict: met after fixes, 7 must-fixes). Applied; section 8.
- Bedrock's re-check 2 of `4503723` (verdict: met after fixes, 5 must-fixes plus a should-fix). Applied; section 9.
- Bedrock's re-check 3 of `b217a9f` (verdict: merge after fixes, N1 and N2, plus should-fix S1). Applied; section 10.
- Bedrock's spot-check 4 of `a93ba28` (verdict: merge, criteria met; two non-blocking items, NB1 and NB4). Applied here; section 11.
  Whether they close it is Bedrock's call on the next re-check.

**What was used:**
- Offline only: synthetic fixtures and throwaway test keys.
- No Home Assistant, Mac, VM or household data. No network except the disclosed public-PyPI download of the three
  optional-check wheels (jinja2 3.1.6, MarkupSafe 3.0.2, PyYAML 6.0.2), which are also shipped in the re-check pack.

**Not wired into GUPPI:**
- no receiver
- no kernel registration
- the gate file is untouched

**This authorizes nothing live.**

**Owner choices.** "Defaults OK for all 14 GUPPI setup choices": Ben's words relayed by Grok Bot on Nov 18, 2026 at 1:45 PM CT,
not seen directly by GUPPI Lead. On that basis C1 to C14 are the spec's section 10 defaults.
- The ones this PR uses are in `src/guppi/r0/defaults.py`: C4 heartbeat 5 min, C8 raw unlisted states off, and the receiver
  limits.
- The C14 gate-file `owner_exceptions` entry is still the owner's to write, and this PR does not add it.

## 1. What is in it

| File | What |
|---|---|
| `src/guppi/r0/ha/guppi_r0_package.yaml` | The HA package. It is written as JSON, which is also valid YAML:<br>- two fixed `shell_command`s, `python3 -I -S /config/guppi_r0/push.py <kind> media_player.example_tv {{ states('media_player.example_tv') }}`<br>- one automation: `mode: queued`, `max: 10`, a state trigger with `to: null`, a `/5` time_pattern heartbeat, and `condition: trigger` routing<br>- no `data`, `variables`, `response_variable` or `target`, and no other template<br>Placeholders only. |
| `src/guppi/r0/ha/push.py` | The sender, standard library only, copied to HA as one file:<br>- argv must be exactly `[kind, entity, state]`, and the entity must equal config.json's<br>- the key (32 bytes) and the config come from owner-mode, non-symlink, regular files of at most 4096 bytes (checked before and after reading); every file open is non-blocking, so a FIFO is refused at once<br>- its own counter: under a lock file, written to a temp file, fsynced, renamed over `seq.json`, directory fsynced; a missing file mints a new epoch, an empty or damaged one refuses<br>- the receiver URL must be a canonical (no leading zeros), private, non-loopback, non-broadcast IPv4<br>- the body bytes are built once, signed with a true HMAC-SHA256, and those same bytes are sent<br>- one POST, 5 s timeout, no retry, no proxy, no redirects<br>- prints only one fixed word on failure<br>- run as `python3 -I -S`, so nothing planted beside it or in site directories is imported |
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
| R0-TV-25 | **Open until go-live.** Static half in CI: `test_r0_tv_25_only_the_exact_function_call_form_passes` (22 bad templates), `test_r0_tv_25_no_variable_can_reach_the_command`, `test_r0_tv_25_a_render_that_is_not_one_clean_token_sends_nothing`, `test_rc2_mf4_*`. Runtime half: `optional/check_r0_jinja_runtime.py`, local only, run through `optional/run_r0_optional_checks.py`, which records each run in [`R0-PR1-OPTIONAL-RUNS.md`](R0-PR1-OPTIONAL-RUNS.md) (deviation 1). Only the real-HA go-live script in section 5 can close it |
| R0-TV-26 | `test_r0_tv_26_golden_body_and_signature`, `test_r0_tv_26_signed_bytes_are_the_sent_bytes`, `test_r0_tv_26_the_body_is_built_once`, `test_r0_tv_26_sent_at_and_seq_come_from_the_script`, `test_r0_tv_26_template_to_request_chain`; plus the argv, counter, send and quiet-output tests |
| R0-TV-28 | `test_r0_tv_28_strict_json` (duplicate keys, NaN, Infinity, BOM, bad UTF-8, empty), `test_r0_tv_28_seq_strict_int`, `test_r0_tv_28_seq_bounds_accepted`, `test_other_types`, `test_sent_at_needs_six_fraction_digits` |
| Section 8.1 | `test_withheld_commitment_matches_the_spec` |

**Test counts:**
- 393 R0 tests collected in CI (253 at `04cd4d3`, 329 at `4d20572`, 368 at `4503723`, 376 at `b217a9f`, 380 at `a93ba28`, 385 at `9bb747f`).
- 145 local-only optional checks in `tests/device_intelligence/r0/optional/` (not collected in CI, see deviation 1). A previous
  recorded run at `9168a68` passed 144 (before the attribute-form negative control). The fresh PASS for 145 is recorded at
  `6e47f05` in [`R0-PR1-OPTIONAL-RUNS.md`](R0-PR1-OPTIONAL-RUNS.md); its sha256 values equal the files at the PR head.
- Red-first commits came before each implementation: `3f8cb0c` (first build), `408dc2b` (must-fixes), `48e165f` (mutation pass 2,
  before `29156dd`), `f2f53c5` (re-check 2, before `a4ee33c`), `6fd47ee` (re-check 3, before `abe878d`).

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
- **Final pass 2 run: 491 mutants, 480 killed (1 by timeout), 11 survived.** This section first said "all equivalent". Bedrock's
  re-check corrected that: **8 equivalent, 3 decision-equivalent but killable** (the `COMMAND_RE` row below; one regex pin kills
  all 3). They are killed in pass 3.

| Pass 2 survivor | Bedrock's call |
|---|---|
| `os.read` size `+ 2` (2), `sort_keys`, `ensure_ascii`, `method="POST"`, `URL_RE` `{7,16}`, `headers[-1]` (2) | Equivalent |
| `COMMAND_RE` argv-entity group widened (3: length, `.`, unescaped `.`) | Equivalent for every accept or refuse decision, but **killable**: the regex itself matches more. Killed in pass 3 by `test_rc2_mf4_command_regex_argv_group_alone_is_strict` |

Bedrock's `MAX_FILE` 4096 → 65536 and `_compare` → `==` mutants are both killed (`test_mf4_constants_pinned`,
`test_mf3_compare_is_hmac_compare_digest`). Its hand mutant that deletes `render_model`'s entity-equality check survived all 329
tests at `4d20572`; it is killed now (`test_rc2_mf4_render_model_refuses_mismatched_entities`, and the mutator's own `if → False`).

### Pass 3 (after re-check 2): exact coverage

**What is mutated** (`mutate3.py`, shipped in the re-check pack, relative paths):
- **Every function and method body** in `src/guppi/r0/ha/push.py`, `src/guppi/r0/verify.py` and `src/guppi/r0/ha_lint.py`. New in
  pass 3: all of `ha_lint.py` (`_no_duplicates`, `_no_floats`, `load_package`, `check_text`, `render_model`, `_walk`, `lint`),
  `verify.py`'s `_drop` and `_no_constants`, and `push.py`'s `entry` and `Refused.__init__`.
- **Module-level constants** of those three files and `src/guppi/r0/defaults.py` (which has no functions).

**What is never mutated:**
- the HA package file (`guppi_r0_package.yaml`); its rules are covered by the lint's named rule mutations and exact-problem tests
- class bodies other than methods: the dataclass field defaults in `verify.py`, which name `defaults.py` constants that are mutated
- the test files, fixtures and helpers, and the optional check files and runner
- whole-call swaps (for example `sha256` for `sha1`) and string edits inside function bodies; the mutator has no such operators

Operators: comparison swaps, and/or flips, dropped `not`, ints ±1, `if` forced True/False, `raise`/`return _drop(...)` to `pass`,
dropped keyword arguments, dropped call statements, `a - b` → `b - a`; at module level ints ±1, regex/string edits, set and tuple
member drops, and attribute bindings replaced by `lambda a, b: a == b`.

- First pass 3 run: 723 mutants, **52 survived**: 41 in `lint`, whose overlapping rules hid each other (the tests only asserted
  "some problem"), plus `load_package`'s own non-mapping check, the lock file's mode mask, and `Refused.__init__`.
- Kill tests: `test_rc2_mf6_*`. Each lint rule's exact problem list is now pinned (16 cases), and `load_package` is tested on its own.
- **Final pass 3 run at `4503723`: 723 mutants, 711 killed (1 by timeout), 12 survived.** Bedrock reproduced this exactly.
- **Rerun after re-check 3 (at `ec0c2ef`, which adds the POST-pin kill test): 733 mutants, 722 killed (1 by timeout), 11 survived.** All 11 are equivalent. The previous `method="POST"` drop is now killed, as are the two tautological mutants of the pin itself (`if->False` and `raise->pass`). The URL row's basis is the 15-character limit.
- **Rerun after re-check 4 (at `8203c3c`, which adds the absent-`.method` pin; later doc and record commits do not change mutated files): 734 mutants, 722 killed (1 by timeout), 11 survived.** All 11 are the same equivalent set as at `ec0c2ef`. The extra mutant is in the new pin and was killed.

The `method="POST"` drop, which previously survived because urllib still POSTs when `data` is set, is now killed by a pin
in `send` that reads `request.method` and refuses with send (exit 6, 0 sends) unless it is exactly `"POST"`
(`test_rc3_send_pins_the_method_attribute_to_POST`, `test_rc3_send_refuses_when_the_request_method_is_not_POST`,
`test_rc4_send_refuses_when_the_method_attribute_is_absent`). Direct attribute access is used because `getattr` is banned in
`push.py` (`test_push_py_is_standalone_stdlib_only`). When `method=` is omitted, `urllib.request.Request` has no `.method`
attribute (it is absent, not `None`) on CPython 3.11 and 3.13; `get_method()` still returns POST if `data` is set. The pin
catches `AttributeError` and refuses with send, so dropping the keyword and deleting the attribute are both exit 6.

The URL-host `{7,15}` → `{7,16}` survivor does not rest on an ASSUMPTION about leading zeros. A 16-character dotted string with
exactly 4 octets has 13 digit characters; 4 octets of at most 3 characters hold only 12, so at least one octet has 4+ characters
or there are not 4 octets, and `ipaddress` refuses both. The 15-character limit is what makes that mutant equivalent. Leading
zeros are a separate risk (`010.010.010.010` is 15 characters and can be read as octal 8.8.8.8 by `inet_aton`); `load_config`
now refuses unless `str(addr) ==` the URL host (`test_rc3_non_canonical_ipv4_*`).

The 11 equivalent survivors:

| Survivor | Why it is equivalent |
|---|---|
| `os.read` size `MAX_FILE + 1` → `+ 2` (2: `read_owner_only`, `next_seq`) | Any read longer than `MAX_FILE` is refused after reading, so reading 2 extra bytes refuses the same files |
| `sort_keys` dropped in the counter file | The dict is built as `epoch, seq`, already sorted, so the bytes are identical |
| `ensure_ascii` dropped in `build_body` | `True` is json's default; the bytes are identical |
| `URL_RE` host `{7,15}` → `{7,16}` | No valid dotted IPv4 is 16 characters (15-character pigeonhole, not a leading-zero ASSUMPTION) |
| `render_model` returns `group(3)` instead of `group(2)` | The line before refuses unless `group(2) == group(3)` |
| `lint`: `autos[0]` → `autos[-1]` (2) and `beats[0]` → `beats[-1]` (1) | Each is guarded by a length-1 check on the same line |
| `verify`: `headers[0]` → `headers[-1]` (2) | Guarded by `len(headers) == 1` on the same line |

The timeout kill is a dropped `os.close(lock)`: a second in-process `flock` then blocks until the 60 s timeout.

## 4. Deviations from the spec (decided here, recorded)

1. **R0-TV-25's runtime half is not in CI. R0-TV-25 stays open until go-live.**
   - CI installs only pytest and pyflakes, and `.github/workflows/tests.yml` is owner-only. **Recommendation (GUPPI Lead and
     Bedrock): merge without changing CI. Ben decides by merging.** CI already pins the exact command form, and R0-TV-25 stays
     open until go-live. Running these checks in CI is an **optional later owner choice** (section 8).
   - Instead, `tests/device_intelligence/r0/optional/check_r0_jinja_runtime.py` runs the spec's three payloads (and 11 more) against
     both commands in a Jinja2 `ImmutableSandboxedEnvironment` with an HA-like callable `states`. The file name does not match
     `test_*.py`, so CI never collects it; it runs when named explicitly, with the pinned, hash-checked packages in
     `optional/requirements-r0-optional.txt` (jinja2 3.1.6, MarkupSafe 3.0.2, PyYAML 6.0.2).
   - **Fails closed.** Both check files import their packages plainly. A missing package is a collection error with a non-zero
     exit, never a skip (the earlier `importorskip` exited 0 with "5 passed, 1 skipped"; Bedrock re-check 2).
   - **Provable runs.** Run them only through `optional/run_r0_optional_checks.py --wheels DIR --ran-by NAME`. It refuses unless
     the whole worktree is clean (`git status --porcelain` with no path filter), installs with `pip --no-index --require-hashes`,
     and requires the summary to be exactly "145 passed". It also refuses when `git status --porcelain -z --ignored` lists any
     path except an empty allow-list (a stale ignored `.pyc`, including one at the repo root, can change results while the tree
     stays clean and the hashes match). Dirty and ignored checks use `--porcelain -z` so unusual names are not misread as quoted
     strings. Pytest is run with `python -P` (safe_path) and `PYTHONPYCACHEPREFIX` in a fresh temp dir. It appends a record to
     [`R0-PR1-OPTIONAL-RUNS.md`](R0-PR1-OPTIONAL-RUNS.md):
     the commit, whether the tree is clean, whether any ignored path was present, sha256 of both check
     files, the requirements, the runner, the package, `push.py`, `ha_lint.py` and `defaults.py`, the pip output, the Python,
     pytest and package versions, the summary, and who ran it and when. A FAIL is recorded too. Pip and pytest are not started
     when the tree is dirty or when a refused ignored path is present.
   - **Recorded run:** see [`R0-PR1-OPTIONAL-RUNS.md`](R0-PR1-OPTIONAL-RUNS.md). An earlier PASS at `9168a68` was 144 passed
     (before the attribute-form negative control). A later PASS at `6e47f05` was 145 passed (before the shared `_leaks_paused`
     helper). A later PASS at `42acb8d` was 145 passed (before the tree-wide ignored check). The fresh PASS is at `273448a`,
     2026-11-18 17:52 CST, guppi-grokbot, offline: **145 passed**,
     jinja2 3.1.6, MarkupSafe 3.0.2, PyYAML 6.0.2, Python 3.11.17, pytest 9.1.1, whole tree clean, ignored: none.
     The record's sha256 values equal the files at the PR head (the record commit and later docs do not change those files). Shadowing data (`{"states": "paused"}` and the nested form) makes the render raise, or is refused if it leaks
     `paused`; `{"x": 1}` renders the real state; the same check run on the attribute-form template is required to catch the leaked
     `paused` (negative control, sharing `_leaks_paused` with the spec-payload test). The wheels came from public PyPI (the only network use) and are shipped in the re-check pack.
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
   - Config checks: the URL must be `http://<IPv4>:<port>/path`, the address canonical (`str(addr)` equals the host, so leading
     zeros, octal or other non-canonical forms are refused), private, not loopback, link-local, broadcast, unspecified or
     multicast; the entity must be one `media_player`.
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
3. **Record the HA version** (Settings → About) and the **run record for the installed commit**: run
   `optional/run_r0_optional_checks.py` at the merged commit whose `push.py` sha256 equals the installed one (check 1). Go-live
   needs a **PASS** record whose `push.py` hash equals the installed `push.py`, and whose package hash equals the merged package
   (the installed package may differ only by the entity literal, five occurrences on three lines (each of the two `shell_command` strings has the entity twice, and the state trigger has it once)). **No PASS record for that commit: stop.**
4. **Shadowing script (the only way to close R0-TV-25).** Needs the R0-PR2 receiver running.

   **First: turn the R0 automation off** (Settings → Automations → the GUPPI R0 automation → toggle off). The package's own
   automation also pushes: on every TV state change and every 5 minutes. A later honest push would overwrite a shadowed `paused`
   if this check only looked at the last stored state. Leave the automation off for the whole of this check. If it cannot be
   turned off, do not proceed. Confirm no other HA caller (dashboard button, script, API client) will call the two shell commands
   during the window.

   For **each** call below, in order:
   1. In HA (Developer Tools → States), confirm and record that the TV entity's real state is **not `paused`** (for example `off`
      or `idle`). If it is `paused`, change the TV first: with the TV paused, an oracle and an honest push both store `paused`, so
      the test cannot tell them apart.
   2. Record the receiver's **accepted count** and **every already-stored accepted reading** (each reading's seq, kind, and state),
      not only the last stored state (R0-PR2's status or inbox).
   3. Run the call.
   4. Record HA's **result and error text** (the Developer Tools response, or Settings → System → Logs).
   5. Record the receiver's accepted count again, **every accepted reading that arrived in this window** (seq, kind, state, in
      order), and the TV's real state in HA again. "This window" means every new accepted row after the before-snapshot.

   The calls (`<real_entity>` is the configured entity):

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

   Then the same two with `action: shell_command.guppi_r0_heartbeat`, then a **control** with no `data:` for each command.
   Run the whole set **as an admin** (Developer Tools → Actions, YAML mode) and **again as a non-admin HA user** (a temporary
   dashboard button that calls each action with the same data; ASSUMPTION: a non-admin user can press it). Delete the button after.

   **Expected:** each shadowing call fails with a template error, and the receiver accepts **no new reading** in that window
   (count unchanged, no new seq/kind/state rows). Each control adds exactly one accepted reading with the TV's real state (not
   `paused`).

   **Stop rule:** if **any** accepted reading in any window has state `paused` while HA showed the TV **not** paused, **STOP: R0
   does not go live.** A shadowing call that is accepted with the TV's real state is safe, but it differs from the model: record
   every reading in the window, and get a new review before go-live.

   **After:** turn the R0 automation back on, or leave it off if go-live is aborted.
5. The remaining spec section 11 steps.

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
- Mutation coverage is exactly as stated in section 3, pass 3. The package file, class bodies other than methods, the tests and the
  optional files are never mutated, and there are no whole-call or in-function string operators.
- The local-only checks prove the model, not HA. They rest on two ASSUMPTIONs: HA's `states` is a sandbox-safe `AllStates`, and
  call data is plain JSON, never callable. Only go-live check 4 tests real HA.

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
| should | Private IPv4 receiver; fstat seq.json regular | Private IPv4: yes. Regular file: **this said "yes", which was wrong.** A FIFO at `seq.json` or `r0.key` blocked `open()` while the lock was held, before the type check ran (Bedrock probes F5, F6). Fixed in re-check 2, must-fix 5 | `test_should_fix_receiver_must_be_a_private_unicast_ipv4`, `test_mf1_*directory*`, `test_rc2_mf5_*` |

**Bedrock's re-check of `4d20572`: 7 closed (1 to 7), 2 partial (8, 9), 0 open.** Section 8 answers the partials.

## 8. Bedrock re-check 2 must-fixes (head `4d20572`, verdict: met after fixes)

| # | Must-fix | What changed | Tests / evidence |
|---|---|---|---|
| 1 | Optional checks must fail, not skip, without packages | Plain `import jinja2` / `import yaml`. Without them: 2 collection errors, exit 2 | `test_rc2_mf1_*` (CI): no `importorskip`/`skip`, plain import; the runner accepts only exactly "144 passed" |
| 2 | Record every run | `optional/run_r0_optional_checks.py` writes the record; the run at `9168a68` passed, committed in `R0-PR1-OPTIONAL-RUNS.md`. A no-wheels negative control gave FAIL and exit 1 (not committed) | `test_rc2_mf2_*` (CI); the record |
| 3 | Tighten the go-live script | Section 5, checks 3 and 4: HA version; TV not paused before each call; receiver count and stored state before and after; the STOP rule; HA error text; admin and non-admin, both commands; PASS record for the installed commit required | Doc only (PR4 runs it) |
| 4 | Pin the entity-equality basis; reword "all equivalent" | render_model mismatch test; argv-group-only regex test (kills the 3 regex survivors); section 3 reworded | `test_rc2_mf4_*` |
| 5 | FIFOs must not block | Every `push.py` file open uses `O_NONBLOCK` (key, config, lock, seq, temp). An existing `seq.lock` must be a regular, owner-mode file (Bedrock's should-fix) | `test_rc2_mf5_*` (FIFO at r0.key, config.json, seq.json, seq.json.tmp, seq.lock: refused in under 0.5 s), `test_rc2_lock_file_*`, `test_rc2_mf6_lock_mode_*` |
| 6 | State mutation coverage exactly | Mutator extended to every function body in the three modules; coverage and non-coverage stated in section 3; pass 3: 723 mutants, 711 killed, 12 survived | `test_rc2_mf6_*` (16 exact lint problem lists, `load_package` alone, `Refused`) |
| 7 | Fix overclaims | "All 9 applied" becomes 7 closed and 2 partial; "all equivalent" corrected; "Done" for the FIFO corrected; "Defaults OK" cited as relayed | This doc and the PR body |

**Optional later owner choice (not needed to merge; Ben decides):** run the two `check_*.py` files in CI, using
`tests/device_intelligence/r0/optional/requirements-r0-optional.txt`. That edits the owner-only workflow file. The wheel hashes are
platform-specific (MarkupSafe and PyYAML are compiled for CPython 3.11 on x86_64 Linux), so CI's Python must match, or the install
fails closed. Recommendation (GUPPI Lead and Bedrock): merge this PR without that CI change.

## 9. Bedrock re-check 3 must-fixes (head `4503723`, verdict: met after fixes)

| # | Must-fix | What changed | Tests / evidence |
|---|---|---|---|
| 1 | Make the go-live shadowing test unmaskable | Turn the R0 automation off during the calls; record every accepted reading (seq, kind, state), not just the last stored state; STOP if any window reading is `paused`; "five occurrences on three lines" | Section 5, check 4 (doc only; PR4 runs it) |
| 2 | Give the spec-payload test teeth | `assert "paused" not in argv` sits outside `except`; attribute-form oracle negative control must be caught; expected count is 145 | `optional/check_r0_jinja_runtime.py`; fresh PASS in `R0-PR1-OPTIONAL-RUNS.md` |
| 3 | Bind the record to everything the checks run | Whole-tree `git status --porcelain` (no path filter); hashes include `ha_lint.py`, `defaults.py` and the runner; pytest version recorded; string-grep dirty-tree test replaced by a real refusal | `test_rc3_mf3_*`, `run_r0_optional_checks.py` |
| 4 | Correct the survivor wording; pin POST | `request.method != "POST"` in `send` (direct access: `getattr` is banned in `push.py`); URL survivor basis is the 15-character limit | `test_rc3_send_pins_the_method_attribute_to_POST`; section 3 |
| 5 | Who decides, and who said what | Merge without CI change is GUPPI Lead's and Bedrock's recommendation; Ben decides by merging. "Defaults OK for all 14 GUPPI setup choices": Ben's words relayed by Grok Bot on Nov 18, 2026 at 1:45 PM CT, not seen directly by GUPPI Lead | This doc and the PR body |
| should | Refuse non-canonical IPv4 | `str(addr) !=` the URL host is `config`; covers leading zeros / octal forms even if `ipaddress` were to accept them | `test_rc3_non_canonical_ipv4_*` |

## 10. Bedrock re-check 4 must-fixes (head `b217a9f`, verdict: merge after fixes)

This is Bedrock's re-check 3 of #29, applied as the fourth revision. Should-fixes S2 and S3 were not applied here
(S2 is owner-facing drop-count display in R0-PR2/PR3; S3 is a PR2 spec change).

| # | Must-fix | What changed | Tests / evidence |
|---|---|---|---|
| N1 | Share one helper so weakening the spec test fails the control | `_leaks_paused` is used by both the spec-payload test (must return `[]`) and the attribute-form control (must include the nested payload). Putting the old in-try `assert "paused" not in argv` back makes the helper return `[]` for the oracle, so the control fails. Proof is in the re-check 4 pack (`11-n1-proof.txt`) | `optional/check_r0_jinja_runtime.py` |
| N2 | Fix three claims | (1) When `method=` is omitted, `.method` is absent, not `None`; the pin catches `AttributeError` and refuses with send (exit 6, 0 sends). (2) "What was used" names the public-PyPI wheel download as the only network use. (3) agentops `validate` and `ci-check` output is in the re-check 4 pack as `10-agentops.txt` | `test_rc4_send_refuses_when_the_method_attribute_is_absent`; this doc; the PR body; the pack |
| S1 | A stale ignored `.pyc` must not change a clean-tree run | The runner uses a fresh `PYTHONPYCACHEPREFIX` temp dir for pytest, and refuses when `git status --ignored` lists anything under `src/` or `tests/` | `test_rc4_s1_*` |

## 11. Bedrock spot-check 4 of `a93ba28` (verdict: merge, criteria met)

N1, N2 and S1 (as scoped) are closed. NB2 (dropping the spec test's own `== []` assert) is left as is. Two non-blocking
items applied here:

| # | Item | What changed | Tests / evidence |
|---|---|---|---|
| NB1 | Root-level ignored files must be refused | Every ignored path is a refusal (empty allow-list), including a planted `yaml.pyc` at the repo root. Pytest is invoked with `python -P` (safe_path) so a planted module at the root is not imported | `test_rc5_nb1_*` |
| NB4 | Parse `git status --porcelain -z` | Dirty and ignored checks use `-z` and split on NUL, so a quoted or unusual name is kept as the raw path | `test_rc5_nb4_*` |

## 12. Follow-up PR (stacked on `9bb747f`, does not move #29)

Builder follow-up, not a change to the frozen #29 head. `#29` stays at `9bb747f`.

| # | Item | What changed | Tests / evidence |
|---|---|---|---|
| (a) | `_git()` strip ValueError | `_git` uses `rstrip('\\n')`, so an unstaged tracked edit (` M path`) is parsed. A real-git test writes a FAIL record instead of raising | `test_fp1_git_keeps_leading_space_*`, `test_fp1_unstaged_tracked_edit_writes_fail_record_with_real_git` |
| (b) | Unambiguous paths | Record lines use `repr()` for ignored paths, index-flag paths and hashed file names | `test_fp1_record_uses_repr_for_paths` |
| (c) | Hidden index flags | The runner refuses when `git ls-files -v -z` shows assume-unchanged or skip-worktree | `test_fp1_refuses_assume_unchanged_and_skip_worktree` |
| (d) | WH-14 | `ha_lint` flags a 64-hex or long hex/base64 secret-looking string in a description, alias, or any string field | `test_wh14_*` |

Fresh optional-check PASS at `40e0a78`, 2026-11-18 20:03 CST: 145 passed, Python 3.11.17, pytest 9.1.1, whole tree clean, ignored: none, index flags: none. The record's sha256 values equal the files at this branch's head (the record commit and later docs do not change those files).

