"""ROTATOR window (v0.38.0): the SAT TRACKING panel of the Pd4Pdx EXP HDMI (pd4pdx_exp_sat_hdmi) on the PC.

Layout as on the Raspberry Pi 4: header SAT TRACKING / name with callsign, locator and UTC; world map with the ground
track (1..6 orbits), the station and the satellite; photo, NORAD, orbit class and note; period, inclination,
altitude, age of the elements; sky with the pass (AOS, LOS, the satellite, the rotator); AZ EL, distance, altitude,
radial speed, sub-satellite point, IN VIEW / AOS IN; bottom: elevation profile of the pass with the time cursor and
the next passes. In addition the TIME bar: a cursor from -12 h to +12 h and PLAY (x1 .. x900) to replay the passes
of the last 12 hours or to look ahead; LIVE comes back to now.

The simulated time moves only this view: rotator tracking and Doppler always use the real time. Nothing here moves
the rotator: the window only reads its position (SatWindow.rot)."""
import datetime
import math
import os

from qt import QtCore, QtGui
from qt import QtWidgets as W

import sat_track as S
import satellites
import source_info as si
from i18n import T, translate_tree
from live_badge import LiveBadge

HERE = os.path.dirname(os.path.abspath(__file__))
MAP_FILES = {"dark": os.path.join(HERE, "maps", "world_dark_2048x1024.jpg"),
             "light": os.path.join(HERE, "maps", "world_light_2048x1024.jpg")}
RE_KM, MU = 6378.137, 398600.4418
SIM_RANGE_H = 12                                   # the cursor goes from -12 h to +12 h
SPEEDS = (1, 10, 60, 300, 900)
ORBIT_COLORS = ("#ffc93c", "#2ec8ff", "#ff6ad5", "#ff9a3c", "#9dff6a", "#c9a8ff")
C = {"bg": "#050b12", "head": "#0a1520", "line": "#1e64d2", "text": "#e6edf3", "muted": "#9aa8b5",
     "yellow": "#ffc93c", "green": "#43d65a", "red": "#ff5a4a", "cyan": "#2ec8ff", "grid": "#1f3a5a"}


# --- orbit helpers (no Qt) -----------------------------------------------------------------------------------------
def orbit_info(b):
    """Period (min), inclination (deg), perigee / apogee height (km), epoch (datetime) and class of an ephem body."""
    n = float(b._n)                                          # revolutions per day
    a = (MU * (86400.0 / (2 * math.pi * n)) ** 2) ** (1 / 3.0)
    e = float(b._e)
    per, apo = a * (1 - e) - RE_KM, a * (1 + e) - RE_KM
    period = 1440.0 / n
    if abs(period - 1436) < 40 and e < 0.05:
        kind = "GEO"
    elif e > 0.25:
        kind = "HEO"
    elif apo > 2000:
        kind = "MEO"
    else:
        kind = "LEO"
    return {"period_min": period, "incl": math.degrees(float(b._inc)), "perigee_km": per, "apogee_km": apo,
            "epoch": b._epoch.datetime(), "kind": kind}


def subpoint(b, obs, when):
    st = S.state(b, obs, when)
    return st["sublat"], ((st["sublon"] + 180) % 360) - 180


def ground_track(b, obs, start, minutes, step_s=30):
    """[(datetime, lat, lon)] from start for the given minutes."""
    out, n = [], max(2, int(minutes * 60 / step_s) + 1)
    for i in range(n):
        t = start + datetime.timedelta(seconds=i * step_s)
        lat, lon = subpoint(b, obs, t)
        out.append((t, lat, lon))
    return out


def footprint_deg(alt_km):
    """Central angle (deg) of the area that sees the satellite above 0 deg."""
    return math.degrees(math.acos(RE_KM / (RE_KM + max(alt_km, 1.0))))


def pass_track(b, obs, aos, los, step_s=10):
    """[(datetime, az, el)] of a pass, AOS and LOS included."""
    out, t = [], aos
    while t < los:
        st = S.state(b, obs, t)
        out.append((t, st["az"], st["el"]))
        t += datetime.timedelta(seconds=step_s)
    st = S.state(b, obs, los)
    out.append((los, st["az"], st["el"]))
    return out


def fmt_hms(sec):
    sec = int(round(abs(sec)))
    h, r = divmod(sec, 3600)
    return f"{h}:{r // 60:02d}:{r % 60:02d}" if h else f"{r // 60}:{r % 60:02d}"


def fmt_offset(sec):
    s = "+" if sec >= 0 else "−"
    sec = int(round(abs(sec)))
    return f"{s}{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


# --- widgets -------------------------------------------------------------------------------------------------------
def font(px, bold=False):
    f = QtGui.QFont()
    f.setPixelSize(int(px))
    f.setBold(bold)
    return f


class WorldMap(W.QWidget):
    """Equirectangular map (Natural Earth, public domain) with grid, ground tracks, footprint, station, satellite.
    v0.57.1: double click = `picked(lat, lon)` (the window turns the rotator to that point)."""
    picked = QtCore.Signal(float, float)

    def mouseDoubleClickEvent(self, e):
        r = self.area()
        pt = e.position() if hasattr(e, "position") else e.localPos()
        if r.contains(pt):
            lon = (pt.x() - r.left()) / r.width() * 360 - 180
            lat = 90 - (pt.y() - r.top()) / r.height() * 180
            self.picked.emit(lat, lon)
        e.accept()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.style_name = "dark"
        self.img = {}
        self.orbits = []                 # [(points [(lat, lon)], colour)]
        self.past = []                   # [(lat, lon)] before the time shown
        self.station = None              # (lat, lon, label)
        self.sat = None                  # (lat, lon, label)
        self.foot = 0.0                  # footprint radius, degrees
        self.target = None               # v0.57.1: point chosen with a double click (lat, lon, label)
        self.setMinimumSize(400, 200)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def image(self):
        if self.style_name not in self.img:
            self.img[self.style_name] = QtGui.QPixmap(MAP_FILES[self.style_name])
        return self.img[self.style_name]

    def set_style(self, name):
        self.style_name = name if name in MAP_FILES else "dark"
        self.update()

    def area(self):
        w, h = self.width() - 4, self.height() - 4
        if w / 2 > h:
            w = 2 * h
        else:
            h = w / 2
        return QtCore.QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    @staticmethod
    def xy(r, lat, lon):
        return QtCore.QPointF(r.left() + (lon + 180) / 360 * r.width(), r.top() + (90 - lat) / 180 * r.height())

    def polyline(self, p, r, pts):
        """Draw a track, cut where it crosses the date line."""
        prev = None
        for lat, lon in pts:
            if prev is not None and abs(lon - prev[1]) < 180:
                p.drawLine(self.xy(r, *prev), self.xy(r, lat, lon))
            prev = (lat, lon)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QtGui.QColor(C["bg"]))
        r = self.area()
        pix = self.image()
        if not pix.isNull():
            p.drawPixmap(r, pix, QtCore.QRectF(pix.rect()))
        p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        for lon in range(-180, 181, 30):
            x = r.left() + (lon + 180) / 360 * r.width()
            p.drawLine(QtCore.QPointF(x, r.top()), QtCore.QPointF(x, r.bottom()))
        for lat in range(-90, 91, 30):
            y = r.top() + (90 - lat) / 180 * r.height()
            p.drawLine(QtCore.QPointF(r.left(), y), QtCore.QPointF(r.right(), y))
        p.setPen(QtGui.QPen(QtGui.QColor(C["line"]), 2))
        p.drawRect(r)
        if self.sat is not None and self.foot > 0:            # area that sees the satellite (small circle)
            lat0, lon0 = math.radians(self.sat[0]), math.radians(self.sat[1])
            d = math.radians(self.foot)
            ring = []
            for k in range(0, 361, 4):
                b = math.radians(k)
                lat = math.asin(math.sin(lat0) * math.cos(d) + math.cos(lat0) * math.sin(d) * math.cos(b))
                lon = lon0 + math.atan2(math.sin(b) * math.sin(d) * math.cos(lat0),
                                        math.cos(d) - math.sin(lat0) * math.sin(lat))
                ring.append((math.degrees(lat), ((math.degrees(lon) + 180) % 360) - 180))
            p.setPen(QtGui.QPen(QtGui.QColor(255, 201, 60, 110), 1, QtCore.Qt.DashLine))
            self.polyline(p, r, ring)
        if self.past:
            p.setPen(QtGui.QPen(QtGui.QColor("#6c7884"), 2, QtCore.Qt.DotLine))
            self.polyline(p, r, self.past)
        for pts, col in self.orbits:
            p.setPen(QtGui.QPen(QtGui.QColor(col), 2))
            self.polyline(p, r, pts)
        p.setFont(font(max(12, r.height() / 30)))
        if self.target is not None and self.station is not None:   # v0.57.1: great circle to the chosen point
            la1, lo1 = math.radians(self.station[0]), math.radians(self.station[1])
            la2, lo2 = math.radians(self.target[0]), math.radians(self.target[1])
            dd = math.acos(max(-1.0, min(1.0, math.sin(la1) * math.sin(la2) +
                                         math.cos(la1) * math.cos(la2) * math.cos(lo2 - lo1))))
            arc = []
            for k in range(41):
                f = k / 40
                if dd < 1e-9:
                    break
                a_ = math.sin((1 - f) * dd) / math.sin(dd)
                b_ = math.sin(f * dd) / math.sin(dd)
                x = a_ * math.cos(la1) * math.cos(lo1) + b_ * math.cos(la2) * math.cos(lo2)
                y = a_ * math.cos(la1) * math.sin(lo1) + b_ * math.cos(la2) * math.sin(lo2)
                z = a_ * math.sin(la1) + b_ * math.sin(la2)
                arc.append((math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))))
            p.setPen(QtGui.QPen(QtGui.QColor("#6ec6ff"), 2, QtCore.Qt.DashLine))
            self.polyline(p, r, arc)
        for what, col in ((self.station, C["red"]), (self.sat, C["yellow"]), (self.target, "#6ec6ff")):
            if what is None:
                continue
            c = self.xy(r, what[0], what[1])
            p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
            p.setBrush(QtGui.QColor(col))
            p.drawEllipse(c, 6 if what is self.station else 8, 6 if what is self.station else 8)
            p.setPen(QtGui.QColor(col))
            tw = p.fontMetrics().horizontalAdvance(what[2]) + 6
            left = c.x() + 12 + tw > r.right()
            p.drawText(QtCore.QRectF(c.x() - 12 - tw if left else c.x() + 12, c.y() - 20, tw, 20),
                       QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, what[2])
        p.end()


