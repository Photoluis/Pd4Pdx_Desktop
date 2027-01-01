# Pd4Pdx Desktop by IZ7PDX

*English · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) ·
[Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) ·
[Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Amateur DATV and narrow-band station for the PC (**Windows 10/11 and Linux**) in the style of Pd4Pdx.

> 🎆 **Happy New Year 2027 to all radio amateurs and their families!** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop is **just born**: it already works, but it can be much improved with your help.
> Use **Tools → Feedback and ranks** to report bugs, ideas and tests on the air.

- **DATV TX** DVB-S / DVB-S2 with **ESP32-C3 / S3 / C5** boards, an **ADALM-Pluto**, a **PLUTO+** or a **HackRF One**.
- **DATV RX** DVB-S2 with **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** or **HackRF One** (QO-100 WB spectrum, click to tune).
- **Narrow band**: SSTV RX/TX, SSDV over RTTY, CW RX decoder, CW TX with an LMX2595 synthesizer, an ADALM-Pluto or
  a **HackRF One**, HSmodem (DJ0ABR) pictures on QO-100 NB, **QO-100 NB SDR receiver** (SSB / CW).
- **Satellites**: passes and Doppler of 60 amateur satellites, their transmitters (SatNOGS DB), antenna
  **rotator** (Prosistel D, Combi-Track, Yaesu GS-232, SPID, any Hamlib rotctld), **RX DSP MONITOR** that follows the signal, **SSTV AUTO** program.
- **Top bar**: receivers (RX), transmitters (TX) and the tool keys **SATELLITE TRACKER**, **ROTATOR**, **APRS**.
- **Operating mode** (MODE row): DATV QO-100, DATV TROPO (correspondent from the locator, rotator GOTO, QSO log
  sent to Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, voice: one mode at a time owns the receiver, the
  displays, the spectrum and the PTT.
- The interface is in **12 languages** (Settings → Language): English, Italiano, Deutsch, Français, Español,
  Português, Nederlands, Polski, Čeština, Русский, 日本語, 中文.

**New in 0.79-0.81**

- **STATION**: animated block diagram from the SDR to the antenna, with power, EIRP, gain and warnings; 13 ready examples, blocks
  that flip, a library of parts and your own models. Coax relays with four connectors (A-B-C-D) and **measuring instruments**:
  wattmeters and SWR meters, Bird 43 with its elements, dummy loads, spectrum analyzer and probes.
- **STATION CONTROL**: antenna switches with serial commands, **antenna of each band**, bistable relays, wiring diagram of every relay.
- **Rotator motion** (speed, direction, alarms) also in ROTATOR SETTINGS.
- **Screenshots** with the menus open: F12 window, F10 menu, F9 all the monitors, Shift+F12 every window. HF / VHF+ is now Shift+F9.
- The program opens on the main monitor; the window bar is on the right edge.

> ⚠ The powers, levels and SWR of the STATION diagram are **estimates from the data of the blocks**, not measurements. Library values are
> typical: check them with your own manuals. Transverters and power sensors not tried yet on real hardware.

![STATION: relay A-B-C-D](docs/img/station_relay.png)

![STATION: measuring bench](docs/img/station_bench.png)

**New in 0.57-0.78**

- **HF, MF, LF and VLF bands**, a memory for each band, **FT8 · FT4 · FT2** mode and FreeDV RADE **digital voice**.
- **PLUTO+ / LibreSDR on the network**: 10 MS/s reception; transmission stays off until you enable it.
- **ROTATOR** in three pages: satellite, **ground station** (real landscape, Fresnel zone, terrain profile, QRZ.com) and settings
  with presets, Moon / Sun, wind and remote control.
- **STATION CONTROL**: relays on serial ports or on ESP32 / ESP8266 boards, TX sequence, **transverters** and converters with LO and IF.
- **Satellites**: 60 in the list, **pass alerts on the phone**, AMSAT status, level of **your own signal** while you transmit.
- **Radiosondes**, APRS map with tracks and paths, FSK ID and picture noise reduction in SSTV.
- **Frequency alignment** between the SDRs, spectrum of the whole band received, every window on any monitor.

> ⚠ Tested so far **without RF** or only in simulation: PLUTO+ TX, relays and PDX STATION boards, transverters, FT2 and
> digital voice on the air. First try on a dummy load, and tell us how it went.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Every change is in the [CHANGELOG](CHANGELOG.md).

Version **0.81.1**.

## Main window

| Area | What it does |
|---|---|
| Header | Pd4Pdx logo, callsign, CPU/GPU load, device tiles: TX (C3, S3, C5, Pluto, HackRF) and RX (RTL, Pluto, SDRplay, HackRF, SIM) with present / chosen / busy state |
| Frequency displays | TX (red, ON AIR) and RX (green, LOCK) with SR, modulation, board or receiver |
| Bar | single **PTT** key, PLAY/STOP of the spectrum, RX START/STOP, views **WB / NB / 13 cm / 6 cm**, TX-RX SYNC, SWAP |
| Band plan + RX spectrum | same frequency scale; click on a slot = TX frequency, click on a signal = RX tuned and started (SR measured) |
| TX panel | source (file, test card, camera, IP CAM, TS file/URL, null TS, carrier), 4 video encoders (H.264/H.265 CPU or NVENC), audio meter, level, profiles |
| Monitor | TX PROGRAM + TX spectrum, RX video + RX spectrum, PSK and IQ squares, audio with volume, external RX window with telemetry |

Spectrum receiver *Automatic*: the SDRplay wide stream (10 MS/s, whole WB transponder), otherwise the BATC
online monitor when the receiver is narrow (RTL, Pluto, HackRF) and internet is there, otherwise the RX receiver.
The HackRF can also give the whole transponder at 10 MS/s (*HackRF (10 MS/s)*). The HackRF is half duplex: it
never receives while it transmits.

## Operating mode (MODE row)

A row of keys under the bands chooses **one** mode; it owns the receiver, the two displays, the spectrum clicks,
RX START and the PTT. Changing mode stops the reception of the previous one; while something transmits the change
is refused until PTT STOP. The band keys bring their mode (QO-100 WB = DATV QO-100, a terrestrial band from DATV =
DATV TROPO, the NB = voice). The centre of the window follows the mode; every page can be detached in a window.

| Mode | Centre of the window | RX START / spectrum click | PTT |
|---|---|---|---|
| DATV QO-100 | TX / Source + TX PROGRAM · RX monitor | DATV RX through the LNB | DATV TX (board or SDR) |
| DATV TROPO | the same + the **TROPO page** | DATV RX on the band itself (no LNB) | DATV TX |
| SSTV / SSDV | the SSTV window (RX, SSDV, TX, gallery) | SSTV RX on the chosen SDR | picture TX |
| CW | CW TX + CW RX, RX DSP MONITOR in CW above | RX DSP MONITOR in CW + decoder | CW TX |
| Voice FM·AM·SSB | RX DSP MONITOR + the **VOICE page** | RX DSP MONITOR | voice TX with the microphone |
| FT8·FT4·FT2 | the FTx page | FTx decoder | FTx TX |
| Telemetry | **MISSION CONTROL** (own window, full screen) | RX DSP MONITOR on the satellite downlink + decoder | none (receive only) |

![DATV TROPO](docs/img/tropo.png)

**DATV TROPO page**: call and locator of the correspondent → distance, short-path azimuth, his azimuth toward
you; **ROTATOR GOTO** (azimuth only, through the rotator of the Satellites window; refused while it tracks a
satellite) and STOP; **QSO** with UTC times, RX frequency, SR, MODCOD, best MER of the QSO, service name, reports
and note; **QSO log** (`tropo_qso.jsonl` in `%LOCALAPPDATA%\Pd4Pdx_Desktop`). *Send to log* and *Log programs…*:
**Log4OM** (UDP inbound ADIF_MESSAGE, 127.0.0.1:2236), **HRD Logbook** (QSO Forwarding → UDP Receive, WSJT-X
Logged ADIF, 2333), **QARTest** or any logger (ADIF file to import); optional sending at SAVE QSO; *Export ADIF…*.
ADIF: MODE ATV (DATV is not an ADIF mode), PROP_MODE TR, DVB-S2 data in the comment.

**VOICE mode** (RX): demodulator FM / AM / USB / LSB, filter of each mode (SSB 1.8-3.0 kHz, AM 4-9 kHz, FM channel
6.25 / 12.5 / 25 kHz), AGC FAST / MED / SLOW / OFF, squelch over the noise floor, tuning step 10 Hz - 25 kHz,
S-meter (S/N over the floor, level in dBFS). **DV** = FreeDV RADE digital voice, RX and TX.
**VOICE TX** with the microphone: USB / LSB / AM / FM (±2.5 or ±5 kHz, CTCSS) on an **ADALM-Pluto** or a
**HackRF One** (or an IQ file to test without RF); microphone gain, compressor, level, time-out. With TX⇄RX SYNC the
TX follows the receiver (QO-100 NB: its uplink). **PTT goes on the air at once**, without a question; the receiver is muted while you
transmit, except on QO-100 where you hear your own downlink.

**CW mode**: the CW decoder reads the RX DSP MONITOR audio; with TX⇄RX SYNC the CW TX follows the listened carrier
(QO-100 NB: its uplink); the TX tile (Pluto / HackRF) is the CW transmitter: TX CW and TUNE go
on the air at once.

**ESP32 boards (C3, S3, C5) transmit DVB-S2 only**: with one of them as TX tile the PTT of the other modes gives an error.

## Tools menu

### Satellites (tracking - RX DSP MONITOR - SSTV AUTO) and ROTATOR

![Satellites](docs/img/satellites.png)

- **SATELLITES**: the 60 satellites with search, mode filter (FM, SSB, CW, SSTV, SSDV, APRS, DATA, DATV) and band
  filter; azimuth and elevation now and the next AOS for your locator. For the chosen satellite: position, range,
  Doppler, the next passes and its **transmitters** with the downlink corrected for Doppler. *Update elements and
  transmitters* downloads the CelesTrak elements and the SatNOGS DB transmitters (~10 s).
- **RX DSP MONITOR**: double click on a transmitter = the receiver (RTL, Pluto, SDRplay, HackRF or SIM) goes on the
  downlink with the Doppler and the right demodulator (FM, USB, LSB, CW). **Follow signal** keeps the strongest
  signal in a window of ±6 kHz (FM) or ±3 kHz (SSB/CW) around the predicted frequency. Click on the spectrum to
  retune, wheel for fine tuning.

![RX DSP MONITOR](docs/img/monitor_sdr.png)

- **ROTATOR** window (its own key in the top bar), three pages. **SATELLITE**: map, sky, passes, simulation of the next 12 hours,
  ROTATOR MOTION with direction, speed and alarms (an axis that does not start, stops early or runs slowly). **GROUND STATION**:
  the path to another station from the locators, over the real landscape, with the Fresnel zone, the terrain profile, the worst
  obstacle and the data of QRZ.com. **ROTATOR SETTINGS**: Prosistel D (Wi-Fi or USB), Combi-Track, Yaesu GS-232, SPID or any
  Hamlib rotctld; travel limits, soft start and stop, 12 presets, parking, Moon / Sun, wind, offset, remote control (UDP, rotctld,
  web page). Only position readings, GOTO and STOP are ever sent to the controller. **TRACKING** goes to the AOS azimuth 5 minutes before.

![ROTATOR](docs/img/rotator.png)

- **SSTV AUTO**: the program receives the next SSTV satellite by itself (Doppler, rotator if wanted), skips to the
  next one when no SSTV is heard, and puts the pictures in the SSTV gallery.

![SSTV AUTO](docs/img/sstv_auto.png)

### Telemetry and APRS (MISSION CONTROL)

| UmKA-1 (GMSK USP 9600) | APRS / packet on 144.800 |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

The **TELEMETRY** mode opens MISSION CONTROL: **UmKA-1** (GMSK 9600, USP with Reed-Solomon) with battery, sun and
shadow, solar panels, power channels, status flags and trends; **AX.25 satellites** (AFSK 1200, G3RUH 9600) and
**terrestrial APRS / packet**: stations heard with distance and azimuth from your locator, radar, messages,
telemetry and a high-resolution **map** (Esri satellite imagery with names, street map or offline world map:
wheel to zoom, drag to move, right click for *My station*, *All stations*, *World*); **BPSK beacons** (QO-100 400 bps,
AO-73 / JO-97 1200). A recording (SatNOGS ogg, WAV) can be decoded too. Frames are saved as CSV.
MISSION CONTROL has an **S-meter** of the receiver. APRS: **big map** window, stations kept for 48 h, sounds for a
new station and for a message to your call, and a **digipeater** (fill-in WIDE1-1 or WIDEn-N, off by default, FM
AFSK 1200 with the Pluto or the HackRF on the frequency listened to; an IQ file for the tests).

### FT8 · FT4 · FT2
Our own encoder and decoder: weak signals (OSD, a priori), colours for new and worked stations, auto sequence, ADIF log, full
screen on any monitor. TX through a sound card (external radio), the Pluto, the PLUTO+ or the HackRF, or into an IQ file.

### Station: STATION CONTROL, sound cards, QRZ.com, zoom

- **STATION CONTROL** (Tools): named setups of relays on the RTS / DTR lines of several serial ports, or on **PDX STATION** boards
  (ESP32, ESP32-C3, ESP8266; Wi-Fi or USB; [web installer](https://photoluis.github.io/Pd4Pdx_Desktop/install/station.html)). TX
  sequence with a drawing and a try without RF. If a relay does not answer, the RF does not start; if it is lost, the TX stops.
- **STATION** (Tools): block diagram from the SDR to the antenna with named profiles; drag from a connector to another for a cable, right
  click to flip a block. USE THIS PROFILE sets converters, relays and the highest safe TX level (not of the ESP32 boards).
- **Converters**: LO and IF of transverters, upconverters and downconverters, for TX and RX apart; the displays keep the frequency
  at the antenna.
- **Frequency alignment**, **my own signal** (level of your downlink against the beacon), **pass alerts** (ntfy or WhatsApp),
  **AMSAT status** and **radiosondes** are in the Tools menu too.

- **PTT relay / sequencer** (Settings): a USB-serial adapter keys an external relay box (PA, coax relay) with RTS,
  DTR or both, normal or inverted; pre-delay relay → RF and tail RF → relay, TEST button. Opening the port never
  keys the relay. Every transmitter keys it (DATV, SSTV / SSDV, CW, VOICE, APRS digipeater); IQ files do not.
- **Sound cards**: one for the program sounds, one for the radio audio (Settings > Sounds).
- **QRZ.com**: your QRZ.com account (Settings > QRZ.com, password encrypted on this PC) for the callsign lookup; the
  TROPO page fills the locator of the correspondent.
- **Text size of each window and panel**: Ctrl + / Ctrl - / Ctrl 0 under the mouse, View → Text size, Settings →
  Windows; remembered per window, panel and mode page.
- **Voice DSP** (VOICE TX): equaliser profiles (DX, ragchew, contest, FM repeater), noise gate and compressor depth.

### QO-100 NB SDR receiver (SSB - CW)
A click on the NB spectrum (or *Tools → QO-100 NB SDR receiver*) listens there in USB, LSB, CW or FM through the
LNB, with the same spectrum, waterfall and fine tuning.

![QO-100 NB](docs/img/nb_sdr.png)

### SSTV (RX - TX - gallery)
- **RX** from the sound card, an audio file (WAV, FLAC, MP3, OGG ...) or an SDR (RTL, Pluto, SDRplay) with our
  SSB/FM demodulator. Martin M1/M2, Scottie S1/S2/DX, Robot 36/72, PD 50..240; VIS down to 0 dB S/N, start also
  without VIS, sound card clock (slant) corrected, S/N measured on the sync pulses. RF view of the channel:
  click = signal at 1700 Hz, wheel = fine tuning.
- Every picture is archived (PNG + WAV of the transmission + JSON telemetry) in the **gallery** (player,
  decode again, delete).
- **TX**: picture or test card with two texts, to the sound card, to the **Pluto or HackRF in SSB** (USB/LSB) or
  to an IQ file (no RF). While sending, the line (SSTV) or the packet (SSDV) on the air is shown.
- **TX list and TX AUTO**: a strip of pictures with flags (ticked = in the list, in order); TX AUTO sends them one
  every N minutes, one cycle or LOOP with N cycles (∞ = until STOP). STOP or PTT ends it.
- In the SSTV / SSDV mode the whole module fills the lower part of the main window; *Detach in a window* puts it
  on another monitor (remembered).

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

![SSTV QSO](docs/img/sstv_qso.png)

**SSTV QSO** (TX tab): keys TEXTS / CQ / REPLY / TNX QSO 73. A received picture is read with the Windows OCR:
his callsign goes into *Correspondent*, REPLY writes "HIS DE MY" + "UR RSV 595" with his picture as a thumbnail;
the ticked **QR codes** of the gallery (QRZ page, website…) are drawn in the corner of the picture.

### SSDV over RTTY
- **RX**: RTTY 50-1200 baud with automatic tones, SSDV packets with CRC and Reed-Solomon, JPEG rebuilt while it
  arrives, map of the missing packets, `$$` telemetry lines.
- **TX**: format SSDV RTTY 300/600 baud in the TX tab, picture 320x240 or 640x480, callsign, image ID, quality.
- Uses the reference `ssdv` tool (Philip Heron, GPL-3.0) as a separate program in `sdr/ssdv`.

### CW RX (decoder)
RX DSP MONITOR (CW mode), sound card or WAV; tone and speed found by themselves, follows QSB, soft decision on every word with Q codes
and callsigns. 20 WPM hand keying: about 5 % character errors at 0 dB and 16 % at -3 dB S/N in 500 Hz.

### CW TX (LMX2595 - Pluto - HackRF)
*Transmitter*: **ADALM-Pluto** (70-6000 MHz), **HackRF One** (1-6000 MHz) or an IQ file (test, no RF): carrier
exactly on the dial, keying edges shaped (5 ms raised cosine, no clicks), beacon repeat, level per transmitter,
bands 10 m .. 6 cm. Or the **LMX2595**: USBDAALBFER interface (Raspberry Pi Pico 2) with an LMX2595: IARU narrow-band centres from 3 cm upwards,
external multiplier xN, reference and XO correction, power, 5-40 WPM, beacon repeat, macros `{QRZ}` `{LOC}`,
6 memories. **Mixer**: the LMX as LO of an external mixer (IF, side, range checks, image, other IF/LO pairs).
RF only with TX CW or TUNE. During the transmission the text is shown live: sent characters in yellow, the
character on the air in red with its Morse, a progress bar.

![CW TX](docs/img/cw_tx.png)

### HSmodem (DJ0ABR)
Pictures on QO-100 NB with HSmodem/oscardata (separate program, GPL-3.0, downloaded by `tools/get_hsmodem.py`).
Our USB demodulator (100-3100 Hz) plays on an output device read by oscardata: a virtual audio cable is needed.

## Frequencies

Receivers subtract the **LNB LO** of the Settings (9750 MHz by default). Without an LNB set the LO to **0** and
enter the direct frequency. Limits: RTL 24-1766 MHz, Pluto 70-6000 MHz, HackRF 1-6000 MHz, SDRplay 0.001-2000 MHz (on QO-100 through
the shared wide stream, elsewhere opened alone for the narrow modes).

## Help improve Pd4Pdx: feedback, ranks and leaderboard

**Tools → Feedback and ranks**: rate a module, report a bug with the steps, or tell how a test on the air went.
Every feedback is worth points and raises your **rank** from *Recluta* to *Generale*; there are **10 medals** to win.

| Feedback | Points |
|---|---|
| Rating only | 1 |
| Comment or suggestion (20+ characters) | 5 |
| Bug report with the steps, or module tested on the air (40+ characters) | 10 |

| My rank | Certificate |
|---|---|
| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |

Why it is worth it:

- **For you:** ranks, medals and a **scroll** (PNG / PDF) with your callsign and the date, also printable from
  the program.
- **For the project:** real tests on different radios, SDRs, antennas and PCs; bugs found and fixed sooner, the
  modules you use most improved first.
- **For everyone:** the [public leaderboard](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), where each tester downloads their scroll and medals.
- **Privacy:** nothing leaves the PC before you register and press SEND; the leaderboard shows only callsign,
  rank and points, and only if you tick it. The e-mail is optional and never shown.
- **Data of the PC (optional):** only with your consent the program sends the author your callsign, its version, the
  system, CPU, GPU, RAM and measured speed: a private sheet, never public. *Settings > Station* switches it off and
  deletes your row.

## ESP32 boards (C3, S3, C5): which firmware

| Board | Firmware it needs | Where |
|---|---|---|
| **ESP32-C3** | the original **ESP32-DATV v0.1.1** firmware of SP8ESA (unchanged) | [SP8ESA/ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV) release |
| **ESP32-S3** | the **Pd4Pdx Desktop host firmware** for the S3 | folder [`firmware_s3/`](firmware_s3/) of this repository |
| **ESP32-C5** | the **Pd4Pdx Desktop host firmware** for the C5 (13 and 6 cm) | folder [`firmware_c5/`](firmware_c5/) of this repository |

The S3 and C5 host firmware speaks the USB protocol of Pd4Pdx Desktop (INFO, symbol stream, reports) and uses the
RF modulator of the IZ7PDX beacon projects:

- ESP32-S3: [Esp32s3-cam-pdx-datv-beacon](https://github.com/Photoluis/Esp32s3-cam-pdx-datv-beacon)
- ESP32-C5: [ESP32-C5_13-6CM_pdx-datv-beacon](https://github.com/Photoluis/ESP32-C5_13-6CM_pdx-datv-beacon)

**Web installer (Chrome / Edge, no ESP-IDF): https://photoluis.github.io/Pd4Pdx_Desktop/install/** — one button for
the S3 (PDX-S3-0.2.0) and one for the C5 (PDX-C5-0.2.1).

> ⚠ **This is NOT the firmware of the PDX DATV beacons.** It works only with Pd4Pdx Desktop on a PC: the board does not
> transmit on its own, has no web page and no test card. Installing it erases the whole flash (beacon, settings, video
> areas). To go back to the stand-alone beacon use its own installer:
> [S3 beacon](https://photoluis.github.io/Esp32s3-cam-pdx-datv-beacon/) ·
> [C5 beacon](https://photoluis.github.io/ESP32-C5_13-6CM_pdx-datv-beacon/).

> **Check the board and the port first.** Make sure that the board connected is really the S3 or the C5 you want to
> load, and that the COM port you choose in the installer is the one Pd4Pdx Desktop found for it (USB menu 🔌: port
> and MAC of every board; Windows: Device Manager → Ports). With more ESP32 boards on the PC, unplug the others.

**A board with the beacon firmware does not work with Pd4Pdx Desktop**: the beacon transmits on its own and does not
answer the host. Load the host firmware of this repository with the web installer, or build it (ESP-IDF 6.1: `idf.py build` in the folder,
then `idf.py -p COMx flash`; or esptool with the files of the build: S3 bootloader at 0x0, C5 bootloader at 0x2000,
partition table at 0x8000, application at 0x10000). Save the old flash first (`esptool read_flash 0 ALL backup.bin`).

When you click the **S3** or **C5** tile, Pd4Pdx Desktop asks the board (INFO; opening the port restarts the board,
never while on air). Without the right firmware it says so in the log and in a window, with these links. A board
found with the right firmware is remembered and not asked again.

## Install - Windows 10/11

**Installer (recommended):** `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` from the Releases page: installs for your user
only (no administrator rights) in `%LOCALAPPDATA%\Programs\Pd4Pdx Desktop`, adds the Start menu and Desktop
shortcuts, offers the drivers at the end; an update keeps the settings. Uninstall from *Settings → Apps*.

**First start:** a short registration asks your **callsign** (required, checked) and the **language** of the
program: it starts in English and proposes the language of your callsign prefix (e.g. IQ7GC → Italiano), which you
choose by hand. Nothing is sent unless you tick the optional box (callsign and data of the PC). **Updates:** at start the program asks GitHub (in the background, no
personal data) whether a newer release exists and tells you in your language (*Download*, *Later*, *Skip this
version*; the check can be switched off there).

**Portable package:** `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` from the Releases page. It carries
everything the program needs: Python 3.14 (embedded) with PySide6/numpy/pyserial/pyadi-iio, FFmpeg 9.1
(x264, x265, NVENC), leandvb + LDPC decoder, libiio (Pluto), libhackrf, ssdv, HSmodem, picotool.

1. Extract the zip anywhere, e.g. `C:\Pd4Pdx_Desktop` (no admin rights, nothing written outside the folder).
2. Start **`Pd4Pdx_Desktop.bat`**. Optional: `install_windows.ps1` only adds the Desktop / Start menu shortcuts.
3. Drivers: **`Installa_driver.bat`** shows what is installed and asks before each one:
   - RTL-SDR and HackRF One: WinUSB driver installed with *wdi-simple* (libwdi, the engine of Zadig), also with
     the device unplugged;
   - ADALM-Pluto: official Analog Devices USB drivers (downloaded from the ADI GitHub release, SHA-256 checked);
   - VB-CABLE (VB-Audio, donationware; for HSmodem and external digital-mode programs): official zip from
     vb-audio.com, SHA-256 checked, silent install;
   - SDRplay API 3.x (RSPdx/RSP1/RSP2/RSPduo): the SDRplay site does not allow automatic downloads, so its
     download page is opened.
   `Installa_driver.bat -Status` only reports; `-Yes` installs everything missing; log in
   `%LOCALAPPDATA%\Pd4Pdx_Desktop\drivers.log`.

From the sources (developers): `install_windows.ps1` in a git checkout creates `.venv` and installs the Python
packages (`host/requirements-gui.txt`); the binaries in `rx/bin` and `sdr/` come from the build scripts in
`rx/` and `tools/`. `tools/make_portable.py` builds the portable zip.

## Install - Linux (Debian, Ubuntu, Raspberry Pi OS)

```
bash install_linux.sh
```
Installs `python3-pyqt5 python3-serial python3-numpy ffmpeg` with apt (asks first), offers the `dialout`
group and adds a menu entry.

## Folders

| Folder | Content |
|---|---|
| `host/` | the program (Python, PySide6 / Qt 6) and its tests (`python -m unittest discover -p "test_*.py"`) |
| `firmware/` | headers of the ESP32-C3 firmware (the firmware itself is the original release binary) |
| `firmware_s3/`, `firmware_c5/` | ESP32-S3 and ESP32-C5 firmware for this host (ESP-IDF) |
| `rx/` | leansdr / leandvb and LDPC decoder for DVB-S2 RX, Windows build script and patches |
| `tools/` | release, logo, ssdv, HSmodem, Pico firmware helpers, RTL debug tool |
| `sdr/` | external programs and libraries, not in git (libiio, libhackrf, ssdv, HSmodem, picotool, wdi-simple) |

## Licence

**PolyForm Noncommercial 1.0.0** ([`LICENSE`](LICENSE)): free for any noncommercial use (personal, amateur
radio, study, clubs and associations); no commercial use. Whoever passes it on keeps the licence and its
`Required Notice:` lines and credits **"Pd4Pdx Desktop by IZ7PDX"**. Parts with their own licence (separate
programs and libraries) are listed in [`THIRD_PARTY.md`](THIRD_PARTY.md).

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)

Amateur radio use only, within the limits of your licence. The program checks hardware limits, not band plans
or power.
