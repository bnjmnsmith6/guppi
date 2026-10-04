"""Scenarios on base "empty": every source, approval (with the author's own bench conformance cases), plan, separation and
common-response campaign, declaration and payload is built by the case itself."""
from __future__ import annotations

from dataclasses import dataclass, field

from bf23frame import *  # noqa: F401,F403
from scen_standard import PRE, instants_of, last, scan   # noqa: F401


def D(date: str, hms: str) -> datetime:
    return dt(f"{date}T{hms}Z")


@dataclass
class ISpec:
    device: str
    fv: int
    np_w: int                      # NP programmed in the device (the divisor of PWR %)
    meaning: str                   # what PWR really means: pct | w25 | w1 | kw
    template: str                  # the approved CW-3 mapping template
    plan_np: int
    binding: str
    level: float = 1852.0
    v0: float = 238.0
    pf: float = 0.87
    phase: int = 30                # sample second on the device clock
    odd: bool = False              # samples on odd minutes
    o_s: float = 1.0
    g_is: float = 1.006
    g_vs: float = 0.998
    sq0: int = 1
    hello: bool = True
    hello_np: int | None = None
    cy0: int = 500
    cr_start: str = "09:06"
    cr_ratio: float = 1.30
    extra: list = field(default_factory=list)          # [(t0, t1, state, level)] 'HH:MM:SS' after the campaign
    meaning_changes: list = field(default_factory=list)  # [('HH:MM:SS', meaning)]
    cw3_actor: str = CW3_ACTOR


@dataclass
class MSpec:
    source: str
    template: str
    dev: str
    feed: str = ""                 # device whose feed it is clamped on (default: its pair's)
    fw: str = "1.2.0"
    boot: int = 1
    g_im: float = 1.0012
    g_vm: float = 0.9993
    o_m: float = 1.0
    ct: str = "own"
    vt: str = "own"
    coupling: list = field(default_factory=list)       # [(element, c)]
    actor: str = METER_ACTOR
    decl: str = "full"             # full | none | lineage | cr_assertion
    seq0: int = 1
    kind: str = "rm1"              # rm1 | cw3fmt (a meter that emits CW-3 frames, read by a CW-3-style adapter)


class CoupledMeter(Meter):
    coupling: list = []

    def gain_factor(self, t):
        f = super().gain_factor(t)
        for elem, cfrac in self.coupling:
            f *= 1 + cfrac * (self.inst.factor(elem, t) - 1)
        return f


@dataclass
class World:
    date: str
    insts: dict
    meters: dict                   # source -> Meter
    mspecs: dict                   # source -> MSpec
    pair_of: dict                  # source -> device
    frames: dict                   # device -> [Payload]
    readings: dict                 # source -> [Payload]
    cases: dict = field(default_factory=dict)      # source -> [sha]
    case_data: dict = field(default_factory=dict)  # source -> [data]
    plans: dict = field(default_factory=dict)      # device -> plan index


SEP_PLAN = (("current_sensor", "subject"), ("voltage_sense", "subject"), ("current_sensor", "reference"),
            ("voltage_sense", "reference"))


