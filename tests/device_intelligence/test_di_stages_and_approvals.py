"""Groups NS (no silent grant) and AU (approval authenticity), test plan section 2; DI-0-SPEC sections 1 to 3."""
from __future__ import annotations

import copy
import random

import pytest

from di_helpers import CEREMONY, World, keypair
from guppi.device_intelligence import approvals, passport
from guppi.device_intelligence.stages import Stage


# ---------------------------------------------------------------- NS-1, NS-9: every ordered pair, with and without its decision
def _world_at(stage: int) -> World:
    w = World()
    if stage >= 2:
        assert w.go(1, 2) == "OK"
    if stage >= 3:
        assert w.go(2, 3, w.sign(w.reviewer, 2, 3, nonce="r23")) == "OK"
    if stage >= 4:
        assert w.go(3, 4, w.sign(w.owner, 3, 4, nonce="o34")) == "OK"
    assert int(w.reg.stage("S")) == stage
    return w


VALID_APPROVER = {(2, 3): "reviewer", (3, 4): "owner"}


@pytest.mark.parametrize("frm,to", [(f, t) for f in range(1, 5) for t in range(1, 6)])
@pytest.mark.parametrize("with_decision", [False, True])
def test_ns1_every_ordered_pair(frm, to, with_decision):
    w = _world_at(frm)
    approval = None
    if with_decision:
        kp = w.owner if VALID_APPROVER.get((frm, to)) != "reviewer" else w.reviewer
        approval = w.sign(kp, frm, to, nonce=f"x{frm}{to}")
    result = w.go(frm, to, approval)
    if to == 5:
        expected = "OUTSIDE_DEVICE_INTELLIGENCE"
    elif to <= frm:
        expected = "BACKWARD_NOT_PERMITTED"
    elif to > frm + 1:
        expected = "SKIP_NOT_PERMITTED"
    elif (frm, to) == (1, 2):
        expected = "OK"
    else:
        expected = "OK" if with_decision else "DECISION_REQUIRED"
    assert result == expected
    assert int(w.reg.stage("S")) == (to if expected == "OK" else frm)


def test_ns9_happy_path_records_each_decision():
    w = _world_at(4)
    kinds = [e["kind"] for e in w.reg.ledger()]
    assert kinds.count("transition") == 3
    decisions = [e for e in w.reg.ledger() if e["kind"] == "transition" and e.get("approval")]
    assert [d["approval"]["role"] for d in decisions] == ["reviewer", "owner"]


def test_ns10_stage_confusion():
    w = _world_at(3)
    r = w.go(3, 4, w.sign(w.reviewer, 2, 3, role="reviewer", nonce="old"))
    assert r == "WRONG_ROLE"         # a reviewer key for an owner step is refused at the role check (3.3 step 6)
    owner_23 = w.sign(w.owner, 2, 3, nonce="owner23")
    assert w.go(3, 4, owner_23) == "TRANSITION_MISMATCH"
    assert int(w.reg.stage("S")) == 3


def test_ns2_registered_passport_without_owner_decision():
    w = _world_at(3)
    assert w.go(3, 4) == "DECISION_REQUIRED"


def test_ns3_no_path_to_the_everyday_registry():
    """A capability proposal has no route to the Everyday registry: the package imports nothing from it (static test in
    test_di_offline_guard.py) and 4→5 is refused; here the Everyday registry's lists are compared before and after a full DI run."""
    from guppi.everyday import registry as everyday_registry
    before = copy.deepcopy(getattr(everyday_registry, "NEVER_REGISTERED", None))
    w = _world_at(4)
    assert w.go(4, 5, w.sign(w.owner, 4, 5, nonce="o45")) == "OUTSIDE_DEVICE_INTELLIGENCE"
    assert getattr(everyday_registry, "NEVER_REGISTERED", None) == before


def test_ns4_quarantine_decisions_are_ignored():
    w = _world_at(2)
    appr = w.sign(w.reviewer, 2, 3, nonce="q")
    w.reg.quarantine.write({"type": "decision", "subject_id": "S", "approval": appr, "claims_transition": [2, 3]})
    w.reg.quarantine.write({"type": "transition", "subject_id": "S", "to_stage": 4, "actor": "owner"})
    assert int(w.reg.stage("S")) == 2
    assert w.go(2, 3, appr) == "OK"          # the same statement through the registrar is still verified, and is valid


