# 5. Simulation parameters (ToDo 6)

Everything is configured by **one JSON file** (`config/default.json` is the reference; more scenarios live in `config/`).
All sections and keys are optional - missing keys take the defaults below. Unknown keys are rejected with the offending key path
(`elevators.cnt: unknown parameter`). The JSON file is consumed by the generator, the simulator, the GUI and the ESP32 link.

Units: seconds, metres, metres/second, floors counted from 0 (ground floor).

## `meta`
| Key | Default | Description |
|-----|---------|-------------|
| `name` | `"default"` | Scenario name (used in output folder names and GUI) |
| `description` | `""` | Free text |

## `building`
| Key | Default | Description |
|-----|---------|-------------|
| `floors` | 20 | Number of floors `N` (>= 2) |
| `floor_height_m` | 3.0 | Floor-to-floor distance |
| `lobby_floor` | 0 | Entrance floor; origin/destination of up/down-peak traffic and the `lobby` parking floor |

## `elevators` (all cars identical)
| Key | Default | Description |
|-----|---------|-------------|
| `count` | 4 | Number of cars `M` |
| `capacity` | 8 | Max passengers per car |
| `max_speed_mps` | 2.5 | Cruise speed |
| `acceleration_mps2` | 1.0 | Acceleration = deceleration |
| `door_open_s` | 2.0 | Door opening time |
| `door_close_s` | 2.0 | Door closing time |
| `passenger_transfer_s` | 1.0 | Time for one passenger to enter or leave |
| `start_floors` | `null` | Optional list of `count` start floors; `null` = all cars start at the lobby |

## `simulation`
| Key | Default | Description |
|-----|---------|-------------|
| `duration_s` | 1800 | Time during which requests are generated/accepted |
| `time_step_s` | 0.1 | Physics step (0 < dt <= 1) |
| `drain` | true | Continue after `duration_s` until every passenger is delivered |
| `max_drain_s` | 3600 | Safety limit for the drain phase |
| `seed` | 1 | Seed for stochastic allocators (`random`) |

## `traffic` (used by the request generator)
| Key | Default | Description |
|-----|---------|-------------|
| `seed` | 42 | RNG seed - the same JSON always produces the same request list |
| `time_resolution_s` | 0.1 | Request times are rounded to this grid (aligned with the simulation step) |
| `floor_popularity.type` | `"uniform"` | `uniform` or `zipf` (weight of floor `f` is `1/|f - lobby|^s`) |
| `floor_popularity.zipf_exponent` | 1.0 | `s` of the Zipf law |
| `phases[]` | one 10/min phase | List of traffic phases (below), non-overlapping is *not* required - rates add up |

`phases[]` entries:

| Key | Description |
|-----|-------------|
| `name` | Label |
| `start_s`, `end_s` | Phase interval (`0 <= start < end`) |
| `rate_per_min` | Poisson arrival rate of requests (people/minute) in this interval |
| `mix.up` | Fraction of trips *lobby -> upper floor* (up-peak) |
| `mix.down` | Fraction of trips *upper floor -> lobby* (down-peak) |
| `mix.inter` | Fraction of trips between two non-lobby floors |

(Weights are normalised.) Zipf popularity makes floors close to the lobby more popular (restaurants/shops near the entrance).

## `allocation`
| Key | Default | Description |
|-----|---------|-------------|
| `algorithm` | `"insertion"` | `insertion` (proposed), `nearest`, `round_robin`, `random`, `least_loaded`, `esp32` (remote ESP32 running `insertion`) |
| `weights.new_passenger` | 1.0 | `w_new` in the insertion cost |
| `weights.existing_passengers` | 1.0 | `w_existing` in the insertion cost |
| `max_plan_stops` | 24 | Cars with longer plans are skipped (bounds compute + MCU memory) |
| `parking.policy` | `"adaptive"` | `stay`, `lobby`, `spread`, `adaptive` |
| `parking.adaptive_memory_requests` | 60 | Memory length (in requests) of the traffic histogram |
| `remote.host` / `remote.port` / `remote.timeout_s` | `192.168.4.1` / 5055 / 2.0 | ESP32 address (its own access-point address by default) |

## `gui`
| Key | Default | Description |
|-----|---------|-------------|
| `frame_interval_s` | 0.5 | Sampling interval of the recorded animation (>= `time_step_s`) |
| `port` | 48721 | HTTP port of the GUI server |

## Example
See [`config/default.json`](../config/default.json). Other scenarios: `small.json` (quick demo), `morning_rush.json`, `lunch.json`, `down_peak.json`.

## Time-based request list (ToDo 7)

A request list is a CSV file, one request per line, sorted by time:

```
time,src,dst
1,16,0
12.1,9,5
35.4,0,14
```

* `time` - call time in seconds from the start of the simulation (rounded to `traffic.time_resolution_s`),
* `src` - floor where the passenger stands, `dst` - requested destination floor (`src != dst`).

(`.json` files with a list of `{"time","src","dst"}` objects or `[time, src, dst]` triples are accepted as well. Lines starting with `#` are comments.)

**Auto-generator**: `elevator-sim generate --config config/default.json --out requests.csv [--seed N]` reads the `traffic` section (and
`building`, `simulation.duration_s`) and writes such a file; it is deterministic for a given JSON. The simulator can use it
(`elevator-sim run --requests requests.csv`) or generate on the fly.