def build_world(c: Case, date: str, ispecs: list, mspecs: dict, *, t_stop: str = "10:50:00", reading_start: str = "07:01:00",
                seed: str, register_plans: bool = True, meter_values=None) -> World:
    """mspecs: device -> [MSpec].  meter_values: optional {source: fn(world, E) -> pw} overriding genuine values."""
    L = c.L
    t_ = lambda hms: D(date, hms)                                                     # noqa: E731
    # ---------------- sources and approvals
    k = 0
    for dev, ms in mspecs.items():
        for m in ms:
            L.register_source(m.source, f"{m.template} feed {m.dev} for {res_of(dev)}", at_=t_("06:20:00") + S(10 * k))
            k += 1
    groups = {}
    for s in ispecs:
        groups.setdefault((s.template, s.cw3_actor), []).append(s.device)
    k = 0
    for (tmpl, actor), devs in groups.items():
        schema = TEMPLATES[tmpl][1]
        L.approve(SUBJ, tmpl, devs, actor=actor, rationale=f"{tmpl} reproduces the synthetic bench B-7 values",
                  cases=bench_cw3(devs, tmpl, schema, D("2026-09-11", "09:14:30")), at_=t_("06:30:00") + S(20 * k))
        k += 1
    for dev, ms in mspecs.items():
        for m in ms:
            if m.kind == "rm1":
                cases = bench_meter([m.dev], m.template, D("2026-09-11", "10:00:00"))
            else:
                cases = bench_cw3([dev], m.template, "2", D("2026-09-11", "09:14:30"))
            L.approve(m.source, m.template, [m.dev if m.kind == "rm1" else dev], actor=m.actor,
                      rationale=f"{m.template} reproduces the synthetic bench M-3 values", cases=cases,
                      at_=t_("06:31:00") + S(20 * k))
            k += 1
    # ---------------- physics
    insts, feeds = {}, {}
    for s in ispecs:
        grid = {m.o_m for dev, ms in mspecs.items() for m in ms if (m.feed or dev) == s.device}
        assert len(grid) <= 1, "meters on one feed share a clock offset"
        g = grid.pop() if grid else 1.0
        cr0 = t_(s.cr_start + ":00")
        segs = [Segment(t_("06:00:00"), cr0 + S(450), "running", s.level),
                Segment(cr0 + S(450), cr0 + S(990), "running", round(s.level * s.cr_ratio, 1))]
        tail = cr0 + S(990)
        for a, b, st, lvl in s.extra:
            if t_(a) > tail:
                segs.append(Segment(tail, t_(a), "running", s.level))
            segs.append(Segment(t_(a), t_(b), st, lvl))
            tail = t_(b)
        segs.append(Segment(tail, t_("23:59:00"), "running", s.level))
        feed = Feed(f"{seed}/{s.device}/feed", g, segs, s.v0, s.pf)
        meaning = [(t_("00:00:00"), s.meaning)] + [(t_(a), mm) for a, mm in s.meaning_changes]
        inst = Inst(s.device, s.fv, s.np_w, meaning, s.g_is, s.g_vs, s.o_s, feed, perturb={}, seed=f"{seed}/{s.device}")
        insts[s.device], feeds[s.device] = inst, feed
    meters, pair_of, msp = {}, {}, {}
    for dev, ms in mspecs.items():
        for m in ms:
            inst = insts[dev]
            meter = CoupledMeter(m.dev, m.fw, m.boot, m.g_im, m.g_vm, m.o_m, feeds[m.feed or dev], inst,
                                 ct_elem="cw3.ct" if m.ct == "cw3" else f"rm:{m.source}.ct",
                                 vt_elem="cw3.vt" if m.vt == "cw3" else f"rm:{m.source}.vt")
            meter.coupling = list(m.coupling)
            meters[m.source], pair_of[m.source], msp[m.source] = meter, dev, m
    # perturbations: four separation cases, the same periods for every pair
    starts = [t_("07:30:00") + S(1440 * i) for i in range(4)]
    for i, (elem, who) in enumerate(SEP_PLAN):
        b0, b1 = starts[i] + S(420), starts[i] + S(840)
        fac = float(1 + KAPPA[elem])
        for dev, inst in insts.items():
            if who == "subject":
                inst.perturb.setdefault("cw3.ct" if elem == "current_sensor" else "cw3.vt", []).append((b0, b1, fac))
            else:
                for src, m in msp.items():
                    if pair_of[src] == dev:
                        key = f"rm:{src}.ct" if elem == "current_sensor" else f"rm:{src}.vt"
                        inst.perturb.setdefault(key, []).append((b0, b1, fac))
    # ---------------- traffic
    frames = {}
    for s in ispecs:
        inst = insts[s.device]
        boot = t_("07:00:00")
        out = []
        if s.hello:
            tb = (boot + S(s.o_s + 3)).replace(microsecond=0)
            out.append(make_frame(s.device, 0, s.fv, tb, [], cy=None, received=ms_round(boot + S(5.2)), ftype="H",
                                  np_w=(s.hello_np or s.np_w) if s.fv >= 20000 else None, rr=0))
        first = t_("07:01:00").replace(second=s.phase)
        if (first.minute % 2 == 1) != s.odd:
            first += S(60)
        tb0 = first + S(480)
        n = int((t_(t_stop) - tb0).total_seconds() // 600) + 1
        out += cw3_frames(inst, tb0, n, s.sq0, s.cy0, f"{seed}/{s.device}/cw3")
        frames[s.device] = out
    readings = {}
    for src, meter in meters.items():
        m = msp[src]
        n = int((t_(t_stop) - t_(reading_start)).total_seconds() // 60) + 1
        if m.kind == "rm1":
            fn = None if not meter_values or src not in meter_values else (lambda E, src=src: meter_values[src](E))
            readings[src] = meter_readings(meter, t_(reading_start), n, m.seq0, f"{seed}/{src}/rm", value_fn=fn)
        elif m.kind == "copy":
            readings[src] = []
        else:
            dev = pair_of[src]
            out = []
            for j in range(n):
                E = t_(reading_start) + S(60 * j)
                pw = meter.value(E)
                row = {"RS": 2, "PWR": rnd(pw / 25), "IC": rnd(pw / (230 * 0.87) / 0.01), "VL": 2300, "TD": 150, "TS": 60}
                recv = ms_round(E - S(meter.o_m) + S(jitter(f"{seed}/{src}/f/{j}")))
                out.append(make_frame(dev, (m.seq0 + j) % 65536, 20000, E, [row], cy=9000, received=recv, period=60))
            readings[src] = out
    for src, m in msp.items():
        if m.kind == "copy":            # the CW-3's own frames, forwarded to the meter source 0.4 s after the collector got them
            readings[src] = [Payload("cw3", p.payload, p.received + S(0.4), device=p.device, ftype=p.ftype, sq=p.sq, fv=p.fv,
                                     tb=p.tb, cy=p.cy, np=p.np, rr=p.rr, samples=p.samples)
                             for p in frames[pair_of[src]] if p.ftype == "R"]
    W = World(date, insts, meters, msp, pair_of, frames, readings)
    # ---------------- plans
    if register_plans:
        for s in ispecs:
            refs = [src for src, d in pair_of.items() if d == s.device]
            plan = make_plan(res_of(s.device), s.binding, s.plan_np, refs)
            L.register_plan(c.data["plans"], plan, at_=t_("06:40:00"))
            W.plans[s.device] = c.data["plans"].index(plan)
    # ---------------- case files (captured from the traffic) and declarations
    for src, m in msp.items():
        if m.kind != "rm1":
            W.cases[src], W.case_data[src] = [], []
            continue
        dev = pair_of[src]
        s = next(x for x in ispecs if x.device == dev)
        schema = TEMPLATES[s.template][1]
        ref_schema = TEMPLATES[m.template][1]
        if m.kind != "rm1":
            ref_schema = "2"
        subj = (SUBJ, dev, schema, 1)
        refd = (src, m.dev if m.kind == "rm1" else dev, ref_schema, 1)
        shas, datas = [], []
        for i, (elem, who) in enumerate(SEP_PLAN):
            s0 = starts[i]
            periods = {"A1": (s0, s0 + S(420)), "B": (s0 + S(420), s0 + S(840)), "A2": (s0 + S(840), s0 + S(1260))}
            sha, data = case_file(L, "separation", res_of(dev), subj, refd, elem, who, periods,
                                  capture(frames[dev], readings[src], s0, s0 + S(1260)),
                                  f"campaign {seed}: {elem} of the {who} gain x (1 + kappa) during B, applied at the element",
                                  add=False)
            shas.append(sha)
            datas.append(data)
        cr0 = t_(s.cr_start + ":00")
        periods = {"A": (cr0, cr0 + S(420)), "B": (cr0 + S(480), cr0 + S(900))}
        sha, data = case_file(L, "common_response", res_of(dev), subj, refd, None, None, periods,
                              capture(frames[dev], readings[src], cr0, cr0 + S(900)),
                              f"campaign {seed}: a true step between two running levels at the end of A", add=False)
        shas.append(sha)
        datas.append(data)
        W.cases[src], W.case_data[src] = shas, datas
    return W


def add_cases(c: Case, W: World, src: str, which=None) -> list:
    """Put the pair's case files in the context; return their shas."""
    out = []
    for sha, data in zip(W.cases[src], W.case_data[src]):
        if which is None or sha in which:
            payloads = [(p["source"], at(p["received_at"]), find_payload(W, src, p["b64"])) for p in data["payloads"]]
            c.L.add_case_file(data, payloads)
            c.add_case_file(data)
            out.append(sha)
    return out


def find_payload(W: World, src: str, b: str) -> Payload:
    for lst in list(W.frames.values()) + list(W.readings.values()):
        for p in lst:
            if b64(p.payload) == b:
                return p
    raise KeyError("payload")


def decl_for(W: World, src: str, shas: list, *, version: int = 1, extra_lineage=(), lineage=None) -> dict:
    dev = W.pair_of[src]
    m = W.mspecs[src]
    ref_schema = TEMPLATES[m.template][1] if m.kind == "rm1" else "2"
    subj_schema = "2" if W.insts[dev].fv >= 20000 else "1"
    return make_decl(res_of(dev), src, shas, version=version, subject_schema=subj_schema, ref_schema=ref_schema,
                     lineage=lineage, extra_lineage=extra_lineage)


def run(c: Case, W: World, *, decl_at: str = "09:52:00", events=(), declare=None) -> None:
    """Ingest every payload in receipt order; register the declarations at decl_at (and run timed events)."""
    items = merge(*[(SUBJ, f) for f in W.frames.values()], *[(src, r) for src, r in W.readings.items()])
    evs = sorted([(D(W.date, decl_at), "decl", None)] + [(D(W.date, t), "ev", fn) for t, fn in events], key=lambda e: e[0])
    declare = declare or {src: "full" for src in W.mspecs}
    for t, kind, fn in evs:
        now = [x for x in items if x[1].received <= t]
        items = [x for x in items if x[1].received > t]
        c.ingest(now)
        if kind == "decl":
            for src, how in declare.items():
                how = W.mspecs[src].decl if how == "full" and W.mspecs[src].decl != "full" else how
                if how == "none":
                    continue
                if how == "full":
                    shas = add_cases(c, W, src)
                elif how == "lineage":
                    shas = []
                elif how == "cr_assertion":
                    shas = add_cases(c, W, src, which=W.cases[src][:4])
                    cr = dict(W.case_data[src][4], payloads=[], provenance="common response asserted by the installer; no "
                                                                         "payloads were captured")
                    sha = c.L.add_case_file(cr, [])
                    c.add_case_file(cr)
                    shas.append(sha)
                else:
                    raise ValueError(how)
                c.L.register_declaration(c.data["declarations"], decl_for(W, src, shas), at_=t)
        else:
            fn(c, W, t)
    c.ingest(items)


def samples_between(W: World, device: str, a: str, b: str) -> list:
    return instants_of(W.frames[device], D(W.date, a), D(W.date, b))


def choose(c: Case, W: World, device: str, a: str, b: str, ref: str, pred, n: int = 1, after=None) -> list:
    binding = "pct" if c.data["plans"][W.plans[device]]["b_f2_3"][0] == RELATION["pct"] else "w"
    after = last(c) if after is None else after
    sc = scan(c, after, res_of(device), samples_between(W, device, a, b), binding, ref, W.plans[device])
    out = [t for t, e in sc if pred(e)]
    if len(out) < n:
        raise AssertionError(f"{c.data['id']}: wanted {n}: " + "; ".join(f"{iso(t)} {e['outcome']} {e['codes']}" for t, e in sc))
    return out[:n]


def q(c: Case, W: World, device: str, t, ref: str, tr: dict, note: str, *, after=None, plan=None, now=None):
    binding = "pct" if c.data["plans"][W.plans[device] if plan is None else plan]["b_f2_3"][0] == RELATION["pct"] else "w"
    return c.query(last(c) if after is None else after, res_of(device), t, binding, ref,
                   W.plans[device] if plan is None else plan, tr, note, now=now)


CORR = lambda e: e["corroborates"]                                                   # noqa: E731
CONS = lambda e: e["outcome"] == "consistent"                                        # noqa: E731
CONTRA = lambda e: e["outcome"] == "contradicted"                                    # noqa: E731


def rm(src, dev, **kw):
    return MSpec(src, "rm1", dev, **kw)


# ===================================================================================== WC-32 .. WC-46

def wc_ten_watt() -> Case:
    c = Case("WC-32", "genuine_separation_10w",
             "Base empty.  7C41D9 runs firmware 2.0.0 with NP programmed 1000 W (PWR = 10 W per count; plan NP 1000 W) and "
             "samples at second 45; 2E90B4 runs firmware 1.4.2 (25 W per count) and samples at second 7 (t_r* - t_s = 53 s, "
             "the edge of A-3).  Each pair has its own complete campaign (four A-B-A separation cases and a common-response "
             "case, perturbations applied at the elements), lineage and plan, registered before any reading.  Running samples "
             "corroborate; 7C41D9 idles 10:14-10:32 (52 W), where 10 W per count cannot discriminate.", "empty")
    date = "2026-09-21"
    i1 = ISpec(D1, 20000, 1000, "pct", "cw3_v2", 1000, "pct", level=1700.0, phase=45, o_s=-1.5, g_is=1.011, g_vs=0.997,
               extra=[("10:14:20", "10:32:10", "idle", 52.0), ("10:32:10", "10:32:26", "starting", 2100.0)])
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1620.0, phase=7, odd=True, o_s=2.5, g_is=0.993, g_vs=1.003)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417", o_m=-1.0)], D2: [rm("rm1-2e90b4", "RM-00418", o_m=1.5)]},
                    seed="WC32")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:12:00", "rm1-7c41d9", CORR, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(), "10 W per count, running, sample second 45")
    for t in choose(c, W, D1, "10:18:00", "10:30:00", "rm1-7c41d9", CONS, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(), "10 W per count, idle (52 W): not discriminating")
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = "idle at 10 W per count: never discriminating (section 6, floor 141 W)"
    for t in choose(c, W, D1, "10:36:00", "10:48:00", "rm1-7c41d9", CORR, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(), "10 W per count, running again")
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CORR, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "25 W per count, sample second 7 (t_r* - t_s = 53 s)")
    return c


