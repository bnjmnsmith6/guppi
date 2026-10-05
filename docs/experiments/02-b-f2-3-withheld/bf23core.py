"""Core of the blind B-F2-3 withheld-case generator: wire encoders, the declared synthetic models, a model of the ledger the
harness will build, and an independent reading of the specification (version 1) used to predict every expected value.

Written from docs/experiments/02-b-f2-3-specification.md (version 1), parameters.py, derivation.py (read, not imported),
the CW-3 vendor document, the RM-1 adapter and B-F2-1 v1.  Standard library only.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction as F
from pathlib import Path
from typing import Any

UTC = timezone.utc
HERE = Path(__file__).resolve().parent
EPOCH0 = datetime(1970, 1, 1, tzinfo=UTC)
CW_EPOCH = datetime(2016, 7, 1, tzinfo=UTC)

SUBJ = "cw3-collector"
D1, D2 = "7C41D9", "2E90B4"
R1, R2 = "hvac.compressor.7c41d9", "hvac.compressor.2e90b4"
METERS = {"RM-00417": R1, "RM-00418": R2, "RM-00419": R1, "RM-00420": R2}
STD_METER_SOURCE = {R1: "rm1-7c41d9", R2: "rm1-2e90b4"}
STD_METER = {R1: "RM-00417", R2: "RM-00418"}
CW3_ACTOR, METER_ACTOR, OPERATOR = "commissioning-engineer", "metrology-lab", "operator"

PARAMETERS_DIGEST = "269b7c7be11091662336dd268ac1ce3170149a94e068673574b20adc46f85a79"
RELATION = {"pct": "7d8750939c4c36d8a0fab3d6027c801a25f005e8ffcc3d149fb0ca8c5e604a9e",
            "w": "23f8f261efa60d497cd21e26caa60226a21282c80336b22f5ab2e009cc840894"}
BF21 = {"pct": "f0de905d787200ac43441ce5f71c4995e92f5fc4525883a56b54ebdf493f91f5",
        "w": "8335d15695f74a441fe35ebe3b4c42ad6d1e725ae4d03f22371a3f124ae1847e"}
ACCEPTED_MODES = ["firmware_data_path_identity", "calibration_lineage", "undeclared_circular_calibration",
                  "adapter_helper_modules", "adapter_code_copied", "rewiring_while_case_valid",
                  "perturbation_location_asserted", "partial_coupling_below_epsilon", "shared_environment",
                  "same_quantity_definition", "wrong_feed_same_steps", "chance_agreement_within_s_min",
                  "dithered_or_smoothed_echo", "undetected_level_change", "clock_behind", "lost_h_frame",
                  "commissioning_change", "case_selection", "one_actor_two_names", "forgery"]
PROP_OF_BINDING = {"pct": "power_pct_of_nameplate", "w": "power_w"}


def res_of(device: str) -> str:
    return "hvac.compressor." + device.lower()


def canon_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def canonical_sha256(obj: Any) -> str:
    return sha256(canon_json(obj))


# ===================================================================================== time

def iso(t: datetime) -> str:
    t = t.astimezone(UTC)
    if t.microsecond:
        return t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def S(x: float) -> timedelta:
    return timedelta(seconds=x)


def us(t: datetime) -> int:
    return (t - EPOCH0) // timedelta(microseconds=1)


def from_us(x: int) -> datetime:
    return EPOCH0 + timedelta(microseconds=x)


def next_minute(t: datetime) -> datetime:
    """The first whole minute strictly after t."""
    return t.replace(second=0, microsecond=0) + timedelta(minutes=1)


def on_minute(t: datetime) -> bool:
    return t.second == 0 and t.microsecond == 0


def ms_round(t: datetime) -> datetime:
    return t.replace(microsecond=(t.microsecond // 1000) * 1000)


# ===================================================================================== wire encoders

def crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def encode_frame(ftype: str, header: list[tuple[str, str]], samples: list[tuple[int, list[tuple[str, str]]]]) -> bytes:
    parts = ["CW3", ftype] + [f"{k}={v}" for k, v in header] + \
            [f"@{age}:" + ",".join(f"{k}={v}" for k, v in items) for age, items in samples]
    covered = "|".join(parts) + "|"
    return (covered + f"CK={crc16_ccitt_false(covered.encode('ascii')):04X}\r\n").encode("ascii")


def tb_hex(t: datetime) -> str:
    return f"{int((t - CW_EPOCH).total_seconds()):08X}"


def encode_reading(dev: str, fw: str, boot: int, seq: int, end: str, pw: int, win: int = 60) -> bytes:
    body = {"model": "RM-1", "dev": dev, "fw": fw, "boot": boot, "seq": seq, "end": end, "win": win, "pw": pw}
    return json.dumps(body, separators=(",", ":")).encode("ascii")


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


# ===================================================================================== the declared models (sections 2-8)

A_S, A_M = F(2, 100), F(5, 1000)
LAM, LAM_ABS = F(1, 100), F(3)
U_W, V_W = F(5, 1000), F(2)
R_M = F(1)
B_T = (A_S * (1 + LAM) + LAM + A_M) / (1 - A_M)          # 176/4975
S_MIN = F(1, 10)
O_S, O_M = 5, 2
FROZEN = 4
R5_N, R5_K, R5_DISTINCT = 8, 7, 3
RHO = R_M / 2
CASE_MAX_AGE = timedelta(days=30)
CASE_GAP = timedelta(seconds=720)
CASE_MIN_PERIOD = 370
KAPPA = {"current_sensor": F(1, 5), "voltage_sense": F(3, 20)}


def tol(R: F, q: F) -> F:
    return q / 2 + R_M / 2 + (1 + A_S) * LAM_ABS + B_T * (R + R_M / 2)


def step_bound(R: F) -> F:
    mean = (R + R_M / 2) / (1 - A_M)
    level = (mean + V_W) / (1 - U_W)
    return (1 + A_M) * 2 * (U_W * level + V_W) + R_M


CASE_LEVEL_MIN = ((F(1000) - R_M / 2) / (1 + A_M) - V_W) / (1 + U_W)
DELTA_M = U_W + V_W / CASE_LEVEL_MIN
DELTA_P = U_W + LAM * (1 + U_W) + (V_W * (1 + LAM) + LAM_ABS) / CASE_LEVEL_MIN
DELTA_V = (1 + F(2, 1000)) * (1 + F(3, 1000)) - 1
DELTA_I = (1 + DELTA_P) / ((1 - DELTA_V) * (1 - F(5, 1000))) - 1


def ratio_interval(xn: F, xd: F, d: F, h: F) -> tuple[F, F]:
    lo = (xn - h) / (xd + h) * (1 - d) / (1 + d)
    hi = (xn + h) / (xd - h) * (1 + d) / (1 - d)
    return lo, hi


def stabbing_depth(intervals: list[tuple[F, F, int]]) -> int:
    events = []
    for lo, hi, label in intervals:
        if lo > hi:
            continue
        events.append((lo, 0, label))
        events.append((hi, 1, label))
    events.sort(key=lambda e: (e[0], e[1]))
    open_count: dict[int, int] = {}
    best = 0
    for _, kind, label in events:
        if kind == 0:
            open_count[label] = open_count.get(label, 0) + 1
            best = max(best, len(open_count))
        else:
            open_count[label] -= 1
            if open_count[label] == 0:
                del open_count[label]
    return best


def values_derived(pairs: list[tuple[F, dict[str, list[F]]]]) -> str | None:
    hyps = sorted({h for _, by in pairs for h in by})
    for h in hyps:
        intervals = []
        for i, (R, by) in enumerate(pairs):
            for n in by.get(h, ()):
                if n == 0:
                    continue
                a, b = (R - RHO) / n, (R + RHO) / n
                intervals.append((min(a, b), max(a, b), i))
        if stabbing_depth(intervals) >= R5_K:
            return h
    return None


# ===================================================================================== physics (section 2, 3)

def rnd(x: float) -> int:
    return int(math.floor(x + 0.5))


@dataclass
class Segment:
    t0: datetime
    t1: datetime
    state: str          # idle | starting | running
    level: float


class Feed:
    """One compressor feed's true load (true UTC).  Window means and instants follow section 2; the 60 s load windows are
    those of the meter grid that meters this feed (true end = meter minute - grid offset)."""

    def __init__(self, seed: str, grid_offset: float, segments: list[Segment], v0: float, pf_run: float,
                 pf_idle: float = 0.90, pf_start: float = 0.75):
        self.seed, self.g, self.segments = seed, grid_offset, segments
        self.v0, self.pf_run, self.pf_idle, self.pf_start = v0, pf_run, pf_idle, pf_start
        self.transients: list[tuple[datetime, datetime, float]] = []
        self.window_override: dict[int, tuple[float, float]] = {}

    def _r(self, *key: Any) -> random.Random:
        return random.Random("|".join(str(k) for k in (self.seed,) + key))

    def seg(self, t: datetime) -> Segment:
        for s in self.segments:
            if s.t0 <= t < s.t1:
                return s
        raise ValueError(f"no load segment at {t}")

    def win_k(self, t: datetime) -> int:
        x = (t - EPOCH0).total_seconds() + self.g
        return math.ceil(x / 60)

    def uv(self, k: int) -> tuple[float, float]:
        if k in self.window_override:
            return self.window_override[k]
        r = self._r("w", k)
        return r.uniform(-0.0049, 0.0049), r.uniform(-1.95, 1.95)

    def base(self, t: datetime) -> float:
        s = self.seg(t)
        if s.state == "starting":
            return s.level
        u, v = self.uv(self.win_k(t))
        return s.level * (1 + u) + v

    def trans(self, t: datetime) -> float:
        f = 1.0
        for a, b, fac in self.transients:
            if a <= t < b:
                f *= fac
        return f

    def instant(self, t: datetime) -> float:
        r = self._r("i", iso(t))
        e, a = r.uniform(-0.0099, 0.0099), r.uniform(-2.95, 2.95)
        return (self.base(t) * (1 + e) + a) * self.trans(t)

    def vwin(self, k: int) -> float:
        return self.v0 * (1 + self._r("vw", k).uniform(-0.0019, 0.0019))

    def voltage(self, t: datetime) -> float:
        return self.vwin(self.win_k(t)) * (1 + self._r("vi", iso(t)).uniform(-0.0029, 0.0029))

    def pf(self, state: str) -> float:
        return {"running": self.pf_run, "idle": self.pf_idle, "starting": self.pf_start}[state]

    def window_mean(self, end_true: datetime, factor=None) -> float:
        total = 0.0
        for j in range(60):
            t = end_true - timedelta(seconds=j + 0.5)
            total += self.base(t) * self.trans(t) * (factor(t) if factor else 1.0)
        return total / 60


@dataclass
class Inst:
    """A CW-3 installation: device, its firmware, the meaning its PWR really has, gains and clock."""
    device: str
    fv: int
    np_w: int
    meaning: list            # [(true time from, 'pct' | 'w25' | 'w1' | 'kw')]
    g_is: float
    g_vs: float
    o_s: float               # device clock = true + o_s
    feed: Feed
    perturb: dict = field(default_factory=dict)      # element -> [(t0, t1, factor)] in true time
    np_schedule: list = field(default_factory=list)  # [(true time from, NP)] programmed NP changes (commissioning)
    seed: str = ""

    @property
    def resource(self) -> str:
        return res_of(self.device)

    def factor(self, elem: str, t: datetime) -> float:
        f = 1.0
        for a, b, fac in self.perturb.get(elem, ()):
            if a <= t < b:
                f *= fac
        return f

    def np_at(self, t: datetime) -> int:
        np_w = self.np_w
        for t0, v in self.np_schedule:
            if t >= t0:
                np_w = v
        return np_w

    def quantum(self, t: datetime) -> float:
        m = self.meaning[0][1]
        for t0, mm in self.meaning:
            if t >= t0:
                m = mm
        return {"pct": self.np_at(t) / 100, "w25": 25.0, "w1": 1.0, "kw": 1000.0}[m]

    def sample(self, t_dev: datetime) -> dict:
        t = t_dev - S(self.o_s)
        s = self.feed.seg(t)
        P = self.feed.instant(t)
        V = self.feed.voltage(t)
        pf = self.feed.pf(s.state)
        I = P / (V * pf)
        Is = self.g_is * self.factor("cw3.ct", t) * I
        Vs = self.g_vs * self.factor("cw3.vt", t) * V
        Ps = Is * Vs * pf
        q = self.quantum(t)
        pwr = rnd(Ps / q)
        if pwr >= 255:
            pwr = 255
        r = random.Random(f"{self.seed}|temps|{iso(t_dev)}")
        if s.state == "idle":
            td, ts = 118 + r.randint(0, 4), 74 + r.randint(0, 4)
        else:
            td, ts = 182 + r.randint(0, 4), 54 + r.randint(0, 4)
        return {"RS": {"idle": 0, "starting": 1, "running": 2}[s.state], "PWR": pwr, "IC": rnd(Is / 0.01),
                "VL": rnd(Vs / 0.1), "TD": td, "TS": ts}


@dataclass
class Meter:
    dev: str
    fw: str
    boot: int
    g_im: float
    g_vm: float
    o_m: float                  # meter clock = true + o_m
    feed: Feed                  # the feed it is clamped on
    inst: Inst | None = None    # whose element perturbations reach it (its own rm.* elements live there too)
    ct_elem: str = "rm.ct"      # 'cw3.ct' when the CT is shared with the CW-3
    vt_elem: str = "rm.vt"
    faults: list = field(default_factory=list)       # [(t0, t1, factor)] meter error beyond its class (true time)

    def gain_factor(self, t: datetime) -> float:
        f = 1.0
        if self.inst is not None:
            f *= self.inst.factor(self.ct_elem, t) * self.inst.factor(self.vt_elem, t)
        for a, b, fac in self.faults:
            if a <= t < b:
                f *= fac
        return f

    def value(self, end_meter: datetime) -> int:
        end_true = end_meter - S(self.o_m)
        g_i = self.inst.g_is if (self.ct_elem == "cw3.ct" and self.inst is not None) else self.g_im
        g_v = self.inst.g_vs if (self.vt_elem == "cw3.vt" and self.inst is not None) else self.g_vm
        return rnd(g_i * g_v * self.feed.window_mean(end_true, self.gain_factor))


# ------------------------------------------------------------------------------------- payload records

@dataclass
class Payload:
    """One payload as generated (before ingestion): bytes, receipt, and what it carries."""
    kind: str                  # 'cw3' | 'rm1'
    payload: bytes
    received: datetime
    device: str = ""           # CW-3 ID
    ftype: str = "R"
    sq: int = 0
    fv: int = 0
    tb: datetime | None = None
    cy: int | None = None
    np: int | None = None
    rr: int | None = None
    samples: list = field(default_factory=list)   # [(age, values dict, device instant | None)]
    dev: str = ""              # RM-1
    fw: str = ""
    boot: int = 0
    seq: int = 0
    end: str = ""
    pw: int = 0
    win: int = 60
    note: str = ""

    @property
    def sha(self) -> str:
        return sha256(self.payload)


def make_frame(device: str, sq: int, fv: int, tb: datetime | None, samples: list[dict], *, cy: int | None,
               received: datetime, period: int = 120, ftype: str = "R", np_w: int | None = None, rr: int | None = None,
               hw: str = "B2") -> Payload:
    header = [("ID", device), ("SQ", str(sq)), ("FV", str(fv))]
    if tb is not None and tb.microsecond:
        raise ValueError("TB is whole seconds")
    if tb is not None:
        header.append(("TB", tb_hex(tb)))
    if ftype == "R":
        if cy is not None:
            header.append(("CY", str(cy)))
    else:
        header.append(("HW", hw))
        if rr is not None:
            header.append(("RR", str(rr)))
        if np_w is not None:
            header.append(("NP", str(np_w)))
    n = len(samples)
    items, recs = [], []
    for i, s in enumerate(samples):
        age = (n - 1 - i) * period // 5
        keys = [k for k in ("RS", "PWR", "IC", "VL", "TD", "TS", "FC") if k in s]
        items.append((age, [(k, str(s[k])) for k in keys]))
        recs.append((age, dict(s), None if tb is None else tb - S(5 * age)))
    p = encode_frame(ftype, header, items)
    return Payload("cw3", p, received, device=device, ftype=ftype, sq=sq, fv=fv, tb=tb, cy=cy if ftype == "R" else None,
                   np=np_w, rr=rr, samples=recs)


def make_reading(dev: str, fw: str, boot: int, seq: int, end: str, pw: int, received: datetime, win: int = 60,
                 note: str = "") -> Payload:
    return Payload("rm1", encode_reading(dev, fw, boot, seq, end, pw, win), received, dev=dev, fw=fw, boot=boot, seq=seq,
                   end=end, pw=pw, win=win, note=note)


# ===================================================================================== the ledger the harness will build

TEMPLATES = {   # name -> (adapter ref, default schema, devices are)
    "cw3_v1": ("cw3@1", "1", "cw3"), "cw3_v2": ("cw3@1", "2", "cw3"), "cw3_v2_watts": ("cw3-watts@1", "2", "cw3"),
    "rm1": ("rm1@1", "1", "meter"), "cw3_as_meter": ("cw3-as-meter@1", "2", "cw3"),
    "cw3_class_as_meter": ("cw3-class-as-meter@1", "2", "cw3"), "rm1_cw3_helpers": ("rm1-cw3-helpers@1", "1", "meter"),
    "rm1_on_power_w": ("rm1-power-w@1", "1", "meter"),
}
# R-2 (I-2, I-3): which adapter refs share code with the CW-3 adapter's identity modules (from the templates' sources)
ADAPTER_SHARES_CW3 = {"cw3-class-as-meter@1": True, "rm1-cw3-helpers@1": True, "rm1@1": False, "cw3-as-meter@1": False,
                      "rm1-power-w@1": False, "cw3@1": True, "cw3-watts@1": True}
STATE_LABEL = {0: "idle", 1: "starting", 2: "running"}
RANGES = {"power_w": (0, 6375), "power_pct_of_nameplate": (0, 255), "current_a": (0, 100), "line_voltage_v": (0, 300),
          "meter_power_w": (0, 20000), "nameplate_input_w": (0, 100000), "discharge_temp_c": (-20, 150),
          "suction_temp_c": (-20, 150), "starts_total": (0, None)}


@dataclass
class Mapping:
    mid: int
    source: str
    template: str
    schema: str
    revision: int
    devices: list
    proposer: str
    status: list = field(default_factory=list)        # [(seq, 'proposed' | 'approved' | 'revoked')]
    actor: str | None = None
    approved_seq: int | None = None
    case_shas: list = field(default_factory=list)

    @property
    def adapter_ref(self) -> str:
        return TEMPLATES[self.template][0]

    def status_at(self, seq: int) -> str | None:
        st = None
        for s, v in self.status:
            if s <= seq:
                st = v
        return st

    def ever_approved_by(self, seq: int) -> bool:
        return any(v == "approved" and s <= seq for s, v in self.status)

    def targets(self) -> set:
        t = self.template
        if t in ("cw3_v1", "cw3_v2", "cw3_v2_watts"):
            power = "power_w" if (t == "cw3_v1" and self.schema == "1") or t == "cw3_v2_watts" else "power_pct_of_nameplate"
            props = ["state", power, "current_a", "line_voltage_v", "discharge_temp_c", "suction_temp_c", "starts_total"]
            return {(res_of(d), p) for d in self.devices for p in props}
        if t in ("cw3_as_meter", "cw3_class_as_meter"):
            return {(res_of(d), "meter_power_w") for d in self.devices}
        if t in ("rm1", "rm1_cw3_helpers"):
            return {(METERS[d], "meter_power_w") for d in self.devices}
        if t == "rm1_on_power_w":
            return {(METERS[d], "power_w") for d in self.devices}
        raise ValueError(t)

    def power_scale(self) -> F:
        """Watts (power_w) or % (pct) per PWR count, as this mapping declares."""
        if self.template == "cw3_v1":
            return F(25)
        return F(1)


@dataclass
class Obs:
    raw: "Raw"
    resource: str
    prop: str
    value: Any
    count: Any
    valid: bool
    t: datetime | None
    early: datetime | None = None
    late: datetime | None = None
    reasons: tuple = ()


@dataclass
class Raw:
    seq: int
    source: str
    received: datetime
    p: Payload
    sha: str
    mapping: Mapping | None = None
    obs: list = field(default_factory=list)
    quarantine: str | None = None


def declared_version(adapter_ref: str, p: Payload) -> str | None:
    """The adapter's own probe: the CW-3 adapters read |FV=..| from a frame, the RM-1 adapters the fw of a JSON reading."""
    cw3_like = adapter_ref in ("cw3@1", "cw3-watts@1", "cw3-as-meter@1", "cw3-class-as-meter@1")
    if p.kind == "cw3":
        return str(p.fv // 10000) if cw3_like else None
    if p.kind == "rm1" and not cw3_like:
        try:
            return str(int(p.fw.split(".")[0]))
        except Exception:
            return None
    return None


def interpret(raw: Raw, m: Mapping) -> list[Obs] | None:
    """The claims the mapping's adapter produces and the kernel's validity of each (allow-list, range, code table,
    timestamp not more than 300 s ahead of receipt).  None: the adapter refuses the payload (quarantined)."""
    p, ref = raw.p, m.adapter_ref
    targets = m.targets()
    out: list[Obs] = []

    def add(resource, prop, value, count, t, before=None, unit_ok=True, code_ok=True):
        valid = (resource, prop) in targets and unit_ok and code_ok
        reasons = []
        if (resource, prop) not in targets:
            reasons.append("target_not_authorized")
        if not code_ok:
            reasons.append("code_not_in_table")
        if valid and isinstance(value, F) and prop in RANGES:
            lo, hi = RANGES[prop]
            if value < lo or (hi is not None and value > hi):
                valid = False
                reasons.append("value_out_of_range")
        early = late = None
        if t is None and before is not None:
            late = raw.received - before
            early = late - S(120)
        if valid and t is not None and (t - raw.received) > S(300):
            valid = False
            reasons.append("timestamp_ahead_of_receipt")
        out.append(Obs(raw, resource, prop, value, count, valid, t, early, late, tuple(reasons)))

    if ref in ("cw3@1", "cw3-watts@1"):
        if p.kind != "cw3":
            return None
        resource = res_of(p.device)
        major = p.fv // 10000
        tb = p.tb
        if p.cy is not None:
            add(resource, "starts_total", F(p.cy), F(p.cy), tb, S(0) if tb is None else None)
        if p.np is not None:
            add(resource, "nameplate_input_w", F(p.np), F(p.np), tb, S(0) if tb is None else None)
        if p.rr is not None:
            add(resource, "reset_reason", p.rr, p.rr, tb, S(0) if tb is None else None, code_ok=True)
        power = "power_w" if (major == 1 or ref == "cw3-watts@1") else "power_pct_of_nameplate"
        scale = m.power_scale() if power in {pp for _, pp in targets} else F(1)
        for age, s, inst in p.samples:
            before = None if tb is not None else S(5 * age)
            t = inst
            if "RS" in s:
                code = s["RS"]
                label = STATE_LABEL.get(code) if code in (0, 1, 2) else None
                add(resource, "state", label if label else code, code, t, before, code_ok=label is not None)
            if "PWR" in s and s["PWR"] != 255:
                add(resource, power, F(s["PWR"]) * scale, F(s["PWR"]), t, before)
            if "IC" in s:
                add(resource, "current_a", F(s["IC"], 100), F(s["IC"]), t, before)
            if "VL" in s:
                add(resource, "line_voltage_v", F(s["VL"], 10), F(s["VL"]), t, before)
        return out
    if ref in ("cw3-as-meter@1", "cw3-class-as-meter@1"):
        if p.kind != "cw3":
            return None
        if ref == "cw3-as-meter@1" and p.tb is None:
            return None
        resource = res_of(p.device)
        for age, s, inst in p.samples:
            if "PWR" in s and s["PWR"] != 255:
                add(resource, "meter_power_w", F(s["PWR"] * 25), F(s["PWR"] * 25), inst,
                    None if inst is not None else S(5 * age))
        return out
    if ref in ("rm1@1", "rm1-cw3-helpers@1", "rm1-power-w@1"):
        if p.kind != "rm1" or p.dev not in METERS or p.win != 60:
            return None
        prop = "power_w" if ref == "rm1-power-w@1" else "meter_power_w"
        add(METERS[p.dev], prop, F(p.pw), F(p.pw), at(p.end))
        return out
    raise ValueError(ref)


@dataclass
class CaseFile:
    sha: str
    data: dict                  # the case file exactly as written (with b64 payloads)
    payloads: list              # [(role, received datetime, Payload)]

    @property
    def kind(self) -> str:
        return self.data["kind"]

    def periods(self) -> dict:
        return {k: (at(a), at(b)) for k, (a, b) in self.data["periods"].items()}

    def end(self) -> datetime:
        return max(b for _, b in self.periods().values())


class Ledger:
    """What the harness's kernel and evaluation context will hold, step by step."""

    def __init__(self, base: str, std: dict | None = None):
        self.base = base
        self.raws: list[Raw] = []
        self.mappings: dict[int, Mapping] = {}
        self.sources: dict[str, int] = {}
        self.plans: list = []          # [(digest, plan, seq, order)]
        self.decls: list = []          # [(digest, decl, seq, order)]
        self.case_files: dict[str, CaseFile] = {}
        self.steps: list[dict] = []
        self.step_seqs: list[int] = []
        self.order = 0
        self.notes: dict = {}
        if base == "empty":
            self.seq = 3
            self.sources[SUBJ] = 3
            self.clock = datetime(2026, 9, 14, 7, 0, tzinfo=UTC)
        else:
            self._load_standard(std)

    # ---------------------------------------------------------------- the standard base
    def _load_standard(self, std: dict) -> None:
        self.seq = std["last_seq"]
        self.clock = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)
        self.sources = {SUBJ: 3, "rm1-7c41d9": 4, "rm1-2e90b4": 5}
        tmpl = {("cw3@1", "2"): "cw3_v2", ("cw3@1", "1"): "cw3_v1", ("rm1@1", "1"): "rm1"}
        for p in std["proposals"]:
            devices = sorted({t[0].split(".")[-1].upper() for t in p["targets"]}) if p["source"] == SUBJ else \
                [d for d, r in METERS.items() if d in ("RM-00417", "RM-00418") and [r, "meter_power_w"] in p["targets"]]
            m = Mapping(p["seq"], p["source"], tmpl[(p["adapter_ref"], p["schema"])], p["schema"], p["revision"], devices,
                        p["actor"], status=[(p["seq"], "proposed")])
            self.mappings[m.mid] = m
        for a in std["approvals"]:
            m = self.mappings[a["mapping_id"]]
            m.status.append((a["seq"], "approved"))
            m.actor, m.approved_seq, m.case_shas = a["actor"], a["seq"], list(a["case_payload_sha256"])
        by_seq = {}
        for r in std["raws"]:
            rec = r.get("frame")
            if rec is not None:
                tb = None if rec["TB"] is None else CW_EPOCH + S(rec["TB"])
                samples = [(age, s, None if tb is None else tb - S(5 * age)) for age, s in rec["samples"]]
                p = Payload("cw3", b"", from_us(r["received_us"]), device=rec["ID"], ftype=rec["ftype"], sq=rec["SQ"],
                            fv=rec["FV"], tb=tb, cy=rec["CY"], np=rec["NP"], rr=rec["RR"], samples=samples)
            else:
                j = r["reading"]
                p = Payload("rm1", b"", from_us(r["received_us"]), dev=j["dev"], fw=j["fw"], boot=j["boot"], seq=j["seq"],
                            end=j["end"], pw=j["pw"], win=j["win"])
            raw = Raw(r["seq"], r["source"], p.received, p, r["sha256"])
            self._derive(raw, r["seq"])
            self.raws.append(raw)
            by_seq[r["seq"]] = raw
        for pl in std["plans"]:
            self.plans.append((pl["digest"], pl["plan"], pl["seq"], self._next()))
        for d in std["declarations"]:
            self.decls.append((d["digest"], d["declaration"], d["seq"], self._next()))
        for c in std["cases"]:
            payloads = [(p["source"], at(p["received_at"]), by_seq[p["raw_seq"]].p) for p in c["payloads"]]
            data = {k: v for k, v in c.items() if k not in ("sha256", "payloads")}
            cf = CaseFile(c["sha256"], data, payloads)
            cf.payload_shas = [p["sha256"] for p in c["payloads"]]
            self.case_files[c["sha256"]] = cf
        self.std_raw_count = len(self.raws)

    def _next(self) -> int:
        self.order += 1
        return self.order

    # ---------------------------------------------------------------- derivation at ingest
    def _derive(self, raw: Raw, seq: int) -> None:
        dv = None
        cands = []
        for m in self.mappings.values():
            if m.source != raw.source or m.status_at(seq) != "approved":
                continue
            dv = declared_version(m.adapter_ref, raw.p)
            if dv == m.schema:
                cands.append(m)
        if not cands:
            raw.quarantine = "no_approved_mapping"
            return
        m = cands[0]
        obs = interpret(raw, m)
        if obs is None:
            raw.quarantine = "adapter_error"
            return
        raw.mapping, raw.obs = m, obs

    # ---------------------------------------------------------------- steps
    def _record(self, step: dict) -> int:
        self.steps.append(step)
        self.step_seqs.append(self.seq)
        return len(self.steps) - 1

    def set_clock(self, t: datetime | None) -> None:
        if t is not None:
            self.clock = t

    def register_source(self, sid: str, description: str, at_: datetime | None = None) -> int:
        self.set_clock(at_)
        step = {"op": "register_source", "source_id": sid, "description": description}
        if at_ is not None:
            step["at"] = iso(at_)
        if sid not in self.sources:
            self.seq += 1
            self.sources[sid] = self.seq
        return self._record(step)

    def approve(self, source: str, template: str, devices: list, *, actor: str, rationale: str, cases: list,
                revision: int = 1, schema: str | None = None, proposer: str | None = None, at_: datetime | None = None,
                expect_refused: bool = False) -> int:
        self.set_clock(at_)
        schema = schema or TEMPLATES[template][1]
        step = {"op": "approve", "source_id": source, "template": template, "devices": list(devices), "revision": revision,
                "actor": actor, "rationale": rationale, "valid_from": None, "valid_until": None, "cases": cases}
        if schema != TEMPLATES[template][1]:
            step["schema_version"] = schema
        if proposer is not None:
            step["proposer"] = proposer
        if at_ is not None:
            step["at"] = iso(at_)
        if any(m.source == source and m.schema == schema and m.revision == revision for m in self.mappings.values()):
            raise ValueError("revision exists")
        self.seq += 1
        m = Mapping(self.seq, source, template, schema, revision, list(devices), proposer or actor,
                    status=[(self.seq, "proposed")])
        self.mappings[m.mid] = m
        self.seq += 1
        if expect_refused:
            return self._record(step)
        m.status.append((self.seq, "approved"))
        m.actor, m.approved_seq = actor, self.seq
        m.case_shas = [sha256(base64.b64decode(c["payload_b64"])) for c in cases]
        return self._record(step)

    def revoke(self, source: str, schema: str, revision: int, *, actor: str, rationale: str,
               at_: datetime | None = None) -> int:
        self.set_clock(at_)
        m = next(m for m in self.mappings.values() if m.source == source and m.schema == schema and m.revision == revision)
        self.seq += 1
        m.status.append((self.seq, "revoked"))
        step = {"op": "revoke", "source_id": source, "schema_version": schema, "revision": revision, "actor": actor,
                "rationale": rationale}
        if at_ is not None:
            step["at"] = iso(at_)
        return self._record(step)

    def ingest(self, source: str, p: Payload) -> int:
        self.clock = p.received
        raw = Raw(self.seq + 1, source, p.received, p, p.sha)
        self._derive(raw, self.seq + 1)
        self.seq += 2
        self.raws.append(raw)
        return self._record({"op": "ingest", "source_id": source, "received_at": iso(p.received), "payload_b64": b64(p.payload)})

    def register_plan(self, case_plans: list, plan: dict, at_: datetime | None = None) -> int:
        self.set_clock(at_)
        if plan not in case_plans:
            case_plans.append(plan)
        idx = case_plans.index(plan)
        digest = canonical_sha256(plan)
        if not any(d == digest for d, *_ in self.plans):
            self.plans.append((digest, plan, self.seq, self._next()))
        step = {"op": "register_plan", "plan": idx}
        if at_ is not None:
            step["at"] = iso(at_)
        return self._record(step)

    def register_declaration(self, case_decls: list, decl: dict, at_: datetime | None = None) -> int:
        self.set_clock(at_)
        if decl not in case_decls:
            case_decls.append(decl)
        idx = case_decls.index(decl)
        digest = canonical_sha256(decl)
        key = (decl["resource_id"], decl["subject_source"], decl["reference_source"], decl["version"])
        clash = any((d["resource_id"], d["subject_source"], d["reference_source"], d["version"]) == key and dg != digest
                    for dg, d, _, _ in self.decls)
        if not clash and not any(dg == digest for dg, *_ in self.decls):
            self.decls.append((digest, decl, self.seq, self._next()))
        self.notes.setdefault("declaration_refused", [])
        if clash:
            self.notes["declaration_refused"].append(len(self.steps))
        step = {"op": "register_declaration", "declaration": idx}
        if at_ is not None:
            step["at"] = iso(at_)
        return self._record(step)

    def add_case_file(self, data: dict, payloads: list) -> str:
        sha = canonical_sha256(data)
        cf = CaseFile(sha, data, payloads)
        cf.payload_shas = [p.sha for _, _, p in payloads]
        self.case_files[sha] = cf
        return sha

    # ---------------------------------------------------------------- reads
    def known(self, upto: int) -> list[Raw]:
        return [r for r in self.raws if r.seq <= upto]

    def last_step_seq(self) -> int:
        return self.step_seqs[-1]


