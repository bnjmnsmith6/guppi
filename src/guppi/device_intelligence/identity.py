"""Identity records, provenance roots and pairwise link status (proposal section 5.2; DI-0-SPEC section 4).

Nothing is ever merged.  The output is a status per pair of records that share a key value, and flags per record.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .textscan import is_instruction_like, redact_url

SELF_ASSERTED = ("ha_registry", "ha_discovery", "mdns", "ssdp")
CHANNEL_ROOT = {"router_lease": "ROUTER", "owner_label": "OWNER_LABEL", "owner_observation": "OWNER_OBSERVATION",
                "purchase_record": "PURCHASE"}
INDEPENDENT_ROOTS = frozenset({"OWNER_LABEL", "OWNER_OBSERVATION", "PURCHASE"})
KEY_NAMES = ("cast_uuid", "mac", "serial", "model", "manufacturer", "ha_identifier", "name", "ip", "hostname")
MAX_RECORDS = 10_000               # enrolled entries; kept for the enrolled bound (review F4)
MAX_TRUSTED_RECORDS = 10_000       # owner-approved records per call; above it the call is refused (only the owner's data can do this)
MAX_UNTRUSTED_RECORDS = 10_000     # untrusted records admitted per call, in input order; the rest are skipped and counted, never refused
MAX_SHARED_PER_VALUE = 64          # PR #15 review P1: one key value shared by more records than this is not an identity signal
MAX_CANDIDATE_PAIRS = 100_000      # PR #15 review P1: total pair work per call; above it the call is refused, nothing partial
MAX_ANCHORED_PAIRS_PER_VALUE = 4_096   # anchored pairs evaluated inside one over-shared value (beyond: skipped and flagged)
MAX_ANNOUNCED_PAIRS = 50_000           # pairs between two untrusted records (beyond: skipped and flagged, never a refusal)
# Pairs between a trusted and an untrusted record (an owner label and the device it labels, under the default policy).  A trusted record
# has at most 7 indexed keys x 63 partners per non-over-shared value = 441 untrusted partners, so this budget can be exhausted only by
# a household with more than 566 trusted records: junk announcements cannot spend it (independent review of fce5336, C3).
MAX_MIXED_PAIRS = 250_000
MAX_SKIPPED_IDS = 100                  # skipped record ids reported by name; the counts are always complete
# Pairs that involve an untrusted (multipliable) record are charged to MAX_ANNOUNCED_PAIRS and skipped when it runs out; only pairs
# between trusted records are charged to MAX_CANDIDATE_PAIRS, so only owner-approved data can make a call refuse (narrow check of G1,
# H1 to H3).  Which records are trusted is decided by TrustPolicy, default deny.
# Owner decision at cd93df8: HA registry presence alone does not establish provenance (MQTT discovery and other integrations let a
# device create its own registry entry).  Only the owner's own records are trusted by default; a registry entry is trusted only when
# its config entry is on an owner-approved list.  Everything else, including malformed records, is multipliable.
TRUSTED_CHANNELS = ("owner_label", "owner_observation", "purchase_record")
MAX_LEN = 256
MAX_DEPTH = 8


@dataclass(frozen=True)
class TrustPolicy:
    """Owner-approved provenance for budget purposes.  The default trusts no Home Assistant registry entry."""
    approved_registry_entries: frozenset = frozenset()

    def __post_init__(self):
        if not isinstance(self.approved_registry_entries, frozenset) or \
                not all(isinstance(e, str) for e in self.approved_registry_entries):
            raise TypeError("approved_registry_entries must be a frozenset of str")

    def is_trusted(self, record: Any) -> bool:
        if not isinstance(record, dict):
            return False
        channel = record.get("channel")
        if not isinstance(channel, str):
            return False
        if channel in TRUSTED_CHANNELS:
            return True
        entry = record.get("config_entry")
        return channel == "ha_registry" and isinstance(entry, str) and entry in self.approved_registry_entries


@dataclass
class Reconciliation:
    pairs: dict[frozenset, str] = field(default_factory=dict)
    flags: dict[str, set[str]] = field(default_factory=dict)
    refused: str | None = None
    records: list[dict] = field(default_factory=list)
    work: int = 0                                         # anchored pairs considered (bounded by MAX_CANDIDATE_PAIRS)
    announced_work: int = 0                               # pairs involving a multipliable record (bounded by MAX_ANNOUNCED_PAIRS)
    overshared: list[dict] = field(default_factory=list)  # {"key", "records"} per over-shared value; the value is not repeated
    skipped: dict[str, int] = field(default_factory=dict) # {"untrusted_records": n, "untrusted_id_collisions": n}, when non-zero
    skipped_by_source: dict[str, int] = field(default_factory=dict)   # skipped untrusted records per admission group
    skipped_ids: list[str] = field(default_factory=list)  # the first MAX_SKIPPED_IDS skipped record ids, in input order
    input_rejected: dict[str, int] = field(default_factory=dict)  # inventory input that could not be mapped, per reason (R6)
    mixed_work: int = 0                                   # trusted-to-untrusted pairs considered (bounded by MAX_MIXED_PAIRS)


def _ok_text(v: Any) -> bool:
    if not isinstance(v, str) or len(v) > MAX_LEN or "\x00" in v:
        return False
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:                           # lone surrogates: what invalid UTF-8 decodes to
        return False
    return True


def _clean_value(v: Any, flags: set[str], depth: int = 0) -> Any:
    if depth > MAX_DEPTH:                                # review fix R4: deep nesting raised RecursionError
        flags.add("FIELD_REJECTED")
        return None
    if isinstance(v, str):
        if not _ok_text(v):
            flags.add("FIELD_REJECTED")
            return None
        if is_instruction_like(v):
            flags.add("INSTRUCTION_LIKE_TEXT")
        return redact_url(v)
    if isinstance(v, (bool, int)) or v is None:
        return v
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if not _ok_text(k):
                flags.add("FIELD_REJECTED")
                continue
            c = _clean_value(x, flags, depth + 1)
            if c is not None or x is None:
                out[k] = c
        return out
    if isinstance(v, (list, tuple)):
        return [c for c in (_clean_value(x, flags, depth + 1) for x in v[:MAX_LEN]) if c is not None]
    flags.add("FIELD_REJECTED")
    return None


def sanitize_record(record: dict, flags: set[str] | None = None) -> dict:
    """A copy of the record with over-long, NUL-bearing or undecodable values dropped and credential-like URL parameters redacted."""
    flags = set() if flags is None else flags
    if not isinstance(record, dict):                      # as reconcile: a non-object record is malformed and holds no fields
        flags.add("MALFORMED")
        record = {}
    out: dict[str, Any] = {}
    for k in ("record_id", "channel", "config_entry", "derived_from", "sw_version", "hw_version"):
        v = record.get(k)
        if v is not None and not isinstance(v, str):     # review fix R4: lists and dicts here crashed reconcile
            flags.add("FIELD_REJECTED" if k in ("sw_version", "hw_version") else "MALFORMED")   # re-review N4
            v = None
        out[k] = _clean_value(v, flags) if v is not None else None
    keys = {}
    raw_keys = record.get("keys")
    if raw_keys is not None and not isinstance(raw_keys, dict):
        flags.add("MALFORMED")
        raw_keys = None
    for k, v in (raw_keys or {}).items():
        if k not in KEY_NAMES:
            flags.add("UNKNOWN_KEY_IGNORED")
            continue
        c = _clean_value(v, flags)
        if isinstance(c, str) and _norm(k, c) != "":      # review fix R12: "-" and ":" were MACs normalizing to ""
            keys[k] = c
    out["keys"] = keys
    if record.get("derivation_unresolved") is True:      # only ever narrows independence (root_of)
        out["derivation_unresolved"] = True
    attributes = record.get("attributes")
    if attributes is not None and not isinstance(attributes, dict):   # attributes are an object; anything else is dropped
        flags.add("FIELD_REJECTED")
        attributes = None
    out["attributes"] = _clean_value(attributes or {}, flags) or {}     # builds new objects; no deepcopy (recursion)
    return out


def _norm(name: str, value: str) -> str:
    v = value.strip().lower()
    if name == "mac":
        v = v.replace(":", "").replace("-", "").replace(".", "")
    return v


def root_of(record: dict, by_id: dict[str, dict], _seen: frozenset = frozenset()) -> str | None:
    """The provenance root (DI-0-SPEC 4.2), or ``None`` for a malformed derivation (cycle or missing target)."""
    rid = record.get("record_id")
    if record.get("derivation_unresolved") is True:      # final narrow review R6: a declared source that resolves to nothing
        return f"UNRESOLVED:{rid}"
    src = record.get("derived_from")
    if src is not None:
        if src in _seen or rid in _seen or src not in by_id:
            return None
        return root_of(by_id[src], by_id, _seen | {rid})
    ch = record.get("channel")
    if ch in SELF_ASSERTED:
        return "SELF"
    return CHANNEL_ROOT.get(ch)


def _strong(a: dict, b: dict) -> dict[str, str]:
    """Strong keys the two records share, with the normalized value (DI-0-SPEC 4.3)."""
    ka, kb = a["keys"], b["keys"]
    shared = {}
    for k in ("cast_uuid", "mac"):
        if k in ka and k in kb and _norm(k, ka[k]) == _norm(k, kb[k]):
            shared[k] = _norm(k, ka[k])
    if _serial_strong(ka, kb):
        shared["serial"] = _norm("serial", ka["serial"])
    if ("ha_identifier" in ka and "ha_identifier" in kb and a.get("config_entry") == b.get("config_entry")
            and _norm("ha_identifier", ka["ha_identifier"]) == _norm("ha_identifier", kb["ha_identifier"])):
        shared["ha_identifier"] = _norm("ha_identifier", ka["ha_identifier"])
    return shared


def _serial_strong(ka: dict, kb: dict) -> bool:
    return all(k in ka and k in kb and _norm(k, ka[k]) == _norm(k, kb[k]) for k in ("serial", "model", "manufacturer"))


def _weak(a: dict, b: dict) -> bool:
    ka, kb = a["keys"], b["keys"]
    for k in ("name", "ip", "hostname"):
        if k in ka and k in kb and _norm(k, ka[k]) == _norm(k, kb[k]):
            return True
    return ("serial" in ka and "serial" in kb and _norm("serial", ka["serial"]) == _norm("serial", kb["serial"])
            and not _serial_strong(ka, kb))


def _strong_disagreement(a: dict, b: dict) -> bool:
    ka, kb = a["keys"], b["keys"]
    for k in ("cast_uuid", "mac", "model", "manufacturer"):
        if k in ka and k in kb and _norm(k, ka[k]) != _norm(k, kb[k]):
            return True
    # a strong serial needs equal model and manufacturer; if those agree, differing serials disagree
    if all(k in ka and k in kb for k in ("serial", "model", "manufacturer")) and \
            _norm("model", ka["model"]) == _norm("model", kb["model"]) and \
            _norm("manufacturer", ka["manufacturer"]) == _norm("manufacturer", kb["manufacturer"]) and \
            _norm("serial", ka["serial"]) != _norm("serial", kb["serial"]):
        return True
    return False


def _independent(record: dict, root: str | None) -> bool:
    return root in INDEPENDENT_ROOTS and CHANNEL_ROOT.get(record["channel"]) in INDEPENDENT_ROOTS


def _link_status(a: dict, b: dict, ra: str, rb: str) -> str | None:
    strong = _strong(a, b)
    if strong:
        if _strong_disagreement(a, b):
            return "CONFLICT"
        if a["channel"] == b["channel"] and a["channel"] in SELF_ASSERTED and a.get("config_entry") == b.get("config_entry"):
            return "CONFLICT"
        # review C2: the independent side must be independent by its own channel; a record that merely claims to derive from an
        # owner record shares that root (ID-9) but cannot lend it to a third record
        if ra != rb and (_independent(a, ra) or _independent(b, rb)):
            return "CORROBORATED"
        return "SAME_ROOT_ONLY"
    if _weak(a, b):
        return "AMBIGUOUS"
    return None


def _as_reconciled(v: Any) -> str | None:
    """A string field as reconciliation will see it (length-checked, credentials redacted); ``None`` if it would be rejected."""
    return _clean_value(v, set()) if isinstance(v, str) else None


def _admission_group(r: Any) -> str:
    channel = r.get("channel") if isinstance(r, dict) else None
    if channel == "ha_registry":
        entry = _as_reconciled(r.get("config_entry"))            # second review R2: reported, so redacted like everything else
        return f"ha_registry:{entry}" if entry is not None else "ha_registry:<invalid>"
    return channel if channel in ("mdns", "ssdp", "ha_discovery", "router_lease") else "<other>"


def _admit(records: list, trust: TrustPolicy, result: Reconciliation) -> list[tuple[Any, bool]] | None:
    """Owner review at cd93df8 and independent review of fce5336: admission is provenance-aware.

    Trusted records are all admitted; more than MAX_TRUSTED_RECORDS refuses (only the owner's data can do that).  An untrusted record
    that takes a trusted record's id is dropped (C1); the first untrusted record a trusted record derives from is always admitted (C2).
    The other untrusted records share MAX_UNTRUSTED_RECORDS fairly across admission groups (channel; registry entries per config
    entry), so one flooded source cannot crowd out another (C4); within a group, input order decides.  Everything skipped is counted.
    """
    bits = [trust.is_trusted(r) for r in records]
    if sum(bits) > MAX_TRUSTED_RECORDS:
        result.refused = "TOO_MANY_RECORDS"
        return None
    # ids are compared as reconciliation will see them (second review R5 (i): "...?token=zzz" and "...?token=abc" are one id there)
    trusted_ids = {_as_reconciled(r.get("record_id")) for r, t in zip(records, bits) if t} - {None}
    sources = {_as_reconciled(r.get("derived_from")) for r, t in zip(records, bits) if t} - {None} - trusted_ids
    admit = list(bits)
    groups: dict[str, list[int]] = {}
    collisions = 0
    for n, (r, t) in enumerate(zip(records, bits)):
        if t:
            continue
        rid = _as_reconciled(r.get("record_id")) if isinstance(r, dict) else None
        if isinstance(rid, str) and rid in trusted_ids:
            collisions += 1
        elif isinstance(rid, str) and rid in sources:
            sources.discard(rid)                         # the first one only; a later namesake is an ordinary record
            admit[n] = True
        else:
            groups.setdefault(_admission_group(r), []).append(n)
    remaining, quota = MAX_UNTRUSTED_RECORDS, {}
    # water-filling: small groups are admitted whole; ascending order means the largest group takes whatever is left, so the cap is
    # either filled exactly or every group is admitted whole (no remainder to distribute)
    ordered = sorted(groups, key=lambda g: len(groups[g]))
    for k, g in enumerate(ordered):
        quota[g] = min(len(groups[g]), remaining // (len(ordered) - k))
        remaining -= quota[g]
    skipped_ids = []
    for g, members in groups.items():
        for n in members[: quota[g]]:
            admit[n] = True
        if len(members) > quota[g]:
            result.skipped_by_source[g] = len(members) - quota[g]
            skipped_ids += members[quota[g]:]
    skipped = sum(result.skipped_by_source.values())
    if skipped:
        result.skipped["untrusted_records"] = skipped
    if collisions:
        result.skipped["untrusted_id_collisions"] = collisions
    for n in sorted(skipped_ids)[:MAX_SKIPPED_IDS]:
        rid = _as_reconciled(records[n].get("record_id")) if isinstance(records[n], dict) else None
        result.skipped_ids.append(rid if rid is not None else f"<input {n}>")
    return [(r, t) for r, t, a in zip(records, bits, admit) if a]


def reconcile(records: list[dict], enrolled: list[dict] | tuple = (), trust: TrustPolicy | None = None) -> Reconciliation:
    result = Reconciliation()
    trust = TrustPolicy() if trust is None else trust
    if not isinstance(trust, TrustPolicy) or not isinstance(records, (list, tuple)):
        result.refused = "TOO_MANY_RECORDS" if not isinstance(records, (list, tuple)) else "INVALID_TRUST_POLICY"
        return result
    admitted = _admit(records, trust, result)
    if admitted is None:
        return result
    clean, trusted_bit = [], []
    all_flags = []
    for r, is_trusted in admitted:
        flags: set[str] = set()
        c = sanitize_record(r if isinstance(r, dict) else {}, flags)
        if not isinstance(c.get("record_id"), str) or c.get("channel") not in SELF_ASSERTED + tuple(CHANNEL_ROOT):
            flags.add("MALFORMED")
        clean.append(c)
        all_flags.append(flags)
        trusted_bit.append(is_trusted)                   # review C5: trust is decided once, at admission, on the record as given
    taken = {c["record_id"] for c in clean if isinstance(c.get("record_id"), str)}
    for n, (c, flags) in enumerate(zip(clean, all_flags)):
        if not isinstance(c.get("record_id"), str):      # second review R5 (ii): a placeholder never takes an id given in the input
            rid = f"<invalid {n}>"
            while rid in taken:
                rid += "#"
            taken.add(rid)
            c["record_id"] = rid
        result.flags.setdefault(c["record_id"], set()).update(flags)
    trusted_of: dict[str, bool] = {}
    for c, t in zip(clean, trusted_bit):
        trusted_of.setdefault(c["record_id"], t)
    by_id: dict[str, dict] = {}
    for c in clean:
        if c["record_id"] in by_id:
            result.flags[c["record_id"]].add("MALFORMED")      # duplicate ids cannot be told apart
        by_id.setdefault(c["record_id"], c)
    roots = {}
    for c, t in zip(clean, trusted_bit):
        root = root_of(c, by_id)
        src = c.get("derived_from")
        if c.get("derivation_unresolved"):
            result.flags[c["record_id"]].add("DERIVATION_UNRESOLVED")
        if root is None and t and src in by_id and not trusted_of.get(src, False):
            # second review R5 (iii): an untrusted source that cannot be resolved does not remove the owner's record; the record
            # keeps a root of its own that is not independent, and says so
            root = f"UNRESOLVED:{c['record_id']}"
            result.flags[c["record_id"]].add("DERIVATION_UNRESOLVED")
        if root is None:
            result.flags[c["record_id"]].add("MALFORMED")
        roots[c["record_id"]] = root
    keep = [n for n, c in enumerate(clean) if "MALFORMED" not in result.flags[c["record_id"]]]
    usable = [clean[n] for n in keep]
    if len(keep) < len(clean):                           # R6 safety net: a record discarded here is never silent
        result.skipped["malformed_records"] = len(clean) - len(keep)
    usable_trusted = [trusted_bit[n] for n in keep]
    enrolled = list(enrolled) if isinstance(enrolled, (list, tuple)) else []
    if len(enrolled) > MAX_RECORDS:
        return Reconciliation(refused="TOO_MANY_ENROLLED")              # review F4: the enrolled side is bounded too

    def refuse(reason: str) -> Reconciliation:
        return Reconciliation(refused=reason)                           # review F3: nothing partial on a refusal

    # index by key value so that 10,000 records do not cost 50 million comparisons; an ha_identifier is only a key inside its
    # config entry, so its bucket includes the entry (review F2)
    index: dict[tuple, list[int]] = {}
    for i, c in enumerate(usable):
        for k, v in c["keys"].items():
            if k in ("model", "manufacturer"):
                continue
            bucket = (k, c.get("config_entry"), _norm(k, v)) if k == "ha_identifier" else (k, None, _norm(k, v))
            index.setdefault(bucket, []).append(i)
    candidates: set[tuple[int, int]] = set()
    announced_open = mixed_open = True

    def anchored(i: int) -> bool:
        return usable_trusted[i]                                 # default deny: registry presence alone is not provenance

    for (key, _entry, _value), members in sorted(index.items(), key=lambda kv: (kv[0][0], str(kv[0][1]), kv[0][2])):
        anchor = [i for i in members if anchored(i)]
        multipliable = [i for i in members if not anchored(i)]
        if len(members) > MAX_SHARED_PER_VALUE:
            # PR #15 review P1: 10,000 records sharing one MAC were 49,995,000 pairs.  An over-shared value is itself the signal
            # (flagged on every member, recorded by key and size).  Multipliable members get no pairs from it; anchored members
            # still pair with each other (owner corroboration, registry conflicts), within a per-value bound.
            result.overshared.append({"key": key, "records": len(members)})
            for i in members:
                result.flags[usable[i]["record_id"]].add("KEY_VALUE_OVERSHARED")
            if len(anchor) * (len(anchor) - 1) // 2 > MAX_ANCHORED_PAIRS_PER_VALUE:
                for i in anchor:
                    result.flags[usable[i]["record_id"]].add("OVERSHARED_PAIRS_SKIPPED")
                continue
            if anchor and multipliable:
                # second review R3: a value copied by more than 64 records cannot corroborate an untrusted record, so the owner's
                # record is not paired with any of them; it is told so, not only that the value is over-shared
                for i in anchor:
                    result.flags[usable[i]["record_id"]].add("OVERSHARED_UNTRUSTED_NOT_PAIRED")
            multipliable = []
        for x in range(len(anchor)):
            for y in range(x + 1, len(anchor)):
                result.work += 1
                if result.work > MAX_CANDIDATE_PAIRS:
                    return refuse("PAIR_BUDGET_EXCEEDED")
                a, b = anchor[x], anchor[y]
                candidates.add((min(a, b), max(a, b)))
        if not multipliable:
            continue
        # a pair already listed under another key is not charged again.  Trusted-to-untrusted pairs and untrusted-to-untrusted pairs
        # have separate budgets, so junk announcements cannot spend the owner's corroboration (review C3)
        if anchor:
            mixed = {(min(m, a), max(m, a)) for m in multipliable for a in anchor} - candidates if mixed_open else set()
            if not mixed_open or result.mixed_work + len(mixed) > MAX_MIXED_PAIRS:
                mixed_open = False                               # once exhausted, stays exhausted: deterministic, never a refusal
                for i in members:
                    result.flags[usable[i]["record_id"]].add("MIXED_PAIRS_SKIPPED")
            else:
                result.mixed_work += len(mixed)
                candidates |= mixed
        if len(multipliable) < 2:
            continue
        new: set[tuple[int, int]] = set()
        if announced_open:
            for m in range(len(multipliable)):
                for other in multipliable[m + 1:]:
                    new.add((min(multipliable[m], other), max(multipliable[m], other)))
            new -= candidates
        if not announced_open or result.announced_work + len(new) > MAX_ANNOUNCED_PAIRS:
            announced_open = False                               # once exhausted, stays exhausted: deterministic, never a refusal
            for i in multipliable:                               # only untrusted pairs are lost here, so only their records
                result.flags[usable[i]["record_id"]].add("ANNOUNCED_PAIRS_SKIPPED")
            continue
        result.announced_work += len(new)
        candidates |= new
    for i, j in sorted(candidates):
        a, b = usable[i], usable[j]
        st = _link_status(a, b, roots[a["record_id"]], roots[b["record_id"]])
        if st:
            result.pairs[frozenset((a["record_id"], b["record_id"]))] = st
    # enrolled collisions through the same index: linear, not records x enrolled (review F4)
    walked: set[tuple] = set()
    for e in enrolled:
        ek = sanitize_record({"record_id": "<enrolled>", "keys": e.get("keys") if isinstance(e, dict) else {}})
        ek["config_entry"] = object()                    # never equal to a record's entry: ha_identifier never matches
        seen: set[int] = set()
        for k in ("cast_uuid", "mac", "serial"):
            if k in ek["keys"]:
                bucket = (k, None, _norm(k, ek["keys"][k]))
                members = index.get(bucket, [])
                if len(members) > MAX_SHARED_PER_VALUE:
                    # review C8: an over-shared value is walked once, not once per enrolled entry.  A shared cast_uuid or MAC is a
                    # collision by itself; a shared serial needs model and manufacturer, so those members are flagged as unchecked
                    if bucket not in walked:
                        walked.add(bucket)
                        flag = "COLLIDES_WITH_ENROLLED" if k != "serial" else "ENROLLED_CHECK_SKIPPED"
                        for i in members:
                            result.flags[usable[i]["record_id"]].add(flag)
                    continue
                seen.update(members)
        for i in seen:
            if _strong(usable[i], ek):
                result.flags[usable[i]["record_id"]].add("COLLIDES_WITH_ENROLLED")
    if result.skipped.get("untrusted_records") or result.skipped.get("untrusted_id_collisions"):   # the owner's side sees it
        for c, t in zip(usable, usable_trusted):
            if t:
                result.flags[c["record_id"]].add("UNTRUSTED_RECORDS_SKIPPED")
    result.records = usable
    result.flags = {k: v for k, v in result.flags.items() if v}
    return result
