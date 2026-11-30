// Copy to secrets.h (git-ignored) to join an existing Wi-Fi network (station mode).
// Without secrets.h the board creates its own access point "ELEV-DISPATCH" (password "elevator123"),
// reachable at 192.168.4.1 - no router needed.
#pragma once
#define WIFI_SSID "my-network"
#define WIFI_PASS "my-password"
