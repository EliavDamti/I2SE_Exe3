import itertools

import pytest

from elevator_sim.config import SimConfig
from elevator_sim.elevator import Elevator
from elevator_sim.kinematics import Kinematics
from elevator_sim.model import Assignment, Request
from elevator_sim.planner import Planner, PlannerParams
from elevator_sim.runner import compare, run_one
from elevator_sim.simulator import Simulator
from elevator_sim.traffic import generate_requests

from invariants import check_invariants

LOCAL_ALGOS = ["insertion", "nearest", "round_robin", "random", "least_loaded"]


def small(**over):
    return SimConfig.load("config/small.json").with_overrides(**over) if over else SimConfig.load("config/small.json")


# ---------------------------------------------------------------- elevator physics
@pytest.mark.parametrize("dt", [0.05, 0.1, 0.5])
@pytest.mark.parametrize("floors", [1, 2, 5, 19])
def test_single_trip_time_matches_kinematics(dt, floors):
    cfg = SimConfig.from_dict({"simulation": {"time_step_s": dt}, "gui": {"frame_interval_s": 1}})
    car = Elevator(0, cfg, 0)
    car.apply(Assignment(0, 0, 0), Request(0, 0, floors, 0))
    t = 0.0
    while car.state.name != "OPENING":
        car.step(dt, t)
        t += dt
    exact = Kinematics(3.0, 2.5, 1.0).travel_time(floors)
    assert exact - 1e-6 <= t <= exact + dt + 1e-6


def test_speed_and_acceleration_limits_hold():
    cfg = small()
    car = Elevator(0, cfg, 0)
    car.apply(Assignment(0, 0, 0), Request(0, 0, 9, 2))
    vmax, a = cfg.elevators.max_speed_mps, cfg.elevators.acceleration_mps2
    dt, t, prev_v = 0.01, 0.0, 0.0
    for _ in range(6000):
        car.step(dt, t)
        t += dt
        assert abs(car.v) <= vmax + 1e-9
        assert abs(car.v - prev_v) <= a * dt + 1e-6
        prev_v = car.v
        assert -1e-6 <= car.x <= (cfg.building.floors - 1) * cfg.building.floor_height_m + 1e-6


def test_car_reverses_only_after_stopping():
    cfg = small()
    car = Elevator(0, cfg, 0)
    car.apply(Assignment(0, 0, 0), Request(0, 0, 8, 9))
    dt, t = 0.05, 0.0
    for _ in range(100):  # moving up at speed
        car.step(dt, t)
        t += dt
    assert car.v > 0
    car.apply(Assignment(0, 0, 0), Request(1, t, 1, 0))  # the new head is behind the car
    sign_changes_at_speed = 0
    prev = car.v
    for _ in range(4000):
        car.step(dt, t)
        t += dt
        if prev > 0.3 and car.v < -0.3:
            sign_changes_at_speed += 1
        prev = car.v
    assert sign_changes_at_speed == 0


