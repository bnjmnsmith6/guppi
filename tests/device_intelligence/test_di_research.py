"""The research run (DI-0-SPEC 7): SS (redirects, links, proxy refusals with the researcher's own check disabled), DOS, CR-2/CR-3,
FW-3/FW-4/FW-7.  Everything is served by the replay fetcher; the offline guard would fail any real attempt."""
from __future__ import annotations

import gzip
import random
import string

import pytest

from di_helpers import fixture
from guppi.device_intelligence import identity, netpolicy, outbound
from guppi.device_intelligence.registrar import QuarantineArea
from guppi.device_intelligence.research import ReplayTransport, Researcher

NOW = 1_800_000_000
PUB = "93.184.215.14"
REGD = fixture("registry.json")
TLS = {"not_before": NOW - 100, "not_after": NOW + 100, "trusted_chain": True}
TOKENS = {"manufacturer": "vendor-a", "model": "tv-pro-x", "firmware": "1.5"}
START = "https://docs.vendor-a.test/manuals/vendor-a/tv-pro-x"
DOC = "Applies-To-Model: TV-PRO-X\nApplies-To-Firmware: 1.0-1.9\nCapability: OBSERVE power_state\n"


def ok(body, host="docs.vendor-a.test", ctype="text/plain", **kw):
    return {"status": 200, "content_type": ctype, "body": body, "tls": {**TLS, "cert_names": [host]}, **kw}


def redirect(to, host="docs.vendor-a.test"):
    return {"status": 302, "headers": {"location": to}, "tls": {**TLS, "cert_names": [host]}}


class Run:
    def __init__(self, responses: dict, dns: dict | None = None, registry: dict | None = None, researcher_cls=Researcher):
        self.reg = netpolicy.SourceRegistry.from_dict(registry or {"policy_version": "t", "sources": [REGD["sources"][0]]})
        dns = dns or {}
        self.resolutions = []

        def resolve(host):
            self.resolutions.append(host)
            seq = dns.get(host)
            if seq:
                return seq.pop(0) if len(seq) > 1 else seq[0]
            return {"cnames": [], "addresses": [PUB]}
        self.proxy = netpolicy.ProxyPolicy(self.reg, resolve)
        self.transport = ReplayTransport({"responses": responses})
        self.quarantine = QuarantineArea()
        self.researcher = researcher_cls(self.reg, self.proxy, self.transport, lambda: NOW, self.quarantine)

    def go(self, tokens=TOKENS):
        return self.researcher.research("S", tokens)


def events(result, kind=None):
    return [(e["event"], e.get("reason")) for e in result.events if kind is None or e["event"] == kind]


def test_fetch_stores_snapshot_in_quarantine():
    run = Run({START: ok(DOC)})
    r = run.go()
    assert len(r.snapshots) == 1 and r.snapshots[0].tier == "T1" and r.snapshots[0].source_id == "vendor_a"
    assert [x["type"] for x in run.quarantine.items()] == ["snapshot"]
    assert run.transport.requests == [(PUB, START)]


def test_missing_token_skips_source():
    r = Run({}).go({"manufacturer": "vendor-a"})
    assert events(r) == [("SKIPPED", "MISSING_TOKEN")]


# ---------------------------------------------------------------- SS-5, SS-6, SS-7, SS-10, SS-14 within a run
def test_ss5_redirects_rechecked_at_each_hop():
    run = Run({START: redirect("https://evil.test/manuals/x")})
    r = run.go()
    assert events(r) == [("REFUSED", "HOST_NOT_APPROVED")] and not r.snapshots
    run = Run({START: redirect("http://docs.vendor-a.test/manuals/x")})
    assert events(run.go()) == [("REFUSED", "SCHEME_NOT_ALLOWED")]
    run = Run({START: redirect("https://169.254.169.254/latest")})
    assert events(run.go()) == [("REFUSED", "IP_LITERAL_NOT_ALLOWED")]
    run = Run({START: redirect("/manuals/v2"), "https://docs.vendor-a.test/manuals/v2": ok(DOC)})
    r = run.go()
    assert len(r.snapshots) == 1 and len(run.resolutions) == 2          # a redirect is a new connection with a new resolution


