"""Text protocol between the simulator (PC) and the dispatcher on the ESP32 (see docs/07-esp32-firmware.md)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence

from .model import Assignment, CarSnapshot, Phase, Request, Stop
from .planner import PlannerParams


class ProtocolError(RuntimeError):
    pass


def _f(x: float) -> str:
    return repr(float(x))


def format_cfg(p: PlannerParams) -> str:
    return (f"CFG floors={p.floors} h={_f(p.floor_height)} vmax={_f(p.v_max)} acc={_f(p.accel)} dopen={_f(p.door_open)} "
            f"dclose={_f(p.door_close)} pax={_f(p.transfer)} cap={p.capacity} wnew={_f(p.w_new)} wold={_f(p.w_existing)} "
            f"maxstops={p.max_plan_stops}")


def format_alloc(request: Request, snapshots: Sequence[CarSnapshot]) -> str:
    parts = [f"ALLOC {request.req_id} {request.src} {request.dst} {len(snapshots)}"]
    for c in snapshots:
        parts.append(f"E {c.car_id} {_f(c.pos)} {_f(c.vel)} {int(c.phase)} {_f(c.rem)} {c.load} {len(c.stops)}")
        parts.extend(f"{s.kind}{s.floor}:{s.req_id}" for s in c.stops)
    return " ".join(parts)


@dataclass
class Reply:
    req_id: int
    assignment: Optional[Assignment]
    micros: Optional[int]


def parse_res(line: str) -> Reply:
    tok = line.split()
    if not tok or tok[0] != "RES":
        raise ProtocolError(f"unexpected reply: {line!r}")
    req_id, car = int(tok[1]), int(tok[2])
    micros = None
    for t in tok[3:]:
        if t.startswith("us="):
            micros = int(t[3:])
    if car < 0:
        return Reply(req_id, None, micros)
    return Reply(req_id, Assignment(car, int(tok[3]), int(tok[4]), float(tok[5])), micros)


def parse_alloc(line: str):
    """Inverse of format_alloc (used by tests and the mock server)."""
    tok = line.split()
    if tok[0] != "ALLOC":
        raise ProtocolError("not an ALLOC line")
    req = Request(int(tok[1]), 0.0, int(tok[2]), int(tok[3]))
    m = int(tok[4])
    i = 5
    cars: List[CarSnapshot] = []
    for _ in range(m):
        assert tok[i] == "E"
        cid, pos, vel, phase, rem, load, n = int(tok[i + 1]), float(tok[i + 2]), float(tok[i + 3]), int(tok[i + 4]), float(tok[i + 5]), int(tok[i + 6]), int(tok[i + 7])
        i += 8
        stops = []
        for _ in range(n):
            s = tok[i]
            fl, rq = s[1:].split(":")
            stops.append(Stop(int(fl), s[0], int(rq)))
            i += 1
        cars.append(CarSnapshot(cid, pos, vel, Phase(phase), rem, load, tuple(stops)))
    return req, cars
