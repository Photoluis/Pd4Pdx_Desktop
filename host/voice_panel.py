"""FONIA (voice) page of the main window, v0.34.0 (phase 5 of the operating modes, RX only).

The receiver is the RX DSP MONITOR of the Satellites window (shown above this page with its channel spectrum): this
page chooses its demodulator FM / AM / USB / LSB, the filter width of each mode, the AGC speed, the squelch and the
tuning step, and shows an S-meter (level of the filtered channel and S/N over the floor followed by the meter).
The settings are applied to the RX DSP MONITOR only in the FONIA mode (MainWindow sets sat_win.mon_setup).
v0.35.0 TX: microphone (any input device) -> voice_tx (USB / LSB / AM / FM with CTCSS) -> ADALM-Pluto, HackRF One
or an IQ file (test, no RF). PTT here or on the display row; Pluto / HackRF only after a confirmation (Yes / Yes until
I close the program / No); time-out timer; the receiver audio is muted while transmitting (except QO-100, where you
listen to your own downlink with headphones), the HackRF (half duplex) stops its RX DSP MONITOR first."""
import os
import tempfile
import time

import numpy as np
from qt import QtCore, QtGui
import qt_audio as M
from qt import QtWidgets as W

import rade_dv
import sdr_audio
import tx_board
import voice_tx
from i18n import T

TX_KINDS = {"pluto": ("ADALM-Pluto", (70.0, 6000.0), (-89.75, 0.0), -20.0),
            "plutoplus": ("PLUTO+", (70.0, 6000.0), (-89.75, 0.0), -40.0),
            "hackrf": ("HackRF One", (1.0, 6000.0), (-47.0, 0.0), -20.0),
            "file": ("IQ file (test, no RF)", (1.0, 6000.0), (-89.75, 0.0), -20.0)}
FILE_PATH = os.path.join(tempfile.gettempdir(), "pd4pdx_voice_tx.cf32")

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


