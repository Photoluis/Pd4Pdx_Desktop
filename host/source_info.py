"""v0.29.0 (26/12): what a module (SSTV RX, SSDV, HSmodem) is receiving, shown in the space its RF spectrum used.

The RF spectrum of the module moves to the main window (ModulePanel, in the MONITOR SDR dock) when the module
takes the reception over; the module window shows SourceInfo instead: the source (QO-100, a LEO satellite with its
elements, or a band received directly), a sky plot with the satellite and its pass, position, Doppler, next pass,
age of the elements. Nothing here opens a receiver or a network connection: elements are read from the cache of
the Satellites window (satellites.read_tle)."""
import datetime
import math

from PyQt5 import QtCore, QtGui, QtWidgets as W

try:
    from i18n import tr as T
except Exception:                                   # pragma: no cover
    def T(text):
        return text

import band_views
import satellites
from sstv_widgets import RfScope

QO100_LON = 25.9                                    # Es'hail-2 / QO-100, degrees East
NB_RANGE = (10489.5, 10490.0)
WB_RANGE = (10490.0, 10500.0)


def geo_look(lat, lon, sat_lon=QO100_LON):
    """(az, el) degrees of a geostationary satellite from lat/lon (degrees)."""
    g = math.radians(sat_lon - lon)
    p = math.radians(lat)
    c = math.cos(g) * math.cos(p)
    el = math.degrees(math.atan2(c - 0.15127, math.sqrt(max(1e-12, 1 - c * c))))
    az = math.degrees(math.atan2(math.sin(g), -math.cos(g) * math.sin(p))) % 360   # from North, clockwise
    return az, el


def satellite_for(preset_key, dial_mhz, lo_mhz):
    """Name of the satellite a module listens to: the preset (sat:NAME / iss), QO-100 through the LNB, or a listed
    downlink within 20 kHz of the dial (direct reception). None = no satellite."""
    if preset_key == "iss":
        return "ISS"
    if preset_key and preset_key.startswith("sat:"):
        return preset_key[4:]
    if lo_mhz > 6000 or NB_RANGE[0] <= dial_mhz <= WB_RANGE[1]:
        return "QO-100"
    best = None
    for s in satellites.SATELLITES:
        if s[5] > 0 and abs(s[5] - dial_mhz) < 0.020 and (best is None or abs(s[5] - dial_mhz) < abs(best[5] - dial_mhz)):
            best = s
    for name, f in satellites.sstv_satellites():
        if abs(f - dial_mhz) < 0.020:
            return name
    return best[0] if best else None


def band_of(dial_mhz):
    """(label, segment) of a band received directly, or (None, '')."""
    view = band_views.view_for_frequency(dial_mhz, "")
    if view is None:
        return None, ""
    return band_views.BAND_KEYS.get(view, view), band_views.segment_at(view, dial_mhz)


def tle_age_days(tle_line1):
    """Age in days of the elements (epoch field of line 1)."""
    try:
        yy, doy = int(tle_line1[18:20]), float(tle_line1[20:32])
        year = 2000 + yy if yy < 57 else 1900 + yy
        epoch = datetime.datetime(year, 1, 1) + datetime.timedelta(days=doy - 1)
        return (datetime.datetime.utcnow() - epoch).total_seconds() / 86400
    except (ValueError, IndexError):
        return None


