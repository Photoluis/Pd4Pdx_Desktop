"""v0.65.0 (the user, 30/12): frequency correction of each SDR, kept on this PC.

Every SDR has its own crystal: two of them on the same dial are some kHz apart at 2.3 GHz (PLUTO TX -> PLUTO+ RX: 5.3 kHz
= 2.3 ppm), and an LNB aligned with one receiver is out of place on another. Each device gets its error in ppm
(+ = its crystal is fast, it tunes higher than asked); the frequency programmed is divided by it, in RX and in TX, also
for the DATV TX (another process): so it is in a file, not in the settings of the window.

Measures: PairTest = a short carrier of the Pluto received by another SDR; BeaconTest = the three QO-100 NB beacons."""
import json
import os
import threading
import time

import numpy as np

MAX_PPM = 200.0
NB = (10489.500, 10489.750, 10490.000)                   # MHz: QO-100 NB beacons
RATE = 2.4e6
_lock = threading.Lock()
_cache = (None, {})


def path():
    p = os.environ.get("PD4PDX_FREQ_CAL", "")
    if p:
        return p
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    d = os.path.join(base, "Pd4Pdx_Desktop") if base else os.path.join(os.path.expanduser("~"), ".config", "pd4pdx_desktop")
    return os.path.join(d, "freq_cal.json")


def load():
    """{key: {'ppm', 'when', 'how', 'name'}}; an unreadable file = no correction."""
    global _cache
    p = path()
    try:
        s = os.stat(p)
        sig = (p, s.st_mtime_ns, s.st_size)
    except OSError:
        return {}
    if _cache[0] == sig:
        return _cache[1]
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d = {str(k): dict(v, ppm=float(v["ppm"])) for k, v in d.items() if abs(float(v["ppm"])) <= MAX_PPM}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        d = {}
    _cache = (sig, d)
    return d


def ppm(key):
    return load().get(key, {}).get("ppm", 0.0) if key else 0.0


def save(key, value, how="", name=""):
    """Correction of a device (None = removed)."""
    if value is not None and not abs(float(value)) <= MAX_PPM:
        raise ValueError(f"{value} ppm: more than {MAX_PPM:g} ppm is not a crystal error")
    with _lock:
        d = dict(load())
        if value is None:
            d.pop(key, None)
        else:
            d[key] = {"ppm": round(float(value), 4), "when": time.strftime("%Y-%m-%d %H:%M"), "how": how, "name": name}
        p = path()
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(p + ".tmp", p)


def migrate(store):
    """v0.65.2: the whole ppm once typed in the RTL settings (rtl_ppm) become part of the one correction."""
    if store in (None, False):
        return
    try:
        old = int(float(store.value("rtl_ppm", 0) or 0))
        if old:
            save("rtl", max(-MAX_PPM, min(MAX_PPM, ppm("rtl") + old)), "RTL-SDR ppm", "RTL-SDR")
            store.setValue("rtl_ppm", 0)
    except (TypeError, ValueError, OSError):
        pass


def hw(freq_hz, value):
    """Frequency to program so that the device really is on freq_hz."""
    return freq_hz / (1.0 + value * 1e-6)


def ad_key(serial):
    return "ad936x:" + str(serial) if serial else ""


def ctx_ppm(ctx):
    """Correction of the AD936x board behind a libiio context (by its serial number)."""
    try:
        return ppm(ad_key(ctx.attrs.get("hw_serial", "")))
    except Exception:
        return 0.0


def rtl(freq_hz):
    return hw(freq_hz, ppm("rtl"))


# ---- spectra ------------------------------------------------------------------------------------------------------

def psd(x, rate, n):
    """(offset Hz, power dB) averaged over the blocks of n samples."""
    k = len(x) // n
    if k < 1:
        raise ValueError("too few samples")
    w = np.hanning(n).astype(np.float32)
    p = np.zeros(n)
    for i in range(k):
        p += np.abs(np.fft.fft(x[i * n:(i + 1) * n] * w)) ** 2
    return np.fft.fftshift(np.fft.fftfreq(n, 1 / rate)), 10 * np.log10(np.fft.fftshift(p) / k / float((w * w).sum()) + 1e-30)


