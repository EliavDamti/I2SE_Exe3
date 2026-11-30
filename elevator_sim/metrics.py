"""KPIs of a simulation run."""

from __future__ import annotations

import math
from typing import Dict, List, Sequence


def percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _stats(values: List[float]) -> Dict[str, float]:
    if not values:
        return {"mean": 0.0, "median": 0.0, "p95": 0.0, "max": 0.0}
    return {"mean": sum(values) / len(values), "median": percentile(values, 0.5),
            "p95": percentile(values, 0.95), "max": max(values)}


def compute_metrics(building, end_time: float) -> Dict:
    recs = list(building.records.values())
    served = [r for r in recs if r.dropoff_time is not None]
    journeys = [r.journey for r in served]
    waits = [r.wait for r in served]
    rides = [r.ride for r in served]
    cars = []
    for c in building.cars:
        cars.append({
            "car_id": c.car_id,
            "distance_m": round(c.distance_m, 2),
            "stops": c.stops_made,
            "passengers": c.delivered,
            "busy_fraction": round(c.busy_time / end_time, 4) if end_time > 0 else 0.0,
        })
    lat = building.alloc_latency_ms
    return {
        "requests": len(recs),
        "served": len(served),
        "unserved": len(recs) - len(served),
        "total_journey_s": round(sum(journeys), 3),
        "journey_s": {k: round(v, 3) for k, v in _stats(journeys).items()},
        "wait_s": {k: round(v, 3) for k, v in _stats(waits).items()},
        "ride_s": {k: round(v, 3) for k, v in _stats(rides).items()},
        "makespan_s": round(max((r.dropoff_time for r in served), default=0.0), 3),
        "end_time_s": round(end_time, 3),
        "total_distance_m": round(sum(c["distance_m"] for c in cars), 2),
        "total_stops": sum(c["stops"] for c in cars),
        "cars": cars,
        "alloc_latency_ms": {"mean": round(sum(lat) / len(lat), 4) if lat else 0.0,
                             "max": round(max(lat), 4) if lat else 0.0},
    }
