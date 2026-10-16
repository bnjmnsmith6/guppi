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


# ---------------------------------------------------------------- independent review of fce5336 (L1 to L8), written before the fixes
def _household(n=5):
    devices = [{"id": f"tv{i}", "config_entry": "ce_cast", "connections": [["mac", f"02:00:00:00:10:{i:02x}"]]} for i in range(n)]
    owner = [{"kind": "owner_label", "keys": {"mac": f"02:00:00:00:10:{i:02x}"}} for i in range(n)]
    leases = [{"mac": f"02:00:00:00:10:{i:02x}"} for i in range(n)]
    return devices, owner, leases


def test_l1_junk_announcements_cannot_exhaust_owner_corroboration():
    # review C3: 1,600 junk mDNS records spent the global announced budget and every owner-to-device pair was skipped
    devices, owner, leases = _household()
    # junk values sized so that their pairs spend the announced budget exactly: 24 x 2,016 + 1,596 + 15 + 3 + 1 + 1 = 50,000
    sizes = [64] * 24 + [57, 6, 3, 2, 2]
    junk = [{"channel": "mdns", "keys": {"cast_uuid": f"{v:08x}-0000-4000-8000-000000000000"}} for v, n in enumerate(sizes) for _ in range(n)]
    r = pipeline.discover({"devices": devices, "owner_records": owner, "router_leases": leases, "announcements": junk})
    assert r.refused is None
    for i in range(5):
        assert r.pairs[frozenset((f"dev:tv{i}", f"owner:{i}"))] == "CORROBORATED"
        assert frozenset((f"lease:{i}", f"owner:{i}")) in r.pairs
    assert any("ANNOUNCED_PAIRS_SKIPPED" in f for f in r.flags.values())             # the junk side is still bounded and flagged
    assert not any("ANNOUNCED_PAIRS_SKIPPED" in r.flags.get(f"owner:{i}", set()) for i in range(5))
    assert r.announced_work == identity.MAX_ANNOUNCED_PAIRS                          # exhausted, and the owner's pairs survived it


def test_l2_admission_is_fair_across_sources_and_reports_what_was_skipped():
    # review C4: 10,000 self-created MQTT registry rows placed first crowded out the real device and every router lease
    devices, owner, leases = _household(1)
    flood = [{"id": f"q{i}", "config_entry": "mqtt", "name": f"n{i}"} for i in range(10_000)]
    r = pipeline.discover({"devices": flood + devices, "owner_records": owner, "router_leases": leases})
    ids = {x["record_id"] for x in r.records}
    assert {"dev:tv0", "lease:0", "owner:0"} <= ids
    assert r.pairs[frozenset(("dev:tv0", "owner:0"))] == "CORROBORATED"
    assert r.skipped["untrusted_records"] == 2
    assert r.skipped_by_source == {"ha_registry:mqtt": 2}
    assert len(r.skipped_ids) == 2 and all(x.startswith("dev:q") for x in r.skipped_ids)


def test_l2b_skipping_reaches_the_passport():
    from guppi.device_intelligence import passport as pp
    devices, owner, leases = _household(1)
    flood = [{"id": f"q{i}", "config_entry": "mqtt", "name": f"n{i}"} for i in range(10_005)]
    r = pipeline.discover({"devices": flood + devices, "owner_records": owner, "router_leases": leases})
    sub = pipeline.subject_reconciliation("dev:tv0", r)               # what write_passport composes from
    sections = pp.compose(sub.records, sub, [])
    assert sections["admission"]["skipped"] == {"untrusted_records": 7}
    assert sections["admission"]["skipped_by_source"] == {"ha_registry:mqtt": 7}


def test_l3_an_untrusted_record_cannot_take_a_trusted_records_id():
    # review C1: an mDNS record named "lbl" made the owner label MALFORMED
    for spoof_first in (True, False):
        spoof = [{"record_id": "lbl", "channel": "mdns", "keys": {"mac": MAC}}]
        r = identity.reconcile(spoof + owner_pair() if spoof_first else owner_pair() + spoof)
        assert r.pairs[frozenset(("lbl", "buy"))] == "CORROBORATED"
        assert "MALFORMED" not in r.flags.get("lbl", set())
        assert [x["channel"] for x in r.records if x["record_id"] == "lbl"] == ["owner_label"]
        assert r.skipped.get("untrusted_id_collisions") == 1


