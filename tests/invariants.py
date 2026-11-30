"""Properties every simulation result must satisfy, independent of the allocator."""

from collections import defaultdict

from elevator_sim.kinematics import Kinematics


def check_invariants(result, expect_all_served=True):
    cfg = result.config
    cap = cfg.elevators.capacity
    kin = Kinematics(cfg.building.floor_height_m, cfg.elevators.max_speed_mps, cfg.elevators.acceleration_mps2)
    by_id = {r.request.req_id: r for r in result.requests}

    if expect_all_served:
        assert all(r.dropoff_time is not None for r in result.requests), "unserved requests"
    for r in result.requests:
        if r.dropoff_time is None:
            continue
        q = r.request
        assert r.car_id is not None
        assert r.pickup_time >= q.time - 1e-9, "picked up before the call"
        assert r.dropoff_time > r.pickup_time, "dropped before pickup"

    picked, dropped = defaultdict(int), defaultdict(int)
    per_car = defaultdict(list)
    for s in result.stops:
        per_car[s.car_id].append(s)
    for car, stops in per_car.items():
        stops.sort(key=lambda s: s.time)
        load = 0
        prev = None
        for s in stops:
            for rid in s.pickups:
                rec = by_id[rid]
                assert rec.request.src == s.floor, "pickup at the wrong floor"
                assert rec.car_id == car, "passenger boarded a car that was not assigned"
                picked[rid] += 1
            for rid in s.drops:
                rec = by_id[rid]
                assert rec.request.dst == s.floor, "drop at the wrong floor"
                assert rec.car_id == car
                dropped[rid] += 1
            load += len(s.pickups) - len(s.drops)
            assert 0 <= load <= cap, f"car {car} load {load} outside [0, {cap}]"
            if prev is not None:
                gap = s.time - prev.time
                need = kin.travel_time(abs(s.floor - prev.floor))
                assert gap >= need - 1e-6, f"car {car} teleported: {gap:.2f}s for {abs(s.floor - prev.floor)} floors"
            prev = s
    served = [r.request.req_id for r in result.requests if r.dropoff_time is not None]
    for rid in served:
        assert picked[rid] == 1 and dropped[rid] == 1, f"request {rid} picked {picked[rid]}x dropped {dropped[rid]}x"
    for car, stops in per_car.items():
        if expect_all_served:
            assert sum(len(s.pickups) - len(s.drops) for s in stops) == 0
