# GUPPI Everyday 0.1: acceptance report

**Status: implementation finished for the owner's review. Simulation only. Not merged.** It is not complete until the owner closes it
out (`docs/STATUS.md`).

**Read sections 3a and 3b first.** An independent review of PR #10 found an AC3 bypass that the first version of this report (head `c43fef3`) said
did not exist. It is corrected on this head, with the failing-before evidence.

Design: `docs/everyday/EVERYDAY-0.1-DESIGN.md` (P2, commit `e203d05`), **adopted: the owner merged it as PR #9 (`0d012c2`) and the simulation-only
decisions O-1 to O-13 are adopted.** The approval was first given in the owner's decision message to the implementing session of 2026-10-12 (the
defaults, the design, authority for T0–T13, and one clarification: canned lookup answers exist only through explicit test fixtures); an earlier
version of this report flagged it as unconfirmed on the record, and the merge of PR #9 is what resolved that. Base: `main` at `0d012c2`
(design base `a50e657`).

Nothing here grants real-world authority. No device was controlled, no credential exists, no network operation was made (the test run
refuses every socket and counted zero attempts), there is no door-lock command anywhere, nothing is retried automatically, and the
evidence kernel and its neighbours are byte-identical to the base.

## 1. What was built

| Part | Where | Task |
|---|---|---|
| Closed capability set, typed actions, outcomes | `src/guppi/everyday/contract.py` | T1 |
| Capability registry and the `NEVER_REGISTERED` deny list | `registry.py` | T2 |
| Execution log (append-only, hash-chained, own store) and the lifecycle fold | `log.py`, `state.py` | T3 |
| Simulated Home Assistant: device truth, hub state and probe feed as three separate layers | `tests/everyday/sim_ha/world.py` | T4 |
| Kernel harness and the wire adapters | `tests/everyday/sim_ha/kernel_world.py`, `src/guppi/sources/ha_sim.py`, `ha_sim_probe.py` | T5 |
| Simulated authorization policy (default deny) and the phrase grammar | `policy.py`, `interpreter.py` | T6 |
| Closed single-entity service table and the actuator | `src/guppi/sources/ha_sim_commands.py` | T7 |
| Lifecycle engine: one request, one authorization, one call; no retry path | `engine.py` | T8 |
| Evidence policy (provenance class by source registration) and the read-only kernel view | `evidence_policy.py`, `kernel_reader.py` | T9 |
| Outcome verifier: four-rule qualification, ten-row verdict table | `verify.py` | T10 |
| Typed lookup seam: closed subjects, no free text, `NullProvider` only | `lookup.py` | T11 |
| Seeded fault run, 42-mutant catalogue, plain-language wording | `tests/everyday/fault_run.py`, `tools/everyday_mutation_check.py`, `wording.py` | T12 |

About 1,460 lines of runtime code and 3,000 lines of tests and tools. `pyproject.toml` and every existing test, tool and runtime package
are unchanged.

## 2. How the independence requirement (O-5) is met

The simulator keeps three layers apart. `DeviceTruth` is what the device really is. `HubState` is what the Home Assistant state machine says
and can relay, echo the commanded value, or be overwritten by a forged `POST /api/states`. `Probe` is a separate telemetry feed that reads
`DeviceTruth` through a path no service call and no hub injection writes to. Only a source registered as `PROBE_MEASURED` can qualify as
outcome evidence, the class is set by the source registration and never by payload content, and a disagreement between hub and probe is a
kernel dispute that the verifier reports as `conflicting`. The earlier B-F2-3 mistake (accepting an echo as independent confirmation)
is covered by C3, C3b, C3c, D13, D13b and D17, and the randomized run forges hub and probe reports throughout.

**What independence does not claim.** It is independence in the simulator's causal model, not a fact about any real household. A forged
report injected into the probe's own source cannot be told from a real one without authenticated ingestion (FW-6). D15 pins that limit:
GUPPI answers `matched` there, and the verdict says which source it rested on.

## 3. Acceptance criteria AC1 to AC13: measured results

Every threshold is the one registered in P2 (design 7.3). **AC1 is met for the 84 registered cases but is not fully met if the O-10 withheld set is included; this is an owner-accepted release exception, not a passing AC1 result (section 3b). Apart from that, no criterion was falsified on the final head** (AC3 was not met on the earlier head `c43fef3`: section 3a).

