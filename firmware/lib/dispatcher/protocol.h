// Line protocol between the PC simulator and the dispatcher (see docs/07-esp32-firmware.md).
//
//   HELLO                              -> OK ELEVDISPATCH 1 <max_cars> <max_stops>
//   PING                               -> PONG
//   CFG key=value ...                  -> OK | ERR <reason>
//   ALLOC <req> <src> <dst> <M>
//         (E <id> <pos> <vel> <phase> <rem> <load> <n> <stop>...) x M
//                                      -> RES <req> <car|-1> <pickup_idx> <drop_idx> <cost> us=<micros>
//   QUIT                               -> BYE
//
// <stop> is P<floor>:<req> or D<floor>:<req>. One message per line, ASCII, '\n' terminated.
#ifndef ELEV_PROTOCOL_H
#define ELEV_PROTOCOL_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "dispatcher.h"

namespace elev {

class Session {
 public:
  // Clock in microseconds (monotonic). Optional; used only to report the decision time.
  typedef unsigned long (*Clock)();

  explicit Session(Clock clock = nullptr) : clock_(clock) { planner_.configure(Params()); }

  // Handle one line (without the trailing newline). The reply (without newline) is written to `out`.
  // Returns false if the connection should be closed (QUIT).
  bool handle_line(const char* line, char* out, size_t cap) {
    char* buf = buf_;
    size_t len = strlen(line);
    if (len >= MAX_LINE) {
      reply_err(out, cap, "line too long");
      return true;
    }
    memcpy(buf, line, len + 1);
    while (len > 0 && (buf[len - 1] == '\r' || buf[len - 1] == ' ')) buf[--len] = 0;

    char* save = nullptr;
    char* cmd = next_token(buf, &save);
    if (!cmd) {
      reply_err(out, cap, "empty");
      return true;
    }
    if (strcmp(cmd, "HELLO") == 0) {
      snprintf(out, cap, "OK ELEVDISPATCH 1 %d %d", MAX_CARS, MAX_STOPS);
    } else if (strcmp(cmd, "PING") == 0) {
      snprintf(out, cap, "PONG");
    } else if (strcmp(cmd, "CFG") == 0) {
      handle_cfg(&save, out, cap);
    } else if (strcmp(cmd, "ALLOC") == 0) {
      handle_alloc(&save, out, cap);
    } else if (strcmp(cmd, "QUIT") == 0) {
      snprintf(out, cap, "BYE");
      return false;
    } else {
      reply_err(out, cap, "unknown command");
    }
    return true;
  }

  static constexpr size_t MAX_LINE = 12288;
  const Planner& planner() const { return planner_; }

 private:
  static char* next_token(char* s, char** save) {
    if (s == nullptr) s = *save;
    if (s == nullptr) return nullptr;
    while (*s == ' ') s++;
    if (*s == 0) {
      *save = nullptr;
      return nullptr;
    }
    char* start = s;
    while (*s && *s != ' ') s++;
    if (*s) {
      *s = 0;
      *save = s + 1;
    } else {
      *save = nullptr;
    }
    return start;
  }

  static void reply_err(char* out, size_t cap, const char* msg) { snprintf(out, cap, "ERR %s", msg); }

  static bool parse_int(const char* s, int* v) {
    if (!s) return false;
    char* end;
    long x = strtol(s, &end, 10);
    if (end == s || *end) return false;
    *v = (int)x;
    return true;
  }
  static bool parse_double(const char* s, double* v) {
    if (!s) return false;
    char* end;
    double x = strtod(s, &end);
    if (end == s || *end) return false;
    *v = x;
    return true;
  }

