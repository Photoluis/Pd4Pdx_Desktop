"""Satellites window (Tools -> Satellites): list, passes, transmitters with Doppler, antenna rotator, RX DSP MONITOR with
signal following and the SSTV AUTO TRACKING PROGRAM (as the Pd4Pdx EXP v0120-v0125).

- SATELLITES: the 60 satellites of the Pd4Pdx list, search / mode / band filters, AZ EL now, next AOS; for the chosen
  one: position, Doppler, next passes and transmitters (SatNOGS DB). Double click on a transmitter = RX DSP MONITOR.
- RX DSP MONITOR: receiver (RTL, Pluto, SDRplay, HackRF, SIM) on the downlink + Doppler of the satellite, demodulator
  from the transmitter (FM / USB / LSB / CW), FOLLOW SIGNAL: the strongest signal in a window around the predicted
  frequency (+-6 kHz FM, +-3 kHz SSB/CW) is followed (lock >= 6 dB over the floor, lost below 4 dB) - can be off.
- ROTATOR: Prosistel D (Wi-Fi or USB, azimuth only) or Combi-Track (AZ + EL); TRACKING follows the chosen satellite
  (pre-positioned on the AOS azimuth 5 minutes before). Nothing moves until TRACKING or GOTO is pressed.
- SSTV AUTO: the next SSTV satellite in view is received in the SSTV window (tracking with the rotator if wanted),
  pictures saved in the gallery; without SSTV for N minutes after the AOS -> the next satellite in the list.

Receive only: nothing in this window transmits."""
import os
import datetime
import math
import threading
import time

import numpy as np
from qt import QtCore, QtGui
from qt import enum_int
from qt import QtWidgets as W

import rotor as R
import rotor_motion as RM
import rotor_limits as RLIM

RM_TEXT = {"STALLED": "STALLED: the axis does not start", "BLOCKED": "BLOCKED before the target",
           "SLOW": "SLOW: much slower than usual"}
import sat_track as S
import satellites
import rotator_view as RV
import sat_voice as SV
import sdr_audio
import source_info as si
from i18n import T, translate_tree
from sstv_widgets import LiveOut, RfScope

CLASS_FILTERS = ("FM", "SSB", "CW", "SSTV", "SSDV", "APRS", "DATA", "DATV")
MODES = ("FM", "USB", "LSB", "CW", "AM")
CW_TONE = 700.0


def fmt_dt(d):
    return d.strftime("%d/%m %H:%M") if d else "—"


# v0.44.0: colour scale of the list (priority: in view, then the nearest AOS)
PRIO = [  # (key, up to seconds before the AOS, background, text)
    ("view", None, (22, 74, 38), "#7dffa0"),
    ("5", 300, (96, 66, 0), "#ffd54a"),
    ("15", 900, (66, 50, 10), "#f2c428"),
    ("60", 3600, (30, 46, 74), "#9cc8ff"),
    ("later", None, None, "#9aa4b5"),
]
NO_PASS_FG = "#5c6470"


class SortItem(W.QTableWidgetItem):
    """Sorted by its key (Qt.UserRole + 1): names alphabetical, AZ / EL numbers, next AOS by priority."""

    def __lt__(self, other):
        a, b = self.data(QtCore.Qt.UserRole + 1), other.data(QtCore.Qt.UserRole + 1)
        if a is None or b is None or type(a) != type(b):
            return str(a) < str(b)
        return a < b


def prio_of(el, to_aos):
    """Category key of a satellite: el now, seconds to its next AOS (None = no pass)."""
    if el is not None and el > 0:
        return "view"
    if to_aos is None:
        return None
    for key, upto, _bg, _fg in PRIO[1:4]:
        if to_aos <= upto:
            return key
    return "later"


def fmt_mhz(f):
    return f"{f:.4f}" if f else "—"


def big(label, px=18, bold=True):
    f = label.font()
    f.setPixelSize(px)
    f.setBold(bold)
    label.setFont(f)
    return label


class BackgroundPage(W.QWidget):
    """v0.51.0: a page with a picture behind (scaled to cover, cropped, darkened on the left side)."""

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.pic = QtGui.QPixmap(path) if os.path.exists(path) else QtGui.QPixmap()
        self.fitted = None                            # v0.81.1: picture at the size of the page (a chart over it moves)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        r = self.rect()
        if self.pic.isNull():
            return
        if self.fitted is None or self.fitted[0] != r.size():
            self.fitted = (r.size(), self.pic.scaled(r.size(), QtCore.Qt.KeepAspectRatioByExpanding,
                                                     QtCore.Qt.SmoothTransformation))
        scaled = self.fitted[1]
        x, y = (scaled.width() - r.width()) // 2, (scaled.height() - r.height()) // 2
        p.drawPixmap(0, 0, scaled, x, y, r.width(), r.height())
        grad = QtGui.QLinearGradient(0, 0, r.width(), 0)
        grad.setColorAt(0.0, QtGui.QColor(0, 0, 0, 150))
        grad.setColorAt(0.55, QtGui.QColor(0, 0, 0, 60))
        grad.setColorAt(1.0, QtGui.QColor(0, 0, 0, 20))
        p.fillRect(r, grad)


