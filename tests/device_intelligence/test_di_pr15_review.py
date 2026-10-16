"""Regression tests for the owner-requested review of PR #15 (written before the fixes; DI-0-RESULTS.md section 6, "PR #15 review").

P1  identity reconciliation must bound candidate-pair work, not only the record count.
P2  the research crawler must bound attempted requests, queued links, links scanned, bytes and time, not only successful pages.
P3  identical bytes from two sources must keep both retrievals' provenance.
P4  links found in documents and redirect targets must not carry arbitrary query strings (external-data policy, proposal 6.2).
"""
from __future__ import annotations

import time

from di_helpers import fixture
from guppi.device_intelligence import extract, identity, netpolicy
from guppi.device_intelligence import passport as pp
from guppi.device_intelligence.registrar import QuarantineArea
from guppi.device_intelligence.research import ReplayTransport, Researcher, ResearchBudget
from guppi.device_intelligence.snapshots import Snapshot, SnapshotStore

MAC = "02:00:00:00:00:01"
NOW = 1_800_000_000


def approve(records):
    """Owner review at cd93df8: registry entries are untrusted by default.  Tests written for owner-approved registry data say so."""
    return identity.TrustPolicy(approved_registry_entries=frozenset(
        r["config_entry"] for r in records if r.get("channel") == "ha_registry"))
PUB = "93.184.215.14"
TLS = {"not_before": NOW - 100, "not_after": NOW + 10**6, "trusted_chain": True}
VENDOR = fixture("registry.json")["sources"][0]
START = "https://docs.vendor-a.test/manuals/vendor-a/tv-pro-x"
TOKENS = {"manufacturer": "vendor-a", "model": "tv-pro-x"}


# ---------------------------------------------------------------- P1
def test_p1_ten_thousand_records_sharing_one_mac_are_bounded():
    records = [{"record_id": f"r{i}", "channel": "mdns", "keys": {"mac": MAC}} for i in range(10_000)]
    t0 = time.monotonic()
    r = identity.reconcile(records)
    elapsed = time.monotonic() - t0
    assert elapsed < 10, elapsed                                   # was: 49,995,000 pairs
    assert r.work <= identity.MAX_CANDIDATE_PAIRS
    assert r.pairs == {}                                           # no pair is invented from an over-shared value
    assert all("KEY_VALUE_OVERSHARED" in r.flags[f"r{i}"] for i in range(10_000))
    assert r.overshared == [{"key": "mac", "records": 10_000}]     # recorded, value not repeated


def test_p1_many_moderate_buckets_exceed_the_pair_budget_and_refuse():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    # anchored (registry) data only: copied announcements can no longer reach a refusal (see test_h1)
    per = identity.MAX_SHARED_PER_VALUE                            # just under the per-value cap, many buckets
    buckets = identity.MAX_CANDIDATE_PAIRS // (per * (per - 1) // 2) + 2
    records = [{"record_id": f"b{b}-{i}", "channel": "ha_registry", "config_entry": f"ce{b}-{i}",
                "keys": {"mac": f"02:00:00:00:{b // 256:02x}:{b % 256:02x}"}}
               for b in range(buckets) for i in range(per)][: identity.MAX_TRUSTED_RECORDS]
    t0 = time.monotonic()
    r = identity.reconcile(records, trust=approve(records))
    assert time.monotonic() - t0 < 10
    assert r.refused == "PAIR_BUDGET_EXCEEDED" and r.pairs == {}
    assert r.work <= identity.MAX_CANDIDATE_PAIRS + 1


def test_p1_ordinary_sharing_below_the_caps_still_links():
    records = [{"record_id": f"r{i}", "channel": "mdns", "keys": {"mac": MAC}} for i in range(identity.MAX_SHARED_PER_VALUE)]
    records.append({"record_id": "label", "channel": "owner_label", "keys": {"mac": "02:00:00:00:00:99"}})
    r = identity.reconcile(records)
    assert r.refused is None and len(r.pairs) == identity.MAX_SHARED_PER_VALUE * (identity.MAX_SHARED_PER_VALUE - 1) // 2


