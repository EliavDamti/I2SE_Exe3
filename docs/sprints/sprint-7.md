# Sprint 7 - ESP32 dispatcher and PC link

**Goal:** run the allocation method on an ESP32 that is driven by the PC simulator over Wi-Fi.

| Backlog item | ToDo | Status |
|--------------|------|--------|
| Portable C++ dispatcher (`dispatcher.h`), bit-for-bit twin of the Python planner | 11 | done |
| Line protocol + `Session` parser with input validation (`protocol.h`) | 11 | done |
| ESP32 firmware (Wi-Fi station / access-point fallback, TCP server, LED), PlatformIO project | 11 | done - compiles for esp32dev |
| Host emulator (`--stdio`, `--port`) built from the same code | 11 | done |
| PC side: `protocol.py`, `RemoteAllocator` (`allocation.algorithm = esp32`), CLI/GUI integration with clear errors | 11 | done |
| Conformance tests C++ vs Python; protocol/robustness tests; full simulation through the emulator equals local run | 9, 11 | done |
| Documentation incl. timing and limits ([07](../07-esp32-firmware.md)) | 11 | done |

**Findings**

* The first ESP32 compile failed: the identifier `EPS` collides with a macro of the Xtensa headers -> renamed `TIE_EPS`. Only compiling for the real target finds such things.
* `WiFiServer::available()` is deprecated in Arduino-ESP32 3.x -> `accept()` selected by version macro.
* The 12 kB line buffer and the per-car arrays are members of a static `Session` object so they never live on the 8 kB Arduino task stack.

**Not done / caveat:** no physical ESP32 was available in this environment, so the firmware was compiled (and its logic verified through the identical host build), not flashed.
