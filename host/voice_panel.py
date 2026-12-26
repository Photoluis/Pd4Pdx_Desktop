"""FONIA (voice) page of the main window, v0.34.0 (phase 5 of the operating modes, RX only).

The receiver is the MONITOR SDR of the Satellites window (shown above this page with its channel spectrum): this
page chooses its demodulator FM / AM / USB / LSB, the filter width of each mode, the AGC speed, the squelch and the
tuning step, and shows an S-meter (level of the filtered channel and S/N over the floor followed by the meter).
The settings are applied to the MONITOR SDR only in the FONIA mode (MainWindow sets sat_win.mon_setup).
TX with the microphone: a later phase, after an explicit ok for the RF."""
from PyQt5 import QtCore, QtGui
from PyQt5 import QtWidgets as W

import sdr_audio
from i18n import T

VOICE_MODES = ("FM", "AM", "USB", "LSB")
STEPS_HZ = (10, 100, 500, 1000, 5000, 6250, 12500, 25000)
AGC_NAMES = ("FAST", "MED", "SLOW", "OFF")


def filter_label(mode, hz):
    if mode == "FM":
        return f"{hz / 1000:g} kHz " + T("channel")
    return f"{hz / 1000:g} kHz"


def filter_key(mode):
    """USB and LSB share one SSB filter."""
    return "voice_filter_" + ("SSB" if mode in ("USB", "LSB") else mode)


def step_label(hz):
    return f"{hz} Hz" if hz < 1000 else f"{hz / 1000:g} kHz"


def passband(mode, hz, low=300.0):
    """Passband shown on the channel spectrum (Hz from the dial)."""
    if mode == "USB":
        return (low, low + hz)
    if mode == "LSB":
        return (-low - hz, -low)
    if mode == "AM":
        return (-hz / 2, hz / 2)
    return (-0.425 * hz, 0.425 * hz)