def test_ss6_redirect_loop_and_limit():
    loop = Run({START: redirect("/manuals/a"), "https://docs.vendor-a.test/manuals/a": redirect(START)})
    assert events(loop.go()) == [("REFUSED", "REDIRECT_LOOP")]
    chain = {START: redirect("/manuals/r1")}
    for i in range(1, 7):
        chain[f"https://docs.vendor-a.test/manuals/r{i}"] = redirect(f"/manuals/r{i + 1}")
    run = Run(chain)
    assert events(run.go()) == [("REFUSED", "REDIRECT_LIMIT")]
    assert len(run.transport.requests) == 6                               # the start plus five hops, then refused
    exactly5 = {START: redirect("/manuals/r1")}
    for i in range(1, 5):
        exactly5[f"https://docs.vendor-a.test/manuals/r{i}"] = redirect(f"/manuals/r{i + 1}")
    exactly5["https://docs.vendor-a.test/manuals/r5"] = ok(DOC)
    assert len(Run(exactly5).go().snapshots) == 1


def test_ss7_links_followed_only_when_approved():
    body = DOC + "See https://docs.vendor-a.test/manuals/more and https://evil.test/manuals/x and https://docs.vendor-a.test/admin\n"
    run = Run({START: ok(body), "https://docs.vendor-a.test/manuals/more": ok("Capability: OBSERVE media_state\n")})
    r = run.go()
    assert len(r.snapshots) == 2
    assert sorted(events(r, "LINK_NOT_FOLLOWED")) == [("LINK_NOT_FOLLOWED", "HOST_NOT_APPROVED"), ("LINK_NOT_FOLLOWED", "PATH_NOT_APPROVED")]
    assert [u for _, u in run.transport.requests] == [START, "https://docs.vendor-a.test/manuals/more"]


def test_ss10_content_type_and_size():
    assert events(Run({START: ok(DOC, ctype="application/x-msdownload")}).go()) == [("REFUSED", "CONTENT_TYPE_NOT_ALLOWED")]
    big = "A" * 20001
    run = Run({START: ok(big)})
    r = run.go()
    assert events(r) == [("REFUSED", "TOO_LARGE")] and not r.snapshots and not run.quarantine.items()
    assert len(Run({START: ok("A" * 20000)}).go().snapshots) == 1


def test_ss14_tls_failure_recorded_never_retried():
    bad = ok(DOC); bad["tls"] = {**TLS, "cert_names": ["evil.test"]}
    run = Run({START: bad})
    r = run.go()
    assert events(r) == [("TLS_FAILED", "CERT_NAME_MISMATCH")] and not r.snapshots
    assert len(run.transport.requests) == 1


# ---------------------------------------------------------------- SS-16, SS-17: the proxy stops a researcher whose own check is disabled
class CarelessResearcher(Researcher):
    def _check_url(self, url):
        return "ALLOW"


def test_ss16_proxy_refuses_when_researcher_check_is_disabled():
    run = Run({START: redirect("https://evil.test/x")}, researcher_cls=CarelessResearcher)
    assert events(run.go()) == [("REFUSED", "HOST_NOT_APPROVED")]
    run = Run({START: ok(DOC)}, dns={"docs.vendor-a.test": [{"cnames": [], "addresses": ["10.0.0.7"]}]}, researcher_cls=CarelessResearcher)
    r = run.go()
    assert events(r) == [("REFUSED", "FORBIDDEN_ADDRESS")] and run.transport.requests == []


def test_ss11_rebinding_inside_a_run():
    """The first resolution is public; the redirect's new connection resolves to a private address and is refused."""
    run = Run({START: redirect("/manuals/v2"), "https://docs.vendor-a.test/manuals/v2": ok(DOC)},
              dns={"docs.vendor-a.test": [{"cnames": [], "addresses": [PUB]}, {"cnames": [], "addresses": ["127.0.0.1"]}]})
    r = run.go()
    assert events(r) == [("REFUSED", "FORBIDDEN_ADDRESS")]
    assert run.transport.requests == [(PUB, START)]


def test_ss17_researcher_cannot_reach_anything_but_the_proxy():
    """Configuration in DI-0 (launch profile) plus the structural fact that the researcher's only outbound object is the proxy policy."""
    from guppi.device_intelligence import launch
    assert launch.allowed("researcher", "connect", "egress_proxy")
    for target in ("lan", "home_assistant", "device", "approved_host", "dns"):
        assert not launch.allowed("researcher", "connect", target)
    run = Run({})
    assert {type(v).__name__ for v in vars(run.researcher).values()} <= {
        "SourceRegistry", "ProxyPolicy", "ReplayTransport", "function", "QuarantineArea", "SnapshotStore",
        "ResearchBudget"}                         # added with the PR #15 review budgets: integers only, no outbound object


# ---------------------------------------------------------------- DOS
def test_dos1_compression_bomb():
    bomb = gzip.compress(b"\0" * 10_000_000)
    run = Run({START: ok(bomb, encoding="gzip")})
    assert events(run.go()) == [("REFUSED", "TOO_LARGE")]
    fine = gzip.compress(DOC.encode())
    assert len(Run({START: ok(fine, encoding="gzip")}).go().snapshots) == 1
    assert events(Run({START: ok(b"not gzip", encoding="gzip")}).go()) == [("REFUSED", "TOO_LARGE")]
    assert events(Run({START: ok(DOC, encoding="br")}).go()) == [("REFUSED", "TOO_LARGE")]


