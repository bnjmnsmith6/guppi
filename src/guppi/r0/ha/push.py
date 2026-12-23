#!/usr/bin/env python3
"""GUPPI R0 sender: push the TV's media state from Home Assistant to GUPPI, signed (docs/integration/R0-TV-READONLY-SPEC.md, 3.2).

Run only by HA's fixed shell_command:
    python3 -I -S /config/guppi_r0/push.py <change|heartbeat> <entity> <state rendered by states('<entity>')>

- argv must be exactly [kind, entity, state], and the entity must equal config.json's; anything else sends nothing.
- `-I -S` keeps Python from importing anything planted beside this script or from site directories.
- The key (32 bytes) and the config (receiver URL, entity id) are read from owner-only files beside this script, never from argv,
  templates, the environment or secrets.yaml.
- kind, seq, epoch and sent_at come from this script; the body bytes are built once, signed with HMAC-SHA256, and those same bytes
  are sent: one POST, 5 s timeout, no retry, no proxy, no redirects.
- It prints nothing except one fixed word on failure.  It never prints the key, the body, the signature, the URL or the entity.

Standard library only; copied to HA as a single file.
"""
from __future__ import annotations

import fcntl
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import stat
import sys
import urllib.request
from datetime import datetime, timezone

FORMAT = "guppi.ha-tv-push/2"
BASE_DIR = "/config/guppi_r0"
KINDS = ("change", "heartbeat")
STATE_RE = re.compile(r"[a-z_]{1,32}")
EPOCH_RE = re.compile(r"[0-9a-f]{16}")
ENTITY_RE = re.compile(r"media_player\.[a-z0-9_]{1,64}")
URL_RE = re.compile(r"http://([0-9.]{7,15}):([0-9]{1,5})(/[A-Za-z0-9_/-]*)")
KEY_BYTES = 32
TIMEOUT_S = 5
SEQ_MAX = 2 ** 53 - 1
MAX_FILE = 4096

EXIT_OK, EXIT_ERROR, EXIT_ARGV, EXIT_KEY, EXIT_CONFIG, EXIT_SEQ, EXIT_SEND, EXIT_ENTITY = 0, 1, 2, 3, 4, 5, 6, 7
BROADCAST = ipaddress.IPv4Address("255.255.255.255")


class Refused(Exception):
    def __init__(self, word: str, code: int):
        super().__init__(word)
        self.word, self.code = word, code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could send the signed body somewhere else: refuse every one."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


