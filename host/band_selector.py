"""Band selector of the top bar (v0.28.0): one graphic key per amateur band from 70 MHz up to 6 cm, plus the QO-100
WB and NB transponders. Each key shows the band, its range and two lamps: RX (green) and TX (red) = the chosen RX
RX receiver / the chosen TX board can work there (see band_views.band_access).
A band no chosen device reaches is dimmed and cannot be chosen."""
from qt import QtCore, QtGui, QtWidgets as W

import band_views
from band_views import BAND_ORDER, BAND_KEYS, HF_ORDER, VIEW_RANGE, band_access
from i18n import T

RANGE_TEXT = {"4m": "70.0–70.5", "2m": "144–146", "70cm": "430–440", "23cm": "1240–1300", "13cm": "2300–2450",
              "9cm": "3400–3410", "6cm": "5650–5850", "3cm": "10000–10500", "qo100": "10490–10500",
              "qo100nb": "10489.5–10490",
              # v0.60.0: HF / MF / LF / VLF (kHz below 30 MHz)
              "vlf": "3–30 k", "2200m": "135.7–137.8 k", "630m": "472–479 k", "160m": "1810–2000",
              "80m": "3500–3800", "60m": "5351–5366", "40m": "7000–7200", "30m": "10100–10150",
              "20m": "14000–14350", "17m": "18068–18168", "15m": "21000–21450", "12m": "24890–24990",
              "10m": "28.0–29.7 M", "6m": "50–52 M"}


K = 1.56         # v0.47.3: keys 20 % larger; v0.47.4: another 30 % (the user, 27/12)


class BandKey(W.QAbstractButton):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.rx_ok = self.tx_ok = True
        self.setCheckable(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        w = 100 if view.startswith("qo100") else 66 if view in HF_ORDER else 86
        self.setFixedSize(round(w * K), round(50 * K))

    def set_access(self, rx_ok, tx_ok, tip):
        self.rx_ok, self.tx_ok = rx_ok, tx_ok
        self.setToolTip(tip)
        self.update()

    def usable(self):
        return self.rx_ok or self.tx_ok

    def hitButton(self, pos):
        return self.usable() and super().hitButton(pos)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on, use = self.isChecked(), self.usable()
        qo = self.view.startswith("qo100")
        accent = QtGui.QColor("#ffd23c" if qo else "#ff9a1f" if self.view in HF_ORDER else "#37beff")
        p.setPen(QtGui.QPen(accent if on else QtGui.QColor("#2c3a48" if use else "#1c242c"), 2 if on else 1))
        p.setBrush(QtGui.QColor("#1e46aa" if on else "#0d141b" if use else "#090d11"))
        p.drawRoundedRect(r, 6, 6)
        txt = QtGui.QColor("white" if on else "#e8eef3" if use else "#46525c")
        f = self.font()
        f.setPixelSize(round(15 * K))
        f.setBold(True)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(QtCore.QRectF(r.x(), r.y() + 2 * K, r.width(), 20 * K), QtCore.Qt.AlignCenter, BAND_KEYS[self.view])
        if self.view == "3cm":                            # v0.56.0: x3 = TX on the 3rd harmonic (SETTINGS)
            import harmonic
            tag = "×3" if harmonic.CFG.get("mode") == "harmonic3" else "F"
            f2 = QtGui.QFont(f)
            f2.setPixelSize(round(9 * K))
            p.setFont(f2)
            box = QtCore.QRectF(r.right() - 20 * K, r.y() + 3 * K, 17 * K, 11 * K)
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor("#ff9a1f" if use else "#3a2a10"))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(QtGui.QColor("#140c02"))
            p.drawText(box, QtCore.Qt.AlignCenter, tag)
            p.setFont(f)
            p.setPen(txt)
        f.setPixelSize(round((8 if self.view in HF_ORDER else 10) * K))
        f.setBold(False)
        p.setFont(f)
        p.setPen(QtGui.QColor("#9fb4c2" if use else "#3a454e"))
        p.drawText(QtCore.QRectF(r.x(), r.y() + 21 * K, r.width(), 13 * K), QtCore.Qt.AlignCenter,
                   RANGE_TEXT[self.view])
        # RX / TX lamps
        f.setPixelSize(round(9 * K))
        f.setBold(True)
        p.setFont(f)
        for i, (label, ok, col) in enumerate((("RX", self.rx_ok, "#32ff6e"), ("TX", self.tx_ok, "#ff3426"))):
            bw = 26 if self.view in HF_ORDER else 32
            box = QtCore.QRectF(r.center().x() - (bw + 2) * K + i * (bw + 4) * K, r.bottom() - 13 * K, bw * K, 10 * K)
            c = QtGui.QColor(col)
            if not ok:
                c = QtGui.QColor("#26313a")
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(c if ok else QtGui.QColor("#141b22"))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(QtGui.QColor("#05080c") if ok else QtGui.QColor("#3a454e"))
            p.drawText(box, QtCore.Qt.AlignCenter, label)
        p.end()