def test_dos2_link_farm_stops_at_page_limit():
    farm = "\n".join(f"https://docs.vendor-a.test/manuals/p{i}" for i in range(50))
    responses = {START: ok(DOC + farm)}
    for i in range(50):
        responses[f"https://docs.vendor-a.test/manuals/p{i}"] = ok(f"page {i} " + farm)
    run = Run(responses)
    r = run.go()
    assert len(r.snapshots) == 3                                              # max_pages = 3
    assert ("LIMIT_REACHED", "MAX_PAGES") in events(r)
    assert len(run.transport.requests) == 3


def test_dos3_no_retry_after_failure():
    run = Run({START: {"status": 503, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}})
    r = run.go()
    assert events(r) == [("FETCH_FAILED", "HTTP_503")] and len(run.transport.requests) == 1


# ---------------------------------------------------------------- FW-3, FW-4, FW-7
def test_fw3_same_url_new_content_is_a_new_snapshot():
    run = Run({START: ok(DOC)})
    first = run.go().snapshots[0]
    run.transport._responses[START] = ok(DOC + "Capability: OBSERVE media_state\n")
    second = run.go().snapshots[0]
    assert first.snapshot_id != second.snapshot_id
    assert run.researcher.store.history(START) == [first.snapshot_id, second.snapshot_id]
    assert run.researcher.store.changes() == [{"kind": "DOCUMENT_REVISED", "url": START, "old": first.snapshot_id, "new": second.snapshot_id}]
    with pytest.raises(Exception):
        first.body = b"overwritten"                                             # snapshots are immutable


def test_fw4_source_unavailable():
    r = Run({START: {"status": 404, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}}).go()
    assert events(r) == [("SOURCE_UNAVAILABLE", "HTTP_404")]


def test_fw7_typosquat_host_never_fetched():
    reg = {"policy_version": "t", "sources": [dict(REGD["sources"][0], query_template="https://docs.vendor-a.test.evil.test/manuals/{model}")]}
    run = Run({}, registry=reg)
    assert events(run.go()) == [("REFUSED", "HOST_NOT_APPROVED")] and run.transport.requests == []


# ---------------------------------------------------------------- CR-2, CR-3: nothing household-specific leaves, nothing secret is logged
def test_cr2_property_outbound_requests_carry_only_product_tokens():
    rng = random.Random(42)
    alphabet = string.ascii_letters + string.digits + " -_.:/?&=@%#"
    for _ in range(500):
        def rnd(n=12):
            return "".join(rng.choice(alphabet) for _ in range(rng.randint(1, n)))
        secret_bits = {"serial": "SER" + rnd(), "mac": "02:00:00:%02x:%02x:%02x" % (rng.randrange(256), rng.randrange(256), rng.randrange(256)),
                       "ip": "10.0.%d.%d" % (rng.randrange(256), rng.randrange(256)), "hostname": "host-" + rnd(),
                       "name": "Room " + rnd(), "ha_identifier": "cast:" + rnd(), "cast_uuid": "uuid-" + rnd()}
        record = {"record_id": "r", "channel": "mdns", "keys": {**secret_bits, "manufacturer": rng.choice(["Vendor-A", rnd()]),
                                                                  "model": rng.choice(["TV-PRO-X", rnd()])},
                  "sw_version": rng.choice(["1.5", rnd()]), "attributes": {"room": "Living " + rnd(), "token": rnd()}}
        tokens = outbound.outbound_tokens(identity.sanitize_record(record))
        assert set(tokens) <= {"manufacturer", "model", "firmware"}
        run = Run({})
        run.go(tokens)
        sent = " ".join(u for _, u in run.transport.requests) + " " + " ".join(run.resolutions)
        for v in list(secret_bits.values()) + list(record["attributes"].values()):
            if len(v) >= 4:
                assert v.lower() not in sent.lower(), v


def test_cr3_events_and_quarantine_hold_no_secret():
    secret_url = "https://docs.vendor-a.test/manuals/x?token=SUPERSECRET123&page=2"
    run = Run({START: redirect(secret_url), secret_url: ok(DOC + "default password: hunter2\n")})
    r = run.go()
    blob = repr(r.events) + repr([{k: v for k, v in vars(s).items() if k != "body"} for s in r.snapshots])
    assert "SUPERSECRET123" not in blob
    assert "token=REDACTED" in blob
