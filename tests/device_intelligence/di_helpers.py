"""Shared helpers for the DI-0 tests: simulated keys from fixed seeds, a registrar with an owner and a reviewer, and statement signing."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from guppi.device_intelligence import approvals
from guppi.device_intelligence.registrar import Registrar

FIXTURES = Path(__file__).parent / "fixtures"
CEREMONY = {"witness": "test-run", "statement": "simulated key ceremony (DI-0 test keys only)"}


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text())


def keypair(label: str) -> approvals.KeyPair:
    return approvals.KeyPair.from_seed(hashlib.sha256(b"di0-test-key:" + label.encode()).digest())


class World:
    """A registrar whose key registry holds OWNER (by ceremony) and REVIEWER (added by OWNER), and one subject S at stage 1."""

    def __init__(self, subject: str = "S"):
        self.owner = keypair("owner")
        self.reviewer = keypair("reviewer")
        self.keys = approvals.KeyRegistry()
        assert self.keys.add_key(self.owner.public, "owner", CEREMONY) == "OK"
        assert self.keys.add_key(self.reviewer.public, "reviewer",
                                 approvals.sign_registry_change(self.owner, "add", self.reviewer.public, "reviewer")) == "OK"
        self.reg = Registrar(self.keys)
        self.subject = subject
        self.reg.new_subject(subject, {"note": "test subject"})

    def sign(self, kp: approvals.KeyPair, frm: int, to: int, *, role: str | None = None, subject: str | None = None,
             scope=("c1",), nonce: str = "n1", issued_at: int = 0, expires_at: int = 3600, version: int | None = None) -> dict:
        subject = subject or self.subject
        pv = self.reg.passport_version(subject, version)
        fields = {"v": 1, "alg": "ed25519", "key_id": kp.key_id, "role": role or self.keys.role_of(kp.key_id) or "owner",
                  "decision": "approve", "subject_id": subject, "passport_id": pv["passport_id"], "passport_version": pv["version"],
                  "passport_hash": pv["content_hash"], "from_stage": frm, "to_stage": to, "scope": sorted(scope), "nonce": nonce,
                  "issued_at": issued_at, "expires_at": expires_at}
        return approvals.sign_statement(fields, kp)

    def go(self, frm: int, to: int, approval=None, scope=("c1",), now: int = 10, subject: str | None = None) -> str:
        return self.reg.request_transition(subject or self.subject, frm, to, approval, sorted(scope), now)

    def to_stage_3(self) -> None:
        assert self.go(1, 2) == "OK"
        assert self.go(2, 3, self.sign(self.reviewer, 2, 3, nonce="to3")) == "OK"
