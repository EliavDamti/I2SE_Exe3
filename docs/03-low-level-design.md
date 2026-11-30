# 3. Low-level design (ToDo 4)

Python package `elevator_sim/`, C++ header `firmware/lib/dispatcher/`. Class names and fields are the same
in both worlds where it makes sense.

## 3.1 Class diagram

```mermaid
classDiagram
  class SimConfig {
    +BuildingCfg building
    +ElevatorCfg elevators
    +SimulationCfg simulation
    +TrafficCfg traffic
    +AllocationCfg allocation
    +GuiCfg gui
    +load(path) SimConfig
    +validate()
    +to_dict() dict
  }
  class Request { +int req_id +float time +int src +int dst }
  class Stop { +int floor +str kind  +int req_id }
  class CarSnapshot {
    +int car_id +float pos +float vel
    +Phase phase +float rem +int load
    +list~Stop~ stops
  }
  class Assignment { +int car_id +int pickup_idx +int drop_idx +float cost }
  class Kinematics {
    +travel_time(floors, v0) float
    +first_stoppable_floor(pos, vel) int
  }
  class Planner {
    +evaluate(snapshot, stops) Evaluation
    +best_insertion(snapshot, request) Assignment
    +car_cost(snapshot, request) 
  }
  class Allocator { <<abstract>> +allocate(now, request, snapshots) Assignment }
  class InsertionAllocator
  class NearestCarAllocator
  class RoundRobinAllocator
  class RandomAllocator
  class LeastLoadedAllocator
  class RemoteAllocator { +connect(host, port) +close() }
  class Elevator {
    +int car_id
    +Phase phase
    +step(dt, now)
    +snapshot() CarSnapshot
    +apply(assignment, request)
    +is_idle() bool
  }
  class Building {
    +list~Elevator~ cars
    +dict waiting
    +submit(request, now)
    +step(dt, now)
  }
  class ParkingPolicy { <<abstract>> +choose_floor(car, cars, now) int }
  class Simulator { +run(requests) SimResult }
  class TrafficGenerator { +generate() list~Request~ }
  class SimResult { +requests +stops +metrics +frames }

  SimConfig o-- Simulator
  Simulator *-- Building
  Simulator --> Allocator
  Simulator --> ParkingPolicy
  Building *-- Elevator
  Elevator ..> CarSnapshot
  Allocator <|-- InsertionAllocator
  Allocator <|-- NearestCarAllocator
  Allocator <|-- RoundRobinAllocator
  Allocator <|-- RandomAllocator
  Allocator <|-- LeastLoadedAllocator
  Allocator <|-- RemoteAllocator
  InsertionAllocator --> Planner
  NearestCarAllocator --> Planner
  Planner --> Kinematics
  Planner ..> Assignment
  TrafficGenerator ..> Request
  Simulator ..> SimResult
```

## 3.2 Classes: public API and parameters

### `SimConfig` (`config.py`)
Typed view of the JSON file ([05-simulation-parameters.md](05-simulation-parameters.md)).
`SimConfig.load(path)`, `SimConfig.from_dict(d)`, `.to_dict()`, `.validate()` (raises `ConfigError` with a precise path
such as `elevators.capacity`). Missing keys take defaults.

### `Request`, `Stop`, `CarSnapshot`, `Assignment` (`model.py`)
Immutable value objects (dataclasses).
* `Request(req_id, time, src, dst)` - one call (time in seconds, floors as ints).
* `Stop(floor, kind, req_id)` - `kind` is `"P"` (pickup) or `"D"` (drop).
* `CarSnapshot(car_id, pos, vel, phase, rem, load, stops)` - what the dispatcher needs to know about a car:
  position in floors (float), velocity in m/s (signed, + is up), phase (`IDLE, MOVING, DOORS, CLOSING`),
  `rem` seconds until doors start closing (`DOORS`) or until the car can depart (`CLOSING`), passengers on board,
  and the ordered list of future stops (does *not* include parking trips).
* `Assignment(car_id, pickup_idx, drop_idx, cost)` - insert pickup before index `pickup_idx` of the car's stop list, then the
  drop before index `drop_idx` of the *original* list (`pickup_idx <= drop_idx`); `cost` = estimated increase of total journey
  time in seconds.

### `Kinematics` (`kinematics.py`)
Constructor: `Kinematics(floor_height, v_max, accel)`.
* `travel_time(floors, v0=0.0)` - time to travel `floors` floors and stop, starting at speed `v0` (trapezoidal/triangular profile).
* `first_stoppable_floor(pos, vel)` - first floor where a moving car can still stop (`ceil/floor` of position plus braking distance).
* `time_to_stop_at(dist_m, v0)` - helper used by both of the above.

