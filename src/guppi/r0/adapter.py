"""R0-PR3 adapter: inbox -> a separate R0 kernel DB, answers only through the M1 choke point.

Runtime refuses unless the live gate file holds a valid owner_exceptions entry.  Tests may
point ``gate_path`` at a fixture copy; the default path is the live file and never a tests/
fixture.  Authorizes nothing live.  Does not import tools/.  Does not call kernel.project.

Purging is always allowed, including after the entry expires, after KILL, and when
the gate entry is removed or closed or the gate file is missing.  trial_end is
recorded in the trial directory at first start so erase does not depend on the
gate still holding the entry.  KILL stops collection; it never stops erasure.
Reading and answering stay gated on a still-valid entry.

The recorded trial end only ever moves earlier: a later gate entry never extends
retention.  If no trial end can be read (gate entry gone and trial-end.json
corrupt or missing) while adapter data exists, the erase runs now (fail toward
erasing).  Erase lines go to ``~/guppi-r0/erasures.log`` (spec 316), outside the
trial directory.

After `r0 erase-trial`, the erase marker outside the trial directory stops the
adapter for good: before every read and write it checks the marker, and that
the trial directory and kernel DB are still the files it opened.  If not, it
closes the kernel and refuses, and never recreates the trial directory.

Re-check 4.  A symlinked trial path, or a symlinked folder between
``~/guppi-r0`` and the trial path, is refused at start and before every
answer, as erase-trial refuses it.  If the opened folder or DB cannot be
identified (``_identity()`` is None) at kernel open or at any later check, the
adapter fails closed.  The erase marker and KILL are also checked at the real
path.

Runtime guard (re-check 4).  At kernel open, after any proposal, before each
ingest and before each answer, the adapter reads the kernel's own ledger
(``EvidenceKernel.events``, read-only) and refuses unless the only registered
source is SOURCE_ID, the only resource is tv_media, and every proposed mapping
targets only (tv_media, media_state).  On the adapter's kernel the governance
writes (mapping propose and approve, source and resource registration) are
reserved: ``_ensure_registered`` makes the one exact registration and then
replaces them on that kernel instance with a refusal, so no later caller in
the adapter, src or tools can reach them through it.  This does not change the
frozen kernel; it wraps only the one instance the adapter opens.

Re-check 5 (lead's should-fixes).  The trial end is also appended to an
append-only ledger, ``~/guppi-r0/trial-ends.log`` (beside erasures.log, one
JSON line per recorded end, keyed by the trial's real path), and each
instance remembers the earliest end it has seen.  The earliest of the two
trial-end files, the ledger and the remembered end wins, so deleting,
corrupting or rewriting BOTH trial-end files and then adding a later gate entry
never extends retention.  If no end is on record anywhere while adapter data
exists and a gate entry is present, the adapter refuses (TRIAL_END_REFUSAL)
instead of adopting the gate's date.  ~/guppi-r0 itself being a symlink, or a
trial whose parent folder resolves through a symlink (also outside
~/guppi-r0), is refused at start and before every answer.  Known limit: someone
who rewrites both files AND the ledger consistently, between runs, can still
move the end later; that needs three deliberate edits in the owner's home.
"""
from __future__ import annotations

import enum
import fcntl
import json
import os
import sqlite3
import stat
import time
from dataclasses import replace
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path

from guppi.awareness import explain as ex
from guppi.awareness import infer as inf
from guppi.awareness import timeline as tl
from guppi.kernel import (
    ConformanceCase, EvidenceKernel, ExpectedObservation, PropertySpec, ResourceSpec, SourceMapping, TargetSpec, ValueType,
)
from guppi.kernel.contract import Status

from . import currency as C
from . import defaults as D
from . import erase as E
from . import inbox as I
from . import kill as K
from . import receiver as R
from .exception_check import (
    CHICAGO, KERNEL_DB_PATH, PROPERTY, RESOURCE, SOURCE_ID, OwnerExceptionError,
    load_entry, load_gate,
)
from .payload import NO_VALUE, SCHEMA, InboxParser, normalize_state, parse_utc

ADAPTER_REF = "r0.inbox@v1"
# Exact owner-exception scope (spec 4.3). These literals must appear in this module
# so the repo-wide enrollment scan can see the registration is the exact exception.
assert SOURCE_ID == "r0.ha_tv_readonly" and RESOURCE == "tv_media" and PROPERTY == "media_state"
assert KERNEL_DB_PATH == "~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite"
DISPLAY = "TV"
DEFAULT_GATE = Path(__file__).resolve().parents[3] / "docs" / "integration" / "di-enrollment-gate.json"
LINKS = (inf.Link("R-MEDIA-POWER", (RESOURCE, PROPERTY), (RESOURCE, "power")),)
SPECS = {
    (RESOURCE, PROPERTY): {"type": "enum", "values": ("playing", "paused", "idle", "buffering", "other")},
    (RESOURCE, "power"): {"type": "enum", "values": ("on", "off")},
}
ACTOR = "r0-adapter"
MEDIA_TTL = int(D.CURRENT_FOR.total_seconds())  # 720
_CARRIED = {"CLOCK_AHEAD": "CLOCK_AHEAD", "SEQ_RESET": "SEQ_RESET", "POST_WAKE": "POST_WAKE"}
_DISPLAYABLE = frozenset({"playing", "paused", "idle", "buffering", "other"})
SAMPLES_NAME = "clock-samples.json"
TRIAL_END_NAME = "trial-end.json"
TRIAL_END_COPY_SUFFIX = ".trial-end.json"  # redundant copy next to the trial folder (D3)
TRIAL_ROOT_NAME = "guppi-r0"
TRIAL_END_LEDGER_NAME = "trial-ends.log"  # append-only, beside erasures.log (re-check 5)
TRIAL_END_REFUSAL = "trial data exists but no trial end is on record"
GUARD_REFUSAL = "the R0 kernel holds a source or mapping outside the owner exception"
SYMLINK_REFUSAL = "trial directory must not be a symlink"
IDENTITY_REFUSAL = "trial directory or kernel DB cannot be identified"
RECEIPTS_WORD = "receipts"


