"""R0-PR3 adapter: inbox -> a separate R0 kernel DB, answers only through the M1 choke point.

Runtime refuses unless the live gate file holds a valid owner_exceptions entry.  Tests may
point ``gate_path`` at a fixture copy; the default path is the live file and never a tests/
fixture.  Authorizes nothing live.  Does not import tools/.  Does not call kernel.project.
"""
from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path

from guppi.awareness import explain as ex
from guppi.awareness import infer as inf
from guppi.awareness import timeline as tl
from guppi.kernel import (
    ConformanceCase, EvidenceKernel, ExpectedObservation, PropertySpec, ResourceSpec, SourceMapping, TargetSpec, ValueType,
)

from . import currency as C
from . import defaults as D
from . import inbox as I
from . import kill as K
from .exception_check import (
    KERNEL_DB_PATH, PROPERTY, RESOURCE, SOURCE_ID, OwnerExceptionError, load_gate, today_chicago, valid_entry,
)
from .payload import SCHEMA, InboxParser, normalize_state, parse_utc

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
_CARried = {"CLOCK_AHEAD": "CLOCK_AHEAD", "SEQ_RESET": "SEQ_RESET", "POST_WAKE": "POST_WAKE"}


class AdapterRefused(RuntimeError):
    """The live (or supplied) gate has no valid owner exception; the adapter will not register or answer."""


class TrialExpired(RuntimeError):
    """Trial end plus 7 days has passed; the adapter refused to run and purged the trial DB."""


def _aware(now: datetime) -> datetime:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now


def _payload(row: dict) -> bytes:
    state = normalize_state(row.get("state"))
    body = {"schema": SCHEMA, "state": state, "received_at": row["received_at"]}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _trial_end_at(entry: dict) -> datetime:
    day = date.fromisoformat(entry["trial_end"])
    return datetime.combine(day, dtime.min, tzinfo=timezone.utc) + D.DB_DELETE_AFTER_TRIAL


class Adapter:
    def __init__(self, trial_dir, *, clock=None, monotonic=None, gate_path: Path | None = None, today: date | None = None):
        self.trial_dir = Path(trial_dir)
        self.clock = clock or (lambda: datetime.now(tz=timezone.utc))
        self._monotonic = monotonic or time.monotonic
        self.gate_path = Path(gate_path) if gate_path is not None else DEFAULT_GATE
        self._today = today
        self.inbox_path = self.trial_dir / "inbox.jsonl"
        self.db_path = self.trial_dir / "r0-kernel.sqlite"
        self.erasures_log = self.trial_dir / "erasures.log"
        self._kernel: EvidenceKernel | None = None
        self._samples: list[tuple[datetime, float]] = []
        self._entry: dict | None = None
        self._woke_at: datetime | None = None

    def _now(self) -> datetime:
        return _aware(self.clock())

    def _today_date(self) -> date:
        return self._today if self._today is not None else today_chicago()

    def _sample(self) -> None:
        self._samples.append((self._now(), float(self._monotonic())))
        woke = C.sleep_between(self._samples)
        if woke is not None:
            self._woke_at = woke

    def _entry_or_none(self):
        try:
            gate = load_gate(self.gate_path)
            return valid_entry(gate, self._today_date())
        except (OwnerExceptionError, OSError, ValueError, json.JSONDecodeError):
            raise AdapterRefused("owner exception is missing or invalid") from None

    def _require_entry(self) -> dict:
        entry = self._entry_or_none()
        if entry is None:
            raise AdapterRefused("owner exception is missing or invalid")
        return entry

    def _expired(self, entry: dict, now: datetime) -> bool:
        return now >= _trial_end_at(entry)

    def _purge_expired(self, now: datetime) -> None:
        files = 0
        records = 0
        nbytes = 0
        erased = I.purge(self.inbox_path, self.erasures_log, now)
        if erased:
            files += int(erased.get("files_removed") or 0)
            records += int(erased.get("records_removed") or 0)
            nbytes += int(erased.get("bytes") or 0)
        if self._kernel is not None:
            self._kernel.close()
            self._kernel = None
        if self.db_path.exists():
            size = self.db_path.stat().st_size
            self.db_path.unlink()
            files += 1
            records += 1
            nbytes += size
            I.append_erase(self.erasures_log, now=now, files_removed=1, records_removed=1, nbytes=size)

    def start(self) -> None:
        self._sample()
        now = self._now()
        if K.adapter_must_stop(self.trial_dir):
            return
        entry = self._require_entry()
        if self._expired(entry, now):
            self._purge_expired(now)
            raise TrialExpired("trial end plus 7 days has passed; the adapter refused and purged")
        self._entry = entry
        self.trial_dir.mkdir(parents=True, exist_ok=True)
        I.purge(self.inbox_path, self.erasures_log, now)
        self._open_kernel()
        self._ingest()

    def _open_kernel(self) -> EvidenceKernel:
        if self._kernel is not None:
            return self._kernel
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        kernel = EvidenceKernel(self.db_path, self.clock, {ADAPTER_REF: InboxParser()})
        _ensure_registered(kernel)
        self._kernel = kernel
        return kernel

    def _ingest(self) -> None:
        if K.adapter_must_stop(self.trial_dir):
            return
        kernel = self._open_kernel()
        seen = _ingested_receipts(self.trial_dir)
        for row in I.read_rows(self.inbox_path):
            receipt = row.get("received_at")
            if receipt in seen:
                continue
            state = normalize_state(row.get("state"))
            if state is None:
                seen.add(receipt)
                continue
            when = parse_utc(row["received_at"])
            if hasattr(self.clock, "set"):
                self.clock.set(when)
            kernel.ingest(SOURCE_ID, _payload(row))
            seen.add(receipt)
        _write_ingested(self.trial_dir, seen)
        if hasattr(self.clock, "set") and self._samples:
            self.clock.set(self._samples[-1][0])

    def answer(self, now: datetime | None = None):
        self._sample()
        if K.status_answer(self.trial_dir):
            return K.STOPPED_ANSWER
        entry = self._require_entry()
        when = _aware(now) if now is not None else self._now()
        if self._expired(entry, when):
            self._purge_expired(when)
            raise TrialExpired("trial end plus 7 days has passed; the adapter refused and purged")
        if self._kernel is None:
            self.start()
            if K.status_answer(self.trial_dir):
                return K.STOPPED_ANSWER
        return _explain(self, when)

    def close(self) -> None:
        if self._kernel is not None:
            self._kernel.close()
            self._kernel = None


