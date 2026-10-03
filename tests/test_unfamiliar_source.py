"""Stage 2 - the unfamiliar source (requirement 6): a CompWatch CW-3 compressor monitor, invented blind by a separate agent.

Everything here was written against the *frozen* kernel.  Expected values come from the vendor's ground truth and the
vendor's spec, never from the adapter's own output.  Three tests document findings that the experiment surfaced rather
than behaviour that was designed (marked FINDING): a limit, a gap, and a vendor-materials discrepancy.
"""
from __future__ import annotations

import dataclasses
import json
import re
from datetime import datetime, timedelta
from fractions import Fraction
from types import SimpleNamespace

import pytest

import s3_support as S
from guppi.kernel import ConformanceFailure, Disposition, EvidenceKernel, Reason, Status
from guppi.kernel import contract as c
from guppi.sources import compressor_monitor as cw3
from synthetic import T0, FakeClock

D1, D2 = (cw3.resource_id(d) for d in S.DEVICES)          # 7C41D9 (firmware 1.x then 2.0.0), 2E90B4 (firmware 1.4.1)


def zone_snapshot(world):
    now = T0 + timedelta(seconds=120)
    return [dataclasses.replace(world.kernel.project(world.ids.zone, p, now=now), upto_seq=0)
            for p in (world.ids.temperature, world.ids.setpoint, world.ids.fan_on)]


def valid_rows(kernel, raw_seq):
    return sorted((r["resource_id"], r["property"], c.dec_value(r["value"]), r["observed_at_us"])
                  for r in S.rows_for(kernel, raw_seq) if r["quality"] == "valid")


def wanted(n, version, approved_only=True):
    """The ground truth, as stored: approved and decoded values as interpreted; unapproved enumerations as the codes reported."""
    key = lambda v: c.to_fraction(v) if c.to_fraction(v) is not None else v      # noqa: E731
    out = []
    for e in S.expected_observations(n, version):
        unapproved = e.property in S.UNVALIDATED[version]
        if approved_only and (unapproved or not S.decodes(n, version, e.property, e.value)):
            continue
        out.append((e.resource_id, e.property, key(S.as_reported(e.property, e.value) if unapproved else e.value), c.to_us(e.observed_at)))
    return sorted(out)


def undecoded(n, version):
    """State claims whose code no measured frame validated for this device: kept as the code reported, never given a meaning."""
    return sorted((e.resource_id, e.property, S.as_reported(e.property, e.value), c.to_us(e.observed_at)) for e in S.expected_observations(n, version)
                  if e.property == "state" and not S.decodes(n, version, e.property, e.value))


def unapproved_rows(kernel, raw_seq, version):
    """Claims for properties no independent measurement has validated: kept exactly as reported, but unauthorised."""
    return [r for r in S.rows_for(kernel, raw_seq) if r["property"] in S.UNVALIDATED[version]]


def reasons_in(kernel, raw_seq):
    return {tuple(json.loads(r["reasons"])) for r in S.rows_for(kernel, raw_seq)}


def unmapped(kernel, raw_seq):
    row = kernel._conn.execute("SELECT unmapped FROM interpretation WHERE raw_seq = ? ORDER BY interp_id DESC LIMIT 1", (raw_seq,)).fetchone()
    return json.loads(row[0])


@pytest.fixture(scope="module")
def s3():
    """The whole story once: known sources hold some state, the unfamiliar traffic arrives first, understanding is then established
    explicitly, and the quarantined traffic is released.  Tests read from it; none mutate it."""
    def prelude(world):
        world.s1()
        world.s2("75.2")

    world, receipts = S.onboarded_world(prelude)
    kernel = world.kernel
    before = SimpleNamespace(
        zone=zone_snapshot(world), observations=kernel._conn.execute("SELECT COUNT(*) FROM observation WHERE resource_id NOT LIKE 'hvac.zone%' AND resource_id NOT LIKE 'q9%'").fetchone()[0],
        quarantined=kernel.quarantine_inspect(cw3.SOURCE_ID), raw={e["seq"]: e["body"] for e in kernel.events("raw") if e["source_id"] == cw3.SOURCE_ID})
    mapping_ids = S.release(world, receipts)
    return SimpleNamespace(world=world, kernel=kernel, receipts=receipts, raw={n: r.raw_seq for n, r in receipts.items()}, before=before, mapping_ids=mapping_ids)


# ------------------------------------------------------------------ before anyone understands it

def test_unfamiliar_traffic_is_quarantined_with_nothing_lost_and_nothing_trusted(s3):
    assert len(s3.receipts) == 35
    assert {r.disposition for r in s3.receipts.values()} == {Disposition.QUARANTINED}
    assert {r.reasons for r in s3.receipts.values()} == {(Reason.UNREGISTERED_SOURCE,)}
    assert all(r.observation_ids == () for r in s3.receipts.values()) and s3.before.observations == 0
    assert [s3.before.raw[r.raw_seq] for r in s3.receipts.values()] == [S.PAYLOAD[n] for n in sorted(s3.receipts)]     # byte-exact, in order
    assert len(s3.before.quarantined) == 35 and all(e.reasons == (Reason.UNREGISTERED_SOURCE,) for e in s3.before.quarantined)


