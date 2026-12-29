"""Radio-style frequency display: 7-segment digits drawn with QPainter (no font to install), unlit segments
visible as on a real LCD/VFD. TX in red, RX in green, the same size side by side."""
import math
import time

from qt import QtCore, QtGui, QtWidgets as W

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


ROLL_S = 0.17                                         # v0.41.0: drum roll of a changed digit
LIFT_PX = 4.0                                         # hovered digit raised; neighbours half as much


def place_values(text):
    """'10489.54996' -> [(char index, MHz value of one step of that digit)] for the digits (not the point)."""
    dot = text.find(".")
    ip = len(text) if dot < 0 else dot
    out = []
    for i, ch in enumerate(text):
        if ch == "." or ch == " ":
            continue
        out.append((i, 10.0 ** (ip - 1 - i) if i < ip else 10.0 ** -(i - ip)))
    return out


class FreqDisplay(W.QFrame):
    """[TX] 2403.750 MHz with a small second line (SR, mode, device) and a badge (ON AIR / LOCK).
    v0.41.0: the digits tune like a drum dial (as in SDRangel): the mouse over a digit lifts it, the wheel (or a
    click in its upper / lower half) moves that digit by one and the changed digits roll. `step` = MHz to add."""
    step = QtCore.pyqtSignal(float)
    label_clicked = QtCore.pyqtSignal()                   # v0.47.3: click on "TX" / "RX" = choose the band

    def __init__(self, side, color, parent=None):
        super().__init__(parent)
        self.cells = []                                   # (QRectF, char index, place MHz)
        self.hover = -1                                   # char index under the mouse
        self.lift = {}                                    # char index -> current lift (px)
        self.roll = {}                                    # char index -> (old char, +1 up / -1 down)
        self.roll_t = 0.0
        self.tunable = True
        self.anim = QtCore.QTimer(self)
        self.anim.setInterval(16)
        self.anim.timeout.connect(self.animate)
        self.setMouseTracking(True)
        self.side, self.color = side, QtGui.QColor(color)
        self.text, self.sub, self.badge, self.badge_on, self.active = "", "", "", False, True
        self.digits = 8                                   # 10491.558 / 2403.750 right aligned in the same cell
        self.setObjectName("freqDisplay")
        self.setMinimumHeight(64)
        self.setSizePolicy(W.QSizePolicy.Fixed, W.QSizePolicy.Fixed)
        self.setFixedSize(470, 72)
        self.tag = ""                                     # v0.56.0: e.g. "×3 HARMONIC" (3 cm), top right
        self.pulse = False                                # v0.56.0: ON AIR breathing (DVB-S2 really on the air)
        self.pulse_timer = QtCore.QTimer(self)
        self.pulse_timer.setInterval(50)
        self.pulse_timer.timeout.connect(self.update)

    PULSE_S = 2.4                                         # one slow fade in and out

    def set_tag(self, text):
        if text != self.tag:
            self.tag = text
            self.update()

    def set_pulse(self, on):
        """v0.56.0 (the user, 29/12): in DVB-S2 the ON AIR badge fades slowly in and out while the signal is really
        sent (transport stream reaching the transmitter); steady otherwise."""
        on = bool(on)
        if on != self.pulse:
            self.pulse = on
            self.pulse_t0 = time.monotonic()
            (self.pulse_timer.start if on else self.pulse_timer.stop)()
            self.update()

    def pulse_level(self):
        """0.18 .. 1.0, cosine fade."""
        if not self.pulse:
            return 1.0
        import math
        ph = (time.monotonic() - getattr(self, "pulse_t0", 0.0)) / self.PULSE_S * 2 * math.pi
        return 0.18 + 0.82 * (0.5 + 0.5 * math.cos(ph))

    def set_state(self, mhz, sub="", badge="", badge_on=False, active=True, decimals=3):
        """decimals: 3 = kHz (DATV), 5 = 10 Hz (SSB / CW / SSTV receivers, v0.29.1)."""
        text = f"{mhz:.{decimals}f}" if mhz is not None else "-----." + "-" * decimals
        if 5 + decimals != self.digits:                   # another layout: the hovered / rolling cells are gone
            self.hover, self.lift, self.roll, self.cells = -1, {}, {}, []
        self.digits = 5 + decimals
        new = (text, sub, badge, badge_on, active)
        if text != self.text and len(text) == len(self.text):
            try:
                up = 1 if float(text) > float(self.text) else -1
            except ValueError:
                up = 0
            if up:
                old = self.text.rjust(self.digits + 1)
                nt = text.rjust(self.digits + 1)
                self.roll = {i: (o, up) for i, (o, n) in enumerate(zip(old, nt)) if o != n and n != "."}
                self.roll_t = time.monotonic()
                self.anim.start()
        if new != (self.text, self.sub, self.badge, self.badge_on, self.active):
            self.text, self.sub, self.badge, self.badge_on, self.active = new
            self.update()

    # --- drum dial (v0.41.0) -------------------------------------------------------------------------------------
    def cell_at(self, pos):
        for r, i, place in self.cells:
            if r.adjusted(-2, -4, 2, 4).contains(QtCore.QPointF(pos)):
                return r, i, place
        return None

    def label_rect(self):
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        return QtCore.QRectF(r.left() + 2, r.top(), r.height() * .62 + 12, r.height())

    def mouseMoveEvent(self, e):
        if self.label_rect().contains(QtCore.QPointF(e.pos())):
            if self.hover != -1:
                self.hover = -1
                self.anim.start()
            self.setCursor(QtCore.Qt.PointingHandCursor)
            return super().mouseMoveEvent(e)
        c = self.cell_at(e.pos()) if self.tunable else None
        h = c[1] if c else -1
        if h != self.hover:
            self.hover = h
            self.setCursor(QtCore.Qt.SizeVerCursor if c else QtCore.Qt.ArrowCursor)
            self.anim.start()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self.hover != -1:
            self.hover = -1
            self.unsetCursor()
            self.anim.start()
        super().leaveEvent(e)

    def wheelEvent(self, e):
        c = self.cell_at(e.pos()) if self.tunable else None
        n = e.angleDelta().y() / 120.0
        if c is None or not n:
            return super().wheelEvent(e)
        e.accept()
        self.step.emit(round(n) * c[2] if abs(n) >= 1 else math.copysign(c[2], n))

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton and self.label_rect().contains(QtCore.QPointF(e.pos())):
            e.accept()
            self.label_clicked.emit()
            return
        c = self.cell_at(e.pos()) if self.tunable else None
        if c is None or e.button() != QtCore.Qt.LeftButton:
            return super().mousePressEvent(e)
        e.accept()
        self.step.emit(c[2] if e.pos().y() < c[0].center().y() else -c[2])

    def animate(self):
        try:
            self._animate()
        except Exception:                                 # a timer slot must never raise (Qt aborts)
            self.hover, self.lift, self.roll = -1, {}, {}
            self.anim.stop()
            self.update()

    def _animate(self):
        busy = bool(self.roll) and time.monotonic() - self.roll_t < ROLL_S
        if self.roll and not busy:
            self.roll = {}
        full = self.text.rjust(self.digits + 1)
        if self.hover >= len(full):
            self.hover = -1
        self.lift = {i: v for i, v in self.lift.items() if i < len(full)}
        for i in set(self.lift) | ({self.hover} if self.hover >= 0 else set()):
            target = LIFT_PX if i == self.hover else LIFT_PX * .4 if self.hover >= 0 and abs(i - self.hover) == 1 \
                and self.text.rjust(self.digits + 1)[i] != "." else 0.0
            cur = self.lift.get(i, 0.0)
            nxt = cur + (target - cur) * .35
            if abs(nxt - target) < .1:
                nxt = target
            if nxt:
                self.lift[i] = nxt
            else:
                self.lift.pop(i, None)
            busy = busy or nxt != target
        if self.hover >= 0:                               # neighbours of the hovered digit
            for j in (self.hover - 1, self.hover + 1):
                if 0 <= j < self.digits + 1 and j not in self.lift and self.text.rjust(self.digits + 1)[j] != ".":
                    self.lift[j] = 0.01
                    busy = True
        self.update()
        if not busy:
            self.anim.stop()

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
                k = self.pulse_level()
                fill = QtGui.QColor(self.color)
                fill.setAlphaF(k)
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(fill)
                p.drawRoundedRect(br, 3, 3)
                if self.pulse:                            # soft glow around the badge at the top of the fade
                    glow = QtGui.QColor(self.color)
                    glow.setAlphaF(0.35 * k)
                    p.setPen(QtGui.QPen(glow, 3))
                    p.setBrush(QtCore.Qt.NoBrush)
                    p.drawRoundedRect(br.adjusted(-2, -2, 2, 2), 4, 4)
                txt = QtGui.QColor("#07090b") if k > 0.5 else QtGui.QColor(self.color).lighter(130)
                p.setPen(txt)
            else:
                p.setPen(ghost.lighter(300))
            p.drawText(br, QtCore.Qt.AlignCenter, self.badge)
        if self.tag:                                      # v0.56.0: ×3 HARMONIC on 3 cm
            tf = QtGui.QFont("Sans Serif")
            tf.setPixelSize(max(8, int(r.height() * .15)))
            tf.setBold(True)
            p.setFont(tf)
            tw = QtGui.QFontMetricsF(tf).horizontalAdvance(self.tag) + 10
            tr = QtCore.QRectF(r.left() + label_w + 18, r.top() + r.height() * .66, tw, r.height() * .24)
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor("#ff9a1f"))
            p.drawRoundedRect(tr, 3, 3)
            p.setPen(QtGui.QColor("#140c02"))
            p.drawText(tr, QtCore.Qt.AlignCenter, self.tag)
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
        places = dict(place_values(text)) if self.text and self.text[0] != "-" else {}
        cells = []
        k = min(1.0, (time.monotonic() - self.roll_t) / ROLL_S) if self.roll else 1.0
        k = 1 - (1 - k) ** 3                              # ease out
        for i, ch in enumerate(text):
            if ch == ".":
                p.setBrush(lit)
                p.drawEllipse(QtCore.QPointF(x - pitch * .14, y + dh - t / 2), t * .55, t * .55)
                continue
            lift = self.lift.get(i, 0.0)
            cell = QtCore.QRectF(x - pitch * .12, y - 3, dw + pitch * .24, dh + 6)
            if i in places:
                cells.append((QtCore.QRectF(cell.left() + dh * .05, cell.top(), cell.width(),
                                            cell.height()), i, places[i]))
            if i == self.hover:                           # the drum under the mouse: a lit cylinder
                g = QtGui.QLinearGradient(0, cell.top(), 0, cell.bottom())
                c0, c1 = QtGui.QColor(self.color), QtGui.QColor(self.color)
                c0.setAlpha(0)
                c1.setAlpha(72)
                g.setColorAt(0, c0)
                g.setColorAt(.5, c1)
                g.setColorAt(1, c0)
                p.setBrush(g)
                edge = QtGui.QColor(self.color)
                edge.setAlpha(110)
                p.setPen(QtGui.QPen(edge, 1))
                p.drawRoundedRect(cell.translated(0, -lift), 4, 4)
                p.setPen(QtCore.Qt.NoPen)
            segs = segment_polygons(x, y - lift, dw, dh, t)
            on = DIGITS.get(ch, "")
            for name, poly in segs.items():           # unlit segments stay in place (the drum window)
                if name not in on:
                    p.setBrush(ghost)
                    p.drawPolygon(poly)
            bright = lit.lighter(125) if i == self.hover else lit
            if i in self.roll and k < 1:
                old, up = self.roll[i]
                h = dh + 6
                p.save()
                p.setClipRect(cell.translated(0, -lift))
                for c_, dy in ((old, -up * h * k), (ch, up * h * (1 - k))):
                    for name, poly in segment_polygons(x, y - lift + dy, dw, dh, t).items():
                        if name in DIGITS.get(c_, ""):
                            p.setBrush(bright)
                            p.drawPolygon(poly)
                p.restore()
            else:
                for name, poly in segs.items():
                    if name in on:
                        p.setBrush(bright)
                        p.drawPolygon(poly)
            x += pitch
        p.restore()
        self.cells = cells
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