class SatWindow(W.QWidget):
    def __init__(self, store=None, sounds=None, open_sstv=None, parent=None, monitor_host=None, open_alerts=None):
        super().__init__(parent)
        self.open_alerts = open_alerts
        # v0.27.0: monitor_host = callable of the main window that shows its RX DSP MONITOR panel: the monitor page
        # (self.monitor_page) lives there, resizable and detachable, not in a tab of this window
        self.monitor_host = monitor_host
        self.mode_hint = None                      # v0.66.0: callable() = class of the mode in use (SSTV, SSDV)
        self.row_host = None                       # v0.45.2: callable(sat, row) of the main window
        self.setWindowTitle("Pd4Pdx Desktop — " + T("Satellites"))
        self.store, self.sounds, self.open_sstv = store, sounds, open_sstv
        self.tle = satellites.read_tle()
        self.txs = S.read_tx()
        self.bodies = {}
        self.next_pass = {}                          # name -> pass tuple (background thread)
        self.sel = None                              # chosen satellite name
        self.rot = None
        self.tracking = None                         # name tracked with the rotator
        self.last_goto = 0.0
        self.mon = None                              # SdrAudio of the monitor
        self.mon_sat = self.mon_row = None
        self.follower = S.Follower()
        self.rf_acc = []
        self.auto = None
        self.rview = None                            # v0.38.0: ROTATOR window
        self.motion = RM.Motion()                    # v0.53.0: speed, direction, alarms of the rotator
        self.ramp = RLIM.RampDriver()                # v0.57.0: soft start / stop with GOTO steps
        self.motion_alarm = None                     # (axis, alarm, time) of the last alarm raised
        self.log_hook = None                         # the main window's log
        self.sel_passes, self.sel_track = [], []
        lay = W.QVBoxLayout(self)
        top = W.QHBoxLayout()
        self.loc = W.QLineEdit(str(self.setting("locator", "")))
        self.loc.setPlaceholderText("JN00AA")
        self.loc.setMaximumWidth(90)
        self.loc.setToolTip(T("Your Maidenhead locator (4 or 6 characters): passes and Doppler are computed for it"))
        self.loc.editingFinished.connect(self.locator_changed)
        self.update_button = W.QPushButton(T("Update elements and transmitters"))
        self.update_button.setToolTip(T("CelesTrak elements and SatNOGS DB transmitters (internet, ~10 s)"))
        self.update_button.clicked.connect(self.update_data)
        self.info = W.QLabel("")
        top.addWidget(W.QLabel(T("Locator")))
        top.addWidget(self.loc)
        top.addWidget(self.update_button)
        top.addWidget(self.info, 1)
        lay.addLayout(top)
        self.tabs = W.QTabWidget()
        self.tabs.addTab(self.build_sats(), T("SATELLITES"))
        self.monitor_page = self.build_monitor()
        if monitor_host is None:
            self.tabs.addTab(self.monitor_page, "RX DSP MONITOR")
        self.rotor_page = self.build_rotor()       # v0.78.0 (the user): shown in the ROTATOR window, not in a tab here
        self.tabs.addTab(self.build_auto(), "SSTV AUTO")
        lay.addWidget(self.tabs, 1)
        self.make_observer()
        self.fill_list()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.mon_timer = QtCore.QTimer(self)
        self.mon_timer.setInterval(100)
        self.mon_timer.timeout.connect(self.mon_poll)
        self.motion_timer = QtCore.QTimer(self)
        self.motion_timer.setInterval(250)
        self.motion_timer.timeout.connect(self.motion_poll)
        self.refresh_passes()
        translate_tree(self)
        translate_tree(self.rotor_page)
        self.status_data()

    # --- settings -----------------------------------------------------------------------------------------------
    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def save_setting(self, key, value):
        if self.store is not None:
            self.store.setValue(key, value)

    def sound(self, event):
        if self.sounds is not None:
            try:
                self.sounds.play(event)
            except Exception:
                pass

    def make_observer(self):
        try:
            lat, lon = S.loc_to_ll(self.loc.text())
            self.obs = S.observer(lat, lon)
            self.obs_ok = True
        except ValueError:
            self.obs = S.observer(0.0, 0.0)
            self.obs_ok = False

    def locator_changed(self):
        self.save_setting("locator", self.loc.text().strip().upper())
        self.loc.setText(self.loc.text().strip().upper())
        self.make_observer()
        self.refresh_passes()

    def status_data(self):
        n = sum(len(v) for v in self.txs.values())
        msg = f"{len(self.tle)} " + T("elements") + f" · {n} " + T("transmitters")
        if not self.tle:
            msg = T("No elements yet: press 'Update elements and transmitters'")
        if not self.obs_ok:
            msg += " · " + T("set your locator")
        self.info.setText(msg)

    def update_data(self):
        self.update_button.setEnabled(False)
        self.info.setText(T("updating…"))

        def work():
            err = []
            try:
                satellites.update()
            except Exception as e:
                err.append(f"CelesTrak: {e}")
            try:
                S.update_tx()
            except Exception as e:
                err.append(f"SatNOGS: {e}")
            QtCore.QMetaObject.invokeMethod(self, "data_updated", QtCore.Qt.QueuedConnection,
                                            QtCore.Q_ARG(str, " · ".join(err)))
        threading.Thread(target=work, daemon=True).start()

    @QtCore.pyqtSlot(str)
    def data_updated(self, err):
        self.update_button.setEnabled(True)
        self.tle, self.txs, self.bodies = satellites.read_tle(), S.read_tx(), {}
        self.fill_list()
        self.refresh_passes()
        self.status_data()
        if err:
            self.info.setText(self.info.text() + " · " + err)

    def body(self, name):
        if not name:                                 # a plain frequency (band click, memory): no satellite
            return None
        if name not in self.bodies:
            self.bodies[name] = S.body(name, self.tle)
        return self.bodies[name]

    # --- SATELLITES tab -----------------------------------------------------------------------------------------
    def build_sats(self):
        page = W.QWidget()
        lay = W.QHBoxLayout(page)
        left = W.QVBoxLayout()
        f = W.QHBoxLayout()
        self.search = W.QLineEdit()
        self.search.setPlaceholderText(T("Search"))
        self.cls = W.QComboBox()
        self.cls.addItem(T("All modes"), "")
        for c in CLASS_FILTERS:
            self.cls.addItem(T(c) if c == "DATA" else c, c)
        self.band = W.QComboBox()
        self.band.addItem(T("All bands"), ())
        for label, codes in S.BAND_FILTERS:
            self.band.addItem(label, codes)
        for w in (self.search, self.cls, self.band):
            f.addWidget(w)
        self.search.textChanged.connect(lambda _t: self.fill_list())
        self.cls.currentIndexChanged.connect(lambda _i: self.fill_list())
        self.band.currentIndexChanged.connect(lambda _i: self.fill_list())
        left.addLayout(f)
        self.table = W.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([T("Satellite"), T("Modes"), "AZ", "EL", T("Next AOS (UTC)")])
        self.table.horizontalHeader().setSectionsClickable(True)     # v0.44.0: click = sort by that column
        self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.horizontalHeader().setToolTip(T("Click a column to sort · Next AOS = priority (in view first)"))
        self.sort_col = int(self.setting("sat_sort_col", 4) or 4)
        self.sort_order = int(self.setting("sat_sort_order", 0) or 0)
        self.table.horizontalHeader().sortIndicatorChanged.connect(self.sort_changed)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        hh = self.table.horizontalHeader()             # v0.44.0: room for the next AOS with its countdown
        for c, mode in ((0, W.QHeaderView.ResizeToContents), (1, W.QHeaderView.Interactive),
                        (2, W.QHeaderView.ResizeToContents), (3, W.QHeaderView.ResizeToContents),
                        (4, W.QHeaderView.Stretch)):
            hh.setSectionResizeMode(c, mode)
        hh.resizeSection(1, 150)
        self.table.itemSelectionChanged.connect(self.choose)
        left.addWidget(self.table, 1)
        left.addWidget(self.build_legend())
        left.addWidget(self.build_voice())
        lay.addLayout(left, 5)
        right = W.QVBoxLayout()
        self.title = big(W.QLabel(T("Choose a satellite")), 22)
        self.pos = big(W.QLabel(""), 16, False)
        self.note = W.QLabel("")
        self.note.setWordWrap(True)
        right.addWidget(self.title)
        right.addWidget(self.pos)
        right.addWidget(self.note)
        vis = W.QHBoxLayout()                        # v0.38.0: picture, sky and compass of the chosen pass
        self.sphoto = si.SatPhoto()
        self.ssky = RV.PassSky(title=T("SKY"))
        self.scomp = RV.Compass()
        for w_, k in ((self.sphoto, 4), (self.ssky, 3), (self.scomp, 3)):
            w_.setMinimumSize(200, 200)
            vis.addWidget(w_, k)
        visw = W.QWidget()
        visw.setLayout(vis)
        # v0.48.1: twice as tall as before (520 px), and smaller when the window has no room for it
        visw.setMinimumHeight(200)
        visw.setMaximumHeight(520)
        visw.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Expanding)
        right.addWidget(visw, 3)
        self.ptable = W.QTableWidget(0, 4)
        self.ptable.setHorizontalHeaderLabels(["AOS (UTC)", "LOS", T("Max EL"), "AZ AOS → LOS"])
        self.ptable.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.ptable.verticalHeader().hide()
        self.ptable.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.ptable.setMaximumHeight(170)
        self.ptable.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.ptable.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.ptable.itemSelectionChanged.connect(lambda: self.show_pass(self.ptable.currentRow()))
        right.addWidget(W.QLabel(T("Next passes")))
        right.addWidget(self.ptable)
        right.addWidget(W.QLabel(T("Transmitters (double click: RX DSP MONITOR on the downlink with Doppler)")))
        self.ttable = W.QTableWidget(0, 5)
        self.ttable.setHorizontalHeaderLabels([T("Type"), T("Mode"), "UL MHz", "DL MHz", T("DL now (Doppler)")])
        self.ttable.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.ttable.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.ttable.verticalHeader().hide()
        self.ttable.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.ttable.cellDoubleClicked.connect(lambda r, _c: self.monitor_row(r, user=True))
        self.ttable.setMinimumHeight(140)
        right.addWidget(self.ttable, 2)
        keys = W.QHBoxLayout()
        self.mon_key = W.QPushButton("📡 RX DSP MONITOR")
        self.mon_key.clicked.connect(self.monitor_key)
        self.trk_key = W.QPushButton(T("TRACKING (rotator)"))
        self.trk_key.setCheckable(True)
        self.trk_key.toggled.connect(self.toggle_tracking)
        keys.addWidget(self.mon_key)
        keys.addWidget(self.trk_key)
        right.addLayout(keys)
        lay.addLayout(right, 6)
        return page

    def build_legend(self):
        w = W.QWidget()
        row = W.QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        for key, label in (("view", T("in view")), ("5", "AOS < 5 min"), ("15", "< 15 min"), ("60", "< 60 min"),
                           ("later", T("later"))):
            _k, _u, bg, fg = next(x for x in PRIO if x[0] == key)
            chip = W.QLabel(label)
            chip.setAlignment(QtCore.Qt.AlignCenter)
            back = f"background: rgb{bg};" if bg else "border: 1px solid #3a4250;"
            chip.setStyleSheet(f"{back} color: {fg}; padding: 2px 8px; border-radius: 3px; font-weight: bold;")
            row.addWidget(chip)
        row.addStretch(1)
        return w

    def build_voice(self):
        """v0.44.0: spoken alerts (English) for the chosen satellite."""
        box = W.QGroupBox(T("Voice alerts (English)"))
        row = W.QHBoxLayout(box)
        self.v_on = W.QCheckBox(T("On"))
        self.v_on.setChecked(str(self.setting("sat_voice_on", "true")).lower() in ("true", "1"))
        self.v_kind = W.QComboBox()
        for k, (label, *_r) in SV.VOICES.items():
            self.v_kind.addItem(T(label), k)
        self.v_kind.setCurrentIndex(max(0, self.v_kind.findData(str(self.setting("sat_voice_kind", "m1")))))
        self.v_vol = W.QSlider(QtCore.Qt.Horizontal)
        self.v_vol.setRange(0, 100)
        self.v_vol.setValue(int(self.setting("sat_voice_vol", 70) or 70))
        self.v_vol.setMaximumWidth(140)
        self.v_every = W.QComboBox()
        for sec in SV.EVERY:
            self.v_every.addItem(T("never") if sec == 0 else f"{sec // 60} min", sec)
        self.v_every.setCurrentIndex(max(0, self.v_every.findData(int(self.setting("sat_voice_every", 0) or 0))))
        self.v_every.setToolTip(T("Azimuth and elevation spoken during the pass"))
        test = W.QPushButton(T("Test"))
        test.clicked.connect(self.voice_test)
        voices = W.QPushButton(T("Voices…"))
        voices.setToolTip(T("Which Windows voices are used; install the missing English ones"))
        voices.clicked.connect(lambda: voice_dialog(self))
        row.addWidget(self.v_on)
        row.addWidget(W.QLabel(T("Voice")))
        row.addWidget(self.v_kind)
        row.addWidget(W.QLabel(T("Volume")))
        row.addWidget(self.v_vol)
        row.addWidget(W.QLabel(T("Position every")))
        row.addWidget(self.v_every)
        row.addWidget(test)
        row.addWidget(voices)
        if self.open_alerts:                                      # v0.68.0
            phone = W.QPushButton("📱 " + T("Phone…"))
            phone.setToolTip(T("Pass alerts on the phone"))
            phone.clicked.connect(lambda: self.open_alerts())
            row.addWidget(phone)
        row.addStretch(1)
        for sig in (self.v_on.toggled, self.v_kind.currentIndexChanged, self.v_vol.valueChanged,
                    self.v_every.currentIndexChanged):
            sig.connect(lambda *_a: self.voice_settings())
        self.announcer = SV.Announcer()
        self.speaker = None
        self.voice_passes = []
        return box

    def voice(self):
        """The speaker, made at the first phrase (voice_play = a fake player for the tests)."""
        if self.speaker is None:
            self.speaker = SV.Speaker(getattr(self, "voice_play", None))
        sp = self.speaker
        sp.on, sp.key, sp.volume = self.v_on.isChecked(), self.v_kind.currentData(), self.v_vol.value() / 100
        return sp

    def eq_set(self, bands, key):
        """v0.57.0: new EQ bands (heard at once) and saved."""
        self.eq.set_bands(bands)
        self.eq_preset = key
        self.save_setting("rx_eq_preset", key)
        self.save_setting("rx_eq_bands", self.eq.to_json())
        i = self.meq.findData(key)
        if i >= 0 and self.meq.currentIndex() != i:
            self.meq.blockSignals(True)
            self.meq.setCurrentIndex(i)
            self.meq.blockSignals(False)

    def eq_choose(self, key):
        import param_eq
        if key == "custom":
            self.open_eq()
            return
        self.eq_set(param_eq.preset_bands(key), key)
        w = getattr(self, "eq_win", None)
        if w is not None and w.isVisible():
            w.show_bands(self.eq.bands)

    def open_eq(self):
        import eq_window
        w = getattr(self, "eq_win", None)
        if w is None:
            w = self.eq_win = eq_window.EqWindow(self.eq.bands, self.eq_preset, self.eq_set, sdr_audio.FS, self)
            w.setWindowFlag(QtCore.Qt.Window, True)
        w.show()
        w.raise_()
        return w

    def voice_settings(self):
        self.save_setting("sat_voice_on", self.v_on.isChecked())
        self.save_setting("sat_voice_kind", self.v_kind.currentData())
        self.save_setting("sat_voice_vol", self.v_vol.value())
        self.save_setting("sat_voice_every", self.v_every.currentData())
        if self.speaker is not None:
            self.voice()

    def say(self, text):
        if self.v_on.isChecked() and text:
            self.voice().say(text)

    def voice_test(self):
        if self.sel:
            self.say(self.announcer.select(self.sel, self.sel_state(), self.voice_passes, S.utcnow()))
        else:
            self.voice().on = True
            self.voice().say("Pd4Pdx satellite alerts. Voice test.")

    def sel_state(self):
        b = self.body(self.sel) if self.sel else None
        if b is None or not self.obs_ok:
            return None
        try:
            return S.state(b, self.obs)
        except (ValueError, RuntimeError):
            return None

    def voice_tick(self):
        if not self.sel or not self.v_on.isChecked() or self.announcer.name != self.sel:
            return
        now = S.utcnow()
        if self.voice_passes and self.voice_passes[-1][3] < now - datetime.timedelta(seconds=40):
            b = self.body(self.sel)
            try:
                self.voice_passes = S.passes(b, S.observer(str(self.obs.lat), str(self.obs.lon)), None, 48, 6) \
                    if b is not None else []
            except (ValueError, RuntimeError):
                self.voice_passes = []
        for msg in self.announcer.step(self.sel_state(), self.voice_passes, now, self.v_every.currentData() or 0):
            self.say(msg)

    def sort_changed(self, col, order):
        self.sort_col, self.sort_order = col, enum_int(order)
        self.save_setting("sat_sort_col", col)
        self.save_setting("sat_sort_order", enum_int(order))

    def sat_rows(self, name):
        return self.txs.get((name or "").upper(), [])

    def fill_list(self):
        q = self.search.text().strip().upper()
        cls, bands = self.cls.currentData(), self.band.currentData() or ()
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        for s in satellites.SATELLITES:
            name = s[0]
            rows = self.sat_rows(name)
            cl, bd = S.tx_tags(rows)
            if q and q not in name.upper():
                continue
            if cls and cls not in cl:
                continue
            if bands and not any(b in bd for b in bands):
                continue
            i = self.table.rowCount()
            self.table.insertRow(i)
            it = SortItem(name)
            it.setData(QtCore.Qt.UserRole, name)
            it.setData(QtCore.Qt.UserRole + 1, name.lower())
            self.table.setItem(i, 0, it)
            modes = " ".join(cl) or s[3]
            it = SortItem(modes)
            it.setData(QtCore.Qt.UserRole + 1, (modes.lower(), name.lower()))
            self.table.setItem(i, 1, it)
            for c in (2, 3, 4):
                self.table.setItem(i, c, SortItem(""))
        self.table.blockSignals(False)
        self.update_list_positions()
        for i in range(self.table.rowCount()):
            if self.table.item(i, 0).data(QtCore.Qt.UserRole) == self.sel:
                self.table.blockSignals(True)
                self.table.selectRow(i)
                self.table.blockSignals(False)

    def update_list_positions(self):
        """AZ, EL, next AOS and the colour scale; then the rows sorted again (v0.44.0)."""
        now = S.utcnow()
        tbl = self.table
        tbl.blockSignals(True)
        tbl.setSortingEnabled(False)                  # (rows must not move while they are written)
        stale = False
        for i in range(tbl.rowCount()):
            name = tbl.item(i, 0).data(QtCore.Qt.UserRole)
            b = self.body(name)
            st = None
            if b is not None and self.obs_ok:
                try:
                    st = S.state(b, self.obs, now)
                except (ValueError, RuntimeError):
                    st = None
            items = [tbl.item(i, c) for c in range(5)]
            if st is None:
                items[2].setText("—")
                items[3].setText("—")
                items[4].setText("—")
                items[2].setData(QtCore.Qt.UserRole + 1, 999.0)
                items[3].setData(QtCore.Qt.UserRole + 1, -999.0)
                items[4].setData(QtCore.Qt.UserRole + 1, 2e9)
                self.paint_row(items, None)
                continue
            items[2].setText(f"{st['az']:.0f}")
            items[2].setData(QtCore.Qt.UserRole + 1, float(st["az"]))
            items[3].setText(f"{st['el']:.0f}")
            items[3].setData(QtCore.Qt.UserRole + 1, float(st["el"]))
            p = self.next_pass.get(name)
            if p and p[3] < now:
                stale, p = True, None
            geo = abs(st["rate_kms"]) < 0.05 and st["alt_km"] > 30000
            to_aos = None if not p else max(0.0, (p[0] - now).total_seconds())
            if st["el"] > 0:
                if p and p[0] <= now:
                    text = "▲ " + T("in view") + f" · LOS {max(1, round((p[3] - now).total_seconds() / 60))} min"
                else:
                    text = "▲ " + T("in view") + (" · GEO" if geo else "")
                key = -1e6 - float(st["el"])
            elif p:
                text = fmt_dt(p[0]) + f"  {p[2]:.0f}°"
                if to_aos <= 3600:
                    text += f"  · {max(1, int(round(to_aos / 60)))} min"
                key = to_aos
            else:
                text, key = "—", 1e9
            items[4].setText(text)
            items[4].setData(QtCore.Qt.UserRole + 1, float(key))
            self.paint_row(items, prio_of(st["el"], to_aos))
        tbl.setSortingEnabled(True)
        if tbl.horizontalHeader().sortIndicatorSection() != self.sort_col or \
                enum_int(tbl.horizontalHeader().sortIndicatorOrder()) != self.sort_order:
            tbl.horizontalHeader().blockSignals(True)
            tbl.horizontalHeader().setSortIndicator(self.sort_col, QtCore.Qt.SortOrder(self.sort_order))
            tbl.horizontalHeader().blockSignals(False)
        tbl.sortItems(self.sort_col, QtCore.Qt.SortOrder(self.sort_order))
        tbl.blockSignals(False)
        if stale and time.time() - getattr(self, "_np_refresh_t", 0) > 30:
            self._np_refresh_t = time.time()
            self.refresh_passes()

    @staticmethod
    def paint_row(items, prio):
        bg, fg = None, NO_PASS_FG
        for key, _u, b, f in PRIO:
            if key == prio:
                bg, fg = b, f
        for c, it in enumerate(items):
            it.setBackground(QtGui.QBrush(QtGui.QColor(*bg)) if bg else QtGui.QBrush())
            it.setForeground(QtGui.QColor(fg))
            fnt = it.font()
            fnt.setBold(prio in ("view", "5") and c in (0, 3, 4))
            it.setFont(fnt)

    def refresh_passes(self):
        if not self.obs_ok or not self.tle:
            return
        obs_ll = (str(self.obs.lat), str(self.obs.lon))
        names = [s[0] for s in satellites.SATELLITES]

        def work():
            res = {}
            for n in names:
                b = S.body(n, self.tle)
                if b is None:
                    continue
                o = S.observer(*obs_ll)
                try:
                    p = S.passes(b, o, None, 24, 1)
                except (ValueError, RuntimeError):
                    p = []
                if p:
                    res[n] = p[0]
            self.next_pass = res
        threading.Thread(target=work, daemon=True).start()

    def first_row(self, rows):
        """v0.66.0: the row proposed for a satellite: the one of the picture mode in use (SSTV / SSDV) or of the main
        service of the satellite. Before it was always the first (a repeater), and RX DSP MONITOR opened that one."""
        s = satellites.by_name(self.sel)
        want = [self.mode_hint() if self.mode_hint is not None else None, s[3] if s else None]
        for cls in want:
            if cls in ("SSTV", "SSDV"):
                for i, r in enumerate(rows):
                    if r[6] == cls and S.centre(r[3], r[4]):
                        return i
        return 0

    def choose(self):
        r = self.table.currentRow()
        if r < 0:
            return
        self.sel = self.table.item(r, 0).data(QtCore.Qt.UserRole)
        s = satellites.by_name(self.sel)
        self.title.setText(self.sel)
        self.note.setText(s[6] if s else "")
        rows = self.sat_rows(self.sel)
        self.ttable.setRowCount(0)
        for r in rows:
            i = self.ttable.rowCount()
            self.ttable.insertRow(i)
            for c, v in enumerate((T(S.tx_label(r[0], r[6], r[7])), r[5], fmt_mhz(S.centre(r[1], r[2])),
                                   fmt_mhz(S.centre(r[3], r[4])), "")):
                it = W.QTableWidgetItem(v)
                if c == 1 and r[9]:
                    it.setToolTip(r[9])
                self.ttable.setItem(i, c, it)
        if rows:
            self.ttable.selectRow(self.first_row(rows))
        self.ptable.blockSignals(True)
        self.ptable.setRowCount(0)
        self.sel_passes, self.sel_track = [], []
        self.sphoto.set_satellite(self.sel)
        b = self.body(self.sel)
        if b is not None and self.obs_ok:
            try:
                ps = S.passes(b, S.observer(str(self.obs.lat), str(self.obs.lon)), None, 48, 6)
            except (ValueError, RuntimeError):
                ps = []
            self.sel_passes = ps
            for aos, _tca, mx, los, az0, az1 in ps:
                i = self.ptable.rowCount()
                self.ptable.insertRow(i)
                for c, v in enumerate((aos.strftime("%d/%m %H:%M:%S"), los.strftime("%H:%M:%S"), f"{mx:.1f}°",
                                       f"{az0:.0f}° → {az1:.0f}°")):
                    self.ptable.setItem(i, c, W.QTableWidgetItem(v))
        self.ptable.blockSignals(False)
        if self.sel_passes:
            self.ptable.selectRow(0)
        self.show_pass(0 if self.sel_passes else -1)
        self.trk_key.setText(T("TRACKING (rotator)") + f" · {self.sel}")
        self.show_position()
        self.voice_passes = list(self.sel_passes)        # v0.44.0: spoken alerts for this satellite
        msg = self.announcer.select(self.sel, self.sel_state(), self.voice_passes, S.utcnow())
        self.say(msg)
        if self.rview is not None and self.rview.isVisible():
            self.rview.show_satellite(self.sel)

    def show_pass(self, i):
        """v0.38.0: sky track and compass of the chosen pass (the first one when a satellite is chosen)."""
        b = self.body(self.sel) if self.sel else None
        if b is None or not self.obs_ok or not 0 <= i < len(self.sel_passes):
            self.sel_track = []
            self.scomp.set_pass([], None, "")
            self.live_visuals()
            return
        aos, tca, mx, los, _a0, _a1 = self.sel_passes[i]
        obs = S.observer(str(self.obs.lat), str(self.obs.lon))
        self.sel_track = RV.pass_track(b, obs, aos, los, 15)
        tca_az = S.state(b, obs, tca)["az"]
        self.scomp.set_pass([a for _t, a, _e in self.sel_track], tca_az,
                            f"{aos:%d/%m %H:%M}  EL MAX {mx:.0f}°")
        self.live_visuals()

    def live_visuals(self, st=None):
        """Satellite now and rotator on the sky and on the compass."""
        rot = self.rot
        rotor = (rot.az, rot.el) if rot is not None and rot.online and rot.az is not None else None
        b = self.body(self.sel) if self.sel else None
        if st is None and b is not None and self.obs_ok:
            try:
                st = S.state(b, self.obs)
            except (ValueError, RuntimeError):
                st = None
        sat = (st["az"], st["el"]) if st else None
        geo = bool(st) and abs(st["rate_kms"]) < 0.05 and st["alt_km"] > 30000
        now = S.utcnow()
        self.ssky.set_data(self.sel_track, now, sat, rotor, geo)
        # v0.38.1: the pass shown is LIVE only while it is in progress, otherwise it is a PREVIEW
        live = geo or (bool(self.sel_track) and self.sel_track[0][0] <= now <= self.sel_track[-1][0])
        self.ssky.set_badge("live" if live else ("preview" if self.sel_track else ""))
        self.scomp.set_live(sat[0] if sat else None, rotor[0] if rotor else None, sat[1] if sat else None,
                            self.sel or "")

    def monitor_key(self):
        self.monitor_row(self.ttable.currentRow(), user=True)
        self.open_rotator_view()

    def open_rotator_view(self, name=None, station=False):
        """v0.38.0: the ROTATOR window (the Pd4Pdx SAT TRACKING HDMI panel) on the chosen satellite."""
        name = name or self.tracking or self.sel
        if self.rview is None:
            self.rview = RV.RotatorView(self, self.store)
        if station and not self.tracking:                 # v0.74.0: a path on the ground, not the last satellite
            self.rview.name = self.rview.name or name
            self.rview.show_station()
        else:
            self.rview.show_satellite(name)
        if not self.rview.isVisible():
            main = next((w for w in W.QApplication.topLevelWidgets() if hasattr(w, "open_sat_images")), None)
            RV.place_on_screen(self.rview, main or self)
        self.rview.raise_()
        self.rview.activateWindow()
        return self.rview

    def open_rotor_settings(self):
        """v0.78.0: the ROTATOR window on its settings page (rotator, limits, ramp, tools)."""
        if self.rview is None or not self.rview.isVisible():
            self.open_rotator_view()
        self.rview.open_settings()

    def show_position(self):
        if not self.sel:
            return
        b = self.body(self.sel)
        if b is None:
            self.pos.setText(T("No elements for this satellite: press 'Update elements and transmitters'"))
            return
        if not self.obs_ok:
            self.pos.setText(T("Set your locator to compute the position"))
            return
        st = S.state(b, self.obs)
        geo = abs(st["rate_kms"]) < 0.05 and st["alt_km"] > 30000
        self.live_visuals(st)
        self.pos.setText(f"AZ {st['az']:.1f}°   EL {st['el']:.1f}°   {st['range_km']:.0f} km   "
                         f"{st['rate_kms']:+.3f} km/s" + ("   GEO" if geo else ""))
        rows = self.sat_rows(self.sel)
        for i, r in enumerate(rows[:self.ttable.rowCount()]):
            dl = S.centre(r[3], r[4])
            if dl:
                d = -st["rate_kms"] * 1000 / S.C * dl * 1e6
                self.ttable.item(i, 4).setText(f"{dl + d / 1e6:.4f}  ({d / 1000:+.2f} kHz)")

    # --- RX DSP MONITOR tab ----------------------------------------------------------------------------------------
    def build_monitor(self):
        page = W.QWidget()
        lay = W.QVBoxLayout(page)
        row = W.QHBoxLayout()
        self.mrx = W.QComboBox()
        for k, name in sdr_audio.RECEIVERS.items():
            self.mrx.addItem(name, k)
        self.mrx.setCurrentIndex(max(0, self.mrx.findData(self.setting("satmon_rx", "rtl"))))
        self.mlo = W.QDoubleSpinBox()
        self.mlo.setRange(0.0, 30000.0)
        self.mlo.setDecimals(6)                      # v0.28.3: the beacon alignment gives Hz (3 decimals = 1 kHz)
        self.mlo.setSuffix(" MHz")
        self.mlo.setSpecialValueText(T("0 = direct"))
        self.mlo.setValue(float(self.setting("satmon_lo", 0.0)))
        self.mlo.setToolTip(T("LO of a converter in front of the receiver (0 = direct reception)"))
        self.mmode = W.QComboBox()
        for m in MODES:
            self.mmode.addItem(m, m)
        self.follow = W.QCheckBox(T("Follow signal"))
        self.follow.setToolTip(T("Follow the strongest signal in a window around the predicted frequency "
                                 "(+-6 kHz FM, +-3 kHz SSB/CW): lock at 6 dB over the floor, lost under 4 dB"))
        # v0.27.0: FOLLOW SIGNAL disabled for now (the user: it made the reception less stable, not more): the
        # receiver stays on the predicted frequency + Doppler + the manual offset; the code is kept for later
        self.follow.setChecked(False)
        self.follow.setEnabled(False)
        self.follow.hide()
        self.vol = W.QSlider(QtCore.Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(self.setting("satmon_vol", 70)))
        self.vol.setMaximumWidth(140)
        self.vol.valueChanged.connect(lambda v: (self.save_setting("satmon_vol", v),
                                                 self.live.out.setVolume(v / 100) if self.live.out else None))
        # v0.56.0 (the user, 29/12): digital noise reduction of the audio to the speakers (denoise.py)
        import denoise
        self.nr = denoise.NoiseReducer(sdr_audio.FS, int(self.setting("rx_nr", 0)))
        self.mnr = W.QComboBox()
        for lv, label in denoise.LABELS.items():
            self.mnr.addItem(label, lv)
        self.mnr.setCurrentIndex(max(0, self.mnr.findData(self.nr.level)))
        self.mnr.setToolTip(T("Noise reduction of the received audio (SSB, CW, AM, FM): 1 light, 2 medium, 3 strong. "
                              "Only what you hear: the decoders get the untouched audio"))
        self.mnr.currentIndexChanged.connect(lambda _i: (self.nr.set_level(self.mnr.currentData()),
                                                         self.save_setting("rx_nr", self.mnr.currentData())))
        # v0.57.0 (the user, 30/12): parametric EQ of the audio to the speakers, after the NR (param_eq.py)
        import param_eq
        self.eq_preset = str(self.setting("rx_eq_preset", "flat") or "flat")
        self.eq = param_eq.ParamEq.from_json(str(self.setting("rx_eq_bands", "") or ""), sdr_audio.FS)
        if self.eq_preset in param_eq.PRESETS and not self.eq.bands:
            self.eq.set_bands(param_eq.preset_bands(self.eq_preset))
        self.meq = W.QComboBox()
        for k, (label, _b) in param_eq.PRESETS.items():
            self.meq.addItem("EQ " + T(label), k)
        self.meq.addItem("EQ " + T("Custom"), "custom")
        self.meq.setCurrentIndex(max(0, self.meq.findData(self.eq_preset)))
        self.meq.setToolTip(T("Parametric equaliser of the received audio (after the NR). EQ… = the 5 bands"))
        self.meq.activated.connect(lambda _i: self.eq_choose(self.meq.currentData()))
        self.meq_edit = W.QPushButton(T("EQ…"))
        self.meq_edit.clicked.connect(self.open_eq)
        self.mstart = W.QPushButton("▶ START")
        self.mstart.setCheckable(True)
        self.mstart.setMinimumWidth(120)
        self.mstart.toggled.connect(self.toggle_monitor)
        for t, w in ((T("Receiver"), self.mrx), ("LO", self.mlo), (T("Mode"), self.mmode), ("", self.follow),
                     (T("Volume"), self.vol), ("", self.mnr), ("", self.meq), ("", self.meq_edit), ("", self.mstart)):
            if t:
                row.addWidget(W.QLabel(t))
            row.addWidget(w)
        lay.addLayout(row)
        self.mtitle = big(W.QLabel(T("Double click a transmitter in SATELLITES")), 20)
        self.mfreq = big(W.QLabel(""), 26)
        self.mfreq.setStyleSheet("color:#32ff6e")
        self.mstate = big(W.QLabel(""), 16, False)
        for w in (self.mtitle, self.mfreq, self.mstate):
            lay.addWidget(w)
        self.mrf = RfScope()
        self.mrf.tune.connect(self.manual_tune)
        lay.addWidget(self.mrf, 1)
        self.live = LiveOut(self)
        self.mmode.currentIndexChanged.connect(lambda _i: self.reopen_monitor())
        self.mlo.valueChanged.connect(lambda v: (self.save_setting("satmon_lo", v), self.reopen_monitor()))
        self.mrx.currentIndexChanged.connect(lambda _i: (self.save_setting("satmon_rx", self.mrx.currentData()),
                                                         self.reopen_monitor()))
        self.manual = 0.0                          # Hz added by a click on the spectrum
        self.voice_hook = None                    # v0.75.0: audio -> decoded speech (DV), None = the audio itself
        self.mon_setup = None                      # v0.34.0: callable(SdrAudio) after every opening
        return page

    def listen_tx(self, name, match, mode=None, dl=None):
        """v0.37.0: RX DSP MONITOR on a transmitter of a satellite whose mode contains `match` (telemetry page);
        True if found. v0.40.0: `dl` (MHz) picks the transmitter on that downlink."""
        rows = self.sat_rows(name)
        for i, row in enumerate(rows):
            c = S.centre(row[3], row[4])
            if match.upper() in (row[5] or "").upper() and c and (dl is None or abs(c - dl) < 0.002):
                self.sel = name.upper()
                self.monitor_row(i, mode)
                return True
        return False

    def monitor_row(self, r, mode=None, user=False):
        rows = self.sat_rows(self.sel or "")
        if not 0 <= r < len(rows):
            return
        row = rows[r]
        if not S.centre(row[3], row[4]):
            self.mstate.setText(T("This transmitter has no downlink"))
            return
        # v0.45.2: a transmitter chosen by the user = the OPERATING MODE of the main window follows its type
        # (CW, voice, telemetry / APRS, SSTV / SSDV, DATV); True = the main window took the reception over
        if user and self.row_host is not None and self.row_host(self.sel, row):
            return
        self.mon_sat, self.mon_row = self.sel, row
        self.manual = 0.0
        if S.centre(row[3], row[4]) > 6000 and self.mlo.value() == 0:      # SHF downlink: through the LNB
            self.mlo.blockSignals(True)
            self.mlo.setValue(float(self.setting("lnb_lo", 9750.0)))
            self.mlo.blockSignals(False)
        elif S.centre(row[3], row[4]) < 6000 and self.mlo.value() > S.centre(row[3], row[4]):
            self.mlo.blockSignals(True)
            self.mlo.setValue(0.0)
            self.mlo.blockSignals(False)
        self.follower.reset()
        self.mmode.blockSignals(True)
        self.mmode.setCurrentIndex(max(0, self.mmode.findData(mode or S.demod_of(row))))
        self.mmode.blockSignals(False)
        self.mtitle.setText(f"{self.sel} · {T(S.tx_label(row[0], row[6], row[7]))} · {row[5]} · DL "
                            f"{fmt_mhz(S.centre(row[3], row[4]))} MHz")
        self.show_monitor()
        if self.auto is not None and self.auto.running:
            self.mstate.setText(T("SSTV AUTO is using the receiver: stop it first"))
            return
        if self.mstart.isChecked():
            self.reopen_monitor()
        else:
            self.mstart.setChecked(True)

    def listen(self, dl_mhz, mode="USB", label="", lo_mhz=None):
        """Receiver on a frequency without a satellite list row (QO-100 NB click): no Doppler, follow off."""
        self.mon_sat = "QO-100" if dl_mhz > 10000 else None
        self.mon_row = ("DOWNLINK", 0.0, 0.0, dl_mhz, dl_mhz, mode, "SSB" if mode != "FM" else "FM", 0, 0, label)
        self.manual = 0.0
        self.follower.reset()
        if lo_mhz is not None and abs(self.mlo.value() - lo_mhz) > 1e-7:
            self.mlo.blockSignals(True)
            self.mlo.setValue(lo_mhz)
            self.mlo.blockSignals(False)
            self.save_setting("satmon_lo", lo_mhz)
        self.follow.setChecked(False)
        self.mmode.blockSignals(True)
        self.mmode.setCurrentIndex(max(0, self.mmode.findData(mode)))
        self.mmode.blockSignals(False)
        self.mtitle.setText(f"{label} · {dl_mhz:.4f} MHz · " + T("click on the spectrum to tune, wheel = fine"))
        self.show_monitor()
        if self.auto is not None and self.auto.running:
            self.mstate.setText(T("SSTV AUTO is using the receiver: stop it first"))
            return
        if self.mstart.isChecked():
            self.open_monitor()
        else:
            self.mstart.setChecked(True)

    def show_monitor(self):
        if self.monitor_host is not None:
            self.monitor_host()
        else:
            self.tabs.setCurrentWidget(self.monitor_page)

    def predicted(self):
        """(nominal DL MHz, Doppler Hz, Doppler known)"""
        dl = S.centre(self.mon_row[3], self.mon_row[4])
        b = self.body(self.mon_sat)
        if b is None or not self.obs_ok:
            return dl, 0.0, False
        st = S.state(b, self.obs, dl_mhz=dl)
        return dl, st["dl_doppler_hz"], True

    def audio_offset(self):
        """Where the signal is from the dial for the demodulator: CW = 700 Hz tone, SSB centre, FM 0."""
        m = self.mmode.currentData()
        return {"CW": CW_TONE, "USB": 1500.0, "LSB": -1500.0}.get(m, 0.0)

    def target_dial(self):
        dl, dop, _k = self.predicted()
        f = dl + (dop + self.manual + self.follower.offset) / 1e6
        if self.mmode.currentData() == "CW":
            f -= CW_TONE / 1e6
        return f

    def toggle_monitor(self, on):
        if on:
            if self.mon_row is None:
                self.mstate.setText(T("Double click a transmitter in SATELLITES"))
                self.set_mstart(False)
                return
            if self.auto is not None and self.auto.running:
                self.mstate.setText(T("SSTV AUTO is using the receiver: stop it first"))
                self.set_mstart(False)
                return
            self.open_monitor()
        else:
            self.close_monitor()
            self.mstate.setText(T("stopped"))

    def set_mstart(self, on):
        self.mstart.blockSignals(True)
        self.mstart.setChecked(on)
        self.mstart.blockSignals(False)
        self.mstart.setText("■ STOP" if on else "▶ START")

    def open_monitor(self):
        self.close_monitor()
        mode = self.mmode.currentData()
        dmode = "USB" if mode == "CW" else mode
        # v0.38.2: CW = narrow filter centred on the tone (before 300-1100 Hz, and the scope tuned like USB)
        band = (CW_TONE - RfScope.CW_BW / 2, CW_TONE + RfScope.CW_BW / 2) if mode == "CW" else (300.0, 3000.0)
        try:
            self.mon = sdr_audio.SdrAudio(self.mrx.currentData(), self.target_dial(), dmode, self.store, band=band,
                                          lo_mhz=self.mlo.value(), owner="RX DSP MONITOR")
        except Exception as e:
            self.mon = None
            self.mstate.setText(f"SDR: {e}")
            self.set_mstart(False)
            return
        self.mrf.setup(self.mon.mid, self.target_dial(), mode if mode == "CW" else dmode)
        if self.mon_setup is not None:               # v0.34.0: the FONIA page applies filter / AGC / squelch
            try:
                self.mon_setup(self.mon)
            except Exception:
                pass
        self.live.start(volume=self.vol.value() / 100)
        self.rf_acc, self.last_follow = [], 0.0
        self.mon_timer.start()
        self.set_mstart(True)
        self.sound("lock")

    def close_monitor(self):
        self.mon_timer.stop()
        if self.mon is not None:
            self.mon.close()
        self.mon = None
        self.live.stop()
        self.set_mstart(False)

    def reopen_monitor(self):
        if self.mon is not None:
            self.open_monitor()

    def manual_tune(self, mhz):
        """Click on the spectrum: the cursor moves there (kept as an offset from the predicted frequency)."""
        if self.mon_row is None:
            return
        self.manual += (mhz - self.target_dial()) * 1e6
        self.follower.reset()

    def mon_poll(self):
        m = self.mon
        if m is None:
            return
        if m.error or not m.running:
            self.mstate.setText(f"SDR: {m.error or T('stopped')}")
            self.close_monitor()
            return
        a = m.take()
        if len(a):
            if m is not getattr(self, "_nr_mon", None):     # a new opening: learn the noise again
                self._nr_mon = m
                self.nr.reset()
            said = self.voice_hook(a) if self.voice_hook is not None else None   # v0.75.0: digital voice
            self.live.write(self.eq.run(self.nr.run(a)) if said is None else said)
        y = m.rf()
        if len(y):
            self.mrf.feed(y)
            self.rf_acc.append(y)
        now = time.time()
        if now - self.last_follow < 0.5:
            return
        self.last_follow = now
        x = np.concatenate(self.rf_acc) if self.rf_acc else np.zeros(0, np.complex64)
        self.rf_acc = []
        dl, dop, known = self.predicted()
        if len(x) >= 4096:
            spec = S.spectrum_db(x[-24000:], 1024)     # 16+ averages: noise peaks stay under 4 dB
            # the spectrum is centred on the dial; the predicted signal is at predicted - dial (+ audio offset)
            centre = (dl + (dop + self.manual) / 1e6 - m.dial) * 1e6
            if self.mmode.currentData() == "CW":
                centre = (dl + (dop + self.manual) / 1e6 - m.dial) * 1e6
            elif self.mmode.currentData() in ("USB", "LSB"):
                centre += self.audio_offset()
            half = S.window_hz(self.mon_row[6], known)
            m.follow_half_hz = half if self.follow.isChecked() else 0.0   # v0.26.2: shown on the main spectrum
            self.follower.step(spec, m.mid, half, self.follow.isChecked(), centre_hz=centre)
        f = self.target_dial()
        if abs(f - m.dial) > 2e-6:
            if not m.set_dial(f):
                self.open_monitor()
                return
            self.mrf.setup(m.mid, f, self.mmode.currentData())
        self.mfreq.setText(f"RX {f + (CW_TONE / 1e6 if self.mmode.currentData() == 'CW' else 0):.6f} MHz  "
                           f"{self.mmode.currentData()}")
        self.mstate.setText(
            ("" if self.mon_sat is None else
             f"Doppler {dop / 1000:+.2f} kHz" + ("" if known else " (" + T("no elements") + ")") + " · ") +
            f"S/N {self.follower.snr:.1f} dB")
        self.mstate.setStyleSheet("")
        foreign = getattr(m.src, "foreign", "")
        if foreign:                                    # v0.47.2: another program retunes our receiver
            self.mstate.setText(T("Pluto retuned by another program") + f": {foreign}")
            self.mstate.setStyleSheet("color:#ff5050;font-weight:bold")

    # --- ROTATOR settings page --------------------------------------------------------------------------------------------
    def build_rotor(self):
        page = BackgroundPage(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rotator_bg.jpg"))
        outer = W.QHBoxLayout(page)                       # v0.51.0: controls on a dark panel, picture behind
        outer.setContentsMargins(14, 14, 14, 14)
        panel = W.QFrame()
        panel.setObjectName("rotorPanel")
        panel.setStyleSheet("QFrame#rotorPanel{background:rgba(10,14,22,215);border:1px solid #2c3a52;"
                            "border-radius:8px} QFrame#rotorPanel QLabel{color:#dfe6ee;background:transparent}")
        panel.setMaximumWidth(900)
        outer.addWidget(panel, 5)
        import rotor_tools_panel                          # v0.57.1: presets, Moon/Sun, wind, offset, remote
        self.rtools = rotor_tools_panel.RotorToolsPanel(self)
        outer.addWidget(self.rtools, 5, QtCore.Qt.AlignTop)
        outer.addStretch(1)
        g = W.QGridLayout(panel)
        self.rkind = W.QComboBox()
        for k, label in R.KINDS:
            self.rkind.addItem(T(label), k)
        self.rkind.setCurrentIndex(max(0, self.rkind.findData(self.setting("rotor_kind", "none"))))
        self.raddr = W.QLineEdit(str(self.setting("rotor_address", "prosistel.local")))
        self.raddr.setToolTip(T("Prosistel Wi-Fi: name or IP of the board. Hamlib rotctld: host:port "
                                "(e.g. localhost:4533, started with rotctld -m MODEL -r PORT)"))
        self.rport = W.QComboBox()
        self.rport.setEditable(True)
        self.fill_ports()
        self.rconnect = W.QPushButton(T("CONNECT"))
        self.rconnect.setCheckable(True)
        self.rconnect.toggled.connect(self.toggle_rotor)
        self.rpos = big(W.QLabel(T("not connected")), 26)
        self.gaz = W.QDoubleSpinBox()
        self.gaz.setRange(0, 359.9)
        self.gaz.setSuffix("°")
        self.gel = W.QDoubleSpinBox()
        self.gel.setRange(0, 90)
        self.gel.setSuffix("°")
        gbtn = W.QPushButton("GOTO")
        gbtn.clicked.connect(lambda: self.rotor_goto(self.gaz.value(), self.gel.value()))
        sbtn = W.QPushButton("STOP")
        sbtn.setStyleSheet("background:#a02020;color:white")
        sbtn.clicked.connect(self.rotor_stop)
        self.minel = W.QSpinBox()
        self.minel.setRange(-5, 30)
        self.minel.setSuffix("°")
        self.minel.setValue(int(self.setting("rotor_min_el", 0)))
        self.minel.valueChanged.connect(lambda v: self.save_setting("rotor_min_el", v))
        self.rstep = W.QDoubleSpinBox()
        self.rstep.setRange(0.5, 15)
        self.rstep.setSuffix("°")
        self.rstep.setValue(float(self.setting("rotor_step", 2.0)))
        self.rstep.valueChanged.connect(lambda v: self.save_setting("rotor_step", v))
        self.rlog = W.QLabel("")
        self.rlog.setWordWrap(True)
        rows = ((T("Rotator"), self.rkind), (T("Network address"), self.raddr), (T("USB port"), self.rport),
                ("", self.rconnect), (T("Position"), self.rpos))
        self.rrow = {}
        for i, (t, w) in enumerate(rows):
            self.rrow[w] = W.QLabel(t)
            g.addWidget(self.rrow[w], i, 0)
            g.addWidget(w, i, 1, 1, 3)
        i = len(rows)
        g.addWidget(W.QLabel("GOTO AZ / EL"), i, 0)
        g.addWidget(self.gaz, i, 1)
        g.addWidget(self.gel, i, 2)
        hb = W.QHBoxLayout()
        hb.addWidget(gbtn)
        hb.addWidget(sbtn)
        g.addLayout(hb, i, 3)
        g.addWidget(W.QLabel(T("Tracking from EL")), i + 1, 0)
        g.addWidget(self.minel, i + 1, 1)
        over = W.QLabel(T("Move when the error is over"))
        over.setWordWrap(True)
        g.addWidget(over, i + 2, 0)
        g.addWidget(self.rstep, i + 2, 1)
        # v0.57.0 (the user): manual travel limits + ramp near the end of travel
        lim = RLIM.Limits.from_settings(self.setting)
        self.lim_box = {}
        lrow = W.QHBoxLayout()
        for key, label, lo, hi, val in (("rot_az_min", "AZ min", 0, 359.9, lim.az_min),
                                        ("rot_az_max", "AZ max", 0, 360, lim.az_max),
                                        ("rot_el_min", "EL min", -5, 90, lim.el_min),
                                        ("rot_el_max", "EL max", 0, 180, lim.el_max)):
            b = W.QDoubleSpinBox()
            b.setRange(lo, hi)
            b.setDecimals(0)
            b.setSuffix("°")
            b.setValue(val)
            b.setToolTip(T("Travel limits of the installed rotator: every GOTO and the tracking stay inside. "
                           "AZ from MIN clockwise to MAX (it may cross North, e.g. 300 -> 60); 0 -> 360 = no limit"))
            b.valueChanged.connect(lambda v, k=key: self.save_setting(k, v))
            self.lim_box[key] = b
            lrow.addWidget(W.QLabel(T(label)))
            lrow.addWidget(b)
        g.addWidget(W.QLabel(T("Travel limits")), i + 3, 0)
        g.addLayout(lrow, i + 3, 1, 1, 3)
        self.ramp_mode = W.QComboBox()
        for k, label in (("off", "OFF"), ("limits", "near the limits"), ("always", "every long move")):
            self.ramp_mode.addItem(T(label), k)
        self.ramp_mode.setCurrentIndex(max(0, self.ramp_mode.findData(self.setting("rot_ramp_mode", "limits"))))
        self.ramp_mode.currentIndexChanged.connect(
            lambda _i: self.save_setting("rot_ramp_mode", self.ramp_mode.currentData()))
        self.ramp_deg = W.QDoubleSpinBox()
        self.ramp_deg.setRange(2, 45)
        self.ramp_deg.setDecimals(0)
        self.ramp_deg.setSuffix("°")
        self.ramp_deg.setValue(float(self.setting("rot_ramp_deg", 10)))
        self.ramp_deg.valueChanged.connect(lambda v: self.save_setting("rot_ramp_deg", v))
        self.ramp_mode.setToolTip(T("Soft start and soft stop: short GOTO steps while the rotator starts and "
                                    "while it arrives (on/off controllers have no speed control)"))
        rrow = W.QHBoxLayout()
        rrow.addWidget(self.ramp_mode)
        rrow.addWidget(W.QLabel(T("over")))
        rrow.addWidget(self.ramp_deg)
        rrow.addStretch(1)
        g.addWidget(W.QLabel(T("Ramp")), i + 4, 0)
        g.addLayout(rrow, i + 4, 1, 1, 3)
        g.addWidget(self.rlog, i + 5, 0, 1, 4)
        # v0.81.1 (the user): speed and movements of the rotator also here, in the free part of the panel
        mbox = W.QWidget()
        ml = W.QVBoxLayout(mbox)
        ml.setContentsMargins(0, 10, 0, 6)
        mh = W.QHBoxLayout()
        mtitle = big(W.QLabel(T("ROTATOR MOTION")), 20)
        mtitle.setStyleSheet(f"color:{RV.C['cyan']}")
        self.ralarms = RV.AlarmBox(self.setting, self.save_setting)
        mh.addWidget(mtitle)
        mh.addStretch(1)
        mh.addWidget(self.ralarms)
        ml.addLayout(mh)
        self.rmotion = RV.MotionPanel(stacked=True)
        self.rmotion.setMinimumHeight(240)
        ml.addWidget(self.rmotion, 1)
        g.addWidget(mbox, i + 7, 0, 1, 4)
        g.setRowStretch(i + 7, 1)
        rnote = W.QLabel(T("The rotator moves only with GOTO or TRACKING. Combi-Track: elevation 0-90°, "
                           "no flip; Prosistel D: azimuth only."))
        rnote.setWordWrap(True)
        g.addWidget(rnote, i + 8, 0, 1, 4)
        self.rkind.currentIndexChanged.connect(lambda _i: self.save_setting("rotor_kind", self.rkind.currentData()))
        self.rkind.currentIndexChanged.connect(lambda _i: self.rotor_fields())
        self.rotor_fields()
        return page

    def show_motion(self):
        """ROTATOR SETTINGS on screen: the motion measured now (called by the ROTATOR window, 4 times a second)."""
        self.ralarms.sync()
        self.rmotion.set_data(self.motion, self.rot, self.ralarms.currentData())

    def rotor_fields(self):
        """v0.78.1 (the user, 31/12): a rotator on the network shows its address only, one on a cable its port only;
        nothing of the connection changes while it is connected."""
        kind = self.rkind.currentData()
        for w, on in ((self.raddr, kind in R.NETWORK_KINDS), (self.rport, kind not in R.NETWORK_KINDS + ("none",))):
            w.setVisible(on)
            self.rrow[w].setVisible(on)
        for w in (self.rkind, self.raddr, self.rport):
            w.setEnabled(self.rot is None)

    def fill_ports(self):
        try:
            from serial.tools import list_ports
            ports = [p.device for p in list_ports.comports()]
        except Exception:
            ports = []
        self.rport.clear()
        self.rport.addItems(ports)
        last = str(self.setting("rotor_port", ""))
        if last:
            if self.rport.findText(last) < 0:
                self.rport.addItem(last)
            self.rport.setCurrentText(last)

    def toggle_rotor(self, on):
        self.switch_rotor(on)
        self.rotor_fields()

    def switch_rotor(self, on):
        if self.rot is not None:
            self.rot.close()
            self.rot = None
        if on:
            kind = self.rkind.currentData()
            self.save_setting("rotor_address", self.raddr.text().strip())
            port = "" if kind in R.NETWORK_KINDS else self.rport.currentText().strip()
            if port:
                self.save_setting("rotor_port", port)
            try:
                self.rot = R.open_rotor(kind, self.raddr.text().strip(), port,
                                         background=True)
                if self.rot is not None and hasattr(self, "rtools"):     # v0.57.1: offset / calibration
                    import rotor_tools as RT
                    self.rot = RT.OffsetRotor(self.rot, *self.rtools.offsets())
            except Exception as e:
                self.rlog.setText(f"{T('Rotator')}: {e}")
                self.rot = None
            if self.rot is None:
                self.rconnect.blockSignals(True)
                self.rconnect.setChecked(False)
                self.rconnect.blockSignals(False)
                if kind == "none":
                    self.rlog.setText(T("Choose a rotator"))
                return
            self.rconnect.setText(T("DISCONNECT"))
            self.motion = RM.Motion(az_wraps=not getattr(self.rot, "combi", False))
            self.motion_alarm = None
            self.motion_timer.start()
        else:
            self.motion_timer.stop()
            self.motion.stop()
            self.motion_alarm = None
            self.rconnect.setText(T("CONNECT"))
            self.rpos.setText(T("not connected"))
            if self.trk_key.isChecked():
                self.trk_key.setChecked(False)

    def rotor_goto(self, az, el=None):
        if self.rot is None:
            self.rlog.setText(T("Connect the rotator first"))
            return False
        el = el if self.rot.has_el else None
        lim = self.limits()
        az, el, clipped = lim.clamp(az, el)               # v0.57.0: manual travel limits
        cur_el = self.rot.el if self.rot.has_el else None
        mode = self.ramp_mode.currentData() if hasattr(self, "ramp_mode") else "off"
        deg = self.ramp_deg.value() if hasattr(self, "ramp_deg") else 10.0
        pts = RLIM.plan(lim, self.rot.az, cur_el, az, el, deg, mode)
        first = self.ramp.start(pts, time.time())
        ok = self.send_goto(*first)
        self.rlog.setText(f"GOTO AZ {az:.1f}" + (f" EL {el:.1f}" if el is not None else "") +
                          (f" · {T('limited to')} {lim.describe()}" if clipped else "") +
                          (f" · {T('ramp')} {len(pts) - 1} {T('steps')}" if len(pts) > 1 else "") +
                          ("" if ok else " · " + self.rot.error))
        return ok

    def limits(self):
        if hasattr(self, "lim_box"):
            v = {k: b.value() for k, b in self.lim_box.items()}
            return RLIM.Limits(v["rot_az_min"], v["rot_az_max"], v["rot_el_min"], v["rot_el_max"])
        return RLIM.Limits.from_settings(self.setting)

    def send_goto(self, az, el):
        ok = self.rot.goto(az, el)
        self.last_goto = time.time()
        if ok:
            self.motion.goto(time.time(), az, el, self.rot.az, self.rot.el if self.rot.has_el else None)
        return ok

    def rotor_stop(self):
        if self.trk_key.isChecked():
            self.trk_key.setChecked(False)
        if self.rot is not None:
            self.rot.stop()
            self.rlog.setText("STOP")
        self.ramp.stop()
        self.motion.stop()
        self.motion_alarm = None

    # --- v0.53.0: motion of the rotator and its alarms ---------------------------------------------------------
    def alarm_mode(self):
        m = str(self.setting("rot_alarms", "on")).lower()
        return m if m in ("on", "quiet", "off") else "on"

    def motion_poll(self):
        r = self.rot
        if r is None or not getattr(r, "online", False) or r.az is None:
            return
        for axis, alarm in self.motion.feed(time.time(), r.az, r.el if r.has_el else None):
            self.rotor_alarm(axis, alarm)
            self.ramp.stop()                              # an alarm ends the ramp too
        nxt = self.ramp.feed(time.time(), r.az, r.el if r.has_el else None)
        if nxt is not None:
            self.send_goto(*nxt)

    def rotor_alarm(self, axis, alarm):
        """STALLED / BLOCKED / SLOW of an axis: text in the ROTATOR settings and window, sound (ON), nothing (OFF)."""
        mode = self.alarm_mode()
        if mode == "off":
            return
        self.motion_alarm = (axis, alarm, time.time())
        self.rlog.setText(f"⚠ {axis} {T(RM_TEXT[alarm])}")
        if mode == "on":
            self.sound("rot_alarm")
        if self.log_hook is not None:
            self.log_hook(f"{T('ROTATOR')} {axis}: {T(RM_TEXT[alarm])}")

    def toggle_tracking(self, on, name=None):
        if on:
            name = name or self.sel
            if not name or self.rot is None:
                self.rlog.setText(T("Choose a satellite and connect the rotator (ROTATOR SETTINGS)"))
                if name:
                    self.open_rotator_view(name)
                self.trk_key.blockSignals(True)
                self.trk_key.setChecked(False)
                self.trk_key.blockSignals(False)
                return False
            self.tracking = name
            self.trk_key.setText(T("STOP TRACKING") + f" · {name}")
            self.sound("slot")
            self.open_rotator_view(name)
        else:
            self.tracking = None
            self.trk_key.setText(T("TRACKING (rotator)") + (f" · {self.sel}" if self.sel else ""))
        return True

    def track_step(self):
        b = self.body(self.tracking)
        if b is None or self.rot is None or not self.obs_ok:
            return
        st = S.state(b, self.obs)
        target = R.aim(st["az"], st["el"], self.rot.has_el, float(self.minel.value()))
        if target is None:                                  # below: wait on the AOS azimuth (5 minutes before)
            p = self.next_pass.get(self.tracking)
            if p and 0 < (p[0] - S.utcnow()).total_seconds() < 300:
                target = (p[4] % 360, 0.0 if self.rot.has_el else None)
            else:
                return
        az, el = target
        az, el, _clip = self.limits().clamp(az, el if self.rot.has_el else None)   # v0.57.0: stays at the limit
        if self.ramp.active():                             # a ramp in progress ends first
            return
        if R.needs_move(self.rot.az, self.rot.el, az, el, self.rstep.value()) and time.time() - self.last_goto > 2:
            self.rotor_goto(az, el)

    # --- SSTV AUTO tab ------------------------------------------------------------------------------------------
    def build_auto(self):
        page = W.QWidget()
        lay = W.QVBoxLayout(page)
        row = W.QHBoxLayout()
        self.amin = W.QSpinBox()
        self.amin.setRange(0, 60)
        self.amin.setSuffix("°")
        self.amin.setValue(int(self.setting("sstva_min_el", 15)))
        self.anosig = W.QSpinBox()
        self.anosig.setRange(1, 15)
        self.anosig.setSuffix(" min")
        self.anosig.setValue(int(self.setting("sstva_nosig_min", 5)))
        self.arot = W.QCheckBox(T("Track with the rotator"))
        self.arot.setChecked(str(self.setting("sstva_rotor", "false")).lower() == "true")
        self.arx = W.QComboBox()
        for k, name in sdr_audio.RECEIVERS.items():
            self.arx.addItem(name, k)
        self.arx.setCurrentIndex(max(0, self.arx.findData(self.setting("sstva_rx", "rtl"))))
        self.astart = W.QPushButton("▶ " + T("START PROGRAM"))
        self.astart.setCheckable(True)
        self.astart.setMinimumWidth(180)
        self.astart.toggled.connect(self.toggle_auto)
        for t, w in ((T("Minimum EL"), self.amin), (T("Next satellite without SSTV after"), self.anosig),
                     ("", self.arot), (T("Receiver"), self.arx), ("", self.astart)):
            if t:
                row.addWidget(W.QLabel(t))
            row.addWidget(w)
        for w, k in ((self.amin, "sstva_min_el"), (self.anosig, "sstva_nosig_min")):
            w.valueChanged.connect(lambda v, k=k: self.save_setting(k, v))
        self.arot.toggled.connect(lambda v: self.save_setting("sstva_rotor", v))
        self.arx.currentIndexChanged.connect(lambda _i: self.save_setting("sstva_rx", self.arx.currentData()))
        lay.addLayout(row)
        self.astate = big(W.QLabel(T("Program stopped")), 20)
        self.aimages = big(W.QLabel(""), 16, False)
        lay.addWidget(self.astate)
        lay.addWidget(self.aimages)
        lay.addWidget(W.QLabel(T("Next SSTV passes (UTC)")))
        self.aplan = W.QTableWidget(0, 5)
        self.aplan.setHorizontalHeaderLabels([T("Satellite"), "AOS", "LOS", T("Max EL"), "DL MHz"])
        self.aplan.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.aplan.verticalHeader().hide()
        self.aplan.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        lay.addWidget(self.aplan, 1)
        self.alog = W.QPlainTextEdit()
        self.alog.setReadOnly(True)
        self.alog.setMaximumHeight(140)
        lay.addWidget(self.alog)
        lay.addWidget(W.QLabel(T("The pictures go to the SSTV gallery. Receive only.")))
        return page

    def toggle_auto(self, on):
        if on:
            if not self.obs_ok or not self.tle:
                self.astate.setText(T("Set your locator and update the elements first"))
                self.astart.blockSignals(True)
                self.astart.setChecked(False)
                self.astart.blockSignals(False)
                return
            if self.mon is not None:
                self.close_monitor()
            self.auto = SstvAuto(self)
            self.auto.start()
            self.astart.setText("■ " + T("STOP PROGRAM"))
        else:
            if self.auto is not None:
                self.auto.stop("stopped by the user")
            self.auto = None
            self.astart.setText("▶ " + T("START PROGRAM"))
            self.astate.setText(T("Program stopped"))

    def alog_line(self, text):
        self.alog.appendPlainText(datetime.datetime.utcnow().strftime("%H:%M:%S ") + text)

    def show_plan(self, plan):
        self.aplan.setRowCount(0)
        for aos, los, mx, name, dl in plan[:8]:
            i = self.aplan.rowCount()
            self.aplan.insertRow(i)
            for c, v in enumerate((name, fmt_dt(aos), los.strftime("%H:%M"), f"{mx:.0f}°", f"{dl:.4f}")):
                self.aplan.setItem(i, c, W.QTableWidgetItem(v))

    # --- every second -------------------------------------------------------------------------------------------
    def tick(self):
        if self.isVisible() and self.tabs.currentIndex() == 0:
            self.update_list_positions()
            self.show_position()
        if self.rot is not None:
            if self.rot.online and self.rot.az is not None:
                self.rpos.setText(f"AZ {self.rot.az:.1f}°" + (f"   EL {self.rot.el:.1f}°" if self.rot.el is not None
                                                                else ""))
            elif self.rot.error:
                self.rpos.setText(self.rot.error)
        if self.tracking:
            self.track_step()
        if self.auto is not None:
            self.auto.tick()
        self.voice_tick()
        if int(time.time()) % 600 == 0:
            self.refresh_passes()

    def closeEvent(self, e):
        if self.monitor_host is None:                # in the main window the monitor goes on without this window
            self.close_monitor()
        if self.auto is not None:
            self.auto.stop("window closed")
            self.auto = None
            self.astart.blockSignals(True)
            self.astart.setChecked(False)
            self.astart.blockSignals(False)
            self.astart.setText("▶ " + T("START PROGRAM"))
        if self.trk_key.isChecked():
            self.trk_key.setChecked(False)
        if self.rview is not None:
            self.rview.close()
        super().closeEvent(e)


class SstvAuto:
    """SSTV AUTO TRACKING PROGRAM: next SSTV pass -> SSTV window RX on the downlink with Doppler (and rotator),
    pictures counted; no VIS/sync within NOSIG minutes after max(AOS, start) -> next satellite; end at LOS + 20 s."""

    def __init__(self, win, now=None):
        self.w = win
        self.now = now or S.utcnow                 # clock (the tests pass a simulated one)
        self.running = False
        self.skip = set()
        self.plan, self.plan_t = [], 0.0
        self.cur = None                            # (aos, los, maxel, name, dl) in progress
        self.images = 0
        self.got = False
        self.started = None
        self.sstv = None

    def log(self, text):
        self.w.alog_line(text)

    def start(self):
        self.running = True
        self.log(T("Program started"))
        self.replan()

    def replan(self):
        w = self.w
        self.plan = S.sstv_plan(S.observer(str(w.obs.lat), str(w.obs.lon)), self.now(), 12,
                                float(w.amin.value()), self.skip, w.tle, w.txs)
        self.plan_t = time.time()
        w.show_plan(self.plan)

    def picture(self, _path):
        if self.cur is not None:
            self.images += 1
            self.got = True
            self.log(f"{self.cur[3]}: " + T("picture saved"))
            self.w.sound("slot")

    def tick(self):
        if not self.running:
            return
        w, now = self.w, self.now()
        if self.cur is None:
            if time.time() - self.plan_t > 60:
                self.replan()
            if not self.plan:
                w.astate.setText(T("No SSTV pass in the next 12 hours"))
                return
            aos, los, mx, name, dl = self.plan[0]
            wait = (aos - now).total_seconds()
            if wait > S.LEAD_S:
                w.astate.setText(f"{T('WAITING')} · {name} · AOS {aos.strftime('%H:%M')} UTC " +
                                 T("in") + f" {int(wait // 60)} min · EL {mx:.0f}°")
                return
            self.begin(self.plan[0])
            return
        aos, los, mx, name, dl = self.cur
        rx = self.sstv.rx if self.sstv is not None else None
        if rx is None or rx.sdr is None:
            self.end("receiver error" + (f": {rx.state.text()}" if rx is not None else ""))
            return
        b = w.body(name)
        if b is not None:
            st = S.state(b, w.obs, now, dl_mhz=dl)
            f = round(dl + st["dl_doppler_hz"] / 1e6, 5)
            if abs(f - rx.dial.value()) >= 0.0005:            # 500 Hz steps (FM)
                rx.dial.setValue(f)
            el = st["el"]
        else:
            el = 0.0
        if rx.dec is not None and rx.dec.mode is not None:
            self.got = True
        state = T("RECEIVING") if rx.dec is not None and rx.dec.mode is not None else T("LISTENING")
        w.astate.setText(f"{state} · {name} · EL {el:.0f}° · LOS {los.strftime('%H:%M')} UTC")
        w.aimages.setText(f"{T('Pictures of this program')}: {self.images}")
        limit = max(aos, self.started) + datetime.timedelta(minutes=w.anosig.value())
        if not self.got and now > limit:
            self.end(T("no SSTV signal") + f" ({w.anosig.value()} min)")
        elif now > los + datetime.timedelta(seconds=S.END_AFTER_LOS_S):
            self.end("LOS")

    def begin(self, p):
        w = self.w
        aos, los, mx, name, dl = p
        self.cur, self.got, self.started = p, False, max(self.now(), aos - datetime.timedelta(seconds=S.LEAD_S))
        self.log(f"{name}: AOS {aos.strftime('%H:%M:%S')} LOS {los.strftime('%H:%M:%S')} EL {mx:.0f}° DL {dl:.4f}")
        if w.open_sstv is None:
            self.end("no SSTV window")
            return
        self.sstv = w.open_sstv()
        rx = self.sstv.rx
        try:
            rx.saved.disconnect(self.picture)
        except TypeError:
            pass
        rx.saved.connect(self.picture)
        rx.source.setCurrentIndex(max(0, rx.source.findData("sdr")))
        rx.receiver.setCurrentIndex(max(0, rx.receiver.findData(w.arx.currentData())))
        for x in (rx.lo, rx.dial, rx.dmode):
            x.blockSignals(True)
        rx.lo.setValue(0.0)
        b = w.body(name)
        dop = S.state(b, w.obs, self.now(), dl_mhz=dl)["dl_doppler_hz"] if b is not None else 0.0
        rx.dial.setValue(round(dl + dop / 1e6, 5))
        rx.dmode.setCurrentIndex(max(0, rx.dmode.findData("FM")))
        for x in (rx.lo, rx.dial, rx.dmode):
            x.blockSignals(False)
        rx.auto_sync.setChecked(True)
        rx.start()
        if rx.sdr is None:
            self.end("receiver error: " + rx.state.text())
            return
        if w.arot.isChecked():
            if w.rot is None:
                self.log(T("Rotator not connected: fixed antenna"))
            else:
                if w.trk_key.isChecked():
                    w.trk_key.setChecked(False)
                w.toggle_tracking(True, name)
                w.trk_key.blockSignals(True)
                w.trk_key.setChecked(True)
                w.trk_key.blockSignals(False)
        w.sound("lock")

    def end(self, why):
        if self.cur is None:
            return
        name, aos = self.cur[3], self.cur[0]
        self.log(f"{name}: " + T("end") + f" ({why}) · {T('pictures')} {self.images}")
        self.skip.add((name, aos))
        if self.sstv is not None:
            try:
                self.sstv.rx.stop()
                self.sstv.rx.saved.disconnect(self.picture)
            except (TypeError, RuntimeError):
                pass
        w = self.w
        if w.tracking == name:
            w.trk_key.blockSignals(True)
            w.trk_key.setChecked(False)
            w.trk_key.blockSignals(False)
            w.toggle_tracking(False)
        self.cur = None
        self.replan()

    def stop(self, why):
        self.end(why)
        self.running = False
        self.log(T("Program stopped"))


def main():
    import sys
    app = W.QApplication(sys.argv)
    store = QtCore.QSettings("SP8ESA", "ESP32-DATV")
    import i18n
    i18n.set_language(str(store.value("lang", "en")))
    w = SatWindow(store)
    w.resize(1300, 820)
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()


def voice_dialog(parent, missing_only=False):
    """v0.57.0: the 4 alert voices (2 male, 2 female) found on this PC; missing English voices = installer of
    Windows (administrator). Returns the dialog (shown, not modal)."""
    slots, missing = SV.voice_status()
    d = W.QDialog(parent)
    d.setWindowTitle("Pd4Pdx Desktop · " + T("Voices of the alerts"))
    lay = W.QVBoxLayout(d)
    rows = []
    for key, (label, name, pitch, own) in slots.items():
        what = name or T("none")
        if not own and name:
            what += " · " + T("same voice, other pitch") + f" ({pitch:.2f})"
        rows.append(f"<tr><td><b>{T(label)}</b></td><td>{'✓' if own else '⚠'}</td><td>{what}</td></tr>")
    lay.addWidget(W.QLabel("<table cellspacing=6>" + "".join(rows) + "</table>"))
    if missing:
        note = W.QLabel(T("Missing English voices of Windows") + ": <b>" + ", ".join(missing) + "</b>. " +
                        T("Install them now (Windows Update, administrator; then restart Pd4Pdx Desktop) or in "
                          "Windows Settings → Time & language → Speech → Add voices."))
    else:
        note = W.QLabel(T("All the 4 voices are on this PC."))
    note.setWordWrap(True)
    lay.addWidget(note)
    keys = W.QDialogButtonBox()
    if missing:
        inst = keys.addButton(T("Install the missing voices"), W.QDialogButtonBox.AcceptRole)
        inst.clicked.connect(lambda: (SV.install_voices(), d.accept()))
        sett = keys.addButton(T("Windows speech settings"), W.QDialogButtonBox.ActionRole)
        sett.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl("ms-settings:speech")))
    close = keys.addButton(T("Close"), W.QDialogButtonBox.RejectRole)
    close.clicked.connect(d.reject)
    lay.addWidget(keys)
    d.missing = missing
    d.show()
    return d