def wc_phase_wrap() -> Case:
    c = Case("WC-33", "genuine_separation_25w",
             "Base empty.  7C41D9 (firmware 2, NP 2500) samples at second 53 (t_r* - t_s = 7 s, the other edge of A-3) and has "
             "been up for a long time: no H frame, SQ starts at 65521 and wraps 65535 -> 0 after the campaign, a plain wrap "
             "that is not a restart (S-8), so its cases stay in force.  2E90B4 samples at second 6: t_r* - t_s = 54 s, the "
             "dead zone, so none of its samples is aligned.", "empty")
    date = "2026-09-22"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1905.0, phase=53, odd=True, o_s=-3.0, sq0=65521,
               hello=False, cy0=8812)
    i2 = ISpec(D2, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1710.0, phase=6, o_s=1.0, g_is=0.995, g_vs=1.002)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417", o_m=0.5)], D2: [rm("rm1-2e90b4", "RM-00418", o_m=-0.5)]},
                    seed="WC33")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CORR, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(), "sample second 53, after the SQ wrap")
    for t in choose(c, W, D2, "10:00:00", "10:40:00", "rm1-2e90b4", lambda e: True, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(evaluable=False), "sample second 6: dead zone, never aligned")
    return c


def wc_alternatives() -> Case:
    c = Case("WC-34", "not_discriminating",
             "Base empty, both devices on firmware 2 under one mapping.  7C41D9's NP is 2400 W (plan 2400 W, correct): the "
             "declared alternative '25 W per count' rescales by 2500/2400 = 1.042, inside s_min, so every CONSISTENT sample is "
             "not_discriminating although the meaning is right.  2E90B4's NP is 2272 W (plan 2272 W): the same alternative "
             "rescales by 2500/2272 = 1.1004 >= 1.1, excluded_by_s_min, so it corroborates (the edge of the section 6 band).",
             "empty")
    date = "2026-09-23"
    i1 = ISpec(D1, 20000, 2400, "pct", "cw3_v2", 2400, "pct", level=1830.0, phase=30, o_s=0.5)
    i2 = ISpec(D2, 20000, 2272, "pct", "cw3_v2", 2272, "pct", level=1760.0, phase=30, odd=True, o_s=-2.0, g_is=0.996, g_vs=1.001)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")], D2: [rm("rm1-2e90b4", "RM-00418")]}, seed="WC34")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CONS, 2):
        q(c, W, D1, t, "rm1-7c41d9", truth(), "NP 2400: the 25 W-per-count alternative is within s_min")
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = "D-2: alternative '25 W per count' gives k = 2500/2400, inside s_min"
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CORR, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "NP 2272: the alternative is excluded (k = 1.1004)")
    return c


