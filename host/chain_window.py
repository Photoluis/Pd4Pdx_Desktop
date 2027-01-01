"""STATION window (v0.79.0): animated block diagram of the station, from the SDR to the antenna, with named profiles, the data of
every block, the relay outputs, the sequence, the checks and the sensors. The data and the sums are in station_chain.py, the
relays in station_ctl.py. Editing a diagram moves nothing: only USE THIS PROFILE changes the converters and the relay setup."""
import copy
import math
import os
import threading
import time
from functools import partial

import converters
import freq_display
import ptt_relay
import station_chain as ch
import station_ctl as sc
from i18n import T
from qt import QtCore, QtGui, QtWidgets as W
from station_window import error_text, AMBER, BG, CYAN, GREEN, LINE, MUTED, PANEL, RED, TEXT, YELLOW, Rows, Sequence

RF, PF, CO = QtCore.QRectF, QtCore.QPointF, QtGui.QColor
MID = QtCore.Qt.AlignCenter
LEFT = QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter
RIGHT = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter
BW, GRID, FPS = 212, 10, 12
GROUPS = (("SDR · CONVERTERS", ("sdr", "transverter", "upconverter", "lnb")), ("AMPLIFIERS", ("amp",)),
          ("RELAYS · SWITCHES", ("relay", "transfer", "selector", "duplexer", "splitter")),
          ("LINES · FILTERS · ATTENUATORS", ("line", "pad", "filter", "bias", "isolator")), ("POWER · SENSORS", ("coupler", "sensor")),
          ("WATTMETERS · SWR", ("meter", "bird")), ("INSTRUMENTS · PROBES · GENERATORS", ("analyzer", "generator", "vna", "probe", "bench")),
          ("ANTENNAS · LOADS", ("antenna", "load")), ("SUPPLY · COOLING · CUSTOM", ("supply", "fan", "custom")))


def block_h(b):
    sides = [v[0] for v in ch.ports(b).values()]
    return max(196 if b["type"] in ("meter", "bird", "analyzer") else 118, 62 + 36 * max(sides.count("l"), sides.count("r")))


def port_at(b, port):
    """Centre of a connector in the coordinates of the diagram, and the direction of its cable."""
    side = ch.ports(b)[port][0]
    same = [k for k, v in ch.ports(b).items() if v[0] == side]
    i, k, h = same.index(port), len(same), block_h(b)
    if side == "b":
        return PF(b["x"] + BW * (i + 1) / (k + 1), b["y"] + h), (0, 1)
    y = b["y"] + 58 + (h - 58) * (i + .5) / k - 4
    return (PF(b["x"], y), (-1, 0)) if side == "l" else (PF(b["x"] + BW, y), (1, 0))


def num(v, d=1):
    return f"{v:.{d}f}".rstrip("0").rstrip(".") if d else f"{v:.0f}"