### `Planner` (`planner.py`) - the core
Constructor: `Planner(PlannerParams)` where params are floors, floor height, `v_max`, `accel`, door times, transfer time, capacity,
`w_new`, `w_existing`, `max_plan_stops`.
* `evaluate(snapshot, stops) -> Evaluation(feasible, total_time, drop_times)` - simulate the plan with the cost model.
* `best_insertion(snapshot, request) -> Assignment | None` - best feasible `(i, j)` for one car.
* `best_assignment(snapshots, request) -> Assignment | None` - best over all cars (the proposed allocator).

### `Allocator` (`allocators/base.py`)
`allocate(now, request, snapshots) -> Assignment | None`. `None` = nothing feasible now (request stays pending and is retried).
Implementations: `InsertionAllocator` (proposed), `NearestCarAllocator`, `RoundRobinAllocator`, `RandomAllocator(seed)`,
`LeastLoadedAllocator`, `RemoteAllocator(host, port, timeout)`.
`make_allocator(cfg)` is the factory (`allocation.algorithm`).

### `Elevator` (`elevator.py`)
Physical car + local controller.
* Parameters: from `ElevatorCfg` + `BuildingCfg` (speed, acceleration, door/transfer times, capacity, start floor).
* `snapshot()` - sensor read-out as `CarSnapshot`.
* `apply(assignment, request)` - insert the stops into the plan (and discard parking trips).
* `step(dt, now, building)` - advance physics/state machine: `IDLE -> MOVING -> DOORS(opening, transfer) -> CLOSING -> IDLE`.
* `send_to(floor)` - parking trip (no stops, no doors).
* Records: distance travelled, number of door cycles, busy time, event callbacks (`on_stop`, `on_pickup`, `on_drop`).

### `Building` (`building.py`)
Floors with FIFO waiting queues and the set of cars.
* `submit(request, now)` - passenger appears at `src`, allocator is queried, the chosen car gets the stops. If nothing is feasible the
  request goes to `pending`.
* `step(dt, now)` - retry pending calls, step all cars, trigger parking policy for cars that just became idle.

### `ParkingPolicy` (`parking.py`)
`choose_floor(car, cars, now) -> int | None`. Implementations: `StayPolicy`, `LobbyPolicy`, `SpreadPolicy`, `AdaptivePolicy`
(learns from `observe(request)`).

### `Simulator` (`simulator.py`)
`Simulator(config, allocator=None).run(requests) -> SimResult`. Loop: inject due requests, step the building, record frames
at `gui.frame_interval_s`, skip idle time, drain until all passengers are delivered (`simulation.drain`).

### `SimResult` (`simulator.py`) / `metrics.py`
`requests` (per-request outcome), `stops` (one record per car stop), `events`, `frames`, `metrics` (see KPIs in
[01](01-problem-definition.md)). Writers: `write_allocation_csv`, `write_stops_csv`, `write_metrics`, `write_replay`.

### `TrafficGenerator` (`traffic.py`)
`TrafficGenerator(config.traffic, config.building, config.simulation).generate() -> list[Request]`.
Non-homogeneous Poisson arrivals by phase; per-phase mix of *up-peak*, *down-peak*, *inter-floor* trips; floor popularity.

### `io.py`
`read_requests(path)`, `write_requests(path, requests)` for the `time,src,dst` CSV (also reads JSON).

### C++ side (`firmware/lib/dispatcher/`)
* `dispatcher.h`: `struct Params`, `struct Stop`, `struct Car`, `class Planner { evaluate(); best_insertion(); allocate(); }` - fixed-size arrays,
  no heap, no Arduino dependency.
* `protocol.h`: `class Session { handle_line(const char* line, char* out, size_t cap) }` - parses `HELLO/CFG/ALLOC/PING`, builds `OK/RES/ERR`.
* `src/main.cpp`: Wi-Fi bring-up + TCP server that feeds lines into `Session`.

## 3.3 State machine of a car

```mermaid
stateDiagram-v2
  [*] --> IDLE
  IDLE --> MOVING: plan or parking target set
  IDLE --> OPENING: head stop on current floor
  MOVING --> OPENING: arrived, head stop here
  MOVING --> IDLE: arrived at parking floor
  OPENING --> TRANSFER: doors open
  TRANSFER --> TRANSFER: next passenger / extra stop on same floor
  TRANSFER --> CLOSING: nothing left to transfer
  CLOSING --> IDLE: doors closed
```
(`OPENING`+`TRANSFER` are reported as phase `DOORS` in the snapshot; the doors can still accept more
passengers at the same floor, `CLOSING` cannot be interrupted.)

## 3.4 Data formats

* **Request list**: `time,src,dst` (CSV).
* **Allocation output**: `time,src,dst,elevator_id,pickup_time,dropoff_time,wait_s,ride_s,journey_s`.
* **Stops output**: `time,elevator_id,floor,pickups,drops,load_after` (one line per car stop; `pickups`/`drops` are space-separated request ids = line numbers of the request list).
* **Config**: JSON ([05](05-simulation-parameters.md)).
* **ESP protocol**: see [07-esp32-firmware.md](07-esp32-firmware.md).