# ---------------------------------------------------------------- whole simulations
@pytest.mark.parametrize("algo", LOCAL_ALGOS)
def test_invariants_small_scenario(algo):
    cfg = small()
    result = run_one(cfg, generate_requests(cfg), algo)
    check_invariants(result)
    assert result.metrics["served"] == result.metrics["requests"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_invariants_random_scenarios(seed):
    cfg = SimConfig.from_dict({
        "building": {"floors": 6 + seed, "lobby_floor": seed % 3},
        "elevators": {"count": 1 + seed % 4, "capacity": 2 + seed % 5},
        "simulation": {"duration_s": 300, "time_step_s": 0.1 if seed % 2 else 0.25, "seed": seed},
        "gui": {"frame_interval_s": 1.0},
        "traffic": {"seed": seed, "phases": [{"start_s": 0, "end_s": 300, "rate_per_min": 15 + 5 * seed}]},
        "allocation": {"parking": {"policy": ["stay", "lobby", "spread", "adaptive"][seed % 4]}},
    })
    reqs = generate_requests(cfg)
    for algo in ("insertion", "nearest"):
        check_invariants(run_one(cfg, reqs, algo, record_frames=False))


def test_determinism():
    cfg = small()
    reqs = generate_requests(cfg)
    a = run_one(cfg, reqs, "insertion")
    b = run_one(cfg, reqs, "insertion")
    assert [(r.car_id, r.pickup_time, r.dropoff_time) for r in a.requests] == [(r.car_id, r.pickup_time, r.dropoff_time) for r in b.requests]


def test_empty_request_list():
    r = run_one(small(), [])
    assert r.metrics["requests"] == 0 and r.metrics["total_journey_s"] == 0


def test_simultaneous_requests_all_served():
    cfg = small()
    reqs = [Request(i, 1.0, 0, 5) for i in range(10)]  # a group of 10 at the same instant, capacity 6
    for algo in LOCAL_ALGOS:
        check_invariants(run_one(cfg, reqs, algo, record_frames=False))


def test_pending_requests_are_retried_when_plans_are_full():
    cfg = small(allocation={"max_plan_stops": 4})
    reqs = [Request(i, 0.0, i % 3, 5 + i % 3) for i in range(8)]
    result = run_one(cfg, reqs)
    check_invariants(result)


def test_without_drain_unserved_requests_are_reported():
    cfg = small(simulation={"drain": False, "duration_s": 20})
    reqs = [Request(i, 10.0, 0, 9) for i in range(4)]
    result = run_one(cfg, reqs)
    assert result.metrics["unserved"] > 0 and result.timed_out
    check_invariants(result, expect_all_served=False)


def test_single_passenger_estimate_matches_simulation():
    cfg = small()
    planner = Planner(PlannerParams.from_config(cfg))
    for src, dst in [(0, 5), (7, 2), (3, 9)]:
        car = Elevator(0, cfg, 0)
        a = planner.best_insertion(car.snapshot(), Request(0, 0.0, src, dst))
        result = run_one(cfg.with_overrides(elevators={"count": 1}, allocation={"parking": {"policy": "stay"}}),
                         [Request(0, 0.0, src, dst)], "insertion", record_frames=False)
        journey = result.requests[0].journey
        assert journey == pytest.approx(a.cost, abs=0.15)


# ---------------------------------------------------------------- the optimisation claim
@pytest.mark.parametrize("config", ["config/default.json", "config/morning_rush.json", "config/lunch.json"])
def test_insertion_beats_naive_allocators(config):
    cfg = SimConfig.load(config).with_overrides(simulation={"duration_s": 600})
    reqs = generate_requests(cfg)
    res = compare(cfg, reqs, ["insertion", "nearest", "round_robin", "random"])
    ins = res["insertion"].metrics["journey_s"]["mean"]
    for other in ("nearest", "round_robin", "random"):
        assert ins < res[other].metrics["journey_s"]["mean"], f"insertion not better than {other}"


def _light(scn, policy, seed):
    base = SimConfig.load(f"config/{scn}.json")
    phases = [dict(p, rate_per_min=4) for p in base.to_dict()["traffic"]["phases"]]
    cfg = base.with_overrides(traffic={"phases": phases, "seed": seed}, allocation={"parking": {"policy": policy}},
                              simulation={"duration_s": 600})
    return run_one(cfg, generate_requests(cfg), record_frames=False).metrics["journey_s"]["mean"]


def test_adaptive_parking_learns_the_traffic_pattern():
    """Up-peak: adaptive should gather the cars in the lobby like the lobby policy (and beat 'stay');
    down-peak: it should spread them like the spread policy (and beat the lobby policy)."""
    seeds = range(1, 5)
    mean = lambda scn, pol: sum(_light(scn, pol, s) for s in seeds) / len(seeds)
    up = {p: mean("morning_rush", p) for p in ("stay", "lobby", "adaptive")}
    assert up["adaptive"] < up["stay"] * 0.85
    assert up["adaptive"] <= up["lobby"] * 1.08
    down = {p: mean("down_peak", p) for p in ("lobby", "spread", "adaptive")}
    assert down["adaptive"] < down["lobby"] * 0.92
    assert down["adaptive"] <= down["spread"] * 1.08
