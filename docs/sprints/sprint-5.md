# Sprint 5 - Simulator core, outputs and tests

**Goal:** a complete, tested simulation of a building with elevators and a time-based request list that evaluates allocation methods.

| Backlog item | ToDo | Status |
|--------------|------|--------|
| `Elevator`: closed-form trapezoidal motion, replanning of the target while moving, door/transfer state machine, parking trips | 8 | done |
| `Building`: waiting queues, allocation glue, pending retry, stop/call logs | 8 | done |
| Allocators: proposed insertion + 4 baselines; parking policies (stay/lobby/spread/adaptive) | 8 | done |
| `Simulator` with time skipping during idle periods, frame recording, drain handling | 8 | done |
| KPIs (journey/wait/ride statistics, distance, stops, latency) | 8 | done |
| Outputs: `allocation.csv` (request format + elevator id + times), `stops.csv` (a line per stop with elevator id), `metrics.json`, `replay.json` | 10 | done |
| CLI: `run`, `compare` | 8 | done |
| Test strategy ([06](../06-testing-strategy.md)) and test-suite (74 tests: unit, component, invariants, fidelity, benchmark, output) | 9 | done |

**Bugs found by the tests / during the sprint** (kept as lessons)

* Discrete-time braking logic made cars overshoot their stop -> replaced by a closed-form trajectory that is replanned when the target changes.
  Travel time now equals the planner's closed form exactly.
* Snapshot `load` ignored passengers still queued in the current stop's transfer list -> capacity could be exceeded;
  fixed (`load` = occupancy after the current stop's transfers).

**First results** (default scenario, 378 requests, 4 cars): average journey time `insertion` 53.4 s vs `nearest` 73.9 s,
`round_robin` 76.4 s, `random` 82.3 s.
