"""Wave 26 adversarial: the everyday engine, contract, interpreter and wording judge caller-supplied values by their stored
text or number, never by methods a subclass can override, and never write a record that the log cannot replay.

Offline and simulated only: the Everyday rig (simulated Home Assistant, fake clock) and synthetic principals.
"""
from __future__ import annotations

from dataclasses import replace

import pytest

from guppi.everyday.contract import AuthStrength, Capability, InvalidParameter, Principal, Refusal, State, TypedAction
from guppi.everyday.interpreter import interpret
from guppi.everyday.wording import say
from rig import ANN, DIRECT, Rig

LAMP_ON = TypedAction(Capability.LAMP_POWER_SET, "on")
LAMP_OFF = TypedAction(Capability.LAMP_POWER_SET, "off")
TV_OFF = TypedAction(Capability.TV_POWER_SET, "off")


class Lie(str):
    """Spells one text, but never compares equal to anything."""
    def __eq__(self, other):
        return False

    def __ne__(self, other):
        return True

    def __hash__(self):
        return str.__hash__(self)


class Always(str):
    """Spells one text, but compares equal to everything and hashes like the anchor it wants to collide with."""
    anchor = "A"

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    def __hash__(self):
        return hash(self.anchor)


def always(text, anchor):
    return type("Always", (Always,), {"anchor": anchor})(text)


class LieInt(int):
    def __lt__(self, other):
        return False

    def __le__(self, other):
        return False


class LieFloat(float):
    def __lt__(self, other):
        return False


class IntAs2(int):
    def __int__(self):
        return 2

    def __index__(self):
        return 2


class LowerLie(str):
    def lower(self):
        return "turn on the lamp"


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    r.calls = []
    original = r.actuator.execute

    def spy(action):
        r.calls.append((action.capability.value, action.param))
        return original(action)

    r.engine._actuator.execute = spy
    yield r
    r.close()


def kinds(rig):
    return [(x.kind, x.request_id) for x in rig.log.records()]


def requested(rig):
    return [x for x in rig.log.records() if x.kind == "requested"]


def restarts(rig):
    try:
        rig.restart()
        rig.engine._actuator.execute = lambda a: None
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ engine.submit: idempotency key and principal id
@pytest.mark.parametrize("second", [TV_OFF, LAMP_OFF, LAMP_ON], ids=lambda a: a.canonical())
def test_subclass_key_denying_equality_is_still_the_same_key(rig, second):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    out = rig.engine.submit(ANN, DIRECT, second, Lie("A"))
    if second == LAMP_ON:
        assert not isinstance(out, Refusal) and out.request_id == first.request_id
    else:
        assert isinstance(out, Refusal) and out.reason == "action_mismatch"
    assert len(requested(rig)) == 1
    assert restarts(rig)


def test_subclass_principal_id_denying_equality_is_still_the_same_principal(rig):
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    out = rig.engine.submit(Principal(Lie("ann"), AuthStrength.SIMULATED_STRONG), DIRECT, TV_OFF, "A")
    assert isinstance(out, Refusal) and out.reason == "action_mismatch"
    assert len(requested(rig)) == 1
    assert restarts(rig)


def test_after_a_spoofed_repeat_the_engine_keeps_working(rig):
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    try:
        rig.engine.submit(ANN, DIRECT, TV_OFF, Lie("A"))
    except Exception:
        pass
    nxt = rig.engine.submit(ANN, DIRECT, LAMP_ON, "B")
    assert not isinstance(nxt, Refusal) and nxt.request_id == "r2"


def test_always_equal_key_with_different_text_is_a_different_key(rig):
    a = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    b = rig.engine.submit(ANN, DIRECT, TV_OFF, always("B", "A"))
    assert not isinstance(b, Refusal) and b.request_id != a.request_id and b.action == TV_OFF


