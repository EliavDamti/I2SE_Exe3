from __future__ import annotations

import random
from typing import List, Sequence

from ..model import CarSnapshot, Request
from .base import RankedAllocator


class NearestCarAllocator(RankedAllocator):
    """Classic rule: the car closest to the calling floor (ties: lowest id)."""

    name = "nearest"

    def rank(self, now, request: Request, snapshots: Sequence[CarSnapshot]) -> List[CarSnapshot]:
        return sorted(snapshots, key=lambda c: (abs(c.pos - request.src), c.car_id))


class RoundRobinAllocator(RankedAllocator):
    name = "round_robin"

    def __init__(self, planner):
        super().__init__(planner)
        self._last = -1

    def rank(self, now, request, snapshots):
        ordered = sorted(snapshots, key=lambda c: c.car_id)
        start = next((i for i, c in enumerate(ordered) if c.car_id > self._last), 0)
        return ordered[start:] + ordered[:start]

    def _chosen(self, car):
        self._last = car.car_id


class RandomAllocator(RankedAllocator):
    name = "random"

    def __init__(self, planner, seed: int = 1):
        super().__init__(planner)
        self._rng = random.Random(seed)

    def rank(self, now, request, snapshots):
        cars = sorted(snapshots, key=lambda c: c.car_id)
        self._rng.shuffle(cars)
        return cars


class LeastLoadedAllocator(RankedAllocator):
    """Car with the fewest planned stops (then fewest passengers, then nearest)."""

    name = "least_loaded"

    def rank(self, now, request, snapshots):
        return sorted(snapshots, key=lambda c: (len(c.stops), c.load, abs(c.pos - request.src), c.car_id))
