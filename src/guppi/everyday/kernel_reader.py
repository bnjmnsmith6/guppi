"""The core's read-only view of the evidence kernel (design 2.1): the public read API and nothing that writes."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from typing import Any

from guppi.kernel import EvidenceKernel, StateProjection


@dataclass(frozen=True)
class Observed:
    obs_id: int
    source_id: str
    raw_seq: int
    value: Any                       # decoded: str | bool | Fraction | None
    valid: bool
    earliest_us: int | None          # admissible event-time bounds, microseconds since the epoch
    latest_us: int | None
    basis: str                       # 'measured' | 'estimated'


def _decode(text: str) -> Any:
    d = json.loads(text)
    return Fraction(d["v"]) if d["t"] == "n" else d["v"] if d["t"] in ("b", "s") else None


class KernelReader:
    def __init__(self, kernel: EvidenceKernel):
        self._kernel = kernel

    @property
    def last_seq(self) -> int:
        return self._kernel.last_seq

    def project(self, resource_id: str, prop: str, *, now: datetime, upto_seq: int | None = None) -> StateProjection:
        return self._kernel.project(resource_id, prop, now=now, upto_seq=upto_seq)

    def observation(self, obs_id: int) -> Observed:
        o = self._kernel.explain(obs_id).observation
        return Observed(obs_id, o["source_id"], o["raw_seq"], _decode(o["value"]), o["quality"] == "valid",
                        o["observed_earliest_us"], o["observed_latest_us"], o["basis"])
