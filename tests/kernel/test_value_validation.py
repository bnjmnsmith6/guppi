"""Decision 1 of the round-3 review: trust only explicitly validated boolean and enum values.

* Approval needs independent evidence, per target, for both states of a boolean and for every enum meaning that can influence
  a consequential decision (``PropertySpec.consequential_values``: all of them unless the domain narrows the set).
* For finite, documented device codes the mapping carries a versioned code table.  Each code is a meaning of its own,
  validated on its own, and a code the table does not define is kept as reported, stored as invalid (CODE_NOT_IN_TABLE).
* A value the approval's evidence never exercised is accepted but marked VALUE_NOT_VALIDATED, which blocks ``actionable``.
  Approval of a value is never inferred from a correctly decoded example - not even of another code with the same label.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from guppi.kernel import (
    ConformanceCase, ConformanceFailure, EvidenceKernel, ExpectedObservation, GovernanceError, PropertySpec, Reason, ResourceSpec,
    SourceMapping, Status, TargetSpec,
)
from guppi.kernel.contract import Claim, ParsedPayload, enc_value
from synthetic import T0, FakeClock

MODES = ("off", "cool", "heat", "fan")


class ModeAdapter:
    """``mode=<label or code>;t=<epoch seconds>``.  A digit string is reported as an integer device code, anything else as text."""

    def declared_version(self, payload):
        return "1"

    def parse(self, payload):
        kv = dict(part.split("=", 1) for part in payload.decode().split(";"))
        value = int(kv["mode"]) if kv["mode"].isdigit() else kv["mode"]
        return ParsedPayload([Claim("dev.hvac", "mode", value, None, datetime.fromtimestamp(int(kv["t"]), tz=timezone.utc), kv["t"])])


def frame(mode, at):
    return f"mode={mode};t={int(at.timestamp())}".encode()


def case(mode, label):
    return ConformanceCase(frame(mode, T0), T0, (ExpectedObservation("dev.hvac", "mode", label, T0),), provenance="observed at the unit (synthetic)")


@pytest.fixture
def k(db_path):
    """Heating and cooling can trigger consequential decisions; 'off' and 'fan' are declared not to."""
    kernel = EvidenceKernel(db_path, FakeClock(T0), {"mode@1": ModeAdapter()})
    kernel.register_resource(ResourceSpec("dev.hvac", "hvac", "HVAC", {
        "mode": PropertySpec("enum", enum_values=MODES, consequential_values=("cool", "heat"), max_ttl_seconds=60),
        "fan_speed": PropertySpec("number", "rpm", lo=0, hi=3000)}), actor="op")
    for source in ("m1", "m2"):
        kernel.register_source(source, "mode source", actor="op")
    return kernel


def approve(k, cases, source="m1", revision=1, **target):
    mapping_id = k.propose_mapping(SourceMapping(source, "1", "mode@1", {("dev.hvac", "mode"): TargetSpec({}, **target)}, revision=revision), actor="op")
    k.approve_mapping(mapping_id, actor="op", rationale="reference observations reproduced", cases=cases)
    return mapping_id


def send(k, source, mode, seconds):
    at = T0 + timedelta(seconds=seconds)
    k._clock.set(at)
    return k.ingest(source, frame(mode, at))


def mode(k):
    return k.project("dev.hvac", "mode", now=k._clock.now)


# ------------------------------------------------------------------ approval: every consequential meaning needs its own evidence

def test_every_consequential_meaning_needs_independent_evidence(k):
    with pytest.raises(ConformanceFailure) as refused:
        approve(k, [case("cool", "cool")])
    assert [f for f in refused.value.failures if f.startswith("coverage:")] == \
        ["coverage: dev.hvac.mode meaning 'heat' can influence a consequential decision, but no case exercises it"]
    assert k.events("mapping_approval_denied")[-1]["body"]["coverage"]["dev.hvac.mode"]["validated"] == [enc_value("cool")]
    mapping_id = approve(k, [case("cool", "cool"), case("heat", "heat")], revision=2)
    assert k.mapping_status(mapping_id) == "approved"
    assert k.events("mapping_approved")[-1]["body"]["coverage"]["dev.hvac.mode"]["validated"] == sorted([enc_value("cool"), enc_value("heat")])


def test_unless_the_domain_narrows_it_every_meaning_is_consequential(db_path):
    kernel = EvidenceKernel(db_path, FakeClock(T0), {"mode@1": ModeAdapter()})
    kernel.register_resource(ResourceSpec("dev.hvac", "hvac", "HVAC", {"mode": PropertySpec("enum", enum_values=MODES, max_ttl_seconds=60)}), actor="op")
    kernel.register_source("m1", "mode source", actor="op")
    with pytest.raises(ConformanceFailure) as refused:
        approve(kernel, [case("cool", "cool"), case("heat", "heat")])
    assert sorted(f for f in refused.value.failures if f.startswith("coverage:")) == \
        [f"coverage: dev.hvac.mode meaning {m!r} can influence a consequential decision, but no case exercises it" for m in ("fan", "off")]


# ------------------------------------------------------------------ ingest: only validated values authorise anything

def test_a_meaning_the_evidence_never_exercised_is_kept_but_authorises_nothing(k):
    approve(k, [case("cool", "cool"), case("heat", "heat")])
    receipt = send(k, "m1", "off", 1)
    p = mode(k)
    assert (p.status, p.estimate, p.actionable) == (Status.KNOWN, "off", False) and p.uncertainties == (Reason.VALUE_NOT_VALIDATED,)
    obs = k.explain(receipt.observation_ids[0]).observation
    assert obs["quality"] == "valid" and json.loads(obs["uncertainties"]) == ["value_not_validated"]
    send(k, "m1", "heat", 2)
    p = mode(k)
    assert (p.estimate, p.actionable, p.uncertainties) == ("heat", True, ())


def test_approval_of_a_code_is_never_inferred_from_another_correctly_decoded_code(k):
    """Codes 0 and 9 both mean 'off' in the device's table; only code 0 was exercised, so only code 0 is trusted."""
    approve(k, [case(1, "cool"), case(2, "heat"), case(0, "off")], codes={"0": "off", "1": "cool", "2": "heat", "9": "off"})
    send(k, "m1", 9, 1)
    assert (mode(k).estimate, mode(k).actionable, mode(k).uncertainties) == ("off", False, (Reason.VALUE_NOT_VALIDATED,))
    send(k, "m1", 0, 2)
    assert (mode(k).estimate, mode(k).actionable) == ("off", True)