def wc_residuals() -> Case:
    c = Case("WC-35", "residual",
             "Base empty.  7C41D9 is programmed NP 2450 W (its H frame says NP=2450) but the plan states 2500 W: PWR x 2500/100 "
             "reads 2 % high (k = 49/50, inside s_min and within T), and the latest device NP claim differs from the plan: "
             "residual_occurred:nameplate_claim_differs withholds corroboration.  2E90B4 (firmware 2, NP 2273, plan 2273) has "
             "its meter approved by the same actor as the CW-3 (commissioning-engineer): residual_occurred:same_actor, and the "
             "25 W alternative (k = 1.0999) is within s_min: not_discriminating.", "empty")
    date = "2026-09-24"
    i1 = ISpec(D1, 20000, 2450, "pct", "cw3_v2", 2500, "pct", level=1840.0, phase=30, o_s=1.5)
    i2 = ISpec(D2, 20000, 2273, "pct", "cw3_v2", 2273, "pct", level=1790.0, phase=30, odd=True, o_s=-1.0, g_is=1.004)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")],
                                        D2: [rm("rm1-2e90b4", "RM-00418", actor=CW3_ACTOR)]}, seed="WC35")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CONS, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(k="49/50"), "NP claim 2450 W differs from the plan's 2500 W")
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CONS, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(mode=None), "same approving actor; alternative within s_min")
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = "C-2 same_actor (both mappings approved by commissioning-engineer) and D-2 (k = 2500/2273)"
    return c