def _above_floor(db, bins):
    """dB over the local floor (median of blocks of `bins`, interpolated): the transponder noise makes a step."""
    m = max(1, len(db) // bins)
    x = (np.arange(m) + .5) * len(db) / m
    fl = np.array([np.median(b) for b in np.array_split(db, m)])
    return db - np.interp(np.arange(len(db)), x, fl)


def new_carrier(off, on, rate, expect_hz, half_hz, n=1 << 19, min_db=15.0):
    """(offset Hz, dB) of the carrier that is in `on` and not in `off` near expect_hz, or None."""
    f, a = psd(off, rate, n)
    _, b = psd(on, rate, n)
    sel = np.abs(f - expect_hz) <= half_hz
    fs, bs = f[sel], b[sel]
    k = 9                                                 # an old line may move by some bins: strongest of the neighbours
    old = np.lib.stride_tricks.sliding_window_view(np.pad(a[sel], k // 2, mode="edge"), k).max(1)
    fl = np.median(bs)
    snr = np.where(bs - np.maximum(old, fl) >= min_db, bs - fl, -np.inf)
    i = int(np.argmax(snr))
    if not np.isfinite(snr[i]):
        return None
    d = 0.0
    if 0 < i < len(bs) - 1:                               # parabola on the three bins
        y0, y1, y2 = bs[i - 1:i + 2]
        q = y0 - 2 * y1 + y2
        d = 0.5 * (y0 - y2) / q if q < 0 else 0.0
    return float(fs[i] + d * rate / n), float(snr[i])


def find_beacons(f_mhz, db, search=0.75, min_db=5.0):
    """(error MHz, score dB) from the trio of NB beacons, 250 kHz apart, or None: the middle one and at least one other
    must be there, and the trio must win clearly against any other position."""
    f_mhz, db = np.asarray(f_mhz, float), np.asarray(db, float)
    step = float(f_mhz[1] - f_mhz[0])
    k = max(1, int(round(0.0008 / step)))
    s = np.convolve(_above_floor(db, max(8, int(0.06 / step))), np.ones(k) / k, mode="same")
    p = np.lib.stride_tricks.sliding_window_view(np.pad(s, 1, mode="edge"), 3).max(1)      # +-1 bin of tolerance
    e = np.arange(-search, search + step / 2, step)

    def at(nominal):
        i = np.round((nominal + e - f_mhz[0]) / step).astype(int)
        ok = (i >= 0) & (i < len(p))
        return np.where(ok, np.minimum(p[np.clip(i, 0, len(p) - 1)], 25.0), -1.0)
    lo, mid, hi = (at(b) for b in NB)
    good = (mid >= min_db) & (np.maximum(lo, hi) >= min_db)
    if not good.any():
        return None
    score = np.where(good, lo + mid + hi, -np.inf)
    i = int(np.argmax(score))
    rival = np.where(np.abs(e - e[i]) > 0.004, score, -np.inf).max()
    if score[i] - rival < 5.0:
        return None
    return float(e[i]), float(score[i])


def centroid(f_mhz, db, near, half=0.0012):
    """Centre of the BPSK beacon near a frequency."""
    sel = np.abs(f_mhz - near) <= half * 1.6
    f, d = f_mhz[sel], db[sel]
    fl = float(np.median(db))
    c = near
    for _ in range(3):
        w = np.clip(10 ** ((d - fl) / 10) - 1.5, 0, None) * (np.abs(f - c) <= half)
        if w.sum() <= 0:
            return near
        c = float((f * w).sum() / w.sum())
    return c


# ---- measures (threads; `done`, `error` = text key, `result`) ----------------------------------------------------

def open_rx(kind, freq_hz, store):
    """A 2.4 MS/s receiver on freq_hz, with the corrections in force."""
    def setting(k, d):
        return store.value(k, d) if store else d

    def gain(k, d):
        g = str(setting(k, d))
        return None if g == "auto" else float(g)
    if kind == "rtl":
        import rx_iq
        return rx_iq.RtlSource(freq_hz, RATE, gain("rtl_gain", "30"), int(float(setting("rtl_ppm", 0))))
    if kind == "plutoplus":
        import pluto_plus
        return pluto_plus.open_rx(store, freq_hz, 1500000)
    if kind == "pluto":
        import pluto
        return pluto.PlutoRx(freq_hz, 1500000, gain("pluto_rx_gain", "auto"), str(setting("pluto_uri", pluto.DEFAULT_URI)))
    raise ValueError(kind)


def test_gain(store):
    """RTL gain of the carrier test: at least 30 dB (a low gain set for strong signals hides a -50 dB carrier);
    None = auto. The setting of the program is not changed."""
    g = str(store.value("rtl_gain", "30") if store else "30")
    return None if g == "auto" else max(30.0, float(g))


def open_pair_rx(kind, freq_hz, store):
    if kind != "rtl":
        return open_rx(kind, freq_hz, store)
    import rx_iq
    return rx_iq.RtlSource(freq_hz, RATE, test_gain(store), int(float(store.value("rtl_ppm", 0) if store else 0)))


def gather(rx, n):
    """n samples in pieces of 0.25 s: the receivers keep at most 2 s, a longer read() would never end."""
    out, have, piece = [], 0, max(1, int(rx.rate * 0.25))
    while have < n:
        out.append(rx.read(min(piece, n - have)))
        have += len(out[-1])
    return np.concatenate(out)


class RtlTunable:
    """The RTL opened once and tuned at will (rtl_pipe.py --mode sweep), with read(n) like the others."""
    PIECE = 262144                                        # bytes: two FFT blocks without a break

    def __init__(self, freq_hz, gain_db, ppm_int):
        import rx_iq
        self.dev = rx_iq.RtlSweeper(RATE, gain_db, ppm_int, freq_hz)
        self.rate, self.freq, self.settle = self.dev.rate, freq_hz, self.PIECE

    def tune(self, freq_hz):
        self.freq, self.settle = freq_hz, self.PIECE

    def read(self, n):
        out, have = [], 0
        while have < n:
            u = np.frombuffer(self.dev.measure(self.freq, self.settle, self.PIECE), np.uint8).astype(np.float32)
            self.settle = 512                             # (a read of 0 bytes is an error for librtlsdr)
            out.append(((u[0::2] - 127.4) / 128 + 1j * ((u[1::2] - 127.4) / 128)).astype(np.complex64))
            have += len(out[-1])
        return np.concatenate(out)

    def close(self):
        self.dev.close()


def open_tunable(kind, freq_hz, store):
    if kind != "rtl":
        return open_rx(kind, freq_hz, store)              # the Pluto boards have tune()
    g = str(store.value("rtl_gain", "30") if store else "30")
    return RtlTunable(freq_hz, None if g == "auto" else float(g), int(float(store.value("rtl_ppm", 0) if store else 0)))


class Measure(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.step, self.error, self.detail, self.result, self.done, self.running = "", "", "", None, False, True

    def run(self):
        try:
            self.measure()
        except Exception as e:
            self.error, self.detail = "rtl" if "RTL helper" in f"{e}" else "device", f"{e}"
        finally:
            self.done = True

    def cancel(self):
        self.running = False


class PairTest(Measure):
    """A carrier of the Pluto (tx_uri) for TX_S seconds, received by another SDR. result = {'shown_hz', 'err_hz', 'ppm' =
    how much the receiver is fast against the transmitter, 'snr', 'spread_hz'}."""
    TX_S = 3.5
    TONE, RX_BELOW = 100e3, 300e3

    def __init__(self, rx_kind, f_mhz, level_db, tx_uri, store, open_rx=open_pair_rx, make_tx=None):
        super().__init__()
        self.kind, self.f, self.level, self.uri, self.store = rx_kind, f_mhz * 1e6, level_db, tx_uri, store
        self.open_rx, self.make_tx, self.on_air = open_rx, make_tx, False

    def _transmit(self, stop):
        """Always muted at the end; never longer than TX_S + 1 s."""
        tx = None
        try:
            if self.make_tx is None:
                import pluto
                tx = pluto.PlutoTx(self.f - self.TONE, RATE, self.level, self.uri)
            else:
                tx = self.make_tx(self.f - self.TONE, RATE, self.level)
            n = 1 << 16                                   # whole periods of the tone every 24 samples
            pos, t0 = 0, time.monotonic()
            self.on_air = True
            while not stop.is_set() and self.running and time.monotonic() - t0 < self.TX_S + 1:
                k = (pos + np.arange(n)) % 24
                tx.write((0.7 * np.exp(2j * np.pi * k / 24)).astype(np.complex64))
                pos += n
        except Exception as e:
            self.tx_error = str(e)
        finally:
            self.on_air = False
            if tx is not None:
                tx.close()

    def measure(self):
        self.tx_error = ""
        self.step = "rx"
        rx = self.open_rx(self.kind, self.f - self.RX_BELOW, self.store)
        try:
            rate = rx.rate
            n = 1 << 19
            rx.read(int(rate * 0.5))
            off = gather(rx, 4 * n)
            if not self.running:
                return
            self.step = "tx"
            stop = threading.Event()
            t = threading.Thread(target=self._transmit, args=(stop,), daemon=True)
            t.start()
            try:
                end = time.monotonic() + 5
                while not self.on_air and t.is_alive() and time.monotonic() < end:
                    rx.read(int(rate * 0.05))             # keep reading: the RTL queues seconds of old samples (30/12)
                rx.read(int(rate * 1.0))                  # what was in flight, the AGC and the LO settle
                on = gather(rx, 6 * n) if not self.tx_error else None
            finally:
                stop.set()
                t.join(5)
        finally:
            rx.close()
        if self.tx_error:
            self.error, self.detail = "device", self.tx_error
            return
        if float(np.mean(np.maximum(np.abs(on.real), np.abs(on.imag)) > 0.97)) > 0.001:
            self.error = "strong"
            return
        half = min(100e-6 * self.f, 250e3)
        hits = [new_carrier(off, on[i * 2 * n:(i + 1) * 2 * n], rate, self.RX_BELOW, half, n) for i in range(3)]
        if None in hits:
            self.error = "none"
            return
        v = np.array([h[0] for h in hits])
        if v.max() - v.min() > max(60.0, 0.1e-6 * self.f):
            self.error, self.detail = "unstable", f"{v.max() - v.min():.0f} Hz"
            return
        shown = self.f - self.RX_BELOW + float(np.median(v))
        err = shown - self.f
        self.result = dict(shown_hz=shown, err_hz=err, ppm=-err / self.f * 1e6, snr=min(h[1] for h in hits),
                           spread_hz=float(v.max() - v.min()))


class BeaconTest(Measure):
    """The QO-100 NB beacons on a receiver behind the LNB (reception only), up to 1.9 MHz away. result = {'shown_mhz',
    'err_mhz', 'if_mhz', 'ppm' = what the error is if it is of the receiver}."""
    CENTRES = (0.06, 0.16, -1.14, 1.26)                   # MHz from the middle beacon (0.16: a beacon was on the centre line)

    def __init__(self, rx_kind, lo_mhz, store, open_rx=open_tunable):
        super().__init__()
        self.kind, self.lo, self.store, self.open_rx = rx_kind, lo_mhz, store, open_rx

    def measure(self):
        rx = None
        try:
            for i, c in enumerate(self.CENTRES):
                if not self.running:
                    return
                self.step = f"{i + 1}/{len(self.CENTRES)}"
                f_if = (NB[1] + c - self.lo) * 1e6
                if rx is None:                            # opened once: an RTL closed and reopened quickly hangs (30/12)
                    rx = self.open_rx(self.kind, f_if, self.store)
                else:
                    rx.tune(f_if)
                gather(rx, int(rx.rate * 0.5))
                if self.look(NB[1] + c, gather(rx, int(rx.rate * 3.0)), rx.rate):
                    return
        finally:
            if rx is not None:
                rx.close()
        self.error = "nobeacon"

    def look(self, centre, x, rate):
        f, db = psd(x, rate, 8192)
        sel = np.abs(f) <= 1.1e6
        f, db = f[sel], db[sel]
        dc = np.abs(f) < 1500                         # the line at the centre of the receiver
        db[dc] = np.median(db[np.abs(f) < 20e3])
        hit = find_beacons(centre + f / 1e6, db, search=1.95)
        if hit is None:
            return False
        f, db = psd(x, rate, 65536)
        near = NB[1] + hit[0]
        sel = np.abs(centre + f / 1e6 - near) <= 0.01
        shown = centroid(centre + f[sel] / 1e6, db[sel], near)
        err = shown - NB[1]
        f_if = NB[1] - self.lo
        self.result = dict(shown_mhz=shown, err_mhz=err, if_mhz=f_if, ppm=-err / f_if * 1e6, score=hit[1])
        return True
