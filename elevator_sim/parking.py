"""Where do idle cars wait? Policies from trivial to traffic-adaptive."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional, Sequence

from .config import SimConfig
from .model import Request


class ParkingPolicy(ABC):
    name = "base"

    def observe(self, request: Request) -> None:
        """Called for every new request (learning policies use it)."""

    @abstractmethod
    def choose_floor(self, car, cars: Sequence) -> Optional[int]:
        """Floor where the (idle) car should wait, or None to stay."""


class StayPolicy(ParkingPolicy):
    name = "stay"

    def choose_floor(self, car, cars):
        return None


class LobbyPolicy(ParkingPolicy):
    name = "lobby"

    def __init__(self, cfg: SimConfig):
        self.lobby = cfg.building.lobby_floor

    def choose_floor(self, car, cars):
        return self.lobby


class SpreadPolicy(ParkingPolicy):
    """Each car has a fixed home floor, evenly spread over the building (car 0 at the lobby)."""

    name = "spread"

    def __init__(self, cfg: SimConfig):
        n, m, lobby = cfg.building.floors, cfg.elevators.count, cfg.building.lobby_floor
        span = n - 1 - lobby
        self.homes = [min(n - 1, lobby + int(round(k * span / m))) for k in range(m)]

    def choose_floor(self, car, cars):
        return self.homes[car.car_id]


class AdaptivePolicy(ParkingPolicy):
    """Learns where calls originate and parks the car where the expected time-to-first-service is smallest.

    Demand model: an exponentially forgetting histogram `w[f]` of call origins.
    For a candidate floor `f` for this car (the other cars stay at their final floors) the expected delay of the
    next call is  sum_g w[g] * ( T(d_g) + tau / m_g )  where `d_g` is the distance from floor `g` to the nearest car,
    `T` the travel time and `m_g` the number of cars parked at that nearest floor (calls arriving together
    queue at a single car, so several cars at a hot floor are worth more than one).
    Up-peak -> cars gather in the lobby; uniformly spread demand -> cars spread out.
    """

    name = "adaptive"

    def __init__(self, cfg: SimConfig):
        from .kinematics import Kinematics

        e = cfg.elevators
        self.n = cfg.building.floors
        self.lobby = cfg.building.lobby_floor
        self.decay = 1.0 - 1.0 / cfg.allocation.parking.adaptive_memory_requests
        self.w: List[float] = [0.0] * self.n
        self.w[self.lobby] = 1.0  # prior: before any data, wait in the lobby
        kin = Kinematics(cfg.building.floor_height_m, e.max_speed_mps, e.acceleration_mps2)
        self.tt = [kin.travel_time(d) for d in range(self.n)]
        self.tau = 2.0 * (e.door_open_s + e.passenger_transfer_s)

    def observe(self, request: Request) -> None:
        self.w = [x * self.decay for x in self.w]
        self.w[request.src] += 1.0

    def choose_floor(self, car, cars):
        others = [c.final_floor() for c in cars if c is not car]
        best_f, best_key = car.floor, None
        for f in range(self.n):
            fleet = others + [f]
            cost = 0.0
            for g in range(self.n):
                if self.w[g] <= 1e-12:
                    continue
                nearest = min(fleet, key=lambda c: (abs(g - c), c))
                m = fleet.count(nearest)
                cost += self.w[g] * (self.tt[abs(g - nearest)] + self.tau / m)
            key = (round(cost, 9), abs(f - car.floor), f)
            if best_key is None or key < best_key:
                best_f, best_key = f, key
        return best_f


def make_parking(cfg: SimConfig) -> ParkingPolicy:
    p = cfg.allocation.parking.policy
    if p == "stay":
        return StayPolicy()
    if p == "lobby":
        return LobbyPolicy(cfg)
    if p == "spread":
        return SpreadPolicy(cfg)
    return AdaptivePolicy(cfg)
