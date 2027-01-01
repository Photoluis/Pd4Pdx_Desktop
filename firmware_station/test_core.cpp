// The logic of the board on the PC, for host/test_station_ctl.py: lines "<now_ms> <U|K|N> <command>" -> JSON answer.
// U = USB, K = network with the right key, N = network without. "T" = only the timer. "W" = GPIO levels written so far.
#include <iostream>
#include <string>
#include "pdx_station/station_core.h"
static const int8_t OK_PINS[] = {4, 5, 12, 13, 14, 16, -1};
static std::string writes;
int main() {
  StationCore s;
  StationConfig stored;
  memset(&stored, 0xff, sizeof stored);                 // empty flash
  static StationConfig flash;
  s.chip = "PC"; s.allowed = OK_PINS;
  strcpy(s.mac, "02:00:00:00:00:01");
  s.hw_write = [](int p, bool l) { writes += std::to_string(p) + (l ? "H " : "L "); };
  static const int8_t AN[] = {16, 34, 35, -1};
  s.analog = AN;
  s.hw_adc = [](int p) { return p * 10; };
  s.hw_free = [](int p) { writes += std::to_string(p) + "Z "; };
  s.save = [](const StationConfig &k) { flash = k; };
  s.begin(&stored);
  std::string l;
  char o[420];
  while (std::getline(std::cin, l)) {
    size_t a = l.find(' ');
    uint32_t now = (uint32_t)std::stoul(l.substr(0, a));
    char w = l[a + 1];
    s.tick(now);
    if (w == 'T') s.info(o, sizeof o);
    else if (w == 'W') { std::cout << writes << std::endl; writes.clear(); continue; }
    else if (w == 'B') { s.begin(&flash); s.info(o, sizeof o); }        // restart
    else if (w == 'Q') { snprintf(o, sizeof o, "%d", s.key_ok(l.substr(a + 3).c_str())); }
    else s.command(l.substr(a + 3).c_str(), w == 'U', w == 'K', now, o, sizeof o);
    std::cout << o << std::endl;
  }
}