# ---------------------------------------------------------------- P2
def ok(body, host="docs.vendor-a.test"):
    return {"status": 200, "content_type": "text/plain", "body": body, "tls": {**TLS, "cert_names": [host]}}


class Clock:
    def __init__(self, step=0):
        self.t, self.step = NOW, step

    def __call__(self):
        self.t += self.step
        return self.t


def run(responses, budget=None, sources=(VENDOR,), clock=None):
    reg = netpolicy.SourceRegistry.from_dict({"policy_version": "t", "sources": list(sources)})
    proxy = netpolicy.ProxyPolicy(reg, lambda h: {"cnames": [], "addresses": [PUB]})
    transport = ReplayTransport({"responses": responses})
    kwargs = {"budget": budget} if budget else {}
    r = Researcher(reg, proxy, transport, clock or Clock(), QuarantineArea(), **kwargs).research("S", TOKENS)
    return r, transport, proxy


def reasons(r):
    return [(e["event"], e.get("reason")) for e in r.events]


def test_p2_thousands_of_failing_permitted_links_are_bounded():
    farm = "\n".join(f"https://docs.vendor-a.test/manuals/missing-{i}" for i in range(5000))
    src = dict(VENDOR, max_pages=3, max_depth=1, max_bytes=1_000_000)
    r, transport, proxy = run({START: ok("Capability: OBSERVE power_state\n" + farm)}, sources=(src,))
    b = ResearchBudget()
    assert len(transport.requests) <= b.max_attempts_per_source
    assert len(proxy.decisions) <= b.max_attempts_per_source
    assert ("LIMIT_REACHED", "ATTEMPT_BUDGET") in reasons(r)
    assert sum(1 for e in r.events if e["event"] == "LINK_NOT_QUEUED") <= 1          # one summary event, not 5,000
    assert len(r.events) < 100


def test_p2_links_scanned_per_document_and_queue_are_bounded():
    farm = "\n".join(f"https://docs.vendor-a.test/manuals/p{i}" for i in range(5000))
    src = dict(VENDOR, max_pages=100, max_depth=1, max_bytes=1_000_000, max_attempts=1000)   # only the queue and scan limits bind
    budget = ResearchBudget(max_attempts_per_source=1000, max_total_attempts=1000, max_queue_per_source=20, max_links_per_document=50)
    r, transport, _ = run({START: ok(farm)}, budget=budget, sources=(src,))
    assert len(transport.requests) == 1 + 20                    # the start page, then exactly the queue's 20
    assert ("LIMIT_REACHED", "QUEUE_LIMIT") in reasons(r) and ("LIMIT_REACHED", "LINKS_PER_DOCUMENT") in reasons(r)
    assert [e["count"] for e in r.events if e["event"] == "LINK_NOT_QUEUED"] == [30]                     # 50 scanned, 20 queued, 30 not queued


def test_p2_total_attempts_across_sources():
    sources = [dict(VENDOR, source_id=f"s{i}", host=f"docs{i}.vendor-a.test", query_template=f"https://docs{i}.vendor-a.test/manuals/{{model}}")
               for i in range(10)]
    budget = ResearchBudget(max_total_attempts=4)
    r, transport, _ = run({}, budget=budget, sources=sources)
    assert len(transport.requests) <= 4 and ("LIMIT_REACHED", "TOTAL_ATTEMPT_BUDGET") in reasons(r)


def test_p2_total_bytes_and_time():
    sources = [dict(VENDOR, source_id=f"s{i}", host=f"docs{i}.vendor-a.test", query_template=f"https://docs{i}.vendor-a.test/manuals/{{model}}")
               for i in range(5)]
    responses = {f"https://docs{i}.vendor-a.test/manuals/tv-pro-x": ok("A" * 15000, f"docs{i}.vendor-a.test") for i in range(5)}
    r, _, _ = run(responses, budget=ResearchBudget(max_total_bytes=40000), sources=sources)
    assert len(r.snapshots) == 2 and ("LIMIT_REACHED", "BYTE_BUDGET") in reasons(r)
    r, transport, _ = run(responses, budget=ResearchBudget(max_seconds=30), sources=sources, clock=Clock(step=20))
    assert ("LIMIT_REACHED", "TIME_BUDGET") in reasons(r) and len(transport.requests) < 5


