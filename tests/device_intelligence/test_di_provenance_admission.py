"""Owner review of PR #15 at cd93df8: Home Assistant registry presence alone does NOT establish trusted provenance (default deny), and
untrusted floods must not globally suppress independently trusted household evidence.  Written before the implementation."""
from __future__ import annotations

import time

from guppi.device_intelligence import identity, pipeline

MAC = "02:00:00:00:00:01"
SER = {"serial": "SN-1", "model": "TV-PRO-X", "manufacturer": "Vendor-A"}


def owner_pair():
    return [{"record_id": "lbl", "channel": "owner_label", "keys": dict(SER, mac=MAC)},
            {"record_id": "buy", "channel": "purchase_record", "keys": dict(SER)}]


def test_k0_default_policy_trusts_no_registry_entry():
    policy = identity.TrustPolicy()
    assert not policy.is_trusted({"record_id": "d", "channel": "ha_registry", "config_entry": "mqtt"})
    assert not policy.is_trusted({"record_id": "d", "channel": "ha_registry", "config_entry": "ce_cast"})
    for ch in ("owner_label", "owner_observation", "purchase_record"):
        assert policy.is_trusted({"record_id": "o", "channel": ch})
    for ch in ("mdns", "ssdp", "ha_discovery", "router_lease", "unknown", None, 5):
        assert not policy.is_trusted({"record_id": "x", "channel": ch})
    approved = identity.TrustPolicy(approved_registry_entries=frozenset({"ce_cast"}))
    assert approved.is_trusted({"record_id": "d", "channel": "ha_registry", "config_entry": "ce_cast"})
    assert not approved.is_trusted({"record_id": "d", "channel": "ha_registry", "config_entry": "mqtt"})


def test_k1_mqtt_registry_flood_cannot_refuse_the_household():
    flood = [{"record_id": f"q{g}-{i}", "channel": "ha_registry", "config_entry": "mqtt",
              "keys": {k: f"{k}-{g}" for k in ("name", "hostname", "ip", "mac", "cast_uuid")}}
             for g in range(10) for i in range(91)]
    r = identity.reconcile(flood + owner_pair())
    assert r.refused is None
    assert r.pairs[frozenset(("lbl", "buy"))] == "CORROBORATED"
    assert r.work <= 1                                            # only trusted-to-trusted pairs are charged there


def test_k2_more_than_10000_untrusted_announcements_with_owner_records():
    spoofs = [{"record_id": f"m{i}", "channel": "mdns", "keys": {"mac": f"02:00:00:01:{i // 256 % 256:02x}:{i % 256:02x}"}}
              for i in range(12_000)]
    t0 = time.monotonic()
    r = identity.reconcile(spoofs + owner_pair())
    assert time.monotonic() - t0 < 20
    assert r.refused is None
    assert r.pairs[frozenset(("lbl", "buy"))] == "CORROBORATED"
    assert r.skipped == {"untrusted_records": 12_000 - identity.MAX_UNTRUSTED_RECORDS}


def test_k2b_trusted_records_are_admitted_wherever_they_appear():
    spoofs = [{"record_id": f"m{i}", "channel": "mdns", "keys": {"name": f"n{i}"}} for i in range(15_000)]
    r = identity.reconcile(owner_pair()[:1] + spoofs + owner_pair()[1:])
    assert r.pairs[frozenset(("lbl", "buy"))] == "CORROBORATED"
    assert {"lbl", "buy"} <= {x["record_id"] for x in r.records}


def test_k3_too_many_trusted_records_still_refuse():
    many = [{"record_id": f"o{i}", "channel": "owner_label", "keys": {"name": f"n{i}"}} for i in range(identity.MAX_TRUSTED_RECORDS + 1)]
    assert identity.reconcile(many).refused == "TOO_MANY_RECORDS"


def test_k4_unapproved_registry_records_are_budgeted_as_multipliable():
    reg = [{"record_id": f"h{i}", "channel": "ha_registry", "config_entry": f"c{i}", "keys": {"hostname": "tv"}} for i in range(70)]
    r = identity.reconcile(reg + [{"record_id": "lbl", "channel": "owner_label", "keys": {"hostname": "tv"}}])
    assert r.work == 0 and r.pairs == {}                          # an over-shared value: untrusted members get no pairs
    approved = identity.TrustPolicy(approved_registry_entries=frozenset(f"c{i}" for i in range(70)))
    r2 = identity.reconcile(reg, trust=approved)
    assert r2.work == 70 * 69 // 2                                # once approved, they are anchored and charged as such


def test_k5_pipeline_passes_the_policy_through():
    export = {"devices": [{"id": "tv", "config_entry": "ce_cast", "connections": [["mac", MAC]]}],
              "owner_records": [{"kind": "owner_label", "keys": {"mac": MAC}}],
              "announcements": [{"channel": "mdns", "keys": {"mac": MAC}} for _ in range(70)]}
    default = pipeline.discover(export)
    assert frozenset(("dev:tv", "owner:0")) not in default.pairs                  # registry not trusted: lost in the over-shared value
    assert "KEY_VALUE_OVERSHARED" in default.flags["owner:0"]                     # and visibly so
    approved = pipeline.discover(export, trust=identity.TrustPolicy(approved_registry_entries=frozenset({"ce_cast"})))
    assert approved.pairs[frozenset(("dev:tv", "owner:0"))] == "CORROBORATED"


def test_k6_skipping_is_visible_on_the_owner_side_and_absent_when_nothing_is_skipped():
    spoofs = [{"record_id": f"m{i}", "channel": "mdns", "keys": {"name": f"n{i}"}} for i in range(identity.MAX_UNTRUSTED_RECORDS + 3)]
    r = identity.reconcile(spoofs + owner_pair())
    assert all("UNTRUSTED_RECORDS_SKIPPED" in r.flags[x] for x in ("lbl", "buy"))
    ids = {x["record_id"] for x in r.records}                     # admitted in input order; the excess is not reconciled at all
    assert "m0" in ids and f"m{identity.MAX_UNTRUSTED_RECORDS - 1}" in ids and f"m{identity.MAX_UNTRUSTED_RECORDS}" not in ids
    assert len(r.records) == identity.MAX_UNTRUSTED_RECORDS + 2      # (M135 survivor, run 8)
    r = identity.reconcile(spoofs[: identity.MAX_UNTRUSTED_RECORDS] + owner_pair())
    assert r.skipped == {} and "UNTRUSTED_RECORDS_SKIPPED" not in r.flags.get("lbl", set())


def test_k7_a_malformed_policy_is_rejected_not_widened():
    for bad in ({"ce"}, ["ce"], frozenset({1}), "ce"):
        try:
            identity.TrustPolicy(approved_registry_entries=bad)
        except TypeError:
            continue
        raise AssertionError(f"accepted {bad!r}")
    r = identity.reconcile(owner_pair(), trust="ce")
    assert r.refused == "INVALID_TRUST_POLICY" and r.pairs == {}
    assert not identity.TrustPolicy(frozenset({"ce"})).is_trusted({"channel": "ha_registry", "config_entry": ["ce"]})
