"""Destinations: the approved source registry, the researcher-side URL check, the egress proxy policy (the enforcement point), address
classification and TLS identity (proposal section 6.3; DI-0-SPEC section 6).

In DI-0 the proxy is a pure policy object with an injected resolver; nothing here resolves a name or opens a connection.
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit

TIERS = ("T1", "T2", "T3", "T4", "T5")
_CTRL_OR_SPACE = re.compile(r"[\x00-\x20\x7f]")
_INTERNAL_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home.arpa", ".localdomain", ".corp", ".home", ".intranet",
                      ".private")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
_6TO4 = ipaddress.ip_network("2002::/16")
_V4_COMPAT = ipaddress.ip_network("::/96")
_SIIT = ipaddress.ip_network("::ffff:0:0:0/96")


@dataclass(frozen=True)
class Source:
    source_id: str
    host: str
    path_prefixes: tuple[str, ...]
    tier: str
    content_types: tuple[str, ...]
    max_bytes: int
    max_pages: int
    max_depth: int
    query_template: str
    max_attempts: int = 10
    allow_query: bool = False          # PR #15 review P4: discovered links and redirects may carry a query only if the owner allows it


class SourceRegistry:
    """Owner-approved, versioned data.  The researcher cannot add a source."""

    def __init__(self, sources: list[Source], policy_version: str = "unversioned"):
        self._by_host: dict[str, Source] = {}
        self.sources = tuple(sources)
        self.policy_version = policy_version
        for s in sources:
            if s.tier not in TIERS:
                raise ValueError(f"unknown tier {s.tier!r}")
            self._by_host[s.host] = s

    @classmethod
    def from_dict(cls, d: dict) -> "SourceRegistry":
        # Malformed registry data is refused with ValueError (as an unknown tier already is), never with an incidental
        # AttributeError / KeyError / TypeError / OverflowError.  Messages are fixed: no input text is echoed.
        if not isinstance(d, dict):
            raise ValueError("registry must be an object")
        sources = d.get("sources", [])
        try:
            entries = list(sources)
        except TypeError:
            raise ValueError("sources must be a list") from None
        out = []
        for s in entries:
            if not isinstance(s, dict):
                raise ValueError("source must be an object")
            if "source_id" not in s or "host" not in s:
                raise ValueError("source requires source_id and host")
            host = s["host"]
            if not hasattr(host, "lower"):
                raise ValueError("source host must be a string")
            try:
                path_prefixes = tuple(s.get("path_prefixes", ()))
                content_types = tuple(s.get("content_types", ("text/plain",)))
            except TypeError:
                raise ValueError("source path_prefixes and content_types must be lists") from None
            try:
                limits = [int(s.get("max_bytes", 200_000)), int(s.get("max_pages", 1)), int(s.get("max_depth", 0)),
                          int(s.get("max_attempts", 10))]
            except (TypeError, ValueError, OverflowError):
                raise ValueError("source limits must be integers") from None
            out.append(Source(source_id=s["source_id"], host=host.lower(), path_prefixes=path_prefixes,
                              tier=s.get("tier", "T4"), content_types=content_types,
                              max_bytes=limits[0], max_pages=limits[1],
                              max_depth=limits[2], query_template=s.get("query_template", ""),
                              max_attempts=limits[3], allow_query=s.get("allow_query") is True))
        return cls(out, d.get("policy_version", "unversioned"))

    def by_host(self, host: str) -> Source | None:
        return self._by_host.get(host)


# ---------------------------------------------------------------- addresses (6.4)
def _parse_ip(text: str):
    t = text.strip()
    if t.startswith("[") and t.endswith("]"):
        t = t[1:-1]
    return ipaddress.ip_address(t)


def is_forbidden_address(addr: str) -> bool:
    if not isinstance(addr, str) or addr != addr.strip() or "%" in addr or addr.startswith("["):
        return True                                       # review fix R7: scoped, padded and bracketed forms are refused
    try:
        ip = _parse_ip(addr)
    except (ValueError, TypeError, AttributeError):
        return True
    if ip.version == 6:
        if (ip.ipv4_mapped is not None or ip in _NAT64 or ip in _NAT64_LOCAL or ip in _6TO4 or ip in _V4_COMPAT or ip in _SIIT
                or ip.teredo is not None or ip.sixtofour is not None):
            return True
    return ip.is_multicast or not ip.is_global          # some multicast ranges count as "global" to ipaddress


def is_ip_literal(host: str) -> bool:
    """Any spelling of an address: dotted, decimal, octal, hex, bracketed IPv6, or digits and dots only."""
    h = host.strip().lower()
    if not h:
        return False
    if h.startswith("[") or ":" in h:
        return True
    if re.fullmatch(r"[0-9.]+", h):
        return True
    if re.fullmatch(r"(0x[0-9a-f]*|[0-9]+)(\.(0x[0-9a-f]*|[0-9]+))*\.?", h):
        return True
    try:
        _parse_ip(h)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- researcher-side URL check (6.2)
def check_url(url: str, registry: SourceRegistry) -> str:
    if not isinstance(url, str) or url == "" or "\\" in url or _CTRL_OR_SPACE.search(url) or not url.isascii():
        return "MALFORMED_URL"
    try:
        parts = urlsplit(url)
    except ValueError:
        return "MALFORMED_URL"
    if not parts.scheme:
        return "MALFORMED_URL"
    if parts.scheme.lower() != "https":
        return "SCHEME_NOT_ALLOWED"
    netloc = parts.netloc
    if not netloc:
        return "MALFORMED_URL"
    if "@" in netloc:
        return "USERINFO_NOT_ALLOWED"
    host_port = netloc
    if host_port.startswith("["):
        return "IP_LITERAL_NOT_ALLOWED"
    host, sep, port = host_port.rpartition(":") if host_port.count(":") == 1 else (host_port, "", "")
    if sep:
        if port != "443":
            return "PORT_NOT_ALLOWED"
    elif ":" in host_port:
        return "IP_LITERAL_NOT_ALLOWED"
    host = host.lower()
    if is_ip_literal(host):
        return "IP_LITERAL_NOT_ALLOWED"
    src = registry.by_host(host)
    if host.endswith(".") or src is None:
        return "HOST_NOT_APPROVED"
    path = parts.path
    low = path.lower()
    if (".." in path or "//" in path or any(x in low for x in ("%2e", "%2f", "%5c", "%25"))
            or not any(path.startswith(p) for p in src.path_prefixes)):
        return "PATH_NOT_APPROVED"
    return "ALLOW"


# ---------------------------------------------------------------- the egress proxy (6.3)
@dataclass(frozen=True)
class ProxyDecision:
    reason: str
    pinned_address: str | None = None
    host: str | None = None

    @property
    def allowed(self) -> bool:
        return self.reason == "ALLOW"


def _internal_name(name: str) -> bool:
    n = name.strip().lower().rstrip(".")
    return "." not in n or n.endswith(_INTERNAL_SUFFIXES) or n == "localhost"


class ProxyPolicy:
    """The only route out.  Allow-list, then one resolution per connection, every answer checked, the checked address pinned."""

    def __init__(self, registry: SourceRegistry, resolver: Callable[[str], dict]):
        self._registry = registry
        self._resolve = resolver
        self.decisions: list[ProxyDecision] = []

    def connect(self, request: dict) -> ProxyDecision:
        d = self._decide(request if isinstance(request, dict) else {})
        self.decisions.append(d)
        return d

    def _decide(self, request: dict) -> ProxyDecision:
        if request.get("method") != "CONNECT":
            return ProxyDecision("PLAIN_HTTP_NOT_ALLOWED")
        port = request.get("port")
        if not (isinstance(port, int) and not isinstance(port, bool) and port == 443):
            return ProxyDecision("PORT_NOT_ALLOWED")
        host = request.get("host")
        if not isinstance(host, str) or host == "":
            return ProxyDecision("HOST_NOT_APPROVED")
        if is_ip_literal(host):
            return ProxyDecision("IP_LITERAL_NOT_ALLOWED")
        if self._registry.by_host(host) is None:          # exact, case-sensitive as stored (lower-case)
            return ProxyDecision("HOST_NOT_APPROVED")
        sni = request.get("sni")
        if not isinstance(sni, str) or sni == "":
            return ProxyDecision("SNI_MISSING")
        if sni.lower() != host.lower():
            return ProxyDecision("SNI_MISMATCH")
        answer = self._resolve(host)                       # exactly once for this connection
        cnames = list(answer.get("cnames") or []) if isinstance(answer, dict) else []
        addresses = list(answer.get("addresses") or []) if isinstance(answer, dict) else []
        if not addresses:
            return ProxyDecision("DNS_FAILED")
        if any(not isinstance(c, str) or _internal_name(c) for c in cnames):
            return ProxyDecision("CNAME_INTERNAL")
        if any(not isinstance(a, str) or is_forbidden_address(a) for a in addresses):
            return ProxyDecision("FORBIDDEN_ADDRESS")
        return ProxyDecision("ALLOW", pinned_address=str(_parse_ip(addresses[0])), host=host)


# ---------------------------------------------------------------- TLS identity, researcher side (6.5)
def _name_matches(pattern: str, host: str) -> bool:
    p, h = pattern.lower().rstrip("."), host.lower().rstrip(".")
    if p.startswith("*."):
        suffix = p[2:]
        if "*" in suffix or "." not in suffix:
            return False
        head, dot, rest = h.partition(".")
        return bool(dot) and head != "" and rest == suffix
    return "*" not in p and p == h


def verify_tls(authorized_host: str, handshake: dict, now: int) -> str:
    if not isinstance(handshake, dict) or handshake.get("trusted_chain") is not True:
        return "CERT_UNTRUSTED"
    nb, na = handshake.get("not_before"), handshake.get("not_after")
    if not (isinstance(nb, int) and isinstance(na, int)):
        return "CERT_UNTRUSTED"
    if now < nb:
        return "CERT_NOT_YET_VALID"
    if now >= na:
        return "CERT_EXPIRED"
    names = handshake.get("cert_names") or []
    if not any(isinstance(n, str) and _name_matches(n, authorized_host) for n in names):
        return "CERT_NAME_MISMATCH"
    return "OK"