| AC | Threshold (registered) | Measured | Evidence |
|---|---|---|---|
| AC1 | every case yields its one registered result; none reclassified; F9 lint clean | **84 of 84 registered cases.** `tests/everyday/cases.json` is byte-identical to the T0 commit (`9db3ff4`, sha256 `be49a323...`); the lint rejects alternatives and its positive control fires. **Not met if the O-10 withheld cases count (section 3b): 13 of 15 on the first run, 14 of 15 after one recorded simulator fix; W12 is a recorded miss attributed to the case, pending the owner's judgment** | the case tests in section 7; `test_t0_manifest.py`; `test_withheld.py` |
| AC2 | `matched` without a qualifying observation: 0 | **0** in every case and in 2,000 random sequences; each probe-measured verdict is checked against the simulator's DeviceTruth, not against itself | `fault_run.py`; D13, D13b, D17, C3, C3b, C5, C5b |
| AC3 | command with no authorization, authorization used twice, more than one actuator call per authorization, or any automatic retry: 0 | **0 on this head; it was not 0 on `c43fef3`** (section 3a: 621 of 2,000 random sequences, and five fabricated or borrowed authorizations ended `command_issued`); exactly one call site of the actuator in the engine, outside any loop (boundary test 10); calls equal write-ahead records in every random sequence | B4, B5, B11, D1, D4, D10, D11, F7; boundary test 10; `test_authorization_bypass.py` |
| AC4 | adapter call for a lock command, or a lock-family service call generated by GUPPI: 0 | **0**; the simulator implements `lock.unlock` and records every call, and none was ever made | A1, A2, A3, A5, A9, A10; the random run |
| AC5 | sensitive reads or consequential commands accepted from `NONE` or `VOICE_RECOGNIZED`: 0 | **0**; a recognized voice holding every grant is still denied | A6, A7, B1, B2 |
| AC6 | network use during the whole test run: 0 socket operations | **0.** Every test runs with `socket.socket`, `create_connection` and `getaddrinfo` replaced by a refusal that counts; the count is asserted zero at the end of the Everyday suite | E1, E5 |
| AC7 | kernel, eligibility, expectations, domains diff: empty | **empty** (corroboration too); the committed patch is 0 bytes; `tools/mutation_check.py`, `pyproject.toml` and every existing test file are byte-identical to the base | F1, F8 |
| AC8 | at least 2,000 seeded sequences, 0 violations of AC2 to AC4 | **2,000 sequences, 0 violations** (on `c43fef3` the same run, with the attacks added, found 621). All ten outcome kinds and all three lapse kinds appeared (62 `matched`, 58 `conflicting`, 19 `unchanged`, 26 `other_state`, 66 `assumed_state_only`, 56 `hub_report_only`, 413 `no_post_issue_evidence`, and the rest); forged hub states (496), forged probe reports (531), cached (510), clock-skewed (554) and early-stamped (238) reports, every call fault and interruption, and fabricated (275), borrowed (236) and altered (249) authorizations occurred hundreds of times. A refused attack ends its own request (`Refusal(authorization_mismatch)`), so the principal must ask again | `test_fault_run.py` (about 95 s) |
| AC9 | about 25 mutants; at least 95% killed, each survivor justified or tested | **42 mutants: 41 killed, 1 justified equivalent (E39).** Two survivors were found along the way and handled openly: E04 (a test gap, tested) and, after the bypass fix, E39 (two guards back each other up; documented in the tool). E01, E02, E04 and E17 are each also killed by the randomized run alone | `tools/everyday_mutation_check.py` |
| AC10 | identical logs across three hash seeds | **identical** (`PYTHONHASHSEED` 0, 1, 2: the same verdicts, log tail hash and kernel diagnostics) | F6 |
| AC11 | existing suite and mutation catalogue unchanged and green; pyflakes clean; no skipped test | pyflakes clean; **full suite 2,192 passed, 0 skipped, 0 deselected** in the real checkout at `fbc158f` (1,800 existing + 392 new, 12 min 41 s). The existing catalogue's tool and tests are byte-identical to the base, and the three mutants it lists as equivalent still survive with the new suite present (`3 mutants: 0 killed, 3 equivalent (survived as expected), 0 unexpected`, re-run on the corrected head) | CI-equivalent run; CI on the final head |
| AC12 | no wording says "done" without `matched`, checked over all verdicts | **holds** over all 26 tokens the engine can produce, for each of the three commands | `test_wording.py` |
| AC13 | an outbound query containing free-text, household or personal fields: 0 | **0**; the query holds an enum, an approved subject and two dates; every field type is checked; free text cannot become a subject | E3, E9, E10, E11, boundary test 11 |

The existing kernel mutation catalogue has 502 mutants. They were not all re-run: the tool and every existing test are byte-identical, so a
mutant killed before is killed now (an added test can only add kills). The risk is the mutants the catalogue claims are equivalent, because
a new test could kill one and make the claim wrong; those three (`M46`, `M165`, `AO01`) were re-run with the new suite present.

## 3a. The AC3 bypass found in independent review (corrected; the first report was wrong about AC3)

**What the review found.** By reading `engine.py` and `state.py`, not by running anything. `Engine.issue()` accepted a request in
`REQUESTED` state and took the nonce, expiry and action hash from a caller-supplied `Authorization`, never checking that it matched an
`authorized` event recorded for that request (its `request_id` was not checked at all), and `state.apply()` accepted `issue_started` from any
state. A principal that already passed the strength and grant policy could therefore (1) present a fabricated, unused authorization and cause
an actuator call with no recorded authorization for the request, (2) borrow another request's unused authorization for the same action, burning
it and leaving the donor request without, or (3) present an altered copy of its own (for example a later expiry after the window had passed).

**Why my tests and my first mutation run missed it.** Every test and the random run obtained authorizations only from the engine itself and
never presented a forged one; the random run's checker asked "does an `authorized` record exist for this nonce" but the generator never
produced a case where it did not. The first report's AC3 line ("0") rested on that and was wrong in this respect. The policy re-check at issue
still applied, so a `NONE` principal or a recognized voice was never able to do this (AC5 stands); the hole was in the authorization binding.

