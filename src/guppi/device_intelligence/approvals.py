"""Simulated authenticated approvals (proposal section 3.1; DI-0-SPEC section 3).

An approval is a statement signed by the approver **outside** the registrar.  The registrar holds only public keys, so it can verify an
approval but never produce one.  Keys are Ed25519 test keys from fixed seeds (``_ed25519``); this is a simulation of authentication, not
authentication: real key custody, the signing device and the owner's understanding are out of DI-0's reach (DI-10 is open).
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
from typing import Any

from . import _ed25519
from .canonical import canonical_bytes

ROLES = ("reviewer", "owner")
SKEW_S = 300


class KeyPair:
    """A simulated approver key.  Lives with the approver (in DI-0: the test), never with the registrar."""

    __slots__ = ("_seed", "public", "key_id")

    def __init__(self, seed: bytes):
        if not isinstance(seed, bytes) or len(seed) != 32:
            raise ValueError("a simulated key seed is 32 bytes")
        self._seed = seed
        self.public = _ed25519.public_from_seed(seed)
        self.key_id = key_id_of(self.public)

    @classmethod
    def from_seed(cls, seed: bytes) -> "KeyPair":
        return cls(seed)

    def sign(self, msg: bytes) -> bytes:
        return _ed25519.sign(self._seed, msg)

    def __repr__(self) -> str:
        return f"KeyPair(key_id={self.key_id})"


def key_id_of(public: bytes) -> str:
    return hashlib.sha256(public).hexdigest()[:16]


@functools.lru_cache(maxsize=8192)
def _verify_cached(public: bytes, msg: bytes, signature: bytes) -> bool:
    return _ed25519.verify(public, msg, signature)


def verify(public: bytes, msg: bytes, signature: bytes) -> bool:
    """Ed25519 verification.  A pure function of its inputs, so results are memoized (the pure-Python curve arithmetic is slow)."""
    if not (isinstance(public, bytes) and isinstance(msg, bytes) and isinstance(signature, bytes)):
        return False
    return _verify_cached(public, msg, signature)


def signing_bytes(statement: dict) -> bytes:
    return canonical_bytes({k: v for k, v in statement.items() if k != "signature"})


def _q(x: Any) -> str:
    return json.dumps(x, ensure_ascii=True)


def render_display(s: dict) -> str:
    """One line, every free-text value JSON-quoted (review fix R8: a scope of ["c1, c2"] no longer reads like ["c1", "c2"], and a
    subject id cannot inject a second line)."""
    verb = "confirms succession of" if s.get("decision") == "succeed" else "approves"
    return (f"{str(s.get('role', '')).upper()} {verb} {_q(s.get('subject_id'))} passport v{_q(s.get('passport_version'))} "
            f"({str(s.get('passport_hash', ''))[:12]}) from stage {_q(s.get('from_stage'))} to {_q(s.get('to_stage'))}; "
            f"scope: {_q(s.get('scope'))}; expires {_q(s.get('expires_at'))}")


def _signed(fields: dict, kp: KeyPair) -> dict:
    out = dict(fields)
    out.pop("signature", None)
    out["signature"] = kp.sign(signing_bytes(out)).hex()
    return out


def sign_statement(fields: dict, kp: KeyPair) -> dict:
    """What the approver's own device does: fill in the display text from the bound fields, then sign everything."""
    out = {k: v for k, v in fields.items() if k not in ("signature", "display_text")}
    out["display_text"] = render_display(out)
    return _signed(out, kp)


def sign_registry_change(kp: KeyPair, action: str, target_public: bytes, role: str | None) -> dict:
    return _signed({"v": 1, "alg": "ed25519", "key_id": kp.key_id, "decision": "registry_change", "action": action,
                    "target_public": target_public.hex(), "target_role": role}, kp)


def sign_revocation(kp: KeyPair, role: str, target_nonce: str, issued_at: int) -> dict:
    return _signed({"v": 1, "alg": "ed25519", "key_id": kp.key_id, "role": role, "decision": "revoke",
                    "target_nonce": target_nonce, "issued_at": issued_at}, kp)


