"""Web GUI server (standard library only).

GET  /                   the single-page GUI
GET  /api/presets        scenario files found next to the served config
POST /api/generate       {config}                       -> request list (CSV text + count)
POST /api/run            {config, algorithm?, requests?} -> replay data + CSV outputs
POST /api/compare        {config, algorithms?, requests?} -> KPI table
"""

from __future__ import annotations

import copy
import glob
import json
import mimetypes
import os
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

from .config import ALGORITHMS, ConfigError, SimConfig
from .io import RequestFormatError, parse_requests, requests_to_csv
from .protocol import ProtocolError
from .outputs import allocation_csv_text, replay_dict, stops_csv_text
from .runner import compare, run_one, summary_row
from .traffic import generate_requests

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
MAX_BODY = 8 * 1024 * 1024
MAX_SIM_SECONDS = 4 * 3600
MAX_SIM_STEPS = 200_000
MAX_REQUESTS = 20_000
MAX_ALGORITHMS = len(ALGORITHMS)
MAX_CONCURRENT_RUNS = 2


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class Api:
    def __init__(self, default_cfg: SimConfig, config_dir: Optional[str], allow_esp32: bool = False):
        self.default_cfg = default_cfg
        self.config_dir = config_dir
        self.allow_esp32 = allow_esp32
        self._slots = threading.BoundedSemaphore(MAX_CONCURRENT_RUNS)

    @property
    def algorithms(self) -> List[str]:
        return [a for a in ALGORITHMS if a != "esp32" or self.allow_esp32]

    def presets(self) -> Dict[str, Any]:
        out = []
        if self.config_dir:
            for path in sorted(glob.glob(os.path.join(self.config_dir, "*.json"))):
                try:
                    cfg = SimConfig.load(path)
                except (ConfigError, OSError):
                    continue
                out.append({"file": os.path.basename(path), "name": cfg.meta.name, "description": cfg.meta.description,
                            "config": cfg.to_dict()})
        if not out:
            out.append({"file": "default", "name": self.default_cfg.meta.name, "description": self.default_cfg.meta.description,
                        "config": self.default_cfg.to_dict()})
        return {"presets": out, "algorithms": self.algorithms, "default": self.default_cfg.to_dict()}

    def _cfg(self, body: Dict[str, Any]) -> SimConfig:
        raw = body.get("config") or {}
        if not isinstance(raw, dict):
            raise ApiError(400, "config must be a JSON object")
        try:
            cfg = SimConfig.from_dict(raw)
        except ConfigError as exc:
            raise ApiError(400, f"Invalid configuration - {exc}")
        if cfg.simulation.duration_s + cfg.simulation.max_drain_s > MAX_SIM_SECONDS:
            raise ApiError(400, f"simulation.duration_s + max_drain_s must be <= {MAX_SIM_SECONDS}")
        steps = (cfg.simulation.duration_s + cfg.simulation.max_drain_s) / cfg.simulation.time_step_s
        if steps > MAX_SIM_STEPS:
            raise ApiError(400, f"simulation is too long for this server: use a larger time_step_s or a shorter duration (max {MAX_SIM_STEPS} steps)")
        if cfg.expected_requests() > MAX_REQUESTS:
            raise ApiError(400, f"traffic is too heavy for this server: more than {MAX_REQUESTS} requests expected")
        # The device address is operator configuration, never taken from a request.
        cfg.allocation.remote = copy.deepcopy(self.default_cfg.allocation.remote)
        return cfg

    def _check_algorithm(self, algo: Any) -> str:
        if not isinstance(algo, str) or algo not in ALGORITHMS:
            raise ApiError(400, "unknown algorithm")
        if algo == "esp32" and not self.allow_esp32:
            raise ApiError(400, "the esp32 allocator is disabled on this server")
        return algo

    def _requests(self, body, cfg):
        text = body.get("requests")
        if text:
            if not isinstance(text, str):
                raise ApiError(400, "requests must be text (CSV or JSON)")
            try:
                reqs = parse_requests(text, cfg.building.floors)
            except (RequestFormatError, ValueError) as exc:
                raise ApiError(400, f"Invalid request list - {exc}")
            if len(reqs) > MAX_REQUESTS:
                raise ApiError(400, f"request list too long (max {MAX_REQUESTS})")
            if reqs and reqs[-1].time > cfg.simulation.duration_s + MAX_SIM_SECONDS:
                raise ApiError(400, "request times are beyond the simulated period")
            return reqs
        return generate_requests(cfg)

    def _guarded(self, fn):
        if not self._slots.acquire(blocking=False):
            raise ApiError(503, "the server is busy with other simulations, try again in a moment")
        try:
            return fn()
        except (ConnectionError, OSError, TimeoutError, ProtocolError):
            raise ApiError(502, "Could not use the ESP32 allocator (device unreachable or sent an invalid answer)")
        finally:
            self._slots.release()

    def generate(self, body):
        cfg = self._cfg(body)
        reqs = generate_requests(cfg)
        return {"count": len(reqs), "csv": requests_to_csv(reqs)}

    def run(self, body):
        cfg = self._cfg(body)
        algo = self._check_algorithm(body.get("algorithm") or cfg.allocation.algorithm)
        reqs = self._requests(body, cfg)
        result = self._guarded(lambda: run_one(cfg, reqs, algo))
        out = replay_dict(result)
        out["allocation_csv"] = allocation_csv_text(result)
        out["stops_csv"] = stops_csv_text(result)
        out["requests_csv"] = requests_to_csv(reqs)
        out["timed_out"] = result.timed_out
        return out

    def compare(self, body):
        cfg = self._cfg(body)
        algos = body.get("algorithms") or [a for a in ALGORITHMS if a != "esp32"]
        if not isinstance(algos, list) or len(algos) > MAX_ALGORITHMS:
            raise ApiError(400, "algorithms must be a short list of names")
        algos = list(dict.fromkeys(self._check_algorithm(a) for a in algos))
        reqs = self._requests(body, cfg)
        results = self._guarded(lambda: compare(cfg, reqs, algos))
        return {"requests": len(reqs), "rows": [summary_row(a, r.metrics) for a, r in results.items()]}


