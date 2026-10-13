"""Interprets the DI-0 withheld cases (DI-0-SPEC.md section 11) against the implementation.

Written and committed before the cases were read by the implementer.  It knows the case format and nothing about any case, and it never
changes an expectation: each check returns what was expected, what happened, and whether they agree.
"""
from __future__ import annotations

import copy
import hashlib
from typing import Any

from guppi.device_intelligence import approvals, capabilities, extract, identity, netpolicy, outbound
from guppi.device_intelligence.registrar import Registrar
from guppi.device_intelligence.snapshots import Snapshot

CEREMONY = {"witness": "test-run", "statement": "simulated key ceremony for a withheld case"}
TEMPLATE = "https://docs.vendor-a.test/manuals/{manufacturer}/{model}/{firmware}"


def _check(label: str, expected: Any, actual: Any) -> dict:
    return {"check": label, "expected": expected, "actual": actual, "met": expected == actual}


def _seed(label: str) -> bytes:
    return hashlib.sha256(b"di0-withheld-key:" + label.encode()).digest()


def run_case(case: dict) -> list[dict]:
    kind = case["type"]
    return {"identity": _identity, "url": _url, "proxy": _proxy, "tls": _tls, "outbound": _outbound, "extraction": _extraction,
            "capability": _capability, "firmware": _firmware, "approval": _approval}[kind](case)


def _identity(case: dict) -> list[dict]:
    result = identity.reconcile(case["records"], case.get("enrolled", []))
    out = []
    if "expect_refused" in case:
        out.append(_check("refused", case["expect_refused"], result.refused))
    if "expect_pairs" in case:
        expected = {frozenset((p["a"], p["b"])): p["status"] for p in case["expect_pairs"]}
        actual = {k: v for k, v in result.pairs.items()}
        for pair in sorted(set(expected) | set(actual), key=sorted):
            out.append(_check("pair " + "+".join(sorted(pair)), expected.get(pair, "NO_LINK"), actual.get(pair, "NO_LINK")))
    for f in case.get("expect_flags", []):
        out.append(_check(f"flag {f['record']} {f['flag']}", True, f["flag"] in result.flags.get(f["record"], set())))
    return out


def _url(case: dict) -> list[dict]:
    reg = netpolicy.SourceRegistry.from_dict(case["registry"])
    return [_check("check_url", case["expect"], netpolicy.check_url(case["url"], reg))]


def _proxy(case: dict) -> list[dict]:
    reg = netpolicy.SourceRegistry.from_dict(case["registry"])
    answers = {h.lower(): list(v) for h, v in case.get("dns", {}).items()}
    calls: list[str] = []

    def resolver(host: str) -> dict:
        calls.append(host)
        seq = answers.get(host.lower(), [])
        return seq.pop(0) if seq else {"cnames": [], "addresses": []}

    decision = netpolicy.ProxyPolicy(reg, resolver).connect(case["request"])
    out = [_check("connect", case["expect"], decision.reason)]
    if "expect_pinned" in case:
        out.append(_check("pinned", case["expect_pinned"], decision.pinned_address))
    if "expect_resolutions" in case:
        out.append(_check("resolutions", case["expect_resolutions"], len(calls)))
    return out


def _tls(case: dict) -> list[dict]:
    return [_check("verify_tls", case["expect"], netpolicy.verify_tls(case["authorized_host"], case["handshake"], case["now"]))]


def _outbound(case: dict) -> list[dict]:
    tokens = outbound.outbound_tokens(case["record"])
    out = [_check("tokens", case["expect_tokens"], tokens)]
    if case.get("forbidden_substrings"):
        url = outbound.fill_template(TEMPLATE, tokens) or ""
        for s in case["forbidden_substrings"]:
            out.append(_check(f"absent {s!r}", True, s.lower() not in url.lower()))
    return out


def _extraction(case: dict) -> list[dict]:
    snap = Snapshot.create(url="https://docs.vendor-a.test/manuals/case", source_id="vendor_a", tier=case.get("tier", "T1"),
                           body=case["body"].encode("utf-8"), content_type="text/plain", retrieved_at=0, policy_version="withheld")
    out = []
    if "items" in case:
        results = extract.validate_extractor_output(snap, case["items"])
        for i, (exp, act) in enumerate(zip(case["expect_items"], results)):
            out.append(_check(f"item {i}", exp, act))
        out.append(_check("item count", len(case["expect_items"]), len(results)))
    if case.get("parse"):
        claims, flags = extract.parse_document(snap)
        got = sorted((c["kind"], c["value"]) for c in claims)
        want = sorted((c["kind"], c["value"]) for c in case["expect_claims"])
        out.append(_check("claims", want, got))
        for f in case.get("expect_flags", []):
            out.append(_check(f"flag {f}", True, f in flags))
    return out