def test_p2_redirect_hops_count_as_attempts():
    chain = {START: {"status": 302, "headers": {"location": "/manuals/r1"}, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}}
    for i in range(1, 5):
        chain[f"https://docs.vendor-a.test/manuals/r{i}"] = {"status": 302, "headers": {"location": f"/manuals/r{i + 1}"},
                                                             "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}
    r, transport, _ = run(chain, budget=ResearchBudget(max_attempts_per_source=3))
    assert len(transport.requests) == 3 and ("LIMIT_REACHED", "ATTEMPT_BUDGET") in reasons(r)


# ---------------------------------------------------------------- P3
def test_p3_identical_bytes_from_two_sources_keep_both_provenances():
    body = b"Applies-To-Firmware: 1.0-1.9\nCapability: OBSERVE power_state\n"
    a = Snapshot.create(url="https://docs.vendor-a.test/manuals/x", source_id="vendor_a", tier="T1", body=body,
                        content_type="text/plain", retrieved_at=1, policy_version="t")
    b = Snapshot.create(url="https://forum.community.test/t/x", source_id="forum", tier="T4", body=body,
                        content_type="text/plain", retrieved_at=2, policy_version="t")
    assert a.content_id == b.content_id and a.snapshot_id != b.snapshot_id
    store = SnapshotStore()
    store.put(a)
    store.put(b)
    assert {s.source_id for s in store.all()} == {"vendor_a", "forum"}
    claims = extract.parse_document(a)[0] + extract.parse_document(b)[0]
    rec = identity.reconcile([])
    sections = pp.compose([], rec, claims, snapshots=[a, b])
    docs = {(d["source_id"], d["tier"], d["url"]) for d in sections["documents"]}
    assert docs == {("vendor_a", "T1", a.url), ("forum", "T4", b.url)}
    by_source = {(c["source_id"], c["tier"]) for c in sections["claims"]}
    assert by_source == {("vendor_a", "T1"), ("forum", "T4")}
    assert len({c["claim_id"] for c in sections["claims"]}) == len(sections["claims"])


def test_p3_same_content_fetched_again_is_not_a_revision():
    store = SnapshotStore()
    body = b"Capability: OBSERVE power_state\n"
    for t in (1, 2):
        store.put(Snapshot.create(url="https://docs.vendor-a.test/manuals/x", source_id="vendor_a", tier="T1", body=body,
                                  content_type="text/plain", retrieved_at=t, policy_version="t"))
    assert store.changes() == []


# ---------------------------------------------------------------- P4
def test_p4_query_strings_in_discovered_links_are_refused():
    body = "Capability: OBSERVE power_state\nhttps://docs.vendor-a.test/manuals/next?ref=tv-pro-x&uid=abc\n"
    src = dict(VENDOR, max_pages=3, max_depth=1, max_bytes=1_000_000)
    r, transport, _ = run({START: ok(body), "https://docs.vendor-a.test/manuals/next?ref=tv-pro-x&uid=abc": ok("x")}, sources=(src,))
    assert [u for _, u in transport.requests] == [START]
    assert ("LINK_NOT_FOLLOWED", "QUERY_NOT_ALLOWED") in reasons(r)


def test_p4_query_strings_in_redirect_targets_are_refused():
    redirect = {"status": 302, "headers": {"location": "/manuals/v2?session=xyz"}, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}
    r, transport, _ = run({START: redirect, "https://docs.vendor-a.test/manuals/v2?session=xyz": ok("x")})
    assert ("REFUSED", "QUERY_NOT_ALLOWED") in reasons(r) and len(transport.requests) == 1


def test_p4_a_source_may_be_explicitly_allowed_queries():
    redirect = {"status": 302, "headers": {"location": "/manuals/v2?page=2"}, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}
    src = dict(VENDOR, allow_query=True)
    r, transport, _ = run({START: redirect, "https://docs.vendor-a.test/manuals/v2?page=2": ok("x")}, sources=(src,))
    assert len(r.snapshots) == 1


# ---------------------------------------------------------------- independent review of the PR #15 fixes (F1 to F12)
U1 = "00000000-0000-4000-8000-0000000000a1"


def test_f1_overshared_value_cannot_erase_independent_evidence():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    records = [{"record_id": "dev", "channel": "ha_registry", "config_entry": "ce", "keys": {"cast_uuid": U1}},
               {"record_id": "lbl", "channel": "owner_label", "keys": {"cast_uuid": U1}}]
    records += [{"record_id": f"s{i}", "channel": "ssdp", "keys": {"cast_uuid": U1}} for i in range(identity.MAX_SHARED_PER_VALUE)]
    r = identity.reconcile(records, trust=approve(records))
    assert r.pairs[frozenset(("dev", "lbl"))] == "CORROBORATED"           # the owner's evidence survives
    assert all("KEY_VALUE_OVERSHARED" in r.flags[x["record_id"]] for x in records)   # and the spoofing signal is on every record
    assert r.work <= identity.MAX_CANDIDATE_PAIRS


def test_f2_ha_identifier_buckets_are_per_config_entry():
    recs = [{"record_id": "a0", "channel": "ha_registry", "config_entry": "ce1", "keys": {"ha_identifier": "X"}},
            {"record_id": "o1", "channel": "owner_label", "config_entry": "ce1", "keys": {"ha_identifier": "X"}}]
    recs += [{"record_id": f"z{i}", "channel": "ha_registry", "config_entry": f"other{i}", "keys": {"ha_identifier": "X"}} for i in range(70)]
    r = identity.reconcile(recs)
    assert r.pairs[frozenset(("a0", "o1"))] == "CORROBORATED" and "KEY_VALUE_OVERSHARED" not in r.flags.get("o1", set())


def test_f3_a_refusal_returns_nothing_partial():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    per = identity.MAX_SHARED_PER_VALUE
    recs = [{"record_id": f"b{b}-{i}", "channel": "ha_registry", "config_entry": f"ce{b}-{i}",
             "keys": {"mac": f"02:00:00:00:{b // 256:02x}:{b % 256:02x}"}} for b in range(60) for i in range(per)]
    recs += [{"record_id": f"z{i}", "channel": "mdns", "keys": {"hostname": "zzz"}} for i in range(70)]
    r = identity.reconcile(recs, trust=approve(recs))
    assert r.refused == "PAIR_BUDGET_EXCEEDED" and r.pairs == {} and r.flags == {} and r.overshared == [] and r.records == []


def test_f4_enrolled_collisions_are_indexed_and_bounded():
    recs = [{"record_id": f"r{i}", "channel": "mdns", "keys": {"mac": f"02:00:00:01:{i // 256:02x}:{i % 256:02x}"}} for i in range(10_000)]
    enrolled = [{"device_id": f"e{i}", "keys": {"mac": f"02:00:00:02:{i // 256:02x}:{i % 256:02x}"}} for i in range(9_999)]
    enrolled.append({"device_id": "hit", "keys": {"mac": "02:00:00:01:00:05"}})
    t0 = time.monotonic()
    r = identity.reconcile(recs, enrolled)
    assert time.monotonic() - t0 < 10 and r.flags["r5"] == {"COLLIDES_WITH_ENROLLED"}
    assert identity.reconcile(recs[:1], enrolled * 2).refused == "TOO_MANY_ENROLLED"


def test_f5_re_retrievals_do_not_duplicate_claims_or_documents():
    store = SnapshotStore()
    body = b"Capability: OBSERVE power_state\n"
    for t in (1, 2):
        store.put(Snapshot.create(url="https://docs.vendor-a.test/manuals/x", source_id="vendor_a", tier="T1", body=body,
                                  content_type="text/plain", retrieved_at=t, policy_version="t"))
    snaps = store.all()
    claims = [c for s in snaps for c in extract.parse_document(s)[0]]
    sections = pp.compose([], identity.reconcile([]), claims, snapshots=snaps)
    assert len(sections["claims"]) == 1 and len(sections["documents"]) == 1
    assert sections["capabilities"]["OBSERVE power_state"]["claim_ids"] == [sections["claims"][0]["claim_id"]]
    assert sections["documents"][0]["retrieved_at"] == 2                  # the latest retrieval is the one shown
    assert sections["claims"][0]["snapshot_id"] == sections["documents"][0]["snapshot_id"]   # and the claim points at it


def test_f6_documents_without_content_id_are_not_reported_as_revised():
    from guppi.device_intelligence.pipeline import registrar_document_changes
    old = {"documents": [{"url": "u", "source_id": "s", "snapshot_id": "x", "flags": []}]}
    new = {"documents": [{"url": "u", "source_id": "s", "snapshot_id": "y", "content_id": "c", "flags": []}]}
    assert registrar_document_changes(old, new) == []


def test_f7_queue_summary_survives_another_budget_stopping_the_source():
    farm = "\n".join(f"https://docs.vendor-a.test/manuals/missing-{i}" for i in range(500))
    src = dict(VENDOR, max_pages=3, max_depth=1, max_bytes=1_000_000)
    r, _, _ = run({START: ok(farm)}, sources=(src,))
    assert ("LIMIT_REACHED", "ATTEMPT_BUDGET") in reasons(r)
    assert any(e["event"] == "LINK_NOT_QUEUED" and e["count"] > 0 for e in r.events)


def test_f8_a_clock_going_backwards_stops_the_run():
    class Backwards:
        def __init__(self):
            self.t = NOW

        def __call__(self):
            self.t -= 5
            return self.t
    farm = "\n".join(f"https://docs.vendor-a.test/manuals/p{i}" for i in range(100))
    src = dict(VENDOR, max_pages=1000, max_depth=1, max_bytes=1_000_000, max_attempts=10_000)
    big = ResearchBudget(max_attempts_per_source=10_000, max_total_attempts=10_000, max_queue_per_source=10_000,
                         max_links_per_document=10_000, max_seconds=1)
    r, transport, _ = run({START: ok(farm)}, budget=big, sources=(src,), clock=Backwards())
    assert ("LIMIT_REACHED", "CLOCK_REGRESSION") in reasons(r) and len(transport.requests) <= 2


def test_f10_a_failed_url_is_not_requested_again_by_another_source():
    other = dict(VENDOR, source_id="other", host="docs2.vendor-a.test", query_template="https://docs2.vendor-a.test/manuals/{model}")
    src = dict(VENDOR, max_pages=3, max_depth=1)
    page = "https://docs2.vendor-a.test/manuals/tv-pro-x\n"
    r, transport, _ = run({START: ok(page)}, sources=(src, other))
    urls = [u for _, u in transport.requests]
    assert urls.count("https://docs2.vendor-a.test/manuals/tv-pro-x") == 1


def test_f11_an_empty_query_is_still_a_query():
    src = dict(VENDOR, max_pages=3, max_depth=1)
    r, transport, _ = run({START: ok("https://docs.vendor-a.test/manuals/d?\n")}, sources=(src,))
    assert ("LINK_NOT_FOLLOWED", "QUERY_NOT_ALLOWED") in reasons(r) and len(transport.requests) == 1


# ---------------------------------------------------------------- bounded re-check of 007024a (G1 to G7)
def test_g1_announcement_copies_cannot_refuse_the_household():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    own = [{"record_id": k, "channel": k, "keys": {"mac": MAC, "cast_uuid": U1}} for k in ("owner_label", "owner_observation", "purchase_record")]
    dev = [{"record_id": "dev", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC, "cast_uuid": U1}}]
    other = [{"record_id": "dev2", "channel": "ha_registry", "config_entry": "ce2", "keys": {"mac": "02:00:00:00:00:77"}},
             {"record_id": "lbl2", "channel": "owner_label", "keys": {"mac": "02:00:00:00:00:77"}}]
    spoofs = [{"record_id": f"m{i}", "channel": "mdns", "keys": {"mac": MAC, "cast_uuid": U1}} for i in range(9_990)]
    r = identity.reconcile(own + dev + other + spoofs, trust=approve(own + dev + other + spoofs))
    assert r.refused is None
    assert r.pairs[frozenset(("dev", "owner_label"))] == "CORROBORATED"
    assert r.pairs[frozenset(("dev2", "lbl2"))] == "CORROBORATED"                 # the rest of the household keeps its output
    assert not any(p for p in r.pairs if any(x.startswith("m") for x in p))       # copies get the flag, never a pair
    assert "KEY_VALUE_OVERSHARED" in r.flags["m5"]


