"""Pre-registered, seeded simulation of R-5's value checks under the declared synthetic model (B-F2-3 specification, sections 2
to 4 and 7).

It draws genuine CW-3 / RM-1 installations from the declared model and measures, per assessment:
* how often ``values_derived`` fires on genuine readings (its false-positive rate), when the test is decisive;
* how often the test is not decisive (the reference readings take fewer than 3 distinct values over the window);
* how often the reference's window ends a frozen run (its false-positive rate);
* how often any of the three refuses the reference;
and, for contrast, how often each kind of echo is caught.  An echo is emitted at its window's end from what the collector
had received by then, and its reading arrives up to the liveness bound later; two echo cells also deliver CW-3 frames anywhere
within the vendor's 120 s bound.  The rules are the specification's own pure functions
(``guppi.corroboration.derivation``); the model is restated here from the specification, independently of any world code.

    python3 tools/bf23_false_positives.py            # the registered run: seed and N as below; prints the table

The registered results are recorded in the specification (section 7) and in ``guppi.corroboration.parameters``.
"""
from __future__ import annotations

import random
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from guppi.corroboration import parameters as P                                   # noqa: E402
from guppi.corroboration.derivation import decisive, frozen_run, values_derived     # noqa: E402

SEED = 20261004
TRIALS = 4000                     # installations per cell; one assessment per installation, at the end of its window


