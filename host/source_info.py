"""v0.29.0 (26/12): what a module (SSTV RX, SSDV, HSmodem) is receiving, shown in the space its RF spectrum used.

The RF spectrum of the module moves to the main window (ModulePanel, in the RX DSP MONITOR dock) when the module
takes the reception over; the module window shows SourceInfo instead: the source (QO-100, a LEO satellite with its
elements, or a band received directly), a sky plot with the satellite and its pass, position, Doppler, next pass,
age of the elements. Nothing here opens a receiver or a network connection: elements are read from the cache of
the Satellites window (satellites.read_tle)."""
import datetime
import math
import json
import os
import pathlib

from qt import QtCore, QtGui, QtWidgets as W

try:
    from i18n import T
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
    name = "ISS" if preset_key == "iss" else preset_key[4:] if (preset_key or "").startswith("sat:") else None
    if name and not left_satellite(name, dial_mhz):
        return name
    if 6000 < lo_mhz < dial_mhz and not 10000.0 <= dial_mhz < NB_RANGE[0] or NB_RANGE[0] <= dial_mhz <= WB_RANGE[1]:
        return "QO-100"
    best = None
    for s in satellites.SATELLITES:
        if s[5] > 0 and abs(s[5] - dial_mhz) < 0.020 and (best is None or abs(s[5] - dial_mhz) < abs(best[5] - dial_mhz)):
            best = s
    for name, f in satellites.sstv_satellites():
        if abs(f - dial_mhz) < 0.020:
            return name
    return best[0] if best else None


def left_satellite(name, dial_mhz):
    """v0.74.0: the dial went away from the satellite of the preset (another band or > 100 kHz from its downlinks)."""
    known = [s[5] for s in satellites.SATELLITES if s[0] == name and s[5] > 0] + \
        [f for n, f in satellites.sstv_satellites() if n == name]
    return bool(known) and dial_mhz > 0 and min(abs(f - dial_mhz) for f in known) > (.1 if name != "QO-100" else 1e9)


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
        self.setMinimumSize(110, 90)                    # v0.56.0: lower in the main window (was 200 x 200)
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


PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")


def photo_dirs():
    """Folders searched for the satellite photos (v0.36.0): the user's own, then the program's."""
    out = []
    base = os.environ.get("PD4PDX_SAT_IMG")
    if base:
        out.append(pathlib.Path(base))
    if os.name == "nt":
        out.append(pathlib.Path(os.environ.get("LOCALAPPDATA", str(pathlib.Path.home()))) / "Pd4Pdx_Desktop" / "sat_img")
    else:
        out.append(pathlib.Path.home() / ".config" / "pd4pdx_desktop" / "sat_img")
    out.append(pathlib.Path(__file__).resolve().parent / "sat_img")
    return out


PHOTO_SUBDIRS = ("", "images/photos", "images/illustrations")   # v0.37.0: layout of an image pack (never its placeholders)


def photo_folders():
    """Every folder searched, in order: each base folder and its pack subfolders."""
    out = []
    for d in photo_dirs():
        for sub in PHOTO_SUBDIRS:
            out.append(d / sub if sub else d)
    return out


def photo_credits():
    """{satellite: credit} from credits.json (program) or manifest.json (image pack) of the base folders; the first
    folder that knows a satellite wins, like the photo itself."""
    out = {}
    for d in photo_dirs():
        for fn in ("credits.json", "manifest.json"):
            try:
                with open(d / fn, encoding="utf-8") as f:
                    rows = json.load(f)
            except (OSError, ValueError):
                continue
            for e in rows if isinstance(rows, list) else []:
                if not isinstance(e, dict) or e.get("asset_type") == "PLACEHOLDER" or not e.get("license"):
                    continue
                out.setdefault(photo_norm(e.get("satellite", "")), e)
    return out


