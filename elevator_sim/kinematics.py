"""Car kinematics: trapezoidal speed profile and braking logic."""

from __future__ import annotations

import math


class Kinematics:
    """Speed profile with maximum speed `v_max` [m/s] and acceleration/deceleration `accel` [m/s^2]."""

    def __init__(self, floor_height: float, v_max: float, accel: float):
        self.h = float(floor_height)
        self.v_max = float(v_max)
        self.a = float(accel)

    def time_to_stop_at(self, dist: float, v0: float = 0.0) -> float:
        """Minimum time to cover `dist` metres and come to rest there, starting at speed `v0` >= 0
        towards the target. `dist` is clamped to the braking distance (a car cannot stop earlier)."""
        a, vm = self.a, self.v_max
        v0 = min(max(v0, 0.0), vm)
        brake = v0 * v0 / (2.0 * a)
        if dist < brake:
            dist = brake
        if dist <= 0.0:
            return 0.0
        vp = math.sqrt((2.0 * a * dist + v0 * v0) / 2.0)
        if vp <= vm:
            return (vp - v0) / a + vp / a
        d_acc = (vm * vm - v0 * v0) / (2.0 * a)
        d_dec = vm * vm / (2.0 * a)
        cruise = (dist - d_acc - d_dec) / vm
        return (vm - v0) / a + vm / a + cruise

    def travel_time(self, floors: float, v0: float = 0.0) -> float:
        """Time to travel `floors` floors (>= 0) and stop, from speed `v0` towards the target."""
        return self.time_to_stop_at(floors * self.h, v0)

    def braking_distance(self, v: float) -> float:
        return v * v / (2.0 * self.a)

    def first_stoppable_floor(self, pos: float, vel: float, n_floors: int) -> int:
        """First floor at which a car at `pos` (floors) moving with `vel` (m/s) can still stop."""
        if abs(vel) < 1e-9:
            return min(max(int(round(pos)), 0), n_floors - 1)
        brake = self.braking_distance(vel)
        x = pos * self.h
        if vel > 0:
            f = int(math.ceil((x + brake) / self.h - 1e-9))
        else:
            f = int(math.floor((x - brake) / self.h + 1e-9))
        return min(max(f, 0), n_floors - 1)
