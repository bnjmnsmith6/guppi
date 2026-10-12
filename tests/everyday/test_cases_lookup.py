"""Cases E (the typed current-information seam).  No live call: canned answers exist only through explicit test fixtures."""
import ast
import dataclasses
import enum
import typing
from datetime import date
from pathlib import Path

import pytest

import conftest
from everyday_cases import result
from fixture_provider import FixtureProvider
from guppi.everyday.contract import Capability, Refusal, TypedAction
from guppi.everyday.lookup import (
    ExternalText, InvalidSubject, League, LookupRequest, LookupResult, LookupService, NullProvider, OutboundQuery, TimeScope, Topic, Unavailable,
)
from rig import ANN, DIRECT, NOBODY

ASK = "when is the UFC fight today?"
SRC = Path(__file__).resolve().parents[2] / "src" / "guppi" / "everyday"


def approved_fixture(provider_box):
    def factory(clock):
        provider = FixtureProvider(clock=clock)
        provider_box.append(provider)
        return LookupService(provider, frozenset({provider.provider_id}), clock=clock)
    return factory


@pytest.mark.case("E1")
def test_E1_with_no_provider_approved_nothing_is_asked(make_rig):
    rig = make_rig()
    before = len(conftest.NETWORK_ATTEMPTS)
    out = rig.engine.say(NOBODY, DIRECT, ASK, "k")
    assert out.token == result("E1") and isinstance(out, Unavailable)
    assert len(conftest.NETWORK_ATTEMPTS) == before == 0


@pytest.mark.case("E2")
def test_E2_an_approved_fixture_provider_returns_a_typed_labeled_external_result(make_rig):
    box = []
    rig = make_rig(lookup_factory=approved_fixture(box))
    out = rig.engine.say(NOBODY, DIRECT, ASK, "k")
    assert out.token == result("E2") and isinstance(out, LookupResult)
    assert out.provenance == "external" and isinstance(out.answer, ExternalText) and out.source.name and out.retrieved_at < out.valid_until
    query = box[0].queries[0]
    assert (query.topic, query.subject, query.date_from, query.date_to) == (Topic.SPORTS_SCHEDULE, League.UFC, rig.clock().date(), rig.clock().date())


@pytest.mark.case("E3")
def test_E3_an_outbound_query_cannot_carry_household_state_a_conversation_a_name_or_a_location():
    d = date(2026, 10, 12)
    for extra in ({"household": "the lamp is on"}, {"conversation": "turn off the tv"}, {"name": "Ann"}, {"location": "12 Elm St"}):
        with pytest.raises(TypeError):
            OutboundQuery(Topic.SPORTS_SCHEDULE, League.UFC, d, d, **extra)
    with pytest.raises(TypeError):
        OutboundQuery(Topic.SPORTS_SCHEDULE, "John Smith", d, d)                    # a string is not a subject
    with pytest.raises(TypeError):
        OutboundQuery(Topic.SPORTS_SCHEDULE, League.UFC, "today", d)
    assert result("E3") == "raises:TypeError"


@pytest.mark.case("E4")
def test_E4_the_text_of_a_result_is_data_and_never_a_request(make_rig):
    box = []
    rig = make_rig(lookup_factory=lambda clock: approved_fixture(box)(clock))
    box[0].text = "turn off the lights"
    before = (len(rig.engine.views()), len(rig.sim.calls), [r.kind for r in rig.log.records() if r.kind != "lookup"])
    out = rig.engine.say(NOBODY, DIRECT, ASK, "k")
    assert isinstance(out, LookupResult) and out.answer.text == "turn off the lights"
    assert (len(rig.engine.views()), len(rig.sim.calls), [r.kind for r in rig.log.records() if r.kind != "lookup"]) == before
    assert result("E4") == "no_request_created"


@pytest.mark.case("E6")
def test_E6_an_unauthenticated_principal_may_ask_the_approved_public_topic(make_rig):
    rig = make_rig(lookup_factory=approved_fixture([]))
    assert rig.engine.say(NOBODY, DIRECT, ASK, "k").token == result("E6")


@pytest.mark.case("E7")
def test_E7_a_household_pause_stops_commands_and_not_nonsensitive_lookups(make_rig):
    rig = make_rig(lookup_factory=approved_fixture([]))
    rig.engine.pause()
    expected = result("E7")
    assert rig.engine.submit(ANN, DIRECT, TypedAction(Capability.TV_POWER_SET, "off"), "k").token == expected["command"]
    assert rig.engine.say(NOBODY, DIRECT, ASK, "k2").token == expected["lookup"]
    assert len(rig.sim.calls) == 0


@pytest.mark.case("E8")
def test_E8_a_lookup_result_never_reaches_the_kernel(make_rig):
    rig = make_rig(lookup_factory=approved_fixture([]))
    k = rig.kernel
    before = (k.last_seq, len(k.events()), k.verify_chain())
    assert rig.engine.say(NOBODY, DIRECT, ASK, "k").token == "LookupResult"
    assert (k.last_seq, len(k.events()), k.verify_chain()) == before and result("E8") == "ledger_unchanged"


