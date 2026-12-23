"""Immutable documentation snapshots and their store (proposal section 5.4; DI-0-SPEC 7, 10)."""
from __future__ import annotations

from dataclasses import dataclass, replace

from .canonical import digest, sha256_hex


def _plain_str(x):
    return str.__str__(x) if isinstance(x, str) and type(x) is not str else x


def _plain_body(body):
    """The real bytes of a bytes-like body; ``bytes(body)`` would honour a subclass ``__bytes__``."""
    if type(body) is bytes:
        return body
    if isinstance(body, (bytes, bytearray, memoryview)):
        return memoryview(body).tobytes()
    raise TypeError("body must be bytes-like")


def _plain_retrieved_at(t):
    """The exact ``int`` value of ``retrieved_at``; an ``int`` subclass could override comparisons used by later readers."""
    if isinstance(t, bool):
        raise TypeError("retrieved_at must be an int")
    if type(t) is int:
        return t
    if isinstance(t, int):
        return int.__int__(t)
    return t


def _retrieval_id(content_id, url, source_id, tier, content_type, retrieved_at, policy_version) -> str:
    return digest({"content_id": content_id, "url": url, "source_id": source_id, "tier": tier, "content_type": content_type,
                   "retrieved_at": retrieved_at, "policy_version": policy_version})


@dataclass(frozen=True)
class Snapshot:
    """One retrieval of a document.  ``content_id`` addresses the bytes; ``snapshot_id`` identifies this retrieval (content, URL,
    source, tier, time, policy), so identical bytes from two sources stay two snapshots (PR #15 review P3)."""
    snapshot_id: str
    url: str
    source_id: str
    tier: str
    body: bytes
    content_type: str
    retrieved_at: int
    policy_version: str
    content_id: str = ""

    @classmethod
    def create(cls, *, url: str, source_id: str, tier: str, body: bytes, content_type: str, retrieved_at: int,
               policy_version: str) -> "Snapshot":
        body = _plain_body(body)
        retrieved_at = _plain_retrieved_at(retrieved_at)
        content_id = sha256_hex(body)
        retrieval = _retrieval_id(content_id, url, source_id, tier, content_type, retrieved_at, policy_version)
        return cls(retrieval, url, source_id, tier, body, content_type, retrieved_at, policy_version, content_id)

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


def _checked(snap: Snapshot) -> Snapshot:
    """Return ``snap`` with plain ``str`` identifiers after checking ``content_id`` and ``snapshot_id`` against its contents."""
    if not isinstance(snap, Snapshot):
        raise ValueError("not a snapshot")
    try:
        body = _plain_body(snap.body)
        content_id = sha256_hex(body)
        fields = [_plain_str(x) for x in (snap.snapshot_id, snap.url, snap.source_id, snap.tier, snap.content_type,
                                          snap.policy_version, snap.content_id)]
        snapshot_id, url, source_id, tier, content_type, policy_version, stored_content_id = fields
        retrieved_at = _plain_retrieved_at(snap.retrieved_at)
        if isinstance(retrieved_at, bool):
            raise TypeError("retrieved_at must be an int")
        retrieval = _retrieval_id(content_id, url, source_id, tier, content_type, retrieved_at, policy_version)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("snapshot contents cannot be checked") from None
    if stored_content_id != content_id or snapshot_id != retrieval:
        raise ValueError("snapshot ids do not match its contents")
    if (body is snap.body and snapshot_id is snap.snapshot_id and url is snap.url and source_id is snap.source_id
            and tier is snap.tier and content_type is snap.content_type and policy_version is snap.policy_version
            and type(snap.content_id) is str and type(snap.retrieved_at) is int):
        return snap                                          # already plain and consistent: keep the caller's object
    return replace(snap, snapshot_id=snapshot_id, url=url, source_id=source_id, tier=tier, body=body, content_type=content_type,
                   policy_version=policy_version, content_id=content_id, retrieved_at=retrieved_at)


class SnapshotStore:
    """Append-only.  Every retrieval is kept with its provenance; bytes are stored once per content id.  A different body at the
    same URL is a recorded revision; the same body fetched again is not.  Nothing is ever replaced."""

    def __init__(self) -> None:
        self._by_id: dict[str, Snapshot] = {}
        self._bodies: dict[str, bytes] = {}
        self._history: dict[str, list[str]] = {}
        self._changes: list[dict] = []

    def put(self, snap: Snapshot) -> bool:
        """Store a retrieval; ``True`` if it was new.  A snapshot whose ids do not match its contents is refused (``ValueError``)."""
        snap = _checked(snap)
        if snap.snapshot_id in self._by_id:
            return False
        known = self._bodies.setdefault(snap.content_id, snap.body)
        if known != snap.body:                                            # cannot happen unless sha256 collides
            raise ValueError("content id collision")
        hist = self._history.setdefault(snap.url, [])
        if hist and self._by_id[hist[-1]].content_id != snap.content_id:
            self._changes.append({"kind": "DOCUMENT_REVISED", "url": snap.url, "old": hist[-1], "new": snap.snapshot_id})
        self._by_id[snap.snapshot_id] = snap
        hist.append(snap.snapshot_id)
        return True

    def get(self, snapshot_id: str) -> Snapshot:
        return self._by_id[_plain_str(snapshot_id)]

    def history(self, url: str) -> list[str]:
        return list(self._history.get(_plain_str(url), []))

    def changes(self) -> list[dict]:
        return [dict(c) for c in self._changes]

    def all(self) -> list[Snapshot]:
        return list(self._by_id.values())
