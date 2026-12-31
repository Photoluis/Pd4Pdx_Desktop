"""MISSION CONTROL (v0.39.0): graphic dashboard of the satellite telemetry, in its own window.

Tiles drawn with QPainter (no pictures, no extra packages): on-board clock and counters, Li-ion battery with state of
charge and colours, sun / shadow, OBC thermometer, solar panels, power channels, status lights of the EPS flags,
battery temperature sensors (raw) and a trend chart of the main values. Values come as the dict of umka_tlm (strings
or numbers); a missing value is drawn as '—'. Receive only: nothing here talks to a radio."""
import math
import time

from qt import QtCore, QtGui
from qt import QtWidgets as W

try:
    from i18n import T
except Exception:                                     # pragma: no cover
    def T(text):
        return text

C = {"bg": "#060a11", "tile": "#0b1320", "edge": "#1d3a57", "title": "#3cc8ff", "text": "#dfe6ee",
     "muted": "#6f8696", "green": "#32ff6e", "amber": "#ffb020", "red": "#ff4a3d", "yellow": "#ffd23c",
     "blue": "#2d7dff", "grid": "#16283c", "off": "#2a3644"}

# Li-ion cell: open-circuit voltage -> state of charge (%), typical curve (estimate)
LIION = ((3.00, 0), (3.30, 5), (3.50, 10), (3.60, 20), (3.70, 40), (3.80, 55), (3.90, 70), (4.00, 80),
         (4.10, 92), (4.20, 100))


def num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def soc_percent(volts, cells=2):
    """Estimated state of charge of a Li-ion pack (open-circuit curve, no load correction)."""
    v = num(volts)
    if v is None or cells <= 0:
        return None
    c = v / cells
    if c <= LIION[0][0]:
        return 0.0
    for (v0, p0), (v1, p1) in zip(LIION, LIION[1:]):
        if c <= v1:
            return p0 + (p1 - p0) * (c - v0) / (v1 - v0)
    return 100.0


def soc_color(p):
    if p is None:
        return QtGui.QColor(C["muted"])
    return QtGui.QColor(C["red"] if p < 20 else C["amber"] if p < 45 else C["green"])


def yes(v):
    return str(v).upper() in ("SI", "YES", "ON", "1", "TRUE")


def font(px, bold=False, mono=False):
    f = QtGui.QFont("Consolas" if mono else "Segoe UI")
    f.setPixelSize(max(6, int(px)))
    f.setBold(bold)
    return f


def solar_mw(v):
    return sum(num(v.get(f"SB{i}_V"), 0) * num(v.get(f"SB{i}_MA"), 0) for i in (1, 2, 3))


def fmt_uptime(v):
    s = num(v)
    if s is None:
        return "—"
    d, r = divmod(int(s), 86400)
    return f"{d} d {r // 3600:02d}:{r % 3600 // 60:02d}:{r % 60:02d}"


class Tile(W.QWidget):
    """Framed panel with a title; subclasses draw in content(p, rect)."""
    TITLE = ""

    def __init__(self, title=None, parent=None):
        super().__init__(parent)
        self.title = (title if title is not None else T(self.TITLE)).upper()
        self.values = {}
        self.setMinimumSize(180, 140)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def set_values(self, values):
        self.values = values
        self.update()

    def v(self, key, default=None):
        return self.values.get(key, default)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QtGui.QPen(QtGui.QColor(C["edge"]), 1.2))
        p.setBrush(QtGui.QColor(C["tile"]))
        p.drawRoundedRect(r, 8, 8)
        th = max(16, min(24, self.height() * .11))
        p.setFont(font(th * .62, True))
        p.setPen(QtGui.QColor(C["title"]))
        p.drawText(QtCore.QRectF(r.left() + 10, r.top() + 4, r.width() - 20, th), QtCore.Qt.AlignLeft |
                   QtCore.Qt.AlignVCenter, self.title)
        p.setPen(QtGui.QPen(QtGui.QColor(C["edge"]), 1))
        p.drawLine(QtCore.QPointF(r.left() + 10, r.top() + th + 5), QtCore.QPointF(r.right() - 10, r.top() + th + 5))
        self.content(p, r.adjusted(10, th + 10, -10, -8))
        p.end()

    def content(self, p, r):
        pass

    def text(self, p, rect, s, px, color=None, align=QtCore.Qt.AlignCenter, bold=False, mono=False):
        p.setFont(font(px, bold, mono))
        p.setPen(QtGui.QColor(color or C["text"]))
        p.drawText(rect, align, s)