def test_a_code_the_table_does_not_define_is_kept_as_reported_and_never_guessed(k):
    approve(k, [case(1, "cool"), case(2, "heat")], codes={"1": "cool", "2": "heat"})
    receipt = send(k, "m1", 5, 1)
    obs = k.explain(receipt.observation_ids[0]).observation
    assert (obs["quality"], obs["reasons"], obs["value"]) == ("invalid", ["code_not_in_table"], enc_value(5))
    p = mode(k)
    assert p.status is Status.INVALID and not p.actionable


def test_a_consequential_code_without_evidence_refuses_the_approval(k):
    with pytest.raises(ConformanceFailure) as refused:
        approve(k, [case(1, "cool")], codes={"1": "cool", "2": "heat", "0": "off"})
    assert [f for f in refused.value.failures if f.startswith("coverage:")] == \
        ["coverage: dev.hvac.mode code '2' (heat) can influence a consequential decision, but no case exercises it"]


def test_a_validated_source_corroborates_an_agreeing_unvalidated_one(k):
    approve(k, [case("cool", "cool"), case("heat", "heat"), case("off", "off")], source="m1")
    approve(k, [case("cool", "cool"), case("heat", "heat")], source="m2")
    send(k, "m2", "off", 1)
    assert not mode(k).actionable                                                       # m2 alone: 'off' was never validated for it
    send(k, "m1", "off", 2)
    p = mode(k)
    assert (p.estimate, p.agreeing_sources, p.actionable) == ("off", 2, True)


# ------------------------------------------------------------------ the declarations are data, checked when they are made

def test_code_tables_and_consequential_meanings_are_checked_when_declared(k):
    with pytest.raises(GovernanceError, match="only enum targets carry a code table"):
        k.propose_mapping(SourceMapping("m1", "1", "mode@1", {("dev.hvac", "fan_speed"): TargetSpec({"rpm": (1, 0)}, codes={"1": "x"})}), actor="op")
    with pytest.raises(GovernanceError, match="decodes to \\['dry'\\], which the property does not define"):
        k.propose_mapping(SourceMapping("m1", "1", "mode@1", {("dev.hvac", "mode"): TargetSpec({}, codes={"1": "dry"})}), actor="op")
    with pytest.raises(ValueError, match="consequential_values must be enum values"):
        PropertySpec("enum", enum_values=MODES, consequential_values=("dry",))
    with pytest.raises(ValueError, match="only enum properties carry consequential_values"):
        PropertySpec("boolean", consequential_values=(True,))


