// PDX STATION firmware: relay / antenna switch board for Pd4Pdx Desktop (STATION CONTROL).
// ESP32, ESP32-C3 and ESP8266 (Wemos D1 mini, NodeMCU). IZ7PDX, GPL-3.0-or-later.
// Commands in station_core.h: USB serial 115200, HTTP POST /cmd (header X-Key), UDP 47815 "PDXSTATION?" to be found,
// HTTP POST /update?md5=... (header X-Key) = new firmware over Wi-Fi.
#if defined(ESP8266)
#include <EEPROM.h>
#include <ESP8266WebServer.h>
#include <ESP8266WiFi.h>
typedef ESP8266WebServer Web;
#define CHIP "ESP8266"
static const int8_t PINS_OK[] = {4, 5, 12, 13, 14, 16, 0, 2, -1};      // 0 and 2: ESP-01 relay boards
static const int8_t ADC_OK[] = {17, -1};                               // A0
#else
#include <Preferences.h>
#include <Update.h>
#include <WebServer.h>
#include <WiFi.h>
typedef WebServer Web;
#if CONFIG_IDF_TARGET_ESP32C3
#define CHIP "ESP32-C3"
static const int8_t PINS_OK[] = {0, 1, 3, 4, 5, 6, 7, 10, -1};
static const int8_t ADC_OK[] = {0, 1, 3, 4, -1};
#else
#define CHIP "ESP32"
static const int8_t PINS_OK[] = {4, 13, 14, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33, -1};
static const int8_t ADC_OK[] = {32, 33, 34, 35, 36, 39, -1};           // ADC1: ADC2 does not work with the Wi-Fi
#endif
#endif
#include <Ticker.h>
#include <WiFiUdp.h>
#include "station_core.h"

StationCore core;
Web web(80);
WiFiUDP udp;
Ticker ticker;
char reply[420], line[160];
size_t line_n = 0;
bool line_bad = false, online = false, ota_ok = false;
uint32_t last_try = 0;

void hw_write(int pin, bool level) { digitalWrite(pin, level); pinMode(pin, OUTPUT); digitalWrite(pin, level); }
void hw_free(int pin) { pinMode(pin, INPUT); }
int hw_adc(int pin) {
  uint32_t sum = 0;
  for (int i = 0; i < 16; i++)
#if defined(ESP8266)
    sum += (uint32_t)analogRead(A0) * 3300 / 1023;      // D1 mini / NodeMCU: divider on the board, 3.3 V full scale
#else
    sum += analogReadMilliVolts(pin);
#endif
  (void)pin;
  return (int)(sum / 16);
}

#if defined(ESP8266)
void load(StationConfig &k) { EEPROM.begin(sizeof k); EEPROM.get(0, k); }
void save(const StationConfig &k) { EEPROM.put(0, k); EEPROM.commit(); }
#else
Preferences prefs;
void load(StationConfig &k) { memset(&k, 0, sizeof k); prefs.begin("pdxstation"); prefs.getBytes("cfg", &k, sizeof k); }
void save(const StationConfig &k) { prefs.putBytes("cfg", &k, sizeof k); }
#endif

void tick() { core.tick(millis()); }

bool web_key() { return core.key_ok(web.header("X-Key").c_str()); }

void answer(int code) { web.send(code, "application/json", reply); }

void on_cmd() {
  core.rssi = WiFi.RSSI();
  core.command(web.arg("plain").c_str(), false, web_key(), millis(), reply, sizeof reply);
  answer(200);
}