def test_pwr_75_alone_is_ambiguous_and_stays_unknown_until_someone_establishes_what_it_means():
    """The report's own example.  Frame 1 says PWR=75; whether that is 75 W, 75 % or 1875 W depends on a firmware-versioned definition."""
    clock = FakeClock(S.RECEIVED[1])
    kernel = S.new_kernel(clock)
    receipt = kernel.ingest(cw3.SOURCE_ID, S.PAYLOAD[1])
    assert "PWR=75" in S.text(1) and receipt.reasons == (Reason.UNREGISTERED_SOURCE,)
    S.register_everything(kernel)
    assert kernel.ingest(cw3.SOURCE_ID, S.PAYLOAD[1]).reasons == (Reason.NO_APPROVED_MAPPING,)           # identity is not meaning
    kernel.propose_mapping(cw3.mapping("1", S.DEVICES), actor="operator")
    assert kernel.ingest(cw3.SOURCE_ID, S.PAYLOAD[1]).reasons == (Reason.NO_APPROVED_MAPPING,)           # a proposal is not approval
    assert all(p.status is Status.UNKNOWN for p in kernel.project_all(now=S.RECEIVED[1]))


def test_a_wrong_reading_of_pwr_is_refused_by_independently_measured_values():
    clock = FakeClock(S.RECEIVED[6])
    kernel = S.new_kernel(clock)
    S.register_everything(kernel)
    one_watt_per_count = kernel.propose_mapping(cw3.mapping("1", S.DEVICES, power_w_per_count=1), actor="operator")     # the naive "PWR is watts" reading
    with pytest.raises(ConformanceFailure) as refused:
        kernel.approve_mapping(one_watt_per_count, actor="operator", rationale="PWR looks like watts", cases=[S.conformance_case(6, "1")])
    assert "power_w" in str(refused.value) and kernel.mapping_status(one_watt_per_count) == "proposed"
    assert kernel.events("mapping_approval_denied")[-1]["body"]["failures"]
    assert kernel.ingest(cw3.SOURCE_ID, S.PAYLOAD[6]).reasons == (Reason.NO_APPROVED_MAPPING,)


def test_a_mapping_cannot_be_approved_using_frames_from_the_silent_change():
    """Frame 31 was independently measured too: its PWR is in watts under an unchanged firmware marker.  Offered as proof for the
    percent-of-nameplate meaning, it contradicts it - so approval is refused."""
    kernel = S.new_kernel(FakeClock(S.RECEIVED[31]))
    S.register_everything(kernel)
    v2 = kernel.propose_mapping(cw3.mapping("2", S.DEVICES), actor="operator")
    with pytest.raises(ConformanceFailure):
        kernel.approve_mapping(v2, actor="operator", rationale="x", cases=[S.conformance_case(31, "2")])


# ------------------------------------------------------------------ after explicit approval: the traffic matches the vendor's ground truth

def test_approval_is_recorded_with_the_evidence_it_rested_on(s3):
    k = s3.kernel
    approvals = [e["body"] for e in k.events("mapping_approved") if e["source_id"] == cw3.SOURCE_ID]
    assert [a["mapping_id"] for a in approvals] == [s3.mapping_ids["1"], s3.mapping_ids["2"]]
    assert [a["case_count"] for a in approvals] == [4, 1] and all(a["cases_sha256"] and "independently measured" in a["rationale"] for a in approvals)
    assert k.events("reinterpret")[-1]["body"]["raw_seqs"] == sorted(s3.raw.values())                    # the release is an explicit, recorded act


@pytest.mark.parametrize("n, version", [(n, "1") for n in S.GOOD_V1] + [(n, "2") for n in S.GOOD_V2], ids=lambda v: str(v))
def test_every_intelligible_frame_yields_exactly_what_the_vendors_ground_truth_says(s3, n, version):
    rows = [r for r in S.rows_for(s3.kernel, s3.raw[n]) if r["property"] not in S.UNVALIDATED[version]]
    invalid = [r for r in rows if r["quality"] != "valid"]
    assert rows and all(json.loads(r["reasons"]) == ["code_not_in_table"] for r in invalid), f"frame {n} produced invalid observations"
    assert sorted((r["resource_id"], r["property"], c.dec_value(r["value"]), r["observed_at_us"]) for r in invalid) == undecoded(n, version)
    assert valid_rows(s3.kernel, s3.raw[n]) == wanted(n, version)
    kept = unapproved_rows(s3.kernel, s3.raw[n], version)
    assert all(json.loads(r["reasons"]) == ["target_not_authorized"] for r in kept)
    assert sorted((r["resource_id"], r["property"], c.dec_value(r["value"]), r["observed_at_us"]) for r in kept) == \
        [w for w in wanted(n, version, approved_only=False) if w[1] in S.UNVALIDATED[version]]          # nothing lost, nothing trusted


def test_the_hello_frame_after_the_firmware_update_keeps_the_nameplate_and_reset_reason_but_cannot_trust_them_yet(s3):
    """No independently measured frame validates either meaning (frame 19, the only measured firmware-2 frame, carries neither),
    so approval could not cover them: they are kept exactly as reported, as unauthorised claims, until evidence exists."""
    when = c.to_us(S.device_time(15, 0))
    assert valid_rows(s3.kernel, s3.raw[15]) == []
    kept = sorted((r["resource_id"], r["property"], c.dec_value(r["value"]), r["observed_at_us"], tuple(json.loads(r["reasons"])))
                  for r in S.rows_for(s3.kernel, s3.raw[15]))
    assert kept == [(D1, "nameplate_input_w", S.GT[15]["nameplate_input_power_w"], when, ("target_not_authorized",)),
                    (D1, "reset_reason", S.as_reported("reset_reason", "firmware_update"), when, ("target_not_authorized",))]
    assert unmapped(s3.kernel, s3.raw[15]) == {"HW": "B3"}                                                  # documented but meaningless to the household model: kept, not promoted