# ------------------------------------------------------------------ validation survives a restart and reconciliation

def test_what_was_validated_is_rebuilt_from_the_ledger(k, db_path):
    approve(k, [case("cool", "cool"), case("heat", "heat")])
    send(k, "m1", "off", 1)
    before = mode(k)
    adapters, clock = k._adapters, k._clock
    k.close()
    reopened = EvidenceKernel(db_path, clock, adapters)
    assert reopened.unverified_derivations() == [] and mode(reopened) == before
    assert mode(reopened.rebuild_into(":memory:")) == before


# ------------------------------------------------------------------ regressions found by the independent review of round 4

def test_an_unvalidated_value_and_an_uncorroborated_meaning_do_not_vouch_for_each_other(k):
    approve(k, [case("cool", "cool"), case("heat", "heat")], source="m1")                    # 'off' never validated for m1
    approve(k, [case("cool", "cool"), case("heat", "heat"), case("off", "off")], source="m2", requires_corroboration=True)
    send(k, "m1", "off", 1)
    send(k, "m2", "off", 2)
    p = mode(k)
    assert (p.estimate, p.agreeing_sources, p.actionable) == ("off", 2, False)


def test_a_newest_code_nobody_gave_a_meaning_blocks_an_agreeing_answer_from_another_source(k):
    approve(k, [case(1, "cool"), case(2, "heat")], source="m1", codes={"1": "cool", "2": "heat"})
    approve(k, [case("cool", "cool"), case("heat", "heat")], source="m2")
    send(k, "m2", "cool", 1)
    send(k, "m1", 3, 2)                                                                       # e.g. a documented fault code nobody measured
    p = mode(k)
    assert (p.estimate, p.actionable) == ("cool", False) and Reason.VALUE_NOT_VALIDATED in p.uncertainties
    send(k, "m1", 1, 3)
    assert mode(k).actionable


def test_target_names_must_stay_unambiguous_when_joined(k):
    k.register_resource(ResourceSpec("dev", "hvac", "HVAC", {"hvac.mode": PropertySpec("enum", enum_values=MODES, max_ttl_seconds=60)}), actor="op")
    with pytest.raises(GovernanceError, match="ambiguous when joined"):
        k.propose_mapping(SourceMapping("m1", "1", "mode@1", {("dev.hvac", "mode"): TargetSpec({}), ("dev", "hvac.mode"): TargetSpec({})}), actor="op")


def test_a_case_that_did_not_reproduce_validates_nothing(k):
    with pytest.raises(ConformanceFailure):
        approve(k, [case(1, "cool"), case(2, "heat")], codes={"1": "heat", "2": "heat"})       # code 1 decoded wrongly
    coverage = k.events("mapping_approval_denied")[-1]["body"]["coverage"]["dev.hvac.mode"]
    assert coverage["validated"] == ["2"] and coverage["cases"] == [1]


class BigCodeAdapter(ModeAdapter):
    def parse(self, payload):
        return ParsedPayload([Claim("dev.hvac", "mode", 10 ** 5000, None, T0, "T0")])


def test_a_value_too_large_to_encode_quarantines_the_payload_instead_of_failing_the_ingest(k):
    """An adapter's value that cannot even be turned into text (a 5000-digit integer) is adapter misbehaviour: the payload is
    quarantined, not left uninterpreted by an exception after its raw committed."""
    from guppi.kernel.interpret import Candidate, interpret_payload
    mapping = SourceMapping("m1", "1", "big@1", {("dev.hvac", "mode"): TargetSpec({}, codes={"1": "cool"})})
    verdict = interpret_payload(b"x", source_registered=True, candidates=[Candidate(1, mapping, "pinned")], adapters={"big@1": BigCodeAdapter()},
                                fingerprints={"big@1": "pinned"}, resources=k._resources(), received_us=0, max_future_skew_us=0)
    assert verdict.reasons == (Reason.ADAPTER_ERROR,) and verdict.observations == ()
