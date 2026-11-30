# Sprint 2 - System architecture

**Goal:** agree on the architecture before writing the algorithm and simulator.

| Backlog item | ToDo | Status |
|--------------|------|--------|
| High-level design: components, data flow, PC/MCU split, deployment views | 3 | done |
| Low-level design: classes, public methods, parameters, state machine, data formats | 4 | done |

**Outcome:** [02-high-level-design.md](../02-high-level-design.md), [03-low-level-design.md](../03-low-level-design.md).

**Decisions**

* Stateless dispatcher with an explicit car snapshot as input (same in Python and C++).
* Baselines reuse the in-car insertion so the comparison isolates *car selection*.
* ESP32 is reached over Wi-Fi TCP with a text protocol; BLE would carry the same lines.
