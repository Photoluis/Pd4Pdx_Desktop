"""v0.61.0 (phase F, the user 30/12): RADIOSONDES window (Tools > Radiosondes).

Map with the sondes around the station (SondeHub online, every 30 s), their tracks, the station and a simple
landing estimate for the descending ones; list (serial, type, frequency, height, climb, distance / AZ / EL,
age, source); card of the chosen sonde with links to SondeHub and radiosondy.info; height profile.
LISTEN AND DECODE: the RX DSP MONITOR goes to the sonde frequency (FM, any receiver that reaches 400-406 MHz)
and our RS41 decoder (rs41.py) reads its IQ: the local frames join the map as "local" (green).
Nothing is ever sent to SondeHub. CPU: the decoder ~1 % of a core; the map is drawn only when something changes.
"""
import datetime
import math
import os
import threading
import time
import webbrowser

import numpy as np

from qt import QtCore, QtGui
from qt import QtWidgets as W

import rs41
import sondes as S
import tropo
from i18n import T

MAP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "maps", "world_dark_5400x2700.jpg")
REFRESH_MS = 30000
RADII = (100, 200, 300, 500, 800)
COLORS = {"RS41": "#4fc3ff", "M10": "#ffb020", "M20": "#ff8a3c", "DFM": "#c58bff", "RS92": "#7fd0ff",
          "IMS100": "#ff6fa8", "LMS6": "#c0c0c0"}


def color_of(s):
    t = (s.get("type") or "").upper().replace("-", "")
    for k, c in COLORS.items():
        if t.startswith(k):
            return c
    return "#e0e0e0"


def age_s(s):
    t = s.get("t")
    return (datetime.datetime.utcnow() - t).total_seconds() if t else 1e9


def fmt_age(sec):
    if sec >= 1e8:
        return "—"
    if sec < 90:
        return f"{int(sec)} s"
    if sec < 5400:
        return f"{int(sec // 60)} min"
    return f"{sec / 3600:.1f} h"