def photo_credit(name, path):
    """Credit of the picture `path` of satellite `name`, read only from the base folder that holds that file."""
    if not path:
        return None
    path = pathlib.Path(path).resolve()
    for d in photo_dirs():
        try:
            path.relative_to(d.resolve())
        except ValueError:
            continue
        for fn in ("credits.json", "manifest.json"):
            try:
                with open(d / fn, encoding="utf-8") as f:
                    rows = json.load(f)
            except (OSError, ValueError):
                continue
            for e in rows if isinstance(rows, list) else []:
                if isinstance(e, dict) and e.get("asset_type") != "PLACEHOLDER" and e.get("license") and \
                        photo_norm(e.get("satellite", "")) == photo_norm(name):
                    return e
        return None
    return None


def credit_line(e):
    """Short credit shown under the photo: author · licence (+ render / schematic / detail); for an AI rendering
    made from a reference picture: AI rendering · ref. author · licence."""
    if not e:
        return ""
    if str(e.get("asset_type", "")).startswith("AI_RENDER"):
        ref = str(e.get("reference_author") or "").split("(")[0].strip()
        if len(ref) > 30:
            ref = ref[:28] + "…"
        return " · ".join(x for x in (T("AI rendering"), (T("ref.") + " " + ref) if ref else "", e.get("license", ""))
                          if x)
    kind = {"RENDER": T("render"), "SCHEMATIC": T("schematic"), "PHOTO_DETAIL": T("detail")}.get(e.get("asset_type"), "")
    author = str(e.get("author") or e.get("author_credit") or "").split("(")[0].strip()
    if len(author) > 38:
        author = author[:36] + "…"
    lic = e.get("license", "")
    if lic.lower().startswith("public domain"):
        lic = T("public domain")
    return " · ".join(x for x in (author, lic, kind) if x)


def photo_keys(name):
    """File names tried for a satellite: as written, lower case, without - and spaces."""
    n = str(name)
    keys = [n, n.lower(), n.replace(" ", "_"), n.replace("-", "").replace(" ", "").lower()]
    return list(dict.fromkeys(keys))


def photo_norm(text):
    """Name compared without case, spaces, - and _ (QO-100 = qo100 = QO_100)."""
    return "".join(c for c in str(text).lower() if c.isalnum())


def photo_path(name):
    """Path of the photo of a satellite (or None)."""
    if not name:
        return None
    for d in photo_folders():
        for k in photo_keys(name):
            for ext in PHOTO_EXT:
                f = d / (k + ext)
                if f.is_file():
                    return f
    want = photo_norm(name)
    for d in photo_folders():
        try:
            files = sorted(d.iterdir())
        except OSError:
            continue
        for f in files:
            if f.suffix.lower() in PHOTO_EXT and photo_norm(f.stem) == want and f.is_file():
                return f
    return None


