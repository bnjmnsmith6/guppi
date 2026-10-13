"""Regression tests for the independent source review's confirmed findings (DI-0-RESULTS.md section 6).  Each test reproduces the
reviewer's scenario and requires the fixed behavior."""
from __future__ import annotations

import gzip
import json

import pytest

from di_helpers import CEREMONY, World, keypair
from guppi.device_intelligence import approvals, extract, identity, inventory, netpolicy, pipeline
from guppi.device_intelligence import passport as pp
from guppi.device_intelligence.research import _bounded_body
from guppi.device_intelligence.snapshots import Snapshot


# R1: the ceremony path is only for the first key, and never revokes
def test_r1_ceremony_cannot_mint_or_revoke_after_bootstrap():
    w = World()
    rogue = keypair("rogue")
    assert w.keys.add_key(rogue.public, "owner", {"witness": "x", "statement": "y"}) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert w.keys.revoke_key(w.owner.key_id, {"witness": "x", "statement": "y"}) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert not w.keys.is_revoked(w.owner.key_id)
    w.to_stage_3()
    assert w.go(3, 4, w.sign(rogue, 3, 4, role="owner", nonce="rogue")) == "UNKNOWN_KEY"
    assert w.keys.history[0]["authorization"] == CEREMONY                    # the ceremony record is kept verbatim


# R9: small-order (and non-canonical) public keys are refused
def test_r9_identity_point_cannot_be_registered():
    reg = approvals.KeyRegistry()
    identity_point = bytes([1]) + bytes(31)
    assert reg.add_key(identity_point, "owner", CEREMONY) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert reg.add_key(keypair("ok").public, "owner", CEREMONY) == "OK"


# R5: malformed stage arguments are refused before anything is consumed
def test_r5_float_stage_does_not_burn_the_nonce():
    w = World()
    w.to_stage_3()
    a = w.sign(w.owner, 3, 4, nonce="float")
    assert w.reg.request_transition("S", 3.0, 4.0, a, ["c1"], 10) == "MALFORMED_REQUEST"
    assert w.reg.request_transition("S", True, 2, None, [], 10) == "MALFORMED_REQUEST"
    assert w.go(3, 4, a) == "OK"


# R10: a replayed after-use revocation adds nothing
def test_r10_revocation_replay_is_idempotent():
    w = World()
    assert w.go(1, 2) == "OK"
    a = w.sign(w.reviewer, 2, 3, nonce="rv")
    assert w.go(2, 3, a) == "OK"
    rev = approvals.sign_revocation(w.owner, "owner", "rv", 50)
    assert w.reg.record_revocation(rev, 50) == "OK"
    n = len(w.reg.passports("S"))
    assert w.reg.record_revocation(rev, 51) == "ALREADY_REVOKED"
    assert len(w.reg.passports("S")) == n


# R8: the display text cannot be made ambiguous
def test_r8_display_text_unambiguous():
    base = {"role": "reviewer", "subject_id": "S", "passport_version": 1, "passport_hash": "ab" * 32, "from_stage": 2, "to_stage": 3,
            "expires_at": 10}
    assert approvals.render_display({**base, "scope": ["c1, c2"]}) != approvals.render_display({**base, "scope": ["c1", "c2"]})
    assert approvals.render_display({**base, "scope": []}) != approvals.render_display({**base, "scope": ["none"]})
    assert "\n" not in approvals.render_display({**base, "subject_id": "S\nREVIEWER approves X"})


# R2: secret-shaped text never reaches a passport (versions, record ids, spans)
def test_r2_secrets_in_versions_ids_and_spans():
    records = [{"record_id": "dev:tv token=abcd", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": "02:00:00:00:00:01"},
                "sw_version": "1.0 password=hunter2", "hw_version": "-----BEGIN PRIVATE KEY-----"},
               {"record_id": "label", "channel": "owner_label", "keys": {"mac": "02:00:00:00:00:01"}}]
    rec = identity.reconcile(records)
    snap = Snapshot.create(url="https://docs.vendor-a.test/manuals/x", source_id="vendor_a", tier="T1",
                           body=b"Capability: OBSERVE power_state\nadmin default password: admin1234\n", content_type="text/plain",
                           retrieved_at=0, policy_version="t")
    item = {"kind": "capability", "value": "OBSERVE power_state", "span": "admin default password: admin1234"}
    assert extract.validate_extractor_output(snap, [item]) == ["SECRET_SHAPED"]
    claims = extract.parse_document(snap)[0] + [dict(extract.parse_document(snap)[0][0], span="admin default password: admin1234")]
    blob = json.dumps(pp.compose(rec.records, rec, claims, snapshots=[snap]))
    for secret in ("hunter2", "abcd", "BEGIN PRIVATE", "admin1234"):
        assert secret not in blob, secret


