"""R0 local receiver (docs/integration/R0-TV-READONLY-SPEC.md, sections 3.3, 3.4, 5 and 6).

Listens only on a loopback address or a configured address inside the documented host-only range.  Never 0.0.0.0, never
a broadcast or network address, never a LAN address outside that range.  That the configured address is actually on a
VirtualBox host-only *interface* remains a go-live check (it cannot be proven offline).  GUPPI never holds an HA
credential; this process only accepts pushed, signed bodies.

Every outcome is a constant 204 with an empty body.  Verification is `guppi.r0.verify`, in the spec's order.  Accepted
readings go to the inbox JSONL; dropped bodies are counted, never stored.  A KILL entry already present at start is a
refuse-to-start.  A KILL entry that appears later stops the receiver independently of client I/O.

This module imports no HTTP client and never connects out.

Offline and synthetic until the owner's separate go-live sign-off.  Authorizes nothing live.
"""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import stat
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

from . import dates as DT
from . import defaults as D
from . import inbox as I
from . import kill as K
from . import verify as V

CONFIG_KEYS = frozenset({"entity_id", "bind_address", "port", "trial_dir", "trial_end", "key_path", "erasures_log"})
OPTIONAL_CONFIG_KEYS = frozenset({"host_only_cidrs"})
WILDCARD = frozenset({"0.0.0.0", "255.255.255.255", "::", "::0"})
KEY_BYTES = 32
MAX_FILE = 4096
ACCEPT_TIMEOUT_S = 0.25
HEADER_LIMIT = 8192
LOCK_NAME = "receiver.lock"
TRIAL_ROOT_NAME = "guppi-r0"          # ~/guppi-r0, as in the adapter
REPLAY_NAME = "replay.json"
REPLAY_PAYLOAD_KEYS = frozenset({"e", "q", "r", "s"})
REPLAY_SAVED_AT_KEY = "t"   # save time; MAC'd with the payload when present (files from before fix3 have none)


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


def read_owner_only(path: Path, word: str, *, max_bytes: int = MAX_FILE) -> bytes:
    """Read a regular, owner-only file without following symlinks or blocking on a FIFO."""
    try:
        fd = os.open(str(path), I.OPEN_READ)
    except OSError:
        raise RefuseToStart(word) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_size > max_bytes:
            raise RefuseToStart(word)
        data = I._read_upto(fd, max_bytes + 1)
    finally:
        os.close(fd)
    if len(data) > max_bytes:                     # the file grew between fstat and read
        raise RefuseToStart(word)
    return data


def _allowed_networks(cidrs) -> list[ipaddress.IPv4Network]:
    allowed = []
    for text in D.HOST_ONLY_CIDRS:
        net = ipaddress.ip_network(text, strict=True)
        if net.version != 4:
            raise ValueError("cidrs")
        allowed.append(net)
    if cidrs is None:
        return allowed
    if not _cidrs_shape_ok(cidrs):
        raise ValueError("cidrs")
    texts = [cidrs] if isinstance(cidrs, str) else list(cidrs)
    extras = []
    for text in texts:
        try:
            net = ipaddress.ip_network(text, strict=True)
        except ValueError:
            raise ValueError("cidrs") from None
        if net.version != 4 or not any(net.subnet_of(parent) for parent in allowed):
            raise ValueError("cidrs")
        extras.append(net)
    if not extras:
        raise ValueError("cidrs")
    return extras


def _cidrs_shape_ok(cidrs) -> bool:
    """host_only_cidrs must be one CIDR string or a list of CIDR strings."""
    if type(cidrs) is str:
        return True
    return type(cidrs) is list and all(type(text) is str for text in cidrs)


def valid_bind(address: str, cidrs=None) -> bool:
    """True only for IPv4 loopback or a unicast address in the documented host-only range, never a wildcard,
    broadcast, network address, or anything outside that range."""
    if not isinstance(address, str) or address in WILDCARD:
        return False
    try:
        ip = ipaddress.ip_address(address)
        nets = _allowed_networks(cidrs)
    except ValueError:
        return False
    if ip.version != 4 or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
        return False
    if any(ip == net.network_address or ip == net.broadcast_address for net in nets):
        return False
    return any(ip in net for net in nets)


