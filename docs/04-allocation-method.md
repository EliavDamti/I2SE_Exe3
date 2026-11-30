# 4. Allocation method (ToDo 5)

## 4.1 Idea in one paragraph

When a passenger enters `(src, dst)` at time `t`, we look at **every car** and at **every feasible way of inserting the two new stops**
(`pickup@src`, `drop@dst`) into that car's current stop sequence. For each candidate we *simulate* the car's future with a light-weight
cost model and compute the **marginal increase of total journey time**: the new passenger's own journey plus the delay imposed on every passenger
already assigned to that car. The cheapest candidate over all cars wins. This is the classic *cheapest insertion* heuristic for dial-a-ride
problems, adapted to elevators (kinematics, door cycles, capacity, braking constraints).

Why it fits the assignment:

* **Destination dispatch / grouping** is not a special rule: a passenger whose source or destination coincides with an existing stop adds no
  travel and no door cycle, only a transfer time `p`, so grouping emerges naturally from cost minimisation.
* It is **online**: it only needs the current state.
* It **optimises the stated objective** (sum of journey times), including the externalities on other passengers.
* It is **cheap**: `O(M * n^3)` cost-model steps for `M` cars and plans of `n` stops (`n <= max_plan_stops`, 24 by default); a few
  thousand floating-point steps, well within an ESP32's budget (see [07](07-esp32-firmware.md)).

## 4.2 Inputs

* Request `(src, dst)`.
* For every car a **snapshot** `(pos, vel, phase, rem, load, stops[])` (see [03](03-low-level-design.md)).
* Parameters: kinematics, door times, transfer time `p`, capacity `C`, weights `w_new`, `w_existing`, `max_plan_stops`.

## 4.3 Plan cost model

A plan is a list of stops `s_1 ... s_n`, each `(floor, kind in {P, D}, request)`. We walk through it with a cursor
`(t, floor, doors_open, load, total)`:

1. **Start state** from the snapshot:
   * `IDLE`: `t = 0`, doors closed, at the car's floor.
   * `DOORS`: `t = rem` (time until doors start closing), doors open - another stop on the *same floor* is merged into the current dwell.
   * `CLOSING`: `t = rem`, doors closed (closing cannot be interrupted).
   * `MOVING`: see "moving cars" below.