def installation(rng: random.Random, level_w: float, quantum: F, *, echo: str | None = None,
                 subject_delay: tuple = P.SIMULATED_DELIVERY_S, meter_delay: tuple = P.SIMULATED_DELIVERY_S) -> dict:
    """One installation's readings over enough time for one assessment: subject samples (true time, count, receipt) and
    meter windows (end on the meter's grid, reading, receipt).  An echo is emitted at its window's end, from what the
    collector had received by then, and arrives ``meter_delay`` later."""
    g_s = (1 + rng.uniform(-float(P.SUBJECT_CURRENT_GAIN), float(P.SUBJECT_CURRENT_GAIN))) * \
          (1 + rng.uniform(-float(P.SUBJECT_VOLTAGE_GAIN), float(P.SUBJECT_VOLTAGE_GAIN)))
    g_m = (1 + rng.uniform(-float(P.REFERENCE_CURRENT_GAIN), float(P.REFERENCE_CURRENT_GAIN))) * \
          (1 + rng.uniform(-float(P.REFERENCE_VOLTAGE_GAIN), float(P.REFERENCE_VOLTAGE_GAIN)))
    period, batch = P.SUBJECT_PERIOD_S, P.SUBJECT_BATCH
    phase = rng.uniform(P.CONTAINMENT_MARGIN_S + 1, 60 - P.CONTAINMENT_MARGIN_S - 1)
    minutes = (P.R5_PAIRS + max(P.R5_RANK_LAGS) + 5 * batch) * period // 60 + 10       # every causal lag, plus later frames
    window_mean = {}
    for m in range(minutes + 1):                                                    # window m covers (60(m-1), 60m]
        window_mean[m] = level_w * (1 + rng.uniform(-float(P.WINDOW_MEAN_RELATIVE), float(P.WINDOW_MEAN_RELATIVE))) + \
                         rng.uniform(-float(P.WINDOW_MEAN_ABSOLUTE_W), float(P.WINDOW_MEAN_ABSOLUTE_W))
    samples = []
    t, j = phase + 600, 0
    while t < 60 * minutes - 120:
        w = int(t // 60) + 1
        instant = window_mean[w] * (1 + rng.uniform(-float(P.LOAD_CONSTANCY), float(P.LOAD_CONSTANCY))) + \
                  rng.uniform(-float(P.LOAD_CONSTANCY_ABSOLUTE_W), float(P.LOAD_CONSTANCY_ABSOLUTE_W))
        count = F(round(F(g_s * instant) / quantum))
        samples.append({"t": t, "w": w, "count": count, "batch": j // batch})
        t += period
        j += 1
    sent = {}
    for s in samples:                                                               # a frame is sent with its last sample
        sent[s["batch"]] = max(sent.get(s["batch"], 0), s["t"])
    delay = {b: rng.uniform(*subject_delay) for b in sent}
    for s in samples:
        s["received"] = sent[s["batch"]] + delay[s["batch"]]
    meter = {}
    for m in range(1, minutes + 1):
        meter[m] = {"value": F(round(g_m * window_mean[m])), "received": 60 * m + rng.uniform(*meter_delay)}
    if echo is not None:                                                            # replace the meter's values with an echo
        kind, lag = echo.split(":")
        for m, r in meter.items():
            known = _known(samples, 60 * m)                                       # emitted at the window's end
            if kind == "aligned":
                own = [s for s in samples if s["w"] == m]
                source = own[0] if own else (known[0] if known else None)
            else:
                source = known[int(lag)] if len(known) > int(lag) else None
            if source is not None:
                r["value"] = F(round(source["count"] * quantum + (rng.choice((-1, 1)) if kind == "dither" else 0)))
    return {"samples": samples, "meter": meter}


def _known(samples: list[dict], at: float) -> list[dict]:
    """The subject samples received at or before ``at``, most recent first (by receipt, then instant)."""
    return sorted((s for s in samples if s["received"] <= at), key=lambda s: (s["received"], s["t"]), reverse=True)


def rank_candidates(samples: list[dict], window_end: float, received: float, lag: int) -> list[F]:
    """R-5's rank hypothesis (I-9): every count that was the lag-th most recent received sample at some instant from the
    window's end (less o_m) to the reading's receipt.  The known set changes only when a frame arrives."""
    instants = [window_end - P.REFERENCE_CLOCK_OFFSET_S] + sorted({s["received"] for s in samples
                                                                   if window_end - P.REFERENCE_CLOCK_OFFSET_S < s["received"] <= received})
    out = []
    for at in instants:
        known = _known(samples, at)
        if len(known) > lag and known[lag]["count"] not in out:
            out.append(known[lag]["count"])
    return out


def assess(inst: dict, rng: random.Random) -> dict:
    """One assessment: the subject is drawn uniformly from one batch of positions, two whole frames before the end of the
    series (so every frame it needs has arrived, and its position in its frame is uniform)."""
    samples, meter = inst["samples"], inst["meter"]
    batch = P.SUBJECT_BATCH
    subject = rng.randrange(len(samples) - 3 * batch, len(samples) - 2 * batch)
    pairs = [s for s in samples[:subject + 1] if s["w"] in meter][-P.R5_PAIRS:]
    if len(pairs) < P.R5_PAIRS:
        return {"evaluated": False}
    rows = []
    for s in pairs:
        r = meter[s["w"]]
        by = {"aligned": [s["count"]]}
        for lag in P.R5_RANK_LAGS:
            found = rank_candidates(samples, 60 * s["w"], r["received"], lag)
            if found:
                by[f"rank{lag}"] = found
        rows.append((r["value"], by))
    values = [v for v, _ in rows]
    last = pairs[-1]["w"]                                                           # the subject's window
    run = frozen_run([meter[m]["value"] if m in meter else None for m in range(last - P.FROZEN_RUN, last + 1)])
    return {"evaluated": True, "decisive": decisive(values, distinct=P.R5_DISTINCT),
            "derived": values_derived(rows, required=P.R5_REQUIRED, rho=P.R5_ROUNDING_W) is not None,
            "frozen": run >= P.FROZEN_RUN}


def cell(rng: random.Random, level: float, quantum: F, echo: str | None = None, **delays) -> dict:
    n = decisive_n = derived = frozen = refused = 0
    for _ in range(TRIALS):
        a = assess(installation(rng, level, quantum, echo=echo, **delays), rng)
        if not a["evaluated"]:
            continue
        n += 1
        frozen += a["frozen"]
        refused += a["frozen"] or not a["decisive"] or a["derived"]
        if a["decisive"]:
            decisive_n += 1
            derived += a["derived"]
    return {"n": n, "not_decisive": (n - decisive_n) / n, "derived": derived / max(decisive_n, 1), "frozen": frozen / n,
            "refused": refused / n}


def main() -> None:
    rng = random.Random(SEED)
    print(f"seed {SEED}, {TRIALS} installations per cell, one assessment each; n = {P.R5_PAIRS}, k = {P.R5_REQUIRED}")
    print("| Readings | Load | Quantum | Not decisive | values_derived (decisive) | Frozen | Refused by any |")
    print("|---|---|---|---|---|---|---|")
    for level in (40.0, 1000.0, 1850.0, 3000.0):
        for quantum in (F(25), F(1)):
            c = cell(rng, level, quantum)
            print(f"| genuine | {level:.0f} W | {quantum} W | {c['not_decisive']:.4f} | {c['derived']:.5f} | {c['frozen']:.5f} | {c['refused']:.5f} |")
    live = (1, P.REFERENCE_DELIVERY_S)                       # an echo's reading may arrive as late as liveness allows
    for echo in ("aligned:0", "rank:0", "rank:1", "rank:4", "rank:9", "dither:0"):
        for quantum in (F(25), F(1)):
            c = cell(rng, 1850.0, quantum, echo, meter_delay=live)
            print(f"| echo {echo} | 1850 W | {quantum} W | {c['not_decisive']:.4f} | {c['derived']:.5f} | {c['frozen']:.5f} | "
                  f"{c['refused']:.5f} |")
    slow = (1, P.SUBJECT_DELIVERY_BOUND_S)                   # CW-3 frames delivered anywhere within the vendor bound
    for echo in ("rank:0", "rank:4"):
        for quantum in (F(25), F(1)):
            c = cell(rng, 1850.0, quantum, echo, meter_delay=live, subject_delay=slow)
            print(f"| echo {echo}, CW-3 delivery up to 120 s | 1850 W | {quantum} W | {c['not_decisive']:.4f} | {c['derived']:.5f} | "
                  f"{c['frozen']:.5f} | {c['refused']:.5f} |")


if __name__ == "__main__":
    main()
