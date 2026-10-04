# Experiment 02 withheld cases: how they were authored

These cases were written **blind**. I authored them from the declared contract and the vendor document only, together
with Milestone A's kernel and CW-3 adapter, which I used to confirm what the kernel stores. I never read, imported or ran
anything under `src/guppi/expectations/`, `src/guppi/domains/`, `tests/expectations/`, `tests/exp02_support.py` or
`tools/exp02_report.py`.

| File | What it is |
|---|---|
| `cases.json` | The 68 cases (168 PWR-bearing sample items). sha256 `c23cc095092800c42b96c8dac5cecb15218b6a5a78974781918e2d4e3b78717b`. |
| `generate.py` | Deterministic generator. It holds every case definition and the hand-stated outcome, re-does the declared arithmetic, and refuses to write if the two disagree. Imports only the standard library. |
| `kernel_check.py` | Authoring aid. It replays every case through the **Milestone A** kernel and re-derives each outcome with my own literal reading of the contract over the stored rows. Imports only `tests/s3_support.py`, `guppi.kernel` and `guppi.sources`. |

Both scripts are run from the repository root:

```
python3 tests/fixtures/exp02_withheld/generate.py
python3 tests/fixtures/exp02_withheld/kernel_check.py
```

Running `generate.py` again reproduces the same sha256. The last `kernel_check.py` run reported: "68 cases replayed; PWR
observations stored valid=151 invalid=12. OK: every hand-stated expectation agrees with the replay". The other 5 PWR
items are never stored.

## Files I read

- `docs/experiments/02-expectation-contract.md`, in full. I labelled against "The contract" and "The declared
  expectation: real power within apparent power (version 1)". I re-read both sections after authoring, and they had not
  changed.
- `tests/fixtures/s3/vendor_spec.md`.
- `src/guppi/kernel/__init__.py` and `contract.py`, in full. In `interpret.py`: `_check_value`, `validate_claim` and
  `interpret_payload`. In `kernel.py`: the constructor (`max_future_skew_s=300`), `ingest`, `reinterpret`,
  `_derive_entry`, `project`, `quarantine_inspect` and `explain`.
- `src/guppi/sources/compressor_monitor.py`, in full.
- `tests/s3_support.py` and `tests/test_unfamiliar_source.py`, in full. I took the "watts" world from
  `test_F2_once_found_by_independent_measurement_...`.
- `tests/synthetic.py`, its first 120 lines (`FakeClock` and the two known sources), and `tests/conftest.py` with
  `pyproject.toml`, to check pytest collection.
- For realistic operating points: `tests/fixtures/s3/ground_truth.json` (running and idle values), the timeline and
  five fixture payloads (p019, p023, p029, p031, p035).
- Read-only git: `git status`, `git log`, `git show --stat`. The engineer committed while I worked, so `git log` showed
  me three commit subject lines, including "Experiment 02: engine and boundary tests; timeless observations overlap
  nothing". **I saw them only after `cases.json` had been generated and its sha256 recorded above.** I did not open those
  commits or their diffs, and I changed no case afterwards.

## Format details beyond the brief

- **`item`.** Each `truth[]` and `expected[]` entry carries `item`, the 0-based position of the sample item in its frame.
  Cases IV-10 to IV-12 have two items with the same age, so `(frame, age)` alone is not unique there.
- **What `expected` lists.** It lists every **PWR-bearing** sample item. Items without PWR must produce no assessment and
  are not listed. Any assessment for an unlisted item is therefore unexpected.
- **`no_assessment`.** Used where a PWR item exists on the wire but the kernel stores no PWR observation:
  - a quarantined frame: IV-07 (bad CRC) and IV-08 (FV 3.0.0, no mapping);
  - a saturated PWR=255, which the adapter withholds: IV-09.

  `binding` is `null` for IV-08, because no generation mapping applies.
- **`unevaluable_reasons`.** The sorted set of distinct codes. The `hand_calculation` text names the input each code
  concerns.
- **`TB`.** Clockless frames carry an explicit `["TB","omit"]` header item. Literal TBs are 8 upper-case hex digits,
  computed from T0. `"crc": "bad"` means any wrong CK value; `kernel_check.py` uses the correct value XOR 0x5A5A.
- **`context`.** Omitted for every watts-world case, because there is no % binding there, and for CN-01 to CN-03
  (context_missing).
- **Knowledge time.** Outcomes assume evaluation after every frame of the case has been delivered. See ambiguity 4.

## Method

