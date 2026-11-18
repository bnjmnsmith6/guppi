"""DI-1 / M1 (offline awareness): the simulated owner.  Test code only (critique C1-C4).

Registers in the kernel exactly what `fixtures/m1/governance.json` lists, after checking the manifest's invariants.  No device
here is DI-enrolled; every mapping is a simulated configuration and says so (`provenance`).  Nothing under src/ may import this."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

from guppi.awareness.recognize import NOT_ENROLLED_NOTE
from guppi.kernel import (ConformanceCase, EvidenceKernel, ExpectedObservation, PropertySpec, ResourceSpec, SourceMapping,
                          TargetSpec)
from guppi.kernel.contract import mapping_from_dict
from guppi.sources._wire import strict_json_loads
from guppi.sources.sim_ha_snapshot import SCHEMA_VERSION, SnapshotEntityAdapter

MANIFEST = Path(__file__).parent / "fixtures" / "m1" / "governance.json"
T0 = datetime(2026, 11, 1, 20, 9, 30, tzinfo=timezone.utc)
T_CONF = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)
SOURCE_KEYS = {"source_id", "entity_id", "device_id", "assumed", "target", "simulated_owner", "di_enrolled", "same_root", "same_root_why"}
TARGET_KEYS = {"resource", "property", "ttl", "basis", "requires_corroboration"}
KIND = {"enum": "text", "boolean": "boolean", "number": "number"}


class ManifestError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def load_manifest(path: Path = MANIFEST) -> dict:
    try:
        m = strict_json_loads(path.read_bytes())
    except (OSError, ValueError, UnicodeDecodeError):
        raise ManifestError("MANIFEST_UNREADABLE") from None
    if not isinstance(m, dict) or not isinstance(m.get("resources"), list) or not isinstance(m.get("sources"), list):
        raise ManifestError("MANIFEST_UNREADABLE")
    return m


ENTITY_ID = re.compile(r"[a-z][a-z0-9_]*\.[a-z0-9_]+")
RESERVED_DOMAINS = ("sim", "unrouted")
PROPERTY_KEYS = {"enum": {"type", "values", "ttl"}, "boolean": {"type", "ttl"}, "number": {"type", "unit", "tolerance", "lo", "hi", "ttl"}}
BASES = ("measured", "estimated")


def _positive_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _number(v) -> bool:
    return isinstance(v, (int, Fraction)) and not isinstance(v, bool)


def _check_property(spec) -> None:
    if not isinstance(spec, dict) or spec.get("type") not in PROPERTY_KEYS:
        raise ManifestError("PROPERTY_TYPE_UNKNOWN")
    kind = spec["type"]
    if set(spec) != PROPERTY_KEYS[kind] or not _positive_int(spec["ttl"]):
        raise ManifestError("PROPERTY_MALFORMED")
    if kind == "enum":
        values = spec["values"]
        if not (isinstance(values, list) and values and all(isinstance(v, str) and v for v in values) and len(set(values)) == len(values)):
            raise ManifestError("PROPERTY_MALFORMED")
    if kind == "number":
        if not (isinstance(spec["unit"], str) and spec["unit"] and all(_number(spec[k]) for k in ("tolerance", "lo", "hi"))
                and spec["lo"] <= spec["hi"] and spec["tolerance"] >= 0):
            raise ManifestError("PROPERTY_MALFORMED")


def _check_resources(resources: list) -> dict:
    props, ids = {}, set()
    for r in resources:
        if not isinstance(r, dict) or set(r) != {"id", "type", "name", "properties"} or not all(
                isinstance(r[k], str) and r[k] for k in ("id", "type", "name")) or not isinstance(r["properties"], dict) or not r["properties"]:
            raise ManifestError("RESOURCE_MALFORMED")
        if r["id"] in ids:
            raise ManifestError("DUPLICATE_RESOURCE")
        ids.add(r["id"])
        for name, spec in r["properties"].items():
            _check_property(spec)
            props[(r["id"], name)] = spec
    return props


def check_manifest(m: dict) -> None:
    if not isinstance(m, dict) or not isinstance(m.get("resources"), list) or not isinstance(m.get("sources"), list):
        raise ManifestError("MANIFEST_UNREADABLE")
    if set(m) - {"_note", "resources", "sources"}:
        raise ManifestError("UNKNOWN_KEY")
    props = _check_resources(m["resources"])
    seen, roots = set(), {}
    for s in m["sources"]:
        if not isinstance(s, dict) or not isinstance(s.get("target"), dict):
            raise ManifestError("MISSING_FIELD")
        if set(s) - SOURCE_KEYS or set(s["target"]) - TARGET_KEYS:
            raise ManifestError("UNKNOWN_KEY")
        if s.get("simulated_owner") is not True or s.get("di_enrolled") is not False:
            raise ManifestError("NOT_SIMULATED")
        if not all(isinstance(s.get(k), str) and s[k] for k in ("source_id", "entity_id", "device_id")) or not isinstance(s.get("assumed"), bool):
            raise ManifestError("MISSING_FIELD")
        if s["source_id"] != f"sim.{s['entity_id']}" + ("#assumed" if s["assumed"] else ""):
            raise ManifestError("SOURCE_ID_MISMATCH")
        if s["source_id"] in seen:
            raise ManifestError("DUPLICATE_SOURCE")
        seen.add(s["source_id"])
        t = s["target"]
        key = (t.get("resource"), t.get("property"))
        if key not in props:
            raise ManifestError("TARGET_UNDECLARED")
        if s["entity_id"].lower().startswith("media_player.") and key[1] != "media_state":
            raise ManifestError("MEDIA_PLAYER_NOT_MEDIA_STATE")              # TCL-9 / C2: Cast is never power
        if s["entity_id"].split(".", 1)[0] in RESERVED_DOMAINS:
            raise ManifestError("RESERVED_NAME")
        if not ENTITY_ID.fullmatch(s["entity_id"]):
            raise ManifestError("ENTITY_ID_INVALID")
        if "basis" not in t:
            raise ManifestError("BASIS_MISSING")                              # never defaulted to the stronger 'measured'
        if t["basis"] not in BASES:
            raise ManifestError("BASIS_INVALID")
        if s["assumed"] and t["basis"] != "estimated":
            raise ManifestError("ASSUMED_NOT_ESTIMATED")
        if not _positive_int(t.get("ttl")) or t["ttl"] > props[key]["ttl"]:
            raise ManifestError("TARGET_TTL_INVALID")
        if not isinstance(t.get("requires_corroboration", False), bool):
            raise ManifestError("TARGET_FIELD_INVALID")
        roots.setdefault((s["device_id"], *key), []).append(s)
    for group in roots.values():
        if len(group) > 1:                                                     # C2 / D1: one device is one provenance root
            if not all(s.get("same_root") is True for s in group):
                raise ManifestError("SAME_ROOT_UNMARKED")
            if not all(isinstance(s.get("same_root_why"), str) and s["same_root_why"].strip() for s in group):
                raise ManifestError("SAME_ROOT_WHY_MISSING")
        elif "same_root" in group[0] or "same_root_why" in group[0]:
            raise ManifestError("SAME_ROOT_STALE")                            # a mark whose partner is gone


def _property(spec: dict) -> PropertySpec:
    if spec["type"] == "enum":
        return PropertySpec("enum", enum_values=tuple(spec["values"]), max_ttl_seconds=spec["ttl"])
    if spec["type"] == "number":
        return PropertySpec("number", canonical_unit=spec["unit"], lo=spec["lo"], hi=spec["hi"], tolerance=spec["tolerance"],
                            max_ttl_seconds=spec["ttl"])
    if spec["type"] == "boolean":
        return PropertySpec("boolean", max_ttl_seconds=spec["ttl"])
    raise ManifestError("PROPERTY_TYPE_UNKNOWN")                               # unreachable after check_manifest; never a fallback


def report(entity_id: str, state, at: datetime | str | None, *, assumed: bool = False, **attributes) -> bytes:
    d = {"entity_id": entity_id, "state": state, "attributes": {"assumed_state": assumed, **attributes}}
    if at is not None:
        d["last_reported"] = at if isinstance(at, str) else at.isoformat()
    return json.dumps(d, sort_keys=True).encode()


def _wire_values(spec: dict) -> list[tuple[str, object]]:
    if spec["type"] == "enum":
        return [(v, v) for v in spec["values"]]
    if spec["type"] == "boolean":
        return [("on", True), ("off", False)]
    return [("61", 61)]


@dataclass
class Clock:
    now: datetime = T0

    def __call__(self) -> datetime:
        return self.now

    def at(self, t: datetime) -> None:
        self.now = t


@dataclass
class World:
    kernel: EvidenceKernel
    clock: Clock
    manifest: dict
    routes: dict = field(default_factory=dict)

    def route(self, entity_id: str, assumed: bool) -> str | None:
        return self.routes.get((entity_id, assumed))

    def feed(self, entity_id: str, state, at, *, assumed: bool = False, **attributes):
        """Test-only ingest (product code ingests only in awareness/replay.py).  Unrouted reports go to a never-registered source."""
        source = self.route(entity_id, assumed) or "sim.unrouted"
        return self.kernel.ingest(source, report(entity_id, state, at, assumed=assumed, **attributes))

    def provenance(self, source_id: str) -> dict:
        """Read back from the kernel ledger (critique C4): the source description and its approval rationale carry the note."""
        if source_id not in {s["source_id"] for s in self.manifest["sources"]}:
            raise KeyError(source_id)
        described = [e for e in self.kernel.events("source_registered") if e["source_id"] == source_id]
        approved = [e for e in self.kernel.events("mapping_approved") if e["source_id"] == source_id]
        if not (described and approved and all(NOT_ENROLLED_NOTE in e["body"]["description"] for e in described)
                and all(NOT_ENROLLED_NOTE in e["body"]["rationale"] for e in approved)):
            raise AssertionError(f"the ledger does not carry the not-enrolled note for {source_id}")
        return {"simulated_owner": True, "di_enrolled": False, "note": NOT_ENROLLED_NOTE}

    def registered_sources(self) -> set:
        return {e["source_id"] for e in self.kernel.events("source_registered")}

    def registered_resources(self) -> set:
        return {(e["body"]["spec"]["resource_id"], p) for e in self.kernel.events("resource_registered")
                for p in e["body"]["spec"]["properties"]}

    def approved_targets(self) -> set:
        proposed = {e["seq"]: mapping_from_dict(e["body"]["mapping"]) for e in self.kernel.events("mapping_proposed")}
        return {(proposed[e["body"]["mapping_id"]].source_id, *t) for e in self.kernel.events("mapping_approved")
                for t in proposed[e["body"]["mapping_id"]].targets}

    def same_root_groups(self) -> dict:
        groups: dict = {}
        for s in self.manifest["sources"]:
            groups.setdefault((s["device_id"], s["target"]["resource"], s["target"]["property"]), set()).add(s["source_id"])
        return {k: frozenset(v) for k, v in groups.items() if len(v) > 1}


def build(db_path: Path, manifest: dict, clock: Clock | None = None) -> World:
    check_manifest(manifest)
    clock = clock or Clock()
    specs = {(r["id"], p): spec for r in manifest["resources"] for p, spec in r["properties"].items()}
    adapters, mappings = {}, []
    for s in manifest["sources"]:
        t = s["target"]
        key, spec = (t["resource"], t["property"]), specs[(t["resource"], t["property"])]
        ref = f"m1-{s['source_id']}@1"
        adapters[ref] = SnapshotEntityAdapter(entity_id=s["entity_id"], assumed=s["assumed"], emits={key: (KIND[spec["type"]], spec.get("unit"))})
        target = TargetSpec({spec["unit"]: (1, 0)} if spec["type"] == "number" else {}, ttl_seconds=t["ttl"], basis=t["basis"],
                            requires_corroboration=t.get("requires_corroboration", False),
                            codes={v: v for v in spec["values"]} if spec["type"] == "enum" else {})
        cases = [ConformanceCase(report(s["entity_id"], wire, T_CONF, assumed=s["assumed"]), T_CONF + timedelta(seconds=1),
                                 (ExpectedObservation(*key, value, T_CONF),), provenance=f"simulated owner saw {wire} (synthetic)")
                 for wire, value in _wire_values(spec)]
        mappings.append((s, SourceMapping(s["source_id"], SCHEMA_VERSION, ref, {key: target}), cases))
    kernel = EvidenceKernel(db_path, clock, adapters)
    for r in manifest["resources"]:
        kernel.register_resource(ResourceSpec(r["id"], r["type"], r["name"], {p: _property(v) for p, v in r["properties"].items()}),
                                 actor="simulated-owner")
    world = World(kernel, clock, manifest)
    for s, mapping, cases in mappings:
        kernel.register_source(s["source_id"], f"M1 source: {NOT_ENROLLED_NOTE}", actor="simulated-owner")
        mid = kernel.propose_mapping(mapping, actor="simulated-owner")
        kernel.approve_mapping(mid, actor="simulated-owner", rationale=NOT_ENROLLED_NOTE, cases=cases)
        world.routes[(s["entity_id"], s["assumed"])] = s["source_id"]
    return world
