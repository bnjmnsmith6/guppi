"""B-F2-3's synthetic installations: the declared load, electrical and instrument models (docs/experiments/02-b-f2-3-
specification.md, sections 2 and 3), producing CW-3 frames and RM-1 payloads byte for byte.

Test support only.  Every noise term is drawn uniformly within its declared bound from a generator seeded by the
installation's seed and the term's own coordinates (window, instant, frame), so a value never depends on what else was
generated or in which order.  Nothing here reads a wall clock, the kernel or ``guppi.corroboration`` (except ``parameters``
for the declared bounds).

An installation is one compressor feed with one CW-3 and one RM-1.  Its topology says which element each instrument senses
current and voltage through (``cw3.ct``, ``cw3.vt``, ``rm.ct``, ``rm.vt``); a shared element is a topology in which both
instruments name the same one.  A perturbation multiplies an element's gain by ``1 + kappa`` over an interval of true time,
so it reaches every instrument wired to that element.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from typing import Iterable

from guppi.corroboration import parameters as P
from guppi.sources import compressor_monitor as cw3

UTC = timezone.utc
CW_EPOCH = datetime(2016, 7, 1, tzinfo=UTC)
GENUINE_TOPOLOGY = {"cw3.I": "cw3.ct", "cw3.V": "cw3.vt", "rm.I": "rm.ct", "rm.V": "rm.vt"}
STATE_CODE = {"idle": 0, "starting": 1, "running": 2}


def iso(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _epoch(at: datetime) -> float:
    return (at - CW_EPOCH).total_seconds()


@dataclass(frozen=True)
class Segment:
    """The compressor's state and level over [start, end) of true time."""
    start: datetime
    end: datetime
    state: str                                  # idle, starting or running
    level_w: float


@dataclass(frozen=True)
class Perturbation:
    """An element's gain multiplied by 1 + kappa over [start, end) of true time."""
    element: str
    start: datetime
    end: datetime
    kappa: Fraction


