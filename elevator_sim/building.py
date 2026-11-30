"""The building: floors with waiting passengers, the cars, and the dispatching glue."""

from __future__ import annotations

import time as _time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional

from .allocators.base import Allocator
from .config import SimConfig
from .elevator import Elevator
from .model import DROP, PICKUP, Request, Stop
from .parking import ParkingPolicy


@dataclass
class RequestRecord:
    request: Request
    car_id: Optional[int] = None
    assigned_at: Optional[float] = None
    pickup_time: Optional[float] = None
    dropoff_time: Optional[float] = None
    est_cost: float = 0.0

    @property
    def wait(self) -> Optional[float]:
        return None if self.pickup_time is None else self.pickup_time - self.request.time

    @property
    def ride(self) -> Optional[float]:
        if self.pickup_time is None or self.dropoff_time is None:
            return None
        return self.dropoff_time - self.pickup_time

    @property
    def journey(self) -> Optional[float]:
        return None if self.dropoff_time is None else self.dropoff_time - self.request.time


@dataclass
class StopRecord:
    time: float
    car_id: int
    floor: int
    pickups: List[int]
    drops: List[int]
    load_after: int = 0


class Building:
    def __init__(self, cfg: SimConfig, allocator: Allocator, parking: ParkingPolicy):
        self.cfg = cfg
        self.allocator = allocator
        self.parking = parking
        starts = cfg.elevators.start_floors or [cfg.building.lobby_floor] * cfg.elevators.count
        self.cars: List[Elevator] = [Elevator(i, cfg, starts[i], listener=self) for i in range(cfg.elevators.count)]
        self.waiting: Dict[int, Deque[int]] = {f: deque() for f in range(cfg.building.floors)}
        self.pending: List[Request] = []
        self.records: Dict[int, RequestRecord] = {}
        self.stop_log: List[StopRecord] = []
        self.call_log: List[dict] = []
        self._open_stop: Dict[int, StopRecord] = {}
        self.alloc_latency_ms: List[float] = []
        self.now = 0.0

    # ------------------------------------------------------------------ passengers
    def submit(self, request: Request, now: float) -> None:
        self.now = now
        self.records[request.req_id] = RequestRecord(request)
        self.waiting[request.src].append(request.req_id)
        self.parking.observe(request)
        if not self._try_assign(request, now):
            self.pending.append(request)

    def _try_assign(self, request: Request, now: float) -> bool:
        snaps = [c.snapshot() for c in self.cars]
        t0 = _time.perf_counter()
        a = self.allocator.allocate(now, request, snaps)
        self.alloc_latency_ms.append((_time.perf_counter() - t0) * 1000.0)
        if a is None:
            return False
        self.cars[a.car_id].apply(a, request)
        rec = self.records[request.req_id]
        rec.car_id, rec.assigned_at, rec.est_cost = a.car_id, now, a.cost
        self.call_log.append({"t": now, "req": request.req_id, "src": request.src, "dst": request.dst, "car": a.car_id})
        return True

    # ------------------------------------------------------------------ car callbacks
    def on_arrival(self, car: Elevator, floor: int, t: float) -> None:
        rec = StopRecord(t, car.car_id, floor, [], [])
        self._open_stop[car.car_id] = rec
        self.stop_log.append(rec)

    def on_transfer(self, car: Elevator, stop: Stop, t: float) -> None:
        rec = self.records[stop.req_id]
        stop_rec = self._open_stop[car.car_id]
        if stop.kind == PICKUP:
            rec.pickup_time = t
            self.waiting[rec.request.src].remove(stop.req_id)
            stop_rec.pickups.append(stop.req_id)
        else:
            rec.dropoff_time = t
            stop_rec.drops.append(stop.req_id)
        stop_rec.load_after = len(car.onboard)

    # ------------------------------------------------------------------ time
    def step(self, dt: float, now: float) -> None:
        self.now = now
        if self.pending:
            self.pending = [r for r in self.pending if not self._try_assign(r, now)]
        for car in self.cars:
            car.step(dt, now)
        for car in self.cars:
            if car.needs_parking and car.is_idle():
                floor = self.parking.choose_floor(car, self.cars)
                car.needs_parking = False
                if floor is not None and floor != car.floor:
                    car.send_to(floor)

    def quiescent(self) -> bool:
        """Nothing is going to change until the next request arrives."""
        return not self.pending and all(c.is_idle() and not c.needs_parking for c in self.cars)

    def all_delivered(self) -> bool:
        return all(r.dropoff_time is not None for r in self.records.values())

    def waiting_counts(self) -> List[int]:
        return [len(self.waiting[f]) for f in range(self.cfg.building.floors)]