**Device model** (`generate.py` docstring). Each sample has a ground truth `(P, I, V)` plus a declared fault model:

| Fault model | Parameter |
|---|---|
| What PWR truly means on the wire | `kind` |
| The device's nameplate | `np_dev` |
| Power-measurement error | `gain`, `err` |
| CT ratio | `ct` |
| IC resolution | `ic_lsb` |

Wire counts are rounded half-up from that model. Every truth satisfies `P <= V x I`, and the generator asserts it.

**Hand calculation.** I decided each outcome and reason by hand from the declaration and wrote it into the case
definition (`exp=`, `reasons=`, `why=`). For evaluable samples, the generator then computes, as exact `Fraction`s:

- `lhs`:
  - % binding: `PWR x nameplate_w / 100`;
  - firmware 1.x: `PWR x 25`;
  - watts world, firmware 2.x: `PWR x 1`.
- `rhs` = `(VL/10) x (IC/100)`.
- CONTRADICTED iff `lhs > rhs + 25`. Equality is CONSISTENT.

It asserts that this agrees with my hand label. `lhs_w` and `rhs_w` are exact decimals. Unevaluable reasons come from the
contract's definitions, and `kernel_check.py` cross-checked them against the kernel's stored rows.

**Truth flags**, the convention I used throughout:

- **`pwr_interpretation_correct`.** PWR truly means what the world's mapping says. It is false for:
  - the silent change to watts, read as %;
  - kW, VA or 0.1 W per count;
  - a calibration drift;
  - a CT ratio error (PWR is computed from the wrongly sensed current);
  - a garbled PWR.
- **`other_inputs_correct`.** False for:
  - an IC meaning change;
  - a CT ratio error;
  - IC or VL corrupted on the wire;
  - a device nameplate that differs from the declared context.
- **`within_applicability`.** False when a declared assumption fails:
  - `approved_scalings` fails for a CT ratio error or an IC meaning change;
  - `nameplate_context` fails when the device NP differs from the context;
  - `error_budget` fails when the residual error `|lhs - P_true| + |V_true x I_true - rhs|` exceeds 25 W on an otherwise
    correctly encoded reading;
  - a saturated reading is outside every assumption.

  A wrong PWR meaning is recorded in `pwr_interpretation_correct`, **not** here. Where that is the only fault,
  `within_applicability` stays true.
- **`identifiable`.** True for correct samples. For samples with a wrong meaning, it is true iff the declared outcome is
  `contradicted`. So a wrong sample that is unevaluable, for example because the kernel already stores it out of range,
  or because its IC is missing, is `identifiable: false`.

Under these conventions no correct, in-applicability sample is contradicted by the contract (checked: 108 such samples,
0 contradicted).

## How each category was derived

| Category | Cases | PWR samples | Derivation |
|---|---|---|---|
| control | 5 | 20 | Correct readings: firmware 2.x % (running ~1.85 kW, idle ~40 W), firmware 1.x 25 W/count on 2E90B4 in both worlds, and firmware 2.x watts in the watts world. All CONSISTENT. |
| near_limit_correct | 5 | 10 | PF ~0.999-0.9999 with PWR rounding up ~12.4 W and IC/VL quantising down (worst case ~14 W of 25), in all three encodings. NL-04 and NL-05 deliberately exceed the budget (+2.5 % / +3 % power gain): one CONTRADICTED and two CONSISTENT, all `within_applicability: false`. |
| near_tolerance_violation | 9 | 18 | Exact equality and minimal excess (0.001 W in % and watts bindings, 0.01 W, one IC count). Faults: wrong device NP, the silent change at a 2 W standby, +35/+36/+42 W measurement errors. Also: the closest a correct in-budget reading gets (NT-05, margin 0.82 W); VA reported as W (unidentifiable upward change); the B-F2-1 idle pattern far above the bound; 0.1 W/count, where running goes out of range (input_invalid) and idle is CONTRADICTED. |
| missing | 4 | 8 | IC or VL absent from the sample and from the whole payload: input_missing. MS-03 is absent from the sample only, while sibling items carry it: input_not_co_sampled. |
| stale | 5 | 17 | Later frame with PWR and no IC/VL after a full frame: input_missing (older, non-overlapping). ST-03 is a clockless later frame whose windows contain the older instants: input_not_co_sampled. ST-04 is a silent-change sample that pairing with old IC/VL would have "caught", but it is not pairable. ST-05 is a complete frame delivered 2 h late: still evaluable. |
| delayed | 6 | 19 | Clockless delivery (receipt-bounded, identical intervals within a sample): evaluable. An identical frame received three times: 6 assessments, each paired only within its own payload. IC/VL only in a later frame with the same TB and ages: input_not_co_sampled. Two clockless frames at the same receipt instant with identical intervals: input_not_co_sampled. A clockless retransmission with overlapping windows: 4 CONSISTENT. TB = receipt - 110 s: evaluable. |
| invalid | 13 | 29 | See the breakdown below. |
| non_overlapping | 5 | 7 | PWR and IC/VL in different items of one frame: input_not_co_sampled. In different frames with distinct instants (5 min apart, or only 5 s apart) or non-overlapping clockless windows: input_missing. |
| correlated_same_device | 7 | 14 | CT ratio x0.80 and x1.25 (IC and PWR scale together: CONSISTENT, intrinsically unidentifiable). An IC meaning change alone is CONTRADICTED at running load although PWR is right, and passes at idle. IC and PWR meaning changes together: CONSISTENT. Device NP re-programmed to 1500 W: CONTRADICTED. To 3500 W: CONSISTENT. The silent change masked by an IC 0.1 mA/count change: CONSISTENT. |
| downward_drift | 4 | 14 | W to kW in the watts world (B-F2-2), a gradual -2 % to -12 % drift, kW read as %, and firmware 1.x drift of -10 % and -15 %. All CONSISTENT, `identifiable: false`, as the upper bound requires. |
| context | 5 | 12 | % binding without a context: context_missing, including a silent-change sample that would otherwise be CONTRADICTED. The power_w binding is unaffected in the same case. Context 2000 W is CONSISTENT where 2500 W would false-alarm. Context 2430 W (24.3 W/%) gives exact equality and a one-IC-count excess. |