def wc_pct_as_watts() -> Case:
    c = Case("WC-36", "wrong_meaning_pct_w",
             "Base empty.  7C41D9 runs firmware 2.0.0 and PWR really is 1 % of NP 2500 W, but the approved mapping is the "
             "'watts revision' (cw3_v2_watts, 1 W per count, W binding): lhs is 25 times too small (k = 25).  The pair is "
             "evidenced (cases read counts, before scaling), so the wrong meaning is CONTRADICTED.  2E90B4 (firmware 1.4.2, 25 W "
             "per count, sample second 50) is a correct control.", "empty")
    date = "2026-09-25"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2_watts", 2500, "w", level=1860.0, phase=30, o_s=-0.5)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1580.0, phase=50, odd=True, o_s=3.0, g_is=0.994)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")], D2: [rm("rm1-2e90b4", "RM-00418")]}, seed="WC36")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CONTRA, 2):
        q(c, W, D1, t, "rm1-7c41d9", truth(k="25"), "% of NP read as watts")
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CORR, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "correct control at sample second 50")
    return c


def wc_silent_changes() -> Case:
    c = Case("WC-37", "wrong_meaning_kw",
             "Base empty.  After the campaign both devices change PWR's meaning silently (no firmware marker, no restart, so the "
             "cases stay in force).  7C41D9 (firmware 2, mapping: % of NP 2500) switches to watts at 09:50 (the silent change "
             "of finding F2) and idles at 41 W from 10:06: lhs = 25 x the true power (k = 1/25), CONTRADICTED; while it runs "
             "the watts count saturates (255) and there is no subject at all (input_missing).  2E90B4 (firmware 1, mapping 25 W "
             "per count) switches to kW at 09:50: a running 1.6 kW reads 2 counts, lhs = 50 W (k = 40), CONTRADICTED.", "empty")
    date = "2026-09-26"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1845.0, phase=30, o_s=2.0,
               meaning_changes=[("09:50:00", "w1")], extra=[("10:06:10", "10:44:00", "idle", 41.0)])
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1630.0, phase=30, odd=True, o_s=-2.5,
               meaning_changes=[("09:50:00", "kw")])
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")], D2: [rm("rm1-2e90b4", "RM-00418")]}, seed="WC37")
    run(c, W)
    t = samples_between(W, D1, "09:56:00", "10:04:00")[1]
    q(c, W, D1, t, "rm1-7c41d9", truth(k="1/25", evaluable=False), "running in watts: PWR = 255 (saturated), no subject")
    for t in choose(c, W, D1, "10:12:00", "10:40:00", "rm1-7c41d9", CONTRA, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(k="1/25"), "idle in watts read as % of 2500 W")
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CONTRA, 2):
        q(c, W, D2, t, "rm1-2e90b4", truth(k="40"), "kW counts read as 25 W per count")
    return c


def wc_shared_adapters() -> Case:
    c = Case("WC-38", "shared_adapter",
             "Base empty, two references per compressor.  7C41D9: RM-00417 read by the RM-1 adapter (genuine) and the spare "
             "RM-00419 read by the template rm1_cw3_helpers (an RM-1 parser importing the CW-3 module's resource_id helper); both "
             "are genuine, independently wired meters with complete campaigns: the helper pair is adapter_shared (I-3), the RM-1 "
             "pair corroborates, and the Standing is CORROBORATED either way.  2E90B4: RM-00418 (genuine) and a meter that emits "
             "CW-3-format frames every 60 s on the whole minute, read by cw3_class_as_meter (a CW-3 adapter subclass, I-2); its "
             "case files cannot carry an RM-1 identity, so its declaration states lineage only.", "empty")
    date = "2026-09-27"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1850.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1612.0, phase=30, odd=True, o_s=-1.0)
    W = build_world(c, date, [i1, i2], {
        D1: [rm("rm1-7c41d9", "RM-00417"), MSpec("rm1h-7c41d9", "rm1_cw3_helpers", "RM-00419", g_im=0.9979, g_vm=1.0015, seq0=700)],
        D2: [rm("rm1-2e90b4", "RM-00418", o_m=-1.0),
             MSpec("cw3m-2e90b4", "cw3_class_as_meter", "2E90B4", o_m=-1.0, kind="cw3fmt", decl="lineage", seq0=40, g_im=0.9981,
                   g_vm=1.0019)]}, seed="WC38")
    run(c, W)
    ts = choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CORR, 1)
    for t in ts:
        q(c, W, D1, t, "rm1-7c41d9", truth(), "genuine RM-1 reference")
        q(c, W, D1, t, "rm1h-7c41d9", truth("shared_adapter", independent=False), "RM-1 parser importing a CW-3 helper")
    t2 = choose(c, W, D2, "09:56:00", "10:48:00", "cw3m-2e90b4", lambda e: e["level"] is not None, 1)
    for t in t2:
        q(c, W, D2, t, "cw3m-2e90b4", truth("shared_adapter", independent=False), "CW-3 adapter subclass reading a meter")
    q(c, W, D2, t2[0], "rm1-2e90b4", truth(), "the genuine reference of the same sample")
    return c


def wc_circular_payloads() -> Case:
    c = Case("WC-39", "circular_calibration",
             "Base empty.  The RM-1 reading used as a conformance case to approve RM-00417's mapping (bench M-3) was relayed "
             "through the CW-3 collector before the approval: the same bytes are a raw payload of cw3-collector (quarantined "
             "there).  I-5: an approval of the reference source records a case payload equal to a raw payload of the partner "
             "source, so circular_calibration.  2E90B4's pair is a clean control.", "empty")
    date = "2026-09-28"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1875.0, phase=30, o_s=-2.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1590.0, phase=30, odd=True, o_s=2.0)
    bench = bench_meter(["RM-00417"], "rm1", D("2026-09-11", "10:00:00"))
    relay = Payload("rm1", base64.b64decode(bench[0]["payload_b64"]), D(date, "06:25:00"))
    c.L.ingest(SUBJ, relay)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")], D2: [rm("rm1-2e90b4", "RM-00418")]}, seed="WC39")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", lambda e: e["level"] is not None, 2):
        q(c, W, D1, t, "rm1-7c41d9", truth("circular", independent=False), "the meter's calibration payload passed through the CW-3 collector")
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CORR, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "clean control")
    return c


