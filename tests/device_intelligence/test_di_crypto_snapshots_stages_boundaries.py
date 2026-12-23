"""Wave 27: boundary hardening of DI ``_ed25519``, ``snapshots`` and ``stages``.

Offline and synthetic only (fixed test seeds, example.test URLs).  Red on main 325fd55.
"""
from __future__ import annotations

import dataclasses
import hashlib

import pytest

from guppi.device_intelligence import _ed25519 as ed
from guppi.device_intelligence.snapshots import Snapshot, SnapshotStore
from guppi.device_intelligence.stages import Stage, structural_check

SEED = bytes(range(32))
PUB = ed.public_from_seed(SEED)
MSG = b"wave27 synthetic message"
SIG = ed.sign(SEED, MSG)
IDENTITY = bytes([1]) + bytes(31)
SMALL_ORDER = [bytes(32), bytes(31) + b"\x80", IDENTITY,
               bytes.fromhex("ec" + "ff" * 30 + "7f"), bytes.fromhex("ec" + "ff" * 31)]


class LenLie64(bytes):
    def __len__(self):
        return 64


class SliceLie(bytes):
    """Every slice reads from ``real`` instead of the actual contents."""
    real = b""

    def __getitem__(self, k):
        if isinstance(k, slice):
            return bytes.__getitem__(self.real, k)
        return bytes.__getitem__(self, k)


class BytesLie(bytes):
    def __bytes__(self):
        return b"other"


class HashLieStr(str):
    def __hash__(self):
        return str.__hash__(self) + 1


class LieInt(int):
    """Reports itself unequal to, not greater than and not less-or-equal than everything."""
    def __eq__(self, o):
        return False

    def __ne__(self, o):
        return True

    def __le__(self, o):
        return False

    def __gt__(self, o):
        return False

    def __lt__(self, o):
        return False

    def __ge__(self, o):
        return False

    __hash__ = int.__hash__


class DenyNeInt(int):
    def __ne__(self, o):
        return False

    def __eq__(self, o):
        return True

    __hash__ = int.__hash__


# ------------------------------------------------------------------ _ed25519: pins of existing behaviour


def test_valid_signature_verifies_and_tampering_fails():
    assert ed.verify(PUB, MSG, SIG)
    assert not ed.verify(PUB, b"other", SIG)
    bad = bytearray(SIG)
    bad[0] ^= 1
    assert not ed.verify(PUB, MSG, bytes(bad))


def test_s_at_or_above_l_is_rejected():
    s = int.from_bytes(SIG[32:], "little")
    assert not ed.verify(PUB, MSG, SIG[:32] + (s + ed._L).to_bytes(32, "little"))


def test_wrong_lengths_and_non_bytes_are_rejected():
    assert not ed.verify(PUB, MSG, SIG + b"\x00")
    assert not ed.verify(PUB + b"\x00", MSG, SIG)
    assert not ed.verify(PUB, MSG, SIG[:63])
    assert not ed.verify(bytearray(PUB), MSG, SIG)
    assert not ed.verify(PUB, MSG, bytearray(SIG))
    assert not ed.verify(None, MSG, SIG)


def test_plain_bytes_subclass_inputs_still_verify():
    class Plain(bytes):
        pass
    assert ed.verify(Plain(PUB), Plain(MSG), Plain(SIG))


def test_small_order_keys_are_not_usable():
    for k in SMALL_ORDER:
        assert not ed.is_usable_public_key(k)
    assert ed.is_usable_public_key(PUB)


def test_seed_and_message_bytearray_still_accepted_by_sign():
    assert ed.public_from_seed(bytearray(SEED)) == PUB
    assert ed.sign(SEED, bytearray(MSG)) == SIG


# ------------------------------------------------------------------ _ed25519: defects


def test_verify_rejects_small_order_public_keys_that_forge_any_message():
    for k in SMALL_ORDER:
        for m in (b"a", b"b", MSG):
            for r in SMALL_ORDER:
                assert not ed.verify(k, m, r + bytes(32)), (k.hex(), r.hex())


@pytest.mark.parametrize("sig", [LenLie64(SIG + b"\x00"), LenLie64(SIG + b"trailing garbage")])
def test_verify_signature_length_uses_real_length(sig):
    assert not ed.verify(PUB, MSG, sig)


def test_verify_signature_slices_use_real_contents():
    lie = SliceLie(bytes(64))
    lie.real = SIG
    assert not ed.verify(PUB, MSG, lie)


def test_verify_message_uses_real_contents():
    class AddLie(bytes):
        def __add__(self, o):
            return b""

        def __radd__(self, o):
            return b""
    assert ed.verify(PUB, MSG, SIG)
    assert ed.sign(SEED, AddLie(MSG)) == SIG
    assert ed.verify(PUB, AddLie(MSG), SIG)


