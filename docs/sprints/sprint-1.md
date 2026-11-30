# Sprint 1 - Foundation and problem definition

**Goal:** a repository and an unambiguous definition of the problem we are going to solve.

| Backlog item | ToDo | Status |
|--------------|------|--------|
| Create repository skeleton (layout, `.gitignore`, README) | 1 | done |
| Define the optimisation problem: model, objective, constraints, assumptions, KPIs | 2 | done |
| Write the sprint plan | - | done |

**Outcome:** [docs/01-problem-definition.md](../01-problem-definition.md), [docs/SPRINTS.md](../SPRINTS.md).

**Retrospective / decisions**

* Objective = *journey time* (call -> arrival at destination), exactly as in the assignment text.
* Python for simulator + GUI (fast iteration, easy testing), portable C++ for the ESP32 allocator.
  Both must implement the same allocation semantics, enforced by a conformance test (Sprint 7).
