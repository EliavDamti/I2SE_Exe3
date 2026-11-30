"""Simulation driver: feeds a time-based request list into a building and records the outcome."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence

from .allocators import make_allocator
from .allocators.base import Allocator
from .building import Building, RequestRecord, StopRecord
from .config import SimConfig
from .elevator import _S
from .metrics import compute_metrics
from .model import Request
from .parking import make_parking

_PHASE_CODE = {_S.IDLE: 0, _S.MOVING: 1, _S.OPENING: 2, _S.TRANSFER: 2, _S.CLOSING: 3}


@dataclass
class SimResult:
    config: SimConfig
    algorithm: str
    requests: List[RequestRecord]
    stops: List[StopRecord]
    calls: List[dict]
    frames: List[dict]
    metrics: Dict
    timed_out: bool = False


class Simulator:
    def __init__(self, cfg: SimConfig, allocator: Optional[Allocator] = None, algorithm: Optional[str] = None,
                 record_frames: bool = True):
        self.cfg = cfg
        self.algorithm = algorithm or cfg.allocation.algorithm
        self.allocator = allocator or make_allocator(cfg, self.algorithm)
        self.record_frames = record_frames

    def run(self, requests: Sequence[Request], progress: Optional[Callable[[float], None]] = None) -> SimResult:
        cfg = self.cfg
        dt = cfg.simulation.time_step_s
        t_limit = cfg.simulation.duration_s + (cfg.simulation.max_drain_s if cfg.simulation.drain else 0.0)
        reqs = sorted((r for r in requests if r.time < t_limit), key=lambda r: (r.time, r.req_id))
        building = Building(cfg, self.allocator, make_parking(cfg))
        frames: List[dict] = []
        frame_dt = cfg.gui.frame_interval_s
        next_frame = 0.0
        idx = 0
        n = 0
        timed_out = False
        while True:
            t = n * dt
            while idx < len(reqs) and reqs[idx].time <= t + 1e-9:
                building.submit(reqs[idx], t)
                idx += 1
            if self.record_frames and t >= next_frame - 1e-9:
                frames.append(self._frame(building, t))
                next_frame += frame_dt
            injecting = idx < len(reqs)
            if not injecting and building.all_delivered() and building.quiescent():
                break
            if t >= t_limit:
                timed_out = not building.all_delivered()
                break
            building.step(dt, t)
            n += 1
            if building.quiescent() and injecting:
                target = reqs[idx].time
                if self.record_frames:
                    target = min(target, next_frame)
                n = max(n, int(math.ceil(target / dt - 1e-9)))
            if progress and n % 500 == 0:
                progress(n * dt)
        end_time = n * dt
        if self.record_frames:
            frames.append(self._frame(building, end_time))
        metrics = compute_metrics(building, end_time)
        metrics["timed_out"] = timed_out
        self.allocator.close()
        return SimResult(cfg, self.algorithm, list(building.records.values()), building.stop_log, building.call_log,
                         frames, metrics, timed_out)

    @staticmethod
    def _frame(b: Building, t: float) -> dict:
        cars = []
        for c in b.cars:
            dests = []
            for s in c.queue:
                dests.append(s.floor)
            for s in c.plan:
                dests.append(s.floor)
            if c.park_floor is not None and not c.plan:
                dests.append(c.park_floor)
            cars.append([round(c.floor_pos, 3), _PHASE_CODE[c.state], len(c.onboard), round(c.door_fraction(), 2), dests[:8]])
        return {"t": round(t, 3), "cars": cars, "wait": b.waiting_counts()}