class ClockTile(Tile):
    TITLE = "On board"

    def content(self, p, r):
        rows = (("OBC UTC", str(self.v("OBC_TIME", "—"))[-19:]), (T("Uptime"), fmt_uptime(self.v("UPTIME_S"))),
                (T("Telemetry counter"), str(self.v("TLM_CNT", "—"))),
                (T("Power supply resets"), str(self.v("PS_RESETS", "—"))),
                (T("Downlink speed"), (f"{int(num(self.v('BAUD')))} bit/s" if num(self.v("BAUD")) else "—")),
                (T("Frames"), f"{self.v('_FRAMES', 0)} · {T('telemetry')} {self.v('_TLM', 0)}"),
                (T("Last frame"), self.v("_AGE", "—")))
        h = r.height() / len(rows)
        px = max(10, min(22, h * .52))
        for i, (k, val) in enumerate(rows):
            y = r.top() + i * h
            self.text(p, QtCore.QRectF(r.left(), y, r.width() * .48, h), k, px * .8, C["muted"],
                      QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            self.text(p, QtCore.QRectF(r.left() + r.width() * .48, y, r.width() * .52, h), val, px, C["yellow"],
                      QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, True, True)


class BatteryTile(Tile):
    """Li-ion pack drawn as a battery: fill = estimated charge, colour green / amber / red, segments, charging bolt,
    current with its direction, LOW / CRITICAL lights."""
    TITLE = "Battery"
    CELLS = 2                                         # UmKA-1: 2S Li-ion (6.0 - 8.4 V)

    def content(self, p, r):
        volts = num(self.v("BAT_V"), num(self.v("BEACON_VBAT_V")))
        pct = soc_percent(volts, self.CELLS)
        col = soc_color(pct)
        bw, bh = r.width() * .58, min(r.height() * .52, r.width() * .26)
        body = QtCore.QRectF(r.left() + 4, r.top() + 6, bw, bh)
        cap = QtCore.QRectF(body.right(), body.center().y() - bh * .18, bw * .05, bh * .36)
        p.setPen(QtGui.QPen(QtGui.QColor(C["text"]), 2.4))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawRoundedRect(body, 7, 7)
        p.setBrush(QtGui.QColor(C["text"]))
        p.drawRoundedRect(cap, 2, 2)
        inner = body.adjusted(5, 5, -5, -5)
        if pct is not None:
            segs = 10
            gap = 3
            sw = (inner.width() - gap * (segs - 1)) / segs
            lit = pct / 100 * segs
            for i in range(segs):
                seg = QtCore.QRectF(inner.left() + i * (sw + gap), inner.top(), sw, inner.height())
                a = max(0.0, min(1.0, lit - i))
                c = QtGui.QColor(col)
                c.setAlphaF(0.12 + 0.88 * a)
                grad = QtGui.QLinearGradient(seg.topLeft(), seg.bottomLeft())
                grad.setColorAt(0, c.lighter(135))
                grad.setColorAt(1, c.darker(140))
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(grad)
                p.drawRoundedRect(seg, 2, 2)
        charging = yes(self.v("F_CARICATORE"))
        if charging:                                   # lightning bolt over the battery
            cx, cy, s = body.center().x(), body.center().y(), bh * .42
            bolt = QtGui.QPolygonF([QtCore.QPointF(cx + s * .15, cy - s), QtCore.QPointF(cx - s * .45, cy + s * .1),
                                    QtCore.QPointF(cx - s * .02, cy + s * .1), QtCore.QPointF(cx - s * .2, cy + s),
                                    QtCore.QPointF(cx + s * .45, cy - s * .15),
                                    QtCore.QPointF(cx + s * .02, cy - s * .15)])
            p.setPen(QtGui.QPen(QtGui.QColor("#101010"), 1.5))
            p.setBrush(QtGui.QColor(C["yellow"]))
            p.drawPolygon(bolt)
        right = QtCore.QRectF(body.right() + bw * .09, r.top(), r.right() - body.right() - bw * .09, bh + 12)
        self.text(p, QtCore.QRectF(right.left(), right.top(), right.width(), right.height() * .55),
                  "—" if volts is None else f"{volts:.3f} V", min(right.height() * .36, right.width() * .2),
                  col.name(), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, True, True)
        self.text(p, QtCore.QRectF(right.left(), right.top() + right.height() * .5, right.width(),
                                   right.height() * .45),
                  "—" if pct is None else f"{pct:.0f} %", min(right.height() * .3, right.width() * .16), C["text"],
                  QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, True, True)
        y = body.bottom() + 10
        ma = num(self.v("BAT_MA"))
        cur = "—" if ma is None else f"{ma:+.0f} mA"
        arrow = "" if ma is None or ma == 0 else ("▲ " if ma > 0 else "▼ ")
        lines = (f"{arrow}{T('current')} {cur}" + ("  ·  " + T("CHARGING") if charging else ""),
                 f"{T('beacon')} {self.v('BEACON_VBAT_V', '—')} V  ·  {self.CELLS}S Li-ion · {T('estimated charge')}")
        lh = (r.bottom() - y) / 3
        for i, s in enumerate(lines):
            self.text(p, QtCore.QRectF(r.left(), y + i * lh, r.width(), lh), s, max(9, min(16, lh * .55)),
                      C["text"] if i == 0 else C["muted"], QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        lights = ((T("LOW"), yes(self.v("F_BAT_MINIMA")), C["amber"]),
                  (T("CRITICAL"), yes(self.v("F_BAT_CRITICA")), C["red"]))
        x = r.left()
        ly = y + 2 * lh
        for name, on, c in lights:
            Lamp.draw(p, QtCore.QRectF(x, ly + 2, r.width() * .48, lh - 4), name, on, c)
            x += r.width() * .5


class Lamp:
    @staticmethod
    def draw(p, rect, name, on, color):
        d = min(rect.height() * .7, 18)
        c = QtGui.QColor(color if on else C["off"])
        cx, cy = rect.left() + d / 2 + 2, rect.center().y()
        if on:
            glow = QtGui.QRadialGradient(QtCore.QPointF(cx, cy), d)
            g = QtGui.QColor(c)
            g.setAlphaF(.55)
            glow.setColorAt(0, g)
            glow.setColorAt(1, QtGui.QColor(0, 0, 0, 0))
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QtCore.QPointF(cx, cy), d, d)
        p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
        p.setBrush(c)
        p.drawEllipse(QtCore.QPointF(cx, cy), d / 2, d / 2)
        p.setFont(font(max(9, min(15, rect.height() * .5)), on))
        p.setPen(QtGui.QColor(C["text"] if on else C["muted"]))
        p.drawText(rect.adjusted(d + 8, 0, 0, 0), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, name)


class SunTile(Tile):
    TITLE = "Sun · shadow"

    def content(self, p, r):
        sun = self.v("SUN")
        power = solar_mw(self.values)
        s = min(r.width(), r.height() * .7) * .36
        c = QtCore.QPointF(r.center().x(), r.top() + s * 1.25)
        if sun is None:
            p.setPen(QtGui.QPen(QtGui.QColor(C["off"]), 2))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawEllipse(c, s * .6, s * .6)
            label, col = "—", C["muted"]
        elif str(sun).upper() in ("SOLE", "SUN"):
            p.setPen(QtGui.QPen(QtGui.QBrush(QtGui.QColor(C["yellow"])), 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
            for k in range(12):
                a = k * math.pi / 6
                p.drawLine(QtCore.QPointF(c.x() + math.cos(a) * s * .72, c.y() + math.sin(a) * s * .72),
                           QtCore.QPointF(c.x() + math.cos(a) * s * 1.0, c.y() + math.sin(a) * s * 1.0))
            g = QtGui.QRadialGradient(c, s * .6)
            g.setColorAt(0, QtGui.QColor("#fff6b0"))
            g.setColorAt(1, QtGui.QColor("#ffb400"))
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(c, s * .55, s * .55)
            label, col = T("SUN"), C["yellow"]
        else:                                          # eclipse: the Earth's shadow over the sun
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor("#5a4a1a"))
            p.drawEllipse(c, s * .55, s * .55)
            p.setBrush(QtGui.QColor("#0a1220"))
            p.setPen(QtGui.QPen(QtGui.QColor(C["blue"]), 1.5))
            p.drawEllipse(QtCore.QPointF(c.x() - s * .22, c.y()), s * .55, s * .55)
            label, col = T("SHADOW"), C["blue"]
        y = c.y() + s * 1.05
        self.text(p, QtCore.QRectF(r.left(), y, r.width(), (r.bottom() - y) * .55), label,
                  max(10, min(26, r.height() * .13)), col, bold=True)
        self.text(p, QtCore.QRectF(r.left(), y + (r.bottom() - y) * .5, r.width(), (r.bottom() - y) * .5),
                  f"{T('solar')} {power / 1000:.0f} mW" if sun is not None else "", max(9, min(16, r.height() * .08)),
                  C["muted"])


class ThermoTile(Tile):
    """Thermometer: -40..+80 °C, blue / green / amber / red."""
    TITLE = "OBC temperature"
    KEY, LO, HI = "OBC_TEMP_C", -40.0, 80.0

    def content(self, p, r):
        t = num(self.v(self.KEY))
        tube_w = max(12, min(26, r.width() * .12))
        x = r.left() + r.width() * .22
        top, bulb_r = r.top() + 6, tube_w * .95
        bottom = r.bottom() - bulb_r * 2 - 4
        tube = QtCore.QRectF(x - tube_w / 2, top, tube_w, bottom - top)
        col = QtGui.QColor(C["muted"] if t is None else C["blue"] if t < 0 else C["green"] if t < 40
                           else C["amber"] if t < 60 else C["red"])
        p.setPen(QtGui.QPen(QtGui.QColor(C["text"]), 2))
        p.setBrush(QtGui.QColor("#05080c"))
        p.drawRoundedRect(tube, tube_w / 2, tube_w / 2)
        bc = QtCore.QPointF(x, bottom + bulb_r)
        p.setBrush(col)
        p.drawEllipse(bc, bulb_r, bulb_r)
        if t is not None:
            k = (min(self.HI, max(self.LO, t)) - self.LO) / (self.HI - self.LO)
            h = (tube.height() - 6) * k
            p.setPen(QtCore.Qt.NoPen)
            p.drawRoundedRect(QtCore.QRectF(tube.left() + 4, tube.bottom() - h - 3 + tube_w / 2, tube_w - 8,
                                            h + bulb_r), 3, 3)
        p.setPen(QtGui.QColor(C["muted"]))
        p.setFont(font(max(8, min(13, r.height() * .06))))
        for v in range(int(self.LO), int(self.HI) + 1, 20):
            y = tube.bottom() - (v - self.LO) / (self.HI - self.LO) * (tube.height() - 6) - 3
            p.drawLine(QtCore.QPointF(tube.right() + 2, y), QtCore.QPointF(tube.right() + 8, y))
            p.drawText(QtCore.QRectF(tube.right() + 10, y - 9, 40, 18), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                       f"{v}")
        self.text(p, QtCore.QRectF(r.left() + r.width() * .45, r.top(), r.width() * .55, r.height()),
                  "—" if t is None else f"{t:.0f} °C", max(12, min(40, r.width() * .16)), col.name(), bold=True,
                  mono=True)


class SolarTile(Tile):
    """The three solar panels: cells lit by the current, V / mA / mW of each, total."""
    TITLE = "Solar panels"

    def content(self, p, r):
        n = 3
        gap = r.width() * .03
        w = (r.width() - gap * (n - 1)) / n
        ph = r.height() * .6
        imax = max([num(self.v(f"SB{i}_MA"), 0) for i in (1, 2, 3)] + [200.0])
        total = 0.0
        for i in range(n):
            k = i + 1
            v, ma = num(self.v(f"SB{k}_V")), num(self.v(f"SB{k}_MA"))
            x = r.left() + i * (w + gap)
            panel = QtCore.QRectF(x, r.top() + 2, w, ph)
            lit = 0.0 if ma is None else min(1.0, ma / imax)
            p.setPen(QtGui.QPen(QtGui.QColor("#9fb2c6"), 1.5))
            p.setBrush(QtGui.QColor("#0a1a33"))
            p.drawRect(panel)
            cols, rows = 4, 3
            cw, chh = (panel.width() - 8) / cols, (panel.height() - 8) / rows
            base = QtGui.QColor(C["blue"])
            for cy in range(rows):
                for cx in range(cols):
                    cell = QtCore.QRectF(panel.left() + 4 + cx * cw + 1, panel.top() + 4 + cy * chh + 1,
                                         cw - 2, chh - 2)
                    c = QtGui.QColor(base)
                    c.setAlphaF(0.18 + 0.82 * lit)
                    g = QtGui.QLinearGradient(cell.topLeft(), cell.bottomRight())
                    g.setColorAt(0, c.lighter(160))
                    g.setColorAt(1, c)
                    p.setPen(QtCore.Qt.NoPen)
                    p.setBrush(g)
                    p.drawRect(cell)
            mw = (v or 0) * (ma or 0)
            total += mw
            ty = panel.bottom() + 4
            th = (r.bottom() - ty) / 2
            self.text(p, QtCore.QRectF(x, ty, w, th),
                      f"{T('Panel')} {k}  " + ("—" if v is None else f"{v:.2f} V"), max(9, min(16, th * .55)),
                      C["text"], bold=True)
            self.text(p, QtCore.QRectF(x, ty + th, w, th),
                      ("—" if ma is None else f"{ma:.0f} mA · {mw:.0f} mW"), max(9, min(15, th * .5)),
                      C["yellow"] if lit > .05 else C["muted"], mono=True)
        self.title = f"{T('Solar panels').upper()} · {total:.0f} mW"


class ChannelsTile(Tile):
    """Power channels 1-4: ON / OFF light, current bar, overcurrent in red."""
    TITLE = "Power channels"

    def content(self, p, r):
        n = 4
        h = r.height() / n
        imax = max([num(self.v(f"CH{i}_MA"), 0) for i in range(1, 5)] + [100.0])
        for i in range(n):
            k = i + 1
            y = r.top() + i * h
            on = yes(self.v(f"F_CH{k}"))
            over = yes(self.v(f"F_CH{k}_SOVRACORR"))
            ma = num(self.v(f"CH{k}_MA"))
            Lamp.draw(p, QtCore.QRectF(r.left(), y + 2, r.width() * .3, h - 4), f"CH{k}",
                      on or over, C["red"] if over else C["green"])
            bar = QtCore.QRectF(r.left() + r.width() * .3, y + h * .28, r.width() * .45, h * .44)
            p.setPen(QtGui.QPen(QtGui.QColor(C["edge"]), 1))
            p.setBrush(QtGui.QColor("#05080c"))
            p.drawRoundedRect(bar, 3, 3)
            if ma:
                fill = QtCore.QRectF(bar.left() + 2, bar.top() + 2, (bar.width() - 4) * min(1, ma / imax),
                                     bar.height() - 4)
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor(C["red"] if over else C["title"]))
                p.drawRoundedRect(fill, 2, 2)
            self.text(p, QtCore.QRectF(bar.right() + 6, y, r.right() - bar.right() - 6, h),
                      "—" if ma is None else f"{ma:.0f} mA", max(9, min(16, h * .42)),
                      C["red"] if over else C["text"], QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, mono=True)


class FlagsTile(Tile):
    """Status lights of the EPS flags."""
    TITLE = "Status"
    FLAGS = (("F_CARICATORE", "Charger", "green"), ("F_RISC1", "Heater 1", "amber"),
             ("F_RISC2", "Heater 2", "amber"), ("F_TEMP_SOPRA_MAX", "Temperature high", "red"),
             ("F_TEMP_BASSA", "Temperature low", "blue"), ("F_BAT_MINIMA", "Battery low", "amber"),
             ("F_BAT_CRITICA", "Battery critical", "red"))

    def content(self, p, r):
        h = r.height() / len(self.FLAGS)
        for i, (key, name, c) in enumerate(self.FLAGS):
            Lamp.draw(p, QtCore.QRectF(r.left(), r.top() + i * h + 1, r.width(), h - 2), T(name),
                      yes(self.v(key)), C[c])


class SensorsTile(Tile):
    """The four battery temperature sensors: raw values (the scale of UmKA-1 is not published)."""
    TITLE = "Battery sensors (raw)"

    def content(self, p, r):
        vals = [num(self.v(f"T_BAT{i}_RAW")) for i in range(1, 5)]
        known = [v for v in vals if v is not None]
        lo, hi = (min(known + [0]), max(known + [1])) if known else (0, 1)
        span = max(1.0, hi - lo)
        w = r.width() / 4
        for i, v in enumerate(vals):
            x = r.left() + i * w
            bar = QtCore.QRectF(x + w * .3, r.top() + 4, w * .4, r.height() * .68)
            p.setPen(QtGui.QPen(QtGui.QColor(C["edge"]), 1))
            p.setBrush(QtGui.QColor("#05080c"))
            p.drawRoundedRect(bar, 3, 3)
            if v is not None:
                k = 0.15 + 0.85 * (v - lo) / span
                f = QtCore.QRectF(bar.left() + 2, bar.bottom() - 2 - (bar.height() - 4) * k, bar.width() - 4,
                                  (bar.height() - 4) * k)
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor(C["amber"]))
                p.drawRoundedRect(f, 2, 2)
            self.text(p, QtCore.QRectF(x, bar.bottom() + 2, w, (r.bottom() - bar.bottom()) / 2),
                      f"T{i + 1}", max(9, min(14, r.height() * .08)), C["muted"])
            self.text(p, QtCore.QRectF(x, bar.bottom() + (r.bottom() - bar.bottom()) / 2, w,
                                       (r.bottom() - bar.bottom()) / 2),
                      "—" if v is None else f"{v:.0f}", max(9, min(15, r.height() * .09)), C["text"], mono=True)