void on_update_data() {
  HTTPUpload &u = web.upload();
  if (u.status == UPLOAD_FILE_START) {
    ota_ok = web_key() && !core.any_timed() && web.hasArg("md5") && web.arg("md5").length() == 32;   // never during a TX
    if (ota_ok) {
#if defined(ESP8266)
      ota_ok = Update.begin((ESP.getFreeSketchSpace() - 0x1000) & 0xFFFFF000);
#else
      ota_ok = Update.begin(UPDATE_SIZE_UNKNOWN);
#endif
      if (ota_ok) Update.setMD5(web.arg("md5").c_str());
    }
  } else if (u.status == UPLOAD_FILE_WRITE) {
    if (ota_ok && Update.write(u.buf, u.currentSize) != u.currentSize) ota_ok = false;
  } else if (u.status == UPLOAD_FILE_END) {
    if (ota_ok) ota_ok = Update.end(true);
  } else if (u.status == UPLOAD_FILE_ABORTED) {
    if (ota_ok) Update.end();
    ota_ok = false;
  }
}

void on_update_done() {
  bool done = ota_ok;
  ota_ok = false;
  if (!done) { StationCore::fail(reply, sizeof reply, "update refused"); answer(web_key() ? 500 : 403); return; }
  core.info(reply, sizeof reply);
  answer(200);
  delay(300);
  core.all_off();
  ESP.restart();
}

void wifi_start() {
  last_try = millis();
  if (!core.c.ssid[0]) return;
  WiFi.disconnect();
  WiFi.mode(WIFI_STA);
  WiFi.begin(core.c.ssid, core.c.pass);
}

void setup() {
  core.chip = CHIP;
  core.allowed = PINS_OK;
  core.hw_write = hw_write;
  core.hw_free = hw_free;
  core.analog = ADC_OK;
  core.hw_adc = hw_adc;
  core.save = save;
  static StationConfig k;
  load(k);
  core.begin(&k);                          // the relays go to rest before anything else
  ticker.attach_ms(50, tick);
  Serial.begin(115200);
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
#if defined(ESP8266)
  WiFi.setSleepMode(WIFI_NONE_SLEEP);      // answers in a few ms
#else
  WiFi.setSleep(false);
#endif
  strncpy(core.mac, WiFi.macAddress().c_str(), sizeof core.mac - 1);
#if defined(ESP8266)
  web.collectHeaders("X-Key");
#else
  const char *headers[] = {"X-Key"};
  web.collectHeaders(headers, 1);
#endif
  web.on("/", HTTP_GET, []() { core.info(reply, sizeof reply); answer(200); });
  web.on("/cmd", HTTP_POST, on_cmd);
  web.on("/update", HTTP_POST, on_update_done, on_update_data);
  wifi_start();
}

void loop() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\r') continue;
    if (ch != '\n') {
      if (line_n < sizeof line - 1) line[line_n++] = ch; else line_bad = true;
      continue;
    }
    line[line_n] = 0;
    if (line_bad) StationCore::fail(reply, sizeof reply, "too long");
    else if (line_n) core.command(line, true, false, millis(), reply, sizeof reply);
    if (line_n || line_bad) Serial.println(reply);
    line_n = 0;
    line_bad = false;
  }
  if (core.wifi_changed) { core.wifi_changed = false; online = false; core.ip[0] = 0; wifi_start(); }
  bool up = WiFi.status() == WL_CONNECTED;
  if (up && !online) {
    strncpy(core.ip, WiFi.localIP().toString().c_str(), sizeof core.ip - 1);
    web.begin();
    udp.begin(47815);
  } else if (!up && online) {
    core.ip[0] = 0;
  } else if (!up && millis() - last_try > 20000) {
    wifi_start();
  }
  online = up;
  if (up) {
    core.rssi = WiFi.RSSI();
    web.handleClient();
    if (udp.parsePacket() > 0) {
      char q[16];
      int n = udp.read(q, sizeof q - 1);
      q[n > 0 ? n : 0] = 0;
      if (!strncmp(q, "PDXSTATION?", 11)) {
        int l = core.info(reply, sizeof reply);
        udp.beginPacket(udp.remoteIP(), udp.remotePort());
        udp.write((const uint8_t *)reply, l);
        udp.endPacket();
      }
    }
  }
  delay(1);
}
