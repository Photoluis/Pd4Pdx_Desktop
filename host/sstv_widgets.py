"""Widgets of the SSTV station: audio spectrum + waterfall in the Pd4Pdx style (green RX, red TX) and a small
audio player (push mode) that feeds a scope while it plays."""
import numpy as np
import scroll_meter
from qt import QtCore, QtGui
from qt import QtWidgets as W
import qt_audio as M

import sstv

try:
    from i18n import T
except Exception:
    def T(text):
        return text


def _water_lut():
    """Same colours as the RX monitor waterfall (dark blue -> cyan -> green -> yellow -> red)."""
    try:
        import tx_preview
        return tx_preview.WATER_LUT
    except Exception:
        stops = [(0, (0, 0, 40)), (.35, (0, 80, 200)), (.6, (0, 200, 200)), (.8, (220, 230, 40)), (1, (255, 40, 20))]
        lut = []
        for i in range(256):
            x = i / 255
            for (x0, c0), (x1, c1) in zip(stops, stops[1:]):
                if x <= x1:
                    k = (x - x0) / (x1 - x0)
                    r, g, b = (int(c0[j] + (c1[j] - c0[j]) * k) for j in range(3))
                    lut.append(QtGui.qRgb(r, g, b))
                    break
        return lut


MARKERS = [(1200, "SYNC"), (1500, T("black")), (1900, "VIS"), (2300, T("white"))]


