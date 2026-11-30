"""Simulation configuration: typed view of the JSON parameter file."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field, fields, asdict, is_dataclass
from typing import Any, Dict, List, Optional, get_type_hints


class ConfigError(ValueError):
    """Raised when the configuration is invalid; the message names the offending key path."""


@dataclass
class MetaCfg:
    name: str = "default"
    description: str = ""


@dataclass
class BuildingCfg:
    floors: int = 20
    floor_height_m: float = 3.0
    lobby_floor: int = 0


@dataclass
class ElevatorCfg:
    count: int = 4
    capacity: int = 8
    max_speed_mps: float = 2.5
    acceleration_mps2: float = 1.0
    door_open_s: float = 2.0
    door_close_s: float = 2.0
    passenger_transfer_s: float = 1.0
    start_floors: Optional[List[int]] = None


@dataclass
class SimulationCfg:
    duration_s: float = 1800.0
    time_step_s: float = 0.1
    drain: bool = True
    max_drain_s: float = 3600.0
    seed: int = 1


@dataclass
class PhaseCfg:
    name: str = "phase"
    start_s: float = 0.0
    end_s: float = 1800.0
    rate_per_min: float = 10.0
    mix: Dict[str, float] = field(default_factory=lambda: {"up": 0.34, "down": 0.33, "inter": 0.33})


@dataclass
class PopularityCfg:
    type: str = "uniform"
    zipf_exponent: float = 1.0


@dataclass
class TrafficCfg:
    seed: int = 42
    time_resolution_s: float = 0.1
    floor_popularity: PopularityCfg = field(default_factory=PopularityCfg)
    phases: List[PhaseCfg] = field(default_factory=lambda: [PhaseCfg()])


@dataclass
class WeightsCfg:
    new_passenger: float = 1.0
    existing_passengers: float = 1.0


@dataclass
class ParkingCfg:
    policy: str = "adaptive"
    adaptive_memory_requests: int = 60


@dataclass
class RemoteCfg:
    host: str = "127.0.0.1"
    port: int = 5055
    timeout_s: float = 2.0


@dataclass
class AllocationCfg:
    algorithm: str = "insertion"
    weights: WeightsCfg = field(default_factory=WeightsCfg)
    max_plan_stops: int = 24
    parking: ParkingCfg = field(default_factory=ParkingCfg)
    remote: RemoteCfg = field(default_factory=RemoteCfg)


@dataclass
class GuiCfg:
    frame_interval_s: float = 0.5
    port: int = 48721


ALGORITHMS = ("insertion", "nearest", "round_robin", "random", "least_loaded", "esp32")
PARKING_POLICIES = ("stay", "lobby", "spread", "adaptive")
POPULARITY_TYPES = ("uniform", "zipf")
MIX_KEYS = ("up", "down", "inter")


def _build(cls, data: Any, path: str):
    """Recursively build dataclass `cls` from `data`, rejecting unknown keys."""
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path or 'config'}: expected an object")
    hints = get_type_hints(cls)
    known = {f.name for f in fields(cls)}
    prefix = path + "." if path else ""
    for key in data:
        if key not in known:
            raise ConfigError(f"{prefix}{key}: unknown parameter")
    kwargs = {}
    for name, value in data.items():
        sub = prefix + name
        hint = hints[name]
        if isinstance(hint, type) and is_dataclass(hint):
            kwargs[name] = _build(hint, value, sub)
        elif name == "phases":
            if not isinstance(value, list) or not value:
                raise ConfigError(f"{sub}: expected a non-empty list")
            kwargs[name] = [_build(PhaseCfg, p, f"{sub}[{i}]") for i, p in enumerate(value)]
        else:
            kwargs[name] = value
    return cls(**kwargs)


@dataclass
class SimConfig:
    meta: MetaCfg = field(default_factory=MetaCfg)
    building: BuildingCfg = field(default_factory=BuildingCfg)
    elevators: ElevatorCfg = field(default_factory=ElevatorCfg)
    simulation: SimulationCfg = field(default_factory=SimulationCfg)
    traffic: TrafficCfg = field(default_factory=TrafficCfg)
    allocation: AllocationCfg = field(default_factory=AllocationCfg)
    gui: GuiCfg = field(default_factory=GuiCfg)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SimConfig":
        cfg = _build(cls, copy.deepcopy(data), "")
        cfg.validate()
        return cfg

    @classmethod
    def load(cls, path: str) -> "SimConfig":
        with open(path, "r", encoding="utf-8") as fh:
            try:
                data = json.load(fh)
            except json.JSONDecodeError as exc:
                raise ConfigError(f"{path}: invalid JSON ({exc})") from exc
        return cls.from_dict(data)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
            fh.write("\n")

    def with_overrides(self, **sections: Dict[str, Any]) -> "SimConfig":
        """Return a validated copy with the given section dicts merged in (shallow per section)."""
        data = self.to_dict()
        for section, values in sections.items():
            if isinstance(values, dict) and isinstance(data.get(section), dict):
                _merge(data[section], values)
            else:
                data[section] = values
        return SimConfig.from_dict(data)

    def validate(self) -> None:
        b, e, s, t, a = self.building, self.elevators, self.simulation, self.traffic, self.allocation
        _require_types(self)
        _in_range(b.floors, 2, MAX_FLOORS, "building.floors", int)
        _in_range(b.floor_height_m, 0.5, 20, "building.floor_height_m")
        _require(0 <= b.lobby_floor < b.floors, "building.lobby_floor", "must be a valid floor")
        _in_range(e.count, 1, MAX_CARS, "elevators.count", int)
        _in_range(e.capacity, 1, MAX_CAPACITY, "elevators.capacity", int)
        _in_range(e.max_speed_mps, 0.1, 20, "elevators.max_speed_mps")
        _in_range(e.acceleration_mps2, 0.1, 10, "elevators.acceleration_mps2")
        _in_range(e.door_open_s, 0, 60, "elevators.door_open_s")
        _in_range(e.door_close_s, 0, 60, "elevators.door_close_s")
        _in_range(e.passenger_transfer_s, 0.1, 30, "elevators.passenger_transfer_s")
        if e.start_floors is not None:
            _require(len(e.start_floors) == e.count, "elevators.start_floors", "length must equal elevators.count")
            for i, f in enumerate(e.start_floors):
                _require(type(f) is int and 0 <= f < b.floors, f"elevators.start_floors[{i}]", "must be a valid floor")
        _in_range(s.duration_s, 1, MAX_DURATION_S, "simulation.duration_s")
        _in_range(s.time_step_s, 0.01, 1.0, "simulation.time_step_s")
        _in_range(s.max_drain_s, 0, MAX_DURATION_S, "simulation.max_drain_s")
        _in_range(s.seed, -2**31, 2**31, "simulation.seed", int)
        _in_range(t.seed, -2**31, 2**31, "traffic.seed", int)
        _in_range(t.time_resolution_s, 0.001, 60, "traffic.time_resolution_s")
        _require(t.floor_popularity.type in POPULARITY_TYPES, "traffic.floor_popularity.type", f"one of {POPULARITY_TYPES}")
        _in_range(t.floor_popularity.zipf_exponent, 0, 5, "traffic.floor_popularity.zipf_exponent")
        _require(len(t.phases) <= MAX_PHASES, "traffic.phases", f"at most {MAX_PHASES} phases")
        for i, p in enumerate(t.phases):
            pre = f"traffic.phases[{i}]"
            _in_range(p.start_s, 0, MAX_DURATION_S * 4, pre + ".start_s")
            _in_range(p.end_s, 0, MAX_DURATION_S * 4, pre + ".end_s")
            _require(p.end_s > p.start_s >= 0, pre, "needs 0 <= start_s < end_s")
            _in_range(p.rate_per_min, 0, MAX_RATE_PER_MIN, pre + ".rate_per_min")
            _require(isinstance(p.mix, dict), pre + ".mix", "expected an object")
            for k, v in p.mix.items():
                _require(k in MIX_KEYS, pre + ".mix", f"unknown key '{k}', use {MIX_KEYS}")
                _in_range(v, 0, 1e6, pre + f".mix.{k}")
            _require(sum(p.mix.values()) > 0, pre + ".mix", "weights must have a positive sum")
        _require(a.algorithm in ALGORITHMS, "allocation.algorithm", f"one of {ALGORITHMS}")
        _in_range(a.weights.new_passenger, 0, 1e6, "allocation.weights.new_passenger")
        _in_range(a.weights.existing_passengers, 0, 1e6, "allocation.weights.existing_passengers")
        _in_range(a.max_plan_stops, 2, 64, "allocation.max_plan_stops", int)
        _require(a.parking.policy in PARKING_POLICIES, "allocation.parking.policy", f"one of {PARKING_POLICIES}")
        _in_range(a.parking.adaptive_memory_requests, 1, 100000, "allocation.parking.adaptive_memory_requests", int)
        _require(isinstance(a.remote.host, str) and 0 < len(a.remote.host) <= 253, "allocation.remote.host", "must be a host name")
        _in_range(a.remote.port, 1, 65535, "allocation.remote.port", int)
        _in_range(a.remote.timeout_s, 0.05, 30, "allocation.remote.timeout_s")
        _in_range(self.gui.frame_interval_s, 0.01, 60, "gui.frame_interval_s")
        _in_range(self.gui.port, 0, 65535, "gui.port", int)
        _require(self.gui.frame_interval_s >= s.time_step_s, "gui.frame_interval_s", "must be >= simulation.time_step_s")

    def expected_requests(self) -> float:
        """Expected number of generated requests (used to bound the work a configuration can ask for)."""
        d = self.simulation.duration_s
        return sum(p.rate_per_min * max(0.0, min(p.end_s, d) - p.start_s) / 60.0 for p in self.traffic.phases)


MAX_FLOORS = 200
MAX_CARS = 32
MAX_CAPACITY = 64
MAX_PHASES = 50
MAX_RATE_PER_MIN = 600.0
MAX_DURATION_S = 24 * 3600.0


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def _in_range(v: Any, lo: float, hi: float, path: str, kind=None) -> None:
    if kind is int:
        ok = isinstance(v, int) and not isinstance(v, bool)
    else:
        ok = _is_number(v)
    if not ok:
        raise ConfigError(f"{path}: must be {'an integer' if kind is int else 'a number'}")
    if not (lo <= v <= hi):
        raise ConfigError(f"{path}: must be in [{lo:g}, {hi:g}]")


def _require_types(cfg: "SimConfig") -> None:
    for sec in ("meta", "building", "elevators", "simulation", "traffic", "allocation", "gui"):
        _require(is_dataclass(getattr(cfg, sec)), sec, "expected an object")
    _require(isinstance(cfg.meta.name, str) and len(cfg.meta.name) <= 200, "meta.name", "must be a string of at most 200 characters")
    _require(isinstance(cfg.meta.description, str) and len(cfg.meta.description) <= 2000, "meta.description", "must be a string of at most 2000 characters")
    _require(isinstance(cfg.simulation.drain, bool), "simulation.drain", "must be true or false")
    if cfg.elevators.start_floors is not None:
        _require(isinstance(cfg.elevators.start_floors, list), "elevators.start_floors", "must be a list")


def _require(cond: bool, path: str, msg: str) -> None:
    if not cond:
        raise ConfigError(f"{path}: {msg}")


def _merge(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v
