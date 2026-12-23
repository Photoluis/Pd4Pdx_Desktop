# ESP32_PDX_DATV — firmware for the ESP32-S3

Lets the ESP32_PDX_DATV host (GUI and `host/tx_dvbs.py`) drive an **ESP32-S3** instead of the ESP32-C3, with the same
USB protocol. The I/Q modulator (Wi-Fi TX DAC, RRC 0.35) comes from the ESP32-S3-CAM_PDX DATV Beacon by IZ7PDX.

- Version 0.2: **QPSK only** (DVB-S and DVB-S2 QPSK), 10 kBd … 1 MBd, IF offset 0, no PA enable output.
- LED (WS2812 on GPIO48) as on the beacon: yellow = waiting, red blinking = TX, 1 Hz at −40 dB to 5 Hz at −5 dB.
- Link: native USB (Serial/JTAG) or UART0 through the board's USB-UART bridge (CH343/CP210x) at 3 Mbaud.
- Build (ESP-IDF 6.1): `idf.py set-target esp32s3 && idf.py build`

The firmware files `rf_s3.c` / `rf_s3.h` are GPL-3.0 (from the beacon); the host is PolyForm Noncommercial 1.0.0
(ESP32-DATV by SP8ESA). Amateur radio use only, 2300–2450 MHz.