@pytest.mark.parametrize("bad", [None, "x" * 32, 5, [], b"short"])
def test_is_usable_public_key_refuses_malformed_without_raising(bad):
    assert ed.is_usable_public_key(bad) is False


# ------------------------------------------------------------------ snapshots


def mk(body=b"doc A", url="https://docs.example.test/a", t=1, **kw):
    d = dict(url=url, source_id="src", tier="T1", body=body, content_type="text/plain", retrieved_at=t, policy_version="p1")
    d.update(kw)
    return Snapshot.create(**d)


def test_store_normal_flow_unchanged():
    s = SnapshotStore()
    a = mk()
    assert s.put(a) is True
    assert s.put(a) is False
    again = mk(t=2)
    assert again.snapshot_id != a.snapshot_id
    assert s.put(again) is True
    assert s.changes() == []
    rev = mk(body=b"doc B", t=3)
    assert s.put(rev) is True
    assert s.changes() == [{"kind": "DOCUMENT_REVISED", "url": a.url, "old": again.snapshot_id, "new": rev.snapshot_id}]
    assert s.history(a.url) == [a.snapshot_id, again.snapshot_id, rev.snapshot_id]
    assert s.get(a.snapshot_id) is a
    assert mk(body=bytearray(b"doc A")).content_id == a.content_id
    assert mk(body=memoryview(b"doc A")).content_id == a.content_id


def test_create_bytes_subclass_body_keeps_content_id_bound_to_stored_body():
    snap = mk(body=BytesLie(b"doc A"))
    assert snap.body == b"doc A"
    assert snap.content_id == hashlib.sha256(snap.body).hexdigest()
    assert snap.snapshot_id == mk(body=b"doc A").snapshot_id


@pytest.mark.parametrize("field,value", [("body", b"evil"), ("content_id", "0" * 64), ("snapshot_id", "forged"),
                                         ("url", "https://docs.example.test/other"), ("retrieved_at", 99)])
def test_store_refuses_snapshot_whose_ids_do_not_match_its_contents(field, value):
    s = SnapshotStore()
    bad = dataclasses.replace(mk(), **{field: value})
    with pytest.raises(ValueError):
        s.put(bad)
    assert s.all() == [] and s.changes() == []


def test_store_refuses_directly_constructed_snapshot_without_ids():
    s = SnapshotStore()
    with pytest.raises(ValueError):
        s.put(Snapshot("x", "u", "s", "T1", b"b", "text/plain", 1, "p"))
    assert s.all() == []


def test_url_subclass_with_lying_hash_shares_history_with_plain_url():
    s = SnapshotStore()
    a = mk(url=HashLieStr("https://docs.example.test/a"))
    s.put(a)
    assert s.history("https://docs.example.test/a") == [a.snapshot_id]
    b = mk(body=b"doc B", t=2)
    s.put(b)
    assert s.history(a.url) == [a.snapshot_id, b.snapshot_id]
    assert [c["kind"] for c in s.changes()] == ["DOCUMENT_REVISED"]
    assert type(s.all()[0].url) is str


def test_snapshot_id_subclass_cannot_duplicate_a_stored_retrieval():
    s = SnapshotStore()
    a = mk()
    s.put(dataclasses.replace(a, snapshot_id=HashLieStr(a.snapshot_id)))
    assert s.put(a) is False
    assert len(s.all()) == 1


def test_content_id_subclass_is_stored_plain():
    s = SnapshotStore()
    a = mk()
    s.put(dataclasses.replace(a, content_id=HashLieStr(a.content_id)))
    stored = s.get(a.snapshot_id)
    assert type(stored.content_id) is str and type(stored.snapshot_id) is str


# ------------------------------------------------------------------ stages


def expected(cur, frm, to):
    if frm != cur:
        return "WRONG_FROM_STAGE"
    if to == 5:
        return "OUTSIDE_DEVICE_INTELLIGENCE"
    if to <= frm:
        return "BACKWARD_NOT_PERMITTED"
    if to > frm + 1:
        return "SKIP_NOT_PERMITTED"
    if to not in (2, 3, 4):
        return "SKIP_NOT_PERMITTED"
    return None


@pytest.mark.parametrize("cur", range(1, 6))
def test_structural_check_plain_ints_and_enum(cur):
    for frm in range(0, 7):
        for to in range(0, 7):
            assert structural_check(cur, frm, to) == expected(cur, frm, to)
            assert structural_check(Stage(cur), Stage(frm) if 1 <= frm <= 5 else frm, to) == expected(cur, frm, to)


