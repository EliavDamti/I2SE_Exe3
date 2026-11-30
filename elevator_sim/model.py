"""Plain value objects shared by the simulator, the allocators and the ESP32 link."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import List, Tuple

PICKUP = "P"
DROP = "D"


class Phase(IntEnum):
    """Car phase as reported to the dispatcher (the numeric values are part of the wire protocol)."""

    IDLE = 0
    MOVING = 1
    DOORS = 2  # opening or transferring passengers; the stop can still be extended
    CLOSING = 3  # doors closing; cannot be interrupted


@dataclass(frozen=True)
class Request:
    req_id: int
    time: float
    src: int
    dst: int


@dataclass(frozen=True)
class Stop:
    floor: int
    kind: str  # PICKUP or DROP
    req_id: int


@dataclass(frozen=True)
class CarSnapshot:
    """Everything the dispatcher needs to know about one car.

    pos   - position in floors (float, 0 = ground floor)
    vel   - velocity in m/s, signed (positive = up)
    phase - see Phase
    rem   - seconds until the doors start closing (DOORS) / until the car may depart (CLOSING)
    load  - passengers currently inside
    stops - ordered future stops (parking trips are not included)
    """

    car_id: int
    pos: float
    vel: float
    phase: Phase
    rem: float
    load: int
    stops: Tuple[Stop, ...] = ()


@dataclass(frozen=True)
class Assignment:
    """Insert a pickup before index `pickup_idx` and the drop before index `drop_idx`
    (index into the ORIGINAL stop list, pickup_idx <= drop_idx)."""

    car_id: int
    pickup_idx: int
    drop_idx: int
    cost: float = 0.0


def insert_stops(stops, request: Request, pickup_idx: int, drop_idx: int) -> List[Stop]:
    """Apply an assignment to a stop list and return the new list."""
    out = list(stops[:pickup_idx])
    out.append(Stop(request.src, PICKUP, request.req_id))
    out.extend(stops[pickup_idx:drop_idx])
    out.append(Stop(request.dst, DROP, request.req_id))
    out.extend(stops[drop_idx:])
    return out
