"""CW TX with the LMX2595 (USBDAALBFER), the ADALM-Pluto or the HackRF One: a window of Pd4Pdx Desktop, also runnable alone (python cw_window.py).

Bands from 3 cm up (IARU R1 narrow-band centres): 3 cm comes straight from the LMX2595 (10..15 GHz fundamental);
1.2 cm and up need an external multiplier xN after the LMX (the LMX is tuned to RF / N; the frequency step and the
phase noise are multiplied by N, +20 log N dB). Nothing is sent to the LMX until CONNECT; RF only with TX or TUNE,
both pressed by the user; output OFF at STOP, on close and on any error.
Text: Morse with prosigns (<AR> <SK> <BT> <KN>), automatic completion of ham abbreviations and Q codes while typing,
macros {QRZ} {LOC}, 6 memories, repeat for beacons."""
import os
import sys
import time

from qt import QtCore, QtGui
from qt import QtWidgets as W

import lmx2595 as L
import lmx_cw
import tx_board
from i18n import T

# band: (label, NB centre MHz, beacon window, default multiplier)
BANDS = [
    ("3 cm", 10368.200, "10368,800–10368,990", 1),
    ("1,2 cm", 24048.200, "24048,800–24048,995", 2),
    ("6 mm", 47088.200, "47088,800–47088,995", 4),
    ("4 mm", 76032.200, "76032,800–76032,995", 4),
    ("2,5 mm", 122250.200, "122250,800–122250,995", 8),
    ("2 mm", 134928.200, "134928,800–134928,995", 8),
    ("1,2 mm", 248000.200, "248000,800–248000,995", 16),
]
LMX_MAX_HZ = 19_000_000_000

# v0.24.0: CW also from an SDR (carrier on the dial, shaped keying: sdr_cw). (label, CW frequency MHz)
SDR_BANDS = [
    ("10 m", 28.050), ("6 m", 50.090), ("4 m", 70.050), ("2 m", 144.050), ("70 cm", 432.050), ("23 cm", 1296.050),
    ("13 cm", 2320.050), ("QO-100 NB CW", 2400.020), ("9 cm", 3400.050), ("6 cm", 5760.050),
]
# transmitter: (label, frequency range MHz, level range dB, level default dB)
TRANSMITTERS = {
    "lmx": ("LMX2595 (USBDAALBFER)", None, None, None),
    "pluto": ("ADALM-Pluto", (70.0, 6000.0), (-89.75, 0.0), -20.0),
    "plutoplus": ("PLUTO+", (70.0, 6000.0), (-89.75, 0.0), -40.0),
    "hackrf": ("HackRF One", (1.0, 6000.0), (-47.0, 0.0), -20.0),
    "file": ("IQ file (test, no RF)", (1.0, 6000.0), (-89.75, 0.0), -20.0),
}

# abbreviation: meaning (shown in the completion list)
ABBREV = {
    "CQ": "general call", "DE": "from", "K": "over", "KN": "over, only you", "AR": "end of message", "SK": "end of QSO",
    "BK": "break", "R": "received", "RR": "all received", "TU": "thank you", "TNX": "thanks", "FB": "fine business",
    "UR": "your", "RST": "report", "5NN": "599", "599": "report", "73": "best regards", "88": "love and kisses",
    "GM": "good morning", "GA": "good afternoon", "GE": "good evening", "GN": "good night", "OM": "old man",
    "YL": "young lady", "HR": "here", "HW": "how", "HW?": "how copy?", "ES": "and", "PSE": "please", "AGN": "again",
    "NR": "number", "NAME": "name", "OP": "operator", "RIG": "radio", "ANT": "antenna", "PWR": "power", "WX": "weather",
    "TEST": "contest call", "QRL": "frequency busy?", "QRM": "interference", "QRN": "static", "QRO": "more power",
    "QRP": "low power", "QRQ": "faster", "QRS": "slower", "QRT": "stop sending", "QRV": "ready", "QRX": "wait",
    "QRZ": "who calls me?", "QSB": "fading", "QSL": "confirmed", "QSO": "contact", "QSY": "change frequency",
    "QTH": "location", "LOC": "locator", "GL": "good luck", "CUL": "see you later", "DR": "dear", "VY": "very",
    "WID": "with", "SRI": "sorry", "BCN": "beacon", "EME": "moonbounce", "MS": "meteor scatter", "TKS": "thanks",
    "<AR>": "prosign end of message", "<SK>": "prosign end of contact", "<BT>": "prosign separator",
    "<KN>": "prosign over, only you",
}
DEFAULT_MEM = ["CQ CQ CQ DE {QRZ} {QRZ} {QRZ} K", "{QRZ} DE {QRZ} TU 5NN 5NN <BT> QTH {LOC} <AR> K",
               "TU 73 DE {QRZ} <SK>", "VVV VVV VVV DE {QRZ} {QRZ} {LOC} BCN", "QRZ? DE {QRZ} K", "TEST DE {QRZ} {QRZ}"]


