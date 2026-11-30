"""Command line interface: `elevator-sim <command>` (or `python -m elevator_sim <command>`)."""

from __future__ import annotations

import argparse
import sys

from .config import ConfigError, SimConfig
from .allocators import make_allocator  # noqa: F401  (validates imports)
from .config import ALGORITHMS
from .io import write_requests
from .protocol import ProtocolError
from .outputs import write_all
from .runner import compare, format_table, load_requests, run_one, summary_row
from .traffic import generate_requests


def _load(path: str) -> SimConfig:
    try:
        return SimConfig.load(path)
    except (ConfigError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)


def cmd_generate(args) -> int:
    cfg = _load(args.config)
    if args.seed is not None:
        cfg = cfg.with_overrides(traffic={"seed": args.seed})
    reqs = generate_requests(cfg)
    write_requests(args.out, reqs)
    print(f"wrote {len(reqs)} requests to {args.out}")
    return 0


def cmd_check(args) -> int:
    cfg = _load(args.config)
    print(f"{args.config}: OK ({cfg.meta.name})")
    return 0


def _apply_overrides(cfg: SimConfig, args) -> SimConfig:
    over = {}
    if getattr(args, "algorithm", None):
        over["allocation"] = {"algorithm": args.algorithm}
    if getattr(args, "host", None) or getattr(args, "port", None):
        remote = {}
        if args.host:
            remote["host"] = args.host
        if args.port:
            remote["port"] = args.port
        over.setdefault("allocation", {})["remote"] = remote
    return cfg.with_overrides(**over) if over else cfg


def cmd_run(args) -> int:
    cfg = _apply_overrides(_load(args.config), args)
    reqs = load_requests(cfg, args.requests)
    try:
        result = run_one(cfg, reqs)
    except (OSError, ProtocolError) as exc:
        print(f"error: allocator failed: {exc}", file=sys.stderr)
        return 3
    out = args.out or f"results/{cfg.meta.name}-{result.algorithm}"
    write_all(out, result, replay=not args.no_replay)
    print(format_table([summary_row(result.algorithm, result.metrics)]))
    print(f"\nrequests: {len(reqs)}; outputs in {out}/ (allocation.csv, stops.csv, metrics.json" + ("" if args.no_replay else ", replay.json") + ")")
    return 1 if result.timed_out else 0


def cmd_compare(args) -> int:
    cfg = _load(args.config)
    reqs = load_requests(cfg, args.requests)
    algos = args.algorithms or [a for a in ALGORITHMS if a != "esp32"]
    results = compare(cfg, reqs, algos)
    print(format_table([summary_row(a, r.metrics) for a, r in results.items()]))
    return 0


def cmd_serve(args) -> int:
    from .server import serve

    cfg = _load(args.config)
    serve(cfg, host=args.host, port=args.port or cfg.gui.port, allow_esp32=args.allow_esp32)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="elevator-sim", description="Smart elevator simulator")
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="generate a time-based request list from the config")
    g.add_argument("--config", "-c", default="config/default.json")
    g.add_argument("--out", "-o", default="requests.csv")
    g.add_argument("--seed", type=int, default=None, help="override traffic.seed")
    g.set_defaults(func=cmd_generate)

    r = sub.add_parser("run", help="run one simulation and write allocation.csv / stops.csv / metrics.json / replay.json")
    r.add_argument("--config", "-c", default="config/default.json")
    r.add_argument("--requests", "-r", default=None, help="request list (time,src,dst); default: generate from the config")
    r.add_argument("--algorithm", "-a", choices=ALGORITHMS, default=None)
    r.add_argument("--out", "-o", default=None, help="output directory (default results/<scenario>-<algorithm>)")
    r.add_argument("--no-replay", action="store_true", help="do not write replay.json")
    r.add_argument("--host", default=None, help="ESP32 host (algorithm esp32)")
    r.add_argument("--port", type=int, default=None, help="ESP32 port (algorithm esp32)")
    r.set_defaults(func=cmd_run)

    c = sub.add_parser("compare", help="run several allocators on the same requests and print a table")
    c.add_argument("--config", "-c", default="config/default.json")
    c.add_argument("--requests", "-r", default=None)
    c.add_argument("--algorithms", "-a", nargs="+", choices=ALGORITHMS, default=None)
    c.set_defaults(func=cmd_compare)

    sv = sub.add_parser("serve", help="start the web GUI")
    sv.add_argument("--config", "-c", default="config/default.json")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=None)
    sv.add_argument("--allow-esp32", action="store_true",
                    help="let the GUI use the ESP32 at allocation.remote of the served config (disabled by default)")
    sv.set_defaults(func=cmd_serve)

    k = sub.add_parser("check-config", help="validate a configuration file")
    k.add_argument("--config", "-c", default="config/default.json")
    k.set_defaults(func=cmd_check)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