def test_l4_a_trusted_records_derivation_source_is_always_admitted():
    # review C2: a flood placed first skipped the registry record an owner observation derives from, making it MALFORMED
    flood = [{"record_id": f"m{i}", "channel": "mdns", "keys": {"name": f"n{i}"}} for i in range(identity.MAX_UNTRUSTED_RECORDS)]
    src = {"record_id": "reg", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC}}
    obs = {"record_id": "obs", "channel": "owner_observation", "derived_from": "reg", "keys": {"mac": MAC}}
    r = identity.reconcile(flood + [src, obs])
    assert "MALFORMED" not in r.flags.get("obs", set()) and "reg" in {x["record_id"] for x in r.records}
    # and when the source sits at the end of the very group that is flooded (fair admission alone would skip it)
    msrc = {"record_id": "msrc", "channel": "mdns", "keys": {"mac": MAC}}
    mobs = {"record_id": "mobs", "channel": "owner_observation", "derived_from": "msrc", "keys": {"mac": MAC}}
    r = identity.reconcile(flood + [msrc, mobs])
    assert "MALFORMED" not in r.flags.get("mobs", set()) and "msrc" in {x["record_id"] for x in r.records}
    assert r.skipped == {}                                            # the flood itself fits; the source is admitted beyond it


def test_l4b_an_untrusted_record_cannot_borrow_a_trusted_root():
    # review C2 (older): an mDNS record deriving from an owner label inherited the owner's independent root
    recs = [{"record_id": "lbl", "channel": "owner_label", "keys": {"name": "tv"}},
            {"record_id": "fake", "channel": "mdns", "derived_from": "lbl", "keys": {"mac": MAC}},
            {"record_id": "dev", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC}}]
    r = identity.reconcile(recs)
    assert r.pairs.get(frozenset(("dev", "fake"))) != "CORROBORATED"


def test_l5_trust_is_decided_once():
    # review C5: trust was judged on the raw record at admission and on the sanitized one when budgeting
    entry = "https://ha.local/entry?token=abc123"
    recs = [{"record_id": f"h{b}-{i}", "channel": "ha_registry", "config_entry": entry,
             "keys": {"mac": f"02:00:00:00:{b // 256:02x}:{b % 256:02x}"}} for b in range(155) for i in range(64)]
    for approved in (entry, identity.sanitize_record({"config_entry": entry})["config_entry"]):
        r = identity.reconcile(recs, trust=identity.TrustPolicy(frozenset({approved})))
        trusted_at_admission = approved == entry
        assert (r.refused == "PAIR_BUDGET_EXCEEDED") == trusted_at_admission       # untrusted input never refuses


def test_l6_the_loader_never_emits_a_duplicate_id():
    # review C6: ids x, x, x#2 produced dev:x#2 twice
    export = {"devices": [{"id": "x", "config_entry": "mqtt"}, {"id": "x", "config_entry": "mqtt"},
                          {"id": "x#2", "config_entry": "ce_cast", "connections": [["mac", MAC]]}],
              "owner_records": [{"kind": "owner_label", "keys": {"mac": MAC}}]}
    from guppi.device_intelligence import inventory
    ids = [r["record_id"] for r in inventory.load_ha_export(export)]
    assert len(ids) == len(set(ids))
    r = pipeline.discover(export, trust=identity.TrustPolicy(frozenset({"ce_cast"})))
    assert r.pairs[frozenset(("dev:x#2", "owner:0"))] == "CORROBORATED"


def test_l7_enrolled_checks_do_not_walk_flooded_values():
    # review C8: 1,000 enrolled entries and a 10,000-record flood on one serial took 11.5 s (10,000 x 10,000 on a MAC: 225 s)
    flood = [{"record_id": f"m{i}", "channel": "mdns", "keys": {"mac": MAC, "serial": "0"}} for i in range(10_000)]
    enrolled = [{"device_id": f"e{i}", "keys": {"mac": MAC if i == 0 else f"02:00:00:03:{i // 256:02x}:{i % 256:02x}", "serial": "0"}}
                for i in range(10_000)]
    t0 = time.monotonic()
    r = identity.reconcile(flood, enrolled)
    assert time.monotonic() - t0 < 10
    assert all("COLLIDES_WITH_ENROLLED" in r.flags[f"m{i}"] for i in (0, 9_999))   # a flood on an enrolled MAC is still flagged


def test_l8_default_policy_behavior_of_the_approved_tests_is_stated():
    # review gap: the tests that approve every registry entry no longer said what the default does; here it is, for H5
    recs = [{"record_id": "r1", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC, "cast_uuid": "u1"}},
            {"record_id": "r2", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC}}]
    assert identity.reconcile(recs).pairs[frozenset(("r1", "r2"))] == "CONFLICT"           # no flood: found by default too
    flooded = identity.reconcile(recs + [{"record_id": f"m{i}", "channel": "mdns", "keys": {"mac": MAC}} for i in range(100)])
    assert frozenset(("r1", "r2")) not in flooded.pairs                                       # default deny: lost, and flagged
    assert "KEY_VALUE_OVERSHARED" in flooded.flags["r1"]


