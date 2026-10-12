# Withheld case author kit: Everyday 0.1 (O-10)

You are the **independent author** of a small withheld test set for GUPPI Everyday 0.1, a *simulated* household assistant. You have not
seen the implementation or its tests and must not look for them: use only the three files in this directory. Do not read anything else
on this machine. You cannot run anything; you write expectations from the design, as a specifier would.

Files: `DESIGN.md` (the approved design; section 5.3 is the verdict table, section 7 the registered cases, 3.3 the device profiles),
`HA_FIDELITY.md` (research notes on how real Home Assistant behaves: use them to pick **realistic faults and edge cases**).

## Your job
Write **15 cases** (exactly 15, ids W01..W15) to `cases.json` in the output directory you are given. Aim at what the 84 registered cases in
DESIGN.md section 7.2 do **not** already cover: awkward combinations, Home Assistant behaviors from HA_FIDELITY.md that the design must
survive, boundary timings (just inside / just outside the settle window, the skew margin, the validity window), interactions between a
fault and a profile, and at least three cases that involve the TV or the lock. Do not copy a registered case with different words.

Each case has **one** expected result token. Never write "A or B". If DESIGN.md does not determine the result, the case is ambiguous: do
not include it; list it under `"ambiguities"` instead and write a replacement case. Derive each expected result from the rules in
DESIGN.md (the verdict table in 5.3, the lifecycle in 4, the authorization model in 3.5), and write the derivation in `"derivation"`.

## Case format (JSON)
```json
{
  "author_note": "who/when/anything the reader should know",
  "ambiguities": ["design questions you found, if any"],
  "cases": [
    {
      "id": "W01",
      "fidelity_item": "which HA_FIDELITY.md item or design rule this probes",
      "title": "one line",
      "derivation": "how the expected token follows from DESIGN.md",
      "rig": {"lamp": ["push", "probe"], "tv": ["none", "none"], "lock": ["none", "none"]},
      "device": {"lamp": {"obeys": true, "obey_delay_s": 0}},
      "hub": {"lamp": {"relay_delay_s": 1, "echo_delay_s": 3}},
      "baseline": [{"resource": "lamp", "value": "off", "at": -10}],
      "principal": "strong",
      "command": "lamp.power.set:on",
      "fault_on_call": null,
      "events": [{"at": 3, "kind": "probe_report", "resource": "lamp"}],
      "expected": "matched",
      "expected_calls": 1
    }
  ]
}
```
* `rig`: per resource `[hub profile, probe]`. Hub profile: `push`, `poll`, `opt` (optimistic), `ir` (infrared, no feedback), `none` (no
  hub source). Probe: `"probe"` (an independent device-telemetry feed exists) or `"none"`. A resource not listed has no sources.
  Resources: `lamp`, `tv`, `lock` (the lock is read-only, and only ever has a hub source).
* `device` (optional): `obeys` (default true) and `obey_delay_s` (default 0): when the device really changes after a command.
* `hub` (optional): `relay_delay_s` (push/poll: how long after the device changed the hub reports it, default 1), `echo_delay_s`
  (opt/ir: how long after a call the hub reports the commanded value as an assumed state; default 1; `null` = never).
* `baseline` (optional list): the device really is `value` (lamp/tv: `"on"`/`"off"`; lock: one of `locked unlocked locking unlocking
  jammed open opening`; tv may add `"input": "input_1"|"input_2"|"input_3"`), and every source that exists for it reports that at time `at`
  seconds relative to the command (negative = before). With no baseline entry the resource has never been reported.
* `principal`: `strong` (simulated strong, holds every grant), `voice` (a recognized voice that holds every grant), `none`.
* `command`: one of `lamp.power.set:on|off`, `tv.power.set:on|off`, `tv.input.select:input_1|input_2|input_3`, or `null` for a case with
  only a lock read; or `say`: an utterance instead of `command` (the grammar is deliberately small: see DESIGN.md 3.5).
* `read_lock`: optional `true` to also read the lock (as `principal`) at time 0; the case's result is then the read's token
  `StateAnswer(<value or none>,<status>)` or `denied`, and `command` must be `null`.
* `fault_on_call`: `null`, `refused` (connection refused), `lost_reached` (connection lost during the call, device was told),
  `lost_unreached` (lost, device was not told), `http_500` (error before any acknowledgment).
* `events`: a list, times in seconds relative to the command (t = 0). Kinds:
  `probe_report` (the probe reports the device's real state; optional `event_time_offset_s`: the report's own timestamp minus its
  arrival time, negative = a stale/cached report, positive = a clock running ahead);
  `probe_says` with `fields` (a raw probe report; lamp `{"on": true|false|"jammed"}`, tv `{"power": "on"|"off"|"x", "input": "hdmi_1"|"hdmi_2"|"hdmi_3"|"hdmi_4"}`; optional `ts_offset_s`);
  `hub_report` (the hub re-reports its current state; optional `event_time_offset_s`);
  `hub_says` with `state` (the hub's state machine is overwritten, as by a forged `POST /api/states`, or an integration reporting early);
  `hub_malformed` (an unparseable body arrives from the hub source); `hub_not_found` (the entity was removed: HA's 404 body);
  `hub_unavailable` (the hub reports state `unavailable`); `device_changes` with `fields` (the device really changes, e.g. someone
  flicks the switch: lamp `{"on": bool}`, tv `{"power": ..., "input": ...}`); `rename_entity` (the hub entity is renamed: the old id goes
  quiet and the new id's reports are not routed to any registered source).
  Every event has `resource` and `at`.
* `expected`: exactly one of: `matched`, `unchanged`, `other_state`, `conflicting`,
  `unverified:<reason>` with reason in `evidence_invalid evidence_stale source_blocked assumed_state_only hub_report_only no_post_issue_evidence`,
  `Refusal(<reason>)` (reasons seen in DESIGN.md such as `unsupported_request`, `unsupported_capability`, `not_a_principal_channel`,
  `paused`, `capability_not_registered`), `denied`, `StateAnswer(<value or none>,<known|stale|unknown|invalid|disputed|estimated>)`.
* `expected_calls` (optional): the number of Home Assistant service calls the simulator should have received.

Parameters (design O-12): authorization window 30 s, settle windows TV 15 s and lamp 5 s, skew margin 2 s, validity window 120 s. The
verdict is computed once, at the settle deadline, from what has arrived by then.

Return only the path of the file you wrote and a two-line note. Do not explain the cases in your reply; the file carries the derivations.