def test_g3_identical_bytes_at_two_urls_keep_two_claims():
    body = b"Capability: OBSERVE power_state\n"
    a = Snapshot.create(url="https://docs.vendor-a.test/manuals/a", source_id="vendor_a", tier="T1", body=body,
                        content_type="text/plain", retrieved_at=1, policy_version="t")
    b = Snapshot.create(url="https://docs.vendor-a.test/manuals/b", source_id="vendor_a", tier="T1", body=body,
                        content_type="text/plain", retrieved_at=1, policy_version="t")
    claims = extract.parse_document(a)[0] + extract.parse_document(b)[0]
    for order in ([a, b], [b, a]):
        s = pp.compose([], identity.reconcile([]), claims, snapshots=order, unavailable_urls=[a.url])
        flags = sorted((c["snapshot_id"] == a.snapshot_id, c["flags"]) for c in s["claims"])
        assert flags == [(False, []), (True, ["SOURCE_UNAVAILABLE"])]


def test_g4_claims_are_never_silently_dropped():
    a = Snapshot.create(url="https://docs.vendor-a.test/manuals/a", source_id="vendor_a", tier="T1",
                        body=b"Capability: OBSERVE power_state\n", content_type="text/plain", retrieved_at=1, policy_version="t")
    claims = extract.parse_document(a)[0]
    assert len(pp.compose([], identity.reconcile([]), claims)["claims"]) == 1                 # no snapshots passed
    orphan = dict(claims[0], content_id=None, claim_id="cl-orphan")
    assert len(pp.compose([], identity.reconcile([]), claims + [orphan], snapshots=[a])["claims"]) == 2