def test_undocumented_fields_are_kept_and_never_become_properties(s3):
    carrying_x7 = [n for n in range(1, 36) if "X7=" in S.text(n) and n not in S.UNREADABLE]
    assert len(carrying_x7) >= 10
    for n in carrying_x7:
        assert unmapped(s3.kernel, s3.raw[n]) == {"X7": re.findall(r"X7=(\d+)", S.text(n))}, n
    properties = {r[0] for r in s3.kernel._conn.execute("SELECT DISTINCT property FROM observation WHERE resource_id LIKE 'hvac.compressor.%'")}
    assert properties == {"state", "alarm_cause", "power_w", "power_pct_of_nameplate", "current_a", "line_voltage_v", "discharge_temp_c",
                          "suction_temp_c", "starts_total", "nameplate_input_w", "reset_reason"}


def test_an_alarm_frame_keeps_its_fault_code_and_cause_as_reported_and_never_gives_them_an_unmeasured_meaning(s3):
    """Frame 21: 2E90B4 faulted on low line voltage.  No measured frame shows a fault, so code 7 is not in the device's code table
    and the cause is unauthorised: both are kept exactly as reported, the voltage that explains them is valid, and the state is
    not something an action may rest on."""
    rows = {(r["property"], r["observed_at_us"]): r for r in S.rows_for(s3.kernel, s3.raw[21])}
    last = c.to_us(S.device_time(21, 1))
    state, cause = rows[("state", last)], rows[("alarm_cause", last)]
    assert (c.dec_value(state["value"]), json.loads(state["reasons"])) == (S.as_reported("state", "alarm"), ["code_not_in_table"])
    assert (c.dec_value(cause["value"]), json.loads(cause["reasons"])) == (S.as_reported("alarm_cause", "low_line_voltage"), ["target_not_authorized"])
    assert c.dec_value(rows[("line_voltage_v", last)]["value"]) == Fraction(2001, 10)
    p = s3.kernel.project(D2, "state", now=S.RECEIVED[21] + timedelta(seconds=1), upto_seq=s3.kernel.last_seq)
    assert p.status is Status.INVALID and not p.actionable


def test_a_retransmission_is_kept_as_raw_evidence_but_counted_once(s3):
    assert S.PAYLOAD[6] == S.PAYLOAD[7] and s3.raw[6] != s3.raw[7]
    assert valid_rows(s3.kernel, s3.raw[6]) == valid_rows(s3.kernel, s3.raw[7]) != []
    now = S.device_time(6, 1) + timedelta(seconds=30)
    p = s3.kernel.project(D1, "current_a", now=now, upto_seq=s3.kernel.last_seq)
    assert p.status is Status.KNOWN and p.agreeing_sources == 1
    assert [r for _, r in p.excluded].count(Reason.DUPLICATE) == 1                                           # the repeat of the newest sample; older ones are simply superseded


@pytest.mark.parametrize("n", S.UNREADABLE)
def test_frames_that_cannot_be_trusted_as_frames_stay_quarantined_even_after_release(s3, n):
    entry = next(e for e in s3.kernel.quarantine_inspect(cw3.SOURCE_ID) if e.raw_seq == s3.raw[n])
    assert entry.reasons == (Reason.ADAPTER_ERROR,) and entry.payload == S.PAYLOAD[n]                       # truncated / failing its CRC: refused, kept
    assert S.rows_for(s3.kernel, s3.raw[n]) == [] and not S.GT[n]["intelligible"]


# ------------------------------------------------------------------ clocks: far ahead, and absent

@pytest.mark.parametrize("n", S.CLOCK_FAR_AHEAD)
def test_a_device_clock_months_ahead_is_stored_as_invalid_evidence_not_as_the_future(s3, n):
    assert {r[0] for r in reasons_in(s3.kernel, s3.raw[n])} == {Reason.TIMESTAMP_AHEAD_OF_RECEIPT.value}
    assert all(r[1:] in ((), ("code_not_in_table",)) for r in reasons_in(s3.kernel, s3.raw[n]))
    assert device_gap(n) > timedelta(days=100)


def device_gap(n):
    return S.device_time(n, 0) - S.RECEIVED[n]


def test_while_a_device_clock_is_wrong_its_state_is_invalid_not_quietly_the_last_good_reading(s3):
    """Frame 22 (clock far ahead) is the newest thing 7C41D9 said.  Its older readings are still inside their validity window, but
    a device that is currently emitting untrustworthy data must not look healthy."""
    during = s3.kernel.project(D1, "current_a", now=S.RECEIVED[22] + timedelta(seconds=10))
    assert during.status is Status.INVALID and Reason.LATEST_INVALID in during.reasons
    after = s3.kernel.project(D1, "current_a", now=S.RECEIVED[26] + timedelta(seconds=60))
    assert after.status is Status.KNOWN
    other_device = s3.kernel.project(D2, "current_a", now=S.RECEIVED[22] + timedelta(seconds=10))
    assert other_device.status is Status.KNOWN                                                              # 2E90B4 is unaffected


def _time_rows(kernel, raw_seq):
    keys = ["property", "value", "observed_at_us", "earliest", "latest", "time_basis", "received", "quality"]
    cur = kernel._conn.execute(
        "SELECT o.property, o.value, o.observed_at_us, o.observed_earliest_us, o.observed_latest_us, o.time_basis, o.received_at_us, o.quality "
        "FROM observation o WHERE o.raw_seq = ? AND o.interp_id = (SELECT MAX(interp_id) FROM interpretation WHERE raw_seq = o.raw_seq) "
        "ORDER BY o.obs_id", (raw_seq,))
    return [dict(zip(keys, r)) for r in cur]