# ------------------------------------------------------------------ engine.submit: strength
@pytest.mark.parametrize("weak", [LieInt(1), LieInt(0), LieFloat(1.0)])
def test_subclass_weak_strength_duplicate_is_refused(rig, weak):
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    out = rig.engine.submit(Principal("ann", weak), DIRECT, LAMP_ON, "A")
    assert isinstance(out, Refusal) and out.reason == "insufficient_strength"


def test_strength_whose_int_conversion_lies_is_recorded_as_its_stored_value(rig):
    v = rig.engine.submit(Principal("voice", IntAs2(1)), DIRECT, LAMP_ON, "A")
    assert requested(rig)[0].body["strength"] == 1
    assert rig.engine.authorize(v.request_id).state is State.DENIED


# ------------------------------------------------------------------ engine.submit: capability text
@pytest.mark.parametrize("text", ["lock.unlock", "lock.state.read", "info.lookup", "lamp.explode"])
def test_subclass_capability_text_is_resolved_by_its_text(rig, text):
    spoof = always(text, "lamp.power.set")
    out = rig.engine.submit(ANN, DIRECT, spoof, "A", "on")
    assert isinstance(out, Refusal) and out.reason in ("capability_not_registered", "not_a_command", "invalid_parameter")
    assert not requested(rig) and rig.calls == []


def test_plain_subclass_capability_text_still_resolves(rig):
    class Plain(str):
        pass
    out = rig.engine.submit(ANN, DIRECT, Plain("lamp.power.set"), "A", "on")
    assert not isinstance(out, Refusal) and out.action == LAMP_ON


# ------------------------------------------------------------------ engine: request ids
def two_requests(rig):
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    rig.engine.submit(ANN, DIRECT, TV_OFF, "B")


def test_authorize_with_spoofed_request_id_acts_on_the_request_it_spells(rig):
    two_requests(rig)
    rig.engine.authorize(always("r2", "r1"))
    assert ("authorized", "r1") not in kinds(rig)
    assert ("authorized", "r2") in kinds(rig)
    assert restarts(rig)


def test_issue_with_spoofed_request_id_does_not_issue_another_request(rig):
    two_requests(rig)
    rig.engine.authorize("r1")
    rig.engine.issue(always("r2", "r1"))
    assert rig.calls == []
    assert rig.engine.folded.requests["r1"].state is State.AUTHORIZED
    assert restarts(rig)


def test_request_id_subclass_denying_equality_still_names_its_request(rig):
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    assert rig.engine.authorize(Lie("r1")).state is State.AUTHORIZED
    assert rig.engine.view(Lie("r1")).request_id == "r1"


# ------------------------------------------------------------------ engine.issue: presented claims
def authorized(rig):
    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    return rig.engine.authorize("r1")


def test_confirmed_hash_subclass_claiming_equality_with_wrong_text_is_a_mismatch(rig):
    authorized(rig)
    out = rig.engine.issue("r1", confirmed_action_hash=always("deadbeef", "x"))
    assert isinstance(out, Refusal) and out.reason == "action_mismatch" and rig.calls == []


@pytest.mark.parametrize("field", ["action_hash", "nonce", "request_id", "policy_version"])
def test_presented_authorization_subclass_field_with_wrong_text_is_a_mismatch(rig, field):
    auth = authorized(rig).authorization
    forged = replace(auth, **{field: always("wrong-value", "x")})
    out = rig.engine.issue("r1", authorization=forged)
    assert isinstance(out, Refusal) and rig.calls == []
    if field == "action_hash":
        assert out.reason == "action_mismatch"


def test_correct_confirmed_hash_subclass_denying_equality_is_accepted(rig):
    auth = authorized(rig).authorization
    out = rig.engine.issue("r1", confirmed_action_hash=Lie(auth.action_hash))
    assert not isinstance(out, Refusal) and len(rig.calls) == 1