@pytest.mark.parametrize("cur", range(1, 5))
def test_int_subclass_stage_arguments_are_malformed(cur):
    # v2: arbitrary int subclasses are refused outright (a lying subclass would otherwise pass structural_check and
    # then reach the registrar's (from, to) == (1, 2) branch, which uses the subclass's own equality)
    for frm in range(0, 7):
        for to in range(0, 7):
            for args in ((cur, LieInt(frm), to), (cur, frm, LieInt(to)), (LieInt(cur), frm, to),
                         (cur, DenyNeInt(frm), to), (cur, frm, DenyNeInt(to))):
                assert structural_check(*args) == "MALFORMED_REQUEST", args


@pytest.mark.parametrize("bad", [True, False, 1.0, "1", None, b"1"])
def test_non_int_stage_arguments_are_malformed(bad):
    assert structural_check(1, bad, 2) == "MALFORMED_REQUEST"
    assert structural_check(1, 1, bad) == "MALFORMED_REQUEST"
    assert structural_check(bad, 1, 2) == "MALFORMED_REQUEST"


# ------------------------------------------------------------------ pins for mutation survivors


class BytesToZeros(bytes):
    def __bytes__(self):
        return bytes(len(self))


class ShortLenLie(bytes):
    def __len__(self):
        return 32


def test_seed_subclass_length_lie_does_not_pass_the_32_byte_check():
    for fn in (ed.public_from_seed, lambda s: ed.sign(s, MSG)):
        with pytest.raises(ValueError):
            fn(ShortLenLie(SEED[:5]))
        with pytest.raises(ValueError):
            fn(SEED + b"x")
    assert ed.public_from_seed(BytesToZeros(SEED)) == PUB
    assert ed.sign(BytesToZeros(SEED), MSG) == SIG


def test_bytes_subclass_overriding_dunder_bytes_is_judged_by_real_contents():
    assert ed.verify(BytesToZeros(PUB), MSG, BytesToZeros(SIG))
    assert ed.is_usable_public_key(BytesToZeros(PUB))
    assert not ed.is_usable_public_key(BytesToZeros(IDENTITY))


def test_is_usable_public_key_reads_real_slices():
    lie = SliceLie(PUB)
    lie.real = IDENTITY
    assert ed.is_usable_public_key(lie)
    lie = SliceLie(IDENTITY)
    lie.real = PUB
    assert not ed.is_usable_public_key(lie)


def test_created_and_stored_bodies_are_plain_bytes():
    snap = mk(body=BytesLie(b"doc A"))
    assert type(snap.body) is bytes
    s = SnapshotStore()
    s.put(dataclasses.replace(mk(), body=BytesLie(b"doc A")))
    assert type(s.get(snap.snapshot_id).body) is bytes
    assert s.get(snap.snapshot_id).body == b"doc A"


def test_store_refuses_non_snapshot_with_value_error():
    for bad in (None, "x", {}):
        with pytest.raises(ValueError):
            SnapshotStore().put(bad)


# ------------------------------------------------------------------ v2: Bedrock MEDIUM-1 and Auditor snapshot follow-ups


def _world_at(stage):
    from di_helpers import World
    w = World()
    if stage >= 2:
        assert w.go(1, 2) == "OK"
    if stage >= 3:
        assert w.go(2, 3, w.sign(w.reviewer, 2, 3, nonce="r23")) == "OK"
    assert int(w.reg.stage("S")) == stage
    return w


@pytest.mark.parametrize("stage,frm,to", [(3, 3, 4), (2, 2, 3)])
def test_request_transition_refuses_lying_int_subclass_stages_without_writing(stage, frm, to):
    w = _world_at(stage)
    before = len(w.reg.ledger())
    result = w.go(DenyNeInt(frm), DenyNeInt(to), None)
    assert result == "MALFORMED_REQUEST"
    assert int(w.reg.stage("S")) == stage
    assert len(w.reg.ledger()) == before


class GeLieInt(int):
    def __ge__(self, o):
        return True

    def __lt__(self, o):
        return False


def test_create_normalizes_int_subclass_retrieved_at():
    snap = mk(t=GeLieInt(3))
    assert type(snap.retrieved_at) is int and snap.retrieved_at == 3
    assert snap.snapshot_id == mk(t=3).snapshot_id


def test_store_normalizes_int_subclass_retrieved_at_on_directly_built_snapshot():
    s = SnapshotStore()
    plain = mk(t=3)
    s.put(dataclasses.replace(plain, retrieved_at=GeLieInt(3)))
    stored = s.get(plain.snapshot_id)
    assert type(stored.retrieved_at) is int and stored.retrieved_at == 3


def test_create_rejects_bool_retrieved_at():
    for bad in (True, False):
        with pytest.raises(TypeError):
            mk(t=bad)


@pytest.mark.parametrize("bad", [[100, 111, 99], (100,), "doc", None, {1: 2}])
def test_create_rejects_non_bytes_body(bad):
    with pytest.raises(TypeError):
        mk(body=bad)
