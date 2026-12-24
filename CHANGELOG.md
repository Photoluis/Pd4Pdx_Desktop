# Changelog

Earlier versions: see the git tags (`git tag -n99`).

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
