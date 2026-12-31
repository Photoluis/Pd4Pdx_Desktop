"""v0.57.1 (the user, 30/12, ideas from PstRotator): TOOLS panel beside the ROTATOR settings (page of the ROTATOR window).

PRESET · PARK   12 direction presets (click = GOTO, right click = store / rename), parking position, auto park
                when the Moon or the Sun sets while it is followed.
MOON · SUN      follows the Moon, the Sun or a fixed RA / DEC (J2000).
WIND            wind at the station (Open-Meteo, only when switched on): above a speed the antenna goes into the
                wind (or across it) and the tracking stops.
OFFSET          azimuth / elevation offset (calibration): the program shows and aims real directions.
REMOTE          UDP (PstRotator format), TCP (Hamlib rotctld) and a web page; this PC only or the whole LAN.

Every move goes through SatWindow.rotor_goto: travel limits, ramp and alarms apply.
"""
import datetime
import math
import threading
import time

from qt import QtCore, QtGui
from qt import QtWidgets as W

import rotor_tools as RT
from i18n import T

ASTRO = (("moon", "MOON"), ("sun", "SUN"), ("radec", "RA / DEC"))
PARK_AUTO = (("off", "OFF"), ("moon", "at moonset"), ("sun", "at sunset"), ("any", "Moon or Sun sets"))