def _utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.mark.parametrize("n", S.NO_CLOCK)
def test_F1_clockless_frames_are_usable_with_a_bounded_time_never_an_invented_instant(s3, n):
    """F1 as approved (CENTRAL CHANGE #2).  Receipt time says when GUPPI observed the data; it bounds the event time but never
    becomes it.  Each sample is 5 s x age before the frame's assembly, assembly was no later than receipt, and (by the vendor's
    retransmission rules, declared in the mapping) no more than 120 s earlier."""
    rows = _time_rows(s3.kernel, s3.raw[n])
    received = c.to_us(S.RECEIVED[n])
    assert rows and all(r["time_basis"] == "receipt_bounded" for r in rows)
    invalid = {r["property"] for r in rows if r["quality"] == "invalid"}                                  # frame 23 is a reset report
    assert invalid <= set(S.UNVALIDATED["1"]) | ({"state"} if S.undecoded_codes(n, "1") else set())
    assert all(r["observed_at_us"] is None for r in rows), "no physical event instant may be invented"
    assert all(r["received"] == received for r in rows)
    assert {r["latest"] for r in rows} <= {received - 5 * age * 1_000_000 for age in S.ages(n) + [0]}
    assert all(r["earliest"] == r["latest"] - cw3.MAX_DELIVERY_DELAY_SECONDS * 1_000_000 for r in rows)


def test_F1_each_bounded_window_contains_the_true_sample_time_and_the_values_match_the_ground_truth(s3):
    received = c.to_us(S.RECEIVED[24])
    rows = _time_rows(s3.kernel, s3.raw[24])
    for age, truth in zip(S.ages(24), S.GT[24]["samples"]):
        sample = {r["property"]: r for r in rows if r["latest"] == received - 5 * age * 1_000_000}
        assert sample["current_a"]["earliest"] <= c.to_us(_utc(truth["t_utc"])) <= sample["current_a"]["latest"]
        assert c.dec_value(sample["current_a"]["value"]) == S.quantise(truth["compressor_current_a"], 100)
        assert c.dec_value(sample["line_voltage_v"]["value"]) == S.quantise(truth["line_voltage_v"], 10)
        assert c.dec_value(sample["discharge_temp_c"]["value"]) == S.quantise(truth["discharge_line_temp_c"], 2, -20)
        assert c.dec_value(sample["power_w"]["value"]) == S.quantise(truth["compressor_power_w"], Fraction(1, 25))
        label = S.STATE_LABEL[truth["compressor_state"]]
        assert c.dec_value(sample["state"]["value"]) == (label if S.decodes(24, "1", "state", label) else S.as_reported("state", label))
    starts = next(r for r in rows if r["property"] == "starts_total")
    assert c.dec_value(starts["value"]) == S.GT[24]["compressor_starts_total"] and starts["latest"] == received


def test_F1_after_a_clockless_frame_the_device_is_known_with_a_bounded_time_rather_than_invalid(s3):
    p = s3.kernel.project(D2, "current_a", now=S.RECEIVED[24] + timedelta(seconds=60))
    assert p.status is Status.KNOWN and p.estimate == Fraction(1317, 100) and p.actionable
    assert p.uncertainties == (Reason.EVENT_TIME_BOUNDED,)
    earliest, latest = p.observed_window
    assert earliest < latest and earliest <= _utc(S.GT[24]["samples"][-1]["t_utc"]) <= latest


def test_F1_without_a_declared_delivery_bound_the_same_frame_cannot_be_ordered_or_called_current():
    """Remove the operator's 120 s assumption and the clockless frame's samples have no earliest possible time: they might be
    older than frame 21's clocked readings.  The kernel refuses to pick, and nothing is actionable."""
    world, receipts = S.onboarded_world()
    S.release(world, receipts, max_delivery_delay_seconds=None)
    p = world.kernel.project(D2, "current_a", now=S.RECEIVED[24] + timedelta(seconds=60))
    assert p.status is Status.DISPUTED and not p.actionable
    assert {Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.EVENT_TIME_BOUNDED} <= set(p.uncertainties)


# ------------------------------------------------------------------ the silent change: what the kernel can and cannot catch

def _silent_samples():
    """Per-sample facts for frames 30-35, read straight from the frame text and the ground truth (independent of the kernel)."""
    out = []
    for n in S.SILENT_CHANGE:
        items = re.findall(r"@(\d+):([^|]*)", S.text(n))
        for (age, body), truth in zip(items, S.GT[n]["samples"]):
            pwr = int(re.search(r"PWR=(\d+)", body).group(1))
            out.append(SimpleNamespace(n=n, age=int(age), count=pwr, state=truth["compressor_state"], true_watts=truth["compressor_power_w"],
                                       true_pct=Fraction(round(Fraction(truth["compressor_power_w"] * 100, S.NAMEPLATE_W)))))
    return out


def test_the_silent_change_is_caught_where_values_leave_the_plausible_range(s3):
    caught = [s for s in _silent_samples() if s.count > 255]
    assert caught and all(s.state == "running" for s in caught)                                               # the 1779..1912 W readings
    for s in caught:
        row = next(r for r in S.rows_for(s3.kernel, s3.raw[s.n]) if r["property"] == "power_pct_of_nameplate" and r["observed_at_us"] == c.to_us(S.device_time(s.n, s.age)))
        assert row["quality"] == "invalid" and json.loads(row["reasons"]) == ["value_out_of_range"]