class SondeMap(W.QWidget):
    picked = QtCore.Signal(str)
    _img = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 300)
        self.lat0, self.lon0, self.span = 42.0, 12.5, 8.0           # span = degrees of longitude in the width
        self.home = None
        self.items = []
        self.sel = None
        self.drag = None
        self.setMouseTracking(False)

    @classmethod
    def image(cls):
        if cls._img is None:
            cls._img = QtGui.QImage(MAP_FILE) if os.path.exists(MAP_FILE) else QtGui.QImage()
        return cls._img

    def center_on(self, lat, lon, span=None):
        self.lat0, self.lon0 = lat, lon
        if span:
            self.span = span
        self.update()

    def scale(self):
        return self.width() / self.span                             # px per degree of longitude

    def xy(self, lat, lon):
        k = self.scale()
        kl = k / max(0.2, math.cos(math.radians(self.lat0)))           # local equidistant look
        return (QtCore.QPointF(self.width() / 2 + (lon - self.lon0) * k,
                               self.height() / 2 - (lat - self.lat0) * kl))

    def ll(self, x, y):
        k = self.scale()
        kl = k / max(0.2, math.cos(math.radians(self.lat0)))
        return self.lat0 - (y - self.height() / 2) / kl, self.lon0 + (x - self.width() / 2) / k

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QtGui.QColor("#06101a"))
        img = self.image()
        if not img.isNull():
            lat_t, lon_l = self.ll(0, 0)
            lat_b, lon_r = self.ll(self.width(), self.height())
            ppd = img.width() / 360.0
            src = QtCore.QRectF((lon_l + 180) * ppd, (90 - lat_t) * ppd, (lon_r - lon_l) * ppd, (lat_t - lat_b) * ppd)
            p.drawImage(QtCore.QRectF(self.rect()), img, src)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 30), 1))
        step = 1 if self.span <= 12 else 5 if self.span <= 60 else 15
        lat_t, lon_l = self.ll(0, 0)
        lat_b, lon_r = self.ll(self.width(), self.height())
        for lo in range(int(math.floor(lon_l / step)) * step, int(lon_r) + step, step):
            x = self.xy(0, lo).x()
            p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))
        for la in range(int(math.floor(lat_b / step)) * step, int(lat_t) + step, step):
            y = self.xy(la, 0).y()
            p.drawLine(QtCore.QPointF(0, y), QtCore.QPointF(self.width(), y))
        if self.home:
            h = self.xy(*self.home)
            p.setPen(QtGui.QPen(QtGui.QColor("#ffffff"), 2))
            p.setBrush(QtGui.QColor("#ffc93c"))
            p.drawRect(QtCore.QRectF(h.x() - 5, h.y() - 5, 10, 10))
        f = p.font()
        f.setPointSizeF(8.5)
        p.setFont(f)
        for s in self.items:
            col = QtGui.QColor(color_of(s))
            old = age_s(s) > S.STALE_S
            if old:
                col = QtGui.QColor("#8a8f96")
            chosen = s["serial"] == self.sel
            tr = s.get("track") or []
            if len(tr) > 1:
                path = QtGui.QPainterPath(self.xy(tr[0][1], tr[0][2]))
                for _t, la, lo, _a in tr[1:]:
                    path.lineTo(self.xy(la, lo))
                c2 = QtGui.QColor(col)
                c2.setAlpha(230 if chosen else 150)
                p.setPen(QtGui.QPen(c2, 2.4 if chosen else 1.4))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawPath(path)
            pt = self.xy(s["lat"], s["lon"])
            land = S.landing_estimate(s) if not old else None
            if land:
                q = self.xy(land[0], land[1])
                p.setPen(QtGui.QPen(QtGui.QColor("#ff5a5a"), 1.4, QtCore.Qt.DashLine))
                p.drawLine(pt, q)
                p.setPen(QtGui.QPen(QtGui.QColor("#ff5a5a"), 2.2))
                p.drawLine(QtCore.QPointF(q.x() - 5, q.y() - 5), QtCore.QPointF(q.x() + 5, q.y() + 5))
                p.drawLine(QtCore.QPointF(q.x() - 5, q.y() + 5), QtCore.QPointF(q.x() + 5, q.y() - 5))
            r = 7 if chosen else 5
            p.setPen(QtGui.QPen(QtGui.QColor("#ffffff" if chosen else "#0b1118"), 2 if chosen else 1))
            p.setBrush(QtGui.QColor("#38e07a") if "local" in s.get("src", ()) and not old else col)
            p.drawEllipse(pt, r, r)
            p.setPen(QtGui.QColor("#ffffff" if chosen else "#d8dee6"))
            p.drawText(pt + QtCore.QPointF(9, -3), f"{s['serial']}  {s['alt'] / 1000:.1f} km")
        p.setPen(QtGui.QColor("#9fb0c0"))
        km = self.span * 111.32 * math.cos(math.radians(self.lat0)) / self.width() * 120
        p.drawText(QtCore.QRectF(8, self.height() - 22, 260, 18), QtCore.Qt.AlignLeft,
                   T("120 px = {k:.0f} km · wheel = zoom · drag = move").format(k=km))
        p.end()

    def wheelEvent(self, e):
        k = 0.8 if e.angleDelta().y() > 0 else 1.25
        self.span = min(120.0, max(0.3, self.span * k))
        self.update()

    def mousePressEvent(self, e):
        self.drag = (e.position(), self.lat0, self.lon0, False)

    def mouseMoveEvent(self, e):
        if self.drag is None:
            return
        p0, la, lo, _m = self.drag
        d = e.position() - p0
        if abs(d.x()) + abs(d.y()) > 4:
            self.drag = (p0, la, lo, True)
            k = self.scale()
            kl = k / max(0.2, math.cos(math.radians(la)))
            self.lat0 = la + d.y() / kl
            self.lon0 = lo - d.x() / k
            self.update()

    def mouseReleaseEvent(self, e):
        moved = self.drag and self.drag[3]
        self.drag = None
        if moved:
            return
        best, bd = None, 18.0
        for s in self.items:
            q = self.xy(s["lat"], s["lon"])
            d = math.hypot(q.x() - e.position().x(), q.y() - e.position().y())
            if d < bd:
                best, bd = s["serial"], d
        if best:
            self.picked.emit(best)


