// Copy to secrets.h (git-ignored) to join an existing Wi-Fi network (station mode).
// Without secrets.h the board creates its own access point "ELEV-DISPATCH" whose password is derived
// from the board and printed on the serial console; it is reachable at 192.168.4.1 - no router needed.
// Optionally set your own access-point password:
// #define AP_PASS "choose-a-password"
#pragma once
#define WIFI_SSID "my-network"
#define WIFI_PASS "my-password"
