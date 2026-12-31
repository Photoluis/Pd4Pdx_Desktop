"""v0.63.0 (the user, 30/12): the whole band delivered by the SDR (ADALM-Pluto on usb: 4.8 MS/s = 3.84 MHz flat) as a
second spectrum under the receive spectrum of the main window.

The two spectra are stacked but their scales differ, so a signal is NOT on the same vertical line in both. To read no
wrong frequency: amber frame and own MHz ruler, an amber funnel that joins the shared part of the two, the shared part
boxed in the wider one, a cursor linked by frequency, and the ratio of the scales written in the title."""
import math
import time

import numpy as np
import scroll_meter
import sdr_audio
from qt import QtCore, QtGui, QtWidgets as W

from i18n import T

AMBER = "#ffb020"
DARK_PX = 0xFF05080C
FUNNEL, RULER = 22, 18                  # px
STALE_S = 2.0
_LUT = None


def water_lut():
    """The waterfall colours as a numpy table (a row of pixels in one step instead of one setPixel each)."""
    global _LUT
    if _LUT is None:
        from tx_preview import WATER_LUT
        _LUT = np.array([int(c) & 0xFFFFFFFF for c in WATER_LUT], dtype=np.uint32)
    return _LUT


def per_pixel(db, w):
    """The strongest bin of each pixel (a narrow signal never falls between two pixels); interpolated if fewer."""
    n = len(db)
    if n >= w:
        return np.maximum.reduceat(db, (np.arange(w) * n) // w)
    return np.interp((np.arange(w) + .5) * n / w - .5, np.arange(n), db)


def ruler_step(span_mhz, width_px, min_px=90):
    """Nice step of the ruler (1-2-5) with at least min_px between two labels."""
    want = span_mhz * min_px / max(1.0, width_px)
    e = 10.0 ** math.floor(math.log10(want))
    return next(k * e for k in (1, 2, 5, 10) if k * e >= want * (1 - 1e-9))


def shared(view, band):
    """Common part (low, high) of two MHz intervals, None if they do not touch."""
    lo, hi = max(view[0], band[0]), min(view[1], band[1])
    return (lo, hi) if hi > lo else None


def scale_text(view, band):
    """How the band relates to the spectrum above, in words."""
    k = (view[1] - view[0]) / (band[1] - band[0])
    if k > 1.05:
        return T("ENLARGED x{k:.1f}").format(k=k)
    if k < 1 / 1.05:
        return T("scale {k:.1f} times wider than the one above").format(k=1 / k)
    return T("same width as the one above")


def tag(p, x, y, text, color, right=None):
    """Small text on a dark box; with `right` it never goes past that x."""
    p.setFont(QtGui.QFont("Sans Serif", 9, QtGui.QFont.Bold))
    w = p.fontMetrics().horizontalAdvance(text) + 12
    if right is not None:
        x = min(x, right - w)
    p.fillRect(QtCore.QRectF(x, y, w, 18), QtGui.QColor(5, 8, 12, 225))
    p.setPen(QtGui.QColor(color))
    p.drawText(QtCore.QRectF(x, y, w, 18), QtCore.Qt.AlignCenter, text)


def paint_cursor(p, x, top, bottom, right, mhz):
    p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 1, QtCore.Qt.DashLine))
    p.drawLine(QtCore.QPointF(x, top), QtCore.QPointF(x, bottom))
    tag(p, x + 6, bottom - 24, f"{mhz:.4f} MHz", "#ffffff", right)


def paint_shared(p, main, top, bottom):
    """In the main spectrum: the box of the part enlarged below (only if it is not the whole view)."""
    view = (main.low, main.high)
    com = shared(view, main.sdr_band)
    if com is None or com == view:
        return
    p.setPen(QtGui.QPen(QtGui.QColor(AMBER), 2))
    p.setBrush(QtGui.QColor(255, 176, 32, 18))
    p.drawRect(QtCore.QRectF(main.xd(com[0]), top, main.xd(com[1]) - main.xd(com[0]), bottom - top))
    p.setBrush(QtCore.Qt.NoBrush)


