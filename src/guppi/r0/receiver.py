"""R0 local receiver (docs/integration/R0-TV-READONLY-SPEC.md, sections 3.3, 3.4, 5 and 6).

Listens only on the configured bind address (a host-only address in production; loopback in tests).  Never 0.0.0.0, never
an address other than the one in the config.  GUPPI never holds an HA credential; this process only accepts pushed,
signed bodies.

Every outcome is a constant 204 with an empty body.  Verification is `guppi.r0.verify`, in the spec's order.  Accepted
readings go to the inbox JSONL; dropped bodies are counted, never stored.  Any KILL entry stops the receiver within 5 s.
This module imports no HTTP client and never connects out.

Offline and synthetic until the owner's separate go-live sign-off.  Authorizes nothing live.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import stat
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import defaults as D
from . import inbox as I
from . import kill as K
from . import verify as V

CONFIG_KEYS = frozenset({"entity_id", "bind_address", "port", "trial_dir", "trial_end", "key_path", "erasures_log"})
WILDCARD = frozenset({"0.0.0.0", "255.255.255.255", "::", "::0"})
KEY_BYTES = 32
MAX_FILE = 4096
ACCEPT_TIMEOUT_S = 0.25
KILL_AT_START_GRACE_S = 5.0
HEADER_LIMIT = 8192


REPLAY_NAME = "replay.json"
REPLAY_KEYS = frozenset({"epoch", "seq", "resets", "seen"})


def load_replay(path: Path) -> V.ReplayState:
    """Restore the epoch-reset limit and replay window. Missing is a fresh start; a damaged file refuses."""
    if not path.exists():
        return V.ReplayState()
    raw = read_owner_only(path, "replay")
    try:
        doc = json.loads(raw)
    except ValueError:
        raise RefuseToStart("replay") from None
    if type(doc) is not dict or set(doc) != REPLAY_KEYS:
        raise RefuseToStart("replay")
    epoch = doc["epoch"]
    if epoch is not None and (type(epoch) is not str or not V.EPOCH_RE.fullmatch(epoch)):
        raise RefuseToStart("replay")
    seq = doc["seq"]
    if seq is not None and (type(seq) is not int or seq < 0):
        raise RefuseToStart("replay")
    resets = doc["resets"]
    if type(resets) is not int or resets < 0:
        raise RefuseToStart("replay")
    seen_raw = doc["seen"]
    if type(seen_raw) is not list:
        raise RefuseToStart("replay")
    seen = []
    for item in seen_raw:
        if type(item) is not list or len(item) != 2:
            raise RefuseToStart("replay")
        digest, when = item
        if type(digest) is not str or len(digest) != 64:
            raise RefuseToStart("replay")
        try:
            ts = I.parse_utc(when)
        except (TypeError, ValueError):
            raise RefuseToStart("replay") from None
        seen.append((digest, ts))
    return V.ReplayState(epoch=epoch, seq=seq, seen=tuple(seen), resets=resets)


def save_replay(path: Path, state: V.ReplayState) -> None:
    doc = {
        "epoch": state.epoch,
        "seq": state.seq,
        "resets": state.resets,
        "seen": [[digest, I.fmt_utc(when)] for digest, when in state.seen],
    }
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    I._atomic_write(path, text)




class RefuseToStart(Exception):
    def __init__(self, word: str):
        super().__init__(word)
        self.word = word


@dataclass
class HandleResult:
    status: int = 204
    body: bytes = b""
    reason: str | None = None
    accepted: bool = False


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _clock(now, clock):
    if clock is not None:
        return clock
    if now is not None:
        def frozen():
            return now
        return frozen
    return _now_utc


def _no_duplicates(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def read_owner_only(path: Path, word: str) -> bytes:
    """Read a regular, owner-only file without following symlinks."""
    try:
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise RefuseToStart(word) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_size > MAX_FILE:
            raise RefuseToStart(word)
        data = os.read(fd, MAX_FILE + 1)
    finally:
        os.close(fd)
    return data


def valid_bind(address: str) -> bool:
    if not isinstance(address, str) or address in WILDCARD:
        return False
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.is_unspecified or ip.is_multicast:
        return False
    return True


def _load_config_doc(path: Path) -> dict:
    raw = read_owner_only(path, "config")
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except ValueError:
        raise RefuseToStart("config") from None
    if not isinstance(doc, dict) or set(doc) != CONFIG_KEYS:
        raise RefuseToStart("config")
    return doc


class Receiver:
    def __init__(self, *, entity_id: str, bind_address: str, port: int, trial_dir: Path, trial_end: datetime,
                 key: bytes, key_path: Path, erasures_log: Path, clock):
        self.entity_id = entity_id
        self.bind_address = bind_address
        self.port = port
        self.trial_dir = trial_dir
        self.trial_end = trial_end
        self.key = key
        self.key_path = key_path
        self.erasures_log = erasures_log
        self.clock = clock
        self.inbox_path = trial_dir / "inbox.jsonl"
        self.log_path = trial_dir / "receiver.log"
        self.counts = {"accepted": 0, "dropped": {}, "requests": 0}
        self._times: list[datetime] = []
        self._state = V.ReplayState()
        self._cfg = V.Config(entity_id=entity_id, key=key)
        self._shutdown = False
        self._listen = None
        self.listening = None

    @classmethod
    def from_config(cls, config_path, *, now=None, clock=None) -> "Receiver":
        clock = _clock(now, clock)
        doc = _load_config_doc(Path(config_path))
        entity = doc["entity_id"]
        if not isinstance(entity, str) or not V.ENTITY_RE.fullmatch(entity):
            raise RefuseToStart("config")
        bind = doc["bind_address"]
        port = doc["port"]
        if type(port) is not int or not 1 <= port <= 65535:
            raise RefuseToStart("bind" if type(port) is int else "config")
        if not valid_bind(bind):
            raise RefuseToStart("bind")
        trial_dir = Path(doc["trial_dir"])
        if not trial_dir.is_dir():
            raise RefuseToStart("config")
        try:
            trial_end = datetime.strptime(doc["trial_end"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            raise RefuseToStart("config") from None
        key = read_owner_only(Path(doc["key_path"]), "key")
        if len(key) != KEY_BYTES:
            raise RefuseToStart("key")
        erasures_log = Path(doc["erasures_log"])
        rec = cls(entity_id=entity, bind_address=bind, port=port, trial_dir=trial_dir, trial_end=trial_end,
                  key=key, key_path=Path(doc["key_path"]), erasures_log=erasures_log, clock=clock)
        try:
            rec.purge()
        except I.Refuse as exc:
            raise RefuseToStart(exc.word) from None
        rec._state = load_replay(trial_dir / REPLAY_NAME)
        if rec._expired(clock()):
            raise RefuseToStart("expired")
        return rec

    def _expired(self, now: datetime) -> bool:
        return now >= self.trial_end + D.DB_DELETE_AFTER_TRIAL

    def _drop_count(self, reason: str) -> None:
        dropped = self.counts["dropped"]
        dropped[reason] = dropped.get(reason, 0) + 1

    def inbox_count(self) -> int:
        return len(I.read_rows(self.inbox_path))

    def purge(self, now=None) -> dict | None:
        return I.purge(self.inbox_path, self.erasures_log, now if now is not None else self.clock())

    def write_counts_line(self, now=None) -> None:
        when = now if now is not None else self.clock()
        line = {
            "ts": I.fmt_utc(when),
            "kind": "counts",
            "accepted": self.counts["accepted"],
            "dropped": dict(self.counts["dropped"]),
            "requests": self.counts["requests"],
        }
        text = json.dumps(line, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.log_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NONBLOCK, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise RefuseToStart("log")
            os.write(fd, text.encode())
            os.fsync(fd)
        finally:
            os.close(fd)

    def handle(self, raw: bytes, sig_headers, *, received_at=None) -> HandleResult:
        when = received_at if received_at is not None else self.clock()
        self.counts["requests"] += 1
        if K.is_killed(self.trial_dir):
            self._drop_count("KILLED")
            return HandleResult(reason="KILLED")
        rate = V.requests_in_last_minute(self._times, when)
        self._times = [t for t in self._times if when - t < timedelta(seconds=60)]
        self._times.append(when)
        verdict = V.verify(raw, sig_headers, cfg=self._cfg, received_at=when, state=self._state,
                           killed=False, requests_last_minute=rate)
        if not verdict.accepted:
            self._drop_count(verdict.reason or "DROP")
            return HandleResult(reason=verdict.reason)
        reading = verdict.reading
        # Bound the future here too, so a week-ahead body is not stored even before the verifier gains AHEAD_MAX.
        if reading.sent_at - when > D.SKEW_PAST:
            self._drop_count("CLOCK_SKEW")
            return HandleResult(reason="CLOCK_SKEW")
        # Kill can appear after verify but before the append: do not store.
        if K.is_killed(self.trial_dir):
            self._drop_count("KILLED")
            return HandleResult(reason="KILLED")
        self._state = verdict.state
        save_replay(self.trial_dir / REPLAY_NAME, self._state)
        row = {
            "entity_id": reading.entity_id,
            "state": reading.state,
            "availability": reading.availability,
            "raw_other": reading.raw_other,
            "kind": reading.kind,
            "epoch": reading.epoch,
            "seq": reading.seq,
            "sent_at": I.fmt_utc(reading.sent_at),
            "received_at": I.fmt_utc(reading.received_at),
            "flags": list(reading.flags),
        }
        I.append_row(self.inbox_path, row, self.erasures_log, self.clock())
        self.counts["accepted"] += 1
        return HandleResult(accepted=True)

    def bind_listen(self, address: str, port: int):
        if address != self.bind_address or port != self.port or not valid_bind(address):
            raise RefuseToStart("bind")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((address, port))
        except OSError:
            sock.close()
            raise RefuseToStart("bind") from None
        name = sock.getsockname()[0]
        if name != self.bind_address:
            sock.close()
            raise RefuseToStart("bind")
        sock.listen(8)
        sock.settimeout(ACCEPT_TIMEOUT_S)
        self._listen = sock
        return sock

    def bound_address(self) -> tuple[str, int]:
        sock = self._listen
        if sock is None:
            raise RefuseToStart("bind")
        host, port = sock.getsockname()[:2]
        return host, port

    def shutdown(self) -> None:
        self._shutdown = True
        sock = self._listen
        self._listen = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def serve_forever(self) -> None:
        killed_at_start = K.is_killed(self.trial_dir)
        sock = self.bind_listen(self.bind_address, self.port)
        # listening is an optional threading.Event set by tests; no import of threading here.
        ev = self.listening
        if ev is not None:
            ev.set()
        import time as time_mod
        start_mono = time_mod.monotonic()
        try:
            while not self._shutdown:
                killed = K.is_killed(self.trial_dir)
                if killed and not killed_at_start:
                    break
                if killed and killed_at_start and time_mod.monotonic() - start_mono >= KILL_AT_START_GRACE_S:
                    break
                try:
                    conn, _addr = sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                try:
                    self._service(conn)
                finally:
                    try:
                        conn.close()
                    except OSError:
                        pass
                if K.is_killed(self.trial_dir):
                    break
        finally:
            self.write_counts_line(now=self.clock())
            if sock is self._listen or self._listen is None:
                try:
                    sock.close()
                except OSError:
                    pass
            self._listen = None

    def _service(self, conn) -> None:
        conn.settimeout(2.0)
        try:
            raw, headers = _read_http(conn)
        except (OSError, ValueError, socket.timeout):
            _write_204(conn)
            return
        self.handle(raw, headers)
        _write_204(conn)


def _read_http(conn) -> tuple[bytes, list[str]]:
    buf = b""
    while b"\r\n\r\n" not in buf and len(buf) < HEADER_LIMIT:
        chunk = conn.recv(1024)
        if not chunk:
            break
        buf += chunk
    if b"\r\n\r\n" not in buf:
        return b"", []
    head, rest = buf.split(b"\r\n\r\n", 1)
    sigs = []
    content_length = 0
    for line in head.split(b"\r\n")[1:]:
        if b":" not in line:
            continue
        name, value = line.split(b":", 1)
        key = name.decode("latin1").strip().lower()
        val = value.decode("latin1").strip()
        if key == "x-guppi-r0-sig":
            sigs.append(val)
        elif key == "content-length":
            try:
                content_length = int(val)
            except ValueError:
                content_length = 0
    if content_length < 0:
        content_length = 0
    cap = D.MAX_BYTES + 1
    want = content_length if content_length <= cap else cap
    body = rest
    while len(body) < want:
        chunk = conn.recv(min(2048, want - len(body)))
        if not chunk:
            break
        body += chunk
    return body[:want] if content_length > cap else body[:content_length], sigs


def _write_204(conn) -> None:
    try:
        conn.sendall(b"HTTP/1.1 204 No Content\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    except OSError:
        pass