# ---------------------------------------------------------------- second independent review, of 2d432f1 (M1 to M5), written before the fixes
def test_m1_loader_id_dedup_is_linear():
    # review R1: the C6 fix restarted the "#n" search for every repeat (16,000 repeats: 23 s)
    from guppi.device_intelligence import inventory
    t0 = time.monotonic()
    ids = [r["record_id"] for r in inventory.load_ha_export({"devices": [{"config_entry": "mqtt"}] * 50_000})]
    assert time.monotonic() - t0 < 5 and len(set(ids)) == 50_000


def test_m2_admission_report_is_redacted():
    # review R2: the admission group key and skipped ids carried a raw config entry with credentials
    entry = "https://alice:hunter2@hub.local/api?sig=S3CR3TSIG&code=123456"
    flood = [{"record_id": f"https://x.local/?sig=S{i}", "channel": "ha_registry", "config_entry": entry, "keys": {"name": f"n{i}"}}
             for i in range(identity.MAX_UNTRUSTED_RECORDS + 1)]
    r = identity.reconcile(flood + owner_pair())
    text = repr((r.skipped, r.skipped_by_source, r.skipped_ids))
    assert "hunter2" not in text and "S3CR3TSIG" not in text and "123456" not in text and "?sig=S1" not in text
    assert sum(r.skipped_by_source.values()) == 1 and len(r.skipped_ids) == 1


def test_m3_an_owner_record_in_an_overshared_value_says_what_it_lost():
    # review R3: 63 spoofs on a device's MAC removed the owner label's pair with the (untrusted) registry entry, and only
    # KEY_VALUE_OVERSHARED said so.  A copied value cannot be corroborated, so the pair is not made; the loss is named on the owner side
    export = {"devices": [{"id": "tv", "config_entry": "ce_cast", "connections": [["mac", MAC]]}],
              "owner_records": [{"kind": "owner_label", "keys": {"mac": MAC}}],
              "announcements": [{"channel": "mdns", "keys": {"mac": MAC}} for _ in range(63)]}
    r = pipeline.discover(export)
    assert frozenset(("dev:tv", "owner:0")) not in r.pairs
    assert "OVERSHARED_UNTRUSTED_NOT_PAIRED" in r.flags["owner:0"]
    approved = pipeline.discover(export, trust=identity.TrustPolicy(frozenset({"ce_cast"})))
    assert approved.pairs[frozenset(("dev:tv", "owner:0"))] == "CORROBORATED"   # approving the entry restores it


def test_m4_ids_are_compared_as_reconciled():
    # review R5 (i), (ii): an id that sanitizes to a trusted id, and a synthesized placeholder id, made the owner record MALFORMED
    tid = "https://hub/x?token=abc"
    owner = [{"record_id": tid, "channel": "owner_label", "keys": {"mac": MAC}},
             {"record_id": "buy", "channel": "purchase_record", "keys": {"mac": MAC}}]
    r = identity.reconcile([{"record_id": "https://hub/x?token=zzz", "channel": "mdns", "keys": {"mac": MAC}}] + owner)
    assert len(r.pairs) == 1 and set(r.pairs.values()) == {"CORROBORATED"} and r.skipped.get("untrusted_id_collisions") == 1
    owner = [{"record_id": "<invalid 0>", "channel": "owner_label", "keys": {"mac": MAC}},
             {"record_id": "buy", "channel": "purchase_record", "keys": {"mac": MAC}}]
    r = identity.reconcile([{"record_id": 7, "channel": "mdns", "keys": {"mac": MAC}}] + owner)
    assert r.pairs.get(frozenset(("<invalid 0>", "buy"))) == "CORROBORATED"


def test_m5_an_unresolvable_untrusted_source_does_not_remove_the_owner_record():
    # review R5 (iii): an untrusted namesake of an owner record's source, itself deriving from nothing, made the owner record MALFORMED
    recs = [{"record_id": "mdns:5", "channel": "mdns", "derived_from": "nope", "keys": {"mac": MAC}},
            {"record_id": "obs", "channel": "owner_observation", "derived_from": "mdns:5", "keys": {"mac": MAC}},
            {"record_id": "buy", "channel": "purchase_record", "keys": {"mac": MAC}}]
    r = identity.reconcile(recs)
    assert "obs" in {x["record_id"] for x in r.records} and "DERIVATION_UNRESOLVED" in r.flags["obs"]
    assert r.pairs[frozenset(("obs", "buy"))] == "CORROBORATED"                # buy is independent by its own channel