# R3: a device cannot launder provenance or suppress a record through the loader
def test_r3_loader_ignores_device_supplied_ids_and_derivations():
    export = {"devices": [{"id": "tv", "config_entry": "ce", "connections": [["mac", "02:00:00:00:00:01"]]}],
              "owner_records": [{"kind": "owner_label", "keys": {"mac": "02:00:00:00:00:09"}}],
              "announcements": [{"channel": "mdns", "record_id": "dev:tv", "derived_from": "owner:0",
                                 "keys": {"mac": "02:00:00:00:00:01"}}]}
    rec = pipeline.discover(export)
    ids = sorted(r["record_id"] for r in rec.records)
    assert ids == ["dev:tv", "mdns:0", "owner:0"]
    assert rec.pairs[frozenset(("dev:tv", "mdns:0"))] == "SAME_ROOT_ONLY"
    assert all(r["derived_from"] is None for r in inventory.load_ha_export(export))


# R4: hostile shapes do not crash reconcile
@pytest.mark.parametrize("bad", [{"channel": ["mdns"]}, {"channel": {"x": 1}}, {"derived_from": ["y"]}, {"record_id": 7},
                                 {"keys": "not a dict"}])
def test_r4_hostile_shapes_are_malformed_not_crashes(bad):
    r = {"record_id": "a", "channel": "mdns", "keys": {"mac": "02:00:00:00:00:01"}, **bad}
    out = identity.reconcile([r, {"record_id": "b", "channel": "owner_label", "keys": {"mac": "02:00:00:00:00:01"}}])
    assert out.refused is None


def test_r4_deep_nesting():
    deep = {}
    cur = deep
    for _ in range(5000):
        cur["x"] = {}
        cur = cur["x"]
    out = identity.reconcile([{"record_id": "a", "channel": "mdns", "keys": {}, "attributes": deep}])
    assert "FIELD_REJECTED" in out.flags["a"]


# R12: keys that normalize to nothing are not keys
def test_r12_empty_normalized_mac_is_not_a_key():
    out = identity.reconcile([{"record_id": "a", "channel": "mdns", "keys": {"mac": "-"}},
                              {"record_id": "b", "channel": "owner_label", "keys": {"mac": ":"}}])
    assert out.pairs == {}


# R6: wider URL redaction
@pytest.mark.parametrize("value,secret", [
    ("https://user:hunter2@cam.test/x", "hunter2"),
    ("http://cam.test/x?a=1;token=abc123", "abc123"),
    ("http://cam.test/x#access_token=abc123", "abc123"),
    ("http://cam.test/x?pass=abc123&credential=def456", "abc123"),
    ("see http://cam.test/x?token=abc123 for details", "abc123"),
])
def test_r6_url_redaction(value, secret):
    clean = identity.sanitize_record({"record_id": "a", "channel": "ssdp", "attributes": {"location": value}})
    assert secret not in json.dumps(clean)


# R7: more IPv6 forms are forbidden, and the pinned address is normalized
@pytest.mark.parametrize("addr", ["::127.0.0.1", "::7f00:1", "::ffff:0:7f00:1", "2606:4700::6810:84e5%eth0", " 93.184.215.14",
                                  "[2606:4700::6810:84e5]", "64:ff9b:1::a00:1"])
def test_r7_ipv6_forms(addr):
    assert netpolicy.is_forbidden_address(addr)


def test_r7_pinned_address_is_normalized():
    reg = netpolicy.SourceRegistry.from_dict({"sources": [{"source_id": "s", "host": "docs.vendor-a.test", "path_prefixes": ["/"]}]})
    d = netpolicy.ProxyPolicy(reg, lambda h: {"cnames": [], "addresses": ["2606:4700:0:0:0:0:6810:84e5"]}).connect(
        {"method": "CONNECT", "host": "docs.vendor-a.test", "port": 443, "sni": "docs.vendor-a.test"})
    assert d.pinned_address == "2606:4700::6810:84e5"