def test_FINDING_F2_the_silent_change_is_NOT_caught_where_values_stay_in_range(s3):
    """Pre-registered as P1.  The report's defence against a firmware change of meaning is schema versioning.  This vendor changed
    the meaning of PWR (25 W counts -> percent of nameplate -> watts) *without* changing the firmware marker the second time, so
    versioning has nothing to key on.  Idle readings of 40-46 (really watts) are valid percentages, and the kernel admits them."""
    admitted_wrong = []
    for s in _silent_samples():
        if s.count > 255:
            continue
        row = next(r for r in S.rows_for(s3.kernel, s3.raw[s.n]) if r["property"] == "power_pct_of_nameplate" and r["observed_at_us"] == c.to_us(S.device_time(s.n, s.age)))
        assert row["quality"] == "valid"                                                                    # the kernel believes it
        if c.dec_value(row["value"]) != s.true_pct:
            admitted_wrong.append((s.n, s.age, c.dec_value(row["value"]), s.true_pct))
    idle = [s for s in _silent_samples() if s.state == "idle"]
    assert len(admitted_wrong) == len(idle) == 7, admitted_wrong
    # ...and it is the *current state* a live consumer sees: right after frame 32 arrives the compressor "draws 42 % of nameplate".
    # (Before CENTRAL CHANGE #1 this was masked as INVALID, by accident: frame 32's early invalid samples were ordered by receipt time.)
    now = S.RECEIVED[32] + timedelta(seconds=1)
    p = s3.kernel.project(D1, "power_pct_of_nameplate", now=now)
    assert p.status is Status.KNOWN and p.estimate == Fraction(42) and p.estimate != next(s.true_pct for s in idle if (s.n, s.age) == (32, 1))
    # CENTRAL CHANGE #3 does not make it right.  It makes the wrong answer explicitly uncertain and unable to authorise anything,
    # because the operator declared PWR's meaning uncorroborated (it had changed once already).
    assert p.uncertainties == (Reason.MEANING_UNCORROBORATED,) and not p.actionable


def test_F2_the_source_reported_count_is_kept_beside_the_interpretation_that_turned_out_wrong(s3):
    (row,) = [r for r in _power_rows(s3.kernel, s3.raw[32]) if r["observed_at_us"] == c.to_us(S.device_time(32, 1))]
    assert (row["reported_value"], row["reported_unit"]) == (c.enc_value(42), "PWR_count")      # what the device said
    assert (c.dec_value(row["value"]), row["unit"]) == (Fraction(42), "%")                       # what the documented meaning made of it


def _power_rows(kernel, raw_seq):
    keys = ["property", "value", "unit", "reported_value", "reported_unit", "observed_at_us", "quality", "reasons", "uncertainties"]
    cur = kernel._conn.execute(
        f"SELECT {', '.join('o.' + k for k in keys)} FROM observation o WHERE o.raw_seq = ? AND o.property LIKE 'power%' "
        "AND o.interp_id = (SELECT MAX(interp_id) FROM interpretation WHERE raw_seq = o.raw_seq) ORDER BY o.obs_id", (raw_seq,))
    return [dict(zip(keys, r)) for r in cur]


def test_F2_regression_fixture_for_the_silent_PWR_change_is_unchanged(s3):
    """Pinned: every firmware-2.x PWR sample, its ground truth, and the kernel's verdict under the documented meaning.  A change
    here is a change in what GUPPI believes about the silent change, and must be deliberate (regenerate, review, commit)."""
    assert S.pwr_regression(s3.kernel, s3.raw) == json.loads(S.PWR_REGRESSION.read_text())
    samples = json.loads(S.PWR_REGRESSION.read_text())["samples"]
    silent = [x for x in samples if x["segment"] == "silent_change"]
    control = [x for x in samples if x["segment"] == "control"]
    assert all(x["documented_meaning_correct"] for x in control) and not any(x["documented_meaning_correct"] for x in silent)
    admitted = [x for x in silent if x["kernel"]["quality"] == "valid"]
    assert len(admitted) == 7 and all(x["kernel"]["uncertainties"] == ["meaning_uncorroborated"] for x in admitted)
    assert all(x["kernel"]["reasons"] == ["value_out_of_range"] for x in silent if x not in admitted)


def test_F2_evidence_for_milestone_B_cross_signal_check_on_the_regression_fixture():
    """Not a GUPPI capability: evidence that the acceptance test proposed for Milestone B is satisfiable on this data.  Real power
    cannot exceed apparent power (V x I).  Allowing one PWR count (25 W) of quantisation, the documented meaning violates that
    bound on every in-range silent-change sample and on no control sample.  V and I come from the same device, so this is a
    consistency check, not an independent measurement - and a change that lowered the numbers would pass it."""
    samples = json.loads(S.PWR_REGRESSION.read_text())["samples"]
    impossible = lambda x: x["documented_meaning_w"] > Fraction(x["apparent_power_va"]) + 25          # noqa: E731
    in_range_silent = [x for x in samples if x["segment"] == "silent_change" and x["pwr_count"] <= 255]
    assert in_range_silent and all(impossible(x) for x in in_range_silent)
    assert not any(impossible(x) for x in samples if x["segment"] == "control")
    assert any(x["documented_meaning_w"] > Fraction(x["apparent_power_va"]) for x in samples if x["segment"] == "control"), \
        "without the quantisation allowance the check would raise false alarms on idle control samples"