class TrendTile(Tile):
    """Trend of the main values over the on-board time (each series with its own scale, last value in the legend)."""
    TITLE = "Trend"
    SERIES = (("BAT_V", "Battery V", "green", "{:.3f} V"), ("BAT_MA", "Battery mA", "amber", "{:+.0f} mA"),
              ("_SOLAR_MW", "Solar mW", "yellow", "{:.0f} mW"), ("OBC_TEMP_C", "OBC °C", "red", "{:.0f} °C"))

    def __init__(self, parent=None):
        super().__init__(None, parent)
        self.history = []                               # [(t, values)]
        self.setMinimumHeight(180)

    def set_history(self, history):
        self.history = history
        self.update()

    def content(self, p, r):
        leg_h = max(18, min(26, r.height() * .14))
        plot = QtCore.QRectF(r.left() + 4, r.top() + leg_h + 4, r.width() - 8, r.height() - leg_h - 22)
        p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        for k in range(5):
            y = plot.top() + k * plot.height() / 4
            p.drawLine(QtCore.QPointF(plot.left(), y), QtCore.QPointF(plot.right(), y))
        pts = [(t, v) for t, v in self.history if t is not None]
        x = r.left()
        lw = r.width() / len(self.SERIES)
        if len(pts) < 2:
            self.text(p, plot, T("The trend starts with the second telemetry frame"), 14, C["muted"])
        t0, t1 = (pts[0][0], pts[-1][0]) if len(pts) >= 2 else (0, 1)
        dt = max(1.0, t1 - t0)
        for key, name, c, fmt in self.SERIES:
            series = [(t, solar_mw(v) if key == "_SOLAR_MW" else num(v.get(key))) for t, v in pts
                      if key == "_SOLAR_MW" or num(v.get(key)) is not None]
            last = series[-1][1] if series else None
            Lamp.draw(p, QtCore.QRectF(x, r.top(), lw, leg_h), f"{T(name)}  " +
                      ("—" if last is None else fmt.format(last)), True, C[c])
            x += lw
            if len(series) < 2:
                continue
            lo, hi = min(s for _, s in series), max(s for _, s in series)
            if hi - lo < 1e-9:
                lo, hi = lo - 1, hi + 1
            poly = QtGui.QPolygonF([QtCore.QPointF(plot.left() + (t - t0) / dt * plot.width(),
                                                   plot.bottom() - (s - lo) / (hi - lo) * plot.height() * .9 -
                                                   plot.height() * .05) for t, s in series])
            p.setPen(QtGui.QPen(QtGui.QColor(C[c]), 2))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawPolyline(poly)
        if len(pts) >= 2:
            span = time.strftime("%H:%M:%S", time.gmtime(t0)) + "  →  " + time.strftime("%H:%M:%S UTC",
                                                                                          time.gmtime(t1))
            self.text(p, QtCore.QRectF(plot.left(), plot.bottom() + 2, plot.width(), 18),
                      f"{span}  ·  {len(pts)} {T('points')}", 12, C["muted"])


