"""LIVE badge (v0.38.1): a small red LIVE that slowly fades in and out like the ON AIR sign of a broadcast studio.

Modes: "live" (red, fading, period 2 s), "preview" (amber, steady: the view shows something chosen, not now),
"sim" (yellow, steady: simulated time), "" (hidden)."""
import math
import time

from qt import QtCore, QtGui
from qt import QtWidgets as W

from i18n import T

PERIOD_S = 2.0
STYLE = {"live": ("#ff2a2a", "LIVE"), "preview": ("#ff9a1e", "PREVIEW"), "sim": ("#ffc93c", "SIM")}


class LiveBadge(W.QWidget):
    def __init__(self, parent=None, px=14):
        super().__init__(parent)
        self.mode, self.text = "", ""
        self.px = px
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.update)
        self.hide()

    def set_mode(self, mode, text=None):
        """mode: live / preview / sim / ''. text replaces the word (already translated)."""
        mode = mode if mode in STYLE else ""
        text = text if text is not None else (T(STYLE[mode][1]) if mode else "")
        if (mode, text) == (self.mode, self.text):
            return
        self.mode, self.text = mode, text
        if mode == "live":
            self.timer.start()
        else:
            self.timer.stop()
        f = QtGui.QFont()
        f.setPixelSize(self.px)
        f.setBold(True)
        fm = QtGui.QFontMetrics(f)
        self.setFixedSize(fm.horizontalAdvance(text) + self.px * 2 + 8, int(self.px * 1.9))
        self.setVisible(bool(mode))
        self.update()

    def alpha(self, t=None):
        """0.25..1.0 for LIVE (cosine, slow), 1 for the others."""
        if self.mode != "live":
            return 1.0
        t = time.monotonic() if t is None else t
        return 0.25 + 0.75 * (0.5 + 0.5 * math.cos(2 * math.pi * t / PERIOD_S))

    def paintEvent(self, _e):
        if not self.mode:
            return
        col = QtGui.QColor(STYLE[self.mode][0])
        a = self.alpha()
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = QtGui.QColor(col)
        bg.setAlphaF(0.22 * a)
        p.setBrush(bg)
        pen = QtGui.QColor(col)
        pen.setAlphaF(a)
        p.setPen(QtGui.QPen(pen, 2))
        p.drawRoundedRect(r, 4, 4)
        dot = r.height() * 0.32                       # the round "on air" light before the word
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(pen)
        p.drawEllipse(QtCore.QPointF(r.left() + self.px * 0.85, r.center().y()), dot / 2, dot / 2)
        f = QtGui.QFont()
        f.setPixelSize(self.px)
        f.setBold(True)
        p.setFont(f)
        txt = QtGui.QColor("#ffffff" if self.mode == "live" else col)
        txt.setAlphaF(max(0.55, a))
        p.setPen(txt)
        p.drawText(r.adjusted(self.px * 1.5, 0, -4, 0), QtCore.Qt.AlignCenter, self.text)
        p.end()
