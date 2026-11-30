"""The dispatcher core: plan cost model and marginal-cost insertion.

This module is the Python reference implementation of the allocation method described in
docs/04-allocation-method.md. The C++ implementation in firmware/lib/dispatcher/dispatcher.h
must produce identical results (checked by tests/test_conformance.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .kinematics import Kinematics
from .model import DROP, PICKUP, Assignment, CarSnapshot, Phase, Request, Stop

EPS = 1e-9


@dataclass(frozen=True)
class PlannerParams:
    floors: int = 20
    floor_height: float = 3.0
    v_max: float = 2.5
    accel: float = 1.0
    door_open: float = 2.0
    door_close: float = 2.0
    transfer: float = 1.0
    capacity: int = 8
    w_new: float = 1.0
    w_existing: float = 1.0
    max_plan_stops: int = 24

    @classmethod
    def from_config(cls, cfg) -> "PlannerParams":
        e, b, a = cfg.elevators, cfg.building, cfg.allocation
        return cls(
            floors=b.floors,
            floor_height=b.floor_height_m,
            v_max=e.max_speed_mps,
            accel=e.acceleration_mps2,
            door_open=e.door_open_s,
            door_close=e.door_close_s,
            transfer=e.passenger_transfer_s,
            capacity=e.capacity,
            w_new=a.weights.new_passenger,
            w_existing=a.weights.existing_passengers,
            max_plan_stops=a.max_plan_stops,
        )


@dataclass(frozen=True)
class Evaluation:
    feasible: bool
    total: float  # sum of drop completion times [s from now] over all D stops of the plan
    tracked: float  # drop completion time of the tracked request (0 if none)


# Cursor through a plan: (t, floor, doors_open, load, sum_of_drop_times, moving_start)
_Cursor = Tuple[float, int, bool, int, float, bool]


class Planner:
    def __init__(self, params: PlannerParams):
        self.p = params
        self.kin = Kinematics(params.floor_height, params.v_max, params.accel)
        # travel time between floors starting and ending at rest
        self._tt = [self.kin.travel_time(d) for d in range(params.floors)]

    # ------------------------------------------------------------------ cost model
    def _start(self, car: CarSnapshot):
        """Return (cursor, first_arrival) where first_arrival(floor) is only used for moving cars."""
        if car.phase == Phase.MOVING and abs(car.vel) > 1e-9:
            return (0.0, int(round(car.pos)), False, car.load, 0.0, True)
        floor = int(round(car.pos))
        if car.phase == Phase.DOORS:
            return (car.rem, floor, True, car.load, 0.0, False)
        if car.phase == Phase.CLOSING:
            return (car.rem, floor, False, car.load, 0.0, False)
        return (0.0, floor, False, car.load, 0.0, False)

    def _first_leg(self, car: CarSnapshot, f: int) -> float:
        """Arrival time at floor `f` for a moving car whose first planned stop is `f`."""
        p = self.p
        v = abs(car.vel)
        dirn = 1 if car.vel > 0 else -1
        x = car.pos * p.floor_height
        fs = self.kin.first_stoppable_floor(car.pos, car.vel, p.floors)
        if (f - fs) * dirn >= 0:
            return self.kin.time_to_stop_at(abs(f * p.floor_height - x), v)
        t_fs = self.kin.time_to_stop_at(abs(fs * p.floor_height - x), v)
        return t_fs + self._tt[abs(f - fs)]

    def _step(self, car: CarSnapshot, cur: _Cursor, floor: int, kind: str) -> Optional[_Cursor]:
        p = self.p
        t, cf, open_, load, total, moving = cur
        if kind == PICKUP:
            load += 1
            if load > p.capacity:
                return None
        else:
            load -= 1
        if moving:
            arrive = self._first_leg(car, floor)
            t = arrive + p.door_open + p.transfer
        elif open_ and floor == cf:
            t = t + p.transfer
        else:
            depart = t + (p.door_close if open_ else 0.0)
            t = depart + self._tt[abs(floor - cf)] + p.door_open + p.transfer
        if kind == DROP:
            total += t
        return (t, floor, True, load, total, False)

    def evaluate(self, car: CarSnapshot, stops: Sequence[Stop], track_req: int = -1) -> Evaluation:
        cur = self._start(car)
        tracked = 0.0
        for s in stops:
            cur = self._step(car, cur, s.floor, s.kind)
            if cur is None:
                return Evaluation(False, 0.0, 0.0)
            if s.kind == DROP and s.req_id == track_req:
                tracked = cur[0]
        return Evaluation(True, cur[4], tracked)

    # ------------------------------------------------------------------ insertion
    def best_insertion(self, car: CarSnapshot, req: Request) -> Optional[Assignment]:
        """Best feasible (pickup_idx, drop_idx) for this car, or None.

        cost = w_new * J_new + w_existing * (sum of delays imposed on the passengers already in the plan)
        where J_new is the new passenger's estimated journey time (from now)."""
        p = self.p
        stops = car.stops
        n = len(stops)
        if n + 2 > p.max_plan_stops:
            return None
        base = self.evaluate(car, stops)
        if not base.feasible:
            return None
        base_total = base.total

        best_cost = float("inf")
        best: Optional[Tuple[int, int]] = None
        prefix = self._start(car)
        for i in range(n + 1):
            # prefix = cursor after the first i original stops
            c = self._step(car, prefix, req.src, PICKUP)
            if c is not None:
                for j in range(i, n + 1):
                    # c = cursor after pickup + original stops i..j-1
                    d = self._step(car, c, req.dst, DROP)
                    if d is not None:
                        t_new = d[0]
                        total = d[4]
                        ok = True
                        for k in range(j, n):
                            d = self._step(car, d, stops[k].floor, stops[k].kind)
                            if d is None:
                                ok = False
                                break
                            total = d[4]
                        if ok:
                            existing_delay = total - t_new - base_total
                            cost = p.w_new * t_new + p.w_existing * existing_delay
                            if cost < best_cost - EPS:
                                best_cost = cost
                                best = (i, j)
                    if j < n:
                        c = self._step(car, c, stops[j].floor, stops[j].kind)
                        if c is None:
                            break
            if i < n:
                prefix = self._step(car, prefix, stops[i].floor, stops[i].kind)
                if prefix is None:
                    break
        if best is None:
            return None
        return Assignment(car.car_id, best[0], best[1], best_cost)

    def best_assignment(self, cars: Sequence[CarSnapshot], req: Request) -> Optional[Assignment]:
        best: Optional[Assignment] = None
        for car in cars:
            a = self.best_insertion(car, req)
            if a is not None and (best is None or a.cost < best.cost - EPS):
                best = a
        return best