def _load_config_doc(path: Path) -> dict:
    raw = read_owner_only(path, "config")
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except ValueError:
        raise RefuseToStart("config") from None
    if not isinstance(doc, dict):
        raise RefuseToStart("config")
    keys = set(doc)
    if not CONFIG_KEYS <= keys or keys - CONFIG_KEYS - OPTIONAL_CONFIG_KEYS:
        raise RefuseToStart("config")
    return doc


def _replay_mac(key: bytes, payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def _payload_from_state(state: V.ReplayState, now: datetime) -> dict:
    cutoff = now - D.REPLAY_WINDOW
    seen = []
    for digest, when in state.seen:
        if when >= cutoff:
            seen.append([digest, int(when.timestamp())])
    return {
        "e": state.epoch or "",
        "q": 0 if state.seq is None else state.seq,
        "r": state.resets,
        "s": seen,
        REPLAY_SAVED_AT_KEY: I.fmt_utc(now),
    }


def _state_from_payload(payload: dict) -> V.ReplayState:
    epoch = payload["e"]
    if epoch == "":
        epoch = None
    elif type(epoch) is not str or not V.EPOCH_RE.fullmatch(epoch):
        raise ValueError("shape")
    seq = payload["q"]
    if seq == 0:
        seq = None
    elif type(seq) is not int or isinstance(seq, bool) or seq < 0:
        raise ValueError("shape")
    resets = payload["r"]
    if type(resets) is not int or isinstance(resets, bool) or resets < 0:
        raise ValueError("shape")
    seen_raw = payload["s"]
    if type(seen_raw) is not list:
        raise ValueError("shape")
    seen = []
    digest_len = D.REPLAY_DIGEST_BYTES * 2
    for item in seen_raw:
        if type(item) is not list or len(item) != 2:
            raise ValueError("shape")
        digest, stamp = item
        if type(digest) is not str or len(digest) != digest_len:
            raise ValueError("shape")
        if type(stamp) is not int or isinstance(stamp, bool):
            raise ValueError("shape")
        try:
            ts = datetime.fromtimestamp(stamp, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            raise ValueError("shape") from None
        seen.append((digest, ts))
    return V.ReplayState(epoch=epoch, seq=seq, seen=tuple(seen), resets=resets)


def _regular_nonempty(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_size > 0


def _under_trial(trial_dir: Path, path: Path) -> bool:
    """True when `path` is the trial directory or a file inside it (by the configured path, not a follow)."""
    trial = os.path.abspath(str(trial_dir))
    target = os.path.abspath(str(path))
    return target == trial or target.startswith(trial + os.sep)


def _history_present(trial_dir: Path, inbox_path: Path, log_path: Path, erasures_log: Path) -> bool:
    """Trial history is only files in the trial directory.

    `erasures.log` is specified to live outside the trial folder, so a leftover erase
    line must not brick a fresh trial. A start/stop with no accepted push writes a
    counts log; that is not enough, by itself, to refuse a restart (an empty MAC'd
    replay.json is written at first start so a missing file means tampering).
    """
    markers = [inbox_path, log_path]
    if _under_trial(trial_dir, erasures_log):
        markers.append(erasures_log)
    return any(_regular_nonempty(p) for p in markers)


def _inbox_max_seq(inbox_path: Path, epoch: str | None) -> int | None:
    if epoch is None:
        return None
    try:
        rows = I.read_rows(inbox_path)
    except I.Refuse:
        raise RefuseToStart("inbox") from None
    found = None
    for row in rows:
        if not isinstance(row, dict) or row.get("epoch") != epoch:
            continue
        try:
            seq = row["seq"]
        except (KeyError, TypeError):
            continue
        if type(seq) is not int or isinstance(seq, bool):
            continue
        if found is None or seq > found:
            found = seq
    return found


def _received_before(row: dict, saved_at) -> bool:
    """True only when the row's receipt time parses and is strictly before the file's save time."""
    if saved_at is None:
        return False
    text = row.get("received_at")
    if type(text) is not str:
        return False
    try:
        return I.parse_utc(text) < saved_at
    except ValueError:
        return False


def _inbox_has_newer_foreign_epoch(inbox_path: Path, file_epoch, saved_at=None) -> bool:
    """True when the inbox has a row from another epoch after the file's own last row.

    A foreign row received strictly before the file was saved is not newer than the file: that is the first push of a
    new epoch whose replay save succeeded and whose inbox append then failed (disk full, or KILL in the tiny window).
    Without a save time (an older file), or with an unreadable receipt time, any such row counts as newer (fail closed).
    """
    try:
        rows = I.read_rows(inbox_path)
    except I.Refuse:
        raise RefuseToStart("inbox") from None
    last_own = -1
    for i, row in enumerate(rows):
        if isinstance(row, dict) and row.get("epoch") == file_epoch:
            last_own = i
    for i, row in enumerate(rows):
        if i > last_own and isinstance(row, dict) and row.get("epoch") != file_epoch:
            if not _received_before(row, saved_at):
                return True
    return False


def load_replay(path: Path, key: bytes, trial_dir: Path, inbox_path: Path, log_path: Path,
                erasures_log: Path) -> V.ReplayState:
    """Restore the epoch-reset limit and replay window.

    A missing or older file refuses to start when the trial already has history in the trial
    directory (inbox or counts log). An empty MAC'd replay.json is written at first start, so a
    missing file means tampering, not a start-stop with no push. Erasures outside the trial
    directory are not history. Recovery is a documented manual erase-trial, not a silent reset.
    The file carries an HMAC so a hand edit does not load. seq 0 in the compact form means
    "no sequence yet". A file from before a later inbox epoch is refused.
    """
    exists = path.exists() or path.is_symlink()
    if not exists:
        if _history_present(trial_dir, inbox_path, log_path, erasures_log):
            raise RefuseToStart("replay")
        return V.ReplayState()
    raw = read_owner_only(path, "replay", max_bytes=D.REPLAY_MAX_BYTES)
    try:
        doc = json.loads(raw.decode("utf-8"))
        if type(doc) is not dict or "m" not in doc:
            raise ValueError("shape")
        mac = doc["m"]
        payload = {k: doc[k] for k in REPLAY_PAYLOAD_KEYS}
        saved_at = None
        if REPLAY_SAVED_AT_KEY in doc:
            payload[REPLAY_SAVED_AT_KEY] = doc[REPLAY_SAVED_AT_KEY]
        if type(mac) is not str or not hmac.compare_digest(mac, _replay_mac(key, payload)):
            raise ValueError("mac")
        if not REPLAY_PAYLOAD_KEYS <= set(payload) <= REPLAY_PAYLOAD_KEYS | {REPLAY_SAVED_AT_KEY}:
            raise ValueError("shape")
        if REPLAY_SAVED_AT_KEY in payload:
            if type(payload[REPLAY_SAVED_AT_KEY]) is not str:
                raise ValueError("shape")
            saved_at = I.parse_utc(payload[REPLAY_SAVED_AT_KEY])
        state = _state_from_payload(payload)
    except (ValueError, TypeError, KeyError, UnicodeDecodeError):
        raise RefuseToStart("replay") from None
    max_seq = _inbox_max_seq(inbox_path, state.epoch)
    if max_seq is not None and (state.seq is None or state.seq < max_seq):
        raise RefuseToStart("replay")
    if _inbox_has_newer_foreign_epoch(inbox_path, state.epoch, saved_at):
        raise RefuseToStart("replay")
    return state


def save_replay(path: Path, state: V.ReplayState, key: bytes, now: datetime, *, dir_fd: int | None = None) -> None:
    """Persist replay state. If the compact file would exceed the cap, keep the newest suffix in one bounded search.

    With `dir_fd` the file is written through the receiver's held trial folder, never by path."""
    payload = _payload_from_state(state, now)

    def _dump(seen_list):
        body = dict(payload)
        body["s"] = seen_list
        doc = dict(body)
        doc["m"] = _replay_mac(key, body)
        text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        return body, text

    seen = payload["s"]
    payload, text = _dump(seen)
    if len(text.encode()) > D.REPLAY_MAX_BYTES:
        lo, hi = 0, len(seen)
        while lo < hi:
            mid = (lo + hi) // 2
            _cand, cand_text = _dump(seen[mid:])
            if len(cand_text.encode()) <= D.REPLAY_MAX_BYTES:
                hi = mid
            else:
                lo = mid + 1
        payload, text = _dump(seen[lo:])
        if len(text.encode()) > D.REPLAY_MAX_BYTES:
            raise I.Refuse("replay")
    I._atomic_write(path, text, "replay", dir_fd=dir_fd)


def _acquire_lock(dir_fd: int) -> int:
    """Take the exclusive flock on receiver.lock inside the folder held by ``dir_fd`` (opened with O_NOFOLLOW by the caller).

    The lock file is opened relative to that handle, never by path, so a trial folder swapped to a symlink after the K-R0-8 /
    K-R0-9 check gets nothing created through the link (Bedrock delta-r3 S1)."""
    try:
        fd = os.open(LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=dir_fd)
    except OSError:
        raise RefuseToStart("lock") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
            raise OSError("lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise RefuseToStart("lock") from None
    return fd


def _symlinked_trial_path(trial_dir: Path) -> bool:
    """K-R0-8 and K-R0-9: the adapter's rule (adapter._symlinked_path).  True if the trial folder, any folder between
    ~/guppi-r0 and it, or ~/guppi-r0 itself is a symlink, or if the trial folder's parent resolves through a symlink (also
    outside ~/guppi-r0).  A missing entry is not a symlink.  If the check itself errors, True: fail closed."""
    try:
        path = Path(os.path.abspath(trial_dir))
        root = Path(os.path.abspath(Path.home() / TRIAL_ROOT_NAME))
        checks = [path]
        try:
            rel = path.relative_to(root)
        except ValueError:
            rel = None
        if rel is not None:
            cur = root
            for part in rel.parts[:-1]:
                cur = cur / part
                checks.append(cur)
        checks.append(root)                                                # K-R0-9: the root itself
        for item in checks:
            try:
                st = os.lstat(item)
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(st.st_mode):
                return True
        if os.path.realpath(path.parent) != str(path.parent):              # K-R0-9: any parent, also outside the root
            return True
        return False
    except Exception:
        return True                                                        # K-R0-9: fail closed


def _open_dir(trial_dir: Path, word: str = "config") -> int:
    """A handle on the trial folder this run started in (for writes that must not land in a recreated folder, and for the
    lock).  A symlink is never followed (O_NOFOLLOW); failure refuses with ``word``."""
    try:
        return os.open(str(trial_dir), os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except OSError:
        raise RefuseToStart(word) from None


def _held_at_path(dfd: int, trial_dir: Path) -> bool:
    """True only if the held folder sits where the path says: walk up from the handle with '..' (never by path) and compare each
    folder's device and inode with ``lstat`` of the matching path component, from the trial folder up to the home folder (or to
    '/' for a trial folder outside home).  Directories cannot be hard-linked, so a match proves the handle is the folder at the path
    at the moment of the walk, whatever the path resolved to at the open (Bedrock delta-1 S1, the two-swap case).  Every '..'
    handle is closed.  Any error is False: fail closed."""
    opened = []
    try:
        path = Path(os.path.abspath(trial_dir))
        home = Path(os.path.abspath(Path.home()))
        chain = [path, *path.parents]
        if home in chain:
            chain = chain[:chain.index(home) + 1]
        cur = dfd
        for i, component in enumerate(chain):
            held, here = os.fstat(cur), os.lstat(component)
            if (held.st_dev, held.st_ino) != (here.st_dev, here.st_ino):
                return False
            if i + 1 < len(chain):
                cur = os.open("..", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=cur)     # owner-readable folders
                opened.append(cur)
        return True
    except Exception:
        return False
    finally:
        for fd in opened:
            os.close(fd)


def _open_checked_dir(trial_dir: Path, word: str = "config") -> int:
    """``_open_dir``, then the K-R0-8/9 check again on the path, and the held folder must still be the folder at the path.

    O_NOFOLLOW covers only the last component, so a folder between ~/guppi-r0 and the trial folder, or ~/guppi-r0 itself, swapped
    to a symlink after the first check would let the open land in the link's target (Bedrock follow-ups review (a)).  The re-check
    catches a link still in place; the identity check catches one that was swapped in for the open and back out again; the upward
    walk from the handle (``_held_at_path``) catches one kept through the identity check and removed before the re-check (two
    swaps).  Any of them refuses with ``word`` and nothing is created: the lock is taken only after this returns."""
    dfd = _open_dir(trial_dir, word)
    try:
        held, here = os.fstat(dfd), os.stat(trial_dir)
        same = (held.st_dev, held.st_ino) == (here.st_dev, here.st_ino)
    except OSError:
        same = False
    if not same or _symlinked_trial_path(trial_dir) or not _held_at_path(dfd, trial_dir):
        os.close(dfd)
        raise RefuseToStart(word)
    return dfd


def _release_lock(fd: int | None) -> None:
    if fd is None:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        os.close(fd)
    except OSError:
        pass


def _unlink_no_follow(path: Path, dir_fd: int | None = None) -> bool:
    """Unlink a directory entry without following a symlink. Missing is a no-op. With `dir_fd`, only in that folder."""
    try:
        I._lstat_at(path, dir_fd)
    except OSError:
        return False
    try:
        if dir_fd is None:
            os.unlink(path)
        else:
            os.unlink(path.name, dir_fd=dir_fd)
        return True
    except OSError:
        return False


@contextmanager
def trial_lock(trial_dir):
    """Hold the receiver's exclusive flock for this trial folder.

    The adapter imports this so a purge cannot race a receiver start or write.
    A second holder, including a running receiver, is refused with word "lock".
    """
    dfd = _open_checked_dir(Path(trial_dir), "lock")  # S1: the folder first (no symlink, parents re-checked), then the lock in it
    try:
        fd = _acquire_lock(dfd)
        try:
            yield
        finally:
            _release_lock(fd)
    finally:
        os.close(dfd)


def _write_all(fd: int, data: bytes) -> None:
    """Write all of `data` to `fd`.  os.write may write fewer bytes than asked and return that count; a short write
    is continued from where it stopped.  A return of 0 (or less) is an error, never a retry, so this cannot spin."""
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        if n <= 0:
            raise OSError("short write returned 0 bytes")
        view = view[n:]


class Receiver:
    def __init__(self, *, entity_id: str, bind_address: str, port: int, trial_dir: Path, trial_end: datetime,
                 key: bytes, key_path: Path, erasures_log: Path, clock, host_only_cidrs=None):
        self.entity_id = entity_id
        self.bind_address = bind_address
        self.port = port
        self.trial_dir = trial_dir
        self.trial_end = trial_end
        self.key = key
        self.key_path = key_path
        self.erasures_log = erasures_log
        self.host_only_cidrs = host_only_cidrs
        self.clock = clock
        self.inbox_path = trial_dir / "inbox.jsonl"
        self.log_path = trial_dir / "receiver.log"
        self.counts = {"accepted": 0, "dropped": {}, "requests": 0}
        self._times: list[datetime] = []
        self._state = V.ReplayState()
        self._cfg = V.Config(entity_id=entity_id, key=key)
        self._shutdown = False
        self._listen = None
        self._lock_fd = None
        self._dir_fd = None
        self._expiry_purged = False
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
        cidrs = doc.get("host_only_cidrs")
        if "host_only_cidrs" in doc and not _cidrs_shape_ok(cidrs):
            raise RefuseToStart("config")
        if not valid_bind(bind, cidrs=cidrs):
            raise RefuseToStart("bind")
        trial_dir = Path(doc["trial_dir"])
        if _symlinked_trial_path(trial_dir) or not trial_dir.is_dir():
            # K-R0-8 / K-R0-9: a symlinked trial folder, root or parent is refused, like the adapter does.
            raise RefuseToStart("config")
        try:
            trial_end = datetime.combine(DT.parse_trial_end(doc["trial_end"]), datetime.min.time(),
                                         tzinfo=timezone.utc)
        except (TypeError, ValueError):
            raise RefuseToStart("config") from None
        key = read_owner_only(Path(doc["key_path"]), "key")
        if len(key) != KEY_BYTES:
            raise RefuseToStart("key")
        erasures_log = Path(doc["erasures_log"])
        rec = cls(entity_id=entity, bind_address=bind, port=port, trial_dir=trial_dir, trial_end=trial_end,
                  key=key, key_path=Path(doc["key_path"]), erasures_log=erasures_log, clock=clock,
                  host_only_cidrs=cidrs)
        try:
            # S1 (Bedrock delta-r3): hold the folder first (O_NOFOLLOW), then take the lock through that handle, never by path
            rec._dir_fd = _open_checked_dir(trial_dir)    # and the parents and ~/guppi-r0 re-checked after the open (review (a))
            rec._lock_fd = _acquire_lock(rec._dir_fd)
            try:
                I.require_regular_or_absent(erasures_log, "log")
                I.require_regular_or_absent(rec.log_path, "log")
            except I.Refuse as exc:
                raise RefuseToStart(exc.word) from None
            # Trial+7 erase always runs, even when a KILL entry is present.
            # KILL stops intake, never deletion. Check expiry first so data cannot outlive the trial.
            if rec._expired(clock()):
                rec._apply_expiry(clock())
                raise RefuseToStart("expired")
            if rec._killed():
                raise RefuseToStart("killed")
            rec.purge()
            replay_path = trial_dir / REPLAY_NAME
            if not (replay_path.exists() or replay_path.is_symlink()):
                if _history_present(trial_dir, rec.inbox_path, rec.log_path, rec.erasures_log):
                    raise RefuseToStart("replay")
                save_replay(replay_path, V.ReplayState(), rec.key, clock(), dir_fd=rec._dir_fd)
            rec._state = load_replay(replay_path, rec.key, trial_dir, rec.inbox_path,
                                     rec.log_path, rec.erasures_log)
            if rec._state.epoch is not None or rec._state.seen or rec._state.resets:
                try:
                    save_replay(trial_dir / REPLAY_NAME, rec._state, rec.key, clock(), dir_fd=rec._dir_fd)
                except I.Refuse as exc:
                    raise RefuseToStart(exc.word) from None
        except I.Refuse as exc:
            rec.close()
            raise RefuseToStart(exc.word) from None
        except BaseException:
            rec.close()
            raise
        return rec

    def close(self) -> None:
        self.shutdown()
        fd = self._lock_fd
        self._lock_fd = None
        _release_lock(fd)
        dfd = self._dir_fd
        self._dir_fd = None
        if dfd is not None:
            try:
                os.close(dfd)
            except OSError:
                pass

    def _killed(self) -> bool:
        """K2 for this run: a KILL entry, or the trial path missing or now naming a different folder than the one this
        run started in (stop, erase-trial, mkdir in well under one idle tick must not revive the old run)."""
        return K.is_killed(self.trial_dir, dir_fd=self._dir_fd)

    def _erase_at(self) -> datetime:
        """Chicago midnight of the trial_end calendar date plus seven days.

        UTC midnight is 6:00 PM CT the day before; the adapter uses the same instant.
        """
        day = self.trial_end.date() + D.DB_DELETE_AFTER_TRIAL
        return datetime.combine(day, datetime.min.time(), tzinfo=ZoneInfo("America/Chicago"))

    def _expired(self, now: datetime) -> bool:
        return now >= self._erase_at()

    def _expire_purge(self, now=None) -> None:
        """Wipe inbox and replay and write one date-only erase line. Used at start and while running."""
        if self._expiry_purged:
            return
        when = now if now is not None else self.clock()
        dfd = self._dir_fd
        I.purge_tmp(self.trial_dir, dir_fd=dfd)
        records = 0
        nbytes = 0
        try:
            rows = I.read_rows(self.inbox_path, dir_fd=dfd)
        except I.Refuse:
            rows = []
        for row in rows:
            records += 1
            if isinstance(row, dict):
                line = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
            elif row is None:
                line = "null\n"
            else:
                line = json.dumps(row, separators=(",", ":"), ensure_ascii=True) + "\n"
            nbytes += len(line.encode())
        files_removed = 0
        if _unlink_no_follow(self.inbox_path, dfd):
            files_removed += 1
        replay = self.trial_dir / REPLAY_NAME
        try:
            st = I._lstat_at(replay, dfd)
            replay_bytes = st.st_size if stat.S_ISREG(st.st_mode) else 0
        except OSError:
            replay_bytes = 0
        if _unlink_no_follow(replay, dfd):
            files_removed += 1
            nbytes += replay_bytes
        if files_removed or records:
            I.append_erase(self.erasures_log, now=when, files_removed=files_removed,
                           records_removed=records, nbytes=nbytes)
        self._state = V.ReplayState()
        self._expiry_purged = True

    def _apply_expiry(self, now) -> bool:
        """If the erase instant has been reached, purge and return True. Idempotent."""
        if not self._expired(now):
            return False
        try:
            self._expire_purge(now)
        except (I.Refuse, OSError):
            pass
        return True

    def _drop_count(self, reason: str) -> None:
        dropped = self.counts["dropped"]
        dropped[reason] = dropped.get(reason, 0) + 1

    def inbox_count(self) -> int:
        try:
            return len([row for row in I.read_rows(self.inbox_path) if isinstance(row, dict)])
        except I.Refuse:
            return 0

    def list_accepted(self) -> list[dict]:
        """Every currently retained accepted reading (seq, kind, state, receipt time), in order."""
        try:
            return I.list_accepted(self.inbox_path)
        except I.Refuse:
            return []

    def owner_drop_summary(self) -> dict[str, int]:
        """Clock-skew and rate-limit drop counts for the owner, including zeros."""
        dropped = self.counts["dropped"]
        return {"CLOCK_SKEW": int(dropped.get("CLOCK_SKEW", 0)), "RATE": int(dropped.get("RATE", 0))}

    def purge(self, now=None) -> dict | None:
        I.purge_tmp(self.trial_dir, dir_fd=self._dir_fd)
        return I.purge(self.inbox_path, self.erasures_log, now if now is not None else self.clock(),
                       dir_fd=self._dir_fd)

    def write_counts_line(self, now=None) -> None:
        when = now if now is not None else self.clock()
        dropped = dict(self.counts["dropped"])
        dropped["CLOCK_SKEW"] = int(dropped.get("CLOCK_SKEW", 0))
        dropped["RATE"] = int(dropped.get("RATE", 0))
        line = {
            "ts": I.fmt_utc(when),
            "kind": "counts",
            "accepted": self.counts["accepted"],
            "dropped": dropped,
            "requests": self.counts["requests"],
        }
        text = json.dumps(line, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        # Never create the trial folder. Open relative to the folder this run started in, so after erase-trial the
        # write fails (ENOENT) even if the owner has already made a fresh folder at the same path.
        try:
            # O_RDWR so the last byte can be read (os.pread) to see whether an earlier run left a half line.
            if self._dir_fd is not None:
                fd = os.open(self.log_path.name, (I.OPEN_APPEND & ~os.O_WRONLY) | os.O_RDWR | os.O_NONBLOCK,
                            0o600, dir_fd=self._dir_fd)
            else:
                fd = os.open(str(self.log_path), (I.OPEN_APPEND & ~os.O_WRONLY) | os.O_RDWR | os.O_NONBLOCK, 0o600)
        except OSError:
            return
        prior_size = None
        try:
            # Exclusive lock on the log itself from before the size is read until the fd is closed, so the rollback
            # below can never cut off another writer's line.
            fcntl.flock(fd, fcntl.LOCK_EX)
            I._check_reg(fd, "log")
            prior_size = os.fstat(fd).st_size
            data = text.encode()
            if prior_size > 0 and os.pread(fd, 1, prior_size - 1) != b"\n":
                data = b"\n" + data  # an earlier half line (crash, kill) is closed off instead of fused with this one
            _write_all(fd, data)
            os.fsync(fd)
        except (I.Refuse, OSError):
            if prior_size is not None:
                # A failed append may have written part of the line.  Cut it back, so the next counts line is not
                # fused onto a half line (which would make both unreadable).
                try:
                    os.ftruncate(fd, prior_size)
                except OSError:
                    pass
            return
        finally:
            os.close(fd)

    def handle(self, raw: bytes, sig_headers, *, received_at=None) -> HandleResult:
        when = received_at if received_at is not None else self.clock()
        self.counts["requests"] += 1
        if self._apply_expiry(when):
            self._drop_count("EXPIRED")
            return HandleResult(reason="EXPIRED")
        if self._killed():
            self._drop_count("KILLED")
            return HandleResult(reason="KILLED")
        rate = V.requests_in_last_minute(self._times, when)
        self._times = [t for t in self._times if when - t < timedelta(seconds=60)]
        self._times.append(when)
        verdict = V.verify(raw, sig_headers, cfg=self._cfg, received_at=when, state=self._state,
                           killed=False, requests_last_minute=rate)
        if not verdict.accepted:
            self._drop_count(verdict.reason or "DROP")
            if verdict.reason == "REPLAY_SECOND_EPOCH":
                self.write_counts_line(now=when)
            return HandleResult(reason=verdict.reason)
        reading = verdict.reading
        if reading.sent_at - when > D.AHEAD_MAX:
            self._drop_count("CLOCK_SKEW")
            return HandleResult(reason="CLOCK_SKEW")
        new_state = verdict.state
        try:
            save_replay(self.trial_dir / REPLAY_NAME, new_state, self.key, when, dir_fd=self._dir_fd)
        except (I.Refuse, OSError) as exc:
            reason = "WRITE_FAIL" if I._disk_full(exc) else "replay"
            self._drop_count(reason)
            return HandleResult(reason=reason)
        # Last kill check is after the durable replay write and immediately before the append, so a KILL
        # between this line and the append can still leave a stored digest without an inbox row (tiny window).
        if self._killed():
            self._state = new_state
            self._drop_count("KILLED")
            return HandleResult(reason="KILLED")
        try:
            I.append_row(self.inbox_path, {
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
            }, self.erasures_log, self.clock(), dir_fd=self._dir_fd)
        except (I.Refuse, OSError) as exc:
            reason = "WRITE_FAIL" if I._disk_full(exc) else "inbox"
            self._state = new_state
            self._drop_count(reason)
            return HandleResult(reason=reason)
        self._state = new_state
        self.counts["accepted"] += 1
        return HandleResult(accepted=True)

    def bind_listen(self, address: str, port: int):
        if address != self.bind_address or port != self.port or not valid_bind(address, cidrs=self.host_only_cidrs):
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
        # Apply expiry even when a KILL entry is already present: KILL stops intake, never deletion.
        expired = self._apply_expiry(self.clock())
        if expired or self._killed():
            self.write_counts_line(now=self.clock())
            return
        sock = self.bind_listen(self.bind_address, self.port)
        ev = self.listening
        if ev is not None:
            ev.set()
        try:
            while not self._shutdown:
                if self._apply_expiry(self.clock()) or self._killed():
                    break
                try:
                    conn, _addr = sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                if self._shutdown:
                    try:
                        conn.close()
                    except OSError:
                        pass
                    break
                if self._apply_expiry(self.clock()):
                    # Serve an already-accepted connection so EXPIRED still returns 204, then exit.
                    try:
                        self._service(conn)
                    finally:
                        try:
                            conn.close()
                        except OSError:
                            pass
                    break
                if self._killed():
                    try:
                        conn.close()
                    except OSError:
                        pass
                    break
                try:
                    self._service(conn)
                finally:
                    try:
                        conn.close()
                    except OSError:
                        pass
                if self._expiry_purged or self._apply_expiry(self.clock()):
                    break
        finally:
            if sock is self._listen or self._listen is None:
                try:
                    sock.close()
                except OSError:
                    pass
            self._listen = None
            self.write_counts_line(now=self.clock())

    def _service(self, conn) -> None:
        deadline = time.monotonic() + D.CONNECTION_DEADLINE_S
        try:
            raw, headers = _read_http(conn, deadline=deadline,
                                      should_stop=lambda: self._shutdown or self._killed())
        except (OSError, ValueError, socket.timeout):
            _write_204(conn)
            return
        try:
            self.handle(raw, headers)
        except (I.Refuse, OSError):
            # Fail closed without logging the body, entity id, or signature.
            pass
        _write_204(conn)


def _read_http(conn, *, deadline=None, should_stop=None) -> tuple[bytes, list[str]]:
    if deadline is None:
        deadline = time.monotonic() + D.CONNECTION_DEADLINE_S
    if should_stop is None:
        def should_stop():
            return False
    buf = b""
    while b"\r\n\r\n" not in buf and len(buf) < HEADER_LIMIT:
        if should_stop() or time.monotonic() >= deadline:
            raise ValueError("deadline")
        remaining = deadline - time.monotonic()
        conn.settimeout(max(0.05, min(0.25, remaining)))
        try:
            chunk = conn.recv(1024)
        except socket.timeout:
            continue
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
        if should_stop() or time.monotonic() >= deadline:
            raise ValueError("deadline")
        remaining = deadline - time.monotonic()
        conn.settimeout(max(0.05, min(0.25, remaining)))
        try:
            chunk = conn.recv(min(2048, want - len(body)))
        except socket.timeout:
            continue
        if not chunk:
            break
        body += chunk
    if content_length > len(body):
        # Hidden set 3 C02: read the rest of the declared body (bounded) and discard it, so closing the connection is a normal
        # close and the client sees the same 204 as every other drop, not a TCP reset from unread bytes.
        _discard(conn, min(content_length, D.DRAIN_MAX_BYTES) - len(body), deadline=deadline, should_stop=should_stop)
    return body[:want] if content_length > cap else body[:content_length], sigs


def _discard(conn, count: int, *, deadline: float, should_stop) -> None:
    """Read and drop up to `count` more bytes.  Stops quietly at EOF, the connection deadline, a stop, or an error."""
    left = count
    while left > 0:
        if should_stop() or time.monotonic() >= deadline:
            return
        remaining = deadline - time.monotonic()
        conn.settimeout(max(0.05, min(0.25, remaining)))
        try:
            chunk = conn.recv(min(4096, left))
        except socket.timeout:
            continue
        except OSError:
            return
        if not chunk:
            return
        left -= len(chunk)


def _write_204(conn) -> None:
    try:
        conn.sendall(b"HTTP/1.1 204 No Content\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    except OSError:
        pass
