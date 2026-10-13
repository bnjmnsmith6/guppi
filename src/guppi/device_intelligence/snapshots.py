"""Immutable documentation snapshots and their store (proposal section 5.4; DI-0-SPEC 7, 10)."""
from __future__ import annotations

from dataclasses import dataclass

from .canonical import digest, sha256_hex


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
        content_id = sha256_hex(body)
        retrieval = digest({"content_id": content_id, "url": url, "source_id": source_id, "tier": tier, "content_type": content_type,
                            "retrieved_at": retrieved_at, "policy_version": policy_version})
        return cls(retrieval, url, source_id, tier, bytes(body), content_type, retrieved_at, policy_version, content_id)

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class SnapshotStore:
    """Append-only.  Every retrieval is kept with its provenance; bytes are stored once per content id.  A different body at the
    same URL is a recorded revision; the same body fetched again is not.  Nothing is ever replaced."""

    def __init__(self) -> None:
        self._by_id: dict[str, Snapshot] = {}
        self._bodies: dict[str, bytes] = {}
        self._history: dict[str, list[str]] = {}
        self._changes: list[dict] = []

    def put(self, snap: Snapshot) -> bool:
        """Store a retrieval; ``True`` if it was new."""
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
        return self._by_id[snapshot_id]

    def history(self, url: str) -> list[str]:
        return list(self._history.get(url, []))

    def changes(self) -> list[dict]:
        return [dict(c) for c in self._changes]

    def all(self) -> list[Snapshot]:
        return list(self._by_id.values())
