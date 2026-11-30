// Portable elevator dispatcher (marginal-cost insertion).
//
// C++11, no heap, no Arduino/STL dependency: runs unchanged on the ESP32 and on a PC.
// This is the C++ twin of elevator_sim/planner.py + elevator_sim/kinematics.py; the semantics are
// specified in docs/04-allocation-method.md and enforced by tests/test_conformance.py.
#ifndef ELEV_DISPATCHER_H
#define ELEV_DISPATCHER_H

#include <math.h>

namespace elev {

constexpr int MAX_CARS = 16;
constexpr int MAX_STOPS = 64;  // max plan length (+2 for the new pickup/drop)
constexpr double TIE_EPS = 1e-9;

enum Phase { IDLE = 0, MOVING = 1, DOORS = 2, CLOSING = 3 };
enum Kind { PICKUP = 'P', DROP = 'D' };

struct Params {
  int floors = 20;
  double floor_height = 3.0;  // m
  double v_max = 2.5;         // m/s
  double accel = 1.0;         // m/s^2
  double door_open = 2.0;     // s
  double door_close = 2.0;    // s
  double transfer = 1.0;      // s per passenger
  int capacity = 8;
  double w_new = 1.0;
  double w_existing = 1.0;
  int max_plan_stops = 24;
};

struct Stop {
  int floor;
  char kind;  // 'P' or 'D'
  int req;
};

struct Car {
  int id = 0;
  double pos = 0.0;  // floors
  double vel = 0.0;  // m/s, signed
  int phase = IDLE;
  double rem = 0.0;  // s
  int load = 0;
  int n = 0;
  Stop stops[MAX_STOPS];
};

struct Assignment {
  bool ok = false;
  int car = -1;  // car id
  int pickup_idx = 0;
  int drop_idx = 0;
  double cost = 0.0;
};

inline int iround(double x) { return (int)(x < 0 ? x - 0.5 : x + 0.5); }

class Planner {
 public:
  static constexpr int MAX_FLOORS = 128;

  void configure(const Params& p) {
    p_ = p;
    if (p_.floors > MAX_FLOORS) p_.floors = MAX_FLOORS;
    if (p_.max_plan_stops > MAX_STOPS) p_.max_plan_stops = MAX_STOPS;
    for (int d = 0; d < p_.floors; d++) tt_[d] = time_to_stop_at(d * p_.floor_height, 0.0);
  }
  const Params& params() const { return p_; }

  // ---- kinematics -------------------------------------------------------------------
  double time_to_stop_at(double dist, double v0) const {
    const double a = p_.accel, vm = p_.v_max;
    if (v0 < 0) v0 = 0;
    if (v0 > vm) v0 = vm;
    const double brake = v0 * v0 / (2.0 * a);
    if (dist < brake) dist = brake;
    if (dist <= 0.0) return 0.0;
    double vp = sqrt((2.0 * a * dist + v0 * v0) / 2.0);
    if (vp <= vm) return (vp - v0) / a + vp / a;
    const double d_acc = (vm * vm - v0 * v0) / (2.0 * a);
    const double d_dec = vm * vm / (2.0 * a);
    const double cruise = (dist - d_acc - d_dec) / vm;
    return (vm - v0) / a + vm / a + cruise;
  }

  int first_stoppable_floor(double pos, double vel) const {
    int f;
    if (fabs(vel) < 1e-9) {
      f = iround(pos);
    } else {
      const double brake = vel * vel / (2.0 * p_.accel);
      const double x = pos * p_.floor_height;
      if (vel > 0)
        f = (int)ceil((x + brake) / p_.floor_height - 1e-9);
      else
        f = (int)floor((x - brake) / p_.floor_height + 1e-9);
    }
    if (f < 0) f = 0;
    if (f > p_.floors - 1) f = p_.floors - 1;
    return f;
  }

  // ---- cost model -------------------------------------------------------------------
  struct Cursor {
    double t;
    int floor;
    bool open;
    int load;
    double total;
    bool moving;
  };

  Cursor start(const Car& car) const {
    Cursor c;
    c.total = 0.0;
    c.load = car.load;
    c.moving = false;
    c.floor = iround(car.pos);
    c.open = false;
    c.t = 0.0;
    if (car.phase == MOVING && fabs(car.vel) > 1e-9) {
      c.moving = true;
    } else if (car.phase == DOORS) {
      c.t = car.rem;
      c.open = true;
    } else if (car.phase == CLOSING) {
      c.t = car.rem;
    }
    return c;
  }

