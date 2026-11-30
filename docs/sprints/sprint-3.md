# Sprint 3 - Allocation method and parameters

**Goal:** design the allocation method and agree the parameter file; implement the algorithmic core in Python.

| Backlog item | ToDo | Status |
|--------------|------|--------|
| Cost model + marginal-cost insertion ([04](../04-allocation-method.md)) | 5 | done |
| Kinematics (trapezoidal profile, braking constraint) | 5 | done |
| JSON parameter specification ([05](../05-simulation-parameters.md)), typed loader with validation | 6 | done |
| Scenario files in `config/` | 6 | done |
| Unit tests: config, kinematics, planner (hand-computed cost, brute-force optimality, capacity, braking, weights) | - | done |

**Outcome:** `elevator_sim/{config,model,kinematics,planner}.py`, `config/*.json`, `tests/test_config.py`, `tests/test_planner.py`.

**Decisions**

* Cost = sum of journey times; weights `w_new`, `w_existing` expose the selfish/fair trade-off.
* The snapshot contains only what a real car controller can sense (position, speed, door phase, load, plan).