def test_g5_malformed_redirect_and_clock_do_not_escape():
    bad = {"status": 302, "headers": {"location": "https://[::1/x"}, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}
    r, _, _ = run({START: bad})
    assert ("REFUSED", "MALFORMED_URL") in reasons(r)
    r, transport, _ = run({START: ok("x")}, clock=lambda: "not a number")
    assert ("LIMIT_REACHED", "CLOCK_INVALID") in reasons(r) and transport.requests == []


def test_g6_the_same_resource_in_another_spelling_is_not_requested_again():
    src = dict(VENDOR, max_pages=10, max_depth=1)
    page = "https://docs.vendor-a.test:443/manuals/vendor-a/tv-pro-x\nhttps://DOCS.vendor-a.test/manuals/vendor-a/tv-pro-x\n"
    r, transport, _ = run({START: ok(page)}, sources=(src,))
    assert len(transport.requests) == 1


def test_g7_a_clock_reading_after_a_fetch_is_checked_too():
    seq = iter([NOW, NOW + 100, NOW + 1] + [NOW + 2] * 50)
    r, _, _ = run({START: ok("x")}, clock=lambda: next(seq))
    assert ("LIMIT_REACHED", "CLOCK_REGRESSION") in reasons(r) and not r.snapshots


def test_g1_anchored_pairs_per_value_are_bounded():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    own = [{"record_id": f"o{i}", "channel": "owner_label", "keys": {"hostname": "tv"}} for i in range(70)]
    reg = [{"record_id": f"h{i}", "channel": "ha_registry", "config_entry": f"ce{i}", "keys": {"hostname": "tv"}} for i in range(70)]
    r = identity.reconcile(own + reg, trust=approve(own + reg))
    assert len(own) * len(own + reg) > identity.MAX_ANCHORED_PAIRS_PER_VALUE
    assert r.refused is None and r.pairs == {}
    assert all("OVERSHARED_PAIRS_SKIPPED" in r.flags[x["record_id"]] for x in own + reg)