def test_F2_once_found_by_independent_measurement_the_history_is_split_and_rederived_without_editing_anything():
    """The operator's response, using only what CENTRAL CHANGE #3 adds.  Independent measurements exist for frame 19 (PWR is a
    percentage) and frame 31 (PWR is watts, same firmware marker).  Between them nobody knows which meaning applied, so that
    stretch is mapped with PWR left unauthorised.  Nothing here detected the change; it only records the operator's finding."""
    world, receipts = S.onboarded_world()
    ids = S.release(world, receipts)
    k = world.kernel
    believed_at = k.last_seq
    v2 = [n for n in sorted(receipts) if cw3.CompressorMonitorAdapter().declared_version(S.PAYLOAD[n]) == "2"]
    last_pct, first_watts = S.RECEIVED[19] + timedelta(microseconds=1), S.RECEIVED[31]
    non_power = tuple(sorted({e.property for e in S.expected_observations(19, "2")} - {"power_pct_of_nameplate"}))

    k.revoke_mapping(ids["2"], actor="operator", rationale="frame 31 measured independently: PWR is watts under FV 2.0.0")
    k.install_adapter("cw3@watts", cw3.CompressorMonitorAdapter(v2_power_property="power_w"))
    revisions = [
        (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], omit=S.UNVALIDATED["2"], codes=S.EVIDENCED_STATE_CODES["2"], revision=2, valid_until=last_pct), [S.conformance_case(19, "2")]),
        (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], omit=S.UNVALIDATED["2"], codes=S.EVIDENCED_STATE_CODES["2"], pwr="unknown", revision=3, valid_from=last_pct, valid_until=first_watts),
         [S.conformance_case(19, "2", only=non_power), S.conformance_case(31, "2", only=non_power)]),
        (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], omit=S.UNVALIDATED["2"], codes=S.EVIDENCED_STATE_CODES["2"], pwr="watts", adapter_ref="cw3@watts", revision=4, valid_from=first_watts), [S.conformance_case(31, "2", pwr="watts")]),
    ]
    for mapping, cases in revisions:
        mapping_id = k.propose_mapping(mapping, actor="operator")
        k.approve_mapping(mapping_id, actor="operator", rationale=f"revision {mapping.revision}", cases=cases)
        k.reinterpret([receipts[n].raw_seq for n in v2 if mapping.valid_at(c.to_us(S.RECEIVED[n]))], actor="operator", mapping_id=mapping_id)

    power = {n: _power_rows(k, receipts[n].raw_seq) for n in v2}
    assert all(r["property"] == "power_pct_of_nameplate" and r["quality"] == "valid" for n in v2 if n <= 19 for r in power[n])
    assert all("target_not_authorized" in json.loads(r["reasons"]) for n in v2 if 19 < n < 31 for r in power[n])     # 20 ... 30
    watts = [r for n in v2 if n >= 31 for r in power[n]]
    assert watts and all(r["property"] == "power_w" and r["quality"] == "valid" for r in watts)
    assert sorted(c.dec_value(r["value"]) for r in watts) == sorted(Fraction(s["compressor_power_w"]) for n in v2 if n >= 31 for s in S.GT[n]["samples"])
    assert all(r["quality"] == "valid" or S.kept_undecoded(r, 30, "2") for r in S.rows_for(k, receipts[30].raw_seq)
               if not r["property"].startswith("power"))                                                       # the rest of frame 30 survives

    after_32 = S.RECEIVED[32] + timedelta(seconds=1)
    corrected = k.project(D1, "power_w", now=S.RECEIVED[35] + timedelta(seconds=1))
    assert corrected.status is Status.KNOWN and corrected.estimate == 1879
    assert Reason.MEANING_UNCORROBORATED in corrected.uncertainties and not corrected.actionable    # right now, still not trustworthy
    assert k.project(D1, "power_pct_of_nameplate", now=after_32).status is Status.STALE              # the 42 % is gone from current belief...
    then = k.project(D1, "power_pct_of_nameplate", now=after_32, upto_seq=believed_at)
    assert then.status is Status.KNOWN and then.estimate == 42                                      # ...but not from the record of what was believed
    assert k.verify_chain() is None


def test_by_the_end_of_the_silent_segment_the_state_is_invalid_again(s3):
    p = s3.kernel.project(D1, "power_pct_of_nameplate", now=S.RECEIVED[35] + timedelta(seconds=1))
    assert p.status is Status.INVALID and Reason.LATEST_INVALID in p.reasons


def test_every_other_property_survived_the_silent_change_untouched(s3):
    for n in S.SILENT_CHANGE:
        other = [r for r in S.rows_for(s3.kernel, s3.raw[n]) if r["property"] not in ("power_pct_of_nameplate",)]
        assert other and all(r["quality"] == "valid" or S.kept_undecoded(r, n, "2") for r in other)          # one bad claim did not poison its siblings


# ------------------------------------------------------------------ FINDING F3: a defect in the frozen kernel that only batched payloads expose

