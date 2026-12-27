"""Device Passports: append-only, versioned, content-addressed (proposal section 4; DI-0-SPEC 2)."""
from __future__ import annotations

import copy
import html
from typing import Any, Iterable

from .canonical import digest


def content_hash(version: dict) -> str:
    return digest({k: v for k, v in version.items() if k != "content_hash"})


def make_version(passport_id: str, version: int, prev_hash: str | None, sections: dict, *, state: str = "PROPOSED",
                 change_log: Iterable[dict] = ()) -> dict:
    v = {"passport_id": passport_id, "version": version, "prev_hash": prev_hash, "state": state,
         "sections": copy.deepcopy(sections), "change_log": [dict(c) for c in change_log]}
    v["content_hash"] = content_hash(v)
    return v


def _hash_matches(stored, expected) -> bool:
    """Whether a stored hash (or link) equals the expected one, compared on the characters themselves: a str subclass overriding
    ``__eq__`` cannot make a wrong hash verify, and one overriding ``__ne__`` cannot make a right hash fail.  Version 1 links to
    ``None``, which only ``None`` matches."""
    if expected is None:
        return stored is None
    return isinstance(stored, str) and str.__eq__(stored, expected)


def verify_passport_chain(versions: list[dict]) -> int | None:
    """The first version number whose content hash or link to its predecessor does not verify, or ``None``."""
    try:
        entries = list(versions)                      # a non-iterable chain has no verifiable version 1
    except TypeError:
        return 1
    prev = None
    for i, v in enumerate(entries, start=1):
        number = v.get("version", i) if isinstance(v, dict) else i
        failed = number if isinstance(number, int) else i
        if not isinstance(v, dict) or not (isinstance(v.get("version"), int) and int.__eq__(v.get("version"), i)):
            return failed
        try:
            hashed = content_hash(v)
        except (TypeError, ValueError, RecursionError):   # not canonical JSON (float, non-string key, cycle, ...): cannot verify
            return failed
        if not _hash_matches(v.get("content_hash"), hashed) or not _hash_matches(v.get("prev_hash"), prev):
            return failed
        prev = v["content_hash"]
    return None


def _render(x: Any, depth: int = 0) -> str:
    pad = "  " * depth
    if isinstance(x, dict):
        return "".join(f"{pad}<div><b>{html.escape(str(k))}</b>:\n{_render(v, depth + 1)}</div>\n" for k, v in sorted(x.items()))
    if isinstance(x, (list, tuple)):
        return "".join(f"{pad}<li>\n{_render(v, depth + 1)}</li>\n" for v in x)
    return f"{pad}{html.escape(str(x), quote=True)}\n"


def render_for_review(version: dict) -> str:
    """What a reviewer sees: every value HTML-escaped, nothing active (DI-0-SPEC A5, test plan PI-6)."""
    return "<section class=\"passport\">\n" + _render(version) + "</section>\n"


# ---------------------------------------------------------------- composing passport sections from evidence (proposal section 4)
REDACTION_NOTICE = ("This passport holds no credential and no household activity data. Secret-shaped free text is redacted; content "
                    "hashes and snapshot ids are digests, not secrets. Every capability is a proposal with no authority; nothing reads "
                    "a passport to act.")


def _redact(v: Any) -> Any:
    from .textscan import is_secret_shaped, redact_secrets
    return redact_secrets(v) if isinstance(v, str) and is_secret_shaped(v) else v


def _redact_id(v: Any) -> Any:
    """Identifiers keep their identity (re-review N2: real HA device ids are 32-hex and collapsed under full redaction); only an id
    carrying a keyword-shaped secret (``password:``, ``token=``, ``bearer``, a key block) is replaced, by a stable digest."""
    from .canonical import sha256_hex
    from .textscan import has_keyword_secret
    if isinstance(v, str) and has_keyword_secret(v):
        return "[REDACTED-ID:" + sha256_hex(v.encode())[:12] + "]"
    return v


