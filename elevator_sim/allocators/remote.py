"""Allocator that delegates every decision to the dispatcher running on the ESP32 (or the host emulator)."""

from __future__ import annotations

import socket
from typing import Optional, Sequence

from ..config import SimConfig
from ..model import Assignment, CarSnapshot, Request
from ..planner import Planner, PlannerParams
from ..protocol import ProtocolError, format_alloc, format_cfg, parse_res
from .base import Allocator


class RemoteAllocator(Allocator):
    name = "esp32"

    def __init__(self, cfg: SimConfig, host: Optional[str] = None, port: Optional[int] = None, timeout: Optional[float] = None):
        params = PlannerParams.from_config(cfg)
        super().__init__(Planner(params))
        r = cfg.allocation.remote
        self.params = params
        self.host = host or r.host
        self.port = port or r.port
        self.timeout = timeout or r.timeout_s
        self.max_cars = cfg.elevators.count
        self.device_micros = []  # decision time measured on the device
        self._sock: Optional[socket.socket] = None
        self._buf = b""
        self._connect()

    # ------------------------------------------------------------------ connection
    def _connect(self) -> None:
        self.close()
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock.settimeout(self.timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._sock, self._buf = sock, b""
        hello = self._exchange("HELLO")
        tok = hello.split()
        if len(tok) < 5 or tok[:2] != ["OK", "ELEVDISPATCH"]:
            raise ProtocolError(f"not an elevator dispatcher: {hello!r}")
        device_max_cars, device_max_stops = int(tok[3]), int(tok[4])
        if self.max_cars > device_max_cars:
            raise ProtocolError(f"device supports {device_max_cars} cars, scenario has {self.max_cars}")
        if self.params.max_plan_stops > device_max_stops:
            raise ProtocolError(f"device supports plans of {device_max_stops} stops, scenario allows {self.params.max_plan_stops}")
        reply = self._exchange(format_cfg(self.params))
        if reply != "OK":
            raise ProtocolError(f"device rejected the configuration: {reply}")

    def _exchange(self, line: str) -> str:
        assert self._sock is not None
        self._sock.sendall(line.encode("ascii") + b"\n")
        while b"\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ConnectionError("connection closed by the device")
            self._buf += chunk
        reply, _, self._buf = self._buf.partition(b"\n")
        return reply.decode("ascii").strip()

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.sendall(b"QUIT\n")
            except OSError:
                pass
            try:
                self._sock.close()
            finally:
                self._sock = None

    # ------------------------------------------------------------------ allocation
    def allocate(self, now: float, request: Request, snapshots: Sequence[CarSnapshot]) -> Optional[Assignment]:
        line = format_alloc(request, snapshots)
        try:
            reply = self._exchange(line)
        except (OSError, ConnectionError):
            self._connect()  # one reconnect attempt: the device keeps no per-request state
            reply = self._exchange(line)
        if reply.startswith("ERR"):
            raise ProtocolError(f"device error: {reply}")
        res = parse_res(reply)
        if res.req_id != request.req_id:
            raise ProtocolError(f"reply for request {res.req_id}, expected {request.req_id}")
        if res.micros is not None:
            self.device_micros.append(res.micros)
        return res.assignment