class Canvas(W.QWidget):
    """The diagram. Still parts are drawn once in a picture; only the dots on the cables move (12 times a second)."""
    picked = QtCore.pyqtSignal()
    changed = QtCore.pyqtSignal()

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMinimumSize(520, 250)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setMouseTracking(True)
        self.sel = None                                  # ("block", id) | ("cable", index)
        self.drag = self.wire = None
        self.picture, self.key, self.paths, self.frozen = None, None, [], None
        self.frames = 0
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.step)

    # --- view
    def view(self):
        """(scale, dx, dy): the whole diagram in the window."""
        if self.frozen:
            return self.frozen
        bl = self.win.profile()["blocks"] if self.win.profile() else []
        if not bl:
            return 1.0, 0.0, 0.0
        x0, y0 = min(b["x"] for b in bl), min(b["y"] for b in bl)
        x1, y1 = max(b["x"] + BW for b in bl), max(b["y"] + block_h(b) for b in bl)
        k = min(1.35, (self.width() - 50) / (x1 - x0), (self.height() - 70) / (y1 - y0))
        return k, (self.width() - (x1 - x0) * k) / 2 - x0 * k, 20 + (self.height() - 20 - (y1 - y0) * k) / 2 - y0 * k

    def to_diagram(self, pos):
        k, dx, dy = self.view()
        return PF((pos.x() - dx) / k, (pos.y() - dy) / k)

    def find(self, pos):
        """What is under the mouse: ("port", id, port) | ("block", id) | ("cable", index) | None."""
        p, q = self.win.profile(), self.to_diagram(pos)
        if p is None:
            return None
        for b in reversed(p["blocks"]):
            for name in ch.ports(b):
                c = port_at(b, name)[0]
                if (c.x() - q.x()) ** 2 + (c.y() - q.y()) ** 2 < 17 ** 2:
                    return "port", b["id"], name
        for b in reversed(p["blocks"]):
            if RF(b["x"], b["y"], BW, block_h(b)).contains(q):
                return "block", b["id"]
        box = RF(q.x() - 7, q.y() - 7, 14, 14)
        for i, path in enumerate(self.cable_paths()):
            st = QtGui.QPainterPathStroker()
            st.setWidth(10)
            if st.createStroke(path).intersects(box):
                return "cable", i
        return None

    def cable_paths(self):
        at = {b["id"]: b for b in self.win.profile()["blocks"]}
        out = []
        for c in self.win.profile()["cables"]:
            (a, da), (b, db) = (port_at(at[q[0]], q[1]) for q in (c["a"], c["b"]))
            out.append(self.curve(a, da, b, db))
        return out

    @staticmethod
    def curve(a, da, b, db):
        d = ((a.x() - b.x()) ** 2 + (a.y() - b.y()) ** 2) ** .5
        k = max(24.0, min(150.0, d * .45))
        path = QtGui.QPainterPath(a)
        path.cubicTo(PF(a.x() + da[0] * k, a.y() + da[1] * k), PF(b.x() + db[0] * k, b.y() + db[1] * k), b)
        return path

    # --- mouse and keys
    def mousePressEvent(self, e):
        if e.button() != QtCore.Qt.LeftButton or self.win.profile() is None:
            return
        self.setFocus()
        hit, q = self.find(e.pos()), self.to_diagram(e.pos())
        if hit and hit[0] == "port":
            self.frozen = self.view()
            self.wire = (hit[1:], q)
        elif hit and hit[0] == "block":
            b = self.win.block(hit[1])
            self.frozen = self.view()
            self.drag = (b, q.x() - b["x"], q.y() - b["y"], (b["x"], b["y"]))
            self.win.remember()
        self.sel = ("block", hit[1]) if hit and hit[0] == "port" else hit
        self.picked.emit()
        self.update()

    def mouseMoveEvent(self, e):
        q = self.to_diagram(e.pos())
        if self.drag:
            b, dx, dy, _old = self.drag
            b["x"] = float(max(0, round((q.x() - dx) / GRID) * GRID))
            b["y"] = float(max(0, round((q.y() - dy) / GRID) * GRID))
            self.key = None
        elif self.wire:
            self.wire = (self.wire[0], q)
        else:
            hit = self.find(e.pos())
            self.setCursor(QtCore.Qt.CrossCursor if hit and hit[0] == "port" else QtCore.Qt.PointingHandCursor if hit else QtCore.Qt.ArrowCursor)
            return
        self.update()

    def mouseReleaseEvent(self, e):
        self.frozen, drag, wire = None, self.drag, self.wire
        self.drag = self.wire = None
        if drag:
            if (drag[0]["x"], drag[0]["y"]) != drag[3]:
                self.changed.emit()
            else:
                self.win.forget()
        elif wire:
            k, dx, dy = self.view()
            hit = self.find(e.pos())
            if hit and hit[0] == "port" and hit[1:] != wire[0]:
                self.win.remember()
                if ch.connect(self.win.profile(), wire[0], hit[1:]):
                    self.changed.emit()
                else:
                    self.win.forget()
        self.key = None
        self.update()

    def keyPressEvent(self, e):
        if e.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace) and self.sel:
            self.win.remove()
        elif e.key() in (QtCore.Qt.Key_F, QtCore.Qt.Key_V) and self.sel and self.sel[0] == "block" and not e.modifiers():
            self.win.flip("flip" if e.key() == QtCore.Qt.Key_F else "turn")
        elif e.matches(QtGui.QKeySequence.Undo):
            self.win.undo()
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        """v0.80.0: right click on a block or a cable."""
        hit = self.find(e.pos()) if self.win.profile() else None
        if hit is None:
            return
        self.sel = ("block", hit[1]) if hit[0] == "port" else hit
        self.picked.emit()
        self.update()
        self.menu = W.QMenu(self)
        keys = [(T("REMOVE"), self.win.remove)]
        if self.sel[0] == "block":
            keys = [("⇄  " + T("FLIP LEFT / RIGHT") + "   F", partial(self.win.flip, "flip")), ("⇅  " + T("FLIP TOP / BOTTOM") + "   V", partial(self.win.flip, "turn")),
                    (T("DUPLICATE"), self.win.duplicate), *keys]
        for text, fn in keys:
            self.menu.addAction(text).triggered.connect(partial(self.win.call, fn))
        self.menu.popup(e.globalPos())

    # --- animation
    def step(self):
        if self.isVisible() and not self.window().isMinimized() and self.win.live["flow"] and not self.drag:
            self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start(1000 // FPS)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def paintEvent(self, _e):
        key = (self.size(), self.devicePixelRatioF(), self.sel, self.win.live["sign"], self.view())
        if self.picture is None or key != self.key:
            self.key = key
            self.picture = QtGui.QPixmap(self.size() * self.devicePixelRatioF())
            self.picture.setDevicePixelRatio(self.devicePixelRatioF())
            self.picture.fill(CO(BG))
            p = QtGui.QPainter(self.picture)
            p.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.TextAntialiasing)
            self.draw(p)
            p.end()
            self.frames += 1
        p = QtGui.QPainter(self)
        p.drawPixmap(0, 0, self.picture)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        k, dx, dy = self.view()
        p.translate(dx, dy)
        p.scale(k, k)
        t = (time.monotonic() * .45) % 1.0
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(CO("#ffffff"))
        for i, _color, forward in self.win.live["flow"]:
            if i < len(self.paths):
                path, n = self.paths[i]
                for j in range(n):
                    u = ((j + t) / n) % 1.0
                    p.drawEllipse(path.pointAtPercent(u if forward else 1 - u), 3.0, 3.0)
        if self.wire:
            at, q = self.wire
            a, d = port_at(self.win.block(at[0]), at[1])
            p.setBrush(QtCore.Qt.NoBrush)
            p.setPen(QtGui.QPen(CO(YELLOW), 4, QtCore.Qt.DashLine))
            p.drawPath(self.curve(a, d, q, (-d[0], -d[1])))

    def text(self, p, r, s, color, px, bold=False, al=LEFT):
        f = QtGui.QFont("Segoe UI")
        f.setStyleHint(QtGui.QFont.SansSerif)
        f.setBold(bold)
        f.setPixelSize(px)
        while px > 11 and QtGui.QFontMetricsF(f).horizontalAdvance(s) > r.width():
            px -= 1
            f.setPixelSize(px)
        p.setFont(f)
        p.setPen(CO(color))
        p.drawText(r, al, QtGui.QFontMetricsF(f).elidedText(s, QtCore.Qt.ElideRight, r.width()))

    def draw(self, p):
        prof, live = self.win.profile(), self.win.live
        p.setPen(QtGui.QPen(CO("#101824"), 1))
        for x in range(20, self.width(), 40):
            p.drawLine(x, 0, x, self.height())
        for y in range(20, self.height(), 40):
            p.drawLine(0, y, self.width(), y)
        self.text(p, RF(12, 4, self.width() - 190, 26), T("Drag from connector to connector for a cable · drag a block to move it · click for its data") + " · " + T("right click: flip"), MUTED, 14)
        tag, col = (T("ON THE AIR"), RED) if live["tx"] else (T("RECEPTION"), GREEN)
        r = RF(self.width() - 166, 6, 156, 28)
        p.setPen(QtGui.QPen(CO(col), 1.6))
        p.setBrush(CO(col).darker(520))
        p.drawRoundedRect(r, 7, 7)
        self.text(p, r.adjusted(4, 0, -4, 0), tag if not live["forced"] else T("VIEW") + (" TX" if live["tx"] else " RX"), col, 15, True, MID)
        if prof is None or not prof["blocks"]:
            self.text(p, RF(self.rect()), T("Empty diagram: NEW PROFILE for an example, or + ADD A BLOCK"), MUTED, 18, True, MID)
            self.paths = []
            return
        k, dx, dy = self.view()
        p.save()
        p.translate(dx, dy)
        p.scale(k, k)
        flow = {i: c for i, c, _f in live["flow"]}
        self.paths = [(path, max(2, int(path.length() / 34))) for path in self.cable_paths()]
        p.setBrush(QtCore.Qt.NoBrush)
        for i, (path, _n) in enumerate(self.paths):
            c = flow.get(i)
            if c:
                for w, al in ((17, 24), (11, 48)):
                    g = CO(c)
                    g.setAlpha(al)
                    p.setPen(QtGui.QPen(g, w))
                    p.drawPath(path)
            p.setPen(QtGui.QPen(CO(YELLOW if self.sel == ("cable", i) else c or "#465268"), 5))
            p.drawPath(path)
        at = {b["id"]: b for b in prof["blocks"]}
        for b in prof["blocks"]:                             # a probe and the block it measures on: no cable, a dotted line
            n = at.get(b["p"].get("near")) if b["type"] in ("probe", "bench") else None
            if n is not None and n is not b:
                p.setPen(QtGui.QPen(CO(CYAN), 2.5, QtCore.Qt.DotLine))
                p.drawLine(PF(b["x"] + BW / 2, b["y"] + block_h(b) / 2), PF(n["x"] + BW / 2, n["y"] + block_h(n) / 2))
        for b in prof["blocks"]:
            self.draw_block(p, b)
        p.restore()

    def draw_block(self, p, b):
        live, h = self.win.live, block_h(b)
        r = RF(b["x"], b["y"], BW, h)
        col = live["color"].get(b["id"])
        bad = b["id"] in live["bad"]
        if col:
            for i in range(5, 0, -1):
                g = CO(col)
                g.setAlpha(13)
                p.setPen(QtGui.QPen(g, i * 4))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawRoundedRect(r, 12, 12)
        g = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, CO(PANEL).lighter(150))
        g.setColorAt(1, CO(PANEL))
        mine = self.sel == ("block", b["id"])
        p.setPen(QtGui.QPen(CO(YELLOW if mine else AMBER if bad else col or "#4a566a"), 3 if mine or bad else 2))
        p.setBrush(g)
        p.drawRoundedRect(r, 12, 12)
        self.text(p, RF(r.x() + 12, r.y() + 6, BW - (44 if bad else 24), 26), b["name"], col or TEXT, 18, True)
        if bad:
            self.text(p, RF(r.right() - 34, r.y() + 6, 26, 26), "⚠", AMBER, 20, True, MID)
        about = self.win.about(b)
        if b["type"] == "transfer":
            about += "  ·  " + ("A–D · B–C" if live["relay"].get(b["id"]) == "tx" else "A–C · B–D")
        self.text(p, RF(r.x() + 12, r.y() + 31, BW - 24, 20), about, MUTED, 13)
        lines = live["lines"].get(b["id"], [])
        y = r.bottom() - 8 - 20 * len(lines)
        names = any(v[0] == "b" for v in ch.ports(b).values())
        if names:
            y -= 16
        side = 40 if any(t for _s, t in ch.ports(b).values()) else 20
        for s, c in lines:
            self.text(p, RF(r.x() + side, y, BW - 2 * side, 20), s, c, 15, True, MID)
            y += 20
        if b["type"] == "relay":
            self.draw_relay(p, b, r, col)
        if b["type"] == "transfer":
            self.draw_transfer(p, b, r)
        if b["type"] in ("meter", "bird"):
            self.draw_dial(p, b, r)
        if b["type"] == "analyzer":
            self.draw_screen(p, b, r)
        if b["type"] == "antenna":
            self.draw_antenna(p, r, col, b["flip"])
        if b["type"] == "amp":
            self.draw_arrow(p, b, r, col)
        for name, (s, label) in ch.ports(b).items():
            c, _d = port_at(b, name)
            hot = live["ports"].get((b["id"], name))
            p.setPen(QtGui.QPen(CO("#c9a24a"), 3))
            p.setBrush(CO("#2b2410"))
            p.drawEllipse(c, 10.5, 10.5)
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(CO(hot or "#5b6678"))
            p.drawEllipse(c, 4.5, 4.5)
            if label:
                box = RF(c.x() + 15, c.y() - 11, 46, 22) if s == "l" else RF(c.x() - 61, c.y() - 11, 46, 22) if s == "r" else RF(c.x() - 30, c.y() - 31, 60, 20)
                self.text(p, box, label, TEXT, 13, True, LEFT if s == "l" else RIGHT if s == "r" else MID)

    def draw_relay(self, p, b, r, col):
        com = PF(r.x() + 62 if b["flip"] else r.right() - 62, port_at(b, "com")[0].y())
        to = self.win.live["relay"].get(b["id"], "rx")
        q = port_at(b, to)[0]
        p.setPen(QtGui.QPen(CO(col or MUTED), 6, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
        p.drawLine(com, PF(r.right() - 52 if b["flip"] else r.x() + 52, q.y()))
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(CO(TEXT))
        p.drawEllipse(com, 5, 5)

    def draw_transfer(self, p, b, r):
        """v0.81.0: the two contacts of a relay with four connectors: A-C and B-D in reception, A-D and B-C in transmission."""
        pairs = ch.CROSS[self.win.live["relay"].get(b["id"]) == "tx"]
        for q in ("b", "a"):
            ends = []
            for x in (q, pairs[q]):
                c, d = port_at(b, x)
                ends.append(PF(c.x() - d[0] * 50, c.y()))
            hot = self.win.live["ports"].get((b["id"], q)) or self.win.live["ports"].get((b["id"], pairs[q]))
            if self.win.live["relay"].get(b["id"]) == "tx" and q == "a":     # the two bars do not touch each other
                p.setPen(QtGui.QPen(CO(PANEL), 12))
                p.drawLine(ends[0] + (ends[1] - ends[0]) * .3, ends[0] + (ends[1] - ends[0]) * .7)
            p.setPen(QtGui.QPen(CO(hot or MUTED), 6, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
            p.drawLine(*ends)
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(CO(TEXT))
            for e in ends:
                p.drawEllipse(e, 4, 4)

    def draw_dial(self, p, b, r):
        """v0.81.0: the needle of a wattmeter, on the scale in use."""
        watt, full, _s = self.win.live["dial"].get(b["id"]) or (0.0, 0.0, None)
        box = RF(r.x() + 46, r.y() + 56, BW - 92, 84)
        p.setPen(QtGui.QPen(CO("#3d4b60"), 1.5))
        p.setBrush(CO("#0a1018"))
        p.drawRoundedRect(box, 6, 6)
        c, rad = PF(box.center().x(), box.bottom() - 8), 56.0
        arc = RF(c.x() - rad, c.y() - rad, 2 * rad, 2 * rad)
        p.setBrush(QtCore.Qt.NoBrush)
        p.setPen(QtGui.QPen(CO("#8b98ad"), 2))
        p.drawArc(arc, 40 * 16, 100 * 16)
        p.setPen(QtGui.QPen(CO(RED), 3))
        p.drawArc(arc, 40 * 16, 18 * 16)
        part = min(1.05, max(0.0, watt / full)) ** .5 if full else 0.0      # a power scale is closer at the end
        for i in range(6):
            self.ray(p, c, rad - 7, rad, (i / 5) ** .5, "#8b98ad", 1.5)
        self.ray(p, c, 6, rad - 4, part, YELLOW if watt else MUTED, 2.5)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(CO(TEXT))
        p.drawEllipse(c, 4, 4)
        if full:
            self.text(p, RF(box.x() + 4, box.bottom() - 20, 46, 16), f"{full:g} W", MUTED, 12)

    @staticmethod
    def ray(p, c, a, z, part, color, w):
        ang = math.radians(140 - 100 * part)
        p.setPen(QtGui.QPen(CO(color), w, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
        p.drawLine(PF(c.x() + a * math.cos(ang), c.y() - a * math.sin(ang)), PF(c.x() + z * math.cos(ang), c.y() - z * math.sin(ang)))

    def draw_screen(self, p, b, r):
        """v0.81.0: the little screen of an instrument; the height of the line is the level between its floor and its top."""
        box = RF(r.x() + 40, r.y() + 56, BW - 80, 84)
        p.setPen(QtGui.QPen(CO("#3d4b60"), 1.5))
        p.setBrush(CO("#04110a"))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QtGui.QPen(CO("#12331f"), 1))
        for i in range(1, 6):
            p.drawLine(PF(box.x() + box.width() * i / 6, box.y() + 3), PF(box.x() + box.width() * i / 6, box.bottom() - 3))
        for i in range(1, 4):
            p.drawLine(PF(box.x() + 3, box.y() + box.height() * i / 4), PF(box.right() - 3, box.y() + box.height() * i / 4))
        level, what = self.win.live["level"].get(b["id"]), b["p"]["what"]
        if what in ("power meter", "frequency counter", "noise figure meter"):
            return
        low = b["p"]["floor"]
        top = max(low + 10, min(30.0, b["p"]["max_in"]))
        h = min(1.0, max(0.0, (level[0] - low) / (top - low))) if level else 0.0
        path = QtGui.QPainterPath()
        for i in range(61):
            x = box.x() + 4 + (box.width() - 8) * i / 60
            if what == "oscilloscope":
                y = box.center().y() - 34 * h * math.sin(i * .42)
            else:
                y = box.bottom() - 9 - (i * 7 % 5) * .8 - 64 * h * math.exp(-((i - 30) / 2.2) ** 2)
            path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
        p.setBrush(QtCore.Qt.NoBrush)
        p.setPen(QtGui.QPen(CO(GREEN), 1.8))
        p.drawPath(path)

    @staticmethod
    def draw_arrow(p, b, r, col):
        """Where the signal goes when it amplifies: a preamplifier works from the antenna to the SDR."""
        left = (b["p"]["active"] == "rx") != b["flip"]
        x, y, d = r.center().x(), port_at(b, "in")[0].y(), -1 if left else 1
        p.setPen(QtGui.QPen(CO(col or "#5b6678"), 2, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawPolygon(QtGui.QPolygonF([PF(x - 10 * d, y - 9), PF(x - 10 * d, y + 9), PF(x + 10 * d, y)]))
        p.drawLine(PF(x - 38, y), PF(x - 11, y))
        p.drawLine(PF(x + 11, y), PF(x + 38, y))

    @staticmethod
    def draw_antenna(p, r, col, flip=False):
        x, y = r.x() + 34 if flip else r.right() - 34, r.y() + 62
        p.setPen(QtGui.QPen(CO(col or "#5b6678"), 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
        p.drawLine(PF(x, y - 4), PF(x, r.bottom() - 12))
        for i, w in enumerate((20, 16, 12)):
            p.drawLine(PF(x - w, y + i * 10), PF(x + w, y + i * 10))


class Wheel(QtCore.QObject):
    """A wheel over the form scrolls it: it must not change a number by chance."""
    def eventFilter(self, o, e):
        if e.type() == QtCore.QEvent.Wheel and not o.hasFocus():
            e.ignore()
            return True
        return False


class ChainWindow(W.QWidget):
    def __init__(self, main):
        super().__init__(main, QtCore.Qt.Window)
        self.main = main
        self.path = sc.file_path(main.store)
        self.d = sc.load(self.path)
        self.stamp = self.mtime()
        self.filling, self.message, self.past, self.current, self.busy = False, "", [], -1, False
        self.live = {"tx": False, "forced": False, "flow": [], "sign": None, "color": {}, "bad": set(), "lines": {}, "ports": {}, "relay": {}, "warn": [], "dial": {}, "level": {}}
        self.setWindowTitle("Pd4Pdx Desktop · " + T("STATION"))
        self.wheel = Wheel(self)
        v = W.QVBoxLayout(self)
        top = W.QHBoxLayout()
        title = W.QLabel(T("STATION"))
        title.setStyleSheet(f"color:{YELLOW}; font-size:20px; font-weight:bold")
        top.addWidget(title)
        self.combo = W.QComboBox()
        self.combo.setMinimumWidth(240)
        self.combo.activated.connect(self.choose)
        top.addWidget(self.combo, 1)
        self.use_key = W.QPushButton()
        self.use_key.clicked.connect(partial(self.call, self.use))
        top.addWidget(self.use_key)
        self.new_key = W.QPushButton(T("NEW PROFILE"))
        menu = W.QMenu(self.new_key)
        menu.addAction(T("EMPTY")).triggered.connect(partial(self.call, self.new, "EMPTY"))
        simple, full = menu.addMenu(T("SIMPLE EXAMPLES")), menu.addMenu(T("COMPLETE STATIONS"))
        for k in ch.STARTS:
            if k != "EMPTY":
                (simple if k in ch.SIMPLE else full).addAction(T(k)).triggered.connect(partial(self.call, self.new, k))
        self.mine_menu = menu.addMenu(T("COPY OF ONE OF MY PROFILES"))
        menu.aboutToShow.connect(self.fill_mine)
        self.new_key.setMenu(menu)
        top.addWidget(self.new_key)
        self.keys = []
        for text, fn in ((T("SAVE AS"), self.save_as), (T("RENAME"), self.rename), (T("DELETE"), self.delete), (T("EXPORT") + "…", self.export),
                         (T("IMPORT") + "…", self.import_file)):
            b = W.QPushButton(text)
            b.clicked.connect(partial(self.call, fn))
            top.addWidget(b)
            self.keys.append(b)
        top.addSpacing(44)                                    # (the monitor key of the window is here)
        v.addLayout(top)
        disp = W.QHBoxLayout()
        self.disp = []
        for side, c in (("TX", freq_display.TX_RED), ("RX", freq_display.RX_GREEN)):
            d = freq_display.FreqDisplay(side, c)
            d.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            disp.addWidget(d)
            self.disp.append(d)
        disp.addStretch(1)
        self.view_keys = {}
        group = W.QButtonGroup(self)
        for k, text in (("auto", T("AUTO")), ("rx", T("VIEW") + " RX"), ("tx", T("VIEW") + " TX")):
            b = W.QPushButton(text)
            b.setCheckable(True)
            b.setChecked(k == "auto")
            b.clicked.connect(partial(self.call, self.refresh))
            group.addButton(b)
            disp.addWidget(b)
            self.view_keys[k] = b
        self.add_key = W.QPushButton("+ " + T("ADD A BLOCK"))
        self.add_menu = W.QMenu(self.add_key)
        self.add_menu.aboutToShow.connect(self.fill_add)
        self.add_key.setMenu(self.add_menu)
        disp.addWidget(self.add_key)
        v.addLayout(disp)
        self.split = W.QSplitter(QtCore.Qt.Vertical)
        self.canvas = Canvas(self)
        self.canvas.picked.connect(self.fill_form)
        self.canvas.changed.connect(self.edited)
        self.split.addWidget(self.canvas)
        low = W.QWidget()
        row = W.QHBoxLayout(low)
        row.setContentsMargins(0, 4, 0, 0)
        self.form_area = W.QScrollArea()
        self.form_area.setWidgetResizable(True)
        self.form_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        row.addWidget(self.form_area, 5)
        mid = W.QVBoxLayout()
        head = W.QHBoxLayout()
        self.setup_title = W.QLabel()
        self.setup_title.setStyleSheet(f"color:{YELLOW}; font-weight:bold")
        self.setup_title.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        head.addWidget(self.setup_title, 1)
        ctl = W.QPushButton("STATION CONTROL…")
        ctl.clicked.connect(partial(self.call, main.open_station))
        head.addWidget(ctl)
        mid.addLayout(head)
        self.rows = Rows(self)
        self.rows.switched.connect(self.switch)
        area = W.QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(self.rows)
        mid.addWidget(area, 1)
        row.addLayout(mid, 5)
        right = W.QVBoxLayout()
        self.seq = Sequence(self)
        right.addWidget(self.seq, 1)
        self.news = W.QTextBrowser()
        self.news.setOpenLinks(False)
        self.news.anchorClicked.connect(self.news_clicked)
        right.addWidget(self.news, 1)
        row.addLayout(right, 6)
        self.split.addWidget(low)
        self.split.setStretchFactor(0, 5)
        self.split.setStretchFactor(1, 4)
        self.split.setChildrenCollapsible(False)
        v.addWidget(self.split, 1)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(150)
        self.ticks = 0
        self.fill()
        self.resize(1560, 940)
        self.split.setSizes([500, 360])

    @staticmethod
    def call(fn, *a):
        fn(*[x for x in a if not isinstance(x, bool)])

    # --- data
    def profile(self):
        return self.d["profiles"].get(self.d["profile_shown"])

    def block(self, bid):
        return next((b for b in self.profile()["blocks"] if b["id"] == bid), None) if self.profile() else None

    def in_use(self):
        return bool(self.profile()) and self.d["profile_in_use"] == self.d["profile_shown"]

    # (these six are what Rows and Sequence of STATION CONTROL ask)
    def setup(self):
        p = self.profile()
        return self.d["setups"].get(p["setup"]) if p else None

    def outs(self):
        s = self.setup()
        return s["outputs"] if s else []

    def controller(self):
        c = ptt_relay.station
        p = self.profile()
        return c if c is not None and p and self.d["enabled"] and self.d["active"] == p["setup"] and len(c.outs) == len(self.outs()) else None

    def state(self, i):
        c = self.controller()
        if c is None:
            return None, next((t for k, t in sc.problems(self.setup()) if k == i), "")
        return c.on[i], c.errors[i]

    def wire(self, o):
        if o["kind"] == "serial":
            return f"{o['port'] or '—'} · {o['line']}" + (" · " + T("bistable") if o["latch"] else "")
        if o["kind"] == "text":
            return f"{o['port'] or '—'} · {o['on_cmd'].split(chr(92) + 'n')[0]}"
        b = self.d["boards"].get(o["board"])
        return f"{b['name'] if b else '—'} · {T('relay')} {o['ch']}" + (" · " + T("bistable") if o["latch"] else "")

    def on_air(self):
        c = ptt_relay.station
        return bool(self.main.tx_on_air()) or (c is not None and c.keyed)

    def mtime(self):
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return 0

    def save(self):
        """Only what belongs to this window: STATION CONTROL writes the same file."""
        disk, mine = sc.load(self.path), self.profile()
        for k in ("profiles", "models", "profile_in_use", "profile_shown"):
            disk[k] = self.d[k]
        self.d = sc.clean(disk)
        if mine is not None and self.profile() is not None:
            self.d["profiles"][self.d["profile_shown"]] = mine    # the form and the mouse write into these blocks
        try:
            sc.save(self.path, self.d)
        except OSError as e:
            self.message = str(e)
        self.stamp = self.mtime()

    def remember(self):
        self.past = self.past[-29:] + [(self.d["profile_shown"], copy.deepcopy(self.profile()))]

    def forget(self):
        if self.past:
            self.past.pop()

    def undo(self):
        if self.past:
            name, old = self.past.pop()
            if name in self.d["profiles"]:
                self.d["profiles"][name] = old
                self.d["profile_shown"] = name
                self.canvas.sel = None
                self.edited()
                self.fill()

    def edited(self):
        """After any change of the diagram."""
        self.save()
        if self.in_use():
            self.main.chain_apply(self.d)                     # limit of the level, sensors (never the relays or the LO)
        self.refresh()

    # --- filling
    def fill(self):
        self.filling = True
        self.combo.clear()
        for name in self.d["profiles"]:
            self.combo.addItem(("● " if name == self.d["profile_in_use"] else "") + name, name)
        self.combo.setCurrentIndex(self.combo.findData(self.d["profile_shown"]))
        self.filling = False
        self.rows.fit()
        self.fill_form()
        self.refresh()

    def fill_mine(self):
        self.mine_menu.clear()
        for name, p in self.d["profiles"].items():
            self.mine_menu.addAction(name).triggered.connect(partial(self.call, lambda n, p: self.make(n, copy.deepcopy(p)), name, p))
        self.mine_menu.setEnabled(bool(self.d["profiles"]))

    def flip(self, key):
        b = self.block(self.canvas.sel[1]) if self.canvas.sel and self.canvas.sel[0] == "block" else None
        if b is not None:
            self.remember()
            b[key] = not b[key]
            self.edited()

    def make_relays(self):
        """A relay setup with the outputs of this diagram in the right order; the serial ports are chosen in STATION CONTROL."""
        p = self.profile()
        made, names = ch.relays_for(p)
        if not made["outputs"]:
            self.message = T("this diagram has no relays")
            return self.refresh()
        self.remember()
        disk, name, i = sc.load(self.path), p["name"][:36], 2
        while name in disk["setups"]:
            name, i = f"{p['name'][:36]} {i}", i + 1
        disk["setups"][name] = made
        sc.save(self.path, sc.clean(disk))
        for b in p["blocks"]:
            b["ctl"] = names.get(b["id"], b["ctl"])
        p["setup"] = name
        self.message = T("outputs made: choose their ports in STATION CONTROL")
        self.edited()
        win = getattr(self.main, "station_win", None)
        if win is not None:
            win.reload()
        self.fill()

    def fill_add(self):
        m = self.add_menu
        m.clear()
        for title, types in GROUPS:
            sub = m.addMenu(T(title))
            for x in ch.MODELS + self.d["models"]:
                if x["type"] in types:
                    own = x in self.d["models"]
                    sub.addAction(("★ " if own else "") + x["name"]).triggered.connect(partial(self.call, self.add, x))
        if self.d["models"]:
            m.addSeparator()
            sub = m.addMenu(T("DELETE ONE OF MY MODELS"))
            for x in self.d["models"]:
                sub.addAction("★ " + x["name"]).triggered.connect(partial(self.call, self.forget_model, x))

    def field(self, form, label, w):
        lab = W.QLabel(label)
        lab.setWordWrap(True)
        w.installEventFilter(self.wheel)
        w.setFocusPolicy(QtCore.Qt.StrongFocus)
        form.addRow(lab, w)
        return w

    def fill_form(self):
        box = W.QWidget()
        box.setStyleSheet(f"QPlainTextEdit {{ background:{PANEL}; color:{TEXT}; border:1px solid {LINE}; border-radius:4px }}")
        outer = W.QVBoxLayout(box)
        outer.setContentsMargins(4, 4, 4, 4)
        f = W.QFormLayout()
        outer.addLayout(f)
        outer.addStretch(1)
        f.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        head = W.QLabel()
        head.setStyleSheet(f"color:{YELLOW}; font-weight:bold")
        f.addRow(head)
        p, sel = self.profile(), self.canvas.sel
        b = self.block(sel[1]) if p and sel and sel[0] == "block" else None
        if p is None:
            head.setText(T("No profile yet: NEW PROFILE"))
        elif b is not None:
            head.setText(T(ch.TITLES[b["type"]]))
            self.block_form(f, b)
        elif sel and sel[0] == "cable" and sel[1] < len(p["cables"]):
            head.setText(T("CABLE"))
            c = p["cables"][sel[1]]
            s = self.spin(ch.n("loss", "Loss", "dB", 0.0, 0, 200), c["loss"])
            s.valueChanged.connect(partial(self.put, c, "loss"))
            self.field(f, T("Loss"), s)
            self.form_keys(f, ((T("REMOVE"), self.remove),))
        else:
            head.setText(T("PROFILE") + " · " + p["name"])
            s = W.QComboBox()
            s.addItem("—", "")
            for name in self.d["setups"]:
                s.addItem(name, name)
            if p["setup"] and s.findData(p["setup"]) < 0:
                s.addItem(p["setup"] + " ?", p["setup"])
            s.setCurrentIndex(s.findData(p["setup"]))
            s.activated.connect(lambda _i: (self.put(p, "setup", s.currentData()), self.rows.fit()))
            self.field(f, T("Relay setup (STATION CONTROL)"), s)
            if not p["setup"] and p["blocks"]:
                k = W.QPushButton(T("MAKE THE RELAY OUTPUTS OF THIS DIAGRAM"))
                k.clicked.connect(partial(self.call, self.make_relays))
                f.addRow(k)
            note = W.QPlainTextEdit(str(p.get("note") or ""))
            note.textChanged.connect(lambda: self.put(p, "note", note.toPlainText()[:2000]))
            self.field(f, T("Notes"), note).setMaximumHeight(90)
        old = self.form_area.takeWidget()
        self.form_area.setWidget(box)
        if old is not None:
            old.deleteLater()

    def spin(self, s, value):
        w = W.QDoubleSpinBox()
        w.setDecimals(6 if s["unit"] == "MHz" else 0 if s["key"] in ("ways", "way", "inputs", "outputs", "gpio", "ptt_ms") else 2)
        w.setRange(s["low"], s["high"])
        w.setSingleStep(1.0)
        if s["unit"]:
            w.setSuffix(" " + s["unit"])
        w.setKeyboardTracking(False)
        w.setValue(float(value))
        return w

    def block_form(self, f, b):
        name = W.QLineEdit(b["name"])
        name.setMaxLength(40)
        name.textEdited.connect(lambda t: self.put(b, "name", t.strip() or T(ch.TITLES[b["type"]])))
        self.field(f, T("Name"), name)
        if b["type"] in ch.SWITCHES or b["ctl"]:
            ctl = W.QComboBox()
            ctl.addItem("—", "")
            for o in self.outs():
                ctl.addItem(o["name"], o["name"])
            if b["type"] == "selector":
                for g in dict.fromkeys(o["group"] for o in self.outs() if o["group"]):
                    ctl.addItem(T("Group") + " · " + g, g)
            if b["ctl"] and ctl.findData(b["ctl"]) < 0:
                ctl.addItem(b["ctl"] + " ?", b["ctl"])
            ctl.setCurrentIndex(ctl.findData(b["ctl"]))
            ctl.activated.connect(lambda _i: self.put(b, "ctl", ctl.currentData()))
            self.field(f, T("Driven by the output"), ctl)
        for s in ch.SPECS[b["type"]]:
            if b["type"] == "bird" and b["p"]["element"] in ch.BIRD and s["key"] in ("full", "f_low", "f_high"):
                continue                                      # written on the element
            v, put = b["p"][s["key"]], partial(self.put, b["p"], s["key"])
            if s["kind"] == ch.NUM:
                w = self.spin(s, v)
                w.valueChanged.connect(put)
            elif s["kind"] == ch.YES:
                w = W.QCheckBox(T(s["label"]))
                w.setChecked(v)
                w.toggled.connect(put)
                f.addRow(w)
                continue
            elif s["kind"] in (ch.PICK, "board", "near"):
                w = W.QComboBox()
                w.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
                if s["kind"] == "near":
                    w.addItem("—", "")
                    for x in self.profile()["blocks"]:
                        if x is not b:
                            w.addItem(x["name"], x["id"])
                elif s["kind"] == ch.PICK:
                    for o in s["options"]:
                        w.addItem(T({"tx": "TX", "rx": "RX"}.get(o, o)), o)
                else:
                    w.addItem("—", "")
                    for mac, x in self.d["boards"].items():
                        w.addItem(x["name"], mac)
                    if v and w.findData(v) < 0:
                        w.addItem("?", v)
                w.setCurrentIndex(w.findData(v))
                w.activated.connect(lambda _i, w=w, put=put: put(w.currentData()))
            else:
                w = W.QLineEdit(str(v))
                w.textEdited.connect(put)
            self.field(f, T(s["label"]), w)
        if b["type"] == "sdr":
            k = W.QPushButton(T("HIGHEST SAFE LEVEL: CALCULATE"))
            k.clicked.connect(partial(self.call, self.calculate, b))
            f.addRow(k)
        extra = W.QPlainTextEdit("\n".join(f"{a} = {c}" for a, c in b["extra"]))
        extra.setPlaceholderText(T("one for each line: name = value"))
        extra.textChanged.connect(lambda: self.put(b, "extra", [[x.strip() for x in ln.split("=", 1)] for ln in extra.toPlainText().splitlines() if "=" in ln]))
        self.field(f, T("My own data"), extra).setMaximumHeight(70)
        note = W.QPlainTextEdit(b["note"])
        note.textChanged.connect(lambda: self.put(b, "note", note.toPlainText()[:400]))
        self.field(f, T("Notes"), note).setMaximumHeight(70)
        self.form_keys(f, (("⇄  " + T("FLIP LEFT / RIGHT"), partial(self.flip, "flip")), ("⇅  " + T("FLIP TOP / BOTTOM"), partial(self.flip, "turn"))))
        self.form_keys(f, ((T("DUPLICATE"), self.duplicate), (T("SAVE AS MY MODEL"), self.keep_model), (T("REMOVE"), self.remove)))

    def form_keys(self, f, keys):
        row = W.QHBoxLayout()
        for text, fn in keys:
            k = W.QPushButton(text)
            k.clicked.connect(partial(self.call, fn))
            row.addWidget(k)
        f.addRow(row)

    def put(self, where, key, value):
        if self.filling or where.get(key) == value:
            return
        before = {k: len(ch.ports(b)) for b in self.profile()["blocks"] for k in (b["id"],)}
        where[key] = value
        if any(len(ch.ports(b)) != before[b["id"]] for b in self.profile()["blocks"]):        # fewer connectors: their cables go
            self.d["profiles"][self.d["profile_shown"]] = ch.clean_profile(self.profile())
        self.save()
        if key in ("split", "split_if", "split_rf", "ways", "inputs", "outputs", "two", "element"):
            QtCore.QTimer.singleShot(0, self.fill_form)
        if self.in_use():
            self.main.chain_apply(self.d)
        self.refresh()

    # --- blocks
    def add(self, model):
        p = self.profile()
        if p is None:
            self.make(T("My station"), ch.clean_profile({}))
            p = self.profile()
        if len(p["blocks"]) >= ch.MAX_BLOCKS:
            return
        self.remember()
        x = max([b["x"] for b in p["blocks"]], default=-260) + 260
        y = 100.0
        if x > 1700:                                          # the last row goes on, or a new one below
            y = max(b["y"] for b in p["blocks"])
            x = max(b["x"] for b in p["blocks"] if b["y"] > y - 60) + 260
            if x > 1700 or any(b["y"] < y + 200 and b["y"] + block_h(b) > y and x - 220 < b["x"] < x + 220 for b in p["blocks"]):
                x, y = 40.0, max(b["y"] + block_h(b) for b in p["blocks"]) + 40
        b = ch.from_model(model, p, x, y)
        p["blocks"].append(b)
        self.canvas.sel = ("block", b["id"])
        self.edited()
        self.fill_form()

    def duplicate(self):
        b = self.block(self.canvas.sel[1])
        if b is not None and len(self.profile()["blocks"]) < ch.MAX_BLOCKS:
            self.remember()
            new = copy.deepcopy(b)
            new.update(id=ch.new_id(self.profile()), x=b["x"] + 30, y=b["y"] + block_h(b) + 30, ctl="")
            self.profile()["blocks"].append(new)
            self.canvas.sel = ("block", new["id"])
            self.edited()
            self.fill_form()

    def remove(self):
        sel, p = self.canvas.sel, self.profile()
        if not sel or p is None:
            return
        self.remember()
        if sel[0] == "block":
            ch.remove_block(p, sel[1])
        elif sel[1] < len(p["cables"]):
            p["cables"].pop(sel[1])
        self.canvas.sel = None
        self.edited()
        self.fill_form()

    def keep_model(self):
        b = self.block(self.canvas.sel[1])
        x = ch.clean_model(b)
        self.d["models"] = [y for y in self.d["models"] if y["name"] != x["name"]] + [x]
        self.message = T("model saved: + ADD A BLOCK")
        self.save()
        self.refresh()

    def forget_model(self, x):
        self.d["models"] = [y for y in self.d["models"] if y["name"] != x["name"]]
        self.save()

    def calculate(self, b):
        v = ch.best_limit(self.profile(), self.freqs()[0])
        if v is None:
            self.message = T("overload also at the lowest level: an attenuator is needed")
        else:
            self.remember()
            b["p"]["limit"] = v
            self.message = T("highest level") + f": {v:g} dB" if v < 0 else T("no overload at the highest level")
            self.edited()
            self.fill_form()
        self.refresh()

    # --- profiles
    def ask_name(self, title, text=""):
        name, ok = W.QInputDialog.getText(self, title, T("Name of the profile"), W.QLineEdit.Normal, text)
        name = " ".join(str(name).split())[:40]
        if not ok or not name:
            return None
        if name in self.d["profiles"] and name != text:
            self.message = T("this name is already used")
            self.refresh()
            return None
        return name

    def make(self, name, p):
        base, i = name[:36], 2
        while name in self.d["profiles"]:
            name, i = f"{base} {i}", i + 1
        self.d["profiles"][name] = {**p, "name": name}
        self.d["profile_shown"] = name
        self.canvas.sel = None
        self.edited()
        self.fill()

    def new(self, kind):
        p = ch.STARTS[kind]()
        only = list(self.d["setups"].items())
        if len(only) == 1 and kind in ch.SIMPLE and any(o["role"] != "manual" for o in only[0][1]["outputs"]):
            p["setup"] = only[0][0]
        self.make(T(kind), p)

    def save_as(self):
        name = self.ask_name(T("SAVE AS"))
        if name:
            self.make(name, copy.deepcopy(self.profile()))

    def rename(self):
        old = self.d["profile_shown"]
        name = self.ask_name(T("RENAME"), old)
        if name and name != old:
            self.d["profiles"] = {name if k == old else k: {**p, "name": name} if k == old else p for k, p in self.d["profiles"].items()}
            self.d["profile_shown"] = name
            if self.d["profile_in_use"] == old:
                self.d["profile_in_use"] = name
            self.past = []
            self.edited()
            self.fill()

    def delete(self):
        q = W.QMessageBox.question(self, T("DELETE"), T("Delete the profile {n}?").format(n=self.d["profile_shown"]),
                                   W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No)
        if q == W.QMessageBox.Yes:
            self.d["profiles"].pop(self.d["profile_shown"], None)
            if self.d["profile_in_use"] not in self.d["profiles"]:
                self.d["profile_in_use"] = ""
            self.d["profile_shown"] = next(iter(self.d["profiles"]), "")
            self.canvas.sel, self.past = None, []
            self.edited()
            self.main.chain_apply(self.d)
            self.fill()

    def choose(self, *_a):
        if not self.filling and self.combo.currentData():
            self.d["profile_shown"] = self.combo.currentData()
            self.canvas.sel = None
            self.save()
            self.fill()

    def use(self):
        """Converters, relay setup, level limit and sensors of this profile (again: none in use)."""
        if self.on_air() or self.profile() is None:
            self.message = T("not during a TX")
            return self.refresh()
        self.save()
        if self.in_use():
            self.d["profile_in_use"] = ""
            mine = {c["name"] for c in ch.converters_of(self.profile())}
            self.d["converters"] = [{**c, "on": c["on"] and c["name"] not in mine} for c in self.d["converters"]]
        else:
            ch.use(self.d, self.d["profile_shown"])
            s = self.d["setups"].get(self.d["active"])
            if s is not None and (sc.problems(s) or not s["outputs"]):
                self.d["enabled"] = False
        self.d = sc.clean(self.d)
        sc.save(self.path, self.d)
        self.stamp = self.mtime()
        self.main.relay_apply()
        bad = [converters.problem(self.d["converters"], i) for i, c in enumerate(self.d["converters"]) if c["on"]]
        self.message = " · ".join(T(x) for x in bad if x)
        win = getattr(self.main, "station_win", None)
        if win is not None:
            win.reload()
        self.fill()

    def export(self):
        fn = W.QFileDialog.getSaveFileName(self, T("EXPORT"), "station.json", "JSON (*.json)")[0]
        if fn:
            try:
                with open(fn, "w", encoding="utf-8") as f:
                    f.write(ch.export(self.d))
                self.message = T("profiles and models saved")
            except OSError as e:
                self.message = str(e)
            self.refresh()

    def import_file(self):
        fn = W.QFileDialog.getOpenFileName(self, T("IMPORT"), "", "JSON (*.json)")[0]
        if fn:
            try:
                with open(fn, encoding="utf-8") as f:
                    got, models = ch.import_text(self.d, f.read(4_000_000))
                self.message = T("added: {a} profiles, {b} models").format(a=len(got), b=models)
                if got:
                    self.d["profile_shown"] = got[0]
                    self.canvas.sel = None
                self.save()
            except (OSError, ValueError) as e:
                self.message = T(str(e))
            self.fill()

    def switch(self, i):
        c = self.controller()
        if c is None or self.busy:
            return
        if self.on_air():
            self.message = T("not during a TX")
            return

        def work():
            try:
                c.set_manual(i, not c.on[i])
                self.message = ""
            except Exception as e:
                self.message = error_text(e)
            self.busy = False
        self.busy = True
        threading.Thread(target=work, daemon=True).start()

    # --- what is happening
    def freqs(self):
        """(SDR TX, antenna RX) in MHz: those of the program for the profile in use, else the middle of the IF."""
        p = self.profile()
        shift = ch.walk(p, True, 0.0)["f"] or 0.0
        if self.in_use():
            try:
                tx, rx = float(self.main.tx_display.text), float(self.main.rx_display.text)
                if tx - shift > 0:
                    return tx - shift, rx
            except (TypeError, ValueError):
                pass
        b = next((b for b in p["blocks"] if b["type"] in ("transverter", "upconverter") and b["p"]["if_high"]), None)
        r = next((b for b in p["blocks"] if b["type"] in ("transverter", "lnb") and b["p"]["if_high"]), None)
        mid = lambda x: (x["p"]["if_low"] + x["p"]["if_high"]) / 2                            # noqa: E731
        return (mid(b) if b else 0.0), (mid(r) + r["p"]["lo"] if r else 0.0)

    def about(self, b):
        """One line of data under the name."""
        t, p = b["type"], b["p"]
        if t == "amp":
            return f"{p['gain']:+g} dB · max {p['max_out']:g} dBm = {ch.power_text(p['max_out'])}"
        if t in ("transverter", "upconverter", "lnb"):
            return f"IF {num(p['if_low'])}–{num(p['if_high'])} · LO {num(p['lo'], 6)}"
        if t == "line":
            return f"{p['length']:g} m · {p['loss'] + p['length'] * p['loss_100'] / 100:.1f} dB"
        if t == "antenna":
            return f"{p['gain']:g} dBi"
        if t == "coupler":
            return f"{p['fwd']:g} / {p['ref']:g} dB"
        if t == "sensor":
            return f"{p['slope']:g} mV/{p['unit']}" if not p["points"] else T("calibrated")
        if t == "sdr":
            return f"{p['pout']:g} dBm · {p['level']:g} dB" + (f" · ≤ {p['limit']:g} dB" if p["limit"] < 0 else "")
        if t in ("supply", "fan"):
            return f"{p['volt']:g} V"
        span = f"{num(ch.band(b)['f_low'])}–{num(ch.band(b)['f_high'])} MHz" if ch.band(b)["f_high"] else ""
        if t == "load":
            return " · ".join(x for x in (f"max {ch.power_text(p['max_in'])}" if p["max_in"] < 99 else "", span) if x)
        if t == "meter":
            return " · ".join(x for x in (" / ".join(f"{w:g}" for w in ch.scales(b)) + " W", span) if x)
        if t == "bird":
            return f"{p['element'].split(' · ')[0] if p['element'] in ch.BIRD else T(ch.OTHER)} · {span or '—'} · {'→' if p['arrow'] == 'forward' else '←'}"
        if t == "analyzer":
            return T(p["what"]) + (f" · max {p['max_in']:g} dBm" if p["max_in"] < 99 else "")
        if t == "generator":
            return f"{p['pout']:g} dBm" + (f" · {num(p['freq'], 3)} MHz" if p["freq"] else "")
        if t == "vna":
            return span
        if t == "probe":
            return f"{T(p['what'])} · {p['gain'] - p['coupling']:+g} dB"
        if t == "bench":
            return T("It measures") + " " + p["what"]
        if t == "custom":
            return f"{p['gain_tx']:+g} / {p['gain_rx']:+g} dB"
        return f"{p['loss']:g} dB" if "loss" in p else ""

    def states(self):
        c = self.controller()
        if c is None:
            return {}
        out = {}
        for g in {o["group"] for o in c.outs if o["group"]}:      # an antenna switch: number of the antenna in use, 0 = none
            on = [v for o, v in zip(c.outs, c.on) if o["group"] == g]
            if None not in on:
                out[g] = on.index(True) + 1 if True in on else 0
        return {**out, **{o["name"]: on for o, on in zip(c.outs, c.on) if on is not None}}

    def refresh(self):
        p = self.profile()
        mode = next(k for k, b in self.view_keys.items() if b.isChecked())
        tx = self.on_air() and self.in_use() if mode == "auto" else mode == "tx"
        L = {"tx": tx, "forced": mode != "auto", "flow": [], "color": {}, "bad": set(), "lines": {}, "ports": {}, "relay": {}, "warn": [], "dial": {}, "level": {}}
        if p is not None:
            st = self.states() if mode == "auto" else {}
            f_tx, f_rx = self.freqs()
            b_tx = ch.walk(p, True, f_tx, st) if tx else None
            b_rx = ch.walk(p, False, f_rx, st, keyed=tx)
            lab = ch.bench(p, b_tx, tx, st)                       # v0.81.0: generators and probes
            back = ch.reflected(p, b_tx) if b_tx else {}
            for b in p["blocks"]:
                if b["type"] in ("meter", "bird"):
                    L["dial"][b["id"]] = ch.meter_reading(b, b_tx, back) if b_tx else None
                elif b["type"] == "analyzer":
                    at = (b["id"], "in")
                    got = next((w["ports"].get(at) or (at in w["leak"] and (w["leak"][at], w["f"] or 0.0)) for w in (b_tx, lab) if w and (at in w["ports"] or at in w["leak"])), None)
                    L["level"][b["id"]] = got if got and got[0] >= b["p"]["floor"] else None
            for w, col in ((lab, CYAN), (b_rx if not tx or b_rx["rx"] else None, GREEN), (b_tx, RED)):
                if w is None:
                    continue
                L["flow"] += [(i, col, fwd) for i, (_d, fwd) in w["cables"].items()]
                for (bid, port) in w["ports"]:
                    L["ports"][(bid, port)] = col
                    L["color"][bid] = col
            L["color"].update({i: CYAN for i, got in L["level"].items() if got})
            L["warn"] = ch.check(p, self.setup(), f_tx)
            L["bad"] = {i for i, _t, _k in L["warn"]}
            mv = self.main.station_sensors.fresh() if self.in_use() and getattr(self.main, "station_sensors", None) else {}
            vals, lines = ch.measures(p, mv)
            for b in p["blocks"]:
                L["lines"][b["id"]] = self.block_lines(b, tx, b_tx, b_rx, st, vals, lines, L)
                if b["type"] in ("relay", "transfer"):
                    L["relay"][b["id"]] = "tx" if ch.relay_on(b, tx, st.get(b["ctl"])) else "rx"
            L["sum"] = (b_tx or ch.walk(p, True, f_tx), b_rx)
        L["sign"] = repr((L["tx"], L["forced"], L["flow"], L["color"], sorted(L["bad"]), L["lines"], L["relay"], L["dial"], L["level"], p))
        if L["sign"] != self.live["sign"]:
            self.live = L
            self.canvas.update()
            self.show_news()
        self.show_state()

    def block_lines(self, b, tx, b_tx, b_rx, st, vals, lines, L):
        t, p, out = b["type"], b["p"], []
        w = b_tx if b_tx and any(k[0] == b["id"] for k in b_tx["ports"]) else b_rx
        mine = {k[1]: v for k, v in w["ports"].items() if k[0] == b["id"]}
        if t == "sdr":
            x = (b_tx or {"ports": {}})["ports"].get((b["id"], "tx")) or b_rx["ports"].get((b["id"], "rx"))
            if x and x[1]:
                out.append((f"{x[1]:.3f} MHz", TEXT))
            if b_tx and (b["id"], "tx") in b_tx["ports"]:
                out.append((f"{x[0]:.0f} dBm", RED))
        elif t in ("transverter", "upconverter", "lnb") and mine:
            rf = next((v for k, v in mine.items() if k.startswith("rf")), None)
            if rf and rf[1]:
                out.append((f"{rf[1]:.3f} MHz", TEXT))
            if rf and w is b_tx:
                out.append((f"{rf[0]:.0f} dBm · {ch.power_text(rf[0])}", RED))
        elif t == "amp":
            on = ch.amplifies(b, tx, st.get(b["ctl"]))
            passing = not on and p["bypass"]
            gives = on and w is b_tx and "out" in mine             # (its power says that it is on: one line, under the arrow)
            if not gives:
                out.append((T("ON") if on else T("PASSES THROUGH") if passing else T("OFF"), (RED if p["active"] == "tx" else GREEN) if on else MUTED))
            if gives:
                out.append((f"{mine['out'][0]:.0f} dBm · {ch.power_text(mine['out'][0])}", RED))
        elif t == "antenna" and w is b_tx and b_tx and b_tx["antenna"] is not None:
            out.append((ch.power_text(b_tx["antenna"]), RED))
            out.append((f"EIRP {ch.power_text(b_tx['eirp'])}", AMBER))
        elif t == "sensor":
            r = vals.get(b["id"])
            if r is None:
                out.append((T("no reading"), MUTED))
            else:
                out.append((f"{r['value']:.1f} {r['unit']}", RED if r["alarm"] else CYAN))
                if r["line"] is not None and r["side"]:
                    out.append((f"{T('line')} {ch.power_text(r['line'])}", RED if r["alarm"] else CYAN))
        elif t in ("meter", "bird"):
            got = L["dial"].get(b["id"])
            if got:
                over = got[0] > got[1] * 1.02
                if t == "bird" or p["shows"] != "SWR":
                    out.append((ch.power_text(10 * math.log10(max(got[0], 1e-12)) + 30), RED if over else YELLOW))
                if (t == "bird" or p["shows"] != "power") and got[2] is not None:
                    out.append((f"SWR {got[2]:.2f}", CYAN))
                elif t == "meter" and p["shows"] != "power":
                    out.append((T("SWR: write it in the antenna"), MUTED))
            else:
                out.append((T("no TX power"), MUTED))
        elif t == "analyzer":
            got = L["level"].get(b["id"])
            out.append((f"{got[0]:.1f} dBm" + (f" · {got[1]:.1f} MHz" if got[1] else ""), CYAN) if got else (T("no signal"), MUTED))
        elif t == "load" and b_tx and (b["id"], "in") in b_tx["ports"]:
            out.append((f"{T('heat')} {ch.power_text(b_tx['ports'][(b['id'], 'in')][0])}", RED))
        elif t in ("probe", "bench") and self.block(p["near"]):
            out.append(("→ " + self.block(p["near"])["name"], CYAN))
        elif t == "selector" and st.get(b["ctl"]) is not None:
            n = int(st[b["ctl"]])
            names = [o["name"] for o in self.outs() if o["group"] == b["ctl"]]
            out.append((names[n - 1] if 0 < n <= len(names) else T("none"), GREEN if n else MUTED))
        elif t == "coupler" and b["id"] in lines:
            out.append((f"SWR {lines[b['id']][2]:.2f}", CYAN))
        elif t in ("fan", "supply", "custom", "bias") and b["ctl"]:
            on = st.get(b["ctl"])
            out.append((b["ctl"] if on is None else T("ON") if on else T("OFF"), GREEN if on else MUTED))
        return out

    def show_news(self):
        L, rows = self.live, []
        esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;")                     # noqa: E731
        if L.get("sum"):
            tx, rx = L["sum"]
            if tx["antenna"] is not None:
                rows.append(f"<b style='color:{RED}'>TX</b> {T('antenna')} {tx['antenna']:.1f} dBm = {ch.power_text(tx['antenna'])} · EIRP {ch.power_text(tx['eirp'])}")
            if rx["rx"]:
                rows.append(f"<b style='color:{GREEN}'>RX</b> {T('gain')} {rx['gain']:.1f} dB · {T('noise figure')} {rx['nf']:.1f} dB")
            rows.append(f"<span style='color:{MUTED}'>{esc(T('Estimate from the data of the blocks, not a measurement.'))}</span>")
        for bid, text, k in L["warn"]:
            b = self.block(bid) if bid else None
            s = esc(T(text).format(**k))
            rows.append(f"<a href='{bid}' style='color:{AMBER}; text-decoration:none'>⚠ " + (f"<b>{esc(b['name'])}</b>: " if b else "") + s + "</a>")
        if not L["warn"] and self.profile() and self.profile()["blocks"]:
            rows.append(f"<b style='color:{GREEN}'>✓ {esc(T('no problem found in the diagram'))}</b>")
        bar = self.news.verticalScrollBar().value()
        self.news.setHtml("<br>".join(rows))
        self.news.verticalScrollBar().setValue(bar)

    def news_clicked(self, url):
        if self.block(url.toString()):
            self.canvas.sel = ("block", url.toString())
            self.fill_form()
            self.canvas.update()

    def show_state(self):
        p, air = self.profile(), self.on_air()
        used = self.in_use()
        self.use_key.setText("● " + T("IN USE") if used else T("USE THIS PROFILE"))
        self.use_key.setStyleSheet(f"background:#0f3d1e; color:{GREEN}; font-weight:bold" if used else "")
        self.use_key.setEnabled(p is not None and not air)
        for b in self.keys[:4]:
            b.setEnabled(p is not None and not air)
        self.combo.setEnabled(not air)
        s = (p["setup"] or "—") if p else "—"
        text = T("RELAYS") + f" · {s}" + ("" if self.controller() is not None or s == "—" else " · " + T("OFF"))
        self.setup_title.setText(self.message or text)
        self.setup_title.setToolTip(self.message or text)
        for d, src in zip(self.disp, (self.main.tx_display, self.main.rx_display)):
            if d.text != src.text or d.sub != src.sub or d.badge_on != src.badge_on or d.tag != src.tag:
                d.text, d.sub, d.badge, d.badge_on, d.active, d.digits = src.text, src.sub, src.badge, src.badge_on, src.active, src.digits
                d.cells = []
                d.set_tag(src.tag)
                d.update()
        self.rows.update()
        self.seq.update()

    def tick(self):
        if not self.isVisible():
            return
        self.ticks += 1
        if self.ticks % 7 == 0 and self.mtime() != self.stamp and not self.canvas.drag and not self.canvas.wire:
            self.stamp = self.mtime()                         # STATION CONTROL or CONVERTERS wrote it
            self.d = sc.load(self.path)
            return self.fill()
        self.refresh()