class AbbrevEdit(W.QPlainTextEdit):
    """Text box that proposes abbreviations for the word being typed (Tab/Enter accepts, Esc closes)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        model = QtGui.QStandardItemModel(self)
        for k, v in sorted(ABBREV.items()):
            it = QtGui.QStandardItem(f"{k}   ·   {v}")
            it.setData(k, QtCore.Qt.UserRole)
            model.appendRow(it)
        self.completer = W.QCompleter(model, self)
        self.completer.setWidget(self)
        self.completer.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        self.completer.setCompletionMode(W.QCompleter.PopupCompletion)
        self.completer.activated[QtCore.QModelIndex].connect(self.insert_completion)
        self.setPlaceholderText("CQ CQ DE ...")

    def word(self):
        c = self.textCursor()
        text = self.toPlainText()[:c.position()]
        i = len(text)
        while i and not text[i - 1].isspace():
            i -= 1
        return text[i:]

    def insert_completion(self, index):
        key = index.data(QtCore.Qt.UserRole)
        c = self.textCursor()
        for _ in range(len(self.word())):
            c.deletePreviousChar()
        c.insertText(key + " ")
        self.setTextCursor(c)

    def keyPressEvent(self, e):
        popup = self.completer.popup()
        if popup.isVisible() and e.key() in (QtCore.Qt.Key_Tab, QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            idx = popup.currentIndex()
            if not idx.isValid():
                idx = self.completer.completionModel().index(0, 0)
            self.insert_completion(idx)
            popup.hide()
            return
        if popup.isVisible() and e.key() == QtCore.Qt.Key_Escape:
            popup.hide()
            return
        if e.text() and e.text().isalpha():
            e = QtGui.QKeyEvent(e.type(), e.key(), e.modifiers(), e.text().upper())
        super().keyPressEvent(e)
        w = self.word()
        if len(w) >= 1 and not e.text().isspace():
            self.completer.setCompletionPrefix(w)
            if self.completer.completionCount():
                r = self.cursorRect()
                r.setWidth(360)
                self.completer.complete(r)
                return
        popup.hide()


class CwWindow(W.QWidget):
    keyer_done = QtCore.pyqtSignal(str)

    def __init__(self, store=None, qrz="", locator="", serial_factory=None, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.setWindowTitle("CW TX · LMX2595")
        self.store = store
        self.serial_factory = serial_factory
        self.dev = None
        self.keyer = None
        self.qrz, self.locator = qrz, locator
        self.sender = None                 # v0.24.0: SDR sender (sdr_tx.PlutoSender / hackrf.HackrfSender)
        self.cw_iq = None
        lay = W.QVBoxLayout(self)
        top = W.QHBoxLayout()
        self.tx_kind = W.QComboBox()
        for key, (label, *_rest) in TRANSMITTERS.items():
            self.tx_kind.addItem(label, key)
        self.tx_kind.setToolTip("LMX2595: 3 cm and up · ADALM-Pluto 70-6000 MHz · HackRF One 1-6000 MHz "
                                "(carrier on the dial, shaped keying 5 ms) · IQ file: test without RF")
        self.sdr_level = W.QDoubleSpinBox()
        self.sdr_level.setDecimals(2)
        self.sdr_level.setSuffix(" dB")
        self.sdr_level.setToolTip("SDR output level below the maximum (Pluto: attenuation; HackRF: TX VGA 0..47 dB)")
        self.hackrf_amp = W.QCheckBox("HackRF RF amp (+11 dB)")
        self.hackrf_amp.setChecked(str(self.setting("cw_hackrf_amp", "false")).lower() == "true")
        top.addWidget(W.QLabel("Transmitter"))
        top.addWidget(self.tx_kind)
        self.sdr_level_label = W.QLabel("Level")
        top.addWidget(self.sdr_level_label)
        top.addWidget(self.sdr_level)
        top.addWidget(self.hackrf_amp)
        top.addStretch()
        lay.addLayout(top)
        form = W.QGridLayout()
        lay.addLayout(form)

        self.port = W.QComboBox()
        self.port.setEditable(True)
        self.refresh_ports()
        self.connect_button = W.QPushButton("CONNECT")
        self.connect_button.setCheckable(True)
        self.connect_button.toggled.connect(self.toggle_connect)
        self.dev_label = W.QLabel("—")
        form.addWidget(self.lmx_label("USBDAALBFER"), 0, 0)
        form.addWidget(self.port, 0, 1)
        form.addWidget(self.connect_button, 0, 2)
        form.addWidget(self.dev_label, 0, 3, 1, 3)

        self.ref = W.QDoubleSpinBox()
        self.ref.setRange(1, 1000)
        self.ref.setDecimals(6)
        self.ref.setSuffix(" MHz")
        self.ref.setValue(float(self.setting("lmx_ref_mhz", 10.0)))
        self.xo = W.QSpinBox()
        self.xo.setRange(-8192, 8191)
        self.xo.setSuffix(" Hz")
        self.xo.setValue(int(self.setting("lmx_xo_hz", 0)))
        form.addWidget(self.lmx_label("Ref"), 1, 0)
        form.addWidget(self.ref, 1, 1)
        form.addWidget(self.lmx_label("XO corr."), 1, 2)
        form.addWidget(self.xo, 1, 3)

        self.band = W.QComboBox()
        for label, centre, beacon, mult in BANDS:
            self.band.addItem(f"{label} · {centre:.3f} MHz", (centre, mult, beacon))
        self.mult = W.QSpinBox()
        self.mult.setRange(1, 32)
        self.mult.setPrefix("x")
        self.freq = W.QDoubleSpinBox()
        self.freq.setRange(1000, 260000)
        self.freq.setDecimals(6)
        self.freq.setSingleStep(0.001)
        self.freq.setSuffix(" MHz")
        self.band.currentIndexChanged.connect(self.band_changed)
        self.freq.valueChanged.connect(self.show_synth)
        self.mult.valueChanged.connect(self.show_synth)
        self.ref.valueChanged.connect(self.show_synth)
        self.xo.valueChanged.connect(self.show_synth)
        form.addWidget(W.QLabel("Band"), 2, 0)
        form.addWidget(self.band, 2, 1)
        form.addWidget(self.lmx_label("Multiplier"), 2, 2)
        form.addWidget(self.mult, 2, 3)
        form.addWidget(W.QLabel("RF"), 3, 0)
        form.addWidget(self.freq, 3, 1)
        self.synth_label = W.QLabel()
        self.synth_label.setWordWrap(True)
        form.addWidget(self.synth_label, 3, 2, 1, 4)

        # external mixer (the user's: RF and LO ports 4..12 GHz): the LMX is the LO, the IF comes from the Pluto
        # or an ESP32 board (e.g. 2400 MHz + LO 7968 = 10368 MHz)
        self.mixer = W.QCheckBox("LMX = LO of the mixer")
        self.mixer.setToolTip("External mixer, RF and LO ports 4-12 GHz: the LMX2595 makes the LO, the IF comes "
                              "from the Pluto / ESP32. TUNE = LO on; TX CW keys the LO (CW only if the IF carries a carrier).")
        self.mixer.setChecked(str(self.setting("mix_on", "false")).lower() == "true")
        self.if_mhz = W.QDoubleSpinBox()
        self.if_mhz.setRange(1, 6000)
        self.if_mhz.setDecimals(6)
        self.if_mhz.setSuffix(" MHz IF")
        self.if_mhz.setValue(float(self.setting("mix_if_mhz", 2400.2)))
        self.side = W.QComboBox()
        for key in ("sum", "lo_minus_if"):
            self.side.addItem(L.SIDES[key], key)
        self.side.setCurrentIndex(max(0, self.side.findData(self.setting("mix_side", "sum"))))
        for w in (self.mixer, self.if_mhz, self.side):
            (w.toggled if w is self.mixer else w.valueChanged if w is self.if_mhz else w.currentIndexChanged).connect(
                self.show_synth)
        form.addWidget(self.mixer, 5, 0, 1, 2)
        form.addWidget(self.if_mhz, 5, 2, 1, 2)
        form.addWidget(self.side, 5, 4, 1, 2)

        self.level = W.QSpinBox()
        self.level.setRange(0, 31)
        self.level.setValue(int(self.setting("lmx_level", 20)))
        self.wpm = W.QSpinBox()
        self.wpm.setRange(5, 40)
        self.wpm.setSuffix(" WPM")
        self.wpm.setValue(int(self.setting("cw_wpm", 20)))
        self.repeat = W.QSpinBox()
        self.repeat.setRange(0, 600)
        self.repeat.setSuffix(" s")
        self.repeat.setSpecialValueText("no repeat")
        self.repeat.setValue(int(self.setting("cw_repeat_s", 0)))
        form.addWidget(self.lmx_label("Power 0..31"), 4, 0)
        form.addWidget(self.level, 4, 1)
        form.addWidget(W.QLabel("Speed"), 4, 2)
        form.addWidget(self.wpm, 4, 3)
        form.addWidget(W.QLabel("Repeat every"), 4, 4)
        form.addWidget(self.repeat, 4, 5)

        self.text = AbbrevEdit()
        self.text.setFixedHeight(90)
        self.text.textChanged.connect(self.show_duration)
        lay.addWidget(self.text)
        mem = W.QHBoxLayout()
        self.mems = []
        saved = self.setting("cw_mem", None)
        texts = saved.split("\n") if isinstance(saved, str) and saved.count("\n") == 5 else DEFAULT_MEM
        for i, t in enumerate(texts):
            b = W.QPushButton(f"M{i + 1}")
            b.setToolTip(t + "\n(right click = store the text box)")
            b.setProperty("mem", t)
            b.clicked.connect(lambda _c, b=b: self.text.setPlainText(b.property("mem")))
            b.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p, i=i: self.store_mem(i))
            mem.addWidget(b)
            self.mems.append(b)
        lay.addLayout(mem)
        self.info = W.QLabel()
        self.info.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)   # a long line never widens the window
        lay.addWidget(self.info)

        keys = W.QHBoxLayout()
        self.tx_button = W.QPushButton("TX CW")
        self.tune_button = W.QPushButton("TUNE (carrier)")
        self.tune_button.setCheckable(True)
        self.stop_button = W.QPushButton("STOP")
        for b in (self.tx_button, self.tune_button, self.stop_button):
            b.setMinimumHeight(40)
            keys.addWidget(b)
        self.tx_button.clicked.connect(self.send)
        self.tune_button.toggled.connect(self.tune)
        self.stop_button.clicked.connect(self.stop)
        lay.addLayout(keys)
        self.state = W.QLabel("RF OFF")
        self.state.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.state)
        # v0.26.0: what is on the air now: sent text in yellow, the character being keyed in red with its Morse
        self.sent_view = W.QLabel("")
        self.sent_view.setTextFormat(QtCore.Qt.RichText)
        self.sent_view.setWordWrap(True)
        # v0.28.0: fixed height and always the same lines (Morse line, repeat line): before, the Morse line came and
        # went between the characters and the whole window jumped at every character
        self.sent_view.setFixedHeight(190)
        self.sent_view.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        self.sent_view.setStyleSheet("background:#05080d; border:1px solid #2a3442; padding:8px; "
                                     "font-family:Consolas,monospace; font-size:20px;")
        self.sent_bar = W.QProgressBar()
        self.sent_bar.setRange(0, 1000)
        self.sent_bar.setTextVisible(False)
        self.sent_bar.setMaximumHeight(8)
        lay.addWidget(self.sent_view)
        lay.addWidget(self.sent_bar)
        self.sent_text, self.sent_sched, self.sent_t0, self.sent_pass, self.sent_period = "", [], 0.0, 0.0, 0.0
        self.sent_timer = QtCore.QTimer(self)
        self.sent_timer.setInterval(40)
        self.sent_timer.timeout.connect(self.show_sent)
        self.keyer_done.connect(self.finished)

        self.kind = None
        self.tx_kind.setCurrentIndex(max(0, self.tx_kind.findData(self.setting("cw_tx_kind", "lmx"))))
        self.apply_kind()
        self.tx_kind.currentIndexChanged.connect(self.apply_kind)
        self.sdr_level.valueChanged.connect(lambda _v: self.save())
        self.hackrf_amp.toggled.connect(lambda _v: self.save())
        self.text.setPlainText(self.setting("cw_text", DEFAULT_MEM[0]))
        self.set_rf(False)
        self.enable_tx(False)

    # -- transmitter (v0.24.0)
    def lmx_label(self, text):
        lab = W.QLabel(text)
        self.__dict__.setdefault("lmx_labels", []).append(lab)
        return lab

    def is_sdr(self):
        return self.kind in ("pluto", "plutoplus", "hackrf", "file")

    def apply_kind(self, *_):
        """Show the controls of the chosen transmitter; band list, frequency range and level per transmitter."""
        new = self.tx_kind.currentData()
        if self.kind is not None:
            if new == self.kind:
                return
            self.stop()
            self.save()                                      # band/frequency/level of the previous transmitter
            if self.kind == "lmx" and self.connect_button.isChecked():
                self.connect_button.setChecked(False)
        self.kind = new
        sdr = self.is_sdr()
        for w in self.lmx_labels + [self.port, self.connect_button, self.dev_label, self.ref, self.xo, self.mult,
                                    self.mixer, self.if_mhz, self.side, self.level]:
            w.setVisible(not sdr)
        for w in (self.sdr_level_label, self.sdr_level):
            w.setVisible(sdr)
        self.hackrf_amp.setVisible(self.kind == "hackrf")
        self.band.blockSignals(True)
        self.band.clear()
        if sdr:
            _label, rng, lvl, lvl_def = TRANSMITTERS[self.kind]
            for label, f in SDR_BANDS:
                if rng[0] <= f <= rng[1]:
                    self.band.addItem(f"{label} · {f:.3f} MHz", (f, 1, ""))
            self.freq.blockSignals(True)               # v0.26.0: a clamp here was saved as the frequency (6000)
            self.freq.setRange(*rng)
            self.freq.blockSignals(False)
            self.sdr_level.setRange(*lvl)
            self.sdr_level.setValue(float(self.setting(f"cw_{self.kind}_level_db", lvl_def)))
            band_key, freq_key = f"cw_{self.kind}_band", f"cw_{self.kind}_freq_mhz"
        else:
            for label, centre, beacon, mult in BANDS:
                self.band.addItem(f"{label} · {centre:.3f} MHz", (centre, mult, beacon))
            self.freq.setRange(1000, 260000)
            band_key, freq_key = "cw_band", "cw_freq_mhz"
        self.band.blockSignals(False)
        self.band.setCurrentIndex(min(self.band.count() - 1, int(self.setting(band_key, 0))))
        self.band_changed()
        f = self.setting(freq_key, None)
        band_f = (self.band.currentData() or (0, 1, ""))[0]
        # v0.26.0: the stored frequency only if it is in the chosen band (it was 6000 MHz with the 4 m band)
        if f and (not sdr or abs(float(f) - band_f) <= max(2.0, band_f * 0.02)):
            self.freq.setValue(float(f))
        self.setWindowTitle("CW TX · " + TRANSMITTERS[self.kind][0])
        self.show_synth()

    # -- settings
    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def save(self):
        if self.store is None or getattr(self, "kind", None) is None:
            return
        pre = "cw" if self.kind == "lmx" else f"cw_{self.kind}"
        if self.is_sdr():
            self.store.setValue(f"{pre}_level_db", self.sdr_level.value())
            self.store.setValue("cw_hackrf_amp", self.hackrf_amp.isChecked())
        for k, v in (("lmx_ref_mhz", self.ref.value()), ("lmx_xo_hz", self.xo.value()), ("lmx_level", self.level.value()),
                     ("cw_wpm", self.wpm.value()), ("cw_repeat_s", self.repeat.value()), ("cw_tx_kind", self.kind),
                     (f"{pre}_band", self.band.currentIndex()), (f"{pre}_freq_mhz", self.freq.value()),
                     ("cw_text", self.text.toPlainText()), ("lmx_port", self.port.currentText()),
                     ("cw_mem", "\n".join(b.property("mem") for b in self.mems)),
                     ("mix_on", self.mixer.isChecked()), ("mix_if_mhz", self.if_mhz.value()),
                     ("mix_side", self.side.currentData())):
            self.store.setValue(k, v)

    def store_mem(self, i):
        b = self.mems[i]
        b.setProperty("mem", self.text.toPlainText())
        b.setToolTip(self.text.toPlainText() + "\n(right click = store the text box)")
        self.save()

    def refresh_ports(self):
        last = self.setting("lmx_port", "")
        ports = L.find_ports()
        self.port.clear()
        for p in ports + ([last] if last and last not in ports else []):
            self.port.addItem(p)
        if last:
            self.port.setCurrentText(last)

    # -- frequency
    def band_changed(self):
        centre, mult, beacon = self.band.currentData()
        self.mult.setValue(mult)
        self.freq.setValue(centre)
        self.band.setToolTip(f"Beacon window {beacon} MHz")

    def lmx_hz(self):
        if self.mixer.isChecked():                       # LO = RF - IF (sum) or RF + IF (LO - IF, inverted)
            rf, f_if = self.freq.value() * 1e6, self.if_mhz.value() * 1e6
            return rf - f_if if self.side.currentData() == "sum" else rf + f_if
        return self.freq.value() * 1e6 / self.mult.value()

    def show_synth(self):
        if not hasattr(self, "mixer") or getattr(self, "kind", None) is None:
            return
        if self.is_sdr():
            f = self.freq.value()
            rng = TRANSMITTERS[self.kind][1]
            self.synth_ok = rng[0] <= f <= rng[1]
            note = {"pluto": "ADALM-Pluto", "plutoplus": "PLUTO+", "hackrf": "HackRF One (no filters: use a band-pass filter after it)",
                    "file": "IQ file in the temp folder, no RF"}[self.kind]
            self.synth_label.setText(
                f"Carrier on {f:.6f} MHz · SDR LO {f - 0.1:.6f} MHz (100 kHz below, leakage out of the channel) · "
                f"keying edges 5 ms · {note}" if self.synth_ok else
                f"{f:.3f} MHz outside {rng[0]:g}..{rng[1]:g} MHz")
            self.enable_tx(True)
            return
        self.mult.setEnabled(not self.mixer.isChecked())
        self.if_mhz.setEnabled(self.mixer.isChecked())
        self.side.setEnabled(self.mixer.isChecked())
        if self.mixer.isChecked():
            self.show_mixer()
            return
        n = self.mult.value()
        try:
            s = L.synth(round(self.lmx_hz()), self.ref.value() * 1e6, self.xo.value(),
                        self.dev.version if self.dev and self.dev.version else 51)
            text = (f"LMX {s['out_hz'] / 1e6:.6f} MHz" + (f" ×{n}" if n > 1 else "") +
                    f" · RF error {s['error_hz'] * n:+.1f} Hz · step {s['step_hz'] * n:.1f} Hz" +
                    (" · VCO doubler" if s["doubler"] else "") +
                    (f" · external multiplier x{n} needed" if n > 1 else " · LMX direct"))
            self.synth_ok = True
        except ValueError as e:
            text, self.synth_ok = str(e) + (f" (RF/{n})" if n > 1 else ""), False
        self.synth_label.setText(text)
        self.enable_tx(self.dev is not None)

    def show_mixer(self):
        rf, f_if, lo = self.freq.value() * 1e6, self.if_mhz.value() * 1e6, self.lmx_hz()
        problems = L.mixer_check(rf, lo, f_if)
        try:
            s = L.synth(round(lo), self.ref.value() * 1e6, self.xo.value(),
                        self.dev.version if self.dev and self.dev.version else 51)
        except ValueError as e:
            problems.append(str(e))
            s = None
        image = lo - f_if if self.side.currentData() == "sum" else lo + f_if
        if problems:
            plans = L.mixer_plans(rf, [f_if, 144.2e6, 432.2e6, 1296.2e6, 2400.2e6, 5760.2e6])[:2]
            hint = "; ".join(f"IF {p['if'] / 1e6:g} → LO {p['lo'] / 1e6:.3f}" + (" (inverted)" if p["inverted"] else "")
                             for p in plans)
            text = " · ".join(problems) + (f" · try: {hint}" if hint else "")
            self.synth_ok = False
        else:
            text = (f"LO {s['out_hz'] / 1e6:.6f} MHz (error {s['error_hz']:+.1f} Hz, step {s['step_hz']:.1f} Hz) · "
                    f"IF {f_if / 1e6:.6f} MHz from Pluto/ESP · {L.SIDES[self.side.currentData()]}"
                    + (" · spectrum INVERTED" if self.side.currentData() == "lo_minus_if" else "")
                    + f" · image {image / 1e6:.3f} MHz: filter it after the mixer")
            self.synth_ok = True
        self.synth_label.setText(text)
        self.enable_tx(self.dev is not None)

    def show_duration(self):
        t = self.expand(self.text.toPlainText())
        try:
            d = lmx_cw.duration_s(t, self.wpm.value())
            self.info.setText(f"{t}   ·   {d:.1f} s at {self.wpm.value()} WPM")
        except Exception:
            self.info.setText(t)

    def expand(self, t):
        return t.replace("{QRZ}", self.qrz or "NOCALL").replace("{LOC}", self.locator or "")

    # -- device
    def toggle_connect(self, on):
        if not on:
            self.stop()
            if self.dev:
                try:
                    self.dev.power_down(True)
                except Exception:
                    pass
                self.dev.close()
            self.dev = None
            self.dev_label.setText("—")
            self.enable_tx(False)
            return
        try:
            dev = L.Usbdaalbfer(self.port.currentText().strip(), self.serial_factory)
            ver, kind = dev.identify()
            if kind != L.DEV_LMX2595:
                dev.close(output_off=False)
                raise L.LmxError(f"device {L.DEVICES.get(kind, kind)}, not LMX2595")
            dev.set_output(False)
            self.dev = dev
            self.dev_label.setText(f"firmware {ver // 10}.{ver % 10} · LMX2595 · output OFF")
            self.save()
            self.show_synth()
        except Exception as e:
            self.dev_label.setText(f"error: {e}")
            self.connect_button.blockSignals(True)
            self.connect_button.setChecked(False)
            self.connect_button.blockSignals(False)

    def enable_tx(self, on):
        sdr = getattr(self, "kind", None) is not None and self.is_sdr()
        if sdr:
            on = True
        on = on and getattr(self, "synth_ok", False)
        busy = self.keyer is not None or (self.sender is not None and not self.tune_button.isChecked())
        self.tx_button.setEnabled(on and not busy and not self.tune_button.isChecked())
        self.tune_button.setEnabled(on and (not busy or self.tune_button.isChecked()))
        self.stop_button.setEnabled(self.dev is not None or sdr)
        self.tx_kind.setEnabled(self.keyer is None and self.sender is None)

    # -- SDR transmitters (v0.24.0)
    def sdr_start(self, iq):
        import sdr_tx
        f = self.freq.value()
        log = lambda line: QtCore.QMetaObject.invokeMethod(self.info, "setText", QtCore.Qt.QueuedConnection,
                                                           QtCore.Q_ARG(str, line))
        if self.kind == "hackrf":
            import hackrf
            sender = hackrf.HackrfSender(iq, f, self.sdr_level.value(), self.hackrf_amp.isChecked(), log=log)
        elif self.kind == "plutoplus":                     # v0.72.0
            sender = sdr_tx.plus_sender(iq, f, self.sdr_level.value(), self.store, log=log)
        else:
            import pluto
            uri = str(self.setting("pluto_uri", pluto.DEFAULT_URI))
            if self.kind == "file":
                import tempfile
                uri = "file:" + os.path.join(tempfile.gettempdir(), "pd4pdx_cw_tx.cf32")
            sender = sdr_tx.PlutoSender(iq, f, self.sdr_level.value(), uri, log=log)
        if self.kind != "file":
            import ptt_relay
            ptt_relay.before_tx()                          # v0.51.0 (v0.73.0: before the sender counts as on the air)
        self.cw_iq, self.sender = iq, sender
        sender.start()
        self.sdr_timer = QtCore.QTimer(self)
        self.sdr_timer.timeout.connect(self.sdr_poll)
        self.sdr_timer.start(200)
        self.set_rf(True)
        self.save()
        self.enable_tx(True)

    def sdr_poll(self):
        s = self.sender
        if s is None:
            return
        if s.is_alive():
            return
        self.sdr_timer.stop()
        error = s.error
        self.sender = self.cw_iq = None
        if self.tune_button.isChecked():
            self.tune_button.blockSignals(True)
            self.tune_button.setChecked(False)
            self.tune_button.blockSignals(False)
        self.finished(error)

    def sdr_stop(self, wait_s=1.0):
        """Ramp the carrier down (5 ms) and let the sender end; force it after wait_s."""
        if self.cw_iq is not None:
            self.cw_iq.stop()
        s = self.sender
        if s is not None:
            s.join(timeout=wait_s)
            if s.is_alive():
                s.stop()
        self.sdr_poll()

    def program(self):
        """Reference, correction, frequency, power with the output OFF."""
        d = self.dev
        d.set_output(False)
        d.power_down(False)              # SATSAGEN leaves the chip powered down (R0 POWERDOWN): frequency = PLL error
        d.set_reference(round(self.ref.value() * 1e6))
        d.set_xo_correction(self.xo.value())
        d.set_frequency(round(self.lmx_hz()))
        d.set_level(self.level.value())

    def set_rf(self, on):
        self.state.setText("● RF ON" if on else "RF OFF")
        self.state.setStyleSheet("color: white; background: #c0141c; font-weight: bold; padding: 6px;" if on else
                                 "padding: 6px;")

    def rf_confirm(self, *_what):
        """v0.41.0 (the user): no question before the RF: the PTT goes on the air at once."""
        return True

    def send(self):
        if self.is_sdr():
            if self.sender is not None or tx_board.refused(self.kind, "CW"):      # v0.77.0: ESP32 as TX tile
                return
            if not self.rf_confirm("Transmit CW"):
                return
            try:
                import sdr_cw
                text = self.expand(self.text.toPlainText())
                self.sdr_start(sdr_cw.CwIq(text, self.wpm.value(), self.repeat.value()))
                self.begin_sent(text, self.wpm.value(), self.repeat.value())
            except Exception as e:
                self.info.setText(f"error: {e}")
                self.set_rf(False)
            return
        if not self.dev:
            tx_board.refused("none", "CW")
            return
        try:
            self.program()
            text = self.expand(self.text.toPlainText())
            self.keyer = lmx_cw.CwKeyer(self.dev, text, self.wpm.value(), self.repeat.value(),
                                        on_done=self.keyer_done.emit)
            self.save()
            import ptt_relay
            ptt_relay.before_tx()                          # v0.51.0
            self.keyer.start()
            self.begin_sent(text, self.wpm.value(), self.repeat.value())
            self.set_rf(True)
            self.enable_tx(True)
        except Exception as e:
            self.keyer = None
            self.info.setText(f"error: {e}")
            self.safe_off()

    def tune(self, on):
        if self.is_sdr():
            try:
                if on and self.sender is None:
                    if tx_board.refused(self.kind, "CW") or not self.rf_confirm("TUNE carrier"):
                        self.tune_button.blockSignals(True)
                        self.tune_button.setChecked(False)
                        self.tune_button.blockSignals(False)
                        self.enable_tx(True)
                        return
                    import sdr_cw
                    self.sdr_start(sdr_cw.CwIq(tune=True))
                elif not on:
                    self.sdr_stop()
            except Exception as e:
                self.info.setText(f"error: {e}")
                self.set_rf(False)
                self.tune_off_key()
            self.enable_tx(True)
            return
        if not self.dev:
            return
        try:
            if on:
                self.program()
                import ptt_relay
                ptt_relay.before_tx()                      # v0.51.0
                self.dev.set_output(True)
            else:
                self.dev.set_output(False)
            self.set_rf(on)
        except Exception as e:
            self.info.setText(f"error: {e}")
            self.safe_off()
            self.tune_off_key()
        self.enable_tx(True)

    def tune_off_key(self):
        """v0.73.0: TUNE that did not start: its key goes back (it counted as 'on the air')."""
        if self.sender is None:
            self.tune_button.blockSignals(True)
            self.tune_button.setChecked(False)
            self.tune_button.blockSignals(False)

    def begin_sent(self, text, wpm, repeat_s):
        import time
        self.sent_text, self.sent_sched = text, lmx_cw.char_schedule(text, wpm)
        self.sent_pass = self.sent_sched[-1][1] if self.sent_sched else 0.0
        self.sent_period = self.sent_pass + repeat_s if repeat_s > 0 else 0.0
        self.sent_t0 = time.monotonic()
        self.sent_timer.start()
        self.show_sent()

    def sent_seconds(self):
        """Seconds of the text on the air now: SDR = samples made (minus the sender queue), LMX = keyer clock."""
        import time
        wall = time.monotonic() - self.sent_t0
        if self.cw_iq is not None and not getattr(self.cw_iq, "tune", False):
            return max(0.0, min(wall, self.cw_iq.pos / self.cw_iq.rate - 0.1))
        return wall

    def show_sent(self):
        import html
        if not self.sent_sched:
            return
        t = self.sent_seconds()
        rep = ""
        if self.sent_period:
            rep = f"  ·  {T('pass')} {int(t // self.sent_period) + 1}"
            t = t % self.sent_period
        cur = None
        done_to = 0
        for s, e, i0, i1, code in self.sent_sched:
            if t >= e:
                done_to = i1
            elif t >= s:
                cur = (i0, i1, code)
                break
        tx = self.sent_text
        a = done_to if cur is None else cur[0]
        parts = [f"<span style='color:#ffd23c'>{html.escape(tx[:a])}</span>"]
        if cur:
            parts.append(f"<span style='color:#fff;background:#c0141c'>{html.escape(tx[cur[0]:cur[1]])}</span>")
            a = cur[1]
        parts.append(f"<span style='color:#5c6878'>{html.escape(tx[a:])}</span>")
        morse = (f"<br><span style='color:#ff5a4c;font-size:26px'>"
                 f"{cur[2].replace('.', '•').replace('-', '▬') if cur else '&nbsp;'}</span>")
        wait = (f"<br><span style='color:#8aa'>{T('waiting for the repeat') if self.sent_period and t > self.sent_pass else '&nbsp;'}"
                f"</span>")
        self.sent_view.setText("".join(parts) + morse + wait +
                               f"<br><span style='color:#8aa;font-size:13px'>{min(t, self.sent_pass):.1f} / "
                               f"{self.sent_pass:.1f} s{rep}</span>")
        self.sent_bar.setValue(int(1000 * min(1.0, t / max(1e-3, self.sent_pass))))

    def end_sent(self):
        self.sent_timer.stop()
        if self.sent_sched:
            self.sent_view.setText(self.sent_view.text().split("<br>")[0].replace("#5c6878", "#5c6878") +
                                   f"<br><span style='color:#8aa;font-size:13px'>{T('end of the transmission')}</span>")
        self.sent_sched = []

    def finished(self, error):
        self.end_sent()
        self.keyer = None
        self.set_rf(False)
        if error:
            self.info.setText(f"error: {error}")
        self.enable_tx(self.dev is not None)

    def safe_off(self):
        try:
            if self.dev:
                self.dev.set_output(False)
        except Exception:
            pass
        self.set_rf(False)

    def stop(self):
        self.end_sent()
        if self.sender is not None:
            self.sdr_stop()
        if self.keyer:
            self.keyer.stop()
            self.keyer = None
        if self.tune_button.isChecked():
            self.tune_button.blockSignals(True)
            self.tune_button.setChecked(False)
            self.tune_button.blockSignals(False)
        self.safe_off()
        self.enable_tx(self.dev is not None)

    def closeEvent(self, e):
        self.stop()
        self.save()
        if self.dev:
            try:
                self.dev.power_down(True)
            except Exception:
                pass
            self.dev.close()
            self.dev = None
        super().closeEvent(e)


def main():
    app = W.QApplication(sys.argv)
    try:
        import theme
        app.setStyle("Fusion")
        app.setPalette(theme.palette("pd4pdx"))
        app.setStyleSheet(theme.stylesheet("pd4pdx"))
    except Exception:
        pass
    store = QtCore.QSettings(os.environ["CW_INI"], QtCore.QSettings.IniFormat) if os.environ.get("CW_INI") else \
        QtCore.QSettings("SP8ESA", "ESP32-DATV")
    w = CwWindow(store, qrz=str(store.value("qrz", "")), locator=str(store.value("locator", "")))
    w.resize(900, 420)
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
