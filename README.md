# Smart Elevator System - end-to-end design (I2SE Ex3)

A destination-dispatch elevator allocation system, designed end to end:

* **problem definition and design documents** (UML, algorithm, parameters, test strategy),
* an **allocation method** (marginal-cost insertion) that minimises the total time from call to arrival,
* a complete **simulator** (physics, doors, capacity, parking) with a **traffic generator** and a **web GUI**,
* the same allocator as portable **C++ on an ESP32**, driven by the PC simulator over Wi-Fi.

The work was done in eight sprints - see [docs/SPRINTS.md](docs/SPRINTS.md) and the per-sprint logs in [docs/sprints/](docs/sprints/).
Headline result: on four traffic scenarios the proposed allocator cuts the average journey time by **33-42 %** against the classic "nearest car" rule
(see [docs/08-results.md](docs/08-results.md)).

## Quick start

```bash
pip install -e ".[dev]"            # or just use `python -m elevator_sim` from the repo root (no dependencies)

python -m elevator_sim serve       # web GUI -> http://127.0.0.1:48721
python -m elevator_sim generate -c config/default.json -o requests.csv       # time-based request list
python -m elevator_sim run -c config/default.json -r requests.csv -o out/    # allocation.csv, stops.csv, metrics.json, replay.json
python -m elevator_sim compare -c config/default.json                        # all allocators on the same requests

python -m pytest                   # 100+ tests (unit, invariants, benchmarks, GUI API, C++ conformance, TCP link)
```

ESP32 / dispatcher over the network (details in [docs/07-esp32-firmware.md](docs/07-esp32-firmware.md)):

```bash
make -C firmware/native && firmware/native/build/esp_emulator --port 5055 &      # host build of the firmware code
python -m elevator_sim run -a esp32 --host 127.0.0.1 --port 5055                  # every decision is taken by the C++ dispatcher
cd firmware && pio run -t upload                                                  # real board (then --host 192.168.4.1)
```

## The assignment, item by item

| # | ToDo | Where |
|---|------|-------|
| 1 | Construct a repo | this repository; history = sprints |
| 2 | Optimisation problem | [docs/01-problem-definition.md](docs/01-problem-definition.md) |
| 3 | High-level design | [docs/02-high-level-design.md](docs/02-high-level-design.md) |
| 4 | Low-level design (classes, methods, parameters) | [docs/03-low-level-design.md](docs/03-low-level-design.md) |
| 5 | Allocation method | [docs/04-allocation-method.md](docs/04-allocation-method.md), `elevator_sim/planner.py` |
| 6 | Simulation parameters (JSON) | [docs/05-simulation-parameters.md](docs/05-simulation-parameters.md), `config/*.json` |
| 7 | Time-based request list + auto-generator | [format](docs/05-simulation-parameters.md#time-based-request-list-todo-7), `elevator_sim/traffic.py`, `elevator-sim generate`, `examples/` |
| 8 | Simulation + output GUI | `elevator_sim/{elevator,building,simulator}.py`, GUI: `elevator_sim/server.py` + `web/` |
| 9 | Testing strategy | [docs/06-testing-strategy.md](docs/06-testing-strategy.md), `tests/` |
| 10 | Output format (request list + allocation, a line per stop) | `allocation.csv` and `stops.csv` written by `elevator-sim run` (formats in [03](docs/03-low-level-design.md#34-data-formats)) |
| 11 | Allocation on an ESP32 connected to the PC simulator | `firmware/`, [docs/07-esp32-firmware.md](docs/07-esp32-firmware.md) |
| 12 | Conclusion / results | [docs/08-results.md](docs/08-results.md), `scripts/run_experiments.py` |

## Repository layout

```
config/            simulation JSON files (default, small, morning_rush, lunch, down_peak)
elevator_sim/      Python package: config, traffic, planner (the algorithm), elevator, building, simulator, allocators, parking, server + web GUI
firmware/          ESP32 project (PlatformIO): lib/dispatcher (portable C++), src/main.cpp, native/ (host emulator)
tests/             pytest suite
scripts/           run_experiments.py - reproduces every number of the results document
examples/          example request lists
docs/              design documents, sprint logs, results
```

## How it works in 60 seconds

Passengers enter their **destination** at the kiosk. For the new request `(src, dst)` the dispatcher tries every car and every way of inserting the pickup
and the drop into that car's stop sequence, estimates with a kinematic cost model how much the total journey time (the new passenger's plus the delay of everyone
already assigned) would grow, and takes the cheapest option. Grouping people with equal or adjacent floors emerges because a shared stop costs only a few seconds.
Idle cars are parked where the learned traffic pattern says the next call will come from. Everything - building, cars, traffic phases, weights - comes from one JSON file.

## Limitations

* The assignment is not revisited after it is made; the cost model knows nothing about future calls (only the adaptive parking is predictive).
* Homogeneous cars, all floors served by all cars, one passenger per request.
* The firmware was compiled for the ESP32 and the identical code verified on the PC through the TCP emulator, but not run on physical hardware here.