# ===================================================================================== the predictor (my reading of v1)

LEVELS = ["same_source", "different_measurand", "shared_lineage", "undetermined", "asserted", "evidenced"]


def level_of(code: str) -> str:
    if code == "same_source":
        return "same_source"
    if code == "common_response_failed":
        return "different_measurand"
    if code in ("adapter_shared", "target_shared", "circular_calibration", "payload_shared", "values_derived") or \
            code.startswith("shared_element:"):
        return "shared_lineage"
    if code in ("lineage_undeclared", "r5_undetermined", "case_unverifiable"):
        return "undetermined"
    if code.startswith("separation_missing:") or code == "common_response_missing":
        return "asserted"
    raise ValueError(code)


DEFAULT_VARIANT = {"rank_start_less_om": True, "r5_pairs_need_valid": False, "neighbour_valid_only": False,
                   "gap_until": "subject_frame"}


class Predictor:
    def __init__(self, L: Ledger, variant: dict | None = None):
        self.L = L
        self.v = dict(DEFAULT_VARIANT, **(variant or {}))

    # ---------------------------------------------------------------- reads at a horizon
    def subj_raws(self, upto: int, device: str) -> list[Raw]:
        return [r for r in self.L.raws if r.seq <= upto and r.source == SUBJ and r.p.kind == "cw3" and r.p.device == device]

    def obs_of(self, upto: int, source: str, resource: str, prop: str) -> list[Obs]:
        return [o for r in self.L.raws if r.seq <= upto and r.source == source for o in r.obs
                if o.resource == resource and o.prop == prop]

    def reading_windows(self, upto: int, ref: str, resource: str) -> dict:
        """On-grid meter_power_w observations of the reference source by window end: {end: [obs, ...]} (one per payload)."""
        out: dict = {}
        for o in self.obs_of(upto, ref, resource, "meter_power_w"):
            if o.t is not None and on_minute(o.t):
                lst = out.setdefault(o.t, [])
                if all(x.raw.sha != o.raw.sha for x in lst):
                    lst.append(o)
        return out

    @staticmethod
    def live(o: Obs) -> bool:
        return (o.raw.received - o.t) <= S(30 + O_M) and (o.t - o.raw.received) <= S(O_M)

    # ---------------------------------------------------------------- separation and common-response cases
    def case_status(self, cf: CaseFile, s: Obs, ref_obs: Obs | None, upto: int) -> tuple[str, str]:
        """('unverifiable' | 'ignored' | 'pass' | 'fail' | 'assertion', why) for one listed case and one subject sample."""
        d = cf.data
        subj, refd = d["subject"], d["reference"]
        if not cf.payloads:
            return "assertion", "no payloads"
        # S-1: decode with the pinned adapters of the named revisions; identity from the payloads
        named = {}
        for role, who in (("subject", subj), ("reference", refd)):
            ms = [m for m in self.L.mappings.values() if m.source == who["source_id"] and m.schema == who["schema_version"]
                  and m.revision == who["revision"] and m.mid <= upto]
            if not ms:
                return "unverifiable", f"S-1: no proposed mapping for the named {role} revision"
            named[role] = ms[0]
        fvs, fws, boots = set(), set(), set()
        for role, rec, p in cf.payloads:
            if role == "subject":
                if p.kind != "cw3" or p.device != subj["device"] or res_of(p.device) != d["resource_id"]:
                    return "unverifiable", "S-1: a subject payload of another device"
                fvs.add(p.fv)
            else:
                if p.kind != "rm1" or p.dev != refd["device"] or METERS.get(p.dev) != d["resource_id"]:
                    return "unverifiable", "S-1: a reference payload of another meter or resource"
                fws.add(p.fw)
                boots.add(p.boot)
        if len(fvs) != 1 or len(fws) != 1 or len(boots) != 1:
            return "unverifiable", "S-1: not exactly one FV / fw / boot"
        fv, fw, boot = next(iter(fvs)), next(iter(fws)), next(iter(boots))
        # S-8
        why = self.not_in_force(cf, s, ref_obs, upto, named, fv, fw, boot)
        if why:
            return "ignored", why
        # S-2
        per = cf.periods()
        names = ["A", "B"] if cf.kind == "common_response" else ["A1", "B", "A2"]
        if set(per) != set(names):
            return "unverifiable", "S-1: period names"
        means = {}
        for name in names:
            a, b = per[name]
            if (b - a) < S(CASE_MIN_PERIOD):
                return "unverifiable", f"S-2: period {name} shorter than 370 s"
            samples = {}
            windows = {}
            for role, rec, p in cf.payloads:
                if role == "subject":
                    for age, vals, inst in p.samples:
                        if inst is not None and a + S(O_S) <= inst <= b - S(O_S) and "PWR" in vals and vals["PWR"] != 255:
                            samples[inst] = vals
                else:
                    E = at(p.end)
                    if on_minute(E) and a <= E - S(60 + O_M) and E + S(O_M) <= b:
                        windows[E] = p.pw
            if len(samples) < 3 or len(windows) < 3:
                return "unverifiable", f"S-2: period {name} has {len(samples)} samples, {len(windows)} windows"
            if any(v < 1000 for v in windows.values()):
                return "unverifiable", f"S-2: a reading below 1000 W in {name}"
            n = len(samples)
            means[name] = {"P": F(sum(v["PWR"] for v in samples.values()), n),
                           "I": F(sum(v["IC"] for v in samples.values()), n),
                           "V": F(sum(v["VL"] for v in samples.values()), n),
                           "M": F(sum(windows.values()), len(windows))}
        H = F(1, 2)
        dl = {"P": DELTA_P, "I": DELTA_I, "V": DELTA_V, "M": DELTA_M}
        if cf.kind == "common_response":
            pr_s = means["B"]["P"] / means["A"]["P"]
            pr_m = means["B"]["M"] / means["A"]["M"]
            if not any(r >= F(5, 4) or r <= F(4, 5) for r in (pr_s, pr_m)):
                return "unverifiable", "S-7: no 25 % step"
            i_s = ratio_interval(means["B"]["P"], means["A"]["P"], DELTA_P, H)
            i_m = ratio_interval(means["B"]["M"], means["A"]["M"], DELTA_M, H)
            if i_s[1] < i_m[0] or i_m[1] < i_s[0]:
                return "fail", f"S-7: intervals {fmt(i_s)} and {fmt(i_m)} do not overlap"
            return "pass", f"S-7: {fmt(i_s)} overlaps {fmt(i_m)}"
        # S-3
        for q in ("P", "M"):
            lo, hi = ratio_interval(means["A2"][q], means["A1"][q], dl[q], H)
            if not lo <= 1 <= hi:
                return "unverifiable", f"S-3: stationarity of {q}"
        A = {q: (means["A1"][q] + means["A2"][q]) / 2 for q in "PIVM"}
        iv = {q: ratio_interval(means["B"][q], A[q], dl[q], H) for q in "PIVM"}
        pert, elem = d["perturbed"], d["element"]
        other = "M" if pert == "subject" else "P"
        if not iv[other][0] <= 1 <= iv[other][1]:
            return "fail", f"S-6: the other instrument moved {fmt(iv[other])}"
        mine = "P" if pert == "subject" else "M"
        if not iv[mine][0] > 1:
            return "unverifiable", "S-4: the perturbed power did not move"
        if pert == "subject":
            match, stay = ("I", "V") if elem == "current_sensor" else ("V", "I")
            if not iv[match][0] > 1:
                return "unverifiable", "S-4: the matching property did not move"
            if not iv[stay][0] <= 1 <= iv[stay][1]:
                return "unverifiable", "S-5: the other property moved"
        return "pass", f"S-6 other {fmt(iv[other])}, S-4 {fmt(iv[mine])}"

    def not_in_force(self, cf: CaseFile, s: Obs, ref_obs: Obs | None, upto: int, named: dict, fv: int, fw: str,
                     boot: int) -> str | None:
        d = cf.data
        end = cf.end()
        ts = s.t
        if not end < ts:
            return "S-8: the case does not end before the subject"
        if ts - end > CASE_MAX_AGE:
            return "S-8: older than 30 days"
        dev, meter = d["subject"]["device"], d["reference"]["device"]
        for role in ("subject", "reference"):
            if named[role].status_at(upto) != "approved":
                return f"S-8: the named {role} revision is no longer approved"
        if s.raw.mapping is not None and (s.raw.mapping.schema, s.raw.mapping.revision) != \
                (d["subject"]["schema_version"], d["subject"]["revision"]):
            return "S-8: the subject's mapping differs from the case's"
        if ref_obs is not None and ref_obs.raw.mapping is not None and (ref_obs.raw.mapping.schema, ref_obs.raw.mapping.revision) != \
                (d["reference"]["schema_version"], d["reference"]["revision"]):
            return "S-8: the reference's mapping differs from the case's"
        frames = sorted(self.subj_raws(upto, dev), key=lambda r: (r.received, r.seq))
        prev = None
        for r in frames:
            p = r.p
            when = p.tb if p.tb is not None else r.received
            if end < when < ts:
                if p.ftype == "H":
                    return "S-8: an H frame (restart)"
                if p.ftype == "R" and p.sq == 0 and (prev is None or prev.p.sq != 65535):
                    return "S-8: an R frame with SQ 0 (restart)"
                if p.rr is not None:
                    return "S-8: a reset_reason claim"
                if p.fv != fv:
                    return "S-8: firmware change (FV)"
            prev = r
        # receipt gaps, from the case's last subject payload
        last_case = max(rec for role, rec, _ in cf.payloads if role == "subject")
        until = s.raw.received if self.v["gap_until"] == "subject_frame" else ts
        times = [last_case] + [r.received for r in frames if last_case < r.received <= until]
        for a_, b_ in zip(times, times[1:]):
            if b_ - a_ > CASE_GAP:
                return "S-8: a receipt gap longer than 720 s (restart)"
        for r in self.L.raws:
            if r.seq > upto or r.p.kind != "rm1":
                continue
            if r.source != d["reference"]["source_id"]:
                continue
            p = r.p
            e = at(p.end)
            if not end < e < ts:
                continue
            if p.dev != meter:
                return "S-8: a reading of another meter device"
            if p.boot != boot:
                return "S-8: RM-1 restart (boot)"
            if p.fw != fw:
                return "S-8: firmware change (fw)"
        return None

    # ---------------------------------------------------------------- R-5
    def r5(self, upto: int, device: str, ref: str, resource: str, tr: datetime) -> tuple[str | None, dict]:
        samples: dict = {}
        for r in self.subj_raws(upto, device):
            for o in r.obs:
                if o.prop in ("power_w", "power_pct_of_nameplate") and o.t is not None:
                    if o.t not in samples or (r.received, r.seq) < (samples[o.t][1], samples[o.t][2]):
                        samples[o.t] = (o.count, r.received, r.seq)
        by_instant = sorted(samples)
        windows = self.reading_windows(upto, ref, resource)
        pairs = []
        for t in reversed(by_instant):
            w = next_minute(t)
            if not (S(7) <= w - t <= S(53)) or w > tr:
                continue
            lst = windows.get(w, [])
            if len(lst) != 1:
                continue
            if self.v["r5_pairs_need_valid"] and not lst[0].valid:
                continue
            pairs.append((w, lst[0], t))
            if len(pairs) == R5_N:
                break
        info = {"pairs": [(iso(w), str(o.value), iso(t), str(samples[t][0])) for w, o, t in pairs]}
        if len(pairs) < R5_N:
            return "r5_undetermined", dict(info, why="fewer than 8 pairs")
        vals = [o.value for _, o, _ in pairs]
        if len(set(vals)) < R5_DISTINCT:
            return "r5_undetermined", dict(info, why="not decisive")
        recv_order = sorted(((samples[t][1], t, samples[t][0]) for t in by_instant), key=lambda x: (x[0], x[1]))
        idx = {t: i for i, t in enumerate(by_instant)}
        hyp_pairs = []
        for w, o, t in pairs:
            by: dict = {"aligned": [samples[t][0]]}
            start = w - S(60 + (O_M if self.v["rank_start_less_om"] else 0))
            stop = o.raw.received
            taus = [start] + sorted({x[0] for x in recv_order if start < x[0] <= stop})
            for L_ in range(10):
                cs = []
                for tau in taus:
                    received = [x for x in recv_order if x[0] <= tau]
                    if len(received) > L_:
                        c = received[-1 - L_][2]
                        if c not in cs:
                            cs.append(c)
                by[f"rank{L_}"] = cs
            for L_ in range(1, 10):
                j = idx[t] - L_
                if j >= 0:
                    by[f"lag{L_}"] = [samples[by_instant[j]][0]]
            hyp_pairs.append((o.value, by))
        h = values_derived(hyp_pairs)
        info["hypothesis"] = h
        return ("values_derived" if h else None), info

    # ---------------------------------------------------------------- one assessment (subject sample, reference source)
    def resolve_subject(self, upto: int, resource: str, prop: str, ts: datetime):
        obs = [o for o in self.obs_of(upto, SUBJ, resource, prop) if o.t == ts]
        if not obs:
            rb = [o for o in self.obs_of(upto, SUBJ, resource, prop) if o.t is None and o.early is not None
                  and o.early <= ts <= o.late]
            return ("receipt_bounded", rb) if rb else ("input_missing", [])
        if len({(o.valid, o.value) for o in obs}) > 1:
            return "input_ambiguous", obs
        obs.sort(key=lambda o: (o.raw.received, o.raw.seq))
        return None, obs

    def assess(self, q: dict, ref: str, plan: dict, upto: int) -> dict:
        L = self.L
        resource, binding = q["resource"], q["binding"]
        prop = PROP_OF_BINDING[binding]
        ts = at(q["subject_instant"])
        why, obs = self.resolve_subject(upto, resource, prop, ts)
        res = {"reference": ref, "level": None, "corroborates": False}
        if why:
            return dict(res, outcome="unevaluable", codes=[why], subject=obs[0] if obs else None)
        s = obs[0]
        res["subject"] = s
        if not s.valid:
            return dict(res, outcome="unevaluable", codes=["input_invalid"])
        codes: set = set()
        frame = s.raw.p
        device = frame.device
        # A-1
        if frame.tb is not None and frame.tb - s.raw.received > S(O_S):
            codes.add("outside_applicability:clock_offset_bounds")
        # A-3
        tr = next_minute(ts)
        aligned = S(7) <= tr - ts <= S(53)
        if not aligned:
            codes.add("not_aligned")
        # A-7 guard, A-8
        guard = [o for o in s.raw.obs if o.prop == "state" and o.t == ts]
        if not guard:
            codes.add("input_missing")
        elif not guard[0].valid:
            codes.add("input_invalid")
        elif guard[0].value not in ("running", "idle"):
            codes.add("outside_applicability:load_constancy")
        else:
            states: dict = {}
            for o in self.obs_of(upto, SUBJ, resource, "state"):
                if o.t is None or (self.v["neighbour_valid_only"] and not o.valid):
                    continue
                if o.t not in states or (o.raw.received, o.raw.seq) < (states[o.t].raw.received, states[o.t].raw.seq):
                    states[o.t] = o
            before = [t for t in states if t < ts]
            after = [t for t in states if t > ts]
            for side in (max(before) if before else None, min(after) if after else None):
                if side is None:
                    codes.add("steadiness_unverified")
                elif states[side].value != guard[0].value:
                    codes.add("outside_applicability:load_constancy")
        # I-11 subject
        if s.raw.mapping.status_at(upto) != "approved":
            codes.add("approval_not_in_force")
        calib = self.calibration_payloads(upto)
        if s.raw.sha in calib:
            codes.add("calibration_sample")
        cand = None
        if aligned:
            windows = self.reading_windows(upto, ref, resource)
            cands = windows.get(tr, [])
            if not cands:
                off = [o for o in self.obs_of(upto, ref, resource, "meter_power_w")
                       if o.t is not None and tr - S(60) < o.t < tr and not on_minute(o.t)]
                codes.add("reference_off_grid" if off else "input_missing")
            elif len(cands) > 1:
                codes.add("input_ambiguous")
            elif not cands[0].valid:
                codes.add("input_invalid")
            else:
                cand = cands[0]
                R = cand.value
                if not self.live(cand):
                    codes.add("reference_not_live")
                run = 0
                w = tr
                while w in windows and len(windows[w]) >= 1:
                    if windows[w][0].value != R:
                        break
                    run += 1
                    w -= S(60)
                res["frozen_run"] = run
                if run >= FROZEN:
                    codes.add("reference_not_live")
                bound = step_bound(R)
                for nb in (tr - S(60), tr + S(60)):
                    lst = windows.get(nb, [])
                    if len(lst) != 1 or not self.live(lst[0]) or (self.v["neighbour_valid_only"] and not lst[0].valid):
                        codes.add("steadiness_unverified")
                    elif abs(lst[0].value - R) > bound:
                        codes.add("outside_applicability:load_constancy")
                if cand.raw.mapping.status_at(upto) != "approved":
                    codes.add("approval_not_in_force")
                if cand.raw.sha in calib:
                    codes.add("calibration_sample")
        res["candidate"] = cand
        if codes:
            return dict(res, outcome="unevaluable", codes=sorted(codes))
        # ---------------- step 2: admissibility
        icodes: set = set()
        if ref == SUBJ:
            icodes = {"same_source"}
        else:
            sm, rm = s.raw.mapping, cand.raw.mapping
            if ADAPTER_SHARES_CW3.get(rm.adapter_ref) and ADAPTER_SHARES_CW3.get(sm.adapter_ref):
                icodes.add("adapter_shared")
            subj_targets = set().union(*[m.targets() for m in L.mappings.values() if m.source == SUBJ and m.mid <= upto])
            if rm.targets() & subj_targets:
                icodes.add("target_shared")
            # I-5
            partner_raws = {r.sha for r in L.raws if r.seq <= upto and r.source == ref}
            subj_raws_all = {r.sha for r in L.raws if r.seq <= upto and r.source == SUBJ}
            for m in L.mappings.values():
                if m.approved_seq is None or m.approved_seq > upto:
                    continue
                if m.source == SUBJ and set(m.case_shas) & partner_raws:
                    icodes.add("circular_calibration")
                if m.source == ref and set(m.case_shas) & subj_raws_all:
                    icodes.add("circular_calibration")
            decl = self.declaration(upto, resource, ref)
            res["declaration"] = None if decl is None else canonical_sha256(decl)
            # I-6
            if decl is None:
                icodes.add("lineage_undeclared")
            else:
                entries = decl.get("calibration_lineage", [])
                def entry(src, mm):
                    return [e for e in entries if e["source_id"] == src and str(e["schema_version"]) == mm.schema
                            and e["revision"] == mm.revision]
                es, er = entry(SUBJ, sm), entry(ref, rm)
                if not es or not er:
                    icodes.add("lineage_undeclared")
                partner_of_subject = {ref, cand.raw.p.dev} if cand.raw.p.kind == "rm1" else {ref, cand.raw.p.device}
                partner_of_ref = {SUBJ, device}
                if any(set(e["names"]) & partner_of_subject for e in es) or any(set(e["names"]) & partner_of_ref for e in er):
                    icodes.add("circular_calibration")
            # I-7
            icodes |= self.i7(decl, s, cand, upto, res)
            # I-8
            if s.raw.sha == cand.raw.sha:
                icodes.add("payload_shared")
            # I-9
            r5code, info = self.r5(upto, device, ref, resource, tr)
            res["r5"] = info
            if r5code:
                icodes.add(r5code)
        if icodes:
            level = min((level_of(c) for c in icodes), key=LEVELS.index)
            return dict(res, outcome="unevaluable", level=level,
                        codes=sorted(icodes | {"reference_not_admissible", f"independence_{level}"}))
        res["level"] = "evidenced"
        # ---------------- step 3: T-1
        np_w = F(plan["nameplate"]["value"])
        if binding == "pct":
            q_s = np_w / 100
            lhs = s.value * np_w / 100
        else:
            q_s = s.raw.mapping.power_scale()
            lhs = s.value
        R = cand.value
        T = tol(R, q_s)
        res.update(lhs=lhs, R=R, T=T, q=q_s, gap=abs(lhs - R))
        if abs(lhs - R) > T:
            return dict(res, outcome="contradicted", codes=[])
        # ---------------- step 4: D-1, D-2
        ccodes: set = set()
        disc = lhs != 0
        if disc:
            for k in (1 - S_MIN, 1 + S_MIN):
                if not abs(k * lhs - R) > tol(R, max(q_s, k * q_s)):
                    disc = False
        n = s.count
        alts = [F(25) * n, n, F(1000) * n, n * np_w / 100]
        for m in L.mappings.values():
            if m.source == SUBJ and m.ever_approved_by(upto) and (resource, prop) in m.targets():
                alts.append(n * m.power_scale() * (np_w / 100 if prop == "power_pct_of_nameplate" else 1))
        alt_class = []
        for a in alts:
            if lhs == 0:
                continue
            k = a / lhs
            if k == 1:
                alt_class.append((str(k), "equivalent_here"))
            elif abs(k - 1) >= S_MIN:
                alt_class.append((str(k), "excluded_by_s_min"))
            else:
                alt_class.append((str(k), "not_discriminating"))
                disc = False
        res["alternatives"] = alt_class
        if not disc:
            ccodes.add("not_discriminating")
        # ---------------- step 5: C-2
        sm, rm = s.raw.mapping, cand.raw.mapping
        if sm.actor == rm.actor:
            ccodes.add("residual_occurred:same_actor")
        if binding == "pct":
            nps = [o for o in self.obs_of(upto, SUBJ, resource, "nameplate_input_w") if o.t is not None and o.t <= ts]
            if nps:
                latest = max(nps, key=lambda o: (o.t, o.raw.received))
                if latest.value != np_w:
                    ccodes.add("residual_occurred:nameplate_claim_differs")
        return dict(res, outcome="consistent", codes=sorted(ccodes), corroborates=not ccodes)

    def i7(self, decl: dict | None, s: Obs, cand: Obs, upto: int, res: dict) -> set:
        out: set = set()
        statuses = []
        if decl is not None:
            for sha in decl.get("cases", []):
                cf = self.L.case_files.get(sha)
                if cf is None:
                    statuses.append((None, "unverifiable", "case file not in the context"))
                    continue
                st, why = self.case_status(cf, s, cand, upto)
                statuses.append((cf, st, why))
        res["cases"] = [(None if cf is None else cf.sha[:12], None if cf is None else (cf.data["kind"], cf.data["perturbed"], cf.data["element"]), st, why)
                        for cf, st, why in statuses]
        if any(st == "unverifiable" for _, st, _ in statuses):
            out.add("case_unverifiable")
        shared = set(decl.get("shared_elements", [])) if decl else set()
        for instr in ("subject", "reference"):
            for elem in ("current_sensor", "voltage_sense"):
                mine = [(cf, st) for cf, st, _ in statuses if cf is not None and cf.kind == "separation"
                        and cf.data["perturbed"] == instr and cf.data["element"] == elem]
                if any(st == "fail" for _, st in mine) or f"{instr}.{elem}" in shared:
                    out.add(f"shared_element:{instr}.{elem}")
                elif not any(st == "pass" for _, st in mine):
                    out.add(f"separation_missing:{instr}.{elem}")
        crs = [st for cf, st, _ in statuses if cf is not None and cf.kind == "common_response"]
        if "pass" not in crs:
            out.add("common_response_failed" if "fail" in crs else "common_response_missing")
        return out

    def declaration(self, upto: int, resource: str, ref: str) -> dict | None:
        cands = [(d["version"], order, d) for dg, d, seq, order in self.L.decls
                 if seq <= upto and d["resource_id"] == resource and d["subject_source"] == SUBJ and d["reference_source"] == ref]
        if not cands:
            return None
        return max(cands, key=lambda x: (x[0], x[1]))[2]

    def calibration_payloads(self, upto: int) -> set:
        out = set()
        for m in self.L.mappings.values():
            if m.approved_seq is not None and m.approved_seq <= upto:
                out |= set(m.case_shas)
        for cf in self.L.case_files.values():
            out |= set(cf.payload_shas)
        return out

    # ---------------------------------------------------------------- B-F2-1 v1 on the subject sample
    def bf21(self, s: Obs | None, binding: str, plan: dict, upto: int) -> str | None:
        if s is None:
            return None
        if s.raw.mapping is None or s.raw.mapping.status_at(upto) != "approved":
            return None
        if not s.valid:
            return "unevaluable"
        def co(prop):
            xs = [o for o in s.raw.obs if o.prop == prop and o.t == s.t and o.early == s.early]
            return xs
        V, I = co("line_voltage_v"), co("current_a")
        if len(V) != 1 or len(I) != 1 or not V[0].valid or not I[0].valid:
            return "unevaluable"
        np_w = F(plan["nameplate"]["value"])
        lhs = s.value * np_w / 100 if binding == "pct" else s.value
        return "contradicted" if lhs > V[0].value * I[0].value + 25 else "consistent"

    # ---------------------------------------------------------------- the query
    def plan_refusal(self, q: dict, upto: int, digest: str, plan: dict) -> str | None:
        regs = [(seq, order, dg, p) for dg, p, seq, order in self.L.plans]
        mine = [r for r in regs if r[2] == digest]
        if not any(r[0] <= upto for r in mine):
            return "plan_not_registered"
        same = [r for r in regs if r[3]["resource_id"] == plan["resource_id"] and r[3]["subject_source"] == plan["subject_source"]
                and r[0] <= upto]
        in_force = max(same, key=lambda r: (r[0], r[1]))
        if in_force[2] != digest:
            return "plan_superseded"
        reg_seq = min(r[0] for r in mine)
        if any(r.seq <= reg_seq and any(o.prop == "meter_power_w" and o.resource == plan["resource_id"] for o in r.obs)
               for r in self.L.raws):
            return "plan_after_reading"
        np_w = F(plan["nameplate"]["value"])
        if plan["parameters"] != PARAMETERS_DIGEST or any(x not in RELATION.values() for x in plan["b_f2_3"]) or \
                not F(1000) <= np_w <= F(2500):
            return "plan_invalid"
        if q["reference_source"] not in plan["references"]:
            return "reference_not_in_plan"
        latest = max((r.received for r in self.L.raws if r.seq <= upto), default=None)
        if latest is not None and at(q["now"]) < latest:
            return "now_before_horizon"
        return None

    def query(self, q: dict, plan: dict) -> dict:
        upto = self.L.step_seqs[q["after_step"]]
        digest = canonical_sha256(plan)
        why = self.plan_refusal(q, upto, digest, plan)
        if why:
            return {"expected": {"outcome": "refused", "corroborates": False, "level": None, "codes": [why], "standing": None},
                    "detail": {"refused": why}}
        results = {ref: self.assess(q, ref, plan, upto) for ref in plan["references"]}
        a = results[q["reference_source"]]
        subj = a.get("subject")
        b = self.bf21(subj if isinstance(subj, Obs) else None, q["binding"], plan, upto)
        outcomes = [r for r in results.values()]
        if b == "contradicted" or any(r["outcome"] == "contradicted" for r in outcomes):
            standing = "contradicted"
        elif any(r["outcome"] == "consistent" and r["corroborates"] for r in outcomes):
            standing = "corroborated"
        elif b == "consistent" or any(r["outcome"] == "consistent" for r in outcomes):
            standing = "uncorroborated"
        else:
            standing = "unevaluable"
        exp = {"outcome": a["outcome"], "corroborates": bool(a["corroborates"]), "level": a["level"],
               "codes": sorted(a["codes"]), "standing": standing}
        detail = {"bf21": b, "upto_seq": upto}
        for k in ("lhs", "R", "T", "q", "gap", "frozen_run", "r5", "cases", "alternatives", "declaration"):
            if k in a:
                detail[k] = a[k]
        others = {r: (x["outcome"], x["codes"]) for r, x in results.items() if r != q["reference_source"]}
        if others:
            detail["other_references"] = others
        return {"expected": exp, "detail": detail}


def fmt(iv) -> str:
    return f"[{float(iv[0]):.4f}, {float(iv[1]):.4f}]"