def compose(records: list[dict], reconciliation, claims: list[dict], *, snapshots: Iterable = (), unavailable_urls: Iterable[str] = (),
            previous: dict | None = None, policy: dict | None = None, questions: Iterable[str] = ()) -> dict:
    """Passport sections from evidence (DI-0-SPEC sections 4, 8 to 10).  ``previous`` is the previous version's sections, used to
    judge firmware changes; its absence means no change has been observed."""
    from . import capabilities as caps
    from .identity import KEY_NAMES, root_of

    by_id = {r["record_id"]: r for r in reconciliation.records}
    identity = []
    for r in reconciliation.records:
        for k in KEY_NAMES:
            if k in r["keys"]:
                identity.append({"record_id": _redact_id(r["record_id"]), "channel": r["channel"],
                                 "config_entry": _redact_id(r.get("config_entry")), "root": root_of(r, by_id), "key": k,
                                 "value": _redact(r["keys"][k])})
    identity.sort(key=lambda x: (x["record_id"], x["key"]))
    links = sorted(({"records": sorted(_redact_id(x) for x in p), "status": s} for p, s in reconciliation.pairs.items()),
                   key=lambda x: x["records"])
    observed = {"sw_version": sorted({_redact(str(r["sw_version"])) for r in reconciliation.records if r.get("sw_version")}),
                "hw_version": sorted({_redact(str(r["hw_version"])) for r in reconciliation.records if r.get("hw_version")})}
    old_fw = None
    if previous is not None:
        prev_fw = previous.get("observed", {}).get("sw_version", [])
        old_fw = prev_fw[0] if len(prev_fw) == 1 else None
    new_fw = observed["sw_version"][0] if len(observed["sw_version"]) == 1 else None
    unavailable = set(unavailable_urls)
    # one document per (url, source, content): re-retrievals of identical bytes collapse to the latest retrieval (review F5);
    # identical bytes from *different* sources stay separate (PR #15 review P3)
    snapshots = list(snapshots)
    latest: dict[tuple, Any] = {}
    for s in snapshots:
        k = (s.url, s.source_id, s.tier, s.content_id)
        if k not in latest or s.retrieved_at >= latest[k].retrieved_at:
            latest[k] = s
    snaps = {s.snapshot_id: s for s in latest.values()}
    keep = {(s.content_id, s.source_id, s.tier, s.url): s.snapshot_id for s in snaps.values()}
    unique: dict[str, dict] = {}
    for c in claims:                                  # re-check G3/G4: per URL, and a claim with no matching retrieval is kept
        sid = keep.get((c.get("content_id"), c["source_id"], c["tier"], c.get("source_url")))
        if c["claim_id"] not in unique:
            unique[c["claim_id"]] = dict(c, snapshot_id=sid) if sid is not None else dict(c)
    claims = list(unique.values())
    app_by_snapshot: dict[str, list[dict]] = {}
    for c in claims:
        app_by_snapshot.setdefault(c["snapshot_id"], []).append(c)
    from .extract import applicability
    out_claims = []
    for c in sorted(claims, key=lambda c: c["claim_id"]):
        app = applicability(app_by_snapshot[c["snapshot_id"]])
        status = "CURRENT" if previous is None else caps.claim_status_after_firmware_change(app, old_fw, new_fw)
        s = snaps.get(c["snapshot_id"])
        flags = ["SOURCE_UNAVAILABLE"] if s is not None and s.url in unavailable else []
        out_claims.append({**{k: (_redact(c[k]) if k in ("value", "span") else c.get(k))
                              for k in ("claim_id", "kind", "value", "span", "snapshot_id", "content_id", "source_id", "tier",
                                        "extractor_id")},
                           "applicability": app, "status": status, "flags": flags})
    capabilities: dict[str, dict] = {}
    names = sorted({c["value"] for c in out_claims if c["kind"] in ("capability", "not_supported")} | set(questions))
    for name in names:
        related = [c for c in out_claims if c["kind"] in ("capability", "not_supported") and c["value"] == name]
        current = [c for c in related if c["status"] == "CURRENT"]
        evidence = caps.capability_status([{"capability": name, "supports": c["kind"] == "capability", "tier": c["tier"],
                                            "source_id": c["source_id"]} for c in current], policy)
        withdrawn = bool(related) and not current
        capabilities[name] = {"evidence_status": evidence, "status": "WITHDRAWN_PENDING_REVIEW" if withdrawn else "PROPOSED",
                              "claim_ids": sorted(c["claim_id"] for c in related)}
    unknowns = sorted(n for n, v in capabilities.items() if v["evidence_status"] == "UNKNOWN" and not v["claim_ids"])
    conflicts = sorted(({"capability": n, "claim_ids": v["claim_ids"]} for n, v in capabilities.items()
                        if v["evidence_status"] == "CONFLICTED"), key=lambda x: x["capability"])
    documents = sorted(({"snapshot_id": s.snapshot_id, "content_id": s.content_id, "url": s.url, "source_id": s.source_id,
                         "tier": s.tier, "retrieved_at": s.retrieved_at,
                         "flags": ["SOURCE_UNAVAILABLE"] if s.url in unavailable else []} for s in snaps.values()),
                       key=lambda d: (d["url"], d["snapshot_id"]))
    record_flags = {_redact_id(k): sorted(v) for k, v in sorted(reconciliation.flags.items())}
    # review C4: what reconciliation did not look at travels with the passport
    admission = {"skipped": dict(getattr(reconciliation, "skipped", {}) or {}),
                 "skipped_by_source": {_redact_id(k): v for k, v in sorted((getattr(reconciliation, "skipped_by_source", {}) or {}).items())},
                 "overshared": list(getattr(reconciliation, "overshared", []) or []),
                 "input_rejected": dict(sorted((getattr(reconciliation, "input_rejected", {}) or {}).items()))}
    # final narrow review R6: the passport says plainly when it was built from incomplete input
    admission["complete"] = not admission["skipped"] and not admission["input_rejected"]
    return {"identity": identity, "links": links, "record_flags": record_flags, "admission": admission, "observed": observed, "claims": out_claims,
            "capabilities": capabilities, "unknowns": unknowns, "conflicts": conflicts, "documents": documents,
            "redaction_notice": REDACTION_NOTICE}