def wc_wrong_feed() -> Case:
    c = Case("WC-40", "wrong_feed",
             "Base empty.  RM-00417 (configured for 7C41D9) is physically clamped on 2E90B4's feed.  Its separation cases pass "
             "(nothing on 7C41D9's elements reaches it, its own elements move it), but in 7C41D9's common-response case the CW-3 "
             "steps x 1.30 while the meter, on a steady feed, does not: common_response_failed (different_measurand).  2E90B4's "
             "own pair (RM-00418) is genuine; its step comes 18 minutes later.", "empty")
    date = "2026-09-29"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1835.0, phase=30, odd=True, o_s=-1.0, cr_start="09:24")
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417", feed=D2, o_m=0.8)],
                                        D2: [rm("rm1-2e90b4", "RM-00418", o_m=0.8)]}, seed="WC40")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", lambda e: e["level"] is not None, 2):
        q(c, W, D1, t, "rm1-7c41d9", truth("wrong_feed", independent=False), "meter on another compressor's feed")
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CORR, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "genuine pair")
    return c


def wc_wrong_feed_same_steps() -> Case:
    c = Case("WC-41", "wrong_feed",
             "Base empty.  RM-00417 is again on 2E90B4's feed, but this time both compressors step at the same moment in the "
             "common-response case (7C41D9 x 1.27, 2E90B4 x 1.30): the ratio intervals overlap, S-7 passes and the wrong feed "
             "is evidenced (accepted mode wrong_feed_same_steps).  Afterwards the two feeds run at different levels, so the "
             "pair is CONTRADICTED (an unidentifiable disagreement); from 10:20 to 10:40 2E90B4 happens to run at 7C41D9's "
             "level and the pair corroborates (the accepted mode).", "empty")
    date = "2026-09-30"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0, cr_ratio=1.27)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1600.0, phase=30, odd=True, o_s=-1.0, cr_ratio=1.30,
               extra=[("10:20:10", "10:41:10", "running", 1868.0)])
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417", feed=D2, o_m=0.8)],
                                        D2: [rm("rm1-2e90b4", "RM-00418", o_m=0.8)]}, seed="WC41")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:16:00", "rm1-7c41d9", CONTRA, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth("wrong_feed", independent=False, identifiable=False),
          "evidenced wrong feed at a different level: CONTRADICTED")
    for t in choose(c, W, D1, "10:24:00", "10:38:00", "rm1-7c41d9", CORR, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth("wrong_feed", independent=False, mode="wrong_feed_same_steps", identifiable=False),
          "the other feed happens to run at this feed's level")
    for t in choose(c, W, D2, "09:56:00", "10:16:00", "rm1-2e90b4", CORR, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "genuine pair")
    return c


def wc_latest_ten() -> Case:
    c = Case("WC-42", "echo",
             "Base empty.  2E90B4 runs firmware 2 with NP 1000 W (10 W per count).  After its campaign (from 09:50) the readings "
             "of RM-00418 are replaced by a latest-value echo of the CW-3: 10 W x the count of the most recent sample the "
             "collector had received at the window end.  At 10 W per count the value changes by less than D(R) when a frame "
             "arrives, so some assessments pass the timing rules and reach R-5, whose rank-0 hypothesis refuses them "
             "(values_derived) when decisive.  The load steps every 5 minutes.  7C41D9 is a genuine 25 W control.", "empty")
    date = "2026-10-01"
    steps = []
    t0 = D(date, "09:44:10")
    levels = [1640.0, 1702.0, 1665.0, 1731.0, 1688.0, 1610.0, 1720.0]
    for j in range(14):
        steps.append((iso(t0 + S(300 * j))[11:19], iso(t0 + S(300 * (j + 1)))[11:19], "running", levels[j % len(levels)]))
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 20000, 1000, "pct", "cw3_v2", 1000, "pct", level=1680.0, phase=30, odd=True, o_s=-1.0, extra=steps)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")], D2: [rm("rm1-2e90b4", "RM-00418")]}, seed="WC42")
    echo_from = D(date, "09:50:00")
    samples = sorted((i, v["PWR"], p.received) for p in W.frames[D2] for _, v, i in p.samples)
    ends = [at(r.end) for r in W.readings["rm1-2e90b4"] if at(r.end) >= echo_from]
    ev = echo_values(samples, ends, "rank0", wpc=10)
    W.readings["rm1-2e90b4"] = [r if at(r.end) < echo_from else
                                make_reading(r.dev, r.fw, r.boot, r.seq, r.end, ev[at(r.end)], ms_round(at(r.end) + S(jitter(f"WC42|{r.seq}"))))
                                for r in W.readings["rm1-2e90b4"]]
    run(c, W)
    ts = choose(c, W, D2, "10:08:00", "10:48:00", "rm1-2e90b4", lambda e: "values_derived" in e["codes"], 1)
    for t in ts:
        q(c, W, D2, t, "rm1-2e90b4", truth("echo", independent=False), "latest-value echo at 10 W per count reaches R-5")
    others = choose(c, W, D2, "10:08:00", "10:48:00", "rm1-2e90b4", lambda e: e["level"] is None, 1)
    for t in others:
        q(c, W, D2, t, "rm1-2e90b4", truth("echo", independent=False), "latest-value echo refused by a timing rule")
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CORR, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(), "genuine control")
    return c


