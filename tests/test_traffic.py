import pytest

from elevator_sim.config import SimConfig
from elevator_sim.io import RequestFormatError, read_requests, write_requests
from elevator_sim.traffic import generate_requests


def cfg_with(phases, **kw):
    return SimConfig.from_dict({"traffic": {"phases": phases, **kw}, "simulation": {"duration_s": 1200}})


def test_deterministic_and_seed_sensitive():
    c = SimConfig.load("config/default.json")
    a, b = generate_requests(c), generate_requests(c)
    assert a == b
    other = generate_requests(c.with_overrides(traffic={"seed": 43}))
    assert a != other


def test_sorted_valid_and_on_grid():
    c = SimConfig.load("config/default.json")
    reqs = generate_requests(c)
    assert [r.req_id for r in reqs] == list(range(len(reqs)))
    assert all(x.time <= y.time for x, y in zip(reqs, reqs[1:]))
    for r in reqs:
        assert r.src != r.dst
        assert 0 <= r.src < c.building.floors and 0 <= r.dst < c.building.floors
        assert abs(r.time * 10 - round(r.time * 10)) < 1e-6
        assert r.time < c.simulation.duration_s


def test_rate_matches_poisson_expectation():
    c = cfg_with([{"start_s": 0, "end_s": 1200, "rate_per_min": 30}])
    n = len(generate_requests(c))
    assert 0.85 * 600 < n < 1.15 * 600


def test_mix_up_peak_starts_in_lobby():
    c = cfg_with([{"start_s": 0, "end_s": 1200, "rate_per_min": 30, "mix": {"up": 1}}])
    assert all(r.src == 0 and r.dst != 0 for r in generate_requests(c))


def test_mix_down_and_inter():
    down = generate_requests(cfg_with([{"start_s": 0, "end_s": 1200, "rate_per_min": 30, "mix": {"down": 1}}]))
    assert all(r.dst == 0 and r.src != 0 for r in down)
    inter = generate_requests(cfg_with([{"start_s": 0, "end_s": 1200, "rate_per_min": 30, "mix": {"inter": 1}}]))
    assert all(r.src != 0 and r.dst != 0 for r in inter)


def test_phase_streams_are_independent():
    base = [{"start_s": 0, "end_s": 600, "rate_per_min": 10}, {"start_s": 600, "end_s": 1200, "rate_per_min": 10}]
    changed = [dict(base[0], rate_per_min=40), base[1]]
    a = [r for r in generate_requests(cfg_with(base)) if r.time >= 600]
    b = [r for r in generate_requests(cfg_with(changed)) if r.time >= 600]
    assert [(r.time, r.src, r.dst) for r in a] == [(r.time, r.src, r.dst) for r in b]


def test_zipf_prefers_floors_near_lobby():
    c = cfg_with([{"start_s": 0, "end_s": 1200, "rate_per_min": 60, "mix": {"up": 1}}],
                 floor_popularity={"type": "zipf", "zipf_exponent": 1.5})
    dsts = [r.dst for r in generate_requests(c)]
    assert sum(d <= 3 for d in dsts) > sum(d >= 16 for d in dsts) * 3


def test_two_floor_building_does_not_crash():
    c = SimConfig.from_dict({"building": {"floors": 2}, "elevators": {"count": 1},
                             "traffic": {"phases": [{"start_s": 0, "end_s": 600, "rate_per_min": 10, "mix": {"inter": 1}}]},
                             "simulation": {"duration_s": 600}})
    assert all({r.src, r.dst} == {0, 1} for r in generate_requests(c))


def test_csv_roundtrip(tmp_path):
    reqs = generate_requests(SimConfig.load("config/small.json"))
    p = tmp_path / "r.csv"
    write_requests(str(p), reqs)
    assert read_requests(str(p), floors=10) == reqs


def test_reader_rejects_bad_input(tmp_path):
    p = tmp_path / "bad.csv"
    for text in ["time,src,dst\n1,2,2\n", "time,src,dst\n5,1,2\n3,1,2\n", "time,src,dst\n1,1,99\n", "1,2\n"]:
        p.write_text(text)
        with pytest.raises(RequestFormatError):
            read_requests(str(p), floors=10)


def test_reader_accepts_json_and_comments(tmp_path):
    p = tmp_path / "r.json"
    p.write_text('[{"time": 1, "src": 0, "dst": 3}, [2.5, 3, 0]]')
    assert [(r.time, r.src, r.dst) for r in read_requests(str(p))] == [(1.0, 0, 3), (2.5, 3, 0)]
    q = tmp_path / "r.csv"
    q.write_text("# comment\n1,0,3\n")
    assert len(read_requests(str(q))) == 1
