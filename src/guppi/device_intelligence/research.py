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
from urllib.parse import urldefrag, urljoin, urlsplit

from .netpolicy import ProxyPolicy, SourceRegistry, check_url, verify_tls
from .outbound import fill_template
from .snapshots import Snapshot, SnapshotStore
from .textscan import redact_url

REDIRECTS = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5
_LINK = re.compile(r"https://[^\s\"'<>)\]]+")
# redact_url (textscan) backtracks quadratically on some hostile spellings, and a redirect Location is not bounded by any response
# limit.  The source checks have no length limit, so an approved URL can be longer than this.  Such a URL is refused before it is
# fetched (URL_TOO_LONG): recording it by its length only would give distinct URLs of the same length one shared identity.  Any
# refused or logged URL longer than this is still recorded by its length only, never echoed.
_MAX_RECORDED_URL = 4096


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
    attempts: int = 0
    bytes_stored: int = 0


@dataclass(frozen=True)
class ResearchBudget:
    """Work bounds independent of how many pages succeed (PR #15 review P2).  An *attempt* is one connection request to the proxy,
    including each redirect hop and each refused or failed request."""
    max_attempts_per_source: int = 10
    max_total_attempts: int = 50
    max_queue_per_source: int = 50
    max_links_per_document: int = 200
    max_total_bytes: int = 2_000_000
    max_seconds: int = 300


class _StopSource(Exception):
    pass


class _StopAll(Exception):
    pass


