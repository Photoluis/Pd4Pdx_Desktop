"""ADALM-Pluto for Pd4Pdx Desktop: RX source (IQ for leandvb and the spectrum) and DVB-S2 / DVB-S transmitter.

libiio 0.26 (Windows: the DLLs in sdr/libiio, release v0.26 Windows.zip, VS-2022 x64) with its Python binding pylibiio
0.25 (pylibiio 1.0 does not load on Windows with Python 3.14). Only the IIO attributes of the AD9361 are used.

TX safety: the transmitter is used only by tx_dvbs.py, started by the user. At the end the TX LO is powered down
and the attenuation set to the maximum (-89.75 dB) as on the Pd4Pdx. `--pluto file:PATH` writes the IQ to a file
instead (dry tests, no RF).
"""
import math
import os
import sys
import threading
import time

import numpy as np

import freq_cal
import tx_limit

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(os.path.dirname(HERE), "sdr", "libiio")
FACTORY_URI = "ip:192.168.2.1"      # Analog Devices default (config.txt: ipaddr = 192.168.2.1)


def local_default_uri():
    """A station's own Pluto address, kept outside the program: env PD4PDX_PLUTO_URI, or the first line of
    %LOCALAPPDATA%\\Pd4Pdx_Desktop\\pluto_default.txt (~/.config/pd4pdx_desktop on Linux). "192.168.x.y" means ip:."""
    uri = os.environ.get("PD4PDX_PLUTO_URI", "").strip()
    if not uri:
        base = os.environ.get("LOCALAPPDATA")
        path = (os.path.join(base, "Pd4Pdx_Desktop", "pluto_default.txt") if base
                else os.path.join(os.path.expanduser("~"), ".config", "pd4pdx_desktop", "pluto_default.txt"))
        try:
            with open(path, encoding="utf-8") as f:
                uri = (f.readline() or "").strip()
        except OSError:
            uri = ""
    if uri and ":" not in uri:
        uri = "ip:" + uri
    return uri or None


DEFAULT_URI = local_default_uri() or FACTORY_URI
RANGE_MHZ = (70.0, 6000.0)          # AD9363 with the extended range (Pluto firmware ad9364 mode); stock: 325..3800
MIN_RATE = 2.1e6                     # without the FIR decimation the AD9361 does not go below 2.083 MS/s
_iio = None


def load_iio():
    """The pylibiio module, with the bundled DLLs on Windows."""
    global _iio
    if _iio is None:
        if os.name == "nt" and os.path.isdir(LIB_DIR):
            os.environ["PATH"] = LIB_DIR + os.pathsep + os.environ.get("PATH", "")
            try:
                os.add_dll_directory(LIB_DIR)
            except (AttributeError, OSError):
                pass
        import iio
        _iio = iio
    return _iio


def available():
    try:
        load_iio()
        return True
    except Exception:
        return False


def find(uri=DEFAULT_URI, timeout_ms=1500):
    """(model, serial, firmware) of the Pluto at uri, or None."""
    try:
        iio = load_iio()
        ctx = iio.Context(uri)
        ctx.set_timeout(timeout_ms)
        a = ctx.attrs
        return a.get("hw_model", "Pluto"), a.get("hw_serial", ""), a.get("fw_version", "")
    except Exception:
        return None


def rx_rate(sr):
    """Pluto sample rate and software decimation for a symbol rate: the same rates leandvb gets from the RTL."""
    return (2.4e6, 1) if sr > 400e3 else (2.4e6, 2)


def tx_sps(sr):
    """Samples per symbol so that the TX rate is the first above 2.1 MS/s (1500 kS -> 2, 1000 -> 3, 333 -> 7 ...)."""
    return max(2, int(math.ceil(MIN_RATE / sr)))