def test_FINDING_F3_one_bad_early_sample_in_a_batch_must_not_hide_its_valid_newer_samples(ready):
    """Single-claim payloads (the two known sources) cannot show this.  A CW-3 frame carries up to eight samples.  Here the OLDEST
    sample's voltage is out of range and the two NEWER ones are fine.  The freshest report is valid, so the state should be
    known.  The frozen projection orders every invalid observation by *receipt* time, so the bad oldest sample outranks the good
    newer ones and the target reads INVALID until the next frame.  Fixed in CENTRAL CHANGE #1."""
    frame = S.cw3_frame(samples=[(9, sample(VL="9999")), (5, sample(VL="2390")), (1, sample(VL="2391"))])
    receipt = ready.ingest(cw3.SOURCE_ID, frame)
    p = ready.project(D1, "line_voltage_v", now=S.RECEIVED[29] + timedelta(seconds=1))
    assert p.status is Status.KNOWN and p.estimate == Fraction(2391, 10)
    assert [r for _, r in p.excluded].count(Reason.INVALID) + [r for _, r in p.excluded].count(Reason.SUPERSEDED) == 2
    assert Reason.LATEST_INVALID not in p.reasons and receipt.disposition is Disposition.INTERPRETED


# ------------------------------------------------------------------ what S3 must not have disturbed, and what must still hold

def test_onboarding_the_unfamiliar_source_left_the_known_sources_state_byte_identical(s3):
    assert zone_snapshot(s3.world) == s3.before.zone


def test_the_ledger_is_intact_and_everything_derived_rebuilds_from_it(s3, tmp_path):
    assert s3.kernel.verify_chain() is None
    rebuilt = s3.kernel.rebuild_into(tmp_path / "rebuilt.db")
    for now in (S.RECEIVED[20], S.RECEIVED[26], S.RECEIVED[35] + timedelta(minutes=45)):
        assert rebuilt.project_all(now=now) == s3.kernel.project_all(now=now)
    assert [e.raw_seq for e in rebuilt.quarantine_inspect()] == [e.raw_seq for e in s3.kernel.quarantine_inspect()]


def test_every_state_cites_evidence_that_walks_back_to_the_vendors_bytes(s3):
    p = s3.kernel.project(D2, "discharge_temp_c", now=S.RECEIVED[29] + timedelta(seconds=30))
    assert p.status is Status.KNOWN and p.supporting
    chain = s3.kernel.explain(p.supporting[0])
    assert chain.raw["source_id"] == cw3.SOURCE_ID and chain.mapping["body"]["mapping"]["schema_version"] == "1"
    raw = next(e["body"] for e in s3.kernel.events("raw") if e["seq"] == chain.raw["seq"])
    assert raw == S.PAYLOAD[29] and chain.approvals[0]["body"]["actor"] == "operator"


# ------------------------------------------------------------------ hand-built frames: edge cases the vendor's traffic did not include

@pytest.fixture
def ready():
    clock = FakeClock(S.RECEIVED[29])
    kernel = S.new_kernel(clock)
    S.register_everything(kernel)
    S.approve_both_versions(kernel)
    return kernel


def sample(**kw):
    base = [("RS", "2"), ("PWR", "75"), ("IC", "900"), ("VL", "2390"), ("TD", "170"), ("TS", "70")]
    return [(k, kw.get(k, v)) for k, v in base]


def test_a_future_firmware_generation_is_quarantined_until_someone_defines_it(ready):
    receipt = ready.ingest(cw3.SOURCE_ID, S.cw3_frame(header=[("ID", "7C41D9"), ("SQ", "1"), ("FV", "30000"), ("TB", "1349145B"), ("CY", "5000")], samples=[(1, sample())]))
    assert receipt.reasons == (Reason.SCHEMA_VERSION_UNKNOWN,) and receipt.observation_ids == ()


def test_a_saturated_pwr_is_a_lower_bound_so_it_is_withheld_not_guessed(ready):
    receipt = ready.ingest(cw3.SOURCE_ID, S.cw3_frame(samples=[(5, sample(PWR="255")), (1, sample())]))
    properties = [r["property"] for r in S.rows_for(ready, receipt.raw_seq)]
    assert properties.count("power_w") == 1 and properties.count("current_a") == 2
    assert unmapped(ready, receipt.raw_seq) == {"PWR_saturated_at_age": [5]}


def test_tb_of_zero_means_the_clock_was_never_set_not_the_year_2016(ready):
    receipt = ready.ingest(cw3.SOURCE_ID, S.cw3_frame(header=[("ID", "7C41D9"), ("SQ", "1"), ("FV", "10001"), ("TB", "00000000"), ("CY", "5000")], samples=[(1, sample())]))
    rows = _time_rows(ready, receipt.raw_seq)
    assert rows and all(r["time_basis"] == "receipt_bounded" and r["observed_at_us"] is None and r["quality"] == "valid" for r in rows)


def test_a_device_nobody_onboarded_cannot_write_to_anything(ready):
    receipt = ready.ingest(cw3.SOURCE_ID, S.cw3_frame(header=[("ID", "ABCDEF"), ("SQ", "1"), ("FV", "10302"), ("TB", "1349145B"), ("CY", "5000")], samples=[(1, sample())]))
    assert receipt.disposition is Disposition.INTERPRETED
    assert reasons_in(ready, receipt.raw_seq) == {(Reason.TARGET_NOT_AUTHORIZED.value,)}
    assert ready.project("hvac.compressor.abcdef", "current_a", now=S.RECEIVED[29]).status is Status.UNKNOWN