# R12: CNAME suffixes; gzip members; hidden characters
@pytest.mark.parametrize("cname", ["nas.localdomain", "wiki.corp", "printer.home", "x.intranet"])
def test_r12_more_internal_cnames(cname):
    reg = netpolicy.SourceRegistry.from_dict({"sources": [{"source_id": "s", "host": "docs.vendor-a.test", "path_prefixes": ["/"]}]})
    d = netpolicy.ProxyPolicy(reg, lambda h: {"cnames": [cname], "addresses": ["93.184.215.14"]}).connect(
        {"method": "CONNECT", "host": "docs.vendor-a.test", "port": 443, "sni": "docs.vendor-a.test"})
    assert d.reason == "CNAME_INTERNAL"


def test_r12_gzip_truncated_or_multi_member_refused():
    one = gzip.compress(b"hello")
    assert _bounded_body({"body": one, "encoding": "gzip"}, 1000) == b"hello"
    assert _bounded_body({"body": one + gzip.compress(b"hidden"), "encoding": "gzip"}, 1000) is None
    assert _bounded_body({"body": one[:-6], "encoding": "gzip"}, 1000) is None


@pytest.mark.parametrize("ch", ["\U000e0041", "؜", "­"])
def test_r12_more_hidden_characters(ch):
    snap = Snapshot.create(url="https://docs.vendor-a.test/manuals/x", source_id="vendor_a", tier="T1",
                           body=f"Capability: OBSERVE power{ch}_state\n".encode(), content_type="text/plain", retrieved_at=0,
                           policy_version="t")
    claims, flags = extract.parse_document(snap)
    assert not claims and "HIDDEN_TEXT" in flags


# M36 (survived the first mutation run): a single-label wildcard never covers two labels
def test_m36_wildcard_one_label_only():
    h = {"cert_names": ["*.vendor-a.test"], "not_before": 0, "not_after": 10, "trusted_chain": True}
    assert netpolicy.verify_tls("a.docs.vendor-a.test", h, 5) == "CERT_NAME_MISMATCH"
    assert netpolicy.verify_tls("docs.vendor-a.test", h, 5) == "OK"


# ---------------------------------------------------------------- re-review of e9d3a58 (N1 to N6 and the confirmed gaps)
def test_n1_failed_revocation_leaves_no_state():
    w = World()
    assert w.go(1, 2) == "OK"
    a = w.sign(w.reviewer, 2, 3, nonce="rv")
    assert w.go(2, 3, a) == "OK"
    rev = approvals.sign_revocation(w.owner, "owner", "rv", 50)
    assert w.reg.record_revocation(rev, 50.5) == "MALFORMED_REQUEST"
    assert w.reg.record_revocation(rev, 51) == "OK"
    assert "APPROVAL_REVOKED" in w.reg.flags("S") and len(w.reg.passports("S")) == 2


def test_pre_use_revocation_replay_appends_nothing():
    w = World()
    rev = approvals.sign_revocation(w.owner, "owner", "future", 5)
    assert w.reg.record_revocation(rev, 5) == "OK"
    n = len(w.reg.ledger())
    assert [w.reg.record_revocation(rev, 6) for _ in range(5)] == ["ALREADY_REVOKED"] * 5
    assert len(w.reg.ledger()) == n


def test_n2_hex_device_ids_keep_their_identity():
    a, b = "0123456789abcdef0123456789abcdef", "fedcba9876543210fedcba9876543210"
    export = {"devices": [{"id": a, "config_entry": "ce1", "connections": [["mac", "02:00:00:00:00:01"]]},
                          {"id": b, "config_entry": "ce2", "connections": [["mac", "02:00:00:00:00:01"]]}]}
    rec = pipeline.discover(export)
    sections = pp.compose(rec.records, rec, [])
    assert sections["links"] == [{"records": [f"dev:{a}", f"dev:{b}"], "status": "SAME_ROOT_ONLY"}]
    secret_id = identity.reconcile([{"record_id": "dev:tv token=abcd", "channel": "mdns", "keys": {"mac": "02:00:00:00:00:01"}},
                                    {"record_id": "x", "channel": "owner_label", "keys": {"mac": "02:00:00:00:00:01"}}])
    assert "abcd" not in json.dumps(pp.compose(secret_id.records, secret_id, []))