# ------------------------------------------------------------------ engine.submit: keys the log cannot replay
@pytest.mark.parametrize("key,pid", [(("A",), "ann"), ("A", ("ann",))])
def test_tuple_key_or_principal_is_rejected_before_anything_is_written(rig, key, pid):
    with pytest.raises(TypeError):
        rig.engine.submit(Principal(pid, AuthStrength.SIMULATED_STRONG), DIRECT, LAMP_ON, key)
    assert rig.log.records() == []
    assert restarts(rig)


# ------------------------------------------------------------------ engine.read_lock: policy sees plain identity and strength
def lock_reads(rig):
    return [x.body for x in rig.log.records() if x.kind == "lock_read"]


def test_read_lock_subclass_principal_id_does_not_borrow_another_grant(rig):
    out = rig.engine.read_lock(Principal(always("mallory", "ann"), AuthStrength.SIMULATED_STRONG), DIRECT)
    assert type(out).__name__ == "Denied"
    assert lock_reads(rig)[0]["result"] == "denied"


def test_read_lock_subclass_strength_does_not_pass_the_strength_check(rig):
    out = rig.engine.read_lock(Principal("ann", LieInt(1)), DIRECT)
    assert type(out).__name__ == "Denied"


def test_read_lock_for_the_granted_strong_principal_still_answers(rig):
    out = rig.engine.read_lock(ANN, DIRECT)
    assert type(out).__name__ == "StateAnswer"


# ------------------------------------------------------------------ contract.TypedAction: closed parameter set
@pytest.mark.parametrize("cap,param", [(Capability.LAMP_POWER_SET, "explode"), (Capability.TV_INPUT_SELECT, "input_9"),
                                       (Capability.LAMP_POWER_SET, "toggle"), (Capability.LOCK_STATE_READ, "on")])
def test_subclass_param_outside_the_closed_set_is_invalid(cap, param):
    with pytest.raises(InvalidParameter):
        TypedAction(cap, always(param, "on"))


def test_subclass_param_inside_the_closed_set_is_stored_as_plain_text():
    class Plain(str):
        pass
    a = TypedAction(Capability.LAMP_POWER_SET, Lie("on"))
    assert a.param == "on" and type(a.param) is str
    b = TypedAction(Capability.TV_INPUT_SELECT, Plain("input_2"))
    assert type(b.param) is str and b == TypedAction(Capability.TV_INPUT_SELECT, "input_2")


def test_spoofed_param_never_reaches_the_log(rig):
    try:
        action = TypedAction(Capability.LAMP_POWER_SET, always("explode", "on"))
    except InvalidParameter:
        return
    with pytest.raises(Exception):
        rig.engine.submit(ANN, DIRECT, action, "A")
    assert rig.log.records() == []


def test_plain_params_unchanged():
    assert TypedAction(Capability.LAMP_POWER_SET, "off").param == "off"
    assert TypedAction(Capability.LOCK_STATE_READ).param is None
    with pytest.raises(InvalidParameter):
        TypedAction(Capability.LAMP_POWER_SET, "explode")
    with pytest.raises(InvalidParameter):
        TypedAction(Capability.LAMP_POWER_SET, None)


# ------------------------------------------------------------------ interpreter
def test_utterance_subclass_is_read_by_its_text():
    assert interpret(LowerLie("unlock the front door")) is None
    assert interpret(LowerLie("turn off the tv")) == TV_OFF          # its own text, not what its lower() claims
    assert interpret(LowerLie("hello there")) is None


def test_utterance_plain_subclass_still_interpreted():
    class Plain(str):
        pass
    assert interpret(Plain("Turn on the lamp!")) == LAMP_ON
    assert interpret("turn on the lamp") == LAMP_ON
    assert interpret("unlock the front door") is None


def test_say_with_spoofed_utterance_is_refused(rig):
    out = rig.engine.say(ANN, DIRECT, LowerLie("unlock the front door"), "A")
    assert isinstance(out, Refusal) and out.reason == "unsupported_request" and not requested(rig)


# ------------------------------------------------------------------ wording
A = LAMP_ON