class MicMeter(W.QWidget):
    """Microphone level after the chain: bar -40..0 dBFS, red over -3."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = -120.0
        self.setFixedHeight(16)
        self.setMinimumWidth(120)

    def set_db(self, db):
        self.db = db
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        r = self.rect()
        p.fillRect(r, QtGui.QColor("#20242b"))
        frac = min(1.0, max(0.0, (self.db + 40) / 40))
        col = "#ff3426" if self.db > -3 else "#ffd21f" if self.db > -12 else "#32ff6e"
        p.fillRect(QtCore.QRectF(0, 0, r.width() * frac, r.height()), QtGui.QColor(col))
        p.setPen(QtGui.QColor("#dfe6ee"))
        p.drawText(r, QtCore.Qt.AlignCenter, "MIC" if self.db < -100 else f"MIC {self.db:.0f} dB")


class VoicePanel(W.QWidget):
    tx_changed = QtCore.pyqtSignal(bool)

    def __init__(self, store, sats_host, sounds=None, parent=None, log=print):
        super().__init__(parent)
        self.store, self.sats_host, self.sounds, self.log = store, sats_host, sounds, log
        self.sender = self.iq = self.chain = self.audio = self.io = None
        self.rf_ok_session = False
        self.tx_t0 = 0.0
        self.muted_vol = None
        self.restart_monitor = False
        outer = W.QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        lay = W.QHBoxLayout()
        outer.addLayout(lay)
        outer.addWidget(self.build_dv())
        outer.addLayout(self.build_tx())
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
        self.dv_key = W.QToolButton()                      # v0.75.0: digital voice on the SSB channel
        self.dv_key.setText("DV")
        self.dv_key.setCheckable(True)
        self.dv_key.setMinimumSize(64, 34)
        self.dv_key.setObjectName("modeKey")
        self.dv_key.setToolTip(T("Digital voice RADE (FreeDV), RX and TX, on the USB / LSB channel"))
        self.dv_key.clicked.connect(self.set_dv)
        l1.addWidget(self.dv_key, 0, len(VOICE_MODES))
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

        self.note = W.QLabel(T("Click a signal on the spectrum, or RX START. PTT = transmit with the microphone."))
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

    # --- digital voice (v0.75.0) ----------------------------------------------------------------------------------
    def build_dv(self):
        self.dv = None                                     # rade_dv.Rx while the DV receiver works
        self.dv_seen = 0
        self.dv_call = None                                # set by the main window: tunes the FreeDV frequency
        self.dv_bar = W.QFrame()
        row = W.QHBoxLayout(self.dv_bar)
        row.setContentsMargins(8, 2, 8, 2)
        t = W.QLabel("DV · RADE")
        t.setStyleSheet("color:#4fc3ff; font-weight:bold")
        row.addWidget(t)
        self.dv_mode = W.QComboBox()
        for m in rade_dv.MODES:
            self.dv_mode.addItem("RX " + m, m)
        self.dv_mode.setCurrentIndex(max(0, self.dv_mode.findData(str(self.setting("voice_dv_rx", rade_dv.AUTO)))))
        self.dv_mode.setToolTip(T("RADE V1 and V2 do not understand each other. AUTO receives both"))
        self.dv_mode.currentIndexChanged.connect(lambda _i: (self.save("voice_dv_rx", self.dv_mode.currentData()),
                                                             self.dv_reset()))
        self.dv_tx_mode = W.QComboBox()
        for m in (rade_dv.V1, rade_dv.V2):
            self.dv_tx_mode.addItem("TX " + m, m)
        self.dv_tx_mode.setCurrentIndex(max(0, self.dv_tx_mode.findData(str(self.setting("voice_dv_tx", rade_dv.V1)))))
        self.dv_tx_mode.currentIndexChanged.connect(lambda _i: self.save("voice_dv_tx", self.dv_tx_mode.currentData()))
        self.dv_call_btn = W.QPushButton(T("FreeDV frequency"))
        self.dv_call_btn.setToolTip(T("Tunes the FreeDV calling frequency of this band (QO-100: 10489.640 MHz)"))
        self.dv_call_btn.clicked.connect(lambda _c=False: self.dv_call and self.dv_call())
        self.dv_centre = W.QPushButton(T("Centre"))
        self.dv_centre.setToolTip(T("Moves the dial onto the station received"))
        self.dv_centre.clicked.connect(lambda _c=False: self.dv_to_centre())
        self.dv_state = W.QLabel("")
        for w in (self.dv_mode, self.dv_tx_mode, self.dv_call_btn, self.dv_centre):
            row.addWidget(w)
        row.addWidget(self.dv_state, 1)
        self.dv_bar.setVisible(False)
        return self.dv_bar

    def dv_on(self):
        return self.dv_key.isChecked()

    def set_dv(self, on):
        on = bool(on)
        if on and not rade_dv.available():
            self.dv_key.setChecked(False)
            self.note.setText(f"DV: {rade_dv.error()}")
            self.log(f"DV: {rade_dv.error()}")
            return
        if self.on_air():                                  # not in the middle of a transmission
            self.dv_key.setChecked(not on)
            return
        self.dv_key.setChecked(on)
        self.dv_bar.setVisible(on)
        w = self.sats()
        if on and self.mode not in ("USB", "LSB"):
            mhz = w.mon.dial if w is not None and w.mon is not None else self.tx_freq.value()
            self.choose_mode("LSB" if 1.0 < mhz < 10.0 and not 5.2 < mhz < 5.5 else "USB")
        self.dv_reset()
        if w is not None:
            w.voice_hook = self.dv_audio if on else None
        mon = self.monitor()
        if mon is not None:
            mon.set_squelch(0 if on else self.sql.value())

    def dv_reset(self):
        if self.dv is not None:
            self.dv.close()
        self.dv = rade_dv.Rx(self.dv_mode.currentData()) if self.dv_on() else None
        self.show_dv()

    def dv_audio(self, a):
        """Audio of the RX DSP MONITOR -> decoded speech; None = nothing decoded, the audio itself is heard."""
        if self.dv is None:
            return None
        said = self.dv.run(a)
        return said if self.dv.active is not None or len(said) else None

    def dv_to_centre(self):
        w = self.sats()
        s = self.dv.state() if self.dv is not None else None
        if w is None or w.mon is None or not s or not s["sync"]:
            return
        side = -1 if w.mon.mode == "LSB" else 1
        w.manual_tune(w.target_dial() + side * s["foff"] / 1e6)
        self.dv_reset()

    def show_dv(self):
        s = self.dv.state() if self.dv is not None else None
        self.dv_centre.setEnabled(bool(s and s["sync"] and abs(s["foff"]) >= 5))
        if s is None:
            return
        if self.monitor() is None:
            text, col = T("receiver stopped"), "#8a93a0"
        elif s["sync"]:
            text = "● " + s["mode"] + (f" · S/N {s['snr']:.0f} dB" if s["snr"] is not None else "") + f" · {s['foff']:+.0f} Hz"
            col = "#32ff6e"
        else:
            text, col = "○ " + T("searching ±300 Hz"), "#ffc93c"
        self.dv_state.setText(text)
        self.dv_state.setStyleSheet(f"color:{col}; font-weight:bold")

    # --- TX section (v0.35.0) -----------------------------------------------------------------------------------
    def build_tx(self):
        g = W.QGroupBox(T("Voice TX"))
        outer = W.QVBoxLayout(g)
        row = W.QHBoxLayout()
        outer.addLayout(row)
        self.tx_kind = W.QComboBox()
        for k, (label, _r, _l, _d) in TX_KINDS.items():
            self.tx_kind.addItem(T(label), k)
        self.tx_kind.setCurrentIndex(max(0, self.tx_kind.findData(str(self.setting("voice_tx_kind", "file")))))
        self.tx_freq = W.QDoubleSpinBox()
        self.tx_freq.setDecimals(6)
        self.tx_freq.setSuffix(" MHz")
        self.tx_freq.setMinimumWidth(150)
        self.tx_freq.setToolTip(T("TX frequency (suppressed carrier in SSB). With TX⇄RX SYNC it follows the receiver; "
                                  "QO-100 NB: the uplink of the downlink you listen to"))
        self.tx_level = W.QDoubleSpinBox()
        self.tx_level.setDecimals(2)
        self.tx_level.setSuffix(" dB")
        self.tx_level.setToolTip(T("SDR output level below the maximum (Pluto: attenuation; HackRF: TX VGA 0..47 dB)"))
        self.hackrf_amp = W.QCheckBox("RF amp")
        self.hackrf_amp.setToolTip(T("HackRF RF amplifier (+11 dB)"))
        self.hackrf_amp.setChecked(str(self.setting("voice_hackrf_amp", "false")).lower() == "true")
        self.mic = W.QComboBox()
        self.mic.setMinimumWidth(180)
        self.fill_mics()
        self.mic_gain = W.QSpinBox()
        self.mic_gain.setRange(-20, 30)
        self.mic_gain.setSuffix(" dB")
        self.mic_gain.setValue(int(self.setting("voice_mic_gain", 0)))
        self.mic_gain.setToolTip(T("Microphone gain"))
        self.comp = W.QCheckBox(T("Compressor"))
        self.comp.setChecked(str(self.setting("voice_comp", "true")).lower() == "true")
        self.comp_db = W.QComboBox()                       # v0.51.0: voice processing
        for d in voice_tx.COMP_DEPTHS:
            self.comp_db.addItem(f"+{d} dB", d)
        self.comp_db.setCurrentIndex(max(0, self.comp_db.findData(int(self.setting("voice_comp_db", 20)))))
        self.comp_db.setToolTip(T("Compressor depth: how much the quiet syllables are raised"))
        self.eq = W.QComboBox()
        for k, name in voice_tx.EQ_NAMES.items():
            self.eq.addItem("EQ " + T(name), k)
        self.eq.setCurrentIndex(max(0, self.eq.findData(str(self.setting("voice_eq", "flat")))))
        self.eq.setToolTip(T("Equaliser of the microphone (inside 250-2800 Hz)"))
        self.gate = W.QComboBox()
        for d in voice_tx.GATE_LEVELS:
            self.gate.addItem(T("gate off") if d == 0 else f"gate {d} dBFS", d)
        self.gate.setCurrentIndex(max(0, self.gate.findData(int(self.setting("voice_gate", 0)))))
        self.gate.setToolTip(T("Noise gate: below this microphone level the audio is lowered by 30 dB "
                               "(room noise, fan) after 250 ms"))
        self.fm_dev = W.QComboBox()
        for d in voice_tx.FM_DEVIATIONS:
            self.fm_dev.addItem(f"FM ±{d / 1000:g} kHz", d)
        self.fm_dev.setCurrentIndex(max(0, self.fm_dev.findData(float(self.setting("voice_fm_dev", 2500.0)))))
        self.ctcss = W.QComboBox()
        for c in voice_tx.CTCSS:
            self.ctcss.addItem(T("no CTCSS") if c == 0 else f"CTCSS {c:.1f} Hz", c)
        self.ctcss.setCurrentIndex(max(0, self.ctcss.findData(float(self.setting("voice_ctcss", 0.0)))))
        self.tot = W.QSpinBox()
        self.tot.setRange(1, 30)
        self.tot.setSuffix(" min")
        self.tot.setValue(int(self.setting("voice_tot", 5)))
        self.tot.setToolTip(T("Time-out: the transmission stops by itself after this time"))
        self.mic_meter = MicMeter()
        self.ptt = W.QPushButton("PTT")
        self.ptt.setCheckable(True)
        self.ptt.setMinimumSize(110, 36)
        self.ptt.toggled.connect(self.ptt_toggled)
        self.tx_state = W.QLabel("")
        self.tx_state.setStyleSheet("color:#8a93a0")
        for label, w in ((T("Transmitter"), self.tx_kind), ("TX", self.tx_freq), (T("Level"), self.tx_level),
                         ("", self.hackrf_amp), (T("Microphone"), self.mic), ("", self.mic_gain),
                         ("", self.fm_dev), ("", self.ctcss), ("TOT", self.tot), ("", self.mic_meter),
                         ("", self.ptt)):
            if label:
                row.addWidget(W.QLabel(label))
            row.addWidget(w)
        row.addWidget(self.tx_state, 1)
        dsp = W.QHBoxLayout()                              # v0.51.0: second line = voice processing
        dsp.addWidget(W.QLabel(T("Voice DSP")))
        for w in (self.eq, self.gate, self.comp, self.comp_db):
            dsp.addWidget(w)
        dsp.addStretch(1)
        outer.addLayout(dsp)
        self.tx_kind.currentIndexChanged.connect(lambda _i: self.kind_changed())
        self.tx_freq.valueChanged.connect(lambda v: self.save(f"voice_{self.kind()}_freq", float(v)))
        self.tx_level.valueChanged.connect(lambda v: self.save(f"voice_{self.kind()}_level", float(v)))
        self.hackrf_amp.toggled.connect(lambda on: self.save("voice_hackrf_amp", "true" if on else "false"))
        self.mic.currentIndexChanged.connect(lambda _i: self.save("voice_mic", self.mic.currentText()))
        self.mic_gain.valueChanged.connect(self.mic_gain_changed)
        self.comp.toggled.connect(self.comp_changed)
        self.comp_db.currentIndexChanged.connect(lambda _i: self.dsp_changed("voice_comp_db", self.comp_db))
        self.eq.currentIndexChanged.connect(lambda _i: self.dsp_changed("voice_eq", self.eq))
        self.gate.currentIndexChanged.connect(lambda _i: self.dsp_changed("voice_gate", self.gate))
        self.fm_dev.currentIndexChanged.connect(lambda _i: self.save("voice_fm_dev", self.fm_dev.currentData()))
        self.ctcss.currentIndexChanged.connect(lambda _i: self.save("voice_ctcss", self.ctcss.currentData()))
        self.tot.valueChanged.connect(lambda v: self.save("voice_tot", int(v)))
        self.kind_changed()
        self.tx_timer = QtCore.QTimer(self)
        self.tx_timer.setInterval(40)
        self.tx_timer.timeout.connect(self.tx_poll)
        return self.wrap(g)

    @staticmethod
    def wrap(widget):
        lay = W.QHBoxLayout()
        lay.addWidget(widget)
        return lay

    def kind(self):
        return self.tx_kind.currentData() or "file"

    def kind_changed(self):
        k = self.kind()
        _label, rng, lvl, lvl_def = TX_KINDS[k]
        self.save("voice_tx_kind", k)
        for box, r, key, d in ((self.tx_freq, rng, f"voice_{k}_freq", 2400.250 if k != "hackrf" else 145.500),
                               (self.tx_level, lvl, f"voice_{k}_level", lvl_def)):
            box.blockSignals(True)
            box.setRange(*r)
            try:
                box.setValue(float(self.setting(key, d)))
            except (TypeError, ValueError):
                box.setValue(d)
            box.blockSignals(False)
        self.hackrf_amp.setVisible(k == "hackrf")

    def set_tx_kind(self, kind):
        """The TX tile of the main window (pluto / hackrf) chooses the transmitter (not while on the air)."""
        if self.on_air() or kind not in TX_KINDS:
            return False
        i = self.tx_kind.findData(kind)
        if i >= 0 and i != self.tx_kind.currentIndex():
            self.tx_kind.setCurrentIndex(i)
            return True
        return False

    def fill_mics(self):
        want = str(self.setting("voice_mic", ""))
        self.mic.clear()
        self.mic.addItem(T("Default microphone"), None)
        for d in M.QAudioDeviceInfo.availableDevices(M.QAudio.AudioInput):
            self.mic.addItem(d.deviceName(), d)
        i = self.mic.findText(want) if want else 0
        self.mic.setCurrentIndex(max(0, i))

    def mic_gain_changed(self, v):
        self.save("voice_mic_gain", int(v))
        if self.chain is not None:
            self.chain.set_gain_db(v)

    def dsp_changed(self, key, box):
        self.save(key, box.currentData())
        c = self.chain
        if c is not None and not self.dv_on():             # applied on the air at once
            c.set_eq(self.eq.currentData())
            c.set_gate_db(self.gate.currentData())
            c.set_comp_db(self.comp_db.currentData())

    def comp_changed(self, on):
        self.save("voice_comp", "true" if on else "false")
        if self.chain is not None and not self.dv_on():
            self.chain.compressor = on

    # --- TX engine ---------------------------------------------------------------------------------------------
    def on_air(self):
        return self.sender is not None

    def ptt_toggle(self):
        self.ptt.setChecked(not self.ptt.isChecked())

    def set_ptt(self, on):
        self.ptt.blockSignals(True)
        self.ptt.setChecked(on)
        self.ptt.blockSignals(False)
        self.ptt.setText("PTT STOP" if on else "PTT")
        self.ptt.setStyleSheet("background:#c0182a; color:white; font-weight:bold" if on else "")

    def rf_confirm(self, *_what):
        """v0.41.0 (the user): no question before the RF: the PTT goes on the air at once."""
        return True

    def tx_mode(self):
        m = self.mode or "USB"
        return m if m in voice_tx.MODES else "USB"

    def tx_label(self):
        m = self.tx_mode()
        return f"DV {self.dv_tx_mode.currentData()} {m}" if self.dv_on() and m in ("USB", "LSB") else m

    def ptt_toggled(self, on):
        if on:
            self.start_tx()
        else:
            self.stop_tx()

    def open_mic(self):
        dev = self.mic.currentData() or M.QAudioDeviceInfo.defaultInputDevice()
        fmt = M.QAudioFormat()
        fmt.setSampleRate(48000)
        fmt.setChannelCount(1)
        fmt.setSampleSize(16)
        fmt.setCodec("audio/pcm")
        fmt.setByteOrder(M.QAudioFormat.LittleEndian)
        fmt.setSampleType(M.QAudioFormat.SignedInt)
        if not dev.isFormatSupported(fmt):
            fmt = dev.nearestFormat(fmt)
        self.fmt = fmt
        self.audio = M.QAudioInput(dev, fmt, self)
        self.audio.setBufferSize(fmt.sampleRate() * fmt.channelCount() * fmt.sampleSize() // 8 // 5)
        self.io = self.audio.start()
        if self.io is None:
            raise RuntimeError(T("microphone not available"))
        return fmt.sampleRate()

    def mic_samples(self):
        data = bytes(self.io.readAll()) if self.io is not None else b""
        if not data:
            return np.zeros(0, np.float32)
        f = self.fmt
        if f.sampleSize() == 16:
            x = np.frombuffer(data[:len(data) // 2 * 2], "<i2").astype(np.float32) / 32768
        elif f.sampleSize() == 32 and f.sampleType() == M.QAudioFormat.Float:
            x = np.frombuffer(data[:len(data) // 4 * 4], "<f4").astype(np.float32)
        elif f.sampleSize() == 32:
            x = np.frombuffer(data[:len(data) // 4 * 4], "<i4").astype(np.float32) / 2 ** 31
        else:
            x = (np.frombuffer(data, np.uint8).astype(np.float32) - 128) / 128
        ch = max(1, f.channelCount())
        if ch > 1:
            x = x[:len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
        return x

    def start_tx(self):
        mode = self.tx_mode()
        k = self.kind()
        f = self.tx_freq.value()
        if self.on_air():
            return
        if tx_board.refused(k, "VOICE"):                   # v0.77.0: ESP32 as TX tile
            self.set_ptt(False)
            return
        if not self.rf_confirm(mode):
            self.set_ptt(False)
            return
        w = self.sats()
        mon = w.mon if w is not None else None
        try:
            if k == "hackrf" and mon is not None and mon.kind == "hackrf":     # half duplex: the RX first stops
                self.restart_monitor = True
                w.mstart.setChecked(False)
            fs = self.open_mic()
            self.chain = voice_tx.MicChain(fs, self.mic_gain.value(), self.comp.isChecked(), self.eq.currentData(),
                                           self.gate.currentData(), self.comp_db.currentData())
            if self.dv_on() and mode in ("USB", "LSB"):    # v0.75.0
                self.chain = voice_tx.MicChain(fs, self.mic_gain.value(), False, wide=True)   # no compressor: the coder
                self.iq = rade_dv.DvIq(self.dv_tx_mode.currentData(), mode, pace=(k == "file"))
            else:
                self.iq = voice_tx.VoiceIq(mode, fm_dev=float(self.fm_dev.currentData() or 2500.0),
                                       ctcss=float(self.ctcss.currentData() or 0.0) if mode == "FM" else 0.0,
                                           pace=(k == "file"))
            log = lambda line: QtCore.QMetaObject.invokeMethod(self.tx_state, "setText", QtCore.Qt.QueuedConnection,
                                                               QtCore.Q_ARG(str, line))
            if k != "file":
                import ptt_relay
                ptt_relay.before_tx()                      # v0.51.0
            self.sender = voice_tx.make_sender(k, self.iq, f, self.tx_level.value(), self.store,
                                               self.hackrf_amp.isChecked(), FILE_PATH, log=log)
            self.sender.start()
        except Exception as e:
            self.tx_state.setText(f"TX: {e}")
            self.log(f"Voice TX: {e}")
            self.cleanup_tx()
            self.sender = self.iq = None
            self.set_ptt(False)
            return
        self.tx_t0 = time.time()
        own_sat = w is not None and str(self.setting("own_listen_sat", "false")).lower() == "true" and \
            getattr(w, "mon_sat", None) and getattr(w, "mon_row", None) and w.mon_row[1] and abs(w.mon_row[1] - f) < 1.0
        if w is not None and not (2400.0 <= f <= 2400.5) and not own_sat:   # no acoustic loop; own downlink stays
            self.muted_vol = w.vol.value()
            if w.live.out is not None:
                w.live.out.setVolume(0.0)
        self.tx_timer.start()
        self.set_ptt(True)
        self.log(f"Voice TX {self.tx_label()} {f:.6f} MHz · {TX_KINDS[k][0]}" + (f" ({FILE_PATH})" if k == "file" else ""))
        if self.sounds is not None:
            self.sounds.play("tx_on")
        self.tx_changed.emit(True)

    def tx_poll(self):
        if self.iq is None:
            return
        x = self.mic_samples()
        if len(x) and self.chain is not None:
            a = self.chain.run(x)
            if not self.iq.stopping:
                self.iq.push(a)
            self.mic_meter.set_db(self.chain.peak_db)
        s = self.sender
        if s is not None and not s.is_alive():
            if s.error:
                self.log(f"Voice TX: {s.error}")
                self.tx_state.setText(f"TX: {s.error}")
            self.finish_tx()
            return
        if self.iq.stopping:
            if time.time() - getattr(self, "stop_t", time.time()) > 2.0:     # the sender did not end by itself
                s.stop()
            return
        if time.time() - self.tx_t0 > self.tot.value() * 60:
            self.log(T("Voice TX: time-out ({m} min)").format(m=self.tot.value()))
            self.stop_tx()

    def stop_tx(self):
        if self.iq is None:
            self.set_ptt(False)
            return
        self.stop_t = time.time()
        self.iq.stop()                                     # 10 ms ramp, then the sender ends by itself

    def cleanup_tx(self):
        if self.audio is not None:
            self.audio.stop()
        self.audio = self.io = None
        self.chain = None
        self.mic_meter.set_db(-120.0)

    def finish_tx(self):
        self.tx_timer.stop()
        self.cleanup_tx()
        self.sender = self.iq = None
        w = self.sats()
        if w is not None and self.muted_vol is not None and w.live.out is not None:
            w.live.out.setVolume(w.vol.value() / 100)
        self.muted_vol = None
        if self.restart_monitor and w is not None:
            self.restart_monitor = False
            w.mstart.setChecked(True)
        self.set_ptt(False)
        if self.sounds is not None:
            self.sounds.play("tx_off")
        self.tx_changed.emit(False)

    def shutdown(self):
        """Window closing: the transmission stops now."""
        if self.sender is not None:
            self.iq.stop()
            self.sender.stop()
            self.finish_tx()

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

    # --- the RX DSP MONITOR ---------------------------------------------------------------------------------------
    def sats(self):
        return self.sats_host() if self.sats_host is not None else None

    def monitor(self):
        w = self.sats()
        return w.mon if w is not None else None

    def apply(self, mon):
        """Called by the Satellites window after every opening of the RX DSP MONITOR in the FONIA mode."""
        mode = mon.mode
        if mode in sdr_audio.FILTERS:
            mon.set_filter(self.filter_hz(mode), mode)
        mon.set_agc(self.agc_name)
        mon.set_squelch(0 if self.dv_on() else self.sql.value())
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
        if mode not in ("USB", "LSB") and self.dv_on():
            self.set_dv(False)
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
        if mon is not None and not self.dv_on():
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
            if m not in ("USB", "LSB") and self.dv_on():    # a click in an FM segment
                self.set_dv(False)
        self.show_dv()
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
