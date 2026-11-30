// ESP32 elevator dispatcher: runs the marginal-cost insertion allocator for the PC simulator.
//
// The PC connects over Wi-Fi/TCP (port 5055) and sends one text line per message (see docs/07-esp32-firmware.md):
//   HELLO | PING | CFG key=value... | ALLOC <req> <src> <dst> <M> (E ...)xM | QUIT
// and gets one line back. The allocation logic itself lives in lib/dispatcher (portable C++, tested on the PC).
#include <Arduino.h>
#include <WiFi.h>

#include "protocol.h"

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#ifndef TCP_PORT
#define TCP_PORT 5055
#endif
#ifndef LED_PIN
#define LED_PIN 2  // on-board LED of most ESP32 dev boards
#endif
#ifndef AP_SSID
#define AP_SSID "ELEV-DISPATCH"
#endif
// Access-point password: define AP_PASS in secrets.h, otherwise it is derived from the board's MAC address
// and printed on the serial console at boot.

static unsigned long clock_us() { return micros(); }

static elev::Session session(clock_us);  // static: holds ~25 kB of buffers, keep it off the task stack
static WiFiServer server(TCP_PORT);
static WiFiClient client;
static char rx[elev::Session::MAX_LINE + 16];
static size_t rx_len = 0;
static bool rx_overflow = false;
static unsigned long led_off_at = 0;
static unsigned long handled = 0;

static void start_network() {
#ifdef WIFI_SSID
  Serial.printf("Joining Wi-Fi '%s' ", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  const unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 20000) {
    delay(300);
    Serial.print('.');
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("Connected. Dispatcher at %s:%d\n", WiFi.localIP().toString().c_str(), TCP_PORT);
    return;
  }
  Serial.println("Wi-Fi join failed, falling back to access point");
#endif
#ifdef AP_PASS
  const char* ap_pass = AP_PASS;
#else
  char generated[17];
  const uint64_t mac = ESP.getEfuseMac();
  snprintf(generated, sizeof(generated), "%08lx", static_cast<unsigned long>((mac ^ (mac >> 24)) & 0xffffffffUL));
  const char* ap_pass = generated;
#endif
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, ap_pass);
  Serial.printf("Access point '%s' (password '%s'). Dispatcher at %s:%d\n", AP_SSID, ap_pass, WiFi.softAPIP().toString().c_str(), TCP_PORT);
}

static void reply(const char* text) {
  char line[200];
  const int n = snprintf(line, sizeof(line), "%s\n", text);
  client.write(reinterpret_cast<const uint8_t*>(line), n);
}

static void process_line() {
  rx[rx_len] = 0;
  char out[160];
  const bool keep = session.handle_line(rx, out, sizeof(out));
  reply(out);
  handled++;
  digitalWrite(LED_PIN, HIGH);
  led_off_at = millis() + 60;
  if (rx[0] == 'A') Serial.println(out);  // ALLOC -> RES
  if (!keep) client.stop();
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  delay(200);
  Serial.println("\nElevator dispatcher (marginal-cost insertion) starting");
  start_network();
  server.begin();
  server.setNoDelay(true);
}

void loop() {
  if (!client || !client.connected()) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    WiFiClient incoming = server.accept();
#else
    WiFiClient incoming = server.available();
#endif
    if (incoming) {
      client.stop();
      client = incoming;
      client.setNoDelay(true);
      rx_len = 0;
      rx_overflow = false;
      Serial.println("PC connected");
    }
  }
  while (client && client.connected() && client.available()) {
    const int ch = client.read();
    if (ch < 0) break;
    if (ch == '\n') {
      if (rx_overflow) {
        reply("ERR line too long");
      } else if (rx_len > 0) {
        process_line();
      }
      rx_len = 0;
      rx_overflow = false;
    } else if (rx_len < sizeof(rx) - 1) {
      rx[rx_len++] = static_cast<char>(ch);
    } else {
      rx_overflow = true;
    }
  }
  if (led_off_at && millis() > led_off_at) {
    digitalWrite(LED_PIN, LOW);
    led_off_at = 0;
  }
#ifdef WIFI_SSID
  static unsigned long last_wifi_check = 0;
  if (millis() - last_wifi_check > 10000) {
    last_wifi_check = millis();
    if (WiFi.getMode() == WIFI_STA && WiFi.status() != WL_CONNECTED) {
      Serial.println("Wi-Fi lost, reconnecting");
      WiFi.reconnect();
    }
  }
#endif
  delay(1);
}
