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
MODES = ("USB", "LSB", "FM")
RECEIVERS = {"rtl": "RTL-SDR", "pluto": "ADALM-Pluto", "sdrplay": "SDRplay RSP", "hackrf": "HackRF One",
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

    def set_mode(self, mode):
        self.mode = mode

    def baseband(self, x):
        """The channel around the dial at ~48 kHz (the RF view of the window uses it too)."""
        y = self.mix1.run(np.asarray(x, np.complex64), self.offset_hz)
        return self.ch1.run(y) if self.ch1 is not None else y

    def audio(self, y):
        if len(y) == 0:
            return np.zeros(0, np.float32)
        self.rms_iq = float(np.sqrt(np.mean(np.abs(y) ** 2)))
        if self.mode == "FM":
            z = np.concatenate([[self.prev], y])
            self.prev = y[-1]
            d = np.angle(z[1:] * np.conj(z[:-1])) * self.mid / (2 * np.pi) / 5000.0      # 5 kHz -> 1.0
            a = self.fm2.run(d.astype(np.complex64)).real.astype(np.float32)
            self.mix3.run(np.zeros(len(a), np.complex64), 0)                              # keep timing equal
        else:
            src = np.conj(y) if self.mode == "LSB" else y
            b = self.ch2.run(self.mix2.run(src, self.center))
            a = self.mix3.run(b, -self.center).real.astype(np.float32)
        a = self.res.run(a)
        if len(a):                                        # slow AGC to ~0.3 rms (fast attack, 3 s recovery)
            r = float(np.sqrt(np.mean(a ** 2))) + 1e-9
            want = 0.3 / r
            k = len(a) / FS
            self.gain = min(self.gain, want) if want < self.gain else self.gain + (want - self.gain) * min(1, k / 3)
            self.gain = float(np.clip(self.gain, 1e-3, 1e6))
            a = np.clip(a * self.gain, -1, 1)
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


def open_receiver(kind, dial_mhz, store=None, lo_mhz=None):
    """(source, hardware centre MHz) for a receiver; raises ValueError / IOError with a readable message.
    lo_mhz: LO of the window (0 = direct); None = the LNB LO of the Settings."""
    def setting(k, d):
        return store.value(k, d) if store is not None else d
    lo = float(setting("lnb_lo", 9750.0)) if lo_mhz is None else float(lo_mhz)
    if lo > 0 and dial_mhz - lo <= 0:
        raise ValueError(f"{dial_mhz:.3f} MHz with LO {lo:g} MHz: the LO is above the frequency (direct reception: LO 0)")
    if kind == "sim":
        return SimIq(), dial_mhz - HW_OFFSET / 1e6
    centre = dial_mhz - HW_OFFSET / 1e6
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
        return pluto.PlutoRx(f_if * 1e6, 100e3, None if str(gain) == "auto" else float(gain),
                             str(setting("pluto_uri", pluto.DEFAULT_URI))), centre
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


class SdrAudio(threading.Thread):
    """Receiver + demodulator in a thread. take() -> new audio (FS), rf() -> recent channel IQ at `mid` rate."""
    BLOCK_S = 0.05

    def __init__(self, kind, dial_mhz, mode="USB", store=None, band=(300.0, 3000.0), lo_mhz=None, owner=""):
        super().__init__(daemon=True)
        self.kind, self.store = kind, store
        self.owner, self.mode, self.band = owner, mode, band
        self.view_half_hz = 15e3                      # half span shown by the window (RfScope 30 kHz)
        self.follow_half_hz = None                    # MONITOR SDR: window where the signal is followed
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
        self.demod = Demod(self.src.rate, mode, band)
        self.mid = self.demod.mid
        self.dial = dial_mhz
        self.set_dial(dial_mhz)
        self.lock = threading.Lock()
        self.chunks, self.rf_chunks = [], []
        self.taps = []                                # v0.33.0: other readers of the audio (CW decoder)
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
        self.demod.offset_hz = (dial_mhz - self.hw_centre) * 1e6
        return True

    def set_mode(self, mode):
        self.mode = mode
        self.demod.set_mode(mode)

    def wide_spectrum(self, x):
        """Spectrum of the whole hardware band (the flat 80 %), for the main window."""
        now = time.time()
        if now - self.wide_t < WIDE_EVERY_S or len(x) < WIDE_NFFT:
            return
        self.wide_t = now
        n = len(x) // WIDE_NFFT
        seg = np.asarray(x[:n * WIDE_NFFT]).reshape(n, WIDE_NFFT) * np.hanning(WIDE_NFFT).astype(np.float32)
        p = np.fft.fftshift((np.abs(np.fft.fft(seg, axis=1)) ** 2).mean(axis=0)) + 1e-12
        keep = int(WIDE_NFFT * 0.4)
        c = WIDE_NFFT // 2
        db = 10 * np.log10(p[c - keep:c + keep])
        self.wide = (self.hw_centre, self.src.rate * 0.8, db.astype(np.float32))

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
