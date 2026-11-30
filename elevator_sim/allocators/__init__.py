from __future__ import annotations

from ..config import SimConfig
from ..planner import Planner, PlannerParams
from .base import Allocator
from .baselines import LeastLoadedAllocator, NearestCarAllocator, RandomAllocator, RoundRobinAllocator
from .insertion import InsertionAllocator

__all__ = ["Allocator", "make_allocator", "InsertionAllocator", "NearestCarAllocator", "RoundRobinAllocator",
           "RandomAllocator", "LeastLoadedAllocator"]


def make_allocator(cfg: SimConfig, algorithm: str = None) -> Allocator:
    """Factory driven by `allocation.algorithm` (or an explicit override)."""
    algorithm = algorithm or cfg.allocation.algorithm
    planner = Planner(PlannerParams.from_config(cfg))
    if algorithm == "insertion":
        return InsertionAllocator(planner)
    if algorithm == "nearest":
        return NearestCarAllocator(planner)
    if algorithm == "round_robin":
        return RoundRobinAllocator(planner)
    if algorithm == "random":
        return RandomAllocator(planner, cfg.simulation.seed)
    if algorithm == "least_loaded":
        return LeastLoadedAllocator(planner)
    if algorithm == "esp32":
        from .remote import RemoteAllocator

        return RemoteAllocator(cfg)
    raise ValueError(f"unknown allocation algorithm '{algorithm}'")