  void handle_cfg(char** save, char* out, size_t cap) {
    Params p = planner_.params();
    char* tok;
    while ((tok = next_token(nullptr, save)) != nullptr) {
      char* eq = strchr(tok, '=');
      if (!eq) return reply_err(out, cap, "bad cfg token");
      *eq = 0;
      const char* key = tok;
      const char* val = eq + 1;
      bool ok = true;
      if (!strcmp(key, "floors")) ok = parse_int(val, &p.floors);
      else if (!strcmp(key, "h")) ok = parse_double(val, &p.floor_height);
      else if (!strcmp(key, "vmax")) ok = parse_double(val, &p.v_max);
      else if (!strcmp(key, "acc")) ok = parse_double(val, &p.accel);
      else if (!strcmp(key, "dopen")) ok = parse_double(val, &p.door_open);
      else if (!strcmp(key, "dclose")) ok = parse_double(val, &p.door_close);
      else if (!strcmp(key, "pax")) ok = parse_double(val, &p.transfer);
      else if (!strcmp(key, "cap")) ok = parse_int(val, &p.capacity);
      else if (!strcmp(key, "wnew")) ok = parse_double(val, &p.w_new);
      else if (!strcmp(key, "wold")) ok = parse_double(val, &p.w_existing);
      else if (!strcmp(key, "maxstops")) ok = parse_int(val, &p.max_plan_stops);
      else return reply_err(out, cap, "unknown cfg key");
      if (!ok) return reply_err(out, cap, "bad cfg value");
    }
    if (p.floors < 2 || p.floors > Planner::MAX_FLOORS) return reply_err(out, cap, "floors out of range");
    if (p.floor_height <= 0 || p.v_max <= 0 || p.accel <= 0 || p.capacity < 1) return reply_err(out, cap, "bad physical parameter");
    if (p.max_plan_stops < 2 || p.max_plan_stops > MAX_STOPS) return reply_err(out, cap, "maxstops out of range");
    planner_.configure(p);
    snprintf(out, cap, "OK");
  }

  void handle_alloc(char** save, char* out, size_t cap) {
    int req, src, dst, m;
    if (!parse_int(next_token(nullptr, save), &req) || !parse_int(next_token(nullptr, save), &src) ||
        !parse_int(next_token(nullptr, save), &dst) || !parse_int(next_token(nullptr, save), &m))
      return reply_err(out, cap, "bad alloc header");
    const int floors = planner_.params().floors;
    if (src < 0 || src >= floors || dst < 0 || dst >= floors || src == dst) return reply_err(out, cap, "bad floors");
    if (m < 1 || m > MAX_CARS) return reply_err(out, cap, "bad car count");
    for (int k = 0; k < m; k++) {
      Car& c = cars_[k];
      char* e = next_token(nullptr, save);
      int phase, n;
      if (!e || strcmp(e, "E") != 0) return reply_err(out, cap, "expected E");
      if (!parse_int(next_token(nullptr, save), &c.id) || !parse_double(next_token(nullptr, save), &c.pos) ||
          !parse_double(next_token(nullptr, save), &c.vel) || !parse_int(next_token(nullptr, save), &phase) ||
          !parse_double(next_token(nullptr, save), &c.rem) || !parse_int(next_token(nullptr, save), &c.load) ||
          !parse_int(next_token(nullptr, save), &n))
        return reply_err(out, cap, "bad car record");
      if (phase < 0 || phase > 3 || n < 0 || n > MAX_STOPS) return reply_err(out, cap, "bad car fields");
      c.phase = phase;
      c.n = n;
      for (int i = 0; i < n; i++) {
        char* s = next_token(nullptr, save);
        if (!s || (s[0] != 'P' && s[0] != 'D')) return reply_err(out, cap, "bad stop");
        char* colon = strchr(s, ':');
        if (!colon) return reply_err(out, cap, "bad stop");
        *colon = 0;
        int fl, rq;
        if (!parse_int(s + 1, &fl) || !parse_int(colon + 1, &rq) || fl < 0 || fl >= floors) return reply_err(out, cap, "bad stop");
        c.stops[i].kind = s[0];
        c.stops[i].floor = fl;
        c.stops[i].req = rq;
      }
    }
    const unsigned long t0 = clock_ ? clock_() : 0;
    Assignment a = planner_.allocate(cars_, m, req, src, dst);
    const unsigned long us = clock_ ? clock_() - t0 : 0;
    if (!a.ok)
      snprintf(out, cap, "RES %d -1 0 0 0 us=%lu", req, us);
    else
      snprintf(out, cap, "RES %d %d %d %d %.9f us=%lu", req, a.car, a.pickup_idx, a.drop_idx, a.cost, us);
  }

  Planner planner_;
  Car cars_[MAX_CARS];
  char buf_[MAX_LINE];  // work copy of the line (tokenised in place); a member to keep the task stack small
  Clock clock_;
};

}  // namespace elev

#endif  // ELEV_PROTOCOL_H
