"""Simulator <-> protocol <-> C++ dispatcher over TCP (host emulator speaking the ESP32 protocol)."""

import json
import shutil
import socket
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from elevator_sim.allocators.remote import RemoteAllocator
from elevator_sim.config import SimConfig
from elevator_sim.protocol import ProtocolError
from elevator_sim.runner import run_one
from elevator_sim.server import create_server
from elevator_sim.traffic import generate_requests

from invariants import check_invariants

NATIVE = Path(__file__).resolve().parent.parent / "firmware" / "native"


@pytest.fixture(scope="module")
def device():
    if shutil.which("g++") is None or shutil.which("make") is None:
        pytest.skip("g++/make not available")
    subprocess.run(["make", "-C", str(NATIVE)], check=True, capture_output=True)
    proc = subprocess.Popen([str(NATIVE / "build" / "esp_emulator"), "--port", "0"], stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline()
    assert line.startswith("LISTENING")
    yield int(line.split()[1])
    proc.terminate()
    proc.wait(timeout=5)


def with_device(cfg, port):
    return cfg.with_overrides(allocation={"algorithm": "esp32", "remote": {"host": "127.0.0.1", "port": port, "timeout_s": 3.0}})


def test_full_simulation_through_the_device_equals_local_run(device):
    cfg = SimConfig.load("config/default.json").with_overrides(simulation={"duration_s": 600})
    reqs = generate_requests(cfg)
    local = run_one(cfg, reqs, "insertion", record_frames=False)
    remote = run_one(with_device(cfg, device), reqs, "esp32", record_frames=False)
    check_invariants(remote)
    key = lambda r: [(x.car_id, x.pickup_time, x.dropoff_time) for x in r.requests]
    assert key(local) == key(remote)
    assert remote.metrics["total_journey_s"] == local.metrics["total_journey_s"]


def test_remote_allocator_reports_device_time(device):
    cfg = with_device(SimConfig.load("config/small.json"), device)
    alloc = RemoteAllocator(cfg)
    from elevator_sim.simulator import Simulator

    res = Simulator(cfg, allocator=alloc, record_frames=False).run(generate_requests(cfg))
    assert res.metrics["served"] == res.metrics["requests"]
    assert len(alloc.device_micros) >= res.metrics["requests"]


def test_wrong_service_is_detected():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        c, _ = srv.accept()
        c.recv(100)
        c.sendall(b"HTTP/1.1 400 Bad Request\n")
        c.close()

    threading.Thread(target=serve, daemon=True).start()
    cfg = with_device(SimConfig.load("config/small.json"), port)
    with pytest.raises(ProtocolError):
        RemoteAllocator(cfg)
    srv.close()


def test_scenario_too_big_for_the_device_is_rejected(device):
    cfg = with_device(SimConfig.load("config/small.json"), device).with_overrides(elevators={"count": 17})
    with pytest.raises(ProtocolError, match="cars"):
        RemoteAllocator(cfg)


def test_reconnect_after_connection_loss(device):
    cfg = with_device(SimConfig.load("config/small.json"), device)
    alloc = RemoteAllocator(cfg)
    alloc._sock.close()  # simulate a dropped Wi-Fi connection
    from elevator_sim.model import CarSnapshot, Phase, Request

    cars = [CarSnapshot(0, 0.0, 0.0, Phase.IDLE, 0.0, 0), CarSnapshot(1, 5.0, 0.0, Phase.IDLE, 0.0, 0)]
    a = alloc.allocate(0.0, Request(1, 0.0, 4, 8), cars)
    assert a is not None and a.car_id == 1
    alloc.close()


def test_gui_server_reports_unreachable_device():
    cfg = SimConfig.load("config/small.json")
    srv = create_server(cfg, port=0, config_dir="config")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = cfg.to_dict()
    d["allocation"]["remote"] = {"host": "127.0.0.1", "port": 1, "timeout_s": 0.5}
    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/run",
                                 data=json.dumps({"config": d, "algorithm": "esp32"}).encode(), headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req)
        raise AssertionError("expected an HTTP error")
    except urllib.error.HTTPError as e:
        assert e.code == 502 and "ESP32" in json.loads(e.read())["error"]
    finally:
        srv.shutdown()
        srv.server_close()
