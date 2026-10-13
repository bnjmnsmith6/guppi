"""Immutable documentation snapshots and their store (proposal section 5.4; DI-0-SPEC 7, 10)."""
from __future__ import annotations

from dataclasses import dataclass

from .canonical import sha256_hex


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str            # sha256 of the body
    url: str
    source_id: str
    tier: str
    body: bytes
    content_type: str
    retrieved_at: int
    policy_version: str

    @classmethod
    def create(cls, *, url: str, source_id: str, tier: str, body: bytes, content_type: str, retrieved_at: int,
               policy_version: str) -> "Snapshot":
        return cls(sha256_hex(body), url, source_id, tier, bytes(body), content_type, retrieved_at, policy_version)

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class SnapshotStore:
    """Append-only.  A different body at the same URL is a new snapshot and a recorded revision; nothing is ever replaced."""

    def __init__(self) -> None:
        self._by_id: dict[str, Snapshot] = {}
        self._history: dict[str, list[str]] = {}
        self._changes: list[dict] = []

    def put(self, snap: Snapshot) -> bool:
        """Store a snapshot; ``True`` if it was new.  Re-storing identical bytes is a no-op."""
        if snap.snapshot_id in self._by_id:
            if self._by_id[snap.snapshot_id].body != snap.body:          # cannot happen unless sha256 collides
                raise ValueError("snapshot id collision")
            hist = self._history.setdefault(snap.url, [])
            if not hist or hist[-1] != snap.snapshot_id:
                if hist:
                    self._changes.append({"kind": "DOCUMENT_REVISED", "url": snap.url, "old": hist[-1], "new": snap.snapshot_id})
                hist.append(snap.snapshot_id)
            return False
        self._by_id[snap.snapshot_id] = snap
        hist = self._history.setdefault(snap.url, [])
        if hist:
            self._changes.append({"kind": "DOCUMENT_REVISED", "url": snap.url, "old": hist[-1], "new": snap.snapshot_id})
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
