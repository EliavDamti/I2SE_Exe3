"""Writers for simulation results.

allocation.csv  - the request list format (`time,src,dst`) extended with the allocation:
                  time,src,dst,elevator_id,pickup_time,dropoff_time,wait_s,ride_s,journey_s
stops.csv       - one line per car stop: time,elevator_id,floor,pickups,drops,load_after
metrics.json    - KPIs
replay.json     - everything the GUI needs to animate the run
"""

from __future__ import annotations

import csv
import io
import json
import os
from typing import Dict

from .io import _fmt
from .simulator import SimResult


def _num(x, nd=3) -> str:
    return "" if x is None else f"{x:.{nd}f}"


def write_allocation_csv(path: str, result: SimResult) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        _allocation_rows(fh, result)


def allocation_csv_text(result: SimResult) -> str:
    buf = io.StringIO(newline="")
    _allocation_rows(buf, result)
    return buf.getvalue()


def stops_csv_text(result: SimResult) -> str:
    buf = io.StringIO(newline="")
    _stops_rows(buf, result)
    return buf.getvalue()


def _allocation_rows(fh, result: SimResult) -> None:
    w = csv.writer(fh)
    w.writerow(["time", "src", "dst", "elevator_id", "pickup_time", "dropoff_time", "wait_s", "ride_s", "journey_s"])
    for r in result.requests:
        q = r.request
        w.writerow([_fmt(q.time), q.src, q.dst, "" if r.car_id is None else r.car_id,
                    _num(r.pickup_time), _num(r.dropoff_time), _num(r.wait), _num(r.ride), _num(r.journey)])


def write_stops_csv(path: str, result: SimResult) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        _stops_rows(fh, result)


def _stops_rows(fh, result: SimResult) -> None:
    w = csv.writer(fh)
    w.writerow(["time", "elevator_id", "floor", "pickups", "drops", "load_after"])
    for s in sorted(result.stops, key=lambda s: (s.time, s.car_id)):
        w.writerow([_num(s.time), s.car_id, s.floor, " ".join(map(str, s.pickups)), " ".join(map(str, s.drops)), s.load_after])


def replay_dict(result: SimResult) -> Dict:
    cfg = result.config
    return {
        "config": cfg.to_dict(),
        "algorithm": result.algorithm,
        "metrics": result.metrics,
        "requests": [
            {"id": r.request.req_id, "t": r.request.time, "src": r.request.src, "dst": r.request.dst, "car": r.car_id,
             "pickup": r.pickup_time, "drop": r.dropoff_time}
            for r in result.requests
        ],
        "calls": result.calls,
        "stops": [{"t": round(s.time, 3), "car": s.car_id, "floor": s.floor, "pickups": s.pickups, "drops": s.drops}
                  for s in result.stops],
        "frames": result.frames,
        "frame_interval_s": cfg.gui.frame_interval_s,
    }


def write_replay_json(path: str, result: SimResult) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(replay_dict(result), fh, separators=(",", ":"))


def write_all(out_dir: str, result: SimResult, replay: bool = True) -> None:
    os.makedirs(out_dir, exist_ok=True)
    write_allocation_csv(os.path.join(out_dir, "allocation.csv"), result)
    write_stops_csv(os.path.join(out_dir, "stops.csv"), result)
    with open(os.path.join(out_dir, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(result.metrics, fh, indent=2)
    if replay:
        write_replay_json(os.path.join(out_dir, "replay.json"), result)
