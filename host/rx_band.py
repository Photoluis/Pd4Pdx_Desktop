"""QO-100 WB receive spectrum under the TX band plan (IZ7PDX edition, v0.7.0).

The RTL sees 2.4 MHz at a time: PanoramaSweep tunes it in 2 MHz steps over 10490.0-10500.0 MHz (downlink, through
the LNB) and builds one trace of the whole transponder (~0.5 s per sweep). While the RX decodes, the RTL stays on
its signal: the live spectrum of the RX monitor replaces its part of the trace, the rest keeps the last sweep.

RxBandWidget draws the trace and a waterfall with the same x scale as the band plan above it (the slots line up with
the signals), and a click on a signal asks to tune the RX there with the symbol rate measured from its -3 dB width.
"""
import math
import threading
import time

import numpy as np
import scroll_meter
from qt import QtCore, QtGui, QtWidgets as W

import sdr_band
from i18n import T
from sdr_band import DARK_PX, water_lut

DL_OFFSET = 8089.5                      # QO-100: downlink = uplink + 8089.5 MHz
PAN_LOW, PAN_HIGH = 10490.0, 10500.0    # downlink MHz covered by the sweep (WB view)
NB_LOW, NB_HIGH = 10489.5, 10490.0      # NB transponder (spectrum only for now; 250 Hz per point)
VIEW_DL = {"qo100": (PAN_LOW, PAN_HIGH), "qo100nb": (NB_LOW, NB_HIGH)}
PAN_POINTS = 2000                       # 5 kHz per point
ROW_S = 0.25                            # one waterfall row
STALE_S = 4.0                           # a sweep older than this (scan stopped) is drawn grey, not as live signals
STANDARD_SR = (25, 33, 66, 100, 125, 150, 250, 333, 500, 1000, 1500, 2000)   # kS/s


def pan_freqs():
    return np.linspace(PAN_LOW, PAN_HIGH, PAN_POINTS)


def snap_sr(sr_hz):
    """Nearest standard symbol rate (by ratio), in S/s."""
    k = sr_hz / 1000
    best = min(STANDARD_SR, key=lambda s: abs(math.log(max(k, 1) / s)))
    return best * 1000