class PassSky(W.QWidget):
    """Polar sky of a pass: grey before the time shown, green after; AOS / LOS marks, the satellite, the rotator."""

    def __init__(self, parent=None, title=""):
        super().__init__(parent)
        self.title = title
        self.track = []                  # [(datetime, az, el)]
        self.now = None
        self.sat = None                  # (az, el)
        self.rotor = None                # (az, el or None)
        self.geo = False
        self.badge = LiveBadge(self, 13)               # v0.38.1: LIVE (now) / PREVIEW (a chosen pass) / SIM
        self.setMinimumSize(180, 180)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def set_badge(self, mode, text=None):
        self.badge.set_mode(mode, text)
        self.place_badge()

    def place_badge(self):
        self.badge.move(self.width() - self.badge.width() - 6, 6)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.place_badge()

    def set_data(self, track, now, sat, rotor=None, geo=False):
        self.track, self.now, self.sat, self.rotor, self.geo = track or [], now, sat, rotor, geo
        self.update()

    @staticmethod
    def xy(az, el, cx, cy, r):
        rr = r * (90 - max(0.0, min(90.0, el))) / 90
        a = math.radians(az)
        return QtCore.QPointF(cx + rr * math.sin(a), cy - rr * math.cos(a))

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(C["bg"]))
        w, h = self.width(), self.height()
        fs = max(11, min(w, h) / 22)
        p.setFont(font(fs))
        r = min(w, h) / 2 - fs * 1.8
        cx, cy = w / 2, h / 2
        p.setPen(QtGui.QPen(QtGui.QColor("#2b6cb0"), 1.5))
        p.setBrush(QtGui.QColor("#0b1a2a"))
        p.drawEllipse(QtCore.QPointF(cx, cy), r, r)
        p.setBrush(QtCore.Qt.NoBrush)
        p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        for el in (30, 60):
            rr = r * (90 - el) / 90
            p.drawEllipse(QtCore.QPointF(cx, cy), rr, rr)
        for az in range(0, 360, 45):
            p.drawLine(QtCore.QPointF(cx, cy), self.xy(az, 0, cx, cy, r))
        p.setPen(QtGui.QColor(C["muted"]))
        for el in (30, 60):
            pt = self.xy(10, el, cx, cy, r)
            p.drawText(QtCore.QRectF(pt.x(), pt.y() - fs, 3 * fs, fs * 1.3), QtCore.Qt.AlignLeft, str(el))
        p.setPen(QtGui.QColor(C["text"]))
        for az, t in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
            a = math.radians(az)
            x, y = cx + (r + fs) * math.sin(a), cy - (r + fs) * math.cos(a)
            p.drawText(QtCore.QRectF(x - fs, y - fs * 0.75, 2 * fs, 1.5 * fs), QtCore.Qt.AlignCenter, t)
        if self.title:
            p.setPen(QtGui.QColor(C["muted"]))
            p.drawText(QtCore.QRectF(4, 2, w / 2, fs * 1.4), QtCore.Qt.AlignLeft, self.title)
        if len(self.track) > 1:
            pts = [(t, self.xy(a, e, cx, cy, r)) for t, a, e in self.track]
            for (t0, a), (t1, b) in zip(pts, pts[1:]):
                past = self.now is not None and t1 <= self.now
                p.setPen(QtGui.QPen(QtGui.QColor("#6c7884" if past else C["green"]), 3 if not past else 2))
                p.drawLine(a, b)
            for (t, pt), txt, col in ((pts[0], "AOS", C["green"]), (pts[-1], "LOS", C["red"])):
                p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
                p.setBrush(QtGui.QColor(col))
                p.drawEllipse(pt, 5, 5)
                p.setPen(QtGui.QColor(col))
                p.drawText(QtCore.QRectF(pt.x() + 7, pt.y() - fs * 1.3, 4 * fs, fs * 1.3), QtCore.Qt.AlignLeft, txt)
        if self.rotor is not None and self.rotor[0] is not None:             # rotator: cyan target
            el = self.rotor[1] if self.rotor[1] is not None else 0.0
            pt = self.xy(self.rotor[0], el, cx, cy, r)
            p.setBrush(QtCore.Qt.NoBrush)
            p.setPen(QtGui.QPen(QtGui.QColor(C["cyan"]), 2))
            p.drawEllipse(pt, 9, 9)
            p.drawLine(QtCore.QPointF(pt.x() - 13, pt.y()), QtCore.QPointF(pt.x() + 13, pt.y()))
            p.drawLine(QtCore.QPointF(pt.x(), pt.y() - 13), QtCore.QPointF(pt.x(), pt.y() + 13))
        if self.sat is not None:
            az, el = self.sat
            pt = self.xy(az, max(el, 0.0), cx, cy, r)
            p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
            p.setBrush(QtGui.QColor(C["yellow"] if el >= 0 else "#ff8a3c"))
            p.drawEllipse(pt, 8, 8)
        p.end()


