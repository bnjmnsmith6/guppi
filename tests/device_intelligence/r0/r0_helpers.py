"""Shared helpers for the R0-PR1 tests (docs/integration/R0-TV-READONLY-SPEC.md, sections 3 and 8).  Synthetic data only.  Keys are
throwaway values made here (or the golden fixture's bytes 0x00..0x1f), never real secrets.  Nothing here opens a socket.

They live under tests/device_intelligence/ because tests/everyday/test_cases_integrity.py (F8) lets a later milestone add test files
only there; that directory's conftest also puts every R0 test under the DI-0 offline audit hook (no socket, process or URL open)."""
from __future__ import annotations

import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
REPO = HERE.parents[2]
GOLDEN = json.loads((FIXTURES / "sender_golden.json").read_text())
THROWAWAY_KEY = bytes(range(32))
ENTITY = "media_player.example_tv"
URL = "http://192.0.2.10:8765/guppi-r0"          # TEST-NET-1 (RFC 5737): documentation range, never routed


def parse_utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def make_base(tmp_path: Path, *, key: bytes | None = THROWAWAY_KEY, config: dict | None = None, seq: dict | None = None,
              key_mode: int = 0o600, config_mode: int = 0o600) -> Path:
    """A fake /config/guppi_r0 directory under pytest's tmp_path."""
    base = tmp_path / "guppi_r0"
    base.mkdir()
    if key is not None:
        (base / "r0.key").write_bytes(key)
        os.chmod(base / "r0.key", key_mode)
    cfg = {"entity_id": ENTITY, "url": URL} if config is None else config
    if cfg is not ...:
        (base / "config.json").write_text(json.dumps(cfg) if isinstance(cfg, dict) else cfg)
        os.chmod(base / "config.json", config_mode)
    if seq is not None:
        (base / "seq.json").write_text(json.dumps(seq))
        os.chmod(base / "seq.json", 0o600)
    return base


class FakeOpener:
    """Stands in for the network: records every request, never connects."""

    def __init__(self, fail: Exception | None = None):
        self.calls = []
        self.fail = fail

    def __call__(self, request, timeout=None):
        self.calls.append((request, timeout))
        if self.fail is not None:
            raise self.fail
        return io.BytesIO(b"")


def headers_lower(request) -> dict[str, str]:
    return {k.lower(): v for k, v in request.header_items()}