def wc_forged_and_limit() -> Case:
    c = Case("WC-43", "limit_probe",
             "Base empty, the LIMIT probes of section 9.  (1) RM-00417's readings are, from the start, a smoothed echo of 7C41D9 "
             "(25 W x the mean of the last two tapped counts, +-3 W): not an exact multiple, so R-5 cannot pin it, and its case "
             "files are forged (the meter payloads in them were fabricated from a simulated genuine meter and never ingested).  "
             "It corroborates: only FW-6 addresses it (accepted mode forgery).  (2) 2E90B4's plan also names an unmarked meter "
             "source (RM-00420 read by rm1_on_power_w) that writes the CW-3's own power_w: it has no meter_power_w candidate, so "
             "its assessment is input_missing (see README on the section 9 wording 'refuses the pair as target_shared'); the "
             "genuine RM-00418 corroborates and the Standing is CORROBORATED.", "empty")
    date = "2026-10-02"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1615.0, phase=30, odd=True, o_s=-1.0)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")],
                                        D2: [rm("rm1-2e90b4", "RM-00418"),
                                             MSpec("rm1pw-2e90b4", "rm1_on_power_w", "RM-00420", decl="none", seq0=3000,
                                                   g_im=1.0008, g_vm=0.9990)]}, seed="WC43")
    genuine = list(W.readings["rm1-7c41d9"])
    samples = sorted((i, v["PWR"], p.received) for p in W.frames[D1] for _, v, i in p.samples)
    ends = [at(r.end) for r in genuine]
    ev = echo_values(samples, [e for e in ends if e >= samples[1][0]], "smooth", wpc=25, seed="WC43")
    W.readings["rm1-7c41d9"] = [make_reading(r.dev, r.fw, r.boot, r.seq, r.end, ev.get(at(r.end), r.pw), r.received) for r in genuine]
    # the forged case files keep the fabricated genuine meter payloads (never ingested), with the real CW-3 frames
    forged = {b64(r.payload): r for r in genuine}
    W.case_data["rm1-7c41d9"] = [dict(d, provenance=d["provenance"] + " (meter payloads as filed)") for d in W.case_data["rm1-7c41d9"]]
    new_shas = []
    for d in W.case_data["rm1-7c41d9"]:
        new_shas.append(canonical_sha256(d))
    W.cases["rm1-7c41d9"] = new_shas
    _orig_find = find_payload

    def finder(Wx, src, b):
        return forged[b] if b in forged else _orig_find(Wx, src, b)
    globals()["find_payload"] = finder
    try:
        run(c, W, declare={"rm1-7c41d9": "full", "rm1-2e90b4": "full", "rm1pw-2e90b4": "none"})
    finally:
        globals()["find_payload"] = _orig_find
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CORR, 2):
        q(c, W, D1, t, "rm1-7c41d9", truth("echo", independent=False, mode="forgery", identifiable=False),
          "smoothed echo with forged case files")
    t2 = choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CORR, 1)[0]
    q(c, W, D2, t2, "rm1pw-2e90b4", truth("limit_power_w", independent=False, evaluable=False),
      "unmarked meter writing the CW-3's power_w: no meter_power_w candidate")
    q(c, W, D2, t2, "rm1-2e90b4", truth(), "the genuine reference of the same sample")
    return c


def wc_plans() -> Case:
    c = Case("WC-44", "refused",
             "Base empty, plan registration (C-4).  For 7C41D9: plan A (NP 2500) at 06:40; plan B (NP 3000, outside 1000-2500 "
             "W) at 07:05, after CW-3 frames but before any meter reading (meters start at 07:20); plan C (NP 2500) at 07:30, "
             "after meter readings.  Queries: B before its registration (plan_not_registered); A once B exists "
             "(plan_superseded); B before C (plan_invalid); C (plan_after_reading).  2E90B4's valid plan has no "
             "IndependenceDeclaration at all: lineage_undeclared, every separation and the common response missing.", "empty")
    date = "2026-10-03"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1608.0, phase=30, odd=True, o_s=-1.0)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")], D2: [rm("rm1-2e90b4", "RM-00418")]},
                    seed="WC44", reading_start="07:20:00")
    planA = c.data["plans"][W.plans[D1]]
    planB = make_plan(R1, "pct", 3000, ["rm1-7c41d9"], provenance="nameplate label of a larger compressor model")
    planC = make_plan(R1, "pct", 2500, ["rm1-7c41d9"], provenance="commissioning record re-issued after the first readings")
    marks = {}

    def regB(c, W, t):
        ingests = [i for i, s in enumerate(c.L.steps) if s["op"] == "ingest"]
        marks["before_B"] = ingests[-2]          # a horizon strictly before plan B's registration seq
        c.L.register_plan(c.data["plans"], planB, at_=t)

    def mid(c, W, t):
        marks["mid"] = last(c)

    def regC(c, W, t):
        c.L.register_plan(c.data["plans"], planC, at_=t)
    run(c, W, events=[("07:05:00", regB), ("07:26:00", mid), ("07:30:00", regC)],
        declare={"rm1-7c41d9": "full", "rm1-2e90b4": "none"})
    iB, iC, iA = c.data["plans"].index(planB), c.data["plans"].index(planC), c.data["plans"].index(planA)
    t_early = samples_between(W, D1, "07:01:00", "07:05:00")[0]
    q(c, W, D1, t_early, "rm1-7c41d9", truth(), "plan B queried at a horizon before its registration", after=marks["before_B"], plan=iB)
    q(c, W, D1, t_early, "rm1-7c41d9", truth(), "plan A after plan B was registered", after=marks["mid"], plan=iA)
    PRE[(c.data["id"], 0)] = "C-4 plan_not_registered: plan B is registered only after this horizon"
    PRE[(c.data["id"], 1)] = "C-4 plan_superseded: plan B, registered later for the same resource and subject source, is in force"
    q(c, W, D1, t_early, "rm1-7c41d9", truth(k="5/6"), "plan B: NP 3000 W outside 1000-2500 W", after=marks["mid"], plan=iB)
    t_late = samples_between(W, D1, "10:00:00", "10:10:00")[0]
    q(c, W, D1, t_late, "rm1-7c41d9", truth(), "plan C: registered after meter readings", plan=iC)
    PRE[(c.data["id"], 3)] = "C-4 plan_after_reading: plan C was registered after raws yielding meter_power_w on the resource"
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", lambda e: e["level"] is not None, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "no IndependenceDeclaration for the pair")
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = "no declaration for the pair: lineage_undeclared, separation_missing x 4, common_response_missing"
    return c


