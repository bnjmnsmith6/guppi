"""Shared helpers for the DI-1 / M1 (offline awareness) tests.  Synthetic fixtures only."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "m1"
RECEIVED = datetime(2026, 11, 1, 20, 9, 35, tzinfo=timezone.utc)      # GUPPI's simulated receipt clock for the base snapshot


def base() -> dict:
    """A fresh, mutable copy of the anchor-shaped snapshot (one Cast TV, one discovered flow, one entity, one state)."""
    return copy.deepcopy(json.loads((FIXTURES / "snapshot_tv_a.json").read_text()))


def encode(tree) -> bytes:
    return json.dumps(tree).encode("utf-8")


def device(dev_id: str, entry: str, uuid: str, name: str, mac: str | None = None) -> dict:
    d = {"id": dev_id, "config_entry": entry, "domain": "cast", "identifiers": [["cast", uuid]],
         "manufacturer": "Vendor-A", "model": "TV-X", "name": name}
    if mac is not None:
        d["connections"] = [["mac", mac]]
    return d


def state(entity_id: str, value: str, **attributes) -> dict:
    return {"entity_id": entity_id, "state": value, "attributes": attributes, "last_reported": "2026-11-01T20:09:00+00:00"}


UUID_A = "00000000-0000-4000-8000-0000000000aa"
UUID_B = "00000000-0000-4000-8000-0000000000bb"
