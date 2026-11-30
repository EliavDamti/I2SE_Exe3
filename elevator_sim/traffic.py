"""Auto-generator of time-based request lists from the simulation JSON."""

from __future__ import annotations

import random
from typing import List, Optional, Sequence, Tuple

from .config import BuildingCfg, PhaseCfg, SimConfig, TrafficCfg
from .model import Request


class TrafficGenerator:
    """Generates `(time, src, dst)` requests.

    Arrivals of every phase form a Poisson process with the phase's rate. Every arrival is a trip of one of three kinds:
    `up` (lobby -> upper floor), `down` (upper floor -> lobby), `inter` (between two non-lobby floors), chosen according to the
    phase's `mix`. Floors are drawn from the building's floor popularity (uniform or Zipf by distance from the lobby).

    Each phase uses its own RNG stream derived from `traffic.seed`, so editing one phase never changes the others.
    Same config -> same list.
    """

    def __init__(self, traffic: TrafficCfg, building: BuildingCfg, duration_s: Optional[float] = None):
        self.traffic = traffic
        self.building = building
        self.duration_s = duration_s
        self.upper: List[int] = [f for f in range(building.floors) if f != building.lobby_floor]
        self.weights: List[float] = self._popularity()

    @classmethod
    def from_config(cls, cfg: SimConfig) -> "TrafficGenerator":
        return cls(cfg.traffic, cfg.building, cfg.simulation.duration_s)

    def _popularity(self) -> List[float]:
        pop = self.traffic.floor_popularity
        if pop.type == "uniform":
            return [1.0] * len(self.upper)
        lobby = self.building.lobby_floor
        return [1.0 / (abs(f - lobby) ** pop.zipf_exponent) for f in self.upper]

    def generate(self) -> List[Request]:
        raw: List[Tuple[float, int, int]] = []
        res = self.traffic.time_resolution_s
        for idx, phase in enumerate(self.traffic.phases):
            rng = random.Random(f"{self.traffic.seed}:{idx}")
            raw.extend(self._phase(phase, rng, res))
        raw.sort(key=lambda r: r[0])
        return [Request(i, t, s, d) for i, (t, s, d) in enumerate(raw)]

    def _phase(self, phase: PhaseCfg, rng: random.Random, res: float) -> List[Tuple[float, int, int]]:
        out: List[Tuple[float, int, int]] = []
        if phase.rate_per_min <= 0:
            return out
        end = phase.end_s if self.duration_s is None else min(phase.end_s, self.duration_s)
        kinds = [k for k in ("up", "down", "inter") if phase.mix.get(k, 0) > 0]
        weights = [phase.mix[k] for k in kinds]
        rate = phase.rate_per_min / 60.0
        t = phase.start_s
        while True:
            t += rng.expovariate(rate)
            if t >= end:
                break
            kind = rng.choices(kinds, weights)[0]
            src, dst = self._trip(kind, rng)
            out.append((round(round(t / res) * res, 6), src, dst))
        return out

    def _pick(self, rng: random.Random, exclude: Optional[int] = None) -> int:
        if exclude is None:
            return rng.choices(self.upper, self.weights)[0]
        pairs = [(f, w) for f, w in zip(self.upper, self.weights) if f != exclude]
        return rng.choices([p[0] for p in pairs], [p[1] for p in pairs])[0]

    def _trip(self, kind: str, rng: random.Random) -> Tuple[int, int]:
        lobby = self.building.lobby_floor
        if kind == "inter" and len(self.upper) < 2:
            kind = rng.choice(("up", "down"))
        if kind == "up":
            return lobby, self._pick(rng)
        if kind == "down":
            return self._pick(rng), lobby
        src = self._pick(rng)
        return src, self._pick(rng, exclude=src)


def generate_requests(cfg: SimConfig) -> List[Request]:
    return TrafficGenerator.from_config(cfg).generate()
