"""Helpers for the R0-PR2 tests.  Throwaway keys and example entity only.  No real secrets, addresses or household data."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
from pathlib import Path

from r0_helpers import ENTITY, THROWAWAY_KEY, parse_utc

T0 = parse_utc("2026-11-18T19:30:00.000000Z")


class Clock:
    """A controllable clock for purge and expiry tests."""

    def __init__(self, when):
        self.t = when

    def __call__(self):
        return self.t

FIELDS = {"format": "guppi.ha-tv-push/2", "entity_id": ENTITY, "state": "playing", "kind": "change",
          "epoch": "0123456789abcdef", "seq": 1, "sent_at": "2026-11-18T19:29:59.000000Z"}
BIND = "127.0.0.1"
TRIAL_END = "2026-12-02"   # 14-day trial from 2026-11-18, C6 default


def canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sign(raw: bytes, key: bytes = THROWAWAY_KEY) -> list[str]:
    return ["v1=" + hmac.new(key, raw, hashlib.sha256).hexdigest()]


def body(**over) -> bytes:
    d = dict(FIELDS)
    for k, v in over.items():
        if v is ...:
            d.pop(k)
        else:
            d[k] = v
    return canon(d)


def signed(raw: bytes | None = None, key: bytes = THROWAWAY_KEY, **over) -> tuple[bytes, list[str]]:
    raw = body(**over) if raw is None else raw
    return raw, sign(raw, key)


def write_owner(path: Path, data: bytes | str, mode: int = 0o600) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    os.chmod(path, mode)
    return path


def make_trial(tmp_path: Path, *, key: bytes | None = THROWAWAY_KEY, key_mode: int = 0o600,
               bind: str = BIND, port: int = 8765, extra: dict | None = None,
               trial_end: str = TRIAL_END, config_mode: int = 0o600, trial_mode: int = 0o700) -> dict:
    """A trial directory, key and config under pytest's tmp_path.  Returns paths and the config dict."""
    trial = tmp_path / "trial-2026-11-18"
    trial.mkdir(parents=True)
    os.chmod(trial, trial_mode)
    key_path = tmp_path / "receiver.key"
    if key is not None:
        write_owner(key_path, key, key_mode)
    cfg = {"entity_id": ENTITY, "bind_address": bind, "port": port, "trial_dir": str(trial),
           "trial_end": trial_end, "key_path": str(key_path), "erasures_log": str(tmp_path / "erasures.log")}
    if extra:
        cfg.update(extra)
    cfg_path = write_owner(tmp_path / "receiver.json", json.dumps(cfg), config_mode)
    return {"root": tmp_path, "trial": trial, "key_path": key_path, "cfg_path": cfg_path, "cfg": cfg,
            "inbox": trial / "inbox.jsonl", "log": trial / "receiver.log", "erasures": tmp_path / "erasures.log"}


def inbox_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def free_loopback_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((BIND, 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _loopback_connects() -> bool:
    """bind() to 127.0.0.1 succeeds even with lo DOWN; only a connect to a local listener proves loopback works."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.bind((BIND, 0))
        srv.listen(1)
        with socket.create_connection(srv.getsockname()[:2], timeout=1.0):
            return True
    except OSError:
        return False
    finally:
        srv.close()


def ensure_loopback() -> None:
    """Bring up lo if we are in a fresh net namespace (unshare -rn).  No-op when loopback already works."""
    if _loopback_connects():
        return
    import subprocess
    subprocess.run(["ip", "link", "set", "lo", "up"], check=False, capture_output=True)


def http_post(host: str, port: int, raw: bytes, sig_headers: list[str], *, timeout: float = 2.0) -> tuple[int, bytes, dict]:
    """Minimal HTTP/1.1 POST.  Returns status, body, response headers (lower-cased names)."""
    lines = ["POST /guppi-r0 HTTP/1.1", f"Host: {host}:{port}", f"Content-Length: {len(raw)}",
             "Content-Type: application/json"]
    for h in sig_headers:
        lines.append("X-Guppi-R0-Sig: " + h)
    req = ("\r\n".join(lines) + "\r\n\r\n").encode() + raw
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall(req)
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
    head, _, rest = buf.partition(b"\r\n\r\n")
    if not head:
        raise OSError("incomplete HTTP response")
    status_line, *header_lines = head.decode("iso-8859-1", "replace").split("\r\n")
    parts = status_line.split()
    if len(parts) < 2:
        raise OSError("incomplete HTTP status")
    status = int(parts[1])
    headers = {}
    for line in header_lines:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    length = int(headers.get("content-length", "0") or 0)
    body_out = rest[:length]
    return status, body_out, headers
