"""A physical car with its local controller (kinematics + door state machine)."""

from __future__ import annotations

import math
from enum import Enum
from typing import List, Optional, Protocol

from .config import SimConfig
from .kinematics import Kinematics
from .model import DROP, PICKUP, Assignment, CarSnapshot, Phase, Request, Stop, insert_stops

EPS = 1e-9


class _S(Enum):
    IDLE = 0
    MOVING = 1
    OPENING = 2
    TRANSFER = 3
    CLOSING = 4


class CarListener(Protocol):
    def on_arrival(self, car: "Elevator", floor: int, t: float) -> None: ...
    def on_transfer(self, car: "Elevator", stop: Stop, t: float) -> None: ...


class Elevator:
    def __init__(self, car_id: int, cfg: SimConfig, start_floor: int = 0, listener: Optional[CarListener] = None):
        e, b = cfg.elevators, cfg.building
        self.car_id = car_id
        self.n_floors = b.floors
        self.h = b.floor_height_m
        self.capacity = e.capacity
        self.door_open = e.door_open_s
        self.door_close = e.door_close_s
        self.transfer = e.passenger_transfer_s
        self.kin = Kinematics(self.h, e.max_speed_mps, e.acceleration_mps2)
        self.listener = listener

        self.x = start_floor * self.h  # position [m]
        self.v = 0.0  # velocity [m/s], + is up
        self.state = _S.IDLE
        self.timer = 0.0
        self.plan: List[Stop] = []
        self.park_floor: Optional[int] = None
        self.onboard: List[int] = []
        self.queue: List[Stop] = []  # transfers of the current stop still to perform
        self._traj: Optional[_Traj] = None
        self.needs_parking = True  # set whenever the car becomes idle with nothing to do

        self.distance_m = 0.0
        self.stops_made = 0
        self.busy_time = 0.0
        self.delivered = 0

    # ------------------------------------------------------------------ queries
    @property
    def floor_pos(self) -> float:
        return self.x / self.h

    @property
    def floor(self) -> int:
        return int(round(self.floor_pos))

    def is_idle(self) -> bool:
        return self.state == _S.IDLE and not self.plan and self.park_floor is None

    def final_floor(self) -> int:
        """Floor where the car will be once everything planned is done."""
        if self.plan:
            return self.plan[-1].floor
        if self.park_floor is not None:
            return self.park_floor
        return self.floor

    def door_fraction(self) -> float:
        if self.state == _S.OPENING:
            return 1.0 - self.timer / self.door_open if self.door_open > 0 else 1.0
        if self.state == _S.TRANSFER:
            return 1.0
        if self.state == _S.CLOSING:
            return self.timer / self.door_close if self.door_close > 0 else 0.0
        return 0.0

    def snapshot(self) -> CarSnapshot:
        """What a real car controller would report to the group controller."""
        if self.state == _S.MOVING:
            phase, rem = Phase.MOVING, 0.0
        elif self.state == _S.OPENING:
            phase, rem = Phase.DOORS, self.timer + len(self.queue) * self.transfer
        elif self.state == _S.TRANSFER:
            phase, rem = Phase.DOORS, self.timer + max(len(self.queue) - 1, 0) * self.transfer
        elif self.state == _S.CLOSING:
            phase, rem = Phase.CLOSING, self.timer
        else:
            phase, rem = Phase.IDLE, 0.0
        # load = passengers inside once the transfers of the current stop are completed
        load = len(self.onboard) + sum(1 if q.kind == PICKUP else -1 for q in self.queue)
        return CarSnapshot(self.car_id, round(self.floor_pos, 6), round(self.v, 6), phase, round(rem, 6),
                           load, tuple(self.plan))

    # ------------------------------------------------------------------ commands
    def apply(self, assignment: Assignment, request: Request) -> None:
        self.plan = insert_stops(self.plan, request, assignment.pickup_idx, assignment.drop_idx)
        self.park_floor = None

    def send_to(self, floor: int) -> None:
        if not self.plan and 0 <= floor < self.n_floors:
            self.park_floor = floor if (self.state != _S.IDLE or floor != self.floor) else None
        self.needs_parking = False

    # ------------------------------------------------------------------ simulation
    def step(self, dt: float, now: float) -> None:
        left = dt
        t = now
        guard = 0
        while left > EPS and guard < 50:
            guard += 1
            used = self._advance(left, t)
            left -= used
            t += used
        if self.state != _S.IDLE:
            self.busy_time += dt

    def _advance(self, left: float, t: float) -> float:
        s = self.state
        if s == _S.IDLE:
            if self.plan:
                if abs(self.x - self.plan[0].floor * self.h) < 1e-6:
                    self._begin_stop(t)
                else:
                    self.state = _S.MOVING
                return 0.0
            if self.park_floor is not None and abs(self.x - self.park_floor * self.h) > 1e-6:
                self.state = _S.MOVING
                return 0.0
            self.park_floor = None
            return left
        if s == _S.MOVING:
            return self._drive(left, t)
        if s == _S.OPENING:
            c = min(self.timer, left)
            self.timer -= c
            if self.timer <= EPS:
                self.state = _S.TRANSFER
                self.timer = self.transfer
                if not self.queue:
                    self._finish_transfers()
            return c
        if s == _S.TRANSFER:
            c = min(self.timer, left)
            self.timer -= c
            if self.timer <= EPS:
                stop = self.queue.pop(0)
                self._do_transfer(stop, t + c)
                if self.queue:
                    self.timer = self.transfer
                else:
                    self._finish_transfers()
            return c
        if s == _S.CLOSING:
            c = min(self.timer, left)
            self.timer -= c
            if self.timer <= EPS:
                self.state = _S.IDLE
                self.needs_parking = not self.plan
            return c
        return left

    def _begin_stop(self, t: float) -> None:
        floor = self.plan[0].floor
        self.queue = []
        self._absorb_head(floor)
        self.stops_made += 1
        self.state = _S.OPENING
        self.timer = self.door_open
        if self.listener:
            self.listener.on_arrival(self, floor, t)
        if self.timer <= EPS:
            self.state = _S.TRANSFER
            self.timer = self.transfer

    def _absorb_head(self, floor: int) -> None:
        while self.plan and self.plan[0].floor == floor:
            self.queue.append(self.plan.pop(0))

    def _finish_transfers(self) -> None:
        floor = self.floor
        self._absorb_head(floor)
        if self.queue:
            self.timer = self.transfer
        else:
            self.state = _S.CLOSING
            self.timer = self.door_close
            if self.door_close <= EPS:
                self.state = _S.IDLE
                self.needs_parking = not self.plan

    def _do_transfer(self, stop: Stop, t: float) -> None:
        if stop.kind == PICKUP:
            if len(self.onboard) >= self.capacity:
                raise RuntimeError(f"car {self.car_id}: capacity exceeded at pickup of {stop.req_id}")
            self.onboard.append(stop.req_id)
        else:
            self.onboard.remove(stop.req_id)
            self.delivered += 1
        if self.listener:
            self.listener.on_transfer(self, stop, t)

    # ------------------------------------------------------------------ motion controller
    def _desired_target(self) -> int:
        """Floor the car is heading for: head of the plan, else parking floor; if that floor can no longer be
        reached (target behind, or inside the braking distance) the first floor where the car can stop."""
        if self.plan:
            target = self.plan[0].floor
        elif self.park_floor is not None:
            target = self.park_floor
        else:
            return self.kin.first_stoppable_floor(self.floor_pos, self.v, self.n_floors)
        if abs(self.v) > 1e-9:
            sgn = 1.0 if self.v > 0 else -1.0
            rem = target * self.h - self.x
            if rem * sgn < self.kin.braking_distance(self.v) - 1e-6:
                return self.kin.first_stoppable_floor(self.floor_pos, self.v, self.n_floors)
        return target

    def _build_traj(self, target: int) -> "_Traj":
        k = self.kin
        tx = target * self.h
        rem = tx - self.x
        if abs(self.v) > 1e-9:
            sgn, v0 = (1.0, self.v) if self.v > 0 else (-1.0, -self.v)
        else:
            sgn, v0 = (1.0 if rem >= 0 else -1.0), 0.0
        dist = max(abs(rem), v0 * v0 / (2.0 * k.a))
        a, vm = k.a, k.v_max
        vp = math.sqrt((2.0 * a * dist + v0 * v0) / 2.0)
        if vp <= vm:
            t_acc, t_cruise, t_dec = (vp - v0) / a, 0.0, vp / a
        else:
            vp = vm
            d_acc = (vm * vm - v0 * v0) / (2.0 * a)
            d_dec = vm * vm / (2.0 * a)
            t_acc, t_cruise, t_dec = (vm - v0) / a, (dist - d_acc - d_dec) / vm, vm / a
        return _Traj(target, self.x, sgn, v0, vp, a, t_acc, t_cruise, t_dec)

    def _drive(self, left: float, t: float) -> float:
        target = self._desired_target()
        traj = self._traj
        if traj is None or traj.target != target:
            traj = self._traj = self._build_traj(target)
        tau = traj.tau + left
        if tau >= traj.total - 1e-12:
            used = max(traj.total - traj.tau, 0.0)
            tx = target * self.h
            self.distance_m += abs(tx - self.x)
            self.x, self.v = tx, 0.0
            self._traj = None
            self._arrived(t + used)
            return used
        x, v = traj.at(tau)
        traj.tau = tau
        self.distance_m += abs(x - self.x)
        self.x, self.v = x, v
        return left

    def _arrived(self, t: float) -> None:
        floor = self.floor
        if self.plan and self.plan[0].floor == floor:
            self._begin_stop(t)
        elif self.plan:
            return  # passing stop of a reversal: keep going, the next step plans towards the real target
        else:
            self.state = _S.IDLE
            if self.park_floor == floor:
                self.park_floor = None
            self.needs_parking = False