SHARED_RATE = 2.4e6                  # = rx_rate(): the AD9361 has ONE baseband clock for RX and TX
# v0.55.0 (the user, 29/12: "spectrum about 4 MHz wide with the Pluto at 5 MS/s"): the receivers of the narrow modes
# (RX DSP MONITOR, SSTV, HSmodem, satellites) take 4.8 MS/s = 2 x SHARED_RATE: ~3.84 MHz of flat spectrum, USB load
# measured 10/12 at 100 % up to 5 MS/s. A narrow TX of this program (SSB/FM/CW/SSTV/APRS, made at 2.4 MS/s) is then
# interpolated x2 by PlutoTx, so the one baseband clock never changes under the running RX.
WIDE_RATE = 2 * SHARED_RATE
_WIDE_RX = set()                     # wide PlutoRx open in this program (id)


def wide_rx_open():
    return bool(_WIDE_RX)


def tx_busy_narrow(phy):
    """True when the TX of this AD9361 is on (LO powered up) at a clock other than WIDE_RATE: a wide RX would
    change the clock under it (a DATV TX of tx_dvbs.py, another program)."""
    try:
        tx = phy.find_channel("voltage0", True)
        lo = phy.find_channel("altvoltage1", True)
        if int(lo.attrs["powerdown"].value) != 0:
            return False
        return abs(float(tx.attrs["sampling_frequency"].value) - WIDE_RATE) > 0.005 * WIDE_RATE
    except Exception:
        return False


def tx_rate(sr):
    """DAC rate of the TX. Up to 1500 kS (>= 1.6 samples per symbol) the same 2.4 MS/s as the RX: a TX that set
    another rate would change it under a running Pluto RX too (A71A lost at TX start, 08/12). Above, sr x tx_sps."""
    return int(SHARED_RATE) if sr * 1.6 <= SHARED_RATE + 1 else sr * tx_sps(sr)


def _phy_attr(ch, name, value):
    ch.attrs[name].value = str(value)


def note_range(kind, lo):
    """v0.74.0: the tuning range the board itself declares, for the band lamps: '[325000000 1 3800000000]' = stock."""
    try:
        v = lo.attrs["frequency_available"].value.strip("[] ").split()
        a, b = float(v[0]) / 1e6, float(v[-1]) / 1e6
    except (KeyError, OSError, ValueError, IndexError, AttributeError):
        return
    if 0 < a < b:
        import band_views
        band_views.MEASURED[kind] = (a, b)


def _full_rate(dev, output, rate):
    """The Pluto FPGA has a x8 decimator (RX) / interpolator (TX) after the AD9361: when another program left it on,
    the stream is 1/8 of the rate (seen: 2.4 MS/s set, 0.3 MS/s delivered). Set it to the full rate."""
    try:
        ch = dev.find_channel("voltage0", output)
        if "sampling_frequency" in ch.attrs:
            ch.attrs["sampling_frequency"].value = str(int(rate))
    except Exception:
        pass


# v0.56.2 (the user, 29/12: every ~11 s a short gap in the spectrum and the audio, SSTV no longer decoded, clock
# "-4238 ppm"): on the network link (ip:) the Pluto gives at most ~22 MB/s = 5.5 MS/s (measured 10/12) and the
# 4.8 MS/s of the wide spectrum (19.2 MB/s) left no margin: blocks were lost now and then. The wide spectrum is
# kept only on the USB link (usb:, ~6.75 MS/s); on ip: the receivers stay at 2.4 MS/s as before v0.55.0.
KERNEL_BUFFERS = 8


def wide_link(uri):
    return str(uri or "").lower().startswith(("usb:", "local:"))