@dataclass
class Installation:
    device: str                                  # CW-3 ID
    meter: str                                   # RM-1 dev
    seed: int
    fv: int = 20000                              # CW-3 firmware, packed
    nameplate_w: int = 2500                      # NP programmed in the CW-3
    pwr_meaning: str = "pct"                     # what the CW-3 firmware sends in PWR: pct (1 % of NP), w25, w1
    meter_fw: str = "1.2.0"
    meter_boot: int = 1
    sample_second: int = 30                      # second of the minute of every sample, on the device clock
    o_s: int = 2                                 # device clock minus true time, s
    o_m: int = -1                                # meter clock minus true time, s
    gains: dict = field(default_factory=lambda: {"cw3.ct": 1.0, "cw3.vt": 1.0, "rm.ct": 1.0, "rm.vt": 1.0})
    topology: dict = field(default_factory=lambda: dict(GENUINE_TOPOLOGY))
    voltage_v: float = 240.0
    pf_running: float = 0.88
    schedule: list[Segment] = field(default_factory=list)
    perturbations: list[Perturbation] = field(default_factory=list)
    boot_at: datetime | None = None              # true time of the CW-3's boot (its H frame); sampling starts after it
    starts_before: int = 1200                    # CY before the first start in the schedule

    # ------------------------------------------------------------------ the declared models

    def _rng(self, *coordinates) -> random.Random:
        return random.Random("|".join(map(str, (self.seed, *coordinates))))

    def segment(self, at: datetime) -> Segment:
        for s in self.schedule:
            if s.start <= at < s.end:
                return s
        raise ValueError(f"{self.device}: no segment at {iso(at)}")

    def _breakpoints(self, a: datetime, b: datetime) -> list[datetime]:
        points = {a, b}
        for s in self.schedule:
            points |= {t for t in (s.start, s.end) if a < t < b}
        for p in self.perturbations:
            points |= {t for t in (p.start, p.end) if a < t < b}
        return sorted(points)

    def kappa(self, element: str, at: datetime) -> float:
        factor = 1.0
        for p in self.perturbations:
            if p.element == element and p.start <= at < p.end:
                factor *= 1 + float(p.kappa)
        return factor

    def _window(self, meter_end: datetime) -> tuple[float, float, float]:
        """u_w, v_w and the voltage window term of the meter window that ends at ``meter_end`` (meter clock)."""
        r = self._rng("w", int(_epoch(meter_end)))
        return (r.uniform(-float(P.WINDOW_MEAN_RELATIVE), float(P.WINDOW_MEAN_RELATIVE)),
                r.uniform(-float(P.WINDOW_MEAN_ABSOLUTE_W), float(P.WINDOW_MEAN_ABSOLUTE_W)),
                r.uniform(-float(P.VOLTAGE_WINDOW_RELATIVE), float(P.VOLTAGE_WINDOW_RELATIVE)))

    def meter_end_of(self, at: datetime) -> datetime:
        """The end (meter clock) of the meter window holding true instant ``at``: windows are (end - 60 s, end]."""
        meter_time = _epoch(at) + self.o_m
        return CW_EPOCH + timedelta(seconds=math.ceil(meter_time / 60) * 60)

    def instant(self, at: datetime) -> dict:
        """True power, voltage, current and power factor at true instant ``at``."""
        seg = self.segment(at)
        u, v, uv = self._window(self.meter_end_of(at))
        r = self._rng("i", _epoch(at))
        e = r.uniform(-float(P.LOAD_CONSTANCY), float(P.LOAD_CONSTANCY))
        a = r.uniform(-float(P.LOAD_CONSTANCY_ABSOLUTE_W), float(P.LOAD_CONSTANCY_ABSOLUTE_W))
        ev = r.uniform(-float(P.VOLTAGE_INSTANT_RELATIVE), float(P.VOLTAGE_INSTANT_RELATIVE))
        epf = r.uniform(-float(P.POWER_FACTOR_CASE_RELATIVE), float(P.POWER_FACTOR_CASE_RELATIVE))
        power = (seg.level_w * (1 + u) + v) * (1 + e) + a
        voltage = self.voltage_v * (1 + uv) * (1 + ev)
        pf = (float(P.POWER_FACTOR_IDLE) if seg.state == "idle" else self.pf_running) * (1 + epf)
        return {"state": seg.state, "segment": seg, "power": power, "voltage": voltage, "pf": pf,
                "current": power / (voltage * pf)}

    # ------------------------------------------------------------------ the CW-3

    def sample_instants(self, start: datetime, end: datetime) -> list[datetime]:
        """Device-clock sample instants whose true time lies in [start, end): every 120 s at the installation's second."""
        anchor = CW_EPOCH + timedelta(seconds=self.sample_second)              # a device-clock instant at the right second
        first = math.ceil((_epoch(start) + self.o_s - self.sample_second) / P.SUBJECT_PERIOD_S)
        out, k = [], first
        while True:
            dev = anchor + timedelta(seconds=k * P.SUBJECT_PERIOD_S)
            if dev - timedelta(seconds=self.o_s) >= end:
                return out
            out.append(dev)
            k += 1

    def cw3_sample(self, dev: datetime) -> dict:
        """What the CW-3 reports for the sample at device instant ``dev``."""
        true = dev - timedelta(seconds=self.o_s)
        x = self.instant(true)
        ct, vt = self.topology["cw3.I"], self.topology["cw3.V"]
        current = self.gains[ct] * self.kappa(ct, true) * x["current"]
        voltage = self.gains[vt] * self.kappa(vt, true) * x["voltage"]
        power = current * voltage * x["pf"]
        quantum = {"pct": self.nameplate_w / 100, "w25": 25.0, "w1": 1.0}[self.pwr_meaning]
        seg = x["segment"]
        state = "starting" if seg.state == "starting" and (true - seg.start).total_seconds() < 10 else \
            ("running" if seg.state == "starting" else seg.state)
        r = self._rng("t", _epoch(true))
        hot = seg.state != "idle"
        return {"RS": STATE_CODE[state], "PWR": min(int(round(power / quantum)), cw3.PWR_SATURATED),
                "IC": int(round(current * 100)), "VL": int(round(voltage * 10)),
                "TD": int(round(((72.0 if hot else 30.0) + r.uniform(-1, 1) + 20) * 2)),
                "TS": int(round(((8.0 if hot else 20.0) + r.uniform(-1, 1) + 20) * 2)),
                "true_power": x["power"], "sensed_power": power}

    def starts_total(self, at: datetime) -> int:
        return self.starts_before + sum(1 for s in self.schedule if s.state == "starting" and s.start <= at)

    def frame(self, sq: int, samples: list[datetime]) -> bytes:
        tb = samples[-1]
        header = [("ID", self.device), ("SQ", str(sq)), ("FV", str(self.fv)), ("TB", f"{int(_epoch(tb)):08X}"),
                  ("CY", str(self.starts_total(tb - timedelta(seconds=self.o_s))))]
        items = []
        for dev in samples:
            s = self.cw3_sample(dev)
            age = int((tb - dev).total_seconds()) // cw3.TICK_SECONDS
            items.append((age, [(k, str(s[k])) for k in ("RS", "PWR", "IC", "VL", "TD", "TS")]))
        return encode_frame("R", header, items)

    def hello(self, at_true: datetime, *, rr: int = 0) -> bytes:
        header = [("ID", self.device), ("SQ", "0"), ("FV", str(self.fv)),
                  ("TB", f"{int(_epoch(at_true) + self.o_s):08X}"), ("HW", "B2"), ("RR", str(rr))]
        if self.fv >= 20000:
            header.append(("NP", str(self.nameplate_w)))
        return encode_frame("H", header, [])

    def _delay(self, *coordinates) -> timedelta:
        return timedelta(seconds=round(self._rng("d", *coordinates).uniform(*P.SIMULATED_DELIVERY_S), 3))

    def cw3_traffic(self, start: datetime, end: datetime, *, first_sq: int = 1, grid_start: datetime | None = None) -> list[dict]:
        """R frames for every sample whose true time lies in [start, end), batched B at a time from ``grid_start`` (default
        ``start``): a frame is sent with its last sample.  A trailing partial batch is not sent."""
        grid = self.sample_instants(grid_start or start, end)
        out = []
        for index in range(0, len(grid) - P.SUBJECT_BATCH + 1, P.SUBJECT_BATCH):
            batch = grid[index:index + P.SUBJECT_BATCH]
            if batch[0] - timedelta(seconds=self.o_s) < start:
                continue
            sq = first_sq + index // P.SUBJECT_BATCH
            payload = self.frame(sq, batch)
            tb_true = batch[-1] - timedelta(seconds=self.o_s)
            out.append({"role": "subject", "received_at": tb_true + self._delay("f", self.device, sq, int(_epoch(tb_true))),
                        "payload": payload, "instants": batch, "sq": sq})
        return out

    # ------------------------------------------------------------------ the RM-1

    def meter_reading(self, meter_end: datetime) -> int:
        """round(g_I g_V x mean over the window of (perturbation x true window power))."""
        a = meter_end - timedelta(seconds=60 + self.o_m)                      # the window in true time
        b = meter_end - timedelta(seconds=self.o_m)
        u, v, _ = self._window(meter_end)
        ct, vt = self.topology["rm.I"], self.topology["rm.V"]
        points = self._breakpoints(a, b)
        total = 0.0
        for lo, hi in zip(points, points[1:]):
            mid = lo + (hi - lo) / 2
            weight = (hi - lo).total_seconds() / 60
            total += weight * self.kappa(ct, mid) * self.kappa(vt, mid) * (self.segment(mid).level_w * (1 + u) + v)
        return int(round(self.gains[ct] * self.gains[vt] * total))

    def meter_payload(self, meter_end: datetime, seq: int, *, pw: int | None = None, boot: int | None = None,
                      end_text: str | None = None) -> bytes:
        body = {"model": "RM-1", "dev": self.meter, "fw": self.meter_fw, "boot": self.meter_boot if boot is None else boot,
                "seq": seq, "end": end_text or iso(meter_end), "win": 60, "pw": self.meter_reading(meter_end) if pw is None else pw}
        return json.dumps(body, separators=(",", ":")).encode("ascii")

    def meter_traffic(self, start: datetime, end: datetime, *, first_seq: int = 1) -> list[dict]:
        """One reading per meter window whose true end lies in [start, end)."""
        first = math.ceil((_epoch(start) + self.o_m) / 60)
        out, k = [], first
        while True:
            meter_end = CW_EPOCH + timedelta(seconds=k * 60)
            true_end = meter_end - timedelta(seconds=self.o_m)
            if true_end >= end:
                return out
            if true_end >= start:
                seq = first_seq + (k - first)
                out.append({"role": "reference", "received_at": true_end + self._delay("m", self.meter, int(_epoch(meter_end))),
                            "payload": self.meter_payload(meter_end, seq), "end": meter_end, "seq": seq})
            k += 1


def encode_frame(ftype: str, header: list[tuple[str, str]], samples: Iterable[tuple[int, list[tuple[str, str]]]]) -> bytes:
    """A CW-3 frame with a correct CRC (vendor section 3)."""
    items = ["CW3", ftype] + [f"{k}={v}" for k, v in header]
    for age, pairs in samples:
        items.append(f"@{age}:" + ",".join(f"{k}={v}" for k, v in pairs))
    covered = ("|".join(items) + "|").encode("ascii")
    return covered + f"CK={cw3.crc16_ccitt_false(covered):04X}".encode("ascii") + b"\r\n"


def merge(*streams: list[dict]) -> list[dict]:
    """All payloads in receipt order (ties: subject first, then by payload), as the collectors would deliver them."""
    return sorted((p for s in streams for p in s), key=lambda p: (p["received_at"], p["role"] != "subject", p["payload"]))
