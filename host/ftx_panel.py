"""v0.62.0 (the user, 30/12, phase G): FT8 · FT4 mode page. v0.75.0: + FT2, spectrum and waterfall on top, stations
under them with the colours of MSHV, full screen on any monitor, ON AIR key.

Receiver = the RX DSP MONITOR in USB (3 kHz) on the standard dial frequency of the band; its audio (12 kHz, a tap)
is cut in 15 s (FT8) / 7.5 s (FT4) slots on the UTC clock and decoded by ftx.py in a thread at the end of each slot.
TX like WSJT-X: messages TX1..TX6 made from my call / grid and the DX call / report, first or second period, audio
offset, auto sequence of the QSO (CQ -> grid -> report -> R+report -> RR73 -> 73), QSO in an ADIF file.
Transmitters: the sound card (an external radio with VOX), ADALM-Pluto, HackRF One (constant envelope IQ built from
the GFSK frequency, like the SSTV TX) or an IQ file (test, no RF). The PC clock must be right within ~1 s: a NTP
check is on a button (nothing is sent but the NTP request)."""
import math
import os
import queue
import re
import socket
import struct
import threading
import time

import numpy as np

from qt import QtCore, QtGui, QtWidgets as W
from i18n import T
import ftx
import tx_board
import ftx_colors as FC

# standard dial frequencies (MHz, USB) per band view: FT8 / FT4 (WSJT-X defaults, IARU R1; QO-100 = NB downlink)
DIAL = {
    ftx.FT8: {"160m": 1.840, "80m": 3.573, "60m": 5.357, "40m": 7.074, "30m": 10.136, "20m": 14.074,
              "17m": 18.100, "15m": 21.074, "12m": 24.915, "10m": 28.074, "6m": 50.313, "4m": 70.154,
              "2m": 144.174, "70cm": 432.174, "23cm": 1296.174, "qo100nb": 10489.540},
    ftx.FT4: {"80m": 3.575, "40m": 7.0475, "30m": 10.140, "20m": 14.080, "17m": 18.104, "15m": 21.140,
              "12m": 24.919, "10m": 28.180, "6m": 50.318, "2m": 144.170, "qo100nb": 10489.540},
    # v0.75.0: the defaults of MSHV and Decodium (80 m and 40 m: MSHV, the two programs differ there)
    ftx.FT2: {"160m": 1.843, "80m": 3.578, "60m": 5.360, "40m": 7.052, "30m": 10.144, "20m": 14.084, "17m": 18.108,
              "15m": 21.144, "12m": 24.923, "10m": 28.184, "6m": 50.320, "4m": 70.157, "2m": 144.177, "70cm": 432.177,
              "23cm": 1296.177, "qo100nb": 10489.540},
}
QO100_SHIFT = 8089.5                     # NB downlink - uplink (MHz)
TX_KINDS = (("none", "No TX (receive only)"), ("audio", "Sound card (external radio)"),
            ("pluto", "ADALM-Pluto"), ("plutoplus", "PLUTO+"), ("hackrf", "HackRF One"), ("file", "IQ file (test, no RF)"))
MAX_TRIES = 10                           # the same message sent this many times without a reply: TX off
LATE_S = {ftx.FT8: 2.0, ftx.FT4: 1.0, ftx.FT2: 0.6}    # a TX may still start this late in its period
LEAD_S = 0.5                             # the signal starts 0.5 s after the period (FT8 and FT4)
WF_W, WF_H, WF_MAX_HZ = 1280, 260, 3200
TRACE_H = 46                             # px at most of the spectrum line over the waterfall


def log_path():
    p = os.environ.get("PD4PDX_FTX_LOG")
    if p:
        return p
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    d = os.path.join(base, "Pd4Pdx_Desktop")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "ftx_log.adi")


def ntp_offset(server="pool.ntp.org", timeout=3.0):
    """Offset of the PC clock (s, + = the PC is behind) from one SNTP request."""
    pkt = b"\x1b" + 47 * b"\0"
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        t0 = time.time()
        s.sendto(pkt, (server, 123))
        data, _ = s.recvfrom(48)
        t3 = time.time()
    finally:
        s.close()
    sec, frac = struct.unpack("!II", data[40:48])
    t_srv = sec - 2208988800 + frac / 2 ** 32
    return t_srv - (t0 + t3) / 2


def parse(text):
    """'TO DE EXTRA' -> (to, de, extra); 'CQ DX K1ABC FN42' -> ('CQ DX', 'K1ABC', 'FN42')."""
    t = text.split()
    if len(t) == 4 and t[0] == "CQ":
        t = ["CQ " + t[1]] + t[2:]
    to = t[0] if t else ""
    de = t[1] if len(t) > 1 else ""
    extra = " ".join(t[2:]) if len(t) > 2 else ""
    return to, de, extra


def is_grid(s):
    return bool(re.match(r"^[A-R]{2}\d\d$", s or "")) and s != "RR73"


def is_report(s):
    return bool(re.match(r"^[+-]\d\d$", s or ""))


def is_rreport(s):
    return bool(re.match(r"^R[+-]\d\d$", s or ""))


def band_of(mhz):
    for lo, hi, b in ((1.8, 2.0, "160m"), (3.5, 4.0, "80m"), (5.3, 5.5, "60m"), (7.0, 7.3, "40m"), (10.1, 10.15, "30m"),
                      (14.0, 14.35, "20m"), (18.068, 18.168, "17m"), (21.0, 21.45, "15m"), (24.89, 24.99, "12m"),
                      (28.0, 29.7, "10m"), (50, 54, "6m"), (70, 71, "4m"), (144, 148, "2m"), (420, 450, "70cm"),
                      (1240, 1300, "23cm"), (2300, 2450, "13cm"), (10000, 10500, "3cm")):
        if lo <= mhz <= hi:
            return b
    return ""


