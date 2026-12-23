"""Wave 19: boundary hardening of the DI registrar, approvals, launch profiles and pipeline (offline, synthetic only).

Red on main 325fd55:
* ``Registrar.passport_version(subject, n)`` used Python list indexing, so version 0 returned the *latest* version, a negative n
  counted back from the end, and ``True`` was version 1;
* an approval, revocation, succession statement or key-registry authorization nested deeper than the interpreter allows (or cyclic)
  raised ``RecursionError`` out of the registrar instead of a refusal code;
* ``launch.allowed`` answered ``True`` for a read or write whose target was not a string but compared equal to every string;
* ``pipeline.discover(export, enrolled=None)`` (or any non-iterable ``enrolled``) raised ``TypeError`` where ``reconcile`` treats a
  non-list ``enrolled`` as no enrolled devices.
"""
from __future__ import annotations


import pytest

from di_helpers import World, fixture, keypair
from guppi.device_intelligence import approvals, launch, pipeline


def deep_list(depth: int) -> list:
    x: list = []
    for _ in range(depth):
        x = [x]
    return x


def deep_dict(depth: int) -> dict:
    d: dict = {}
    cur = d
    for _ in range(depth):
        cur["k"] = {}
        cur = cur["k"]
    return d


def cyclic() -> list:
    c: list = []
    c.append(c)
    return c


NESTED = {
    "deep list": lambda: deep_list(5000),
    "deep dict": lambda: deep_dict(5000),
    "cyclic": cyclic,
}


# ------------------------------------------------------------------ registrar.passport_version: versions are numbered 1, 2, ...
def _three_versions() -> World:
    w = World()
    w.reg.append_passport_version("S", {"note": "v2"})
    w.reg.append_passport_version("S", {"note": "v3"})
    return w


def test_passport_version_valid_lookups_unchanged():
    w = _three_versions()
    assert w.reg.passport_version("S")["version"] == 3
    assert [w.reg.passport_version("S", n)["version"] for n in (1, 2, 3)] == [1, 2, 3]
    with pytest.raises(KeyError):
        w.reg.passport_version("nope")
    with pytest.raises(IndexError):
        w.reg.passport_version("S", 4)


@pytest.mark.parametrize("bad", [0, -1, -2, -3, True, False])
def test_passport_version_zero_negative_or_bool_is_not_a_version(bad):
    w = _three_versions()
    with pytest.raises((IndexError, TypeError, ValueError)):
        w.reg.passport_version("S", bad)


def test_passport_version_zero_does_not_return_latest():
    w = _three_versions()
    try:
        got = w.reg.passport_version("S", 0)
    except (IndexError, TypeError, ValueError):
        return
    pytest.fail(f"version 0 returned version {got['version']}")


def test_passport_version_result_is_a_copy():
    w = _three_versions()
    v = w.reg.passport_version("S", 2)
    v["sections"]["note"] = "edited"
    assert w.reg.passport_version("S", 2)["sections"]["note"] == "v2"


# ------------------------------------------------------------------ deeply nested / cyclic statements are refused, not crashed on
@pytest.mark.parametrize("shape", sorted(NESTED))
def test_deeply_nested_approval_is_refused(shape):
    w = World()
    assert w.go(1, 2) == "OK"
    a = w.sign(w.reviewer, 2, 3, nonce="deep")
    a["extra"] = NESTED[shape]()
    before = w.reg.ledger()
    assert w.go(2, 3, a) == "SIGNATURE_INVALID"
    assert int(w.reg.stage("S")) == 2 and w.reg.ledger() == before


@pytest.mark.parametrize("shape", sorted(NESTED))
def test_deeply_nested_revocation_is_refused(shape):
    w = World()
    rv = approvals.sign_revocation(w.owner, "owner", "zz", 1)
    rv["extra"] = NESTED[shape]()
    before = w.reg.ledger()
    assert w.reg.record_revocation(rv, 5) == "SIGNATURE_INVALID"
    assert w.reg.ledger() == before


