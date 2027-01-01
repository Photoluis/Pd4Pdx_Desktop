# PDX STATION 0.2.0

Relay board of Pd4Pdx Desktop (Tools > STATION CONTROL): PTT, amplifier, preamplifier, antennas. ESP32, ESP32-C3, ESP8266
(Wemos D1 mini, NodeMCU), up to 8 relays, over Wi-Fi or USB.

- `pdx_station/station_core.h`: the logic (commands, time limit of the TX relays, GPIO allowed); `test_core.cpp` runs it on the PC.
- `pdx_station/pdx_station.ino`: Wi-Fi, USB, flash memory, update over Wi-Fi.
- `build.sh`: builds the three files of `docs/install/firmware/station` (page `docs/install/station.html`).

A new board drives no GPIO until the program tells which ones. Without news of the PC the TX relays go back to rest in 5 s.
Commands from the network need a key (written over USB); they are not encrypted: home network only.
Use optoisolated relay boards. First try: nothing connected to the contacts, no amplifier, no RF.

0.2.0: `ADC 34,35` gives the millivolts of the analog GPIO (power and SWR with an AD8318, temperature, current; ESP32 GPIO 32-36 and
39, ESP32-C3 GPIO 0, 1, 3, 4, ESP8266 only A0 = 17). Never more than 3.1 V on a pin (ESP8266 chip: 1 V; D1 mini A0: 3.2 V). The
relay setup stored by 0.1.0 stays valid.