class AdapterRefused(RuntimeError):
    """The live (or supplied) gate has no valid owner exception; the adapter will not register or answer."""


class TrialExpired(RuntimeError):
    """Trial end plus 7 days has passed; the adapter refused to run and purged the trial DB."""


def _aware(now: datetime) -> datetime:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now


def _plain(value: datetime) -> datetime:
    """The same instant as an exact datetime, so a datetime subclass cannot override comparisons or arithmetic.

    Fields are read through datetime's own descriptors, so subclass properties or methods cannot change them.
    """
    if type(value) is datetime:
        return value
    return datetime(datetime.year.__get__(value), datetime.month.__get__(value), datetime.day.__get__(value),
                    datetime.hour.__get__(value), datetime.minute.__get__(value), datetime.second.__get__(value),
                    datetime.microsecond.__get__(value), tzinfo=datetime.tzinfo.__get__(value),
                    fold=datetime.fold.__get__(value))


def _row_state(row: dict):
    """The row's state as the adapter reads it, honoring the receiver's outage form.

    The receiver writes an unavailable / unknown push as state: null plus
    availability: "unavailable" / "unknown".  A null state is an outage (no value),
    and an outage flag in availability is never ignored in favor of state.  Rows
    written directly with state: "unavailable" keep their meaning.
    """
    availability = row.get("availability")
    if availability is not None:
        return availability if availability in ("unavailable", "unknown") else "unavailable"
    raw = row.get("state")
    return "unavailable" if raw is None else raw


def _readable_rows(rows: list) -> list[dict]:
    """Inbox rows the adapter can read without crashing.

    A corrupt line is None and non-object JSON ([], 123, "str", true) is returned as-is by read_rows; both are
    dropped.  A dict whose received_at is missing or is neither a string nor null cannot be ordered or ingested
    (TypeError / KeyError), so it is dropped too.  A null received_at never crashed and keeps its meaning.
    """
    readable = []
    for row in rows:
        if not isinstance(row, dict) or "received_at" not in row:
            continue
        receipt = row["received_at"]
        if receipt is not None and not isinstance(receipt, str):
            continue
        readable.append(row)
    return readable


def _no_value(raw) -> bool:
    """True when raw is an outage word.  An unhashable state (list, dict) is not an outage; it is no reading."""
    try:
        return raw in NO_VALUE
    except TypeError:
        return False


def _payload(row: dict) -> bytes:
    raw = _row_state(row)
    state = normalize_state(raw)
    stored = state if state is not None else (raw if raw in NO_VALUE else None)
    body = {"schema": SCHEMA, "state": stored, "received_at": row["received_at"]}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _trial_end_at(entry: dict) -> datetime:
    """Chicago midnight of trial_end plus seven days.  UTC midnight is 6:00 PM CT the day before."""
    day = date.fromisoformat(entry["trial_end"]) + D.DB_DELETE_AFTER_TRIAL
    return datetime.combine(day, dtime.min, tzinfo=CHICAGO)