class Compass(W.QWidget):
    """v0.57.1 (the user, 30/12: the old dial was "strange", lines from the centre for AOS / LOS / max): azimuth dial
    as a ring. The pass is an arc ON the ring from AOS (amber dot) to LOS (red dot), the azimuth of the maximum
    elevation a yellow mark on the ring, the satellite now a dashed amber line from the centre, the rotator a blue
    needle; title on top, satellite azimuth in a box in the middle, state (in view / below the horizon, EL) below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.aos = self.los = self.tca = None      # azimuths
        self.path = []                             # azimuths of the pass (direction of the arc)
        self.sat = self.rotor = self.sat_el = None
        self.name = ""
        self.text = ""
        self.setMinimumSize(180, 180)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def set_pass(self, path, tca_az, text=""):
        self.path = path or []
        self.aos = self.path[0] if self.path else None
        self.los = self.path[-1] if self.path else None
        self.tca, self.text = tca_az, text
        self.setToolTip(text + ("  ·  " + T("yellow mark = azimuth of the maximum elevation") if tca_az is not None
                                else ""))
        self.update()

    def set_live(self, sat_az, rotor_az, sat_el=None, name=None):
        self.sat, self.rotor, self.sat_el = sat_az, rotor_az, sat_el
        if name is not None:
            self.name = name
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(C["bg"]))
        w, h = self.width(), self.height()
        fs = max(10, min(w, h) / 26)
        title_h = fs * 1.6
        foot_h = fs * 1.6 if self.sat_el is not None else 0
        side = min(w, h - title_h - foot_h)
        cx, cy = w / 2, title_h + (h - title_h - foot_h) / 2
        r = side / 2 - fs * 1.7                    # outer edge of the ring
        band = max(8.0, r * 0.11)                  # width of the ring
        ri = r - band                              # inner edge

        def at(az, rr):
            a = math.radians(az)
            return QtCore.QPointF(cx + rr * math.sin(a), cy - rr * math.cos(a))
        # title
        p.setPen(QtGui.QColor(C["text"]))
        p.setFont(font(fs * 1.05, True))
        title = T("AZIMUTH") + (f" · {self.name}" if self.name else "")
        p.drawText(QtCore.QRectF(0, 2, w, title_h), QtCore.Qt.AlignCenter, title)
        # ring
        p.setPen(QtGui.QPen(QtGui.QColor("#3d5a80"), 2))
        p.setBrush(QtGui.QColor("#13243a"))
        p.drawEllipse(QtCore.QPointF(cx, cy), r, r)
        p.setPen(QtGui.QPen(QtGui.QColor("#2a3d55"), 1))
        p.setBrush(QtGui.QColor("#0f1d2e"))
        p.drawEllipse(QtCore.QPointF(cx, cy), ri, ri)
        for az in range(0, 360, 5):
            if az % 90 == 0:
                col, wd, ln = "#e6edf3", 3, band * 0.95
            elif az % 30 == 0:
                col, wd, ln = "#c9d3dd", 2.2, band * 0.75
            elif az % 10 == 0:
                col, wd, ln = "#6f86a3", 1.2, band * 0.45
            else:
                col, wd, ln = "#4a5f7a", 1.0, band * 0.28
            p.setPen(QtGui.QPen(QtGui.QColor(col), wd, QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
            p.drawLine(at(az, r), at(az, r - ln))
        # the pass: arc on the ring
        if len(self.path) > 1:
            pen = QtGui.QPen(QtGui.QColor(67, 214, 90, 200), band * 0.55, QtCore.Qt.SolidLine, QtCore.Qt.FlatCap)
            p.setPen(pen)
            rr = r - band * 0.5
            path = QtGui.QPainterPath(at(self.path[0], rr))
            acc = self.path[0]
            for a, b in zip(self.path, self.path[1:]):
                d = (b - a + 540) % 360 - 180
                steps = max(1, int(abs(d) / 2))
                for k in range(1, steps + 1):
                    path.lineTo(at(acc + d * k / steps, rr))
                acc += d
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawPath(path)
        # cardinal letters outside, degrees inside
        p.setFont(font(fs * 1.25, True))
        p.setPen(QtGui.QColor(C["text"]))
        for az, t in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
            pt = at(az, r + fs * 1.0)
            p.drawText(QtCore.QRectF(pt.x() - fs * 1.2, pt.y() - fs * 0.8, 2.4 * fs, 1.6 * fs), QtCore.Qt.AlignCenter, t)
        p.setFont(font(fs * 0.95))
        p.setPen(QtGui.QColor("#aab6c4"))
        for az in (30, 60, 120, 150, 210, 240, 300, 330):
            pt = at(az, ri - fs * 1.25)
            p.drawText(QtCore.QRectF(pt.x() - fs * 1.8, pt.y() - fs * 0.7, 3.6 * fs, 1.4 * fs),
                       QtCore.Qt.AlignCenter, f"{az}°")
        # azimuth of the maximum elevation: yellow mark across the ring
        if self.tca is not None:
            p.setPen(QtGui.QPen(QtGui.QColor(C["yellow"]), 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
            p.drawLine(at(self.tca, r + 2), at(self.tca, ri - 2))
        # rotator: blue needle
        if self.rotor is not None:
            p.setPen(QtGui.QPen(QtGui.QColor("#6ec6ff"), max(3, fs * 0.35), QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
            p.drawLine(QtCore.QPointF(cx, cy), at(self.rotor, ri - 2))
        # satellite now: dashed line from the centre to the ring
        if self.sat is not None:
            pen = QtGui.QPen(QtGui.QColor("#f0b93a"), max(2, fs * 0.25), QtCore.Qt.CustomDashLine, QtCore.Qt.FlatCap)
            pen.setDashPattern([3, 3])
            p.setPen(pen)
            p.drawLine(QtCore.QPointF(cx, cy), at(self.sat, ri))
            p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
            p.setBrush(QtGui.QColor("#f0b93a"))
            p.drawEllipse(at(self.sat, r - band * 0.5), band * 0.32, band * 0.32)
        # AOS / LOS dots with their labels
        dot = band * 0.42
        p.setFont(font(fs * 1.0, True))
        for az, col, label in ((self.aos, "#e3a948", "AOS"), (self.los, "#e05a4f", "LOS")):
            if az is None:
                continue
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(col))
            c = at(az, r - band * 0.5)
            p.drawEllipse(c, dot, dot)
            t = at(az, r + fs * 0.15)
            off = QtCore.QPointF(fs * 1.6 * (1 if math.sin(math.radians(az)) >= 0 else -1), -fs * 0.2)
            p.setPen(QtGui.QColor(col))
            p.drawText(QtCore.QRectF(t.x() + off.x() - fs * 1.6, t.y() + off.y() - fs * 0.7, 3.2 * fs, 1.4 * fs),
                       QtCore.Qt.AlignCenter, label)
        # centre
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#ffffff"))
        p.drawEllipse(QtCore.QPointF(cx, cy), max(4, fs * 0.42), max(4, fs * 0.42))
        # box with the azimuth of the satellite (below the centre)
        if self.sat is not None:
            bw, bh = min(ri * 1.2, fs * 10), fs * 3.0
            box = QtCore.QRectF(cx - bw / 2, cy + fs * 1.2, bw, bh)
            p.setPen(QtGui.QPen(QtGui.QColor("#2c3a4c"), 1.5))
            p.setBrush(QtGui.QColor(10, 14, 22, 235))
            p.drawRoundedRect(box, fs * 0.5, fs * 0.5)
            p.setPen(QtGui.QColor("#c9d3dd"))
            p.setFont(font(fs * 0.8))
            p.drawText(QtCore.QRectF(box.x(), box.y() + fs * 0.25, bw, fs * 1.1), QtCore.Qt.AlignCenter,
                       T("SATELLITE AZ"))
            p.setPen(QtGui.QColor(C["yellow"]))
            p.setFont(font(fs * 1.4, True))
            p.drawText(QtCore.QRectF(box.x(), box.y() + fs * 1.25, bw, fs * 1.6), QtCore.Qt.AlignCenter,
                       f"{self.sat:.1f}°")
        # state under the dial
        if self.sat_el is not None:
            up = self.sat_el >= 0
            p.setPen(QtGui.QColor(C["green"] if up else "#e3a948"))
            p.setFont(font(fs * 1.0))
            p.drawText(QtCore.QRectF(0, h - foot_h - 2, w, foot_h), QtCore.Qt.AlignCenter,
                       (T("IN VIEW") if up else T("BELOW THE HORIZON")) + f" · EL {self.sat_el:+.1f}°")
        p.end()


class ElevProfile(W.QWidget):
    """Elevation of a pass against time: grey before the cursor, green after, yellow cursor at the time shown."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.track, self.now, self.note = [], None, ""
        self.setMinimumHeight(140)

    def set_data(self, track, now, note=""):
        self.track, self.now, self.note = track or [], now, note
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(C["bg"]))
        fs = max(11, self.height() / 11)
        p.setFont(font(fs))
        left, right, top, bottom = fs * 3.2, self.width() - fs, fs * 0.6, self.height() - fs * 1.8
        box = QtCore.QRectF(left, top, right - left, bottom - top)
        p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        p.drawRect(box)
        for el in (30, 60):
            y = bottom - el / 90 * box.height()
            p.drawLine(QtCore.QPointF(left, y), QtCore.QPointF(right, y))
            p.setPen(QtGui.QColor(C["muted"]))
            p.drawText(QtCore.QRectF(0, y - fs * 0.7, left - 6, fs * 1.4), QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter,
                       str(el))
            p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        if len(self.track) < 2:
            if self.note:
                p.setPen(QtGui.QColor(C["muted"]))
                p.drawText(box, QtCore.Qt.AlignCenter, self.note)
            p.end()
            return
        t0, t1 = self.track[0][0], self.track[-1][0]
        span = max(1.0, (t1 - t0).total_seconds())

        def x(t):
            return left + (t - t0).total_seconds() / span * box.width()

        def y(el):
            return bottom - max(0.0, el) / 90 * box.height()
        for (ta, _a, ea), (tb, _b, eb) in zip(self.track, self.track[1:]):
            past = self.now is not None and tb <= self.now
            p.setPen(QtGui.QPen(QtGui.QColor("#7a8590" if past else C["green"]), 2))
            p.drawLine(QtCore.QPointF(x(ta), y(ea)), QtCore.QPointF(x(tb), y(eb)))
        if self.now is not None and t0 <= self.now <= t1:
            p.setPen(QtGui.QPen(QtGui.QColor(C["yellow"]), 3))
            p.drawLine(QtCore.QPointF(x(self.now), top), QtCore.QPointF(x(self.now), bottom))
        p.setPen(QtGui.QColor(C["green"]))
        lab = QtCore.QRectF(left, bottom + 2, box.width(), fs * 1.5)
        p.drawText(lab, QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, t0.strftime("%H:%M:%S"))
        p.setPen(QtGui.QColor(C["red"]))
        p.drawText(lab, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, t1.strftime("%H:%M:%S"))
        p.setPen(QtGui.QColor(C["muted"]))
        p.drawText(lab, QtCore.Qt.AlignCenter, T("DURATION") + " " + fmt_hms(span))
        p.end()