class SMeterTile(Tile):
    """v0.51.0: S-meter of the receiver (RX DSP MONITOR): S/N over the noise floor as S units (6 dB each, S9 = 54 dB
    over S0 is not calibrated: the scale is the S/N, 0..60 dB), peak hold 3 s, level in dBFS. Values: _SM = (dBFS,
    S/N dB, squelch closed) or None."""
    TITLE = "S-meter"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.peak, self.peak_t, self.shown = 0.0, 0.0, 0.0

    def content(self, p, r):
        import time as _t
        sm = self.v("_SM")
        if not sm:
            self.text(p, r, T("receiver off"), 14, C["muted"])
            return
        lev, snr, _sq = sm
        snr = max(0.0, float(snr))
        self.shown += (snr - self.shown) * (0.6 if snr > self.shown else 0.25)   # fast attack, slow decay
        now = _t.monotonic()
        if snr >= self.peak or now - self.peak_t > 3:
            self.peak, self.peak_t = snr, now
        units = self.shown / 6.0
        label = f"S{min(9, int(units))}" + (f"+{(self.shown - 54):.0f}" if self.shown > 54 else "")
        top = QtCore.QRectF(r.left(), r.top(), r.width(), r.height() * .38)
        self.text(p, top, label, min(top.height() * .8, r.width() * .22), C["green"], QtCore.Qt.AlignLeft |
                  QtCore.Qt.AlignVCenter, True, True)
        self.text(p, top, f"{self.shown:.0f} dB S/N\n{float(lev):.0f} dBFS", min(16, top.height() * .3),
                  C["yellow"], QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, True, True)
        bar = QtCore.QRectF(r.left(), r.top() + r.height() * .48, r.width(), r.height() * .22)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#101c2c"))
        p.drawRoundedRect(bar, 3, 3)
        full = 60.0
        x9 = bar.left() + bar.width() * 54 / full
        fill = min(1.0, self.shown / full)
        g = QtGui.QLinearGradient(bar.left(), 0, bar.right(), 0)
        g.setColorAt(0.0, QtGui.QColor(C["green"]))
        g.setColorAt(54 / full, QtGui.QColor(C["yellow"]))
        g.setColorAt(1.0, QtGui.QColor(C["red"]))
        p.setBrush(g)
        p.drawRoundedRect(QtCore.QRectF(bar.left(), bar.top(), bar.width() * fill, bar.height()), 3, 3)
        px = bar.left() + bar.width() * min(1.0, self.peak / full)
        p.setPen(QtGui.QPen(QtGui.QColor(C["text"]), 2))
        p.drawLine(QtCore.QPointF(px, bar.top() - 2), QtCore.QPointF(px, bar.bottom() + 2))
        p.setPen(QtGui.QPen(QtGui.QColor(C["muted"]), 1))
        fs = max(8, min(13, r.height() * .1))
        for s in range(1, 10, 2):
            x = bar.left() + bar.width() * s * 6 / full
            p.drawLine(QtCore.QPointF(x, bar.bottom()), QtCore.QPointF(x, bar.bottom() + 4))
            self.text(p, QtCore.QRectF(x - 14, bar.bottom() + 4, 28, fs * 1.6), str(s), fs, C["muted"])
        self.text(p, QtCore.QRectF(x9 + 2, bar.bottom() + 4, bar.right() - x9, fs * 1.6), "+", fs, C["red"])