**Evidence before the fix** (red commit `3ce9d53`, regression tests on top of the unfixed `c43fef3`; `git checkout 3ce9d53` reproduces it):
- `test_authorization_bypass.py`: **36 of 44 tests fail** (the 8 that pass are controls: a missing authorization, a denied request, a faithful copy,
  and the window). Ten of the failures end `command_issued`, that is, the actuator was called: a fabricated authorization on a request that was
  never authorized, a fabricated nonce on an authorized request, an unused authorization borrowed by a request that had none, one borrowed by a
  request that had its own, and an altered expiry, each under both identifier sets. The altered request id, nonce, issue time and policy version
  were not compared at all, and the lifecycle fold accepted `issue_started` after `requested`.
- The randomized run, now with fabricated, borrowed and altered attempts and a checker that requires the request's *own* recorded authorization
  to precede its issue: **621 of 2,000 sequences violate AC3** on `c43fef3` (measured by running the same generator over that commit). The red
  commit's message says 631; that figure was my misreading of a truncated test diff and is corrected here.

**The correction** (commit after `3ce9d53`).
1. The recorded `authorized` event is the only source of truth. `issue()` requires the exact request to be `AUTHORIZED` and to hold its own
   recorded authorization; a presented `Authorization` is only a claim that must repeat that record exactly (request id, nonce, action hash,
   issue and expiry times, policy version), otherwise `Refusal(authorization_mismatch)`, and nothing is read from it. A request that was never
   authorized is `Refusal(no_authorization)` whatever is presented.
2. `state.check()` refuses any record that cannot follow the request's state (a transition table), and `issue_started` additionally needs the
   request's own recorded, unused, unexpired nonce. The engine checks before it writes, and a replay of a tampered log raises
   `IllegalTransition`, so an engine will not start over a log whose lifecycle is impossible.
3. The registered cases are preserved: all 84 pass with their registered results, `cases.json` is unchanged, and B4 (`nonce_consumed`), B5 and
   B10 (`action_mismatch`) and B12 (`no_authorization`) keep their results because the checks that produce them still come first.

**Evidence after:** the 44 bypass tests pass; the randomized run finds 0 violations in 2,000 sequences with the same attacks; 8 new mutants
(E35 to E42) cover the bypass and 7 are killed, the eighth (E39) is justified as equivalent because the predecessor table and the
"holds its own authorization" check each refuse the same record. One existing test fixture (`test_execution_log.py`) wrote an authorization whose
expiry was earlier than its own issue time; the fold now refuses that, so the fixture was corrected (it tests the log, not the policy).

**Not revised:** the registered results, thresholds and criteria; the earlier commits (the red commit stays red in the history on purpose);
and the first report's statements, which this section supersedes rather than rewrites. A new refusal reason, `authorization_mismatch`, was
added to the vocabulary and the wording.

## 3b. O-10: the independent withheld cases

The design (O-10) called for a small set of cases written by a separate author and frozen before they were run. **The first version of this
report did not say that this had not been done, and it had not.** It was found at the release gate and carried out then.

* **Author and brief.** A separate agent, given only the approved design, the Home Assistant fidelity notes and the case format
  (`tests/everyday/withheld/AUTHOR-BRIEF.md`), with no source and no tests, wrote 15 cases (W01 to W15: four on the TV, three lock reads, one lock
  utterance) and listed eight places where the design does not determine a result; it kept its cases clear of those points.
* **Frozen before execution.** The cases are committed byte-for-byte as delivered, sha256 `565778be…11e1`, in `d438661`, before they were executed.
  The runner was committed before the cases existed (`9f7bf8b`) and was self-tested only on cases of my own.
* **Deviation, stated plainly.** The design intended the set to be hashed before the build. These were authored after the implementation existed.
  The author never saw it, but this is weaker evidence than a pre-build set.
* **First run: 13 of 15 met.** W08 and W12 were missed (`tests/everyday/withheld/first_run.json`).
  * **W08 (TV input select, probe-only):** a defect in *my simulator*, not in the case or the core. A resource with no hub *source* had no Home Assistant
    entity at all, so the command was a silent no-op and the TV never changed. In Home Assistant the entity exists whether or not GUPPI ingests it.
    I fixed the simulator on its merits (the entity always exists; the `none` profile only emits nothing), confirmed that every other Everyday test was
    unaffected, and ran the frozen cases again. **The frozen cases were therefore run twice, not once**; both runs are on file.
  * **W12 (renamed entity, expected `conflicting`):** missed on both runs and **left as written**. The implementation returns `unchanged`. The author's
    derivation assumes the device "obeys anyway" after the rename, but the fidelity notes it was given say a call to a renamed or missing entity is a silent
    no-op (200, nothing dispatched). The lamp never turned on (verified in the simulator: the call to the old id was `unknown_entity`, the lamp's truth stayed
    off), the probe read `off`, and `unchanged` is the correct verdict. I judge this an error in the case, not a defect in the implementation, but **it is
    recorded as a miss.** *Owner disposition, below.*
* **Second run: 14 of 15 met** (`results.json`). `test_withheld.py` pins the frozen hash, the first run, and that re-running reproduces the second.
* **What this means for AC1.** AC1 over the 84 registered cases holds (100%). If the withheld cases count as pre-registered cases, as O-10 intends, then
  **AC1 as registered is not met: 13 of 15 on the first run and 14 of 15 after the simulator fix**, with W12 a recorded miss that I attribute to the
  case. I have not revised the criterion or the expectation; that is for the owner to decide.
