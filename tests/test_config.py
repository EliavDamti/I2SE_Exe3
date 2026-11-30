import glob
import json

import pytest

from elevator_sim.config import ConfigError, SimConfig


@pytest.mark.parametrize("path", sorted(glob.glob("config/*.json")))
def test_shipped_configs_are_valid(path):
    cfg = SimConfig.load(path)
    assert cfg.building.floors >= 2


def test_defaults_roundtrip():
    cfg = SimConfig()
    again = SimConfig.from_dict(json.loads(json.dumps(cfg.to_dict())))
    assert again.to_dict() == cfg.to_dict()


@pytest.mark.parametrize(
    "data, fragment",
    [
        ({"elevators": {"cnt": 3}}, "elevators.cnt"),
        ({"building": {"floors": 1}}, "building.floors"),
        ({"elevators": {"start_floors": [0]}}, "elevators.start_floors"),
        ({"allocation": {"algorithm": "magic"}}, "allocation.algorithm"),
        ({"traffic": {"phases": [{"start_s": 5, "end_s": 5}]}}, "traffic.phases[0]"),
        ({"traffic": {"phases": [{"mix": {"sideways": 1}}]}}, "mix"),
        ({"simulation": {"time_step_s": 0}}, "simulation.time_step_s"),
    ],
)
def test_invalid_configs_name_the_key(data, fragment):
    with pytest.raises(ConfigError) as exc:
        SimConfig.from_dict(data)
    assert fragment in str(exc.value)


def test_with_overrides_merges_and_validates():
    cfg = SimConfig().with_overrides(elevators={"count": 2}, allocation={"weights": {"new_passenger": 2.0}})
    assert cfg.elevators.count == 2
    assert cfg.allocation.weights.new_passenger == 2.0
    assert cfg.allocation.weights.existing_passengers == 1.0
    with pytest.raises(ConfigError):
        SimConfig().with_overrides(elevators={"count": 0})
