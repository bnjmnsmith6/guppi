"""The bounded documentation researcher with a replay-only fetcher (proposal section 6; DI-0-SPEC section 7).

The researcher builds requests only from the approved registry and the normalized outbound tokens, asks the egress proxy for every
connection (a redirect is a new connection), verifies TLS against the host the proxy authorized, bounds every response, and writes
immutable snapshots into the quarantine area.  It has no reference to the registrar, holds no credential and cannot run anything.
The only transport in DI-0 is ``ReplayTransport``, which serves recorded fixtures and never touches a network.
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urljoin, urlsplit

from .netpolicy import ProxyPolicy, SourceRegistry, check_url, verify_tls
from .outbound import fill_template
from .snapshots import Snapshot, SnapshotStore
from .textscan import redact_url

REDIRECTS = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5
_LINK = re.compile(r"https://[^\s\"'<>)\]]+")


class ReplayTransport:
    """Serves recorded responses: ``{"responses": {url: {"status", "content_type", "body", "encoding", "headers", "tls"}}}``."""

    def __init__(self, recordings: dict):
        self._responses = dict(recordings.get("responses", {}))
        self.requests: list[tuple[str, str]] = []

    def fetch(self, pinned_address: str, url: str) -> dict:
        self.requests.append((pinned_address, url))
        r = self._responses.get(url)
        return dict(r) if r is not None else {"status": 599, "error": "NO_RECORDING"}


@dataclass
class ResearchResult:
    snapshots: list[Snapshot] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)


class Researcher:
    def __init__(self, registry: SourceRegistry, proxy: ProxyPolicy, transport: ReplayTransport, clock: Callable[[], int],
                 quarantine, store: SnapshotStore | None = None):
        self._registry = registry
        self._proxy = proxy
        self._transport = transport
        self._clock = clock
        self._quarantine = quarantine
        self.store = store if store is not None else SnapshotStore()

    def _check_url(self, url: str) -> str:
        return check_url(url, self._registry)

    def research(self, subject_id: str, tokens: dict[str, str]) -> ResearchResult:
        result = ResearchResult()
        for src in self._registry.sources:
            start = fill_template(src.query_template, tokens)
            if start is None:
                result.events.append({"event": "SKIPPED", "reason": "MISSING_TOKEN", "source_id": src.source_id})
                continue
            self._crawl(subject_id, src, start, result)
        return result

    def _crawl(self, subject_id, src, start, result) -> None:
        queue = [(start, 0)]
        visited: set[str] = set()
        pages = 0
        while queue:
            url, depth = queue.pop(0)
            if url in visited:
                continue
            if pages >= src.max_pages:
                result.events.append({"event": "LIMIT_REACHED", "reason": "MAX_PAGES", "source_id": src.source_id, "url": redact_url(url)})
                break
            snap = self._fetch(subject_id, url, visited, result)
            if snap is None:
                continue
            pages += 1
            if depth < src.max_depth:
                for link in _LINK.findall(snap.text()):
                    if link in visited:
                        continue
                    if self._check_url(link) != "ALLOW":
                        result.events.append({"event": "LINK_NOT_FOLLOWED", "reason": check_url(link, self._registry),
                                              "source_id": src.source_id, "url": redact_url(link)})
                        continue
                    queue.append((link, depth + 1))
            elif _LINK.search(snap.text()):
                result.events.append({"event": "LIMIT_REACHED", "reason": "MAX_DEPTH", "source_id": src.source_id, "url": redact_url(url)})

    def _refuse(self, result, event, reason, url):
        result.events.append({"event": event, "reason": reason, "url": redact_url(url)})
        return None

    def _fetch(self, subject_id, url, visited, result) -> Snapshot | None:
        hops = 0
        while True:
            visited.add(url)
            verdict = self._check_url(url)
            if verdict != "ALLOW":
                return self._refuse(result, "REFUSED", verdict, url)
            host = (urlsplit(url).hostname or "").lower()
            decision = self._proxy.connect({"method": "CONNECT", "host": host, "port": 443, "sni": host})
            if not decision.allowed:
                return self._refuse(result, "REFUSED", decision.reason, url)
            resp = self._transport.fetch(decision.pinned_address, url)
            now = self._clock()
            tls = verify_tls(host, resp.get("tls"), now)
            if tls != "OK":
                return self._refuse(result, "TLS_FAILED", tls, url)
            status = resp.get("status")
            if status in REDIRECTS:
                location = (resp.get("headers") or {}).get("location")
                if not isinstance(location, str):
                    return self._refuse(result, "FETCH_FAILED", "REDIRECT_WITHOUT_LOCATION", url)
                hops += 1
                if hops > MAX_REDIRECTS:
                    return self._refuse(result, "REFUSED", "REDIRECT_LIMIT", url)
                url = urljoin(url, location)
                if url in visited:
                    return self._refuse(result, "REFUSED", "REDIRECT_LOOP", url)
                continue
            if status in (404, 410):
                return self._refuse(result, "SOURCE_UNAVAILABLE", f"HTTP_{status}", url)
            if status != 200:
                return self._refuse(result, "FETCH_FAILED", f"HTTP_{status}", url)
            src = self._registry.by_host(host)
            ctype = str(resp.get("content_type", "")).split(";")[0].strip().lower()
            if ctype not in src.content_types:
                return self._refuse(result, "REFUSED", "CONTENT_TYPE_NOT_ALLOWED", url)
            body = _bounded_body(resp, src.max_bytes)
            if body is None:
                return self._refuse(result, "REFUSED", "TOO_LARGE", url)
            snap = Snapshot.create(url=redact_url(url), source_id=src.source_id, tier=src.tier, body=body, content_type=ctype,
                                   retrieved_at=now, policy_version=self._registry.policy_version)
            self.store.put(snap)
            self._quarantine.write({"type": "snapshot", "subject_id": subject_id, "snapshot": snap})
            result.snapshots.append(snap)
            result.events.append({"event": "FETCHED", "source_id": src.source_id, "url": snap.url, "snapshot_id": snap.snapshot_id})
            return snap


def _bounded_body(resp: dict, max_bytes: int) -> bytes | None:
    raw = resp.get("body", b"")
    data = raw.encode("utf-8") if isinstance(raw, str) else bytes(raw)
    if resp.get("encoding") == "gzip":
        if len(data) > max_bytes:
            return None
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try:
            out = d.decompress(data, max_bytes + 1)
        except zlib.error:
            return None
        if len(out) > max_bytes or d.unconsumed_tail:
            return None
        if not d.eof or d.unused_data:                    # review fix R12: truncated or multi-member streams are refused
            return None
        return out
    if resp.get("encoding") not in (None, "identity"):
        return None
    return data if len(data) <= max_bytes else None
