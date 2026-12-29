# Changelog

Earlier versions: see the git tags (`git tag -n99`).

## v0.56.3 — 29/12/2026

- S-meter (RX DSP MONITOR, MISSION CONTROL, VOICE): the noise floor is now measured beside the passband (noise density in the ~48 kHz around the channel, other stations ignored) instead of following the channel level itself. Before, a continuous signal such as the QO-100 BPSK telemetry beacon or a carrier became "the noise" within seconds and the meter fell to S0 and stayed there.

## v0.56.2 — 29/12/2026

- ADALM-Pluto on the network link (ip:): the 4.8 MS/s wide reception of v0.55.0 used ~19 MB/s of the ~22 MB/s the link carries, and every ~10 s a block of samples was lost (short pause in the spectrum and the audio, SSTV no longer decoded: clock off by thousands of ppm). On ip: the receivers are back at 2.4 MS/s; the wide spectrum stays only with the USB link (usb:). The Pluto keeps 8 kernel buffers (~0.2 s) against short pauses.

## v0.56.1 — 29/12/2026

- DVB-S2 QO-100: the BATC online spectrum of the whole WB now stays on during the RX on the Pluto / RTL / HackRF, and comes back by itself whatever stopped it (a short BATC fault with the local scan in its place, a click on a signal while the local scan was running, PLAY pressed in between). Before, the spectrum could stay grey ("spectrum of N s ago") for the whole reception. Only a STOP pressed by you keeps it stopped, until the next RX START or band change.

## v0.56.0 — 29/12/2026

- **DVB-S2 on every terrestrial band, 4 m to 3 cm** (also TROPO): 4 m, 2 m and 9 cm no longer refuse DATV. In the small bands the SR is limited so that the signal fits: 4 m up to 333 kS, 2 m up to 1000 kS.
- **3 cm band** (10000-10500 MHz, IARU R1 segments): new band key with the ×3 / F mark. RX through the LNB of the QO-100 (IF = frequency − LNB LO, e.g. 10368.2 → 618.2 MHz) with any receiver. TX: Settings > 3 cm band = **3rd harmonic** of the Pluto / HackRF (default) or fundamental. On the 3rd harmonic the SDR is tuned to f / 3 and sends the **cube root** of the signal (pre-distortion), so DVB-S2, SSB, FM, CW and SSTV come out right on the 3rd harmonic. The TX display shows **×3 HARMONIC**; the Settings warn that a band-pass filter is always needed on the output. Fundamental: no supported SDR reaches 10 GHz (the LMX2595 gives a CW carrier only), so DATV is refused there.
- **ON AIR** on the TX display fades slowly in and out only in DVB-S2, and only while the signal is really transmitted.
- **Noise reduction** of the received audio (SSB, CW, AM, FM, any band): NR OFF / 1 / 2 / 3 beside the volume of RX DSP MONITOR (FONIA, CW, satellites). Our own DSP: noise followed in each frequency bin, Wiener gain with a floor (−10 / −16 / −22 dB), 21 ms of delay. Measured on speech-like signals in noise: noise in the pauses −9 / −15 / −20 dB, S/N +7 to +9 dB. Only what you hear: the decoders keep the untouched audio.
- **Text size of each window and panel**: Ctrl + / Ctrl − / Ctrl 0 on the window or panel under the mouse (mode page, RX DSP MONITOR, TX PROGRAM, Log, module windows), or View > Text size. Each one remembers its own size; Settings > Windows lists them and puts them all back to 100 %. Labels with a font of their own (big frequencies) grow too. It replaces the zoom per window of v0.51.0 (sizes kept).
- **SSTV QSO** (TX tab): keys TEXTS / CQ / REPLY / TNX QSO 73. CQ = "CQ DE <your call>" + locator; REPLY = "<his call> DE <your call>" + "UR RSV 595" with **his picture beside his call**; TNX QSO 73 at the end. At every picture received his callsign is **read from the picture** with the OCR built into Windows (I/1, O/0 mix-ups corrected) and the REPLY is proposed on the TX picture. Nothing is transmitted until you press PLAY / PTT.
- **QR codes on the TX picture**: import the pictures of your QR codes once with a name (QSL page, QRZ.com, web site...), tick the ones to send, choose corner and size.
- Separated the RX / TX device tiles from the SATELLITE / ROTATOR / APRS keys (line and lighter text); new ROTATOR icon.
- SSTV docked in the main window: QO-100 picture and sky plot smaller, the TX controls scroll: the window fits a 1440 screen. TELEMETRY page scrolls, band plan folded.
- DVB-S2 QO-100: if BATC sees a signal where your receiver gets nothing, not even noise, a warning says the LNB may be off (bias-tee 18 V, cable).

## v0.55.0 — 29/12/2026

- **Wide spectrum with the ADALM-Pluto in the narrow modes**: the receivers of RX DSP MONITOR, SSTV / SSDV, HSmodem, satellites and APRS take the Pluto at 4.8 MS/s: about 3.8 MHz of spectrum around the frequency (before about 1 MHz at 2.4 MS/s). The NB view keeps its fine bins (~150 Hz). The band spectrum (PLAY) with the Pluto needs half the tunings in the wide views.
- A narrow TX of the program on the same Pluto (SSB / FM / CW / SSTV / APRS) follows the 4.8 MS/s clock by itself (x2 interpolation, images under -70 dB): the RX goes on during the TX. If a TX at another clock is already on air (DVB-S2), the receiver stays at 2.4 MS/s.
- Not in DVB-S2 with the Pluto as TX board (the DATV TX needs 2.4 MS/s). Settings > ADALM-Pluto: "Wide spectrum in the narrow modes" (on by default).

## v0.54.0 — 29/12/2026

- Monitor column docked in the main window: **TX PROGRAM and RX monitor side by side** (TX on the left, RX on the right), each with its picture over its spectrum. Before, stacked in a wide and low area, the TX preview became tiny with the PTT off and the RX was squeezed on the air. In a tall window (detached dock) they stay one over the other. When the height is short, the RX first shortens its spectrum under the picture (down to 40 %), then the picture.
- **TX⇄RX SYNC**: a click on a signal of the RX monitor spectrum now moves the TX too (before only the band spectrum did). In DVB-S2 TROPO (bands received directly) the TX goes on the same frequency and SR as the RX, and a click on the TX band plan tunes the RX there. On the air the TX does not move: a line in the log says so.

## v0.53.1 — 29/12/2026

- QO100 WB key after the RX DSP MONITOR on the Pluto: the RX DL spectrum stayed dark except the A71A slice; now, with the spectrum on another device (BATC online, a second receiver, the SDRplay stream), PLAY starts again at once while the RX goes on.
- TX PROGRAM monitor off the air at half width (it took the whole width and pushed the RX monitor, the squares and the PLAYER keys under the bottom of the window).

## v0.53.0 — 29/12/2026

- Top bar: the RX tiles first, then the TX tiles, then three tool keys: **SATELLITE TRACKER** (Satellites window), **ROTATOR** (ROTATOR window) and **APRS** (TELEMETRY mode with the APRS / PACKET channels and MISSION CONTROL; nothing is started).
- ROTATOR window: **ROTATOR MOTION** panel: per axis the direction (CW / CCW, UP / DOWN), the angular speed, the target and the time to arrive; a chart of the angular speed of AZ and EL over the last 2 minutes.
- Rotator **alarms**, as the Pd4Pdx on the Raspberry: STALLED (the axis does not start within 6 s of a GOTO), BLOCKED (it stops before the target for 6 s), SLOW (under half of the speed it usually has, learned from the last moves); flashing red in the panel, line in the log and in the ROTATOR tab, sound 'Rotator alarm' (Settings > Sounds). ALARMS ON / screen only / OFF. Any rotator (measured from the positions it reports).

## v0.52.0 — 29/12/2026