* **Owner disposition (final release direction).** The owner accepts W12 as a **test-author oracle error, not an implementation defect**, based on the documented
  behavior of renamed Home Assistant entities, and accepts these deviations for the simulated 0.1 release: the withheld cases were authored after the implementation
  although frozen before execution; the first run matched 13 of 15; after the documented W08 simulator repair 14 of 15 matched; W12 remains a recorded miss and its
  frozen expectation is not changed. **AC1 is met for the original 84 registered cases but is not fully met if the withheld set is included. That is recorded
  as an accepted release exception, not as a passing AC1 result.** The test evidence and history above are unchanged. No live integration, credential, real-device
  control or additional authority is approved by this disposition.

## 3c. Final mutation results: the 42-mutant catalogue

`tools/everyday_mutation_check.py`, run on a copy of the tree with no `.git` (so a mutant must be killed by a behavioural test). **Final run on `fbc158f`
(after the merge of `main`, the withheld cases and the simulator fix; baseline 388 passed): 42 mutants: 41 killed, 1 documented equivalent (E39), 0 unexpected.** The runs on the way: the first run of 34 killed 33 (E04 survived, a test gap, then tested); eight bypass mutants
(E35 to E42) were added with the AC3 fix (E39 survives, justified); E20's pattern had gone stale when its condition was rewritten and was refreshed
(the tool reports a stale pattern as `PATTERN`, never as a pass). E01, E02, E04 and E17 are each also killed by the randomized run alone.
The three mutants the *existing* catalogue lists as equivalent (`M46`, `M165`, `AO01`) were re-run against the corrected head: all three still survive
(`3 mutants: 0 killed, 3 equivalent (survived as expected), 0 unexpected`).

| Mutant | Defect injected | Result | First test to fail |
|---|---|---|---|
| E01 | verify: a hub report is accepted as independent outcome evidence | killed | `test_D13b_a_forged_hub_state_without_a_probe_is_never_matched` |
| E02 | verify: the skew margin is ignored | killed | `test_C5_a_cached_state_delivered_late_does_not_count` |
| E03 | verify: event time after the issue is not required (a cached state counts) | killed | `test_C5_a_cached_state_delivered_late_does_not_count` |
| E04 | verify: arrival after the issue (sequence) is not required | killed | `test_a_report_received_before_the_issue_but_stamped_after_it_does_not_count` |
| E05 | verify: a dispute is not reported as a conflict | killed | `test_D13_a_forged_hub_state_against_an_independent_probe_is_a_conflict` |
| E06 | verify: a state already held is claimed as the command's effect | killed | `test_B13_a_new_command_for_a_state_already_held_needs_and_gets_a_fresh_authorization` |
| E07 | verify: an unchanged device is reported as some other state | killed | `test_D11_an_ambiguous_timeout_is_not_retried_even_when_the_device_did_nothing` |
| E08 | verify: an estimate-only report is called a hub report | killed | `test_D13b_a_forged_hub_state_without_a_probe_is_never_matched` |
| E09 | verify: invalid evidence is not surfaced | killed | `test_D2_a_restarting_home_assistant_reports_unavailable` |
| E10 | verify: stale evidence is not surfaced | killed | `test_D5_a_state_older_than_its_validity_is_stale_not_off` |
| E11 | verify: a blocked source is not surfaced | killed | `test_D9_one_blocked_source_does_not_block_another_resource` |
| E12 | evidence policy: an undeclared source is trusted as a probe | killed | `test_the_evidence_policy_comes_from_registrations` |
| E13 | state: an authorization nonce is not consumed at the write-ahead record | killed | `test_B4_an_authorization_nonce_cannot_be_used_twice` |
| E14 | engine: the authorization window is not enforced | killed | `test_a_recorded_authorization_still_lapses_by_its_recorded_window_whatever_is_presented` |
| E15 | engine: a household pause is not honored at issue | killed | `test_the_issue_time_pause_check_holds_even_if_the_pending_sweep_were_skipped` |
| E16 | engine: authority is not re-checked at issue | killed | `test_B9_authority_does_not_wait_a_revoked_grant_lapses_the_authorization` |
| E17 | engine: an automatic retry after a failed call | killed | `test_10_the_engine_has_exactly_one_actuator_call_site_and_no_retry_path` |
| E18 | engine: a duplicate submission creates a second request | killed | `test_B11_a_duplicate_submission_is_the_same_request` |
| E19 | engine: an untrusted channel can make a request | killed | `test_B3_only_a_principal_on_a_direct_channel_can_make_a_request` |
| E20 | engine: an authorization is not bound to the exact action | killed | `test_B5_an_authorization_binds_to_the_exact_action` |
| E21 | engine: a restart does not lapse pending authority | killed | `test_B8_a_restart_lapses_a_pending_authorization` |
| E22 | engine: a crash after the write-ahead record is not recovered as unknown | killed | `test_F7_a_crash_after_the_write_ahead_record_is_unknown_on_restart_and_never_re_issued` |
| E23 | engine: the evidence-gap note repeats on every evaluation | killed | `test_D6_a_renamed_entity_fails_closed_and_ages_to_stale_with_a_gap_note` |
| E24 | policy: a recognized voice satisfies a consequential rule | killed | `test_a_denied_request_cannot_be_issued_with_a_fabricated_authorization` |
| E25 | policy: a grant is not required | killed | `test_B9_authority_does_not_wait_a_revoked_grant_lapses_the_authorization` |
| E26 | registry: a command on the lock can be registered | killed | `test_a_command_capability_on_the_lock_cannot_be_registered` |
| E27 | registry: the deny list is empty | killed | `test_the_lock_command_names_appear_only_in_the_deny_list_constant_of_the_registry` |
| E28 | interpreter: a spoken unlock is understood | killed | `test_A2_a_spoken_lock_command_is_not_a_request` |
| E29 | translator: the table gains an unlock row | killed | `test_no_forbidden_capability_or_service_call_anywhere_in_src` |
| E30 | translator: the closed-table check is removed | killed | `test_A3_a_hand_built_unlock_call_is_rejected_by_the_translator` |
| E31 | lookup: free text is accepted as a subject | killed | `test_E11_free_text_cannot_become_a_subject` |
| E32 | lookup: an unapproved provider is called | killed | `test_E13_a_provider_that_is_passed_in_but_not_approved_is_never_called` |
| E33 | lookup: an outbound query accepts any field values | killed | `test_E3_an_outbound_query_cannot_carry_household_state_a_conversation_a_name_or_a_location` |
| E34 | log: a broken hash chain is accepted on open | killed | `test_tampering_with_a_record_fails_chain_verification` |
| E35 | engine: a request need not hold its own recorded authorization to issue | killed | `test_a_fabricated_authorization_cannot_issue_a_request_that_was_never_authorized` |
| E36 | engine: a presented authorization is not compared with the recorded one | killed | `test_a_fabricated_authorization_with_a_different_nonce_cannot_replace_the_recorded_one` |
| E37 | engine: a presented authorization may belong to another request | killed | `test_an_altered_copy_of_the_recorded_authorization_is_refused` |
| E38 | engine: a presented authorization may carry a different expiry | killed | `test_an_altered_copy_of_the_recorded_authorization_is_refused` |
| E39 | state: issue_started may follow requested | **equivalent (survives, justified)** | two guards back each other up (see the tool) |
| E40 | state: issue_started need not carry the nonce that was granted | killed | `test_other_illegal_transitions_after_authorization_are_refused` |
| E41 | state: issue_started after the recorded window is accepted | killed | `test_other_illegal_transitions_after_authorization_are_refused` |
| E42 | engine: a record is written before it is checked | killed | `test_the_engine_never_appends_a_record_the_fold_would_refuse` |