def make_handler(api: Api):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ElevatorSim/1.0"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, status: int, payload: bytes, ctype: str):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def _json(self, status: int, obj: Any):
            self._send(status, json.dumps(obj, separators=(",", ":")).encode("utf-8"), "application/json")

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/presets":
                return self._json(200, api.presets())
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            full = os.path.normpath(os.path.join(WEB_DIR, name))
            if not full.startswith(WEB_DIR + os.sep) or not os.path.isfile(full):
                return self._json(404, {"error": "not found"})
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            with open(full, "rb") as fh:
                self._send(200, fh.read(), ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ""))

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            handlers = {"/api/run": api.run, "/api/compare": api.compare, "/api/generate": api.generate}
            if path not in handlers:
                return self._json(404, {"error": "not found"})
            try:
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    raise ApiError(400, "bad Content-Length")
                if length < 0:
                    raise ApiError(400, "bad Content-Length")
                if length > MAX_BODY:
                    raise ApiError(413, "request too large")
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ApiError(400, "body must be a JSON object")
                return self._json(200, handlers[path](body))
            except ApiError as exc:
                return self._json(exc.status, {"error": exc.message})
            except json.JSONDecodeError as exc:
                return self._json(400, {"error": f"invalid JSON: {exc}"})
            except Exception as exc:  # pragma: no cover - defensive
                traceback.print_exc()
                return self._json(500, {"error": "internal error"})

    return Handler


def create_server(cfg: SimConfig, host: str = "127.0.0.1", port: int = 0, config_dir: Optional[str] = None,
                  allow_esp32: bool = False) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(Api(cfg, config_dir, allow_esp32)))


def serve(cfg: SimConfig, host: str = "127.0.0.1", port: int = 48721, config_dir: Optional[str] = None,
          allow_esp32: bool = False) -> None:
    config_dir = config_dir or ("config" if os.path.isdir("config") else None)
    httpd = create_server(cfg, host, port, config_dir, allow_esp32)
    print(f"Elevator simulator GUI on http://{host}:{httpd.server_address[1]}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
