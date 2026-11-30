"""The C++ dispatcher (host build of the ESP32 code) must agree with the Python planner."""

import random
import shutil
import subprocess
from pathlib import Path

import pytest

from elevator_sim.model import CarSnapshot, Phase, Request, Stop
from elevator_sim.planner import Planner, PlannerParams
from elevator_sim.protocol import format_alloc, format_cfg, parse_res

NATIVE = Path(__file__).resolve().parent.parent / "firmware" / "native"
BIN = NATIVE / "build" / "esp_emulator"


@pytest.fixture(scope="session")
def emulator():
    if shutil.which("g++") is None or shutil.which("make") is None:
        pytest.skip("g++/make not available")
    subprocess.run(["make", "-C", str(NATIVE)], check=True, capture_output=True)
    return str(BIN)


def random_params(rng):
    return PlannerParams(
        floors=rng.randint(4, 40),
        floor_height=rng.choice([2.8, 3.0, 3.5, 4.0]),
        v_max=rng.choice([1.0, 1.6, 2.5, 4.0]),
        accel=rng.choice([0.6, 1.0, 1.5]),
        door_open=rng.choice([0.0, 1.5, 2.0]),
        door_close=rng.choice([0.0, 2.0, 3.0]),
        transfer=rng.choice([0.5, 1.0, 1.5]),
        capacity=rng.randint(1, 10),
        w_new=rng.choice([1.0, 1.0, 2.0, 0.5]),
        w_existing=rng.choice([1.0, 1.0, 0.0, 3.0]),
        max_plan_stops=rng.choice([6, 12, 24, 40]),
    )


def random_car(rng, car_id, p):
    phase = rng.choice([Phase.IDLE, Phase.MOVING, Phase.MOVING, Phase.DOORS, Phase.CLOSING])
    n_req = rng.randint(0, 5)
    stops = []
    onboard = 0
    # build a valid plan: some passengers on board (drop only), some waiting (pickup then drop)
    pending_drops = []
    for r in range(n_req):
        src, dst = rng.sample(range(p.floors), 2)
        if rng.random() < 0.4:
            onboard += 1
            pending_drops.append(Stop(dst, "D", car_id * 1000 + r))
        else:
            stops.append(Stop(src, "P", car_id * 1000 + r))
            pending_drops.append(Stop(dst, "D", car_id * 1000 + r))
    plan = list(pending_drops)
    for s in stops:
        # insert a pickup before its drop
        k = [i for i, q in enumerate(plan) if q.req_id == s.req_id][0]
        plan.insert(rng.randint(0, k), s)
    pos = float(rng.randint(0, p.floors - 1))
    vel = 0.0
    if phase == Phase.MOVING:
        vel = rng.choice([-1, 1]) * rng.uniform(0.0, p.v_max)
        pos = round(rng.uniform(0, p.floors - 1), 3)
        if abs(vel) < 1e-3:
            vel = 0.5 if rng.random() < .5 else -0.5
            vel = max(-p.v_max, min(p.v_max, vel))
        vel = round(vel, 6)
    rem = round(rng.uniform(0.0, 8.0), 3) if phase in (Phase.DOORS, Phase.CLOSING) else 0.0
    return CarSnapshot(car_id, pos, vel, phase, rem, onboard, tuple(plan))


def run_cases(binary, params, cases):
    lines = ["HELLO", format_cfg(params)] + [format_alloc(req, cars) for req, cars in cases] + ["QUIT"]
    out = subprocess.run([binary, "--stdio"], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout.splitlines()
    assert out[0].startswith("OK ELEVDISPATCH") and out[1] == "OK"
    return [parse_res(x) for x in out[2:-1]]


@pytest.mark.parametrize("seed", range(12))
def test_cpp_matches_python(emulator, seed):
    rng = random.Random(seed)
    p = random_params(rng)
    planner = Planner(p)
    cases = []
    for i in range(150):
        n_cars = rng.randint(1, 6)
        cars = [random_car(rng, k, p) for k in range(n_cars)]
        src, dst = rng.sample(range(p.floors), 2)
        cases.append((Request(i, 0.0, src, dst), cars))
    replies = run_cases(emulator, p, cases)
    assert len(replies) == len(cases)
    n_assigned = 0
    for (req, cars), rep in zip(cases, replies):
        expected = planner.best_assignment(cars, req)
        assert rep.req_id == req.req_id
        if expected is None:
            assert rep.assignment is None
            continue
        n_assigned += 1
        got = rep.assignment
        assert got is not None, f"C++ found nothing but Python found {expected}"
        assert (got.car_id, got.pickup_idx, got.drop_idx) == (expected.car_id, expected.pickup_idx, expected.drop_idx)
        assert got.cost == pytest.approx(expected.cost, abs=1e-6)
    assert n_assigned > 100  # the generator must exercise real decisions


def test_cpp_rejects_bad_input(emulator):
    bad = ["FOO", "CFG floors=1", "CFG nonsense=3", "ALLOC 1 0 0 1", "ALLOC 1 0 5 1 E 0 0.0",
           "ALLOC 1 0 5 1 E 0 0.0 0.0 0 0.0 0 1 X9:1", "ALLOC 1 0 99 1 E 0 0.0 0.0 0 0.0 0 0"]
    out = subprocess.run([emulator, "--stdio"], input="\n".join(bad) + "\n", capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(out) == len(bad) and all(line.startswith("ERR") for line in out), out


def test_cpp_handles_max_size_message(emulator):
    p = PlannerParams(floors=40, max_plan_stops=40, capacity=64)
    stops = []
    for r in range(19):
        stops.append(Stop(r, "P", r))
        stops.append(Stop(r + 1, "D", r))
    cars = [CarSnapshot(k, 0.0, 0.0, Phase.IDLE, 0.0, 0, tuple(stops)) for k in range(16)]
    reps = run_cases(emulator, p, [(Request(500, 0.0, 3, 30), cars)])
    exp = Planner(p).best_assignment(cars, Request(500, 0.0, 3, 30))
    assert reps[0].assignment.car_id == exp.car_id
