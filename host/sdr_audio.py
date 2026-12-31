"""SSB / FM demodulator of Pd4Pdx Desktop: audio (at sstv.FS) from the SDRs, for the SSTV station and the other
narrow modes (CW, SSDV). Receivers: RTL-SDR and ADALM-Pluto at 1.2 MS/s tuned 150 kHz below the dial (no DC spike
in the channel), SDRplay as a channel of the shared 10 MS/s stream (sdrplay_hub, not changed), SIM = an SSTV test
picture in SSB with noise (no RF).

Chain: exact mix of the dial to 0 Hz -> channel at ~48 kHz (overlap-save) -> SSB: exact mix by -1650 Hz, low-pass
+-1350 Hz (300..3000 Hz of audio), /4, mix back, real part (LSB = the same on the conjugate); FM: discriminator,
low-pass 3 kHz, /4 -> fractional resampler to exactly sstv.FS -> slow AGC. Fine tuning inside the channel only moves
the software mix: no retune, no gap in the audio."""
import threading
import time

import numpy as np

import satellites

import sstv
from sdrplay_hub import FastChannel

FS = sstv.FS
HW_RATE = 1.2e6                         # RTL and Pluto (Pluto: 2.4 MS/s / 2)
HW_OFFSET = 150e3                       # hardware tuned this far below the dial
QO100_DL_MHZ = (10489.0, 10500.0)       # SDRplay: QO-100 through the shared wide stream, elsewhere opened alone
SDRPLAY_RANGE_MHZ = (0.001, 2000.0)
MID_RATE = 48e3
SSB_CENTER = 1650.0                     # centre of the 300..3000 Hz passband
MODES = ("USB", "LSB", "FM", "AM")
# v0.34.0 FONIA: filter widths per mode (Hz; SSB = audio passband from the low edge, AM = two-sided channel,
# FM = channel spacing: IF filter of 0.85 x it), AGC speeds (recovery time in s; OFF = gain kept)
FILTERS = {"USB": (1800, 2400, 2700, 3000), "LSB": (1800, 2400, 2700, 3000), "AM": (4000, 6000, 9000),
           "FM": (6250, 12500, 25000)}
DEFAULT_FILTER = {"USB": 2700, "LSB": 2700, "AM": 6000, "FM": 12500}
AGC_SPEEDS = {"FAST": 0.25, "MED": 1.0, "SLOW": 3.0, "OFF": None}
RECEIVERS = {"rtl": "RTL-SDR", "pluto": "ADALM-Pluto", "plutoplus": "PLUTO+", "sdrplay": "SDRplay RSP", "hackrf": "HackRF One",
             "sim": "SIM (SSTV test, no RF)"}

# Frequency presets of the windows that receive audio from an SDR (SSTV, SSDV, HSmodem):
# (key, label, LO MHz or "lnb" = the LNB LO of the Settings, dial MHz, mode). LO 0 = direct (no LNB / converter).
# None = keep what is in the window.
RX_PRESETS = (
    ("qo100", "QO-100 NB · LNB", "lnb", 10489.870, "USB"),
    ("direct", "Direct (no LNB)", 0.0, None, None),
    ("iss", "ISS · ARISS 145.800 FM", 0.0, 145.800, "FM"),
) + tuple(("sat:" + _n, f"{_n} · {_f:.3f} FM (SSTV)", 0.0, _f, "FM")       # v0.25.1: SSTV satellites
          for _n, _f in satellites.sstv_satellites() if _n != "ISS") + (
    ("2m", "2 m · 144.500 USB", 0.0, 144.500, "USB"),
    ("70cm", "70 cm · 432.500 USB", 0.0, 432.500, "USB"),
    ("20m", "20 m · 14.230 USB", 0.0, 14.230, "USB"),
    ("custom", "Custom", None, None, None),
)
# Uplink presets of the SDR transmitters (dial MHz, sideband)
TX_PRESETS = (
    ("qo100", "QO-100 NB uplink · 2400.370 USB", 2400.370, "USB"),
    ("2m", "2 m · 144.500 USB", 144.500, "USB"),
    ("70cm", "70 cm · 432.500 USB", 432.500, "USB"),
    ("2m_fm", "2 m FM · 145.500 FM", 145.500, "FM"),              # v0.57.0
    ("70cm_fm", "70 cm FM · 433.400 FM", 433.400, "FM"),
    ("custom", "Custom", None, None),
)