class SdrBandWidget(W.QWidget):
    """Funnel + ruler + trace + waterfall of the band received by the SDR, linked to the RxBandWidget above."""
    nb_listen = QtCore.pyqtSignal(float)                  # click = listen there, as in the spectrum above
    hovered = QtCore.pyqtSignal(object)
    MIN_H = 140

    def __init__(self, main, parent=None):
        super().__init__(parent)
        self.main = main
        self.setMinimumHeight(self.MIN_H)
        self.setMaximumHeight(4000)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.device, self.centre, self.span, self.db, self.t = "", 0.0, 0.0, None, 0.0
        self.sdr_marks, self.offset = [], 0.0
        self.meter = scroll_meter.ScrollMeter()           # v0.66.0
        self.cursor_mhz = None
        self.seen = False                                 # a receiver has given its band at least once
        self.alone = False                                # shown in place of the spectrum above (low screens)
        self.scale = None
        self.buf, self.head = None, 0                     # waterfall: ring of rows, newest at `head`
        self.cache, self.cache_live = None, None
        self.back = W.QToolButton(self)                   # only when alone: the way back
        self.back.hide()

    # --- data ----------------------------------------------------------------------------------------------
    @property
    def low(self):
        return self.centre - self.span / 2

    @property
    def high(self):
        return self.centre + self.span / 2

    def live(self):
        return self.db is not None and time.time() - self.t < STALE_S

    def refresh(self):
        self.cache = None
        self.update()

    def clear(self):
        """Another band: the old signals must not stay under the new view."""
        self.db, self.buf, self.scale, self.t = None, None, None, 0.0
        self.refresh()

    def set_band(self, centre_mhz, span_hz, db, device=""):
        db, span = np.asarray(db, np.float32), span_hz / 1e6
        w = self.plot_w()
        if self.buf is not None and (abs(span - self.span) > 1e-9 or device != self.device):
            self.buf = self.scale = None                  # another rate or receiver: the old rows mean nothing
        elif self.buf is not None and centre_mhz != self.centre:
            self.shift_rows((self.centre - centre_mhz) / span * self.buf.shape[1])
        self.device, self.centre, self.span = device, float(centre_mhz), span
        self.db, self.t, self.seen = db, time.time(), True
        self.add_row(per_pixel(db, w), w)
        self.meter.add(1, 1 / sdr_audio.WIDE_EVERY_S)
        self.refresh()

    def shift_rows(self, dx):
        """The SDR was retuned: the history moves with the frequencies, a signal stays on its MHz of the ruler."""
        dx = int(round(dx))
        n = self.buf.shape[1]
        new = np.full_like(self.buf, DARK_PX)
        if 0 <= dx < n:
            new[:, dx:] = self.buf[:, :n - dx]
        elif -n < dx < 0:
            new[:, :dx] = self.buf[:, -dx:]
        self.buf = new

    def add_row(self, px, w):
        h = max(8, int(self.height() - self.water_top() - 4))
        if self.buf is None or self.buf.shape != (h, w):
            new = np.full((h, w), DARK_PX, dtype=np.uint32)
            if self.buf is not None:                      # a resize keeps the history
                old = np.roll(self.buf, -self.head, axis=0)[:h]
                new[:len(old)] = old[:, (np.arange(w) * old.shape[1]) // w]
            self.buf, self.head = new, 0
        lo, hi = float(np.percentile(px, 20)) - 2, float(np.percentile(px, 99.8)) + 4
        hi = max(hi, lo + 12)
        self.scale = [lo, hi] if self.scale is None else [self.scale[0] * .8 + lo * .2, self.scale[1] * .8 + hi * .2]
        idx = np.clip((px - self.scale[0]) / (self.scale[1] - self.scale[0]) * 255, 0, 255).astype(np.uint8)
        self.head = (self.head - 1) % h
        self.buf[self.head] = water_lut()[idx]

    def set_sdr_marks(self, marks, offset=0.0):
        if (marks, offset) != (self.sdr_marks, self.offset):
            self.sdr_marks, self.offset = marks, offset
            self.refresh()

    def set_cursor(self, mhz):
        if mhz != self.cursor_mhz:
            self.cursor_mhz = mhz
            self.update()                                 # over the cached picture: cheap

    # --- geometry: same left and right edge as the spectrum above ------------------------------------------
    def x0(self):
        return int(self.main.xd(self.main.low))

    def plot_w(self):
        return max(16, int(self.main.xd(self.main.high)) - self.x0())

    def xd(self, mhz):
        return self.x0() + (mhz - self.low) / max(self.span, 1e-9) * self.plot_w()

    def mhz_at(self, x):
        return self.low + (x - self.x0()) / self.plot_w() * self.span

    def plot_top(self):
        return (0 if self.alone else FUNNEL) + RULER

    def trace_h(self):
        return int(min(130, max(44, self.height() * .22)))

    def water_top(self):
        return self.plot_top() + self.trace_h() + 2

    # --- drawing -------------------------------------------------------------------------------------------
    def paintEvent(self, event):
        dpr = self.devicePixelRatioF() or 1.0
        state = (self.live(), self.width(), self.height(), dpr, self.main.view, self.x0(), self.plot_w())
        if self.cache is None or self.cache_live != state:
            pm = QtGui.QPixmap(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
            pm.setDevicePixelRatio(dpr)
            q = QtGui.QPainter(pm)
            self.paint_band(q)
            q.end()
            self.cache, self.cache_live = pm, state
        p = QtGui.QPainter(self)
        p.drawPixmap(0, 0, self.cache)
        if self.db is not None and self.cursor_mhz is not None and self.low <= self.cursor_mhz <= self.high:
            paint_cursor(p, self.xd(self.cursor_mhz), self.plot_top(), self.height() - 4,
                         self.x0() + self.plot_w(), self.cursor_mhz)
        p.end()

    def paint_band(self, p):
        p.fillRect(self.rect(), QtGui.QColor("#0d1319"))
        x0, w = self.x0(), self.plot_w()
        x1, top, th, bottom = x0 + w, self.plot_top(), self.trace_h(), self.height() - 4
        amber = QtGui.QColor(AMBER)
        p.fillRect(QtCore.QRectF(x0, top, w, bottom - top), QtGui.QColor("#05080c"))
        if self.db is None:
            p.setPen(QtGui.QPen(amber, 1))
            p.drawRect(QtCore.QRectF(x0, top, w, bottom - top))
            p.setPen(QtGui.QColor("#9fb4c2"))
            p.setFont(QtGui.QFont("Sans Serif", 9))
            p.drawText(QtCore.QRectF(x0, top, w, bottom - top), QtCore.Qt.AlignCenter,
                       T("The whole band received by the SDR: start a reception (SDRplay: its band is already above)"))
            return
        view, band = (self.main.low, self.main.high), (self.low, self.high)
        com = shared(view, band)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if com and not self.alone:
            p.setPen(QtGui.QPen(amber, 1.5))
            p.setBrush(QtGui.QColor(255, 176, 32, 38))
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(self.main.xd(com[0]), 0),
                                           QtCore.QPointF(self.main.xd(com[1]), 0),
                                           QtCore.QPointF(self.xd(com[1]), FUNNEL),
                                           QtCore.QPointF(self.xd(com[0]), FUNNEL)]))
            p.setBrush(QtCore.Qt.NoBrush)
        # own ruler
        step = ruler_step(self.span, w)
        dec = max(1, -int(math.floor(math.log10(step) + 1e-9)))
        p.setFont(QtGui.QFont("Sans Serif", 9))
        lines = []
        for k in range(int(math.ceil(self.low / step - 1e-9)), int(math.floor(self.high / step + 1e-9)) + 1):
            x = self.xd(k * step)
            lines.append(x)
            if x0 + 30 <= x <= x1 - 30:
                p.setPen(amber)
                p.drawText(QtCore.QRectF(x - 50, top - RULER, 100, 15), QtCore.Qt.AlignCenter, f"{k * step:.{dec}f}")
                p.drawLine(QtCore.QPointF(x, top - 3), QtCore.QPointF(x, top))
        p.setRenderHint(QtGui.QPainter.Antialiasing, False)
        p.setPen(QtGui.QPen(QtGui.QColor("#1e3a50"), 1))
        for x in lines:
            p.drawLine(QtCore.QPointF(x, top), QtCore.QPointF(x, top + th))
        rx = self.main.rx if getattr(self.main, "rx_running", False) else None
        if rx and getattr(self.main, "click_datv", False) and self.low <= rx[0] <= self.high:      # v0.74.0: the DVB-S2 channel received
            half = rx[1] * 1.35 / 2e6
            p.fillRect(QtCore.QRectF(self.xd(rx[0] - half), top, self.xd(rx[0] + half) - self.xd(rx[0] - half), th),
                       QtGui.QColor(55, 190, 255, 55))
        # trace and waterfall share the x of each pixel column
        px = per_pixel(self.db, w)
        lo, hi = self.scale
        y = top + th - np.clip((px - lo) / max(hi - lo, 1e-6), 0, 1) * (th - 4)
        p.setPen(QtGui.QPen(QtGui.QColor("#3cdc78" if self.live() else "#3a4852"), 1))
        p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(x0 + i, v) for i, v in enumerate(y.tolist())]))
        if self.buf is not None:
            h, bw = self.buf.shape
            wt = self.water_top()
            for row, n, at in ((self.head, h - self.head, 0), (0, self.head, h - self.head)):
                if n:
                    raw = self.buf[row:row + n].tobytes()  # (kept alive while QImage uses it)
                    img = QtGui.QImage(raw, bw, n, bw * 4, QtGui.QImage.Format_RGB32)
                    p.drawImage(QtCore.QRectF(x0, wt + at, w, n), img)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        if com and com != band and not self.alone:        # the spectrum above is only this part
            p.setPen(QtGui.QPen(amber, 2))
            p.setBrush(QtGui.QColor(255, 176, 32, 18))
            p.drawRect(QtCore.QRectF(self.xd(com[0]), top, self.xd(com[1]) - self.xd(com[0]), bottom - top))
            p.setBrush(QtCore.Qt.NoBrush)
            tag(p, self.xd(com[0]) + 4, bottom - 46, T("= spectrum above"), AMBER, x1)
        if self.sdr_marks:
            p.save()
            p.setClipRect(QtCore.QRectF(x0, top, w, bottom - top))
            type(self.main).paint_sdr_marks(self, p, top, th)    # same marks, on this scale
            p.restore()
        text = f"{T('BAND RECEIVED')} · {self.device} {self.span / .8:.1f} MS/s · {self.span:.2f} MHz"
        if not self.alone:
            text += " · " + scale_text(view, band)
        if not self.live():
            text += " · " + T("STOPPED")
        tag(p, x1, self.water_top() + 4, text, AMBER, x1 - 6)
        scroll_meter.paint(p, x1 - 6, self.water_top() + 26, self.meter)
        p.setPen(QtGui.QPen(amber, 1.5))
        p.drawRect(QtCore.QRectF(x0, top, w, bottom - top))

    # --- mouse ---------------------------------------------------------------------------------------------
    def inside(self, x):
        return self.db is not None and self.x0() <= x <= self.x0() + self.plot_w()

    def mousePressEvent(self, event):
        x = event.pos().x()
        if event.button() == QtCore.Qt.LeftButton and self.inside(x):
            f = self.mhz_at(x)
            if self.main.low <= f <= self.main.high:      # outside the view above: not this band, no tuning
                self.nb_listen.emit(round(f, 4))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        x = event.pos().x()
        if self.inside(x):
            f = self.mhz_at(x)
            ok = self.main.low <= f <= self.main.high
            self.setCursor(QtCore.Qt.CrossCursor if ok else QtCore.Qt.ForbiddenCursor)
            self.hovered.emit(f)
            W.QToolTip.showText(event.globalPos(), f"{f:.4f} MHz\n" + (
                T("click: listen here") if ok else T("outside the band chosen above: change the band to listen here")),
                self)
        else:
            self.unsetCursor()
            self.hovered.emit(None)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hovered.emit(None)
        super().leaveEvent(event)
