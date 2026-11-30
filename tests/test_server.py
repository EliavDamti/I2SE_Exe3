import json
import threading
import urllib.error
import urllib.request

import pytest

from elevator_sim.config import SimConfig
from elevator_sim.server import create_server


@pytest.fixture(scope="module")
def base():
    cfg = SimConfig.load("config/small.json")
    srv = create_server(cfg, port=0, config_dir="config")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", cfg
    srv.shutdown()
    srv.server_close()


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_static_files_and_presets(base):
    url, _ = base
    html = urllib.request.urlopen(url + "/").read().decode()
    assert "Elevator Dispatch Lab" in html
    assert urllib.request.urlopen(url + "/app.js").status == 200
    presets = json.loads(urllib.request.urlopen(url + "/api/presets").read())
    assert {"small-demo", "office-tower-mixed-day"} <= {p["name"] for p in presets["presets"]}
    assert "insertion" in presets["algorithms"]


def test_path_traversal_is_blocked(base):
    url, _ = base
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(url + "/../config.py")
    assert exc.value.code == 404


def test_run_returns_replay_and_csv(base):
    url, cfg = base
    status, data = post(url + "/api/run", {"config": cfg.to_dict(), "algorithm": "nearest"})
    assert status == 200
    assert data["algorithm"] == "nearest" and data["metrics"]["served"] == data["metrics"]["requests"] > 0
    assert data["allocation_csv"].startswith("time,src,dst,elevator_id")
    assert data["stops_csv"].startswith("time,elevator_id,floor")
    assert len(data["frames"][0]["cars"]) == cfg.elevators.count


def test_run_with_uploaded_requests(base):
    url, cfg = base
    status, data = post(url + "/api/run", {"config": cfg.to_dict(), "requests": "time,src,dst\n1,0,5\n2,3,0\n"})
    assert status == 200 and data["metrics"]["requests"] == 2


def test_compare_lists_all_local_allocators(base):
    url, cfg = base
    status, data = post(url + "/api/compare", {"config": cfg.to_dict()})
    assert status == 200
    assert {r["algorithm"] for r in data["rows"]} == {"insertion", "nearest", "round_robin", "random", "least_loaded"}


def test_generate(base):
    url, cfg = base
    status, data = post(url + "/api/generate", {"config": cfg.to_dict()})
    assert status == 200 and data["count"] == len(data["csv"].strip().splitlines()) - 1


@pytest.mark.parametrize("body, fragment", [
    ({"config": {"elevators": {"count": 0}}}, "elevators.count"),
    ({"config": {"nonsense": 1}}, "nonsense"),
    ({"config": {}, "algorithm": "magic"}, "unknown algorithm"),
    ({"config": {}, "requests": "1,2,2\n"}, "src == dst"),
    ({"config": {"simulation": {"duration_s": 99999}}}, "duration_s"),
])
def test_bad_input_gives_400_with_message(base, body, fragment):
    url, _ = base
    status, data = post(url + "/api/run", body)
    assert status == 400 and fragment in data["error"]


@pytest.mark.parametrize("path,value", [
    ("building.floors", 100000),
    ("elevators.count", 1000),
    ("elevators.capacity", 10**9),
    ("simulation.time_step_s", 1e-9),
    ("traffic.phases.0.rate_per_min", 1e9),
    ("allocation.remote.port", 70000),
    ("simulation.duration_s", "10"),
    ("simulation.duration_s", True),
])
def test_out_of_bounds_config_is_rejected(base, path, value):
    url, cfg = base
    d = cfg.to_dict()
    node = d
    keys = path.split(".")
    for k in keys[:-1]:
        node = node[int(k)] if k.isdigit() else node[k]
    node[keys[-1]] = value
    status, data = post(url + "/api/run", {"config": d})
    assert status == 400 and "error" in data


def test_heavy_traffic_and_long_runs_are_refused(base):
    url, cfg = base
    d = cfg.to_dict()
    d["traffic"]["phases"] = [{"name": "x", "start_s": 0, "end_s": 14000, "rate_per_min": 600, "mix": {"up": 1}}]
    d["simulation"]["duration_s"] = 14000
    assert post(url + "/api/run", {"config": d})[0] == 400
    d = cfg.to_dict()
    d["simulation"].update(duration_s=14000, time_step_s=0.01)
    assert post(url + "/api/run", {"config": d})[0] == 400


def test_malformed_bodies_give_400_not_500(base):
    url, cfg = base
    assert post(url + "/api/run", {"config": [1]})[0] == 400
    assert post(url + "/api/compare", {"config": cfg.to_dict(), "algorithms": [["x"]]})[0] == 400
    assert post(url + "/api/run", {"config": cfg.to_dict(), "requests": 5})[0] == 400
