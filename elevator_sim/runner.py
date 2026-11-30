"""High level helpers used by the CLI, the GUI server and the tests."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from .config import SimConfig
from .io import read_requests
from .model import Request
from .simulator import SimResult, Simulator
from .traffic import generate_requests


def load_requests(cfg: SimConfig, path: Optional[str] = None) -> List[Request]:
    if path:
        return read_requests(path, floors=cfg.building.floors)
    return generate_requests(cfg)


def run_one(cfg: SimConfig, requests: Sequence[Request], algorithm: Optional[str] = None,
            record_frames: bool = True) -> SimResult:
    return Simulator(cfg, algorithm=algorithm, record_frames=record_frames).run(requests)


def compare(cfg: SimConfig, requests: Sequence[Request], algorithms: Sequence[str]) -> Dict[str, SimResult]:
    """Run the same request list through several allocators."""
    return {a: run_one(cfg, requests, a, record_frames=False) for a in algorithms}


def summary_row(name: str, m: Dict) -> Dict:
    return {
        "algorithm": name,
        "served": m["served"],
        "total_journey_s": m["total_journey_s"],
        "avg_journey_s": m["journey_s"]["mean"],
        "p95_journey_s": m["journey_s"]["p95"],
        "max_journey_s": m["journey_s"]["max"],
        "avg_wait_s": m["wait_s"]["mean"],
        "avg_ride_s": m["ride_s"]["mean"],
        "distance_m": m["total_distance_m"],
        "stops": m["total_stops"],
        "makespan_s": m["makespan_s"],
    }


def format_table(rows: List[Dict]) -> str:
    cols = ["algorithm", "served", "avg_journey_s", "p95_journey_s", "max_journey_s", "avg_wait_s", "avg_ride_s", "distance_m", "stops", "makespan_s"]
    widths = {c: max(len(c), *(len(_c(r[c])) for r in rows)) for c in cols}
    line = "  ".join(c.ljust(widths[c]) if c == "algorithm" else c.rjust(widths[c]) for c in cols)
    out = [line, "  ".join("-" * widths[c] for c in cols)]
    for r in rows:
        out.append("  ".join(_c(r[c]).ljust(widths[c]) if c == "algorithm" else _c(r[c]).rjust(widths[c]) for c in cols))
    return "\n".join(out)


def _c(v) -> str:
    return f"{v:.1f}" if isinstance(v, float) else str(v)
