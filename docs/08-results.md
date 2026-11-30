# 8. Results and conclusion (ToDo 12)

All numbers are produced by `python scripts/run_experiments.py --seeds 5` (raw CSV in [`docs/results/`](results/)). Every cell is the mean over 5 random
traffic seeds (the same request list is used for every allocator within a seed); `+-` is the standard deviation over seeds. Scenario files are in `config/`
(20 floors, 4 cars of capacity 8, 2.5 m/s, 18-20 requests per minute at peak). The objective is the **average journey time** (call -> arrival at the destination).

## 8.1 Summary

* The proposed **marginal-cost insertion** allocator reduces the average journey time by **33-42 %** compared with the classic *nearest car* rule on the four scenarios,
  and by 34-43 % compared with round-robin / random / least-loaded. It wins in **20 of 20** paired runs.
* The gain is even larger for the **tail**: the 95th-percentile journey time drops by 40-50 %, the worst journey by 34-51 % and the average *waiting* time by 34-51 %.
  The cars make 7-16 % fewer stops (grouping works) and drive 9-15 % more distance (-3 % in the morning rush), i.e. the algorithm trades some travel for fewer, fuller stops.
* **Parking** matters only when cars are idle. At light traffic the adaptive policy, which learns the origin pattern, matches the best fixed policy in every regime
  (up-peak: lobby, down-peak: spread, lunch: indifferent) and is 25 % (up-peak) / 14 % (down-peak) better than "stay where you are".
* **The cost weights matter**: ignoring the delay imposed on already-assigned passengers (`w_existing = 0`) is catastrophic (average 1035 s - the system starves passengers);
  weights above 1 trade average for tail (higher `w_existing` lowers the maximum journey from 174 s to 158 s at the price of +40 % average).
* The system is **capacity-limited, not algorithm-limited** beyond ~1.25x of the default load; an allocator cannot create seats: at 2x load all allocators are within 7 % of each other.
* The allocator is cheap: 0.18 ms per decision in the Python reference; the C++ twin needs ~3 us on a PC and, by estimate, a few milliseconds on an ESP32.
* The **ESP32 (C++) dispatcher is functionally identical** to the Python reference: thousands of random states give the same decisions and a complete 10-minute simulation
  driven through the TCP link produces exactly the same pickup/drop times as the local run.

## 8.2 Detailed results

### 1. Allocators on the four scenarios (average journey time, s)

| scenario | insertion | nearest | least_loaded | round_robin | random | insertion vs nearest |
|---|---:|---:|---:|---:|---:|---:|
| default | 58.5 +- 3.4 | 87.7 +- 8.6 | 85.4 +- 6.3 | 88.8 +- 9.1 | 98.1 +- 6.6 | 33% |
| morning_rush | 92.5 +- 10.9 | 145.5 +- 12.8 | 142.8 +- 19.2 | 147.5 +- 15.4 | 148.4 +- 18.1 | 36% |
| lunch | 42.6 +- 2.1 | 63.6 +- 2.3 | 69.3 +- 0.6 | 72.2 +- 4.1 | 75.2 +- 1.5 | 33% |
| down_peak | 67.0 +- 2.0 | 115.1 +- 9.0 | 113.9 +- 5.7 | 114.5 +- 8.4 | 118.5 +- 3.5 | 42% |

Secondary KPIs (mean over seeds):

| scenario | algorithm | p95 journey | max journey | avg wait | avg ride | distance (m) | stops |
|---|---:|---:|---:|---:|---:|---:|---:|
| default | insertion | 111.82 | 174.33 | 28.09 | 30.44 | 7628 | 492 |
| default | nearest | 196.13 | 342.03 | 50.36 | 37.32 | 6629 | 529 |
| morning_rush | insertion | 151.92 | 205.14 | 54.78 | 37.7 | 4055 | 270 |
| morning_rush | nearest | 251.23 | 309.2 | 101.99 | 43.46 | 4194 | 323 |
| lunch | insertion | 90.36 | 194.07 | 22.18 | 20.43 | 3339 | 294 |
| lunch | nearest | 180.34 | 363.53 | 33.72 | 29.86 | 2912 | 321 |
| down_peak | insertion | 130.4 | 191.57 | 36.86 | 30.13 | 4048 | 258 |
| down_peak | nearest | 226.93 | 389.43 | 75.74 | 39.33 | 3703 | 285 |

Insertion beats nearest-car in 20 of 20 paired runs (same requests).

### 2. Idle-car parking policy (insertion allocator, average journey time, s)

| scenario | stay | lobby | spread | adaptive |
|---|---:|---:|---:|---:|
| default | 57.9 +- 3.3 | 58.5 +- 4.9 | 58.3 +- 5.5 | 58.5 +- 3.4 |
| morning_rush | 91.9 +- 11.0 | 92.5 +- 10.9 | 89.6 +- 9.8 | 92.5 +- 10.9 |
| lunch | 42.5 +- 2.1 | 42.7 +- 1.9 | 42.4 +- 1.1 | 42.6 +- 2.1 |
| down_peak | 67.0 +- 2.0 | 67.0 +- 2.0 | 68.1 +- 2.1 | 67.0 +- 2.0 |

Same comparison at light traffic (cars are often idle, so the parking policy matters), 4 people/min, one fixed rate for the whole run:

