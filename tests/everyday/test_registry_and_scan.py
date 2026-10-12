"""T1/T2: the closed capability set, the deny list, and the forbidden-capability scan with its controls."""
from pathlib import Path

import pytest

import scan
from guppi.everyday.contract import Capability, InvalidParameter, Kind, Role, TypedAction
from guppi.everyday.registry import (
    NEVER_REGISTERED, CapabilityRegistry, CapabilitySpec, RegistrationError, UnknownCapability,
)

SRC = Path(__file__).resolve().parents[2] / "src"


def test_the_capability_set_is_closed_and_pinned():
    assert {c.value for c in Capability} == {"tv.power.set", "tv.input.select", "lamp.power.set", "lock.state.read", "info.lookup"}
    assert CapabilityRegistry().capabilities() == frozenset(Capability)
    assert {c.value for c in Capability if c.value.startswith("lock.")} == {"lock.state.read"}


@pytest.mark.parametrize("capability_id", sorted(NEVER_REGISTERED) + ["unlock", "lock.state.write", "toggle", ""])
def test_a_free_string_becomes_a_capability_only_by_lookup(capability_id):
    with pytest.raises(UnknownCapability) as caught:
        CapabilityRegistry().resolve(capability_id)
    assert caught.value.deny_listed == (capability_id in NEVER_REGISTERED)


@pytest.mark.case("A4")
def test_a_command_capability_on_the_lock_cannot_be_registered():
    reg = CapabilityRegistry()
    with pytest.raises(RegistrationError):
        reg.register(CapabilitySpec(Capability.LOCK_STATE_READ, Kind.COMMAND, Role.LOCK_STATE, sensitive=True, consequential=True))
    # also on a fresh registry, where nothing is registered yet for the member (the first check must be the role rule)
    fresh = CapabilityRegistry.__new__(CapabilityRegistry)
    fresh._specs = {}
    with pytest.raises(RegistrationError):
        fresh.register(CapabilitySpec(Capability.LOCK_STATE_READ, Kind.COMMAND, Role.LOCK_STATE, sensitive=True, consequential=True))


def test_the_lock_is_readable_and_sensitive():
    spec = CapabilityRegistry().spec(Capability.LOCK_STATE_READ)
    assert spec.kind is Kind.READ and spec.sensitive


def test_parameters_are_closed():
    assert TypedAction(Capability.TV_INPUT_SELECT, "input_3").param == "input_3"
    for bad in (("tv.power.set", "toggle"),):
        with pytest.raises(InvalidParameter):
            TypedAction(Capability(bad[0]), bad[1])
    with pytest.raises(InvalidParameter):
        TypedAction(Capability.TV_POWER_SET, None)
    with pytest.raises(InvalidParameter):
        TypedAction("tv.power.set", "on")                       # a string is not a capability


@pytest.mark.case("C11b")
def test_a_tv_input_outside_the_three_slots_is_refused_at_construction():
    with pytest.raises(InvalidParameter):
        TypedAction(Capability.TV_INPUT_SELECT, "input_4")


@pytest.mark.case("A5")
def test_no_forbidden_capability_or_service_call_anywhere_in_src():
    assert scan.scan_tree(SRC) == []


def test_the_lock_command_names_appear_only_in_the_deny_list_constant_of_the_registry():
    text_hits = [p for p in sorted(SRC.rglob("*.py")) if any(name in p.read_text() for name in NEVER_REGISTERED)]
    assert [p.name for p in text_hits] == ["registry.py"]


@pytest.mark.case("A9")
def test_scan_positive_control_flags_a_lock_unlock_call_string():
    assert len(scan.findings('def go(client):\n    client.call("lock.unlock", entity="x")\n')) == 1


def test_scan_positive_controls_cover_other_spellings():
    for code in ('PATH = "/api/services/lock/unlock"', 'service = "unlock"', "def unlock_door():\n    pass", "x.unlock()",
                 'client.call(domain="lock", service="lock.open")'):
        assert scan.findings(code), code


@pytest.mark.case("A10")
def test_scan_negative_control_ignores_the_word_in_comments_docstrings_and_the_observed_state():
    clean = '"""Does not unlock anything."""\n# unlock is never registered\nSTATES = ("locked", "unlocked", "unlocking", "jammed")\nlabel = "unlocked"\n'
    assert scan.findings(clean) == []


def test_the_deny_list_whitelist_is_only_the_named_constant():
    assert scan.findings('NEVER_REGISTERED = frozenset({"lock.unlock", "lock.open", "lock.lock"})\n') == []
    assert scan.findings('OTHER = frozenset({"lock.unlock"})\n')