- Main window, display row: RX on the left (RX display, RX START / STOP, TX⇄RX SYNC, SWAP), then PLAY, then the TX on the right (PTT, TX display), the MODE keys and a larger UTC clock. The mode row under the bands keeps only the mode note and SPLIT.
- One **DVB-S2** key for the two DATV modes: the band decides (QO-100 WB = through the satellite, 70 cm – 6 cm = TROPO). In DVB-S2 only that key is lit.
- A band key starts the receiver of the mode at the centre of the band (QO-100 NB 10489.750 MHz; QO-100 WB in DVB-S2: the A71A beacon 10491.5 MHz, 1500 kS). TELEMETRY is not started by the band keys.
- MONITOR SDR is now called **RX DSP MONITOR**.
- DVB-S2: the TX spectrum beside TX PROGRAM is shown only on the air (no preview with PTT off).

## v0.51.1 — 29/12/2026

- ADALM-Pluto: the default address is now the factory one, `ip:192.168.2.1`. A station that changed the Pluto address (`config.txt` `ipaddr`) can set its own default in `%LOCALAPPDATA%\Pd4Pdx_Desktop\pluto_default.txt` (first line, e.g. `ip:192.168.x.y`) or with the `PD4PDX_PLUTO_URI` variable; an address saved in Settings still wins.
- Settings > Export settings / Import settings: all the settings and the TX profile in one JSON file, to move a station to another PC. Passwords are not exported (QRZ.com account and IP cameras stay on the PC); window places are not imported. The import is applied at the next start.
## v0.51.0 — 28/12/2026

- **PTT relay / sequencer** (Settings): a USB-serial adapter keys an external relay box with RTS, DTR or both, normal or inverted, with pre-delay (relay → RF) and tail (RF → relay); the port opens with the line at rest, a TEST button keys the relay for 1 s without RF. DATV, SSTV / SSDV, CW, VOICE and the APRS digipeater key it; IQ file outputs do not.
- **APRS**: big map window, stations kept for 48 h (`packet/stations.json`), sounds (new station, message to your call, frame repeated), **digipeater** fill-in WIDE1-1 or WIDEn-N (2 hops), off by default, on the terrestrial channels only, FM AFSK 1200 on the frequency listened to with the Pluto, the HackRF or an IQ file; own frames never repeated, the same frame not twice in 30 s.
- **Separate sound cards** for the program sounds and for the radio audio (Settings > Sounds).
- **S-meter** in MISSION CONTROL (telemetry, packet and beacon views).
- **QRZ.com callsign lookup** (XML data service, your account; password encrypted with DPAPI on this PC): QRZ.com key in the DATV TROPO page fills the locator; TEST in Settings.
- **Zoom of each window**: Ctrl + / Ctrl - / Ctrl 0, remembered per window.
- **Voice DSP** in VOICE TX: equaliser profiles, noise gate, compressor depth, changed live on the air.
- **Rotators of other makers**: Yaesu GS-232A/B (AZ+EL or AZ), SPID Rot2Prog / MD-0x and Rot1Prog, Hamlib rotctld (host:port, any rotator Hamlib knows). Reads, GOTO and STOP only.
- ROTATOR page with a picture background.

## v0.50.1 — 28/12/2026

- SSTV / SSDV: a memory stores and recalls the frequencies of the SSTV module (RX and TX, sideband, receiver), not of the MONITOR SDR. Recalling it tunes the SSTV RX (one receiver only: an open MONITOR SDR is closed) and the displays change at once. Older memories with an SDR frequency go to the SSTV RX too.
- SSTV / SSDV with TX⇄RX SYNC: the SSTV TX follows the RX frequency and sideband (QO-100 NB: uplink = DL − 8089.5 MHz).
- Memory editor and tooltip show the SSTV RX / TX frequencies.

## v0.50.0 — 28/12/2026

