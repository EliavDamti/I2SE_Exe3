# 7. ESP32 implementation and PC link (ToDo 11)

The allocation method of [04](04-allocation-method.md) runs on an ESP32 as a **dispatch server**. The PC simulator plays the
building (cars, passengers, physics); for every call it sends `(src, dst)` plus the state of the cars to the ESP32 over Wi-Fi and
receives the chosen car and the positions of the new stops in that car's plan.

```
 PC simulator ──(Wi-Fi / TCP, one text line per message)──▶ ESP32  Session ▶ Planner (marginal-cost insertion)
              ◀────────────── RES <req> <car> <i> <j> <cost> us=<n> ──────────
```

## 7.1 Code layout

| Path | Content |
|------|---------|
| `firmware/lib/dispatcher/dispatcher.h` | `elev::Planner` - kinematics, plan cost model, insertion. C++11, header-only, **no heap, no Arduino/STL**. |
| `firmware/lib/dispatcher/protocol.h` | `elev::Session` - parses `HELLO/PING/CFG/ALLOC/QUIT`, builds replies. Pure functions of text lines. |
| `firmware/src/main.cpp` | Arduino-ESP32 glue: Wi-Fi bring-up (station or own access point), TCP server on port 5055, LED blink per request. |
| `firmware/platformio.ini` | Build config (`pio run`). |
| `firmware/include/secrets.example.h` | Optional Wi-Fi credentials (copy to `secrets.h`, git-ignored). |
| `firmware/native/emulator.cpp` | **Host build** of the same `Session` code: `--stdio` (conformance tests) and `--port` (TCP server identical to the firmware). |
| `elevator_sim/protocol.py`, `allocators/remote.py` | PC side: message formatting, `RemoteAllocator` (`allocation.algorithm = "esp32"`). |

Because `dispatcher.h`/`protocol.h` are compiled unchanged for both targets, everything that is tested on the PC through the emulator
holds for the microcontroller (what differs is only `main.cpp`: Wi-Fi and LED).

## 7.2 Protocol

ASCII, one message per line (`\n`), request/response. Floats are sent with full precision so that PC and device compute on identical numbers.

| Message | Reply | Meaning |
|---------|-------|---------|
| `HELLO` | `OK ELEVDISPATCH 1 <max_cars> <max_stops>` | handshake and capacity of the device (16 cars, 64 stops) |
| `PING` | `PONG` | liveness |
| `CFG floors=20 h=3.0 vmax=2.5 acc=1.0 dopen=2.0 dclose=2.0 pax=1.0 cap=8 wnew=1.0 wold=1.0 maxstops=24` | `OK` / `ERR <why>` | building/car/weight parameters (from the simulation JSON) |
| `ALLOC <req> <src> <dst> <M>` followed by `M` car records | `RES <req> <car\|-1> <pickup_idx> <drop_idx> <cost> us=<micros>` | the allocation request |
| `QUIT` | `BYE` | close |

Car record: `E <id> <pos_floors> <vel_mps> <phase> <rem_s> <load> <n> <stop>...` with `phase` 0 idle, 1 moving, 2 doors, 3 closing and
`<stop>` = `P<floor>:<req>` or `D<floor>:<req>`. `car = -1` means no car can take the request now (all plans full) - the PC retries later.
`us=` is the decision time measured **on the device** with `micros()`.

Example (two idle cars, call from floor 0 to 5):

```
> ALLOC 1 0 5 2 E 0 0.0 0.0 0 0.0 0 0 E 1 10.0 0.0 0 0.0 0 0
< RES 1 0 0 0 16.500000000 us=1
```

Robustness: malformed lines get `ERR ...` (never a crash; unit-tested with bad input), an over-long line is rejected, a new TCP client replaces the old one, the
device holds **no per-request state** so the PC can simply reconnect (the `RemoteAllocator` retries once automatically). The PC refuses to run a scenario
that does not fit the device (`> 16 cars`, `max_plan_stops > 64`).

## 7.3 Running it

**Without hardware (host emulator, exact same protocol code)**

```bash
make -C firmware/native
firmware/native/build/esp_emulator --port 5055 &
python -m elevator_sim run -c config/default.json -a esp32 --host 127.0.0.1 --port 5055
```

**With an ESP32**

```bash
pip install platformio
cd firmware
pio run -t upload                 # build and flash
pio device monitor                # shows the IP address and every ALLOC -> RES
```

* No `secrets.h`: the board opens the access point `ELEV-DISPATCH` (its password is derived from the board's MAC and printed on the serial console, or set `AP_PASS` in `secrets.h`); join it from the PC and use host `192.168.4.1`.
* With `include/secrets.h` (`WIFI_SSID`, `WIFI_PASS`): the board joins your network; use the IP printed on the serial monitor. If joining fails it falls back to the access point.

```bash
python -m elevator_sim run -c config/default.json -a esp32 --host 192.168.4.1
# or in the GUI: start it with `python -m elevator_sim serve --allow-esp32` (the device address comes from allocation.remote in the served config; the GUI cannot change it)
```

The run then uses the ESP32 for **every** allocation decision; `metrics.json` contains the round-trip latency (`alloc_latency_ms`).

**BLE instead of Wi-Fi.** The messages are short text lines, so they can be carried by a BLE GATT characteristic (write = request, notify = reply) without changing `Session`;
we implemented Wi-Fi because the largest messages (16 cars with long plans, ~9 kB) exceed what a BLE MTU carries conveniently.

## 7.4 Verification

| Check | Result |
|-------|--------|
| `pio run` (esp32dev, Arduino core 3.x) | builds; RAM 26% (86 kB of 320 kB, mostly the static line/car buffers), flash 69% (905 kB; mostly Wi-Fi stack) |
| Conformance C++ vs Python (`tests/test_conformance.py`, 12 seeds x 150 random states, random parameters, moving/idle/doors/closing cars, weights, capacities, plan limits) | identical car and insertion positions, cost within 1e-6 |
| Bad-input handling | all malformed messages answered with `ERR` |
| Full simulation through the TCP emulator (`tests/test_remote.py`) | request-by-request identical result to the local run (same cars, same pickup/drop times) |
| Reconnect after a dropped connection, wrong service on the port, device too small for the scenario, device unreachable (GUI shows an error) | tested |

**Timing.** The decision time on the device is reported in every reply (`us=`). Measured on the host build (x86-64): mean 3 us / max 23 us per request on the default scenario
(4 cars, plans of a few stops); 0.1 ms for 4 cars with 11-stop plans; worst case (16 cars, 62-stop plans) 7.6 ms. An ESP32 (240 MHz, software `double` arithmetic)
is expected to be roughly two orders of magnitude slower than the host, i.e. well below 10 ms for realistic loads - this is why
`max_plan_stops` defaults to 24. *These ESP32 figures are an estimate: the firmware was compiled for the ESP32 and the identical code was verified on the PC,
but it was not run on physical hardware in this project.* The `us=` field makes the measurement a one-liner once a board is attached.

## 7.5 Hardware notes (real deployment)

* Car controller per cabin (ESP32/MCU): encoder/limit switches -> `pos`, `vel`; load cell + HX711 -> `load`; door state -> `phase`; IR curtain -> door-obstruction (extends `rem`).
  It sends its `E ...` record to the group controller; the group controller keeps the plan per car and calls the dispatcher for each kiosk request.
* The dispatcher is deliberately stateless so one ESP32 can serve as the group controller *or* run in each cabin with replicated state.
* Safety functions (overspeed, door interlocks) must stay in the certified car controller; the dispatcher only decides *which car*.
