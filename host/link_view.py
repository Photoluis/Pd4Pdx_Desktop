"""v0.74.0 (the user, 31/12): a station on the ground instead of a satellite.

LinkPage = page GROUND STATION of the ROTATOR window: call and locator of the correspondent, the real landscape between
the two stations with an animated Fresnel zone, the terrain profile, the data of QRZ.com, the rotator (GOTO only when
pressed). LinkCard = the small version in the SSTV / SSDV window. The station is the same everywhere (settings
tropo_call / tropo_loc). Terrain and picture are read and computed in one worker thread."""
import math
import threading
import time

import numpy as np

import link_path as L
import tropo
from i18n import T
from qt import QtCore, QtGui, alive
from qt import QtWidgets as W

BG, LINE, TEXT, MUTED = "#050b12", "#24405c", "#e6edf3", "#9aa8b5"
CYAN, YELLOW, GREEN, RED, AMBER = "#2ec8ff", "#ffc93c", "#43d65a", "#ff5a4a", "#ffb020"
STATE = {"clear": (GREEN, "LINE OF SIGHT: Fresnel zone clear"), "partial": (AMBER, "LINE OF SIGHT: Fresnel zone partly blocked"),
         "blocked": (RED, "BEYOND THE HORIZON: tropo, diffraction, reflection")}
ANTENNAS = (("yagi", "Yagi"), ("prime", "Dish, prime focus"), ("offset", "Dish, offset"))
TILES = L.Tiles()
LOCK = threading.Lock()                                  # one computation at a time: bounded CPU and downloads
CACHE = {}                                               # key -> profile (the last few)


def poly(a):
    return QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in np.asarray(a).tolist()])


def font(px, bold=False):
    f = QtGui.QFont()
    f.setPixelSize(max(8, int(px)))
    f.setBold(bold)
    return f


class Job(QtCore.QObject):
    """work() in a thread, done(result) in the GUI; only the newest request of the owner counts."""
    ready = QtCore.pyqtSignal(int, object)

    def __init__(self, done, parent=None):
        super().__init__(parent)
        self.n, self.done = 0, done
        self.ready.connect(self._ready)

    def start(self, work):
        self.n += 1
        n = self.n

        def run():
            with LOCK:
                if n != self.n:
                    return
                try:
                    r = work()
                except Exception as e:                   # noqa: BLE001 - shown by the widget
                    r = e
            if alive(self):
                self.ready.emit(n, r)
        threading.Thread(target=run, daemon=True, name="link-path").start()

    def _ready(self, n, r):
        if n == self.n:
            self.done(r)


class Station:
    """The correspondent and my own data, read from the settings."""

    def __init__(self, store):
        self.store = store

    def get(self, key, default=""):
        return self.store.value(key, default) if self.store not in (None, False) else default

    def put(self, key, v):
        if self.store not in (None, False):
            self.store.setValue(key, v)

    call = property(lambda s: str(s.get("tropo_call") or "").strip().upper())
    loc = property(lambda s: str(s.get("tropo_loc") or "").strip().upper())
    mine = property(lambda s: str(s.get("locator") or "").strip().upper())
    qrz = property(lambda s: str(s.get("qrz") or "").strip().upper())

    def metres(self, key):
        try:
            return max(0.0, min(3000.0, float(self.get(key, 10))))
        except (TypeError, ValueError):
            return 10.0

    def ends(self):
        try:
            return tropo.loc_to_ll(self.mine), tropo.loc_to_ll(self.loc)
        except ValueError:
            return None

    def near(self):
        """v0.77.0: same locator or very close: nothing to compute, NearView instead."""
        return tropo.near(self.mine, self.loc) if self.ends() else None

    def why(self):
        return T("Write your locator") if not tropo.loc_ok(self.mine) else T("Write the locator of the correspondent")

    def key(self, mhz):
        return self.mine, self.loc, self.metres("link_h1"), self.metres("link_h2"), round(mhz, 0 if mhz > 100 else 1)

    def profile(self, mhz):
        """Runs in the worker thread."""
        k, e = self.key(mhz), self.ends()
        if k not in CACHE or not CACHE[k]["known"]:
            if len(CACHE) > 12:
                CACHE.clear()
            CACHE[k] = L.profile(e[0], e[1], k[2], k[3], max(mhz, .1), TILES)
        return CACHE[k]