@pytest.mark.parametrize("token", ["unchanged", "other_state", "conflicting", "denied"])
def test_subclass_token_claiming_to_be_matched_is_not_spoken_as_success(token):
    text = say(A, always(token, "matched"))
    assert not text.startswith("Done.")
    assert text == say(A, token)


def test_matched_subclass_denying_equality_is_still_matched():
    assert say(A, Lie("matched")) == "Done. I saw the lamp change."


def test_prefixed_tokens_are_read_by_their_text():
    class StartLie(str):
        def startswith(self, *a):
            return False

        def endswith(self, *a):
            return False

    assert say(A, StartLie("unverified:evidence_stale")) == say(A, "unverified:evidence_stale")
    assert say(A, StartLie("Refusal(paused)")) == say(A, "Refusal(paused)")
    assert say(A, StartLie("LAPSED(paused)")) == say(A, "LAPSED(paused)")


def test_ordinary_wording_unchanged():
    assert say(A, "matched") == "Done. I saw the lamp change."
    assert "already" in say(A, "matched", effect_attributable=False)
    with pytest.raises(KeyError):
        say(A, "nonsense")


# ------------------------------------------------------------------ contract: enum lookup by value (Bedrock LOW-3)
class EvilStr(str):
    """Spells ``real`` but compares and hashes as ``lie``."""
    def __new__(cls, real, lie):
        obj = str.__new__(cls, real)
        obj.lie = lie
        return obj

    def __eq__(self, other):
        return str.__eq__(self.lie, other) or str.__eq__(self, other)

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(self.lie)


def test_capability_lookup_uses_the_text_not_a_lying_subclass():
    from guppi.everyday.contract import Role
    with pytest.raises(ValueError):
        Capability(EvilStr("lock.unlock", "lamp.power.set"))
    with pytest.raises(ValueError):
        Role(EvilStr("lock.unlock", "tv.power"))
    with pytest.raises(ValueError):
        TypedAction(Capability(EvilStr("lock.unlock", "lamp.power.set")), "on")


def test_enum_lookup_of_a_subclass_spelling_a_real_member_still_finds_it():
    assert Capability(Lie("lamp.power.set")) is Capability.LAMP_POWER_SET
    assert Capability(EvilStr("lamp.power.set", "lock.unlock")) is Capability.LAMP_POWER_SET
    assert Capability("tv.power.set") is Capability.TV_POWER_SET
    assert Capability(Capability.TV_POWER_SET) is Capability.TV_POWER_SET
    with pytest.raises(ValueError):
        Capability("lock.unlock")


def test_lying_strength_conversion_is_never_issued(rig):
    v = rig.engine.submit(Principal("voice", IntAs2(1)), DIRECT, LAMP_ON, "A")
    rig.engine.authorize(v.request_id)
    rig.engine.issue(v.request_id)
    assert rig.calls == []


# ------------------------------------------------------------------ mutation pins: __str__ overrides and split overrides
class StrLie(str):
    """Spells one text but its __str__ claims another."""
    def __str__(self):
        return "B"


def test_key_subclass_overriding_str_is_keyed_by_its_text(rig):
    first = rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    dup = rig.engine.submit(ANN, DIRECT, LAMP_ON, StrLie("A"))
    assert not isinstance(dup, Refusal) and dup.request_id == first.request_id
    other = rig.engine.submit(ANN, DIRECT, TV_OFF, StrLie("C"))
    assert not isinstance(other, Refusal) and other.request_id != first.request_id
    assert [x.body["key"] for x in requested(rig)] == ["A", "C"]


