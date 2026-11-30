import math

import pytest

from elevator_sim.kinematics import Kinematics
from elevator_sim.model import DROP, PICKUP, CarSnapshot, Phase, Request, Stop, insert_stops
from elevator_sim.planner import Planner, PlannerParams


def idle(car_id, floor, stops=(), load=0):
    return CarSnapshot(car_id, float(floor), 0.0, Phase.IDLE, 0.0, load, tuple(stops))


@pytest.fixture
def planner():
    return Planner(PlannerParams())


# ---------------------------------------------------------------- kinematics
def test_kinematics_triangular_and_trapezoidal():
    k = Kinematics(3.0, 2.5, 1.0)
    assert k.travel_time(0) == 0.0
    # 3 m: triangular profile, t = 2*sqrt(d/a)
    assert k.travel_time(1) == pytest.approx(2 * math.sqrt(3.0))
    # long trip: accelerate 2.5 s over 3.125 m, cruise, brake
    d = 30.0
    expected = d / 2.5 + 2.5 / 1.0
    assert k.time_to_stop_at(d) == pytest.approx(expected)


def test_kinematics_moving_start_is_faster_than_rest_start():
    k = Kinematics(3.0, 2.5, 1.0)
    assert k.time_to_stop_at(20.0, 2.5) < k.time_to_stop_at(20.0, 0.0)


def test_first_stoppable_floor():
    k = Kinematics(3.0, 2.5, 1.0)
    # at 2.5 m/s the braking distance is 3.125 m: more than one floor
    assert k.first_stoppable_floor(5.0, 2.5, 20) == 7
    assert k.first_stoppable_floor(5.0, -2.5, 20) == 3
    assert k.first_stoppable_floor(5.0, 0.0, 20) == 5
    assert k.first_stoppable_floor(19.5, 2.5, 20) == 19  # clamped


# ---------------------------------------------------------------- planner
def test_empty_plan_has_zero_cost(planner):
    ev = planner.evaluate(idle(0, 3), [])
    assert ev.feasible and ev.total == 0.0


def test_nearest_idle_car_wins(planner):
    cars = [idle(0, 0), idle(1, 9)]
    a = planner.best_assignment(cars, Request(1, 0.0, 8, 12))
    assert a.car_id == 1
    assert (a.pickup_idx, a.drop_idx) == (0, 0)


def test_cost_of_single_passenger_matches_hand_computation(planner):
    p = planner.p
    car = idle(0, 0)
    a = planner.best_insertion(car, Request(1, 0.0, 2, 5))
    tt = planner.kin.travel_time
    expected = tt(2) + p.door_open + p.transfer + p.door_close + tt(3) + p.door_open + p.transfer
    assert a.cost == pytest.approx(expected)


def test_grouping_same_destination_beats_distant_idle_car(planner):
    stops = [Stop(0, PICKUP, 1), Stop(10, DROP, 1)]
    cars = [idle(0, 0, stops), idle(1, 19)]
    a = planner.best_assignment(cars, Request(2, 0.0, 0, 10))
    assert a.car_id == 0
    # the shared stops are exploited: both pickups at floor 0 are adjacent, so are both drops at floor 10
    plan = insert_stops(stops, Request(2, 0.0, 0, 10), a.pickup_idx, a.drop_idx)
    assert [s.floor for s in plan] == [0, 0, 10, 10]


def test_capacity_is_respected():
    planner = Planner(PlannerParams(capacity=1))
    stops = [Stop(0, PICKUP, 1), Stop(10, DROP, 1)]
    car = idle(0, 0, stops)
    req = Request(2, 0.0, 0, 10)
    a = planner.best_insertion(car, req)
    assert a is not None
    assert planner.evaluate(car, insert_stops(stops, req, a.pickup_idx, a.drop_idx)).feasible
    # interleaving both passengers would exceed the capacity of 1
    assert not planner.evaluate(car, insert_stops(stops, req, 1, 1)).feasible


def test_full_plan_is_rejected():
    planner = Planner(PlannerParams(max_plan_stops=4))
    stops = [Stop(1, PICKUP, 1), Stop(2, DROP, 1), Stop(3, PICKUP, 2)]
    assert planner.best_insertion(idle(0, 0, stops), Request(9, 0.0, 4, 5)) is None


def test_moving_car_cannot_stop_before_braking_distance(planner):
    # Car at floor 5 going up at max speed cannot serve a pickup at floor 6 on the way
    moving = CarSnapshot(0, 5.0, 2.5, Phase.MOVING, 0.0, 0, (Stop(15, DROP, 1),))
    req = Request(2, 0.0, 6, 15)
    ev_before = planner.evaluate(moving, [Stop(6, PICKUP, 2), Stop(15, DROP, 1)])
    ev_after = planner.evaluate(moving, [Stop(8, PICKUP, 2), Stop(15, DROP, 1)])
    # the pickup at 6 (not stoppable) costs a reversal; at 8 (stoppable) it is on the way
    assert ev_before.total > ev_after.total
    a = planner.best_insertion(moving, req)
    assert a is not None


def test_insertion_is_optimal_vs_bruteforce(planner):
    import itertools
    stops = [Stop(5, PICKUP, 1), Stop(9, DROP, 1), Stop(2, PICKUP, 2), Stop(7, DROP, 2)]
    car = idle(0, 4, stops)
    req = Request(3, 0.0, 6, 1)
    a = planner.best_insertion(car, req)
    base = planner.evaluate(car, stops).total
    best = math.inf
    for i in range(len(stops) + 1):
        for j in range(i, len(stops) + 1):
            ev = planner.evaluate(car, insert_stops(stops, req, i, j), track_req=3)
            if not ev.feasible:
                continue
            cost = ev.tracked + (ev.total - ev.tracked - base)
            best = min(best, cost)
    assert a.cost == pytest.approx(best)
    ev = planner.evaluate(car, insert_stops(stops, req, a.pickup_idx, a.drop_idx), track_req=3)
    assert ev.feasible


def test_weights_change_the_choice():
    # A: far idle car (cheap for existing = nobody), B: nearby car with an existing passenger that would be delayed
    stops = [Stop(0, PICKUP, 1), Stop(10, DROP, 1)]
    cars = [idle(0, 19), idle(1, 0, stops)]
    req = Request(2, 0.0, 3, 4)
    selfish = Planner(PlannerParams(w_existing=0.0)).best_assignment(cars, req)
    altruist = Planner(PlannerParams(w_existing=5.0)).best_assignment(cars, req)
    assert selfish.car_id == 1
    assert altruist.car_id == 0