class PlutoRx:
    """IQ source: `read(n)` -> complex64, `rate`, `close()`. A thread refills the IIO buffer without pause."""
    ppm = 0.0                                             # v0.65.0: crystal error (freq_cal.py)
    wide_rate, WIDE_BLOCK = WIDE_RATE, 131072             # (PLUTO+, pluto_plus.PlusRx: 10 MS/s, longer blocks)

    def _prepare(self, phy):
        """Before anything is set (PLUTO+: TX oscillator off)."""

    def _wide_ok(self, uri, phy):
        return wide_link(uri) and not tx_busy_narrow(phy)

    def _wide_mark(self):
        _WIDE_RX.add(id(self))

    def __init__(self, freq_hz, sr, gain_db=None, uri=DEFAULT_URI, wide=False):
        iio = load_iio()
        self.ctx = iio.Context(uri)
        phy = self.ctx.find_device("ad9361-phy")
        self.adc = self.ctx.find_device("cf-ad9361-lpc")
        if phy is None or self.adc is None:
            raise IOError("ADALM-Pluto: AD9361 not found at " + uri)
        self._prepare(phy)
        hw_rate, self.decim = rx_rate(sr)
        # v0.55.0: wide = 4.8 MS/s without decimation (the narrow modes), unless a TX is on air at another clock
        self.wide = bool(wide) and self._wide_ok(uri, phy)
        if self.wide:
            hw_rate, self.decim = self.wide_rate, 1
        rx = phy.find_channel("voltage0", False)
        _phy_attr(rx, "sampling_frequency", int(hw_rate))
        # analog filter as wide as the band delivered (after the software decimation): flat where it is shown
        _phy_attr(rx, "rf_bandwidth", int(min(hw_rate, max(sr * 1.5, hw_rate / self.decim))))
        if gain_db is None:
            _phy_attr(rx, "gain_control_mode", "slow_attack")
        else:
            _phy_attr(rx, "gain_control_mode", "manual")
            _phy_attr(rx, "hardwaregain", f"{float(gain_db):.0f}")
        self.lo = phy.find_channel("altvoltage0", True)
        note_range("plutoplus" if getattr(self, "NAME", "") == "PLUTO+" else "pluto", self.lo)
        self.ppm = freq_cal.ctx_ppm(self.ctx)
        _phy_attr(self.lo, "frequency", int(round(freq_cal.hw(freq_hz, self.ppm))))           # RX LO
        self.rx_ch, self.freq_hz, self.hw_rate = rx, int(freq_hz), int(hw_rate)
        self.foreign, self.foreign_t = "", 0.0          # v0.47.2: RX LO or clock changed by another program
        self.rate = hw_rate / self.decim
        self.taps = np.array([1.0], np.float32)
        if self.decim > 1:                                            # low-pass for the decimation (windowed sinc)
            n = 48 * self.decim + 1
            t = np.arange(n) - n // 2
            h = np.sinc(t / self.decim * .85) * np.hamming(n)
            self.taps = (h / h.sum()).astype(np.float32)
        self.tail = np.zeros(len(self.taps) - 1, np.complex64)
        _full_rate(self.adc, False, hw_rate)
        for name in ("voltage0", "voltage1"):
            self.adc.find_channel(name, False).enabled = True
        self.block = self.WIDE_BLOCK if self.wide else 131072
        try:
            self.adc.set_kernel_buffers_count(KERNEL_BUFFERS)  # v0.56.2: ~0.2 s of slack against short pauses
        except Exception:
            pass
        self.buf = iio.Buffer(self.adc, self.block, False)
        self.lock = threading.Condition()
        self.chunks, self.have, self.lost = [], 0, 0
        self.max_samples = int(self.rate * 2)
        self.error, self.running = "", True
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()
        if self.wide:
            self._wide_mark()

    def _filter(self, x):
        if self.decim == 1:
            return x
        y = np.convolve(np.concatenate([self.tail, x]), self.taps, mode="valid")
        self.tail = x[-(len(self.taps) - 1):]
        return y[::self.decim].astype(np.complex64)                   # blocks are multiples of the decimation

    def _reader(self):
        while self.running:
            try:
                self.buf.refill()
                raw = np.frombuffer(self.buf.read(), np.int16).astype(np.float32)
                raw /= 2048.0
            except Exception as e:
                self.error = str(e) or "Pluto read error"
                break
            x = self._filter(raw.view(np.complex64))      # v0.64.0: same samples, without two more copies
            now = time.time()
            if now - self.foreign_t >= 1.0:
                self.foreign_t = now
                self.foreign = self.foreign_rx() or ""
            with self.lock:
                self.chunks.append(x)
                self.have += len(x)
                while self.have > self.max_samples and len(self.chunks) > 1:
                    old = self.chunks.pop(0)
                    self.have -= len(old)
                    self.lost += len(old)
                self.lock.notify_all()
        with self.lock:
            self.running = False
            self.lock.notify_all()

    def foreign_rx(self):
        """v0.47.2: what another program changed on our receiver (None = nothing). 27/12: two copies of the program
        scanned the same Pluto and the RX LO jumped between bands 4 times a second."""
        try:
            lo = float(self.lo.attrs["frequency"].value)
            rate = float(self.rx_ch.attrs["sampling_frequency"].value)
        except Exception:
            return None
        if abs(lo - freq_cal.hw(self.freq_hz, self.ppm)) > 1000:
            return f"RX LO {lo / 1e6:.3f} MHz instead of {self.freq_hz / 1e6:.3f}"
        if abs(rate - self.hw_rate) > 0.005 * self.hw_rate:
            return f"RX clock {rate / 1e6:.3f} MS/s instead of {self.hw_rate / 1e6:.3f}"
        return None

    def tune(self, freq_hz):
        """New RX LO; the samples of the old frequency (buffered or in flight) are dropped by the caller's read."""
        self.freq_hz = int(freq_hz)
        self.ppm = freq_cal.ctx_ppm(getattr(self, "ctx", None))
        _phy_attr(self.lo, "frequency", int(round(freq_cal.hw(freq_hz, self.ppm))))
        with self.lock:
            self.chunks, self.have = [], 0

    def read(self, n):
        n = int(n)
        with self.lock:
            while self.have < n:
                if not self.running:
                    raise IOError(self.error or "Pluto stopped")
                self.lock.wait(1.0)
            x = np.concatenate(self.chunks)
            out, rest = x[:n], x[n:]
            self.chunks, self.have = ([rest] if len(rest) else []), len(rest)
        return out

    def close(self):
        self.running = False
        _WIDE_RX.discard(id(self))
        self.thread.join(2)
        try:
            self.buf.cancel()
        except Exception:
            pass
        self.buf = None
        self.ctx = None