class RotorToolsPanel(W.QFrame):
    def __init__(self, sw, parent=None):
        super().__init__(parent)
        self.sw = sw
        self.setObjectName("rotorTools")
        self.setStyleSheet("QFrame#rotorTools{background:rgba(10,14,22,215);border:1px solid #2c3a52;"
                           "border-radius:8px} QFrame#rotorTools QLabel{color:#dfe6ee;background:transparent}"
                           " QWidget#rtPage{background:#0f1724} QFrame#rotorTools QCheckBox,"
                           " QFrame#rotorTools QRadioButton{color:#dfe6ee;background:transparent}")
        self.setMaximumWidth(820)
        self.remote = RT.Remote()
        self.servers = RT.Servers(self.remote)
        self.presets = RT.load_presets(self.setting("rot_presets", ""))
        self.astro = None                  # (target, ra, dec) while following
        self.astro_up = None               # last elevation sign, for the set
        self.wind = None                   # (speed, gusts, from, time)
        self.wind_busy = False
        self.wind_moved = None             # azimuth sent for the wind
        lay = W.QVBoxLayout(self)
        title = W.QLabel(T("ROTATOR TOOLS"))
        title.setStyleSheet("font-weight:bold;color:#ffc93c")
        lay.addWidget(title)
        self.tabs = W.QTabWidget()
        self.tabs.addTab(self.build_presets(), T("PRESET · PARK"))
        self.tabs.addTab(self.build_astro(), T("MOON · SUN"))
        self.tabs.addTab(self.build_wind(), T("WIND"))
        self.tabs.addTab(self.build_offset(), "OFFSET")
        self.tabs.addTab(self.build_remote(), T("REMOTE"))
        lay.addWidget(self.tabs, 1)
        self.state = W.QLabel("")
        self.state.setWordWrap(True)
        lay.addWidget(self.state)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.slow = 0
        QtCore.QTimer.singleShot(0, self.start_servers)

    # --- settings ---------------------------------------------------------------------------------------------
    def setting(self, key, default):
        return self.sw.setting(key, default)

    def save(self, key, value):
        self.sw.save_setting(key, value)

    def flag(self, key, default=False):
        return str(self.setting(key, "true" if default else "false")).lower() == "true"

    def say(self, text):
        self.state.setText(text)

    # --- PRESET / PARK ----------------------------------------------------------------------------------------
    def build_presets(self):
        page = W.QWidget()
        page.setObjectName("rtPage")
        g = W.QGridLayout(page)
        self.pkeys = []
        for i in range(RT.N_PRESETS):
            b = W.QPushButton()
            b.setMinimumHeight(40)
            b.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            b.clicked.connect(lambda _c=False, n=i: self.preset_go(n))
            b.customContextMenuRequested.connect(lambda _p, n=i: self.preset_menu(n))
            self.pkeys.append(b)
            g.addWidget(b, i // 4, i % 4)
        self.paint_presets()
        r = RT.N_PRESETS // 4
        self.park_az = W.QDoubleSpinBox()
        self.park_az.setRange(0, 359.9)
        self.park_az.setDecimals(1)
        self.park_az.setSuffix("°")
        self.park_az.setValue(float(self.setting("rot_park_az", 0.0)))
        self.park_el = W.QDoubleSpinBox()
        self.park_el.setRange(-5, 180)
        self.park_el.setDecimals(1)
        self.park_el.setSuffix("°")
        self.park_el.setValue(float(self.setting("rot_park_el", 90.0)))
        self.park_az.valueChanged.connect(lambda v: self.save("rot_park_az", v))
        self.park_el.valueChanged.connect(lambda v: self.save("rot_park_el", v))
        here = W.QPushButton(T("= position now"))
        here.clicked.connect(self.park_here)
        park = W.QPushButton("PARK")
        park.setStyleSheet("background:#5a3d08;color:white;font-weight:bold")
        park.clicked.connect(lambda: self.park("user"))
        g.addWidget(W.QLabel(T("Parking")), r, 0)
        hb = W.QHBoxLayout()
        hb.addWidget(W.QLabel("AZ"))
        hb.addWidget(self.park_az)
        hb.addWidget(W.QLabel("EL"))
        hb.addWidget(self.park_el)
        hb.addWidget(here)
        hb.addWidget(park)
        g.addLayout(hb, r, 1, 1, 3)
        self.park_auto = W.QComboBox()
        for k, label in PARK_AUTO:
            self.park_auto.addItem(T(label), k)
        self.park_auto.setCurrentIndex(max(0, self.park_auto.findData(self.setting("rot_park_auto", "off"))))
        self.park_auto.currentIndexChanged.connect(lambda _i: self.save("rot_park_auto", self.park_auto.currentData()))
        self.park_auto.setToolTip(T("While the Moon or the Sun is followed (MOON · SUN): when it sets below the "
                                    "horizon the following stops and the antenna goes to the parking"))
        g.addWidget(W.QLabel(T("Auto park")), r + 1, 0)
        g.addWidget(self.park_auto, r + 1, 1, 1, 3)
        note = W.QLabel(T("Click = GOTO · right click = store the position now, type AZ/EL, rename, clear"))
        note.setWordWrap(True)
        g.addWidget(note, r + 2, 0, 1, 4)
        g.setRowStretch(r + 3, 1)
        return page

    def paint_presets(self):
        for b, p in zip(self.pkeys, self.presets):
            if p["az"] is None:
                b.setText(p["name"] + "\n—")
                b.setStyleSheet("color:#7d8a99")
            else:
                el = f" / {p['el']:.0f}°" if p.get("el") is not None else ""
                b.setText(f"{p['name']}\n{p['az']:.0f}°{el}")
                b.setStyleSheet("")

    def store_presets(self):
        self.save("rot_presets", RT.dump_presets(self.presets))
        self.paint_presets()

    def preset_go(self, n):
        p = self.presets[n]
        if p["az"] is None:
            self.say(T("Empty preset: right click to store a direction"))
            return
        self.stop_following()
        if self.sw.rotor_goto(p["az"], p.get("el")):
            self.say(f"{p['name']}: GOTO AZ {p['az']:.0f}°")

    def preset_menu(self, n):
        m = W.QMenu(self)
        a_now = m.addAction(T("Store the position now"))
        a_type = m.addAction(T("Type AZ / EL…"))
        a_name = m.addAction(T("Rename…"))
        a_clear = m.addAction(T("Clear"))
        rot = self.sw.rot
        a_now.setEnabled(rot is not None and getattr(rot, "az", None) is not None)
        act = m.exec(QtGui.QCursor.pos())
        p = self.presets[n]
        if act is a_now:
            p["az"], p["el"] = rot.az % 360, (rot.el if rot.has_el else None)
        elif act is a_type:
            t, ok = W.QInputDialog.getText(self, p["name"], T("AZ or AZ EL (degrees)"),
                                           text="" if p["az"] is None else f"{p['az']:.0f}")
            if not ok:
                return
            try:
                v = [float(x) for x in t.replace(",", " ").split()]
                p["az"], p["el"] = v[0] % 360, (v[1] if len(v) > 1 else None)
            except (ValueError, IndexError):
                return
        elif act is a_name:
            t, ok = W.QInputDialog.getText(self, p["name"], T("Name"), text=p["name"])
            if not ok or not t.strip():
                return
            p["name"] = t.strip()[:12]
        elif act is a_clear:
            p["az"] = p["el"] = None
        else:
            return
        self.store_presets()

    def park_here(self):
        rot = self.sw.rot
        if rot is None or rot.az is None:
            self.say(T("Connect the rotator first"))
            return
        self.park_az.setValue(rot.az % 360)
        if rot.has_el and rot.el is not None:
            self.park_el.setValue(rot.el)

    def park(self, why):
        self.stop_following()
        el = self.park_el.value()
        if self.sw.rotor_goto(self.park_az.value(), el):
            self.say(f"PARK AZ {self.park_az.value():.0f}°" + (f" · {T(why)}" if why != "user" else ""))
            if self.sw.log_hook is not None and why != "user":
                self.sw.log_hook(f"{T('ROTATOR')}: PARK · {T(why)}")

    # --- MOON / SUN / RA-DEC ----------------------------------------------------------------------------------
    def build_astro(self):
        page = W.QWidget()
        page.setObjectName("rtPage")
        g = W.QGridLayout(page)
        self.akind = W.QButtonGroup(page)
        row = W.QHBoxLayout()
        for i, (k, label) in enumerate(ASTRO):
            b = W.QRadioButton(T(label))
            b.kind = k
            self.akind.addButton(b, i)
            row.addWidget(b)
            if k == self.setting("rot_astro", "moon"):
                b.setChecked(True)
        if self.akind.checkedButton() is None:
            self.akind.buttons()[0].setChecked(True)
        self.akind.buttonToggled.connect(lambda b, on: on and self.save("rot_astro", b.kind))
        g.addLayout(row, 0, 0, 1, 4)
        self.ra = W.QLineEdit(str(self.setting("rot_astro_ra", "05h34m31.9s")))
        self.dec = W.QLineEdit(str(self.setting("rot_astro_dec", "+22d00m52s")))
        self.ra.setToolTip(T("Right ascension J2000: 05h34m31.9s, 5:34:31.9 or 83.633d"))
        self.dec.setToolTip(T("Declination J2000: +22d00m52s, 22:00:52 or 22.014"))
        self.ra.editingFinished.connect(lambda: self.save("rot_astro_ra", self.ra.text().strip()))
        self.dec.editingFinished.connect(lambda: self.save("rot_astro_dec", self.dec.text().strip()))
        g.addWidget(W.QLabel("RA"), 1, 0)
        g.addWidget(self.ra, 1, 1)
        g.addWidget(W.QLabel("DEC"), 1, 2)
        g.addWidget(self.dec, 1, 3)
        self.anow = W.QLabel("")
        self.anow.setStyleSheet("font-size:15px;color:#ffc93c")
        self.anow.setWordWrap(True)
        g.addWidget(self.anow, 2, 0, 1, 4)
        self.afollow = W.QPushButton(T("FOLLOW"))
        self.afollow.setCheckable(True)
        self.afollow.toggled.connect(self.toggle_follow)
        go = W.QPushButton("GOTO")
        go.clicked.connect(self.astro_goto)
        hb = W.QHBoxLayout()
        hb.addWidget(go)
        hb.addWidget(self.afollow)
        g.addLayout(hb, 3, 0, 1, 4)
        note = W.QLabel(T("Geometric position (no optical refraction). FOLLOW stops the satellite tracking; "
                          "below the horizon the antenna waits (or parks: PRESET · PARK)."))
        note.setWordWrap(True)
        g.addWidget(note, 4, 0, 1, 4)
        g.setRowStretch(5, 1)
        return page

    def astro_target(self):
        k = self.akind.checkedButton().kind
        if k != "radec":
            return k, None, None
        return k, RT.parse_ra(self.ra.text()), RT.parse_dec(self.dec.text())

    def astro_now(self, target=None):
        if not getattr(self.sw, "obs_ok", False):
            raise ValueError(T("Set your locator first"))
        k, ra, dec = target or self.astro_target()
        return RT.astro_azel(k, str(self.sw.obs.lat), str(self.sw.obs.lon), None, ra, dec)

    def astro_goto(self):
        try:
            az, el = self.astro_now()
        except ValueError as e:
            self.say(str(e) or T("RA / DEC not valid"))
            return
        if el < 0:
            self.say(T("Below the horizon") + f" (EL {el:.1f}°)")
            return
        self.sw.rotor_goto(az, max(0.0, el))

    def toggle_follow(self, on):
        if on:
            try:
                tgt = self.astro_target()
                self.astro_now(tgt)
            except ValueError as e:
                self.say(str(e) or T("RA / DEC not valid"))
                self.afollow.blockSignals(True)
                self.afollow.setChecked(False)
                self.afollow.blockSignals(False)
                return
            if self.sw.rot is None:
                self.say(T("Connect the rotator first"))
                self.afollow.blockSignals(True)
                self.afollow.setChecked(False)
                self.afollow.blockSignals(False)
                return
            if self.sw.trk_key.isChecked():
                self.sw.trk_key.setChecked(False)
            self.astro, self.astro_up = tgt, None
            self.afollow.setText(T("STOP FOLLOWING"))
        else:
            self.astro = None
            self.afollow.setText(T("FOLLOW"))

    def stop_following(self):
        if self.afollow.isChecked():
            self.afollow.setChecked(False)

    def astro_step(self):
        """Every second: position shown; while following, a GOTO when the error exceeds the tracking step."""
        try:
            az, el = self.astro_now(self.astro)
        except ValueError:
            self.anow.setText("")
            return
        name = dict(ASTRO).get((self.astro or self.astro_target())[0], "")
        self.anow.setText(f"{T(name)}  AZ {az:.1f}°  EL {el:+.1f}°")
        if self.astro is None:
            return
        if self.sw.tracking:                       # the satellite tracking took over
            self.stop_following()
            return
        up = el >= 0
        was_up, self.astro_up = self.astro_up, up
        if was_up and not up:
            auto = self.park_auto.currentData()
            if auto == "any" or auto == self.astro[0]:
                self.park("at moonset" if self.astro[0] == "moon" else "at sunset")
                return
        if not up:
            return
        rot = self.sw.rot
        if rot is None or rot.az is None or self.sw.ramp.active():
            return
        import rotor as R
        el_t = max(0.0, el) if rot.has_el else None
        if R.needs_move(rot.az, rot.el, az, el_t, self.sw.rstep.value()) and time.time() - self.sw.last_goto > 2:
            self.sw.rotor_goto(az, el_t)

    # --- WIND -------------------------------------------------------------------------------------------------
    def build_wind(self):
        page = W.QWidget()
        page.setObjectName("rtPage")
        g = W.QGridLayout(page)
        self.won = W.QCheckBox(T("Point the antenna into the wind above"))
        self.won.setChecked(self.flag("rot_wind_on"))
        self.won.toggled.connect(lambda v: (self.save("rot_wind_on", v), self.wind_fetch() if v else None))
        self.wkmh = W.QSpinBox()
        self.wkmh.setRange(10, 200)
        self.wkmh.setSuffix(" km/h")
        self.wkmh.setValue(int(self.setting("rot_wind_kmh", 50)))
        self.wkmh.valueChanged.connect(lambda v: self.save("rot_wind_kmh", v))
        self.wgust = W.QCheckBox(T("count the gusts"))
        self.wgust.setChecked(self.flag("rot_wind_gust", True))
        self.wgust.toggled.connect(lambda v: self.save("rot_wind_gust", v))
        self.wmode = W.QComboBox()
        self.wmode.addItem(T("boom into the wind"), "into")
        self.wmode.addItem(T("across the wind (90°)"), "across")
        self.wmode.setCurrentIndex(max(0, self.wmode.findData(self.setting("rot_wind_mode", "into"))))
        self.wmode.currentIndexChanged.connect(lambda _i: self.save("rot_wind_mode", self.wmode.currentData()))
        g.addWidget(self.won, 0, 0, 1, 2)
        g.addWidget(self.wkmh, 0, 2)
        g.addWidget(self.wgust, 1, 0, 1, 3)
        g.addWidget(W.QLabel(T("Position")), 2, 0)
        g.addWidget(self.wmode, 2, 1, 1, 2)
        self.wnow = W.QLabel(T("Wind not read yet"))
        self.wnow.setStyleSheet("font-size:15px;color:#7cc4ff")
        self.wnow.setWordWrap(True)
        g.addWidget(self.wnow, 3, 0, 1, 3)
        rd = W.QPushButton(T("Read now"))
        rd.clicked.connect(self.wind_fetch)
        g.addWidget(rd, 4, 0)
        note = W.QLabel(T("Data: Open-Meteo (free, no key), read every 10 minutes only while this is on; only "
                          "the station position rounded to 0.1° is sent. With strong wind the tracking and the "
                          "following stop: the antenna stays into the wind until it calms down."))
        note.setWordWrap(True)
        g.addWidget(note, 5, 0, 1, 3)
        g.setRowStretch(6, 1)
        return page

    def wind_fetch(self):
        if self.wind_busy or not getattr(self.sw, "obs_ok", False):
            if not getattr(self.sw, "obs_ok", False):
                self.wnow.setText(T("Set your locator first"))
            return
        lat, lon = math.degrees(float(self.sw.obs.lat)), math.degrees(float(self.sw.obs.lon))
        self.wind_busy = True

        def run():
            try:
                self.wind = RT.fetch_wind(lat, lon) + (time.time(),)
                self.wind_err = ""
            except Exception as e:
                self.wind_err = str(e)[:80]
            self.wind_busy = False
        threading.Thread(target=run, daemon=True).start()

    def wind_step(self):
        if self.wind is None:
            if getattr(self, "wind_err", ""):
                self.wnow.setText(T("Wind not available") + ": " + self.wind_err)
            return
        sp, gu, frm, t = self.wind
        age = int((time.time() - t) / 60)
        self.wnow.setText(f"{T('Wind')} {sp:.0f} km/h · {T('gusts')} {gu:.0f} km/h · {T('from')} {frm:.0f}° "
                          f"· {age} min")
        if not self.won.isChecked():
            return
        strong = (gu if self.wgust.isChecked() else sp) >= self.wkmh.value()
        if not strong:
            self.wind_moved = None
            return
        target = RT.wind_target(frm, self.wmode.currentData())
        if self.wind_moved is not None and abs((target - self.wind_moved + 540) % 360 - 180) < 15:
            return
        if self.sw.rot is None:
            return
        if self.sw.trk_key.isChecked():
            self.sw.trk_key.setChecked(False)
        self.stop_following()
        if self.sw.rotor_goto(target, None):
            self.wind_moved = target
            self.say(f"{T('WIND')} {gu:.0f} km/h: AZ {target:.0f}°")
            if self.sw.log_hook is not None:
                self.sw.log_hook(f"{T('ROTATOR')}: {T('strong wind')} {gu:.0f} km/h -> AZ {target:.0f}°")

    # --- OFFSET -----------------------------------------------------------------------------------------------
    def build_offset(self):
        page = W.QWidget()
        page.setObjectName("rtPage")
        g = W.QGridLayout(page)
        self.oaz = W.QDoubleSpinBox()
        self.oaz.setRange(-180, 180)
        self.oaz.setDecimals(1)
        self.oaz.setSuffix("°")
        self.oaz.setValue(float(self.setting("rot_az_off", 0.0)))
        self.oel = W.QDoubleSpinBox()
        self.oel.setRange(-30, 30)
        self.oel.setDecimals(1)
        self.oel.setSuffix("°")
        self.oel.setValue(float(self.setting("rot_el_off", 0.0)))
        self.oaz.valueChanged.connect(self.offset_changed)
        self.oel.valueChanged.connect(self.offset_changed)
        g.addWidget(W.QLabel(T("Azimuth offset")), 0, 0)
        g.addWidget(self.oaz, 0, 1)
        g.addWidget(W.QLabel(T("Elevation offset")), 1, 0)
        g.addWidget(self.oel, 1, 1)
        g.addWidget(W.QLabel(T("Calibrate: the antenna points now to")), 2, 0)
        self.caz = W.QDoubleSpinBox()
        self.caz.setRange(0, 359.9)
        self.caz.setDecimals(1)
        self.caz.setSuffix("°")
        cal = W.QPushButton(T("CALIBRATE AZ"))
        cal.clicked.connect(self.calibrate)
        hb = W.QHBoxLayout()
        hb.addWidget(self.caz)
        hb.addWidget(cal)
        g.addLayout(hb, 2, 1)
        self.oraw = W.QLabel("")
        g.addWidget(self.oraw, 3, 0, 1, 2)
        note = W.QLabel(T("Shown and aimed direction = controller reading + offset. Calibrate with a known "
                          "direction (a beacon, the Sun, a landmark): the offset is computed for you."))
        note.setWordWrap(True)
        g.addWidget(note, 4, 0, 1, 2)
        g.setRowStretch(5, 1)
        return page

    def offset_changed(self, _v=None):
        self.save("rot_az_off", self.oaz.value())
        self.save("rot_el_off", self.oel.value())
        rot = self.sw.rot
        if isinstance(rot, RT.OffsetRotor):
            rot.az_off, rot.el_off = self.oaz.value(), self.oel.value()

    def offsets(self):
        return self.oaz.value(), self.oel.value()

    def calibrate(self):
        rot = self.sw.rot
        raw = rot.raw.az if isinstance(rot, RT.OffsetRotor) else None
        if raw is None:
            self.say(T("Connect the rotator first"))
            return
        self.oaz.setValue(RT.calibrate(raw, self.caz.value()))
        self.say(f"OFFSET AZ {self.oaz.value():+.1f}°")

    # --- REMOTE -----------------------------------------------------------------------------------------------
    def build_remote(self):
        page = W.QWidget()
        page.setObjectName("rtPage")
        g = W.QGridLayout(page)
        self.r_on = {}
        self.r_port = {}
        rows = (("udp", T("UDP · PstRotator format (N1MM+, Log4OM, DXLog, …)"), RT.UDP_PORT),
                ("tcp", T("TCP · Hamlib rotctld (Gpredict, loggers, scripts)"), RT.TCP_PORT),
                ("web", T("Web page (browser, phone)"), RT.WEB_PORT))
        for i, (k, label, port) in enumerate(rows):
            c = W.QCheckBox(label)
            c.setChecked(self.flag(f"rot_{k}_on"))
            p = W.QSpinBox()
            p.setRange(1024, 65535)
            p.setValue(int(self.setting(f"rot_{k}_port", port)))
            c.toggled.connect(lambda v, k=k: (self.save(f"rot_{k}_on", v), self.start_servers()))
            p.editingFinished.connect(lambda k=k, p=p: (self.save(f"rot_{k}_port", p.value()), self.start_servers()))
            self.r_on[k], self.r_port[k] = c, p
            g.addWidget(c, i, 0, 1, 2)
            g.addWidget(p, i, 2)
        self.r_pin = W.QLineEdit(str(self.setting("rot_web_pin", "")))
        self.r_pin.setPlaceholderText(T("PIN (empty = none)"))
        self.r_pin.editingFinished.connect(lambda: (self.save("rot_web_pin", self.r_pin.text().strip()),
                                                    self.start_servers()))
        g.addWidget(W.QLabel(T("Web page PIN")), 3, 0)
        g.addWidget(self.r_pin, 3, 1, 1, 2)
        self.r_lan = W.QCheckBox(T("Accept commands from the LAN (otherwise only from this PC)"))
        self.r_lan.setChecked(self.flag("rot_remote_lan"))
        self.r_lan.toggled.connect(lambda v: (self.save("rot_remote_lan", v), self.start_servers()))
        g.addWidget(self.r_lan, 4, 0, 1, 3)
        self.r_state = W.QLabel("")
        self.r_state.setWordWrap(True)
        self.r_state.setTextInteractionFlags(QtCore.Qt.TextBrowserInteraction)
        self.r_state.setOpenExternalLinks(True)
        g.addWidget(self.r_state, 5, 0, 1, 3)
        note = W.QLabel(T("UDP: <PST><AZIMUTH>123</AZIMUTH></PST>, <PST><STOP>1</STOP></PST>, <PST><PARK>1</PARK>"
                          "</PST>, AZ? (answer on port + 1). TCP: p, P az el, S, K, q. Remote GOTO obey the travel "
                          "limits and the ramp."))
        note.setWordWrap(True)
        g.addWidget(note, 6, 0, 1, 3)
        g.setRowStretch(7, 1)
        return page

    def start_servers(self):
        bind = "0.0.0.0" if self.r_lan.isChecked() else "127.0.0.1"
        parts = []
        for k, start, stop in (("udp", self.servers.start_udp, self.servers.stop_udp),
                               ("tcp", self.servers.start_tcp, self.servers.stop_tcp),
                               ("web", None, self.servers.stop_web)):
            if not self.r_on[k].isChecked():
                stop()
                continue
            port = self.r_port[k].value()
            ok = (self.servers.start_web(port, bind, self.r_pin.text().strip()) if k == "web"
                  else start(port, bind))
            if not ok:
                parts.append(f"{k.upper()} {port}: {self.servers.errors.get(k, '')}")
            elif k == "web":
                hosts = (RT.lan_addresses() or ["127.0.0.1"]) if bind == "0.0.0.0" else ["127.0.0.1"]
                pin = self.r_pin.text().strip()
                urls = [f"http://{h}:{port}/" + (f"?pin={pin}" if pin else "") for h in hosts[:2]]
                parts.append("WEB " + " · ".join(f'<a style="color:#7cc4ff" href="{u}">{u}</a>' for u in urls))
            else:
                parts.append(f"{k.upper()} {bind}:{port} ✓")
        self.r_state.setText("<br>".join(parts) if parts else T("Remote control off"))

    def remote_step(self):
        rot = self.sw.rot
        online = rot is not None and getattr(rot, "online", False)
        self.remote.update(az=rot.az if online else None, el=(rot.el if online and rot.has_el else None),
                           online=online, has_el=bool(rot is not None and rot.has_el),
                           presets=self.presets, note=self.state.text()[:80])
        for cmd in self.remote.take():
            if cmd[0] == "goto":
                az, el = cmd[1], cmd[2]
                if az is None and rot is not None:
                    az = rot.az
                if az is None:
                    continue
                self.stop_following()
                if self.sw.trk_key.isChecked():
                    self.sw.trk_key.setChecked(False)
                self.sw.rotor_goto(az, el)
                self.say(f"{T('REMOTE')}: GOTO AZ {az:.0f}°" + (f" EL {el:.0f}°" if el is not None else ""))
            elif cmd[0] == "stop":
                self.stop_following()
                self.sw.rotor_stop()
                self.say(T("REMOTE") + ": STOP")
            elif cmd[0] == "park":
                self.park("user")
            elif cmd[0] == "preset" and 0 <= cmd[1] < RT.N_PRESETS:
                self.preset_go(cmd[1])

    # --- timers -----------------------------------------------------------------------------------------------
    def poll(self):
        self.remote_step()
        self.slow += 1
        if self.slow % 4:
            return
        self.astro_step()
        self.wind_step()
        if self.won.isChecked() and (self.wind is None or time.time() - self.wind[3] > 600) and not self.wind_busy \
                and (not hasattr(self, "wind_try") or time.time() - self.wind_try > 120):
            self.wind_try = time.time()
            self.wind_fetch()
        rot = self.sw.rot
        if isinstance(rot, RT.OffsetRotor) and rot.raw.az is not None:
            self.oraw.setText(f"{T('Controller')} AZ {rot.raw.az:.1f}°" +
                              (f" EL {rot.raw.el:.1f}°" if rot.has_el and rot.raw.el is not None else "") +
                              f"  →  AZ {rot.az:.1f}°")

    def map_goto(self, lat, lon):
        """Double click on the map of the ROTATOR window: antenna to that point (great circle)."""
        if not getattr(self.sw, "obs_ok", False):
            return None
        my = (math.degrees(float(self.sw.obs.lat)), math.degrees(float(self.sw.obs.lon)))
        az, km = RT.bearing(my[0], my[1], lat, lon)
        self.stop_following()
        if self.sw.trk_key.isChecked():
            self.sw.trk_key.setChecked(False)
        ok = self.sw.rotor_goto(az, None)
        self.say(f"{T('MAP')}: AZ {az:.0f}° · {km:.0f} km")
        return az, km, ok

    def shutdown(self):
        self.timer.stop()
        self.servers.stop_all()