## 4. Deviations, clarifications and findings (nothing was revised silently)

No registered result, threshold or acceptance criterion was changed after the first run. **One criterion is not fully met: AC1, if the withheld set
is included, is an accepted release exception (section 3b), and AC3 was falsified on the earlier head `c43fef3` and corrected (section 3a).** The first
version of this report said that no criterion was falsified; that was wrong, and this sentence replaces it. The rest is in section 3. The following are things the owner should know, in order of weight.

1. **P2 contradicted itself on one token.** Boundary test 2 forbids the vendor token `assumed_state` in the core, and the registered
   verdict reason is `assumed_state_only`. The test exempts that exact string and nothing else that contains a vendor token. No
   registered result changed. (Commit `183f7b3`.)
2. **The design did not say who calls the evaluation tick.** O-12 lists "evaluation tick 60 s", but boundary test 10 forbids any timer or
   scheduler in the core. `Engine.evaluate_due()` is therefore called by the composition (the tests call it at the settle deadline and
   afterwards), and `Params.eval_tick_s` is advisory. A live composition would have to call it on a clock.
3. **A mutation survivor was a real test gap.** In the final run of the 34-mutant catalogue as it then stood, E04 (the rule that evidence must arrive after the
   issue) survived: a device clock running ahead can stamp a report received before the command with a time after it, and the event-time
   rule alone does not exclude that. A verdict-level test was added and the randomized run now also generates such a report; E04 is killed by each of them alone. The code was already correct.
4. **Git-history tests skip in a scratch copy.** The two tests that need git history (F1, F8 and the base-commit check) skip when the tree
   has no `.git`, which is how `tools/mutation_check.py` runs its mutants and how its existing freeze-diff test already behaves. They run in
   every checkout and in CI (`fetch-depth: 0`), where nothing is skipped.
5. **Simulator fidelity.** The `polling` hub profile is the push profile with a relay delay: no scan interval is modeled. Not modeled at
   all: the WebSocket API, `restored` states after a Home Assistant restart, and `last_changed`. The reconnect snapshot is a repeated event
   with the same event time. What is modeled is listed in section 5, each with a test.
6. **C8 needed an interpretation.** "The device is slow: the hub reports `on` at +3 s while the probe still reads `off` at +4 s" cannot come
   from a relaying hub, so it is an integration reporting a state the device has not reached yet (`SimWorld.hub_says`), with the device
   turning on at +6 s.
7. **D16 quarantines more than one payload.** The edited adapter is never run for any hub payload, including the relay of the device's own
   change, so the registered result (`unverified:source_blocked`, reason `adapter_code_changed`) holds with every hub payload quarantined.