@pytest.mark.parametrize("shape", sorted(NESTED))
def test_deeply_nested_succession_is_refused(shape):
    w = World()
    w.to_stage_3()
    assert w.go(3, 4, w.sign(w.owner, 3, 4, nonce="o34")) == "OK"
    w.reg.new_subject("T", {"note": "t"})
    pv = w.reg.passport_version("S")
    fields = {"v": 1, "alg": "ed25519", "key_id": w.owner.key_id, "role": "owner", "decision": "succeed", "subject_id": "S",
              "passport_id": pv["passport_id"], "passport_version": pv["version"], "passport_hash": pv["content_hash"],
              "from_stage": 4, "to_stage": 4, "scope": ["T"], "nonce": "succ1", "issued_at": 0, "expires_at": 3600}
    st = approvals.sign_statement(fields, w.owner)
    st["extra"] = NESTED[shape]()
    assert w.reg.record_succession("S", "T", st, 10) == "SIGNATURE_INVALID"
    assert "SUCCEEDED" not in w.reg.flags("S")


@pytest.mark.parametrize("shape", sorted(NESTED))
def test_deeply_nested_registry_authorization_is_refused(shape):
    w = World()
    new = keypair("new-reviewer")
    ch = approvals.sign_registry_change(w.owner, "add", new.public, "reviewer")
    ch["extra"] = NESTED[shape]()
    assert w.keys.add_key(new.public, "reviewer", ch) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert w.keys.role_of(new.key_id) is None
    rv = approvals.sign_registry_change(w.owner, "revoke", w.reviewer.public, None)
    rv["extra"] = NESTED[shape]()
    assert w.keys.revoke_key(w.reviewer.key_id, rv) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert not w.keys.is_revoked(w.reviewer.key_id)


def test_check_signature_directly_refuses_deep_statement():
    w = World()
    a = w.sign(w.reviewer, 2, 3)
    a["extra"] = deep_list(5000)
    assert approvals.check_signature(a, w.keys) == "SIGNATURE_INVALID"


def test_moderately_nested_statement_still_verifies_normally():
    """Nesting the interpreter can canonicalize is judged by the signature, exactly as before."""
    w = World()
    assert w.go(1, 2) == "OK"
    a = w.sign(w.reviewer, 2, 3)
    b = dict(a)
    b["extra"] = deep_list(50)
    assert w.go(2, 3, b) == "SIGNATURE_INVALID"          # the extra field is not signed
    assert w.go(2, 3, a) == "OK"


# ------------------------------------------------------------------ launch.allowed: only string role/action/target can be allowed
class _AlwaysEqual:
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    def __hash__(self):
        return 0


ROLES = sorted(launch.PROFILES)


def test_launch_profiles_unchanged_for_strings():
    assert launch.allowed("researcher", "connect", "egress_proxy")
    assert launch.allowed("researcher", "read", "source_registry")
    assert launch.allowed("researcher", "write", "quarantine")
    assert launch.allowed("approver_device", "sign", "anything")
    assert not launch.allowed("researcher", "read", "ledger")
    assert not launch.allowed("researcher", "connect", "lan")
    assert not launch.allowed("extractor", "sign", "")
    assert not launch.allowed("unknown_role", "read", "quarantine")
    for role in ROLES:
        for target in launch.LAN_TARGETS:
            assert not launch.allowed(role, "connect", target)


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("action", ["read", "write", "connect", "sign"])
def test_launch_non_string_target_is_never_allowed(role, action):
    assert launch.allowed(role, action, _AlwaysEqual()) is False
    assert launch.allowed(role, action, b"quarantine") is False
    assert launch.allowed(role, action, None) is False


@pytest.mark.parametrize("role", ROLES)
def test_launch_non_string_role_or_action_is_never_allowed(role):
    assert launch.allowed(_AlwaysEqual(), "sign", "x") is False
    assert launch.allowed(role, _AlwaysEqual(), "quarantine") is False
    assert launch.allowed(role.encode(), "read", "quarantine") is False


# ------------------------------------------------------------------ pipeline.discover: enrolled handled as reconcile handles it
def _export():
    return fixture("tv_export.json")


def _enrolled():
    return [{"device_id": "e1", "keys": {"mac": "02:00:00:00:00:01"}}]


