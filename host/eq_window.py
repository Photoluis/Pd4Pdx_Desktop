"""v0.57.0: window of the parametric EQ of the received audio (RX DSP MONITOR: voice, QO-100 NB, CW).
5 bands (on, type, frequency, gain, Q), presets, live response curve; every change is heard at once."""
import numpy as np

from qt import QtCore, QtGui
from qt import QtWidgets as W
from i18n import T

import param_eq as PE


class Curve(W.QWidget):
    def __init__(self, fs, parent=None):
        super().__init__(parent)
        self.fs = fs
        self.bands = []
        self.setMinimumHeight(170)

    def set_bands(self, bands):
        self.bands = bands
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        f0, f1, d0, d1 = 50.0, 5500.0, -24.0, 15.0

        def x(f):
            return 30 + (w - 40) * np.log(f / f0) / np.log(f1 / f0)

        def y(d):
            return 8 + (h - 26) * (d1 - d) / (d1 - d0)
        p.setPen(QtGui.QColor("#26313d"))
        small = QtGui.QFont("Segoe UI")
        small.setPixelSize(10)
        p.setFont(small)
        for f in (100, 200, 500, 1000, 2000, 3000, 5000):
            p.drawLine(QtCore.QPointF(x(f), 8), QtCore.QPointF(x(f), h - 18))
            p.drawText(QtCore.QPointF(x(f) - 10, h - 4), f"{f // 1000}k" if f >= 1000 else str(f))
        for d in (-18, -12, -6, 0, 6, 12):
            p.setPen(QtGui.QColor("#4a5866" if d == 0 else "#26313d"))
            p.drawLine(QtCore.QPointF(30, y(d)), QtCore.QPointF(w - 10, y(d)))
            p.drawText(QtCore.QPointF(2, y(d) + 4), f"{d:+d}")
        freqs = np.exp(np.linspace(np.log(f0), np.log(f1), 300))
        r = PE.response_db(self.bands, self.fs, freqs)
        path = QtGui.QPainterPath()
        for i, (f, d) in enumerate(zip(freqs, np.clip(r, d0, d1))):
            pt = QtCore.QPointF(x(f), y(d))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        p.setPen(QtGui.QPen(QtGui.QColor("#32ff6e"), 2))
        p.drawPath(path)
        for b in self.bands:
            if b["on"]:
                p.setBrush(QtGui.QColor("#ffd400"))
                p.setPen(QtCore.Qt.NoPen)
                d = b["g"] if b["type"] in ("peak", "lowshelf", "highshelf") else 0
                p.drawEllipse(QtCore.QPointF(x(b["f"]), y(d)), 4, 4)
        p.end()


class EqWindow(W.QDialog):
    """`apply(bands, preset_key)` is called at every change."""

    def __init__(self, bands, preset, apply, fs=12000, parent=None):
        super().__init__(parent)
        self.setObjectName("EqWindow")
        self.setWindowTitle("Pd4Pdx Desktop · " + T("RX audio equaliser"))
        self.apply = apply
        self.fs = fs
        lay = W.QVBoxLayout(self)
        top = W.QHBoxLayout()
        top.addWidget(W.QLabel(T("Preset")))
        self.preset = W.QComboBox()
        for k, (label, _b) in PE.PRESETS.items():
            self.preset.addItem(T(label), k)
        self.preset.addItem(T("Custom"), "custom")
        self.preset.setCurrentIndex(max(0, self.preset.findData(preset)))
        self.preset.activated.connect(self.preset_chosen)
        top.addWidget(self.preset)
        top.addStretch(1)
        lay.addLayout(top)
        self.curve = Curve(fs)
        lay.addWidget(self.curve)
        grid = W.QGridLayout()
        for c, t in enumerate(("", T("Type"), T("Frequency"), T("Gain"), "Q")):
            grid.addWidget(W.QLabel(f"<b>{t}</b>"), 0, c)
        self.rows = []
        for i in range(5):
            on = W.QCheckBox(f"{i + 1}")
            kind = W.QComboBox()
            for k in PE.TYPES:
                kind.addItem(T(PE.TYPE_LABELS[k]), k)
            f = W.QSpinBox()
            f.setRange(40, 5500)
            f.setSuffix(" Hz")
            f.setSingleStep(10)
            g = W.QDoubleSpinBox()
            g.setRange(-24, 15)
            g.setSingleStep(0.5)
            g.setDecimals(1)
            g.setSuffix(" dB")
            q = W.QDoubleSpinBox()
            q.setRange(0.2, 10)
            q.setSingleStep(0.1)
            q.setDecimals(2)
            for c, wd in enumerate((on, kind, f, g, q)):
                grid.addWidget(wd, i + 1, c)
            self.rows.append((on, kind, f, g, q))
        lay.addLayout(grid)
        note = W.QLabel(T("Only what you hear (after the NR): the decoders get the untouched audio. "
                          "Low cut / high cut ignore the gain."))
        note.setWordWrap(True)
        note.setObjectName("monitorInfo")
        lay.addWidget(note)
        keys = W.QDialogButtonBox()
        flat = keys.addButton(T("Flat"), W.QDialogButtonBox.ResetRole)
        flat.clicked.connect(lambda: self.load("flat"))
        close = keys.addButton(T("Close"), W.QDialogButtonBox.AcceptRole)
        close.clicked.connect(self.accept)
        lay.addWidget(keys)
        self._loading = False
        self.show_bands(bands)
        for on, kind, f, g, q in self.rows:
            on.toggled.connect(self.changed)
            kind.currentIndexChanged.connect(self.changed)
            for s in (f, g, q):
                s.valueChanged.connect(self.changed)

    def show_bands(self, bands):
        self._loading = True
        bands = [PE.norm_band(b) for b in bands][:5]
        defaults = [("peak", 300, 0, 1.0), ("peak", 800, 0, 1.0), ("peak", 1500, 0, 1.0), ("peak", 2300, 0, 1.0),
                    ("peak", 3000, 0, 1.0)]
        for i, (on, kind, f, g, q) in enumerate(self.rows):
            b = bands[i] if i < len(bands) else dict(PE.norm_band(defaults[i]), on=False)
            on.setChecked(b["on"])
            kind.setCurrentIndex(max(0, kind.findData(b["type"])))
            f.setValue(int(b["f"]))
            g.setValue(b["g"])
            q.setValue(b["q"])
        self._loading = False
        self.curve.set_bands(self.bands())

    def bands(self):
        out = []
        for on, kind, f, g, q in self.rows:
            if on.isChecked():
                out.append(PE.norm_band({"type": kind.currentData(), "f": f.value(), "g": g.value(), "q": q.value()}))
        return out

    def load(self, key):
        self.preset.setCurrentIndex(max(0, self.preset.findData(key)))
        self.show_bands(PE.preset_bands(key))
        self.apply(self.bands(), key)

    def preset_chosen(self, _i):
        k = self.preset.currentData()
        if k != "custom":
            self.load(k)

    def changed(self, *_a):
        if self._loading:
            return
        self.preset.setCurrentIndex(self.preset.findData("custom"))
        b = self.bands()
        self.curve.set_bands(b)
        self.apply(b, "custom")