The invalid category breaks down as follows:

| Case | Defect | Outcome |
|---|---|---|
| IV-01 | VL non-numeric, IC > 100 A, VL > 300 V, IC negative | input_invalid |
| IV-02 | PWR non-numeric; PWR 6400 W | input_invalid |
| IV-03 | TB +600 s, so every sample is more than 300 s ahead | input_invalid |
| IV-04 | TB +400 s: the age-24 sample lands at +280 s and is stored valid | age 24 evaluable; age 0 input_invalid |
| IV-05 | 2E90B4 on firmware 2.x in the watts world (not authorised) | input_invalid |
| IV-06 | Unregistered device ABCDEF | input_invalid (see ambiguity 3) |
| IV-07 | Bad CRC | no_assessment |
| IV-08 | FV 3.0.0 | no_assessment |
| IV-09 | Saturated PWR=255 | no_assessment |
| IV-10 | Two same-age items with different values | input_ambiguous |
| IV-11 | Two identical same-age items | input_ambiguous |
| IV-12 | A same-age duplicate without PWR | input_ambiguous |
| IV-13 | Silent change at running load: out of % range | input_invalid |

Totals:

| Outcome | Count |
|---|---|
| consistent | 99 |
| contradicted | 14 |
| unevaluable: input_invalid | 16 |
| unevaluable: input_missing | 13 |
| unevaluable: input_not_co_sampled | 10 |
| unevaluable: context_missing | 6 |
| unevaluable: input_ambiguous | 5 |
| no_assessment | 5 |

By truth class:

| Truth class | Count |
|---|---|
| Correct, inside applicability | 108 |
| Correct, outside applicability | 8 |
| Wrong meaning, identifiable | 11 |
| Wrong meaning, not identifiable | 41 |

## Kernel behaviour confirmed by running Milestone A code

I confirmed these first with a scratch probe and then for every case with `kernel_check.py`. Both build the worlds with
`S.onboarded_world()` + `S.release()`, plus the F2 operator split for "watts", and ingest `S.cw3_frame` payloads with the
clock set to T0 + offset.

- **Duplicate ages.** A frame with two sample items of the same age is accepted: `parse_frame` does not check ages. Both
  items' claims are stored valid with identical instants. So `input_ambiguous` is exercisable (IV-10 to IV-12).
- **Clock ahead.** The future check is per sample: a sample time later than receipt + 300 s is stored invalid
  (`timestamp_ahead_of_receipt`), with `time_basis = none`, `observed_at_us` set, and no earliest/latest. Exactly +300 s
  is valid. A frame whose TB is ahead can therefore mix valid and invalid samples (IV-04).
- **No TB.** TB omitted or `00000000` gives `receipt_bounded` claims with interval `[r - 5*age - 120 s, r - 5*age]`, all
  valid.