def _unlink(path: Path) -> int:
    """Unlink without following a symlink.  Returns the size of a regular file, else 0."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return 0
    size = st.st_size if stat.S_ISREG(st.st_mode) else 0
    try:
        os.unlink(path)
    except OSError:
        return 0
    return size


ERASED_ANSWER = "R0 trial ended; data erased"
GONE_ANSWER = "R0 is stopped; trial data erased; no current reading"


class Adapter:
    def __init__(self, trial_dir, *, clock=None, monotonic=None, gate_path: Path | None = None,
                 erasures_log: Path | None = None):
        self.trial_dir = Path(trial_dir)
        self.clock = clock or (lambda: datetime.now(tz=timezone.utc))
        self._monotonic = monotonic or time.monotonic
        self.gate_path = Path(gate_path) if gate_path is not None else DEFAULT_GATE
        self.inbox_path = self.trial_dir / "inbox.jsonl"
        self.db_path = self.trial_dir / "r0-kernel.sqlite"
        self.erasures_log = Path(erasures_log) if erasures_log is not None else Path.home() / "guppi-r0" / "erasures.log"
        self._kernel: EvidenceKernel | None = None
        self._samples: list[tuple[datetime, float]] = []
        self._samples_loaded = False
        self._entry: dict | None = None
        self._woke_at: datetime | None = None
        self._opened: tuple | None = None
        self._first_receipt: datetime | None = None
        self._halted = False
        self._refusal: str | None = None
        self._real_dir: Path | None = None
        self._earliest_end: dict | None = None

    def _identity(self) -> tuple | None:
        """(dir dev, dir ino, db dev, db ino) of the trial folder and kernel DB, or None if either is unusable."""
        try:
            d = os.lstat(self.trial_dir)
            f = os.lstat(self.db_path)
        except OSError:
            return None
        if not stat.S_ISDIR(d.st_mode) or not stat.S_ISREG(f.st_mode):
            return None
        return (d.st_dev, d.st_ino, f.st_dev, f.st_ino)

    def _halt(self) -> None:
        if self._kernel is not None:
            self._kernel.close()
            self._kernel = None
        self._opened = None
        self._halted = True

    def _gone(self) -> bool:
        """True once the trial was erased, or the folder or DB this instance opened is gone or replaced.

        Checked before every read and write.  Closes the kernel and stays True
        for the rest of this instance.  The erase marker also stops a restart.
        An open kernel whose folder or DB cannot be identified fails closed.
        """
        if self._halted:
            return True
        if E.is_erased(self.trial_dir) or (self._real_dir is not None and E.is_erased(self._real_dir)):
            self._halt()
            return True
        if self._kernel is not None or self._opened is not None:
            current = self._identity()
            if current is None or self._opened is None or current != self._opened:
                self._halt()
                return True
        return False

    def _killed(self) -> bool:
        """KILL at the given path or at the real path (fail closed)."""
        if K.adapter_must_stop(self.trial_dir):
            return True
        return self._real_dir is not None and K.adapter_must_stop(self._real_dir)

    def _refuse(self, why: str):
        """Fail closed for the rest of this instance: close the kernel and refuse."""
        self._refusal = why
        if self._kernel is not None:
            try:
                self._kernel.close()
            except Exception:
                pass
            self._kernel = None
        self._opened = None
        raise AdapterRefused(why)

    def _check_refused(self) -> None:
        if self._refusal is not None:
            raise AdapterRefused(self._refusal)

    def _trial_root(self) -> Path:
        return Path(os.path.abspath(Path.home() / TRIAL_ROOT_NAME))

    def _symlinked_path(self) -> bool:
        """True if the trial path, or any folder between ~/guppi-r0 and it, is a symlink (or cannot be checked)."""
        path = Path(os.path.abspath(self.trial_dir))
        checks = [path]
        root = self._trial_root()
        try:
            rel = path.relative_to(root)
        except ValueError:
            rel = None
        if rel is not None:
            cur = root
            for part in rel.parts[:-1]:
                cur = cur / part
                checks.append(cur)
        checks.append(root)
        for item in checks:
            try:
                st = os.lstat(item)
            except FileNotFoundError:
                continue
            except OSError:
                return True
            if stat.S_ISLNK(st.st_mode):
                return True
        # Re-check 5: the trial's parent must not resolve through a symlink, also
        # outside ~/guppi-r0 (erase-trial and the marker would act on another folder).
        return os.path.realpath(path.parent) != str(path.parent)

    def _require_safe_path(self) -> None:
        """Refuse a symlinked trial path (matching erase-trial).  Remembers the real path for the marker and KILL."""
        self._check_refused()
        self._real_dir = Path(os.path.realpath(self.trial_dir))
        if self._symlinked_path():
            self._refuse(SYMLINK_REFUSAL)

    def _guard(self) -> None:
        """Runtime guard: refuse unless the kernel ledger holds only the exact R0 exception."""
        self._check_refused()
        if self._kernel is None:
            return
        problem = guard_problem(self._kernel)
        if problem is not None:
            self._refuse(GUARD_REFUSAL + ": " + problem)

    def _folder_ok(self) -> bool:
        """Writes never create the trial folder; they need it to exist already and not be erased."""
        if self._gone():
            return False
        try:
            st = os.lstat(self.trial_dir)
        except OSError:
            return False
        return stat.S_ISDIR(st.st_mode)

    def _now(self) -> datetime:
        return _plain(_aware(self.clock()))

    def _kernel_clock(self) -> datetime:
        """The injected clock as an exact datetime, so the evidence kernel's own arithmetic sees no subclass."""
        value = self.clock()
        return _plain(value) if isinstance(value, datetime) else value

    def _today_date(self) -> date:
        # Read the Chicago day through datetime's own methods: a subclass clock cannot override astimezone / date.
        stamp = datetime.astimezone(self._now(), CHICAGO)
        return datetime.date(stamp)

    def _samples_path(self) -> Path:
        return self.trial_dir / SAMPLES_NAME

    def _load_samples(self) -> None:
        """Restore wake time, last wall and last monotonic from disk (see currency.restart_wake)."""
        path = self._samples_path()
        try:
            raw = I.read_bytes(path, "samples", missing_ok=True)
        except I.Refuse:
            return
        if not raw:
            return
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):  # deeply nested: unreadable
            return
        if not isinstance(data, dict):
            return
        woke = data.get("woke_at")
        last_wall = data.get("last_wall")
        first = _receipt_time(data.get("first_receipt"))
        if first is not None:
            self._first_receipt = first
        unknown_wake = False
        if woke is not None:
            # The saved wake time is parsed on its own: an unreadable one must not skip the last_wall sleep check,
            # and must not be dropped silently (that showed a pre-sleep reading as current).
            try:
                if not isinstance(woke, str):
                    raise ValueError("woke_at")
                parsed = parse_utc(woke) if woke.endswith("Z") else datetime.fromisoformat(woke)
                if parsed.tzinfo is None or parsed.utcoffset() is None:
                    raise ValueError("woke_at")   # naive: cannot be compared with the aware clock
                self._woke_at = parsed.astimezone(timezone.utc)
            except (ValueError, TypeError, OverflowError):
                unknown_wake = True
        try:
            if isinstance(last_wall, str):
                previous = parse_utc(last_wall) if last_wall.endswith("Z") else datetime.fromisoformat(last_wall)
                raw_mono = data.get("last_mono")
                last_mono = float(raw_mono) if isinstance(raw_mono, (int, float)) and not isinstance(raw_mono, bool) else None
                woke = C.restart_wake(previous, last_mono, self._now(), float(self._monotonic()))
                if woke is not None and (self._woke_at is None or datetime.__gt__(woke, self._woke_at)):
                    self._woke_at = woke
        except ValueError:
            unknown_wake = True   # unreadable last_wall: sleep evidence unknown
        if unknown_wake:
            # Fail closed: assume the shortest sleep ended at the restart (as currency.restart_wake does for an
            # unknown monotonic clock), so readings from before it are not current.
            cutoff = datetime.__add__(datetime.__sub__(self._now(), C.SLEEP_JUMP), timedelta(microseconds=1))
            if self._woke_at is None or datetime.__gt__(cutoff, self._woke_at):
                self._woke_at = cutoff

    def _ensure_samples_loaded(self) -> None:
        """Load persisted samples once per process, before any write."""
        if not self._samples_loaded:
            self._load_samples()
            self._samples_loaded = True

    def _persist_samples(self) -> None:
        if not self._folder_ok():
            return
        path = self._samples_path()
        last_wall, last_mono = self._samples[-1] if self._samples else (self._now(), float(self._monotonic()))
        payload = {
            "woke_at": I.fmt_utc(self._woke_at) if self._woke_at is not None else None,
            "last_wall": I.fmt_utc(last_wall),
            "last_mono": last_mono,
            "first_receipt": I.fmt_utc(self._first_receipt) if self._first_receipt is not None else None,
        }
        try:
            I.require_regular_or_absent(path, "samples")
            I._atomic_write(path, json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n", "samples")
        except I.Refuse:
            return

    def _sample(self) -> None:
        self._samples.append((self._now(), float(self._monotonic())))
        woke = C.sleep_between(self._samples)
        if woke is not None:
            self._woke_at = woke
        self._persist_samples()

    def _present_entry(self):
        """The structurally valid entry, even if it has expired.  Missing or invalid raises AdapterRefused."""
        try:
            gate = load_gate(self.gate_path)
            return load_entry(gate, self._today_date())
        except (OwnerExceptionError, OSError, ValueError, json.JSONDecodeError):
            raise AdapterRefused("owner exception is missing or invalid") from None

    def _require_live_entry(self) -> dict:
        entry = self._present_entry()
        if entry is None:
            raise AdapterRefused("owner exception is missing or invalid")
        expires = date.fromisoformat(entry["expires_on"])
        if date.__gt__(self._today_date(), expires):
            raise AdapterRefused("owner exception is missing or invalid")
        return entry

    def _expired(self, entry: dict, now: datetime) -> bool:
        if entry.get("trial_end") is None:
            return True  # no readable trial end: fail toward erasing
        return datetime.__ge__(_plain(now), _trial_end_at(entry))

    def _trial_end_path(self) -> Path:
        return self.trial_dir / TRIAL_END_NAME

    def _trial_end_copy_path(self) -> Path:
        """Redundant copy outside the trial folder, so deleting trial-end.json never extends retention (D3)."""
        return self.trial_dir.parent / (self.trial_dir.name + TRIAL_END_COPY_SUFFIX)

    def _ledger_path(self) -> Path:
        return self.erasures_log.parent / TRIAL_END_LEDGER_NAME

    def _ledger_key(self) -> str:
        return str(self._real_dir if self._real_dir is not None else Path(os.path.realpath(self.trial_dir)))

    def _read_ledger(self) -> dict | None:
        """The earliest trial end in the append-only ledger for this trial, or None."""
        try:
            raw = I.read_bytes(self._ledger_path(), "trial-end", missing_ok=True)
        except I.Refuse:
            return None
        best = None
        key = self._ledger_key()
        for line in raw.decode("utf-8", errors="replace").splitlines():
            try:
                data = json.loads(line)
                if not isinstance(data, dict) or data.get("trial") != key:
                    continue
                day = date.fromisoformat(data["trial_end"])
            except (ValueError, KeyError, TypeError, RecursionError):
                continue
            if best is None or day < best:
                best = day
        return {"trial_end": best.isoformat()} if best is not None else None

    def _append_ledger(self, entry: dict) -> None:
        """Append the end unless the ledger already holds this end or an earlier one."""
        held = self._read_ledger()
        if held is not None and date.fromisoformat(held["trial_end"]) <= date.fromisoformat(entry["trial_end"]):
            return
        line = json.dumps({"trial": self._ledger_key(), "trial_end": entry["trial_end"]},
                          sort_keys=True, separators=(",", ":")) + "\n"
        path = self._ledger_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # Read-write (not write-only) so the last byte can be read back; same create/append/no-follow/non-block
            # flags and mode as before.
            fd = os.open(str(path), os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        except OSError:
            return
        prior_size = None
        try:
            # One ledger writer at a time: without this, the rollback below could cut off a line that another
            # process appended (and finished) after prior_size was read.  Released on close.
            fcntl.flock(fd, fcntl.LOCK_EX)
            I._check_reg(fd, "trial-end")
            prior_size = os.fstat(fd).st_size
            data = line.encode()
            if prior_size > 0 and os.pread(fd, 1, prior_size - 1) != b"\n":
                # A writer killed mid-line (SIGKILL, power loss) left a half line with no newline: start a fresh line.
                data = b"\n" + data
            I._write_all(fd, data)
            os.fsync(fd)
        except (OSError, I.Refuse):
            if prior_size is not None:
                # A failed append may have written part of the line.  Cut it back, so the next recorded end is not
                # fused onto a half line (which _read_ledger would skip as one malformed line).
                try:
                    os.ftruncate(fd, prior_size)
                except OSError:
                    pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass

    def _remember_end(self, entry: dict | None) -> None:
        if entry is None or entry.get("trial_end") is None:
            return
        if self._earliest_end is None or date.fromisoformat(entry["trial_end"]) < date.fromisoformat(self._earliest_end["trial_end"]):
            self._earliest_end = {"trial_end": entry["trial_end"]}

    def _persist_trial_end(self, entry: dict) -> None:
        if not self._folder_ok():
            return
        self._remember_end(entry)
        self._append_ledger(entry)
        payload = json.dumps({"trial_end": entry["trial_end"]}, sort_keys=True, separators=(",", ":")) + "\n"
        for path in (self._trial_end_path(), self._trial_end_copy_path()):
            try:
                I.require_regular_or_absent(path, "trial-end")
                I._atomic_write(path, payload, "trial-end")
            except I.Refuse:
                continue

    def _heal_trial_end(self, recorded: dict) -> None:
        """Rewrite either copy that is missing, unreadable or later than the earliest recorded end."""
        for path in (self._trial_end_path(), self._trial_end_copy_path()):
            if self._read_trial_end(path) != recorded:
                self._persist_trial_end(recorded)
                return

    def _recorded_trial_end(self) -> dict | None:
        """The earliest readable recorded trial end: the trial folder, the copy beside it, the ledger, or this instance's memory."""
        found = [r for r in (self._read_trial_end(self._trial_end_path()), self._read_trial_end(self._trial_end_copy_path()),
                             self._read_ledger(), self._earliest_end)
                 if r is not None]
        if not found:
            return None
        earliest = min(found, key=lambda r: date.fromisoformat(r["trial_end"]))
        self._remember_end(earliest)
        return earliest

    def _read_trial_end(self, path: Path) -> dict | None:
        try:
            raw = I.read_bytes(path, "trial-end", missing_ok=True)
        except I.Refuse:
            return None
        if not raw:
            return None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            return None
        if not isinstance(data, dict):
            return None
        trial_end = data.get("trial_end")
        if not isinstance(trial_end, str):
            return None
        try:
            date.fromisoformat(trial_end)
        except ValueError:
            return None
        return {"trial_end": trial_end}

    def _entry_for_erase(self) -> dict:
        """The earliest known trial end: the gate entry or the one recorded at first start.

        The recorded date only moves earlier, never later, so a later gate entry never
        extends retention.  With no readable date and adapter data on disk, erase now.

        D3 (re-check 4): the date is also kept in a copy beside the trial folder, and
        the earliest readable copy wins, so deleting or corrupting trial-end.json and
        then adding a later gate entry never extends retention.  With no gate entry
        and trial-end.json unreadable while adapter data exists, erase now (fail
        toward erasing), even if the copy is readable.
        """
        inside = self._read_trial_end(self._trial_end_path())
        recorded = self._recorded_trial_end()
        try:
            entry = self._present_entry()
        except AdapterRefused:
            entry = None
        if entry is not None:
            if recorded is None and self._has_adapter_data():
                # Re-check 5: every record of the end is gone while trial data exists.  Never
                # adopt the gate's (possibly later) date; refuse instead.
                self._refuse(TRIAL_END_REFUSAL)
            if recorded is None or date.fromisoformat(entry["trial_end"]) < date.fromisoformat(recorded["trial_end"]):
                self._persist_trial_end(entry)
                return entry
            self._heal_trial_end(recorded)
            return recorded
        if inside is None and self._has_adapter_data():
            return {"trial_end": None}
        if recorded is not None:
            self._heal_trial_end(recorded)
            return recorded
        raise AdapterRefused("owner exception is missing or invalid")

    def _has_adapter_data(self) -> bool:
        for path in (self.db_path, _ingested_path(self.trial_dir)):
            try:
                os.lstat(path)
            except FileNotFoundError:
                continue
            except OSError:
                return True
            return True
        return False

    def _refuse_if_erased(self, now: datetime) -> dict:
        """Purge and refuse once the erase date has passed, even mid-run.

        Runs even if the gate entry is expired, removed or closed, the gate
        file is missing, or a KILL file is present.  KILL never stops erasure.
        """
        entry = self._entry_for_erase()
        if self._expired(entry, now):
            self._purge_expired(now)
            raise TrialExpired(ERASED_ANSWER)
        return entry

    def _with_trial_lock(self, fn) -> bool:
        """Run fn while holding the receiver flock.  Return False if the lock is already held."""
        try:
            with R.trial_lock(self.trial_dir):
                fn()
            return True
        except R.RefuseToStart as exc:
            if exc.word == "lock":
                return False
            raise

    def _purge_inbox(self, now: datetime) -> dict | None:
        return I.purge(self.inbox_path, self.erasures_log, now)

    def _purge_inbox_now(self, now: datetime, files: int, records: int, nbytes: int) -> tuple[int, int, int]:
        erased = I.purge(self.inbox_path, self.erasures_log, now)
        if erased:
            files += int(erased.get("files_removed") or 0)
            records += int(erased.get("records_removed") or 0)
            nbytes += int(erased.get("bytes") or 0)
        size = _unlink(self.inbox_path)
        if size:
            files += 1
            nbytes += size
        return files, records, nbytes

    def _purge_expired(self, now: datetime) -> None:
        files = 0
        records = 0
        nbytes = 0

        def _inbox():
            nonlocal files, records, nbytes
            files, records, nbytes = self._purge_inbox_now(now, files, records, nbytes)

        if self._folder_ok():
            self._with_trial_lock(_inbox)
        if self._kernel is not None:
            self._kernel.close()
            self._kernel = None
        self._opened = None
        # Adapter-owned files are unlinked outside the receiver lock so a held
        # lock cannot leave receipts, samples or the kernel DB behind.
        owned = (
            _ingested_path(self.trial_dir),
            self._samples_path(),
            self.db_path,
            Path(str(self.db_path) + "-wal"),
            Path(str(self.db_path) + "-shm"),
        )
        for path in owned:
            size = _unlink(path)
            if size:
                files += 1
                if path == self.db_path or str(path).startswith(str(self.db_path) + "-"):
                    records += 1
                nbytes += size
        if files or records or nbytes:
            try:
                I.append_erase(self.erasures_log, now=now, files_removed=max(files, 1), records_removed=max(records, 1), nbytes=nbytes)
            except I.Refuse:
                pass

    def start(self) -> None:
        self._require_safe_path()
        if self._gone():
            return
        self.trial_dir.mkdir(parents=True, exist_ok=True)
        self._require_safe_path()
        self._ensure_samples_loaded()
        self._sample()
        now = self._now()
        self._refuse_if_erased(now)
        if self._killed():
            return
        try:
            self._entry = self._require_live_entry()
        except AdapterRefused:
            raise
        self._note_first_receipt(self._rows())
        self._with_trial_lock(lambda: self._purge_inbox(now))
        self._open_kernel()
        self._ingest()

    def _rows(self) -> list[dict]:
        try:
            return I.read_rows(self.inbox_path)
        except I.Refuse:
            return []

    def _note_first_receipt(self, rows: list[dict]) -> None:
        """Remember the oldest receipt ever seen, so 'since' can tell when older rows were purged."""
        oldest = _oldest_receipt(rows)
        if oldest is not None and (self._first_receipt is None or datetime.__lt__(oldest, self._first_receipt)):
            self._first_receipt = oldest
            self._persist_samples()

    def _open_kernel(self) -> EvidenceKernel:
        if self._kernel is not None:
            return self._kernel
        self._require_safe_path()
        if not self._folder_ok():
            self._refuse(IDENTITY_REFUSAL)
        kernel = EvidenceKernel(self.db_path, self._kernel_clock, {ADAPTER_REF: InboxParser()})
        self._kernel = kernel
        self._opened = self._identity()
        if self._opened is None:
            self._refuse(IDENTITY_REFUSAL)
        self._guard()  # before writing anything to an existing ledger
        _ensure_registered(kernel, self._refuse)
        self._guard()
        if self._identity() != self._opened:
            self._refuse(IDENTITY_REFUSAL)
        return kernel

    def _ingest(self) -> None:
        if self._gone() or self._killed():
            return
        now = self._now()
        self._refuse_if_erased(now)
        kernel = self._open_kernel()
        self._guard()
        try:
            seen = _prune_receipts(_ingested_receipts(self.trial_dir), now)
        except I.Refuse as exc:
            raise AdapterRefused("ingested-receipts.json is unusable") from exc
        rows = self._rows()
        self._note_first_receipt(rows)
        for row in _readable_rows(rows):
            receipt = row.get("received_at")
            if receipt in seen:
                continue
            raw = _row_state(row)
            state = normalize_state(raw)
            if state is None and not _no_value(raw):
                seen.add(receipt)
                continue
            kernel.ingest(SOURCE_ID, _payload(row))
            seen.add(receipt)
        seen = _prune_receipts(seen, now)
        if not self._folder_ok():
            return
        try:
            _write_ingested(self.trial_dir, seen)
        except I.Refuse as exc:
            raise AdapterRefused("ingested-receipts.json is unusable") from exc

    def answer(self, now: datetime | None = None):
        self._check_refused()
        if self._gone():
            return GONE_ANSWER
        self._require_safe_path()
        self._ensure_samples_loaded()
        self._sample()
        when = _plain(_aware(now)) if now is not None else self._now()
        self._refuse_if_erased(when)
        if self._killed():
            return K.STOPPED_ANSWER
        self._require_live_entry()
        try:
            if self._kernel is None:
                self.start()
                if self._killed():
                    return K.STOPPED_ANSWER
            else:
                self._ingest()
            if self._gone() or self._kernel is None:
                return GONE_ANSWER
            self._guard()
            return _explain(self, when)
        except sqlite3.Error:
            # An erase landing mid-scan: report the stop, not a database error.
            if self._gone():
                return GONE_ANSWER
            raise

    def close(self) -> None:
        if self._kernel is not None:
            self._kernel.close()
            self._kernel = None
        self._opened = None


def _ingested_path(trial_dir: Path) -> Path:
    return trial_dir / "ingested-receipts.json"


def _ingested_receipts(trial_dir: Path) -> set[str]:
    path = _ingested_path(trial_dir)
    raw = I.read_bytes(path, RECEIPTS_WORD, missing_ok=True)
    if not raw:
        return set()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return set()
    return set(data) if isinstance(data, list) else set()


def _write_ingested(trial_dir: Path, seen: set[str]) -> None:
    path = _ingested_path(trial_dir)
    I.require_regular_or_absent(path, RECEIPTS_WORD)
    I._atomic_write(path, json.dumps(sorted(seen), separators=(",", ":")), RECEIPTS_WORD)


def _receipt_time(stamp: str) -> datetime | None:
    if not isinstance(stamp, str):
        return None
    try:
        when = parse_utc(stamp) if stamp.endswith("Z") else datetime.fromisoformat(stamp)
    except ValueError:
        return None
    # A timezone-naive stamp ("2026-11-18T20:09:10", "2026-11-18") cannot be compared with the aware clock.
    if when.tzinfo is None or when.utcoffset() is None:
        return None
    try:
        # Normalize to UTC.  An extreme offset stamp ("0001-01-01T00:00:00+05:00") cannot be expressed in UTC;
        # left as is, it later raises OverflowError in fmt_utc when the first receipt is saved.
        return when.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _prune_receipts(seen: set[str], now: datetime) -> set[str]:
    """Drop ingested receipt times older than the 48 h inbox retention."""
    cutoff = datetime.__sub__(_plain(now), D.INBOX_RETENTION)
    kept = set()
    for stamp in seen:
        when = _receipt_time(stamp)
        if when is not None and datetime.__ge__(when, cutoff):
            kept.add(stamp)
    return kept


def _change_since(rows: list[dict], current_state: str | None) -> datetime | None:
    """The time the currently displayed state began (spec 4.1), not the last heartbeat."""
    if current_state is None:
        return None
    change = None
    previous = None
    ordered = sorted(_readable_rows(rows), key=lambda row: row.get("received_at") or "")
    for row in ordered:
        raw = _row_state(row)
        state = normalize_state(raw)
        if state is None:
            if raw is None or _no_value(raw):
                # An outage (null, unavailable, unknown) breaks the run: the next value is a new change.
                previous = None
            continue
        if state == current_state and previous != current_state:
            change = _receipt_time(row.get("received_at"))
        previous = state
    return change


def _oldest_receipt(rows: list[dict]) -> datetime | None:
    times = [t for t in (_receipt_time(row.get("received_at")) for row in rows if isinstance(row, dict)) if t is not None]
    return min(times) if times else None


def _since_is_a_lower_bound(rows: list[dict], change: datetime, first_receipt: datetime | None) -> bool:
    """True when the run starts at the oldest kept row and an older row was seen and purged (48 h inbox).

    Then the true change may be earlier, so the answer says "since at least".  Rows the
    receiver purged before this adapter ever read the inbox cannot be seen (stated limit).
    """
    oldest = _oldest_receipt(rows)
    if oldest is None or datetime.__ne__(change, oldest):
        return False
    return first_receipt is None or datetime.__lt__(first_receipt, oldest)


def _second_epoch_lines(adapter: "Adapter") -> list:
    if _second_epoch_dropped(adapter.trial_dir):
        return [ex._line("NOTE_R0_SECOND_EPOCH", (RESOURCE, PROPERTY))]
    return []


def _second_epoch_dropped(trial_dir: Path) -> bool:
    """True when #31's counts log recorded a REPLAY_SECOND_EPOCH drop (spec 221)."""
    path = trial_dir / "receiver.log"
    try:
        rows = I.read_rows(path)
    except I.Refuse:
        return False
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") != "counts":
            continue
        dropped = row.get("dropped")
        if not isinstance(dropped, dict):
            continue
        raw = dropped.get("REPLAY_SECOND_EPOCH")
        if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
            return True
    return False


def guard_problem(kernel: EvidenceKernel) -> str | None:
    """Why the kernel ledger is outside the R0 exception, or None.

    Reads only the kernel's read-only audit view (``events``).  Fails closed if
    the ledger cannot be read or a record has an unexpected shape.
    """
    try:
        sources = kernel.events("source_registered")
        resources = kernel.events("resource_registered")
        proposed = kernel.events("mapping_proposed")
    except Exception:
        return "the kernel ledger cannot be read"
    for event in sources:
        if event.get("source_id") != SOURCE_ID:
            return "a source other than the R0 exception is registered"
    for event in resources:
        body = event.get("body")
        spec = body.get("spec") if isinstance(body, dict) else None
        if not isinstance(spec, dict) or spec.get("resource_id") != RESOURCE:
            return "a resource other than tv_media is registered"
    for event in proposed:
        body = event.get("body")
        mapping = body.get("mapping") if isinstance(body, dict) else None
        if event.get("source_id") != SOURCE_ID or not isinstance(mapping, dict) or mapping.get("source_id") != SOURCE_ID:
            return "a mapping for another source was proposed"
        targets = mapping.get("targets")
        if not isinstance(targets, list) or not targets:
            return "a mapping with no readable targets was proposed"
        for target in targets:
            if not isinstance(target, dict) or (target.get("resource_id"), target.get("property")) != (RESOURCE, PROPERTY):
                return "a mapping targets something other than tv_media.media_state"
    return None


def _ensure_registered(kernel: EvidenceKernel, on_refuse=None) -> None:
    """The one exact R0 registration, then the governance writes on this kernel instance are reserved.

    After this returns, any call to them through this kernel object is refused
    (``on_refuse`` fails the adapter closed).  A caller that goes around the
    instance, through the class, is caught by the runtime guard before the next
    ingest or answer.
    """
    try:
        _register_exact(kernel)
    finally:
        def _reserved(*_args, **_kwargs):
            if on_refuse is not None:
                on_refuse("governance writes are reserved on the R0 kernel")
            raise AdapterRefused("governance writes are reserved on the R0 kernel")

        kernel.propose_mapping = _reserved
        kernel.approve_mapping = _reserved
        kernel.register_source = _reserved
        kernel.register_resource = _reserved
        kernel.revoke_mapping = _reserved


def _register_exact(kernel: EvidenceKernel) -> None:
    media = PropertySpec(ValueType.ENUM, enum_values=("playing", "paused", "idle", "buffering", "other"),
                         max_ttl_seconds=MEDIA_TTL, consequential_values=("playing", "paused", "idle", "buffering", "other"))
    power = PropertySpec(ValueType.ENUM, enum_values=("on", "off"), max_ttl_seconds=MEDIA_TTL, consequential_values=())
    kernel.register_resource(ResourceSpec(RESOURCE, "media_player", DISPLAY, {"media_state": media, "power": power}), actor=ACTOR)
    kernel.register_source(SOURCE_ID, "read-only HA TV media_state (R0 trial)", actor=ACTOR)
    if kernel.events("mapping_approved"):
        return
    mapping = SourceMapping(
        SOURCE_ID, SCHEMA, ADAPTER_REF,
        {(RESOURCE, PROPERTY): TargetSpec(ttl_seconds=MEDIA_TTL, codes={s: s for s in ("playing", "paused", "idle", "buffering", "other")})},
    )
    mid = kernel.propose_mapping(mapping, actor=ACTOR)
    cases = [_case(state) for state in ("playing", "paused", "idle", "buffering", "other")]
    kernel.approve_mapping(mid, actor=ACTOR, rationale="synthetic fixture observations of the five stored states", cases=cases)


def _case(state: str) -> ConformanceCase:
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    payload = json.dumps({"schema": SCHEMA, "state": state, "received_at": at.strftime("%Y-%m-%dT%H:%M:%S.%fZ")},
                         sort_keys=True, separators=(",", ":")).encode("ascii")
    return ConformanceCase(payload, at, (ExpectedObservation(RESOURCE, PROPERTY, state, at),),
                           provenance="synthetic fixture (R0-PR3 tests; no household data)")


def _flags_for(adapter: Adapter, rows: list[dict], current_state: str | None, last_receipt: datetime | None) -> frozenset:
    flags = set()
    for row in _readable_rows(rows):
        if normalize_state(_row_state(row)) != current_state:
            continue
        carried = row.get("flags")
        try:
            items = iter(carried) if carried else iter(())
        except TypeError:
            continue  # flags is not a list (e.g. an int): the row is still a reading, its flags are unreadable
        for raw in items:
            try:
                known = raw in _CARRIED
            except TypeError:
                continue  # an unhashable flag item is not a carried code
            if known:
                flags.add(raw)
    if last_receipt is not None and C.post_wake(last_receipt, adapter._woke_at):
        flags.add("POST_WAKE")
    return frozenset(flags)


def _point_receipt(point) -> datetime | None:
    if point.observed_window is not None:
        return point.observed_window[1]
    if point.last_observed is not None:
        return point.last_observed[1]
    return None


def _point_since(point) -> datetime | None:
    if point.observed_window is not None:
        return point.observed_window[0]
    if point.last_observed is not None:
        return point.last_observed[1]
    return None


def _explain(adapter: Adapter, now: datetime):
    inf.check_links(LINKS, SPECS)
    kernel = adapter._kernel
    name = '"TV"'
    lines: list[ex.Line] = []
    media = tl.observe(kernel, RESOURCE, PROPERTY, now=now, roots={SOURCE_ID: "tv_device"})
    power = tl.observe(kernel, RESOURCE, "power", now=now, roots={SOURCE_ID: "tv_device"})
    last_receipt = _point_receipt(media)
    slept_at = adapter._woke_at
    current = C.is_current(last_receipt, now, slept_at)
    valued = media.status in (Status.KNOWN, Status.ESTIMATED) and media.estimate in _DISPLAYABLE
    if not valued or not current:
        stamp = slept_at if slept_at is not None and last_receipt is not None and datetime.__ge__(slept_at, last_receipt) else last_receipt
        lines.append(ex._line("UNK_R0_NO_CURRENT", (RESOURCE, PROPERTY), time=ex._time(stamp)))
        lines.append(ex._line("UNK_NO_SOURCE", (RESOURCE, "power"), name=name, prop="power"))
        lines.extend(_second_epoch_lines(adapter))
        return ex.Explanation(tuple(lines), None)

    try:
        rows = I.read_rows(adapter.inbox_path)
    except I.Refuse:
        rows = []
    flags = _flags_for(adapter, rows, media.estimate, last_receipt)
    if flags:
        media = replace(media, uncertainties=tuple(sorted(set(media.uncertainties) | set(flags), key=str)))
    points = {media.target: media, power.target: power}
    inferences, notes = inf.infer(points, LINKS)
    change = _change_since(rows, media.estimate)
    since = change or _point_since(media)
    since_text = ex._time(since)
    if change is not None and _since_is_a_lower_bound(rows, change, adapter._first_receipt):
        since_text = "at least " + since_text
    lines.append(ex._line("OBS_R0_MEDIA", (RESOURCE, PROPERTY),
                          value=ex._value(media.estimate), age=ex._age(last_receipt, now), since=since_text))
    lines.append(ex._line("UNK_NO_SOURCE", (RESOURCE, "power"), name=name, prop="power"))
    lines.extend(_inference_lines(inferences, notes, name))
    lines.extend(_second_epoch_lines(adapter))
    return ex.Explanation(tuple(lines), inferences)


def _carried_text(code):
    """A carried code for INF_CARRIED.  Strings (including str-based kernel reasons) pass unchanged; any other enum by its value;
    anything else by str().  Explicit, not getattr (spec 4.3, hidden set 3 C45)."""
    if isinstance(code, str):
        return code
    if isinstance(code, enum.Enum):
        return code.value
    return str(code)


def _inference_lines(infs, notes, name: str) -> list[ex.Line]:
    out = []
    rule_of_thumb = False
    for i in infs:
        if i.rule_id == "R-MEDIA-POWER":
            out.append(ex._line("INF_MEDIA_ON", i.subject, name=name, value=ex._value(i.value)))
        elif i.rule_id == "R-MEDIA-POWER-WEAK":
            out.append(ex._line("INF_MEDIA_MAYBE", i.subject, name=name, value=ex._value(i.value)))
        else:
            continue
        for code in i.uncertainties:
            phrase = ex._phrase(_carried_text(code))
            out.append(ex._line("INF_CARRIED", i.subject, carried=phrase))
        if i.strength is inf.Strength.SUGGESTS and not rule_of_thumb:
            out.append(ex._line("NOTE_RULE_OF_THUMB", i.subject))
            rule_of_thumb = True
    for n in notes:
        if n.code == "MEDIA_SAYS_NOTHING":
            out.append(ex._line("NOTE_MEDIA_SILENT", n.subject, name=name))
    return out
