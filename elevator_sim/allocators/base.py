from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional, Sequence

from ..model import Assignment, CarSnapshot, Request
from ..planner import Planner


class Allocator(ABC):
    """Decides which car serves a request and where its stops go in that car's plan."""

    name = "base"

    def __init__(self, planner: Planner):
        self.planner = planner

    @abstractmethod
    def allocate(self, now: float, request: Request, snapshots: Sequence[CarSnapshot]) -> Optional[Assignment]:
        """Return an Assignment, or None if no car can take the request right now."""

    def close(self) -> None:
        """Release resources (network connections)."""


class RankedAllocator(Allocator):
    """Baseline template: a rule ranks the cars; the first car with a feasible insertion gets the request and
    the stops are inserted optimally *inside* that car. Only the car selection differs between baselines."""

    @abstractmethod
    def rank(self, now: float, request: Request, snapshots: Sequence[CarSnapshot]) -> List[CarSnapshot]:
        ...

    def allocate(self, now, request, snapshots):
        for car in self.rank(now, request, snapshots):
            a = self.planner.best_insertion(car, request)
            if a is not None:
                self._chosen(car)
                return a
        return None

    def _chosen(self, car: CarSnapshot) -> None:
        pass