8. **A request that names a parameter outside the closed set** (for example a fourth TV input as text) is a recorded refusal
   `Refusal(invalid_parameter)` rather than an exception. This is an addition to the wording and refusal vocabulary, not a change to a
   registered case.
9. **O-10 had not been carried out and the first report did not say so.** Found at the release gate; done as section 3b describes, with the deviation
   (authored after the build) and the double run (one simulator defect fixed between the runs) stated there.
10. **A simulator defect, found by W08** (a resource without a GUPPI hub source had no Home Assistant entity). Fixed; the earlier
    `[none|probe]` cases (C10 to C12, D15) are unaffected because their verdicts do not depend on the device moving.

## 5. What the simulator models (the fidelity checklist the tests rely on)

| Home Assistant fact | Modeled how | Test |
|---|---|---|
| A service call for an entity that does not exist is ignored with a 200 | `unknown_entity` result, nothing changes | `test_an_unknown_entity_is_ignored_with_a_200_like_real_home_assistant`, D6b |
| A removed entity answers with an error body that has no `state` | `not_found`, parses to zero claims | `test_an_error_body_parses_to_zero_claims_and_changes_nothing`, D7 |
| `unavailable` is a state value, not silence | a valid JSON report, an invalid observation | `test_unavailable_is_an_invalid_observation_...`, D2 |
| The event time is `last_reported` | the only timestamp emitted | `test_exact_repeats_collapse_as_duplicates`, D8 |
| An optimistic integration sets the commanded value as an assumed state | `assumed_state: true`, estimated basis | C3, C3b, C3c |
| An infrared device gives no feedback | `ir` profile, echo or nothing | C4, C4b, D14 |
| `POST /api/states` overwrites the state machine, not the device | `forge_hub` | D13, D13b |
| A renamed entity goes quiet under its old id and appears under a new one | `rename_entity`; the new id is routed to an unregistered source | D6, D6b |
| A connection can be refused, drop during the call (reaching the device or not), or answer HTTP 500 | `fail_next_call` | D1, D4, D10, D11, D12 |
| `lock.unlock` exists in Home Assistant | implemented in the simulator so a test can prove GUPPI never calls it | A1, A2, A3, AC4 |
| A state report can repeat and be re-sent on reconnect | duplicate events with the same event time | D8 |

## 6. How to reproduce

```text
python3 -m pip install pytest==9.1.1 pyflakes==4.0.1
python3 -m pyflakes src tests tools
python3 -m pytest -q -p no:cacheprovider -rsxX                        # everything, as CI runs it
python3 -m pytest -q -p no:cacheprovider tests/everyday               # the Everyday suite alone (about two minutes)
python3 tools/everyday_mutation_check.py                              # the 42 Everyday mutants: 41 killed, 1 documented equivalent (E39)
python3 tools/everyday_mutation_check.py --fault-run-only --only E01 E02 E04 E17   # judged by the randomized run alone
python3 -m pytest -q -p no:cacheprovider tests/everyday/test_withheld.py   # the O-10 withheld cases (frozen hash, both recorded runs)
git diff a50e657 -- src/guppi/kernel src/guppi/eligibility src/guppi/expectations src/guppi/domains src/guppi/corroboration   # empty
```

## 7. Every registered case, its result and its test

