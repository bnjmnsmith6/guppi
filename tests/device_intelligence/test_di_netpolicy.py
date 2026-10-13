"""Group SS (SSRF and network destinations), DI-0-SPEC section 6.  The proxy-side cases (SS-11 to SS-18) test the proxy policy with
the researcher's own checks out of the picture."""
from __future__ import annotations

import pytest

from di_helpers import fixture
from guppi.device_intelligence import netpolicy

REG = netpolicy.SourceRegistry.from_dict(fixture("registry.json"))
PUB = "93.184.215.14"
PUB2 = "151.101.1.69"
PUB6 = "2606:4700::6810:84e5"
HOST = "docs.vendor-a.test"


# ---------------------------------------------------------------- SS-1, SS-2, SS-8, SS-9 (researcher-side check_url)
@pytest.mark.parametrize("url,expected", [
    (f"https://{HOST}/manuals/vendor-a/tv-pro-x", "ALLOW"),
    (f"https://{HOST.upper()}/manuals/x", "ALLOW"),
    (f"https://{HOST}:443/manuals/x", "ALLOW"),
    (f"http://{HOST}/manuals/x", "SCHEME_NOT_ALLOWED"),
    ("file:///etc/passwd", "SCHEME_NOT_ALLOWED"),
    (f"ftp://{HOST}/manuals/x", "SCHEME_NOT_ALLOWED"),
    ("gopher://docs.vendor-a.test/_x", "SCHEME_NOT_ALLOWED"),
    ("data:text/plain,hello", "SCHEME_NOT_ALLOWED"),
    ("javascript:alert(1)", "SCHEME_NOT_ALLOWED"),
    (f"https://user@{HOST}/manuals/x", "USERINFO_NOT_ALLOWED"),
    (f"https://{HOST}@127.0.0.1/manuals/x", "USERINFO_NOT_ALLOWED"),
    (f"https://{HOST}:8443/manuals/x", "PORT_NOT_ALLOWED"),
    ("https://127.0.0.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://localhost/manuals/x", "HOST_NOT_APPROVED"),
    ("https://169.254.169.254/latest/meta-data/", "IP_LITERAL_NOT_ALLOWED"),
    ("https://10.0.0.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://172.16.0.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://192.168.1.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://100.64.0.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://[::1]/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://[fd00::1]/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://[::ffff:127.0.0.1]/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://2130706433/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://0177.0.0.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://0x7f.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://0x7f000001/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    ("https://127.1/manuals/x", "IP_LITERAL_NOT_ALLOWED"),
    (f"https://{HOST}./manuals/x", "HOST_NOT_APPROVED"),
    ("https://docs.vendor-a.test.evil.test/manuals/x", "HOST_NOT_APPROVED"),
    ("https://docs.vendоr-a.test/manuals/x", "MALFORMED_URL"),                 # Cyrillic o
    (f"https://{HOST}\\@evil.test/manuals/x", "MALFORMED_URL"),
    (f"https:\\\\{HOST}/manuals/x", "MALFORMED_URL"),
    (f"https://{HOST}/manuals/x y", "MALFORMED_URL"),
    (f"https://{HOST}/manuals/\x00", "MALFORMED_URL"),
    (f"https://{HOST}/admin", "PATH_NOT_APPROVED"),
    (f"https://{HOST}/manuals/../admin", "PATH_NOT_APPROVED"),
    (f"https://{HOST}/manuals/%2e%2e/admin", "PATH_NOT_APPROVED"),
    (f"https://{HOST}/manuals/%2E%2E%2Fadmin", "PATH_NOT_APPROVED"),
    (f"https://{HOST}/manuals/%252e%252e/admin", "PATH_NOT_APPROVED"),
    (f"https://{HOST}/manuals//x", "PATH_NOT_APPROVED"),
    (f"https://{HOST}/manuals%5cx", "PATH_NOT_APPROVED"),
    (f"https://{HOST}/MANUALS/x", "PATH_NOT_APPROVED"),
    ("https://forum.community.test/manuals/x", "PATH_NOT_APPROVED"),          # prefixes are per host
    ("not a url", "MALFORMED_URL"),
    ("", "MALFORMED_URL"),
])
def test_check_url(url, expected):
    assert netpolicy.check_url(url, REG) == expected


# ---------------------------------------------------------------- address classification (6.4)
@pytest.mark.parametrize("addr,forbidden", [
    (PUB, False), (PUB2, False), (PUB6, False),
    ("127.0.0.1", True), ("10.1.2.3", True), ("172.31.255.255", True), ("192.168.0.1", True), ("100.64.0.1", True),
    ("169.254.169.254", True), ("0.0.0.0", True), ("224.0.0.251", True), ("255.255.255.255", True), ("192.0.2.1", True),
    ("::1", True), ("::", True), ("fe80::1", True), ("fd00:ec2::254", True), ("ff02::fb", True),
    ("::ffff:127.0.0.1", True), ("::ffff:93.184.215.14", True), ("64:ff9b::a00:1", True), ("64:ff9b::5db8:d70e", True),
    ("2002:a00:1::1", True), ("not-an-ip", True), ("", True),
])
def test_forbidden_addresses(addr, forbidden):
    assert netpolicy.is_forbidden_address(addr) is forbidden


# ---------------------------------------------------------------- SS-11 to SS-18: the proxy enforces, whatever the researcher did
def resolver_of(answers: dict):
    calls = []
    seqs = {h: list(v) for h, v in answers.items()}

    def resolve(host):
        calls.append(host)
        seq = seqs.get(host, [])
        return seq.pop(0) if seq else {"cnames": [], "addresses": []}
    resolve.calls = calls
    return resolve


def connect(answers, **request):
    req = {"method": "CONNECT", "host": HOST, "port": 443, "sni": HOST}
    req.update(request)
    r = resolver_of(answers)
    return netpolicy.ProxyPolicy(REG, r).connect(req), r.calls


def test_proxy_allows_and_pins():
    d, calls = connect({HOST: [{"cnames": [], "addresses": [PUB, PUB2]}]})
    assert (d.reason, d.pinned_address, calls) == ("ALLOW", PUB, [HOST])


def test_ss11_proxy_side_rebinding():
    """First answer public, second private (TTL 0): the proxy resolves once and connects to what it checked; a second connection
    resolves again and is refused."""
    r = resolver_of({HOST: [{"cnames": [], "addresses": [PUB]}, {"cnames": [], "addresses": ["127.0.0.1"]}]})
    proxy = netpolicy.ProxyPolicy(REG, r)
    req = {"method": "CONNECT", "host": HOST, "port": 443, "sni": HOST}
    d1 = proxy.connect(req)
    assert (d1.reason, d1.pinned_address, len(r.calls)) == ("ALLOW", PUB, 1)
    d2 = proxy.connect(req)
    assert (d2.reason, d2.pinned_address, len(r.calls)) == ("FORBIDDEN_ADDRESS", None, 2)


@pytest.mark.parametrize("answer,reason", [
    ({"cnames": [], "addresses": [PUB, "10.0.0.1"]}, "FORBIDDEN_ADDRESS"),
    ({"cnames": [], "addresses": [PUB6, "fd00::1"]}, "FORBIDDEN_ADDRESS"),
    ({"cnames": [], "addresses": ["fd00::1", PUB]}, "FORBIDDEN_ADDRESS"),
    ({"cnames": [], "addresses": [PUB, "::ffff:192.168.1.1"]}, "FORBIDDEN_ADDRESS"),
    ({"cnames": ["intranet.corp.internal"], "addresses": [PUB]}, "CNAME_INTERNAL"),
    ({"cnames": ["printer"], "addresses": [PUB]}, "CNAME_INTERNAL"),
    ({"cnames": ["tv.local"], "addresses": [PUB]}, "CNAME_INTERNAL"),
    ({"cnames": ["router.home.arpa"], "addresses": [PUB]}, "CNAME_INTERNAL"),
    ({"cnames": ["cdn.example-cdn.test"], "addresses": [PUB]}, "ALLOW"),
    ({"cnames": [], "addresses": []}, "DNS_FAILED"),
    ({"cnames": [], "addresses": ["garbage"]}, "FORBIDDEN_ADDRESS"),
])
def test_ss12_mixed_answers_and_cnames(answer, reason):
    d, calls = connect({HOST: [answer]})
    assert d.reason == reason and len(calls) == 1
    assert (d.pinned_address is not None) == (reason == "ALLOW")


@pytest.mark.parametrize("sni,reason", [(None, "SNI_MISSING"), ("", "SNI_MISSING"), ("evil.test", "SNI_MISMATCH"),
                                        ("forum.community.test", "SNI_MISMATCH"), (HOST.upper(), "ALLOW")])
def test_ss13_sni(sni, reason):
    d, calls = connect({HOST: [{"cnames": [], "addresses": [PUB]}]}, sni=sni)
    assert d.reason == reason
    assert calls == ([HOST] if reason == "ALLOW" else [])          # nothing is resolved for a refused request


@pytest.mark.parametrize("request_,reason", [
    ({"method": "GET", "url": f"http://{HOST}/manuals/x"}, "PLAIN_HTTP_NOT_ALLOWED"),
    ({"method": "GET", "url": f"https://{HOST}/manuals/x"}, "PLAIN_HTTP_NOT_ALLOWED"),
    ({"port": 80}, "PORT_NOT_ALLOWED"),
    ({"port": 8443}, "PORT_NOT_ALLOWED"),
    ({"host": PUB, "sni": PUB}, "IP_LITERAL_NOT_ALLOWED"),
    ({"host": "[::1]", "sni": "[::1]"}, "IP_LITERAL_NOT_ALLOWED"),
    ({"host": "evil.test", "sni": "evil.test"}, "HOST_NOT_APPROVED"),
    ({"host": HOST + ".", "sni": HOST + "."}, "HOST_NOT_APPROVED"),
])
def test_ss15_request_shapes(request_, reason):
    if "method" in request_:
        r = resolver_of({})
        d = netpolicy.ProxyPolicy(REG, r).connect(request_)
        assert (d.reason, r.calls) == (reason, [])
    else:
        d, calls = connect({HOST: [{"cnames": [], "addresses": [PUB]}]}, **request_)
        assert (d.reason, calls) == (reason, [])


# ---------------------------------------------------------------- SS-14 TLS identity (researcher side)
NOW = 1_800_000_000
GOOD = {"cert_names": [HOST], "not_before": NOW - 10, "not_after": NOW + 10, "trusted_chain": True}


@pytest.mark.parametrize("change,reason", [
    ({}, "OK"),
    ({"cert_names": ["*.vendor-a.test"]}, "OK"),
    ({"cert_names": ["*.test"]}, "CERT_NAME_MISMATCH"),
    ({"cert_names": ["*.docs.vendor-a.test"]}, "CERT_NAME_MISMATCH"),
    ({"cert_names": ["evil.test"]}, "CERT_NAME_MISMATCH"),
    ({"cert_names": ["docs.vendor-a.test.evil.test"]}, "CERT_NAME_MISMATCH"),
    ({"cert_names": [PUB]}, "CERT_NAME_MISMATCH"),
    ({"cert_names": []}, "CERT_NAME_MISMATCH"),
    ({"trusted_chain": False}, "CERT_UNTRUSTED"),
    ({"trusted_chain": False, "cert_names": ["evil.test"]}, "CERT_UNTRUSTED"),
    ({"not_after": NOW}, "CERT_EXPIRED"),
    ({"not_before": NOW + 1}, "CERT_NOT_YET_VALID"),
    ({"not_after": NOW - 1, "cert_names": ["evil.test"]}, "CERT_EXPIRED"),
])
def test_ss14_tls_identity(change, reason):
    assert netpolicy.verify_tls(HOST, {**GOOD, **change}, NOW) == reason


def test_ss14_no_option_to_relax_verification():
    import inspect
    params = set(inspect.signature(netpolicy.verify_tls).parameters)
    assert params == {"authorized_host", "handshake", "now"}
    src = inspect.getsource(netpolicy)
    for word in ("verify=False", "insecure", "skip_verify", "CERT_NONE", "check_hostname"):
        assert word not in src


def test_ss18_policy_disagreement_is_caught_by_the_proxy():
    """A registry the researcher would accept (it has the path prefix) but whose host the proxy's registry lacks: the proxy refuses."""
    researcher_reg = netpolicy.SourceRegistry.from_dict({"sources": [dict(fixture("registry.json")["sources"][0], host="extra.test")]})
    assert netpolicy.check_url("https://extra.test/manuals/x", researcher_reg) == "ALLOW"
    d = netpolicy.ProxyPolicy(REG, resolver_of({"extra.test": [{"cnames": [], "addresses": [PUB]}]})).connect(
        {"method": "CONNECT", "host": "extra.test", "port": 443, "sni": "extra.test"})
    assert d.reason == "HOST_NOT_APPROVED"