def change_log(previous: dict | None, current: dict, document_changes: Iterable[dict] = ()) -> list[dict]:
    """What differs from the previous version's sections, computed, never authored (proposal section 4)."""
    if previous is None:
        return [{"kind": "CREATED"}]
    out: list[dict] = []
    if previous["observed"]["sw_version"] != current["observed"]["sw_version"]:
        out.append({"kind": "FIRMWARE_CHANGED", "old": previous["observed"]["sw_version"], "new": current["observed"]["sw_version"]})
    old_links = {tuple(x["records"]): x["status"] for x in previous["links"]}
    new_links = {tuple(x["records"]): x["status"] for x in current["links"]}
    for k in sorted(set(old_links) | set(new_links)):
        if k not in new_links:
            out.append({"kind": "LINK_REMOVED", "records": list(k), "was": old_links[k]})
        elif k not in old_links:
            out.append({"kind": "LINK_ADDED", "records": list(k), "status": new_links[k]})
        elif old_links[k] != new_links[k]:
            out.append({"kind": "LINK_CHANGED", "records": list(k), "was": old_links[k], "now": new_links[k]})
    old_claims = {c["claim_id"]: c for c in previous["claims"]}
    for c in current["claims"]:
        o = old_claims.get(c["claim_id"])
        if o is not None and (o["status"], o["flags"]) != (c["status"], c["flags"]):
            out.append({"kind": "CLAIM_STATUS_CHANGED", "claim_id": c["claim_id"], "was": o["status"], "now": c["status"],
                        "flags": c["flags"]})
    for name, v in current["capabilities"].items():
        o = previous["capabilities"].get(name)
        if o is not None and (o["status"], o["evidence_status"]) != (v["status"], v["evidence_status"]):
            out.append({"kind": "CAPABILITY_STATUS_CHANGED", "capability": name, "was": [o["status"], o["evidence_status"]],
                        "now": [v["status"], v["evidence_status"]]})
    out.extend(dict(d) for d in document_changes)
    return out