@pytest.mark.parametrize("code, valid", [("2", True)] + [(code, False) for code in ("0", "1", "3", "7", "4", "5", "8", "9", "X")])
def test_a_state_code_is_decoded_only_if_the_devices_code_table_defines_it(ready, code, valid):
    """7C41D9's approved firmware-1 table decodes only code 2 (running), the one state measured on that compressor.  Every other
    code - documented by the vendor (0 idle, 1 starting, 3 lockout, 7 fault) or not (4, 5, 8, 9, X) - is kept exactly as
    reported, stored as invalid, and never given a meaning no measurement established."""
    receipt = ready.ingest(cw3.SOURCE_ID, S.cw3_frame(samples=[(1, sample(RS=code))]))
    state = next(r for r in S.rows_for(ready, receipt.raw_seq) if r["property"] == "state")
    assert (state["quality"] == "valid") is valid
    if not valid:
        assert json.loads(state["reasons"]) == ["code_not_in_table"]
        assert state["value"] == c.enc_value(int(code) if code.isdigit() else code)                       # an invalid claim keeps what was reported


def test_a_bare_lf_terminator_is_accepted_as_the_vendor_allows(ready):
    receipt = ready.ingest(cw3.SOURCE_ID, S.cw3_frame(samples=[(1, sample())], terminator=b"\n"))
    assert receipt.disposition is Disposition.INTERPRETED and all(r["quality"] == "valid" for r in S.rows_for(ready, receipt.raw_seq))


@pytest.mark.parametrize("label, frame", [
    ("wrong crc", S.cw3_frame(samples=[(1, sample())], crc=0x1234)),
    ("no terminator", S.cw3_frame(samples=[(1, sample())], terminator=b"")),
    ("junk byte where the terminator belongs", S.cw3_frame(samples=[(1, sample())], terminator=b"X")),     # valid frame, wrong ending: only an explicit terminator check refuses it
    ("reserved frame type", S.cw3_frame(ftype="A", samples=[(1, sample())])),
    ("lower-case device id", S.cw3_frame(header=[("ID", "7c41d9"), ("SQ", "1"), ("FV", "10302"), ("TB", "1349145B")], samples=[(1, sample())])),
    ("non-ascii byte", S.cw3_frame(header=[("ID", "7C41D9"), ("SQ", "1"), ("FV", "10302"), ("TB", "1349145B"), ("HW", "Bé")], samples=[(1, sample())])),
    ("duplicate sample key", S.cw3_frame(samples=[(1, sample() + [("IC", "901")])])),
    ("malformed sample item", S.cw3_frame(samples=[(1, ["RS=2", "PWR75"])])),
])
def test_malformed_frames_are_quarantined_with_their_bytes_intact(ready, label, frame):
    receipt = ready.ingest(cw3.SOURCE_ID, frame)
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == (Reason.ADAPTER_ERROR,), label
    assert ready.events("raw")[-1]["body"] == frame


def test_the_adapter_itself_is_a_pure_function_of_the_frame(ready):
    adapter = cw3.CompressorMonitorAdapter()
    for n in S.GOOD_V1 + S.GOOD_V2:
        assert adapter.parse(S.PAYLOAD[n]) == adapter.parse(S.PAYLOAD[n])
        assert adapter.declared_version(S.PAYLOAD[n]) == adapter.declared_version(S.PAYLOAD[n])


def test_F2_minimal_regression_one_count_two_meanings_no_difference_in_the_bytes(ready):
    """The silent change reduced to its core: before and after it, an idle compressor reporting PWR=42 under FV 2.0.0 sends the
    same frame.  Before, 42 means 42 % of nameplate (1050 W); after, 42 W.  No version marker, range or format check can tell the
    two apart, so the kernel interprets both identically - and marks both as uncorroborated rather than as known physics."""
    def frame(sq, tb):
        return S.cw3_frame(header=[("ID", "7C41D9"), ("SQ", sq), ("FV", "20000"), ("TB", tb), ("CY", "5183")],
                           samples=[(1, sample(RS="0", PWR="42", IC="18", VL="2402"))])
    before, after = frame("3", "13491400"), frame("4", "1349145B")          # both before the receiver's clock
    rows = [_power_rows(ready, ready.ingest(cw3.SOURCE_ID, payload).raw_seq) for payload in (before, after)]
    assert [(r["value"], r["unit"], r["quality"], r["uncertainties"]) for r in rows[0]] == \
           [(r["value"], r["unit"], r["quality"], r["uncertainties"]) for r in rows[1]] == \
           [(c.enc_value(42), "%", "valid", '["meaning_uncorroborated"]')]


def test_a_code_table_that_decodes_a_code_no_measurement_exercised_is_refused():
    """What round 3 pinned as a limitation: a wrong table reading fault (code 7) as 'idle' was approved, because the measured frames
    never show a fault.  The table is now mapping data, and every decoded code that can influence a consequential decision needs
    measured evidence for each compressor: no measured frame carries code 7, so the wrong table is refused, naming the code."""
    kernel = EvidenceKernel(":memory:", FakeClock(S.RECEIVED[35] + timedelta(minutes=30)), {cw3.ADAPTER_REF: cw3.CompressorMonitorAdapter()})
    S.register_everything(kernel)
    right = cw3.mapping("1", S.DEVICES, omit=S.UNVALIDATED["1"], codes=S.EVIDENCED_STATE_CODES["1"])
    wrong = dataclasses.replace(right, targets={t: dataclasses.replace(spec, codes={**spec.codes, "7": "idle"}) if t[1] == "state" else spec
                                                for t, spec in right.targets.items()})
    mapping_id = kernel.propose_mapping(wrong, actor="operator")
    with pytest.raises(ConformanceFailure) as refused:
        kernel.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[S.conformance_case(n, "1") for n in (6, 8, 12, 27)])
    assert sorted(f for f in refused.value.failures if f.startswith("coverage:")) == \
        [f"coverage: {d}.state code '7' (idle) can influence a consequential decision, but no case exercises it" for d in (D2, D1)]