class SkyPlot(W.QWidget):
    """Polar sky: N up, horizon on the circle, zenith in the middle. Track = list of (az, el), sat = (az, el)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.track, self.sat, self.label, self.note = [], None, "", ""
        self.setMinimumSize(200, 200)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def set_data(self, track, sat, label="", note=""):
        self.track, self.sat, self.label, self.note = track or [], sat, label, note
        self.update()

    def xy(self, az, el, cx, cy, r):
        rr = r * (90 - max(0.0, min(90.0, el))) / 90
        a = math.radians(az)
        return cx + rr * math.sin(a), cy - rr * math.cos(a)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        w, h = self.width(), self.height()
        r = min(w, h) / 2 - 22
        cx, cy = w / 2, h / 2 + 4
        grid = QtGui.QPen(QtGui.QColor("#2a3a48"), 1)
        p.setPen(grid)
        for el in (0, 30, 60):
            rr = r * (90 - el) / 90
            p.drawEllipse(QtCore.QPointF(cx, cy), rr, rr)
        for az in range(0, 360, 45):
            x, y = self.xy(az, 0, cx, cy, r)
            p.drawLine(QtCore.QPointF(cx, cy), QtCore.QPointF(x, y))
        p.setPen(QtGui.QColor("#9fb4c2"))
        f = p.font()
        f.setPointSizeF(9)
        p.setFont(f)
        for az, t in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
            x, y = self.xy(az, -8, cx, cy, r * 1.0)
            x, y = cx + (x - cx) * 1.09, cy + (y - cy) * 1.09
            p.drawText(QtCore.QRectF(x - 10, y - 9, 20, 18), QtCore.Qt.AlignCenter, t)
        if len(self.track) > 1:
            p.setPen(QtGui.QPen(QtGui.QColor("#3cc8ff"), 2))
            pts = [QtCore.QPointF(*self.xy(a, e, cx, cy, r)) for a, e in self.track if e >= 0]
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
        if self.sat is not None:
            az, el = self.sat
            up = el >= 0
            x, y = self.xy(az, max(el, 0), cx, cy, r)
            p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
            p.setBrush(QtGui.QColor("#32ff6e" if up else "#ff8a3c"))
            p.drawEllipse(QtCore.QPointF(x, y), 7, 7)
            p.setPen(QtGui.QColor("#ffffff"))
            text = self.label + ("" if up else "  " + T("below the horizon"))
            tw = p.fontMetrics().horizontalAdvance(text) + 4
            left = x + 9 + tw > w - 4                       # near the right edge: the label goes on the left
            p.drawText(QtCore.QRectF(x - 9 - tw if left else x + 9, y - 9, tw, 18),
                       (QtCore.Qt.AlignRight if left else QtCore.Qt.AlignLeft) | QtCore.Qt.AlignVCenter, text)
        if self.note:
            p.setPen(QtGui.QColor("#ffd23c"))
            p.drawText(QtCore.QRectF(6, 4, w - 12, 18), QtCore.Qt.AlignLeft, self.note)
        p.end()


class SourceInfo(W.QWidget):
    """The source being received: sky plot + table. update_source() with what the module listens to."""

    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.store = store
        self.key, self.dial, self.lo, self.mode, self.receiver = "", 0.0, 0.0, "USB", ""
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.title = W.QLabel("")
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        f.setBold(True)
        self.title.setFont(f)
        self.title.setStyleSheet("color:#ffd23c")
        lay.addWidget(self.title)
        self.note = W.QLabel(T("The RF spectrum of this receiver is in the main window (MONITOR SDR area)"))
        self.note.setObjectName("monitorInfo")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = W.QHBoxLayout()
        self.sky = SkyPlot()
        row.addWidget(self.sky, 1)
        self.table = W.QLabel("")
        self.table.setTextFormat(QtCore.Qt.RichText)
        self.table.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.table.setWordWrap(True)
        self.table.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.table.setMinimumWidth(260)
        row.addWidget(self.table, 1)
        lay.addLayout(row, 1)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self._sat, self._sat_name, self._tle, self._passes, self._passes_t = None, None, None, [], 0.0

    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def update_source(self, preset_key, dial_mhz, lo_mhz, mode, receiver=""):
        self.key, self.dial, self.lo, self.mode, self.receiver = preset_key or "", dial_mhz, lo_mhz, mode, receiver
        self.refresh()

    def showEvent(self, e):
        self.timer.start()
        self.refresh()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    # --- data -----------------------------------------------------------------------------------------------------
    def observer(self):
        import sat_track
        try:
            lat, lon = sat_track.loc_to_ll(str(self.setting("locator", "")))
        except ValueError:
            return None, None
        return sat_track, (lat, lon)

    def body(self, name):
        if name != self._sat_name:
            import sat_track
            self._sat_name, self._passes, self._passes_t = name, [], 0.0
            try:
                self._tle = satellites.read_tle()
                self._sat = sat_track.body(name, self._tle)
            except Exception:
                self._sat, self._tle = None, None
        return self._sat

    def rows_html(self, rows):
        return "<table cellspacing=2>" + "".join(
            f"<tr><td style='color:#9fb4c2;padding-right:12px'>{k}</td><td><b>{v}</b></td></tr>"
            for k, v in rows if v not in (None, "")) + "</table>"

    def refresh(self):
        name = satellite_for(self.key, self.dial, self.lo)
        rows = [(T("Receiver"), self.receiver),
                (T("Dial"), f"{self.dial:.6f} MHz {self.mode}"),
                ("LO", f"{self.lo:.6f} MHz · IF {self.dial - self.lo:.6f} MHz" if self.lo > 0 else T("0 = direct"))]
        if name is None:
            band, seg = band_of(self.dial)
            self.title.setText(f"{band} · {T(seg)}" if band and seg else (band or T("Direct reception")))
            rows.append((T("Band"), f"{band} · {T(seg)}" if band else T("outside the amateur bands of the band plan")))
            self.sky.set_data([], None, "", "")
            self.table.setText(self.rows_html(rows))
            return
        sat = satellites.by_name(name)
        self.title.setText(name + (f" · {sat[6]}" if sat and sat[6] else ""))
        st, ll = self.observer()
        if name == "QO-100":
            seg = band_views.segment_at("qo100nb", self.dial - 8089.5) \
                if NB_RANGE[0] <= self.dial <= NB_RANGE[1] else ""
            rows += [(T("Satellite"), "Es'hail-2 · QO-100 · " + T("geostationary") + f" {QO100_LON:.1f}° E"),
                     (T("Transponder"), "NB 10489.500–10490.000 · " + T("beacons") + " CW 10489.505 / BPSK 10489.750 / "
                      "10489.995" if NB_RANGE[0] <= self.dial <= NB_RANGE[1] else "WB 10490.5–10499.5 (DATV)"),
                     (T("Uplink"), f"{self.dial - 8089.5:.6f} MHz")]
            if seg:
                rows.append((T("Segment"), T(seg)))
            if ll is not None:
                az, el = geo_look(*ll)
                rows.append(("AZ / EL", f"{az:.1f}° / {el:.1f}°"))
                self.sky.set_data([], (az, el), "QO-100", "")
            else:
                rows.append(("AZ / EL", T("set your locator (Satellites window)")))
                self.sky.set_data([], None, "", T("set your locator (Satellites window)"))
            self.table.setText(self.rows_html(rows))
            return
        body = self.body(name)
        if body is None or ll is None:
            why = T("set your locator (Satellites window)") if ll is None else \
                T("no orbital elements: update them in the Satellites window")
            rows.append((T("Position"), why))
            self.sky.set_data([], None, "", why)
            self.table.setText(self.rows_html(rows))
            return
        obs = st.observer(*ll)
        now = st.utcnow()
        s = st.state(body, obs, now, dl_mhz=self.dial)
        import time as _t
        if not self._passes or _t.time() - self._passes_t > 60:
            try:
                self._passes = st.passes(body, st.observer(*ll), now, hours=24, n=2)
            except Exception:
                self._passes = []
            self._passes_t = _t.time()
        track = []
        p0 = self._passes[0] if self._passes else None
        if p0 is not None:
            aos, los = p0[0], p0[3]
            n = 40
            for i in range(n + 1):
                t = aos + (los - aos) * i / n
                q = st.state(body, st.observer(*ll), t)
                track.append((q["az"], q["el"]))
        rows += [("AZ / EL", f"{s['az']:.1f}° / {s['el']:.1f}°"),
                 (T("Range"), f"{s['range_km']:.0f} km · {s['rate_kms']:+.2f} km/s"),
                 (T("Doppler on the dial"), f"{s['dl_doppler_hz']:+.0f} Hz"),
                 (T("Sub-satellite point"), f"{s['sublat']:.1f}° {s['sublon']:.1f}° · {s['alt_km']:.0f} km"
                  + (" · " + T("in eclipse") if s["eclipsed"] else ""))]
        if p0 is not None:
            aos, tca, maxel, los = p0[:4]
            state = T("pass in progress") if aos <= now <= los else T("next pass")
            mins = (aos - now).total_seconds() / 60
            rows.append((state, f"AOS {aos:%H:%M:%S} · TCA {tca:%H:%M:%S} {maxel:.0f}° · LOS {los:%H:%M:%S} UTC"
                         + (f" · {T('in')} {mins:.0f} min" if mins > 0 else "")))
        if self._tle and sat and sat[1] in self._tle:
            age = tle_age_days(self._tle[sat[1]][1])
            if age is not None:
                rows.append((T("Orbital elements"), f"NORAD {sat[1]} · {age:.1f} " + T("days old")
                             + (" · " + T("update them") if age > 7 else "")))
        self.sky.set_data(track, (s["az"], s["el"]), name, "")
        self.table.setText(self.rows_html(rows))


class ModulePanel(W.QWidget):
    """In the main window (MONITOR SDR dock): the RF spectrum of the module that has the reception."""
    tune = QtCore.pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = W.QVBoxLayout(self)
        self.title = W.QLabel("")
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.3)
        f.setBold(True)
        self.title.setFont(f)
        self.title.setStyleSheet("color:#32ff6e")
        lay.addWidget(self.title)
        self.scope = RfScope()
        self.scope.tune.connect(self.tune)
        lay.addWidget(self.scope, 1)
        self.owner = ""

    def attach(self, owner, text):
        self.owner = owner
        self.title.setText(text)

    def setup(self, rate, dial_mhz, mode, text=None):
        self.scope.setup(rate, dial_mhz, mode)
        if text:
            self.title.setText(text)

    def feed(self, x):
        self.scope.feed(x)

    def detach(self):
        self.owner = ""
        self.scope.message = T("stopped")
        self.scope.update()