2. **Process stop** at floor `f`:
   * pickup: `load += 1` (infeasible if `load > C`), drop: `load -= 1`.
   * if doors are open at `f`: `t += p` (shared stop, one more transfer);
   * otherwise: `depart = t + (d_c if doors_open else 0)`, `t = depart + T(|f - floor|) + d_o + p`, where `T(k)` is the time to travel `k` floors
     from rest to rest with the trapezoidal speed profile of the car.
   * For a drop: `total += t` (completion time of the passenger's journey, measured from "now").
3. Result: `total = sum of drop completion times` of every passenger in the plan.

Because every passenger in the plan is already "called", the sum of drop times *is* the sum of journey times up to the constant
`sum (now - t_r)`, which is the same for every candidate. Differences of `total` between plans are therefore exact differences of
the objective.

**Moving cars.** A moving car cannot stop immediately. With speed `v`, braking distance is `v^2 / (2a)`, so the first stoppable floor is
`fs = ceil((x + v^2/(2a)) / h)` (going up; symmetric for down). If the first planned stop `f` is at or beyond `fs` in the direction of motion,
the car continues: time `= T_stop(|f*h - x|, v)` (closed-form for the speed profile starting at speed `v`). Otherwise the car must first brake
to `fs`, and then travel back: `T_stop(|fs*h - x|, v) + T(|f - fs|)`.

## 4.4 Marginal cost of an insertion

For a car with plan `Q = (s_1..s_n)` and base value `Z_0 = total(Q)`, and for insertion positions `0 <= i <= j <= n`:

```
Q'(i,j) = s_1..s_i , P(src) , s_{i+1}..s_j , D(dst) , s_{j+1}..s_n
J_new   = completion time of D(dst) in Q'(i,j)                    (new passenger's journey)
delay   = total(Q'(i,j)) - J_new - Z_0                            (sum of delays of the others)
cost    = w_new * J_new + w_existing * delay
```

Infeasible `Q'` (capacity exceeded) are discarded. The car's best insertion is the minimal cost; the system's choice is the minimal over
cars. **Tie-breaking** is deterministic (first minimum in iteration order: car id, then `i`, then `j`; improvement threshold `1e-9`) so that
Python and C++ always pick the same candidate.

`w_new = w_existing = 1` minimises the total journey time exactly (as far as the model is right). Increasing `w_new` favours
fast service for the caller (more "selfish"), increasing `w_existing` protects already-assigned passengers (fairness / lower maximum).

## 4.5 Algorithm

```
function ALLOCATE(request r, snapshots S):
    best <- none
    for car in S (ascending id):
        if |car.stops| + 2 > max_plan_stops: continue
        base <- total(car.stops)
        for i in 0..n:                                   # position of the pickup
            for j in i..n:                               # position of the drop
                plan <- insert(car.stops, r, i, j)
                (feasible, J_new, total) <- walk(plan)   # O(n) with prefix reuse
                if not feasible: continue
                cost <- w_new*J_new + w_existing*(total - J_new - base)
                if cost < best.cost - 1e-9: best <- (car, i, j, cost)
    return best       # none -> request is queued and retried
```

Implementation detail: the walk over the unchanged prefix `s_1..s_i` is computed once per `i` (cursor reuse) and the segment
`s_{i+1}..s_j` incrementally per `j`, so only the suffix is re-walked.

## 4.6 Complexity and real-time behaviour

* Candidates per car: `(n+1)(n+2)/2`; each costs `O(n)`. For `n <= 24` that is at most ~15k cost-model steps per car.
  Typical plans are much shorter (`n ~ 4-12`).
* Memory on MCU: a few hundred bytes of stack plus the snapshot (`max_plan_stops` stops per car).
* Requests for which no car is feasible (all plans full) wait in a `pending` list and are retried when a car's plan changes.

## 4.7 Parking (idle cars) - traffic-aware part

Idle cars should wait where the next call is likely. Policies (simulator side, configurable):

| Policy | Behaviour |
|--------|-----------|
| `stay` | stay where the last stop was |
| `lobby` | return to the lobby floor |
| `spread` | idle cars are spread evenly along the building |
| `adaptive` | learn *where calls originate*: an exponentially forgetting histogram `w[f]` of call sources (`w <- lambda*w + onehot(src)` with `lambda = 1 - 1/memory`). An idle car parks at the floor `f` that minimises the expected delay of the next call `sum_g w[g] * (T(d_g) + tau / m_g)`, where the other cars stay at their final floors, `d_g` is the distance from `g` to the nearest car, `T` the travel time, `m_g` the number of cars parked at that nearest floor and `tau` a service-interference constant (`2*(door_open + transfer)`): calls that arrive together queue at one car, so several cars at a hot floor are worth more than one. Up-peak -> cars gather in the lobby; uniformly spread demand (down-peak) -> cars spread over the building. |

Parking trips are not part of the plan seen by the dispatcher: a new assignment cancels the parking trip, and a car heading to its parking
floor is treated like any moving car.

## 4.8 Baselines used for comparison

All baselines choose the *car* with a simple rule and then insert the stops optimally *inside* that car (so only the car-selection quality differs):

| Name | Car selection |
|------|---------------|
| `nearest` | smallest `|car.pos - src|` (ties: lowest id) - the classic "nearest car" rule |
| `round_robin` | cycle through cars |
| `random` | uniformly random (seeded) |
| `least_loaded` | fewest planned stops |
| `insertion` | **proposed**: minimal marginal cost over all cars |
| `esp32` | same algorithm executed on the microcontroller |

## 4.9 Known limitations

* Assignment is not revisited after it is made (only the order inside a car may change by later insertions).
* The cost model ignores future requests; `adaptive` parking is the only predictive element.
* Estimated times are approximations of the discrete simulation (door/transfer handling is exact, kinematics within ~0.1 s per leg).
