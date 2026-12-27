"""The registrar: sole writer of passports and of stage transitions (proposal sections 3, 7; DI-0-SPEC 1 to 3).

It holds public keys only.  A subject's stage is derived from the registrar's own hash-chained ledger and nothing else; the quarantine
area, where the researcher and extractor deliver their output, is never read as a decision.
"""
from __future__ import annotations

import copy
from typing import Any

from . import passport as pp
from .approvals import KeyRegistry, check_signature, check_statement
from .canonical import digest
from .stages import REQUIRED_ROLE, Stage, structural_check


class QuarantineArea:
    """One-way drop box for untrusted output (snapshots, claims, anything).  Append-only; nothing in it is ever a decision."""

    def __init__(self) -> None:
        self._items: list[Any] = []

    def write(self, obj: Any) -> None:
        self._items.append(copy.deepcopy(obj))

    def items(self) -> list[Any]:
        return copy.deepcopy(self._items)


class Registrar:
    def __init__(self, keys: KeyRegistry):
        self._keys = keys
        self._ledger: list[dict] = []
        self._passports: dict[str, list[dict]] = {}
        self._by_subject: dict[str, list[int]] = {}
        self._consumed: dict[str, dict] = {}             # nonce -> the approval that consumed it (and its subject)
        self._revoked: dict[str, set[str]] = {}          # nonce -> roles that revoked it before use
        self.quarantine = QuarantineArea()

    # ---------------------------------------------------------------- ledger
    def _append(self, kind: str, subject: str | None, **data: Any) -> dict:
        entry = {"seq": len(self._ledger), "kind": kind, "subject": subject, **copy.deepcopy(data),
                 "prev": self._ledger[-1]["hash"] if self._ledger else None}
        entry["hash"] = digest(entry)
        self._ledger.append(entry)
        if subject is not None:
            self._by_subject.setdefault(subject, []).append(entry["seq"])
        return entry

    def ledger(self) -> list[dict]:
        return copy.deepcopy(self._ledger)

    def verify_ledger(self) -> int | None:
        prev = None
        for i, e in enumerate(self._ledger):
            body = {k: v for k, v in e.items() if k != "hash"}
            if e.get("seq") != i or e.get("prev") != prev or e.get("hash") != digest(body):
                return i
            prev = e["hash"]
        return None

    # ---------------------------------------------------------------- passports
    def new_subject(self, subject_id: str, sections: dict) -> dict:
        if subject_id in self._passports:
            raise ValueError(f"subject {subject_id!r} already exists")
        v = pp.make_version(f"pp-{subject_id}", 1, None, sections)
        self._passports[subject_id] = [v]
        self._append("subject", subject_id, stage=int(Stage.DISCOVERED), passport_hash=v["content_hash"])
        return copy.deepcopy(v)

    def append_passport_version(self, subject_id: str, sections: dict, change_log: list[dict] | None = None,
                                state: str = "PROPOSED") -> dict:
        versions = self._passports[subject_id]
        prev = versions[-1]
        v = pp.make_version(prev["passport_id"], prev["version"] + 1, prev["content_hash"], sections, state=state,
                            change_log=change_log or ())
        versions.append(v)
        self._append("passport_version", subject_id, version=v["version"], passport_hash=v["content_hash"])
        return copy.deepcopy(v)

    def passport_version(self, subject_id: str, version: int | None = None) -> dict:
        versions = self._passports[subject_id]
        if version is None:
            return copy.deepcopy(versions[-1])
        if isinstance(version, int) and not isinstance(version, bool) and version < 1:
            raise IndexError(f"passport versions are numbered from 1, not {version!r}")   # 0 returned the latest, -1 the previous
        if isinstance(version, bool):
            raise TypeError("a passport version is an integer numbered from 1, not a bool")
        if isinstance(version, int):
            version = int.__index__(version)             # an int subclass may override __lt__; compare and index the plain value
            if version < 1:
                raise IndexError(f"passport versions are numbered from 1, not {version!r}")
        return copy.deepcopy(versions[version - 1])

    def passports(self, subject_id: str) -> list[dict]:
        return copy.deepcopy(self._passports[subject_id])

    # ---------------------------------------------------------------- derived state
    def _entries(self, subject_id: str) -> list[dict]:
        return [self._ledger[i] for i in self._by_subject.get(subject_id, [])]

    def stage(self, subject_id: str) -> Stage:
        current = None
        for e in self._entries(subject_id):
            if e["kind"] == "subject":
                current = e["stage"]
            elif e["kind"] == "transition":
                current = e["to"]
        if current is None:
            raise KeyError(subject_id)
        return Stage(current)

    def flags(self, subject_id: str) -> set[str]:
        out = set()
        for e in self._entries(subject_id):
            if e["kind"] == "flag":
                out.add(e["flag"])
        return out

    # ---------------------------------------------------------------- transitions
    def _binding(self, subject_id: str) -> dict:
        cur = self._passports[subject_id][-1]
        # the hash of what the registrar holds now, recomputed: an in-place edit cannot keep an approval valid
        return {"subject_id": subject_id, "passport_id": cur["passport_id"], "passport_version": cur["version"],
                "passport_hash": pp.content_hash(cur)}

    def request_transition(self, subject_id: str, from_stage: int, to_stage: int, approval: Any, scope: list, now: int) -> str:
        if not isinstance(subject_id, str) or subject_id not in self._passports:
            return "UNKNOWN_SUBJECT"
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in (from_stage, to_stage)) or \
                not isinstance(scope, (list, tuple)) or not (isinstance(now, int) and not isinstance(now, bool)):
            return "MALFORMED_REQUEST"                    # review fix R5: a float stage passed the checks and burned the nonce
        bad = structural_check(int(self.stage(subject_id)), from_stage, to_stage)
        if bad:
            return bad
        if (from_stage, to_stage) == (1, 2):
            self._append("transition", subject_id, frm=1, to=2, approval=None, now=now)
            return "OK"
        if approval is None:
            return "DECISION_REQUIRED"
        nonce = approval.get("nonce") if isinstance(approval, dict) else None
        result = check_statement(approval, self._keys, decision="approve", required_role=REQUIRED_ROLE[(from_stage, to_stage)],
                                 transition=(from_stage, to_stage), binding=self._binding(subject_id), scope=list(scope), now=now,
                                 revoked_by_roles=self._revoked.get(nonce, set()) if isinstance(nonce, str) else set(),
                                 consumed=isinstance(nonce, str) and nonce in self._consumed)
        if result != "OK":
            return result
        if not isinstance(nonce, str) or nonce == "":
            return "NONCE_REUSED"
        self._append("transition", subject_id, frm=from_stage, to=to_stage, approval=approval, now=now)
        self._consumed[nonce] = {"subject": subject_id, "role": approval["role"]}
        return "OK"

    # ---------------------------------------------------------------- revocation (DI-0-SPEC 3.4)
    def record_revocation(self, revocation: Any, now: int) -> str:
        if not (isinstance(now, int) and not isinstance(now, bool)):
            return "MALFORMED_REQUEST"                    # re-review N1: a failed append must not leave state half-changed
        bad = check_signature(revocation, self._keys)
        if bad:
            return bad
        role = revocation.get("role")
        if role != self._keys.role_of(revocation["key_id"]):
            return "WRONG_ROLE"
        nonce = revocation.get("target_nonce")
        if revocation.get("decision") != "revoke" or not isinstance(nonce, str) or nonce == "":
            return "TRANSITION_MISMATCH"
        used = self._consumed.get(nonce)
        if used is None:
            if role in self._revoked.get(nonce, set()):
                return "ALREADY_REVOKED"                  # re-review: a replayed pre-use revocation appends nothing
            self._append("revocation", None, target_nonce=nonce, role=role, key_id=revocation["key_id"], now=now)
            self._revoked.setdefault(nonce, set()).add(role)
            return "OK"
        if role not in (used["role"], "owner"):
            return "WRONG_ROLE"
        if used.get("revoked"):
            return "ALREADY_REVOKED"                      # review fix R10: a replayed revocation adds nothing
        subject = used["subject"]
        self._append("revocation", subject, target_nonce=nonce, role=role, key_id=revocation["key_id"], now=now, after_use=True)
        used["revoked"] = True
        self._append("flag", subject, flag="APPROVAL_REVOKED", target_nonce=nonce)
        cur = self._passports[subject][-1]
        self.append_passport_version(subject, cur["sections"],
                                     [{"kind": "APPROVAL_REVOKED", "target_nonce": nonce, "revoked_by_role": role, "at": now}],
                                     state=cur["state"])
        return "OK"

    # ---------------------------------------------------------------- succession (DI-0-SPEC A3)
    def record_succession(self, old_subject: str, new_subject: str, statement: Any, now: int) -> str:
        if not (isinstance(old_subject, str) and isinstance(new_subject, str)) or \
                old_subject not in self._passports or new_subject not in self._passports:
            return "UNKNOWN_SUBJECT"
        if not (isinstance(now, int) and not isinstance(now, bool)):
            return "MALFORMED_REQUEST"
        if int(self.stage(old_subject)) != int(Stage.ENROLLED):
            return "WRONG_FROM_STAGE"
        nonce = statement.get("nonce") if isinstance(statement, dict) else None
        result = check_statement(statement, self._keys, decision="succeed", required_role="owner", transition=(4, 4),
                                 binding=self._binding(old_subject), scope=[new_subject], now=now,
                                 revoked_by_roles=self._revoked.get(nonce, set()) if isinstance(nonce, str) else set(),
                                 consumed=isinstance(nonce, str) and nonce in self._consumed)
        if result != "OK":
            return result
        if not isinstance(nonce, str) or nonce == "":
            return "NONCE_REUSED"
        self._append("succession", old_subject, successor=new_subject, approval=statement, now=now)
        self._consumed[nonce] = {"subject": old_subject, "role": "owner"}
        self._append("flag", old_subject, flag="SUCCEEDED", successor=new_subject)
        cur = self._passports[old_subject][-1]
        self.append_passport_version(old_subject, cur["sections"], [{"kind": "SUCCEEDED", "successor": new_subject, "at": now}],
                                     state=cur["state"])
        return "OK"