  bool step(const Car& car, const Cursor& in, int floor, char kind, Cursor& out) const {
    double t = in.t;
    int load = in.load;
    double total = in.total;
    if (kind == PICKUP) {
      load += 1;
      if (load > p_.capacity) return false;
    } else {
      load -= 1;
    }
    if (in.moving) {
      t = first_leg(car, floor) + p_.door_open + p_.transfer;
    } else if (in.open && floor == in.floor) {
      t = t + p_.transfer;
    } else {
      const double depart = t + (in.open ? p_.door_close : 0.0);
      int d = floor - in.floor;
      if (d < 0) d = -d;
      t = depart + tt_[d] + p_.door_open + p_.transfer;
    }
    if (kind == DROP) total += t;
    out.t = t;
    out.floor = floor;
    out.open = true;
    out.load = load;
    out.total = total;
    out.moving = false;
    return true;
  }

  // Sum of drop completion times of the plan; false if infeasible. `tracked_req` -> its drop time in *tracked.
  bool evaluate(const Car& car, const Stop* stops, int n, double* total, int tracked_req = -1, double* tracked = nullptr) const {
    Cursor cur = start(car), nxt;
    if (tracked) *tracked = 0.0;
    for (int i = 0; i < n; i++) {
      if (!step(car, cur, stops[i].floor, stops[i].kind, nxt)) return false;
      cur = nxt;
      if (tracked && stops[i].kind == DROP && stops[i].req == tracked_req) *tracked = cur.t;
    }
    *total = cur.total;
    return true;
  }

  // ---- insertion --------------------------------------------------------------------
  bool best_insertion(const Car& car, int req, int src, int dst, Assignment& out) const {
    (void)req;
    const int n = car.n;
    if (n + 2 > p_.max_plan_stops) return false;
    double base_total;
    if (!evaluate(car, car.stops, n, &base_total)) return false;

    double best_cost = 1e300;
    int bi = -1, bj = -1;
    Cursor prefix = start(car), c, d, tmp;
    for (int i = 0; i <= n; i++) {
      if (step(car, prefix, src, PICKUP, c)) {
        for (int j = i; j <= n; j++) {
          if (step(car, c, dst, DROP, d)) {
            const double t_new = d.t;
            double total = d.total;
            bool ok = true;
            for (int k = j; k < n; k++) {
              if (!step(car, d, car.stops[k].floor, car.stops[k].kind, tmp)) {
                ok = false;
                break;
              }
              d = tmp;
              total = d.total;
            }
            if (ok) {
              const double existing_delay = total - t_new - base_total;
              const double cost = p_.w_new * t_new + p_.w_existing * existing_delay;
              if (cost < best_cost - TIE_EPS) {
                best_cost = cost;
                bi = i;
                bj = j;
              }
            }
          }
          if (j < n) {
            if (!step(car, c, car.stops[j].floor, car.stops[j].kind, tmp)) break;
            c = tmp;
          }
        }
      }
      if (i < n) {
        if (!step(car, prefix, car.stops[i].floor, car.stops[i].kind, tmp)) break;
        prefix = tmp;
      }
    }
    if (bi < 0) return false;
    out.ok = true;
    out.car = car.id;
    out.pickup_idx = bi;
    out.drop_idx = bj;
    out.cost = best_cost;
    return true;
  }

  // Best assignment over all cars (cars in the given order).
  Assignment allocate(const Car* cars, int n_cars, int req, int src, int dst) const {
    Assignment best;
    for (int k = 0; k < n_cars; k++) {
      Assignment a;
      if (best_insertion(cars[k], req, src, dst, a)) {
        if (!best.ok || a.cost < best.cost - TIE_EPS) best = a;
      }
    }
    return best;
  }

 private:
  double first_leg(const Car& car, int f) const {
    const double v = fabs(car.vel);
    const int dirn = car.vel > 0 ? 1 : -1;
    const double x = car.pos * p_.floor_height;
    const int fs = first_stoppable_floor(car.pos, car.vel);
    if ((f - fs) * dirn >= 0) return time_to_stop_at(fabs(f * p_.floor_height - x), v);
    const double t_fs = time_to_stop_at(fabs(fs * p_.floor_height - x), v);
    int d = f - fs;
    if (d < 0) d = -d;
    return t_fs + tt_[d];
  }

  Params p_;
  double tt_[MAX_FLOORS];
};

}  // namespace elev

#endif  // ELEV_DISPATCHER_H