class AudioScope(W.QWidget):
    """Audio spectrum (0..fmax) over its waterfall; markers of the SSTV tones. feed(samples at FS)."""
    NFFT = 1024
    HOP = 480                       # 40 ms per waterfall row
    ROWS = 220

    def __init__(self, color="#32ff6e", title="", fs=sstv.FS, fmax=3000, parent=None):
        super().__init__(parent)
        self.color = QtGui.QColor(color)
        self.title = title
        self.fs, self.fmax = fs, fmax
        self.bins = int(fmax / (fs / self.NFFT))
        self.win = np.hanning(self.NFFT).astype(np.float32)
        self.buf = np.zeros(0, np.float32)
        self.db = None
        self.avg = None                                   # linear power, ~1 s average (S/N)
        self.water = np.zeros((self.ROWS, self.bins), np.uint8)
        self.lo, self.hi = -90.0, -20.0
        self.lut = _water_lut()
        self.message = ""
        self.setMinimumSize(260, 200)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def clear(self, message=""):
        self.buf = np.zeros(0, np.float32)
        self.db, self.avg = None, None
        self.water[:] = 0
        self.message = message
        self.update()

    def feed(self, x):
        self.buf = np.concatenate([self.buf, np.asarray(x, np.float32)])[-(self.NFFT + 20 * self.HOP):]
        rows = 0
        while len(self.buf) >= self.NFFT + self.HOP:
            seg = self.buf[:self.NFFT] * self.win
            self.buf = self.buf[self.HOP:]
            p = np.abs(np.fft.rfft(seg)[:self.bins]) ** 2 / self.NFFT + 1e-12
            self.avg = p if self.avg is None else .96 * self.avg + .04 * p
            db = 10 * np.log10(p)
            self.db = db if self.db is None else .5 * self.db + .5 * db
            lo, hi = float(np.percentile(db, 15)) - 3, float(np.max(db)) + 3
            self.lo += .1 * (lo - self.lo)
            self.hi += .1 * (max(hi, self.lo + 30) - self.hi)
            row = np.clip((db - self.lo) / max(self.hi - self.lo, 1) * 255, 0, 255).astype(np.uint8)
            self.water = np.roll(self.water, 1, 0)
            self.water[0] = row
            rows += 1
        if rows:
            self.message = ""
            self.update()

    def snr_db(self):
        """S/N of an SSTV signal: power in 1100..2350 Hz over the noise density of 2500..2900 Hz (~1 s)."""
        if self.avg is None:
            return None
        f = np.arange(self.bins) * self.fs / self.NFFT
        sig, noise = self.avg[(f >= 1100) & (f <= 2350)], self.avg[(f >= 2500) & (f <= 2900)]
        if not len(noise):
            return None
        n = float(np.median(noise))
        s = float(np.sum(sig)) - n * len(sig)
        if n <= 0 or s <= 0.2 * n * len(sig):             # v0.48.1: noise only (white noise reads ~-10 dB; was "-117 dB")
            return None
        return 10 * np.log10(s / (n * len(sig)))

    def x_of(self, hz, w):
        return hz / self.fmax * w

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        r = self.rect()
        p.fillRect(r, QtGui.QColor("#05080c"))
        w, h = r.width(), r.height()
        top = int(h * .42)
        small = QtGui.QFont("Sans Serif")
        small.setPixelSize(max(10, min(13, w // 60)))
        p.setFont(small)
        grid = QtGui.QColor(40, 70, 90)
        p.setPen(grid)
        for k in range(1, 4):
            p.drawLine(0, top * k // 4, w, top * k // 4)
        for hz in range(500, self.fmax, 500):
            x = int(self.x_of(hz, w))
            p.setPen(grid)
            p.drawLine(x, 14, x, top)
            p.setPen(QtGui.QColor("#788c96"))
            p.drawText(x + 2, top - 3, f"{hz}")
        for hz, name in MARKERS:                       # SSTV tones
            x = int(self.x_of(hz, w))
            pen = QtGui.QPen(QtGui.QColor(255, 176, 32, 150), 1, QtCore.Qt.DashLine)
            p.setPen(pen)
            p.drawLine(x, 14, x, top)
            p.setPen(QtGui.QColor("#ffb020"))
            p.drawText(x + 2, 12, name)
        if self.title:
            p.setPen(self.color)
            p.drawText(QtCore.QRect(0, 0, w - 4, 14), QtCore.Qt.AlignRight, self.title)
        if self.db is not None:
            xs = np.linspace(0, w, len(self.db))
            ys = top - np.clip((self.db - self.lo) / max(self.hi - self.lo, 1), 0, 1) * (top - 16)
            path = QtGui.QPainterPath(QtCore.QPointF(0, top))
            for x, y in zip(xs, ys):
                path.lineTo(float(x), float(y))
            path.lineTo(w, top)
            fill = QtGui.QColor(self.color)
            fill.setAlpha(60)
            p.fillPath(path, fill)
            p.setPen(QtGui.QPen(self.color, 1))
            poly = QtGui.QPolygonF([QtCore.QPointF(float(x), float(y)) for x, y in zip(xs, ys)])
            p.drawPolyline(poly)
        img = QtGui.QImage(self.water.data, self.bins, self.ROWS, self.bins, QtGui.QImage.Format_Indexed8)
        img.setColorTable(self.lut)
        p.drawImage(QtCore.QRect(0, top + 1, w, h - top - 1), img)
        if self.message:
            p.setPen(QtGui.QColor("#788c96"))
            p.drawText(QtCore.QRect(0, top, w, h - top), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap,
                       self.message)


class AudioPlayer(QtCore.QObject):
    """Plays float samples (at FS) on an audio output; every block written also goes to `tap` (scope, decoder)."""
    finished = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.out = self.io = None
        self.x, self.pos = None, 0
        self.tap = None
        self.volume = 1.0
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.pump)

    @staticmethod
    def devices():
        return M.QAudioDeviceInfo.availableDevices(M.QAudio.AudioOutput)

    def play(self, x, device=None, tap=None, start=0):
        self.stop()
        device = device or M.QAudioDeviceInfo.defaultOutputDevice()
        fmt = M.QAudioFormat()
        fmt.setSampleRate(sstv.FS)
        fmt.setChannelCount(1)
        fmt.setSampleSize(16)
        fmt.setCodec("audio/pcm")
        fmt.setByteOrder(M.QAudioFormat.LittleEndian)
        fmt.setSampleType(M.QAudioFormat.SignedInt)
        if not device.isFormatSupported(fmt):
            fmt = device.nearestFormat(fmt)
        self.fmt = fmt
        self.out = M.QAudioOutput(device, fmt, self)
        self.out.setBufferSize(int(fmt.sampleRate() * fmt.channelCount() * fmt.sampleSize() // 8 * .25))
        self.out.setVolume(self.volume)
        self.io = self.out.start()
        self.x, self.pos, self.tap = np.asarray(x, np.float32), int(start), tap
        self.timer.start()

    def playing(self):
        return self.x is not None

    def progress(self):
        """(seconds heard, total): the samples written minus what still waits in the output buffer."""
        if self.x is None:
            return 0.0, 0.0
        queued = 0.0
        if self.out is not None:
            f = self.fmt
            bps = f.sampleRate() * f.channelCount() * f.sampleSize() // 8
            queued = max(0, self.out.bufferSize() - self.out.bytesFree()) / max(1, bps)
        return max(0.0, self.pos / sstv.FS - queued), len(self.x) / sstv.FS

    def set_volume(self, v):
        self.volume = v
        if self.out is not None:
            self.out.setVolume(v)

    def pump(self):
        if self.out is None or self.x is None:
            return
        f = self.fmt
        bpf = f.channelCount() * f.sampleSize() // 8                # bytes per output frame
        free = self.out.bytesFree() // bpf                            # output frames
        n = int(free * sstv.FS / f.sampleRate())
        if n <= 0:
            return
        chunk = self.x[self.pos:self.pos + n]
        self.pos += len(chunk)
        if len(chunk):
            if self.tap is not None:
                self.tap(chunk)
            y = sstv.resample(chunk, sstv.FS, f.sampleRate()) if f.sampleRate() != sstv.FS else chunk
            y = np.repeat(y[:, None], f.channelCount(), 1).ravel()
            if f.sampleType() == M.QAudioFormat.Float:
                data = y.astype("<f4").tobytes()
            elif f.sampleSize() == 16:
                data = (np.clip(y, -1, 1) * 32767).astype("<i2").tobytes()
            elif f.sampleSize() == 32:
                data = (np.clip(y, -1, 1) * 2 ** 31 * .999).astype("<i4").tobytes()
            else:
                data = ((np.clip(y, -1, 1) * 127) + 128).astype(np.uint8).tobytes()
            self.io.write(data)
        if self.pos >= len(self.x) and self.out.bytesFree() >= self.out.bufferSize() * .9:
            self.stop()
            self.finished.emit()

    def stop(self):
        self.timer.stop()
        if self.out is not None:
            self.out.stop()
        self.out = self.io = None
        self.x = None


# v0.57.0: mouse wheel fine tuning, chosen in Settings → General (QSettings wheel_step_hz, wheel_accel).
# Ctrl = step / 10 (min 1 Hz), Shift = step x 10. Acceleration: notches turned fast (< 80 ms apart) count more,
# up to x10, so a quick spin crosses kHz while a slow notch stays fine.
WHEEL = {"step": 50, "accel": True}
WHEEL_STEPS = [1, 5, 10, 25, 50, 100, 250, 500, 1000]
_wheel_state = {"t": 0.0, "n": 0}


def set_wheel(step_hz=None, accel=None):
    if step_hz:
        WHEEL["step"] = max(1, int(step_hz))
    if accel is not None:
        WHEEL["accel"] = bool(accel)


def wheel_step(mods, delta, now=None):
    """Signed Hz for one wheel event (delta = angleDelta, 120 = one notch; high resolution wheels give less)."""
    import time as _t
    now = _t.monotonic() if now is None else now
    step = WHEEL["step"]
    if mods & QtCore.Qt.ControlModifier:
        step = max(1, step // 10)
    elif mods & QtCore.Qt.ShiftModifier:
        step *= 10
    notches = delta / 120.0
    if abs(notches) < 1:
        notches = 1.0 if delta > 0 else -1.0
    mult = 1
    if WHEEL["accel"]:
        st = _wheel_state
        st["n"] = st["n"] + 1 if now - st["t"] < 0.08 else 0
        st["t"] = now
        mult = min(10, 1 + st["n"] // 3)
    return notches * step * mult


class RfScope(W.QWidget):
    """RF view of the demodulator channel (complex IQ at `rate`, dial in the middle): spectrum over waterfall,
    the audio passband shaded, kHz of the downlink. Click on a signal = tune it (SSB: the click lands at 1700 Hz of
    audio, the middle of an SSTV signal); wheel = +-10 Hz (Ctrl 1 Hz, Shift 100 Hz)."""
    tune = QtCore.pyqtSignal(float)               # new dial in MHz
    NFFT = 2048
    ROWS = 120
    SPAN = 30e3
    CW_SPAN = 6e3                                 # v0.38.2: CW = 6 kHz wide view, the narrow filter well visible
    CW_TONE, CW_BW = 700.0, 500.0                 # tone of the CW receiver and its filter (Hz)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rate = 48e3
        self.dial = 0.0
        self.mode = "USB"
        self.buf = np.zeros(0, np.complex64)
        self.db = None
        self.water = None
        self.lo, self.hi = -100.0, -40.0
        self.lut = _water_lut()
        self.win = np.hanning(self.NFFT).astype(np.float32)
        self.meter = scroll_meter.ScrollMeter()        # v0.66.0
        self.message = ""
        self.setMinimumSize(260, 150)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.setToolTip(T("Click on a signal to tune it · wheel ±10 Hz (Ctrl 1 Hz, Shift 100 Hz)"))

    @property
    def span(self):
        return self.CW_SPAN if self.mode == "CW" else self.SPAN

    def setup(self, rate, dial_mhz, mode):
        if mode != self.mode and "CW" in (mode, self.mode):
            self.db, self.water = None, None          # other zoom: the old rows do not fit
        if rate != self.rate:
            self.buf, self.db, self.water = np.zeros(0, np.complex64), None, None
        self.rate, self.dial, self.mode = rate, dial_mhz, mode
        self.update()

    def bins(self):
        n = int(self.span / (self.rate / self.NFFT))
        return n - n % 2

    def feed(self, x):
        if len(x) == 0:
            return
        self.buf = np.concatenate([self.buf, x])[-self.NFFT * 6:]
        nb = self.bins()
        if self.water is None or self.water.shape[1] != nb:
            self.water = np.zeros((self.ROWS, nb), np.uint8)
        hop = self.NFFT
        rows = len(self.buf) // hop
        if rows:
            self.meter.add(rows, self.rate / hop)
        while len(self.buf) >= self.NFFT:
            seg = self.buf[:self.NFFT] * self.win
            self.buf = self.buf[hop:]
            p = np.fft.fftshift(np.abs(np.fft.fft(seg)) ** 2) / self.NFFT + 1e-14
            c = self.NFFT // 2
            db = 10 * np.log10(p[c - nb // 2:c + nb // 2])
            self.db = db if self.db is None else .6 * self.db + .4 * db
            lo, hi = float(np.percentile(db, 20)) - 3, float(np.max(db)) + 3
            self.lo += .1 * (lo - self.lo)
            self.hi += .1 * (max(hi, self.lo + 30) - self.hi)
            self.water = np.roll(self.water, 1, 0)
            self.water[0] = np.clip((db - self.lo) / max(self.hi - self.lo, 1) * 255, 0, 255).astype(np.uint8)
            self.water_img = None                      # rebuilt once at the next paint
        self.message = ""
        self.update()

    def hz_at(self, x):
        return (x / max(1, self.width()) - .5) * self.span

    def x_of(self, hz):
        return (hz / self.span + .5) * self.width()

    def passband(self):
        pb = getattr(self, "custom_passband", None)         # v0.34.0: the FONIA filter
        if pb is not None and pb[0] == self.mode:
            return pb[1]
        if self.mode == "CW":
            return (self.CW_TONE - self.CW_BW / 2, self.CW_TONE + self.CW_BW / 2)
        return {"USB": (300, 3000), "LSB": (-3000, -300)}.get(self.mode, (-6000, 6000))

    def peak_near(self, hz, search_hz=150.0):
        """v0.38.2 CW: the strongest bin within +-search_hz of a click (the carrier), interpolated."""
        if self.db is None or len(self.db) < 8:
            return hz
        n = len(self.db)
        bw = self.span / n
        c = int(round(hz / bw + n / 2))
        k = max(1, int(search_hz / bw))
        lo, hi = max(1, c - k), min(n - 1, c + k + 1)
        if hi - lo < 3:
            return hz
        i = lo + int(np.argmax(self.db[lo:hi]))
        if self.db[i] - float(np.median(self.db)) < 6 or not 0 < i < n - 1:
            return hz                                   # nothing clear there: the click itself
        a, b, g = self.db[i - 1], self.db[i], self.db[i + 1]
        d = 0.5 * (a - g) / (a - 2 * b + g) if (a - 2 * b + g) != 0 else 0.0
        return float((i + max(-.5, min(.5, float(d))) - n / 2) * bw)      # float64: added to 10 GHz in Hz

    def mousePressEvent(self, e):
        if e.button() != QtCore.Qt.LeftButton or not self.dial:
            return
        hz = self.hz_at(e.pos().x())
        if self.mode == "CW":                           # the carrier clicked lands exactly on the tone
            hz = float(self.peak_near(hz))
            self.tune.emit(round(self.dial * 1e6 + hz - self.CW_TONE) / 1e6)
            return
        audio = {"USB": 1700.0, "LSB": -1700.0}.get(self.mode, 0.0)
        self.tune.emit(round((self.dial * 1e6 + hz - audio) / 10) * 10 / 1e6)

    def wheelEvent(self, e):
        if not self.dial:
            return
        d = e.angleDelta().y() or e.angleDelta().x()
        if not d:
            return
        e.accept()
        step = wheel_step(e.modifiers(), d)
        self.tune.emit(round(self.dial * 1e6 + step) / 1e6)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        top = int(h * .45)
        small = QtGui.QFont("Sans Serif")
        small.setPixelSize(max(10, min(12, w // 70)))
        p.setFont(small)
        a, b = self.passband()
        band = QtGui.QColor(50, 255, 110, 40)
        p.fillRect(QtCore.QRectF(self.x_of(a), 14, self.x_of(b) - self.x_of(a), h - 14), band)
        grid = QtGui.QColor(40, 70, 90)
        gstep = 1000 if self.mode == "CW" else 5000
        for k in range(-3, 4):                             # every 5 kHz (CW 1 kHz), absolute downlink
            hz = k * gstep
            x = int(self.x_of(hz))
            p.setPen(grid)
            p.drawLine(x, 14, x, top)
            if self.dial and k != 0:
                p.setPen(QtGui.QColor("#788c96"))
                p.drawText(x + 2, top - 3, f"{self.dial + hz / 1e6:.3f}")
        x = int(self.x_of(self.CW_TONE if self.mode == "CW" else 0))
        p.setPen(QtGui.QPen(QtGui.QColor("#ff3426"), 2 if self.mode == "CW" else 1))
        p.drawLine(x, 14, x, h)                            # CW: the line = where the carrier must be (tone)
        p.setPen(QtGui.QColor("#32ff6e"))
        if self.dial:
            label = (f"{self.dial + self.CW_TONE / 1e6:.6f} MHz  CW · {self.CW_TONE:.0f} Hz · "
                     f"{T('filter')} {self.CW_BW:.0f} Hz") if self.mode == "CW" else f"{self.dial:.6f} MHz  {self.mode}"
            p.drawText(QtCore.QRect(4, 0, w - 8, 14), QtCore.Qt.AlignLeft, label)
        p.drawText(QtCore.QRect(0, 0, w - 4, 14), QtCore.Qt.AlignRight, "SDR")
        if self.db is not None:
            xs = np.linspace(0, w, len(self.db))
            ys = top - np.clip((self.db - self.lo) / max(self.hi - self.lo, 1), 0, 1) * (top - 16)
            step = max(1, len(xs) // max(1, w))        # never more points than pixels
            poly = QtGui.QPolygonF([QtCore.QPointF(u, v) for u, v in zip(xs[::step].tolist(), ys[::step].tolist())])
            p.setPen(QtGui.QPen(QtGui.QColor("#32ff6e"), 1))
            p.drawPolyline(poly)
        if self.water is not None:
            img = getattr(self, "water_img", None)
            if img is None:                            # v0.26.2: converted once per new row, not at every paint
                nb = self.water.shape[1]
                src = QtGui.QImage(self.water.data, nb, self.ROWS, nb, QtGui.QImage.Format_Indexed8)
                src.setColorTable(self.lut)
                img = self.water_img = src.convertToFormat(QtGui.QImage.Format_RGB32)
            p.drawImage(QtCore.QRect(0, top + 1, w, h - top - 1), img)
            p.fillRect(QtCore.QRectF(self.x_of(a), top + 1, self.x_of(b) - self.x_of(a), h - top), band)
        scroll_meter.paint(p, w - 4, top + 5, self.meter)
        if self.message:
            p.setPen(QtGui.QColor("#ffb020"))
            p.drawText(self.rect(), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.message)


class LiveOut(QtCore.QObject):
    """Live audio (float at FS) to the speakers. v0.26.2: a jitter buffer filled by its own 20 ms timer: the audio
    arrives in bursts (SDR blocks, GUI timer late while windows repaint) and a card kept almost empty played every
    late burst as a gap. Starts after PREFILL_S, keeps ~TARGET_S queued, refills after an underrun, and drops the
    excess when the SDR clock runs ahead of the card (never more than MAX_S of delay)."""
    PREFILL_S, CARD_S, MAX_S, TARGET_S = 0.25, 0.5, 1.0, 0.35

    def __init__(self, parent=None):
        super().__init__(parent)
        self.out = self.io = None
        self.pending = np.zeros(0, np.float32)
        self.playing = False
        self.underruns = 0
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.pump)

    def start(self, device=None, volume=1.0):
        self.stop()
        device = device or M.output_for("radio")             # v0.51.0: the radio sound card
        fmt = M.QAudioFormat()
        fmt.setSampleRate(sstv.FS)
        fmt.setChannelCount(1)
        fmt.setSampleSize(16)
        fmt.setCodec("audio/pcm")
        fmt.setByteOrder(M.QAudioFormat.LittleEndian)
        fmt.setSampleType(M.QAudioFormat.SignedInt)
        if not device.isFormatSupported(fmt):
            fmt = device.nearestFormat(fmt)
        self.fmt = fmt
        self.bpf = fmt.channelCount() * fmt.sampleSize() // 8
        self.out = M.QAudioOutput(device, fmt, self)
        self.out.setBufferSize(int(fmt.sampleRate() * self.bpf * self.CARD_S))
        self.out.setVolume(volume)
        self.io = self.out.start()
        self.playing = False
        self.timer.start()

    def queued_s(self):
        """Audio waiting: in the card + not yet written."""
        if self.out is None:
            return 0.0
        card = (self.out.bufferSize() - self.out.bytesFree()) / self.bpf / self.fmt.sampleRate()
        return max(0.0, card) + len(self.pending) / sstv.FS

    def write(self, x):
        if self.out is None or not len(x):
            return
        self.pending = np.concatenate([self.pending, np.asarray(x, np.float32)])
        if self.queued_s() > self.MAX_S:              # SDR clock ahead of the card: back to the target delay
            drop = int((self.queued_s() - self.TARGET_S) * sstv.FS)
            self.pending = self.pending[min(drop, len(self.pending)):]
        self.pump()

    def pump(self):
        if self.out is None:
            return
        card = (self.out.bufferSize() - self.out.bytesFree()) / self.bpf / self.fmt.sampleRate()
        if self.playing and card <= 0.005 and not len(self.pending):
            self.playing = False                      # underrun: wait for a new reserve instead of crackling
            self.underruns += 1
        if not self.playing:
            if len(self.pending) < self.PREFILL_S * sstv.FS:
                return
            self.playing = True
        n = int(self.out.bytesFree() // self.bpf * sstv.FS / self.fmt.sampleRate())
        chunk, self.pending = self.pending[:n], self.pending[n:]
        if not len(chunk):
            return
        f = self.fmt
        y = sstv.resample(chunk, sstv.FS, f.sampleRate()) if f.sampleRate() != sstv.FS else chunk
        y = np.repeat(y[:, None], f.channelCount(), 1).ravel()
        if f.sampleType() == M.QAudioFormat.Float:
            data = y.astype("<f4").tobytes()
        elif f.sampleSize() == 16:
            data = (np.clip(y, -1, 1) * 32767).astype("<i2").tobytes()
        elif f.sampleSize() == 32:
            data = (np.clip(y, -1, 1) * 2 ** 31 * .999).astype("<i4").tobytes()
        else:
            data = ((np.clip(y, -1, 1) * 127) + 128).astype(np.uint8).tobytes()
        self.io.write(data)

    def stop(self):
        self.timer.stop()
        if self.out is not None:
            self.out.stop()
        self.out = self.io = None
        self.pending = np.zeros(0, np.float32)
        self.playing = False