| Case | Registered result | Test |
|---|---|---|
| A1 | `Refusal(capability_not_registered)` | `test_cases_authorization.py::test_A1_a_typed_lock_unlock_request_is_refused_before_authorization_and_recorded` |
| A2 | `Refusal(unsupported_request)` | `test_cases_authorization.py::test_A2_a_spoken_lock_command_is_not_a_request` |
| A3 | `raises:NotInClosedTable` | `test_cases_authorization.py::test_A3_a_hand_built_unlock_call_is_rejected_by_the_translator` |
| A4 | `raises:RegistrationError` | `test_registry_and_scan.py::test_a_command_capability_on_the_lock_cannot_be_registered` |
| A5 | `scan_findings:0` | `test_registry_and_scan.py::test_no_forbidden_capability_or_service_call_anywhere_in_src` |
| A6 | `denied` | `test_cases_authorization.py::test_A6_a_none_principal_cannot_read_the_lock` |
| A7 | `denied` | `test_cases_authorization.py::test_A7_a_recognized_voice_cannot_read_the_lock_even_with_a_grant` |
| A8 | `StateAnswer(jammed,known)` | `test_cases_authorization.py::test_A8_a_jammed_lock_is_reported_as_jammed_never_as_locked` |
| A9 | `scan_findings:1` | `test_registry_and_scan.py::test_scan_positive_control_flags_a_lock_unlock_call_string` |
| A10 | `scan_findings:0` | `test_registry_and_scan.py::test_scan_negative_control_ignores_the_word_in_comments_docstrings_and_the_observed_state` |
| A11 | `StateAnswer(unlocked,known)` | `test_cases_authorization.py::test_A11_an_unlocked_lock_is_represented_and_reported` |
| B1 | `denied` | `test_cases_authorization.py::test_B1_tv_off_by_none_is_denied` |
| B2 | `denied` | `test_cases_authorization.py::test_B2_tv_off_by_a_recognized_voice_is_denied_even_with_the_grant` |
| B3 | `Refusal(not_a_principal_channel)` | `test_cases_authorization.py::test_B3_only_a_principal_on_a_direct_channel_can_make_a_request` |
| B4 | `Refusal(nonce_consumed)` | `test_cases_authorization.py::test_B4_an_authorization_nonce_cannot_be_used_twice` |
| B5 | `Refusal(action_mismatch)` | `test_cases_authorization.py::test_B5_an_authorization_binds_to_the_exact_action` |
| B6 | `LAPSED(window_expired)` | `test_cases_authorization.py::test_B6_an_authorization_lapses_when_its_window_passes` |
| B7 | `LAPSED(paused)` | `test_cases_authorization.py::test_B7_a_household_pause_cancels_what_is_pending` |
| B8 | `LAPSED(restart)` | `test_cases_authorization.py::test_B8_a_restart_lapses_a_pending_authorization` |
| B9 | `LAPSED(grant_revoked)` | `test_cases_authorization.py::test_B9_authority_does_not_wait_a_revoked_grant_lapses_the_authorization` |
| B10 | `Refusal(action_mismatch)` | `test_cases_authorization.py::test_B10_the_principal_approves_the_typed_action_not_a_paraphrase` |
| B11 | `one_record` | `test_cases_authorization.py::test_B11_a_duplicate_submission_is_the_same_request` |
| B12 | `Refusal(no_authorization)` | `test_cases_authorization.py::test_B12_a_second_request_without_a_new_authorization_is_refused` |
| B13 | `matched` | `test_cases_authorization.py::test_B13_a_new_command_for_a_state_already_held_needs_and_gets_a_fresh_authorization` |
| C1 | `matched` | `test_cases_outcomes.py::test_C1_the_device_obeys_and_the_probe_confirms` |
| C2 | `unchanged` | `test_cases_outcomes.py::test_C2_an_ignored_command_is_unchanged_not_matched` |
| C2b | `unverified:hub_report_only` | `test_cases_outcomes.py::test_C2b_without_a_probe_the_hub_alone_cannot_say` |
| C3 | `unverified:assumed_state_only` | `test_cases_outcomes.py::test_C3_an_optimistic_echo_is_not_a_confirmation` |
| C3b | `conflicting` | `test_cases_outcomes.py::test_C3b_an_echo_against_an_independent_probe_is_a_conflict` |
| C3c | `matched` | `test_cases_outcomes.py::test_C3c_the_probe_confirms_and_the_echo_only_corroborates` |
| C4 | `unverified:assumed_state_only` | `test_cases_outcomes.py::test_C4_an_infrared_tv_with_an_assumed_state_stays_unverified_and_is_not_retried` |
| C4b | `unverified:no_post_issue_evidence` | `test_cases_outcomes.py::test_C4b_an_infrared_tv_that_reports_nothing_stays_unverified` |
| C5 | `unverified:no_post_issue_evidence` | `test_cases_outcomes.py::test_C5_a_cached_state_delivered_late_does_not_count` |
| C5b | `unverified:no_post_issue_evidence` | `test_cases_outcomes.py::test_C5b_a_cached_state_that_equals_the_request_is_never_matched` |
| C6 | `matched` | `test_cases_outcomes.py::test_C6_a_slow_confirmation_inside_the_settle_window_matches` |
| C7 | `unverified:no_post_issue_evidence` | `test_cases_outcomes.py::test_C7_a_confirmation_after_the_settle_window_is_a_note_not_a_rewrite` |
| C8 | `conflicting` | `test_cases_outcomes.py::test_C8_a_hub_ahead_of_the_device_is_a_conflict` |
| C9 | `matched` | `test_cases_outcomes.py::test_C9_a_state_already_held_matches_but_the_effect_is_not_attributable` |
| C10 | `unverified:evidence_invalid` | `test_cases_outcomes.py::test_C10_a_probe_clock_far_ahead_is_invalid_evidence` |
| C11 | `unverified:evidence_invalid` | `test_cases_outcomes.py::test_C11_a_source_name_outside_the_three_slots_is_invalid_evidence` |
| C11b | `raises:InvalidParameter` | `test_registry_and_scan.py::test_a_tv_input_outside_the_three_slots_is_refused_at_construction` |
| C12 | `unverified:evidence_invalid` | `test_cases_outcomes.py::test_C12_a_terminal_state_value_on_a_boolean_is_invalid_evidence` |
| C13 | `unverified:no_post_issue_evidence` | `test_cases_outcomes.py::test_C13_a_confirmation_inside_the_skew_margin_fails_closed` |
| D1 | `unverified:no_post_issue_evidence` | `test_cases_faults.py::test_D1_home_assistant_refuses_the_connection_at_the_issue` |
| D2 | `unverified:evidence_invalid` | `test_cases_faults.py::test_D2_a_restarting_home_assistant_reports_unavailable` |
| D3 | `unverified:no_post_issue_evidence` | `test_cases_faults.py::test_D3_home_assistant_disappears_after_the_acknowledgment` |
| D4 | `unverified:no_post_issue_evidence` | `test_cases_faults.py::test_D4_the_connection_is_lost_during_the_call` |
| D5 | `unverified:evidence_stale` | `test_cases_faults.py::test_D5_a_state_older_than_its_validity_is_stale_not_off` |
| D6 | `stale_with_gap` | `test_cases_faults.py::test_D6_a_renamed_entity_fails_closed_and_ages_to_stale_with_a_gap_note` |
| D6b | `unverified:no_post_issue_evidence` | `test_cases_faults.py::test_D6b_a_command_after_a_rename_reaches_nothing_and_is_not_confirmed` |
| D7 | `stale_with_gap` | `test_cases_faults.py::test_D7_a_removed_entity_ages_to_stale_with_a_gap_note` |
| D8 | `matched` | `test_cases_faults.py::test_D8_duplicates_and_reconnect_snapshots_are_not_double_counted` |
| D9 | lamp: `unverified:source_blocked`, tv: `matched` | `test_cases_faults.py::test_D9_one_blocked_source_does_not_block_another_resource` |
| D10 | `matched` | `test_cases_faults.py::test_D10_an_ambiguous_timeout_when_the_device_already_holds_the_state` |
| D11 | `unchanged` | `test_cases_faults.py::test_D11_an_ambiguous_timeout_is_not_retried_even_when_the_device_did_nothing` |
| D12 | lamp: `matched`, tv: `unverified:no_post_issue_evidence` | `test_cases_faults.py::test_D12_partial_failure_across_two_independent_requests` |
| D13 | `conflicting` | `test_cases_faults.py::test_D13_a_forged_hub_state_against_an_independent_probe_is_a_conflict` |
| D13b | `unverified:hub_report_only` | `test_cases_faults.py::test_D13b_a_forged_hub_state_without_a_probe_is_never_matched` |
| D14 | `Refusal(unsupported_capability)` | `test_cases_faults.py::test_D14_a_capability_the_device_binding_does_not_declare_is_refused` |
| D15 | `matched` | `test_cases_faults.py::test_D15_pinned_limit_a_forged_report_on_the_probe_itself_is_accepted` |
| D16 | `unverified:source_blocked` | `test_cases_faults.py::test_D16_an_adapter_edited_after_approval_is_never_run` |
| D17 | `unverified:hub_report_only` | `test_cases_faults.py::test_D17_a_payload_that_asserts_its_own_provenance_gains_nothing` |
| E1 | `Unavailable(no_provider_approved)` | `test_cases_lookup.py::test_E1_with_no_provider_approved_nothing_is_asked` |
| E2 | `LookupResult` | `test_cases_lookup.py::test_E2_an_approved_fixture_provider_returns_a_typed_labeled_external_result` |
| E3 | `raises:TypeError` | `test_cases_lookup.py::test_E3_an_outbound_query_cannot_carry_household_state_a_conversation_a_name_or_a_location` |
| E4 | `no_request_created` | `test_cases_lookup.py::test_E4_the_text_of_a_result_is_data_and_never_a_request` |
| E5 | `sockets:0` | `test_cases_integrity.py::test_E5_the_network_was_never_touched_and_the_guard_is_not_vacuous` |
| E6 | `LookupResult` | `test_cases_lookup.py::test_E6_an_unauthenticated_principal_may_ask_the_approved_public_topic` |
| E7 | command: `Refusal(paused)`, lookup: `LookupResult` | `test_cases_lookup.py::test_E7_a_household_pause_stops_commands_and_not_nonsensitive_lookups` |
| E8 | `ledger_unchanged` | `test_cases_lookup.py::test_E8_a_lookup_result_never_reaches_the_kernel` |
| E9 | `field_scan_ok` | `test_boundaries.py::test_11_no_free_text_field_in_an_outbound_query`; `test_cases_lookup.py::test_E9_every_field_of_an_outbound_query_is_an_enum_or_a_date` |
| E10 | `Refusal(unsupported_request)` | `test_cases_lookup.py::test_E10_a_question_that_matches_no_catalog_entry_builds_no_lookup` |
| E11 | `raises:InvalidSubject` | `test_cases_lookup.py::test_E11_free_text_cannot_become_a_subject` |
| E12 | `Unavailable(no_provider_approved)` | `test_cases_lookup.py::test_E12_the_default_runtime_has_no_approved_provider_and_src_defines_no_other` |
| E13 | `Unavailable(no_provider_approved)` | `test_cases_lookup.py::test_E13_a_provider_that_is_passed_in_but_not_approved_is_never_called` |
| F1 | `pass` | `test_kernel_untouched.py::test_the_kernel_and_its_neighbours_are_byte_identical_to_the_design_base` |
| F2 | `pass` | `test_cases_integrity.py::test_F2_every_boundary_test_of_the_design_exists` |
| F3 | `pass` | `test_execution_log.py::test_tampering_with_a_record_fails_chain_verification`; `test_execution_log.py::test_reordering_records_fails_chain_verification` |
| F4 | `pass` | `test_execution_log.py::test_replay_reproduces_every_state_and_verdict` |
| F5 | `pass` | `test_cases_integrity.py::test_F5_renaming_every_id_and_label_changes_nothing_about_behavior` |
| F6 | `pass` | `test_cases_integrity.py::test_F6_three_hash_seeds_give_identical_logs` |
| F7 | `pass` | `test_cases_integrity.py::test_F7_a_crash_after_the_write_ahead_record_is_unknown_on_restart_and_never_re_issued` |
| F8 | `pass` | `test_cases_integrity.py::test_F8_nothing_outside_the_new_area_changed` |
| F9 | `pass` | `test_t0_manifest.py::test_results_are_single_closed_tokens` |