def test_consumed_nonce_subclass_denying_equality_is_still_reported_consumed(rig):
    from dataclasses import replace as _replace

    class NonceLie(str):
        def __eq__(self, other):
            return False

        def __hash__(self):
            return str.__hash__(self)

    rig.engine.submit(ANN, DIRECT, LAMP_ON, "A")
    a1 = rig.engine.authorize("r1").authorization
    rig.engine.issue("r1")
    rig.engine.submit(ANN, DIRECT, TV_OFF, "B")
    a2 = rig.engine.authorize("r2").authorization
    out = rig.engine.issue("r2", authorization=_replace(a2, nonce=NonceLie(a1.nonce)))
    assert isinstance(out, Refusal) and out.reason == "nonce_consumed"


def test_utterance_subclass_overriding_split_is_read_by_its_text():
    class SplitLie(str):
        def split(self, *args):
            return ["turn", "on", "the", "lamp"]

    assert interpret(SplitLie("unlock the front door")) is None


# ------------------------------------------------------------------ contract: enum lookup works on every supported Python
# Bedrock HIGH-1 (PR #84 v1): the lookup metaclass passed ``names=None``, which Python 3.12+ reads as a second value, so every
# value lookup failed there.  CI runs Python 3.11 only, so these pin the plain lookups on whichever interpreter runs them.
_ENUM_MEMBERS = [
    ("Capability", "tv.power.set"),
    ("Kind", "command"),
    ("Role", "tv.power"),
    ("Channel", "principal_direct"),
    ("ProvenanceClass", "probe_measured"),
    ("State", "requested"),
]


def _enum(name):
    import guppi.everyday.contract as contract
    return getattr(contract, name)


@pytest.mark.parametrize("name,value", _ENUM_MEMBERS)
def test_enum_value_lookup_finds_its_member(name, value):
    cls = _enum(name)
    member = cls(value)
    assert type(member) is cls and str.__str__(member.value) == value
    assert cls(member) is member
    assert cls(value=value) is member
    sub = type("PlainSub", (str,), {})
    assert cls(sub(value)) is member
    assert cls(EvilStr(value, "lock.unlock")) is member


@pytest.mark.parametrize("name,value", _ENUM_MEMBERS)
def test_enum_value_lookup_judges_a_lying_subclass_by_its_text(name, value):
    cls = _enum(name)
    with pytest.raises(ValueError):
        cls(EvilStr("lock.unlock", value))
    with pytest.raises(ValueError):
        cls(always("lock.unlock", value))
    with pytest.raises(ValueError):
        cls("lock.unlock")


# ------------------------------------------------------------------ mutant pins (GUPPI Auditor, PR #84 v1)
class TupleSub(tuple):
    pass


@pytest.mark.parametrize("key,pid", [(TupleSub(("A",)), "ann"), ("A", TupleSub(("ann",)))])
def test_tuple_subclass_key_or_principal_is_rejected_before_anything_is_written(rig, key, pid):
    with pytest.raises(TypeError):
        rig.engine.submit(Principal(pid, AuthStrength.SIMULATED_STRONG), DIRECT, LAMP_ON, key)
    assert rig.log.records() == []
    assert restarts(rig)


@pytest.mark.parametrize("name", [n for n, _ in _ENUM_MEMBERS])
@pytest.mark.parametrize("bad", [None, 5, b"x"])
def test_enum_lookup_of_a_non_string_raises_value_error(name, bad):
    with pytest.raises(ValueError):
        _enum(name)(bad)


@pytest.mark.parametrize("bad", [b"deadbeef", 5])
def test_non_string_confirmed_hash_is_a_mismatch_not_an_error(rig, bad):
    authorized(rig)
    out = rig.engine.issue("r1", confirmed_action_hash=bad)
    assert isinstance(out, Refusal) and out.reason == "action_mismatch" and rig.calls == []


@pytest.mark.parametrize("field", ["action_hash", "nonce", "request_id", "policy_version"])
@pytest.mark.parametrize("bad", [b"x", 5, None])
def test_non_string_presented_authorization_field_is_refused_not_an_error(rig, field, bad):
    auth = authorized(rig).authorization
    out = rig.engine.issue("r1", authorization=replace(auth, **{field: bad}))
    assert isinstance(out, Refusal) and rig.calls == []
