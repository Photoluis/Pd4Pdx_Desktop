"""Radio-style frequency display: 7-segment digits drawn with QPainter (no font to install), unlit segments
visible as on a real LCD/VFD. TX in red, RX in green, the same size side by side."""
from PyQt5 import QtCore, QtGui, QtWidgets as W

# segments a b c d e f g
DIGITS = {
    "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc",
    "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g", " ": "",
}
TX_RED = "#ff3426"
RX_GREEN = "#32ff6e"


def segment_polygons(x, y, w, h, t):
    """The 7 segments of a digit cell (x, y, w, h), thickness t, as hexagons with pointed ends."""
    def hseg(cx0, cx1, cy):
        return QtGui.QPolygonF([QtCore.QPointF(cx0, cy), QtCore.QPointF(cx0 + t / 2, cy - t / 2),
                                QtCore.QPointF(cx1 - t / 2, cy - t / 2), QtCore.QPointF(cx1, cy),
                                QtCore.QPointF(cx1 - t / 2, cy + t / 2), QtCore.QPointF(cx0 + t / 2, cy + t / 2)])

    def vseg(cx, cy0, cy1):
        return QtGui.QPolygonF([QtCore.QPointF(cx, cy0), QtCore.QPointF(cx + t / 2, cy0 + t / 2),
                                QtCore.QPointF(cx + t / 2, cy1 - t / 2), QtCore.QPointF(cx, cy1),
                                QtCore.QPointF(cx - t / 2, cy1 - t / 2), QtCore.QPointF(cx - t / 2, cy0 + t / 2)])
    g = t * 0.18                                      # gap between segments
    l, r = x + t / 2, x + w - t / 2
    top, mid, bot = y + t / 2, y + h / 2, y + h - t / 2
    return {
        "a": hseg(l + g, r - g, top), "g": hseg(l + g, r - g, mid), "d": hseg(l + g, r - g, bot),
        "f": vseg(l, top + g, mid - g), "b": vseg(r, top + g, mid - g),
        "e": vseg(l, mid + g, bot - g), "c": vseg(r, mid + g, bot - g),
    }


class FreqDisplay(W.QFrame):
    """[TX] 2403.750 MHz with a small second line (SR, mode, device) and a badge (ON AIR / LOCK)."""

    def __init__(self, side, color, parent=None):
        super().__init__(parent)
        self.side, self.color = side, QtGui.QColor(color)
        self.text, self.sub, self.badge, self.badge_on, self.active = "", "", "", False, True
        self.digits = 8                                   # 10491.558 / 2403.750 right aligned in the same cell
        self.setObjectName("freqDisplay")
        self.setMinimumHeight(64)
        self.setSizePolicy(W.QSizePolicy.Fixed, W.QSizePolicy.Fixed)
        self.setFixedSize(470, 72)

    def set_state(self, mhz, sub="", badge="", badge_on=False, active=True, decimals=3):
        """decimals: 3 = kHz (DATV), 5 = 10 Hz (SSB / CW / SSTV receivers, v0.29.1)."""
        text = f"{mhz:.{decimals}f}" if mhz is not None else "-----." + "-" * decimals
        self.digits = 5 + decimals
        new = (text, sub, badge, badge_on, active)
        if new != (self.text, self.sub, self.badge, self.badge_on, self.active):
            self.text, self.sub, self.badge, self.badge_on, self.active = new
            self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QtGui.QPen(self.color.darker(260), 2))
        p.setBrush(QtGui.QColor("#07090b"))
        p.drawRoundedRect(r, 8, 8)
        lit = QtGui.QColor(self.color)
        if not self.active:
            lit = lit.darker(170)
        ghost = QtGui.QColor(self.color)
        ghost.setAlpha(22)
        # side label TX / RX
        f = QtGui.QFont("Sans Serif")
        f.setPixelSize(int(r.height() * .36))
        f.setBold(True)
        p.setFont(f)
        p.setPen(lit)
        label_w = r.height() * .62
        p.drawText(QtCore.QRectF(r.left() + 8, r.top(), label_w, r.height() * .62), QtCore.Qt.AlignCenter, self.side)
        # badge under the label
        if self.badge:
            bf = QtGui.QFont("Sans Serif")
            bf.setPixelSize(max(8, int(r.height() * .15)))
            bf.setBold(True)
            p.setFont(bf)
            br = QtCore.QRectF(r.left() + 5, r.top() + r.height() * .64, label_w + 6, r.height() * .26)
            if self.badge_on:
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(self.color)
                p.drawRoundedRect(br, 3, 3)
                p.setPen(QtGui.QColor("#07090b"))
            else:
                p.setPen(ghost.lighter(300))
            p.drawText(br, QtCore.Qt.AlignCenter, self.badge)
        # digits, slanted like a radio display
        x0 = r.left() + 8 + label_w + 10
        unit_w = r.height() * .62
        sub_h = r.height() * .22 if self.sub else 0
        dh = r.height() - 14 - sub_h
        dw = dh * .52
        pitch = dw * 1.32
        t = dh * .13
        text = self.text.rjust(self.digits + 1)           # + the decimal point
        n_digits = sum(1 for c in text if c != ".")
        width = n_digits * pitch
        x = r.right() - 8 - unit_w - width
        y = r.top() + 7
        p.save()
        p.translate(0, y + dh)
        p.shear(-0.10, 0)                                 # slant
        p.translate(0, -(y + dh))
        p.setPen(QtCore.Qt.NoPen)
        for ch in text:
            if ch == ".":
                p.setBrush(lit)
                p.drawEllipse(QtCore.QPointF(x - pitch * .14, y + dh - t / 2), t * .55, t * .55)
                continue
            segs = segment_polygons(x, y, dw, dh, t)
            on = DIGITS.get(ch, "")
            for name, poly in segs.items():
                p.setBrush(lit if name in on else ghost)
                p.drawPolygon(poly)
            x += pitch
        p.restore()
        uf = QtGui.QFont("Sans Serif")
        uf.setPixelSize(int(dh * .30))
        uf.setBold(True)
        p.setFont(uf)
        p.setPen(lit)
        p.drawText(QtCore.QRectF(r.right() - 6 - unit_w, y, unit_w, dh), QtCore.Qt.AlignLeft | QtCore.Qt.AlignBottom,
                   " MHz")
        if self.sub:
            sf = QtGui.QFont("Sans Serif")
            sf.setPixelSize(max(9, int(sub_h * .78)))
            p.setFont(sf)
            c = QtGui.QColor(self.color)
            c.setAlpha(190 if self.active else 110)
            p.setPen(c)
            p.drawText(QtCore.QRectF(x0, r.bottom() - sub_h - 3, r.right() - 8 - x0, sub_h),
                       QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, self.sub)