class Interp2:
    """x2 interpolation, half-band low-pass (polyphase: the even outputs are the input, the odd ones a 32-tap filter
    of it). Pass band flat to 0.4 x the input rate (< 0.02 dB), image at -70 dB: a 2.4 MS/s narrow TX goes out at
    4.8 MS/s identical in its channel."""

    def __init__(self, taps=32):
        k = np.arange(taps) - (taps - 1) / 2.0                           # odd phase: half-sample offsets
        h = np.sinc(k) * np.kaiser(taps, 7.0)
        self.h = (h / h.sum()).astype(np.float32)
        self.hist = np.zeros(taps - 1, np.complex64)
        self.delay = taps // 2 - 1                                        # even phase aligned with the odd one

    def run(self, x):
        x = np.asarray(x, np.complex64)
        if len(x) == 0:
            return x
        z = np.concatenate([self.hist, x])
        odd = np.convolve(z, self.h, mode="valid").astype(np.complex64)  # len(x)
        even = z[len(self.hist) - self.delay - 1:len(z) - self.delay - 1][:len(x)]
        self.hist = z[-(len(self.h) - 1):]
        y = np.empty(2 * len(x), np.complex64)
        y[0::2] = even
        y[1::2] = odd
        return y


# ---------------------------------------------------------------- TX
def symbols(data, mod, fec, enc=None):
    """Packed symbol bytes of the host encoders (the bytes sent to the ESP32) -> complex symbols, mean power 1.
    QPSK: 2 bits per symbol, I in bit 0, Q in bit 1 (bit 1 = +); 8PSK: a nibble = angle index k (e^(j pi k / 4));
    16APSK: a nibble = point index; 32APSK: a byte = point index (32..35 = unit radius PL points)."""
    import dvbs2
    b = np.frombuffer(data, np.uint8)
    if mod == "8psk":
        k = np.stack((b & 15, b >> 4), axis=1).ravel()
        return np.exp(1j * np.pi * k / 4).astype(np.complex64)
    if mod == "16apsk":
        v = np.stack((b & 15, b >> 4), axis=1).ravel()
        return dvbs2.apsk16_points(fec)[v].astype(np.complex64)
    if mod == "32apsk":
        pts = np.concatenate((dvbs2.apsk32_points(fec), np.exp(1j * np.pi * (np.arange(4) / 2 + .25))))
        return pts[b].astype(np.complex64)
    s = np.stack((b & 3, (b >> 2) & 3, (b >> 4) & 3, b >> 6), axis=1).ravel()
    i = (s & 1).astype(np.float32) * 2 - 1
    q = ((s >> 1) & 1).astype(np.float32) * 2 - 1
    return ((i + 1j * q) / math.sqrt(2)).astype(np.complex64)


