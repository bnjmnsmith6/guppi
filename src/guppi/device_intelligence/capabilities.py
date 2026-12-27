"""Capability proposal status and firmware applicability (proposal sections 5.3, 5.4; DI-0-SPEC sections 9, 10)."""
from __future__ import annotations

import re

TIER_RANK = {"T1": 1, "T2": 2, "T3": 3, "T4": 4, "T5": 5}
_VERSION = re.compile(r"^[0-9]+(\.[0-9]+)*$")


def capability_status(claims: list[dict], policy: dict | None = None) -> str:
    policy = policy if isinstance(policy, dict) else {}   # a malformed policy grants nothing (as no policy)
    if not isinstance(claims, (list, tuple)):
        try:
            claims = list(claims)                        # any other iterable of claims is read in order
        except TypeError:                                # not a collection of claims: no evidence
            return "UNKNOWN"
    claims = [c for c in claims if isinstance(c, dict)]  # a claim that is not an object is not evidence
    usable = [c for c in claims if isinstance(c.get("tier"), str) and TIER_RANK.get(c.get("tier")) in (1, 2, 3, 4)]
    support = [c for c in usable if c.get("supports") is True]
    negative = [c for c in usable if c.get("supports") is False]
    if support and negative:
        return "CONFLICTED"
    if support:
        cap = str(support[0].get("capability", ""))
        tiers = {c["tier"] for c in support}
        if cap.startswith("OBSERVE"):
            if tiers & {"T1", "T2"} or ("T3" in tiers and policy.get("t3_supports_observe") is True):
                return "REGISTRABLE"
        elif cap.startswith("CONTROL"):
            for a in support:
                if a["tier"] != "T1":
                    continue
                if any(b is not a and b.get("source_id") != a.get("source_id") and TIER_RANK[b["tier"]] <= 3 for b in support):
                    return "REGISTRABLE"
        return "LEAD_ONLY"
    if negative:
        return "DOCUMENTED_NOT_SUPPORTED"
    return "UNKNOWN"


def parse_version(v: str) -> tuple[int, ...] | None:
    if not isinstance(v, str) or not _VERSION.match(v.strip()):
        return None
    try:
        return tuple(int(x) for x in v.strip().split("."))
    except ValueError:                                   # more digits than int() converts: incomparable
        return None


def covers(applicability: str, version: str) -> bool:
    ver = parse_version(version)
    if ver is None or not isinstance(applicability, str) or applicability in ("unstated", "conflicting"):
        return False
    a = applicability.strip()
    if a.endswith("+"):
        lo = parse_version(a[:-1])
        return lo is not None and ver >= lo
    if "-" in a:
        lo_s, _, hi_s = a.partition("-")
        lo, hi = parse_version(lo_s), parse_version(hi_s)
        return lo is not None and hi is not None and lo <= ver <= hi
    exact = parse_version(a)
    return exact is not None and ver == exact


def claim_status_after_firmware_change(applicability: str, old: str | None, new: str | None) -> str:
    if old == new:
        return "CURRENT"
    return "CURRENT" if covers(applicability, new) else "STALE_FOR_FIRMWARE"