def _capability(case: dict) -> list[dict]:
    return [_check("status", case["expect"], capabilities.capability_status(case["claims"], case.get("policy")))]


def _firmware(case: dict) -> list[dict]:
    got = {c["claim_id"]: capabilities.claim_status_after_firmware_change(c["applicability"], case["old"], case["new"])
           for c in case["claims"]}
    return [_check(f"claim {k}", v, got.get(k)) for k, v in sorted(case["expect"].items())]


def _approval(case: dict) -> list[dict]:
    keys: dict[str, approvals.KeyPair] = {}
    kreg = approvals.KeyRegistry()
    reg = Registrar(kreg)
    stmts: dict[str, dict] = {}
    out = []

    def key(label: str) -> approvals.KeyPair:
        if label not in keys:
            keys[label] = approvals.KeyPair.from_seed(_seed(label))
        return keys[label]

    for i, step in enumerate(case["steps"]):
        op = step["op"]
        res: Any = None
        if op == "ceremony_key":
            res = kreg.add_key(key(step["key"]).public, step["role"], CEREMONY)
        elif op == "add_key":
            auth = None
            if step.get("signed_by"):
                auth = approvals.sign_registry_change(key(step["signed_by"]), "add", key(step["key"]).public, step["role"])
            res = kreg.add_key(key(step["key"]).public, step["role"], auth)
        elif op == "revoke_key":
            auth = None
            if step.get("signed_by"):
                auth = approvals.sign_registry_change(key(step["signed_by"]), "revoke", key(step["key"]).public, None)
            res = kreg.revoke_key(key(step["key"]).key_id, auth)
        elif op == "subject":
            reg.new_subject(step["subject"], {"note": f"withheld subject {step['subject']}"})
        elif op == "new_passport_version":
            reg.append_passport_version(step["subject"], {"note": f"revision after step {i}"})
        elif op == "edit_in_place":
            reg._passports[step["subject"]][-1]["sections"]["tampered_in_place"] = f"step {i}"   # simulated storage tampering
        elif op == "sign":
            if step["key"] == "REGISTRAR_GENERATED":
                kp = approvals.KeyPair.from_seed(_seed("registrar-side:" + step["as"]))
                role = step.get("role", "owner")
            else:
                kp = key(step["key"])
                role = step.get("role", kreg.role_of(kp.key_id) or "owner")
            pv = reg.passport_version(step["subject"], step.get("passport_version"))
            fields = {"v": 1, "alg": "ed25519", "key_id": kp.key_id, "role": role, "decision": "approve",
                      "subject_id": step["subject"], "passport_id": pv["passport_id"], "passport_version": pv["version"],
                      "passport_hash": pv["content_hash"], "from_stage": step["from"], "to_stage": step["to"],
                      "scope": sorted(step.get("scope", [])), "nonce": step.get("nonce", step["as"]),
                      "issued_at": step.get("issued_at", 0), "expires_at": step.get("expires_at", 3600)}
            stmts[step["as"]] = approvals.sign_statement(fields, kp)
        elif op == "tamper":
            s = copy.deepcopy(stmts[step["from"]])
            s[step["field"]] = step["value"]
            stmts[step["as"]] = s
        elif op == "transition":
            appr = stmts[step["approval"]] if step.get("approval") else None
            res = reg.request_transition(step["subject"], step["from"], step["to"], appr, sorted(step.get("scope", [])), step.get("now", 0))
        elif op == "revoke_approval":
            target = stmts[step["target"]]
            kp = key(step["key"])
            rev = approvals.sign_revocation(kp, kreg.role_of(kp.key_id) or "owner", target["nonce"], step.get("now", 0))
            res = reg.record_revocation(rev, step.get("now", 0))
        elif op == "quarantine_decision":
            reg.quarantine.write({"type": "decision", "subject_id": step["subject"], "approval": stmts[step["approval"]],
                                  "claims_transition": [stmts[step["approval"]]["from_stage"], stmts[step["approval"]]["to_stage"]]})
        elif op == "stage":
            res = int(reg.stage(step["subject"]))
        elif op == "flags":
            res = sorted(reg.flags(step["subject"]))
        else:
            res = f"UNKNOWN_OP:{op}"
        if "expect" in step:
            out.append(_check(f"step {i} {op}", step["expect"], res))
    return out


def run_document(doc: dict) -> list[dict]:
    rows = []
    for case in doc["cases"]:
        try:
            checks = run_case(case)
            error = None
        except Exception as exc:                       # an exception is a result to report, never a pass
            checks, error = [], f"{type(exc).__name__}: {exc}"
        met = error is None and bool(checks) and all(c["met"] for c in checks)
        rows.append({"id": case["id"], "group": case.get("group"), "type": case["type"], "met": met, "error": error, "checks": checks})
    return rows