class Dashboard(W.QWidget):
    """The tiles in a grid: clock | battery | sun | thermometer / solar | channels | status | sensors / trend."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("missionDashboard")
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QtGui.QPalette.Window, QtGui.QColor(C["bg"]))
        self.setPalette(pal)
        g = W.QGridLayout(self)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(8)
        self.clock, self.battery, self.sun, self.thermo = ClockTile(), BatteryTile(), SunTile(), ThermoTile()
        self.solar, self.channels, self.flags, self.sensors = SolarTile(), ChannelsTile(), FlagsTile(), SensorsTile()
        self.trend = TrendTile()
        self.smeter = SMeterTile()                         # v0.51.0
        g.addWidget(self.clock, 0, 0, 1, 2)
        g.addWidget(self.battery, 0, 2, 1, 2)
        g.addWidget(self.sun, 0, 4)
        g.addWidget(self.thermo, 0, 5)
        g.addWidget(self.solar, 1, 0, 1, 3)
        g.addWidget(self.channels, 1, 3, 1, 2)
        g.addWidget(self.flags, 1, 5)
        g.addWidget(self.trend, 2, 0, 1, 4)
        g.addWidget(self.smeter, 2, 4)
        g.addWidget(self.sensors, 2, 5)
        for c in range(6):
            g.setColumnStretch(c, 1)
        for row, s in ((0, 3), (1, 3), (2, 3)):
            g.setRowStretch(row, s)
        self.tiles = (self.clock, self.battery, self.sun, self.thermo, self.solar, self.channels, self.flags,
                      self.sensors, self.smeter)

    def set_values(self, values, history=None):
        v = dict(values)
        v["_SOLAR_MW"] = solar_mw(v)
        for t in self.tiles:
            t.set_values(v)
        if history is not None:
            self.trend.set_history(history)


class MissionControlWindow(W.QWidget):
    """Own window (maximized on another screen if there is one): header + the telemetry panel."""

    back_requested = QtCore.pyqtSignal()

    def __init__(self, panel, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.setObjectName("missionControl")
        self.setWindowTitle("Pd4Pdx Desktop · MISSION CONTROL")
        self.setStyleSheet(f"QWidget#missionControl {{ background:{C['bg']}; }} "
                           f"QWidget#missionControl QLabel {{ color:{C['text']}; background:transparent; }}")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.panel = panel
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        head = W.QHBoxLayout()
        self.h_title = W.QLabel("MISSION CONTROL")
        self.h_title.setFont(font(30, True))
        self.h_title.setStyleSheet(f"color:{C['text']}; background:transparent;")
        head.addWidget(self.h_title)
        self.h_sat = W.QLabel("")
        self.h_sat.setFont(font(22, True))
        self.h_sat.setStyleSheet(f"color:{C['title']};")
        head.addSpacing(20)
        head.addWidget(self.h_sat)
        head.addStretch(1)
        self.h_rx = W.QLabel("")
        self.h_rx.setFont(font(18, True))
        head.addWidget(self.h_rx)
        head.addSpacing(24)
        self.h_utc = W.QLabel("")
        self.h_utc.setFont(font(26, True, True))
        self.h_utc.setStyleSheet(f"color:{C['yellow']};")
        head.addWidget(self.h_utc)
        head.addSpacing(16)
        self.back = W.QToolButton()
        self.back.setText("⤓ " + T("Back in the main window"))
        self.back.clicked.connect(self.back_requested.emit)
        self.back.setFont(font(15, True))                  # v0.47.4: 30 % larger
        self.back.setMinimumHeight(40)
        head.addWidget(self.back)
        lay.addLayout(head)
        self.body = lay
        self.take(panel)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)
        self.tick()

    def take(self, panel):
        self.panel = panel
        self.body.addWidget(panel, 1)
        panel.show()

    def tick(self):
        if not self.isVisible():
            return
        self.h_utc.setText(time.strftime("%H:%M:%S UTC", time.gmtime()))
        pn = self.panel
        self.h_sat.setText(pn.header_text())
        st, col = pn.rx_state()
        self.h_rx.setText("●  " + st)
        self.h_rx.setStyleSheet(f"color:{col};")

    def closeEvent(self, e):
        """Closing the window does not stop the reception: the TELEMETRY mode key opens it again."""
        e.accept()


# --- packet (AX.25 / APRS) dashboard (v0.40.0) -------------------------------------------------------------------
import os                                                     # noqa: E402

MAP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps")
import map_tiles                                              # noqa: E402  v0.48.0
MAP_FILE = os.path.join(MAP_DIR, "world_dark_5400x2700.jpg")             # v0.42.0: 15 px per degree
if not os.path.exists(MAP_FILE):
    MAP_FILE = os.path.join(MAP_DIR, "world_dark_2048x1024.jpg")

# starting views (lat0, lat1, lon0, lon1): the IARU region of the own station (v0.42.0)
IARU_VIEWS = {1: (24.0, 72.0, -25.0, 50.0), 2: (-12.0, 72.0, -170.0, -30.0), 3: (-50.0, 50.0, 60.0, 180.0)}


def iaru_region(lat, lon):
    """Rough IARU region of a position: 2 = the Americas, 3 = Asia-Pacific east of ~60 E (but not Russia west of
    the Urals band, Middle East, Africa), 1 = the rest (Europe, Africa, Middle East, northern Asia)."""
    if lon < -30:
        return 2
    if lon > 60 and not (lat > 40 and lon < 110) or lon > 110:
        return 3
    return 1


def ago(t, now=None):
    s = max(0, int((now or time.time()) - t))
    return f"{s} s" if s < 60 else f"{s // 60} min" if s < 3600 else f"{s // 3600} h"


def age_color(t, now=None):
    s = (now or time.time()) - t
    return QtGui.QColor(C["green"] if s < 120 else C["yellow"] if s < 900 else C["amber"] if s < 3600 else C["muted"])


class PacketClockTile(Tile):
    TITLE = "Traffic"

    def content(self, p, r):
        st = self.values.get("_st")
        rows = ((T("Frames"), str(self.v("_FRAMES", 0))), (T("Stations"), str(len(st.by) if st else 0)),
                (T("Positions"), str(st.n_pos if st else 0)), (T("Messages"), str(st.n_msg if st else 0)),
                (T("Telemetry"), str(st.n_tlm if st else 0)), (T("Fixed (1 bit)"), str(self.v("_FIXED", 0))),
                (T("Last frame"), self.v("_AGE", "—")))
        h = r.height() / len(rows)
        px = max(10, min(22, h * .52))
        for i, (k, val) in enumerate(rows):
            y = r.top() + i * h
            self.text(p, QtCore.QRectF(r.left(), y, r.width() * .55, h), k, px * .8, C["muted"],
                      QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            self.text(p, QtCore.QRectF(r.left() + r.width() * .5, y, r.width() * .5, h), val, px, C["yellow"],
                      QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, True, True)


# --- v0.59.0: APRS view options shared by map, radar and stations list (ideas from aprs.fi) ---------------------
APRS_KINDS = (("fixed", "Fixed stations"), ("mobile", "Mobile stations"), ("digi", "Digipeaters and gateways"),
              ("wx", "Weather stations"), ("object", "Objects and items"),
              ("nopos", "Without position (messages, status, telemetry)"))
APRS_AGES = ((0, "Everything (48 h)"), (10, "10 min"), (30, "30 min"), (60, "1 h"), (180, "3 h"), (720, "12 h"))


class AprsView:
    """Filters (station class, age), tracks and digipeater paths on/off, selected station; saved in QSettings."""

    def __init__(self):
        self.kinds = {k for k, _ in APRS_KINDS}
        self.age_min = 0
        self.tracks = True
        self.paths = True
        self.selected = None
        self.store = None

    def load(self, store):
        self.store = store
        if store in (None, False):
            return
        k = store.value("aprs_kinds", None)
        if k is not None:
            self.kinds = {x for x in str(k).split(",") if x in dict(APRS_KINDS)}
        try:
            self.age_min = int(store.value("aprs_age", self.age_min))
        except (TypeError, ValueError):
            pass
        self.tracks = str(store.value("aprs_tracks", "true")).lower() != "false"
        self.paths = str(store.value("aprs_paths", "true")).lower() != "false"

    def save(self):
        if self.store not in (None, False):
            self.store.setValue("aprs_kinds", ",".join(sorted(self.kinds)))
            self.store.setValue("aprs_age", self.age_min)
            self.store.setValue("aprs_tracks", "true" if self.tracks else "false")
            self.store.setValue("aprs_paths", "true" if self.paths else "false")


VIEW = AprsView()


def station_class(s):
    """fixed / mobile / digi / wx / object / nopos (for the filters and the symbol colour)."""
    sym = str(s.get("symbol", ""))
    if s.get("kind") in ("object", "item"):
        return "object"
    if s.get("lat") is None:
        return "nopos"
    if s.get("wx") or sym[1:2] == "_":
        return "wx"
    if sym[1:2] in ("#", "&") or sym in ("/r",):
        return "digi"
    if s.get("kind") == "Mic-E" or (s.get("speed_kmh") or 0) > 0 or sym in ("/>", "/k", "/u", "/v", "/j", "/<",
                                                                              "/b", "/[", "/^", "/'", "/X", "/Y",
                                                                              "/s", "/R", "/O", "/U", "/="):
        return "mobile"
    return "fixed"


def shown(s, now=None, view=None):
    view = view or VIEW
    if station_class(s) not in view.kinds:
        return False
    return not view.age_min or (now or time.time()) - s.get("last", 0) <= view.age_min * 60


def _located(st):
    now = time.time()
    return [s for s in (st.recent() if st else []) if s.get("lat") is not None and shown(s, now)]


def aprs_menu(m, widget):
    """Entries of the APRS view (filters, age, tracks, paths, selection) added to a context menu."""
    def redraw():
        VIEW.save()
        for t in widget.window().findChildren(Tile):
            t.update()
        if isinstance(widget, Tile):
            widget.update()

    def flip(attr):
        setattr(VIEW, attr, not getattr(VIEW, attr))
        redraw()

    def kind(k):
        VIEW.kinds ^= {k}
        redraw()

    def age(a):
        VIEW.age_min = a
        redraw()

    a = m.addAction(T("Tracks"), lambda: flip("tracks"))
    a.setCheckable(True)
    a.setChecked(VIEW.tracks)
    a = m.addAction(T("Digipeater paths"), lambda: flip("paths"))
    a.setCheckable(True)
    a.setChecked(VIEW.paths)
    sm = m.addMenu(T("Show"))
    for k, label in APRS_KINDS:
        a = sm.addAction(T(label), lambda k=k: kind(k))
        a.setCheckable(True)
        a.setChecked(k in VIEW.kinds)
    sm = m.addMenu(T("Heard in the last"))
    for mins, label in APRS_AGES:
        a = sm.addAction(T(label), lambda x=mins: age(x))
        a.setCheckable(True)
        a.setChecked(mins == VIEW.age_min)
    if VIEW.selected:
        m.addSeparator()
        m.addAction(T("Open on aprs.fi (browser)") + f" · {VIEW.selected}",
                    lambda c=VIEW.selected: QtGui.QDesktopServices.openUrl(
                        QtCore.QUrl("https://aprs.fi/#!call=a%2F" + QtCore.QUrl.toPercentEncoding(c).data().decode())))
        m.addAction(T("Clear the selection"), lambda: (setattr(VIEW, "selected", None), redraw()))


def station_lines(s, now=None):
    """Text lines of the detail box of a station (like the aprs.fi info balloon)."""
    glyph, name = __import__("ax25").symbol_info(s.get("symbol"))
    out = [(f"{glyph} {s['call']}", C["yellow"])]
    if name:
        out.append((T(name), C["muted"]))
    out.append((T("Last") + f" {ago(s.get('last', 0), now)} · {s.get('n', 0)} " + T("packets"), C["text"]))
    if s.get("km") is not None:
        out.append((f"{s['km']:.1f} km · AZ {s['az']:.0f}°", C["text"]))
    mv = []
    if s.get("speed_kmh") is not None:
        mv.append(f"{s['speed_kmh']:.0f} km/h")
    if s.get("course") is not None:
        mv.append(f"{s['course']:.0f}°")
    if s.get("alt_m") is not None:
        mv.append(f"{s['alt_m']:.0f} m")
    if mv:
        out.append((" · ".join(mv), C["text"]))
    wx = s.get("wx") or {}
    if wx:
        w = []
        if "temp_c" in wx:
            w.append(f"{wx['temp_c']:.1f} °C")
        if "hum" in wx:
            w.append(f"{wx['hum']} %")
        if "press_hpa" in wx:
            w.append(f"{wx['press_hpa']:.1f} hPa")
        if "wind_kmh" in wx:
            w.append(T("wind") + f" {wx.get('wind_dir', 0):.0f}° {wx['wind_kmh']:.0f} km/h")
        if "gust_kmh" in wx:
            w.append(T("gusts") + f" {wx['gust_kmh']:.0f}")
        if "rain1h_mm" in wx:
            w.append(T("rain 1 h") + f" {wx['rain1h_mm']:.1f} mm")
        out.append((" · ".join(w), C["title"]))
    out.append((T("Via") + ": " + (" > ".join(s.get("digis") or []) or T("direct")), C["amber"]))
    if s.get("radio"):
        out.append((s["radio"], C["muted"]))
    c = s.get("comment") or s.get("text") or ""
    if c:
        out.append((c[:70], C["text"]))
    return out


class RadarTile(Tile):
    """Own station in the centre, heard stations by azimuth (north up) and distance (log scale 1..max km)."""
    TITLE = "Radar"

    def content(self, p, r):
        st = self.values.get("_st")
        R = min(r.width(), r.height()) / 2 - 14
        c = QtCore.QPointF(r.center().x(), r.center().y())
        pts = [s for s in _located(st) if s.get("km") is not None]
        kmax = max([s["km"] for s in pts] + [50.0])
        top = 10 ** math.ceil(math.log10(kmax))

        def rad(km):
            return R * math.log10(1 + 9 * min(km, top) / top) if km > 0 else 0

        p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        p.setBrush(QtCore.Qt.NoBrush)
        for k in (top / 100, top / 10, top):
            rr = rad(k)
            p.drawEllipse(c, rr, rr)
            p.setPen(QtGui.QColor(C["muted"]))
            p.setFont(font(10))
            p.drawText(QtCore.QPointF(c.x() + 3, c.y() - rr + 11), f"{k:g} km")
            p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        for a in range(0, 360, 30):
            x, y = math.sin(math.radians(a)), -math.cos(math.radians(a))
            p.drawLine(c, QtCore.QPointF(c.x() + x * R, c.y() + y * R))
        for a, lab in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
            x, y = math.sin(math.radians(a)), -math.cos(math.radians(a))
            self.text(p, QtCore.QRectF(c.x() + x * (R + 8) - 10, c.y() + y * (R + 8) - 9, 20, 18), lab, 12,
                      C["title"], bold=True)
        now = time.time()
        for s in pts[:60]:
            rr = rad(s["km"])
            x, y = math.sin(math.radians(s["az"])), -math.cos(math.radians(s["az"]))
            q = QtCore.QPointF(c.x() + x * rr, c.y() + y * rr)
            col = age_color(s["last"], now)
            p.setPen(QtGui.QPen(QtGui.QColor("#ffffff" if s["call"] == VIEW.selected else "#000000"),
                                2 if s["call"] == VIEW.selected else 1))
            p.setBrush(col)
            p.drawEllipse(q, 5, 5)
            p.setPen(col)
            p.setFont(font(11, True))
            p.drawText(QtCore.QPointF(q.x() + 7, q.y() + 4), s["call"])
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(C["red"]))
        p.drawEllipse(c, 5, 5)
        if not pts:
            self.text(p, QtCore.QRectF(r.left(), r.bottom() - 24, r.width(), 22),
                      T("No position yet (or locator missing in the settings)"), 12, C["muted"])


class MapTile(Tile):
    """World map (v0.42.0): wheel = zoom at the pointer, drag = move, right click = views and map type.
    v0.48.0: online tiles (Esri World Imagery, names, streets; map_tiles.py) over the built-in offline map, opens
    around the own station (APRS is local: ~100 km), shapes true to scale (longitude scaled by 1/cos(lat))."""
    TITLE = "Map"
    _img = None
    MIN_SPAN = 0.4                                         # degrees of latitude at the deepest zoom (offline)
    MIN_SPAN_TILES = 0.008                                 # ~900 m with the online tiles
    LOCAL_SPAN = 2.0                                       # degrees of latitude around the station (~220 km)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.view = None                                   # (lat_c, lon_c, lat_span); None = region view
        self.area = QtCore.QRectF()
        self.drag = None
        self.cache = (None, None)
        self.setMouseTracking(True)
        self.store = None                                  # QSettings of the program (set by the panel)
        self.provider = map_tiles.DEFAULT if map_tiles.network_allowed() else "offline"
        self.tiles_hooked = False
        self.credit = ""
        self.hits = []                                     # v0.59.0: (point, call) of the last drawing
        self.press_at = None
        self.setToolTip(T("Wheel = zoom · drag = move · double click = my station · right click = views and map type"))

    def set_store(self, store):
        self.store = store
        VIEW.load(store)                                   # v0.59.0
        if store not in (None, False):
            v = str(store.value("aprs_map", self.provider))
            if v in map_tiles.PROVIDERS:
                self.provider = v

    def set_provider(self, key):
        self.provider = key
        if self.store not in (None, False):
            self.store.setValue("aprs_map", key)
        self.cache = (None, None)
        self.update()

    def min_span(self):
        return self.MIN_SPAN_TILES if self.provider != "offline" else self.MIN_SPAN

    @staticmethod
    def kx(lat_c):
        """Degrees of longitude per degree of latitude on screen at lat_c (true shapes)."""
        return 1.0 / max(0.2, math.cos(math.radians(lat_c)))

    # --- view --------------------------------------------------------------------------------------------------
    def region_view(self):
        st = self.values.get("_st")
        me = st.my_ll if st else None
        la0, la1, lo0, lo1 = IARU_VIEWS[iaru_region(*me) if me else 1]
        return ((la0 + la1) / 2, (lo0 + lo1) / 2, la1 - la0)

    def home_view(self):
        """v0.48.0: around the own station (APRS ~100 km), else the IARU region."""
        st = self.values.get("_st")
        me = st.my_ll if st else None
        if not me:
            return self.region_view()
        return (me[0], me[1], self.LOCAL_SPAN)

    def all_view(self):
        st = self.values.get("_st")
        pts = _located(st)
        me = st.my_ll if st else None
        lats = [s["lat"] for s in pts] + ([me[0]] if me else [])
        lons = [s["lon"] for s in pts] + ([me[1]] if me else [])
        if not lats:
            return self.region_view()
        r = self.area if self.area.width() > 10 else QtCore.QRectF(0, 0, 400, 300)
        span = max(max(lats) - min(lats), (max(lons) - min(lons)) * r.height() / r.width()
                   / self.kx((max(lats) + min(lats)) / 2), 0.05) * 1.3
        return ((max(lats) + min(lats)) / 2, (max(lons) + min(lons)) / 2, span)

    def bounds(self, r):
        lat_c, lon_c, span = self.view or self.home_view()
        span = max(self.min_span(), min(180.0, span))
        hspan = span * r.width() / max(1.0, r.height()) * (self.kx(lat_c) if span < 60 else 1.0)
        if hspan > 360:                                    # never wider than the world
            hspan, span = 360.0, 360.0 * r.height() / max(1.0, r.width())
        lat_c = max(-90 + span / 2, min(90 - span / 2, lat_c)) if span < 180 else 0.0
        lon_c = max(-180 + hspan / 2, min(180 - hspan / 2, lon_c))
        return lat_c - span / 2, lat_c + span / 2, lon_c - hspan / 2, lon_c + hspan / 2

    def set_view(self, v):
        self.view = v
        self.cache = (None, None)
        self.update()

    # --- mouse -------------------------------------------------------------------------------------------------
    def geo_at(self, pos):
        la0, la1, lo0, lo1 = self.bounds(self.area)
        r = self.area
        return (la1 - (pos.y() - r.top()) / r.height() * (la1 - la0),
                lo0 + (pos.x() - r.left()) / r.width() * (lo1 - lo0))

    def wheelEvent(self, e):
        if self.area.width() < 10 or not self.area.contains(e.pos()):
            return
        la0, la1, lo0, lo1 = self.bounds(self.area)
        lat, lon = self.geo_at(e.pos())
        f = 0.8 ** (e.angleDelta().y() / 120.0)
        span = max(self.min_span(), min(180.0, (la1 - la0) * f))
        hspan = (lo1 - lo0) * span / max(1e-9, la1 - la0)
        fx = (e.pos().x() - self.area.left()) / self.area.width()
        fy = (e.pos().y() - self.area.top()) / self.area.height()
        self.set_view((lat + (fy - 0.5) * span, lon - (fx - 0.5) * hspan, span))
        e.accept()

    def mousePressEvent(self, e):
        self.press_at = e.pos()
        if e.button() == QtCore.Qt.LeftButton and self.area.contains(e.pos()):
            la0, la1, lo0, lo1 = self.bounds(self.area)
            self.drag = (e.pos(), ((la0 + la1) / 2, (lo0 + lo1) / 2, la1 - la0))
            self.setCursor(QtCore.Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self.drag is None:
            self.setCursor(QtCore.Qt.OpenHandCursor if self.area.contains(e.pos()) else QtCore.Qt.ArrowCursor)
            return
        p0, (lat_c, lon_c, span) = self.drag
        la0, la1, lo0, lo1 = self.bounds(self.area)
        hspan = (lo1 - lo0) * span / max(1e-9, la1 - la0)
        d = e.pos() - p0
        self.set_view((lat_c + d.y() / self.area.height() * span, lon_c - d.x() / self.area.width() * hspan, span))

    def mouseReleaseEvent(self, e):
        self.drag = None
        self.setCursor(QtCore.Qt.OpenHandCursor)
        if self.press_at is not None and (e.pos() - self.press_at).manhattanLength() < 5:
            self.select_at(e.pos())                       # v0.59.0: a click (not a drag) selects a station
        self.press_at = None

    def select_at(self, pos):
        best, call = 13.0, None
        for q, c in self.hits:
            d = math.hypot(q.x() - pos.x(), q.y() - pos.y())
            if d < best:
                best, call = d, c
        VIEW.selected = call
        for t in self.window().findChildren(Tile):
            t.update()
        self.update()

    def center_selected(self):
        st = self.values.get("_st")
        s = st.by.get(VIEW.selected) if st and VIEW.selected else None
        if s and s.get("lat") is not None:
            la0, la1, _lo0, _lo1 = self.bounds(self.area)
            self.set_view((s["lat"], s["lon"], min(la1 - la0, 0.3)))

    def mouseDoubleClickEvent(self, _e):
        self.set_view(None)

    def contextMenuEvent(self, e):
        m = W.QMenu(self)
        m.addAction(T("My station (~100 km)"), lambda: self.set_view(None))
        m.addAction(T("IARU region"), lambda: self.set_view(self.region_view()))
        m.addAction(T("All stations"), lambda: self.set_view(self.all_view()))
        m.addAction(T("World"), lambda: self.set_view((0.0, 0.0, 180.0)))
        if VIEW.selected:
            m.addAction(T("Centre on") + f" {VIEW.selected}", self.center_selected)
        m.addSeparator()
        aprs_menu(m, self)                                 # v0.59.0
        m.addSeparator()
        for key, (label, *_rest) in map_tiles.PROVIDERS.items():
            a = m.addAction(T(label), lambda k=key: self.set_provider(k))
            a.setCheckable(True)
            a.setChecked(key == self.provider)
            a.setEnabled(key == "offline" or map_tiles.network_allowed())
        m.exec_(e.globalPos())

    # --- drawing -----------------------------------------------------------------------------------------------
    def background(self, r, b):
        key = (round(r.width()), round(r.height()), tuple(round(x, 5) for x in b))
        if self.cache[0] == key:
            return self.cache[1]
        if MapTile._img is None:
            MapTile._img = QtGui.QImage(MAP_FILE)
        img = MapTile._img
        if img.isNull():
            return None
        la0, la1, lo0, lo1 = b
        W_, H_ = img.width(), img.height()
        src = QtCore.QRectF((lo0 + 180) / 360 * W_, (90 - la1) / 180 * H_, (lo1 - lo0) / 360 * W_,
                            (la1 - la0) / 180 * H_).toAlignedRect().intersected(img.rect())
        pm = QtGui.QPixmap.fromImage(img.copy(src).scaled(max(1, int(r.width())), max(1, int(r.height())),
                                                          QtCore.Qt.IgnoreAspectRatio,
                                                          QtCore.Qt.SmoothTransformation))
        self.cache = (key, pm)
        return pm

    def content(self, p, r):
        self.area = QtCore.QRectF(r)
        st = self.values.get("_st")
        pts = _located(st)
        me = st.my_ll if st else None
        b = self.bounds(r)
        la0, la1, lo0, lo1 = b
        pm = self.background(r, b)
        p.save()
        p.setClipRect(r)
        if pm is not None:
            p.drawPixmap(r.topLeft(), pm)

        def xy(lat, lon):
            return QtCore.QPointF(r.left() + (lon - lo0) / (lo1 - lo0) * r.width(),
                                  r.top() + (la1 - lat) / (la1 - la0) * r.height())
        self.credit = ""
        if self.provider != "offline" and map_tiles.network_allowed():
            if not self.tiles_hooked:
                map_tiles.TileStore.get().ready.connect(self.update)
                self.tiles_hooked = True
            _drawn, _want, self.credit = map_tiles.draw_tiles(p, r, b, xy, self.provider)
        now = time.time()
        sel = VIEW.selected
        pts = pts[:200]
        if VIEW.tracks:                                    # v0.59.0: tracks (position history)
            for s in pts[:80]:
                tr = s.get("track") or []
                if len(tr) < 2:
                    continue
                poly = QtGui.QPolygonF([xy(la, lo) for _t, la, lo in tr])
                c = QtGui.QColor(C["yellow"] if s["call"] == sel else age_color(s["last"], now))
                c.setAlpha(255 if s["call"] == sel else 150)
                p.setPen(QtGui.QPen(c, 3 if s["call"] == sel else 1.6))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawPolyline(poly)
                if s["call"] == sel:                       # the points only on the selected track (CPU)
                    for q in list(poly)[:-1]:
                        p.drawEllipse(q, 2, 2)
        if me:                                             # paths: direct or through the digipeaters heard
            for s in pts:
                is_sel = s["call"] == sel
                if not (VIEW.paths or is_sel) or (not is_sel and now - s["last"] > 1800):
                    continue
                digis = s.get("digis") or []
                chain, gap = [xy(s["lat"], s["lon"])], False
                for d in digis:
                    ll = st.position_of(d) if st else None
                    if ll is None:
                        gap = True
                    else:
                        chain.append(xy(*ll))
                chain.append(xy(*me))
                c = QtGui.QColor(60, 200, 255) if not digis else QtGui.QColor(255, 176, 32)
                c.setAlpha(240 if is_sel else 70 if not digis else 120)
                pen = QtGui.QPen(c, 2.4 if is_sel else 1)
                if gap:
                    pen.setStyle(QtCore.Qt.DashLine)
                p.setPen(pen)
                p.drawPolyline(QtGui.QPolygonF(chain))
        self.hits = []
        import ax25 as _ax
        for s in reversed(pts):
            q = xy(s["lat"], s["lon"])
            self.hits.append((q, s["call"]))
            col = age_color(s["last"], now)
            glyph, _name = _ax.symbol_info(s.get("symbol"))
            if s["call"] == sel:
                p.setPen(QtGui.QPen(QtGui.QColor(C["yellow"]), 2.5))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawEllipse(q, 13, 13)
            if glyph != "•":                               # v0.59.0: APRS symbol on a dark disc
                p.setPen(QtGui.QPen(col, 1.6))
                p.setBrush(QtGui.QColor(0, 0, 0, 190))
                p.drawEllipse(q, 9, 9)
                p.setFont(QtGui.QFont("Segoe UI Emoji", 9))
                p.setPen(QtGui.QColor("#ffffff"))
                p.drawText(QtCore.QRectF(q.x() - 9, q.y() - 9, 18, 18), QtCore.Qt.AlignCenter, glyph)
                dx = 11
            else:
                p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
                p.setBrush(col)
                p.drawEllipse(q, 4.5, 4.5)
                dx = 6
            p.setFont(font(11, True))
            path = QtGui.QPainterPath()                    # v0.48.0: dark halo, readable on any map
            path.addText(QtCore.QPointF(q.x() + dx, q.y() - 4), p.font(), s["call"])
            p.strokePath(path, QtGui.QPen(QtGui.QColor(0, 0, 0, 200), 3))
            p.fillPath(path, QtGui.QColor(C["yellow"]) if s["call"] == sel else col)
        if me:
            q = xy(*me)
            p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 1.5))
            p.setBrush(QtGui.QColor(C["red"]))
            p.drawEllipse(q, 6, 6)
        km = (la1 - la0) * 111.2
        band = QtCore.QRectF(r.left(), r.bottom() - 20, r.width(), 20)
        if self.credit:
            p.fillRect(band, QtGui.QColor(0, 0, 0, 140))
            self.text(p, band.adjusted(6, 0, -6, 0), self.credit, 10, "#c8d2dc",
                      QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.text(p, band.adjusted(6, 0, -6, 0),
                  (f"{km:,.1f} km N-S" if km < 10 else f"{km:,.0f} km N-S").replace(",", "."), 11,
                  "#ffffff" if self.credit else C["muted"], QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        s = st.by.get(sel) if st and sel else None
        if s is not None:                                  # v0.59.0: detail box of the selected station
            lines = station_lines(s, now)
            lh = 17
            w = min(r.width() - 16, 330)
            box = QtCore.QRectF(r.left() + 8, r.top() + 8, w, lh * len(lines) + 10)
            p.setPen(QtGui.QPen(QtGui.QColor(C["edge"]), 1))
            p.setBrush(QtGui.QColor(6, 10, 17, 225))
            p.drawRoundedRect(box, 6, 6)
            for i, (txt, colr) in enumerate(lines):
                self.text(p, QtCore.QRectF(box.left() + 8, box.top() + 5 + i * lh, w - 16, lh), txt,
                          12 if i else 13, colr, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, i == 0)
        p.restore()


class StationsTile(Tile):
    TITLE = "Stations heard"
    COLS = ((0.0, "CALL"), (0.15, "AGO"), (0.22, "KM"), (0.29, "AZ"), (0.36, "TYPE"), (0.54, "INFO"))

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.rows = []                                     # v0.59.0: (rect, call) of the drawn rows
        self.setToolTip(T("Click = select the station on the map · right click = filters"))

    def mousePressEvent(self, e):
        for rect, call in self.rows:
            if rect.contains(QtCore.QPointF(e.pos())):
                VIEW.selected = None if VIEW.selected == call else call
                for t in self.window().findChildren(Tile):
                    t.update()
                self.update()
                return

    def contextMenuEvent(self, e):
        m = W.QMenu(self)
        aprs_menu(m, self)
        m.exec_(e.globalPos())

    def content(self, p, r):
        st = self.values.get("_st")
        now = time.time()
        rows = [s for s in (st.recent(200) if st else []) if shown(s, now)][:40]
        self.rows = []
        lh = max(18, min(26, r.height() / 12))
        p.setFont(font(lh * .55, True))
        for x, name in self.COLS:
            self.text(p, QtCore.QRectF(r.left() + x * r.width(), r.top(), r.width() * .2, lh), T(name), lh * .5,
                      C["muted"], QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, True)
        for i, s in enumerate(rows[:int((r.height() - lh) // lh)]):
            y = r.top() + lh * (i + 1)
            row = QtCore.QRectF(r.left(), y, r.width(), lh)
            self.rows.append((row, s["call"]))
            if s["call"] == VIEW.selected:
                p.fillRect(row, QtGui.QColor(74, 44, 8))
            vals = (s["call"], ago(s["last"], now), f"{s['km']:.0f}" if s.get("km") is not None else "—",
                    f"{s['az']:.0f}°" if s.get("az") is not None else "—", T(s.get("kind", "")) + (" · " + s["radio"] if s.get("radio") else ""),
                   
                    s.get("comment") or s.get("text") or "")
            for (x, _), v in zip(self.COLS, vals):
                w = r.width() * (0.46 if x == 0.54 else 0.15 if x == 0.0 else 0.18 if x == 0.36 else 0.07)
                self.text(p, QtCore.QRectF(r.left() + x * r.width(), y, w, lh), v[:60], lh * .68,
                          age_color(s["last"], now).name() if x == 0.0 else C["text"],
                          QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, x == 0.0, x in (0.22, 0.29))


class TrafficTile(Tile):
    TITLE = "Last frames"

    def content(self, p, r):
        lines = self.values.get("_lines", [])
        lh = max(18, min(24, r.height() / 8))
        n = int(r.height() // lh)
        for i, (t, txt) in enumerate(lines[:n]):
            self.text(p, QtCore.QRectF(r.left(), r.top() + i * lh, r.width(), lh), f"{t}  {txt}"[:160], lh * .62,
                      C["text"] if i else C["yellow"], QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, mono=True)


class FieldsTile(Tile):
    """Values of the last telemetry: APRS T# (5 analogue bars + 8 bits) or the fields of a satellite text beacon."""
    TITLE = "Telemetry"

    def content(self, p, r):
        st = self.values.get("_st")
        src = None
        for s in (st.recent() if st else []):
            if s.get("tlm") or s.get("fields"):
                src = s
                break
        if src is None:
            self.text(p, r, T("No telemetry yet"), 14, C["muted"])
            return
        self.text(p, QtCore.QRectF(r.left(), r.top(), r.width(), 20), f"{src['call']} · {ago(src['last'])}", 14,
                  C["yellow"], QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, True)
        body = r.adjusted(0, 24, 0, 0)
        if src.get("tlm") is not None and "tlm" in src:
            vals = src["tlm"]
            w = body.width() / 6
            for i, v in enumerate(vals[:5]):
                bar = QtCore.QRectF(body.left() + i * w + w * .25, body.top(), w * .5, body.height() * .62)
                p.setPen(QtGui.QPen(QtGui.QColor(C["edge"]), 1))
                p.setBrush(QtGui.QColor("#05080c"))
                p.drawRoundedRect(bar, 3, 3)
                k = max(0.0, min(1.0, v / 255.0))
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor(C["title"]))
                p.drawRoundedRect(QtCore.QRectF(bar.left() + 2, bar.bottom() - 2 - (bar.height() - 4) * k,
                                                bar.width() - 4, (bar.height() - 4) * k), 2, 2)
                self.text(p, QtCore.QRectF(body.left() + i * w, bar.bottom() + 2, w, 18), f"A{i + 1} {v:g}", 12,
                          C["text"], mono=True)
            bits = src.get("bits", "")
            for j, b in enumerate(bits[:8]):
                Lamp.draw(p, QtCore.QRectF(body.left() + 5 * w + 4, body.top() + j * body.height() / 8,
                                           w - 4, body.height() / 8), f"B{j + 1}", b == "1", C["green"])
            return
        fl = src.get("fields", [])
        cols = 3 if len(fl) > 8 else 2
        rows = max(1, math.ceil(len(fl) / cols))
        h = min(26, body.height() / rows)
        cw = body.width() / cols
        for i, (k, v) in enumerate(fl[:cols * int(body.height() // max(1, h))]):
            x = body.left() + (i // rows) * cw
            y = body.top() + (i % rows) * h
            self.text(p, QtCore.QRectF(x, y, cw * .45, h), k, h * .5, C["muted"],
                      QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            self.text(p, QtCore.QRectF(x + cw * .45, y, cw * .5, h), v, h * .58, C["yellow"],
                      QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, True, True)


class PacketDashboard(W.QWidget):
    """Traffic | radar | map / stations | telemetry / last frames."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("packetDashboard")
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QtGui.QPalette.Window, QtGui.QColor(C["bg"]))
        self.setPalette(pal)
        g = W.QGridLayout(self)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(8)
        self.clock, self.radar, self.map = PacketClockTile(), RadarTile(), MapTile()
        self.stations, self.fields, self.traffic = StationsTile(), FieldsTile(), TrafficTile()
        g.addWidget(self.clock, 0, 0)
        g.addWidget(self.radar, 0, 1)
        g.addWidget(self.map, 0, 2, 1, 2)
        g.addWidget(self.stations, 1, 0, 1, 3)
        g.addWidget(self.fields, 1, 3)
        self.smeter = SMeterTile()                         # v0.51.0
        g.addWidget(self.traffic, 2, 0, 1, 3)
        g.addWidget(self.smeter, 2, 3)
        for c in range(4):
            g.setColumnStretch(c, 1)
        g.setRowStretch(0, 4)
        g.setRowStretch(1, 4)
        g.setRowStretch(2, 3)
        self.tiles = (self.clock, self.radar, self.map, self.stations, self.fields, self.traffic, self.smeter)

    def set_values(self, values):
        for t in self.tiles:
            t.set_values(values)


# --- AO-40 format beacons: QO-100 PSK beacon, FUNcube (v0.42.0) ---------------------------------------------------
class BeaconCountTile(Tile):
    TITLE = "Blocks"

    def content(self, p, r):
        rows = ((T("Uncoded blocks"), str(self.v("_UNC", 0))), (T("CRC OK"), str(self.v("_CRC", 0))),
                (T("FEC blocks"), str(self.v("_FEC", 0))), (T("RS corrections"), str(self.v("_RS", 0))),
                (T("Symbol rate"), self.v("_BAUD", "—")), (T("Carrier offset"), self.v("_OFF", "—")),
                (T("Last block"), self.v("_AGE", "—")))
        h = r.height() / len(rows)
        px = max(10, min(22, h * .52))
        for i, (k, val) in enumerate(rows):
            y = r.top() + i * h
            self.text(p, QtCore.QRectF(r.left(), y, r.width() * .6, h), k, px * .8, C["muted"],
                      QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
            self.text(p, QtCore.QRectF(r.left() + r.width() * .45, y, r.width() * .55, h), str(val), px,
                      C["yellow"], QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, True, True)


class BeaconTextTile(Tile):
    """The last text block, 8 lines x 64 characters (QO-100 / AO-40), or the hex dump of a binary payload."""
    TITLE = "Beacon text"

    def content(self, p, r):
        lines = self.values.get("_TEXT") or []
        title = self.values.get("_TEXT_TITLE", "")
        if not lines:
            self.text(p, r, T("No block yet"), 14, C["muted"])
            return
        if title:
            self.text(p, QtCore.QRectF(r.left(), r.top(), r.width(), 20), title, 13, C["yellow"],
                      QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, True)
            r = r.adjusted(0, 24, 0, 0)
        n = max(1, len(lines))
        lh = r.height() / max(8, n)
        px = min(lh * .78, r.width() / 66 / .55)           # 64 characters must fit
        for i, ln in enumerate(lines):
            self.text(p, QtCore.QRectF(r.left(), r.top() + i * lh, r.width(), lh), ln, px, C["green"],
                      QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, mono=True)


class BeaconDashboard(W.QWidget):
    """Counters | last text block / last blocks."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QtGui.QPalette.Window, QtGui.QColor(C["bg"]))
        self.setPalette(pal)
        g = W.QGridLayout(self)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(8)
        self.count, self.textt, self.traffic = BeaconCountTile(), BeaconTextTile(), TrafficTile()
        self.traffic.title = T("Last blocks").upper()
        self.smeter = SMeterTile()                         # v0.51.0
        g.addWidget(self.count, 0, 0)
        g.addWidget(self.textt, 0, 1, 1, 2)
        g.addWidget(self.smeter, 0, 3)
        g.addWidget(self.traffic, 1, 0, 1, 4)
        for c in range(4):
            g.setColumnStretch(c, 1)
        g.setRowStretch(0, 5)
        g.setRowStretch(1, 3)
        self.tiles = (self.count, self.textt, self.traffic, self.smeter)

    def set_values(self, values):
        for t in self.tiles:
            t.set_values(values)
