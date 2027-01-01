// PDX STATION: logic of the switch board (no Arduino calls here, so it is also built and tested on the PC: test_core.cpp).
// One text command, one JSON answer; the same over USB serial and over HTTP (Wi-Fi).
//   INFO                      state of the board (the only command allowed without the key)
//   SET ch 0|1 ttl_ms         ch from 1; ttl 0 = stays until changed (antennas), else back to rest when it expires (TX)
//   KEEP ttl_ms               the PC is alive: renews the outputs with a ttl; "on" in the answer tells what is really on
//   ALLOFF
//   ADC 34,35                 mean voltage of analog inputs, answer "mv":[...] (power sensors, temperature); since 0.2.0
//   PINS LOW|HIGH 25,26,27    GPIO of the outputs and level that switches the relay on; saved, all at rest
//   NAME text
//   KEY text   WIFI ssid<TAB>password        only over USB
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PDX_FW "PDX-STATION"
#define PDX_VER "0.2.0"
#define PDX_MAX_OUT 8
#define PDX_MAX_TTL 60000UL

struct StationConfig {                 // saved in the flash
  uint32_t magic;
  uint8_t n, low;                      // outputs, relay ON = low level
  int8_t pin[PDX_MAX_OUT];
  char name[25], key[33], ssid[33], pass[65];
  uint32_t sum;
};

class StationCore {
 public:
  StationConfig c;
  volatile bool on[PDX_MAX_OUT];
  volatile bool timed[PDX_MAX_OUT];
  volatile uint32_t until[PDX_MAX_OUT];
  volatile uint32_t trips = 0;         // outputs dropped because the PC went silent
  const char *chip = "?";
  const int8_t *allowed = nullptr;     // GPIO that can be used on this chip, ends with -1
  const int8_t *analog = nullptr;      // GPIO with an analog input free with the Wi-Fi on, ends with -1
  int (*hw_adc)(int pin) = nullptr;    // mV, mean of some readings
  char mac[18] = "", ip[16] = "";
  int rssi = 0;
  bool wifi_changed = false;
  void (*hw_write)(int pin, bool level) = nullptr;   // level first, then output mode: no pulse
  void (*hw_free)(int pin) = nullptr;                // pin no more used: input
  void (*save)(const StationConfig &) = nullptr;

  static uint32_t checksum(const StationConfig &k) {
    uint32_t h = 2166136261u;
    const uint8_t *p = (const uint8_t *)&k;
    for (size_t i = 0; i < offsetof(StationConfig, sum); i++) h = (h ^ p[i]) * 16777619u;
    return h;
  }

  void begin(const StationConfig *stored) {
    for (int i = 0; i < PDX_MAX_OUT; i++) { on[i] = false; timed[i] = false; until[i] = 0; }
    bool good = stored && stored->magic == 0x50445853u && stored->n <= PDX_MAX_OUT && stored->sum == checksum(*stored);
    if (good) {
      c = *stored;
      for (int i = 0; i < c.n; i++) good = good && pin_ok(c.pin[i]);
    }
    if (!good) {                       // new board: no GPIO is driven until PINS says which ones and with what level
      memset(&c, 0, sizeof c);
      c.magic = 0x50445853u;
      strcpy(c.name, "PDX STATION");
    }
    for (int i = 0; i < c.n; i++) out(i, false);
  }

  bool pin_ok(int p) const {
    for (const int8_t *a = allowed; a && *a >= 0; a++) if (*a == p) return true;
    return false;
  }

  void out(int i, bool v) {
    on[i] = v;
    if (hw_write) hw_write(c.pin[i], v != (bool)c.low);
  }

  bool any_timed() const {
    for (int i = 0; i < c.n; i++) if (on[i] && timed[i]) return true;
    return false;
  }

  void tick(uint32_t now) {            // from a timer, never blocked by the network
    for (int i = 0; i < c.n; i++)
      if (on[i] && timed[i] && (int32_t)(now - until[i]) >= 0) { out(i, false); trips = trips + 1; }
  }

  void all_off() { for (int i = 0; i < c.n; i++) out(i, false); }

  bool key_ok(const char *k) const {   // constant time; a board without a key accepts nothing from the network
    size_t n = strlen(c.key);
    if (n < 8 || !k || strlen(k) != n) return false;
    uint8_t d = 0;
    for (size_t i = 0; i < n; i++) d |= (uint8_t)(k[i] ^ c.key[i]);
    return d == 0;
  }

  void store() {
    c.sum = checksum(c);
    if (save) save(c);
  }

  static int fail(char *o, size_t n, const char *why) { return snprintf(o, n, "{\"ok\":false,\"error\":\"%s\"}", why); }

  int info(char *o, size_t n) {
    char pins[48] = "";
    unsigned mask = 0;
    for (int i = 0; i < c.n; i++) {
      size_t l = strlen(pins);
      snprintf(pins + l, sizeof pins - l, "%s%d", i ? "," : "", c.pin[i]);
      if (on[i]) mask |= 1u << i;
    }
    return snprintf(o, n, "{\"ok\":true,\"fw\":\"" PDX_FW "\",\"ver\":\"" PDX_VER "\",\"chip\":\"%s\",\"name\":\"%s\","
                    "\"mac\":\"%s\",\"ip\":\"%s\",\"rssi\":%d,\"wifi\":%s,\"key\":%s,\"pins\":[%s],\"low\":%s,\"on\":%u,"
                    "\"trips\":%lu}", chip, c.name, mac, ip, rssi, c.ssid[0] ? "true" : "false",
                    c.key[0] ? "true" : "false", pins, c.low ? "true" : "false", mask, (unsigned long)trips);
  }

