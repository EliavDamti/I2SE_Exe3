# 2. High-level design (ToDo 3)

The requirement is to **simulate** the best allocation method on a PC *and* to run the very same method on
a microcontroller (ESP32). The architecture is therefore built around one idea:

> The *dispatcher* (allocation brain) is a small, stateless, dependency-free component with a narrow
> interface: *"here is the state of all cars and a new request - tell me which car and where to insert it"*.
> It exists twice (Python reference, portable C++), and everything else is replaceable around it.

## 2.1 Component view

```mermaid
flowchart LR
  subgraph PC["PC - simulation environment (Python)"]
    CFG[(simulation.json)]
    GEN[Traffic generator]
    REQ[(requests.csv<br/>time,src,dst)]
    SIM[Simulator<br/>Building + Cars physics]
    ALG[Allocator interface]
    PY[Python dispatcher<br/>planner.py]
    BASE[Baselines<br/>nearest, round-robin, ...]
    RMT[Remote allocator<br/>TCP client]
    PARK[Parking policy]
    MET[Metrics + writers]
    OUT[(allocation.csv<br/>stops.csv<br/>metrics.json<br/>replay.json)]
    GUI[Web GUI<br/>server.py + browser]
  end
  subgraph MCU["ESP32 firmware (C++)"]
    NET[Wi-Fi TCP server]
    PROTO[Line protocol parser]
    CPP[C++ dispatcher<br/>dispatcher.h]
  end
  CFG --> GEN --> REQ --> SIM
  CFG --> SIM
  SIM <--> ALG
  ALG --- PY
  ALG --- BASE
  ALG --- RMT
  SIM --> PARK
  RMT <-- "Wi-Fi: ALLOC / RES" --> NET --> PROTO --> CPP
  SIM --> MET --> OUT --> GUI
  CFG --> GUI
```

## 2.2 Components and responsibilities

| Component | Where | Responsibility |
|-----------|-------|----------------|
| **Simulation config** (`config/*.json`) | shared | All parameters of building, cars, traffic, allocation, GUI. Single source of truth. |
| **Traffic generator** | PC | Turns `traffic` section into a time-ordered request list (`time,src,dst`). Deterministic by seed. |
| **Simulator (Building + Car)** | PC | Discrete-time physics (speed/accel/doors/transfer), waiting queues per floor, applies allocator decisions, records everything. |
| **Allocator interface** | PC | `allocate(now, request, car_snapshots) -> Assignment`. Plug-in point. |
| **Dispatcher (planner)** | PC *and* ESP32 | Marginal-cost insertion (see [04](04-allocation-method.md)). Pure function of its inputs. |
| **Baseline allocators** | PC | Nearest-car, round-robin, random, least-loaded; used as reference for the optimisation claim. |
| **Parking policy** | PC | Where idle cars wait (stay / lobby / spread / adaptive-to-traffic). |
| **Remote allocator** | PC | Same interface, but forwards each decision to the ESP32 over TCP. |
| **Protocol** | both | Human-readable one-line-per-message text protocol (`HELLO`, `CFG`, `ALLOC`/`RES`). |
| **Metrics / writers** | PC | KPIs, `allocation.csv`, `stops.csv`, `replay.json`. |
| **Web GUI** | PC | Visualises building, cars, queues; runs experiments; compares allocators. |

## 2.3 Mapping to the "smart elevator" features of the assignment

| Feature | Realisation |
|---------|-------------|
| Destination dispatch | The request carries `(src, dst)`; the planner groups passengers with equal/adjacent floors by inserting their stops into the same car's plan (zero marginal cost for a shared stop). |
| Sensors and real-time monitoring | Real cabin: load cell (weight -> passenger count), IMU (vibration), encoder/limit switches (position/speed), IR curtain (door obstruction) feed a *car controller* which publishes `CarSnapshot` (pos, vel, phase, load). In the simulator `Elevator.snapshot()` plays this role; the wire format is the `E ...` record of the `ALLOC` message. |
| AI / traffic algorithms | (a) cost-based online optimisation of every call, (b) *adaptive parking*: an exponentially-forgetting histogram of recent call origins (learned traffic pattern) decides where idle cars wait; rush-hour patterns (up-peak/lunch/down-peak) are reproduced by the traffic generator. |

## 2.4 Deployment views

**Simulation only (PC):** `generator -> simulator(allocator = python) -> outputs/GUI`.

**Hardware-in-the-loop:** the simulator plays the *building* (cars, passengers); the ESP32 is the *group controller*.
For every call the PC sends the call plus a snapshot of all cars; the ESP32 returns the chosen car and stop positions.

```mermaid
sequenceDiagram
  participant S as PC Simulator
  participant E as ESP32 dispatcher
  S->>E: HELLO
  E-->>S: OK ELEVDISPATCH 1 ...
  S->>E: CFG floors=.. vmax=.. cap=..
  E-->>S: OK
  loop every call (t, src, dst)
    S->>E: ALLOC req src dst M (E id pos vel phase rem load n stops...)...
    E-->>S: RES req car pickup_idx drop_idx cost
    S->>S: insert stops into chosen car's plan
  end
```

The ESP32 is intentionally **stateless** between calls (the PC sends the snapshot each time). This makes it robust to
reconnects/reboots, trivially testable, and allows the same firmware to be driven by real car controllers later.
Link: Wi-Fi/TCP (station mode, or its own access point `ELEV-DISPATCH` so no router is needed). BLE would carry the same
one-line messages in a GATT characteristic; we chose Wi-Fi for MTU/throughput reasons (snapshot messages are 0.5-3 kB).

## 2.5 Key design decisions

1. **Stateless dispatcher with explicit snapshot** - identical behaviour in Python and C++, easy conformance testing.
2. **Time-stepped simulation with real kinematics** - needed to model "a car can only stop where it can brake", which makes the
   difference between a toy and a believable dispatcher.
3. **Baselines share the in-car insertion logic** - the comparison measures only the quality of *car selection*, which is the
   thing the assignment asks to optimise.
4. **Text protocol** - debuggable with `nc`, no JSON library needed on the MCU.
5. **Everything driven by one JSON** - reproducibility (seeded) and agreement across the class.