class Shaper:
    """RRC 0.35 interpolation by sps, polyphase (cost = span taps per output sample)."""

    def __init__(self, sps, span=10, beta=0.35):
        import rx_iq
        h = rx_iq.rrc_taps(sps, span, beta)
        h = h / h[len(h) // 2]                                        # symbol amplitude kept at the sampling instants
        n = (len(h) + sps - 1) // sps * sps
        self.sps = sps
        self.poly = np.zeros(n)
        self.poly[:len(h)] = h
        self.poly = self.poly.reshape(-1, sps).T.astype(np.float32)   # [phase, tap]
        self.tail = np.zeros(self.poly.shape[1] - 1, np.complex64)

    def run(self, sym):
        x = np.concatenate([self.tail, sym])
        self.tail = x[-(self.poly.shape[1] - 1):]
        out = np.empty((len(sym), self.sps), np.complex64)
        for p in range(self.sps):
            out[:, p] = np.convolve(x, self.poly[p], mode="valid")
        return out.ravel()


def rrc(t, beta=0.35):
    """Root raised cosine at time t (in symbols), normalised to 1 at t = 0."""
    t = np.asarray(t, np.float64)
    h0 = 1 - beta + 4 * beta / math.pi
    with np.errstate(divide="ignore", invalid="ignore"):
        h = (np.sin(math.pi * t * (1 - beta)) + 4 * beta * t * np.cos(math.pi * t * (1 + beta))) \
            / (math.pi * t * (1 - (4 * beta * t) ** 2))
    edge = beta / math.sqrt(2) * ((1 + 2 / math.pi) * math.sin(math.pi / (4 * beta))
                                  + (1 - 2 / math.pi) * math.cos(math.pi / (4 * beta)))
    h = np.where(np.abs(t) < 1e-9, h0, h)
    h = np.where(np.abs(np.abs(t) - 1 / (4 * beta)) < 1e-9, edge, h)
    return h / h0


class FracShaper:
    """RRC 0.35 interpolation to any output rate (rate / sr not an integer, e.g. 2.4 MS/s for 500 kS = 4.8):
    polyphase table with 1024 phases, span 10 symbols. Same symbol amplitude as Shaper."""

    def __init__(self, sr, rate, span=10, beta=0.35, phases=1024):
        self.step = sr / rate                                         # symbols per output sample
        self.H = span // 2
        self.P = phases
        self.m = np.arange(-self.H + 1, self.H + 1)                   # x[base - m] contributes h(frac + m)
        frac = np.arange(phases) / phases
        self.table = rrc(frac[:, None] + self.m[None, :], beta).astype(np.float32)
        self.hist = np.zeros(self.H, np.complex64)
        self.t = float(self.H)                                        # first output centred on the first symbol

    def run(self, sym):
        x = np.concatenate([self.hist, np.asarray(sym, np.complex64)])
        last = len(x) - self.H                                        # largest base with all its taps present
        n = int(math.ceil((last + 1 - self.t) / self.step))
        if n <= 0:
            self.hist = x
            return np.zeros(0, np.complex64)
        t = self.t + self.step * np.arange(n)
        base = np.floor(t).astype(np.int64)
        keep = base <= last
        t, base = t[keep], base[keep]
        p = np.minimum(((t - base) * self.P).astype(np.int64), self.P - 1)
        out = (x[base[:, None] - self.m[None, :]] * self.table[p]).sum(axis=1).astype(np.complex64)
        new_t = self.t + self.step * len(t)
        drop = max(0, int(math.floor(new_t)) - self.H)
        self.hist = x[drop:]
        self.t = new_t - drop
        return out


class PlutoTx:
    """DVB-S/S2 IQ to the Pluto (or to a file with uri 'file:PATH', no RF). write(complex samples) blocks at the
    pace of the DAC. Level: TX attenuation `gain_db` (0 .. -89.75 dB)."""

    ppm = 0.0                                 # v0.65.0: crystal error (freq_cal.py)
    PEAK = 0.7 * 32767 / 1.45                 # RRC 0.35 peaks ~1.45x the symbol amplitude: no clipping in the DAC

    def __init__(self, freq_hz, rate, gain_db=-20.0, uri=DEFAULT_URI, interp=None):
        self.rate, self.file, self.ctx = rate, None, None
        self.block = 1 << 16
        self.pending = np.zeros(0, np.complex64)
        self.sent = 0
        # v0.55.0: a wide RX of this program runs at 2 x SHARED_RATE: a narrow TX made at SHARED_RATE goes out
        # interpolated x2 at the same clock (interp=True/False forces it, for the tests)
        if interp is None:
            interp = wide_rx_open() and abs(rate - SHARED_RATE) < 1 and not uri.startswith("file:")
        self.up = Interp2() if interp else None
        self.dac_rate = rate * 2 if interp else rate
        if uri.startswith("file:"):
            self.file = open(uri[5:], "wb")
            return
        iio = load_iio()
        self.ctx = iio.Context(uri)
        self.phy = self.ctx.find_device("ad9361-phy")
        self.dac = self.ctx.find_device("cf-ad9361-dds-core-lpc")
        if self.phy is None or self.dac is None:
            raise IOError("ADALM-Pluto: AD9361 not found at " + uri)
        tx = self.phy.find_channel("voltage0", True)
        _phy_attr(tx, "sampling_frequency", int(self.dac_rate))
        _phy_attr(tx, "rf_bandwidth", int(rate))
        gain_db = tx_limit.cap(gain_db)                    # v0.79.0: limit of the station in use
        _phy_attr(tx, "hardwaregain", f"{max(-89.75, min(0.0, float(gain_db))):.2f}")
        lo = self.phy.find_channel("altvoltage1", True)
        self.ppm = freq_cal.ctx_ppm(self.ctx)
        _phy_attr(lo, "frequency", int(round(freq_cal.hw(freq_hz, self.ppm))))
        _phy_attr(lo, "powerdown", 0)
        _full_rate(self.dac, True, self.dac_rate)
        for name in ("voltage0", "voltage1"):
            self.dac.find_channel(name, True).enabled = True
        self.buf = iio.Buffer(self.dac, self.block, False)
        self.gain_db = gain_db
        self.freq_hz = int(freq_hz)

    def set_gain(self, gain_db):
        """TX attenuation changed while on air (Level slider of the GUI): only the AD9361 gain, nothing else moves."""
        gain_db = max(-89.75, min(0.0, tx_limit.cap(gain_db)))
        if self.ctx is not None:
            _phy_attr(self.phy.find_channel("voltage0", True), "hardwaregain", f"{gain_db:.2f}")
        self.gain_db = gain_db
        return gain_db

    def foreign_change(self):
        """What another program changed on the shared AD9361 (None = nothing). The RX and the TX have ONE baseband
        clock: a receiver program (SDR Console, SDR#, ...) that sets its own sample rate makes our samples go out at
        that rate = a wider signal at the wrong SR (11/12, seen with another receiver program on the same Pluto)."""
        if self.ctx is None:
            return None
        dac_rate = getattr(self, "dac_rate", self.rate)
        try:
            tx = self.phy.find_channel("voltage0", True)
            rate = float(tx.attrs["sampling_frequency"].value)
            lo = float(self.phy.find_channel("altvoltage1", True).attrs["frequency"].value)
            ch = self.dac.find_channel("voltage0", True)
            dds = float(ch.attrs["sampling_frequency"].value) if "sampling_frequency" in ch.attrs else dac_rate
        except Exception:                                                 # Pluto gone: the write will fail anyway
            return None
        if abs(rate - dac_rate) > 0.005 * dac_rate:
            return f"sample rate {rate / 1e6:.3f} MS/s instead of {dac_rate / 1e6:.3f}"
        if abs(dds - dac_rate) > 0.005 * dac_rate:
            return f"DAC interpolation: {dds / 1e6:.3f} MS/s instead of {dac_rate / 1e6:.3f}"
        if abs(lo - freq_cal.hw(self.freq_hz, self.ppm)) > 1000:
            return f"TX LO {lo / 1e6:.3f} MHz instead of {self.freq_hz / 1e6:.3f}"
        return None

    def write(self, x):
        if getattr(self, "up", None) is not None:
            self.sent_in = getattr(self, "sent_in", 0) + len(x)
            x = self.up.run(x)
        if getattr(self, "root", None) is not None:      # v0.56.0: 3 cm on the 3rd harmonic (harmonic.py)
            x = self.root.run(x)
        self.pending = np.concatenate([self.pending, x]) if len(self.pending) else x
        while len(self.pending) >= self.block:
            blk, self.pending = self.pending[:self.block], self.pending[self.block:]
            if self.file:
                self.file.write(blk.astype(np.complex64).tobytes())
            else:
                v = np.empty(2 * len(blk), np.int16)
                v[0::2] = np.clip(blk.real * self.PEAK, -32767, 32767)
                v[1::2] = np.clip(blk.imag * self.PEAK, -32767, 32767)
                self.buf.write(bytearray(v.tobytes()))
                self.buf.push()
            self.sent += len(blk)

    def close(self):
        """Mute: TX attenuation to the maximum and TX LO powered down (as the Pd4Pdx after a TX)."""
        if self.file:
            self.file.close()
            self.file = None
            return
        if self.ctx is None:
            return
        try:
            _phy_attr(self.phy.find_channel("voltage0", True), "hardwaregain", "-89.75")
            _phy_attr(self.phy.find_channel("altvoltage1", True), "powerdown", 1)
        finally:
            self.buf = None
            self.ctx = None


def open_tx(freq_hz, rate, gain_db, uri):
    """PlutoTx, or the PLUTO+ for an address "plus+ip:..." (v0.72.0)."""
    if uri.startswith("plus+"):
        import pluto_plus
        return pluto_plus.PlusTx(freq_hz, rate, gain_db, uri[5:])
    return PlutoTx(freq_hz, rate, gain_db, uri)


def read_level(path, last_mtime):
    """Level file written by the GUI while on air: (attenuation dB, mtime), or (None, last_mtime) when unchanged."""
    try:
        m = os.path.getmtime(path)
        if m == last_mtime:
            return None, last_mtime
        with open(path, encoding="ascii") as f:
            return float(f.read().strip()), m
    except (OSError, ValueError):
        return None, last_mtime


def transmit(src, enc, mod, fec, sr, freq_mhz, gain_db, uri, seconds=0, stop_file=None, log=print, level_file=None,
             spectrum=None, make_tx=None, harmonic=1, if_lo=0.0):
    """TX loop of tx_dvbs.py --pluto / --hackrf: TS -> encoder -> symbols -> RRC -> Pluto or HackRF (or file).
    level_file: written by the GUI when the Level slider moves on air -> new TX attenuation at once (12/12).
    make_tx(freq_hz, rate, gain_db): another transmitter with the PlutoTx interface (hackrf.HackrfTx)."""
    rate = tx_rate(sr)
    sps = rate / sr
    shaper = Shaper(int(round(sps))) if abs(sps - round(sps)) < 1e-9 else FracShaper(sr, rate)
    dev_mhz = (freq_mhz - if_lo) / harmonic           # v0.56.0: 3 cm = the SDR on f / 3, cube-root samples; v0.76.0: IF
    if if_lo:
        log(f"CONVERTER: SDR at {dev_mhz:.6f} MHz + LO {if_lo:.6f} = {freq_mhz:.6f} MHz")
    tx = make_tx(dev_mhz * 1e6, rate, gain_db) if make_tx else open_tx(dev_mhz * 1e6, rate, gain_db, uri)
    if harmonic > 1:
        import harmonic as H
        tx.root = H.Root(harmonic)
        log(f"3rd HARMONIC: SDR on {dev_mhz:.6f} MHz x {harmonic} = {freq_mhz:.6f} MHz, pre-distorted samples; "
            "a band-pass filter on the output is required")
    name = getattr(tx, "NAME", "PLUTO")
    to_file = tx.file is not None
    log(f"{name} TX {freq_mhz:.6f} MHz, {sr} Bd x {sps:g} = {rate / 1e6:.3f} MS/s, "
        + (f"level {gain_db:g} dB" if make_tx else f"attenuation {gain_db:g} dB")
        + (f", IQ to {uri[5:]} (no RF)" if tx.file else f", {uri}"))
    t0 = t_rep = t_chk = t_lvl = time.time()
    lvl_mtime = os.path.getmtime(level_file) if level_file and os.path.exists(level_file) else None
    try:
        while True:
            if level_file and time.time() - t_lvl > 0.25:
                t_lvl = time.time()
                db, lvl_mtime = read_level(level_file, lvl_mtime)
                if db is not None:
                    log(f"  {name} level {tx.set_gain(db):.2f} dB (live)" if not make_tx else
                        f"  {name} level {tx.set_gain(db):.2f} dB at the next PTT (no live control)")
                    if spectrum is not None:
                        spectrum.set_level(tx.gain_db)
            if time.time() - t_chk > 1.0:
                t_chk = time.time()
                why = tx.foreign_change()
                if why and make_tx:
                    log(f"{name} TX STOPPED: {why}")
                    break
                if why:
                    log(f"{name} TX STOPPED: another program changed the Pluto (" + why + "). The Pluto has one clock "
                        "for RX and TX: do not receive with another program on the same Pluto while transmitting.")
                    break
            if stop_file and os.path.exists(stop_file):
                break
            if seconds and (tx.sent / rate >= seconds if tx.file else time.time() - t0 >= seconds):
                break
            src.check()
            data = enc.encode(src.take(8))
            if not data:
                continue
            iq = shaper.run(symbols(data, mod, fec))
            tx.write(iq)
            if spectrum is not None:
                spectrum.feed_iq(iq, rate)                                # the very samples of the DAC
            if time.time() - t_rep > 2:
                log(f"  {name} {tx.sent / rate:.1f} s sent, TS packets: {src.pkts} from the source, {src.nulls} null")
                t_rep = time.time()
    finally:
        tx.close()
        log(f"{name} IQ file closed" if to_file else
            "HACKRF TX END (RF amp off, device closed)" if make_tx else f"{name} TX END (LO off, attenuation -89.75 dB)")
    return rate


if __name__ == "__main__":                                       # python pluto.py [uri]: identify, no RF
    print(find(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URI))
