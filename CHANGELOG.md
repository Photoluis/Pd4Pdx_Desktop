# Changelog

Earlier versions: see the git tags (`git tag -n99`).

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