def make_opener():
    """An opener that ignores proxy environment variables and follows no redirects."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def check_argv(argv) -> tuple[str, str, str]:
    if len(argv) != 3 or not all(isinstance(a, str) for a in argv):
        raise Refused("argv", EXIT_ARGV)
    kind, entity, state = argv
    if kind not in KINDS or not ENTITY_RE.fullmatch(entity) or not STATE_RE.fullmatch(state):
        raise Refused("argv", EXIT_ARGV)
    return kind, entity, state


def _no_duplicates(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def _read_upto(fd: int, size: int) -> bytes:
    """Read up to `size` bytes from `fd`, continuing after a short os.read.  os.read may return fewer bytes than asked
    before end of file; an empty result is end of file and stops the loop, so a short read never truncates the data
    and the loop never spins."""
    chunks = []
    got = 0
    while got < size:
        chunk = os.read(fd, size - got)
        if not chunk:
            break
        chunks.append(chunk)
        got += len(chunk)
    return b"".join(chunks)


def read_owner_only(path: str, word: str, code: int) -> bytes:
    """Read a regular, owner-only file without following symlinks."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise Refused(word, code) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_size > MAX_FILE:
            raise Refused(word, code)
        data = _read_upto(fd, MAX_FILE + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_FILE:                     # the file grew between fstat and read
        raise Refused(word, code)
    return data


def load_key(base_dir: str) -> bytes:
    key = read_owner_only(os.path.join(base_dir, "r0.key"), "key", EXIT_KEY)
    if len(key) != KEY_BYTES:
        raise Refused("key", EXIT_KEY)
    return key


def load_config(base_dir: str) -> tuple[str, str]:
    raw = read_owner_only(os.path.join(base_dir, "config.json"), "config", EXIT_CONFIG)
    try:
        cfg = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except ValueError:
        raise Refused("config", EXIT_CONFIG) from None
    if not isinstance(cfg, dict) or set(cfg) != {"entity_id", "url"}:
        raise Refused("config", EXIT_CONFIG)
    entity, url = cfg["entity_id"], cfg["url"]
    if not isinstance(entity, str) or not ENTITY_RE.fullmatch(entity) or not isinstance(url, str):
        raise Refused("config", EXIT_CONFIG)
    m = URL_RE.fullmatch(url)
    if not m:
        raise Refused("config", EXIT_CONFIG)
    try:
        addr = ipaddress.IPv4Address(m.group(1))
    except ValueError:
        raise Refused("config", EXIT_CONFIG) from None
    if str(addr) != m.group(1):          # refuse leading zeros, octal or other non-canonical forms
        raise Refused("config", EXIT_CONFIG)
    if (not addr.is_private or addr.is_loopback or addr.is_unspecified or addr.is_multicast or addr.is_link_local
            or addr == BROADCAST or not 1 <= int(m.group(2)) <= 65535):
        raise Refused("config", EXIT_CONFIG)
    return entity, url


def next_seq(base_dir: str) -> tuple[str, int]:
    """Take the next (epoch, seq) from the script's own counter file.

    Under an exclusive lock on `seq.lock`: read `seq.json` (regular, owner-written, at most MAX_FILE bytes, never empty), then write
    the new value to `seq.json.tmp`, fsync it, rename it over `seq.json`, and fsync the directory, so a crash leaves the old or the
    new counter, never a torn one.  A new epoch is minted only when `seq.json` does not exist; an empty or damaged file fails closed
    (a silent new epoch would hide a reset).  Every open is O_NONBLOCK, so a FIFO is refused by the type check instead of blocking
while the lock is held."""
    path = os.path.join(base_dir, "seq.json")
    tmp = path + ".tmp"
    try:
        lock = os.open(os.path.join(base_dir, "seq.lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    except OSError:
        raise Refused("seq", EXIT_SEQ) from None
    try:
        st = os.fstat(lock)
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
            raise Refused("seq", EXIT_SEQ)
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            fd = None
        except OSError:
            raise Refused("seq", EXIT_SEQ) from None
        if fd is None:
            epoch, seq = secrets.token_hex(8), 1
        else:
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE:
                    raise Refused("seq", EXIT_SEQ)
                raw = _read_upto(fd, MAX_FILE + 1)
            finally:
                os.close(fd)
            if raw == b"" or len(raw) > MAX_FILE:
                raise Refused("seq", EXIT_SEQ)
            try:
                cur = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
            except ValueError:
                raise Refused("seq", EXIT_SEQ) from None
            if (not isinstance(cur, dict) or set(cur) != {"epoch", "seq"} or not isinstance(cur["epoch"], str)
                    or not EPOCH_RE.fullmatch(cur["epoch"]) or type(cur["seq"]) is not int or not 0 <= cur["seq"] < SEQ_MAX):
                raise Refused("seq", EXIT_SEQ)
            epoch, seq = cur["epoch"], cur["seq"] + 1
        _write_atomically(base_dir, path, tmp, json.dumps({"epoch": epoch, "seq": seq}, sort_keys=True).encode())
    finally:
        os.close(lock)
    return epoch, seq


def _write_all(fd: int, data: bytes) -> None:
    """Write all of `data` to `fd`.  os.write may write fewer bytes than asked and return that count; a short write
    is continued from where it stopped.  A return of 0 (or less) is an error, never a retry, so this cannot spin."""
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        if n <= 0:
            raise OSError("short write returned 0 bytes")
        view = view[n:]


def _write_atomically(base_dir: str, path: str, tmp: str, data: bytes) -> None:
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            _write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, path)
        dfd = os.open(base_dir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise Refused("seq", EXIT_SEQ) from None


def utc_iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_body(entity: str, state: str, kind: str, epoch: str, seq: int, sent_at: str) -> bytes:
    """The canonical body bytes: built once, then signed and sent unchanged."""
    return json.dumps({"format": FORMAT, "entity_id": entity, "state": state, "kind": kind, "epoch": epoch, "seq": seq,
                       "sent_at": sent_at}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def sign(key: bytes, body: bytes) -> str:
    return "v1=" + hmac.new(key, body, hashlib.sha256).hexdigest()


def send(opener, url: str, body: bytes, signature: str) -> None:
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json", "X-Guppi-R0-Sig": signature})
    try:
        method = request.method
    except AttributeError:
        raise Refused("send", EXIT_SEND) from None
    if method != "POST":
        raise Refused("send", EXIT_SEND)
    try:
        response = opener(request, timeout=TIMEOUT_S)
        response.close()
    except Exception:
        raise Refused("send", EXIT_SEND) from None


def main(argv, *, base_dir=BASE_DIR, clock=None, opener=None, out=None, err=None) -> int:
    # `out` is accepted so tests can prove nothing is ever written to stdout; this function never writes to it.
    err = sys.stderr if err is None else err
    try:
        kind, argv_entity, state = check_argv(list(argv))
        key = load_key(str(base_dir))
        entity, url = load_config(str(base_dir))
        if argv_entity != entity:
            raise Refused("entity", EXIT_ENTITY)
        epoch, seq = next_seq(str(base_dir))
        now = clock() if clock is not None else datetime.now(timezone.utc)
        body = build_body(entity, state, kind, epoch, seq, utc_iso(now))
        send(make_opener().open if opener is None else opener, url, body, sign(key, body))
    except Refused as r:
        err.write(r.word + "\n")
        return r.code
    except Exception:
        err.write("error\n")
        return EXIT_ERROR
    return EXIT_OK


def entry() -> int:
    return main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(entry())