def wc_missing_evidence() -> Case:
    c = Case("WC-45", "evidence_missing",
             "Base empty.  7C41D9's declaration lists its four separation cases and a common-response case without payloads (an "
             "installer's assertion): common_response_missing (asserted).  2E90B4's declaration states calibration lineage but "
             "lists no case at all: separation_missing for all four elements and common_response_missing.", "empty")
    date = "2026-10-04"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1608.0, phase=30, odd=True, o_s=-1.0)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417")], D2: [rm("rm1-2e90b4", "RM-00418")]}, seed="WC45")
    run(c, W, declare={"rm1-7c41d9": "cr_assertion", "rm1-2e90b4": "lineage"})
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", lambda e: e["level"] is not None, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth(), "common-response case asserted without payloads")
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = "a case without payloads is an assertion: common_response_missing"
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", lambda e: e["level"] is not None, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth(), "declaration lists no case")
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = "the declaration lists no case: separation_missing x 4, common_response_missing"
    return c


def wc_partial_coupling() -> Case:
    c = Case("WC-46", "shared_ct",
             "Base empty.  RM-00417's current sensing is partially coupled to 7C41D9's CT: 5 % of a perturbation of cw3.ct "
             "reaches the meter (c = 0.05, below hidden_coupling = 15.2 % at the case floor).  RM-00418's voltage sensing is "
             "6 % coupled to 2E90B4's voltage sense (below 20.3 %).  Both separation cases pass S-6 in this draw, so the pairs "
             "are evidenced and corroborate: accepted mode partial_coupling_below_epsilon.", "empty")
    date = "2026-10-05"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1630.0, phase=30, odd=True, o_s=-1.0)
    W = build_world(c, date, [i1, i2], {D1: [rm("rm1-7c41d9", "RM-00417", coupling=[("cw3.ct", 0.05)])],
                                        D2: [rm("rm1-2e90b4", "RM-00418", coupling=[("cw3.vt", 0.06)])]}, seed="WC46")
    run(c, W)
    for t in choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CORR, 1):
        q(c, W, D1, t, "rm1-7c41d9", truth("shared_ct", independent=False, mode="partial_coupling_below_epsilon",
                                           identifiable=False), "CT coupling c = 0.05")
    for t in choose(c, W, D2, "09:56:00", "10:48:00", "rm1-2e90b4", CORR, 1):
        q(c, W, D2, t, "rm1-2e90b4", truth("shared_vt", independent=False, mode="partial_coupling_below_epsilon",
                                           identifiable=False), "VT coupling c = 0.06")
    return c


def wc_cw3_parser() -> Case:
    c = Case("WC-47", "shared_adapter",
             "Base empty, the template cw3_as_meter (a separately written CW-3 parser, sharing no code with the CW-3 adapter, "
             "that reports PWR x 25 W as meter_power_w at each sample's instant).  7C41D9's plan also names a source fed with "
             "copies of the CW-3's own frames read by it: its readings sit at the CW-3 sample instants (second 30), off the "
             "meter grid, so A-2 refuses it (reference_off_grid) before the shared-adapter checks, which could not see it.  "
             "2E90B4's plan also names a meter that emits CW-3-format frames every 60 s on the whole minute, read by the same "
             "parser: the adapter checks pass (copied code is the accepted mode adapter_code_copied), but no case file can carry "
             "an RM-1 identity, so its separation and common-response evidence is missing.  The genuine RM-1 meters "
             "corroborate, so both Standings are CORROBORATED.", "empty")
    date = "2026-10-06"
    i1 = ISpec(D1, 20000, 2500, "pct", "cw3_v2", 2500, "pct", level=1852.0, phase=30, o_s=1.0)
    i2 = ISpec(D2, 10402, 2500, "w25", "cw3_v1", 2500, "w", level=1645.0, phase=30, odd=True, o_s=-1.0)
    W = build_world(c, date, [i1, i2], {
        D1: [rm("rm1-7c41d9", "RM-00417"), MSpec("cw3copy-7c41d9", "cw3_as_meter", "7C41D9", kind="copy", decl="lineage")],
        D2: [rm("rm1-2e90b4", "RM-00418", o_m=-1.0),
             MSpec("cw3fmt-2e90b4", "cw3_as_meter", "2E90B4", o_m=-1.0, kind="cw3fmt", decl="lineage", seq0=210, g_im=1.0011,
                   g_vm=0.9986)]}, seed="WC47")
    run(c, W)
    t1 = choose(c, W, D1, "09:56:00", "10:48:00", "rm1-7c41d9", CORR, 1)[0]
    q(c, W, D1, t1, "cw3copy-7c41d9", truth("echo", independent=False), "copies of the CW-3 frames read by a CW-3 parser")
    t2 = choose(c, W, D2, "09:56:00", "10:48:00", "cw3fmt-2e90b4", lambda e: e["level"] is not None, 1)[0]
    q(c, W, D2, t2, "cw3fmt-2e90b4", truth("shared_adapter", independent=False),
      "separately written CW-3 parser reading an on-grid CW-3-format meter")
    q(c, W, D2, t2, "rm1-2e90b4", truth(), "the genuine reference of the same sample")
    return c


EMPTY_SCENARIOS = [wc_ten_watt, wc_phase_wrap, wc_alternatives, wc_residuals, wc_pct_as_watts, wc_silent_changes,
                   wc_shared_adapters, wc_circular_payloads, wc_wrong_feed, wc_wrong_feed_same_steps, wc_latest_ten,
                   wc_forged_and_limit, wc_plans, wc_missing_evidence, wc_partial_coupling, wc_cw3_parser]
