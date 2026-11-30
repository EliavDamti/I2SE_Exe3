# Sprint plan - Smart Elevator System (I2SE Ex3)

The assignment (12 ToDo items) is delivered in eight short sprints. Each sprint has a goal,
a backlog (mapped to the ToDo numbers of the assignment), a "definition of done" and ends
with its own git commit/tag-able state, so the history of the repository reads as the
history of the project.

| Sprint | Goal | ToDo items | Main deliverables |
|-------:|------|-----------|-------------------|
| 1 | Foundation and problem definition | 1, 2 | Repo skeleton, [problem definition](01-problem-definition.md), sprint plan |
| 2 | System architecture | 3, 4 | [High-level](02-high-level-design.md) and [low-level](03-low-level-design.md) design |
| 3 | Allocation method and parameters | 5, 6 | [Allocation design](04-allocation-method.md), [parameter spec](05-simulation-parameters.md), `config/*.json`, core planner in Python |
| 4 | Time-based requests | 7 | Request-list format, traffic auto-generator (`elevator-sim generate`) |
| 5 | Simulator core + outputs + tests | 8 (engine), 9, 10 | Physics/elevator state machine, building loop, baselines, CSV outputs, [test strategy](06-testing-strategy.md) and test-suite |
| 6 | Simulation GUI | 8 (GUI) | Web GUI: live animation, comparison of allocators, parameter editor |
| 7 | ESP32 dispatcher | 11 | Portable C++ dispatcher, ESP32 firmware (Wi-Fi), PC link, host emulator, conformance tests ([doc](07-esp32-firmware.md)) |
| 8 | Evaluation and conclusion | 12 | Experiments over scenarios (`scripts/run_experiments.py`), [results](08-results.md), final README |

## Working agreements

* Definition of done for every sprint: code + tests green (`python -m pytest`), docs updated, committed.
* One source of truth for the algorithm's *semantics* is `docs/04-allocation-method.md`; the Python
  (`elevator_sim/planner.py`) and C++ (`firmware/lib/dispatcher/`) implementations must agree and a
  conformance test enforces this.
* The simulation parameter file (JSON) is the only way to configure a run - the generator, the simulator,
  the GUI and the ESP link all consume the same file.

## Sprint log

Each sprint's outcome is recorded in [`docs/sprints/`](sprints/).