class SatPhoto(W.QWidget):
    """Photo of the satellite, scaled to fit with its proportions; without a photo a dark card with the name and
    where to put the file."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.name, self.path, self.pix = "", None, None
        self.credit = ""
        self.setMinimumSize(150, 90)                    # v0.56.0: was 200 x 150
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)

    def set_satellite(self, name):
        path = photo_path(name)
        if name == self.name and path == self.path:
            return
        self.name, self.path = name or "", path
        self.pix = QtGui.QPixmap(str(path)) if path else None
        if self.pix is not None and self.pix.isNull():
            self.pix = None
        e = photo_credit(name, path)
        self.credit = credit_line(e)
        if path:
            tip = str(path)
            if e:
                tip = "\n".join(x for x in (self.credit, e.get("license_url", ""), e.get("source_page", ""),
                                             e.get("notes", ""), e.get("changes", "")) if x)
        else:
            tip = T("Put the photo in") + f" {photo_dirs()[0]} ({self.name}.jpg / .png)"
        if not getattr(self, "no_edit", False):
            tip += "\n" + T("Double click: load a picture")
        self.setToolTip(tip)
        self.update()

    def mouseDoubleClickEvent(self, _e):
        """v0.37.0: double click = load a picture for this satellite (window of the main window if there is one)."""
        if not self.name or getattr(self, "no_edit", False):
            return
        top = self.window()
        main = W.QApplication.activeWindow()
        for w in W.QApplication.topLevelWidgets():
            if hasattr(w, "open_sat_images"):
                w.open_sat_images(self.name)
                return
        import sat_img_window
        dlg = sat_img_window.SatImageWindow(top if top is not None else main, self.name)
        dlg.changed.connect(lambda _n: self.reload())
        dlg.show()

    def reload(self):
        n, self.name = self.name, None
        self.set_satellite(n)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        r = self.rect().adjusted(2, 2, -2, -2)
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        if self.pix is not None:
            s = self.pix.size().scaled(r.size(), QtCore.Qt.KeepAspectRatio)
            tgt = QtCore.QRect(0, 0, s.width(), s.height())
            tgt.moveCenter(r.center())
            p.drawPixmap(tgt, self.pix)
            if self.credit:                              # attribution required by CC BY / BY-SA
                f = p.font()
                f.setPointSizeF(max(6.5, f.pointSizeF() * 0.8))
                p.setFont(f)
                h = p.fontMetrics().height() + 4         # v0.37.1: at the top (name and logo are in the picture)
                band = QtCore.QRect(tgt.left(), tgt.top(), tgt.width(), h)
                p.fillRect(band, QtGui.QColor(0, 0, 0, 170))
                p.setPen(QtGui.QColor("#c8d2dc"))
                p.drawText(band.adjusted(6, 0, -6, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight,
                           p.fontMetrics().elidedText("© " + self.credit, QtCore.Qt.ElideRight, band.width() - 12))
        else:
            p.setPen(QtGui.QPen(QtGui.QColor("#2b3a48"), 1, QtCore.Qt.DashLine))
            p.drawRoundedRect(r, 8, 8)
            f = p.font()
            f.setPointSizeF(f.pointSizeF() * 1.6)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QtGui.QColor("#ffd23c"))
            p.drawText(r.adjusted(8, 8, -8, -r.height() // 2), QtCore.Qt.AlignHCenter | QtCore.Qt.AlignBottom,
                       self.name or "—")
            f.setPointSizeF(f.pointSizeF() / 1.6 * 0.9)
            f.setBold(False)
            p.setFont(f)
            p.setPen(QtGui.QColor("#7f8c99"))
            hint = T("photo not available") + (f"\n{self.name}.jpg" if self.name else "")
            p.drawText(r.adjusted(8, r.height() // 2 + 6, -8, -8), QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop |
                       QtCore.Qt.TextWordWrap, hint)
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
        self.note = W.QLabel(T("The RF spectrum of this receiver is in the main window (RX DSP MONITOR area)"))
        self.note.setObjectName("monitorInfo")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = W.QHBoxLayout()
        self.photo = SatPhoto()                             # v0.36.0
        row.addWidget(self.photo, 4)
        self.sky = SkyPlot()
        row.addWidget(self.sky, 3)
        self.table = W.QLabel("")
        self.table.setTextFormat(QtCore.Qt.RichText)
        self.table.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.table.setWordWrap(True)
        self.table.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.table.setMinimumWidth(260)
        self.table.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Ignored)   # v0.56.0: no height of its own
        row.addWidget(self.table, 5)
        lay.addLayout(row, 1)
        self.link = None                                    # v0.74.0: path to the ground station, made when needed
        self.row = row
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
        self.photo.setVisible(name is not None)
        self.sky.setVisible(name is not None)               # v0.74.0: no sky nor satellite on a path on the ground
        self.photo.set_satellite(name)
        if name is None and self.link is None:
            import link_view
            self.link = link_view.LinkCard(self.store)
            self.row.insertWidget(0, self.link, 7)
        if self.link is not None:
            self.link.setVisible(name is None)
        if name is None:
            self.link.set_frequency(self.dial)
            band, seg = band_of(self.dial)
            self.title.setText(f"{band} · {T(seg)}" if band and seg else (band or T("Direct reception")))
            rows.append((T("Band"), f"{band} · {T(seg)}" if band else T("outside the amateur bands of the band plan")))
            rows += self.link.rows()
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
    """In the main window (RX DSP MONITOR dock): the RF spectrum of the module that has the reception."""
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
        self.elsewhere = False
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
