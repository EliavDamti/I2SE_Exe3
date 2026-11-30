# 1. Problem definition (ToDo 2)

## 1.1 Informal statement

A multi-story building has `M` elevators ("cars") serving `N` floors. Passengers use a
**destination-dispatch** kiosk: they enter the *target floor* at the *source floor* **before**
boarding. The system answers immediately with the car that will take them. Requests arrive over
time and the controller has to decide **online** (no knowledge of future requests) which car serves each
request, so that the total time people spend in the system is as small as possible.

## 1.2 Formal model

**Building.** Floors `F = {0, ..., N-1}`; floor height `h` metres; floor `L` is the lobby (default 0).

**Cars.** `K = {0, ..., M-1}`. Every car has capacity `C` passengers, maximum speed `v_max`,
acceleration/deceleration `a`, door-open time `d_o`, door-close time `d_c` and a passenger transfer
time `p` (time for one person to enter or leave). A car starts at a given floor.

**Requests.** `R = {r_1, r_2, ...}` where `r = (t_r, s_r, e_r)`: time of the call, source floor,
destination floor, `s_r != e_r`. Request `r` is *revealed* at `t_r` and not before.

**Decision (at time `t_r`).** Choose a car `k(r)` and the position of the two stops
`pickup(s_r)` and `drop(e_r)` in the *stop sequence* `Q_k` of that car. (`Q_k` is the ordered list of
future stops of car `k`; each stop is a floor plus the action pickup/drop of one passenger.)

**Execution.** Every car visits its stop sequence in order, subject to kinematics (speed/acceleration limits)
and door dwell. Let

* `b_r` = time passenger `r` finishes boarding at `s_r`,
* `x_r` = time passenger `r` finishes leaving at `e_r`.

**Waiting time and journey time.**

* wait `W_r = b_r - t_r` (time from calling until in the car),
* ride `T_r = x_r - b_r`,
* **journey** `J_r = x_r - t_r = W_r + T_r` - this is the "time between calling an elevator and getting to the
  destination" required by the assignment.

## 1.3 Objective function

```
minimize   Z  =  sum over all requests r of  J_r   (total journey time)
```

Equivalently the *average journey time* `Z / |R|`. The mean wait `W` and ride `T` are reported separately, as are
the tail values (95th percentile, maximum) because a good system must not starve individual passengers.

## 1.4 Constraints

| # | Constraint |
|---|------------|
| C1 | Precedence: car `k(r)` serves `pickup(s_r)` before `drop(e_r)`. |
| C2 | Capacity: at any time the number of passengers in a car is `<= C`. |
| C3 | Kinematics: `|v| <= v_max`, `|acc| <= a`; a car can only stop at a floor it can brake for. |
| C4 | Doors: a stop costs `d_o + d_c` plus `p` per passenger transferred; doors are never open while moving. |
| C5 | Online: decision for `r` uses only information available at `t_r` (car states, previously accepted requests). |
| C6 | Real-time compute budget: the decision must be computed in a few milliseconds on an ESP32-class MCU (240 MHz, ~300 kB RAM). |
| C7 | Every request is eventually served (no rejection). |

## 1.5 Why it is hard

* The offline version (all requests known) is a multi-vehicle *dial-a-ride problem* on a line, which is NP-hard.
* The online version also needs a model of the *future* behaviour of every car, because the cost of adding a
  passenger to a car depends on everything that car already has to do (the new passenger delays the people already
  assigned).
* The relevant objective is a **sum** over passengers, so greedy "nearest car" rules that optimise only the new
  passenger's wait are known to be sub-optimal (they ignore the delay imposed on the existing passengers).

Our approach (see [04-allocation-method.md](04-allocation-method.md)) is a **marginal-cost insertion heuristic**:
for every car and every feasible way of inserting the new pickup/drop stops into the car's plan, estimate the change of
total journey time `Delta Z`, and choose the minimum. It is computationally cheap, uses only local state and can
therefore run on a microcontroller.

## 1.6 Assumptions and scope

1. One passenger per request (a group is several requests with the same time).
2. Homogeneous cars (same capacity/kinematics). All cars serve all floors.
3. No cancellations; passengers wait at the source floor until their car arrives.
4. Once a request is assigned, the assignment is not changed (the *stop order* inside a car can still
   be re-arranged by later insertions).
5. Sensors (weight, vibration, door obstruction) are part of the hardware architecture
   (see [02-high-level-design.md](02-high-level-design.md)); in the simulator they are modelled by the
   cars' state (load count, phase), not by raw signals.

## 1.7 Key performance indicators

| KPI | Meaning | Role |
|-----|---------|------|
| total / average journey time | `Z`, `Z/|R|` | **primary objective** |
| average / p95 / max wait | `W_r` | quality of service |
| average ride time | `T_r` | detour caused by grouping |
| travelled distance, number of stops | per car | wear / energy proxy |
| car utilisation | fraction of time not idle | efficiency |
| allocation latency | wall-clock time per decision | feasibility on MCU |