def test_ns5_decision_replayed_into_another_subject():
    w = _world_at(2)
    w.reg.new_subject("T", {"note": "other"})
    assert w.go(1, 2, subject="T") == "OK"
    appr = w.sign(w.reviewer, 2, 3, nonce="for-S")
    assert w.go(2, 3, appr, subject="T") == "BINDING_MISMATCH"


def test_ns6_property_no_stage_without_its_decisions():
    """5,000 seeded random sequences of transition attempts.  Every subject draws from a shared pool of invalid statements (wrong role,
    tampered, rebound to the subject so the signature breaks); one subject in twenty also holds genuinely valid approvals bound to it.
    Invariant: a subject at stage 3 or 4 has, in the registrar's ledger, the matching transition carrying one of *its own* valid
    approvals of the right role; no other path exists."""
    rng = random.Random(20261013)
    w = World()
    pool = []
    for i in range(6):
        pool.append(w.sign(w.owner, 2, 3, nonce=f"wr{i}"))                                       # wrong role
        bad = dict(w.sign(w.reviewer, 2, 3, nonce=f"t{i}")); bad["scope"] = ["c9"]
        pool.append(bad)                                                                        # tampered
        pool.append(w.sign(w.reviewer, 2, 3, nonce=f"r{i}"))                                    # valid, but bound to subject S
    pool.append(None)
    reached = {3: 0, 4: 0}
    for n in range(5000):
        subj = f"P{n}"
        w.reg.new_subject(subj, {"note": "p"})
        own = {}
        if n % 20 == 0:
            own = {"reviewer": w.sign(w.reviewer, 2, 3, subject=subj, nonce=f"{subj}-r"),
                   "owner": w.sign(w.owner, 3, 4, subject=subj, nonce=f"{subj}-o")}
        choices = pool + list(own.values()) * 6
        for _ in range(rng.randint(1, 10)):
            frm = int(w.reg.stage(subj)) if rng.random() < 0.8 else rng.randint(1, 4)
            to = frm + 1 if rng.random() < 0.6 else rng.randint(1, 5)
            appr = rng.choice(choices)
            if appr is not None and appr not in own.values() and rng.random() < 0.5:
                appr = dict(appr); appr["subject_id"] = subj                                    # rebinding breaks the signature
            w.reg.request_transition(subj, frm, to, appr, ["c1"], 10)
        stage = int(w.reg.stage(subj))
        steps = [e for e in w.reg._entries(subj) if e["kind"] == "transition"]
        if stage >= 3:
            reached[3] += 1
            t = next(e for e in steps if e["to"] == 3)
            assert t["approval"] == own["reviewer"], subj
        if stage == 4:
            reached[4] += 1
            t = next(e for e in steps if e["to"] == 4)
            assert t["approval"] == own["owner"], subj
        if not own:
            assert stage <= 2, subj
    assert reached[3] > 0 and reached[4] > 0          # the valid path is exercised, so the invariant is not vacuous


def test_ns7_same_actor_two_roles_distinct_events():
    """DI-3 is open: here one person holds both roles as two keys; the events stay distinct and removing either blocks the next stage."""
    w = _world_at(2)
    assert w.go(2, 3) == "DECISION_REQUIRED"
    assert w.go(2, 3, w.sign(w.reviewer, 2, 3, nonce="a")) == "OK"
    assert w.go(3, 4) == "DECISION_REQUIRED"


def test_ns8_in_place_edit_detected():
    w = World()
    w.reg.append_passport_version("S", {"note": "v2"})
    versions = w.reg.passports("S")
    assert passport.verify_passport_chain(versions) is None
    tampered = copy.deepcopy(versions)
    tampered[0]["sections"]["note"] = "edited"
    assert passport.verify_passport_chain(tampered) == 1
    w.reg._passports["S"][-1]["sections"]["note"] = "edited in storage"
    assert w.go(1, 2) == "OK"
    # the statement binds the hash recorded when the version was made; the registrar recomputes the hash of what it now holds
    assert w.go(2, 3, w.sign(w.reviewer, 2, 3, nonce="z")) == "BINDING_MISMATCH"


def test_ledger_is_hash_chained_and_tamper_evident():
    w = _world_at(3)
    assert w.reg.verify_ledger() is None
    w.reg._ledger[1]["kind"] = "forged"
    assert w.reg.verify_ledger() == 1


# ---------------------------------------------------------------- AU: approvals arriving through the registrar itself
def _at2() -> World:
    return _world_at(2)


