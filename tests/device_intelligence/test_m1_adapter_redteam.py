"""DI-1 / M1 (offline awareness), PR 2: Bedrock red-team fix 2 / ADV-43.  Written before the fix (red first)."""
from __future__ import annotations

import json

import pytest

from guppi.sources.sim_ha_snapshot import SnapshotEntityAdapter


@pytest.mark.parametrize("assumed", [False, True])
@pytest.mark.parametrize("attrs", ["assumed", ["assumed_state"], None, 1, True])
def test_adv43_present_but_non_object_attributes_are_refused_on_both_sources(assumed, attrs):
    a = SnapshotEntityAdapter(entity_id="light.lamp_c", emits={("lamp_c", "power"): ("boolean", None)}, assumed=assumed)
    with pytest.raises(ValueError):
        a.parse(json.dumps({"entity_id": "light.lamp_c", "state": "on", "attributes": attrs}).encode())


def test_missing_attributes_still_means_not_assumed():
    a = SnapshotEntityAdapter(entity_id="light.lamp_c", emits={("lamp_c", "power"): ("boolean", None)})
    assert [c.value for c in a.parse(json.dumps({"entity_id": "light.lamp_c", "state": "on"}).encode()).claims] == [True]
    with pytest.raises(ValueError):
        SnapshotEntityAdapter(entity_id="light.lamp_c", emits={("lamp_c", "power"): ("boolean", None)}, assumed=True).parse(
            json.dumps({"entity_id": "light.lamp_c", "state": "on"}).encode())
