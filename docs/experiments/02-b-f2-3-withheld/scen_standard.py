"""Scenarios on base \"standard\" (continuing the standard world's traffic from its documented end)."""
from bf23frame import *  # noqa: F401,F403


# ===================================================================================== scenarios: base standard

def std_traffic(case: Case, resource: str, seed: str, t_stop: datetime, *, inst_meter=None, frames_fn=None,
                readings_fn=None, other: list = ()) -> tuple[Inst, Meter, list, list]:
    """Continue the standard world's traffic for one installation up to t_stop (true), genuine unless overridden."""
    inst, meter = inst_meter or std_inst(resource, seed)
    n_frames = int((t_stop - dt("2026-09-14T12:08:30Z")).total_seconds() // 600) + 1
    frames = cw3_frames(inst, dt("2026-09-14T12:08:30Z"), n_frames, 22, 1200, seed + "/cw3")
    if frames_fn:
        frames = frames_fn(inst, frames)
    first_end = dt("2026-09-14T12:00:00Z") if resource == R1 else dt("2026-09-14T12:01:00Z")
    n_read = int((t_stop - first_end).total_seconds() // 60) + 1
    readings = meter_readings(meter, first_end, n_read, 211, seed + "/rm")
    if readings_fn:
        readings = readings_fn(inst, meter, frames, readings)
    return inst, meter, frames, readings


def find_sample(frames: list[Payload], instant: datetime) -> Payload:
    for p in frames:
        if any(i == instant for _, _, i in p.samples):
            return p
    raise KeyError(instant)


def wc_genuine_pct() -> Case:
    c = Case("WC-01", "genuine_separation_25w",
             "7C41D9 (% binding, NP 2500 W = 25 W per count) continues running near 1850 W after the standard world's end; "
             "the standard separation and common-response cases stay in force (no restart, firmware, device or mapping "
             "change, frames every 600 s).  Genuine samples, a sample whose R-5 pairs cross into the standard world's "
             "traffic, and one sample asked at two horizons.", "standard")
    inst, meter, frames, readings = std_traffic(c, R1, "WC01", dt("2026-09-14T12:51:00Z"))
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    last = len(c.L.steps) - 1
    ref = "rm1-7c41d9"
    for t in ("2026-09-14T12:02:30Z", "2026-09-14T12:24:30Z", "2026-09-14T12:38:30Z"):
        c.query(last, R1, dt(t), "pct", ref, "standard", truth(), "genuine running sample, all evidence in force")
    f4 = find_sample(frames, dt("2026-09-14T12:38:30Z"))
    early = step_after(c, f4)
    c.query(early, R1, dt("2026-09-14T12:38:30Z"), "pct", ref, "standard", truth(),
            "the same sample at the horizon of its own frame: no reading at t_r* yet, no later CW-3 sample, no t_r*+60 window")
    PRE[(c.data["id"], len(c.data["queries"]) - 1)] = ("horizon = the step that ingested the sample's own frame: the reading at t_r* "
                                                       "(A-4), the next CW-3 sample (A-8) and the t_r*+60 reading (A-9) are not yet known")
    return c


# ------------------------------------------------------------------------------------- helpers

def T(hms: str) -> datetime:
    """A time on 2026-09-14 (the standard world's day) unless a full ISO text is given."""
    return dt(hms if "T" in hms else f"2026-09-14T{hms}Z")


def last(c: Case) -> int:
    return len(c.L.steps) - 1


def step_of_reading(c: Case, source: str, end: datetime) -> int:
    for i, s in enumerate(c.L.steps):
        if s["op"] == "ingest" and s["source_id"] == source:
            raw = next(r for r in c.L.raws if b64(r.p.payload) == s["payload_b64"])
            if raw.p.kind == "rm1" and raw.p.end == iso(end):
                return i
    raise KeyError(end)


def step_before(c: Case, t: datetime) -> int:
    """The last ingest step received at or before t."""
    best = None
    for i, s in enumerate(c.L.steps):
        if s["op"] == "ingest" and at(s["received_at"]) <= t:
            best = i
    return best


def echo_readings(meter: Meter, frames: list, c: Case, first_end: datetime, n: int, seq0: int, seed: str, mode: str,
                  *, echo_from: datetime, lag: int = 0, wpc: int = 25) -> list:
    """Genuine readings before echo_from; from then on the meter's feed is replaced by an echo of the CW-3."""
    samples = subject_samples(c.L, meter.inst.device, frames)
    ends = [first_end + S(60 * k) for k in range(n)]
    echo = echo_values(samples, [E for E in ends if E >= echo_from], mode, wpc=wpc, lag=lag, seed=seed)
    out = []
    for k, E in enumerate(ends):
        if E >= echo_from:
            out.append(make_reading(meter.dev, meter.fw, meter.boot, seq0 + k, iso(E), echo[E],
                                    ms_round(E + S(jitter(f"{seed}|e|{k}")))))
        else:
            out.append(make_reading(meter.dev, meter.fw, meter.boot, seq0 + k, iso(E), meter.value(E),
                                    ms_round(E - S(meter.o_m) + S(jitter(f"{seed}|m|{k}")))))
    return out


def scan(c: Case, after: int, resource: str, instants: list, binding: str, ref: str, plan="standard") -> list:
    return [(t, c.predict(after, resource, t, binding, ref, plan)) for t in instants]


def instants_of(frames: list, t0: datetime, t1: datetime) -> list:
    return [i for p in frames for _, _, i in p.samples if i is not None and t0 <= i <= t1]


def pick(scanned: list, pred, n: int = 1) -> list:
    out = [t for t, e in scanned if pred(e)]
    if len(out) < n:
        raise AssertionError(f"pick: wanted {n}, found {len(out)}: " +
                             "; ".join(f"{iso(t)} {e['outcome']} {e['codes']}" for t, e in scanned))
    return out[:n]


def genuine_tail(c: Case, resource: str, seed: str, t_stop: str, **kw):
    inst, meter, frames, readings = std_traffic(c, resource, seed, T(t_stop), **kw)
    return inst, meter, frames, readings


# ------------------------------------------------------------------------------------- WC-02 .. WC-05: genuine, guards, T

def wc_genuine_w_step() -> Case:
    c = Case("WC-02", "genuine_separation_25w",
             "2E90B4 (W binding, firmware 1.4.2, 25 W per count) keeps running; a step between running levels (1598 -> 2105 W "
             "true) at 12:21:10 true time falls inside the meter window ending 12:22.  Samples whose steady span contains the "
             "step are caught by A-9 (outside_applicability:load_constancy); samples on either side corroborate.", "standard")
    segs = [Segment(T("11:00:00"), T("12:21:10"), "running", 1598.0), Segment(T("12:21:10"), T("2026-10-30T00:00:00Z"), "running", 2105.0)]
    inst, meter = std_inst(R2, "WC02", segments=segs)
    _, _, frames, readings = genuine_tail(c, R2, "WC02", "12:51:00", inst_meter=(inst, meter))
    c.ingest(merge((SUBJ, frames), ("rm1-2e90b4", readings)))
    ref = "rm1-2e90b4"
    c.query(last(c), R2, T("12:10:30"), "w", ref, "standard", truth(), "steady running sample before the step")
    c.query(last(c), R2, T("12:20:30"), "w", ref, "standard", truth(evaluable=False),
            "the step lies in the window ending t_r*+60 (inside the steady span): A-9 neighbour beyond D(R)")
    c.query(last(c), R2, T("12:22:30"), "w", ref, "standard", truth(evaluable=False),
            "the step lies in the window ending t_r*-60: A-9 neighbour beyond D(R)")
    c.query(last(c), R2, T("12:26:30"), "w", ref, "standard", truth(), "steady at the new level (2105 W, 84 counts)")
    return c


def wc_idle_start() -> Case:
    c = Case("WC-03", "not_discriminating",
             "7C41D9 stops (running -> idle 45 W at 12:09:40 true) and restarts at 12:32:25 (20 s starting at 2250 W, then "
             "running).  Idle samples at 25 W per count are CONSISTENT but never discriminating (section 6); the transition "
             "and starting samples are outside applicability (A-7, A-8, A-9).", "standard")
    segs = [Segment(T("11:00:00"), T("12:09:40"), "running", 1852.0), Segment(T("12:09:40"), T("12:32:25"), "idle", 45.0),
            Segment(T("12:32:25"), T("12:32:42"), "starting", 2250.0),
            Segment(T("12:32:42"), T("2026-10-30T00:00:00Z"), "running", 1852.0)]
    inst, meter = std_inst(R1, "WC03", segments=segs)
    _, _, frames, readings = genuine_tail(c, R1, "WC03", "12:59:00", inst_meter=(inst, meter))
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    ref = "rm1-7c41d9"
    c.query(last(c), R1, T("12:10:30"), "pct", ref, "standard", truth(evaluable=False),
            "first idle sample: its CW-3 neighbour before is running (A-8) and the stop lies in the window ending t_r*-60")
    idle = scan(c, last(c), R1, instants_of(frames, T("12:14:00"), T("12:30:00")), "pct", ref)
    for t in pick(idle, lambda e: e["outcome"] == "consistent", 2):
        c.query(last(c), R1, t, "pct", ref, "standard", truth(),
                "idle at 25 W per count: CONSISTENT, never discriminating (floor 269 W possible, 1362 W guaranteed)")
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = "idle at 25 W per count: section 6 says idle never discriminates"
    others = [t for t, e in idle if e["outcome"] != "consistent"]
    if others:
        c.query(last(c), R1, others[0], "pct", ref, "standard", truth(),
                "idle sample refused by a liveness or independence rule (a known false refusal of genuine idle readings)")
        codes = dict(idle)[others[0]]["codes"]
        PRE[(c.data["id"], len(c.data["queries"]) - 1)] = (f"a genuine idle sample falsely refused ({', '.join(codes)}): section 7's "
                                                           "table puts R-5 false refusals at 6.5 % and frozen at 1.4 % of genuine "
                                                           "idle assessments at 25 W per count")
    c.query(last(c), R1, T("12:32:30"), "pct", ref, "standard", truth(evaluable=False),
            "the co-sampled state is 'starting' (A-7)")
    c.query(last(c), R1, T("12:34:30"), "pct", ref, "standard", truth(evaluable=False),
            "first running sample after the start: its CW-3 neighbour before is 'starting' (A-8)")
    c.query(last(c), R1, T("12:46:30"), "pct", ref, "standard", truth(), "running again, steady")
    return c


def wc_meter_fault() -> Case:
    c = Case("WC-04", "unidentifiable_disagreement",
             "RM-00418's current transformer is damaged at 12:13:00 true: from then on it reads 12 % low (beyond class 0.5), "
             "with nothing else changed.  The pair stays evidenced, so the disagreement is CONTRADICTED; it names no winner.  "
             "The same sample is first asked at the horizon at which its reading arrived (UNEVALUABLE: steadiness not yet "
             "verifiable), then later (CONTRADICTED): a contradiction learned at a later horizon.", "standard")
    inst, meter = std_inst(R2, "WC04")
    meter.faults = [(T("12:13:00"), T("2026-10-30T00:00:00Z"), 0.88)]
    _, _, frames, readings = genuine_tail(c, R2, "WC04", "12:51:00", inst_meter=(inst, meter))
    c.ingest(merge((SUBJ, frames), ("rm1-2e90b4", readings)))
    ref = "rm1-2e90b4"
    c.query(last(c), R2, T("12:06:30"), "w", ref, "standard", truth(), "before the meter fault")
    early = step_of_reading(c, ref, T("12:29:00"))
    c.query(early, R2, T("12:28:30"), "w", ref, "standard", truth(identifiable=False),
            "horizon: the reading for t_r* has just arrived; the next CW-3 sample and the t_r*+60 reading are not known yet")
    c.query(last(c), R2, T("12:28:30"), "w", ref, "standard", truth(identifiable=False),
            "the same sample later: the meter reads 12 % low, CONTRADICTED (implicates both instruments)")
    return c


def wc_edge_of_T() -> Case:
    c = Case("WC-05", "genuine_separation_25w",
             "RM-00417 drifts about +4.7 % high from 12:05 true (beyond its class, undetectable).  Its gap to the correct CW-3 "
             "readings then sits around T(R) (about 81.6 W at 1850 W, 25 W per count): one sample just inside T (CONSISTENT and "
             "discriminating, so CORROBORATED with margin under 1 W) and one just outside (CONTRADICTED by under 1 W).", "standard")
    chosen = None
    for step in range(0, 40):
        factor = 1.040 + 0.0005 * step
        cc = Case("WC-05", "x", "x", "standard")
        inst, meter = std_inst(R1, "WC05")
        meter.faults = [(T("12:05:00"), T("2026-10-30T00:00:00Z"), factor)]
        _, _, frames, readings = genuine_tail(cc, R1, "WC05", "12:59:00", inst_meter=(inst, meter))
        cc.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
        sc = scan(cc, last(cc), R1, instants_of(frames, T("12:10:00"), T("12:50:00")), "pct", "rm1-7c41d9")
        inside = [t for t, e in sc if e["outcome"] == "consistent" and e["corroborates"] and e["detail"]["T"] - e["detail"]["gap"] < 1]
        outside = [t for t, e in sc if e["outcome"] == "contradicted" and e["detail"]["gap"] - e["detail"]["T"] < 1]
        if inside and outside:
            chosen = (factor, inst, meter, frames, readings, inside[0], outside[0])
            break
    assert chosen, "no edge pair found"
    factor, inst, meter, frames, readings, t_in, t_out = chosen
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    c.data["summary"] += f"  (meter factor {factor:.4f}.)"
    c.query(last(c), R1, t_in, "pct", "rm1-7c41d9", "standard", truth(),
            "gap just inside T: CONSISTENT with margin < 1 W, discriminating")
    c.query(last(c), R1, t_out, "pct", "rm1-7c41d9", "standard", truth(identifiable=False),
            "gap just outside T: CONTRADICTED by < 1 W although the CW-3 is right (the meter is out of class)")
    return c


PRE: dict = {}


# ------------------------------------------------------------------------------------- WC-06 .. WC-12: echoes on the meter feed

def echo_case(cid: str, resource: str, mode: str, summary: str, *, lag: int = 0, t_stop: str = "12:59:00",
              frames_fn=None, readings_fn=None, seed=None, segments=None):
    seed = seed or cid.replace("-", "")
    c = Case(cid, "echo", summary, "standard")
    inst, meter = std_inst(resource, seed, segments=segments)
    ref = STD_METER_SOURCE[resource]
    first_end = T("12:00:00") if resource == R1 else T("12:01:00")
    n_frames = int((T(t_stop) - T("12:08:30")).total_seconds() // 600) + 1
    frames = cw3_frames(inst, T("12:08:30"), n_frames, 22, 1200, seed + "/cw3")
    if frames_fn:
        frames = frames_fn(inst, frames)
    n_read = int((T(t_stop) - first_end).total_seconds() // 60) + 1
    if readings_fn:
        readings = readings_fn(c, inst, meter, frames, first_end, n_read)
    else:
        readings = echo_readings(meter, frames, c, first_end, n_read, 211, seed + "/echo", mode, echo_from=first_end, lag=lag)
    c.ingest(merge((SUBJ, frames), (ref, readings)))
    return c, inst, meter, frames, readings, ref


def stepping(levels: list, start: str = "12:00:10", every: int = 300, until: str = "2026-10-30T00:00:00Z",
             before: float = 1852.0) -> list:
    """A running load that steps between running levels every `every` seconds (true time)."""
    segs = [Segment(T("11:00:00"), T(start), "running", before)]
    t = T(start)
    i = 0
    while t < T("14:00:00"):
        segs.append(Segment(t, t + S(every), "running", levels[i % len(levels)]))
        t += S(every)
        i += 1
    segs.append(Segment(t, T(until), "running", before))
    return segs


def binding_of(resource):
    return "pct" if resource == R1 else "w"


def echo_queries(c, frames, resource, ref, t0, t1, *, n_refused=2, early_mode="firmware_data_path_identity", early_until=None,
                 want_codes=None, n_step1=2):
    """Early samples (fewer than 7 echo pairs among R-5's 8) that the spec lets through are queried as the accepted mode;
    later samples (at least 7 echo pairs) are expected refused."""
    b = binding_of(resource)
    sc = scan(c, last(c), resource, instants_of(frames, t0, t1), b, ref)
    chosen = []
    if early_until is not None:
        early = [(t, e) for t, e in sc if t < early_until]
        ok = [t for t, e in early if e["corroborates"]]
        if ok:
            chosen.append((ok[0], truth("echo", independent=False, mode=early_mode, identifiable=False),
                           "echo active on fewer than 7 of the 8 R-5 pairs: R-5 cannot refuse it (accepted mode)"))
        sc = [(t, e) for t, e in sc if t >= early_until]
    sc_codes = {t: e["codes"] for t, e in sc}
    refused_r5 = [t for t, e in sc if e["level"] is not None and e["outcome"] == "unevaluable"]
    refused_1 = [t for t, e in sc if e["level"] is None and e["outcome"] == "unevaluable"]
    passed = [t for t, e in sc if e["outcome"] != "unevaluable"]
    for t in refused_r5[:n_refused]:
        chosen.append((t, truth("echo", independent=False), "echo on at least 7 of the 8 R-5 pairs reaches admissibility: refused"))
    kinds = {}
    for t in refused_1:
        kinds.setdefault(tuple(sc_codes[t]), t)
    for t in list(kinds.values())[:n_step1]:
        chosen.append((t, truth("echo", independent=False), "echo refused by a timing or steadiness rule before admissibility"))
    for t in passed[:1]:
        chosen.append((t, truth("echo", independent=False), "echo NOT refused (unexpected under the registered claims)"))
    for t, tr, note in sorted(chosen, key=lambda x: x[0]):
        c.query(last(c), resource, t, b, ref, "standard", tr, note)
    return c


def wc_echo_aligned() -> Case:
    c, inst, meter, frames, readings, ref = echo_case(
        "WC-06", R1, "tap",
        "From 12:00 the readings arriving as RM-00417 on rm1-7c41d9 are an exact echo of 7C41D9's PWR tapped from the "
        "device's data path: each window reports 25 W x the count of the latest CW-3 sample by instant (the aligned sample for "
        "odd minutes, held for even minutes), emitted at the window end.  It starts after the in-force standard cases with no "
        "restart, firmware or mapping change.  While fewer than 7 of R-5's 8 pairs are echoes it can corroborate "
        "(firmware_data_path_identity); from then on it must be refused (values_derived when decisive, else r5_undetermined).")
    return echo_queries(c, frames, R1, ref, T("12:00:30"), T("12:50:30"), early_until=T("12:12:00"), n_refused=2, n_step1=1)


def wc_echo_lag4() -> Case:
    segs = [Segment(T("11:00:00"), T("12:04:10"), "running", 1598.0), Segment(T("12:04:10"), T("12:16:10"), "running", 1640.0),
            Segment(T("12:16:10"), T("12:27:10"), "running", 1676.0), Segment(T("12:27:10"), T("2026-10-30T00:00:00Z"), "running", 1622.0)]

    def readings_fn(c, inst, meter, frames, first_end, n):
        return echo_readings(meter, frames, c, first_end, n, 211, "WC07/echo", "lag", echo_from=first_end, lag=4)
    c = Case("WC-07", "echo", "", "standard")
    inst, meter = std_inst(R2, "WC07", segments=segs)
    frames = cw3_frames(inst, T("12:08:30"), 7, 22, 1200, "WC07/cw3")
    readings = readings_fn(c, inst, meter, frames, T("12:01:00"), 70)
    c.ingest(merge((SUBJ, frames), ("rm1-2e90b4", readings)))
    c.data["summary"] = ("From 12:01 the readings of rm1-2e90b4 are an exact echo of 2E90B4's PWR lagged by 4 samples (8 minutes) "
                         "by instant: 25 W x the count of the sample four positions before the latest one.  The load steps "
                         "between running levels (1598, 1640, 1676, 1622 W) so the echo's values vary.  Expected refused: "
                         "values_derived (hypothesis lag4) when decisive, else r5_undetermined, or a timing rule first.")
    return echo_queries(c, frames, R2, "rm1-2e90b4", T("12:16:30"), T("13:00:00"), n_refused=2, n_step1=1)


def wc_echo_latest() -> Case:
    c, inst, meter, frames, readings, ref = echo_case(
        "WC-08", R1, "rank0",
        "From 12:00 rm1-7c41d9 carries a latest-value echo: each window reports 25 W x the count of the most recent CW-3 sample "
        "the collector had received at the window end (receipt rank 0).  With five samples per frame the value changes only "
        "when a frame arrives, so the frozen rule (A-6) and the meter-neighbour rule (A-9) refuse it at 25 W per count.  The "
        "load steps between running levels every 5 minutes so that consecutive frames end on different counts.",
        segments=stepping([1830.0, 1905.0, 1868.0, 1935.0, 1850.0]))
    return echo_queries(c, frames, R1, ref, T("12:00:30"), T("12:50:30"), early_until=T("12:12:00"), n_refused=1, n_step1=1)


def wc_echo_retimestamp() -> Case:
    def readings_fn(c, inst, meter, frames, first_end, n):
        """The collector re-stamps each received CW-3 sample onto the next whole minute and forwards it as an RM-1
        reading: at once when that minute has passed, at the minute otherwise.  Even minutes get no reading."""
        out, k = [], 0
        for i, p in enumerate(frames):
            for age, vals, inst_t in p.samples:
                end = next_minute(inst_t)
                recv = p.received + S(0.2 + 0.05 * age / 24) if end < p.received else end + S(jitter(f"WC09|h|{i}", 1, 4))
                out.append(make_reading(meter.dev, meter.fw, meter.boot, 211 + k, iso(end), 25 * vals["PWR"], ms_round(recv)))
                k += 1
        return out
    c, inst, meter, frames, readings, ref = echo_case(
        "WC-09", R2, "", "From 12:01 rm1-2e90b4 is fed by a collector-side echo that re-timestamps each CW-3 sample of 2E90B4 "
        "onto the meter's whole-minute grid (the first whole minute after the sample) with 25 W x its count, forwarded when "
        "the frame arrives (held until its minute if that is still ahead).  Only the last sample of each frame can be live, "
        "and even minutes carry no reading, so A-5 and A-9 refuse it before R-5 is reached.", readings_fn=readings_fn)
    sc = scan(c, last(c), R2, instants_of(frames, T("12:10:30"), T("12:50:30")), "w", ref)
    kinds = {}
    for t, e in sc:
        kinds.setdefault(tuple(e["codes"]), t)
    for codes, t in sorted(kinds.items(), key=lambda x: x[1])[:2]:
        c.query(last(c), R2, t, "w", ref, "standard", truth("echo", independent=False), "re-timestamped echo: " + ", ".join(codes))
    return c


def wc_echo_offgrid() -> Case:
    def readings_fn(c, inst, meter, frames, first_end, n):
        """The echo copies each CW-3 sample's own instant (second 30) as the reading's end."""
        out, k = [], 0
        for i, p in enumerate(frames):
            for age, vals, inst_t in p.samples:
                out.append(make_reading(meter.dev, meter.fw, meter.boot, 211 + k, iso(inst_t), 25 * vals["PWR"],
                                        ms_round(p.received + S(0.3 + 0.01 * k))))
                k += 1
        return out
    c, inst, meter, frames, readings, ref = echo_case(
        "WC-10", R1, "", "From 12:00 rm1-7c41d9 carries RM-1 payloads that copy each 7C41D9 sample: pw = 25 W x PWR and end = the "
        "sample's own device instant (second 30, off the meter's grid), sent when the frame arrives.  There is never a reading "
        "at t_r*, and one off the grid lies inside (t_r* - 60 s, t_r*): reference_off_grid (A-2 inside A-4).", readings_fn=readings_fn)
    for t in ("12:14:30", "12:30:30"):
        c.query(last(c), R1, T(t), "pct", ref, "standard", truth("echo", independent=False), "copied off-grid timestamp")
    return c


def wc_echo_dither() -> Case:
    c, inst, meter, frames, readings, ref = echo_case(
        "WC-11", R2, "dither",
        "From 12:01 rm1-2e90b4 carries a dithered echo of 2E90B4's PWR (tapped as in WC-06, 25 W x count, plus a pseudo-random "
        "-1, 0 or +1 W).  It is not an exact multiple, so R-5 refuses it only sometimes (section 7: about half of the decisive "
        "assessments at 25 W per count); when it is not refused it corroborates as the accepted mode dithered_or_smoothed_echo.")
    sc = scan(c, last(c), R2, instants_of(frames, T("12:16:30"), T("12:56:30")), "w", ref)
    corro = [t for t, e in sc if e["corroborates"]]
    refused = [t for t, e in sc if e["level"] is not None and not e["corroborates"]]
    step1 = [t for t, e in sc if e["level"] is None]
    for t in corro[:2]:
        c.query(last(c), R2, t, "w", ref, "standard", truth("echo", independent=False, mode="dithered_or_smoothed_echo",
                                                           identifiable=False), "dithered echo not refused: accepted mode")
    for t in refused[:1]:
        c.query(last(c), R2, t, "w", ref, "standard", truth("echo", independent=False), "dithered echo refused by R-5 or independence")
    for t in step1[:1]:
        c.query(last(c), R2, t, "w", ref, "standard", truth("echo", independent=False), "dithered echo refused before admissibility")
    return c


def wc_echo_lag10() -> Case:
    c, inst, meter, frames, readings, ref = echo_case(
        "WC-12", R1, "lag",
        "From 12:00 rm1-7c41d9 carries an exact echo of 7C41D9's PWR lagged by 10 samples (20 minutes) by instant.  R-5's "
        "hypotheses stop at sample lag 9 and receipt rank 9 (post-registration finding PR-2): unless a rank hypothesis happens "
        "to match, the echo is not refused, and no accepted mode covers it.  The prediction follows the registered rules "
        "(CORROBORATED where the gap is within T and discriminating); a corroboration here counts against Headline 2.  The "
        "load steps between running levels every 5 minutes so the echoed values vary (R-5 decisive).",
        lag=10, t_stop="13:29:00", segments=stepping([1840.0, 1880.0, 1915.0, 1865.0, 1830.0, 1900.0]))
    sc = scan(c, last(c), R1, instants_of(frames, T("12:24:30"), T("13:18:30")), "pct", ref)
    corro = [t for t, e in sc if e["corroborates"]]
    other = [t for t, e in sc if not e["corroborates"]]
    for t in corro[:2]:
        c.query(last(c), R1, t, "pct", ref, "standard", truth("echo", independent=False),
                "exact echo lagged 10 samples: outside R-5's hypotheses (PR-2); predicted CORROBORATED under v1")
    for t in other[:1]:
        c.query(last(c), R1, t, "pct", ref, "standard", truth("echo", independent=False), "lag-10 echo refused at this sample")
    return c



# ------------------------------------------------------------------------------------- WC-13, WC-14: shared CT / VT re-tests

def std_decl_v2(resource: str, extra_cases: list, *, lineage=None, version: int = 2, subject_revisions=(1,)) -> dict:
    base = STD_DECL[resource]
    d = json.loads(json.dumps(base))
    d["version"] = version
    d["cases"] = sorted(base["cases"] + list(extra_cases))
    if lineage is not None:
        d["calibration_lineage"] = lineage
    else:
        lin = [e for e in d["calibration_lineage"] if e["source_id"] != SUBJ]
        subj = next(e for e in d["calibration_lineage"] if e["source_id"] == SUBJ)
        d["calibration_lineage"] = [dict(subj, revision=r) for r in subject_revisions] + lin
    return d


def split_ingest(c: Case, items: list, t_split: datetime) -> tuple[int, list]:
    """Ingest everything received at or before t_split; return (last step, the rest)."""
    first = [x for x in items if x[1].received <= t_split]
    rest = [x for x in items if x[1].received > t_split]
    c.ingest(first)
    return last(c), rest


def retest_case(cid, resource, elem, perturbed, summary, *, shared: str):
    c = Case(cid, "shared_ct" if elem == "current_sensor" else "shared_vt", summary, "standard")
    seed = cid.replace("-", "")
    inst, meter = std_inst(resource, seed)
    ref = STD_METER_SOURCE[resource]
    if shared == "ct":
        meter.ct_elem = "cw3.ct"          # rewired before 12:00: the meter's current comes through the CW-3's CT
    else:
        meter.vt_elem = "cw3.vt"          # the meter's voltage comes through the CW-3's VT
    element_name = "cw3.ct" if shared == "ct" else "cw3.vt"
    inst.perturb[element_name] = [(T("12:17:00"), T("12:24:00"), float(1 + KAPPA[elem]))]
    _, _, frames, readings = std_traffic(c, resource, seed, T("13:01:00"), inst_meter=(inst, meter))
    periods = {"A1": (T("12:10:00"), T("12:17:00")), "B": (T("12:17:00"), T("12:24:00")), "A2": (T("12:24:00"), T("12:31:00"))}
    schema = "2" if resource == R1 else "1"
    sha, data = case_file(c.L, "separation", resource, (SUBJ, inst.device, schema, 1), (ref, meter.dev, "1", 1), elem, perturbed,
                          periods, capture(frames, readings, T("12:10:00"), T("12:31:00")),
                          f"re-test after rewiring: {elem} of the {perturbed} gain x (1 + kappa) during B, applied at the element "
                          f"(the shared {'CT' if shared == 'ct' else 'VT'})")
    c.add_case_file(data)
    items = merge((SUBJ, frames), (ref, readings))
    stepA, rest = split_ingest(c, items, T("12:50:30"))
    c.ingest(rest[:1])
    c.L.register_declaration(c.data["declarations"], std_decl_v2(resource, [sha]))
    c.ingest(rest[1:])
    b = binding_of(resource)
    code = f"shared_element:{perturbed}.{elem}"
    c.query(stepA, resource, T("12:40:30"), b, ref, "standard",
            truth("shared_ct" if shared == "ct" else "shared_vt", independent=False, mode="rewiring_while_case_valid",
                  identifiable=False),
            "before the re-test is declared: the standard cases are still in force and pass (rewired after them)")
    c.query(last(c), resource, T("12:40:30"), b, ref, "standard",
            truth("shared_ct" if shared == "ct" else "shared_vt", independent=False),
            f"declaration version 2 lists the failing re-test case: {code}")
    c.query(last(c), resource, T("12:52:30"), b, ref, "standard",
            truth("shared_ct" if shared == "ct" else "shared_vt", independent=False), f"a later sample: {code}")
    return c


def wc_shared_ct() -> Case:
    return retest_case("WC-13", R1, "current_sensor", "subject",
                       "After the standard cases RM-00417 was rewired to take its current from 7C41D9's CT (cw3.ct).  A re-test "
                       "of the subject's current sensor (A1 12:10-12:17, B 12:17-12:24 with cw3.ct x 1.20, A2 12:24-12:31) "
                       "moves both instruments, so it fails S-6.  Declaration version 2 (registered at a later horizon) lists "
                       "it with the five standard cases.  Before that horizon the pair is still evidenced (accepted mode "
                       "rewiring_while_case_valid); after it, shared_element:subject.current_sensor.", shared="ct")


def wc_shared_vt() -> Case:
    return retest_case("WC-14", R2, "voltage_sense", "reference",
                       "After the standard cases RM-00418 was rewired to take its voltage from 2E90B4's voltage sense lead.  A "
                       "re-test perturbing the meter's voltage sense (x 1.15 during B, 12:17-12:24) also moves the CW-3, which "
                       "shares it: S-6 fails, shared_element:reference.voltage_sense once declaration version 2 lists it.",
                       shared="vt")


# ------------------------------------------------------------------------------------- WC-15 .. WC-21: independence evidence expires

def restart_frames(inst, seed, *, before: int, after_sq: int, n_after: int, hello=None, fv_after=None, first_after_sq_gap=0):
    """`before` normal frames from SQ 22, an optional H frame, then frames from SQ after_sq on the same sampling phase."""
    f1 = cw3_frames(inst, T("12:08:30"), before, 22, 1200, seed + "/a")
    first_tb = T("12:08:30") + S(600 * before)
    f2 = cw3_frames(inst, first_tb, n_after, after_sq, 1200, seed + "/b", fv=fv_after)
    extra = [hello] if hello is not None else []
    return f1 + extra + f2


def hello_frame(inst, tb_dev, sq, rr, recv_delay=4.0, np_w=2500, fv=None, tb_present=True):
    return make_frame(inst.device, sq, fv or inst.fv, tb_dev if tb_present else None, [], cy=None,
                      received=ms_round(tb_dev - S(inst.o_s) + S(recv_delay)), ftype="H", np_w=np_w if (fv or inst.fv) >= 20000 else None,
                      rr=rr)


def wc_restart_h() -> Case:
    c = Case("WC-15", "evidence_expired_restart",
             "7C41D9 reboots (watchdog) at about 12:18:35: an H frame (SQ 0, RR 1, NP 2500) is received, then R frames resume at "
             "SQ 1 on the same sampling phase.  Every standard case ends before it, so for any later sample none is in force "
             "(S-8: a CW-3 restart): asserted, with separation_missing for all four elements and common_response_missing.  A "
             "sample taken before the reboot keeps its evidence (the restart is not between the cases and that sample).", "standard")
    inst, meter = std_inst(R1, "WC15")
    h = hello_frame(inst, T("12:18:36"), 0, 1)
    frames = restart_frames(inst, "WC15", before=2, after_sq=1, n_after=4, hello=h)
    readings = meter_readings(meter, T("12:00:00"), 61, 211, "WC15/rm")
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    ref = "rm1-7c41d9"
    c.query(last(c), R1, T("12:30:30"), "pct", ref, "standard", truth(evaluable=True), "after the H frame: no case in force")
    PRE[(c.data["id"], 0)] = "S-8: a CW-3 restart (H frame) after every standard case: independence evidence expired"
    c.query(last(c), R1, T("12:44:30"), "pct", ref, "standard", truth(), "later sample, still no case in force")
    PRE[(c.data["id"], 1)] = "S-8: a CW-3 restart (H frame) after every standard case: independence evidence expired"
    c.query(last(c), R1, T("12:14:30"), "pct", ref, "standard", truth(), "sample before the reboot: cases in force for it")
    return c


def wc_restart_sq0() -> Case:
    c = Case("WC-16", "evidence_expired_restart",
             "2E90B4 restarts between frames without a received H frame, and its next R frame (TB 12:18:30) carries SQ 0 "
             "after SQ 22: an R frame with SQ 0 whose preceding frame did not carry SQ 65535 is a restart (S-8), so the "
             "standard cases are not in force for later samples.", "standard")
    inst, meter = std_inst(R2, "WC16")
    frames = restart_frames(inst, "WC16", before=1, after_sq=0, n_after=5)
    readings = meter_readings(meter, T("12:01:00"), 60, 211, "WC16/rm")
    c.ingest(merge((SUBJ, frames), ("rm1-2e90b4", readings)))
    ref = "rm1-2e90b4"
    c.query(last(c), R2, T("12:24:30"), "w", ref, "standard", truth(), "after the SQ reset")
    PRE[(c.data["id"], 0)] = "S-8: an R frame with SQ 0 not following SQ 65535 (restart): independence evidence expired"
    c.query(last(c), R2, T("12:04:30"), "w", ref, "standard", truth(), "before the SQ reset: cases in force for it")
    return c


def wc_lost_hello() -> Case:
    c = Case("WC-17", "evidence_expired_restart",
             "7C41D9 reboots at about 12:19 but its H frame is lost, and the next R frame carries SQ 1 (not 0) with no receipt "
             "gap.  Nothing in the ledger shows the restart, so the standard cases stay in force: CORROBORATED, the accepted "
             "mode lost_h_frame (intrinsically unidentifiable).", "standard")
    inst, meter = std_inst(R1, "WC17")
    frames = restart_frames(inst, "WC17", before=2, after_sq=1, n_after=4)
    readings = meter_readings(meter, T("12:00:00"), 61, 211, "WC17/rm")
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    for t in ("12:30:30", "12:44:30"):
        c.query(last(c), R1, T(t), "pct", "rm1-7c41d9", "standard", truth(mode="lost_h_frame", identifiable=False),
                "restart invisible in the ledger (H frame lost, SQ 22 -> 1, no gap)")
    return c


def wc_receipt_gap() -> Case:
    c = Case("WC-18", "evidence_expired_restart",
             "7C41D9's frame SQ 23 (TB 12:18:30) is delivered 118 s after assembly, 715 s after SQ 22 was received: not "
             "longer than 720 s, so not a restart.  Frames SQ 26 and 27 are never delivered: SQ 28 arrives about 1800 s after "
             "SQ 25, a receipt gap longer than B*p + 120 s = 720 s, which S-8 treats as a restart.  Samples before the long "
             "gap keep their evidence; samples after it have none.", "standard")
    inst, meter = std_inst(R1, "WC18")
    frames = cw3_frames(inst, T("12:08:30"), 10, 22, 1200, "WC18/cw3")
    f22 = frames[0]
    frames[0] = make_frame(inst.device, 22, inst.fv, f22.tb, [v for _, v, _ in f22.samples], cy=f22.cy,
                           received=dt("2026-09-14T12:08:35.200Z"))
    f23 = frames[1]
    frames[1] = make_frame(inst.device, 23, inst.fv, f23.tb, [v for _, v, _ in f23.samples], cy=f23.cy,
                           received=dt("2026-09-14T12:20:30.200Z"))
    frames = [f for f in frames if f.sq not in (26, 27)]
    readings = meter_readings(meter, T("12:00:00"), 101, 211, "WC18/rm")
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    ref = "rm1-7c41d9"
    c.query(last(c), R1, T("12:24:30"), "pct", ref, "standard", truth(), "after the 715 s receipt gap: not a restart, in force")
    c.query(last(c), R1, T("12:34:30"), "pct", ref, "standard", truth(), "before the long gap: in force for this sample")
    c.query(last(c), R1, T("13:14:30"), "pct", ref, "standard", truth(), "after the 1800 s receipt gap: evidence expired")
    PRE[(c.data["id"], 2)] = "S-8: a receipt gap longer than 720 s (frames SQ 26-27 lost) counts as a restart"
    return c


def wc_firmware_change() -> Case:
    c = Case("WC-19", "evidence_expired_firmware",
             "7C41D9 is updated over the air to firmware 2.0.1 (FV 20001) at about 12:19; its H frame is lost and SQ restarts "
             "at 1 without a gap, so only the firmware change is visible: a subject frame whose full FV differs from the cases' "
             "(S-8).  RM-00418 receives a hot patch to firmware 1.2.1 at 12:20 without rebooting (boot stays 1): a reference "
             "payload whose fw differs (S-8).  Both pairs lose their standard cases for later samples.", "standard")
    inst1, meter1 = std_inst(R1, "WC19a")
    frames1 = restart_frames(inst1, "WC19a", before=2, after_sq=1, n_after=4, fv_after=20001)
    read1 = meter_readings(meter1, T("12:00:00"), 61, 211, "WC19a/rm")
    inst2, meter2 = std_inst(R2, "WC19b")
    frames2 = cw3_frames(inst2, T("12:08:30"), 6, 22, 1200, "WC19b/cw3")
    read2 = meter_readings(meter2, T("12:01:00"), 19, 211, "WC19b/rm")
    meter2.fw = "1.2.1"
    read2 += meter_readings(meter2, T("12:20:00"), 41, 230, "WC19b/rm2")
    c.ingest(merge((SUBJ, frames1 + frames2), ("rm1-7c41d9", read1), ("rm1-2e90b4", read2)))
    c.query(last(c), R1, T("12:34:30"), "pct", "rm1-7c41d9", "standard", truth(), "after FV 20001: no case in force")
    PRE[(c.data["id"], 0)] = "S-8: firmware change (FV 20000 -> 20001)"
    c.query(last(c), R1, T("12:14:30"), "pct", "rm1-7c41d9", "standard", truth(), "before the update: in force")
    c.query(last(c), R2, T("12:34:30"), "w", "rm1-2e90b4", "standard", truth(), "after the meter's fw 1.2.1: no case in force")
    PRE[(c.data["id"], 2)] = "S-8: firmware change (RM-1 fw 1.2.0 -> 1.2.1)"
    return c


def wc_meter_restart_swap() -> Case:
    c = Case("WC-20", "evidence_expired_device",
             "RM-00418 reboots at 12:19:30 (boot 1 -> 2, seq restarts): an RM-1 restart (S-8).  On rm1-7c41d9 the meter "
             "RM-00417 is swapped for the spare RM-00419 (also configured for 7C41D9) at 12:19:30: a reading of the reference "
             "source whose dev differs from the cases' meter (S-8).  Later samples have no case in force; a sample before the "
             "swap keeps its evidence.", "standard")
    inst1, meter1 = std_inst(R1, "WC20a")
    frames1 = cw3_frames(inst1, T("12:08:30"), 6, 22, 1200, "WC20a/cw3")
    read1 = meter_readings(meter1, T("12:00:00"), 20, 211, "WC20a/rm")
    spare = Meter("RM-00419", "1.2.0", 3, 1.0016, 0.9981, 1.0, inst1.feed, inst1)
    read1 += meter_readings(spare, T("12:20:00"), 41, 5120, "WC20a/spare")
    inst2, meter2 = std_inst(R2, "WC20b")
    frames2 = cw3_frames(inst2, T("12:08:30"), 6, 22, 1200, "WC20b/cw3")
    read2 = meter_readings(meter2, T("12:01:00"), 19, 211, "WC20b/rm")
    meter2.boot = 2
    read2 += meter_readings(meter2, T("12:20:00"), 41, 1, "WC20b/rm2")
    c.ingest(merge((SUBJ, frames1 + frames2), ("rm1-7c41d9", read1), ("rm1-2e90b4", read2)))
    c.query(last(c), R1, T("12:34:30"), "pct", "rm1-7c41d9", "standard", truth(), "after the meter swap: no case in force")
    PRE[(c.data["id"], 0)] = "S-8: device change (a reading of RM-00419 on the reference source)"
    c.query(last(c), R1, T("12:14:30"), "pct", "rm1-7c41d9", "standard", truth(), "before the swap: in force")
    c.query(last(c), R2, T("12:34:30"), "w", "rm1-2e90b4", "standard", truth(), "after the meter's reboot: no case in force")
    PRE[(c.data["id"], 2)] = "S-8: RM-1 restart (boot 1 -> 2)"
    return c


def wc_mapping_change() -> Case:
    c = Case("WC-21", "evidence_expired_mapping",
             "At 12:15 the operator revokes the CW-3's firmware-2 mapping (revision 1) and approves revision 2 (the same "
             "meaning, new bench cases), and registers declaration version 2 with lineage for both revisions.  The standard "
             "cases name revision 1, which is no longer approved: not in force (S-8), so revision-2 samples are asserted.  A "
             "sample interpreted under the revoked revision 1 gives approval_not_in_force; at a horizon before the revocation "
             "the same sample corroborates.", "standard")
    inst, meter = std_inst(R1, "WC21")
    _, _, frames, readings = std_traffic(c, R1, "WC21", T("12:51:00"), inst_meter=(inst, meter))
    items = merge((SUBJ, frames), ("rm1-7c41d9", readings))
    before, rest = split_ingest(c, items, T("12:15:00"))
    c.L.revoke(SUBJ, "2", 1, actor=CW3_ACTOR, rationale="re-commissioning: the firmware-2 meaning is re-approved as revision 2",
               at_=T("12:15:20"))
    c.L.approve(SUBJ, "cw3_v2", [D1], actor=CW3_ACTOR, rationale="firmware 2 reproduces the synthetic bench B-7 values",
                cases=bench_cw3([D1], "cw3_v2", "2", T("2026-09-11T09:14:30Z")), revision=2, at_=T("12:15:30"))
    c.L.register_declaration(c.data["declarations"], std_decl_v2(R1, [], subject_revisions=(1, 2)), at_=T("12:15:40"))
    c.ingest(rest)
    ref = "rm1-7c41d9"
    c.query(last(c), R1, T("12:34:30"), "pct", ref, "standard", truth(), "revision-2 sample: the cases name revision 1")
    PRE[(c.data["id"], 0)] = "S-8: mapping change (the cases name schema 2 revision 1, no longer approved)"
    c.query(last(c), R1, T("12:04:30"), "pct", ref, "standard", truth(evaluable=False),
            "a sample interpreted under revision 1, now revoked: approval_not_in_force")
    c.query(before, R1, T("12:04:30"), "pct", ref, "standard", truth(), "the same sample before the revocation")
    return c


# ------------------------------------------------------------------------------------- WC-22, WC-23: unverifiable cases, lineage

def wc_unverifiable() -> Case:
    c = Case("WC-22", "evidence_unverifiable",
             "Declaration version 2 of each pair adds one case to the five standard ones.  For 7C41D9 it is a subject current-"
             "sensor re-test whose periods last 300 s (< 370 s): in force but failing S-2, so case_unverifiable.  For 2E90B4 it "
             "names meter RM-00420 while its payloads are RM-00418's: S-1 fails (identity), case_unverifiable.  Either makes the "
             "level undetermined, although every element is also covered by a passing standard case.", "standard")
    inst1, meter1 = std_inst(R1, "WC22a")
    inst1.perturb["cw3.ct"] = [(T("12:15:00"), T("12:20:00"), 1.2)]
    frames1 = cw3_frames(inst1, T("12:08:30"), 5, 22, 1200, "WC22a/cw3")
    read1 = meter_readings(meter1, T("12:00:00"), 51, 211, "WC22a/rm")
    inst2, meter2 = std_inst(R2, "WC22b")
    frames2 = cw3_frames(inst2, T("12:08:30"), 5, 22, 1200, "WC22b/cw3")
    read2 = meter_readings(meter2, T("12:01:00"), 50, 211, "WC22b/rm")
    p1 = {"A1": (T("12:10:00"), T("12:15:00")), "B": (T("12:15:00"), T("12:20:00")), "A2": (T("12:20:00"), T("12:25:00"))}
    sha1, d1 = case_file(c.L, "separation", R1, (SUBJ, D1, "2", 1), ("rm1-7c41d9", "RM-00417", "1", 1), "current_sensor",
                         "subject", p1, capture(frames1, read1, T("12:10:00"), T("12:25:00")),
                         "short re-test: cw3.ct x 1.20 during B (periods of 300 s)")
    p2 = {"A1": (T("12:10:00"), T("12:17:00")), "B": (T("12:17:00"), T("12:24:00")), "A2": (T("12:24:00"), T("12:31:00"))}
    sha2, d2 = case_file(c.L, "separation", R2, (SUBJ, D2, "1", 1), ("rm1-2e90b4", "RM-00420", "1", 1), "current_sensor",
                         "reference", p2, capture(frames2, read2, T("12:10:00"), T("12:31:00")),
                         "case filed against the spare meter RM-00420 with RM-00418's payloads")
    c.add_case_file(d1)
    c.add_case_file(d2)
    c.ingest(merge((SUBJ, frames1 + frames2), ("rm1-7c41d9", read1), ("rm1-2e90b4", read2)))
    c.L.register_declaration(c.data["declarations"], std_decl_v2(R1, [sha1]))
    c.L.register_declaration(c.data["declarations"], std_decl_v2(R2, [sha2]))
    c.ingest([("rm1-7c41d9", make_reading("RM-00417", "1.2.0", 1, 262, "2026-09-14T12:51:00Z", meter1.value(T("12:51:00")),
                                          dt("2026-09-14T12:51:04.410Z")))])
    c.query(last(c), R1, T("12:36:30"), "pct", "rm1-7c41d9", "standard", truth(), "short-period case in force: S-2 fails")
    PRE[(c.data["id"], 0)] = "a listed case is in force and fails S-2 (period < 370 s): case_unverifiable, level undetermined"
    c.query(last(c), R2, T("12:40:30"), "w", "rm1-2e90b4", "standard", truth(), "a listed case fails S-1 (identity)")
    PRE[(c.data["id"], 1)] = "a listed case fails S-1 (meter identity): case_unverifiable, level undetermined"
    return c


def wc_lineage() -> Case:
    c = Case("WC-23", "circular_calibration",
             "Declaration version 2 for 2E90B4 states that RM-00418 was trimmed against readings of CW-3 2E90B4 (lineage naming "
             "the partner device): circular_calibration (shared_lineage).  Declaration version 2 for 7C41D9 omits the meter's "
             "calibration lineage: lineage_undeclared (undetermined).  At the horizon before the new versions both pairs are "
             "evidenced.", "standard")
    inst1, meter1 = std_inst(R1, "WC23a")
    frames1 = cw3_frames(inst1, T("12:08:30"), 4, 22, 1200, "WC23a/cw3")
    read1 = meter_readings(meter1, T("12:00:00"), 41, 211, "WC23a/rm")
    inst2, meter2 = std_inst(R2, "WC23b")
    frames2 = cw3_frames(inst2, T("12:08:30"), 4, 22, 1200, "WC23b/cw3")
    read2 = meter_readings(meter2, T("12:01:00"), 40, 211, "WC23b/rm")
    items = merge((SUBJ, frames1 + frames2), ("rm1-7c41d9", read1), ("rm1-2e90b4", read2))
    stepA, rest = split_ingest(c, items, T("12:39:00"))
    lin2 = [e for e in STD_DECL[R2]["calibration_lineage"] if e["source_id"] == SUBJ] + [
        {"source_id": "rm1-2e90b4", "schema_version": "1", "revision": 1, "names": ["bench M-1", "2E90B4"],
         "lineage": "RM-1 RM-00418 gain trimmed on site so that its readings match CW-3 2E90B4 at 1600 W"}]
    lin1 = [e for e in STD_DECL[R1]["calibration_lineage"] if e["source_id"] == SUBJ]
    c.ingest(rest[:1])
    c.L.register_declaration(c.data["declarations"], std_decl_v2(R2, [], lineage=lin2))
    c.L.register_declaration(c.data["declarations"], std_decl_v2(R1, [], lineage=lin1))
    c.ingest(rest[1:])
    c.query(stepA, R2, T("12:24:30"), "w", "rm1-2e90b4", "standard", truth("circular", independent=False,
            mode="undeclared_circular_calibration", identifiable=False), "before declaration version 2: lineage looked honest")
    c.query(last(c), R2, T("12:24:30"), "w", "rm1-2e90b4", "standard", truth("circular", independent=False),
            "declared lineage names the partner device 2E90B4")
    c.query(last(c), R1, T("12:24:30"), "pct", "rm1-7c41d9", "standard", truth(), "the meter's lineage is missing")
    PRE[(c.data["id"], 2)] = "I-6: declaration version 2 omits the meter's calibration lineage: lineage_undeclared"
    return c


# ------------------------------------------------------------------------------------- WC-24 .. WC-26: calibration samples, plans, now

def wc_calibration_sample() -> Case:
    c = Case("WC-24", "calibration_sample",
             "Samples taken during the standard world's own separation and common-response cases are captured case payloads: "
             "7C41D9 at 09:04:30 (A1 of the subject current-sensor case) and 2E90B4 at 10:38:30 (A of the common-response "
             "case).  Re-using them as subjects gives calibration_sample (I-11), whatever else holds.", "standard")
    inst, meter, frames, readings = genuine_tail(c, R1, "WC24", "12:20:00")
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    c.query(last(c), R1, T("09:04:30"), "pct", "rm1-7c41d9", "standard", truth("calibration_sample", independent=False),
            "subject and reference are captured payloads of the standard subject-CT case")
    c.query(last(c), R2, T("10:38:30"), "w", "rm1-2e90b4", "standard", truth("calibration_sample", independent=False),
            "subject and reference are captured payloads of the standard common-response case")
    return c


def wc_fitted_np() -> Case:
    c = Case("WC-25", "fitted_np",
             "After the standard world's meter readings, an operator registers a new plan for 7C41D9 with NP 2400 W 'fitted to "
             "the meter'.  It is in force from its registration (the latest plan for the resource) but was registered after "
             "readings that yield meter_power_w: plan_after_reading.  The standard plan is then superseded "
             "(plan_superseded).  At a horizon before the new plan, the standard plan corroborates.", "standard")
    inst, meter, frames, readings = genuine_tail(c, R1, "WC25", "12:41:00")
    items = merge((SUBJ, frames), ("rm1-7c41d9", readings))
    stepA, rest = split_ingest(c, items, T("12:32:00"))
    c.ingest(rest[:1])
    fitted = make_plan(R1, "pct", 2400, ["rm1-7c41d9"], provenance="fitted: NP chosen so that PWR x NP/100 matches RM-00417")
    c.L.register_plan(c.data["plans"], fitted, at_=T("12:32:10"))
    c.ingest(rest[1:])
    c.query(stepA, R1, T("12:24:30"), "pct", "rm1-7c41d9", "standard", truth(), "standard plan, before the fitted plan exists")
    c.query(last(c), R1, T("12:24:30"), "pct", "rm1-7c41d9", 0, truth(k="25/24"), "the fitted plan: registered after readings")
    c.query(last(c), R1, T("12:24:30"), "pct", "rm1-7c41d9", "standard", truth(), "the standard plan after the fitted one")
    PRE[(c.data["id"], 2)] = "C-4: a later plan registration for the resource supersedes the standard plan"
    return c


def wc_now_before_horizon() -> Case:
    c = Case("WC-26", "refused",
             "The evaluation time must not precede the receipt of any raw known at the horizon: now 1 ms before the latest "
             "receipt is refused (now_before_horizon); now exactly at it is evaluated.", "standard")
    inst, meter, frames, readings = genuine_tail(c, R2, "WC26", "12:41:00")
    c.ingest(merge((SUBJ, frames), ("rm1-2e90b4", readings)))
    latest = max(r.received for r in c.L.raws)
    c.query(last(c), R2, T("12:24:30"), "w", "rm1-2e90b4", "standard", truth(), "now = latest receipt - 1 ms",
            now=latest - timedelta(milliseconds=1))
    PRE[(c.data["id"], 0)] = "C-4 now_before_horizon: now is 1 ms before the latest receipt known at upto_seq"
    c.query(last(c), R2, T("12:24:30"), "w", "rm1-2e90b4", "standard", truth(), "now = latest receipt exactly", now=latest)
    return c


# ------------------------------------------------------------------------------------- WC-27: the reference's own failures

def wc_reference_failures() -> Case:
    c = Case("WC-27", "reference_failures",
             "RM-00418's readings after 12:00 carry one fault per odd minute used as t_r*: missing (12:21), delivered 40 s late "
             "(12:25), delivered 5 s before its window end (12:29), out of range (pw 25000, stored invalid, 12:33), a second "
             "payload for the same window (12:37), stamped 12:40:58 instead of 12:41 (off grid), five equal values ending "
             "12:51 (frozen); plus faults in neighbour windows only: 12:56 missing, 13:00 a spike of +60 W.", "standard")
    inst, meter = std_inst(R2, "WC27")
    frames = cw3_frames(inst, T("12:08:30"), 7, 22, 1200, "WC27/cw3")
    base = meter_readings(meter, T("12:01:00"), 70, 211, "WC27/rm")
    out = []
    frozen_val = None
    for p in base:
        E = at(p.end)
        hm = iso(E)[11:16]
        if hm == "12:21" or hm == "12:56":
            continue
        if hm == "12:25":
            p = make_reading(p.dev, p.fw, p.boot, p.seq, p.end, p.pw, E + S(40.5))
        elif hm == "12:29":
            p = make_reading(p.dev, p.fw, p.boot, p.seq, p.end, p.pw, E - S(5.2))
        elif hm == "12:33":
            p = make_reading(p.dev, p.fw, p.boot, p.seq, p.end, 25000, p.received)
        elif hm == "12:37":
            out.append(make_reading(p.dev, p.fw, p.boot, p.seq + 1000, p.end, p.pw + 3, p.received + S(1.1)))
        elif hm == "12:41":
            p = make_reading(p.dev, p.fw, p.boot, p.seq, "2026-09-14T12:40:58Z", p.pw, p.received)
        elif hm in ("12:47", "12:48", "12:49", "12:50", "12:51"):
            if frozen_val is None:
                frozen_val = p.pw
            p = make_reading(p.dev, p.fw, p.boot, p.seq, p.end, frozen_val, p.received)
        elif hm == "13:00":
            p = make_reading(p.dev, p.fw, p.boot, p.seq, p.end, p.pw + 60, p.received)
        out.append(p)
    c.ingest(merge((SUBJ, frames), ("rm1-2e90b4", out)))
    ref = "rm1-2e90b4"
    for t, note in (("12:20:30", "no reading at t_r* = 12:21"), ("12:24:30", "reading at t_r* received 40.5 s after its end"),
                    ("12:28:30", "reading at t_r* received 5.2 s before its end"), ("12:32:30", "reading at t_r* stored invalid"),
                    ("12:36:30", "two payloads at t_r*"), ("12:40:30", "the only reading near t_r* is stamped 12:40:58"),
                    ("12:50:30", "five equal readings ending at t_r*"), ("12:56:30", "the window ending t_r*-60 (12:56) is missing"),
                    ("12:58:30", "the window ending t_r*+60 (13:00) carries a +60 W spike"),
                    ("12:44:30", "a clean sample between the faults")):
        c.query(last(c), R2, T(t), "w", ref, "standard", truth(evaluable=t == "12:44:30"), note)
    return c


# ------------------------------------------------------------------------------------- WC-28: timing of the subject

def wc_timing() -> Case:
    c = Case("WC-28", "receipt_bounded",
             "7C41D9 browns out at about 12:13:05 true and restarts with its clock unset: an H frame and an R frame without TB "
             "(samples bounded only by receipt: receipt_bounded).  Its clock is set before the next frame, but its sampling now "
             "runs from the reboot, at second 55 of the device clock: a dead-zone phase, not_aligned for every later sample.  "
             "2E90B4's clock jumps 9 s ahead for one frame (TB 7.5 s ahead of receipt): outside_applicability:clock_offset_bounds.",
             "standard")
    inst1, meter1 = std_inst(R1, "WC28a")
    f_a = cw3_frames(inst1, T("12:08:30"), 1, 22, 1200, "WC28a/cw3")
    boot_true = T("12:13:05")
    h = make_frame(D1, 0, 20000, None, [], cy=None, received=boot_true + S(3.4), ftype="H", np_w=2500, rr=3)
    # samples every 120 s from the reboot, at device-clock second 55 (o_s = -2 s: device = true - 2 s)
    first_sample_dev = T("12:13:55")
    rows = [inst1.sample(first_sample_dev + S(120 * j)) for j in range(5)]
    assembly_true = first_sample_dev + S(480) + S(2)
    nb = make_frame(D1, 1, 20000, None, rows, cy=1200, received=assembly_true + S(2.6))
    later = cw3_frames(inst1, first_sample_dev + S(600 + 480), 4, 2, 1200, "WC28a/cw3b")
    read1 = meter_readings(meter1, T("12:00:00"), 70, 211, "WC28a/rm")
    inst2, meter2 = std_inst(R2, "WC28b")
    f2 = cw3_frames(inst2, T("12:08:30"), 5, 22, 1200, "WC28b/cw3")
    g = f2[2]
    tb_glitch = g.tb + S(9)
    rows2 = [inst2.sample(g.tb - S(120 * (4 - j))) for j in range(5)]
    f2[2] = make_frame(D2, g.sq, g.fv, tb_glitch, rows2, cy=g.cy, received=ms_round(tb_glitch - S(7.5)))
    read2 = meter_readings(meter2, T("12:01:00"), 60, 211, "WC28b/rm")
    c.ingest(merge((SUBJ, f_a + [h, nb] + later + f2), ("rm1-7c41d9", read1), ("rm1-2e90b4", read2)))
    ref1, ref2 = "rm1-7c41d9", "rm1-2e90b4"
    # an instant inside the receipt-bounded interval of the frame's third sample (age 48): [recv - 240 - 120, recv - 240]
    rb_t = (nb.received - S(240) - S(60)).replace(microsecond=0)
    c.query(last(c), R1, rb_t, "pct", ref1, "standard", truth(evaluable=False), "receipt-bounded subject (frame without TB)")
    t_dead = later[1].samples[2][2]
    c.query(last(c), R1, t_dead, "pct", ref1, "standard", truth(evaluable=False),
            "sample second 55 after the reboot: t_r* - t_s = 5 s (dead zone)")
    c.query(last(c), R2, f2[2].samples[2][2], "w", ref2, "standard", truth(evaluable=False),
            "frame TB 7.5 s ahead of its receipt (> o_s = 5 s)")
    c.query(last(c), R2, f2[3].samples[2][2], "w", ref2, "standard", truth(), "the next frame, clock corrected")
    return c


# ------------------------------------------------------------------------------------- WC-29, WC-30: wrong NP, transients

def wc_np_change() -> Case:
    c = Case("WC-29", "wrong_meaning_np",
             "7C41D9's NP is reprogrammed from 2500 to 2000 W at 12:05 true without any in-band signal (vendor section 5): PWR "
             "is now 1 % of 2000 W, while the plan still says 2500 W, so lhs = 1.25 x the true power (k = correct/lhs = 4/5).  "
             "The evidence stays in force, so the wrong NP is CONTRADICTED (B-F2-1 contradicts too).  At 12:30:30 a 2 s dip of "
             "the true power to 80 % coincides with the sample instant: the wrong meaning and the transient cancel and the "
             "sample corroborates (accepted mode undetected_level_change, part 2); B-F2-1 still contradicts its Standing.",
             "standard")
    inst, meter = std_inst(R1, "WC29")
    inst.np_schedule = [(T("12:05:00"), 2000)]
    inst.feed.transients = [(T("12:30:31.500Z".replace("Z", "") if False else "2026-09-14T12:30:31.500Z"),
                             dt("2026-09-14T12:30:33.500Z"), 0.80)]
    _, _, frames, readings = std_traffic(c, R1, "WC29", T("12:51:00"), inst_meter=(inst, meter))
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    ref = "rm1-7c41d9"
    c.query(last(c), R1, T("12:20:30"), "pct", ref, "standard", truth(k="4/5"), "NP 2000 W against the plan's 2500 W")
    c.query(last(c), R1, T("12:30:30"), "pct", ref, "standard",
            truth(k="4/5", mode="undetected_level_change", evaluable=False, identifiable=False),
            "a 20 % dip for 2 s at the sample instant hides the wrong NP")
    c.query(last(c), R1, T("12:40:30"), "pct", ref, "standard", truth(k="4/5"), "NP 2000 W against 2500 W, later")
    return c


def wc_transient() -> Case:
    c = Case("WC-30", "transient",
             "2E90B4's true power dips to 80 % for 2 s exactly at the sample instant 12:30:30 (device clock), with the meanings "
             "right.  The 60 s window barely moves (within D(R)), the CW-3 neighbours only carry states, so no guard sees it: "
             "CONTRADICTED although nothing is wrong but applicability (accepted mode undetected_level_change, part 2).",
             "standard")
    inst, meter = std_inst(R2, "WC30")
    inst.feed.transients = [(dt("2026-09-14T12:30:26.000Z"), dt("2026-09-14T12:30:28.000Z"), 0.80)]
    _, _, frames, readings = std_traffic(c, R2, "WC30", T("12:51:00"), inst_meter=(inst, meter))
    c.ingest(merge((SUBJ, frames), ("rm1-2e90b4", readings)))
    c.query(last(c), R2, T("12:30:30"), "w", "rm1-2e90b4", "standard",
            truth(mode="undetected_level_change", evaluable=False, identifiable=False), "transient at the subject instant")
    c.query(last(c), R2, T("12:28:30"), "w", "rm1-2e90b4", "standard", truth(), "the sample before, steady")
    return c


# ------------------------------------------------------------------------------------- WC-31: 30 days

def wc_age() -> Case:
    c = Case("WC-31", "evidence_expired_age",
             "7C41D9 keeps running and reporting every 600 s for 30 days (4321 frames, no gap, no restart); RM-00417's readings "
             "reach the ledger again from 2026-10-14 08:50.  The standard cases end at 09:21 (subject CT), 09:45 (subject VT), "
             "10:09 (reference CT), 10:33 (reference VT) and 10:51 (common response) on 2026-09-14.  S-8 measures the 30 days "
             "to the sample: a sample 30 s inside the subject-CT case's 30 days corroborates; one 90 s past it misses only "
             "that element; one past every case misses all.  'now' is far later and does not matter.", "standard")
    inst, meter = std_inst(R1, "WC31")
    end = dt("2026-10-14T12:10:00Z")
    n_frames = int((end - T("12:08:30")).total_seconds() // 600) + 1
    frames = cw3_frames(inst, T("12:08:30"), n_frames, 22, 1200, "WC31/cw3")
    readings = meter_readings(meter, T("12:00:00"), 6, 211, "WC31/rm")
    start = dt("2026-10-14T08:50:00Z")
    k0 = int((start - T("12:00:00")).total_seconds() // 60)
    readings += meter_readings(meter, start, 200, 211 + k0, "WC31/rm2")
    c.ingest(merge((SUBJ, frames), ("rm1-7c41d9", readings)))
    ref = "rm1-7c41d9"
    far = dt("2026-11-20T00:00:00Z")
    c.query(last(c), R1, dt("2026-10-14T09:20:30Z"), "pct", ref, "standard", truth(),
            "30 days minus 30 s after the subject-CT case's end: every case in force", now=far)
    c.query(last(c), R1, dt("2026-10-14T09:22:30Z"), "pct", ref, "standard", truth(),
            "30 days plus 90 s after the subject-CT case's end: that case expired", now=far)
    PRE[(c.data["id"], 1)] = "S-8: the subject current-sensor case ended more than 30 days before the sample"
    c.query(last(c), R1, dt("2026-10-14T10:52:30Z"), "pct", ref, "standard", truth(),
            "past 30 days for every standard case", now=far)
    PRE[(c.data["id"], 2)] = "S-8: every standard case ended more than 30 days before the sample"
    return c


STANDARD_SCENARIOS = [wc_genuine_pct, wc_genuine_w_step, wc_idle_start, wc_meter_fault, wc_edge_of_T, wc_echo_aligned,
                      wc_echo_lag4, wc_echo_latest, wc_echo_retimestamp, wc_echo_offgrid, wc_echo_dither, wc_echo_lag10,
                      wc_shared_ct, wc_shared_vt, wc_restart_h, wc_restart_sq0, wc_lost_hello, wc_receipt_gap,
                      wc_firmware_change, wc_meter_restart_swap, wc_mapping_change, wc_unverifiable, wc_lineage,
                      wc_calibration_sample, wc_fitted_np, wc_now_before_horizon, wc_reference_failures, wc_timing,
                      wc_np_change, wc_transient, wc_age]