class ProfileView(W.QWidget):
    """Terrain on the 4/3 Earth, line of sight, first Fresnel zone in true scale, the worst obstacle."""

    def __init__(self, small=False, parent=None):
        super().__init__(parent)
        self.pr, self.note, self.small = None, "", small
        self.names = ("", "")
        self.setMinimumSize(200, 80)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def set_profile(self, pr, note="", names=("", "")):
        self.pr, self.note, self.names = pr, note, names
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        px = 11 if self.small else 14
        p.setFont(font(px))
        pr = self.pr
        if pr is not None and pr["km"] > L.MAX_3D_KM:
            pr, self.note = None, T("Path over {k:.0f} km: ionosphere or Moon, no terrain profile").format(k=L.MAX_3D_KM)
        if pr is None:
            p.setPen(QtGui.QColor(MUTED))
            p.drawText(self.rect().adjusted(8, 8, -8, -8), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.note)
            p.end()
            return
        left, right, top, bottom = (40, 10, 20, 20) if self.small else (62, 18, 28, 26)
        d, earth = pr["d"], pr["ground"] + pr["bulge"]
        hi = float(max(earth.max(), (pr["los"] + pr["f1"]).max()))
        lo = float(min(0.0, earth.min(), (pr["los"] - pr["f1"]).min()))
        hi, lo = hi + (hi - lo) * .12 + 5, lo - (hi - lo) * .02
        x = left + d / pr["km"] * (w - left - right)

        def y(v):
            return top + (hi - np.asarray(v, float)) / (hi - lo) * (h - top - bottom)
        step = tropo_step((hi - lo) / 4)
        p.setPen(QtGui.QPen(QtGui.QColor("#16283a"), 1))
        for k in range(math.ceil(lo / step), int(hi // step) + 1):
            yy = float(y(k * step))
            p.setPen(QtGui.QPen(QtGui.QColor("#16283a"), 1))
            p.drawLine(QtCore.QPointF(left, yy), QtCore.QPointF(w - right, yy))
            p.setPen(QtGui.QColor(MUTED))
            p.drawText(QtCore.QRectF(0, yy - 9, left - 5, 18), QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, f"{k * step:.0f} m")
        ground = np.concatenate([np.stack([x, y(earth)], 1), [[x[-1], h - bottom], [x[0], h - bottom]]])
        g = QtGui.QLinearGradient(0, top, 0, h - bottom)
        g.setColorAt(0, QtGui.QColor("#7a6a4a"))
        g.setColorAt(.5, QtGui.QColor("#3f5a34"))
        g.setColorAt(1, QtGui.QColor("#16301f"))
        p.setPen(QtGui.QPen(QtGui.QColor("#a8b98a"), 1.2))
        p.setBrush(g)
        p.drawPolygon(poly(ground))
        fres = np.concatenate([np.stack([x, y(pr["los"] + pr["f1"])], 1), np.stack([x, y(pr["los"] - pr["f1"])], 1)[::-1]])
        p.setPen(QtGui.QPen(QtGui.QColor(46, 200, 255, 190), 1.2))
        p.setBrush(QtGui.QColor(46, 200, 255, 60))
        p.drawPolygon(poly(fres))
        p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 1.4, QtCore.Qt.DashLine))
        p.drawLine(QtCore.QPointF(x[0], float(y(pr["los"][0]))), QtCore.QPointF(x[-1], float(y(pr["los"][-1]))))
        p.setBrush(QtCore.Qt.NoBrush)
        col = QtGui.QColor(STATE[pr["state"]][0])
        if pr["state"] != "clear":
            i = int(np.argmin(np.abs(d - pr["worst_km"])))
            a, b = QtCore.QPointF(x[i], float(y(earth[i]))), QtCore.QPointF(x[i], float(y(pr["los"][i])))
            p.setPen(QtGui.QPen(col, 2))
            p.drawLine(a, b)
            p.drawEllipse(a, 5, 5)
        for i, name, al in ((0, self.names[0], QtCore.Qt.AlignLeft), (-1, self.names[1], QtCore.Qt.AlignRight)):
            c = QtCore.QPointF(x[i], float(y(pr["los"][i])))
            p.setPen(QtGui.QPen(QtGui.QColor(YELLOW), 2))
            p.drawLine(QtCore.QPointF(x[i], float(y(earth[i]))), c)
            p.setBrush(QtGui.QColor(YELLOW))
            p.drawEllipse(c, 3.5, 3.5)
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawText(QtCore.QRectF(x[i] + 5 if i == 0 else x[i] - 205, c.y() - 22, 200, 18), al, name)
        p.setPen(QtGui.QColor(MUTED))
        ks = tropo_step(pr["km"] / (4 if self.small else 8))
        for k in range(int(pr["km"] // ks) + 1):
            xx = left + k * ks / pr["km"] * (w - left - right)
            if xx < w - right - 30:
                p.drawText(QtCore.QRectF(xx - 40 if k else left - 8, h - bottom + 3, 80, 18),
                           QtCore.Qt.AlignHCenter if k else QtCore.Qt.AlignLeft, f"{k * ks:g} km")
        p.setFont(font(px, True))
        p.setPen(col)
        p.drawText(QtCore.QRectF(left, 3, w - left - right, 20), QtCore.Qt.AlignLeft,
                   p.fontMetrics().elidedText(T(STATE[pr["state"]][1]) + ("" if pr["known"] else " · " + T("heights not available")),
                                              QtCore.Qt.ElideRight, int(w - left - right)))
        p.end()


def tropo_step(want):
    e = 10.0 ** math.floor(math.log10(max(want, 1e-6)))
    return next(k * e for k in (1, 2, 5, 10) if k * e >= want * (1 - 1e-9))


def draw_tower(p, x, base, hgt, kind, towards=1, steel="#20262e"):
    """Lattice mast with the antenna (yagi, prime focus or offset dish) pointed to the right (towards = 1) or the left."""
    p.save()
    p.translate(x, base)
    s = hgt
    pen = QtGui.QPen(QtGui.QColor(steel), max(1.0, s / 45))
    p.setPen(pen)
    a, b = .11 * s, .035 * s
    n = 7
    for k in range(n):
        y0, y1 = -s * k / n, -s * (k + 1) / n
        w0, w1 = a + (b - a) * k / n, a + (b - a) * (k + 1) / n
        for q0, q1 in (((-w0, y0), (-w1, y1)), ((w0, y0), (w1, y1)), ((-w0, y0), (w1, y1)), ((w0, y0), (-w1, y1)), ((-w1, y1), (w1, y1))):
            p.drawLine(QtCore.QPointF(*q0), QtCore.QPointF(*q1))
    p.setPen(QtGui.QPen(QtGui.QColor("#aeb8c2"), max(.6, s / 130)))
    p.drawLine(QtCore.QPointF(-a, 0), QtCore.QPointF(-b, -s))
    p.translate(0, -s)
    p.scale(towards, 1)
    if kind == "yagi":
        p.rotate(-14)
        p.setPen(QtGui.QPen(QtGui.QColor("#e8edf2"), max(1.2, s / 45)))
        p.drawLine(QtCore.QPointF(-.16 * s, 0), QtCore.QPointF(.42 * s, 0))
        p.setPen(QtGui.QPen(QtGui.QColor("#c8d2dc"), max(1.0, s / 70)))
        for k in range(7):
            l, xx = (.17 - .012 * k) * s, (-.16 + .095 * k) * s
            p.drawLine(QtCore.QPointF(xx - l * .25, -l), QtCore.QPointF(xx + l * .25, l))
    else:
        p.rotate(-14)
        p.setPen(QtGui.QPen(QtGui.QColor("#5b6670"), max(1.0, s / 90)))
        g = QtGui.QRadialGradient(QtCore.QPointF(.03 * s, -.06 * s), .3 * s)
        g.setColorAt(0, QtGui.QColor("#ffffff"))
        g.setColorAt(1, QtGui.QColor("#98a4b0"))
        p.setBrush(g)
        p.drawEllipse(QtCore.QPointF(0, 0), .10 * s, .20 * s)
        feed = QtCore.QPointF(.24 * s, 0) if kind == "prime" else QtCore.QPointF(.22 * s, .17 * s)
        for dy in ((-.19, .19) if kind == "prime" else (.19,)):
            p.drawLine(QtCore.QPointF(.02 * s, dy * s), feed)
        p.setBrush(QtGui.QColor("#d8a030"))
        p.drawEllipse(feed, .022 * s, .022 * s)
    p.restore()


class LandscapeView(W.QWidget):
    """The real landscape (computed once for the size) with the beam animated over it."""
    PERIOD_S = 3.6

    def __init__(self, st, parent=None):
        super().__init__(parent)
        self.st = st
        self.pix, self.beam, self.arcs, self.note = None, None, [], ""
        self.pr, self.key, self.credit, self.world = None, None, "", None
        self.setMinimumSize(320, 200)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.job = Job(self.landed, self)
        self.wait = QtCore.QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.setInterval(350)
        self.wait.timeout.connect(self.compute)
        self.anim = QtCore.QTimer(self)
        self.anim.setInterval(50)
        self.anim.timeout.connect(self.update)

    def showEvent(self, e):
        super().showEvent(e)
        self.anim.start()
        self.wait.start()

    def hideEvent(self, e):
        self.anim.stop()
        super().hideEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.wait.start()

    def set_profile(self, pr, note=""):
        self.pr = pr
        if pr is None:
            self.pix = self.beam = self.key = self.world = None
            self.note = note
            self.job.n += 1
            self.update()
        else:
            self.compute()

    def compute(self):
        ends = self.st.ends()
        if self.pr is None or ends is None or not self.isVisible() or self.width() < 50:
            return
        pr = self.pr
        w = min(1280, self.width())
        h = max(120, int(w * self.height() / self.width()))
        key = (self.st.mine, self.st.loc, w, h, pr["known"])
        if key == self.key:
            return
        self.key = key
        if pr["km"] > L.MAX_3D_KM:
            self.world, self.pix, self.beam = ends, None, None
            self.update()
            return
        self.world = None
        self.note = T("Reading the terrain between the two stations…")
        g = pr["ground"]
        self.job.start(lambda: self.build(ends, w, h, (float(g[0]), float(g[-1]), float(g[:80].max()))))
        self.update()

    def build(self, ends, w, h, heights):
        before = TILES.missing
        img, cam = L.landscape(ends[0], ends[1], w, h, TILES, heights)
        img = np.ascontiguousarray(img)
        q = QtGui.QImage(img.data, w, h, w * 3, QtGui.QImage.Format_RGB888).copy()
        beam = L.Beam(cam, heights[0], heights[1], .20 * h, .075 * h)
        return q, beam, [poly(beam.ring(t)) for t in np.linspace(.02, .98, 72)], TILES.missing > before + 6, cam.exag, h

    def landed(self, r):
        if isinstance(r, Exception):
            self.note, self.key = f"{type(r).__name__}: {r}", None
        else:
            img, self.beam, self.arcs, missing, exag, self.img_h = r
            self.pix = QtGui.QPixmap.fromImage(img)
            self.credit = T("Fresnel zone enlarged") + (f" · {T('heights')} x{exag:.1f}" if exag > 1.05 else "") + " · " + \
                (T("some map tiles missing: no internet?") if missing else L.MT.ESRI_CREDIT)
        self.update()

    def label(self, p, x, y, text, col, px):
        p.setFont(font(px, True))
        w = p.fontMetrics().horizontalAdvance(text) + 16
        x = min(max(4, x - w / 2), self.width() - w - 4)
        r = QtCore.QRectF(x, max(4, y), w, px + 12)
        p.setPen(QtGui.QPen(QtGui.QColor(col), 1.2))
        p.setBrush(QtGui.QColor(5, 11, 18, 205))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QtGui.QColor(col))
        p.drawText(r, QtCore.Qt.AlignCenter, text)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QtGui.QColor(BG))
        w, h = self.width(), self.height()
        if self.world is not None:
            self.paint_world(p)
            p.end()
            return
        if self.pix is None or self.beam is None:
            p.setPen(QtGui.QColor(MUTED))
            p.setFont(font(20))
            p.drawText(self.rect().adjusted(20, 20, -20, -20), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.note)
            p.end()
            return
        p.drawPixmap(self.rect(), self.pix)
        k = w / self.pix.width()
        p.save()
        p.scale(k, h / self.pix.height())
        b = self.beam
        fa, fb = b.foot
        draw_tower(p, fb[0], fb[1], .075 * self.img_h, "prime", -1)
        x0, x1 = b.axis[0][0], b.axis[-1][0]
        g = QtGui.QLinearGradient(x0, 0, x1, 0)
        g.setColorAt(0, QtGui.QColor(40, 215, 245, 130))
        g.setColorAt(1, QtGui.QColor(90, 225, 250, 70))
        p.setPen(QtGui.QPen(QtGui.QColor(130, 240, 255, 190), 1.4))
        p.setBrush(g)
        p.drawPolygon(poly(b.outline))
        p.setBrush(QtCore.Qt.NoBrush)
        t = time.monotonic() / self.PERIOD_S
        n = len(self.arcs)
        for j in range(3):
            f = (t + j / 3) % 1
            a = int(230 * min(1, 5 * f, 5 * (1 - f)))
            for back, fade, pw in ((0, 1.0, 2.2), (2, .5, 1.4), (4, .25, 1.0)):
                i = int(f * n) - back
                if 0 <= i < n:
                    p.setPen(QtGui.QPen(QtGui.QColor(190, 250, 255, int(a * fade)), pw))
                    p.drawPolyline(self.arcs[i])
        p.setPen(QtGui.QPen(QtGui.QColor(200, 255, 255, 90), 6))
        p.drawPolyline(poly(b.axis))
        p.setPen(QtGui.QPen(QtGui.QColor(225, 255, 255), 2))
        p.drawPolyline(poly(b.axis))
        draw_tower(p, fa[0], fa[1], .20 * self.img_h, str(self.st.get("link_antenna", "yagi")))
        p.restore()
        ky = h / self.pix.height()
        px = max(12, min(22, h // 30))
        self.label(p, fa[0] * k, min(fa[1] * ky + 8, h - 2 * px - 34), " ".join(x for x in (self.st.qrz, self.st.mine) if x), YELLOW, px)
        self.label(p, fb[0] * k, fb[1] * ky + 6, " ".join(x for x in (self.st.call, self.st.loc) if x), YELLOW, px)
        m = b.axis[len(b.axis) // 2]
        self.label(p, m[0] * k, min(q[1] for q in b.outline.tolist()) * ky - px - 22, f"{self.pr['km']:.0f} km · AZ {self.pr['az']:.1f}°", CYAN, px)
        p.setFont(font(11))
        p.setPen(QtGui.QColor(230, 238, 245, 210))
        p.drawText(QtCore.QRectF(8, h - 18, w - 16, 16), QtCore.Qt.AlignRight,
                   p.fontMetrics().elidedText(self.credit, QtCore.Qt.ElideRight, w - 16))
        p.end()

    def paint_world(self, p):
        """Very long path (HF): the world map with the great circle and the wave that runs along it."""
        import rotator_view as RV
        w, h = self.width(), self.height()
        mw = min(w, 2 * h)
        r = QtCore.QRectF((w - mw) / 2, (h - mw / 2) / 2, mw, mw / 2)
        if not hasattr(self, "wpix"):
            self.wpix = QtGui.QPixmap(RV.MAP_FILES["dark"])
        p.drawPixmap(r, self.wpix, QtCore.QRectF(self.wpix.rect()))
        pr = self.pr
        pts = [RV.WorldMap.xy(r, a, b) for a, b in zip(pr["lat"].tolist(), pr["lon"].tolist())]
        head = int(time.monotonic() / self.PERIOD_S % 1 * len(pts))
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            if abs(a.x() - b.x()) < mw / 2:
                near = max(0.0, 1 - ((head - i) % len(pts)) / 60)
                p.setPen(QtGui.QPen(QtGui.QColor(46, 200, 255, int(120 + 135 * near)), 2 + 3 * near))
                p.drawLine(a, b)
        for q, name in ((pts[0], self.st.qrz or self.st.mine), (pts[-1], self.st.call or self.st.loc)):
            p.setBrush(QtGui.QColor(YELLOW))
            p.setPen(QtCore.Qt.NoPen)
            p.drawEllipse(q, 5, 5)
            self.label(p, q.x(), q.y() + 8, name, YELLOW, 14)
        self.label(p, w / 2, 8, f"{pr['km']:.0f} km · AZ {pr['az']:.1f}°", CYAN, 18)


class NearView(W.QWidget):
    """v0.77.0 (the user, 31/12): splash screen for two stations in the same locator, or very close. Drawn, not a map: the
    night is painted once for the size, only the waves between the two antennas move."""
    PERIOD_S = 2.8

    def __init__(self, st, parent=None):
        super().__init__(parent)
        self.st, self.near, self.back = st, None, None
        self.setMinimumSize(320, 200)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.anim = QtCore.QTimer(self)
        self.anim.setInterval(50)
        self.anim.timeout.connect(self.update)

    def showEvent(self, e):
        super().showEvent(e)
        self.anim.start()

    def hideEvent(self, e):
        self.anim.stop()
        super().hideEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.back = None

    def set_near(self, near):
        self.near, self.back = near, None
        self.update()

    def texts(self):
        n = self.near
        return (T("SAME LOCATOR") if n["same"] else T("STATIONS VERY CLOSE"), T("Less than {k} km apart").format(k=n["km"]),
                T("The locators do not give the direction: point the antenna by eye or by the signal.") +
                (" " + T("With 8-character locators the path can be computed.") if n["chars"] < 8 else ""))

    def places(self):
        """(x of A, x of B, ground, height of the masts)"""
        w, h = self.width(), self.height()
        return .25 * w, .75 * w, .80 * h, min(.30 * h, .22 * w)

    def paint_back(self):
        w, h = self.width(), self.height()
        pix = QtGui.QPixmap(w, h)
        p = QtGui.QPainter(pix)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        xa, xb, base, mast = self.places()
        g = QtGui.QLinearGradient(0, 0, 0, base)
        for at, c in ((0, "#040916"), (.55, "#0a1f45"), (.85, "#1d4c86"), (1, "#3f7fb8")):
            g.setColorAt(at, QtGui.QColor(c))
        p.fillRect(self.rect(), g)
        rnd = np.random.default_rng(7)
        p.setPen(QtCore.Qt.NoPen)
        for x, y, r in rnd.random((170, 3)).tolist():
            p.setBrush(QtGui.QColor(225, 238, 255, int(40 + 170 * r * (1 - y))))
            s = .5 + 1.1 * r
            p.drawEllipse(QtCore.QPointF(x * w, y * .62 * h), s, s)
        t = np.linspace(0, 1, 160)
        for col, lift, amp, k in (("#12305a", .115, .040, 2.3), ("#0c2140", .060, .026, 3.7), ("#071326", .0, .010, 5.1)):
            y = base - h * (lift + amp * (np.sin(k * 2 * np.pi * t + k) + .5 * np.sin(2.7 * k * 2 * np.pi * t)))
            p.setBrush(QtGui.QColor(col))
            p.drawPolygon(poly(np.concatenate([np.stack([t * w, y], 1), [[w, h], [0, h]]])))
        p.setBrush(QtGui.QColor("#071326"))
        p.drawRect(QtCore.QRectF(0, base, w, h - base))
        for i, (u, s) in enumerate(((.345, .9), (.395, .7), (.445, 1.0), (.50, .75), (.55, .95), (.605, .7), (.65, .85))):
            a, x, y = s * .13 * mast, u * w, base + .012 * h                     # the houses between the two
            p.setBrush(QtGui.QColor("#0d1d35"))
            p.drawRect(QtCore.QRectF(x - a, y - 1.2 * a, 2 * a, 1.2 * a))
            p.setBrush(QtGui.QColor("#142a4a"))
            p.drawPolygon(poly([[x - 1.25 * a, y - 1.2 * a], [x, y - 2.1 * a], [x + 1.25 * a, y - 1.2 * a]]))
            p.setBrush(QtGui.QColor(255, 201, 60, 215 if i % 3 else 110))
            for dx in (-.55, .2):
                p.drawRect(QtCore.QRectF(x + dx * a, y - .85 * a, .35 * a, .4 * a))
        kind = str(self.st.get("link_antenna", "yagi"))
        draw_tower(p, xa, base + .015 * h, mast, kind, 1, "#8fa3b8")
        draw_tower(p, xb, base + .015 * h, mast, kind, -1, "#8fa3b8")
        title, km, hint = self.texts()
        px = self.fit(title, .066 * h, .86 * w)
        self.line(p, .075 * h, px, title, YELLOW, True)
        y = .075 * h + 1.45 * px
        kx = self.fit(km, .040 * h, .86 * w)
        self.line(p, y, kx, km, CYAN, True)
        p.setFont(font(max(13, min(20, .024 * h))))
        p.setPen(QtGui.QColor(TEXT))
        p.drawText(QtCore.QRectF(.10 * w, y + 1.7 * kx, .80 * w, .16 * h),
                   QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop | QtCore.Qt.TextWordWrap, hint)
        lp = max(12, min(22, h // 38))
        for x, name in ((xa, (self.st.qrz, self.st.mine)), (xb, (self.st.call, self.st.loc))):
            LandscapeView.label(self, p, x, base + .045 * h, " ".join(v for v in name if v), YELLOW, lp)
        p.end()
        return pix

    @staticmethod
    def fit(text, px, w):
        while px > 12 and QtGui.QFontMetrics(font(px, True)).horizontalAdvance(text) > w:
            px -= 1
        return px

    def line(self, p, y, px, text, col, bold):
        p.setFont(font(px, bold))
        p.setPen(QtGui.QColor(col))
        p.drawText(QtCore.QRectF(0, y, self.width(), 1.4 * px), QtCore.Qt.AlignCenter, text)

    def paintEvent(self, _e):
        if self.near is None:
            return
        if self.back is None:
            self.back = self.paint_back()
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.drawPixmap(0, 0, self.back)
        xa, xb, base, mast = self.places()
        y, reach = base + .015 * self.height() - mast, .92 * (xb - xa)
        t = time.monotonic() / self.PERIOD_S
        p.setBrush(QtCore.Qt.NoBrush)
        for x, start, col, shift in ((xa, -28, CYAN, 0), (xb, 152, GREEN, .5)):  # arcs towards the other station
            for j in range(4):
                f = (t + shift + j / 4) % 1
                r = (.06 + .94 * f) * reach
                c = QtGui.QColor(col)
                c.setAlpha(int(215 * min(1, 8 * f) * (1 - f) ** 1.3))
                p.setPen(QtGui.QPen(c, 1.5 + 2 * (1 - f), QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
                p.drawArc(QtCore.QRectF(x - r, y - r, 2 * r, 2 * r), start * 16, 56 * 16)
        p.end()


def near_rows(near, mhz):
    """The only true figures without a path: the upper limits."""
    fspl = 32.45 + 20 * math.log10(near["km"]) + 20 * math.log10(max(mhz, .1))
    return [(T("Distance"), f"< {near['km']} km"), (T("Azimuth"), "—"), (T("Frequency"), f"{mhz:.3f} MHz"),
            (T("Free-space loss"), f"< {fspl:.1f} dB")]


def path_rows(pr):
    rows = [(T("Distance"), f"{pr['km']:.1f} km"), (T("Azimuth"), f"{pr['az']:.1f}°"),
            (T("Frequency"), f"{pr['mhz']:.3f} MHz"),
            (T("Fresnel zone, middle"), f"{pr['f1_mid']:.1f} m"), (T("Free-space loss"), f"{pr['fspl']:.1f} dB")]
    if pr["km"] <= L.MAX_3D_KM:
        rows.append((T("Earth bulge (4/3)"), f"{pr['bulge_mid']:.0f} m"))
    if pr["known"] and pr["state"] != "clear" and pr["km"] <= L.MAX_3D_KM:
        rows.append((T("Worst obstacle"), f"{pr['worst_km']:.0f} km · {pr['worst_ground']:.0f} m"))
        if pr["km"] < 150:                               # beyond, one knife-edge says nothing about a tropo path
            rows.append((T("Obstacle loss (estimate)"), f"~{pr['knife']:.0f} dB"))
    return rows


def html(rows, px=15):
    from html import escape
    return f"<table cellspacing=2 style='font-size:{px}px'>" + "".join(
        f"<tr><td style='color:{MUTED};padding-right:12px'>{escape(str(k))}</td><td><b>{escape(str(v))}</b></td></tr>"
        for k, v in rows if v not in (None, "")) + "</table>"


class StationEdit(W.QWidget):
    """Call and locator of the correspondent, QRZ.com key; `changed` after a valid change, `info` with the QRZ.com data."""
    changed = QtCore.pyqtSignal()
    info = QtCore.pyqtSignal(object)
    _done = QtCore.pyqtSignal(str, object)
    CLIENT, KNOWN = None, {}                             # one QRZ.com session, answers of this run

    def __init__(self, st, parent=None):
        super().__init__(parent)
        self.st = st
        row = W.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.call, self.loc = W.QLineEdit(st.call), W.QLineEdit(st.loc)
        self.call.setPlaceholderText(T("Call"))
        self.loc.setPlaceholderText(T("Locator"))
        self.call.setMaxLength(16)
        self.loc.setMaxLength(8)
        self.qrz = W.QPushButton("QRZ.com")
        self.qrz.setToolTip(T("Looks up the call on QRZ.com (your account in Settings > QRZ.com) and fills his locator"))
        for w, s in ((self.call, 3), (self.loc, 3), (self.qrz, 2)):
            row.addWidget(w, s)
        self.call.editingFinished.connect(self.call_done)
        self.loc.editingFinished.connect(self.loc_done)
        self.qrz.clicked.connect(lambda: self.lookup())
        self._done.connect(self.answer)

    def reload(self):
        for w, v in ((self.call, self.st.call), (self.loc, self.st.loc)):
            if not w.hasFocus() and w.text() != v:
                w.setText(v)

    def call_done(self):
        c = self.call.text().strip().upper()
        self.call.setText(c)
        if c != self.st.call:
            self.st.put("tropo_call", c)
            self.lookup(auto=True)
            self.changed.emit()

    def loc_done(self):
        v = self.loc.text().strip().upper()
        self.loc.setText(v)
        if v != self.st.loc and (not v or tropo.loc_ok(v)):
            self.st.put("tropo_loc", v)
            self.changed.emit()

    def lookup(self, auto=False):
        """auto: silent without a QRZ.com account, and an answer already received is used again."""
        import qrz_lookup
        c = self.call.text().strip().upper()
        if not c:
            self.info.emit(None)
            return
        if c in self.KNOWN:
            self.answer(c, self.KNOWN[c], fill=not auto or not self.st.loc)
            return
        user, pw = qrz_lookup.load_account()
        if auto and not (user and pw):
            self.info.emit(None)
            return
        self.info.emit("QRZ.com: " + T("looking up") + f" {c}…")

        def work():
            try:
                cls = StationEdit
                if cls.CLIENT is None or cls.CLIENT.user != user:
                    cls.CLIENT = qrz_lookup.Client(user, pw)
                r = cls.CLIENT.lookup(c)
            except Exception as e:                       # noqa: BLE001 - shown to the user
                r = str(e)
            if alive(self):
                self._done.emit(c, r)
        threading.Thread(target=work, daemon=True, name="qrz").start()

    def answer(self, c, r, fill=True):
        if c != self.call.text().strip().upper():
            return                                       # another call was written meanwhile
        if isinstance(r, dict):
            self.KNOWN[c] = r
            grid = str(r.get("grid", "")).upper()
            if fill and tropo.loc_ok(grid) and grid != self.st.loc:
                self.loc.setText(grid)
                self.st.put("tropo_loc", grid)
                self.changed.emit()
        self.info.emit(r)


class Photo(W.QLabel):
    """Picture of the station from QRZ.com (https only, 6 MB at most)."""
    got = QtCore.pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.url, self.pix = "", None
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.setMinimumSize(120, 90)
        self.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Ignored)
        self.got.connect(self.show_data)

    def set_url(self, url):
        url = url if str(url or "").startswith("https://") else ""
        if url == self.url:
            return
        self.url, self.pix = url, None
        self.setVisible(False)
        if not url:
            return

        def work():
            import urllib.request
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Pd4Pdx-Desktop"})
                with urllib.request.urlopen(req, timeout=12) as r:
                    data = r.read(6_000_001)
            except Exception:                            # noqa: BLE001 - no picture
                return
            if len(data) <= 6_000_000 and alive(self):
                self.got.emit(url, data)
        threading.Thread(target=work, daemon=True, name="qrz-photo").start()

    def show_data(self, url, data):
        pix = QtGui.QPixmap()
        if url == self.url and pix.loadFromData(data):
            self.pix = pix
            self.setVisible(True)
            self.update()

    def paintEvent(self, _e):
        if self.pix is None:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        s = self.pix.size().scaled(self.size(), QtCore.Qt.KeepAspectRatio)
        p.drawPixmap(QtCore.QRect((self.width() - s.width()) // 2, 0, s.width(), s.height()), self.pix)
        p.end()


class LinkPage(W.QWidget):
    """GROUND STATION page of the ROTATOR window. sat_window owns the rotator."""

    def __init__(self, sat_window, store=None, parent=None):
        super().__init__(parent)
        self.sw, self.st = sat_window, Station(store)
        self.pr, self.key, self.qrz = None, None, None
        self.setObjectName("linkPage")
        self.setStyleSheet(f"QWidget#linkPage {{ background: {BG}; }} QLabel {{ color: {TEXT}; background: transparent; }}")
        lay = W.QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(12)
        left = W.QVBoxLayout()
        self.view, self.prof = LandscapeView(self.st), ProfileView()
        left.addWidget(self.view, 66)
        left.addWidget(self.prof, 30)
        self.close_by = NearView(self.st)
        self.close_by.hide()
        left.addWidget(self.close_by, 96)
        self.src = W.QLabel(T("Heights at the centre of the locators, 4/3 Earth: an estimate") + " · " + L.TERRAIN_CREDIT)
        self.src.setFont(font(11))
        self.src.setStyleSheet(f"color: {MUTED}")
        self.src.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        left.addWidget(self.src)
        lay.addLayout(left, 68)
        side = W.QVBoxLayout()
        side.setSpacing(8)
        self.edit = StationEdit(self.st)
        for w in (self.edit.call, self.edit.loc):
            w.setFont(font(20, True))
        self.edit.changed.connect(self.reload)
        self.edit.info.connect(self.show_info)
        side.addWidget(self.edit)
        self.name = W.QLabel("")
        self.name.setFont(font(22, True))
        self.name.setStyleSheet(f"color: {YELLOW}")
        self.name.setWordWrap(True)
        side.addWidget(self.name)
        self.photo = Photo()
        self.photo.hide()
        side.addWidget(self.photo, 5)
        self.who = W.QLabel("")
        self.who.setTextFormat(QtCore.Qt.RichText)
        self.who.setWordWrap(True)
        self.who.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        side.addWidget(self.who)
        self.data = W.QLabel("")
        self.data.setTextFormat(QtCore.Qt.RichText)
        side.addWidget(self.data)
        form = W.QGridLayout()
        self.ant = W.QComboBox()
        for k, t in ANTENNAS:
            self.ant.addItem(T(t), k)
        self.ant.setCurrentIndex(max(0, self.ant.findData(str(self.st.get("link_antenna", "yagi")))))
        self.ant.currentIndexChanged.connect(lambda _i: (self.st.put("link_antenna", self.ant.currentData()), self.view.update(),
                                                         self.close_by.set_near(self.close_by.near)))
        self.h1, self.h2 = W.QSpinBox(), W.QSpinBox()
        for i, (w, k, t) in enumerate(((self.ant, None, "My antenna"), (self.h1, "link_h1", "My height above ground"),
                                       (self.h2, "link_h2", "His height above ground"))):
            if k:
                w.setRange(0, 3000)
                w.setSuffix(" m")
                w.setValue(int(self.st.metres(k)))
                w.setKeyboardTracking(False)
                w.valueChanged.connect(lambda v, k=k: (self.st.put(k, v), self.reload()))
            form.addWidget(W.QLabel(T(t)), i, 0)
            form.addWidget(w, i, 1)
        side.addLayout(form)
        side.addStretch(1)
        self.rot = W.QLabel("")
        self.rot.setFont(font(20, True))
        self.rot.setWordWrap(True)
        side.addWidget(self.rot)
        keys = W.QHBoxLayout()
        self.goto_key, self.stop_key = W.QPushButton("GOTO"), W.QPushButton("STOP")
        self.conn_key = W.QPushButton(T("CONNECT ROTATOR"))
        self.stop_key.setStyleSheet("background:#a02020;color:white")
        self.goto_key.clicked.connect(self.goto)
        self.stop_key.clicked.connect(lambda: self.sw.rotor_stop())
        self.conn_key.clicked.connect(self.connect_rotor)
        for k in (self.goto_key, self.stop_key, self.conn_key):
            k.setMinimumHeight(42)
            keys.addWidget(k)
        side.addLayout(keys)
        lay.addLayout(side, 32)
        self.job = Job(self.computed, self)
        self.said = ""

    def mhz(self):
        f = getattr(self.sw, "link_mhz", None)
        try:
            return float(f()) or 145.0
        except (TypeError, ValueError, RuntimeError, AttributeError):
            return 145.0

    def title(self):
        return T("GROUND STATION") + "  /  " + (self.st.call or self.st.loc or "—")

    def reload(self):
        self.edit.reload()
        self.key = self.st.key(self.mhz())
        self.said = ""
        if self.qrz is None and self.st.call:
            self.qrz = ""
            self.edit.lookup(auto=True)
        near = self.st.near()
        for w in (self.view, self.prof, self.src):
            w.setVisible(near is None)
        self.close_by.setVisible(near is not None)
        self.close_by.set_near(near)
        if near is not None:
            self.pr = None
            self.job.n += 1
            self.view.set_profile(None)
            self.data.setText(html(near_rows(near, self.key[-1])))
        elif self.st.ends() is None:
            self.pr = None
            self.job.n += 1
            for w in (self.view, self.prof):
                w.set_profile(None, self.st.why())
            self.data.setText("")
        else:
            f = self.key[-1]
            self.job.start(lambda: self.st.profile(f))
        self.tick()

    def computed(self, r):
        if isinstance(r, Exception):
            self.prof.set_profile(None, f"{type(r).__name__}: {r}")
            return
        self.pr = r
        self.prof.set_profile(r, "", (self.st.qrz or self.st.mine, self.st.call or self.st.loc))
        self.view.set_profile(r)
        self.data.setText(html(path_rows(r)))
        self.tick()

    def show_info(self, r):
        d = r if isinstance(r, dict) else {}
        self.photo.set_url(d.get("image", ""))
        self.name.setText(" · ".join(x for x in (d.get("call"), d.get("name")) if x) or (r if isinstance(r, str) else ""))
        place = ", ".join(x for x in (" ".join(x for x in (d.get("zip"), d.get("qth")) if x), d.get("county"), d.get("state"), d.get("country")) if x)
        zones = " · ".join(f"{k} {d[v]}" for k, v in (("CQ", "cqzone"), ("ITU", "ituzone"), ("IOTA", "iota")) if d.get(v))
        qsl = " · ".join([n for n, k in (("LoTW", "lotw"), ("eQSL", "eqsl"), (T("by mail"), "mqsl")) if d.get(k) in ("1", "Y")] +
                         ([d["qsl"]] if d.get("qsl") else []))
        self.who.setText(html([(T("Address"), d.get("street")), ("QTH", place), (T("Locator"), d.get("grid")), (T("Zones"), zones),
                               (T("Licence"), d.get("class")), (T("Other calls"), d.get("aliases")), ("QSL", qsl),
                               ("E-mail", d.get("email")), ("Web", d.get("url"))], 14) if d else "")

    # --- rotator ------------------------------------------------------------------------------------------------------
    def connect_rotor(self):
        if self.sw.rot is None:
            self.sw.rconnect.setChecked(True)
        if self.sw.rot is None:
            self.window().open_settings()
        self.tick()

    def goto(self):
        if self.pr is None or self.sw.rot is None:
            return
        if getattr(self.sw, "tracking", None):
            self.said = T("The rotator is tracking {s}: stop the tracking first").format(s=self.sw.tracking)
        else:
            self.said = "" if self.sw.rotor_goto(round(self.pr["az"], 1), None) else str(getattr(self.sw.rot, "error", ""))
        self.tick()

    def tick(self):
        if self.key is not None and self.st.key(self.mhz()) != self.key:       # station or band changed elsewhere
            if self.st.call != self.edit.call.text() and not self.edit.call.hasFocus():
                self.qrz = None
            self.reload()
            return
        self.edit.reload()
        rot = self.sw.rot
        self.goto_key.setEnabled(rot is not None and self.pr is not None)
        self.stop_key.setEnabled(rot is not None)
        self.conn_key.setVisible(rot is None)
        if rot is None:
            text, col = T("ROTATOR not connected"), MUTED
        elif getattr(rot, "online", False) and rot.az is not None:
            e = (self.pr["az"] - rot.az + 180) % 360 - 180 if self.pr else None
            ok = e is not None and abs(e) < 3
            text = f"{T('ROTATOR')} AZ {rot.az:.1f}°" + ("" if e is None else " · " + T("on the station") if ok else
                                                        " · " + T("error {e:+.1f}°").format(e=e))
            col = GREEN if ok else CYAN
        else:
            text, col = str(getattr(rot, "error", "") or "…"), AMBER
        if self.close_by.near and rot is not None and getattr(rot, "online", False):
            text += " · " + T("Stations too close: no azimuth")
        self.rot.setText(self.said or text)
        self.rot.setStyleSheet(f"color: {AMBER if self.said else col}")


class LinkCard(W.QWidget):
    """In the SSTV / SSDV window: who we may be receiving on the ground, and the profile of the path."""

    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.st, self.mhz, self.key, self.pr = Station(store), 145.0, None, None
        self.near = None
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = StationEdit(self.st)
        self.edit.changed.connect(self.check)
        self.edit.info.connect(self.show_info)
        self.info = ""
        lay.addWidget(self.edit)
        self.prof = ProfileView(small=True)
        lay.addWidget(self.prof, 1)
        self.job = Job(self.computed, self)

    def set_frequency(self, mhz):
        self.mhz = mhz if mhz > 0 else 145.0
        self.check()

    def check(self):
        self.edit.reload()
        k = self.st.key(self.mhz)
        if k == self.key:
            return
        self.key = k
        self.near = self.st.near()
        if self.near is not None:
            self.pr = None
            self.job.n += 1
            self.prof.set_profile(None, (T("SAME LOCATOR") if self.near["same"] else T("STATIONS VERY CLOSE")) + "\n" +
                                  T("Less than {k} km apart").format(k=self.near["km"]))
        elif self.st.ends() is None:
            self.pr = None
            self.job.n += 1
            self.prof.set_profile(None, self.st.why())
        else:
            self.job.start(lambda f=self.mhz: self.st.profile(f))

    def computed(self, r):
        if isinstance(r, Exception):
            self.prof.set_profile(None, f"{type(r).__name__}: {r}")
            return
        self.pr = r
        self.prof.set_profile(r, "", (self.st.qrz or self.st.mine, self.st.call or self.st.loc))

    def show_info(self, r):
        self.info = r if isinstance(r, str) else " · ".join(x for x in (r.get("name"), r.get("qth"), r.get("country")) if x) if r else ""

    def rows(self):
        """Lines for the table of the source."""
        out = [(T("Ground station"), " · ".join(x for x in (self.st.call, self.st.loc) if x)), ("QRZ.com", self.info)]
        if self.near is not None:
            return out + [r for r in near_rows(self.near, self.mhz) if r[0] != T("Frequency")]
        return out + ([r for r in path_rows(self.pr) if r[0] != T("Frequency")] if self.pr is not None else [])