def detect_signal(freqs, db, f_click, search_mhz=0.2):
    """Signal under (or next to) a click: centre and -3 dB width from a trace. Returns (centre MHz, SR S/s) or None.

    The noise floor is the 30th percentile; the signal is the run of points 4 dB above it that contains the click (or
    the strongest such point within search_mhz); its plateau is the median of its upper half and the edges are where
    it falls 3 dB below the plateau (for an RRC signal the -3 dB width is the symbol rate)."""
    db = np.asarray(db, float)
    freqs = np.asarray(freqs, float)
    ok = np.isfinite(db)
    if ok.sum() < 20:
        return None
    sm = np.convolve(np.where(ok, db, np.nanmin(db[ok])), np.ones(5) / 5, mode="same")
    floor = float(np.percentile(sm[ok], 30))
    thr = floor + 4.0
    i = int(np.argmin(np.abs(freqs - f_click)))
    if sm[i] < thr:
        near = np.where((np.abs(freqs - f_click) <= search_mhz) & (sm >= thr))[0]
        if not len(near):
            return None
        i = int(near[np.argmax(sm[near])])
    a, b = i, i
    while a > 0 and sm[a - 1] >= thr:
        a -= 1
    while b < len(sm) - 1 and sm[b + 1] >= thr:
        b += 1
    seg = sm[a:b + 1]
    if len(seg) < 3:
        return None
    top = np.sort(seg)[len(seg) // 2:]
    plateau = float(np.median(top))
    above = np.where(seg >= plateau - 3.0)[0]
    fa, fb = freqs[a + above[0]], freqs[a + above[-1]]
    step = freqs[1] - freqs[0]
    width = (fb - fa + step) * 1e6
    return float((fa + fb) / 2), snap_sr(width)


class PanoramaSweep(threading.Thread):
    NAME = "RTL"
    """RTL sweep of the WB transponder through the LNB. `db` (PAN_POINTS, NaN until measured), `cycles`, `error`."""

    def __init__(self, lnb_lo_mhz, gain_db=30.0, ppm=0, rate=2.4e6, step_mhz=1.6, nfft=2048, half_mhz=1.0,
                 low=PAN_LOW, high=PAN_HIGH):
        super().__init__(daemon=True)
        if high - low < 1.0 and nfft < 16384:
            nfft = 16384                              # NB view: ~150 Hz bins for CW / SSB / digital signals
        self.lo, self.gain, self.ppm, self.rate, self.step, self.nfft = lnb_lo_mhz, gain_db, ppm, rate, step_mhz, nfft
        self.half = half_mhz                          # each tuning keeps +-1.0 MHz: 0.4 MHz overlap with the next
        self.low, self.high = low, high
        self.freqs = np.linspace(low, high, PAN_POINTS)
        self.db = np.full(PAN_POINTS, np.nan)
        self.cycles, self.error, self.running = 0, "", True
        self.note = ""                                # shown on the spectrum (e.g. receiver busy for this view)
        self.lock = threading.Lock()
        if high - low <= 2 * half_mhz:
            self.centers = [(low + high) / 2]         # one tuning is enough (NB)
        else:
            n = int(math.ceil((high - low - 2 * half_mhz) / step_mhz)) + 1
            self.centers = [low + half_mhz + step_mhz * k for k in range(n)]
        self.window = np.hanning(nfft).astype(np.float32)
        self.park_dl, self.partial = None, False      # partial: the rest of the view is not measured

    def park(self, dl_mhz):
        """One tuning only, on dl_mhz (own downlink while the same Pluto transmits): the rest of the trace is drawn
        at the noise floor, not as signals."""
        self.park_dl = float(dl_mhz)
        self.centers = [self.park_dl]
        return self

    def only(self, low, high):
        """v0.76.0: through a converter: only the tunings inside its range, the rest of the view stays empty."""
        mid, self.partial = (low + high) / 2, True
        c = [x for x in self.centers if low - self.half < x < high + self.half]
        self.centers = c if len(c) > 1 else [mid]
        if hasattr(self, "center"):                   # HackRF: one wide tuning
            self.center = self.centers[0]
            self.centers = [self.center]
        return self

    def open(self):
        from rx_iq import RtlSweeper                                    # v0.46.0: the RTL through rtl_pipe.py
        sdr = RtlSweeper(self.rate, self.gain, self.ppm, (self.centers[0] - self.lo) * 1e6)
        self.rate = sdr.rate
        return sdr

    def measure(self, sdr, center):
        # settle after the retune (2 x 32768 bytes), then the samples of the measurement
        raw = np.frombuffer(sdr.measure((center - self.lo) * 1e6, 2 * 32768, 2 * self.nfft * 48),
                            np.uint8).astype(np.float32)
        x = ((raw[0::2] - 127.4) + 1j * (raw[1::2] - 127.4)) / 128.0
        return self.spectrum(x, center)

    def spectrum(self, x, center):
        n = self.nfft
        frames = x[:len(x) // n * n].reshape(-1, n) * self.window
        p = np.mean(np.abs(np.fft.fftshift(np.fft.fft(frames, axis=1), axes=1)) ** 2, axis=0)
        mid = n // 2
        p[mid - 2:mid + 3] = np.median(p[mid - 12:mid + 13])          # RTL DC spike
        db = 10 * np.log10(p + 1e-12)
        f = center + (np.arange(n) - mid) * self.rate / n / 1e6
        return f, db

    def stitch(self, parts):
        """One trace from the tunings: each tuning has its own gain (R820T IF filter), so every part is shifted to
        match the previous one on their 0.4 MHz overlap; the floor of the whole trace is then put at 0 dB."""
        out = np.full(PAN_POINTS, np.nan)
        prev = None
        for f, db, center in parts:
            keep = np.abs(f - center) <= self.half + 1e-9
            f, db = f[keep], db[keep]
            sel = (self.freqs >= f[0]) & (self.freqs <= f[-1])
            vals = np.interp(self.freqs[sel], f, db)
            if prev is not None:
                both = sel & np.isfinite(out)
                if both.sum() > 5:
                    vals = vals + float(np.median(out[both] - vals[both[sel]]))
            seg = out[sel]
            out[sel] = np.where(np.isfinite(seg), (seg + vals) / 2, vals)
            prev = center
        good = np.isfinite(out)
        if good.any() and (self.park_dl is not None or self.partial):
            vals = np.sort(out[good])
            floor = float(np.median(vals[:max(1, len(vals) // 2)]))        # noise floor of the parked part
            out = np.where(good, out, floor) - floor
        elif good.any():
            out = np.interp(self.freqs, self.freqs[good], out[good])        # the outermost points, a bin short
            out -= float(np.percentile(out, 10))
        return out

    def store(self, out):
        with self.lock:
            self.db = out

    def run(self):
        try:
            sdr = self.open()
        except Exception as e:
            self.error = f"{self.NAME}: {type(e).__name__}: {e}"
            self.running = False
            return
        try:
            while self.running:
                parts = []
                for c in self.centers:
                    if not self.running:
                        break
                    f, db = self.measure(sdr, c)
                    parts.append((f, db, c))
                if len(parts) == len(self.centers):
                    self.store(self.stitch(parts))
                    self.cycles += 1
        except Exception as e:
            self.error = f"{self.NAME}: {type(e).__name__}: {e}"
        finally:
            self.running = False
            try:
                sdr.close()
            except Exception:
                pass

    def snapshot(self):
        with self.lock:
            return self.db.copy()

    def stop(self):
        self.running = False
        self.join(3)


class PlutoSweep(PanoramaSweep):
    NAME = "Pluto"
    """The same sweep with the ADALM-Pluto (flat AD9361 passband, no DC spike after its tracking)."""

    def __init__(self, lnb_lo_mhz, gain_db=None, uri=None, low=PAN_LOW, high=PAN_HIGH, wide=False):
        # v0.55.0: wide = 4.8 MS/s, +-1.9 MHz per tuning (3.2 MHz steps): half the tunings of a band; only views
        # wider than 2 MHz (the NB view keeps its ~150 Hz bins at 2.4 MS/s)
        self.wide = bool(wide) and high - low > 2.0
        if self.wide:
            super().__init__(lnb_lo_mhz, gain_db, rate=4.8e6, step_mhz=3.2, nfft=4096, half_mhz=1.9, low=low, high=high)
        else:
            super().__init__(lnb_lo_mhz, gain_db, low=low, high=high)
        self.uri = uri

    def open(self):
        import pluto
        sdr = pluto.PlutoRx((self.centers[0] - self.lo) * 1e6, 1500000, self.gain, self.uri or pluto.DEFAULT_URI,
                            wide=self.wide)
        if self.wide and not sdr.wide:                 # a TX at another clock is on air: the normal 2.4 MS/s sweep
            park = self.park_dl
            fresh = PanoramaSweep(self.lo, self.gain, low=self.low, high=self.high)
            self.rate, self.step, self.nfft, self.half = fresh.rate, fresh.step, fresh.nfft, fresh.half
            self.centers, self.window, self.wide = fresh.centers, fresh.window, False
            if park is not None:
                self.park(park)
        return sdr

    def measure(self, sdr, center):
        sdr.tune((center - self.lo) * 1e6)
        sdr.read(2 * sdr.block)                                         # the blocks already in flight
        return self.spectrum(sdr.read(self.nfft * 48), center)


class PlusSweep(PlutoSweep):
    """v0.64.0: PLUTO+ on the network: 10 MS/s, 7.6 MHz per tuning (the 10 MHz bands in two); NB view at 2.4 MS/s."""
    NAME = "PLUTO+"

    def __init__(self, lnb_lo_mhz, store, low=PAN_LOW, high=PAN_HIGH):
        import pluto_plus
        self.store = store
        rate = pluto_plus.rate_of(store)
        self.wide = high - low > 2.0 and rate > 2.4e6
        k = rate / 10.0e6
        if self.wide:
            PanoramaSweep.__init__(self, lnb_lo_mhz, None, rate=rate, step_mhz=7.6 * k, nfft=4096,
                                   half_mhz=3.9 * k, low=low, high=high)
        else:
            PanoramaSweep.__init__(self, lnb_lo_mhz, None, low=low, high=high)

    def open(self):
        import pluto_plus
        return pluto_plus.open_rx(self.store, (self.centers[0] - self.lo) * 1e6, 1500000, wide=self.wide)


class HackrfWide(PanoramaSweep):
    NAME = "HackRF"
    """No sweep: the HackRF takes the whole WB transponder at once (10 MS/s, baseband filter 7.5 MHz), centred on
    10495 MHz (NB view: 10492, the NB and the beacon inside). The DC spike of the zero-IF receiver is patched."""

    CENTER, CENTER_NB = 10495.0, 10492.0

    def __init__(self, lnb_lo_mhz, lna=24, vga=20, amp=False, low=PAN_LOW, high=PAN_HIGH):
        nb = high - low < 1.0
        super().__init__(lnb_lo_mhz, None, rate=10e6, nfft=65536 if nb else 2048, half_mhz=4.4, low=low, high=high)
        self.lna, self.vga, self.amp = lna, vga, amp
        self.center = self.CENTER_NB if nb else self.CENTER
        if not low - 4.4 <= self.center <= high + 4.4:                  # v0.76.0: a terrestrial band, not the QO-100
            self.center = (low + high) / 2
            self.partial = high - low > 2 * self.half
        self.centers = [self.center]
        self.avg = 16 if nb else 48

    def open(self):
        import rx_iq
        return rx_iq.HackrfSource((self.center - self.lo) * 1e6, self.rate, self.lna, self.vga, self.amp)

    def measure(self, sdr, center):
        return self.spectrum(sdr.read(self.nfft * self.avg), center)


class SdrplayWide(PanoramaSweep):
    NAME = "SDRplay"
    """No sweep: the RSPdx takes the whole transponder at once (10 MS/s, IF filter 8 MHz; measured 10/12: 100 %
    of the samples, 15 % of a core), one trace every ~0.2 s."""

    CENTER = 10495.0                                    # = sdrplay_hub.CENTER_DL (WB view)
    CENTER_NB = 10492.0                                 # NB view: 10488..10496 flat (NB, beacon and most of the WB)

    def __init__(self, lnb_lo_mhz, gain_db=None, lna=4, antenna="A", low=PAN_LOW, high=PAN_HIGH):
        nb = high - low < 1.0
        super().__init__(lnb_lo_mhz, gain_db, rate=10e6, nfft=65536 if nb else 2048, half_mhz=4.6, low=low, high=high)
        self.lna, self.antenna = lna, antenna
        self.center = self.CENTER_NB if nb else self.CENTER
        self.centers = [self.center]
        self.avg = 16 if nb else 64                     # NB: 16 x 65536 = 1 M samples (0.1 s), 150 Hz bins

    def open(self):
        from sdrplay_hub import WideHub                # the same 10 MS/s stream also feeds the RX channel
        return WideHub.acquire(self.lo, self.gain, self.lna, self.antenna).ref()

    def stitch(self, parts):
        out = super().stitch(parts)
        flat = np.abs(self.freqs - self.center) <= 4.0                  # floor from the flat part of the 8 MHz filter
        good = flat & np.isfinite(out)
        return out - float(np.percentile(out[good], 10)) if good.any() else out

    def measure(self, sdr, center):
        time.sleep(0.15)
        if not sdr.hub.retune(self.center):            # an RX channel holds the stream on another centre
            self.note = "SDRplay busy with the RX on the WB: this spectrum after RX STOP"
            f = np.linspace(self.low, self.high, 64)
            return f, np.full(64, np.nan)
        self.note = ""
        f, db = self.spectrum(sdr.latest(self.nfft * self.avg), center)  # newest samples of the shared stream
        return f, db - sdr.shape_at(f - center)                         # flat: IF filter shape taken out


class SimSweep(PanoramaSweep):
    """No RF: a synthetic transponder (beacon 10491.5 / 1500 kS, a few DATV signals) through the same code."""

    NAME = "SIM"
    SIGNALS = ((10491.5, 1500e3, 14.0), (10494.75, 333e3, 12.0), (10496.25, 1000e3, 9.0), (10498.25, 125e3, 10.0))

    def open(self):
        return None

    def measure(self, sdr, center):
        time.sleep(0.08)
        n = self.nfft
        f = center + (np.arange(n) - n // 2) * self.rate / n / 1e6
        rng = np.random.default_rng()
        p = np.ones(n)
        for fc, sr, snr in self.SIGNALS:
            d = np.abs(f - fc) * 1e6
            lo, hi = sr * (1 - .35) / 2, sr * (1 + .35) / 2
            h = np.where(d <= lo, 1.0, np.where(d >= hi, 0.0, .5 * (1 + np.cos(np.pi * (d - lo) / (.35 * sr)))))
            p += 10 ** (snr / 10) * h
        db = 10 * np.log10(p * rng.chisquare(48, n) / 48) - 60
        return f, db


NB_BEACON_MHZ = 10489.750                # QO-100 NB middle beacon (BPSK 400 bd)
NB_BEACONS = (10489.500, 10489.750, 10490.000)   # lower CW, middle BPSK, upper beacon: 250 kHz apart
BEACON_SEARCH_MHZ = 0.120                # LNB error searched for: +-120 kHz (v0.28.2; was 30 kHz; beacons 250 kHz apart)
BEACON_MIN_DB = 6.0


def _peak_snr(f, sm, floor, at, half=0.0015):
    sel = np.abs(f - at) <= half
    return float(np.max(sm[sel]) - floor) if sel.sum() >= 2 else None


def _width_mhz(f, d, i, drop=6.0):
    """Width of the peak at i where the (raw) trace stays within drop dB of its top."""
    j0 = max(0, i - 3)
    top = float(np.max(d[j0:i + 4]))
    a = b = i
    while a > 0 and d[a - 1] >= top - drop:
        a -= 1
    while b < len(d) - 1 and d[b + 1] >= top - drop:
        b += 1
    return float(f[b] - f[a]) + float(np.median(np.diff(f)))


def find_nb_beacon(freqs, db, nominal=NB_BEACON_MHZ, search=BEACON_SEARCH_MHZ):
    """(MHz, dB over the floor) of the NB BPSK beacon in a spectrum, or None.
    v0.28.2: an LNB error moves all three beacons together (250 kHz apart), so every peak within +-search of the
    nominal frequency is scored with the peaks found 250 kHz below / above it (the other two beacons, where they
    are inside the trace): a strong SSB station alone no longer wins against the beacon pair."""
    freqs, db = np.asarray(freqs, float), np.asarray(db, float)
    ok = np.isfinite(db)
    if ok.sum() < 20:
        return None
    f, d = freqs[ok], db[ok]
    k = max(1, int(round(0.0008 / max(np.median(np.diff(f)), 1e-9))))      # smooth over ~0.8 kHz
    sm = np.convolve(d, np.ones(k) / k, mode="same") if k > 1 else d
    floor = float(np.median(d))
    win = (f >= nominal - search) & (f <= nominal + search)
    if win.sum() < 3:
        return None
    idx = np.where(win)[0]
    loc = [i for i in idx if 0 < i < len(sm) - 1 and sm[i] >= sm[i - 1] and sm[i] >= sm[i + 1]
           and sm[i] - floor >= BEACON_MIN_DB]
    if not loc:
        return None
    loc = sorted(loc, key=lambda i: -sm[i])[:40]
    best, best_score = None, -1e9
    for i in loc:
        shift = f[i] - nominal
        score = sm[i] - floor
        if _width_mhz(f, d, i) > 0.0018:                 # 2.4 kHz SSB voice, not the ~1 kHz BPSK beacon
            score -= 8.0
        for other in NB_BEACONS:
            if abs(other - NB_BEACON_MHZ) < 1e-6:
                continue
            at = other + shift
            if f[0] - 0.001 <= at <= f[-1] + 0.001:
                ps = _peak_snr(f, sm, floor, at)
                if ps is not None:
                    score += max(ps, 0.0) if ps >= BEACON_MIN_DB else -3.0   # a missing partner counts against
        score -= abs(shift) * 1000 * 0.02                # a little preference for the smaller error
        if score > best_score:
            best, best_score = i, score
    i = best
    snr = float(sm[i] - floor)
    near = np.abs(f - f[i]) <= 0.0015
    w = np.clip(10 ** ((d[near] - floor) / 10) - 1, 0, None)
    if w.sum() <= 0:
        return float(f[i]), snr
    return float((f[near] * w).sum() / w.sum()), snr


class RxBandWidget(W.QWidget):
    """Receive spectrum + waterfall aligned with the band plan above it (same x scale: bandplan.x(uplink))."""
    tune_requested = QtCore.pyqtSignal(float, int)        # downlink MHz, SR S/s
    nb_listen = QtCore.pyqtSignal(float)                  # v0.26.0: NB click = SDR receiver (SSB) on this DL
    scan_toggled = QtCore.pyqtSignal(bool)
    link_toggled = QtCore.pyqtSignal(bool)
    align_beacon = QtCore.pyqtSignal(float)              # v0.26.2: measured beacon MHz (NB): correct the LNB LO
    note = QtCore.pyqtSignal(str)                          # v0.28.2: a message for the log
    hovered = QtCore.pyqtSignal(object)                    # v0.63.0: MHz under the mouse (None = outside)

    def __init__(self, bandplan, parent=None):
        super().__init__(parent)
        self.bandplan = bandplan
        self.setMinimumHeight(118)
        self.setMaximumHeight(4000)                # v0.61.0 (the user): a taller window = a longer waterfall
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)          # v0.28.4: a click here takes the keyboard from the LO field
        self.view, self.low, self.high = "qo100", PAN_LOW, PAN_HIGH
        self.offset = DL_OFFSET
        self.freqs = pan_freqs()
        self.sweep_db = np.full(PAN_POINTS, np.nan)
        self.live = None                                  # (center MHz, span Hz, db array, time)
        self.rx = None                                    # (dl MHz, sr) of the RX, running or not
        self.rx_running = False
        self.sdr_marks = []                               # v0.26.2: SDR receivers (RX DSP MONITOR, SSTV...) and SSB TX
        self.message = T("The spectrum starts by itself (PLAY above) · click a signal to receive it")
        self.lnb_alert = ""                               # v0.56.0: warning drawn over the spectrum (LNB off?)
        self.scan_src = ""                                # receiver of the sweep (RTL, Pluto, SIM)
        self.live_src = ""                                # receiver of the RX monitor
        self.cursor_mhz = None                            # v0.63.0: linked cursor (also from the SDR band below)
        self.sdr_band = None                              # v0.63.0: (low, high) MHz of the SDR band shown below
        self.water = None
        self.water_t = 0.0                               # v0.66.0: time of the next row
        self.meter, self.live_rows = scroll_meter.ScrollMeter(), False
        self.scale = None
        self.sweep_t = 0.0                                # time of the last sweep cycle
        self.live_shift = None                            # dB from the live RX spectrum to the sweep scale
        self.scan = W.QToolButton(self)
        self.scan.setText("SCAN")
        self.scan.setCheckable(True)
        self.scan.setToolTip(T("Sweep the whole WB transponder with the RX receiver (stops the RX)"))
        self.scan.toggled.connect(self.scan_toggled.emit)
        self.link = W.QCheckBox("TX⇄RX", self)
        self.link.setToolTip(T("Linked: a click on a band plan slot also tunes the RX there, a click on a received "
                               "signal also sets the TX slot and SR (never while transmitting)"))
        self.link.toggled.connect(self.link_toggled.emit)
        self.scan.setGeometry(4, 26, 70, 24)
        self.scan.hide()                                  # v0.15.0: automatic, PLAY/STOP in the display bar
        self.link.setGeometry(4, 30, 92, 22)
        self.align = W.QToolButton(self)                  # v0.26.2: NB beacon alignment (LNB drift)
        self.align.setText(T("ALIGN"))
        self.align.setToolTip(T("Align the LNB on the NB beacons (BPSK 10489.750, CW 10489.500): found by itself "
                                "within +-120 kHz.\nManual: right click on a beacon in the spectrum."))
        self.align.setGeometry(4, 54, 70, 22)
        self.align.clicked.connect(self.align_auto)
        self.align.hide()
        self.beacon_note = ""
        self.nb_avg, self.nb_avg_n, self.nb_avg_t = None, 0, 0.0   # v0.28.2: NB average (beacons are constant, SSB comes and goes)

    def set_view(self, view, low=None, high=None):
        """WB (10490-10500) or NB (10489.5-10490.0) transponder, on the x scale of the band plan above.
        v0.28.0: or a band received directly (no LNB): low..high MHz of the band, same x scale as its band plan."""
        if low is None:
            view = view if view in VIEW_DL else "qo100"
            low, high = VIEW_DL[view]
        if view == self.view and (low, high) == (self.low, self.high):
            return
        self.view = view
        self.low, self.high = low, high
        self.offset = DL_OFFSET if view in VIEW_DL else 0.0
        self.freqs = np.linspace(self.low, self.high, PAN_POINTS)
        self.sweep_db = np.full(PAN_POINTS, np.nan)
        self.live, self.water, self.scale, self.sweep_t, self.live_shift = None, None, None, 0.0, None
        self.nb_avg, self.nb_avg_n, self.nb_avg_t = None, 0, 0.0
        self.align.setVisible(view == "qo100nb")
        self.link.setVisible(view == "qo100")              # TX<->RX slots: the WB grid only
        self.scan.setToolTip(T("Sweep the whole WB transponder with the RX receiver (stops the RX)") if view == "qo100"
                             else T("Spectrum of the NB transponder (receiving NB signals: a future version)"))
        self.update()

    def nb(self):
        return self.view == "qo100nb"

    def narrow(self):
        """Every view but the QO-100 WB: x scale of the band plan (bx), a click = the RX DSP MONITOR there."""
        return self.view != "qo100"

    def direct(self):
        return self.view not in VIEW_DL

    # --- geometry shared with the band plan ---------------------------------------------------------------
    def xd(self, dl):
        if self.narrow():
            return self.bandplan.bx(dl - self.offset)
        return self.bandplan.x(dl - DL_OFFSET)

    def dl_at(self, xpos):
        if self.narrow():
            lo, hi = self.low - self.offset, self.high - self.offset
            return lo + (xpos - 20) / max(1, self.bandplan.width() - 40) * (hi - lo) + self.offset
        from qo100_bandplan import UPLINK_MIN, UPLINK_MAX
        w = self.bandplan.width() - 145
        return UPLINK_MIN + (xpos - 100) / max(1, w) * (UPLINK_MAX - UPLINK_MIN) + DL_OFFSET

    def trace_h(self):
        """v0.63.0: a tall spectrum has a taller trace too (56 px up to 254 px of widget, then 22 %, max 130)."""
        return int(min(130, max(56, self.height() * .22)))

    def set_cursor(self, mhz):
        """v0.63.0: the same frequency marked in this spectrum and in the SDR band below."""
        if mhz != self.cursor_mhz:
            self.cursor_mhz = mhz
            self.update()

    def set_sdr_band(self, band):
        if band != self.sdr_band:
            self.sdr_band = band
            self.update()

    # --- data ----------------------------------------------------------------------------------------------
    def set_sweep(self, db, src=""):
        self.sweep_db = db
        self.sweep_t = time.time()
        if self.nb() and len(db) == len(self.freqs):
            self.avg_in(db)
        if src:
            self.scan_src = src
        self.message = ""
        self.add_row()
        self.update()

    def mismatch(self):
        """The sweep comes from another receiver than the RX: its signals may not reach the RX at all
        (e.g. the LNB on the RTL, the RX on the Pluto)."""
        if self.scan_src == "BATC":                      # the satellite itself, seen from Goonhilly: same signals
            return False
        return bool(self.scan_src and self.live_src and self.scan_src != self.live_src and np.isfinite(self.sweep_db).any())

    def set_live_source(self, name):
        if name != self.live_src:
            self.live_shift = None                        # another receiver: measure the level shift again
        self.live_src = name
        self.update()

    def set_live(self, center_mhz, span_hz, db):
        self.live = (center_mhz, span_hz, np.asarray(db, float), time.time())
        self.message = ""                                 # v0.63.0: signals on the screen: the hint goes away
        if self.nb():                                     # v0.28.4: the live band (RX DSP MONITOR) feeds the average too
            ldb = self.live[2]
            f = center_mhz + (np.arange(len(ldb)) - len(ldb) / 2) * span_hz / len(ldb) / 1e6
            sel = (self.freqs >= f[0]) & (self.freqs <= f[-1])
            row = np.full(len(self.freqs), np.nan)
            row[sel] = np.interp(self.freqs[sel], f, ldb)
            self.avg_in(row)
        self.live_rows = True
        self.add_row()
        self.live_rows = False
        self.update()

    def set_rx(self, dl, sr, running):
        self.rx, self.rx_running = (dl, sr), running
        if not running:
            self.live = None
        self.update()

    def avg_in(self, db):
        """NB average (linear power) of the traces actually received: beacons stay, SSB comes and goes.
        Values of different levels (sweep / live band) never mix: a new source restarts it (v0.28.4)."""
        lin = 10 ** (np.asarray(db, float) / 10)
        now = time.time()
        if self.nb_avg is None or len(self.nb_avg) != len(lin) or now - self.nb_avg_t > 5:
            self.nb_avg, self.nb_avg_n = lin, 1
        else:
            a = max(0.08, 1.0 / (self.nb_avg_n + 1))
            self.nb_avg = np.where(np.isfinite(lin), np.where(np.isfinite(self.nb_avg),
                                   self.nb_avg * (1 - a) + lin * a, lin), self.nb_avg)
            self.nb_avg_n += 1
        self.nb_avg_t = now

    def beacon(self):
        """The NB beacon in the spectrum being received (average of the last seconds), or None."""
        if not self.nb():
            return None
        if self.nb_avg is not None and self.nb_avg_n >= 3 and time.time() - self.nb_avg_t < 5:
            with np.errstate(divide="ignore", invalid="ignore"):
                return find_nb_beacon(self.freqs, 10 * np.log10(self.nb_avg))
        db, fresh = self.trace_fresh()
        if not fresh.any() and self.sweep_t and time.time() - self.sweep_t < 600:
            fresh = np.isfinite(db)                       # v0.28.2: a stopped (grey) spectrum is still good for this
        return find_nb_beacon(self.freqs, np.where(fresh, db, np.nan))

    def align_auto(self):
        hit = self.beacon()
        if hit is None:
            self.beacon_note = T("NB beacon not found: press PLAY, or right click on the beacon to align by hand") + \
                " · " + T("Out of the screen? Tools > Frequency alignment")
            self.note.emit(self.beacon_note)
            self.update()
            return
        self.align_beacon.emit(hit[0])

    def shift_trace(self, err_mhz):
        """v0.28.2: after an LO correction the old trace is moved by -err; v0.28.4: the average and the live band
        (taken with the old LO) are dropped: the next measurement starts from the receiver with the new LO."""
        self.sweep_db = np.interp(self.freqs + err_mhz, self.freqs, self.sweep_db, left=np.nan, right=np.nan)
        self.nb_avg, self.nb_avg_n, self.nb_avg_t = None, 0, 0.0
        self.live = None
        self.water = None
        self.update()

    def contextMenuEvent(self, event):
        """v0.28.2: manual alignment in the NB: right click on a beacon -> 'this is the BPSK / CW beacon'."""
        x = event.pos().x()
        if not self.nb() or not (self.xd(self.low) <= x <= self.xd(self.high)):
            return super().contextMenuEvent(event)
        f = self.dl_at(x)
        db, fresh = self.trace_fresh()
        if not fresh.any():
            fresh = np.isfinite(db)
        menu = W.QMenu(self)
        acts = {}
        for name, nominal in ((T("This is the BPSK beacon (10489.750): align the LNB here"), NB_BEACON_MHZ),
                              (T("This is the lower CW beacon (10489.500): align the LNB here"), NB_BEACONS[0]),
                              (T("This is the upper beacon (10490.000): align the LNB here"), NB_BEACONS[2])):
            acts[menu.addAction(name)] = nominal
        chosen = menu.exec_(event.globalPos())
        if chosen in acts:
            nominal = acts[chosen]
            sel = np.abs(self.freqs - f) <= 0.003
            vals = np.where(fresh & sel, db, np.nan)
            seen = f
            if np.isfinite(vals).any():                   # the peak near the click, power-weighted
                i = int(np.nanargmax(vals))
                near = np.abs(self.freqs - self.freqs[i]) <= 0.0015
                w = np.clip(10 ** ((np.nan_to_num(db[near], nan=-200) - np.nanmax(vals)) / 10), 0, None)
                seen = float((self.freqs[near] * w).sum() / w.sum()) if w.sum() > 0 else float(self.freqs[i])
            self.align_beacon.emit(seen - nominal + NB_BEACON_MHZ)   # as if it were the middle beacon
        event.accept()

    def set_sdr_marks(self, marks):
        """v0.26.2: where the SDR windows listen and transmit: [{"kind": "rx", "dial", "mode", "band", "view_half",
        "follow_half", "owner"} | {"kind": "tx", "dl", "side", "on_air", "owner"}] (downlink MHz)."""
        if marks != self.sdr_marks:
            self.sdr_marks = marks
            self.update()

    def paint_sdr_marks(self, p, top, trace_h):
        bottom = self.height() - 4
        p.setFont(QtGui.QFont("Sans Serif", 8, QtGui.QFont.Bold))
        for m in self.sdr_marks:
            if m["kind"] == "own":                                # v0.69.0: my own signal during the TX
                import own_window
                own_window.paint_mark(self, p, m, top, top + trace_h)
                continue
            if m["kind"] == "tx":
                f = m["dl"]
                if not self.low <= f <= self.high:
                    continue
                side = m.get("side")
                if side == "LSB":
                    lo, hi = f - 3e-3, f - 3e-4
                elif side == "CW":                                # v0.42.1: the carrier, ±250 Hz
                    lo, hi = f - 2.5e-4, f + 2.5e-4
                elif side in ("AM", "FM"):
                    lo, hi = f - 4e-3, f + 4e-3
                else:
                    lo, hi = f + 3e-4, f + 3e-3
                col = QtGui.QColor(255, 52, 38)
                p.fillRect(QtCore.QRectF(self.xd(lo), top, max(2.0, self.xd(hi) - self.xd(lo)), trace_h),
                           QtGui.QColor(255, 52, 38, 110 if m.get("on_air") else 45))
                pen = QtGui.QPen(col, 1.5)
                if not m.get("on_air"):
                    pen.setStyle(QtCore.Qt.DashLine)
                p.setPen(pen)
                p.drawLine(QtCore.QPointF(self.xd(f), top), QtCore.QPointF(self.xd(f), bottom))
                p.setPen(col)
                p.drawText(QtCore.QPointF(self.xd(f) + 4, bottom - 4),
                           ("TX ON AIR " if m.get("on_air") else "TX ") + f"{m.get('side', '')} {f - self.offset:.4f}")
                continue
            f, mode = m["dial"], m.get("mode", "USB")
            b0, b1 = m.get("band", (300.0, 3000.0))
            if not self.low - 0.05 <= f <= self.high + 0.05:
                continue
            half = m.get("view_half") or 15e3
            span = QtCore.QRectF(self.xd(f - half / 1e6), top, self.xd(f + half / 1e6) - self.xd(f - half / 1e6),
                                 bottom - top)
            p.fillRect(span, QtGui.QColor(255, 255, 255, 18))     # what the SDR window shows
            p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 120), 1, QtCore.Qt.DashLine))
            p.drawRect(span)
            fh = m.get("follow_half")
            if fh:                                                 # RX DSP MONITOR: where the signal is followed
                p.setPen(QtGui.QPen(QtGui.QColor(255, 210, 60, 170), 1))
                for e in (f - fh / 1e6, f + fh / 1e6):
                    p.drawLine(QtCore.QPointF(self.xd(e), top), QtCore.QPointF(self.xd(e), top + trace_h))
            if mode == "LSB":
                lo, hi = f - b1 / 1e6, f - b0 / 1e6
            elif mode == "FM":
                lo, hi = f - b1 / 1e6, f + b1 / 1e6
            else:
                lo, hi = f + b0 / 1e6, f + b1 / 1e6
            p.fillRect(QtCore.QRectF(self.xd(lo), top, max(2.0, self.xd(hi) - self.xd(lo)), bottom - top),
                       QtGui.QColor(50, 255, 110, 70))            # passband (green, as the window)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 60, 60), 1.5))
            p.drawLine(QtCore.QPointF(self.xd(f), top), QtCore.QPointF(self.xd(f), bottom))
            p.setPen(QtGui.QColor("#32ff6e"))
            p.drawText(QtCore.QPointF(min(self.xd(f) + 4, self.width() - 230), top + 12),
                       f"{m.get('owner', 'SDR')} {mode} {f:.4f}")
        p.setFont(QtGui.QFont("Sans Serif", 9))

    def sweep_fresh(self):
        return time.time() - self.sweep_t < STALE_S

    def trace(self):
        return self.trace_fresh()[0]

    def trace_fresh(self):
        """Sweep trace with the live RX part laid over it, and which points are current: the live part always,
        the sweep only while it is being renewed (an old sweep is history, not signals on the air now).
        The live spectrum (already cut to the flat part of the receiver filter) is put on the sweep scale with a
        level shift measured while the sweep is fresh and then held (same receiver, same gain: the shift is a
        constant), so an old sweep never pulls the live levels up or down."""
        db = self.sweep_db.copy()
        fresh = np.full(len(db), self.sweep_fresh())
        live = self.live
        if live and time.time() - live[3] < 2:
            c, span, ldb, _t = live
            f = c + (np.arange(len(ldb)) - len(ldb) / 2) * span / len(ldb) / 1e6
            sel = (self.freqs >= c - span * .5e-6) & (self.freqs <= c + span * .5e-6)
            if sel.any():
                vals = np.interp(self.freqs[sel], f, ldb)
                grid = self.freqs[1] - self.freqs[0]
                if grid > 3 * (f[1] - f[0]):              # v0.63.0: points wider than the FFT bins (10 MHz view of a
                    e = np.searchsorted(f, self.freqs[sel] - grid / 2)     # 4.8 MS/s band): the strongest bin of
                    vals = np.maximum.reduceat(ldb, np.minimum(e, len(ldb) - 1))   # each, narrow signals were lost
                old = db[sel]
                good = np.isfinite(old)
                if self.sweep_fresh() and good.sum() > 10:
                    shift = float(np.percentile(old[good], 10) - np.percentile(vals, 10))
                    self.live_shift = shift if self.live_shift is None else self.live_shift * .8 + shift * .2
                elif self.live_shift is None:
                    others = db[~sel]
                    self.live_shift = (float(np.nanpercentile(others, 30) - np.percentile(vals, 30))
                                       if np.isfinite(others).sum() > 10 else 0.0)
                db[sel] = vals + self.live_shift
                fresh[sel] = True
        return db, fresh

    def add_row(self):
        now = time.time()
        # v0.66.0: fixed beat of 4 rows per second with some tolerance: a row arriving a few ms early was thrown away
        # (2.6 rows per second, irregular, with the live band of an SDR)
        if now < self.water_t - 1.5 * ROW_S:              # (two rows together when the GUI was late: both kept)
            return
        self.water_t = max(self.water_t, now - ROW_S) + ROW_S
        db, fresh = self.trace_fresh()
        if not np.isfinite(db).any() or not fresh.any():
            return
        x0, x1 = int(self.xd(self.low)), int(self.xd(self.high))
        w = max(16, x1 - x0)
        h = max(8, self.height() - self.trace_h() - 8)
        fill = np.where(np.isfinite(db), db, np.nanmin(db))
        lo, hi = self.levels(fill)
        idx = np.clip((np.interp(np.linspace(0, len(fill) - 1, w), np.arange(len(fill)), fill) - lo) /
                      max(hi - lo, 1e-6) * 255, 0, 255).astype(np.uint8)
        live_px = np.interp(np.linspace(0, len(fresh) - 1, w), np.arange(len(fresh)), fresh.astype(float)) > .5
        px = np.where(live_px, water_lut()[idx], DARK_PX).astype(np.uint32)     # old sweep: no fake signal lines
        self.meter.add(1, 1 / ROW_S if self.live_rows else None)     # a scan has no fixed rhythm
        raw = px.tobytes()                                # (kept alive while QImage uses it)
        row = QtGui.QImage(raw, w, 1, w * 4, QtGui.QImage.Format_RGB32).copy()
        if self.water is None or self.water.width() != w or self.water.height() != h:
            new = QtGui.QImage(w, h, QtGui.QImage.Format_RGB32)
            new.fill(QtGui.QColor("#05080c"))
            if self.water is not None:              # v0.61.0: a resize keeps the history (one row = 0.25 s)
                old = self.water.scaled(w, self.water.height(), QtCore.Qt.IgnoreAspectRatio)
                qp = QtGui.QPainter(new)
                qp.drawImage(0, 0, old, 0, 0, w, min(h, old.height()))
                qp.end()
            self.water = new
        p = QtGui.QPainter(self.water)
        p.drawImage(0, 1, self.water.copy(0, 0, w, h - 1))
        p.drawImage(0, 0, row)
        p.end()

    def levels(self, db):
        lo, hi = float(np.percentile(db, 10)) - 2, float(np.max(db)) + 3
        if self.scale is None:
            self.scale = [lo, hi]
        else:                                            # smooth the scale so the trace does not jump
            self.scale = [self.scale[0] * .8 + lo * .2, self.scale[1] * .8 + hi * .2]
        return self.scale

    # --- drawing -------------------------------------------------------------------------------------------
    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        bp = self.bandplan
        p.fillRect(self.rect(), bp.color("#f1f5f8"))
        x0, x1 = self.xd(self.low), self.xd(self.high)
        top, trace_h = 4, self.trace_h()
        plot = QtCore.QRectF(x0, top, x1 - x0, trace_h)
        p.fillRect(QtCore.QRectF(x0, top, x1 - x0, self.height() - top - 4), QtGui.QColor("#05080c"))
        p.setPen(bp.color("#526573"))
        p.setFont(QtGui.QFont("Sans Serif", 9))
        p.drawText(QtCore.QRectF(4, 4, 92, 18), QtCore.Qt.AlignLeft, "RX" if self.direct() else T("RX DL"))
        # MHz lines at the same x as the band plan
        p.setPen(QtGui.QPen(QtGui.QColor("#1e3a50"), 1))
        step = (self.high - self.low) / 10 if self.narrow() else 1.0
        for k in range(11):
            xx = self.xd(self.low + k * step)
            p.drawLine(QtCore.QPointF(xx, top), QtCore.QPointF(xx, top + trace_h))
        # TX slot (green) and RX tuning (cyan)
        if bp.view == "qo100" and abs(bp.frequency + DL_OFFSET - (PAN_LOW + PAN_HIGH) / 2) < 6:
            half = bp.baud * 1.35 / 2e6
            tx = bp.frequency + DL_OFFSET
            p.fillRect(QtCore.QRectF(self.xd(tx - half), top, self.xd(tx + half) - self.xd(tx - half), trace_h),
                       QtGui.QColor(24, 160, 100, 60))
        if self.rx and self.low <= self.rx[0] <= self.high:
            dl, sr = self.rx
            half = sr * 1.35 / 2e6
            p.fillRect(QtCore.QRectF(self.xd(dl - half), top, self.xd(dl + half) - self.xd(dl - half), trace_h),
                       QtGui.QColor(55, 190, 255, 55 if self.rx_running else 30))
            p.setPen(QtGui.QPen(QtGui.QColor("#37beff"), 1.5))
            p.drawLine(QtCore.QPointF(self.xd(dl), top), QtCore.QPointF(self.xd(dl), self.height() - 4))
        db, fresh = self.trace_fresh()
        if np.isfinite(db).any():
            fill = np.where(np.isfinite(db), db, np.nan)
            lo, hi = self.scale or self.levels(np.nan_to_num(fill, nan=np.nanmin(fill)))
            # v0.26.2: x by a linear map of the frequency (the band plan scale is linear) and runs drawn as
            # polylines without antialiasing: the point-by-point path took ~35 ms per repaint at 2560 px
            xa, xb = self.xd(self.freqs[0]), self.xd(self.freqs[-1])
            xs = xa + (self.freqs - self.freqs[0]) / max(self.freqs[-1] - self.freqs[0], 1e-12) * (xb - xa)
            ys = top + trace_h - np.clip((fill - lo) / max(hi - lo, 1e-6), 0, 1) * (trace_h - 4)
            step = max(1, int(len(xs) / max(1.0, abs(xb - xa))))
            p.setRenderHint(QtGui.QPainter.Antialiasing, False)
            for want, color in ((False, "#3a4852"), (True, "#6f7f8a" if self.mismatch() else "#3cdc78")):
                ok = np.isfinite(fill) & (np.asarray(fresh, bool) == want)
                if not ok.any():
                    continue
                p.setPen(QtGui.QPen(QtGui.QColor(color), 1))
                edges = np.flatnonzero(np.diff(np.concatenate([[0], ok.astype(np.int8), [0]])))
                for r0, r1 in zip(edges[0::2], edges[1::2]):
                    xr, yr = xs[r0:r1:step].tolist(), ys[r0:r1:step].tolist()
                    if len(xr) > 1:
                        p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(u, v) for u, v in zip(xr, yr)]))
            p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        if self.water is not None:
            p.drawImage(QtCore.QRectF(x0, top + trace_h + 2, x1 - x0, self.height() - top - trace_h - 6), self.water)
        scroll_meter.paint(p, x1 - 4, top + trace_h + 6, self.meter)       # v0.66.0
        if self.nb():                                     # v0.26.2: beacon position and LNB error
            hit = self.beacon()
            p.setFont(QtGui.QFont("Sans Serif", 8, QtGui.QFont.Bold))
            if hit is not None:
                err = (hit[0] - NB_BEACON_MHZ) * 1e6
                xb = self.xd(hit[0])
                p.setPen(QtGui.QPen(QtGui.QColor(255, 176, 32), 1, QtCore.Qt.DotLine))
                p.drawLine(QtCore.QPointF(xb, top), QtCore.QPointF(xb, top + trace_h))
                p.setPen(QtGui.QColor(255, 176, 32) if abs(err) > 300 else QtGui.QColor("#32ff6e"))
                p.drawText(QtCore.QPointF(4, top + trace_h + 40), f"BEACON {err:+.0f} Hz")
            elif self.beacon_note:
                p.setPen(QtGui.QColor(255, 176, 32))
                p.drawText(QtCore.QRectF(x0 + 6, top + 2, 600, 14), QtCore.Qt.AlignLeft, self.beacon_note)
            p.setFont(QtGui.QFont("Sans Serif", 9))
        if self.sdr_marks:
            p.save()
            p.setClipRect(QtCore.QRectF(x0, 0, x1 - x0, self.height()))
            self.paint_sdr_marks(p, top, trace_h)
            p.restore()
        if self.sdr_band:                                 # v0.63.0: which part of this view the SDR band below shows
            sdr_band.paint_shared(p, self, top, self.height() - 4)
        if self.scan_src:
            p.setFont(QtGui.QFont("Sans Serif", 8, QtGui.QFont.Bold))
            right = min(x1, self.width()) - 6
            box = QtCore.QRectF(right - 520, top + 1, 520, 14)
            if self.mismatch():
                p.setPen(QtGui.QColor("#ffb020"))
                p.drawText(box, QtCore.Qt.AlignRight, T("SCAN with {a} · RX with {b}: different receivers")
                           .format(a=self.scan_src, b=self.live_src))
            elif not self.sweep_fresh() and self.sweep_t:
                p.setPen(QtGui.QColor("#ffb020"))
                age = int(time.time() - self.sweep_t)
                age_txt = f"{age} s" if age < 120 else f"{age // 60} min"
                p.drawText(box, QtCore.Qt.AlignRight, T("Grey = spectrum of {age} ago (scan stopped) · PLAY to renew it")
                           .format(age=age_txt))
            else:
                p.setPen(QtGui.QColor("#6f8696"))
                p.drawText(box, QtCore.Qt.AlignRight, T("BATC online · Goonhilly") if self.scan_src == "BATC"
                           else "SCAN " + self.scan_src)
            p.setFont(QtGui.QFont("Sans Serif", 9))
        if self.message:
            p.setPen(QtGui.QColor("#9fb4c2"))
            p.drawText(plot, QtCore.Qt.AlignCenter, self.message)
        if getattr(self, "lnb_alert", ""):               # v0.56.0: the BATC sees it, our receiver does not
            p.setFont(QtGui.QFont("Sans Serif", 10, QtGui.QFont.Bold))
            fm = p.fontMetrics()
            w = fm.horizontalAdvance(self.lnb_alert) + 24
            box = QtCore.QRectF(plot.center().x() - w / 2, plot.top() + 18, w, fm.height() + 10)
            p.setPen(QtGui.QPen(QtGui.QColor("#ff5a3c"), 1.5))
            p.setBrush(QtGui.QColor(40, 10, 6, 225))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QtGui.QColor("#ffd0c0"))
            p.drawText(box, QtCore.Qt.AlignCenter, self.lnb_alert)
            p.setBrush(QtCore.Qt.NoBrush)
            p.setFont(QtGui.QFont("Sans Serif", 9))
        if self.rx and self.low <= self.rx[0] <= self.high:
            p.setPen(QtGui.QColor("#37beff"))
            p.setFont(QtGui.QFont("Sans Serif", 8))
            p.drawText(QtCore.QRectF(4, 82, 94, 32), QtCore.Qt.AlignLeft | QtCore.Qt.TextWordWrap,
                       f"RX {self.rx[0]:.3f}\n{self.rx[1] / 1000:g} kS")
        if self.sdr_band and self.cursor_mhz is not None and self.low <= self.cursor_mhz <= self.high:
            sdr_band.paint_cursor(p, self.xd(self.cursor_mhz), top, self.height() - 4, x1, self.cursor_mhz)

    # --- mouse ---------------------------------------------------------------------------------------------
    def mousePressEvent(self, event):
        x = event.pos().x()
        if event.button() == QtCore.Qt.LeftButton and self.xd(self.low) <= x <= self.xd(self.high) and self.nb() \
                and event.modifiers() & QtCore.Qt.ShiftModifier:
            f = self.dl_at(x)                             # v0.26.2: manual alignment: "this is the beacon"
            db, fresh = self.trace_fresh()
            hit = find_nb_beacon(self.freqs, np.where(fresh, db, np.nan), nominal=f, search=0.002)
            self.align_beacon.emit(hit[0] if hit else f)
            event.accept()
            return
        if event.button() == QtCore.Qt.LeftButton and self.xd(self.low) <= x <= self.xd(self.high) and self.narrow() \
                and not (getattr(self, "click_datv", False) and not self.nb()):   # v0.30.0: DATV TROPO tunes the RX
            f = self.dl_at(x)                             # v0.26.0: the NB SDR receiver (USB) on the click
            self.nb_listen.emit(round(f, 4))
            event.accept()
            return
        if event.button() == QtCore.Qt.LeftButton and self.xd(self.low) <= x <= self.xd(self.high):
            f = self.dl_at(x)
            hit = detect_signal(self.freqs, self.trace(), f)
            if hit:
                self.tune_requested.emit(round(hit[0], 3), int(hit[1]))
            else:
                sr = self.rx[1] if self.rx else 333000
                self.tune_requested.emit(round(f * 4) / 4 if sr >= 1000000 else round(f * 1000) / 1000, int(sr))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        x = event.pos().x()
        if self.xd(self.low) <= x <= self.xd(self.high):
            self.setCursor(QtCore.Qt.CrossCursor)
            f = self.dl_at(x)
            self.hovered.emit(f)
            if self.nb():
                W.QToolTip.showText(event.globalPos(), f"DL {f:.4f} MHz · UL {f - DL_OFFSET:.4f} MHz\n" +
                                    T("click: listen with the NB SDR receiver (SSB / CW)"), self)
                return super().mouseMoveEvent(event)
            if self.direct():
                W.QToolTip.showText(event.globalPos(), f"{f:.4f} MHz\n" + T("click: listen with the RX DSP MONITOR"), self)
                return super().mouseMoveEvent(event)
            hit = detect_signal(self.freqs, self.trace(), f)
            tip = f"DL {f:.3f} MHz"
            if hit:
                tip += "\n" + T("Signal") + f" {hit[0]:.3f} MHz · {hit[1] / 1000:g} kS — " + T("click to receive")
            W.QToolTip.showText(event.globalPos(), tip, self)
        else:
            self.unsetCursor()
            self.hovered.emit(None)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hovered.emit(None)
        super().leaveEvent(event)
