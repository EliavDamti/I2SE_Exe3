<div align="center">

# Smart Elevator System

**End-to-end design of a destination-dispatch elevator allocator**
*I2SE — Exercise 3*

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![C++](https://img.shields.io/badge/C%2B%2B-ESP32-00599C?logo=cplusplus&logoColor=white)
![Tests](https://img.shields.io/badge/tests-100%2B-brightgreen)
![Journey time](https://img.shields.io/badge/avg%20journey%20time-%E2%88%9233%25%20to%20%E2%88%9242%25-success)

[Quick start](#-quick-start) ·
[Assignment map](#-the-assignment-item-by-item) ·
[How it works](#-how-it-works) ·
[Results](docs/08-results.md) ·
[Sprints](docs/SPRINTS.md)

</div>

---

## Overview

Passengers enter their **destination** at a kiosk, and the system decides which car serves them. This repository contains the whole path from problem statement to hardware:

| | |
|---|---|
| **Design** | Problem definition, UML, algorithm, parameters and test strategy |
| **Allocator** | Marginal-cost insertion that minimises total time from call to arrival |
| **Simulator** | Physics, doors, capacity and parking, with a traffic generator and a web GUI |
| **Firmware** | The same allocator as portable C++ on an ESP32, driven by the PC simulator over Wi-Fi |

The work was done in eight sprints (see [docs/SPRINTS.md](docs/SPRINTS.md) and the logs in [docs/sprints/](docs/sprints/)).

> **Headline result:** on four traffic scenarios the allocator cuts the average journey time by **33–42 %** compared with the classic "nearest car" rule. Details in [docs/08-results.md](docs/08-results.md).

## Quick start

```bash
pip install -e ".[dev]"      # or run `python -m elevator_sim` from the repo root (no dependencies)
```

| Goal | Command |
|------|---------|
| Web GUI (http://127.0.0.1:48721) | `python -m elevator_sim serve` |
| Generate a request list | `python -m elevator_sim generate -c config/default.json -o requests.csv` |
| Run a simulation | `python -m elevator_sim run -c config/default.json -r requests.csv -o out/` |
| Compare all allocators | `python -m elevator_sim compare -c config/default.json` |
| Run the tests | `python -m pytest` |

A run writes `allocation.csv`, `stops.csv`, `metrics.json` and `replay.json` to the output folder.

### ESP32 / dispatcher over the network

Full details in [docs/07-esp32-firmware.md](docs/07-esp32-firmware.md).

```bash
# Host build of the firmware code, acting as an ESP32 emulator
make -C firmware/native && firmware/native/build/esp_emulator --port 5055 &

# Every allocation decision is taken by the C++ dispatcher
python -m elevator_sim run -a esp32 --host 127.0.0.1 --port 5055

# Real board (then use --host 192.168.4.1)
cd firmware && pio run -t upload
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
| 7 | Time-based request list and generator | [format](docs/05-simulation-parameters.md#time-based-request-list-todo-7), `elevator_sim/traffic.py`, `examples/` |
| 8 | Simulation and output GUI | `elevator_sim/{elevator,building,simulator}.py`, `elevator_sim/server.py`, `web/` |
| 9 | Testing strategy | [docs/06-testing-strategy.md](docs/06-testing-strategy.md), `tests/` |
| 10 | Output format (request list and allocation, a line per stop) | `allocation.csv`, `stops.csv` ([formats](docs/03-low-level-design.md#34-data-formats)) |
| 11 | Allocation on an ESP32 connected to the PC simulator | `firmware/`, [docs/07-esp32-firmware.md](docs/07-esp32-firmware.md) |
| 12 | Conclusion and results | [docs/08-results.md](docs/08-results.md), `scripts/run_experiments.py` |

## How it works

1. A passenger enters a **destination** at the kiosk, producing a request `(src, dst)`.
2. The dispatcher tries **every car** and **every way of inserting** the pickup and drop into that car's stop sequence.
3. A kinematic cost model estimates how much the total journey time would grow: the new passenger's plus the delay of everyone already assigned.
4. The **cheapest option** wins. Grouping people with equal or adjacent floors emerges naturally, because a shared stop costs only a few seconds.
5. **Idle cars** are parked where the learned traffic pattern says the next call will come from.

Everything (building, cars, traffic phases, weights) comes from a single JSON file.

## Repository layout

```
config/          Simulation JSON files (default, small, morning_rush, lunch, down_peak)
elevator_sim/    Python package: config, traffic, planner (the algorithm), elevator,
                 building, simulator, allocators, parking, server + web GUI
firmware/        ESP32 project (PlatformIO): lib/dispatcher (portable C++),
                 src/main.cpp, native/ (host emulator)
tests/           pytest suite: unit, invariants, benchmarks, GUI API, C++ conformance, TCP link
scripts/         run_experiments.py, reproduces every number in the results document
examples/        Example request lists and outputs
docs/            Design documents, sprint logs, results
```

## Limitations

- An assignment is not revisited once made, and the cost model knows nothing about future calls (only the adaptive parking is predictive).
- Homogeneous cars, all floors served by all cars, one passenger per request.
- The firmware compiles for the ESP32 and the identical code was verified on the PC through the TCP emulator, but it was not run on physical hardware.