class EnvKey(W.QAbstractButton):
    """v0.60.0 (phase E): quick key between the VHF / UHF / SHF bands and the HF / MF / LF / VLF ones (also Shift+F9)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFixedSize(round(52 * K), round(50 * K))
        self.setToolTip(T("HF · MF · LF · VLF bands (160 m … 6 m, 630 m, 2200 m, VLF) ⇄ VHF · UHF · SHF bands · Shift+F9"))

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        p.setPen(QtGui.QPen(QtGui.QColor("#ff9a1f" if on else "#37beff"), 2))
        p.setBrush(QtGui.QColor("#4a2c08" if on else "#0d141b"))
        p.drawRoundedRect(r, 6, 6)
        f = self.font()
        f.setBold(True)
        f.setPixelSize(round(15 * K))
        p.setFont(f)
        p.setPen(QtGui.QColor("white"))
        p.drawText(QtCore.QRectF(r.x(), r.y() + 3 * K, r.width(), 20 * K), QtCore.Qt.AlignCenter,
                   "VHF+" if on else "HF")
        f.setPixelSize(round(8 * K))
        f.setBold(False)
        p.setFont(f)
        p.setPen(QtGui.QColor("#9fb4c2"))
        p.drawText(QtCore.QRectF(r.x(), r.y() + 22 * K, r.width(), 24 * K), QtCore.Qt.AlignCenter,
                   "UHF\nSHF" if on else "MF LF\nVLF")
        p.end()


class BandSelector(W.QWidget):
    band_chosen = QtCore.pyqtSignal(str)
    env_changed = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = W.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.env_key = EnvKey()
        self.env_key.clicked.connect(lambda on: self.set_env("hf" if on else "vhf", True))
        lay.addWidget(self.env_key)
        lay.addSpacing(6)
        self.group = W.QButtonGroup(self)
        self.group.setExclusive(True)
        self.keys = {}
        self.rows = {}
        for env, order in (("vhf", BAND_ORDER), ("hf", HF_ORDER)):
            row = W.QWidget()
            rl = W.QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(4)
            for v in order:
                k = BandKey(v)
                k.clicked.connect(lambda _=False, v=v: self.band_chosen.emit(v))
                self.group.addButton(k)
                rl.addWidget(k)
                if v in ("3cm", "630m"):
                    rl.addSpacing(8)                       # the transponders / the HF bands after a small gap
                self.keys[v] = k
            rl.addStretch(1)
            lay.addWidget(row)
            self.rows[env] = row
        self.env = "vhf"
        self.rows["hf"].hide()
        self._sig = None

    def set_env(self, env, user=False):
        """Show the VHF+ or the HF row of keys (the band chosen does not change by itself)."""
        env = "hf" if env == "hf" else "vhf"
        self.env = env
        self.env_key.setChecked(env == "hf")
        other = "vhf" if env == "hf" else "hf"
        self.rows[other].hide()                  # v0.61.0: hide first: both rows shown for a moment made the
        self.rows[env].show()                    # main window 3785 px wide (the header off centre, cut on the right)
        if user:
            self.env_changed.emit(env)

    def toggle_env(self):
        self.set_env("vhf" if self.env == "hf" else "hf", True)

    def set_current(self, view):
        for v, k in self.keys.items():
            k.setChecked(v == view)
        if view in HF_ORDER and self.env != "hf":
            self.set_env("hf")
        elif view in BAND_ORDER and self.env != "vhf":
            self.set_env("vhf")

    def update_access(self, rx_kind, rx_name, tx_board, tx_name, lnb_lo=band_views.LNB_LO, tx_enabled=True):
        import harmonic
        import converters
        sig = (rx_kind, tx_board, harmonic.CFG.get("mode"), lnb_lo, tx_enabled, str(band_views.MEASURED), str(converters.ACTIVE))
        if sig == self._sig:
            return
        self._sig = sig
        for v, k in self.keys.items():
            rx_ok, tx_ok = band_access(v, rx_kind, tx_board, lnb_lo, tx_enabled)
            low, high = VIEW_RANGE.get(v, (0, 0))
            hf_tx = ("\n" + T("HF TX with an SDR: a LOW-PASS FILTER is mandatory (harmonics)")) \
                if v in HF_ORDER and tx_ok else ""
            tip = (f"{BAND_KEYS[v]} · {low:g}–{high:g} MHz" + (" (uplink; downlink 10 GHz through the LNB)"
                                                                 if v.startswith("qo100") else "") + hf_tx + "\n" +
                   "RX: " + (rx_name + " ✓" if rx_ok else T("the chosen receiver does not reach it")) + "\n" +
                   "TX: " + (tx_name + " ✓" if tx_ok else T("the chosen TX board does not reach it")))
            k.set_access(rx_ok, tx_ok, tip)
