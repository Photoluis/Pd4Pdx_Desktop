# Changelog

Earlier versions: see the git tags (`git tag -n99`).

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