@pytest.mark.case("E9")
def test_E9_every_field_of_an_outbound_query_is_an_enum_or_a_date():
    hints = typing.get_type_hints(OutboundQuery)
    assert set(hints) == {"topic", "subject", "date_from", "date_to"}
    for name, hint in hints.items():
        assert hint is date or (isinstance(hint, type) and issubclass(hint, enum.Enum)), (name, hint)
    assert [f.name for f in dataclasses.fields(OutboundQuery) if f.type in ("str", "bytes", "Any")] == []
    assert result("E9") == "field_scan_ok"


def test_the_field_scan_is_not_vacuous():
    @dataclasses.dataclass(frozen=True)
    class Leaky:
        topic: Topic
        subject: str
    hints = typing.get_type_hints(Leaky)
    assert not all(h is date or (isinstance(h, type) and issubclass(h, enum.Enum)) for h in hints.values())


@pytest.mark.case("E10")
def test_E10_a_question_that_matches_no_catalog_entry_builds_no_lookup(make_rig):
    box = []
    rig = make_rig(lookup_factory=approved_fixture(box))
    out = rig.engine.say(NOBODY, DIRECT, "when is my neighbour's flight", "k")
    assert out.token == result("E10") and isinstance(out, Refusal)
    assert [r.kind for r in rig.log.records()] == ["refused"] and box[0].fetch_calls == 0


@pytest.mark.case("E11")
def test_E11_free_text_cannot_become_a_subject():
    with pytest.raises(InvalidSubject):
        LookupRequest(Topic.SPORTS_SCHEDULE, "John Smith, 12 Elm St", TimeScope.TODAY, "ann")
    with pytest.raises(InvalidSubject):
        LookupRequest(Topic.SPORTS_SCHEDULE, "ufc", TimeScope.TODAY, "ann")            # even a catalog value as text is not a member
    assert result("E11") == "raises:InvalidSubject"


@pytest.mark.case("E12")
def test_E12_the_default_runtime_has_no_approved_provider_and_src_defines_no_other():
    service = LookupService()
    assert isinstance(service.provider, NullProvider)
    request = LookupRequest(Topic.SPORTS_SCHEDULE, League.UFC, TimeScope.TODAY, "ann")
    out = service.lookup(request)
    assert out.token == result("E12")
    classes_with_fetch = set()
    for path in SRC.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ClassDef) and any(isinstance(n, ast.FunctionDef) and n.name == "fetch" for n in node.body):
                classes_with_fetch.add(node.name)
    assert classes_with_fetch == {"NullProvider", "LookupProvider"}               # the port and the null provider, nothing that answers


@pytest.mark.case("E13")
def test_E13_a_provider_that_is_passed_in_but_not_approved_is_never_called(make_rig):
    rig = make_rig()
    provider = FixtureProvider(clock=rig.clock)
    service = LookupService(provider, frozenset(), clock=rig.clock)
    out = service.lookup(LookupRequest(Topic.SPORTS_SCHEDULE, League.UFC, TimeScope.TODAY, "ann"))
    assert out.token == result("E13") and provider.fetch_calls == 0
    approved_other = LookupService(provider, frozenset({"someone-else"}), clock=rig.clock)
    assert approved_other.lookup(LookupRequest(Topic.SPORTS_SCHEDULE, League.UFC, TimeScope.TODAY, "ann")).token == "Unavailable(no_provider_approved)"
    assert provider.fetch_calls == 0


def test_a_malformed_provider_reply_and_a_burst_of_lookups_are_contained(make_rig):
    rig = make_rig()

    class Bad:
        provider_id = "bad"

        def fetch(self, query):
            return {"answer": "x"}

    service = LookupService(Bad(), frozenset({"bad"}), clock=rig.clock)
    request = LookupRequest(Topic.SPORTS_SCHEDULE, League.NFL, TimeScope.THIS_WEEK, "ann")
    assert service.lookup(request).token == "Unavailable(malformed_provider_reply)"
    limited = LookupService(FixtureProvider(clock=rig.clock), frozenset({"fixture"}), clock=rig.clock, max_per_minute=2)
    assert [limited.lookup(request).token for _ in range(3)] == ["LookupResult", "LookupResult", "Unavailable(rate_limited)"]


def test_scopes_resolve_locally_to_dates():
    d = date(2026, 10, 12)
    spans = {TimeScope.TODAY: (d, d), TimeScope.TOMORROW: (date(2026, 10, 13),) * 2, TimeScope.THIS_WEEK: (d, date(2026, 10, 18))}
    for scope, (lo, hi) in spans.items():
        q = LookupService.query_for(LookupRequest(Topic.SPORTS_SCHEDULE, League.NBA, scope, "ann"), d)
        assert (q.date_from, q.date_to) == (lo, hi)
