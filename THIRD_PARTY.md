# Licences of Pd4Pdx Desktop

- **IZ7PDX – Pd4Pdx Desktop**: [https://github.com/Photoluis/Pd4Pdx_Desktop](https://github.com/Photoluis/Pd4Pdx_Desktop)
- **SP8ESA**: [https://github.com/SP8ESA](https://github.com/SP8ESA) — original ESP32-DATV v0.1.1: [https://github.com/SP8ESA/ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV)

**Pd4Pdx Desktop is under the PolyForm Noncommercial License 1.0.0** (`LICENSE`): free for any noncommercial use
(personal, amateur radio, study, research, clubs and associations, public institutions); no commercial use. Anyone who
passes on a copy of any part of it must also pass on the licence (or its URL) and the `Required Notice:` lines of
`LICENSE`, and credit "Pd4Pdx Desktop by IZ7PDX".

The original ESP32-DATV v0.1.1 code (https://github.com/SP8ESA/ESP32-DATV) is under the same licence -
Required Notice: Copyright (c) 2026 SP8ESA; its original documentation is in `README_SP8ESA.md`.

## Parts with their own licence

These parts are **separate programs** (they run in their own process and talk to Pd4Pdx Desktop through pipes,
UDP or files) or **libraries whose licence allows it** (LGPL, BSD, MIT). Each keeps its licence; the GPL programs
come with their sources or the address of their sources.

| Component | Where | Licence |
|---|---|---|
| Qt 6 / PySide6 (Qt for Python) | Python packages | LGPL-3.0 (dynamic libraries, not modified) |
| numpy, pyserial, ephem | Python packages | BSD-3-Clause / BSD / MIT |
| pylibiio, libiio | Python package, `sdr/libiio` | LGPL-2.1 |
| pyadi-iio | Python package | ADI BSD |
| pyrtlsdrlib (only the librtlsdr DLL is used) | Python package | MIT (packaging) |
| **RTL-SDR helper** `host/rtl_pipe.py` + `host/rtlsdr_lib.py` | separate program | **GPL-2.0-or-later** (it loads librtlsdr) |
| librtlsdr (osmocom rtl-sdr) | DLL of pyrtlsdrlib / `sdr/rtlsdr` | GPL-2.0-or-later |
| RTL Debug `tools/rtl_debug` (uses pyrtlsdr) | separate tool | GPL-3.0-or-later |
| leansdr / leandvb (`rx/`) | separate program | GPL-3.0 |
| LDPC decoder (Ahmet Inan, `rx/ldpc`) | separate program | see its source |
| ssdv (Philip Heron) | separate program `sdr/ssdv` | GPL-3.0 |
| HSmodem / oscardata (DJ0ABR) | separate program `sdr/hsmodem` | GPL-3.0 |
| libhackrf | DLL `sdr/hackrf` | BSD-3-Clause (hackrf_info / hackrf_transfer: GPL-2.0) |
| libusb | DLL | LGPL-2.1 |
| libwdi / wdi-simple | separate program `sdr/wdi` | LGPL-3.0 |
| FFmpeg | separate program | GPL (build of gyan.dev) |
| Firmware ESP32-S3 / ESP32-C5 (`firmware_s3`, `firmware_c5`) | runs on the board | GPL-3.0 (modulator from the ESP32-S3-CAM_PDX DATV Beacon) |
| Python | embedded in the package | PSF |
| FT8 / FT4 LDPC tables `host/ftx_tables.py` (generated from ft8_lib `constants.c`, Kārlis Goba) | data in our codec | MIT |
| FT8 / FT4 protocol (WSJT-X, K1JT and the WSJT development group) | our own encoder / decoder `host/ftx.py` (no WSJT-X code) | protocol description |
| librade (radae C port, David Rowe VK5DGR and the FreeDV project) | DLL `sdr/rade`, built by `tools/build_rade.sh` | BSD-2-Clause (`LICENSE.rade`) |
| Opus (inside librade: FARGAN / LPCNet) | inside the DLL | BSD-3-Clause (`COPYING.opus`) |
| FT2 mode (IU8LMC, Decodium) | our own encoder / decoder `host/ftx.py` (no Decodium or MSHV code) | protocol parameters |
| Message colours of the FT8 / FT4 / FT2 page | `host/ftx_colors.py`, our own code | colour scheme after MSHV by LZ2HV |
| Satellite images | `host/sat_img` | AI renderings of the 60 satellites: 50 CC0 1.0, 10 made from reference pictures keep their licence (CC BY 3.0 / 4.0, CC BY-SA 4.0, CC0) — see `host/sat_img/CREDITS.md` |
| Certificate backgrounds | `host/awards` | IZ7PDX compositions of the same satellite renders (licences of each reference kept, credit line printed on the certificate) — see `host/awards/CREDITS.md` |
| World map | `host/maps` | Natural Earth "NE1_50M_SR_W" (naturalearthdata.com), public domain; darkened / lightened copies made for the Pd4Pdx |

The SDRplay API, VB-CABLE and the ADALM-Pluto drivers are not included: they come from their makers.

**Online maps (APRS map, v0.48.0):** tiles of Esri World Imagery, World Boundaries and Places and World Street Map, downloaded at run time (never shipped), shown with the attribution required by Esri ("Tiles © Esri — …"); use subject to the Esri terms of use. Only the tile coordinates are sent; tiles are cached on the PC for 30 days. The built-in offline map (Natural Earth, public domain) stays available.