  static bool plain(const char *s, size_t lo, size_t hi, bool space) {
    size_t n = strlen(s);
    if (n < lo || n > hi) return false;
    for (; *s; s++) {
      char a = *s;
      if (!((a >= 'a' && a <= 'z') || (a >= 'A' && a <= 'Z') || (a >= '0' && a <= '9') || a == '-' || a == '_' ||
            (space && a == ' '))) return false;
    }
    return true;
  }

  // usb: the cable is the proof of ownership. key: right key in the HTTP request.
  int command(const char *line, bool usb, bool key, uint32_t now, char *o, size_t n) {
    char b[160];
    if (strlen(line) >= sizeof b) return fail(o, n, "too long");
    strcpy(b, line);
    char *arg = strchr(b, ' ');
    if (arg) *arg++ = 0; else arg = b + strlen(b);
    if (!strcmp(b, "INFO")) return info(o, n);
    if (!usb && !key) return fail(o, n, "key");
    if (!strcmp(b, "SET")) {
      int ch, v;
      unsigned long ttl;
      char more;
      if (sscanf(arg, "%d %d %lu%c", &ch, &v, &ttl, &more) != 3 || ch < 1 || ch > c.n || v < 0 || v > 1 || ttl > PDX_MAX_TTL)
        return fail(o, n, "bad SET");
      int i = ch - 1;
      if (v) { until[i] = now + (uint32_t)ttl; timed[i] = ttl > 0; }
      out(i, v);
      return info(o, n);
    }
    if (!strcmp(b, "KEEP")) {
      char *e;
      unsigned long ttl = strtoul(arg, &e, 10);
      if (e == arg || *e || ttl < 1 || ttl > PDX_MAX_TTL) return fail(o, n, "bad KEEP");
      for (int i = 0; i < c.n; i++) if (on[i] && timed[i]) until[i] = now + (uint32_t)ttl;
      return info(o, n);
    }
    if (!strcmp(b, "ALLOFF")) { all_off(); return info(o, n); }
    if (!strcmp(b, "ADC")) {
      int v[PDX_MAX_OUT], k = 0;
      char *q = arg;
      while (*q) {
        char *e;
        long g = strtol(q, &e, 10);
        bool good = false;
        for (const int8_t *a = analog; a && *a >= 0; a++) good = good || *a == g;
        for (int i = 0; i < c.n; i++) good = good && c.pin[i] != g;        // never the GPIO of a relay
        if (e == q || (*e && *e != ',') || k >= PDX_MAX_OUT || !good) return fail(o, n, "GPIO not analog");
        v[k++] = (int)g;
        q = *e ? e + 1 : e;
      }
      if (!k || !hw_adc) return fail(o, n, "bad ADC");
      size_t l = (size_t)snprintf(o, n, "{\"ok\":true,\"mac\":\"%s\",\"mv\":[", mac);
      for (int i = 0; i < k && l < n; i++) l += (size_t)snprintf(o + l, n - l, "%s%d", i ? "," : "", hw_adc(v[i]));
      return l < n ? (int)l + snprintf(o + l, n - l, "]}") : fail(o, n, "bad ADC");
    }
    if (!strcmp(b, "PINS")) {
      bool low = !strncmp(arg, "LOW ", 4), high = !strncmp(arg, "HIGH ", 5);
      int8_t p[PDX_MAX_OUT];
      int k = 0;
      char *q = arg + (low ? 4 : 5);
      if (!low && !high) return fail(o, n, "bad PINS");
      while (*q) {
        char *e;
        long v = strtol(q, &e, 10);
        if (e == q || (*e && *e != ',') || k >= PDX_MAX_OUT || v < 0 || v > 99 || !pin_ok((int)v)) return fail(o, n, "GPIO not usable");
        for (int i = 0; i < k; i++) if (p[i] == v) return fail(o, n, "GPIO twice");
        p[k++] = (int8_t)v;
        q = *e ? e + 1 : e;
      }
      if (!k) return fail(o, n, "bad PINS");
      all_off();
      int old = c.n;
      c.n = 0;                         // the timer sees no output while they change
      for (int i = 0; i < old; i++) {
        bool kept = false;
        for (int j = 0; j < k; j++) kept = kept || p[j] == c.pin[i];
        if (!kept && hw_free) hw_free(c.pin[i]);
      }
      memcpy(c.pin, p, k);
      c.low = low;
      for (int i = 0; i < k; i++) out(i, false);
      c.n = (uint8_t)k;
      store();
      return info(o, n);
    }
    if (!strcmp(b, "NAME")) {
      if (!plain(arg, 1, 24, true)) return fail(o, n, "bad NAME");
      strcpy(c.name, arg);
      store();
      return info(o, n);
    }
    if (!strcmp(b, "KEY") || !strcmp(b, "WIFI")) {
      if (!usb) return fail(o, n, "only over USB");
      if (b[0] == 'K') {
        if (!plain(arg, 8, 32, false)) return fail(o, n, "bad KEY");
        strcpy(c.key, arg);
      } else {
        char *tab = strchr(arg, '\t');
        if (!tab || tab == arg || tab - arg > 32 || strlen(tab + 1) > 64) return fail(o, n, "bad WIFI");
        *tab = 0;
        strcpy(c.ssid, arg);
        strcpy(c.pass, tab + 1);
        wifi_changed = true;
      }
      store();
      return info(o, n);
    }
    return fail(o, n, "unknown command");
  }
};