| scenario | stay | lobby | spread | adaptive |
|---|---:|---:|---:|---:|
| morning_rush | 36.1 +- 1.0 | 26.2 +- 1.0 | 31.8 +- 1.0 | 26.9 +- 0.8 |
| down_peak | 36.7 +- 1.4 | 37.1 +- 0.9 | 31.7 +- 1.5 | 31.5 +- 0.9 |
| lunch | 21.1 +- 0.9 | 20.9 +- 0.7 | 21.5 +- 1.4 | 20.9 +- 0.7 |

### 3. Cost weights: new passenger vs. already assigned passengers (default scenario)

| w_existing (w_new = 1) | avg journey | p95 | max |
|---|---:|---:|---:|
| 0.0 | 1035.1 | 3136.2 | 3480.3 |
| 0.5 | 60.2 | 135.5 | 310.2 |
| 1.0 | 58.5 | 111.8 | 174.3 |
| 2.0 | 67.7 | 111.7 | 165.6 |
| 4.0 | 82.8 | 129.0 | 157.8 |

### 4. Traffic intensity (default scenario, average journey time, s)

| intensity | insertion | nearest | round_robin |
|---|---:|---:|---:|
| 0.5x | 35.4 | 42.6 | 45.9 |
| 0.75x | 44.5 | 59.9 | 60.5 |
| 1.0x | 58.5 | 87.7 | 88.8 |
| 1.25x | 95.8 | 153.4 | 148.0 |
| 1.5x | 220.4 | 267.0 | 275.4 |
| 2.0x | 505.0 | 540.7 | 539.1 |

### 5. Number of elevators (default scenario, average journey time, s)

| cars | insertion | nearest |
|---|---:|---:|
| 2 | 528.7 | 540.9 |
| 3 | 135.8 | 180.9 |
| 4 | 58.5 | 87.7 |
| 5 | 45.2 | 64.4 |
| 6 | 38.4 | 51.5 |

### 6. Allocation latency (Python reference, default scenario)

448 requests: mean 0.175 ms, max 0.584 ms per decision (host CPU).



## 8.3 Interpretation

**Why the proposed method wins.** "Nearest car" optimises the *caller's* wait only. Under load it makes cars zig-zag: it sends the nearest car even if that car is full of
people travelling the other way, and it never groups. The insertion cost accounts for the delay imposed on the people already assigned and for the extra stop/door cycle, so it
sends the car for which the *system* loses least - that is what the objective asks for. The effect is largest in the down-peak (42 %) where many passengers share one
destination (the lobby) and grouping is most valuable, and smallest at low load where almost any car is free (0.5x: 17 %).

**Weights.** `w_existing = 1` is the exact objective. `0` (purely selfish) lets plans grow unboundedly and collapses the system; `2-4` protect old passengers (smaller maximum) but waste
capacity. The default is the best average; a building operator who wants a hard guarantee for the worst case can raise `w_existing`.

**Fleet size / load.** With 4 cars the default demand is close to the capacity of the building: going from 4 to 6 cars cuts the journey time by another 34 %,
while with 2 cars nobody can serve the demand (528 s vs 541 s, the queues just grow). The insertion allocator has its largest advantage in the "just enough capacity" band
(3-5 cars: 25-33 %, 0.75x-1.25x load: 26-38 %).

**Parking.** At the default load the cars are almost never idle so parking is irrelevant (differences are within noise). At light traffic it is worth up to 25 %.
A first version of the adaptive policy treated a floor as "covered" once one car was there and therefore did not keep several cars in the lobby in the up-peak
(at 2 people/min: 28.3 s vs 23.2 s for the lobby policy); modelling the queueing of simultaneous calls at one car (`tau / m_g` term) fixed it (23.4 s). The test
`test_adaptive_parking_learns_the_traffic_pattern` locks this behaviour in.

## 8.4 Verification summary

| What | Result |
|------|--------|
| Test-suite (`python -m pytest`) | all tests pass: unit, invariants (every request served once, capacity, no teleporting, physical limits), model fidelity, benchmark claims, output format, GUI API, C++ conformance, TCP link |
| Simulator invariants over randomised scenarios (floors, cars, capacity, time step, parking) | 0 violations |
| Estimator vs simulation for a lone passenger | within 0.15 s |
| C++ dispatcher vs Python planner | identical decisions in 1800 random states + edge cases |
| ESP32 firmware | compiles with PlatformIO for `esp32dev` (RAM 26 %, flash 69 %); **not run on physical hardware in this project** |
| GUI | manually tested in a browser (animation, playback, comparison, error banner); four layout bugs found and fixed in Sprint 6 |

## 8.5 Limitations and future work

* **Hardware:** the ESP32 firmware was built but not flashed; timing on the device must still be measured (the reply already carries `us=`).
  BLE transport is described but not implemented (Wi-Fi was implemented).
* **Model:** one passenger per request, homogeneous cars, no express zones, no sensor noise or faults, no passengers who change their mind. Door obstruction/overload sensors are in the architecture
  but only represented through car state in the simulator.
* **Algorithm:** assignments are final (no re-optimisation of not-yet-served passengers when new calls arrive); the cost model is deterministic and ignores future calls (only parking is predictive).
  Natural next steps: periodic re-optimisation of unserved passengers, expected-future-cost term learned from the traffic histogram, group requests, per-passenger priority/accessibility.
* **Evaluation:** synthetic Poisson traffic (5 seeds per cell); real building traces would be the next validation step.