class AltProfile(W.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.track = []

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#0b1118"))
        p.setPen(QtGui.QColor("#9fb0c0"))
        if len(self.track) < 2:
            p.drawText(self.rect(), QtCore.Qt.AlignCenter, T("Height profile: choose a sonde"))
            return
        t0, t1 = self.track[0][0], self.track[-1][0]
        dt = max(1.0, (t1 - t0).total_seconds())
        top = max(a for *_x, a in self.track) * 1.05 + 1
        w, h = self.width() - 50, self.height() - 26
        path = QtGui.QPainterPath()
        for i, (t, _la, _lo, a) in enumerate(self.track):
            q = QtCore.QPointF(44 + (t - t0).total_seconds() / dt * w, 8 + h - a / top * h)
            path.moveTo(q) if i == 0 else path.lineTo(q)
        for k in range(0, int(top / 1000) + 1, max(1, int(top / 1000 / 4) or 1)):
            y = 8 + h - k * 1000 / top * h
            p.setPen(QtGui.QColor(255, 255, 255, 30))
            p.drawLine(QtCore.QPointF(44, y), QtCore.QPointF(44 + w, y))
            p.setPen(QtGui.QColor("#9fb0c0"))
            p.drawText(QtCore.QRectF(0, y - 8, 40, 16), QtCore.Qt.AlignRight, f"{k} km")
        p.setPen(QtGui.QPen(QtGui.QColor("#4fc3ff"), 2))
        p.drawPath(path)
        p.setPen(QtGui.QColor("#9fb0c0"))
        p.drawText(QtCore.QRectF(44, self.height() - 16, w, 14), QtCore.Qt.AlignLeft, t0.strftime("%H:%M UTC"))
        p.drawText(QtCore.QRectF(44, self.height() - 16, w, 14), QtCore.Qt.AlignRight, t1.strftime("%H:%M UTC"))


class SondeWindow(W.QWidget):
    frames_in = QtCore.Signal()

    def __init__(self, main=None, parent=None, fetch=S._get):
        super().__init__(parent, QtCore.Qt.Window)
        self.main = main
        self.fetch = fetch
        self.store = getattr(main, "store", None) if main is not None else None
        self.setObjectName("sondeWin")
        self.setWindowTitle("Pd4Pdx Desktop · " + T("Radiosondes"))
        self.resize(1400, 860)
        self.setStyleSheet("QWidget#sondeWin{background:#070c14} QWidget#sondeWin QLabel{color:#dfe6ee} "
                           "QWidget#sondeWin QCheckBox{color:#dfe6ee}")
        self.data = S.Sondes()
        self.sel = None
        self.home = self.my_place()
        self.decoder = None
        self.dec_freq = 0.0
        lay = W.QVBoxLayout(self)
        head = W.QHBoxLayout()
        title = W.QLabel(T("RADIOSONDES"))
        title.setStyleSheet("font-size:20px;font-weight:bold;color:#ffc93c")
        head.addWidget(title)
        head.addSpacing(12)
        head.addWidget(W.QLabel(T("Radius")))
        self.radius = W.QComboBox()
        for r in RADII:
            self.radius.addItem(f"{r} km", r)
        self.radius.setCurrentIndex(max(0, self.radius.findData(int(self.setting("sonde_radius", 300)))))
        self.radius.currentIndexChanged.connect(self.radius_changed)
        head.addWidget(self.radius)
        self.auto = W.QCheckBox(T("SondeHub every 30 s"))
        self.auto.setChecked(str(self.setting("sonde_auto", "true")).lower() == "true")
        self.auto.toggled.connect(lambda v: self.save("sonde_auto", bool(v)))
        head.addWidget(self.auto)
        upd = W.QPushButton(T("Update now"))
        upd.clicked.connect(self.refresh)
        head.addWidget(upd)
        home = W.QPushButton(T("My station"))
        home.clicked.connect(self.center_home)
        head.addWidget(home)
        head.addSpacing(10)
        self.status = W.QLabel("")
        head.addWidget(self.status, 1)
        links = W.QLabel('<a style="color:#7cc4ff" href="https://sondehub.org/">SondeHub</a> · '
                         '<a style="color:#7cc4ff" href="https://radiosondy.info/">radiosondy.info</a>')
        links.setOpenExternalLinks(True)
        head.addWidget(links)
        lay.addLayout(head)
        split = W.QSplitter(QtCore.Qt.Horizontal)
        left = W.QWidget()
        ll = W.QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.map = SondeMap()
        self.map.home = self.home
        self.map.center_on(self.home[0], self.home[1], 2.2 * self.radius.currentData() / 111.0)
        self.map.picked.connect(self.choose)
        ll.addWidget(self.map, 1)
        self.profile = AltProfile()
        ll.addWidget(self.profile)
        split.addWidget(left)
        right = W.QWidget()
        rl = W.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.table = W.QTreeWidget()
        self.cols = ("Serial", "Type", "MHz", "Height m", "Climb m/s", "km", "AZ", "EL", "Age", "Source")
        self.table.setHeaderLabels([T(c) for c in self.cols])
        self.table.setRootIsDecorated(False)
        self.table.setSortingEnabled(True)
        self.table.itemClicked.connect(lambda it, _c: self.choose(it.data(0, QtCore.Qt.UserRole)))
        self.table.itemDoubleClicked.connect(lambda it, _c: self.listen(it.data(0, QtCore.Qt.UserRole)))
        rl.addWidget(self.table, 3)
        self.card = W.QLabel(T("Choose a sonde on the map or in the list. Double click = LISTEN AND DECODE."))
        self.card.setWordWrap(True)
        self.card.setTextFormat(QtCore.Qt.RichText)
        self.card.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.card.setStyleSheet("QLabel{background:#0b1118;border:1px solid #233142;padding:8px}")
        self.card.setMinimumHeight(190)
        rl.addWidget(self.card, 2)
        keys = W.QHBoxLayout()
        self.listen_key = W.QPushButton("📡 " + T("LISTEN AND DECODE"))
        self.listen_key.setToolTip(T("RX DSP MONITOR on the sonde frequency (FM) and our RS41 decoder on its IQ"))
        self.listen_key.clicked.connect(lambda: self.listen(self.sel))
        keys.addWidget(self.listen_key)
        self.stop_key = W.QPushButton("■ " + T("STOP DECODER"))
        self.stop_key.clicked.connect(self.stop_decoder)
        keys.addWidget(self.stop_key)
        tr = W.QPushButton(T("Whole track"))
        tr.clicked.connect(self.whole_track)
        keys.addWidget(tr)
        for name in ("SondeHub", "radiosondy.info"):
            b = W.QPushButton(name + " ↗")
            b.clicked.connect(lambda _c=False, n=name: self.open_page(n))
            keys.addWidget(b)
        rl.addLayout(keys)
        row2 = W.QHBoxLayout()
        row2.addWidget(W.QLabel(T("Decode a frequency")))
        self.freq = W.QDoubleSpinBox()
        self.freq.setDecimals(3)
        self.freq.setRange(*S.BAND_MHZ)
        self.freq.setSingleStep(0.01)
        self.freq.setSuffix(" MHz")
        self.freq.setValue(float(self.setting("sonde_freq", 403.0)))
        row2.addWidget(self.freq)
        go = W.QPushButton(T("Listen"))
        go.clicked.connect(lambda: self.listen(None, self.freq.value()))
        row2.addWidget(go)
        self.dec_state = W.QLabel("")
        row2.addWidget(self.dec_state, 1)
        rl.addLayout(row2)
        note = W.QLabel(T("Decoded here: Vaisala RS41 (position, height, speed, battery). M10, M20, DFM, iMS-100 "
                          "and the others: data from SondeHub. Temperature / humidity: from SondeHub."))
        note.setWordWrap(True)
        note.setStyleSheet("color:#8fa0b0")
        rl.addWidget(note)
        split.addWidget(right)
        split.setSizes([820, 560])
        lay.addWidget(split, 1)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.poll = QtCore.QTimer(self)
        self.poll.setInterval(1000)
        self.poll.timeout.connect(self.redraw)
        self.poll.start()
        self.dirty = True
        QtCore.QTimer.singleShot(0, self.refresh)

    # --- settings -----------------------------------------------------------------------------------------------
    def setting(self, key, default):
        if self.store is None:
            return default
        v = self.store.value(key, default)
        return default if v is None else v

    def save(self, key, value):
        if self.store is not None:
            self.store.setValue(key, value)

    def my_place(self):
        loc = str(self.setting("locator", "") or "")
        try:
            return tropo.loc_to_ll(loc)
        except ValueError:
            return (41.9, 12.5)

    # --- data ---------------------------------------------------------------------------------------------------
    def radius_changed(self):
        self.save("sonde_radius", int(self.radius.currentData()))
        self.map.center_on(self.home[0], self.home[1], 2.2 * self.radius.currentData() / 111.0)
        self.refresh()

    def center_home(self):
        self.map.center_on(self.home[0], self.home[1], 2.2 * self.radius.currentData() / 111.0)

    def tick(self):
        if self.auto.isChecked() and self.isVisible():
            self.refresh()

    def refresh(self):
        def done():
            self.dirty = True
        if self.data.refresh_async(self.home[0], self.home[1], self.radius.currentData(), get=self.fetch, done=done):
            self.status.setText(T("SondeHub: reading…"))

    def whole_track(self):
        if self.sel:
            self.data.track_async(self.sel, 6, get=self.fetch, done=lambda: setattr(self, "dirty", True))

    def open_page(self, name):
        if self.sel:
            webbrowser.open(S.page_links(self.sel)[name])

    def choose(self, serial):
        if not serial:
            return
        first = serial != self.sel
        self.sel = serial
        self.map.sel = serial
        s = self.data.get(serial)
        if s and first and len(s["track"]) < 3:
            self.whole_track()
        if s and s.get("frequency"):
            self.freq.setValue(float(s["frequency"]))
        self.dirty = True
        self.redraw()

    def card_html(self, s):
        km, az = S.distance_az(self.home[0], self.home[1], s["lat"], s["lon"])
        el = S.elevation(self.home[0], self.home[1], 0.0, s["lat"], s["lon"], s["alt"])
        maker, modul, here = S.type_info(s.get("type"))
        rows = [(T("Type"), f"{s.get('type', '?')} {s.get('subtype', '') if s.get('subtype') != s.get('type') else ''}"
                 f" · {maker} · {modul}" + ("" if here else " · " + T("data from SondeHub"))),
                (T("Frequency"), f"{float(s['frequency']):.3f} MHz" if s.get("frequency") else "—"),
                (T("Position"), f"{s['lat']:.5f}, {s['lon']:.5f} · {tropo.ll_to_loc(s['lat'], s['lon'])}"),
                (T("Height"), f"{s['alt']:.0f} m · " + T("max") + f" {s['max_alt']:.0f} m" +
                 (" · " + T("BURST, descending") if s.get("burst") else "")),
                (T("Climb / speed"), f"{s.get('vel_v', 0):+.1f} m/s · {s.get('vel_h', 0) * 3.6:.0f} km/h "
                 f"→ {s.get('heading', 0):.0f}°"),
                (T("From my station"), f"{km:.0f} km · AZ {az:.0f}° · EL {el:.1f}°")]
        if s.get("temp") is not None:
            rows.append((T("Temperature / humidity"), f"{s['temp']:.1f} °C · {s.get('humidity', 0):.0f} %"))
        if s.get("batt") is not None:
            rows.append((T("Battery"), f"{float(s['batt']):.1f} V"))
        land = S.landing_estimate(s)
        if land:
            lkm, laz = S.distance_az(self.home[0], self.home[1], land[0], land[1])
            rows.append((T("Landing (rough estimate)"), f"{land[0]:.4f}, {land[1]:.4f} · "
                         + T("in {m:.0f} min").format(m=land[2] / 60) + f" · {lkm:.0f} km AZ {laz:.0f}°"))
        rows.append((T("Last heard"), s["t"].strftime("%H:%M:%S UTC") + " · " + fmt_age(age_s(s)) + " · " +
                     ", ".join(sorted(T("local RS41") if x == "local" else x for x in s["src"])) +
                     (f" · {s['uploader_callsign']}" if s.get("uploader_callsign") else "")))
        body = "".join(f"<tr><td style='color:#8fa0b0;padding-right:10px'>{a}</td><td>{b}</td></tr>"
                       for a, b in rows)
        return (f"<div style='font-size:16px;font-weight:bold;color:{color_of(s)}'>{s['serial']}</div>"
                f"<table>{body}</table>")

    def redraw(self):
        if self.decoder is not None:
            self.dec_state.setText(self.decoder.state_text())
            if self.decoder.new:
                self.decoder.new = False
                self.dirty = True
        if not self.dirty and not self.isVisible():
            return
        if self.data.busy:
            self.status.setText(T("SondeHub: reading…"))
        elif self.data.err:
            self.status.setText("<span style='color:#ff8a3c'>" + T("SondeHub not reachable") + "</span> · " +
                                T("local data only"))
        elif self.data.fetched:
            self.status.setText(T("SondeHub: {n} sondes · read at {t}").format(
                n=len(self.data.items), t=time.strftime("%H:%M:%S", time.localtime(self.data.fetched))))
        if not self.dirty:
            return
        self.dirty = False
        items = self.data.snapshot()
        self.map.items = items
        self.map.update()
        self.table.setSortingEnabled(False)
        self.table.clear()
        for s in sorted(items, key=age_s):
            km, az = S.distance_az(self.home[0], self.home[1], s["lat"], s["lon"])
            el = S.elevation(self.home[0], self.home[1], 0.0, s["lat"], s["lon"], s["alt"])
            vals = (s["serial"], s.get("type", "?"), f"{float(s['frequency']):.3f}" if s.get("frequency") else "",
                    f"{s['alt']:.0f}", f"{s.get('vel_v', 0):+.1f}", f"{km:.0f}", f"{az:.0f}", f"{el:.1f}",
                    fmt_age(age_s(s)), ", ".join(sorted(T("local") if x == "local" else x for x in s["src"])))
            it = W.QTreeWidgetItem([str(v) for v in vals])
            it.setData(0, QtCore.Qt.UserRole, s["serial"])
            it.setForeground(0, QtGui.QBrush(QtGui.QColor(color_of(s) if age_s(s) < S.STALE_S else "#8a8f96")))
            self.table.addTopLevelItem(it)
            if s["serial"] == self.sel:
                it.setSelected(True)
        self.table.setSortingEnabled(True)
        for i in range(len(self.cols)):
            self.table.resizeColumnToContents(i)
        s = self.data.get(self.sel) if self.sel else None
        if s:
            self.card.setText(self.card_html(s))
            self.profile.track = s["track"]
        else:
            self.profile.track = []
        self.profile.update()

    # --- local decoder ------------------------------------------------------------------------------------------
    def listen(self, serial=None, mhz=None):
        if serial:
            s = self.data.get(serial)
            mhz = float(s.get("frequency") or 0) if s else 0.0
            self.choose(serial)
        if not mhz or not (S.BAND_MHZ[0] <= mhz <= S.BAND_MHZ[1]):
            self.dec_state.setText(T("No frequency for this sonde: write it in 'Decode a frequency'"))
            return False
        self.save("sonde_freq", float(mhz))
        m = self.main
        if m is None or not hasattr(m, "tlm_listen"):
            self.dec_state.setText(T("The decoder needs the main window (RX DSP MONITOR)"))
            return False
        self.stop_decoder()
        if not m.tlm_listen(mhz, "RADIOSONDE"):
            self.dec_state.setText(T("No chosen receiver reaches {f:.3f} MHz").format(f=mhz))
            return False
        sdr = m.monitor_sdr()
        if sdr is None:
            self.dec_state.setText(T("RX DSP MONITOR not open"))
            return False
        self.decoder = LocalDecoder(sdr, mhz, self.data)
        self.decoder.start()
        self.dec_freq = mhz
        self.dirty = True
        return True

    def stop_decoder(self):
        if self.decoder is not None:
            self.decoder.stop()
            self.decoder = None
            self.dec_state.setText(T("Decoder stopped"))

    def closeEvent(self, e):
        self.stop_decoder()
        super().closeEvent(e)


class LocalDecoder(threading.Thread):
    """RS41 frames from the IQ tap of the RX DSP MONITOR, into the Sondes store (off the GUI thread)."""

    def __init__(self, sdr, mhz, store):
        super().__init__(daemon=True)
        self.sdr, self.mhz, self.store = sdr, mhz, store
        self.tap = sdr.add_iq_tap()
        self.rx = None
        self.running = True
        self.new = False
        self.last = None
        self.err = ""

    def run(self):
        try:
            while self.running and getattr(self.sdr, "running", True):
                x = self.sdr.take_iq_tap(self.tap)
                if not len(x):
                    time.sleep(0.05)
                    continue
                if self.rx is None:
                    self.rx = rs41.Rs41Rx(getattr(self.sdr, "mid", 48000.0))
                for fr in self.rx.push_iq(x):
                    if self.store.add_local(fr, self.mhz) is not None:
                        self.last = fr
                        self.new = True
        except Exception as e:                          # shown in the window, never a crash of the GUI
            self.err = f"{type(e).__name__}: {e}"
        finally:
            try:
                self.sdr.remove_iq_tap(self.tap)
            except Exception:
                pass

    def stop(self):
        self.running = False

    def state_text(self):
        if self.err:
            return T("Decoder error") + ": " + self.err
        rx = self.rx
        if rx is None:
            return T("Decoder RS41 on {f:.3f} MHz: waiting for the receiver").format(f=self.mhz)
        s = T("RS41 {f:.3f} MHz · level {l:.0f} dB · frames {n}").format(f=self.mhz, l=rx.level, n=rx.n_frames)
        if self.last:
            s += f" · {self.last.get('serial')} {self.last.get('alt', 0):.0f} m"
        return s