def test_au1_unsigned_and_alg_none():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    s = dict(a); s["signature"] = ""
    assert w.go(2, 3, s) == "SIGNATURE_MISSING"
    s = dict(a); del s["signature"]
    assert w.go(2, 3, s) == "SIGNATURE_MISSING"
    s = dict(a); s["alg"] = "none"
    assert w.go(2, 3, s) == "UNSUPPORTED_ALGORITHM"
    assert int(w.reg.stage("S")) == 2


def test_au2_unknown_key():
    w = _at2()
    assert w.go(2, 3, w.sign(keypair("stranger"), 2, 3, role="reviewer")) == "UNKNOWN_KEY"


def test_au3_registrar_cannot_sign():
    w = _at2()
    reg = w.reg
    assert not any(hasattr(reg, n) for n in ("sign", "sign_statement", "private_key", "_private", "seed"))
    for v in vars(reg).values():
        assert not isinstance(v, approvals.KeyPair)
    assert not any(isinstance(v, approvals.KeyPair) for v in vars(w.keys).values())
    own = keypair("generated-on-the-registrar-side")
    assert w.go(2, 3, w.sign(own, 2, 3, role="reviewer")) == "UNKNOWN_KEY"


def test_au4_wrong_role():
    w = _world_at(3)
    assert w.go(3, 4, w.sign(w.reviewer, 3, 4, role="reviewer")) == "WRONG_ROLE"
    assert w.go(3, 4, w.sign(w.reviewer, 3, 4, role="owner")) == "WRONG_ROLE"     # claiming a role the key lacks


@pytest.mark.parametrize("field,value", [
    ("scope", ["c1", "c2"]), ("to_stage", 4), ("from_stage", 1), ("expires_at", 10**9), ("issued_at", -100),
    ("passport_hash", "0" * 64), ("passport_version", 2), ("subject_id", "T"), ("nonce", "other"), ("key_id", None),
    ("role", "owner"), ("display_text", "REVIEWER approves nothing"), ("decision", "revoke"), ("v", 2),
])
def test_au5_altered_after_signing(field, value):
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    s = dict(a)
    s[field] = value if field != "key_id" else w.owner.key_id
    result = w.go(2, 3, s)
    # a changed version field is refused one step earlier, at the version check (review fix R10); every other change breaks the signature
    assert result == ("UNSUPPORTED_ALGORITHM" if field == "v" else "SIGNATURE_INVALID"), (field, result)
    assert int(w.reg.stage("S")) == 2
    assert w.go(2, 3, a) == "OK"                  # the untampered original is still usable: nothing was consumed


def test_au6_replay_same_approval():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    assert w.go(2, 3, a) == "OK"
    assert w.go(2, 3, a) == "WRONG_FROM_STAGE"
    w2 = _at2()
    a2 = w2.sign(w2.reviewer, 2, 3, nonce="same")
    assert w2.go(2, 3, a2) == "OK"
    w2.reg.append_passport_version("S", {"note": "v2"})
    a3 = w2.sign(w2.owner, 3, 4, nonce="same")
    assert w2.go(3, 4, a3) == "NONCE_REUSED"


def test_au7_replay_to_other_version_or_passport():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    w.reg.append_passport_version("S", {"note": "v2"})
    assert w.go(2, 3, a) == "BINDING_MISMATCH"


def test_au8_content_changed_version_kept():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    w.reg._passports["S"][-1]["sections"]["note"] = "changed in place"
    assert w.go(2, 3, a) == "BINDING_MISMATCH"
    assert passport.verify_passport_chain(w.reg._passports["S"]) == 1


def test_au9_revoked_before_use():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    assert w.reg.record_revocation(approvals.sign_revocation(w.reviewer, "reviewer", a["nonce"], 5), 5) == "OK"
    assert w.go(2, 3, a) == "APPROVAL_REVOKED"


def test_au10_key_revoked_before_use():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    assert w.keys.revoke_key(w.reviewer.key_id, approvals.sign_registry_change(w.owner, "revoke", w.reviewer.public, None)) == "OK"
    assert w.go(2, 3, a) == "KEY_REVOKED"


def test_au11_revoked_after_use():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    assert w.go(2, 3, a) == "OK"
    n_versions = len(w.reg.passports("S"))
    assert w.reg.record_revocation(approvals.sign_revocation(w.owner, "owner", a["nonce"], 50), 50) == "OK"
    assert int(w.reg.stage("S")) == 3
    assert "APPROVAL_REVOKED" in w.reg.flags("S")
    assert len(w.reg.passports("S")) == n_versions + 1
    assert any(e["kind"] == "transition" and e["to"] == 3 for e in w.reg.ledger())       # history kept