class SMeter(W.QWidget):
    """S/N bar 0..60 dB over the floor (the receivers are not calibrated in dBm), level in dBFS, SQL when closed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.snr, self.level, self.closed, self.on = 0.0, -150.0, False, False
        self.peak, self.peak_t = 0.0, 0
        self.setFixedHeight(62)
        self.setMinimumWidth(260)

    def set_values(self, level, snr, closed, on=True):
        self.level, self.snr, self.closed, self.on = level, max(0.0, snr), closed, on
        if self.snr >= self.peak or self.peak_t <= 0:
            self.peak, self.peak_t = self.snr, 10            # peak hold ~2 s at 5 updates/s
        else:
            self.peak_t -= 1
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        p.fillRect(r, QtGui.QColor("#0b0c0f"))
        bar = QtCore.QRectF(r.left() + 6, r.top() + 6, r.width() - 12, 14)
        p.fillRect(bar, QtGui.QColor("#20242b"))
        if self.on:
            frac = min(1.0, self.snr / 60.0)
            grad = QtGui.QLinearGradient(bar.topLeft(), bar.topRight())
            grad.setColorAt(0.0, QtGui.QColor("#32ff6e"))
            grad.setColorAt(0.5, QtGui.QColor("#ffd21f"))
            grad.setColorAt(1.0, QtGui.QColor("#ff3426"))
            p.fillRect(QtCore.QRectF(bar.left(), bar.top(), bar.width() * frac, bar.height()), grad)
            x = bar.left() + bar.width() * min(1.0, self.peak / 60.0)
            p.fillRect(QtCore.QRectF(x - 1, bar.top() - 2, 2, bar.height() + 4), QtGui.QColor("#dfe6ee"))
        p.setPen(QtGui.QColor("#8a93a0"))
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.85))
        p.setFont(f)
        for db in range(0, 61, 10):
            x = bar.left() + bar.width() * db / 60
            p.drawLine(QtCore.QPointF(x, bar.bottom() + 1), QtCore.QPointF(x, bar.bottom() + 4))
            p.drawText(QtCore.QRectF(x - 20, bar.bottom() + 4, 40, 14), QtCore.Qt.AlignCenter, f"+{db}")
        p.setPen(QtGui.QColor("#dfe6ee" if self.on else "#5a616c"))
        f.setBold(True)
        p.setFont(f)
        text = f"S/N {self.snr:4.1f} dB · {self.level:6.1f} dBFS" if self.on else T("receiver stopped")
        p.drawText(QtCore.QRectF(r.left() + 8, r.bottom() - 15, r.width() - 70, 14),
                   QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, text)
        if self.on and self.closed:
            p.setPen(QtGui.QColor("#ff3426"))
            p.drawText(QtCore.QRectF(r.right() - 60, r.bottom() - 15, 54, 14),
                       QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, "SQL")


class VoicePanel(W.QWidget):
    def __init__(self, store, sats_host, sounds=None, parent=None):
        super().__init__(parent)
        self.store, self.sats_host, self.sounds = store, sats_host, sounds
        outer = W.QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        lay = W.QHBoxLayout()
        outer.addLayout(lay)
        outer.addStretch(1)                               # taller dock: the controls stay at the top

        # demodulator + filter
        g1 = W.QGroupBox(T("Demodulator"))
        l1 = W.QGridLayout(g1)
        self.mode_keys = {}
        group = W.QButtonGroup(self)
        group.setExclusive(True)
        for i, m in enumerate(VOICE_MODES):
            b = W.QToolButton()
            b.setText(m)
            b.setCheckable(True)
            b.setMinimumSize(64, 34)
            b.setObjectName("modeKey")
            b.clicked.connect(lambda _c, m=m: self.choose_mode(m))
            group.addButton(b)
            l1.addWidget(b, 0, i)
            self.mode_keys[m] = b
        l1.addWidget(W.QLabel(T("Filter")), 1, 0)
        self.filter = W.QComboBox()
        self.filter.currentIndexChanged.connect(self.filter_changed)
        l1.addWidget(self.filter, 1, 1, 1, 3)
        lay.addWidget(g1)

        # AGC + squelch
        g2 = W.QGroupBox("AGC · " + T("Squelch"))
        l2 = W.QGridLayout(g2)
        self.agc_keys = {}
        agroup = W.QButtonGroup(self)
        agroup.setExclusive(True)
        for i, a in enumerate(AGC_NAMES):
            b = W.QToolButton()
            b.setText(a)
            b.setCheckable(True)
            b.setMinimumSize(58, 30)
            b.clicked.connect(lambda _c, a=a: self.choose_agc(a))
            agroup.addButton(b)
            l2.addWidget(b, 0, i)
            self.agc_keys[a] = b
        self.sql = W.QSlider(QtCore.Qt.Horizontal)
        self.sql.setRange(0, 40)
        self.sql.setValue(int(self.setting("voice_sql", 0)))
        self.sql.setToolTip(T("Squelch: the audio opens when the channel is this many dB over the floor (0 = always open)"))
        self.sql_label = W.QLabel()
        self.sql_label.setMinimumWidth(56)
        self.sql.valueChanged.connect(self.sql_changed)
        l2.addWidget(W.QLabel(T("Squelch")), 1, 0)
        l2.addWidget(self.sql, 1, 1, 1, 2)
        l2.addWidget(self.sql_label, 1, 3)
        lay.addWidget(g2)

        # tuning
        g3 = W.QGroupBox(T("Tuning"))
        l3 = W.QGridLayout(g3)
        self.down = W.QToolButton()
        self.down.setText("◀")
        self.up = W.QToolButton()
        self.up.setText("▶")
        for b in (self.down, self.up):
            b.setMinimumSize(44, 34)
            b.setAutoRepeat(True)
            b.setAutoRepeatInterval(180)
        self.down.clicked.connect(lambda: self.step_tune(-1))
        self.up.clicked.connect(lambda: self.step_tune(+1))
        self.step = W.QComboBox()
        for hz in STEPS_HZ:
            self.step.addItem(step_label(hz), hz)
        self.step.setCurrentIndex(max(0, self.step.findData(int(self.setting("voice_step", 1000)))))
        self.step.currentIndexChanged.connect(lambda _i: self.save("voice_step", self.step.currentData()))
        self.freq = W.QLabel("—")
        self.freq.setStyleSheet("color:#32ff6e; font-weight:bold")
        l3.addWidget(self.down, 0, 0)
        l3.addWidget(self.step, 0, 1)
        l3.addWidget(self.up, 0, 2)
        l3.addWidget(self.freq, 1, 0, 1, 3)
        lay.addWidget(g3)

        # meter + volume
        g4 = W.QGroupBox("S-meter")
        l4 = W.QGridLayout(g4)
        self.meter = SMeter()
        l4.addWidget(self.meter, 0, 0, 1, 2)
        l4.addWidget(W.QLabel(T("Volume")), 1, 0)
        self.vol = W.QSlider(QtCore.Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.valueChanged.connect(self.vol_changed)
        l4.addWidget(self.vol, 1, 1)
        lay.addWidget(g4, 1)

        self.note = W.QLabel(T("Click a signal on the spectrum, or RX START. TX with the microphone: next phase."))
        self.note.setWordWrap(True)
        self.note.setMaximumWidth(230)
        self.note.setStyleSheet("color:#8a93a0")
        lay.addWidget(self.note)

        self.agc_name = str(self.setting("voice_agc", "MED")).upper()
        if self.agc_name not in AGC_NAMES:
            self.agc_name = "MED"
        self.agc_keys[self.agc_name].setChecked(True)
        self.sql_changed(self.sql.value(), save=False)
        self.mode = None
        self.sync_mode("USB")
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    # --- settings --------------------------------------------------------------------------------------------
    def setting(self, key, default):
        if self.store is None:
            return default
        v = self.store.value(key, default)
        return default if v is None else v

    def save(self, key, value):
        if self.store is not None:
            self.store.setValue(key, value)

    def filter_hz(self, mode):
        allowed = sdr_audio.FILTERS[mode]
        try:
            hz = int(float(self.setting(filter_key(mode), sdr_audio.DEFAULT_FILTER[mode])))
        except (TypeError, ValueError):
            hz = sdr_audio.DEFAULT_FILTER[mode]
        return hz if hz in allowed else sdr_audio.DEFAULT_FILTER[mode]

    # --- the MONITOR SDR ---------------------------------------------------------------------------------------
    def sats(self):
        return self.sats_host() if self.sats_host is not None else None

    def monitor(self):
        w = self.sats()
        return w.mon if w is not None else None

    def apply(self, mon):
        """Called by the Satellites window after every opening of the MONITOR SDR in the FONIA mode."""
        mode = mon.mode
        if mode in sdr_audio.FILTERS:
            mon.set_filter(self.filter_hz(mode), mode)
        mon.set_agc(self.agc_name)
        mon.set_squelch(self.sql.value())
        self.show_passband(mode)

    def show_passband(self, mode):
        w = self.sats()
        if w is not None and mode in sdr_audio.FILTERS:
            w.mrf.custom_passband = (mode, passband(mode, self.filter_hz(mode)))
            w.mrf.update()

    def sync_mode(self, mode):
        """Keys and filter list of the demodulator `mode` (CW of the CW mode shown as USB)."""
        if mode not in VOICE_MODES:
            mode = "USB"
        if mode == self.mode:
            return
        self.mode = mode
        self.mode_keys[mode].setChecked(True)
        self.filter.blockSignals(True)
        self.filter.clear()
        for hz in sdr_audio.FILTERS[mode]:
            self.filter.addItem(filter_label(mode, hz), hz)
        self.filter.setCurrentIndex(max(0, self.filter.findData(self.filter_hz(mode))))
        self.filter.blockSignals(False)
        self.show_passband(mode)

    def choose_mode(self, mode):
        self.sync_mode(mode)
        w = self.sats()
        if w is not None and w.mmode.currentData() != mode:
            w.mmode.setCurrentIndex(max(0, w.mmode.findData(mode)))      # the monitor reopens (mon_setup)
        if self.sounds is not None:
            self.sounds.play("key")

    def filter_changed(self, _i):
        hz = self.filter.currentData()
        if hz is None or self.mode is None:
            return
        self.save(filter_key(self.mode), int(hz))
        mon = self.monitor()
        if mon is not None and mon.mode == self.mode:
            mon.set_filter(hz, self.mode)
        self.show_passband(self.mode)

    def choose_agc(self, name):
        self.agc_name = name
        self.save("voice_agc", name)
        mon = self.monitor()
        if mon is not None:
            mon.set_agc(name)

    def sql_changed(self, v, save=True):
        self.sql_label.setText(T("OFF") if v == 0 else f"{v} dB")
        if save:
            self.save("voice_sql", int(v))
        mon = self.monitor()
        if mon is not None:
            mon.set_squelch(v)

    def vol_changed(self, v):
        w = self.sats()
        if w is not None and w.vol.value() != v:
            w.vol.setValue(v)

    def step_tune(self, sign):
        w = self.sats()
        if w is None or w.mon_row is None:
            self.note.setText(T("Click a signal on the spectrum first: then the arrows move by the step."))
            return
        hz = int(self.step.currentData() or 1000)
        dial = w.target_dial()
        if hz >= 5000:                                     # channel steps: on the channel grid
            new = (round(dial * 1e6 / hz) + sign) * hz / 1e6
        else:
            new = dial + sign * hz / 1e6
        w.manual_tune(new)

    def poll(self):
        if not self.isVisible():
            return
        w = self.sats()
        if w is None:
            return
        if self.vol.value() != w.vol.value():
            self.vol.blockSignals(True)
            self.vol.setValue(w.vol.value())
            self.vol.blockSignals(False)
        m = w.mmode.currentData()
        if m in VOICE_MODES and m != self.mode:
            self.sync_mode(m)
        mon = w.mon
        if mon is None:
            self.meter.set_values(-150.0, 0.0, False, on=False)
            self.freq.setText("—")
            return
        level, snr, closed = mon.meter()
        self.meter.set_values(level, snr, closed, on=True)
        fhz = mon.demod.filter_hz() if mon.mode in sdr_audio.FILTERS else 0
        self.freq.setText(" · ".join(x for x in (f"{mon.dial:.5f} MHz", mon.mode,
                                                 filter_label(mon.mode, fhz) if fhz else "") if x))