def preset_lo(lo, store=None):
    """LO of a preset in MHz ("lnb" = the LNB LO of the Settings)."""
    if lo == "lnb":
        return float(store.value("lnb_lo", 9750.0)) if store is not None else 9750.0
    return lo


def match_rx_preset(lo_mhz, dial_mhz, mode, store=None):
    """Key of the preset that the window values are, or "direct"/"custom"."""
    for key, _label, lo, dial, m in RX_PRESETS:
        if dial is not None and abs(preset_lo(lo, store) - lo_mhz) < 1e-6 and abs(dial - dial_mhz) < 1e-6 and m == mode:
            return key
    return "direct" if lo_mhz == 0 else "custom"


class Mixer:
    """exp(-j 2 pi f t) with the phase kept between blocks (exact frequency, no FFT-bin rounding)."""

    def __init__(self, rate):
        self.rate, self.phase = rate, 0.0

    def run(self, x, f_hz):
        n = len(x)
        ph = self.phase + 2 * np.pi * f_hz / self.rate * np.arange(n)
        self.phase = float((self.phase + 2 * np.pi * f_hz / self.rate * n) % (2 * np.pi))
        return (x * np.exp(-1j * ph)).astype(np.complex64)


class Resampler:
    """Streaming linear-interpolation resampler (band-limited audio, ratio close to 1)."""

    def __init__(self, rate_in, rate_out):
        self.step = rate_in / rate_out
        self.t = 1.0                            # position of the next output, in input samples from `last`
        self.last = np.zeros(1, np.float32)

    def run(self, x):
        if abs(self.step - 1) < 1e-9:
            return x
        y = np.concatenate([self.last, x])
        n = int(np.floor((len(y) - 1 - self.t) / self.step)) + 1
        if n <= 0:
            self.last = y[-1:]
            self.t -= len(x)
            return np.zeros(0, np.float32)
        pos = self.t + self.step * np.arange(n)
        out = np.interp(pos, np.arange(len(y)), y).astype(np.float32)
        self.t = pos[-1] + self.step - (len(y) - 1)
        self.last = y[-1:]
        return out