def test_n3_owner_declared_copy_is_one_root():
    export = {"owner_records": [{"kind": "owner_label", "keys": {"serial": "SN-1", "model": "M", "manufacturer": "V"}},
                                {"kind": "owner_observation", "derived_from": "owner:0",
                                 "keys": {"serial": "SN-1", "model": "M", "manufacturer": "V"}}],
              "announcements": [{"channel": "mdns", "derived_from": "owner:0", "keys": {"serial": "SN-1", "model": "M", "manufacturer": "V"}}]}
    rec = pipeline.discover(export)
    assert rec.pairs[frozenset(("owner:0", "owner:1"))] == "SAME_ROOT_ONLY"       # one owner act, one root
    assert rec.pairs[frozenset(("owner:0", "mdns:0"))] == "CORROBORATED"          # the device's own claim cannot borrow the owner's root


def test_n4_non_string_version_is_a_rejected_field():
    out = identity.reconcile([{"record_id": "a", "channel": "mdns", "sw_version": 5, "keys": {"mac": "02:00:00:00:00:01"}},
                              {"record_id": "b", "channel": "owner_label", "keys": {"mac": "02:00:00:00:00:01"}}])
    assert out.flags["a"] == {"FIELD_REJECTED"} and out.pairs[frozenset(("a", "b"))] == "CORROBORATED"


@pytest.mark.parametrize("value", ["Kitchen:Speaker", "SN:ABC123", "http://cam.test/x?country_code=SE&author=me;signal=1",
                                   "https://cam.test/a?flag"])
def test_n5_non_secrets_are_left_byte_for_byte(value):
    clean = identity.sanitize_record({"record_id": "a", "channel": "ssdp", "attributes": {"v": value}})
    assert clean["attributes"]["v"] == value


@pytest.mark.parametrize("value,secret", [
    ("http:/admin:hunter2@cam.test/x", "hunter2"), ("//admin:hunter2@cam.test/x", "hunter2"), ("http:\\\\admin:hunter2@cam.test", "hunter2"),
    ("http://c.test/?pw=hunter2", "hunter2"), ("http://c.test/?jwt=hunter2", "hunter2"), ("http://c.test/?psk=hunter2", "hunter2"),
    ("http://c.test/?p=hunter2", "hunter2"), ('http://c.test/?token="hunter2"', "hunter2"),
])
def test_rereview_url_redaction_gaps(value, secret):
    clean = identity.sanitize_record({"record_id": "a", "channel": "ssdp", "attributes": {"v": value}})
    assert secret not in json.dumps(clean)


def test_n6_succession_argument_checks():
    w = World()
    assert w.reg.record_succession(["S"], "S", {}, 0) == "UNKNOWN_SUBJECT"
    w.reg.new_subject("T", {"note": "t"})
    assert w.reg.record_succession("S", "T", {}, 1.5) == "MALFORMED_REQUEST"


def test_rereview_duplicate_export_ids_do_not_hide_a_device():
    export = {"devices": [{"id": "d", "config_entry": "ce1", "connections": [["mac", "02:00:00:00:00:01"]]},
                          {"id": "d", "config_entry": "ce2", "connections": [["mac", "02:00:00:00:00:02"]]}]}
    ids = [r["record_id"] for r in pipeline.discover(export).records]
    assert ids == ["dev:d", "dev:d#2"]


@pytest.mark.parametrize("export", [{"discovered": [{"flow_id": "f", "properties": "x"}]}, {"devices": [{"id": "d", "identifiers": 5}]},
                                    {"announcements": True}, {"owner_records": "x"}, "not a dict"])
def test_rereview_loader_survives_hostile_shapes(export):
    pipeline.discover(export) if isinstance(export, dict) else inventory.load_ha_export(export)


def test_rereview_line_separator_is_hidden_text():
    snap = Snapshot.create(url="https://docs.vendor-a.test/manuals/x", source_id="vendor_a", tier="T1",
                           body="Capability: OBSERVE power _state\n".encode(), content_type="text/plain", retrieved_at=0,
                           policy_version="t")
    claims, flags = extract.parse_document(snap)
    assert not claims and "HIDDEN_TEXT" in flags


def test_rereview_bootstrap_key_must_be_an_owner():
    reg = approvals.KeyRegistry()
    assert reg.add_key(keypair("rev").public, "reviewer", CEREMONY) == "KEY_REGISTRY_CHANGE_UNAUTHORIZED"
    assert reg.add_key(keypair("own").public, "owner", CEREMONY) == "OK"
