# Sprint 6 - Simulation GUI

**Goal:** an output GUI for the allocation, plus a way to experiment with parameters (design is open per the assignment).

| Backlog item | ToDo | Status |
|--------------|------|--------|
| Stdlib HTTP server + JSON API (`/api/run`, `/api/compare`, `/api/generate`, `/api/presets`) with input validation and clear error messages | 8 | done |
| Animated building view: shafts, cars (load, door opening), planned stops as markers, waiting passengers coloured by the car they were assigned to with their destination floor | 8 | done |
| Playback: play/pause, scrubbing, speed 1x-60x, waiting-people sparkline | 8 | done |
| Live KPIs and "kiosk display" feed of the most recent calls (`floor a -> b : Car n`) | 8 | done |
| Parameter editor (quick form + full JSON), request-list upload, traffic intensity slider | 8 | done |
| Results panel + downloads (`allocation.csv`, `stops.csv`, `requests.csv`); allocator comparison with bars and table | 8, 10 | done |
| API tests | - | done |

**Manual GUI test findings and fixes**

* The "empty state" overlay stayed on top of the canvas (`[hidden]` was overridden by `display:flex`) -> fixed.
* Stale comparison panel after changing scenario -> hidden on change.
* Error banner scrolled out of view / hid under the sticky header -> sticky below the header and the page scrolls to the top on error.
* Building drawing did not use the available width and the passenger dots were tiny -> responsive layout.

Run it: `python -m elevator_sim serve` -> http://127.0.0.1:48721.