ALARM_WORDS = {"STALLED": "STALLED", "BLOCKED": "BLOCKED", "SLOW": "SLOW"}


class MotionPanel(W.QWidget):
    """v0.53.0: motion of the rotator. Left: one row per axis (direction arrow, angular speed, target and time to
    arrive, alarm flashing red); right: angular speed of AZ (cyan) and EL (green) over the last CHART_S seconds,
    signed (+ = CW / UP). v0.81.1: stacked = the rows above and the chart below at full width (ROTATOR SETTINGS),
    on the panel behind it."""

    CHART_S = 120.0

    def __init__(self, parent=None, stacked=False):
        super().__init__(parent)
        self.stacked = stacked
        self.motion, self.rot, self.mode = None, None, "on"
        self.setMinimumHeight(150)

    def set_data(self, motion, rot, mode):
        self.motion, self.rot, self.mode = motion, rot, mode
        self.update()

    def paintEvent(self, _e):
        import time as _time
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        stacked = self.stacked and h >= 220
        if not self.stacked:
            p.fillRect(self.rect(), QtGui.QColor(C["bg"]))
        fs = max(11.0, min(20.0, h / 14, w / 32)) if stacked else max(11.0, min(20.0, h / 9))
        m, rot = self.motion, self.rot
        online = rot is not None and getattr(rot, "online", False) and rot.az is not None
        if m is None or not online:
            p.setFont(font(fs * 1.2))
            p.setPen(QtGui.QColor(C["muted"]))
            p.drawText(self.rect(), QtCore.Qt.AlignCenter, T("ROTATOR not connected"))
            p.end()
            return
        now = _time.time()
        axes = [(m.az, rot.az, C["cyan"])]
        if getattr(rot, "has_el", False) and rot.el is not None:
            axes.append((m.el, rot.el, C["green"]))
        lw = w if stacked else w * 0.42
        rh = min(h * 0.45 / len(axes), fs * 6) if stacked else h / len(axes)
        blink = int(now * 2) % 2 == 0
        for i, (ax, pos, col) in enumerate(axes):
            r = QtCore.QRectF(4, i * rh + 3, lw - 8, rh - 6)
            alert = ax.alert if self.mode != "off" else ""
            if alert:
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor("#7a0d0d" if blink else "#3a0808"))
                p.drawRoundedRect(r, 6, 6)
            # direction icon
            ic = QtCore.QRectF(r.left() + 6, r.top() + 6, min(r.height() - 12, 70), min(r.height() - 12, 70))
            self.draw_dir(p, ic, ax, QtGui.QColor(C["red"] if alert else col))
            tx = ic.right() + 12
            p.setPen(QtGui.QColor(C["muted"]))
            p.setFont(font(fs, True))
            p.drawText(QtCore.QRectF(tx, r.top(), r.right() - tx, rh * 0.3), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                       f"{ax.name} {pos:.1f}°")
            p.setPen(QtGui.QColor(C["red"] if alert else col))
            p.setFont(font(fs * 1.7, True))
            p.drawText(QtCore.QRectF(tx, r.top() + rh * 0.26, r.right() - tx, rh * 0.38),
                       QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, f"{abs(ax.speed):.2f} °/s")
            p.setFont(font(fs))
            if alert:
                line = "⚠ " + T(ALARM_WORDS[alert])
                p.setPen(QtGui.QColor("#ffd0d0"))
            elif ax.move is not None:
                eta = ax.eta(pos)
                line = f"→ {ax.move['target']:.1f}°" + (f"   {T('IN')} {fmt_hms(eta)}" if eta is not None else "")
                p.setPen(QtGui.QColor(C["yellow"]))
            else:
                line = T("standing") if not ax.direction() else T("moving")
                p.setPen(QtGui.QColor(C["muted"]))
            p.drawText(QtCore.QRectF(tx, r.top() + rh * 0.62, r.right() - tx, rh * 0.32),
                       QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, line)
        # chart
        cx, cy = (0, rh * len(axes) + fs * 0.4) if stacked else (lw, 0)
        box = QtCore.QRectF(cx + fs * 2.6, cy + fs * 0.6, w - cx - fs * 3.2, h - cy - fs * 2.2)
        p.setPen(QtGui.QPen(QtGui.QColor(C["grid"]), 1))
        p.setBrush(QtGui.QColor(4, 8, 14, 150) if self.stacked else QtCore.Qt.NoBrush)
        p.drawRect(box)
        p.setBrush(QtCore.Qt.NoBrush)
        peak = max([abs(v) for ax, _p, _c in axes for _t, v in ax.curve] + [1.0]) * 1.15
        y0 = box.center().y()
        p.drawLine(QtCore.QPointF(box.left(), y0), QtCore.QPointF(box.right(), y0))
        p.setFont(font(fs * 0.8))
        p.setPen(QtGui.QColor(C["muted"]))
        for v, y in ((peak, box.top()), (0, y0), (-peak, box.bottom())):
            p.drawText(QtCore.QRectF(cx, y - fs * 0.6, fs * 2.4, fs * 1.2), QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter,
                       f"{v:+.1f}" if v else "0")
        p.drawText(QtCore.QRectF(box.left(), box.bottom() + 2, box.width(), fs * 1.3),
                   QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, f"−{int(self.CHART_S)} s")
        p.drawText(QtCore.QRectF(box.left(), box.bottom() + 2, box.width(), fs * 1.3),
                   QtCore.Qt.AlignCenter, T("ANGULAR SPEED °/s  (+ CW / UP)"))
        p.drawText(QtCore.QRectF(box.left(), box.bottom() + 2, box.width(), fs * 1.3),
                   QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, T("now"))
        for ax, _pos, col in axes:
            pts = [(t, v) for t, v in ax.curve if now - t <= self.CHART_S]
            if len(pts) < 2:
                continue
            path = QtGui.QPainterPath()
            for k, (t, v) in enumerate(pts):
                x = box.right() - (now - t) / self.CHART_S * box.width()
                y = y0 - v / peak * box.height() / 2
                path.moveTo(x, y) if k == 0 else path.lineTo(x, y)
            p.setPen(QtGui.QPen(QtGui.QColor(col), 2))
            p.drawPath(path)
        p.end()

    @staticmethod
    def draw_dir(p, r, ax, col):
        """AZ: circular arrow CW / CCW; EL: triangle up / down; standing: a hollow square (stop)."""
        d = ax.direction()
        p.setPen(QtGui.QPen(col, 3))
        p.setBrush(QtCore.Qt.NoBrush)
        c = r.center()
        rr = r.width() * 0.36
        if not d:
            s = r.width() * 0.22
            p.drawRect(QtCore.QRectF(c.x() - s, c.y() - s, 2 * s, 2 * s))
            return
        if ax.name == "AZ":
            arc = QtCore.QRectF(c.x() - rr, c.y() - rr, 2 * rr, 2 * rr)
            p.drawArc(arc, 120 * 16, (-300 if d == "CW" else 300) * 16)
            end = math.radians(120 - 300 if d == "CW" else 120 + 300)
            ex, ey = c.x() + rr * math.cos(end), c.y() - rr * math.sin(end)
            tang = end - math.pi / 2 if d == "CW" else end + math.pi / 2     # direction of travel at the end
            tip = QtCore.QPointF(ex + rr * 0.5 * math.cos(tang), ey - rr * 0.5 * math.sin(tang))
            a1 = QtCore.QPointF(ex + rr * 0.35 * math.cos(tang + 2.4), ey - rr * 0.35 * math.sin(tang + 2.4))
            a2 = QtCore.QPointF(ex + rr * 0.35 * math.cos(tang - 2.4), ey - rr * 0.35 * math.sin(tang - 2.4))
            p.setBrush(col)
            p.drawPolygon(QtGui.QPolygonF([tip, a1, a2]))
        else:
            s = rr
            pts = ([QtCore.QPointF(c.x(), c.y() - s), QtCore.QPointF(c.x() - s, c.y() + s * 0.7),
                    QtCore.QPointF(c.x() + s, c.y() + s * 0.7)] if d == "UP" else
                   [QtCore.QPointF(c.x(), c.y() + s), QtCore.QPointF(c.x() - s, c.y() - s * 0.7),
                    QtCore.QPointF(c.x() + s, c.y() - s * 0.7)])
            p.setBrush(col)
            p.drawPolygon(QtGui.QPolygonF(pts))