class Demod:
    """IQ at `rate` -> audio at FS. `offset_hz`: where the dial (suppressed carrier / FM centre) is in the IQ."""

    def __init__(self, rate, mode="USB", band=(300.0, 3000.0)):
        self.rate = float(rate)
        self.center = (band[0] + band[1]) / 2           # SSB passband (HSmodem: 100..3100 Hz)
        half = (band[1] - band[0]) / 2
        self.d1 = max(1, int(round(self.rate / MID_RATE)))
        n1 = self.d1 * 512
        self.mix1 = Mixer(self.rate)
        self.ch1 = FastChannel(self.rate, self.d1, 0.0, n=n1, taps=min(1025, n1 // 2 + 1), bw=0.8) \
            if self.d1 > 1 else None
        self.mid = self.rate / self.d1
        self.mix2 = Mixer(self.mid)
        self.ch2 = FastChannel(self.mid, 4, 0.0, n=4096, taps=1025, bw=2 * half / (self.mid / 4))
        self.fm2 = FastChannel(self.mid, 4, 0.0, n=4096, taps=1025, bw=2 * 3000 / (self.mid / 4))
        self.out_rate = self.mid / 4
        self.mix3 = Mixer(self.out_rate)
        self.res = Resampler(self.out_rate, FS)
        self.mode = mode
        self.prev = np.complex64(0)
        self.gain = 1.0
        self.offset_hz = 0.0
        self.rms_iq = 0.0
        # v0.34.0 FONIA
        self.low = float(band[0])
        self.ssb_width = float(band[1] - band[0])
        self.am_width = float(DEFAULT_FILTER["AM"])
        self.fm_spacing = 0.0                           # 0 = no IF filter (as before v0.34: SSTV, satellites)
        self.am_ch = self.fm_if = None
        self.dc = 0.0
        self.agc_s = AGC_SPEEDS["SLOW"]
        self.squelch_db = 0.0                           # 0 = open
        self.level_db = -150.0                          # channel power in the filter, dBFS
        self.noise_db = None                            # floor followed by the level (falls at once, rises 1 dB/s)
        self.snr_db = 0.0
        self.squelched = False
        self.sq_hang = 0.0
        self.ref_density = None                         # v0.56.3: noise per Hz beside the passband (linear)

    def set_mode(self, mode):
        self.mode = mode
        if mode == "AM" and self.am_ch is None:
            self.set_filter(self.am_width, "AM")

    def set_filter(self, hz, mode=None):
        """Filter width of a mode (FILTERS): SSB audio passband from the low edge, AM channel, FM channel spacing."""
        mode = mode or self.mode
        hz = float(hz)
        q = self.mid / 4
        if mode in ("USB", "LSB"):
            self.ssb_width = hz
            self.center = self.low + hz / 2
            self.ch2 = FastChannel(self.mid, 4, 0.0, n=4096, taps=1025, bw=min(0.95, hz / q))
        elif mode == "AM":
            self.am_width = hz
            self.am_ch = FastChannel(self.mid, 4, 0.0, n=4096, taps=1025, bw=min(0.95, hz / q))
        elif mode == "FM":
            self.fm_spacing = hz
            self.fm_if = FastChannel(self.mid, 1, 0.0, n=4096, taps=513, bw=min(0.95, 0.85 * hz / self.mid)) \
                if hz else None
        self.noise_db = None

    def filter_hz(self, mode=None):
        mode = mode or self.mode
        return {"USB": self.ssb_width, "LSB": self.ssb_width, "AM": self.am_width}.get(mode, self.fm_spacing)

    def set_agc(self, name):
        self.agc_s = AGC_SPEEDS.get(str(name).upper(), AGC_SPEEDS["SLOW"])

    def set_squelch(self, db):
        self.squelch_db = max(0.0, float(db))

    def passband(self):
        """(low, high) Hz of the demodulated channel around the dial, and its width (for the noise in it)."""
        if self.mode in ("USB", "LSB"):
            lo, hi = self.low, self.low + self.ssb_width
            return ((-hi, -lo) if self.mode == "LSB" else (lo, hi)), self.ssb_width
        if self.mode == "AM":
            return (-self.am_width / 2, self.am_width / 2), self.am_width
        if self.fm_spacing:
            w = 0.85 * self.fm_spacing
            return (-w / 2, w / 2), w
        return None, 0.8 * self.mid

    REF_SEG = 512

    def noise_ref(self, y, seconds):
        """v0.56.3 (the user, 29/12: the S-meter of the QO-100 BPSK beacon fell to S0 after a few seconds): the floor
        was followed on the channel level itself (falls at once, rises 1 dB/s), so a CONTINUOUS signal (beacon, carrier,
        long over) became 'the noise' in ~10-20 s. Now the floor is the noise density measured BESIDE the passband in
        the ~48 kHz baseband (Welch, 25th percentile of the bins: other stations nearby are ignored), times the width
        of the channel filter."""
        n = self.REF_SEG
        if len(y) < n:
            return
        (pb, _w) = self.passband()
        k = len(y) // n
        seg = np.asarray(y[:k * n], np.complex64).reshape(k, n)
        w = np.hanning(n).astype(np.float32)
        P = (np.abs(np.fft.fft(seg * w, axis=1)) ** 2).mean(axis=0) / float(np.sum(w * w))
        f = np.fft.fftfreq(n, 1.0 / self.mid)
        use = np.abs(f) < 0.38 * self.mid
        if pb is not None:
            use &= (f < pb[0] - 500) | (f > pb[1] + 500)
        else:
            use &= np.abs(f) > 0.25 * self.mid
        if use.sum() < 8:
            return
        dens = float(np.percentile(P[use], 25)) / 0.78 / self.mid     # 25th percentile of a k-average -> mean
        if dens <= 0:
            return
        a = min(1.0, seconds / 2.0)
        self.ref_density = dens if self.ref_density is None else self.ref_density + (dens - self.ref_density) * a

    def measure(self, z, seconds):
        """Level of the filtered channel and its floor (S-meter, squelch)."""
        if len(z) == 0:
            return
        lev = 10 * np.log10(float(np.mean(np.abs(z) ** 2)) + 1e-20)
        self.level_db = lev
        if self.ref_density is not None:
            self.noise_db = 10 * np.log10(self.ref_density * self.passband()[1] + 1e-20)
        elif self.noise_db is None or lev < self.noise_db:
            self.noise_db = lev
        else:
            self.noise_db = min(lev, self.noise_db + 1.0 * seconds)
        self.snr_db = max(0.0, lev - self.noise_db)
        if self.squelch_db <= 0:
            self.squelched = False
            return
        if self.snr_db >= self.squelch_db:
            self.squelched, self.sq_hang = False, 0.3
        elif self.snr_db < self.squelch_db - 2:          # 2 dB hysteresis + 0.3 s hang
            self.sq_hang -= seconds
            if self.sq_hang <= 0:
                self.squelched = True

    def baseband(self, x):
        """The channel around the dial at ~48 kHz (the RF view of the window uses it too)."""
        y = self.mix1.run(np.asarray(x, np.complex64), self.offset_hz)
        return self.ch1.run(y) if self.ch1 is not None else y

    def audio(self, y):
        if len(y) == 0:
            return np.zeros(0, np.float32)
        self.rms_iq = float(np.sqrt(np.mean(np.abs(y) ** 2)))
        seconds = len(y) / self.mid
        self.noise_ref(y, seconds)
        if self.mode == "FM":
            if self.fm_if is not None:                    # v0.34.0: IF filter of the channel spacing
                y = self.fm_if.run(y)
                if len(y) == 0:
                    return np.zeros(0, np.float32)
            self.measure(y, seconds)
            z = np.concatenate([[self.prev], y])
            self.prev = y[-1]
            d = np.angle(z[1:] * np.conj(z[:-1])) * self.mid / (2 * np.pi) / 5000.0      # 5 kHz -> 1.0
            a = self.fm2.run(d.astype(np.complex64)).real.astype(np.float32)
            self.mix3.run(np.zeros(len(a), np.complex64), 0)                              # keep timing equal
        elif self.mode == "AM":                           # v0.34.0: envelope of the channel, DC (carrier) removed
            if self.am_ch is None:
                self.set_filter(self.am_width, "AM")
            b = self.am_ch.run(y)
            self.measure(b, seconds)
            env = np.abs(b).astype(np.float32)
            if len(env):
                m = float(env.mean())
                self.dc = m if self.dc == 0.0 else self.dc + (m - self.dc) * 0.2
                a = env - np.float32(self.dc)
            else:
                a = env
            self.mix3.run(np.zeros(len(a), np.complex64), 0)
        else:
            src = np.conj(y) if self.mode == "LSB" else y
            b = self.ch2.run(self.mix2.run(src, self.center))
            self.measure(b, seconds)
            a = self.mix3.run(b, -self.center).real.astype(np.float32)
        a = self.res.run(a)
        if len(a):                                        # AGC to ~0.3 rms (fast attack, recovery of agc_s)
            r = float(np.sqrt(np.mean(a ** 2))) + 1e-9
            want = 0.3 / r
            k = len(a) / FS
            if self.agc_s is not None:
                self.gain = min(self.gain, want) if want < self.gain else \
                    self.gain + (want - self.gain) * min(1, k / self.agc_s)
            self.gain = float(np.clip(self.gain, 1e-3, 1e6))
            a = np.clip(a * self.gain, -1, 1)
            if self.squelched:                            # v0.34.0: squelch closed = silence
                a = np.zeros(len(a), np.float32)
        return a


class SimIq:
    """SSB (USB) SSTV test picture at `offset_hz` in complex noise, real time, looping; for tests without RF."""

    def __init__(self, rate=HW_RATE, offset_hz=HW_OFFSET, mode_name="Robot 36", snr_db=12.0, seed=5):
        self.rate = rate
        m = sstv.BY_NAME[mode_name]
        w, h = m.width, m.height
        yy, xx = np.mgrid[0:h, 0:w]
        img = np.stack([(xx * 255 // w), (yy * 255 // h), ((xx + yy) * 255 // (w + h))], -1).astype(np.uint8)
        a = np.concatenate([np.zeros(FS * 2, np.float32), sstv.encode(img, m), np.zeros(FS * 3, np.float32)])
        an = np.fft.ifft(np.fft.fft(a) * np.where(np.fft.fftfreq(len(a)) > 0, 2.0, 0.0)).astype(np.complex64)
        up = int(round(rate / FS))                         # analytic audio = USB at 0 Hz; up to rate by repetition
        self.base = np.repeat(an, up)                      # (images far out of the channel are cut by the filters)
        self.f = offset_hz
        self.t0 = time.time()
        self.pos = 0
        self.noise = 10 ** (-snr_db / 20) * 0.7 * np.sqrt(rate / 3000) / np.sqrt(2)
        self.rng = np.random.default_rng(seed)
        self.phase = 0.0

    def read(self, n):
        due = self.t0 + (self.pos + n) / self.rate - time.time()
        if due > 0:
            time.sleep(due)
        idx = (self.pos + np.arange(n)) % len(self.base)
        ph = self.phase + 2 * np.pi * self.f / self.rate * np.arange(n)
        self.phase = (self.phase + 2 * np.pi * self.f / self.rate * n) % (2 * np.pi)
        self.pos += n
        x = self.base[idx] * np.exp(1j * ph)
        x += self.noise * (self.rng.standard_normal(n) + 1j * self.rng.standard_normal(n))
        return x.astype(np.complex64)

    def close(self):
        pass


# v0.55.0: wide Pluto RX (4.8 MS/s, ~3.84 MHz) in the narrow modes. The main window says when it must not be used
# (DATV with the Pluto as TX board: tx_dvbs.py runs in another process at 2.4 MS/s and cannot follow the clock)
PLUTO_WIDE_OK = lambda: True


def open_receiver(kind, dial_mhz, store=None, lo_mhz=None):
    """(source, hardware centre MHz) for a receiver; raises ValueError / IOError with a readable message.
    lo_mhz: LO of the window (0 = direct); None = the LNB LO of the Settings."""
    def setting(k, d):
        return store.value(k, d) if store is not None else d
    import converters
    lo = float(setting("lnb_lo", 9750.0)) if lo_mhz is None else float(lo_mhz)
    lo = converters.rx_lo(dial_mhz, lo)                    # v0.76.0: a transverter / downconverter of the station
    if lo > 0 and dial_mhz - lo <= 0:
        raise ValueError(f"{dial_mhz:.3f} MHz with LO {lo:g} MHz: the LO is above the frequency (direct reception: LO 0)")
    if kind == "sim":
        return SimIq(), dial_mhz - HW_OFFSET / 1e6
    centre = dial_mhz - HW_OFFSET / 1e6
    if lo <= 0 and centre < 0.05:              # v0.60.0: VLF / LF / MF: the hardware above the dial (never < 0)
        centre = dial_mhz + HW_OFFSET / 1e6
    f_if = centre - lo if lo > 0 else centre
    if kind == "rtl":
        import rx_iq
        if not rx_iq.RTL_RANGE_MHZ[0] <= f_if <= rx_iq.RTL_RANGE_MHZ[1]:
            raise ValueError(f"RTL: {f_if:.3f} MHz outside 24..1766 MHz (LO {lo:g})")
        gain = setting("rtl_gain", "30")
        return rx_iq.RtlSource(f_if * 1e6, HW_RATE, None if str(gain) == "auto" else float(gain),
                               int(float(setting("rtl_ppm", 0)))), centre
    if kind == "pluto":
        import pluto
        if not pluto.RANGE_MHZ[0] <= f_if <= pluto.RANGE_MHZ[1]:
            raise ValueError(f"Pluto: {f_if:.3f} MHz outside 70..6000 MHz (LO {lo:g})")
        gain = setting("pluto_rx_gain", "auto")
        wide = str(setting("pluto_wide", "true")).lower() == "true" and PLUTO_WIDE_OK()
        return pluto.PlutoRx(f_if * 1e6, 100e3, None if str(gain) == "auto" else float(gain),
                             str(setting("pluto_uri", pluto.DEFAULT_URI)), wide=wide), centre
    if kind == "plutoplus":                      # v0.64.0: its own board, never tied to the ADALM-Pluto TX clock
        import pluto_plus
        if not 70.0 <= f_if <= 6000.0:
            raise ValueError(f"PLUTO+: {f_if:.3f} MHz outside 70..6000 MHz (LO {lo:g})")
        return pluto_plus.open_rx(store, f_if * 1e6, 100e3, wide=True), centre
    if kind == "hackrf":
        import rx_iq
        if not rx_iq.HACKRF_RANGE_MHZ[0] <= f_if <= rx_iq.HACKRF_RANGE_MHZ[1]:
            raise ValueError(f"HackRF: {f_if:.3f} MHz outside 1..6000 MHz (LO {lo:g})")
        return rx_iq.HackrfSource(f_if * 1e6, 2.0e6, int(float(setting("hackrf_lna", 24))),
                                  int(float(setting("hackrf_vga", 20))),
                                  str(setting("hackrf_rx_amp", "false")).lower() == "true"), centre
    if kind == "sdrplay" and not (lo > 0 and QO100_DL_MHZ[0] <= dial_mhz <= QO100_DL_MHZ[1]):
        # v0.24.0: any other band = the RSP opened alone and narrow (1.024 MS/s, IF 600 kHz) on this frequency;
        # the QO-100 path below (shared 10 MS/s stream with the DATV RX and the spectrum) is unchanged
        import sdrplay
        if not SDRPLAY_RANGE_MHZ[0] <= f_if <= SDRPLAY_RANGE_MHZ[1]:
            raise ValueError(f"SDRplay: {f_if:.3f} MHz outside 0.001..2000 MHz (LO {lo:g})")
        gain = setting("sdrplay_gain", "auto")
        try:
            src = sdrplay.SdrplaySource(f_if * 1e6, 100e3, None if str(gain) == "auto" else float(gain),
                                        int(setting("sdrplay_lna", 4)), str(setting("sdrplay_ant", "A")))
        except IOError as e:
            raise IOError(f"{e} — SDRplay busy? (DATV RX or spectrum on the SDRplay: stop them first)")
        return src, centre
    if kind == "sdrplay":
        import sdrplay_hub as hub_mod
        gain = setting("sdrplay_gain", "auto")
        hub = hub_mod.WideHub.acquire(lo, None if str(gain) == "auto" else float(gain),
                                      int(setting("sdrplay_lna", 4)), str(setting("sdrplay_ant", "A")))
        try:
            if abs(dial_mhz - hub.center) > hub_mod.HALF_FLAT_MHZ:       # NB: the stream centred on 10492
                if not hub.retune(dial_mhz + 2.5 if dial_mhz < 10491 else hub_mod.CENTER_DL):
                    raise ValueError("SDRplay: the stream is used by the RX on another part of the band")
            ch = hub_mod.HubChannel(hub, dial_mhz, 100e3)                  # registered like hub.channel()
            with hub_mod.WideHub._glock:
                hub.refs += 1
            with hub.lock:
                hub.channels.append(ch)
        finally:
            hub.release()
        return ch, hub.center + ch.fc.offset_hz / 1e6
    raise ValueError(f"unknown receiver {kind}")


# v0.26.2: receivers open now, for the main window (one tuner: its spectrum must stop sweeping the same device,
# otherwise the sweep retunes it under the SDR = spectrum and audio in pieces) and for its tuning markers.
OPEN_HOOKS = []                         # callables(kind) run before a receiver is opened (GUI thread)
_ACTIVE = []
_ACTIVE_LOCK = threading.Lock()
WIDE_NFFT = 8192
WIDE_EVERY_S = 0.25


def active():
    """SdrAudio receivers running now."""
    with _ACTIVE_LOCK:
        return [a for a in _ACTIVE if a.running]


def holds(kind):
    """An SDR receiver (Satellites, SSTV, HSmodem) uses this device now."""
    return any(a.kind == kind for a in active())


class Front:
    """v0.64.0: first stage for the very wide receivers (PLUTO+ 10 MS/s): FastChannel /8 around the dial, so the
    demodulator works at 1.25 MS/s (mixing and filtering every sample at 10 MS/s took most of a core)."""
    ABOVE = 6e6
    ROOM_HZ = 300e3                                       # the dial moves this far before the stage moves

    def __init__(self, rate):
        self.rate, self.d = float(rate), 8
        self.ch = None
        self.out_rate = self.rate / self.d
        self.off = 0.0

    def tune(self, offset_hz):
        """Offset of the dial in the output of this stage (moves the stage only when needed)."""
        if self.ch is None or abs(offset_hz - self.off) > self.ROOM_HZ:
            self.ch = FastChannel(self.rate, self.d, offset_hz, n=65536, taps=513)
            self.off = self.ch.offset_hz
        return offset_hz - self.off

    def run(self, x):
        return self.ch.run(x)


class SdrAudio(threading.Thread):
    """Receiver + demodulator in a thread. take() -> new audio (FS), rf() -> recent channel IQ at `mid` rate."""
    BLOCK_S = 0.05

    def __init__(self, kind, dial_mhz, mode="USB", store=None, band=(300.0, 3000.0), lo_mhz=None, owner=""):
        super().__init__(daemon=True)
        self.kind, self.store = kind, store
        self.owner, self.mode, self.band = owner, mode, band
        self.view_half_hz = 15e3                      # half span shown by the window (RfScope 30 kHz)
        self.follow_half_hz = None                    # RX DSP MONITOR: window where the signal is followed
        self.wides = ()
        self.wide, self.wide_t = None, 0.0            # (hw centre MHz, span Hz, dB) of the whole hardware band
        for hook in list(OPEN_HOOKS):
            try:
                hook(kind, owner)                     # v0.29.0: the owner too (a module takes the main RX over)
            except TypeError:
                try:
                    hook(kind)
                except Exception:
                    pass
            except Exception:
                pass
        self.src, self.hw_centre = open_receiver(kind, dial_mhz, store, lo_mhz)
        self.lo_mhz = (float(store.value("lnb_lo", 9750.0)) if store is not None else 9750.0) if lo_mhz is None \
            else float(lo_mhz)                        # v0.28.3: the LO really used (the NB alignment needs it)
        import converters
        self.lo_mhz = converters.rx_lo(dial_mhz, self.lo_mhz)
        self.front = Front(self.src.rate) if self.src.rate > Front.ABOVE else None      # v0.64.0
        self.front_lock = threading.Lock()
        self.demod = Demod(self.front.out_rate if self.front else self.src.rate, mode, band)
        self.mid = self.demod.mid
        self.dial = dial_mhz
        self.set_dial(dial_mhz)
        self.lock = threading.Lock()
        self.dlock = threading.Lock()                 # v0.34.0: demodulator settings vs the thread
        self.chunks, self.rf_chunks = [], []
        self.taps = []                                # v0.33.0: other readers of the audio (CW decoder)
        self.iq_taps = []                             # v0.37.0: readers of the channel IQ at self.mid (telemetry)
        self.error = ""
        self.running = True
        with _ACTIVE_LOCK:
            _ACTIVE.append(self)
        self.start()

    def window_mhz(self):
        """Dial range reachable without retuning (the hardware channel minus the channel width)."""
        half = self.src.rate / 2 * 0.8 / 1e6 - MID_RATE / 2e6
        return self.hw_centre - half, self.hw_centre + half

    def set_dial(self, dial_mhz):
        """Fine tuning: True if done by the software mix; False = outside the hardware window (reopen)."""
        lo, hi = self.window_mhz()
        if not lo <= dial_mhz <= hi:
            return False
        self.dial = dial_mhz
        off = (dial_mhz - self.hw_centre) * 1e6
        if self.front is not None:
            with self.front_lock:
                self.demod.offset_hz = self.front.tune(off)
        else:
            self.demod.offset_hz = off
        return True

    def set_mode(self, mode):
        self.mode = mode
        self.demod.set_mode(mode)

    # v0.34.0 FONIA: filter, AGC, squelch (applied by the thread at the next block)
    def set_filter(self, hz, mode=None):
        with self.dlock:
            self.demod.set_filter(hz, mode)

    def set_agc(self, name):
        self.demod.set_agc(name)

    def set_squelch(self, db):
        self.demod.set_squelch(db)

    def meter(self):
        """(level dBFS, S/N over the floor dB, squelch closed)"""
        d = self.demod
        return d.level_db, d.snr_db, d.squelched

    def wide_spectrum(self, x):
        """Spectrum of the whole hardware band (the flat 80 %), for the main window."""
        now = time.time()
        # v0.55.0: the FFT grows with the rate (4.8 MS/s wide Pluto: 32768): the bins stay ~146 Hz for the NB view
        nfft = WIDE_NFFT * max(1, int(round(self.src.rate / HW_RATE)))
        # v0.66.0: wide_t = time of the NEXT one, on a fixed beat: counting from the last one, the 50 ms blocks made
        # 3.5 spectra per second instead of 4
        # v0.67.0: the block nearest to the beat (evenly spaced: two close together and the GUI saw only one)
        if now < self.wide_t - self.BLOCK_S / 2 or len(x) < nfft:
            return
        self.wide_t = max(self.wide_t, now - WIDE_EVERY_S) + WIDE_EVERY_S
        n = len(x) // nfft
        seg = np.asarray(x[:n * nfft]).reshape(n, nfft) * np.hanning(nfft).astype(np.float32)
        p = np.fft.fftshift((np.abs(np.fft.fft(seg, axis=1)) ** 2).mean(axis=0)) + 1e-12
        keep = int(nfft * 0.4)
        c = nfft // 2
        db = 10 * np.log10(p[c - keep:c + keep])
        self.wide = (self.hw_centre, self.src.rate * 0.8, db.astype(np.float32))
        self.wides = (self.wides + (self.wide,))[-4:]

    def wides_after(self, last):
        """v0.67.0: the spectra newer than `last` (at most 4): none is lost when the GUI is a little late."""
        w = self.wides
        for i in range(len(w) - 1, -1, -1):
            if w[i] is last:
                return w[i + 1:]
        return w[-1:]                                      # another receiver or a long pause: only the newest

    def run(self):
        n = int(self.src.rate * self.BLOCK_S)
        while self.running:
            try:
                x = self.src.read(n)
            except Exception as e:
                if self.running:
                    self.error = f"{type(e).__name__}: {e}"
                break
            if self.kind != "sdrplay":                 # (SDRplay: the main spectrum is the shared stream itself)
                self.wide_spectrum(x)
            if self.front is not None:
                with self.front_lock:
                    x = self.front.run(x)
                if not len(x):
                    continue
            with self.dlock:
                y = self.demod.baseband(x)
                a = self.demod.audio(y)
            with self.lock:
                self.chunks.append(a)
                self.rf_chunks.append(y)
                if len(self.chunks) > 200:                    # GUI not polling: keep 10 s
                    self.chunks = self.chunks[-200:]
                if len(self.rf_chunks) > 8:
                    self.rf_chunks = self.rf_chunks[-8:]
                for t in self.taps:
                    t.append(a)
                    if len(t) > 200:
                        del t[:-200]
                for t in self.iq_taps:
                    t.append(y)
                    if len(t) > 200:
                        del t[:-200]
        self.running = False

    def add_tap(self):
        """v0.33.0: a second reader of the audio (the CW decoder): a list filled by the thread, read with
        take_tap(). The player of the monitor keeps take()."""
        t = []
        with self.lock:
            self.taps.append(t)
        return t

    def take_tap(self, t):
        with self.lock:
            c = t[:]
            del t[:]
        return np.concatenate(c) if c else np.zeros(0, np.float32)

    def add_iq_tap(self):
        """v0.37.0: a reader of the channel IQ (complex, at self.mid, centred on the dial), like add_tap."""
        t = []
        with self.lock:
            self.iq_taps.append(t)
        return t

    def take_iq_tap(self, t):
        with self.lock:
            c = t[:]
            del t[:]
        return np.concatenate(c).astype(np.complex64) if c else np.zeros(0, np.complex64)

    def remove_iq_tap(self, t):
        with self.lock:
            if t in self.iq_taps:
                self.iq_taps.remove(t)

    def remove_tap(self, t):
        with self.lock:
            if t in self.taps:
                self.taps.remove(t)

    def take(self):
        with self.lock:
            c, self.chunks = self.chunks, []
        return np.concatenate(c) if c else np.zeros(0, np.float32)

    def rf(self):
        with self.lock:
            c, self.rf_chunks = self.rf_chunks, []
        return np.concatenate(c) if c else np.zeros(0, np.complex64)

    def close(self):
        self.running = False
        with _ACTIVE_LOCK:
            if self in _ACTIVE:
                _ACTIVE.remove(self)
        try:
            self.src.close()
        except Exception:
            pass
        self.join(timeout=3)