- **First start**: registration window with the **callsign** (required and checked: placeholders such as N0CALL are refused) and the **language** of the program, starting in English: the language of the callsign prefix is proposed (IQ7GC → Italiano) and chosen by hand. An installation that already has a valid callsign is not asked again.
- **Update notice**: at start the program asks GitHub (background, no personal data) for the latest release; if it is newer, a window in the language of the program says so, with *Download*, *Later*, *Skip this version* and the switch for the check.
- S3 / C5: the firmware warning, the README and the web installer ask to check that the board connected is the right one and that the COM port is the one Pd4Pdx Desktop found (USB menu: port and MAC).
- Includes everything of 0.49.0 / 0.49.1 (SSTV module inside the main window, TX list and TX AUTO, web installer of the S3 / C5 host firmware at https://photoluis.github.io/Pd4Pdx_Desktop/install/).

## v0.49.1 — 28/12/2026

- **Web installer** for the ESP32-S3 and ESP32-C5 host firmware (`docs/install/`, GitHub Pages, ESP Web Tools 10.5.2, Chrome / Edge): PDX-S3-0.2.0 and PDX-C5-0.2.1, the same binaries tested on the air, with SHA-256. A clear warning: it is NOT the firmware of the PDX DATV beacons, it erases the flash, links to the beacon installers to go back.
- The firmware warning of the S3 / C5 tile gives the installer address and a button "Open the web installer". README: link and warning in *ESP32 boards*.

## v0.49.0 — 28/12/2026

- SSTV / SSDV: the whole module goes **inside the main window**, in the free lower part (no more empty, switched-off MONITOR SDR panel). It can still be detached by hand ("Detach in a window"), and the choice is remembered. An old "separate window" setting goes back inside once.
- SSTV RX: more room for the received picture: all the controls in one row, state and meters in the right column with the source card, RF and audio spectra.
- SSTV / SSDV TX: **list of pictures** with flags (tick = in the list, numbered in order, ◀ ▶ to move, click = shown in the TX tab; pictures copied into `<SSTV folder>/tx_gallery`), and **TX AUTO**: the ticked pictures in order, one every N minutes (start to start; after a longer transmission a 3 s pause), one cycle or LOOP with N cycles (∞ = until STOP). Every picture goes out with the mode, texts and output of the TX tab. STOP or PTT ends it; during TX AUTO the operating mode cannot change.

## v0.48.1 — 28/12/2026

- SSTV: **one RF spectrum only**. With the SSTV window apart (second monitor) only its own spectrum is drawn and the main window says where it is; with the SSTV page inside the main window only the main window's one. Two big waterfalls on two monitors slowed everything down.
- SSTV: the rough S/N between pictures shows "—" when there is only noise (it showed "-117 dB").
- Satellites: picture, sky and compass row twice as tall (520 px) and smaller when the window has no room.
- ESP32-S3 / ESP32-C5: clicking the tile asks the board (INFO, never on air) whether it has the Pd4Pdx Desktop firmware; if not, a window and a log line say what to load (`firmware_s3/`, `firmware_c5/`) with the links of the RF modulator repositories. README: section *ESP32 boards: which firmware*.

## v0.48.0 — 27/12/2026

- **APRS / packet map in high resolution:** online tiles of Esri World Imagery (satellite), satellite + place names, or Esri World Street Map, drawn natively (`host/map_tiles.py`, the same sources Leaflet / Folium use), over the built-in offline map. Downloaded in the background, cached on the PC for 30 days, coarser tile shown until the sharp one arrives; only tile coordinates are sent. Attribution shown on the map.
- The map opens around the own station (~220 km: APRS is local), zooms down to ~1 km, true shapes (longitude scaled by 1/cos(lat)); right click = my station / IARU region / all stations / world and the map type (remembered, `aprs_map`). Call signs with a dark outline, readable on any map.
- Guide: all pictures redone in the dark theme; new pictures of MISSION CONTROL (UmKA-1), the APRS map, the rotator window, the feedback rank and the certificate.

## v0.47.5 — 27/12/2026

- Settings → Zoom: also 70, 80 and 90 % (default 100 %), for screens narrower than the 2050 px window.
- README in 12 languages: "Pd4Pdx Desktop is just born" notice with the feedback system.

## v0.47.4 — 27/12/2026

- Certificates: the user's new backgrounds per rank (10 cosmic dark + 10 orbital light, `host/awards`), soft panel behind the texts, style chosen in MY RANK, credit line of the satellite renders at the bottom. A full-size folder `%LOCALAPPDATA%\Pd4Pdx_Desktop\Pd4Pdx_certificate_award` wins over the program copy.
- MODE keys under the displays, aligned with PTT and the bands.
- Band keys 30 % larger again (memory keys as tall); MISSION CONTROL controls and tabs 30 % larger.

## v0.47.3 — 27/12/2026

- DATV: the TX frequency follows the band key (before, in DATV TROPO only 13/6 cm moved the TX: 9 cm, 23 cm, 70 cm stayed on the previous band). Last TX frequency remembered per band, else beacon / default (70 cm 434.5, 23 cm 1255, 9 cm 3405); the log says when the TX board does not transmit DATV there.
- **SPLIT / CROSS BAND:** click on "TX" or "RX" of a display = menu of the bands of that side only; SYNC goes off, "SPLIT · TX 23 cm · RX 13 cm" in the MODE row; a band key puts TX and RX back on the same band.
- Band and memory keys 20 % larger, aligned under the displays; UTC clock at the end of the MODE row.
- Registration: short GDPR privacy notice (contact iz7pdx@gmail.com) with its own "I accept" box, needed to register.

## v0.47.2 — 27/12/2026

- **Receivers distorted and jerky spectrum: cause found.** Two copies of the program were open together and both scanned their spectrum with the same ADALM-Pluto (RX LO changed 40 times in 10 s between 70 cm, 23, 13, 9 and 6 cm). Now only one copy can run: a second start brings the open window to the front; the restart from the settings waits for the old copy.
- MONITOR SDR: red warning when another program changes the RX frequency or clock of the Pluto in use.

## v0.47.1 — 27/12/2026

- Feedback and ranks: button **Public leaderboard (browser)** in MY RANK and LEADERBOARD = the public page in the default browser.

## v0.47.0 — 27/12/2026

- Feedback server online (Google Apps Script of the author) and set in the program: Tools → Feedback and ranks sends to it and reads the leaderboard.
- **Public page** at the same address: leaderboard (callsign, rank, points, medals; public users only) and for each tester the **scroll** (A4 landscape PNG / PDF) and the **medals** (PNG) drawn in the browser with callsign and date.
- README in 12 languages: section "Help improve Pd4Pdx: feedback, ranks and leaderboard" with the advantages and the privacy rules.
- Tests with a scratchpad data folder never reach the real server.

## v0.46.0 — 27/12/2026

- Licence: **PolyForm Noncommercial 1.0.0** with a second Required Notice (IZ7PDX - Pd4Pdx Desktop) and the credit "Pd4Pdx Desktop by IZ7PDX" (README in 12 languages, `THIRD_PARTY.md` rewritten: every part with its own licence, separate programs marked).
- Qt for Python: the program moved from PyQt5 (GPL) to **PySide6 6.12 / Qt 6** (LGPL): `host/qt.py` (compatibility layer) and `host/qt_audio.py` (the Qt 5 audio classes on top of QAudioSink / QAudioSource / QMediaDevices). Installers, launcher, requirements and the RTL Debug / icon tools updated.
- RTL-SDR: pyrtlsdr (GPL) is no longer loaded by the program: own ctypes binding `host/rtlsdr_lib.py` used only by the helper program `host/rtl_pipe.py` (GPL-2.0-or-later, separate process); the RTL panorama (SCAN) now also goes through the helper (`--mode sweep`). RTL Debug keeps pyrtlsdr as a separate GPL tool.
- The portable package leaves out PyQt5 and pyrtlsdr.

## v0.45.3 — 27/12/2026

- The RX tile is the receiver of every mode: in TELEMETRY / CW / VOICE a running MONITOR SDR (and the telemetry decoder) stops and starts again on the new receiver, in SSTV / SSDV the SSTV RX does the same; a receiver chosen in the MONITOR SDR panel moves the RX tile; a reception started from SATELLITES uses the receiver of the RX tile.

## v0.45.2 — 27/12/2026

- SATELLITES: a transmitter chosen with a double click (or the MONITOR SDR key) sets the OPERATING MODE of the main window from its type: CW beacon = CW, FM / SSB / transponders / repeaters = VOICE, APRS / digipeater / telemetry (AFSK, FSK, GMSK, BPSK, USP) = TELEMETRY with the decoder of that source started, SSTV / SSDV = that mode with the SSTV RX on the downlink (Doppler at the start), DATV = DATV QO-100 / TROPO. The spectrum goes to the band of the downlink.

## v0.45.1 — 27/12/2026

- TELEMETRY: the QO-100 NB view is a view of the mode (entering TELEMETRY from QO-100 NB keeps NB); RX START on a source moves the spectrum to the band listened to (QO-100 beacons = NB, UmKA-1 = 70 cm, FUNcube = 2 m).

## v0.45.0 — 27/12/2026

- Guides when moving a panel: targets on the four edges of the window and, on the panel under the mouse, left / right / above / below (beside it) and centre (on top of it as a tab); the place is drawn in yellow with its name and the panel goes there on release (released elsewhere = free window). Qt's blue preview is off. View → Guides when moving a panel.
- Window layouts (View → Window layout): factory layout (from the program, cannot be deleted), user layouts saved by name, layout at start (last used / factory / a saved one); the last one is saved at closing. Module windows take their place from the layout when they open.
- Window bar: icons of the open windows (main, free panels, module windows) over the bottom of the main window, click = to the front. Auto (only with one monitor) / Always / Off, in the View menu and in Settings → Windows.
- Telemetry: QO-100 (BPSK beacon, AO-40 format) always in the list, second, with its name.

## v0.44.0 — 27/12/2026

- SATELLITES: colour scale of priority (in view green, AOS < 5 min amber, < 15 min yellow, < 60 min blue, later grey) with a legend; by default the list is sorted by priority (in view first, highest elevation first, then the nearest AOS) and the next AOS shows the minutes left.
- Click on Satellite, Modes, AZ, EL or Next AOS = sort by that column (again = reverse); the choice is remembered.
- Spoken alerts in English for the chosen satellite (system voices, offline): position and in view or not when chosen, AOS in 5 min / 1 min / 10 s, AOS, maximum elevation, LOS in 1 min, LOS with the next pass, position every 1/2/5 min during the pass (optional). On/off, voice (male 1/2, female 1/2), volume, test.

## v0.43.0 — 27/12/2026

- Tools → Feedback and ranks: registration (callsign, name, optional e-mail, consent, public leaderboard yes/no, local token), feedback (rating, comment, suggestion, bug with the steps, module review) with points 1/5/10, ranks Recluta → Generale (0/5/15/30/50/80/120/170/240/350 points) with insignia, 10 medals, list of the modules to review, certificate PNG/PDF, leaderboard.
- Nothing leaves the PC until the user presses Send; without a server address or internet the feedbacks wait in a local queue.
- Server: `tools/feedback/Code.gs` (Google Apps Script bound to a Google Sheet of the author) and `tools/feedback/SETUP.md`.

## v0.42.1 — 27/12/2026

- The TX slot drawn on the RX spectrum follows the operating mode: CW (carrier ±250 Hz, CW TX frequency), VOICE (voice TX frequency and mode), SSTV/SSDV (SSTV TX). Before it was always the SSTV TX ("TX USB 2400.2000" also in CW).

## v0.42.0 — 27/12/2026

- TELEMETRY: AO-40 format BPSK beacons. Own demodulator (`bpsk.py`): carrier from the z² line, symbol rate from
  the |z|² line (SatNOGS recordings are resampled: 1202–1206 Bd), timing searched block by block (128 symbols),
  differential decision; Manchester 400 bps with the split-pulse matched filter. AO-40 FEC (`ao40.py`: 80×65
  interleaver with 65 sync bits, Viterbi k=7, CCSDS scrambler, two RS(160,128)) and the uncoded 512-byte block
  (sync 0x3915ED30, CRC-16 CCITT-FALSE). Sources: QO-100 PSK beacons 10489.750 / 10489.800 (MONITOR SDR in USB
  through the LNB) and FUNcube AO-73 / JO-97 (DBPSK 1200). Beacon view: counters, the last text block in 8×64
  characters (binary payloads as hex, FUNcube satellite id and frame type), last blocks; CSV log. Checked on real
  recordings: JO-97 SatNOGS 15644172 50/50 frames equal to SatNOGS, AO-40 uncoded recording 3/3 blocks with CRC
  OK. Not yet tried on the real QO-100 beacon.
- APRS map: higher resolution base map (Natural Earth, 15 px per degree), opens on the IARU region of the own
  station, wheel = zoom at the pointer, drag = move, double click = region, right click = region / all stations /
  world; scale in km.
- Mic-E: the radio type code is no longer in the comment (e.g. `` ` `` … `_(` = Yaesu FT2D); the radio is shown
  in the TYPE column.
- SSTV gallery: smaller mark boxes.

## v0.41.0 — 27/12/2026

- Frequency displays tune like a drum dial: the mouse over a digit lifts it (neighbours a little), the wheel or a
  click in the upper / lower half moves that digit by one, the changed digits roll. TX display = the TX frequency
  of the mode (DATV, CW, voice, SSTV / SSDV), RX display = MONITOR SDR, SSTV RX or DATV RX field.
- No confirmation before the RF: PTT (CW, voice) and PLAY (SSTV / SSDV with ADALM-Pluto or HackRF) go on the air
  at once.

## v0.40.0 — 27/12/2026

- TELEMETRY: AX.25 packet. Own AFSK 1200 and G3RUH 9600 / 4800 / 2400 demodulators (three demodulators side by
  side, zero-crossing bit clock for short packets), HDLC with CRC-16 X.25 and one-bit correction, APRS reader
  (positions, compressed, Mic-E, messages, status, T# telemetry, objects). Sources: UmKA-1 (USP), the AX.25
  satellites of the transmitter list (ISS APRS, FO-126, LASARSAT, CROCUBE...) with Doppler, and terrestrial APRS /
  packet channels with a free frequency (tropo). MISSION CONTROL for packet: traffic, radar from the own locator,
  map, stations heard, APRS telemetry or satellite beacon fields, last frames. CSV log. Checked on real SatNOGS
  recordings: FO-126 AFSK frames identical to SatNOGS (4 of 4, 2 of 2); LASARSAT 9600 from the SatNOGS audio
  files 7 of 24 (those files are too poor for 9600: SatNOGS decodes from IQ), none false. Receive only.

## v0.39.0 — 27/12/2026

- MISSION CONTROL: the TELEMETRY mode opens its own window (maximized, on a second screen if there is one;
  "Back in the main window" puts it back in the page). Graphic tiles drawn by the program: on-board clock and
  counters, Li-ion battery with estimated charge (green / amber / red, charging bolt, current direction, LOW /
  CRITICAL lights), sun / shadow, OBC thermometer, the three solar panels lit by their current, power channels with
  overcurrent, status lights, battery sensors and a trend chart of battery V / mA, solar mW and OBC temperature on
  the on-board time. The tables, frames, console and picture stay in the DATA tab. Header with satellite, receiver
  state and UTC. Receive only.

## v0.38.5 — 27/12/2026

- The TX PROGRAM · RX monitor panel opens only in the DATV QO-100 and DATV TROPO modes: in the other modes the View
  menu entry is disabled and the panel cannot be shown. This also removes the slow vibration of v0.38.3 (the width
  guard against the creep of the main window with the central panel hidden, now removed). Opened at its proper
  width the first time it appears in a DATV mode.

## v0.38.4 — 27/12/2026

- LIVE on the TX display only in the video modes (DATV QO-100 / TROPO, DVB-S2; DVB-T2 later): not in CW, VOICE,
  SSTV, SSDV, which keep only ON AIR.

## v0.38.3 — 27/12/2026

- View > TX PROGRAM · RX monitor in the CW / VOICE / SSTV... modes: the dock no longer grows slowly by itself (with
  the central panel hidden the main window gave it 6 px more at every relayout). It opens at once at the saved width
  (at most 40 % of the window) and keeps it; dragging the separator with the mouse still changes it.
- RX monitor: the PSK / IQ squares never ask for more width than the column has.

## v0.38.2 — 27/12/2026

- CW receiver of the MONITOR SDR: a click on a CW signal in the RF view now puts its carrier exactly on the 700 Hz
  tone (the strongest bin within +-150 Hz of the click, interpolated); before the click was treated as USB and put
  the signal at 1700 Hz, outside the CW filter (silent). CW filter 500 Hz centred on the tone (was 300-1100 Hz),
  RF view 6 kHz wide with a 1 kHz grid, the red line = where the carrier must be, frequency of the carrier shown.

## v0.38.1 — 27/12/2026

- Memory keys M1..M8 are contextual: each operating mode + band (DATV QO-100 on the WB, VOICE on the NB, CW on 2 m...)
  has its own 8 memories, only those of the context in use are shown. Right click = menu: recall, store what is in
  use now, rename (name shown on the key), edit frequencies, clear. The old single list is moved once into the
  context of each memory. In the non-DATV modes a memory keeps only the SDR receiver (no DATV TX/RX fields).
- ROTATOR window: click on a pass of the table = PREVIEW of that pass in the sky and in the elevation profile, row
  highlighted, amber PREVIEW label (click again, Esc or LIVE = back). Red LIVE label with a slow fading blink when
  the view shows now, SIM with the offset when the time is simulated. The same labels on the sky of SATELLITES.
- TX display: red fading LIVE while the PTT is on and the transport stream really reaches the transmitter (TX
  spectrum data in the last 2 s); in CW / SSTV / VOICE while their transmitter is on the air.
- SSTV gallery: larger, well visible mark box (light border), green with the tick when marked.

## v0.38.0 — 27/12/2026

- ROTATOR window (opened by MONITOR SDR and TRACKING in the satellites window, or from the ROTATOR tab): the SAT
  TRACKING panel of the Pd4Pdx HDMI on the PC — world map with 1..6 orbits of ground track, past track, footprint,
  station and satellite; picture, NORAD, orbit class, note, period / inclination / altitude, age of the elements; sky
  with the pass, AOS / LOS and the rotator position; AZ EL, distance, altitude, radial speed, sub-satellite point,
  IN VIEW / AOS IN; elevation profile of the pass with the time cursor; next passes. TIME bar: cursor from -12 h to
  +12 h, PLAY x1..x900 (replay of the passes of the last 12 hours), LIVE. The simulated time moves only the view.
  On a second screen (maximized) when there is one. Map: Natural Earth (public domain).
- SATELLITES: picture, sky and azimuth compass (AOS / LOS / max elevation, satellite and rotator) of the chosen pass.
- Satellite pictures: the 49 new renderings with name and logo; the credit is now at the top of the picture.
- Dark title bar: caption colours set as well (Windows 11) and every window checked again every 0.7 s (a detached
  window got a new native window with a white bar).

## v0.37.0 — 26/12/2026

- Tools → Satellite images: the user loads a picture for any satellite of the list (JPG/PNG/WebP/BMP up to 15 MB,
  shorter side at least 400 px, proportions up to 2.5:1), converted to an 800 x 800 JPEG (as the program's pictures) of at most ~300 KB on a dark
  matte without cropping, with type, author, licence and source; it wins over the program's picture and can be removed.
  Double click on a satellite photo opens it.
- Satellite pictures: 49 photorealistic AI renderings in `host/sat_img`, one per satellite of the list (39 CC0, 10 made
  from a reference picture keep its licence and attribution; `host/sat_img/CREDITS.md`); the credit under the picture
  reads "AI rendering · ref. … · licence", read from the folder of the picture shown; image packs with
  `images/photos` / `images/illustrations` subfolders are read, placeholders never.
- New operating mode **TELEMETRY** (receive only): UmKA-1 GMSK USP 9600 / 4800 on 437.625 MHz with the MONITOR SDR
  and the Doppler of the orbit; values (on-board clock, battery, solar panels, power channels, flags), frame log,
  on-board console, pictures put together from the file blocks, CSV log in `%LOCALAPPDATA%\Pd4Pdx_Desktop\umka`;
  "Decode a recording" reads an FM audio recording (e.g. a SatNOGS .ogg). PTT disabled in this mode.
- UmKA-1 (RS40S) telemetry, first part: own decoder of the SPUTNIX USP framing (GMSK 9600, sync + PLS, Viterbi k=7,
  CCSDS scrambler, Reed-Solomon (255,223)) and reader of beacon, EPS, console and picture blocks; on a real SatNOGS
  pass 151 of 159 frames, plus 2 that SatNOGS had missed. The telemetry page comes next.

## v0.36.1 — 26/12/2026

- Window title bars always dark (also with the light theme), repainted at once, also for a tool detached again and for
  dialogs; file dialogs are Qt dialogs in the program theme (the native Windows ones were white).

## v0.36.0 — 26/12/2026

- MODE SSTV / SSDV: the SSTV window opens on its own and maximized (on the screen it was last on, else another
  screen than the main window's); the key brings it back when it was closed. View → "SSTV · SSDV in a separate window
  (full screen)" (on by default; off = the page in the main window as before).
- RX SSTV, on the right of the picture: satellite card (title, photo, sky with the pass, data: AZ/EL, range, Doppler,
  next pass, transponder, uplink) above the narrow RF spectrum and the audio spectrum; the RF spectrum is shown here
  also when the main window shows it.
- Satellite photos: `<name>.jpg/.png/.webp` in `%LOCALAPPDATA%\Pd4Pdx_Desktop\sat_img` (Linux
  `~/.config/pd4pdx_desktop/sat_img`) or `host/sat_img`; names compared without case, spaces and dashes; without a
  photo a card with the name and the file to add.
- Fix: the source card was never translated (wrong import since v0.29.0).

## v0.35.0 — 26/12/2026

- OPERATING MODE phase 5b, VOICE TX with the microphone: `host/voice_tx.py` (all our own DSP, numpy only):
  microphone of any rate -> 12 kHz, band-pass 250-2800 Hz, mic gain -20..+30 dB, compressor (up to +20 dB, 0.5 s
  release), soft clip; USB / LSB (complex band-pass FIR, opposite sideband and carrier below -45 dB), AM (carrier +
  audio), FM ±2.5 / ±5 kHz with CTCSS 67-250.3 Hz; polyphase interpolator to 2.4 MS/s (out-of-channel products below
  -60 dBc), LO 100 kHz below the dial, magnitude limiter, 10 ms ramp at the end; ~10 % of one core.
- VOICE page: "Voice TX" row (transmitter ADALM-Pluto / HackRF One / IQ file for tests, TX frequency, level,
  HackRF RF amp, microphone, gain, compressor, FM deviation, CTCSS, time-out 1-30 min, mic meter, PTT). PTT of the
  display row works in VOICE. Pluto / HackRF ask for a confirmation before going on the air (Yes / Yes until I close
  the program / No). TX⇄RX SYNC: the TX follows the MONITOR SDR (QO-100 NB: uplink = DL − 8089.5); the TX tile Pluto /
  HackRF chooses the transmitter. Receiver audio muted while transmitting (not on the QO-100 uplink: you hear your own
  downlink); a HackRF receiving is stopped first and restarted after the TX (half duplex). Mode change refused while
  on the air; the TX stops when the window closes.
- Tests: `test_voice_tx.py` (10); suite 247/247. Only IQ files were written: no RF.

## v0.34.0 — 26/12/2026

- OPERATING MODE phase 5, VOICE (RX): page VOICE FM·AM·SSB under the MONITOR SDR: demodulator FM / AM / USB / LSB
  (AM is new: envelope of the channel, carrier removed), filter of each mode (SSB 1.8 / 2.4 / 2.7 / 3.0 kHz shared by
  USB and LSB, AM 4 / 6 / 9 kHz, FM channel 6.25 / 12.5 / 25 kHz with an IF filter), AGC FAST / MED / SLOW / OFF,
  squelch 0-40 dB over the floor (2 dB hysteresis, 0.3 s hang), tuning step 10 Hz - 25 kHz (channel steps on the
  grid), S-meter (S/N over the floor with peak hold, level in dBFS, SQL when closed), volume. Filter changes are live
  (no reopening); the passband is drawn on the channel spectrum. The settings are kept and apply only in the VOICE
  mode (satellites, CW and the picture modes keep their own demodulator). TX with the microphone: next phase.
- Pd4Pdx icon (Pd4 / Pdx with the logo stripes) for the window, the shortcuts and the installer.
- Installer `tools/installer.iss` (Inno Setup 6): per user, no administrator rights; settings kept on update.
- The hidden pages of the operating modes no longer size the mode dock (the CW page made the next page 700 px tall).

## v0.33.0 — 26/12/2026

- OPERATING MODE phase 4, CW: the CW decoder reads the audio of the MONITOR SDR in CW (new source "MONITOR SDR (CW)";
  it follows the monitor when a click retunes it). In the CW mode the decoder starts with the monitor (click on the
  spectrum or RX START); RX STOP stops both; a STOP of the decoder by hand is kept.
- TX⇄RX SYNC on: the CW TX follows the listened carrier (direct bands: the same frequency; QO-100 NB: its uplink,
  downlink - 8089.5). The RX display shows the CW carrier (not the dial 700 Hz below).
- The TX tile chooses the CW transmitter: Pluto or HackRF chosen as TX = CW TX on it (when the tile changes or the CW
  mode starts); a transmitter chosen by hand in the CW window stays until the tile changes.
- CW with the ADALM-Pluto or the HackRF goes on the air only after a confirmation (Yes / Yes until the program is
  closed / No), for TX CW and TUNE; IQ file and LMX2595 do not ask.
- sdr_audio: audio taps (a second reader of the receiver audio).

## v0.32.0 — 26/12/2026

- OPERATING MODE phase 3: the QSO of the DATV TROPO log go to the logging programs. "Send to log ▾" (selected QSO,
  or those not yet sent there), "Export ADIF…" (.adi file) and "Log programs…" (name, kind, address or file, send
  at SAVE QSO). Defaults: Log4OM = UDP 127.0.0.1:2236 ADIF text (UDP inbound ADIF_MESSAGE in Log4OM), HRD Logbook =
  UDP 127.0.0.1:2333 WSJT-X "Logged ADIF" message (QSO Forwarding > UDP Receive in HRD), QARTest = an .adi file to
  import (QARTest has no documented UDP input). Nothing is sent automatically until chosen.
- ADIF record: MODE ATV (DATV is not an ADIF mode), PROP_MODE TR, BAND/FREQ (and BAND_RX/FREQ_RX when different),
  RST, GRIDSQUARE, MY_GRIDSQUARE, STATION_CALLSIGN, DISTANCE, ANT_AZ, COMMENT with SR, MODCOD, MER, service, note;
  ASCII only. The log remembers where each QSO went (column "Log").

## v0.31.0 — 26/12/2026

- OPERATING MODE phase 2, DATV TROPO: a TROPO page under the DATV panels with the correspondent station (call,
  his locator, my locator shared with Satellites) -> distance, short-path azimuth, his azimuth toward you, long path.
- Rotator: GOTO (azimuth only, the elevation is not changed) and STOP through the one rotator connection of the
  Satellites window; refused while the rotator tracks a satellite; position and pointing error shown. The rotator
  moves only with GOTO.
- QSO: START QSO / SAVE QSO with UTC times, RX frequency, SR, MODCOD, best MER seen during the QSO, service name,
  reports sent / received and a note; QSO log (`tropo_qso.jsonl` in the data folder, ADIF field names, ready for the
  export of phase 3) with delete and double click to reuse a station.
- The DATV RX frequency follows the mode: in TROPO a frequency of the band (before, the QO-100 downlink stayed in the
  field), per band remembered; back in DATV QO-100 the last downlink.

## v0.30.0 — 26/12/2026

- OPERATING MODE (phase 1): a row of MODE keys under the bands: DATV QO-100, DATV TROPO, SSTV, SSDV, CW, FONIA
  FM·AM·SSB. One mode at a time owns the receiver, the displays, the spectrum, RX START and the PTT. Changing mode
  stops the reception of the previous one (DATV RX, SSTV RX, MONITOR SDR, CW RX, HSmodem); with a transmission on the
  air the change is refused until PTT STOP. The mode is remembered.
- The centre of the main window follows the mode: DATV = TX / Source + TX PROGRAM · RX monitor; SSTV / SSDV = the SSTV
  window (RX SSTV / RX SSDV / TX / gallery) inside the main window with its RF spectrum above; CW = CW TX and CW RX
  side by side with the MONITOR SDR in CW above; FONIA = MONITOR SDR. "Detach in a window" puts a page back in its own
  window.
- Band keys bring their mode: QO-100 WB = DATV QO-100, a terrestrial band from DATV QO-100 = DATV TROPO, NB and the
  narrow bands from a DATV mode = FONIA; a mode that works on the band is kept.
- DATV TROPO: no LNB (the DATV RX receives the band directly), a click on a signal tunes the DATV RX.
- RX START / PTT / displays serve the mode: SSTV RX start (SDR source), MONITOR SDR, SSTV / SSDV picture TX (with its
  confirmation for Pluto / HackRF), CW TX; FONIA TX = next phase. A click on the spectrum tunes the receiver of the mode.

## v0.29.1 — 26/12/2026

- The RX display shows the receiver that is really working: when a tool (SSTV RX, SSDV, HSmodem) or the MONITOR SDR
  has tuned the SDR, the display shows its frequency (10 Hz), mode, device and tool, not the DATV RX field. The TX
  display shows the SSTV TX frequency while the Pluto / HackRF transmits a picture.

## v0.29.0 — 26/12/2026

- **Modules take the reception over.** When SSTV RX / SSDV (with an SDR receiver), SSTV TX with the Pluto or the
  HackRF, or HSmodem start, the main window stops its DATV RX, the MONITOR SDR and the spectrum PLAY (one receiver
  shared by two programs performs badly). PLAY comes back when the module ends. While a module receives, PLAY and a
  DATV RX on the same device are refused with a message.
- **The module's RF spectrum moves to the main window** (MONITOR SDR area, "SSTV RX · RF spectrum"): click = tune
  the module, the main view goes to the module's band (QO-100 NB, 2 m, 70 cm ...).
- **Source information in the SSTV window** where its spectrum was: QO-100 (AZ/EL from your locator, transponder,
  uplink, segment) or a satellite (sky plot with the pass, AZ/EL, range, Doppler on the dial, sub-satellite point,
  next pass, age of the orbital elements), or the band received directly.
- **Gallery:** pictures can be marked (check boxes, Ctrl / Shift click, Mark all / none) and deleted or exported
  together as JPEG or PNG to a folder you choose (remembered), optionally with audio and telemetry; files already
  there are never overwritten; "Open folder" after the export.
- **SSTV pictures joined late:** a picture started from its sync pulses (no VIS) and then ended is now placed at the
  bottom (the lines heard are the end of the picture; before, they were drawn from the top). The noise after the end
  of a transmission no longer adds coloured lines (a sync must be at most 8 dB under the picture's own syncs).
  The start without VIS looks 10 s back, so PD 180 / PD 240 can also start without VIS.

## v0.28.4 — 25/12/2026

- **NB alignment: the correction had the wrong sign.** Shown DL = IF + LO used and IF = RF − real LO, so a beacon
  seen 42.7 kHz high means the real LO is 42.7 kHz LOWER; the program raised it, so every ALIGN doubled the error.
  Found with a fake receiver behind a fake LNB (signals at fixed RF): now one ALIGN puts the beacon on 10489.750,
  a second one changes nothing, a manual alignment gives the same LO.
- ALIGN measures on the spectrum being received (also the MONITOR SDR band), averaged over the last seconds;
  before it used the average of old scans and often found nothing.
- After an alignment the MONITOR SDR stays on the same signal; 3 s hold while the receiver restarts.
- A click on the NB spectrum no longer resets the monitor LO when it already is the LNB LO; the spectrum takes the
  keyboard focus (the LO field no longer stays active).

## v0.28.3 — 25/12/2026

- **ALIGN now moves the spectrum** when the MONITOR SDR holds the receiver (Pluto/RTL/HackRF): that spectrum is built
  with the monitor's own LO, while the correction went only to the Settings LO, so nothing moved and every ALIGN
  added the same error again (the user's Settings LO had reached 9750.388). The error is now applied to the LO the
  spectrum on screen really uses, and the monitor / SSTV receivers on the LNB take the new LO (reopened).
- LO fields of the MONITOR SDR and of the SSTV receiver with 6 decimals (Hz): with 3 the correction was rounded to
  1 kHz and the next alignment no longer recognised the field as the LNB LO.

## v0.28.2 — 25/12/2026

- **QO-100 NB alignment that works with a real LNB error**: ALIGN searched the BPSK beacon only within ±30 kHz and only
  in a live spectrum, so with the user's LNB (+42.7 kHz) nothing happened. Now ±120 kHz; each candidate is scored with
  the other beacons 250 kHz away (CW 10489.500, upper 10490.000) and by its width (a 2.4 kHz SSB station is not the
  ~1 kHz BPSK beacon); the NB traces are averaged (beacons stay, SSB comes and goes); a stopped (grey) spectrum is
  still used (up to 10 min). The old trace is moved to the new LO at once.
- **Manual alignment**: right click on a beacon in the NB spectrum → "this is the BPSK / lower CW / upper beacon".
- "Beacon not found" now also goes to the log.

## v0.28.1 — 25/12/2026

- Window narrower again (it was still wider than the screen with the Windows scaling): TX⇄RX SYNC and SWAP back beside
  the RX display, smaller band and memory keys, narrower CPU/GPU meter. Minimum width 1886 px (was 2012).

## v0.28.0 — 25/12/2026

- **Band selector**: a second row under the displays with one graphic key per band — 4 m, 2 m, 70 cm, 23 cm, 13 cm,
  9 cm, 6 cm, QO100 WB, QO100 NB — each with its range and two lamps, RX (green) and TX (red), lit when the chosen RX
  receiver / TX board reaches the band (a TX SDR, Pluto or HackRF, also receives: the widest tuning span decides).
  Bands nobody reaches are dimmed. Every band has its own band plan (IARU R1, indicative) and its own receive
  spectrum: received directly (LO 0) with the RTL / Pluto / HackRF / SIM, through the LNB in the QO-100 views.
  A click on the spectrum (or on the band plan where no DATV TX is possible) = MONITOR SDR there, FM in the FM and
  satellite segments, USB elsewhere, on the chosen receiver that reaches the frequency.
- The window fits a 2560 px screen again: band keys, TX⇄RX, SWAP, memories (one row) and the UTC clock moved to the
  new row (minimum width 2012 px with the dark theme).
- **MONITOR SDR only where it is used**: QO100 NB, 4 m, 2 m, 9 cm (DATV panels hidden) and 70 cm, 23 cm, 13 cm, 6 cm
  (with the DATV panels); not in the QO100 WB (a monitor on a plain frequency is stopped there; a satellite being
  received keeps it).
- MONITOR SDR on a plain frequency (band click, memory) failed with "'NoneType' object has no attribute 'upper'";
  no Doppler text without a satellite.
- **CW TX window no longer jumps** at every character: the sent-text box has a fixed height and always the same
  lines; a long status line never widens the window.

## v0.27.0 — 25/12/2026

- **No more ~3 s freezes of the whole window**: the Satellites window read the Prosistel Wi-Fi rotator status every
  2 s in the GUI thread (80-100 ms each time, ~2.8 s whenever `prosistel.local` had to be resolved again by mDNS).
  The Wi-Fi rotator now has a thread of its own (status every 2 s, GOTO/STOP queued, name resolved once); the GUI
  never waits for the network. A watchdog writes the GUI thread's stack to `crash.log` if the window ever stops for
  more than 1 s again ("GUI frozen").
- **MONITOR SDR in the main window**: a dock (resizable, detachable, View menu) instead of a tab of the Satellites
  window; the Satellites window keeps SATELLITES, ROTATOR and SSTV AUTO and sends its receiver to the dock.
- **QO100 NB view without DATV**: the TX and Source panels and TX PROGRAM · RX monitor are hidden and the MONITOR SDR
  takes their place; the yellow "narrow signals only" note and the DATV TX label are gone. Keys renamed QO100 WB /
  QO100 NB.
- **FOLLOW SIGNAL disabled** for now (it made the reception less stable): the receiver stays on the predicted
  frequency + Doppler + the manual tuning.
- **8 memory keys** in the top bar (right click = store, left click = recall: view, RX, TX and, in the NB, the SDR
  receiver frequency and mode) and the **UTC clock**.

## v0.26.3 — 25/12/2026

- **SDR audio no longer in pieces**: the live audio (MONITOR SDR, SSTV *Listen*, NB SDR receiver) now has a jitter
  buffer filled by its own 20 ms timer (starts after 0.25 s, ~0.3 s of delay, refills after an underrun, drops the
  excess if the SDR clock runs ahead). Before, the card was kept almost empty and every late GUI tick was a gap:
  with the GUI late up to 0.35 s, 345 ms of silence in 20 s before, none now.
- **Spectra 20x lighter to draw**: the traces of the main RX spectrum and of the SDR / SSTV spectra used a 1.1-1.4 px
  pen (stroked outline of every noise zigzag: 25-28 ms per repaint at 2560 px, ~10 times a second, which delayed the
  audio); now 1 px: 1.1-1.4 ms. The SDR waterfall image is converted once per new row, not at every repaint.
- The Pluto presence check (every 5 s) no longer opens a libiio connection while our own receivers stream from it.

## v0.26.2 — 24/12/2026

- **MONITOR SDR / SSTV / HSmodem and the main spectrum on the same Pluto (or RTL, HackRF)**: the main spectrum kept
  sweeping the same tuner, retuning it under the SDR window = its spectrum and audio in pieces. Now the sweep stops
  before the SDR window opens the device, PLAY waits until it closes, and meanwhile the main spectrum shows the SDR's
  own band live (1.2 MS/s: the whole NB transponder).
- **Where we listen and transmit on the main spectrum**: red tuning cursor, green passband (USB / LSB / FM), dashed
  box of the span shown by the SDR window, yellow lines of the MONITOR SDR follow window; SSB TX of the SSTV / SSDV
  window (Pluto / HackRF) in red, solid when on the air.
- **NB beacon alignment (LNB drift)**: the BPSK beacon is found by itself (+-30 kHz around 10489.750, 6 dB) and its
  error shown as *BEACON +-N Hz*; **ALIGN** corrects the LNB LO of the Settings (and the SDR windows using it) so the
  beacon falls on 10489.750; manual: Shift + click on the beacon.

## v0.26.1 — 24/12/2026

- **SSTV AFC**: a transmission heard off frequency (QO-100 NB 24/12: -257, +52, +112 Hz) was never started by its
  VIS (+-60 Hz) and its syncs could be lost (+112 Hz: above the 1300 Hz threshold), so the picture started late from
  the syncs with the top missing. Now the VIS leader gives the tone offset (up to +-350 Hz), the start without VIS
  guesses it from the lowest tones, every frequency of the picture is read minus the offset and the offset follows a
  slow drift (LNB) from the sync pulses. Shown as *AFC +-N Hz* in the status line and in the gallery.
- **No pictures from the noise**: a start from the syncs needs a median S/N of 1 dB on the pulses, and is dropped
  after 20 lines if its syncs are weaker or its clock is more than 1500 ppm off (24/12: a false Robot 36 every 36 s,
  S/N -4 dB, clock +-5000 ppm, archived in the gallery).
- RX SSTV: **speaker volume** slider next to *Listen* (live SDR audio and audio files, at once).

## v0.26.0 — 24/12/2026

- **Satellites window** (Tools -> Satellites), as the Pd4Pdx EXP v0120-v0125: the 49 satellites with search / mode /
  band filters, AZ EL now and next AOS; position, Doppler, next passes and **transmitters** (SatNOGS DB, 164 rows,
  `host/sat_tx.conf`, refreshed with *Update elements and transmitters*). PyEphem SGP4 (`ephem` added).
- **MONITOR SDR**: double click on a transmitter = receiver (RTL, Pluto, SDRplay, HackRF, SIM) on the downlink with
  the Doppler, demodulator from the transmitter (FM / USB / LSB / CW), **FOLLOW SIGNAL** (strongest signal in
  +-6 kHz FM / +-3 kHz SSB-CW around the predicted frequency, lock at 6 dB, lost under 4 dB; can be off), click on
  the spectrum to retune. SHF downlinks through the LNB LO.
- **Antenna rotator**: Prosistel D (Wi-Fi board or USB, azimuth only) and Prosistel Combi-Track (AZ + EL, USB);
  GOTO / STOP and TRACKING of the chosen satellite (pre-positioned on the AOS azimuth 5 minutes before). Only read,
  GOTO and stop commands are ever sent.
- **SSTV AUTO TRACKING PROGRAM**: the next SSTV satellite in view is received in the SSTV window with the Doppler
  (and the rotator if wanted), pictures in the gallery; no SSTV for N minutes after the AOS -> next satellite.
- **QO-100 NB SDR receiver**: a click on the NB spectrum (or Tools -> QO-100 NB SDR receiver) listens there in
  USB / LSB / CW / FM through the LNB.
- **What is on the air**: CW TX shows the sent text (yellow), the character being keyed (red) with its Morse and a
  progress bar; SSTV TX shows the line, SSDV TX the packet being sent.
- **12 languages** (Settings -> Language, as PDX Beacon Studio): English, Italiano, Deutsch, Français, Español,
  Português, Nederlands, Polski, Čeština, Русский, 日本語, 中文. Italian is complete; the other ten translate menus,
  tabs, keys and labels (`host/i18n_langs.tsv`), longer messages stay in English. The first start follows the
  system language.
- README in 12 languages (`tools/make_readmes.py`) with screenshots in `docs/img` (test signals, no personal data).
- Fixes: an uplink frequency (2400.x) in the RX field with an LNB is taken as its downlink (was "Pluto frequency
  outside 70..6000 MHz: -7349.784"); CW TX: the RF frequency follows the band (a clamp saved 6000 MHz).

## v0.25.1 — 23/12/2026

- **Satellite list** (`host/satellites.py`), the same as the Pd4Pdx EXP v0119: 49 active satellites as of
  23/12/2026 (OscarWatch SSTV list incl. UMKA-1, AMSAT-SE news, SatNOGS satellites heard in the last 7 days),
  IO-117 and AO-123 removed as inactive, RS40S/RS38S kept as aliases. CelesTrak elements read as OMM (JSON) and
  turned into TLE with the Alpha-5 catalogue number: since July 2026 NORAD numbers go above 99999 (SO-131, JAMX01,
  BY70-4, ERMINAZ-2U/2V, SPRITE) and are no longer given as TLE. Base for the ROTOR suite.
- SSTV RX: presets for the SSTV satellites (SONATE-2, UMKA-1, VIZARD-METEO, MONITOR-3/4, QMR-KWT-2, LOBACHEVSKY,
  LUCA-1, UTMN-2, GALAPAGOS-UTE, JAMX01), direct reception in FM.

## v0.25.0 — 23/12/2026

- **HackRF One everywhere** (no HackRF on the development PC: all tested without the device and without RF).
  - **DATV TX board** like the Pluto: HACKRF tile in the TX group, `tx_dvbs.py --hackrf hackrf|file:PATH
    [--hackrf-gain dB] [--hackrf-amp]`, same encoders and RRC as the Pluto at 2.4 MS/s (25-2000 kS, 1-6000 MHz),
    int8 with 1.5x headroom (never clips; quantisation SNR 45 dB). Dry run: tx_dvbs -> IQ file -> HackRF int8 ->
    leandvb: QPSK 333 kS MER 24.6 dB, 8PSK 1000 kS 2/3, 0 TS errors. Level = Settings base + Level slider (TX VGA
    0..-47 dB), applied at PTT; RF amp option in the Settings. The HackRF has a carrier leak at the channel centre.
  - **SSTV / SSDV TX**: output *HackRF One SSB (uplink)* with its own level (TX VGA) and 1-6000 MHz.
  - **Receiver**: HACKRF tile in the RX group, DATV RX monitor (`rx_iq.HackrfSource` + helper process
    `hackrf_rx_pipe.py`, int8 at 2.0/2.4 MS/s, LNA/VGA/preamp in the Settings), SSTV/SSDV/HSmodem audio receiver,
    spectrum (PLAY) receiver *HackRF (10 MS/s)* = whole WB transponder at once (`rx_band.HackrfWide`).
  - Half duplex guard: no RX/spectrum on the HackRF while it transmits DATV, and no PTT while it receives.
  - Settings page *HackRF One* (RX gains, TX level, RF amp).

## v0.24.2 — 23/12/2026

- **SSTV window with its own LO**: RX row *Receiver · preset · Dial · LO · Mode*. The LO (LNB or converter in
  front of the receiver; 0 = direct) belongs to the SSTV/SSDV window and no longer comes from the LNB LO of the
  DATV RX, so the same window receives QO-100 through the LNB and 2 m / 70 cm / HF directly.
  Presets: *QO-100 NB · LNB* (LNB LO of the Settings, 10489.870 USB), *Direct*, *ISS · ARISS 145.800 FM*,
  *2 m 144.500 USB*, *70 cm 432.500 USB*, *20 m 14.230 USB*, *Custom* (shown by itself when the values change).
  A new LO while receiving reopens the receiver; LO above the frequency = clear message.
- SSTV TX (Pluto): uplink presets *QO-100 NB 2400.370 USB*, *2 m*, *70 cm*, *Custom*.

## v0.24.1 — 23/12/2026

- **Portable Windows package** `Pd4Pdx_Desktop-v0.24.1-win64.zip` (`tools/make_portable.py`): embedded Python
  3.14.3 with all the libraries, FFmpeg 9.1 shared (first in the PATH via `host/portable.py`), leandvb/LDPC,
  libiio, libhackrf, ssdv, HSmodem, picotool. Extract and start: no Python or FFmpeg to install. The full test
  suite passes from the package with a bare Windows PATH.
- **`Installa_driver.bat`** (`tools/install_drivers.ps1`): WinUSB for RTL-SDR (0BDA:2838/2832) and HackRF
  (1D50:6089) with wdi-simple (libwdi 1.5.1 built with the WinUSB co-installers of WDK 7.1), also for unplugged
  devices; ADALM-Pluto ADI drivers v0.9; VB-CABLE; SDRplay API download page. Asks before each driver.
- `install_windows.ps1` knows the portable package (only shortcuts + optional drivers).

## v0.24.0 — 23/12/2026

- **CW TX from an SDR**: the CW TX window has a *Transmitter* choice: LMX2595 (as before), **ADALM-Pluto**
  (70-6000 MHz), **HackRF One** (1-6000 MHz) or an IQ file (test, no RF). Carrier exactly on the dial (SDR LO
  100 kHz below), keying edges shaped with a 5 ms raised cosine (no key clicks: energy 1.5-20 kHz away more
  than 50 dB down), beacon repeat, ramp down at STOP; level per transmitter (Pluto attenuation, HackRF TX VGA
  + RF amp option); SDR band list 10 m .. 6 cm (`sdr_cw.py`).
- **HackRF One**: `hackrf.py` + helper process `hackrf_pipe.py` (libhackrf runs outside the GUI, int8 IQ on its
  stdin, clean error when the device is missing); libhackrf 2026.01.3 + libusb from MSYS2 in `sdr/hackrf`
  (outside git); HACKRF tile with its icon in the header (click = CW TX with the HackRF).
- **SDRplay for SSTV / SSDV / HSmodem on any band**: outside QO-100 (or with LNB LO 0) the RSP is opened alone,
  narrow (1.024 MS/s, IF 600 kHz) on the frequency, 0.001-2000 MHz; the QO-100 path (shared 10 MS/s stream)
  is unchanged.
- Tests: `test_sdr_cw.py` (+10), loopback SDR CW -> CW decoder: 12 and 20 WPM without errors.

Rollback: `git checkout v0.23.0`.

## v0.23.0 — 22/12/2026

- **HSmodem (DJ0ABR)** for pictures on QO-100 NB, as a separate program (GPL-3.0, not inside Pd4Pdx):
  `tools/get_hsmodem.py` downloads the Windows build into `sdr/hsmodem` (outside git, SHA256SUMS);
  menu Tools -> HSmodem: our SSB demodulator (RTL, Pluto, SDRplay; USB 100-3100 Hz, the whole 2.7 kHz
  channel) plays on an output device for oscardata (a virtual audio cable is needed), button to open
  oscardata. Receive only.
- `sdr_audio.Demod` / `SdrAudio`: SSB passband as a parameter (default 300-3000 Hz unchanged).
- **Mixer** in the LMX2595 window: "LMX = LO of the mixer" with IF and side (RF = IF + LO or LO - IF,
  inverted); RF and LO checked against the user's mixer (4-12 GHz) and the LMX range, image frequency
  shown, other IF/LO pairs proposed (`lmx2595.mixer_check`, `mixer_plans`).
- Tests: wide passband, mixer plans (+4).

Rollback: `git checkout v0.22.0`.

## v0.22.0 — 22/12/2026

- New source **IP CAM (RTSP)** in the TX panel: camera list, secondary stream, audio from the camera /
  another input / silence, TEST (picture, codec, resolution, fps, audio, clear errors).
- Cameras and passwords in a local file only (`ipcam.py`); `tx_dvbs.py --ipcam NAME` reads it, so the
  password is not on the transmitter command line; every log line with an rtsp:// URL is redacted.
- FFmpeg: RTSP over TCP, 5 s socket timeout, low-latency input; automatic reconnection (FFmpeg restarted
  every 2 s while the camera is unreachable, null packets meanwhile).
- `tx_media.encode_tail` shared by camera, file and IP CAM (output of the existing sources unchanged).
- Tests: `host/test_ipcam.py` (8).

Rollback: `git checkout v0.21.2` (the camera file in %LOCALAPPDATA% is not touched and is ignored by
older versions).