def adif_record(q):
    def f(tag, v):
        v = str(v)
        return f"<{tag}:{len(v)}>{v} " if v else ""
    mode = "FT8" if q["proto"] == ftx.FT8 else "MFSK"
    sub = "" if q["proto"] == ftx.FT8 else f("SUBMODE", q["proto"])
    return (f("CALL", q["call"]) + f("GRIDSQUARE", q.get("grid", "")) + f("MODE", mode) + sub +
            f("RST_SENT", q.get("sent", "")) + f("RST_RCVD", q.get("rcvd", "")) + f("QSO_DATE", q["date"]) +
            f("TIME_ON", q["time"]) + f("BAND", band_of(q["mhz"])) + f("FREQ", f"{q['mhz']:.6f}") +
            f("STATION_CALLSIGN", q.get("mycall", "")) + f("MY_GRIDSQUARE", q.get("mygrid", "")) +
            f("COMMENT", "Pd4Pdx Desktop") + "<EOR>\n")


BLINK_MS = 450
KEY_CSS = "QPushButton{{background:{0}; border:2px solid {1}; color:{2}; font-weight:bold; border-radius:5px}}"


class Waterfall(W.QWidget):
    """Audio waterfall 0..3200 Hz of the FT8 / FT4 passband, RX offset green, TX offset red.
    Left click = RX offset, right click = TX offset."""
    clicked = QtCore.pyqtSignal(float, bool)                  # Hz, True = TX

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = np.full((WF_H, WF_W), 0xFF05080C, np.uint32)
        self.rx_hz, self.tx_hz = 1500.0, 1500.0
        self.width_hz = 50.0
        self.setMinimumHeight(88)
        self.setCursor(QtCore.Qt.CrossCursor)
        lut = []
        for i in range(256):
            v = i / 255
            r = int(255 * min(1, max(0, 1.6 * v - 0.6)))
            g = int(255 * min(1, max(0, 1.8 * v - 0.25) if v < 0.75 else 1.0))
            b = int(255 * min(1, 0.35 + 1.3 * v if v < 0.5 else max(0.2, 1.6 - 1.6 * v)))
            lut.append(0xFF000000 | (r << 16) | (g << 8) | b)
        self.lut = np.array(lut, np.uint32)
        self.floor = None
        self.trace = None                                     # last spectrum, 0..1

    def add(self, audio, fs=ftx.FS):
        n = 4096
        if len(audio) < n:
            return
        x = np.asarray(audio[-n:], np.float64) * np.hanning(n)
        p = np.abs(np.fft.rfft(x)) ** 2
        k = int(WF_MAX_HZ / (fs / n))
        db = 10 * np.log10(p[:k] + 1e-12)
        db = np.interp(np.linspace(0, k - 1, WF_W), np.arange(k), db)
        fl = float(np.median(db))
        self.floor = fl if self.floor is None else 0.9 * self.floor + 0.1 * fl
        v = np.clip((db - self.floor + 3) / 30.0, 0, 1)
        self.trace = v if self.trace is None else 0.6 * self.trace + 0.4 * v
        self.rows[1:] = self.rows[:-1]                        # scroll down one row
        self.rows[0] = self.lut[(v * 255).astype(np.int64)]
        self.update()

    def mark(self):
        """A grey line at the start of a period."""
        self.rows[0] = 0xFF5A6470

    def x_of(self, hz):
        return hz / WF_MAX_HZ * self.width()

    def paintEvent(self, _e):
        qp = QtGui.QPainter(self)
        img = QtGui.QImage(self.rows.data, WF_W, WF_H, WF_W * 4, QtGui.QImage.Format_RGB32)
        top = max(26, min(TRACE_H, self.height() // 4))
        qp.fillRect(self.rect(), QtGui.QColor("#05080c"))
        qp.drawImage(self.rect().adjusted(0, top, 0, 0), img)
        if self.trace is not None:
            n = max(2, min(WF_W, self.width()))
            y = np.interp(np.linspace(0, WF_W - 1, n), np.arange(WF_W), self.trace)
            poly = QtGui.QPolygonF([QtCore.QPointF(i * self.width() / (n - 1), top - 2 - v * (top - 12))
                                    for i, v in enumerate(y.tolist())])
            qp.setPen(QtGui.QPen(QtGui.QColor("#4fc3ff"), 1))
            qp.drawPolyline(poly)
        for hz, col in ((self.rx_hz, "#32ff6e"), (self.tx_hz, "#ff3426")):
            x0, x1 = self.x_of(hz), self.x_of(hz + self.width_hz)
            qp.setPen(QtGui.QPen(QtGui.QColor(col), 2))
            qp.drawLine(int(x0), 0, int(x0), 8)
            qp.drawLine(int(x1), 0, int(x1), 8)
            qp.drawLine(int(x0), 8, int(x1), 8)
        qp.setPen(QtGui.QColor("#9fb3c8"))
        f = qp.font()
        f.setPointSizeF(8)
        qp.setFont(f)
        for hz in range(500, WF_MAX_HZ, 500):
            x = int(self.x_of(hz))
            qp.drawText(x + 2, self.height() - 3, str(hz))
        qp.end()

    def mousePressEvent(self, e):
        hz = max(100.0, min(WF_MAX_HZ - 100.0, e.pos().x() / max(1, self.width()) * WF_MAX_HZ))
        self.clicked.emit(round(hz), e.button() == QtCore.Qt.RightButton)


class FtxIq:
    """Constant envelope IQ of an FT8 / FT4 transmission for the SDR senders (interface of sdr_tx.ToneIq)."""

    def __init__(self, audio_track_hz, envelope, rate=None, offset_hz=None, amplitude=None):
        import sdr_tx
        self.rate = float(rate or sdr_tx.RATE)
        self.off = float(sdr_tx.LO_OFFSET if offset_hz is None else offset_hz)
        self.amp = float(sdr_tx.AMPLITUDE if amplitude is None else amplitude)
        self.track = np.asarray(audio_track_hz, np.float64)
        self.env = np.asarray(envelope, np.float64)
        self.fs = float(ftx.FS)
        self.pos, self.phase = 0, 0.0
        self.total = int(len(self.track) * self.rate / self.fs)

    def seconds(self):
        return self.total / self.rate

    def done(self):
        return self.pos >= self.total

    def stop(self):
        self.total = min(self.total, self.pos)

    def next(self, n):
        n = min(int(n), self.total - self.pos)
        if n <= 0:
            return np.zeros(0, np.complex64)
        t = (self.pos + np.arange(n)) * (self.fs / self.rate)
        idx = np.arange(len(self.track))
        f = np.interp(t, idx, self.track) + self.off
        a = np.interp(t, idx, self.env)
        ph = self.phase + np.cumsum(2 * np.pi * f / self.rate)
        self.phase = float(ph[-1] % (2 * np.pi))
        self.pos += n
        return (self.amp * a * np.exp(1j * ph)).astype(np.complex64)


def tx_waveform(text, proto, f0, lead_s):
    """(audio at 12 kHz, frequency track Hz, envelope) of one transmission, with lead_s of silence first."""
    tones, _b = ftx.encode_message(text, proto)
    phase, env = ftx.synth_phase(tones, f0, proto, ftx.FS)
    track = np.concatenate([[f0], np.diff(phase) * ftx.FS / (2 * math.pi)])
    lead = max(0, int(lead_s * ftx.FS))
    audio = np.concatenate([np.zeros(lead), env * np.sin(phase)]).astype(np.float32)
    track = np.concatenate([np.full(lead, f0), track])
    env = np.concatenate([np.zeros(lead), env])
    return audio, track, env


class FtxPanel(W.QWidget):
    """The FT8 · FT4 page. host: listen(mhz) tunes the RX DSP MONITOR in USB; monitor() returns its SdrAudio;
    view() the band view shown; store = QSettings."""
    tx_changed = QtCore.pyqtSignal(bool)
    decoded = QtCore.pyqtSignal(list)
    full_asked = QtCore.pyqtSignal(object)                    # v0.75.0: full screen on a QScreen (None = same / back)

    def __init__(self, store=None, listen=None, monitor=None, view=None, log=print, sounds=None, now=time.time,
                 sender_factory=None, audio_player=None, parent=None):
        super().__init__(parent)
        self.store, self.listen_host, self.monitor_host, self.view_host = store, listen, monitor, view
        self.log, self.sounds, self.now = log, sounds, now
        self.sender_factory, self.audio_player = sender_factory, audio_player
        self.tap = self.tap_mon = None
        self.buf = np.zeros(0, np.float32)
        self.buf_t = 0.0                                     # time of the last sample in buf
        self.last_slot = None                                # start of the last slot decoded
        self.results = queue.Queue()
        self.workers = []
        self.decoder = {p: ftx.Decoder(p) for p in ftx.PROTO}
        self.worked = FC.Worked(log_path())
        self.tx_slot_done = None                             # start of the period of the last TX
        self.tx_slots = set()                                # periods we transmitted in (not decoded)
        self.sender = None
        self.tx_until = 0.0
        self.tries, self.last_tx_text = 0, ""
        self.qso = {}                                        # the QSO going on: call, grid, sent, rcvd
        self.qsos = []
        self.decode_ms = 0
        self._build()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    # ---- settings ----------------------------------------------------------------------------------------------
    def setting(self, k, d):
        return self.store.value(k, d) if self.store not in (None, False) else d

    def save(self, k, v):
        if self.store not in (None, False):
            self.store.setValue(k, v)

    def my_call(self):
        return str(self.setting("qrz", "") or "").strip().upper()

    def my_grid(self):
        return str(self.setting("locator", "") or "").strip().upper()[:4]

    # ---- layout ------------------------------------------------------------------------------------------------
    def _build(self):
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        top = W.QHBoxLayout()
        self.proto_keys = {}
        for p in (ftx.FT8, ftx.FT4, ftx.FT2):
            b = W.QToolButton()
            b.setText(p)
            b.setCheckable(True)
            b.setObjectName("modeKey")
            b.setFixedSize(64, 30)
            b.clicked.connect(lambda _c, pp=p: self.set_proto(pp))
            top.addWidget(b)
            self.proto_keys[p] = b
        top.addSpacing(8)
        top.addWidget(W.QLabel(T("Dial")))
        self.dial = W.QDoubleSpinBox()
        self.dial.setDecimals(4)
        self.dial.setRange(0.1, 11000.0)
        self.dial.setSuffix(" MHz")
        self.dial.setFixedWidth(130)
        self.dial.setToolTip(T("USB dial frequency of the receiver (the signals are 200-3000 Hz above it)"))
        top.addWidget(self.dial)
        self.std = W.QToolButton()
        self.std.setText(T("Standard"))
        self.std.setToolTip(T("The standard FT8 / FT4 frequency of the band shown"))
        self.std.clicked.connect(self.to_standard)
        top.addWidget(self.std)
        self.start_btn = W.QPushButton(T("RX START"))
        self.start_btn.setCheckable(True)
        self.start_btn.toggled.connect(self.set_running)
        top.addWidget(self.start_btn)
        self.clock = W.QLabel("")
        self.clock.setObjectName("monitorInfo")
        self.clock.setMinimumWidth(190)
        top.addWidget(self.clock)
        self.ntp_btn = W.QToolButton()
        self.ntp_btn.setText(T("PC clock (NTP)"))
        self.ntp_btn.setToolTip(T("Checks the PC clock against pool.ntp.org: FT8 / FT4 need it right within ~1 s"))
        self.ntp_btn.clicked.connect(self.check_clock)
        top.addWidget(self.ntp_btn)
        self.enable = W.QPushButton(T("Enable TX"))              # v0.75.0: in the top bar, always in sight
        self.enable.setCheckable(True)
        self.enable.setObjectName("ftxEnable")
        self.enable.setMinimumSize(190, 36)
        self.enable.toggled.connect(self.enable_changed)
        top.addWidget(self.enable)
        self.halt = W.QPushButton(T("Halt TX"))
        self.halt.clicked.connect(self.halt_tx)
        top.addWidget(self.halt)
        self.relay = W.QLabel("")                                # state of the PTT relay
        top.addWidget(self.relay)
        self.tx_state = W.QLabel("")
        self.tx_state.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)     # a long text never widens the page
        top.addWidget(self.tx_state, 1)
        self.state = W.QLabel("")
        top.addWidget(self.state)
        self.full_btn = W.QToolButton()                          # v0.75.0
        self.full_btn.setObjectName("fullKey")
        self.full_btn.setText("⛶")
        f = self.full_btn.font()
        f.setPointSizeF(14)
        self.full_btn.setFont(f)
        self.full_btn.setFixedSize(54, 30)
        self.full_btn.setToolTip(T("Full screen, or back in the main window (Esc). Arrow: choose the monitor"))
        self.full_btn.setPopupMode(W.QToolButton.MenuButtonPopup)
        self.full_menu = W.QMenu(self.full_btn)
        self.full_menu.aboutToShow.connect(self.fill_screens)
        self.full_btn.setMenu(self.full_menu)
        self.full_btn.clicked.connect(lambda _c=False: self.full_asked.emit(None))
        top.addWidget(self.full_btn)
        lay.addLayout(top)

        self.wf = Waterfall()                                    # v0.75.0: on top
        self.wf.clicked.connect(self.wf_click)
        self.wf.setToolTip(T("Left click = RX frequency (green), right click = TX frequency (red)"))
        lay.addWidget(self.wf, 2)

        split = W.QSplitter(QtCore.Qt.Horizontal)
        self.band = self._table([T("UTC"), "dB", "DT", T("Hz"), T("Message")])
        self.band.cellDoubleClicked.connect(lambda r, _c: self.pick(self.band, r))
        bw = self._boxed(T("Band activity (double click = answer)"), self.band)
        self.rxf = self._table([T("UTC"), "dB", "DT", T("Hz"), T("Message")])
        self.rxf.cellDoubleClicked.connect(lambda r, _c: self.pick(self.rxf, r))
        rw = self._boxed(T("My RX frequency and my call"), self.rxf)
        split.addWidget(bw)
        split.addWidget(rw)
        split.setSizes([620, 420])
        self.low = W.QBoxLayout(W.QBoxLayout.LeftToRight)        # stations | TX; TX under them when there is height
        lay.addLayout(self.low, 3)
        left = W.QVBoxLayout()
        self.low.addLayout(left, 1)
        left.addWidget(split, 1)
        leg = W.QHBoxLayout()                                    # v0.75.0: meaning of the colours
        leg.setSpacing(6)
        for col, lab in FC.LEGEND:
            c = W.QLabel(T(lab))
            c.setStyleSheet(f"background:{col}; color:{FC.TEXT}; padding:1px 7px; border-radius:3px")
            leg.addWidget(c)
        leg.addStretch(1)
        left.addLayout(leg)

        txb = W.QGroupBox(T("TX"))
        g = W.QGridLayout(txb)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(3)
        g.addWidget(W.QLabel(T("DX call")), 0, 0)
        self.dx_call = W.QLineEdit()
        self.dx_call.setFixedWidth(110)
        g.addWidget(self.dx_call, 0, 1)
        g.addWidget(W.QLabel(T("DX grid")), 0, 2)
        self.dx_grid = W.QLineEdit()
        self.dx_grid.setFixedWidth(70)
        g.addWidget(self.dx_grid, 0, 3)
        g.addWidget(W.QLabel(T("Report")), 0, 4)
        self.rpt = W.QSpinBox()
        self.rpt.setRange(-30, 49)
        self.rpt.setValue(-10)
        g.addWidget(self.rpt, 0, 5)
        gen = W.QPushButton(T("Generate messages"))
        gen.clicked.connect(self.generate)
        g.addWidget(gen, 0, 6)
        self.mine = W.QLabel("")
        g.addWidget(self.mine, 0, 7, 1, 2)
        self.msg_edits, self.msg_radios = [], []
        grp = W.QButtonGroup(self)
        for i in range(6):
            rb = W.QRadioButton(f"TX{i + 1}")
            grp.addButton(rb, i)
            ed = W.QLineEdit()
            ed.setMaxLength(37)
            ed.editingFinished.connect(self.check_msgs)
            r, c = 1 + i % 3, 0 if i < 3 else 4
            g.addWidget(rb, r, c)
            g.addWidget(ed, r, c + 1, 1, 3)
            self.msg_edits.append(ed)
            self.msg_radios.append(rb)
        self.msg_radios[5].setChecked(True)
        g.addWidget(W.QLabel(T("TX offset")), 4, 0)
        self.tx_hz = W.QSpinBox()
        self.tx_hz.setRange(100, 3000)
        self.tx_hz.setSuffix(" Hz")
        self.tx_hz.setValue(int(self.setting("ftx_tx_hz", 1500)))
        self.tx_hz.valueChanged.connect(self.offsets_changed)
        g.addWidget(self.tx_hz, 4, 1)
        g.addWidget(W.QLabel(T("RX offset")), 4, 2)
        self.rx_hz = W.QSpinBox()
        self.rx_hz.setRange(100, 3000)
        self.rx_hz.setSuffix(" Hz")
        self.rx_hz.setValue(int(self.setting("ftx_rx_hz", 1500)))
        self.rx_hz.valueChanged.connect(self.offsets_changed)
        g.addWidget(self.rx_hz, 4, 3)
        self.period = W.QComboBox()
        self.period.addItem("", 0)
        self.period.addItem("", 1)
        g.addWidget(self.period, 4, 4, 1, 2)
        self.auto_seq = W.QCheckBox(T("Auto sequence"))
        self.auto_seq.setChecked(str(self.setting("ftx_auto_seq", "true")).lower() == "true")
        self.auto_seq.toggled.connect(lambda v: self.save("ftx_auto_seq", "true" if v else "false"))
        g.addWidget(self.auto_seq, 4, 6)
        self.dbl_tx = W.QCheckBox(T("Double click enables the TX"))
        self.dbl_tx.setChecked(str(self.setting("ftx_dbl_tx", "false")).lower() == "true")
        self.dbl_tx.toggled.connect(lambda v: self.save("ftx_dbl_tx", "true" if v else "false"))
        g.addWidget(self.dbl_tx, 4, 7)
        self.deep = W.QCheckBox(T("Weak signals"))              # v0.70.0
        self.deep.setToolTip(T("Deep decoding: about 3 dB more. It takes 1-2 s more of one CPU core per period: "
                               "switch it off on a slow PC"))
        self.deep.setChecked(str(self.setting("ftx_deep", "true")).lower() == "true")
        self.deep.toggled.connect(lambda v: self.save("ftx_deep", "true" if v else "false"))
        g.addWidget(self.deep, 5, 7)
        g.addWidget(W.QLabel(T("Transmitter")), 5, 0)
        self.tx_kind = W.QComboBox()
        for k, lab in TX_KINDS:
            self.tx_kind.addItem(T(lab), k)
        self.tx_kind.setCurrentIndex(max(0, self.tx_kind.findData(str(self.setting("ftx_tx_kind", "none")))))
        self.tx_kind.currentIndexChanged.connect(lambda _i: self.save("ftx_tx_kind", self.tx_kind.currentData()))
        g.addWidget(self.tx_kind, 5, 1, 1, 2)
        g.addWidget(W.QLabel(T("Level")), 5, 3)
        self.level = W.QDoubleSpinBox()
        self.level.setRange(-89.0, 0.0)
        self.level.setDecimals(1)
        self.level.setSuffix(" dB")
        self.level.setValue(float(self.setting("ftx_level", -20.0)))
        self.level.valueChanged.connect(lambda v: self.save("ftx_level", v))
        g.addWidget(self.level, 5, 4)
        self.tx_dial = W.QLabel("")
        g.addWidget(self.tx_dial, 5, 5, 1, 2)
        self.blink = QtCore.QTimer(self)
        self.blink.setInterval(BLINK_MS)
        self.blink.timeout.connect(self.show_tx_key)
        self.low.addWidget(txb)
        self.set_proto(str(self.setting("ftx_proto", ftx.FT8)))
        self.offsets_changed()
        self.generate()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        way = W.QBoxLayout.TopToBottom if self.height() >= 800 else W.QBoxLayout.LeftToRight
        if self.low.direction() != way:
            self.low.setDirection(way)

    def _table(self, heads):
        t = W.QTableWidget(0, len(heads))
        t.setHorizontalHeaderLabels(heads)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        h = t.horizontalHeader()
        for i in range(len(heads) - 1):
            h.setSectionResizeMode(i, W.QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        t.setFont(QtGui.QFont("Consolas", 11))
        t.verticalHeader().setDefaultSectionSize(22)
        t.setItemDelegateForColumn(len(heads) - 1, FC.MessageDelegate(t))
        return t

    def _boxed(self, title, w):
        box = W.QGroupBox(title)
        v = W.QVBoxLayout(box)
        v.setContentsMargins(4, 4, 4, 4)
        v.addWidget(w)
        return box

    # ---- protocol and frequency -----------------------------------------------------------------------------------
    def proto(self):
        return next((p for p, b in self.proto_keys.items() if b.isChecked()), ftx.FT8)

    def period_s(self):
        return ftx.PROTO[self.proto()]["slot_s"]

    def set_proto(self, p):
        if p not in self.proto_keys:
            p = ftx.FT8
        for k, b in self.proto_keys.items():
            b.setChecked(k == p)
        self.save("ftx_proto", p)
        self.wf.width_hz = ftx.PROTO[p]["tones"] * ftx.PROTO[p]["spacing"]
        for i, lab in enumerate((T("TX 1st period (00 / 30)"), T("TX 2nd period (15 / 45)")) if p == ftx.FT8 else
                                (T("TX 1st period"), T("TX 2nd period"))):
            self.period.setItemText(i, lab)
        self.wf.update()
        self.last_slot = None
        self.to_standard(retune=self.start_btn.isChecked())

    def standard_for(self, view):
        return DIAL[self.proto()].get(view) or DIAL[ftx.FT8].get(view)

    def to_standard(self, _c=False, retune=True):
        view = self.view_host() if self.view_host else ""
        f = self.standard_for(view)
        if f:
            self.dial.setValue(f)
        if retune and self.start_btn.isChecked():
            self.tune()
        self.update_tx_dial()

    def band_changed(self):
        """The band view changed (main window): its standard frequency, retuned if running."""
        self.to_standard(retune=True)

    def tune(self):
        if self.listen_host is not None:
            self.listen_host(self.dial.value())

    def tx_dial_mhz(self):
        f = self.dial.value()
        return round(f - QO100_SHIFT, 6) if f > 10000 else f

    def update_tx_dial(self):
        f = self.tx_dial_mhz()
        self.tx_dial.setText(T("TX dial {f:.4f} MHz · RF {r:.6f}").format(f=f, r=f + self.tx_hz.value() / 1e6))
        self.mine.setText(f"{self.my_call() or T('(no call: Settings)')} {self.my_grid()}")

    def offsets_changed(self):
        self.wf.rx_hz, self.wf.tx_hz = self.rx_hz.value(), self.tx_hz.value()
        self.save("ftx_rx_hz", self.rx_hz.value())
        self.save("ftx_tx_hz", self.tx_hz.value())
        self.wf.update()
        self.update_tx_dial()

    def wf_click(self, hz, tx):
        (self.tx_hz if tx else self.rx_hz).setValue(int(hz))

    # ---- receiving -------------------------------------------------------------------------------------------------
    def running(self):
        return self.start_btn.isChecked()

    def set_running(self, on):
        if self.start_btn.isChecked() != on:
            self.start_btn.setChecked(on)
            return
        self.start_btn.setText(T("RX STOP") if on else T("RX START"))
        if on:
            self.tune()
            self.buf = np.zeros(0, np.float32)
            self.last_slot = None
        else:
            self.detach()
        self.state.setText("")

    def detach(self):
        if self.tap is not None and self.tap_mon is not None:
            try:
                self.tap_mon.remove_tap(self.tap)
            except Exception:
                pass
        self.tap = self.tap_mon = None

    def attach(self):
        mon = self.monitor_host() if self.monitor_host else None
        if mon is not self.tap_mon:
            self.detach()
            if mon is not None:
                self.tap_mon, self.tap = mon, mon.add_tap()
                self.buf = np.zeros(0, np.float32)
        return mon

    def slot_start(self, t=None):
        p = self.period_s()
        t = self.now() if t is None else t
        return math.floor(t / p) * p

    def tick(self):
        now = self.now()
        p = self.period_s()
        s0 = self.slot_start(now)
        self.clock.setText(f"UTC {time.strftime('%H:%M:%S', time.gmtime(now))} · {self.proto()} "
                           f"{now - s0:4.1f} / {p:g} s")
        self.collect_results()
        self.tx_tick(now)
        self.show_relay()
        if not self.running():
            return
        mon = self.attach()
        if mon is None:
            self.state.setText(T("RX DSP MONITOR off"))
            return
        a = mon.take_tap(self.tap)
        if len(a):
            self.buf = np.concatenate([self.buf, a.astype(np.float32)])[-int(2.2 * 15 * ftx.FS):]
            self.buf_t = now
            self.wf.add(self.buf)
        # end of a period: decode it (FT8 at 14.6 s, FT4 at 7.1 s, as WSJT-X with the whole signal in)
        cur = s0
        if now >= cur + p - 0.4 and self.last_slot != cur:
            self.last_slot = cur
            self.wf.mark()
            if cur in self.tx_slots:
                return
            self.decode_slot(cur, now)

    def slot_audio(self, start, now):
        """Audio from `start` (UTC s) up to now; the samples before the receiver started are zeros."""
        n_have = len(self.buf)
        n_want = int(round((now - start) * ftx.FS))
        if n_have >= n_want:
            return self.buf[n_have - n_want:]
        return np.concatenate([np.zeros(n_want - n_have, np.float32), self.buf])

    def decode_slot(self, start, now, wait=False):
        audio = self.slot_audio(start, now)
        if len(audio) < ftx.FS * 3 or not np.any(audio):
            return
        proto = self.proto()
        dec = self.decoder[proto]
        dec.deep = self.deep.isChecked()                       # v0.70.0: weak signals after the others
        me, dx = self.my_call(), self.dx_call.text().strip().upper()
        budget = 0.55 * self.period_s()                        # a slow PC gives up the rest, never the next period

        def work():
            t0 = time.time()
            sent = []

            def put(res):
                new = res[len(sent):]
                sent.extend(new)
                self.results.put(("ok", (start, proto, new, int((time.time() - t0) * 1000), len(sent))))
            try:
                res = dec.decode(audio, first=put, mycall=me, dxcall=dx, stop=lambda: time.time() - t0 > budget)
            except Exception as e:
                self.results.put(("error", str(e)))
                return
            put(res)
        th = threading.Thread(target=work, daemon=True)
        th.start()
        self.workers = [w for w in self.workers if w.is_alive()] + [th]
        if wait:
            th.join()
            self.collect_results()

    def collect_results(self):
        while True:
            try:
                kind, val = self.results.get_nowait()
            except queue.Empty:
                return
            if kind == "error":
                self.log(f"FTx: {val}")
                continue
            start, proto, res, ms, total = val
            self.decode_ms = ms
            self.show_decodes(start, proto, res)
            self.state.setText(T("{n} decodes · {ms} ms").format(n=total, ms=ms))
            self.decoded.emit(res)
            if proto == self.proto():
                self.sequence(start, res)

    def show_decodes(self, start, proto, res):
        utc = time.strftime("%H%M%S", time.gmtime(start))
        me, dx = self.my_call(), self.dx_call.text().strip().upper()
        sep = len(res) > 0 and self.band.rowCount() > 0
        for d in sorted(res, key=lambda d: d.freq):
            _to, de, _x = parse(d.text)
            cells = [utc, f"{d.snr:+d}", f"{d.dt:+.1f}", f"{d.freq:.0f}", d.text]
            ms = FC.marks(d.text, me, dx, self.worked, band_of(self.dial.value()), proto)
            self._add_row(self.band, cells, FC.ROW_BAND, d, start, sep, ms)
            sep = False
            near = abs(d.freq - self.rx_hz.value()) <= 60 or (me and me in d.text.split()) or (dx and de == dx)
            if near:
                self._add_row(self.rxf, cells, FC.ROW_RX, d, start, False, ms)

    def _add_row(self, t, cells, col, d, start, sep, marks=()):
        r = t.rowCount()
        t.insertRow(r)
        for i, c in enumerate(cells):
            it = W.QTableWidgetItem(c)
            if i in (1, 2, 3):
                it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            it.setBackground(QtGui.QColor(col))
            it.setForeground(QtGui.QColor(FC.TEXT))
            if i == len(cells) - 1:
                it.setData(FC.MARKS, list(marks))
            if sep:
                f = it.font()
                f.setOverline(True)
                it.setFont(f)
            t.setItem(r, i, it)
        t.item(r, 0).setData(QtCore.Qt.UserRole, (d.text, d.snr, d.freq, start))
        while t.rowCount() > 500:
            t.removeRow(0)
        t.scrollToBottom()

    # ---- messages ----------------------------------------------------------------------------------------------------
    def generate(self):
        me, grid = self.my_call(), self.my_grid()
        dx = self.dx_call.text().strip().upper()
        r = self.rpt.value()
        rs = f"{r:+03d}"
        msgs = [f"{dx} {me} {grid}", f"{dx} {me} {rs}", f"{dx} {me} R{rs}", f"{dx} {me} RR73", f"{dx} {me} 73",
                f"CQ {me} {grid}"]
        for ed, m in zip(self.msg_edits, msgs):
            ed.setText(" ".join(m.split()))
        self.update_tx_dial()
        self.check_msgs()

    def check_msgs(self):
        for ed in self.msg_edits:
            try:
                ftx.pack_message(ed.text())
                ed.setStyleSheet("")
                ed.setToolTip("")
            except ValueError as e:
                ed.setStyleSheet("color: #ff6b5e;")
                ed.setToolTip(str(e))

    def current_msg(self):
        for i, rb in enumerate(self.msg_radios):
            if rb.isChecked():
                return i
        return 5

    def select_msg(self, i):
        self.msg_radios[i].setChecked(True)

    def pick(self, table, row):
        """Double click on a decode: that station becomes the DX, the answer is chosen (as WSJT-X)."""
        it = table.item(row, 0)
        if it is None:
            return
        text, snr, freq, start = it.data(QtCore.Qt.UserRole)
        to, de, extra = parse(text)
        me = self.my_call()
        if not de or de == me:
            return
        self.dx_call.setText(de.strip("<>"))
        if is_grid(extra):
            self.dx_grid.setText(extra)
        self.rpt.setValue(int(snr))
        self.generate()
        nxt = 0
        if me and to == me:
            nxt = self.next_for(extra, calling_cq=False)
            if nxt is None:
                nxt = 0
        self.select_msg(nxt)
        self.qso = {"call": de.strip("<>"), "grid": self.dx_grid.text(), "sent": f"{snr:+03d}", "rcvd": ""}
        par = int(round(start / self.period_s())) % 2
        self.period.setCurrentIndex(1 - par)                  # we answer in the other period
        self.rx_hz.setValue(int(round(freq)))
        if not self.tx_hz.value():
            self.tx_hz.setValue(int(round(freq)))
        if self.dbl_tx.isChecked() and self.tx_kind.currentData() != "none":
            self.enable.setChecked(True)
        self.tries = 0

    def next_for(self, extra, calling_cq):
        """The message to send after receiving `extra` from the DX."""
        if is_grid(extra) or extra == "":
            return 1                                   # their grid (answer to my CQ): report
        if is_report(extra):
            self.qso["rcvd"] = extra
            return 2                                   # R+report
        if is_rreport(extra):
            self.qso["rcvd"] = extra[1:]
            return 3                                   # RR73
        if extra in ("RRR", "RR73"):
            return 4                                   # 73
        if extra == "73":
            return -1                                  # QSO over
        return None

    def sequence(self, start, res):
        """Auto sequence on the decodes of the other period."""
        if not self.auto_seq.isChecked():
            return
        me = self.my_call()
        if not me:
            return
        dx = self.dx_call.text().strip().upper()
        cur = self.current_msg()
        for d in res:
            to, de, extra = parse(d.text)
            de = de.strip("<>")
            if to != me or not de:
                continue
            if dx and de != dx:
                if cur == 5 and not self.qso:
                    pass                                   # calling CQ: the first that answers
                else:
                    continue
            if cur == 5 or not dx:                       # an answer to my CQ
                self.dx_call.setText(de)
                if is_grid(extra):
                    self.dx_grid.setText(extra)
                self.rpt.setValue(int(d.snr))
                self.generate()
                self.qso = {"call": de, "grid": self.dx_grid.text(), "sent": f"{d.snr:+03d}", "rcvd": ""}
            nxt = self.next_for(extra, cur == 5)
            if nxt is None:
                continue
            self.tries = 0
            if nxt == -1:                                # 73 received: QSO over
                self.log_qso()
                self.enable.setChecked(False)
                return
            if nxt == 4 and cur == 3:                    # RR73 already sent and they answer RRR/RR73: 73 then end
                pass
            self.select_msg(nxt)
            if nxt == 3:                                 # RR73 sent: the QSO is complete for us
                self._log_after_tx = True
            return

    def log_qso(self):
        q = dict(self.qso)
        if not q.get("call") or q.get("logged"):
            return
        t = time.gmtime(self.now())
        q.update(proto=self.proto(), date=time.strftime("%Y%m%d", t), time=time.strftime("%H%M%S", t),
                 mhz=self.tx_dial_mhz() + self.tx_hz.value() / 1e6, mycall=self.my_call(), mygrid=self.my_grid())
        try:
            p = log_path()
            new = not os.path.exists(p)
            with open(p, "a", encoding="ascii", errors="replace") as fh:
                if new:
                    fh.write("Pd4Pdx Desktop FT8 / FT4 / FT2 log\n<ADIF_VER:5>3.1.4 <PROGRAMID:14>Pd4Pdx Desktop <EOH>\n")
                fh.write(adif_record(q))
        except OSError as e:
            self.log(f"FT8/FT4 log: {e}")
            return
        self.qso["logged"] = True
        self.qsos.append(q)
        self.worked.add(q["call"], q.get("grid", ""), band_of(q["mhz"]), q["proto"])
        self.log(T("QSO {c} {g} logged (sent {s}, received {r})").format(c=q["call"], g=q.get("grid", ""),
                                                                         s=q.get("sent", ""), r=q.get("rcvd", "")))
        if self.sounds is not None:
            self.sounds.play("lock")

    # ---- transmitting --------------------------------------------------------------------------------------------------
    def on_air(self):
        return self.now() < self.tx_until or (self.sender is not None and getattr(self.sender, "running", False))

    def enable_changed(self, on):
        if on and tx_board.refused(self.tx_kind.currentData(), "FT8 / FT4 / FT2"):   # v0.77.0: ESP32 as TX tile
            self.enable.setChecked(False)
            return
        if on:
            self.tries = 0
        self.show_tx_key()
        self.tx_changed.emit(self.on_air())

    def show_tx_key(self):
        """v0.75.0 (the user, 31/12: PTT STOP did not tell that we were transmitting): the key is red and flashes
        ON AIR during the transmission, amber while the TX waits for its period; + the PTT relay."""
        air, on = self.on_air(), self.enable.isChecked()
        if air:
            lit = int(time.monotonic() * 1000 / BLINK_MS) % 2 == 0
            text, css = "●  " + T("ON AIR"), KEY_CSS.format("#ff1e1e" if lit else "#5c0a0a", "#ff6b5e",
                                                             "#ffffff" if lit else "#ff9a90")
            if not self.blink.isActive():
                self.blink.start()
        else:
            self.blink.stop()
            text = T("TX enabled") if on else T("Enable TX")
            css = KEY_CSS.format("#5a4306", "#ffc93c", "#ffe08a") if on else ""
        if self.enable.text() != text:
            self.enable.setText(text)
        if self.enable.styleSheet() != css:
            self.enable.setStyleSheet(css)
        self.show_relay()

    def show_relay(self):
        import ptt_relay
        r = ptt_relay.station or ptt_relay.current()
        keyed = bool(r is not None and r.keyed)
        bad = "" if r is None or keyed else getattr(r, "error", "")
        text = T("PTT relay") + (": —" if r is None else " ⚠" if bad else " ●" if keyed else " ○")
        if self.relay.text() != text:
            self.relay.setText(text)
            self.relay.setStyleSheet("color:#ff4a3c; font-weight:bold" if keyed else "color:#ffc93c" if bad else
                                     "color:#8a93a0")
            self.relay.setToolTip(bad or T("Relay of the PTT, switched at each transmission: Settings > PTT relay"))

    def fill_screens(self):
        import screen_picker
        self.full_menu.clear()
        for i, s in enumerate(QtGui.QGuiApplication.screens()):
            a = self.full_menu.addAction(f"{T('Monitor')} {screen_picker.screen_number(s, i)} · {screen_picker.screen_label(s)}")
            a.triggered.connect(lambda _c=False, sc=s: self.full_asked.emit(sc))

    def halt_tx(self):
        self.enable.setChecked(False)
        self.stop_sender()
        self.tx_until = 0.0
        self.tx_state.setText(T("TX halted"))
        self.show_tx_key()
        self.tx_changed.emit(False)

    def stop_sender(self):
        s = self.sender
        self.sender = None
        if s is not None:
            try:
                s.stop()
            except Exception:
                pass
        if self.audio_player is not None and hasattr(self.audio_player, "stop"):
            try:
                self.audio_player.stop()
            except Exception:
                pass

    def ptt(self):
        """PTT key of the main window: enable / halt."""
        if self.enable.isChecked() or self.on_air():
            self.halt_tx()
        else:
            self.enable.setChecked(True)

    def tx_tick(self, now):
        if self.sender is not None and not getattr(self.sender, "running", True):
            err = getattr(self.sender, "error", "")
            if err:
                self.log(f"FT8/FT4 TX: {err}")
            self.sender = None
        if self.on_air():
            self.tx_state.setText(T("ON AIR: {m}").format(m=self.last_tx_text))
            return
        if getattr(self, "_was_on_air", False):
            self._was_on_air = False
            self.tx_state.setText("")
            self.show_tx_key()
            self.tx_changed.emit(False)
            last = self.last_tx_text.split()[-1:]             # v0.70.0: what was really sent (a weak answer can arrive
            if getattr(self, "_log_after_tx", False) and last == ["RR73"]:            # while we are already on the air)
                self._log_after_tx = False
                self.log_qso()
            if self.current_msg() == 4 and last == ["73"] and self.qso.get("call"):      # 73 sent: done
                self.log_qso()
                self.enable.setChecked(False)
        if not self.enable.isChecked():
            return
        if self.tx_kind.currentData() == "none":
            self.tx_state.setText(T("Choose a transmitter"))
            return
        p = self.period_s()
        s0 = self.slot_start(now)
        par = int(round(s0 / p)) % 2
        if par != self.period.currentData():
            self.tx_state.setText(T("TX in the next period"))
            return
        late = now - s0
        if late > LATE_S[self.proto()] or self.tx_slot_done == s0:
            return
        self.transmit(s0, late)

    def transmit(self, s0, late):
        text = " ".join(self.msg_edits[self.current_msg()].text().upper().split())
        try:
            audio, track, env = tx_waveform(text, self.proto(), float(self.tx_hz.value()), max(0.0, LEAD_S - late))
        except ValueError as e:
            self.tx_state.setText(f"TX: {e}")
            self.enable.setChecked(False)
            return
        if text == self.last_tx_text:
            self.tries += 1
        else:
            self.tries, self.last_tx_text = 1, text
        if self.tries > MAX_TRIES:
            self.enable.setChecked(False)
            self.tx_state.setText(T("No answer after {n} tries: TX off").format(n=MAX_TRIES))
            return
        kind = self.tx_kind.currentData()
        if tx_board.refused(kind, "FT8 / FT4 / FT2"):     # the tile was changed after the enable
            self.enable.setChecked(False)
            return
        if kind != "file":                                # v0.73.0: the relays were not switched for FT8 / FT4
            import ptt_relay
            import station_ctl
            t0 = time.monotonic()
            try:
                if not ptt_relay.before_tx():             # the RF goes on, as in the other modes: only told
                    self.log(T("PTT relay not keyed: {e}").format(e=getattr(ptt_relay.current(), "error", "")))
            except station_ctl.StationError as e:
                self.enable.setChecked(False)
                self.tx_state.setText(f"STATION CONTROL: {e}")
                return
            waited = time.monotonic() - t0
            if waited > 0.005:                            # the signal stays on time: the silence before it is shorter
                late += waited
                audio, track, env = tx_waveform(text, self.proto(), float(self.tx_hz.value()), max(0.0, LEAD_S - late))
        self.tx_slot_done = s0
        self.tx_slots.add(s0)
        if len(self.tx_slots) > 50:
            self.tx_slots = set(sorted(self.tx_slots)[-50:])
        dur = len(audio) / ftx.FS
        try:
            if kind == "audio":
                dev = None
                if self.audio_player is None:
                    import sstv_widgets
                    self.audio_player = sstv_widgets.AudioPlayer(self)
                self.audio_player.play(audio, dev)
            else:
                iq = FtxIq(track, env)
                dial = self.tx_dial_mhz()
                if self.sender_factory is not None:
                    self.sender = self.sender_factory(kind, iq, dial, self.level.value())
                else:
                    import voice_tx
                    path = os.path.join(os.path.dirname(log_path()), "ftx_tx_iq.cf32")
                    self.sender = voice_tx.make_sender(kind, iq, dial, self.level.value(), self.store,
                                                       file_path=path, log=self.log)
                self.sender.start()
        except Exception as e:
            self.log(f"FTx TX: {type(e).__name__}: {e}")
            self.enable.setChecked(False)
            self.sender = None
            return
        self.tx_until = self.now() + dur
        self._was_on_air = True
        self._add_row(self.rxf, [time.strftime("%H%M%S", time.gmtime(s0)), "TX", "", f"{self.tx_hz.value()}", text], FC.TX,
                      ftx.Decode(text=text, snr=0, freq=float(self.tx_hz.value())), s0, False,
                      FC.marks(text, self.my_call(), self.dx_call.text().strip(), self.worked, band_of(self.dial.value()),
                               self.proto()))
        self.show_tx_key()
        self.log(T("TX {p} {f:.0f} Hz: {m}").format(p=self.proto(), f=self.tx_hz.value(), m=text))
        self.tx_changed.emit(True)

    # ---- clock -------------------------------------------------------------------------------------------------------
    def check_clock(self):
        self.ntp_btn.setEnabled(False)
        out = queue.Queue()

        def work():
            try:
                out.put(("ok", ntp_offset()))
            except Exception as e:
                out.put(("err", str(e)))

        threading.Thread(target=work, daemon=True).start()

        def poll():
            try:
                k, v = out.get_nowait()
            except queue.Empty:
                QtCore.QTimer.singleShot(200, poll)
                return
            self.ntp_btn.setEnabled(True)
            if k == "err":
                self.ntp_btn.setText(T("NTP: no answer"))
                return
            bad = abs(v) > 0.8
            self.ntp_btn.setText(T("PC clock {d:+.2f} s").format(d=-v) + (" ⚠" if bad else " ✓"))
            if bad:
                self.log(T("The PC clock is {d:+.2f} s off: FT8 / FT4 need it within ~1 s (Windows: Settings > Time "
                           "> Sync now)").format(d=-v))
        QtCore.QTimer.singleShot(200, poll)

    def shutdown(self):
        self.timer.stop()
        self.halt_tx()
        self.detach()
