from __future__ import annotations

from .base import Allocator


class InsertionAllocator(Allocator):
    """Proposed method: minimal marginal increase of total journey time over all cars and insertion positions."""

    name = "insertion"

    def allocate(self, now, request, snapshots):
        return self.planner.best_assignment(snapshots, request)