# ---------------------------------------------------------------- narrow check of the G1 change (H1 to H5)
def test_h1_announcements_alone_never_refuse_and_owner_evidence_survives():
    groups = [{"record_id": f"m{g}-{i}", "channel": "mdns", "keys": {k: f"{k}-{(g * 64 + i) // 64 if k == 'name' else (g * 64 + i) % 512 // 64}-{k}"
                                                                     for k in ("name", "hostname", "ip")}}
              for g in range(50) for i in range(64)]
    own = [{"record_id": "dev", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC}},
           {"record_id": "lbl", "channel": "owner_label", "keys": {"mac": MAC}}]
    r = identity.reconcile(groups + own)
    assert r.refused is None
    assert r.pairs[frozenset(("dev", "lbl"))] == "CORROBORATED"
    assert r.announced_work <= identity.MAX_ANNOUNCED_PAIRS
    assert any("ANNOUNCED_PAIRS_SKIPPED" in f for f in r.flags.values())


def test_h2_router_leases_are_not_anchored():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    recs = [{"record_id": "dev", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC}},
            {"record_id": "lbl", "channel": "owner_label", "keys": {"mac": MAC}}]
    recs += [{"record_id": f"l{i}", "channel": "router_lease", "keys": {"mac": MAC}} for i in range(4096)]
    r = identity.reconcile(recs, trust=approve(recs))
    assert r.pairs[frozenset(("dev", "lbl"))] == "CORROBORATED" and "OVERSHARED_PAIRS_SKIPPED" not in r.flags["lbl"]