def test_discover_enrolled_list_tuple_generator_unchanged():
    ex = _export()
    base = pipeline.discover(ex)
    assert not any("COLLIDES_WITH_ENROLLED" in f for f in base.flags.values())
    for enrolled in (_enrolled(), tuple(_enrolled()), (e for e in _enrolled())):
        rec = pipeline.discover(ex, enrolled)
        flagged = {k for k, f in rec.flags.items() if "COLLIDES_WITH_ENROLLED" in f}
        assert flagged == {"dev:dev_cast_1", "flow:flow_atvr_1"}


@pytest.mark.parametrize("enrolled", [None, 5])
def test_discover_non_iterable_enrolled_means_no_enrolled_devices(enrolled):
    ex = _export()
    rec = pipeline.discover(ex, enrolled)
    base = pipeline.discover(ex)
    assert rec.refused == base.refused and rec.flags == base.flags and rec.pairs == base.pairs
    assert [r["record_id"] for r in rec.records] == [r["record_id"] for r in base.records]


def test_discover_bare_string_enrolled_still_enrolls_nothing():
    ex = _export()
    assert pipeline.discover(ex, "dev:dev_cast_1").flags == pipeline.discover(ex).flags


# ------------------------------------------------------------------ mutation pins (commit 3)
class _RoleLike:
    """Not a ``str``, but hashes and compares equal to a role name."""

    def __init__(self, name: str):
        self.name = name

    def __eq__(self, other):
        return other == self.name

    def __hash__(self):
        return hash(self.name)


def test_passport_version_bool_raises_type_error_and_zero_or_negative_index_error():
    w = _three_versions()
    for bad in (True, False):
        with pytest.raises(TypeError):
            w.reg.passport_version("S", bad)
    for bad in (0, -1, -2):
        with pytest.raises(IndexError):
            w.reg.passport_version("S", bad)


@pytest.mark.parametrize("bad", [0.5, -0.5, 1.0, 2.0, "1"])
def test_passport_version_non_integer_keeps_raising_type_error(bad):
    w = _three_versions()
    with pytest.raises(TypeError):
        w.reg.passport_version("S", bad)


def test_non_hex_or_float_bearing_approval_is_refused_not_raised():
    w = World()
    assert w.go(1, 2) == "OK"
    a = w.sign(w.reviewer, 2, 3)
    assert w.go(2, 3, dict(a, signature="zz")) == "SIGNATURE_INVALID"
    assert w.go(2, 3, dict(a, extra=1.5)) == "SIGNATURE_INVALID"
    assert approvals.check_signature(dict(a, signature="xyz"), w.keys) == "SIGNATURE_INVALID"
    assert w.reg.record_revocation(dict(approvals.sign_revocation(w.owner, "owner", "q", 1), signature="zz"), 3) == \
        "SIGNATURE_INVALID"
    assert int(w.reg.stage("S")) == 2


def test_non_hex_or_float_bearing_registry_authorization_is_refused_not_raised():
    w = World()
    new = keypair("mutation-pin-reviewer")
    ch = approvals.sign_registry_change(w.owner, "add", new.public, "reviewer")
    assert w.keys.add_key(new.public, "reviewer", dict(ch, signature="zz")) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert w.keys.add_key(new.public, "reviewer", dict(ch, extra=1.5)) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert w.keys.role_of(new.key_id) is None


@pytest.mark.parametrize("role", ROLES)
def test_launch_role_that_only_looks_like_a_role_name_is_never_allowed(role):
    impostor = _RoleLike(role)
    for action, target in (("read", "quarantine"), ("read", "source_registry"), ("write", "quarantine"),
                           ("connect", "egress_proxy"), ("connect", "r0_gateway"), ("sign", "x")):
        assert launch.allowed(impostor, action, target) is False


_CONNECT_TARGET = {"discovery_reader": "r0_gateway", "researcher": "egress_proxy", "egress_proxy": "approved_host"}


@pytest.mark.parametrize("role", ROLES)
def test_launch_non_string_action_is_never_allowed(role):
    targets = ["quarantine", "source_registry", "owner_export", "egress_proxy", "r0_gateway", "approved_host", "x"]
    for target in targets:
        assert launch.allowed(role, _AlwaysEqual(), target) is False
    if role in _CONNECT_TARGET:
        assert launch.allowed(role, "connect", _CONNECT_TARGET[role]) is True      # the same target with the real action


