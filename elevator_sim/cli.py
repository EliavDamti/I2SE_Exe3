"""Command line interface: `elevator-sim <command>` (or `python -m elevator_sim <command>`)."""

from __future__ import annotations

import argparse
import sys

from .config import ConfigError, SimConfig
from .io import write_requests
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="elevator-sim", description="Smart elevator simulator")
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="generate a time-based request list from the config")
    g.add_argument("--config", "-c", default="config/default.json")
    g.add_argument("--out", "-o", default="requests.csv")
    g.add_argument("--seed", type=int, default=None, help="override traffic.seed")
    g.set_defaults(func=cmd_generate)

    k = sub.add_parser("check-config", help="validate a configuration file")
    k.add_argument("--config", "-c", default="config/default.json")
    k.set_defaults(func=cmd_check)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
