// Host build of the ESP32 dispatcher.
//
//   ./esp_emulator --stdio            read protocol lines from stdin, write replies to stdout (conformance tests)
//   ./esp_emulator --port 5055        TCP server speaking exactly the protocol of the ESP32 firmware
//
// It uses the very same Session/Planner code as firmware/src/main.cpp.
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#include "protocol.h"

static unsigned long micros_now() {
  timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return (unsigned long)(ts.tv_sec * 1000000UL + ts.tv_nsec / 1000UL);
}

static elev::Session g_session(micros_now);

static int run_stdio() {
  static char line[elev::Session::MAX_LINE + 16];
  char out[256];
  while (fgets(line, sizeof(line), stdin)) {
    size_t n = strlen(line);
    while (n > 0 && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
    if (n == 0) continue;
    bool keep = g_session.handle_line(line, out, sizeof(out));
    puts(out);
    if (!keep) break;
  }
  return 0;
}

static int run_tcp(int port) {
  signal(SIGPIPE, SIG_IGN);
  int srv = socket(AF_INET, SOCK_STREAM, 0);
  int one = 1;
  setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
  sockaddr_in addr;
  memset(&addr, 0, sizeof(addr));
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = htons((uint16_t)port);
  if (bind(srv, (sockaddr*)&addr, sizeof(addr)) < 0 || listen(srv, 1) < 0) {
    perror("bind/listen");
    return 1;
  }
  socklen_t alen = sizeof(addr);
  getsockname(srv, (sockaddr*)&addr, &alen);
  printf("LISTENING %d\n", ntohs(addr.sin_port));
  fflush(stdout);

  static char acc[elev::Session::MAX_LINE + 16];
  char out[256];
  for (;;) {
    int cl = accept(srv, nullptr, nullptr);
    if (cl < 0) continue;
    setsockopt(cl, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    size_t have = 0;
    bool open = true;
    while (open) {
      ssize_t r = read(cl, acc + have, sizeof(acc) - 1 - have);
      if (r <= 0) break;
      have += (size_t)r;
      acc[have] = 0;
      char* start = acc;
      char* nl;
      while ((nl = strchr(start, '\n')) != nullptr) {
        *nl = 0;
        bool keep = g_session.handle_line(start, out, sizeof(out));
        std::string reply = std::string(out) + "\n";
        if (write(cl, reply.data(), reply.size()) < 0) keep = false;
        start = nl + 1;
        if (!keep) {
          open = false;
          break;
        }
      }
      have = strlen(start);
      memmove(acc, start, have + 1);
      if (have >= sizeof(acc) - 2) have = 0;  // overlong line: drop it
    }
    close(cl);
  }
}

int main(int argc, char** argv) {
  int port = 5055;
  bool stdio = false;
  for (int i = 1; i < argc; i++) {
    if (!strcmp(argv[i], "--stdio")) stdio = true;
    else if (!strcmp(argv[i], "--port") && i + 1 < argc) port = atoi(argv[++i]);
  }
  return stdio ? run_stdio() : run_tcp(port);
}
