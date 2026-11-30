import csv
import json

from elevator_sim.cli import main
from elevator_sim.config import SimConfig
from elevator_sim.io import read_requests
from elevator_sim.outputs import replay_dict, write_all
from elevator_sim.runner import run_one
from elevator_sim.traffic import generate_requests


def test_outputs_have_the_documented_format(tmp_path):
    cfg = SimConfig.load("config/small.json")
    reqs = generate_requests(cfg)
    result = run_one(cfg, reqs)
    write_all(str(tmp_path), result)

    with open(tmp_path / "allocation.csv") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0].keys()) == ["time", "src", "dst", "elevator_id", "pickup_time", "dropoff_time", "wait_s", "ride_s", "journey_s"]
    # the first three columns are exactly the input request list
    assert [(float(r["time"]), int(r["src"]), int(r["dst"])) for r in rows] == [(q.time, q.src, q.dst) for q in reqs]
    assert all(r["elevator_id"] != "" for r in rows)
    assert all(abs(float(r["journey_s"]) - (float(r["dropoff_time"]) - float(r["time"]))) < 2e-3 for r in rows)

    with open(tmp_path / "stops.csv") as fh:
        stops = list(csv.DictReader(fh))
    assert list(stops[0].keys()) == ["time", "elevator_id", "floor", "pickups", "drops", "load_after"]
    n_pick = sum(len(s["pickups"].split()) for s in stops)
    n_drop = sum(len(s["drops"].split()) for s in stops)
    assert n_pick == n_drop == len(reqs)

    metrics = json.loads((tmp_path / "metrics.json").read_text())
    assert metrics["served"] == len(reqs)
    replay = json.loads((tmp_path / "replay.json").read_text())
    assert replay["frames"] and len(replay["frames"][0]["cars"]) == cfg.elevators.count
    assert len(replay["frames"][0]["wait"]) == cfg.building.floors


def test_cli_generate_then_run(tmp_path, capsys):
    req = tmp_path / "req.csv"
    out = tmp_path / "out"
    assert main(["generate", "-c", "config/small.json", "-o", str(req)]) == 0
    assert main(["run", "-c", "config/small.json", "-r", str(req), "-a", "nearest", "-o", str(out), "--no-replay"]) == 0
    assert (out / "allocation.csv").exists() and not (out / "replay.json").exists()
    assert len(read_requests(str(req))) == len(list(csv.reader(open(out / "allocation.csv")))) - 1
    assert "nearest" in capsys.readouterr().out