class _Traj:
    """Closed-form trapezoidal (or triangular) trajectory towards a stop, started from (x, v)."""

    __slots__ = ("target", "x0", "sgn", "v0", "vp", "a", "t_acc", "t_cruise", "t_dec", "total", "s_acc", "s_cruise", "tau")

    def __init__(self, target, x0, sgn, v0, vp, a, t_acc, t_cruise, t_dec):
        self.target, self.x0, self.sgn, self.v0, self.vp, self.a = target, x0, sgn, v0, vp, a
        self.t_acc, self.t_cruise, self.t_dec = t_acc, t_cruise, t_dec
        self.total = t_acc + t_cruise + t_dec
        self.s_acc = v0 * t_acc + 0.5 * a * t_acc * t_acc
        self.s_cruise = vp * t_cruise
        self.tau = 0.0

    def at(self, tau: float):
        a = self.a
        if tau < self.t_acc:
            s, v = self.v0 * tau + 0.5 * a * tau * tau, self.v0 + a * tau
        elif tau < self.t_acc + self.t_cruise:
            s, v = self.s_acc + self.vp * (tau - self.t_acc), self.vp
        else:
            u = tau - self.t_acc - self.t_cruise
            s, v = self.s_acc + self.s_cruise + self.vp * u - 0.5 * a * u * u, self.vp - a * u
        return self.x0 + self.sgn * s, self.sgn * max(v, 0.0)