class Researcher:
    def __init__(self, registry: SourceRegistry, proxy: ProxyPolicy, transport: ReplayTransport, clock: Callable[[], int],
                 quarantine, store: SnapshotStore | None = None, budget: ResearchBudget = ResearchBudget()):
        self._registry = registry
        self._proxy = proxy
        self._transport = transport
        self._clock = clock
        self._quarantine = quarantine
        self._budget = budget
        self.store = store if store is not None else SnapshotStore()

    def _check_url(self, url: str) -> str:
        return check_url(url, self._registry)

    def research(self, subject_id: str, tokens: dict[str, str]) -> ResearchResult:
        result = ResearchResult()
        self._last_seen = None
        try:
            self._started = self._read_clock(result, None)
        except _StopAll:
            return result
        self._attempted: set[str] = set()                # review F10: a URL is requested at most once per run, across sources
        for src in self._registry.sources:
            try:
                start = fill_template(src.query_template, tokens)
            except (TypeError, ValueError):              # tokens or a template that cannot form a request: nothing is sent
                start = None
            if start is None:
                result.events.append({"event": "SKIPPED", "reason": "MISSING_TOKEN", "source_id": src.source_id})
                continue
            try:
                self._crawl(subject_id, src, start, result)
            except _StopSource:
                continue
            except _StopAll:
                break
        return result

    def _limit(self, result, reason, src, scope):
        result.events.append({"event": "LIMIT_REACHED", "reason": reason, "source_id": src.source_id if src else None})
        raise scope

    def _read_clock(self, result, src) -> int:
        """Every clock reading is checked: a non-number (CLOCK_INVALID) or a reading earlier than one already seen
        (CLOCK_REGRESSION, review F8 and re-check G7) stops the run."""
        now = self._clock()
        if not isinstance(now, (int, float)) or isinstance(now, bool):
            self._limit(result, "CLOCK_INVALID", src, _StopAll())
        if self._last_seen is not None and now < self._last_seen:
            self._limit(result, "CLOCK_REGRESSION", src, _StopAll())
        self._last_seen = now
        return now

    def _spend_attempt(self, result, src, counter) -> None:
        """Called before every connection request: the budgets are checked before the attempt, never after."""
        now = self._read_clock(result, src)
        if now - self._started >= self._budget.max_seconds:
            self._limit(result, "TIME_BUDGET", src, _StopAll())
        if result.attempts >= self._budget.max_total_attempts:
            self._limit(result, "TOTAL_ATTEMPT_BUDGET", src, _StopAll())
        if counter[0] >= min(self._budget.max_attempts_per_source, src.max_attempts):
            self._limit(result, "ATTEMPT_BUDGET", src, _StopSource())
        counter[0] += 1
        result.attempts += 1

    def _query_allowed(self, url: str, src) -> bool:
        target = self._registry.by_host((urlsplit(url).hostname or "").lower()) or src
        return "?" not in url or target.allow_query      # review F11: an empty query ("?") is still a query

    def _crawl(self, subject_id, src, start, result) -> None:
        self._not_queued = 0
        try:
            self._crawl_inner(subject_id, src, start, result)
        finally:                                          # review F7: the summary survives another budget stopping the crawl
            if self._not_queued:
                result.events.append({"event": "LINK_NOT_QUEUED", "reason": "QUEUE_LIMIT", "source_id": src.source_id,
                                      "count": self._not_queued})
                result.events.append({"event": "LIMIT_REACHED", "reason": "QUEUE_LIMIT", "source_id": src.source_id})

    def _crawl_inner(self, subject_id, src, start, result) -> None:
        queue = [(start, 0)]
        visited: set[str] = set()
        queued: set[str] = {start}
        pages = 0
        counter = [0]
        while queue:
            url, depth = queue.pop(0)
            if url in visited:
                continue
            if pages >= src.max_pages:
                result.events.append({"event": "LIMIT_REACHED", "reason": "MAX_PAGES", "source_id": src.source_id,
                                      "url": _recorded_url(url)})
                break
            snap = self._fetch(subject_id, url, visited, result, src, counter)
            if snap is None:
                continue
            pages += 1
            if depth < src.max_depth:
                scanned = 0
                for m in _LINK.finditer(snap.text()):
                    scanned += 1
                    if scanned > self._budget.max_links_per_document:
                        result.events.append({"event": "LIMIT_REACHED", "reason": "LINKS_PER_DOCUMENT", "source_id": src.source_id,
                                              "url": _recorded_url(url)})
                        break
                    link, _frag = urldefrag(m.group(0))
                    if link in visited or link in queued:
                        continue
                    verdict = self._check_url(link)
                    if verdict == "ALLOW" and not self._query_allowed(link, src):
                        verdict = "QUERY_NOT_ALLOWED"
                    if verdict != "ALLOW":
                        result.events.append({"event": "LINK_NOT_FOLLOWED", "reason": verdict, "source_id": src.source_id,
                                              "url": _recorded_url(link)})
                        continue
                    if len(queue) >= self._budget.max_queue_per_source:
                        self._not_queued += 1
                        continue
                    queue.append((link, depth + 1))
                    queued.add(link)
            elif _LINK.search(snap.text()):
                result.events.append({"event": "LIMIT_REACHED", "reason": "MAX_DEPTH", "source_id": src.source_id,
                                      "url": _recorded_url(url)})

    def _refuse(self, result, event, reason, url):
        result.events.append({"event": event, "reason": reason, "url": _recorded_url(url)})
        return None

    def _fetch(self, subject_id, url, visited, result, src, counter) -> Snapshot | None:
        hops = 0
        while True:
            visited.add(url)
            verdict = self._check_url(url)
            if verdict != "ALLOW":
                return self._refuse(result, "REFUSED", verdict, url)
            if hops and not self._query_allowed(url, src):
                return self._refuse(result, "REFUSED", "QUERY_NOT_ALLOWED", url)
            if len(url) > _MAX_RECORDED_URL:              # PR #71 review M1: never fetch what cannot be recorded distinctly
                return self._refuse(result, "REFUSED", "URL_TOO_LONG", url)
            host = (urlsplit(url).hostname or "").lower()
            if _canon(url) in self._attempted:            # re-check G6: one resource, however it is spelled
                return self._refuse(result, "REFUSED", "ALREADY_ATTEMPTED", url)
            self._spend_attempt(result, src, counter)
            self._attempted.add(_canon(url))
            decision = self._proxy.connect({"method": "CONNECT", "host": host, "port": 443, "sni": host})
            if not decision.allowed:
                return self._refuse(result, "REFUSED", decision.reason, url)
            resp = self._transport.fetch(decision.pinned_address, url)
            if not isinstance(resp, dict):               # a transport answer that is not a response is a failed fetch
                return self._refuse(result, "FETCH_FAILED", "MALFORMED_RESPONSE", url)
            now = self._read_clock(result, src)
            tls = verify_tls(host, resp.get("tls"), now)
            if tls != "OK":
                return self._refuse(result, "TLS_FAILED", tls, url)
            status = resp.get("status")
            if status in REDIRECTS:
                headers = resp.get("headers")
                location = headers.get("location") if isinstance(headers, dict) else None
                if not isinstance(location, str):
                    return self._refuse(result, "FETCH_FAILED", "REDIRECT_WITHOUT_LOCATION", url)
                hops += 1
                if hops > MAX_REDIRECTS:
                    return self._refuse(result, "REFUSED", "REDIRECT_LIMIT", url)
                try:
                    url = urldefrag(urljoin(url, location))[0]
                except ValueError:                        # re-check G5: a malformed Location never escapes research()
                    return self._refuse(result, "REFUSED", "MALFORMED_URL", url)
                if url in visited:
                    return self._refuse(result, "REFUSED", "REDIRECT_LOOP", url)
                continue
            if status in (404, 410):
                return self._refuse(result, "SOURCE_UNAVAILABLE", f"HTTP_{status}", url)
            if status != 200:
                return self._refuse(result, "FETCH_FAILED", f"HTTP_{status}", url)
            target = self._registry.by_host(host)
            ctype = str(resp.get("content_type", "")).split(";")[0].strip().lower()
            if ctype not in target.content_types:
                return self._refuse(result, "REFUSED", "CONTENT_TYPE_NOT_ALLOWED", url)
            body = _bounded_body(resp, target.max_bytes)
            if body is None:
                return self._refuse(result, "REFUSED", "TOO_LARGE", url)
            if result.bytes_stored + len(body) > self._budget.max_total_bytes:
                self._limit(result, "BYTE_BUDGET", src, _StopAll())
            result.bytes_stored += len(body)
            if not isinstance(now, int):                 # canonical JSON carries no floats: a float clock cannot stamp a retrieval
                return self._refuse(result, "FETCH_FAILED", "CLOCK_INVALID", url)
            snap = Snapshot.create(url=_recorded_url(url), source_id=target.source_id, tier=target.tier, body=body,
                                   content_type=ctype, retrieved_at=now, policy_version=self._registry.policy_version)
            self.store.put(snap)
            self._quarantine.write({"type": "snapshot", "subject_id": subject_id, "snapshot": snap})
            result.snapshots.append(snap)
            result.events.append({"event": "FETCHED", "source_id": target.source_id, "url": snap.url, "snapshot_id": snap.snapshot_id})
            return snap


def _recorded_url(url: str) -> str:
    """The URL as events and snapshots record it: credentials redacted, or its length only when it is too long to record safely."""
    if isinstance(url, str) and len(url) > _MAX_RECORDED_URL:
        return f"<URL of {len(url)} characters not recorded>"
    return redact_url(url)


def _canon(url: str) -> str:
    """One spelling per resource: scheme and host lower-cased, the default port dropped, fragment removed."""
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower()
        port = p.port
    except ValueError:
        return url
    netloc = host if port in (None, 443) else f"{host}:{port}"
    return f"{p.scheme.lower()}://{netloc}{p.path}" + (f"?{p.query}" if "?" in url.split("#", 1)[0] else "")


def _bounded_body(resp: dict, max_bytes: int) -> bytes | None:
    raw = resp.get("body", b"")
    if isinstance(raw, str):
        try:
            data = raw.encode("utf-8")
        except UnicodeEncodeError:                        # lone surrogates: not a document
            return None
    elif isinstance(raw, (bytes, bytearray, memoryview)):
        data = bytes(raw)
    else:                                                 # a body that is not text or bytes is not a document
        return None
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