def _ingested_path(trial_dir: Path) -> Path:
    return trial_dir / "ingested-receipts.json"


def _ingested_receipts(trial_dir: Path) -> set[str]:
    path = _ingested_path(trial_dir)
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return set()
    return set(data) if isinstance(data, list) else set()


def _write_ingested(trial_dir: Path, seen: set[str]) -> None:
    path = _ingested_path(trial_dir)
    path.write_text(json.dumps(sorted(seen), separators=(",", ":")))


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


def _ensure_registered(kernel: EvidenceKernel) -> None:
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


def _flags_for(adapter: Adapter, rows: list[dict], current_state: str | None) -> frozenset:
    flags = set()
    for row in rows:
        if normalize_state(row.get("state")) != current_state:
            continue
        for raw in row.get("flags") or ():
            if raw in _CARried:
                flags.add(raw)
    if C.post_wake(adapter._now() if not adapter._samples else adapter._samples[-1][0], adapter._woke_at):
        flags.add("POST_WAKE")
    return frozenset(flags)


def _current_run(rows: list[dict], seen: set[str] | None = None) -> tuple[dict | None, datetime | None, datetime | None]:
    """Latest ingested ingestible row, the receipt of the first row of its current state run, and last receipt.

    Rows that were never ingested (kill mid-inbox, reserved HA states, or a missed receipt)
    must not drive the answer; the kernel is the source of the value, the inbox only of receipts.
    """
    usable = []
    for row in rows:
        receipt = row.get("received_at")
        if seen is not None and receipt not in seen:
            continue
        if normalize_state(row.get("state")) is None:
            continue
        try:
            when = parse_utc(row["received_at"])
        except ValueError:
            continue
        usable.append((when, row))
    if not usable:
        return None, None, None
    usable.sort(key=lambda x: x[0])
    last_when, last_row = usable[-1]
    state = normalize_state(last_row["state"])
    since = last_when
    for when, row in reversed(usable):
        if normalize_state(row["state"]) != state:
            break
        since = when
    return last_row, since, last_when


def _explain(adapter: Adapter, now: datetime):
    inf.check_links(LINKS, SPECS)
    kernel = adapter._kernel
    rows = I.read_rows(adapter.inbox_path)
    last, since, last_receipt = _current_run(rows, _ingested_receipts(adapter.trial_dir))
    slept_at = adapter._woke_at
    current = C.is_current(last_receipt, now, slept_at)
    name = '"TV"'
    lines: list[ex.Line] = []
    if last is None or not current:
        stamp = slept_at if slept_at is not None and last_receipt is not None and slept_at >= last_receipt else last_receipt
        lines.append(ex._line("UNK_R0_NO_CURRENT", (RESOURCE, PROPERTY), time=ex._time(stamp)))
        lines.append(ex._line("UNK_NO_SOURCE", (RESOURCE, "power"), name=name, prop="power"))
        lines.extend(_second_epoch_lines(adapter))
        return ex.Explanation(tuple(lines), None)

    flags = _flags_for(adapter, rows, normalize_state(last["state"]))
    media = tl.observe(kernel, RESOURCE, PROPERTY, now=now, roots={SOURCE_ID: "tv_device"})
    power = tl.observe(kernel, RESOURCE, "power", now=now, roots={SOURCE_ID: "tv_device"})
    if flags:
        media = replace(media, uncertainties=tuple(sorted(set(media.uncertainties) | set(flags), key=str)))
    points = {media.target: media, power.target: power}
    inferences, notes = inf.infer(points, LINKS)
    value = normalize_state(last["state"]) or "other"
    lines.append(ex._line("OBS_R0_MEDIA", (RESOURCE, PROPERTY),
                          value=ex._value(value), age=ex._age(last_receipt, now), since=ex._time(since)))
    # power has no source
    lines.append(ex._line("UNK_NO_SOURCE", (RESOURCE, "power"), name=name, prop="power"))
    # inferences
    lines.extend(_inference_lines(inferences, notes, name))
    lines.extend(_second_epoch_lines(adapter))
    return ex.Explanation(tuple(lines), inferences)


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
            phrase = ex._phrase(code if isinstance(code, str) else getattr(code, "value", str(code)))
            out.append(ex._line("INF_CARRIED", i.subject, carried=phrase))
        if i.strength is inf.Strength.SUGGESTS and not rule_of_thumb:
            out.append(ex._line("NOTE_RULE_OF_THUMB", i.subject))
            rule_of_thumb = True
    for n in notes:
        if n.code == "MEDIA_SAYS_NOTHING":
            out.append(ex._line("NOTE_MEDIA_SILENT", n.subject, name=name))
    return out