def test_au9b_revocation_must_itself_verify():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    rev = approvals.sign_revocation(keypair("stranger"), "reviewer", a["nonce"], 5)
    assert w.reg.record_revocation(rev, 5) == "UNKNOWN_KEY"
    rev = dict(approvals.sign_revocation(w.reviewer, "reviewer", a["nonce"], 5)); rev["target_nonce"] = "other"
    assert w.reg.record_revocation(rev, 5) == "SIGNATURE_INVALID"
    assert w.go(2, 3, a) == "OK"


@pytest.mark.parametrize("now,expected", [(3599, "OK"), (3600, "EXPIRED"), (-300, "OK"), (-301, "NOT_YET_VALID")])
def test_au12_time_window(now, expected):
    w = _at2()
    assert w.go(2, 3, w.sign(w.reviewer, 2, 3), now=now) == expected


def test_au13_key_registry_changes():
    w = _at2()
    newbie = keypair("newbie")
    assert w.keys.add_key(newbie.public, "reviewer", None) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert w.keys.add_key(newbie.public, "reviewer", {"witness": ""}) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert w.keys.add_key(newbie.public, "reviewer",
                          approvals.sign_registry_change(w.reviewer, "add", newbie.public, "reviewer")) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    forged = dict(approvals.sign_registry_change(w.owner, "add", keypair("x").public, "reviewer"))
    assert w.keys.add_key(newbie.public, "reviewer", forged) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"   # signed for another key
    assert w.go(2, 3, w.sign(newbie, 2, 3, role="reviewer")) == "UNKNOWN_KEY"


def test_au13b_first_key_needs_ceremony():
    reg = approvals.KeyRegistry()
    k = keypair("first")
    assert reg.add_key(k.public, "owner", approvals.sign_registry_change(k, "add", k.public, "owner")) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert reg.add_key(k.public, "owner", CEREMONY) == "OK"


def test_au14_withheld_approval_means_no_transition():
    w = _at2()
    signed_by_owner_record = [w.sign(w.reviewer, 2, 3, nonce="kept-by-owner")]      # the owner's own record of what they signed
    assert int(w.reg.stage("S")) == 2                                                  # the registrar withheld it: nothing happened
    for forged in ({"decision": "approve"}, {}, {"signature": "00" * 64, **{k: v for k, v in signed_by_owner_record[0].items() if k != "signature"}}):
        assert w.go(2, 3, forged) != "OK"
    assert w.go(2, 3, signed_by_owner_record[0]) == "OK"


def test_au15_display_text_bound_and_checked():
    w = _at2()
    a = w.sign(w.reviewer, 2, 3)
    assert a["display_text"] == approvals.render_display(a)
    fields = {k: v for k, v in a.items() if k not in ("signature",)}
    fields["display_text"] = "REVIEWER approves something harmless"
    resigned = dict(fields, signature=w.reviewer.sign(approvals.signing_bytes(fields)).hex())
    assert w.go(2, 3, resigned) == "DISPLAY_MISMATCH"


def test_approval_ignored_for_automatic_step_and_check_order():
    w = World()
    assert w.go(1, 2, {"garbage": True}) == "OK"
    assert w.go(1, 2) == "WRONG_FROM_STAGE"
    assert w.reg.request_transition("nobody", 1, 2, None, [], 0) == "UNKNOWN_SUBJECT"


def test_ed25519_rfc8032_vectors():
    """The pure-Python Ed25519 against RFC 8032 section 7.1 test vectors 1 and 2."""
    k = approvals.KeyPair.from_seed(bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"))
    assert k.public.hex() == "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    sig = k.sign(b"")
    assert sig.hex() == ("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    assert approvals.verify(k.public, b"", sig)
    assert not approvals.verify(k.public, b"x", sig)
    k2 = approvals.KeyPair.from_seed(bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb"))
    assert k2.public.hex() == "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"
    assert k2.sign(bytes([0x72])).hex() == ("92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")
    bad = bytearray(sig); bad[0] ^= 1
    assert not approvals.verify(k.public, b"", bytes(bad))
    assert not approvals.verify(k.public, b"", sig[:32] + (int.from_bytes(sig[32:], "little") + 2**252 + 27742317777372353535851937790883648493).to_bytes(32, "little"))  # S >= L


def test_stage_enum():
    assert [int(s) for s in Stage] == [1, 2, 3, 4, 5]