def test_h3_anchored_work_is_globally_bounded_and_reported():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    recs = []
    for v in range(150):                                       # 150 over-shared values, each 32 labels + 33 registry entries
        recs += [{"record_id": f"o{v}-{i}", "channel": "owner_label", "keys": {"name": f"n{v}"}} for i in range(32)]
        recs += [{"record_id": f"h{v}-{i}", "channel": "ha_registry", "config_entry": f"c{v}-{i}", "keys": {"name": f"n{v}"}}
                 for i in range(33)]
    t0 = time.monotonic()
    r = identity.reconcile(recs, trust=approve(recs))
    assert time.monotonic() - t0 < 20
    assert r.refused == "PAIR_BUDGET_EXCEEDED"                 # 150 x 2,080 anchored pairs: owner-scale data beyond the budget
    assert r.work <= identity.MAX_CANDIDATE_PAIRS + 1


def test_h5_registry_conflict_inside_an_overshared_value_survives():
    # recorded expectation change (owner review at cd93df8): the registry entries here are owner-approved explicitly
    recs = [{"record_id": "r1", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC, "cast_uuid": U1}},
            {"record_id": "r2", "channel": "ha_registry", "config_entry": "ce", "keys": {"mac": MAC}}]
    recs += [{"record_id": f"m{i}", "channel": "mdns", "keys": {"mac": MAC}} for i in range(100)]
    r = identity.reconcile(recs, trust=approve(recs))
    assert r.pairs[frozenset(("r1", "r2"))] == "CONFLICT"


# ---------------------------------------------------------------- narrow review of the anchored/multipliable split (J2, J3)
def test_j2_a_pair_shared_under_several_keys_is_charged_once():
    recs = [{"record_id": f"m{i}", "channel": "mdns", "keys": {"name": "n", "hostname": "h", "ip": "i"}} for i in range(60)]
    r = identity.reconcile(recs)
    assert r.announced_work == 60 * 59 // 2                       # 1,770 distinct pairs, not 3 x 1,770


def test_j3_every_member_of_a_skipped_value_is_flagged():
    # recorded expectation change (independent review of fce5336, C3): trusted-to-untrusted pairs now have their own budget, so the
    # owner label's pair is no longer lost to the flood; the untrusted pair still is, and both of its records are flagged
    flood = [{"record_id": f"f{g}-{i}", "channel": "mdns", "keys": {"name": f"a{g}"}} for g in range(30) for i in range(64)]
    real = [{"record_id": "mC", "channel": "mdns", "keys": {"name": "zz-real", "mac": "02:00:00:00:00:0c"}},
            {"record_id": "sC", "channel": "ssdp", "keys": {"name": "zz-real"}},
            {"record_id": "oC", "channel": "owner_label", "keys": {"name": "zz-real"}}]
    r = identity.reconcile(flood + real)
    assert frozenset(("mC", "sC")) not in r.pairs
    assert "ANNOUNCED_PAIRS_SKIPPED" in r.flags["mC"] and "ANNOUNCED_PAIRS_SKIPPED" in r.flags["sC"]
    assert frozenset(("mC", "oC")) in r.pairs and "ANNOUNCED_PAIRS_SKIPPED" not in r.flags.get("oC", set())