- **Bad values.** Non-numeric or negative values give `value_type_mismatch`. IC > 10000 counts, VL > 3000 counts,
  firmware 2.x % PWR > 255 and watts PWR > 6375 give `value_out_of_range`. IC = 0 and VL = 0 are valid.
- **Saturation.** PWR = 255 produces no power observation (it is recorded as unmapped `PWR_saturated_at_age`).
- **Unauthorised devices.** 2E90B4 on firmware 2.x (both worlds) and an unregistered device are stored invalid with
  `target_not_authorized` for every claim.
- **Quarantine.** A bad CRC is quarantined with `adapter_error`. FV 30000 is quarantined with `schema_version_unknown`.
  Neither produces observations.
- **Watts world.** Firmware 2.x frames from 7C41D9 after T0 are interpreted by revision 4 (`cw3@watts`) as `power_w`
  at 1 W/count. Firmware 1.x is unchanged at 25 W/count for both devices.
- **No interference.** None of my case frames' times coincide with or overlap Milestone A's fixture observations: the
  replay includes the whole world and agrees with every `input_missing` label.

## Where the contract was ambiguous to me

I stated my choice in each case rather than guessing silently.

1. **Identical duplicates (IV-11).** Two same-age items with identical values: are they ambiguous? I labelled them
   `input_ambiguous` by the literal definition ("more than one co-sampled candidate"). An implementation might
   reasonably treat agreeing duplicates as one.
2. **Retransmissions (DL-02, DL-05).** I read "raw payload" as the individual raw ledger entry, and the contract also
   requires the same current interpretation. So each copy pairs only with itself and is CONSISTENT. An implementation
   that keyed payloads by sha256 would see two candidates (ambiguous) or one assessment fewer.
3. **Unregistered resource (IV-06).** Is an assessment produced for a PWR observation of a resource nobody registered?
   The brief says "one assessment for every PWR observation of the binding's property", so I expect `input_invalid`. An
   implementation that enumerates only registered resources would produce none.
   - Relatedly, I avoided 2E90B4 under firmware 2.x in the **documented** world. It would be a % subject with no
     per-resource nameplate context, and I could not tell whether `context_missing` should accompany `input_invalid`.
4. **Knowledge time (DL-03).** I assume evaluation after all frames of a case. Evaluated at f1's knowledge time, the
   later IC/VL would not exist yet, and the reason would be `input_missing` instead of `input_not_co_sampled`.
5. **Invalid subject without a time interval (IV-03, IV-04 age 0).** The subject has `time_basis none`. I treat its
   same-sample IC/VL (identical `observed_at`, identical absent interval, same payload) as co-sampled, and expect only
   `input_invalid`. An implementation could additionally report `input_not_co_sampled` or `input_missing` if it cannot
   align observations that have no interval.
6. **Multiple defects.** I kept every unevaluable case to one reason code, apart from the same code for both IC and VL.
   The contract does not say whether all applicable reasons must be reported or only the first, so mixed cases were
   avoided.
7. **Stale but co-sampled (ST-05).** A complete frame two hours old: is it evaluable? The rules list "stale" input as
   unevaluable, but also say assessments are about the sample, not about now. I took "stale" to mean an input older than
   the subject (not co-sampled), and labelled ST-05 CONSISTENT.
8. **Event time after receipt (IV-04 age 24).** A sample stored valid with an event time 280 s after receipt (inside
   the kernel's skew allowance) is labelled evaluable. The kernel holds it valid, and nothing in the contract excludes
   it.
9. **Saturated PWR (IV-09).** I labelled it `no_assessment`, because no PWR observation exists. One could argue that a
   PWR present on the wire but withheld should yield `input_invalid`, but the expectation reads only kernel evidence.
10. **`unit_mismatch`.** No case exercises it. Through CW-3 frames and the approved mappings, every valid PWR, IC and VL
    observation arrives in its property's canonical unit, so a frame cannot produce a unit mismatch.
11. **`within_applicability` for wrong-meaning samples.** The convention above is mine: a meaning fault goes in the
    `*_correct` flags, and an assumption fault (scaling, nameplate, budget) in `within_applicability`. A harness that
    scores FP only on correct, in-applicability samples is unaffected by this choice.
12. **Physically odd but legal truths.** NT-03 (2 W real power at 0.10 A, PF 0.08) and the NL-01/NL-03 power factors of
    0.9998-0.99996 are chosen to sit on the bound. They are synthetic edge points, not typical compressor behaviour.