class AlarmBox(W.QComboBox):
    """Alarms of the rotator ON / on screen only / OFF: one setting (rot_alarms), shown in two pages (v0.81.1)."""

    def __init__(self, setting, save):
        super().__init__()
        self.setting = setting
        for k, t in (("on", T("ALARMS ON (sound)")), ("quiet", T("ALARMS ON screen only")), ("off", T("ALARMS OFF"))):
            self.addItem(t, k)
        self.sync()
        self.currentIndexChanged.connect(lambda _i: save("rot_alarms", self.currentData()))
        self.setToolTip(T("STALLED: a GOTO and the axis does not start within 6 s · BLOCKED: it stops before "
                          "the target for 6 s · SLOW: under half of the speed it usually has (learned from the "
                          "last moves). Each alarm once per GOTO, as the Pd4Pdx on the Raspberry"))

    def sync(self):
        """The choice may come from the other page."""
        i = max(0, self.findData(str(self.setting("rot_alarms", "on")).lower()))
        if i != self.currentIndex():
            self.blockSignals(True)
            self.setCurrentIndex(i)
            self.blockSignals(False)


class RotatorView(W.QWidget):
    """The window. sat_window = the SatWindow (observer, elements, rotator, chosen satellite)."""

    def __init__(self, sat_window, store=None, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.sw, self.store = sat_window, store
        self.setObjectName("rotatorView")
        self.setWindowTitle("Pd4Pdx Desktop — ROTATOR")
        self.setStyleSheet(
            f"QWidget#rotatorView {{ background: {C['bg']}; }}"
            f"QWidget#rotatorView QLabel {{ color: {C['text']}; background: transparent; }}"
            f"QFrame#rvHead {{ background: {C['head']}; border-bottom: 2px solid {C['line']}; }}"
            f"QFrame#rvLine {{ background: {C['line']}; }}"
            f"QTableWidget#rvPasses {{ background: {C['bg']}; color: {C['text']}; border: 0; gridline-color: {C['bg']}; }}"
            f"QTableWidget#rvPasses QHeaderView::section {{ background: {C['bg']}; color: {C['muted']}; border: 0; }}")
        self.name = None
        self.body = None
        self.offset = 0.0                # simulated time - real time, seconds
        self.playing = False
        self.passes, self.passes_key = [], None
        self.gt_key = self.pt_key = None
        self.cur_pass, self.cur_track = None, []
        self.preview = None              # v0.38.1: AOS of a pass chosen in the table (shown as PREVIEW)
        self.last_tick = None
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        # header
        head = W.QFrame()
        head.setObjectName("rvHead")
        hl = W.QHBoxLayout(head)
        hl.setContentsMargins(24, 10, 46, 10)
        self.h_title = W.QLabel("SAT TRACKING")
        self.h_title.setFont(font(32))
        self.h_badge = LiveBadge(None, 20)
        self.h_right = W.QLabel("")
        self.h_right.setFont(font(32))
        self.h_right.setStyleSheet(f"color: {C['yellow']}")
        hl.addWidget(self.h_title)
        hl.addSpacing(20)
        hl.addWidget(self.h_badge)
        hl.addStretch(1)
        hl.addWidget(self.h_right)
        lay.addWidget(head)
        # v0.74.0 (the user, 31/12): two pages: the satellite, or the station on the ground the antenna points at
        self.k_sat, self.k_link = W.QPushButton(T("SATELLITE")), W.QPushButton(T("GROUND STATION"))
        self.k_set = W.QPushButton("⚙ " + T("ROTATOR SETTINGS"))
        for n, (k, on) in enumerate(((self.k_sat, self.show_sat_page), (self.k_link, self.show_station),
                                     (self.k_set, self.open_settings))):
            k.setFont(font(17, True))
            k.setCheckable(True)
            k.setAutoExclusive(True)
            k.clicked.connect(lambda _=False, f=on: f())
            hl.insertWidget(3 + n, k)
        hl.insertSpacing(6, 20)
        self.stack = W.QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.sat_page, self.link_page, self.set_page = W.QWidget(), None, None
        self.stack.addWidget(self.sat_page)
        lay = W.QVBoxLayout(self.sat_page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        # middle: map | photo + info / sky + live
        mid = W.QHBoxLayout()
        mid.setContentsMargins(12, 10, 12, 6)
        leftc = W.QVBoxLayout()
        self.map = WorldMap()
        self.map.setToolTip(T("Double click on the map = turn the antenna to that point (great circle)"))
        self.map.picked.connect(self.map_picked)
        leftc.addWidget(self.map, 1)
        mb = W.QHBoxLayout()
        self.orbits = W.QSpinBox()
        self.orbits.setRange(1, 6)
        self.orbits.setValue(int(self.setting("rotview_orbits", 2)))
        self.orbits.setPrefix(T("Orbits") + " ")
        self.orbits.valueChanged.connect(self.orbits_changed)
        self.mstyle = W.QComboBox()
        self.mstyle.addItem(T("EQUIRECTANGULAR DARK"), "dark")
        self.mstyle.addItem(T("EQUIRECTANGULAR LIGHT"), "light")
        self.mstyle.setCurrentIndex(max(0, self.mstyle.findData(self.setting("rotview_map", "dark"))))
        self.mstyle.currentIndexChanged.connect(self.style_changed)
        self.map.set_style(self.mstyle.currentData())
        mb.addWidget(self.mstyle)
        mb.addWidget(self.orbits)
        mb.addStretch(1)
        leftc.addLayout(mb)
        mid.addLayout(leftc, 53)
        right = W.QVBoxLayout()
        top = W.QHBoxLayout()
        self.photo = si.SatPhoto()
        self.photo.setMinimumSize(220, 220)
        self.photo.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Preferred)
        top.addWidget(self.photo, 4)
        idc = W.QVBoxLayout()
        self.i_name = W.QLabel("")
        self.i_name.setFont(font(34))
        self.i_norad = W.QLabel("")
        self.i_norad.setFont(font(22))
        self.i_norad.setStyleSheet(f"color: {C['muted']}")
        self.i_note = W.QLabel("")
        self.i_note.setFont(font(19))
        self.i_note.setWordWrap(True)
        for x in (self.i_name, self.i_norad, self.i_note):
            idc.addWidget(x)
        idc.addStretch(1)
        top.addLayout(idc, 6)
        right.addLayout(top, 4)
        self.i_orbit = W.QLabel("")
        self.i_orbit.setFont(font(20))
        self.i_orbit.setStyleSheet(f"color: {C['muted']}")
        self.i_tle = W.QLabel("")
        self.i_tle.setFont(font(20))
        self.i_tle.setStyleSheet(f"color: {C['muted']}")
        right.addWidget(self.i_orbit)
        right.addWidget(self.i_tle)
        sky = W.QHBoxLayout()
        self.sky = PassSky(title=T("SKY"))
        sky.addWidget(self.sky, 5)
        lc = W.QVBoxLayout()
        self.l_azel = W.QLabel("")
        self.l_azel.setFont(font(30))
        self.l_azel.setStyleSheet(f"color: {C['green']}")
        self.l_data = W.QLabel("")
        self.l_data.setFont(font(21))
        self.l_status = W.QLabel("")
        self.l_status.setFont(font(28))
        self.l_max = W.QLabel("")
        self.l_max.setFont(font(23))
        self.l_rot = W.QLabel("")
        self.l_rot.setFont(font(20))
        self.l_rot.setStyleSheet(f"color: {C['cyan']}")
        for x in (self.l_azel, self.l_data, self.l_status, self.l_max, self.l_rot):
            lc.addWidget(x)
        lc.addStretch(1)
        sky.addLayout(lc, 6)
        right.addLayout(sky, 6)
        # v0.53.0: motion of the rotator (speed chart, direction, alarms)
        mh = W.QHBoxLayout()
        self.m_title = W.QLabel(T("ROTATOR MOTION"))
        self.m_title.setFont(font(20, True))
        self.m_title.setStyleSheet(f"color: {C['cyan']}")
        self.alarms = AlarmBox(self.setting, self.save_setting)
        mh.addWidget(self.m_title)
        mh.addStretch(1)
        mh.addWidget(self.alarms)
        right.addLayout(mh)
        self.motion_panel = MotionPanel()
        right.addWidget(self.motion_panel, 4)
        mid.addLayout(right, 47)
        lay.addLayout(mid, 62)
        line = W.QFrame()
        line.setObjectName("rvLine")
        line.setFixedHeight(2)
        lay.addWidget(line)
        # bottom: profile | passes
        bot = W.QHBoxLayout()
        bot.setContentsMargins(12, 6, 12, 6)
        pc = W.QVBoxLayout()
        self.p_title = W.QLabel("")
        self.p_title.setFont(font(22))
        pc.addWidget(self.p_title)
        self.profile = ElevProfile()
        pc.addWidget(self.profile, 1)
        bot.addLayout(pc, 53)
        self.ptable = W.QTableWidget(0, 6)
        self.ptable.setObjectName("rvPasses")
        self.ptable.setHorizontalHeaderLabels(["AOS (UTC)", "AZ", "EL MAX", "LOS", T("DURATION"), T("IN")])
        self.ptable.verticalHeader().hide()
        self.ptable.setShowGrid(False)
        self.ptable.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.ptable.setSelectionMode(W.QAbstractItemView.NoSelection)
        self.ptable.setFocusPolicy(QtCore.Qt.NoFocus)
        self.ptable.cellClicked.connect(self.row_clicked)
        self.ptable.setToolTip(T("Click on a pass: PREVIEW in the sky and in the profile · click again or LIVE: back"))
        self.ptable.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.ptable.horizontalHeader().setFont(font(20))
        self.ptable.setFont(font(22))
        self.ptable.verticalHeader().setDefaultSectionSize(36)
        bot.addWidget(self.ptable, 47)
        lay.addLayout(bot, 30)
        # time bar
        tb = W.QFrame()
        tb.setObjectName("rvHead")
        tl = W.QHBoxLayout(tb)
        tl.setContentsMargins(16, 6, 16, 6)
        self.play = W.QPushButton("▶ PLAY")
        self.play.setCheckable(True)
        self.play.toggled.connect(self.play_toggled)
        self.speed = W.QComboBox()
        for s in SPEEDS:
            self.speed.addItem(f"x{s}", s)
        self.speed.setCurrentIndex(max(0, self.speed.findData(int(self.setting("rotview_speed", 60)))))
        self.speed.currentIndexChanged.connect(lambda _i: self.save_setting("rotview_speed", self.speed.currentData()))
        self.slider = W.QSlider(QtCore.Qt.Horizontal)
        self.slider.setRange(-SIM_RANGE_H * 3600, SIM_RANGE_H * 3600)
        self.slider.setSingleStep(60)
        self.slider.setPageStep(900)
        self.slider.setToolTip(T("Time shown: from 12 hours ago to 12 hours ahead (the rotator always uses the real "
                                 "time)"))
        self.slider.valueChanged.connect(self.slider_moved)
        self.t_label = W.QLabel("")
        self.t_label.setFont(font(18, True))
        self.t_label.setMinimumWidth(260)
        self.live = W.QPushButton("LIVE")
        self.live.clicked.connect(self.go_live)
        tl.addWidget(W.QLabel(T("TIME")))
        tl.addWidget(W.QLabel("−12 h"))
        tl.addWidget(self.slider, 1)
        tl.addWidget(W.QLabel("+12 h"))
        tl.addWidget(self.t_label)
        tl.addWidget(self.play)
        tl.addWidget(self.speed)
        tl.addWidget(self.live)
        lay.addWidget(tb)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.tick)
        translate_tree(self)
        self.resize(1600, 950)

    # --- settings -----------------------------------------------------------------------------------------------
    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def save_setting(self, key, value):
        if self.store is not None:
            self.store.setValue(key, value)

    def map_picked(self, lat, lon):
        tools = getattr(self.sw, "rtools", None)
        if tools is None or getattr(self.sw, "rot", None) is None:
            self.map.setToolTip(T("Connect the rotator first (ROTATOR SETTINGS)"))
            return
        r = tools.map_goto(lat, lon)
        if r and self.map.station is None and getattr(self.sw, "obs_ok", False):
            loc = self.sw.loc.text().strip().upper() if hasattr(self.sw, "loc") else ""
            self.map.station = (math.degrees(float(self.sw.obs.lat)), math.degrees(float(self.sw.obs.lon)), loc)
        if r:
            self.map.target = (lat, lon, f"AZ {r[0]:.0f}° · {r[1]:.0f} km")
            self.map.update()

    def orbits_changed(self, v):
        self.save_setting("rotview_orbits", v)
        self.gt_key = None
        self.refresh()

    def style_changed(self, _i):
        self.save_setting("rotview_map", self.mstyle.currentData())
        self.map.set_style(self.mstyle.currentData())

    # --- time -----------------------------------------------------------------------------------------------------
    def sim_now(self):
        return S.utcnow() + datetime.timedelta(seconds=round(self.offset))

    def slider_moved(self, v):
        if abs(v - self.offset) >= 1:
            self.offset = float(v)
            self.refresh()

    def set_offset(self, sec):
        lim = SIM_RANGE_H * 3600
        self.offset = max(-lim, min(lim, sec))
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(self.offset)))
        self.slider.blockSignals(False)

    def play_toggled(self, on):
        self.playing = on
        self.play.setText("❚❚ PAUSE" if on else "▶ PLAY")
        self.last_tick = None
        if on and self.offset >= SIM_RANGE_H * 3600 - 1:          # at the end: start again from -12 h
            self.set_offset(-SIM_RANGE_H * 3600)

    def go_live(self):
        if self.play.isChecked():
            self.play.setChecked(False)
        self.preview = None
        self.set_offset(0.0)
        self.refresh()

    def row_clicked(self, row, _col):
        """Click on a pass of the table: PREVIEW of that pass; the same one again = back to the time shown."""
        aos = getattr(self, "shown_rows", [])
        if not 0 <= row < len(aos):
            return
        self.preview = None if self.preview == aos[row] else aos[row]
        self.pt_key = None
        self.refresh()

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_Escape and self.preview is not None:
            self.preview = None
            self.pt_key = None
            self.refresh()
            return
        super().keyPressEvent(e)

    # --- v0.74.0: pages -------------------------------------------------------------------------------------------
    def open_settings(self):
        """v0.78.0: third page of this window (before: a tab of the Satellites window)."""
        if self.set_page is None:
            self.set_page = W.QScrollArea()
            self.set_page.setWidgetResizable(True)
            self.set_page.setFrameShape(W.QFrame.NoFrame)
            self.set_page.setWidget(self.sw.rotor_page)
            self.stack.addWidget(self.set_page)
        self.stack.setCurrentWidget(self.set_page)
        self.k_set.setChecked(True)
        self.h_badge.setVisible(False)
        self.refresh()
        self.timer.start()

    def on_settings(self):
        return self.set_page is not None and self.stack.currentWidget() is self.set_page

    def on_link(self):
        return self.link_page is not None and self.stack.currentWidget() is self.link_page

    def show_station(self):
        if self.link_page is None:
            import link_view
            self.link_page = link_view.LinkPage(self.sw, self.store)
            translate_tree(self.link_page)
            self.stack.addWidget(self.link_page)
        self.stack.setCurrentWidget(self.link_page)
        self.k_link.setChecked(True)
        self.h_badge.setVisible(False)
        self.link_page.reload()
        self.refresh()
        self.timer.start()

    def show_sat_page(self):
        self.stack.setCurrentWidget(self.sat_page)
        self.show_satellite(self.name or self.sw.tracking or self.sw.sel)

    # --- satellite --------------------------------------------------------------------------------------------------
    def show_satellite(self, name):
        self.stack.setCurrentWidget(self.sat_page)
        self.k_sat.setChecked(True)
        self.h_badge.setVisible(True)
        self.name = name
        self.body = self.sw.body(name) if name else None
        self.passes_key = self.gt_key = self.pt_key = None
        self.photo.set_satellite(name or "")
        s = satellites.by_name(name) if name else None
        self.i_name.setText(name or T("Choose a satellite"))
        self.i_note.setText(s[6] if s else "")
        if self.body is not None:
            o = orbit_info(self.body)
            self.orbit = o
            self.i_norad.setText(f"NORAD {s[1] if s else self.body.catalog_number}   {o['kind']}")
            self.i_orbit.setText(f"{T('PERIOD')} {o['period_min']:.1f} min   INCL {o['incl']:.1f}   "
                                 f"{T('ALTITUDE')} {o['perigee_km']:.0f}-{o['apogee_km']:.0f} km")
        else:
            self.orbit = None
            self.i_norad.setText(f"NORAD {s[1]}" if s else "")
            self.i_orbit.setText(T("No elements for this satellite: press 'Update elements and transmitters'")
                                 if name else "")
            self.i_tle.setText("")
        self.h_title.setText("SAT TRACKING  /  " + (name or "—"))
        self.refresh()
        if not self.timer.isActive():
            self.timer.start()

    def tick(self):
        now = QtCore.QDateTime.currentMSecsSinceEpoch() / 1000.0
        if self.playing and self.last_tick is not None:
            self.set_offset(self.offset + (now - self.last_tick) * (self.speed.currentData() - 1))
            if self.offset >= SIM_RANGE_H * 3600:
                self.play.setChecked(False)
        self.last_tick = now
        trk = getattr(self.sw, "tracking", None)
        if trk != getattr(self, "_trk", None):
            self._trk = trk
            if trk and self.on_link():                              # a tracking started: its satellite
                self.show_satellite(trk)
        if self.isVisible():
            self.refresh()

    def refresh(self):
        t = S.utcnow() if self.on_link() or self.on_settings() else self.sim_now()
        sim = abs(self.offset) >= 1
        qrz = str(self.setting("qrz", "") or "")
        loc = self.sw.loc.text().strip().upper() if hasattr(self.sw, "loc") else ""
        key = self.findChild(W.QToolButton, "screenKey")            # v0.77.0: the clock ends before the monitor key
        edge = key.width() + 16 if key is not None else 24          # (which grows with the text of the window)
        if self.h_right.parentWidget().layout().contentsMargins().right() != edge:
            self.h_right.parentWidget().layout().setContentsMargins(24, 10, edge, 10)
        self.h_right.setText("   ".join(x for x in (qrz, loc) if x) + f"   UTC {t.strftime('%H:%M:%S')}")
        if self.on_link():
            self.h_title.setText(self.link_page.title())
            self.link_page.tick()
            return
        if self.on_settings():
            self.h_title.setText(T("ROTATOR"))
            self.sw.show_motion()
            return
        self.t_label.setText((("SIM " + fmt_offset(self.offset) + "  ") if sim else "LIVE  ") +
                             t.strftime("%d/%m %H:%M:%S"))
        self.t_label.setStyleSheet(f"color: {C['yellow'] if sim else C['green']}")
        self.alarms.sync()
        self.motion_panel.set_data(getattr(self.sw, "motion", None), self.sw.rot, self.alarms.currentData())
        if self.body is None or not getattr(self.sw, "obs_ok", False):
            self.map.sat = None
            self.map.orbits, self.map.past = [], []
            self.map.update()
            self.l_azel.setText("")
            self.l_data.setText(T("Set your locator to compute the position") if self.body is not None else "")
            return
        obs = S.observer(str(self.sw.obs.lat), str(self.sw.obs.lon))
        st = S.state(self.body, obs, t)
        geo = self.orbit and self.orbit["kind"] == "GEO"
        age = (S.utcnow() - self.orbit["epoch"]).total_seconds() / 86400 if self.orbit else 0
        self.i_tle.setText(f"TLE: {age:.1f} {T('DAYS')}  ({T('epoch')} {self.orbit['epoch']:%Y-%m-%d %H:%M} UTC)"
                           if self.orbit else "")
        self.update_map(obs, t, st)
        self.update_passes(obs, t)
        cur = next((p for p in self.passes if p[0] <= t <= p[3]), None)
        nxt = next((p for p in self.passes if p[0] > t), None)
        prev = next((p for p in self.passes if p[0] == self.preview), None) if self.preview else None
        if self.preview and prev is None:
            self.preview = None
        show = prev or cur or nxt
        if show is not None and (self.pt_key != show[0]):
            self.cur_track = pass_track(self.body, obs, show[0], show[3], 10)
            self.pt_key = show[0]
        if show is None:
            self.cur_track = []
        rot = self.sw.rot
        rotor = (rot.az, rot.el) if rot is not None and getattr(rot, "online", False) and rot.az is not None else None
        inside = show is not None and show[0] <= t <= show[3]
        sat_dot = (st["az"], st["el"]) if (prev is None or inside) else None
        self.sky.set_data([] if geo else self.cur_track, t, sat_dot, rotor, geo)
        badge = "preview" if prev is not None else ("sim" if sim else "live")
        word = {"preview": T("PREVIEW"), "sim": "SIM " + fmt_offset(self.offset)}.get(badge)
        self.sky.set_badge(badge, word)
        self.h_badge.set_mode(badge, word)
        self.l_azel.setText(f"AZ {st['az']:.1f}    EL {st['el']:.1f}")
        self.l_azel.setStyleSheet(f"color: {C['green'] if st['el'] >= 0 else C['muted']}")
        self.l_data.setText(f"{T('DISTANCE')} {st['range_km']:.0f} km\n{T('ALTITUDE')} {st['alt_km']:.0f} km\n"
                            f"{T('RADIAL SPEED')} {st['rate_kms']:+.2f} km/s\n"
                            f"{T('SUB-POINT')} {abs(st['sublat']):.1f} {'N' if st['sublat'] >= 0 else 'S'}  "
                            f"{abs(((st['sublon'] + 180) % 360) - 180):.1f} "
                            f"{'E' if ((st['sublon'] + 180) % 360) - 180 >= 0 else 'W'}")
        if geo:
            up = st["el"] > 0
            self.l_status.setText(T("GEOSTATIONARY: ALWAYS IN VIEW") if up else T("GEOSTATIONARY: NOT VISIBLE"))
            self.l_status.setStyleSheet(f"color: {C['green'] if up else C['red']}")
            self.l_max.setText("")
        elif cur is not None:
            self.l_status.setText(T("IN VIEW, LOS IN") + " " + fmt_hms((cur[3] - t).total_seconds()))
            self.l_status.setStyleSheet(f"color: {C['green']}")
            self.l_max.setText(f"EL MAX {cur[2]:.0f}    AZ {cur[4]:.0f} > {cur[5]:.0f}")
        elif nxt is not None:
            self.l_status.setText(T("AOS IN") + " " + fmt_hms((nxt[0] - t).total_seconds()))
            self.l_status.setStyleSheet(f"color: {C['yellow']}")
            self.l_max.setText(f"EL MAX {nxt[2]:.0f}    AZ {nxt[4]:.0f} > {nxt[5]:.0f}")
        else:
            self.l_status.setText(T("No pass in the next hours"))
            self.l_status.setStyleSheet(f"color: {C['muted']}")
            self.l_max.setText("")
        trk = getattr(self.sw, "tracking", None)
        if rotor is None:
            self.l_rot.setText(T("ROTATOR not connected"))
        else:
            self.l_rot.setText(f"{T('ROTATOR')} AZ {rotor[0]:.1f}" + (f"  EL {rotor[1]:.1f}" if rotor[1] is not None
                                                                      else "") +
                               (f"   · TRACKING {trk}" if trk else ""))
        if geo:
            self.p_title.setText(T("GEOSTATIONARY SATELLITE: NO PASSES"))
            self.profile.set_data([], t, T("Always at the same point of the sky"))
        elif prev is not None:
            self.p_title.setText(T("PREVIEW") + " · " + T("PASS") +
                                 f"  {prev[0]:%d/%m %H:%M} UTC   EL MAX {prev[2]:.0f}   " +
                                 T("(click again or LIVE: back)"))
            self.profile.set_data(self.cur_track, t)
        elif show is not None:
            self.p_title.setText((T("PASS IN PROGRESS") if cur else T("NEXT PASS")) +
                                 f"  {show[0]:%d/%m %H:%M} UTC   EL MAX {show[2]:.0f}")
            self.profile.set_data(self.cur_track, t)
        else:
            self.p_title.setText("")
            self.profile.set_data([], t, T("No pass in the next hours"))
        self.fill_passes(t)

    def update_map(self, obs, t, st):
        lat, lon = st["sublat"], ((st["sublon"] + 180) % 360) - 180
        key = (self.name, self.orbits.value(), int(t.timestamp() // 30))
        if key != self.gt_key:
            per = self.orbit["period_min"] if self.orbit else 95
            if self.orbit and self.orbit["kind"] == "GEO":
                self.map.orbits, self.map.past = [], []
            else:
                n = self.orbits.value()
                step = 30 if per < 200 else 120
                pts = ground_track(self.body, obs, t, per * n, step)
                self.map.orbits = []
                for k in range(n):
                    seg = [(a, b) for tt, a, b in pts if per * 60 * k <= (tt - t).total_seconds() <= per * 60 * (k + 1)]
                    self.map.orbits.append((seg, ORBIT_COLORS[k % len(ORBIT_COLORS)]))
                past = ground_track(self.body, obs, t - datetime.timedelta(minutes=per / 2), per / 2, step)
                self.map.past = [(a, b) for _t, a, b in past]
            self.gt_key = key
        loc = self.sw.loc.text().strip().upper() if hasattr(self.sw, "loc") else ""
        self.map.station = (float(self.sw.obs.lat) * 180 / math.pi, float(self.sw.obs.lon) * 180 / math.pi, loc)
        self.map.sat = (lat, lon, self.name)
        self.map.foot = footprint_deg(st["alt_km"])
        self.map.update()

    def update_passes(self, obs, t):
        """Passes from 13 h before the time shown up to 36 h after it, recomputed only when needed."""
        if self.orbit and self.orbit["kind"] == "GEO":
            self.passes = []
            return
        k = self.passes_key
        if k is not None and k[0] == self.name and k[1] <= t <= k[2] - datetime.timedelta(hours=24):
            return
        start = t - datetime.timedelta(hours=13)
        try:
            self.passes = S.passes(self.body, obs, start, 49, 60)
        except (ValueError, RuntimeError):
            self.passes = []
        self.passes_key = (self.name, start + datetime.timedelta(hours=1), start + datetime.timedelta(hours=49))

    def fill_passes(self, t):
        rows = [p for p in self.passes if p[3] >= t][:6]
        self.shown_rows = [p[0] for p in rows]
        self.ptable.setRowCount(len(rows))
        for i, (aos, _tca, mx, los, az0, _az1) in enumerate(rows):
            inview = aos <= t <= los
            vals = (aos.strftime("%d/%m %H:%M"), f"{az0:.0f}", f"{mx:.0f}", los.strftime("%H:%M:%S"),
                    fmt_hms((los - aos).total_seconds()),
                    T("IN VIEW") if inview else fmt_hms((aos - t).total_seconds()))
            col = C["green"] if inview else (C["yellow"] if mx >= 30 else C["text"])
            for c, v in enumerate(vals):
                it = self.ptable.item(i, c)
                if it is None:
                    it = W.QTableWidgetItem()
                    self.ptable.setItem(i, c, it)
                it.setText(v)
                it.setForeground(QtGui.QColor(col if c != 3 or not inview else C["green"]))
                it.setBackground(QtGui.QColor("#4a2c08" if aos == self.preview else C["bg"]))

    def closeEvent(self, e):
        self.timer.stop()
        if self.play.isChecked():
            self.play.setChecked(False)
        super().closeEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if self.name is not None and not self.timer.isActive():
            self.timer.start()


def place_on_screen(win, main=None):
    """On a second screen if there is one (maximized), else a normal window on the main one."""
    app = W.QApplication.instance()
    screens = app.screens() if app else []
    here = main.screen() if main is not None and hasattr(main, "screen") else None
    other = [s for s in screens if s is not here]
    if len(screens) > 1 and other:
        win.setGeometry(other[0].availableGeometry())
        win.showMaximized()
    else:
        win.show()