def _is_int(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


class KeyRegistry:
    """Approver public keys and their roles.  Changes need a ceremony record or a statement signed by an unrevoked owner key."""

    def __init__(self) -> None:
        self._keys: dict[str, dict] = {}
        self.history: list[dict] = []

    # -- queries
    def role_of(self, key_id: str) -> str | None:
        k = self._keys.get(key_id)
        return k["role"] if k else None

    def public_of(self, key_id: str) -> bytes | None:
        k = self._keys.get(key_id)
        return k["public"] if k else None

    def is_revoked(self, key_id: str) -> bool:
        k = self._keys.get(key_id)
        return bool(k and k["revoked"])

    # -- authorization of a change
    @staticmethod
    def _is_ceremony(auth: Any) -> bool:
        return (isinstance(auth, dict) and "signature" not in auth and isinstance(auth.get("witness"), str) and auth["witness"].strip() != ""
                and isinstance(auth.get("statement"), str) and auth["statement"].strip() != "")

    def _owner_signed(self, auth: Any, action: str, target_public: bytes, role: str | None) -> bool:
        if not isinstance(auth, dict) or not isinstance(auth.get("signature"), str) or auth.get("alg") != "ed25519":
            return False
        signer = self._keys.get(auth.get("key_id"))
        if signer is None or signer["revoked"] or signer["role"] != "owner":
            return False
        try:
            sig = bytes.fromhex(auth["signature"])
            ok = verify(signer["public"], signing_bytes(auth), sig)
        except (ValueError, TypeError, RecursionError):   # nested too deeply (or cyclic) to have a canonical form: not signed
            return False
        return (ok and auth.get("v") == 1 and auth.get("decision") == "registry_change" and auth.get("action") == action
                and auth.get("target_public") == target_public.hex() and auth.get("target_role") == role)

    def add_key(self, public: bytes, role: str, authorization: Any) -> str:
        """Review fix R1: a ceremony record is accepted **only for the first key** (bootstrap).  Every later change needs a statement
        signed by an unrevoked owner key.  (DI-0-SPEC 3.1 allowed a ceremony at any time; tightened, recorded in DI-0-RESULTS.md.)"""
        if not isinstance(public, bytes) or len(public) != 32 or role not in ROLES or not _ed25519.is_usable_public_key(public):
            return "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
        ceremony = self._is_ceremony(authorization)
        if ceremony and (self._keys or role != "owner"):   # re-review: a reviewer bootstrap would lock the owner out
            return "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
        if not ceremony and not self._owner_signed(authorization, "add", public, role):
            return "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
        kid = key_id_of(public)
        if kid in self._keys:
            return "KEY_ALREADY_REGISTERED"
        self._keys[kid] = {"public": public, "role": role, "revoked": False}
        self.history.append({"change": "add", "key_id": kid, "role": role, "authorization": copy.deepcopy(authorization)})
        return "OK"

    def revoke_key(self, key_id: str, authorization: Any) -> str:
        """Only a statement signed by an unrevoked owner key revokes a key (review fix R1: no ceremony path)."""
        k = self._keys.get(key_id)
        if k is None:
            return "UNKNOWN_KEY"
        if not self._owner_signed(authorization, "revoke", k["public"], None):
            return "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
        k["revoked"] = True
        self.history.append({"change": "revoke", "key_id": key_id, "authorization": copy.deepcopy(authorization)})
        return "OK"


def check_signature(stmt: Any, keys: KeyRegistry) -> str | None:
    """Steps 1 to 5 of DI-0-SPEC 3.3 (shared by approvals and revocations)."""
    if not isinstance(stmt, dict) or not isinstance(stmt.get("signature"), str) or stmt["signature"] == "":
        return "SIGNATURE_MISSING"
    if stmt.get("alg") != "ed25519" or stmt.get("v") != 1:
        return "UNSUPPORTED_ALGORITHM"
    kid = stmt.get("key_id")
    public = keys.public_of(kid) if isinstance(kid, str) else None
    if public is None:
        return "UNKNOWN_KEY"
    try:
        ok = verify(public, signing_bytes(stmt), bytes.fromhex(stmt["signature"]))
    except (ValueError, TypeError, RecursionError):       # nested too deeply (or cyclic) to have a canonical form: cannot verify
        ok = False
    if not ok:
        return "SIGNATURE_INVALID"
    if keys.is_revoked(kid):
        return "KEY_REVOKED"
    return None


def check_statement(stmt: Any, keys: KeyRegistry, *, decision: str, required_role: str, transition: tuple[int, int], binding: dict,
                    scope: list, now: int, revoked_by_roles: set[str], consumed: bool) -> str:
    """The full verification order of DI-0-SPEC 3.3.  Returns ``OK`` or the first failing reason; it changes nothing."""
    bad = check_signature(stmt, keys)
    if bad:
        return bad
    role = stmt.get("role")
    if role != keys.role_of(stmt["key_id"]) or role != required_role:
        return "WRONG_ROLE"
    if stmt.get("display_text") != render_display(stmt):
        return "DISPLAY_MISMATCH"
    if stmt.get("decision") != decision or (stmt.get("from_stage"), stmt.get("to_stage")) != tuple(transition):
        return "TRANSITION_MISMATCH"
    for k in ("subject_id", "passport_id", "passport_version", "passport_hash"):
        if stmt.get(k) != binding[k] or (k == "passport_version" and not _is_int(stmt.get(k))):
            return "BINDING_MISMATCH"
    if stmt.get("scope") != list(scope):
        return "SCOPE_MISMATCH"
    issued, expires = stmt.get("issued_at"), stmt.get("expires_at")
    if not (_is_int(issued) and _is_int(expires)):
        return "EXPIRED"
    if now < issued - SKEW_S:
        return "NOT_YET_VALID"
    if now >= expires:
        return "EXPIRED"
    if role in revoked_by_roles or "owner" in revoked_by_roles:
        return "APPROVAL_REVOKED"
    if consumed:
        return "NONCE_REUSED"
    return "OK"
