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
    """Learns where calls originate and parks the car where the expected distance to the next call is smallest,
    given where the other cars will be."""

    name = "adaptive"

    def __init__(self, cfg: SimConfig):
        self.n = cfg.building.floors
        self.lobby = cfg.building.lobby_floor
        self.decay = 1.0 - 1.0 / cfg.allocation.parking.adaptive_memory_requests
        self.w: List[float] = [0.0] * self.n
        self.w[self.lobby] = 1.0  # prior: before any data, wait in the lobby

    def observe(self, request: Request) -> None:
        self.w = [x * self.decay for x in self.w]
        self.w[request.src] += 1.0

    def choose_floor(self, car, cars):
        others = [c.final_floor() for c in cars if c is not car]
        best_f, best_key = car.floor, None
        for f in range(self.n):
            cost = 0.0
            for g in range(self.n):
                if self.w[g] <= 1e-12:
                    continue
                d = abs(g - f)
                for c in others:
                    d = min(d, abs(g - c))
                cost += self.w[g] * d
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