def test_discover_propagates_errors_raised_while_reading_enrolled():
    class _Broken:
        def __iter__(self):
            raise ValueError("broken enrolled iterable")

    with pytest.raises(ValueError):
        pipeline.discover(_export(), _Broken())

# ------------------------------------------------------------------ v2: audit follow-ups (str-subclass spoofing, mid-iteration TypeError,
# int-subclass comparison spoofing)
class _EqAnyStr(str):
    """A real str subclass that claims to equal every object."""

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    def __hash__(self):
        return str.__hash__(self)


class _LtNeverInt(int):
    """A real int subclass whose < is always False."""

    def __lt__(self, other):
        return False

    def __ge__(self, other):
        return True


@pytest.mark.parametrize("role", ROLES)
def test_v2_launch_str_subclass_target_overriding_eq_is_never_allowed(role):
    for action in ("read", "write", "connect", "sign"):
        for name in ("owner_secrets", "registry", "quarantine", "egress_proxy", "r0_gateway", "approved_host"):
            assert launch.allowed(role, action, _EqAnyStr(name)) is False


@pytest.mark.parametrize("role", ROLES)
def test_v2_launch_str_subclass_action_overriding_eq_is_never_allowed(role):
    for target in ("quarantine", "source_registry", "owner_export", "egress_proxy", "r0_gateway", "approved_host", "x"):
        for action in ("read", "write", "connect", "sign", "zzz"):
            assert launch.allowed(role, _EqAnyStr(action), target) is False


@pytest.mark.parametrize("role", ROLES)
def test_v2_launch_str_subclass_role_overriding_eq_is_never_allowed(role):
    for spoof in (_EqAnyStr(role), _EqAnyStr("zz")):
        for action, target in (("read", "quarantine"), ("read", "source_registry"), ("read", "owner_export"),
                               ("write", "quarantine"), ("write", "ledger"), ("connect", "egress_proxy"),
                               ("connect", "r0_gateway"), ("connect", "approved_host"), ("sign", "x")):
            assert launch.allowed(spoof, action, target) is False


def test_v2_launch_plain_strings_still_allowed_after_subclass_hardening():
    assert launch.allowed("researcher", "connect", "egress_proxy") is True
    assert launch.allowed("extractor", "read", "quarantine") is True
    assert launch.allowed("approver_device", "sign", "x") is True


def _type_error_mid_iteration(items):
    def gen():
        for item in items:
            yield item
        raise TypeError("enrolled raised TypeError mid-iteration")
    return gen()


def test_v2_discover_type_error_mid_iteration_propagates():
    with pytest.raises(TypeError, match="mid-iteration"):
        pipeline.discover(_export(), _type_error_mid_iteration(_enrolled()))


def test_v2_discover_type_error_mid_iteration_of_empty_generator_propagates():
    with pytest.raises(TypeError, match="mid-iteration"):
        pipeline.discover(_export(), _type_error_mid_iteration([]))


class _IterRaisesTypeError:
    def __iter__(self):
        raise TypeError("not really iterable")


def test_v2_discover_iter_itself_raising_type_error_still_means_no_enrolled_devices():
    assert pipeline.discover(_export(), _IterRaisesTypeError()).flags == pipeline.discover(_export()).flags


@pytest.mark.parametrize("bad", [0, -1])
def test_v2_passport_version_int_subclass_overriding_lt_is_refused(bad):
    w = _three_versions()
    with pytest.raises(IndexError):
        w.reg.passport_version("S", _LtNeverInt(bad))


def test_v2_passport_version_int_subclass_valid_versions_unchanged():
    w = _three_versions()
    assert [w.reg.passport_version("S", _LtNeverInt(n))["version"] for n in (1, 2, 3)] == [1, 2, 3]

    class _PlainInt(int):
        pass

    assert [w.reg.passport_version("S", _PlainInt(n))["version"] for n in (1, 2, 3)] == [1, 2, 3]
    with pytest.raises(IndexError):
        w.reg.passport_version("S", _LtNeverInt(4))
