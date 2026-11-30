# Sprint 4 - Time-based requests

**Goal:** a defined request-list format and an auto-generator driven by the simulation JSON.

| Backlog item | ToDo | Status |
|--------------|------|--------|
| Request-list format `time,src,dst` (CSV/JSON reader with validation) | 7 | done |
| Traffic generator: Poisson phases, up/down/inter mix, uniform/Zipf floor popularity, independent per-phase RNG streams | 7 | done |
| CLI `elevator-sim generate`, `check-config` | 7 | done |
| Example request lists in `examples/` | 7 | done |
| Tests: determinism, rate, mix, independence of phases, round trip, bad input | - | done |

**Outcome:** `elevator_sim/{traffic,io,cli}.py`, `tests/test_traffic.py`, [format description](../05-simulation-parameters.md#time-based-request-list-todo-7).
