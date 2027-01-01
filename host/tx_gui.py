#!/usr/bin/env python3
"""Desktop controls for ESP32-DATV. Launch from the repository with uruchom_nadajnik.sh."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

import portable  # noqa: F401  (portable package: bundled FFmpeg first in the PATH)

try:
    from qt import QtCore, QtGui, QtWidgets as W, alive, enum_int  # noqa: F401
except ImportError:
    raise SystemExit("GUI requires PySide6: python3 -m pip install -r host/requirements-gui.txt")

from serial.tools import list_ports
from tx_gui_model import REPO, SCRIPT, TX_STATE, Settings, camera_devices, fec_choices, load_live_state, process_matches, level_limits
from tx_media import (encoding_settings, build_media_command, build_ipcam_command, available_encoders, list_audio_devices, popen_flags, adapt_dshow_capture,
                      ENCODERS, PLATFORM_AUDIO_SOURCES, IS_WINDOWS)
from tx_bandplan_widget import BandplanWidget
from tx_preview import PreviewPanel, RxPanel, MonitorColumn, MonitorScroll, free_udp_port, kill_tree
from qo100_bandplan import channel_warning
from band_views import (BOARD_BANDS, BOARD_LABELS, BOARD_MODS, BOARD_RATES, BOARD_SR_LIMITS, STATION_GPIO_OK, STATION_OUTPUTS,
                        VIEW_BEACON, VIEWS, VIEW_LABELS, nb_blocked, station_from_args, station_to_args, view_for_frequency)
import theme
import win_job
import boards
from audio_meter import AudioMeter
from rx_band import RxBandWidget, PanoramaSweep, PlutoSweep, SdrplayWide, HackrfWide, SimSweep, DL_OFFSET
import sdr_band
import batc_wb
import rx_band
import pluto
import sdr_audio
import pluto_plus
import dhcp_cable
import i18n
from i18n import T
import scroll_meter
import spectrum_rate
from sysmon import SysMonitor
from mem_keys import MemoryKeys, UtcClock
from live_badge import LiveBadge
from band_selector import BandSelector
import band_views
import tx_board
import op_modes
import screenshots
import sstv_widgets
from freq_display import FreqDisplay, TX_RED, RX_GREEN
from device_tiles import DeviceTile, SideLabel, TX_COLOR, RX_COLOR, receivers_present
from sounds import Sounds, KeySound, EVENTS as SOUND_EVENTS, NAMES as SOUND_NAMES

ZOOM_CHOICES = (70, 80, 90, 100, 110,   # v0.47.5: 70-90 % for screens narrower than the 2050 px window
                125, 150, 175, 200, 225, 250)

PLATFORM_NAME = "Windows" if os.name == "nt" else "Linux"
APP_TITLE = "Pd4Pdx Desktop"
EDITION = "by IZ7PDX"
EDITION_VERSION = "0.81.1"
BASED_ON = "based on ESP32-DATV v0.1.1 by SP8ESA"



_URL_AUTH = re.compile(r"(rtsps?://)[^/\s@]*@", re.I)
SOURCE_PAGES = ("film", "ts", "ts_url", "camera", "ipcam", "test", "null", "cw")
ENCODED_SOURCES = ("film", "test", "camera", "ipcam")


def redact_all(text):
    """No IP CAM credentials in the log or on screen."""
    try:
        import ipcam
        return ipcam.redact(text, ipcam.load_cameras())
    except (ValueError, OSError, ImportError):
        import re as _re
        return _re.sub(r"(rtsps?://)[^/\s@]*@", r"\1***@", text or "")

class Transmitter(QtCore.QObject):
    line = QtCore.pyqtSignal(str)
    state_changed = QtCore.pyqtSignal(str)
    finished = QtCore.pyqtSignal()

    def __init__(self, parent=None, state_path=TX_STATE):
        super().__init__(parent)
        self.state_path = Path(state_path)
        self.live = None
        self.process = None
        self.pending = None
        self.state = "idle"
        self.offset = 0
        self.fragment = ""
        self.stop_deadline = 0
        self.forced = False
        self.stop_file = None
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(150)

    def running(self):
        if self.process is not None:
            return self.process.poll() is None
        return self.live is not None and process_matches(self.live)

    def set_state(self, value):
        if value != self.state:
            self.state = value
            self.state_changed.emit(value)

    def adopt(self, state):
        if not process_matches(state):
            return False
        self.live = state
        self.process = None
        self.offset = 0
        self.fragment = ""
        self.set_state("running")
        self.read_log(initial=True)
        return True

    def start(self, command):
        if self.running():
            self.pending = list(command)
            self.stop(cancel_restart=False)
        else:
            self.launch(command)

    def launch(self, command):
        folder = Path(tempfile.mkdtemp(prefix="esp32_datv_gui_"))
        log = folder / "transmitter.log"
        self.stop_file = folder / "stop.request"
        env = os.environ.copy()
        env["ESP32_DATV_STOP_FILE"] = str(self.stop_file)
        self.level_file = folder / "level.request"          # Pluto: Level slider moved while on air
        env["ESP32_DATV_LEVEL_FILE"] = str(self.level_file)
        with log.open("wb") as stream:
            flags = popen_flags()
            if "creationflags" in flags:                          # the TX may outlive the GUI (adopted later)
                flags["creationflags"] = win_job.breakaway_flags(flags["creationflags"])
            self.process = subprocess.Popen(command, cwd=REPO, stdin=subprocess.DEVNULL,
                                            stdout=stream, stderr=subprocess.STDOUT,
                                            env=env, **flags)
        self.live = dict(pid=self.process.pid, command=list(command), log=str(log))
        temp = self.state_path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.live, indent=2) + "\n")
        temp.replace(self.state_path)
        self.offset, self.fragment = 0, ""
        self.pending = None
        self.set_state("starting")
        self.line.emit("Starting…")

    def stop(self, cancel_restart=True):
        if cancel_restart:
            self.pending = None
        if not self.running():
            self.complete()
            return
        if self.state == "stopping":
            return
        self.set_state("stopping")
        self.stop_deadline = time.monotonic() + 25
        self.forced = False
        try:
            if os.name == "nt":
                if self.stop_file is None:
                    raise ProcessLookupError  # not started by this GUI: nothing we can signal
                self.stop_file.touch()
            else:
                os.kill(self.live["pid"], signal.SIGINT)
        except ProcessLookupError:
            self.complete()
            return
        self.line.emit("Stopping…")

    def read_log(self, initial=False):
        if self.live is None:
            return
        try:
            path = Path(self.live["log"])
            if not path.exists():
                return
            size = path.stat().st_size
            if initial:
                # Show the mode acknowledgement and recent activity, without flooding the UI.
                with path.open("rb") as f:
                    head = f.read(8192).decode(errors="replace").splitlines()
                    f.seek(max(0, size - 6000))
                    tail = f.read().decode(errors="replace").splitlines()
                for text in head[:8] + tail[-12:]:
                    self.line.emit(text)
                self.offset = size
                return
            if size < self.offset:
                self.offset, self.fragment = 0, ""
            with path.open("rb") as f:
                f.seek(self.offset)
                data = f.read(65536)
                self.offset = f.tell()
            text = self.fragment + data.decode(errors="replace")
            parts = text.split("\n")
            self.fragment = parts.pop()
            for part in parts:
                self.line.emit(part.rstrip("\r"))
                if part.startswith("OK QPSKT") and self.state == "starting":
                    self.set_state("running")
        except OSError as e:
            self.line.emit(str(e))

    def complete(self):
        self.read_log()
        if self.process is not None:
            status = self.process.poll()
            if status is not None:
                self.line.emit(f"TX stopped (exit {status}).")
        self.process = None
        self.live = None
        self.set_state("idle")
        pending, self.pending = self.pending, None
        if pending is not None:
            try:
                self.launch(pending)
            except OSError as e:
                self.line.emit(f"Start failed: {e}")
        else:
            self.finished.emit()

    def poll(self):
        if self.live is None:
            return
        self.read_log()
        if not self.running():
            self.complete()
        elif self.state == "stopping" and time.monotonic() > self.stop_deadline:
            # Identity is rechecked by running() for adopted processes.
            try:
                if os.name == "nt":
                    if self.process is not None:
                        kill_tree(self.process, wait=1)  # transmitter and its FFmpeg
                else:
                    os.kill(self.live["pid"], signal.SIGKILL if self.forced else signal.SIGTERM)
            except ProcessLookupError:
                self.complete()
                return
            self.forced = True
            self.stop_deadline = time.monotonic() + 5
            self.line.emit("TX unresponsive; stopping.")


class SourceStack(W.QStackedWidget):
    def sizeHint(self):
        return self.currentWidget().sizeHint() if self.currentWidget() else super().sizeHint()

    def minimumSizeHint(self):
        return self.currentWidget().minimumSizeHint() if self.currentWidget() else super().minimumSizeHint()


class LevelSlider(W.QWidget):
    valueChanged = QtCore.pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = W.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.slider = W.QSlider(QtCore.Qt.Horizontal)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.label = W.QLabel("0.0 dB")
        self.label.setMinimumWidth(64)
        self.label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        reset = W.QPushButton("0 dB")
        reset.clicked.connect(lambda: self.setValue(0))
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.label)
        layout.addWidget(reset)
        self.setToolTip("Relative to the default level for this modulation (0 dB).")
        self.slider.valueChanged.connect(self.changed)
        self.set_modulation("32apsk")
        self.setValue(0)

    def set_modulation(self, mod):
        low, high = level_limits(mod)
        self.slider.setRange(round(low * 10), round(high * 10))

    def value(self):
        return self.slider.value() / 10

    def setValue(self, value):
        self.slider.setValue(round(value * 10))

    def changed(self, value):
        db = value / 10
        self.label.setText(f"{db:+.1f} dB" if db else "0.0 dB")
        self.valueChanged.emit(db)


class DatvOnlyDock(QtCore.QObject):
    """v0.38.5 (the user): the TX PROGRAM · RX monitor dock opens only in the DATV modes (QO-100, TROPO). Shown in
    another mode (View menu, a saved state...) it is hidden again at once. (v0.38.3 kept its width with a guard:
    with the central panel hidden Qt gave it 6 px at every relayout and the guard took them back = slow vibration.)"""

    def __init__(self, win, dock):
        super().__init__(win)
        self.win, self.dock = win, dock
        dock.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.dock and event.type() == QtCore.QEvent.Show and \
                getattr(self.win, "op_mode", None) not in op_modes.DATV_MODES:
            QtCore.QTimer.singleShot(0, self.dock.hide)
        return False


class VoiceFit(QtCore.QObject):
    """v0.76.0 (the user, 31/12): the VOICE panel out of the main window is always as large as its controls, never with an
    empty part (it kept the size it had in the main window)."""

    def __init__(self, win, dock):
        super().__init__(win)
        self.win, self.dock, self.fitted = win, dock, False
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.fit)
        dock.topLevelChanged.connect(lambda _f: self.timer.start(0))
        dock.installEventFilter(self)

    def watch(self, page):
        page.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.LayoutRequest, QtCore.QEvent.Show, QtCore.QEvent.FontChange):
            self.timer.start(30)
        return False

    def fit(self):
        v = getattr(self.win, "voice", None)
        on = v is not None and self.win.op_mode == op_modes.VOICE and self.dock.isFloating() and self.dock.isVisible()
        if not on:
            if self.fitted:
                self.fitted = False
                self.dock.setMaximumSize(16777215, 16777215)
            return
        if self.dock.isMaximized() or self.dock.isFullScreen():
            self.dock.showNormal()
        frame = self.dock.size() - self.win.mode_stack.size()         # title bar and borders
        size = v.sizeHint().expandedTo(v.minimumSizeHint()) + frame
        size = size.expandedTo(self.dock.minimumSizeHint())
        if not self.fitted or self.dock.size() != size:
            self.fitted = True
            self.dock.setMaximumSize(size)
            self.dock.resize(size)


class FtxWindow(W.QWidget):
    """v0.75.0: the FT8 / FT4 / FT2 panel full screen; Esc, F11 or closing it = back in the main window."""

    def __init__(self, back):
        super().__init__(None)
        self.back, self.done = back, False
        self.setProperty("pdx_no_screen_key", True)       # it has its own key
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        for k in (QtCore.Qt.Key_Escape, QtCore.Qt.Key_F11):
            W.QShortcut(QtGui.QKeySequence(k), self, activated=back) if hasattr(W, "QShortcut") else \
                QtGui.QShortcut(QtGui.QKeySequence(k), self).activated.connect(back)

    def closeEvent(self, e):
        if not self.done:
            QtCore.QTimer.singleShot(0, self.back)
        super().closeEvent(e)


class MainWindow(W.QMainWindow):
    def __init__(self, adopt=True, settings_store=None, state_path=TX_STATE):
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE} v{EDITION_VERSION} — TX")
        screen = W.QApplication.primaryScreen().availableGeometry()
        self.resize(min(1560, screen.width() - 40), min(900, screen.height() - 50))
        self.store = QtCore.QSettings("SP8ESA", "ESP32-DATV") if settings_store is None else settings_store
        self._loading = False
        self._closing = False
        self.widgets = {}
        self.test_proc = None
        self.monitor_port = None
        self.theme_name = "pd4pdx"
        if self.store:
            try:
                self.theme_name = str(self.store.value("theme", "pd4pdx")) or "pd4pdx"
            except (TypeError, ValueError):
                pass
        self.board = str(self.store.value("board", "esp32c3")) if self.store else "esp32c3"
        self.board = self.board if self.board in BOARD_BANDS else "esp32c3"
        tx_board.BOARD, tx_board.SHOW = (lambda: self.board), self.tx_refused
        self.spectrum_view = str(self.store.value("spectrum", "qo100")) if self.store else "qo100"
        self.spectrum_view = self.spectrum_view if self.spectrum_view in VIEWS else "qo100"
        # v0.30.0: operating mode (one owns receiver, displays, spectrum, RX START and PTT)
        m = str(self.store.value("op_mode", "")) if self.store else ""
        self.op_mode = m if m in op_modes.KEYS else op_modes.mode_for_view(self.spectrum_view, op_modes.DATV_QO100)
        if not op_modes.allows(self.op_mode, self.spectrum_view):
            self.spectrum_view = op_modes.DEFAULT_VIEW[self.op_mode]
        if self.store and self.store.contains("station2"):
            self.station = station_to_args(station_from_args(self.store.value("station2", "")))
        else:                                                                # v0.5.0/0.5.1: one antenna for both bands
            self.station = station_to_args(station_from_args(self.store.value("station", "") if self.store else "", legacy=True))
        self.qrz = str(self.store.value("qrz", "")).upper() if self.store else ""
        if self.store:                                                   # v0.57.0: wheel tuning step
            sstv_widgets.set_wheel(int(self.store.value("wheel_step_hz", 50) or 50),
                                   str(self.store.value("wheel_accel", "true")).lower() == "true")
        self.controller = Transmitter(self, state_path)
        self.controller.line.connect(self.log_line)
        self.controller.state_changed.connect(self.update_state)
        self.controller.finished.connect(self.transmission_finished)
        self.build_ui()
        defaults = Settings()
        saved = defaults
        if self.store:
            try:
                text = self.store.value("profile", "")
                if text:
                    saved = Settings.from_profile(json.loads(text))
            except (ValueError, OSError, TypeError, SystemExit):
                pass
        # Cold starts begin at W1 / 0 dB; explicit profiles remain loadable.
        saved.freq, saved.level_db, saved.baud = defaults.freq, defaults.level_db, defaults.baud
        if saved.mod == "32apsk":
            saved.mod = defaults.mod  # 32APSK currently cannot transmit at 1 MS/s.
        live = load_live_state() if adopt else None
        if live:
            try:
                saved = Settings.from_command(live["command"])
            except (ValueError, StopIteration, SystemExit):
                live = None
        self.populate(saved)
        if live:
            self.controller.adopt(live)
        self.update_state(self.controller.state)

    def spin(self, key, low, high, default=0, decimals=None, auto=False):
        w = W.QDoubleSpinBox() if decimals is not None else W.QSpinBox()
        if decimals is not None:
            w.setDecimals(decimals)
        w.setRange(low, high)
        w.setValue(default)
        if auto:
            w.setSpecialValueText("Auto" if key != "seconds" else "Until Stop")
        w.valueChanged.connect(self.settings_changed)
        self.widgets[key] = w
        return w

    def combo(self, key, items, editable=False):
        w = W.QComboBox()
        w.setEditable(editable)
        for label, value in items:
            w.addItem(label, value)
        w.currentIndexChanged.connect(self.settings_changed)
        if editable:
            w.editTextChanged.connect(self.settings_changed)
        self.widgets[key] = w
        return w

    def check(self, key, label):
        w = W.QCheckBox(label)
        w.toggled.connect(self.settings_changed)
        self.widgets[key] = w
        return w

    def edit(self, key, placeholder=""):
        w = W.QLineEdit()
        w.setPlaceholderText(placeholder)
        w.textChanged.connect(self.settings_changed)
        self.widgets[key] = w
        return w

    def file_row(self, key, filters):
        holder = W.QWidget()
        layout = W.QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit(key))
        browse = W.QPushButton("Browse")
        browse.clicked.connect(lambda: self.choose_file(key, filters))
        layout.addWidget(browse)
        return holder

    def pair(self, layout, row, left_label, left, right_label=None, right=None):
        layout.addWidget(W.QLabel(left_label), row, 0)
        layout.addWidget(left, row, 1)
        if right is not None:
            layout.addWidget(W.QLabel(right_label), row, 2)
            layout.addWidget(right, row, 3)
        else:
            layout.addWidget(left, row, 1, 1, 3)

    def build_ui(self):
        central = W.QWidget()
        outer = W.QVBoxLayout(central)
        outer.setContentsMargins(12, 4, 12, 10)
        outer.setSpacing(6)
        # Header and QO-100 band plan in a fixed top area over the full window width: the PROGRAM
        # monitor (right dock) sits below it.
        top = W.QWidget()
        top.setObjectName("topArea")
        top_layout = W.QVBoxLayout(top)
        top_layout.setContentsMargins(12, 10, 12, 4)
        top_layout.setSpacing(6)
        menu = self.menuBar().addMenu(T("Settings"))
        menu.addAction(T("Settings") + "…", self.open_settings)
        menu.addSeparator()
        menu.addAction(T("Export settings") + "…", self.export_settings)
        menu.addAction(T("Import settings") + "…", self.import_settings)
        menu.addSeparator()
        menu.addAction(T("About · credits and license") + "…", self.show_credits)
        self.view_menu = self.menuBar().addMenu(T("View"))
        tools = self.menuBar().addMenu(T("Tools"))
        tools.addAction(T("CW TX (LMX2595 · Pluto · HackRF)") + "…", self.open_cw)
        tools.addAction(T("CW RX (decoder)") + "…", self.open_cw_rx)
        tools.addSeparator()
        tools.addAction(T("SSTV (RX · TX · gallery)") + "…", self.open_sstv)
        tools.addAction(T("HSmodem (DJ0ABR) · NB pictures") + "…", self.open_hsmodem)
        tools.addSeparator()
        tools.addAction(T("Satellites (tracking · rotator · RX DSP MONITOR · SSTV AUTO)") + "…", self.open_sats)
        tools.addAction(T("Satellite images (load · credits)") + "…", lambda: self.open_sat_images())
        tools.addAction(T("AMSAT satellite status (every hour)") + "…", self.open_amsat)
        tools.addAction("📱 " + T("Pass alerts on the phone") + "…", self.open_pass_alerts)     # v0.68.0
        tools.addAction("🎈 " + T("Radiosondes (SondeHub, RS41 decoder)") + "…", self.open_sondes)   # v0.61.0
        tools.addAction("🔀 STATION CONTROL…", self.open_station)     # v0.73.0
        tools.addAction("🧩 " + T("STATION: block diagram, profiles, power") + "…", self.open_chain)     # v0.79.0
        tools.addAction("📡 " + T("My own signal (while I transmit)") + "…", self.open_own_signal)   # v0.69.0
        tools.addAction("🎯 " + T("Frequency alignment") + "…", self.open_freq_cal)               # v0.65.0
        tools.addAction(T("QO-100 NB SDR receiver (SSB · CW)") + "…", lambda: self.listen_nb(10489.750))
        tools.addSeparator()
        tools.addAction(T("Feedback and ranks") + "…", self.open_feedback)
        heading = W.QHBoxLayout()
        self.logo = W.QLabel()              # the Pd4Pdx logo with DESKTOP in place of EDITION (tools/make_logo.py)
        logo = QtGui.QPixmap(str(Path(__file__).with_name("pd4pdx_logo.png")))
        if not logo.isNull():
            dpr = self.devicePixelRatioF() or 1.0
            logo = logo.scaledToHeight(int(42 * dpr), QtCore.Qt.SmoothTransformation)   # v0.67.0: -20 % (53 -> 42)
            logo.setDevicePixelRatio(dpr)
            self.logo.setPixmap(logo)
        self.logo.setToolTip(f"{APP_TITLE} ({PLATFORM_NAME}) · Portsdown 4 - IZ7PDX Edition")
        heading.addWidget(self.logo)
        self.logo.setToolTip(f"{APP_TITLE} v{EDITION_VERSION} ({PLATFORM_NAME}) · Portsdown 4 - IZ7PDX Edition · " +
                             BASED_ON + " · PolyForm Noncommercial 1.0.0")
        heading.addSpacing(24)                  # the version is in the window title only (10/12)
        self.qrz_label = W.QLabel()
        self.qrz_label.setObjectName("qrz")
        heading.addWidget(self.qrz_label)
        heading.addSpacing(14)
        # RX group (who receives) and TX group (who transmits): independent, they can work at the same time.
        # v0.53.0 (the user, 29/12): RX first, then TX, then the tool keys (SATELLITE TRACKER, ROTATOR, APRS)
        heading.addWidget(SideLabel("RX", RX_COLOR))
        self.rx_keys = W.QButtonGroup(self)
        self.rx_keys.setExclusive(True)
        for key, name in (("rtl", "RTL"), ("pluto", "PLUTO"), ("plutoplus", "PLUTO+"), ("sdrplay", "SDRplay"),
                          ("hackrf", "HACKRF"), ("sim", "SIM")):
            b = DeviceTile(key, name, "rx")
            b.clicked.connect(lambda _=False, k=key: self.choose_rx(k))
            self.rx_keys.addButton(b)
            heading.addWidget(b)
            b.source = key
        heading.addSpacing(16)
        heading.addWidget(SideLabel("TX", TX_COLOR))
        self.board_keys = W.QButtonGroup(self)
        self.board_keys.setExclusive(True)
        for key in BOARD_LABELS:
            b = DeviceTile(key, {"pluto": "PLUTO", "plutoplus": "PLUTO+", "hackrf": "HACKRF"}.get(key, key.replace("esp32", "").upper()), "tx")
            b.setToolTip(T(BOARD_LABELS[key]))
            b.clicked.connect(lambda _=False, k=key: (self.set_board(k), self.check_board_firmware(k)))
            self.board_keys.addButton(b)
            heading.addWidget(b)
            b.board = key
        # v0.25.0: the HackRF One is a DATV TX board like the Pluto (tx_dvbs.py --hackrf); CW/SSTV from the Tools menu
        heading.addSpacing(14)
        sep = W.QFrame()                                  # v0.56.0: the module keys apart from the RX / TX boards
        sep.setFrameShape(W.QFrame.VLine)
        sep.setFixedWidth(2)
        sep.setStyleSheet("color:#37beff; background:#37beff; max-width:1px;")
        heading.addWidget(sep)
        heading.addSpacing(14)
        self.tool_keys = {}
        for key, name, sub, tip, fn in (
                ("sat", "SATELLITE", "TRACKER", "Satellites: list, passes, transmitters, tracking, SSTV AUTO",
                 self.open_sats),
                ("rotator", "ROTATOR", T("motion"), "ROTATOR window: sky, passes, speed of the axes and alarms",
                 self.open_rotator),
                ("aprs", "APRS", "PACKET", "MISSION CONTROL with APRS / PACKET (TELEMETRY mode)", self.open_aprs)):
            b = DeviceTile(key, name, "tool")
            b.setCheckable(False)
            b.set_state(sub, tip=T(tip))
            b.clicked.connect(fn)
            heading.addWidget(b)
            self.tool_keys[key] = b
        heading.addSpacing(6)
        self.ports_button = W.QToolButton()
        self.ports_button.setObjectName("portsButton")
        self.ports_button.setText("🔌")
        self.ports_button.setPopupMode(W.QToolButton.InstantPopup)
        self.ports_menu = W.QMenu(self.ports_button)
        self.ports_menu.aboutToShow.connect(self.build_ports_menu)
        self.ports_button.setMenu(self.ports_menu)
        heading.addWidget(self.ports_button)
        port_field = self.combo("port", [("Auto", "")], editable=True)   # TX port, set by the board keys
        port_field.hide()
        heading.addWidget(port_field)
        heading.addStretch()
        self.sysmon = SysMonitor()
        heading.addWidget(self.sysmon)
        heading.addSpacing(10)
        self.theme_button = W.QPushButton("⚙ Settings")
        # v0.57.0: no text menu bar (vertical room): Settings / View / Tools live in the ⚙ key menu
        self.main_menu = W.QMenu(self)
        self.main_menu.setObjectName("mainMenu")
        self.main_menu.addAction("⚙ " + T("Settings") + "…", self.open_settings)
        self.main_menu.addSeparator()
        for m in (menu, self.view_menu, tools):
            self.main_menu.addMenu(m)
        self.main_menu.addSeparator()
        self.main_menu.addAction("📷 " + T("Screenshot of the window") + "\tF12", lambda: self.screenshot())
        self.main_menu.addAction("📷 " + T("Screenshot of every open window") + "\tShift+F12",
                                 lambda: self.screenshot(every=True))
        for text, key, what in (("Screenshot of all the monitors", "F9", "monitors"), ("Screenshot of the monitor under the mouse", "Ctrl+F9", "monitor")):
            self.main_menu.addAction("🖥 " + T(text) + "\t" + key, lambda w=what: QtCore.QTimer.singleShot(300, lambda: self.screenshot(what=w)))   # (menu gone)
        self.main_menu.addAction("📂 " + T("Open the screenshot folder"), self.open_shot_dir)
        self.shot_keys = screenshots.Keys(lambda what: self.screenshot(every=what == "every", what=what), self)      # v0.81.0
        W.QApplication.instance().installEventFilter(self.shot_keys)
        self.theme_button.setMenu(self.main_menu)
        self.menuBar().setVisible(False)
        heading.addWidget(self.theme_button)
        self.preview_button = W.QPushButton("Monitor")      # kept for the code; the View menu shows the monitor
        self.preview_button.hide()
        self.status = W.QLabel("Stopped")
        self.status.setObjectName("status")
        heading.addWidget(self.status)
        top_layout.addLayout(heading)
        # TX and RX frequency, large and symmetric, radio-style 7-segment digits (TX red, RX green)
        freq_row = W.QHBoxLayout()           # v0.47.3: displays + bands + memories in one block, left edges aligned
        self.tx_display = FreqDisplay("TX", TX_RED)
        self.rx_display = FreqDisplay("RX", RX_GREEN)
        self.tx_display.step.connect(lambda d: self.display_step("tx", d))     # v0.41.0: drum dial
        self.rx_display.step.connect(lambda d: self.display_step("rx", d))
        self.tx_display.label_clicked.connect(lambda: self.band_menu("tx"))       # v0.47.3: split / cross band
        self.rx_display.label_clicked.connect(lambda: self.band_menu("rx"))
        self.tx_display.setToolTip(T("TX frequency (uplink)") + " · " + T("click TX to choose the TX band"))
        self.tx_live = LiveBadge(self.tx_display, 13)   # v0.38.1: LIVE while the signal really goes out
        self.rx_display.setToolTip(T("RX frequency (downlink)") + " · " + T("click RX to choose the RX band"))
        self.start_button = W.QPushButton("PTT")
        self.start_button.setObjectName("start")
        self.start_button.setCheckable(True)
        self.start_button.setToolTip(T("PTT: press to transmit, press again to stop"))
        self.start_button.clicked.connect(self.mode_ptt)
        self.stop_button = W.QPushButton("PTT STOP")
        self.stop_button.setObjectName("stop")
        self.stop_button.clicked.connect(self.stop_transmission)
        self.play_button = W.QPushButton("▶ PLAY")
        self.play_button.setObjectName("playButton")
        self.play_button.setCheckable(True)
        self.play_button.setToolTip(T("Continuous spectrum of the whole WB transponder (with the panorama receiver)"))
        self.play_button.clicked.connect(lambda on: self.rx_band.scan.setChecked(on))
        self.rx_start_button = W.QPushButton("RX START")
        self.rx_start_button.setObjectName("rxStart")
        self.rx_start_button.setCheckable(True)
        self.rx_start_button.clicked.connect(self.mode_rx_start)
        for b in (self.start_button, self.stop_button, self.play_button, self.rx_start_button):
            b.setFixedHeight(72)
            b.setMinimumWidth(118)
            f = b.font()
            f.setPointSize(f.pointSize() + 3)
            f.setBold(True)
            b.setFont(f)
        self.stop_button.hide()                  # one PTT key (10/12); kept for the code paths that use it
        # v0.52.0 (the user, 29/12): RX on the left (display, RX START, SYNC / SWAP), then PLAY, then the TX on the
        # right (PTT, display), the MODE keys and a large UTC clock
        freq_row.addWidget(self.rx_display)
        freq_row.addSpacing(10)
        freq_row.addWidget(self.rx_start_button)
        freq_row.addSpacing(16)
        # v0.28.0: second row = band selector (one graphic key per band, RX / TX lamps), TX<->RX SYNC, SWAP,
        # memory keys and UTC clock (with the 4 view keys and the memories in the display row the window became
        # wider than a 2560 px screen)
        band_row = W.QHBoxLayout()
        band_row.setSpacing(8)
        self.band_selector = BandSelector()
        self.band_selector.band_chosen.connect(self.choose_band)
        self.band_selector.env_changed.connect(self.band_env_changed)          # v0.60.0: HF / VHF+ quick key
        band_row.addWidget(self.band_selector)
        sc = QtGui.QShortcut(QtGui.QKeySequence("Shift+F9"), self)        # v0.81.0: F9 = picture of the monitors
        sc.setContext(QtCore.Qt.ApplicationShortcut)
        sc.activated.connect(self.band_selector.toggle_env)
        band_row.addSpacing(12)
        self.sync_key = W.QToolButton()
        self.sync_key.setObjectName("viewKey")
        self.sync_key.setCheckable(True)
        self.sync_key.setFixedSize(150, 34)
        self.sync_key.setToolTip(T("TX and RX synchronised by the slots (TX⇄RX) or free"))
        self.swap_key = W.QToolButton()
        self.swap_key.setObjectName("viewKey")
        self.swap_key.setCheckable(True)
        self.swap_key.setFixedSize(150, 34)
        self.swap_key.setToolTip(T("SWAP on: choosing another TX board while on air stops it and restarts on the new one, "
                                   "another RX receiver restarts the RX on it. Off: TX change refused, RX stopped"))
        self.swap_key.toggled.connect(self.set_swap)
        modes = W.QVBoxLayout()                     # v0.28.1: back beside the RX display (the user, 25/12)
        modes.setSpacing(4)
        modes.addWidget(self.sync_key)
        modes.addWidget(self.swap_key)
        self.mem_keys = MemoryKeys(self.store, self.mem_snapshot, rows=1)
        self.mem_keys.recall.connect(self.mem_recall)
        band_row.addWidget(self.mem_keys)
        band_row.addStretch(1)
        self.utc_clock = UtcClock(big=True)         # v0.27.0; v0.52.0: large, at the end of the display row
        freq_row.addLayout(modes)
        freq_row.addSpacing(16)
        freq_row.addWidget(self.play_button)
        freq_row.addSpacing(16)
        freq_row.addWidget(self.start_button)
        freq_row.addSpacing(10)
        freq_row.addWidget(self.tx_display)
        freq_row.addSpacing(12)
        # v0.52.0: OPERATING MODE keys (one DVB-S2 key for DATV QO-100 and DATV TROPO: the band decides which)
        mode_grid = W.QGridLayout()
        mode_grid.setHorizontalSpacing(6)
        mode_grid.setVerticalSpacing(4)
        self.mode_keys = {}
        for i, (label, keys) in enumerate(op_modes.KEY_GROUPS):
            b = W.QToolButton()
            b.setObjectName("modeKey")
            b.setCheckable(True)
            b.setText(T(label))
            b.setToolTip("\n".join(T(op_modes.TOOLTIPS[k]) for k in keys))
            b.setFixedSize(132, 34 if len(op_modes.KEY_GROUPS) <= 6 else 24)   # v0.62.0: 3 rows with FT8 · FT4
            b.clicked.connect(lambda _c, ks=keys: self.mode_key_clicked(ks))
            mode_grid.addWidget(b, i // 3, i % 3)
            for k in keys:
                self.mode_keys[k] = b
        freq_row.addLayout(mode_grid)
        freq_row.addSpacing(12)
        freq_row.addWidget(self.utc_clock)
        freq_row.addStretch(1)
        block = W.QVBoxLayout()
        block.setSpacing(6)
        block.addLayout(freq_row)
        block.addLayout(band_row)
        disp_block = W.QHBoxLayout()
        disp_block.addStretch(1)
        disp_block.addLayout(block)
        disp_block.addStretch(1)
        top_layout.addLayout(disp_block)
        # v0.30.0: OPERATING MODE row
        mode_row = W.QHBoxLayout()
        mode_row.setSpacing(6)
        # v0.52.0: the MODE keys moved to the display row; here the mode note and the SPLIT note
        self.mode_note = W.QLabel("")
        self.mode_note.setObjectName("monitorInfo")
        mode_row.addWidget(self.mode_note, 1)
        self.split_label = W.QLabel("")              # v0.47.3: SPLIT · TX 23 cm · RX 13 cm
        self.split_label.setStyleSheet("color:#ffd23c;font-weight:bold;padding:0 10px")
        self.split_label.hide()
        mode_row.addWidget(self.split_label)
        block.addLayout(mode_row)
        self.display_timer = QtCore.QTimer(self)
        self.display_timer.timeout.connect(self.update_displays)
        self.display_timer.start(200)
        if self.store:                                        # v0.51.0: sound cards of sounds and radio
            import qt_audio
            for role in ("sounds", "radio"):
                qt_audio.set_output(role, self.store.value("audio_out_" + role, ""))
        self.relay_timer = QtCore.QTimer(self)               # v0.51.0: PTT relay tail (50 ms resolution)
        self.relay_timer.timeout.connect(self.relay_tick)
        self.relay_timer.start(50)
        QtCore.QTimer.singleShot(300, self.relay_apply)
        self.set_qrz(self.qrz)
        for b in self.board_keys.buttons():
            b.setChecked(b.board == self.board)
        BandplanWidget.dark = theme.is_dark(self.theme_name)
        self.bandplan = BandplanWidget()
        self.bandplan.frequency_selected.connect(self.select_channel)
        self.bandplan.set_view(self.spectrum_view, self.board)
        self.update_rx_band()
        top_layout.addWidget(self.bandplan)
        self.rx_band = RxBandWidget(self.bandplan)
        top_layout.addWidget(self.rx_band)
        self.sdr_band = sdr_band.SdrBandWidget(self.rx_band)   # v0.63.0: the whole band of the SDR, under it
        self.sdr_band.hide()
        top_layout.addWidget(self.sdr_band)
        self.sync_key.setChecked(self.rx_band.link.isChecked())
        self.sync_key.toggled.connect(self.rx_band.link.setChecked)
        self.rx_band.link.toggled.connect(self.sync_changed)
        self.sync_changed(self.rx_band.link.isChecked())
        swap = self.flag("tx_hot_swap", False) and self.flag("rx_hot_swap", True)
        self.swap_key.setChecked(swap)
        self.set_swap(swap, save=False)
        top_layout.setStretchFactor(self.rx_band, 1)   # v0.61.0 (the user): a taller dock = a longer waterfall
        top_layout.setStretchFactor(self.sdr_band, 1)
        self.top_area = top

        controls = W.QWidget()
        controls_layout = W.QVBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        body = W.QHBoxLayout()
        rf_group = W.QGroupBox("TX")
        rf = W.QGridLayout(rf_group)
        rf.setHorizontalSpacing(8)
        rf.setVerticalSpacing(7)
        self.pair(rf, 0, "TX MHz", self.spin("freq", 2300, 2450, Settings().freq, 6), "Mod", self.combo("mod", [(v.upper(), v) for v in ("qpsk", "8psk", "16apsk", "32apsk")]))
        self.pair(rf, 1, "Standard", self.combo("standard", [("DVB-S", "DVB-S"), ("DVB-S2", "DVB-S2")]), "FEC", self.combo("fec", [("3/4", "3/4")]))
        self.pair(rf, 2, "SR kS/s", self.combo("baud", [(f"{v}", v * 1000) for v in (33, 66, 125, 250, 333, 500, 1000)], editable=True), "Frame", self.combo("frame", [("Normal", "normal"), ("Short", "short")]))
        self.widgets["baud"].setToolTip("Symbol rate in kS/s")
        self.widgets["freq"].editingFinished.connect(self.follow_frequency)   # typed by hand: the spectrum follows
        rf.addWidget(self.check("pilots", "Pilots"), 3, 0, 1, 2)
        rf.addWidget(W.QLabel("PL"), 3, 2)
        rf.addWidget(self.combo("apsk_pl", [("Unit (SDRangel)", "unit"), ("Outer ring", "outer")]), 3, 3)
        level = LevelSlider()
        level.valueChanged.connect(self.settings_changed)
        level.valueChanged.connect(lambda v: self.store and getattr(self, "board", None) and
                                   self.store.setValue(f"level_db_{self.board}", v))
        level.valueChanged.connect(self.level_live)
        self.widgets["level_db"] = level
        self.pair(rf, 4, "Level", level)
        self.pair(rf, 5, "PPM", self.spin("ppm", -1000, 1000, 0, 3), "Time s", self.spin("seconds", 0, 86400, 0, 1, auto=True))
        pa = self.check("pa_enable", "PA enable")
        pa.setToolTip("GPIO3 · high during TX · Apply/Restart")
        rf.addWidget(pa, 6, 0, 1, 4)
        rf.setRowStretch(7, 1)                  # rows packed at the top: a compact panel (12/12)
        for key in ("standard", "mod", "frame"):
            self.widgets[key].currentIndexChanged.connect(self.update_choices)
        body.addWidget(rf_group, 1)
        source_group = W.QGroupBox("Source")
        source_layout = W.QVBoxLayout(source_group)
        source_layout.setSpacing(6)
        source_layout.addWidget(self.combo("source", [("Video file", "film"), ("TS file", "ts"), ("TS URL", "ts_url"), ("Camera", "camera"), ("IP CAM", "ipcam"), ("Test", "test"), ("Null TS", "null"), ("Carrier", "cw")]))
        self.source_pages = SourceStack()
        self.source_pages.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Maximum)
        for kind in SOURCE_PAGES:
            page = W.QWidget()
            f = W.QGridLayout(page)
            f.setContentsMargins(0, 0, 0, 0)
            f.setVerticalSpacing(6)
            if kind == "film":
                f.addWidget(self.file_row("film", "Video (*.mp4 *.mkv *.avi *.mov *.webm *.mpeg *.mpg);;All files (*)"), 0, 0, 1, 4)
            elif kind == "ts":
                f.addWidget(self.file_row("ts", "TS (*.ts);;All files (*)"), 0, 0, 1, 4)
            elif kind == "ts_url":
                f.addWidget(self.edit("ts_url", "udp://0.0.0.0:8888"), 0, 0, 1, 4)
            elif kind == "camera":
                default_cam = [] if IS_WINDOWS else [("/dev/video0", "/dev/video0")]
                self.pair(f, 0, "Device", self.combo("camera", default_cam, editable=True))
                self.widgets["camera"].setToolTip("DirectShow: webcam, OBS Virtual Camera, NDI Webcam, HDMI grabber" if IS_WINDOWS else "V4L2 device")
                self.pair(f, 1, "Size", self.combo("camera_size", [("Auto (device)", "auto")] + [(v, v) for v in ("640x480", "1280x720", "1920x1080")], editable=True), "Cam FPS", self.spin("camera_fps", 1, 120, 30, 1))
                audio_labels = {"none": "Silence", "pulse": "Pulse / PipeWire", "alsa": "ALSA", "dshow": "DirectShow"}
                self.pair(f, 2, "Format", self.combo("camera_format", [("Auto", "auto"), ("MJPEG", "mjpeg"), ("YUYV422", "yuyv422"), ("NV12", "nv12"), ("H.264", "h264")]), "Audio", self.combo("audio_source", [(audio_labels[k], k) for k in PLATFORM_AUDIO_SOURCES]))
                self.pair(f, 3, "Audio device", self.combo("audio_device", [("default", "default")], editable=not IS_WINDOWS))
                if IS_WINDOWS:                         # one list: Silence + the DirectShow audio devices
                    self.widgets["audio_source"].hide()
                    f.itemAtPosition(2, 2).widget().hide()
                    self.widgets["audio_device"].currentIndexChanged.connect(self.audio_device_chosen)
                else:
                    self.widgets["audio_source"].currentIndexChanged.connect(self.refresh_audio_devices)
                self.audio_meter = AudioMeter()
                self.audio_meter.setToolTip(T("Level of the audio input (peak, dBFS)"))
                self.pair(f, 4, "Audio level", self.audio_meter)
            elif kind == "ipcam":
                self.build_ipcam_page(f)
            self.source_pages.addWidget(page)
        source_layout.addWidget(self.source_pages)
        self.service_controls = W.QWidget()
        service = W.QGridLayout(self.service_controls)
        service.setContentsMargins(0, 0, 0, 0)
        self.pair(service, 0, "Service name", self.edit("service_name"))
        self.pair(service, 1, "Service provider", self.edit("service_provider"))
        source_layout.addWidget(self.service_controls)
        self.encoding_controls = W.QWidget()
        enc = W.QGridLayout(self.encoding_controls)
        enc.setContentsMargins(0, 0, 0, 0)
        self.pair(enc, 0, "Width px", self.spin("width", 32, 4096, 640), "Video kb/s", self.spin("video_k", 0, 10000, auto=True))
        self.widgets["width"].setSingleStep(2)
        self.pair(enc, 1, "FPS", self.spin("fps", 0, 60, 0, 1, auto=True),
                  "Encoder", self.combo("encoder", [(ENCODERS[k][0], k) for k in available_encoders()]))
        self.widgets["encoder"].setToolTip("H.265 needs a receiver with HEVC decoding (MiniTiouner, Ryde, recent players).\nNVENC needs an NVIDIA GPU.")
        source_layout.addWidget(self.encoding_controls)
        self.video_hint = W.QLabel()
        self.video_hint.setWordWrap(True)
        source_layout.addWidget(self.video_hint)
        source_layout.addStretch()
        body.addWidget(source_group, 1)
        controls_layout.addLayout(body)
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        scroll.setWidget(controls)
        scroll.setMinimumHeight(140)
        outer.addWidget(scroll, 2)
        # bottom, two compact rows (PTT / PTT STOP are next to the TX display): the TX and Source panels keep the height
        cal = W.QHBoxLayout()
        cal.addWidget(W.QLabel("Cal file"))
        cal.addWidget(self.file_row("cal", "Calibration (*.json);;All files (*)"), 1)
        for label, handler in (("Load profile", self.load_profile), ("Save profile", self.save_profile)):
            button = W.QPushButton(label)
            button.clicked.connect(handler)
            cal.addWidget(button)
        outer.addLayout(cal)
        self.error = W.QLabel()
        self.error.setWordWrap(True)
        self.error.setObjectName("error")
        self.error.hide()
        outer.addWidget(self.error)
        self.estimate = W.QLabel()
        self.estimate.setObjectName("estimate")
        self.actual = W.QLabel("TX: stopped")
        self.buffer_label = W.QLabel("Buffer: —")
        info = W.QHBoxLayout()
        info.addWidget(self.estimate, 1)
        info.addSpacing(12)
        info.addWidget(self.actual)
        info.addSpacing(12)
        info.addWidget(self.buffer_label)
        self.stop_on_close = W.QCheckBox("Stop TX on close")
        self.stop_on_close.setChecked(True)
        info.addSpacing(16)
        info.addWidget(self.stop_on_close)
        outer.addLayout(info)
        # log: small dock at the bottom, closed and reopened from View → Log
        log_box = W.QWidget()
        log_layout = W.QHBoxLayout(log_box)
        log_layout.setContentsMargins(4, 2, 4, 2)
        self.log = W.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(1800)
        self.log.setMinimumHeight(40)
        mono = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        mono.setPointSize(9)
        self.log.setFont(mono)
        log_layout.addWidget(self.log, 1)
        log_buttons = W.QVBoxLayout()
        log_buttons.setSpacing(2)
        for text, tip, handler in (("✕", "Clear log", self.log.clear), ("💾", "Save log", self.export_log)):
            b = W.QToolButton()
            b.setText(text)
            b.setToolTip(T(tip))
            b.clicked.connect(handler)
            log_buttons.addWidget(b)
        log_buttons.addStretch()
        log_layout.addLayout(log_buttons)
        self.log_dock = W.QDockWidget("Log", self)
        self.log_dock.setObjectName("logDock")
        self.log_dock.setWidget(log_box)
        self.log_dock.setFeatures(W.QDockWidget.DockWidgetClosable | W.QDockWidget.DockWidgetMovable |
                                  W.QDockWidget.DockWidgetFloatable)
        self.addDockWidget(QtCore.Qt.BottomDockWidgetArea, self.log_dock)
        self.setCorner(QtCore.Qt.BottomRightCorner, QtCore.Qt.RightDockWidgetArea)    # the monitor reaches the bottom
        QtCore.QTimer.singleShot(0, lambda: self.resizeDocks([self.log_dock], [64], QtCore.Qt.Vertical))
        self.setCentralWidget(central)
        self.top_dock = W.QDockWidget("", self)
        self.top_dock.setObjectName("topDock")
        self.top_dock.setTitleBarWidget(W.QWidget())
        self.top_dock.setFeatures(W.QDockWidget.NoDockWidgetFeatures)
        self.top_dock.setWidget(top)
        self.addDockWidget(QtCore.Qt.TopDockWidgetArea, self.top_dock)
        self.setCorner(QtCore.Qt.TopLeftCorner, QtCore.Qt.TopDockWidgetArea)
        self.setCorner(QtCore.Qt.TopRightCorner, QtCore.Qt.TopDockWidgetArea)
        self.preview = PreviewPanel()
        self.preview.test_requested.connect(self.toggle_source_test)
        self.rx_panel = RxPanel(store=self.store)
        self.preview_dock = W.QDockWidget("TX PROGRAM · RX monitor", self)
        self.preview_dock.setObjectName("programDock")
        self.preview_dock.setWidget(MonitorScroll(MonitorColumn(self.preview, self.rx_panel)))
        self.preview_dock.setFeatures(W.QDockWidget.DockWidgetMovable | W.QDockWidget.DockWidgetFloatable | W.QDockWidget.DockWidgetClosable)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.preview_dock)
        self.preview.setMinimumWidth(360)
        self.preview_guard = DatvOnlyDock(self, self.preview_dock)
        QtCore.QTimer.singleShot(400, self.size_monitor_dock)
        self.preview_button.clicked.connect(lambda: (self.preview_dock.show(), self.preview_dock.raise_()))
        # v0.27.0: RX DSP MONITOR in the main window (it was a tab of the Satellites window): resizable, detachable;
        # its page and logic stay in sat_window.SatWindow (created hidden when first needed)
        self.sdr_dock = W.QDockWidget("RX DSP MONITOR", self)
        self.sdr_dock.setObjectName("sdrDock")
        hint = W.QLabel(T("RX DSP MONITOR: click the QO-100 NB spectrum, or double click a transmitter in Satellites"))
        hint.setAlignment(QtCore.Qt.AlignCenter)
        # v0.29.0: page 0 = RX DSP MONITOR, page 1 = RF spectrum of a module (SSTV) that has the reception
        import source_info
        self.sdr_stack = W.QStackedWidget()
        self.sdr_stack.addWidget(hint)
        self.module_panel = source_info.ModulePanel()
        self.module_panel.tune.connect(self.module_tune)
        self.sdr_stack.addWidget(self.module_panel)
        self.sdr_dock.setWidget(self.sdr_stack)
        self.sdr_dock.setFeatures(W.QDockWidget.DockWidgetMovable | W.QDockWidget.DockWidgetFloatable |
                                  W.QDockWidget.DockWidgetClosable)
        self.addDockWidget(QtCore.Qt.BottomDockWidgetArea, self.sdr_dock)
        self.splitDockWidget(self.sdr_dock, self.log_dock, QtCore.Qt.Vertical)      # log under the monitor
        import screen_picker
        self.sdr_dock_key = screen_picker.DockKey(self.sdr_dock)           # v0.76.0
        self.sdr_dock.hide()
        self.sdr_dock.visibilityChanged.connect(lambda v: v and self.ensure_sats())
        # v0.30.0: pages of the operating modes without DATV (SSTV / SSDV window, CW TX + CW RX), detachable
        self.mode_dock = W.QDockWidget("", self)
        self.mode_dock.setObjectName("modeDock")
        self.mode_stack = W.QStackedWidget()
        self.mode_pages = {}
        self.mode_dock.setWidget(self.mode_stack)
        self.voice_fit = VoiceFit(self, self.mode_dock)
        self.mode_dock.setFeatures(W.QDockWidget.DockWidgetMovable | W.QDockWidget.DockWidgetFloatable)
        self.addDockWidget(QtCore.Qt.BottomDockWidgetArea, self.mode_dock)
        self.splitDockWidget(self.sdr_dock, self.mode_dock, QtCore.Qt.Vertical)    # RF spectrum above the page
        self.mode_dock.hide()
        # View menu: log, monitor, information over the RX video
        for dock, label in ((self.log_dock, "Log"), (self.preview_dock, "TX PROGRAM · RX monitor"),
                            (self.sdr_dock, "RX DSP MONITOR")):
            act = dock.toggleViewAction()
            act.setText(T(label))
            self.view_menu.addAction(act)
            if dock is self.preview_dock:
                self.preview_action = act                  # v0.38.5: enabled only in the DATV modes
        self.sstv_sep_action = self.view_menu.addAction(T("SSTV · SSDV in a separate window (full screen)"))
        self.sstv_sep_action.setCheckable(True)           # v0.36.0
        self.sstv_sep_action.setChecked(self.sstv_detached())
        self.sstv_sep_action.toggled.connect(self.set_sstv_detached)
        self.setup_window_tools()                         # v0.45.0: guides, layouts, window bar
        import text_zoom                                  # v0.56.0: text size of each window and panel
        import freq_cal
        freq_cal.migrate(self.store)
        self.text_zoom = text_zoom.TextZoom(self.store if self.store not in (None, False) else None,
                                            self.zoom_target, self)
        self.zoom_menu = self.view_menu.addMenu(T("Text size"))
        self.zoom_menu.aboutToShow.connect(self.fill_zoom_menu)
        self.sdr_band_action = self.view_menu.addAction(T("Whole band of the SDR (second spectrum)"))   # v0.63.0
        self.sdr_band_action.setCheckable(True)
        self.sdr_band_action.setShortcut("Ctrl+B")
        self.sdr_band_action.setToolTip(T("Second spectrum with everything the SDR receives, under the main one; "
                                          "without room for both it takes its place. Remembered for each mode"))
        self.addAction(self.sdr_band_action)
        self.sdr_band_action.triggered.connect(self.set_sdr_band)
        self.scroll_action = self.view_menu.addAction(T("Waterfall speed (rows per second, % of the expected)"))
        self.scroll_action.setCheckable(True)             # v0.66.0
        self.scroll_action.setToolTip(T("Label on each waterfall: green = as expected, amber below 90 %, red below 70 % "
                                        "(receiver, network or PC too slow)"))
        scroll_meter.ON = str(self.store.value("scroll_meter", "true") if self.store else "true").lower() == "true"
        self.scroll_action.setChecked(scroll_meter.ON)
        self.scroll_action.toggled.connect(self.set_scroll_meter)
        self.build_rate_menu()                            # v0.67.0
        self.sdr_band.back.setText("▲ " + T("BAND SPECTRUM"))
        self.sdr_band.back.setToolTip(T("Back to the spectrum of the band (Ctrl+B)"))
        self.sdr_band.back.clicked.connect(lambda: self.set_sdr_band(False))
        self.osd_action = self.view_menu.addAction(T("Information over the RX video"))
        self.osd_action.setCheckable(True)
        self.osd_action.setShortcut("Ctrl+I")
        self.addAction(self.osd_action)          # v0.57.0: the menu bar is hidden, the shortcut stays
        self.osd_action.setChecked(self.rx_panel.view.osd_on)
        self.osd_action.toggled.connect(lambda on: (self.rx_panel.view.set_osd(on),
                                                     self.store and self.store.setValue("rx_osd", on)))
        self.rx_panel.view.osd_toggled.connect(lambda on: (self.osd_action.blockSignals(True),
                                                            self.osd_action.setChecked(on),
                                                            self.osd_action.blockSignals(False)))
        if self.store not in (None, False) and str(self.store.value("log_visible", "true")).lower() == "false":
            self.log_dock.hide()
        self.log_dock.visibilityChanged.connect(lambda v: self.store not in (None, False) and alive(self)
                                                and not self.isMinimized()
                                                and self.isVisible() and self.store.setValue("log_visible", v))
        # Pd4Pdx system sounds
        self.sounds = Sounds(self.store)
        self.rx_panel.lock_changed.connect(lambda on: self.sounds.play("lock" if on else "unlock"))
        for m in (menu, self.view_menu):
            m.aboutToShow.connect(lambda: self.sounds.play("page"))
        # QO-100 WB receive spectrum under the band plan (v0.7.0)
        self.sweep, self.sweep_cycles = None, -1
        self.sweep_timer = QtCore.QTimer(self)
        self.sweep_timer.setInterval(200)
        self.sweep_timer.timeout.connect(self.poll_sweep)
        self.rx_band.tune_requested.connect(self.rx_tune)
        self.rx_panel.clicked_tune.connect(self.sync_tx_to_rx)    # v0.54.0: RX monitor clicks follow SYNC too
        self.rx_band.nb_listen.connect(self.listen_nb)
        self.sdr_band.nb_listen.connect(self.sdr_band_click)
        for sp in (self.rx_band, self.sdr_band):          # v0.63.0: one cursor, the same frequency in both
            sp.hovered.connect(self.rx_band.set_cursor)
            sp.hovered.connect(self.sdr_band.set_cursor)
        self.band_room_timer = QtCore.QTimer(self)
        self.band_room_timer.setSingleShot(True)
        self.band_room_timer.setInterval(120)
        self.band_room_timer.timeout.connect(self.place_sdr_band)
        for dock in (self.sdr_dock, self.mode_dock):
            dock.topLevelChanged.connect(lambda _=False: self.band_room_timer.start())
            dock.visibilityChanged.connect(lambda _=False: alive(self) and self.band_room_timer.start())
        self.bandplan.listen_requested.connect(self.listen_nb)
        self.rx_band.align_beacon.connect(self.align_nb_beacon)
        self.rx_band.note.connect(self.log_line)
        self.rx_band.scan_toggled.connect(self.toggle_scan)
        self.rx_band.link.setChecked(str(self.store.value("rx_link", "false")).lower() == "true" if self.store else False)
        self.rx_band.link_toggled.connect(lambda on: self.store and self.store.setValue("rx_link", on))
        self.rx_panel.before_start = self.stop_scan_if_same
        self.rx_panel.busy_check = self.rx_busy
        self.rx_panel.direct_rx = self.op_mode == op_modes.DATV_TROPO
        self.rx_panel.freq.valueChanged.connect(self.remember_rx_freq)          # v0.31.0: RX frequency per mode
        # spectrum hand-over rules (10/12): PLAY back after the RX signal ends, Pluto TX = own downlink only
        self.pan_resume, self.pan_tx_parked = False, False
        # BATC online spectrum (v0.15.0): internet probe in a thread, fallback to the local receiver for 60 s
        self.sweep_source, self.batc_ok, self.batc_down_until, self.batc_probe_t = "", None, 0.0, 0.0
        if self.store:
            if not self.store.value("pan_source_v15"):            # once: 'same as the RX' becomes 'automatic'
                if str(self.store.value("pan_source", "rx")) == "rx":
                    self.store.setValue("pan_source", "auto")
                self.store.setValue("pan_source_v15", "1")
            self.probe_batc()
        self.rx_watch_t0, self.rx_absent_since, self.rx_idle_since = 0.0, None, None
        self.apply_band3cm()                              # v0.56.0: 3 cm TX mode (harmonic / fundamental)
        self.pan_watch = QtCore.QTimer(self)
        self.pan_watch.setInterval(500)
        self.pan_watch.timeout.connect(self.watch_pan)
        self.pan_watch.start()
        # v0.26.2: SDR windows (RX DSP MONITOR, SSTV, HSmodem) on the spectrum: tuning markers, and with the same
        # device as the spectrum its sweep stops (it was retuning the SDR = audio and spectrum in pieces) and the
        # SDR's own band is shown live instead
        sdr_audio.OPEN_HOOKS.append(self.sdr_opening)
        pluto_plus.DATV_ON_AIR = lambda: getattr(self, "board", "") == "plutoplus" and hasattr(self, "controller") and \
            self.controller.state in ("starting", "running", "stopping")          # v0.72.0: its oscillator stays on
        pluto_plus.NARROW_RX = lambda: getattr(self, "board", "") == "plutoplus" and pluto_plus.tx_enabled(self.store)
        self.rx_panel.wide_ok = self.datv_wide_ok
        sdr_audio.PLUTO_WIDE_OK = self.pluto_wide_ok              # v0.55.0: wide Pluto RX, not under a DATV TX
        import own_window
        self.own = own_window.OwnMonitor(self)            # v0.69.0: my own signal on the downlink during the TX
        self.sdr_timer = QtCore.QTimer(self)
        self.sdr_timer.setInterval(80)                    # v0.66.0: only looks for a new spectrum (4 per second)
        self.sdr_timer.timeout.connect(self.sdr_feed)
        self.sdr_timer.start()
        self.pic_sat = None                               # v0.66.0: [satellite, DL MHz, offset MHz, dial set]
        self.pic_timer = QtCore.QTimer(self)
        self.pic_timer.setInterval(1000)
        self.pic_timer.timeout.connect(self.follow_picture_sat)
        self.pic_timer.start()
        self.apply_spectrum_rate()                        # v0.67.0: the timers above at the speed chosen
        self.rx_panel.spectrum.connect(self.rx_live_spectrum)
        self.rx_panel.tuned.connect(self.rx_band.set_rx)
        self.rx_panel.tuned.connect(lambda *_: (self.sdr_band.refresh(), self.band_room_timer.start()))   # v0.74.0
        self.rx_panel.emit_tuned()
        self.rx_panel.source.currentIndexChanged.connect(lambda _i: self.refresh_boards(force=True))
        self.rx_panel.source.currentIndexChanged.connect(self.sync_band_source)
        self.sync_band_source()
        QtCore.QTimer.singleShot(6000, self.ensure_pass_alerts)   # v0.68.0
        QtCore.QTimer.singleShot(1500, self.autostart_panorama)   # the receiver starts with the program (PLAY)
        self.color_tiles()
        self.update_rx_band()
        self.update_theme_button()
        self.ports = []
        self.apply_board()
        self.refresh_devices()
        self.ports_timer = QtCore.QTimer(self)
        self.ports_timer.setInterval(2000)
        self.ports_timer.timeout.connect(self.refresh_boards)
        self.ports_timer.start()
        self.pluto_found = None
        self.pluto_timer = QtCore.QTimer(self)                 # ADALM-Pluto present? (not while it transmits)
        self.pluto_timer.setInterval(5000)
        self.pluto_timer.timeout.connect(lambda: self.controller.state == "idle" and not self.pluto_in_use()
                                         and self.probe_pluto())
        self.pluto_timer.start()
        if not os.environ.get("PD4PDX_NO_PLUTO_PROBE"):
            self.probe_pluto()
        self.plus_found, self.plus_error, self.cable_dhcp = None, "", None        # v0.64.0: PLUTO+ on the network
        self.plus_timer = QtCore.QTimer(self)
        self.plus_timer.setInterval(5000)
        self.plus_timer.timeout.connect(self.probe_plus)
        self.plus_timer.start()
        self.apply_cable_dhcp()
        self.probe_plus()
        self.mark_mode()                           # v0.30.0: operating mode
        self.apply_click_rules()
        self.fit_rx_freq()
        self.apply_view_layout()                   # v0.30.0: the panels of the operating mode
        i18n.translate_tree(self)

    def value(self, key):
        w = self.widgets[key]
        if isinstance(w, W.QCheckBox):
            return w.isChecked()
        if isinstance(w, (W.QSpinBox, W.QDoubleSpinBox, LevelSlider)):
            return w.value()
        if isinstance(w, W.QLineEdit):
            return w.text().strip()
        if w.isEditable():
            if key == "baud":
                text = w.currentText().replace("kS/s", "").strip().replace(",", ".")
                rate = float(text) * 1000
                if not rate.is_integer():
                    raise ValueError("Use a whole number of symbols/s")
                return int(rate)
            if w.currentIndex() >= 0 and w.currentText() == w.itemText(w.currentIndex()):
                return w.currentData()
            return w.currentText().strip()
        return w.currentData()

    def settings(self):
        values = {key: self.value(key) for key in self.widgets}
        if getattr(self, "board", "") == "pluto":            # TX with the ADALM-Pluto (tx_dvbs.py --pluto URI)
            values["pluto"] = self.pluto_uri()
            values["pluto_gain"] = self.pluto_attenuation()
            values["port"] = ""
        elif getattr(self, "board", "") == "plutoplus":      # v0.72.0
            values["pluto"] = pluto_plus.PREFIX + pluto_plus.uri_of(self.store)
            values["pluto_gain"] = self.pluto_attenuation()
            values["port"] = ""
        elif getattr(self, "board", "") == "hackrf":         # TX with the HackRF One (tx_dvbs.py --hackrf)
            values["hackrf"] = "hackrf"
            values["hackrf_gain"] = self.hackrf_level()
            values["hackrf_amp"] = self.store is not None and str(self.store.value("hackrf_amp", "false")).lower() == "true"
            values["port"] = ""
        return Settings(**values)

    def hackrf_level(self):
        """HackRF TX level below the maximum = base level of the Settings + the Level slider (0 .. -47 dB, TX VGA)."""
        base = float(self.store.value("hackrf_tx_gain", -20.0)) if self.store else -20.0
        level = self.widgets["level_db"].value() if hasattr(self, "widgets") and "level_db" in self.widgets else 0.0
        return max(-47.0, min(0.0, base + level))

    def pluto_attenuation(self):
        """Pluto TX attenuation = base level of the Settings + the Level slider (12/12: the slider moves the Pluto too)."""
        base = float(self.store.value("pluto_tx_gain", -20.0)) if self.store else -20.0
        if getattr(self, "board", "") == "plutoplus":
            base = pluto_plus.tx_level(self.store)
        level = self.widgets["level_db"].value() if hasattr(self, "widgets") and "level_db" in self.widgets else 0.0
        return max(-89.75, min(0.0, base + level))

    def update_tx_level_text(self):
        if not hasattr(self, "preview"):
            return
        if getattr(self, "board", "") in ("pluto", "plutoplus"):
            text = T("attenuation") + f" {self.pluto_attenuation():.1f} dB"
        elif getattr(self, "board", "") == "hackrf":
            text = "HackRF " + f"{self.hackrf_level():.0f} dB"
        else:
            text = T("Level") + f" {self.widgets['level_db'].value():+.1f} dB"
        self.preview.spectrum.level_text = text
        self.preview.spectrum.update()

    def level_live(self, _value=0.0):
        """Level slider moved: on air with the Pluto the attenuation changes at once; the ESP boards take the level
        at the next PTT (their firmware gets the amplitude only when the transmission starts)."""
        if not hasattr(self, "controller") or self.controller.state not in ("starting", "running"):
            return
        if getattr(self, "board", "") in ("pluto", "plutoplus"):
            self.update_tx_level_text()
            path = getattr(self.controller, "level_file", None)
            if path is not None:
                try:
                    tmp = Path(str(path) + ".tmp")
                    tmp.write_text(f"{self.pluto_attenuation():.2f}\n", encoding="ascii")
                    tmp.replace(path)
                except OSError as e:
                    self.log_line(f"Level: {e}")
        elif not getattr(self, "_level_hint", False):
            self._level_hint = True
            self.log_line(T("Level: with the ESP32 boards the new level is used at the next PTT"))

    def pluto_wide_ok(self):
        """v0.55.0: the Pluto may receive at 4.8 MS/s (setting on), but never in DVB-S2 with the Pluto as TX board:
        the DATV TX (tx_dvbs.py, another process) runs at 2.4 MS/s on the same clock."""
        on = str(self.store.value("pluto_wide", "true")).lower() == "true" if self.store else True
        return on and not (getattr(self, "op_mode", "") in op_modes.DATV_MODES and getattr(self, "board", "") == "pluto")

    def datv_wide_ok(self, kind):
        """v0.75.1: may the DVB-S2 RX of a Pluto board (`kind`) use its widest rate? RX and TX of one board share the clock:
        on the terrestrial bands wide until the PTT (narrow_pluto_rx), on QO-100 narrow as soon as it is the TX board."""
        if kind == "pluto" and self.store and str(self.store.value("pluto_wide", "true")).lower() != "true":
            return False
        if getattr(self, "board", "") != kind or kind == "plutoplus" and not pluto_plus.tx_enabled(self.store):
            return True
        if self.op_mode != op_modes.DATV_TROPO:
            return False
        ok = not getattr(self, "_tx_soon", False) and not (hasattr(self, "controller") and self.controller.state != "idle")
        self._rx_narrowed = not ok                        # wide again after the TX (widen_pluto_rx)
        return ok

    def pluto_uri(self):
        return str(self.store.value("pluto_uri", pluto.DEFAULT_URI)) if self.store else pluto.DEFAULT_URI

    def pluto_in_use(self):
        """v0.26.2: our own receivers stream from the Pluto (it is there): no extra libiio context every 5 s."""
        return sdr_audio.holds("pluto") or (self.sweep is not None and self.sweep_source == "pluto") or \
            (self.rx_panel.running() and self.rx_panel.source.currentData() == "pluto")

    def probe_pluto(self):
        """Background check of the Pluto every 5 s (libiio context, ~0.1 s): self.pluto_found = (model, serial, fw)."""
        if getattr(self, "_pluto_busy", False):
            return
        self._pluto_busy = True

        def work(uri=self.pluto_uri()):
            try:
                import pluto
                self.pluto_found = pluto.find(uri) if pluto.available() else None
            finally:
                self._pluto_busy = False
        threading.Thread(target=work, daemon=True).start()

    # --- v0.64.0 (the user, 30/12): PLUTO+ on the network, reception only -------------------------------------
    def plus_in_use(self):
        return self.cal_busy() or sdr_audio.holds("plutoplus") or (self.sweep is not None and self.sweep_source == "plutoplus") or \
            (self.rx_panel.running() and self.rx_panel.source.currentData() == "plutoplus")

    def probe_plus(self):
        """Every 5 s in a thread: is the PLUTO+ there? Its TX oscillator is switched off when it appears."""
        for host, mac, ip in (self.cable_dhcp.events if self.cable_dhcp is not None else ()):
            self.log_line(T("PLUTO+: address {ip} given to {h} ({m}) on the direct cable").format(ip=ip, h=host, m=mac))
        if self.cable_dhcp is not None:
            self.cable_dhcp.events = []
        done = getattr(self, "_plus_new", None)
        if done is not None:                              # result of the last thread, logged here (GUI thread)
            self._plus_new = None
            was, self.plus_found = self.plus_found, done[0]
            f = self.plus_found
            if f and not was:
                self.log_line(T("PLUTO+ found: {m} · fw {f} · {u}").format(m=f["model"], f=f["fw"], u=done[1]))
            if f and f["quieted"]:
                self.log_line(T("PLUTO+: its TX oscillator was ON, switched off"))
            if f and f["error"] and not (was and was["error"] == f["error"]):
                self.log_line(f["error"])
        uri = pluto_plus.uri_of(self.store)
        if not os.environ.get("PD4PDX_NO_PLUTO_PROBE"):
            self.offer_alignment()
        if os.environ.get("PD4PDX_NO_PLUTO_PROBE") or getattr(self, "_plus_busy", False) or self.plus_in_use():
            return
        if not uri:
            self.plus_found = None
            return
        self._plus_busy = True
        serial = (getattr(self, "pluto_found", None) or ("", "", ""))[1]

        def work(purl=self.pluto_uri()):
            try:
                self._plus_new = (pluto_plus.probe(uri, purl, serial), uri)
            finally:
                self._plus_busy = False
        threading.Thread(target=work, daemon=True).start()
        QtCore.QTimer.singleShot(1500, lambda: getattr(self, "_plus_new", None) is not None and self.probe_plus_show())

    def probe_plus_show(self):
        """The first result without waiting for the next turn of the timer."""
        busy, self._plus_busy = getattr(self, "_plus_busy", False), True
        self.probe_plus()
        self._plus_busy = busy

    def apply_cable_dhcp(self):
        """The small DHCP server of the direct cable follows its setting."""
        on = self.store not in (None, False) and str(self.store.value("plutoplus_link", "")) == "cable" and \
            not os.environ.get("PD4PDX_NO_DHCP")
        if on and self.cable_dhcp is None:
            self.cable_dhcp = dhcp_cable.CableDhcp()
            self.cable_dhcp.start()
        elif not on and self.cable_dhcp is not None:
            self.cable_dhcp.stop()
            self.cable_dhcp = None

    def edit_ppm_row(self, form, kind):
        """v0.65.2: the correction in force of a device (the same of Tools > Frequency alignment), also by hand."""
        import freq_cal_window
        form.addRow(T("Frequency correction"), freq_cal_window.PpmRow(self, kind))

    def plus_status(self):
        """One line for the Settings: what is happening with the PLUTO+."""
        f = self.plus_found
        if f and f["same"]:
            return T("PLUTO+ and ADALM-Pluto have the same address: give each one its own (Settings)")
        if f:
            return T("Connected") + f": {f['model']} · fw {f['fw']} · {pluto_plus.uri_of(self.store)}"
        d = self.cable_dhcp
        if d is None:
            return T("not connected")
        return {"listen": T("Waiting for the PLUTO+: switch it off and on again with the cable connected"),
                "error": T("The address server cannot start (another DHCP server, or Linux without root)") + f": {d.error}"
                }.get(d.status, T("No direct cable found: connect it, and leave the Ethernet adapter of the PC on "
                                  "automatic address"))

    def plus_settings_page(self, form, section):
        """Settings > PLUTO+: how it is connected, address, rate, gain, and the explanation."""
        store = self.store or QtCore.QSettings("SP8ESA", "ESP32-DATV")
        section(form, T("Connection"))
        link = W.QComboBox()
        for key, label in (("router", T("To the router / switch (the router gives the address)")),
                           ("cable", T("Direct cable to this PC (Pd4Pdx gives the address)"))):
            link.addItem(label, key)
        link.setCurrentIndex(1 if str(store.value("plutoplus_link", "")) == "cable" else 0)
        form.addRow(T("Cable"), link)
        uri = W.QLineEdit(pluto_plus.norm(store.value("plutoplus_uri", "")))
        row = W.QHBoxLayout()
        row.addWidget(uri, 1)
        find = W.QPushButton(T("Search the network"))
        find.setToolTip(T("Looks for Pluto / Pluto+ boards in the networks of this PC (read only, some seconds)"))
        row.addWidget(find)
        form.addRow(T("Address"), row)
        status = W.QLabel()
        status.setWordWrap(True)
        form.addRow(T("Status"), status)

        def show():
            uri.setPlaceholderText(pluto_plus.CABLE_URI if link.currentData() == "cable" else "ip:192.168.1.50")
            if not getattr(self, "_plus_search", None):
                status.setText(self.plus_status())

        def changed():
            store.setValue("plutoplus_link", link.currentData())
            store.setValue("plutoplus_uri", pluto_plus.norm(uri.text()))
            self.plus_found = None
            self.apply_cable_dhcp()
            self.probe_plus()
            show()
        link.currentIndexChanged.connect(lambda _i: changed())
        uri.editingFinished.connect(changed)

        def search():
            box = {"found": None}
            self._plus_search = box
            find.setEnabled(False)
            status.setText(T("Searching…"))
            skip = [self.pluto_uri()]

            def work():
                try:
                    box["found"] = pluto_plus.search(dhcp_cable.pc_addresses(), skip)
                except Exception:
                    box["found"] = []
            threading.Thread(target=work, daemon=True).start()

        def tick():
            box = getattr(self, "_plus_search", None)
            if box and box["found"] is not None:
                self._plus_search = None
                find.setEnabled(True)
                usb = (getattr(self, "pluto_found", None) or ("", "", ""))[1]
                hits = [h for h in box["found"] if not usb or h[2] != usb]    # not the ADALM-Pluto of the other tile
                if hits:
                    uri.setText(hits[0][0])
                    changed()
                else:
                    status.setText(T("No board found"))
                    return
            show()
        find.clicked.connect(search)
        timer = QtCore.QTimer(status)
        timer.timeout.connect(tick)
        timer.start(1000)
        section(form, T("Transmission (TX)"))              # v0.72.0
        txon = W.QCheckBox(T("Transmission enabled"))
        txon.setChecked(pluto_plus.tx_enabled(store))
        txon.setToolTip(T("Off: the PLUTO+ is never switched on in TX, whatever the program does"))
        txon.toggled.connect(lambda on: (store.setValue("plutoplus_tx", "true" if on else "false"),
                                         self.refresh_boards(force=True)))
        form.addRow("", txon)
        lev = W.QDoubleSpinBox()
        lev.setRange(-89.75, 0.0)
        lev.setDecimals(2)
        lev.setSuffix(" dB")
        lev.setValue(pluto_plus.tx_level(store))
        lev.setToolTip(T("TX attenuation of the PLUTO+: 0 dB = full power, -89.75 dB = minimum. Start low"))
        lev.valueChanged.connect(lambda v: store.setValue("plutoplus_tx_gain", v))
        form.addRow(T("TX level"), lev)
        txnote = W.QLabel(T("First test on a dummy load or a long attenuated cable, never on the antenna. No filter on the "
                            "output: harmonics go out too. While it is the TX device it receives at 2.4 MS/s."))
        txnote.setWordWrap(True)
        txnote.setStyleSheet("color:#ff9a1f")
        form.addRow(txnote)
        section(form, T("Reception (RX)"))
        rate = W.QComboBox()
        for key, label in (("10", "10 MS/s · 8 MHz"), ("4.8", "4.8 MS/s · 3.84 MHz"), ("2.4", "2.4 MS/s · 0.96 MHz")):
            rate.addItem(label, key)
        rate.setCurrentIndex(max(0, rate.findData(str(store.value("plutoplus_rate", "10")))))
        rate.setToolTip(T("Band received in the narrow modes and in the spectrum (next reception start). 10 MS/s needs a "
                          "gigabit cable (no Wi-Fi) and more CPU: on an old PC choose 4.8 or 2.4"))
        rate.currentIndexChanged.connect(lambda _i: store.setValue("plutoplus_rate", rate.currentData()))
        form.addRow(T("Band received"), rate)
        gain = W.QComboBox()
        gain.addItem(T("Automatic (AGC)"), "auto")
        for g in range(0, 74, 5):
            gain.addItem(f"{g} dB", str(g))
        gain.setCurrentIndex(max(0, gain.findData(str(store.value("plutoplus_rx_gain", "auto")))))
        gain.currentIndexChanged.connect(lambda _i: store.setValue("plutoplus_rx_gain", gain.currentData()))
        form.addRow(T("RX gain"), gain)
        note = W.QLabel("\n".join((
            T("PLUTO+ = Pluto+, LibreSDR or another AD936x board on the network; "
              "the ADALM-Pluto on USB keeps its own tile."),
            T("Router: connect the board to the router, press Search the network, then reserve that address in the router."),
            T("Attention: many of these boards also use 192.168.2.1 (their USB side). "
              "If your router has that address, use the direct cable."),
            T("Direct cable: leave the Ethernet adapter of the PC on automatic address, choose Direct cable here, then switch the "
              "board off and on. Pd4Pdx must be open: it answers only on a cable without a router "
              "and only to these boards. If Windows asks, allow the access to the network."),
            T("Its TX oscillator is switched off by itself, except while Pd4Pdx transmits."),
        )))
        note.setWordWrap(True)
        form.addRow(note)
        show()

    def populate(self, settings):
        self._loading = True
        self.widgets["level_db"].set_modulation(settings.mod)
        for key, value in asdict(settings).items():
            if key in self.widgets and key not in ("fec", "mod", "frame", "standard"):
                self.set_value(key, value)
        for key in ("standard", "mod", "frame"):
            self.set_value(key, getattr(settings, key))
        self._loading = False
        self.update_choices()
        self.set_value("fec", settings.fec)
        self.settings_changed()

    def set_value(self, key, value):
        w = self.widgets[key]
        if isinstance(w, W.QCheckBox):
            w.setChecked(bool(value))
        elif isinstance(w, (W.QSpinBox, W.QDoubleSpinBox, LevelSlider)):
            w.setValue(value)
        elif isinstance(w, W.QLineEdit):
            w.setText(str(value))
        else:
            index = w.findData(value)
            if index < 0 and key in ("ipcam", "ipcam_audio") and value:
                w.addItem(str(value), value)                  # kept until the lists are read again
                index = w.count() - 1
            if index >= 0:
                w.setCurrentIndex(index)
            elif w.isEditable():
                w.setEditText(f"{value / 1000:g}" if key == "baud" else str(value))

    def select_channel(self, frequency):
        self.widgets["freq"].setValue(frequency)
        if hasattr(self, "sounds"):
            self.sounds.play("slot")
        from qo100_bandplan import UPLINK_MIN, UPLINK_MAX
        if hasattr(self, "rx_band") and self.rx_band.link.isChecked() and self.spectrum_view == "qo100" and \
                UPLINK_MIN <= frequency <= UPLINK_MAX:
            try:
                baud = int(self.value("baud"))
            except (TypeError, ValueError):
                baud = 333000
            self.rx_panel.tune(round(frequency + DL_OFFSET, 3), baud)
        elif hasattr(self, "rx_band") and self.rx_band.link.isChecked() and self.op_mode == op_modes.DATV_TROPO \
                and self.rx_band.direct():
            try:                                              # v0.54.0: TROPO, SYNC on: the RX on the same frequency
                baud = int(self.value("baud"))
            except (TypeError, ValueError):
                baud = 333000
            if self.rx_panel.sr.findData(baud) < 0:
                baud = self.rx_panel.sr.currentData()
            self.rx_panel.tune(round(frequency, 3), baud)

    # --- QO-100 WB receive spectrum ---------------------------------------------------------------------------
    def update_rx_band(self):
        if hasattr(self, "rx_panel"):                     # v0.56.0: DATV TROPO on 3 cm = through the LNB
            self.rx_panel.direct_rx = self.op_mode == op_modes.DATV_TROPO and self.spectrum_view != "3cm"
            self.mark_mode()
        if hasattr(self, "band_selector"):
            self.band_selector.set_current(self.spectrum_view)
        if hasattr(self, "rx_band"):
            # v0.28.0: a receive spectrum in every band (directly, LO 0) as in the QO-100 views (through the LNB)
            v = self.spectrum_view
            low, high = (None, None) if v in ("qo100", "qo100nb") else band_views.VIEW_RANGE.get(v, (None, None))
            if (self.rx_band.view, self.rx_band.low, self.rx_band.high) != \
                    (v, low if low is not None else self.rx_band.low, high if high is not None else self.rx_band.high) \
                    or self.rx_band.view != v:
                was = self.sweep is not None
                self.stop_scan()
                self.rx_band.message = ""                 # v0.74.0: a note about the band just left
                self.rx_band.set_view(v, low, high)
                self.sdr_band.clear()
                if hasattr(self, "band_room_timer"):
                    self.band_room_timer.start()
                if was:
                    self.rx_band.scan.setChecked(True)      # the spectrum goes on in the new view
            self.rx_band.update()
        if hasattr(self, "top_dock"):
            QtCore.QTimer.singleShot(0, lambda: self.resizeDocks(
                [self.top_dock], [self.top_dock_height()], QtCore.Qt.Vertical))

    def top_dock_height(self):
        """v0.61.0: height of the top dock = what the header and the band plan need + the extra height the user gave
        to the waterfall (dragging the edge): a band change no longer takes it away."""
        rb = getattr(self, "rx_band", None)
        extra = sum(max(0, s.height() - s.minimumHeight()) for s in (rb, getattr(self, "sdr_band", None))
                    if s is not None and s.isVisible())
        return self.top_area.sizeHint().height() + extra

    def rx_tune(self, dl, sr):
        """Click on a signal of the band spectrum: the RX goes there (and starts); linked: the TX slot follows."""
        self.stop_scan_if_same()
        self.sounds.play("slot")
        self.rx_panel.tune(dl, sr, start=True)                   # a click on a signal always receives it
        self.sync_tx_to_rx(dl, sr)

    def sync_tx_to_rx(self, dl, sr):
        """v0.54.0 (the user, 29/12: "with TX=RX SYNC a click on the spectrum does not move RX and TX together"):
        one rule for every click that tunes the DATV RX (band spectrum, RX monitor spectrum and its side spectrum).
        QO-100 WB: TX on the uplink slot of the signal (as before); DATV TROPO (bands received directly): TX on the
        same frequency, with the same SR when the TX board has it. Never while on the air (it would need a restart
        of the transmission): a line in the log says so instead of doing nothing silently."""
        if not self.rx_band.link.isChecked() or self.op_mode not in op_modes.DATV_MODES:
            return False
        if self.controller.state != "idle":
            self.log_line(T("TX⇄RX SYNC: on the air the TX does not move (PTT STOP, then click again)"))
            return False
        rate_ok = sr // 1000 in BOARD_RATES.get(self.board, ())
        if self.spectrum_view == "qo100":
            from qo100_bandplan import CHANNELS, BEACON_UPLINK, UPLINK_MIN, UPLINK_MAX
            ul = dl - DL_OFFSET
            if abs(ul - BEACON_UPLINK) < 0.9 or not UPLINK_MIN <= ul <= UPLINK_MAX:
                self.log_line(T("RX on the beacon (or outside the WB uplink): the TX slot is not moved"))
                return False
            near = min(CHANNELS, key=lambda c: abs(c.uplink - ul))
            self.widgets["freq"].setValue(near.uplink if abs(near.uplink - ul) < 0.06 else round(ul, 3))
        elif self.rx_band.direct():
            low, high = band_views.VIEW_RANGE.get(self.spectrum_view, (None, None))
            if low is not None and not low <= dl <= high:
                self.log_line(T("TX⇄RX SYNC: {f:.3f} MHz is outside the band, the TX is not moved").format(f=dl))
                return False
            self.widgets["freq"].setValue(round(dl, 3))
        else:
            return False
        if rate_ok:
            self.set_value("baud", sr)
        self.settings_changed()
        return True

    SHARED_TUNERS = ("rtl", "pluto", "plutoplus", "hackrf")          # one tuner: sweep or SDR receiver, never both

    def sdr_holder(self, source):
        """The SDR receiver (RX DSP MONITOR, SSTV, HSmodem) that holds this one-tuner device, or None."""
        if source not in self.SHARED_TUNERS:
            return None
        return next((a for a in sdr_audio.active() if a.kind == source), None)

    # v0.29.0 (26/12, the user): a module (SSTV RX / TX, SSDV, HSmodem) that receives or transmits with an SDR takes
    # the reception of the main window over: shared reception performs badly. DATV RX, RX DSP MONITOR and the
    # spectrum PLAY stop; PLAY comes back when the module ends; the main spectrum shows the module's band.
    MODULE_OWNERS = ("SSTV", "SSDV", "HSmodem", "SSTV TX")

    def module_holder(self):
        """The SdrAudio of a module now receiving, or None."""
        return next((a for a in sdr_audio.active() if a.owner in self.MODULE_OWNERS), None)

    def module_tx_kind(self):
        """'pluto' / 'hackrf' while the SSTV window transmits with an SDR, else ''."""
        tx = getattr(getattr(self, "sstv_win", None), "tx", None)
        snd = getattr(tx, "sender", None)
        if snd is not None and getattr(snd, "running", False) and tx.output.currentData() in band_views.SDR_TX:
            return tx.output.currentData()
        return ""

    def module_busy(self):
        return self.module_holder() is not None or bool(self.module_tx_kind()) or self.cal_busy()

    # --- v0.65.0 (the user, 30/12): frequency alignment of the SDRs ---------------------------------------------
    def cal_busy(self):
        """A measure of the Frequency alignment window is running (it holds the SDRs)."""
        w = getattr(self, "cal_win", None)
        return w is not None and w.job is not None and not w.job.done

    def open_freq_cal(self):
        import freq_cal_window
        return freq_cal_window.open_window(self)

    def offer_alignment(self):
        """PLUTO and PLUTO+ together for the first time on this PC: the alignment window once, when nothing works."""
        import freq_cal
        a, b = getattr(self, "pluto_found", None), getattr(self, "plus_found", None)
        if not (a and b and a[1] and b["serial"]) or b["same"] or self.store in (None, False) or not self.isVisible():
            return
        pair = f"{a[1]}+{b['serial']}"
        if str(self.store.value("freq_cal_offered", "")) == pair or self.tx_on_air() or self.module_busy() or \
                self.rx_panel.running() or sdr_audio.active() or W.QApplication.activeModalWidget() is not None:
            return
        self.store.setValue("freq_cal_offered", pair)
        if any(freq_cal.ppm(freq_cal.ad_key(s)) for s in (a[1], b["serial"])):
            return
        self.log_line(T("PLUTO and PLUTO+ found: align their frequencies (Tools > Frequency alignment)"))
        self.open_freq_cal()

    def rx_busy(self, key):
        """Why the DATV RX cannot start on this receiver now ('' = it can)."""
        why = self.hackrf_busy(key)
        if why:
            return why
        if self.cal_busy():
            return T("Frequency alignment") + ": " + T("Measuring…")
        a = self.module_holder()
        if a is not None and a.kind == key:
            return T("The {d} is receiving for the {m} window: stop it there first").format(d=key, m=a.owner)
        if key and key == self.module_tx_kind():
            return T("The {d} is transmitting for the SSTV window: stop it there first").format(d=key)
        return ""

    def module_takeover(self, owner, kind, dial_mhz=None):
        """A module starts with an SDR: everything that receives in the main window stops (logged)."""
        if owner in ("SSTV", "SSDV", "SSTV TX") and self.op_mode not in op_modes.PICTURE_MODES:
            self.set_mode(op_modes.SSTV)                  # v0.30.0: a picture tool = the SSTV mode
        stopped = []
        if self.rx_panel.running():
            self.rx_panel.run_button.setChecked(False)
            stopped.append("DATV RX")
        w = getattr(self, "sat_win", None)
        if w is not None and w.mon is not None:
            w.close_monitor()
            stopped.append("RX DSP MONITOR")
        if self.sweep is not None:
            self.stop_scan()
            self.pan_resume = True                        # PLAY again when the module ends
            stopped.append(T("spectrum PLAY"))
        again = getattr(self, "module_owner", None) == owner
        self.module_owner = owner
        if dial_mhz:                                      # the main spectrum on the module's band
            self.module_view(dial_mhz)
        if stopped or not again:                          # (a retune of the module reopens its receiver: quiet)
            self.log_line(T("{m}: reception of the main window stopped ({w})")
                          .format(m=owner, w=", ".join(stopped) or T("nothing was receiving")))
        self.show_module_panel()

    def module_view(self, dial_mhz):
        """Band view of the main window that shows dial_mhz (QO-100 NB for 10489.5-10490, else the band)."""
        if 10489.5 <= dial_mhz <= 10490.0:
            view = "qo100nb"
        elif 10490.0 < dial_mhz <= 10500.0:
            view = "qo100"
        else:
            view = band_views.view_for_frequency(dial_mhz, self.spectrum_view)
        if view and view != self.spectrum_view:
            self.set_spectrum(view)

    def show_module_panel(self):
        """The module's RF spectrum in the RX DSP MONITOR area of the main window (SSTV RX feeds it)."""
        owner = getattr(self, "module_owner", None)
        if owner != "SSTV" or getattr(self.sstv_win, "rf_host", None) is None:
            return
        rx = self.sstv_win.rx
        self.module_panel.attach(owner, rx.panel_text())
        if self.sdr_dock.isHidden():
            self.release_sdr_band()
        self.sdr_stack.setCurrentWidget(self.module_panel)
        self.sdr_dock.setWindowTitle(T("SSTV RX · RF spectrum"))
        self.sdr_dock.show()
        self.sdr_dock.raise_()
        QtCore.QTimer.singleShot(0, self.fill_sdr_dock)

    def hide_module_panel(self):
        self.module_panel.detach()
        self.sdr_stack.setCurrentIndex(0)
        self.sdr_dock.setWindowTitle("RX DSP MONITOR")
        w = getattr(self, "sat_win", None)
        if self.spectrum_view == "qo100" and (w is None or w.mon is None):
            self.sdr_dock.hide()                          # (as apply_view_layout: no RX DSP MONITOR in the WB)

    def module_tune(self, mhz):
        """Click on the module spectrum in the main window: the module tunes there."""
        win = getattr(self, "sstv_win", None)
        if win is not None and self.module_panel.owner == "SSTV":
            win.rx.dial.setValue(mhz)

    def sdr_opening(self, kind, owner=""):
        """Before an SDR window opens a receiver: the sweep of the same device stops (PLAY again after it)."""
        if owner in self.MODULE_OWNERS:
            win = getattr(self, "sstv_win", None)
            dial = None
            if owner == "SSTV" and win is not None:
                dial = win.rx.dial.value()
            self.module_takeover(owner, kind, dial)
            return
        if self.sweep is not None and kind in self.SHARED_TUNERS and self.sweep_source == kind:
            self.stop_scan()
            self.pan_resume = True
            self.log_line(T("Spectrum: the {d} is now used by an SDR window, the spectrum shows its band")
                          .format(d=self.rx_band.scan_src or kind))

    def sdr_feed(self):
        """Markers of the SDR windows on the spectrum, and the live band of the SDR holding the spectrum device."""
        marks = []
        for a in sdr_audio.active():
            marks.append({"kind": "rx", "dial": round(a.dial, 6), "mode": a.mode, "band": tuple(a.band),
                          "view_half": a.view_half_hz, "follow_half": a.follow_half_hz,
                          "owner": a.owner or "SDR"})
        tx_mark = self.tx_mark()
        if tx_mark:
            marks.append(tx_mark)
        own = self.own.mark()                             # v0.69.0
        if own:
            marks.append(own)
        self.rx_band.set_sdr_marks(marks)
        holder = self.module_holder() or self.sdr_holder(self.pan_device())
        if holder is not None and holder.wide is not None and self.sweep is None:
            for wide in holder.wides_after(getattr(self, "_live_last", None)):     # v0.66.0: each spectrum once
                self._live_last = wide
                c, span, db = wide                        # (hw centre already in downlink MHz, as the dial)
                self.rx_band.set_live(c, span, db)
        self.feed_sdr_band(holder, marks)
        self.own.tick()                                   # v0.69.0

    # --- v0.63.0 (the user, 30/12): the whole band received by the SDR as a second spectrum ------------------
    def feed_sdr_band(self, holder, marks):
        if not self.sdr_band_mode():
            return
        if holder is None or holder.wide is None:         # (the spectrum may be on another device)
            holder = next((a for a in sdr_audio.active() if a.wide is not None), None)
        sb = self.sdr_band
        sb.set_sdr_marks(marks, self.rx_band.offset)
        for wide in holder.wides_after(getattr(self, "_wide_last", None)) if holder is not None else ():
            self._wide_last = wide
            first = not sb.seen
            c, span, db = wide
            sb.set_band(c, span, db, {"rtl": "RTL", "pluto": "PLUTO", "plutoplus": "PLUTO+", "hackrf": "HACKRF", "sim": "SIM"}
                        .get(holder.kind, str(holder.kind).upper()))
            if first:
                self.band_room_timer.start()
        self.rx_band.set_sdr_band((sb.low, sb.high) if sb.isVisible() and not sb.alone and sb.db is not None else None)
        if sb.isVisible() and not sb.live():
            sb.update()                                   # goes grey when the reception stops

    def sdr_band_mode(self):
        """Only where the main spectrum is a narrow mode's: not in DATV, not in the WB view."""
        return self.op_mode != op_modes.DATV_QO100 and self.spectrum_view != "qo100"    # (v0.74.0: DATV TROPO too)

    def sdr_band_choice(self):
        """The user's choice for this mode: True / False, None = never chosen (automatic)."""
        v = self.store.value("sdr_band_" + self.op_mode, None) if self.store not in (None, False) else None
        return None if v is None else str(v).lower() == "true"

    def set_sdr_band(self, on):
        if self.store not in (None, False):
            self.store.setValue("sdr_band_" + self.op_mode, "true" if on else "false")
        self.place_sdr_band()

    def sdr_band_fits(self):
        """Room for the two spectra one above the other, without making the window taller than it is."""
        rb, sb = self.rx_band, self.sdr_band
        gap = max(0, self.top_area.layout().spacing())
        need = self.minimumSizeHint().height()
        for sp in (rb, sb):
            if sp.isHidden():
                need += (sb.MIN_H if sp is sb else sp.minimumHeight()) + gap
            elif sp is sb:
                need += sb.MIN_H - sb.minimumHeight()     # (shown alone it is as low as the spectrum it replaces)
        return need <= self.height()

    def place_sdr_band(self):
        """Both spectra if there is room, else the chosen one alone. Automatic = shown after the first reception,
        only with room for both and not on a PC with few cores (drawing it costs some CPU)."""
        if not hasattr(self, "sdr_band_action") or not hasattr(self, "top_dock"):
            return
        rb, sb = self.rx_band, self.sdr_band
        choice, fits = self.sdr_band_choice(), self.sdr_band_fits()
        page = self.op_mode not in (op_modes.VOICE, op_modes.CW, op_modes.DATV_TROPO) and not self.spectrum_only()   # SSTV, TELEMETRY,
        on = self.sdr_band_mode() and (choice if choice is not None else
                                       fits and not page and sb.seen and (os.cpu_count() or 1) > 4)  # FT8 inside
        if self.op_mode == op_modes.DATV_TROPO:           # v0.74.0: during the reception it is THE spectrum (alone on a
            on = self.rx_panel.has_band() and (on if fits or choice is not None else
                                               sb.seen and sb.db is not None)   # low screen); then the whole band again
        alone = bool(on and not fits)
        changed = (sb.isHidden() == bool(on)) or alone != sb.alone
        sb.alone = alone
        sb.setMinimumHeight(rb.minimumHeight() if alone else sb.MIN_H)
        for sp, show in sorted(((sb, bool(on)), (rb, not alone)), key=lambda v: v[1]):   # who leaves goes first: both
            sp.setVisible(show)                           # shown for an instant would make the window grow
            self.top_area.layout().activate()
        sb.back.setVisible(alone)
        if alone:
            sb.back.adjustSize()
            sb.back.move(sb.x0() + 6, sb.plot_top() + 6)
        if not on or alone:
            rb.set_sdr_band(None)
        sb.refresh()
        self.sdr_band_action.setEnabled(self.sdr_band_mode() and (self.op_mode != op_modes.DATV_TROPO or
                                                                  self.rx_panel.has_band() or not self.rx_panel.running()))
        self.sdr_band_action.setChecked(bool(on))
        if changed or self.spectrum_only():
            QtCore.QTimer.singleShot(0, self.fill_sdr_dock)

    def release_sdr_band(self):
        """Before a panel enters the main window: the second spectrum leaves its room first (the window would grow
        past the screen and stay so), then place_sdr_band decides again with the new layout."""
        if hasattr(self, "band_room_timer"):
            self.sdr_band.hide()
            self.rx_band.show()
            self.rx_band.set_sdr_band(None)
            self.top_area.layout().activate()
            self.band_room_timer.start()

    def spectrum_only(self):
        """Narrow mode with its page in another window: the main window is header + spectrum + log."""
        return hasattr(self, "mode_dock") and self.op_mode not in op_modes.DATV_MODES and \
            (self.sdr_dock.isHidden() or self.sdr_dock.isFloating()) and \
            (self.mode_dock.isHidden() or self.mode_dock.isFloating())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "band_room_timer"):
            self.band_room_timer.start()

    def tx_mark(self):
        """v0.42.1 (27/12, the user): the TX slot drawn on the spectrum is the one of the operating mode (CW,
        VOICE, SSTV / SSDV) and follows its frequency; before it was always the SSTV TX (TX USB 2400.2000 in CW)."""
        mode, off = self.op_mode, self.rx_band.offset
        if mode == op_modes.CW:
            cw = getattr(self, "cw_win", None)
            if cw is None:
                return None
            on = cw.keyer is not None or cw.sender is not None or cw.tune_button.isChecked()
            return {"kind": "tx", "dl": round(cw.freq.value() + off, 6), "side": "CW", "on_air": bool(on),
                    "owner": "CW"}
        if mode == op_modes.VOICE:
            v = getattr(self, "voice", None)
            if v is None:
                return None
            return {"kind": "tx", "dl": round(v.tx_freq.value() + off, 6), "side": v.tx_mode(),
                    "on_air": bool(v.on_air()), "owner": "VOICE"}
        if mode in op_modes.PICTURE_MODES:
            tx = getattr(getattr(self, "sstv_win", None), "tx", None)
            if tx is None or tx.output.currentData() not in band_views.SDR_TX:
                return None
            on = tx.sender is not None and tx.sender.running
            return {"kind": "tx", "dl": round(tx.up.value() + off, 6), "side": tx.side.currentText(),
                    "on_air": bool(on), "owner": "SSTV"}
        return None

    def toggle_scan(self, on):
        if not on:
            self.pan_resume = False                       # the user stopped the spectrum: it stays stopped
            self.pan_user_stop = True                     # (v0.56.1: until the next RX START or band change)
            self.stop_scan()
            return
        self.pan_user_stop = False
        source = self.pan_device()
        if self.module_busy():                            # v0.29.0: the module has the receiver
            self.rx_band.scan.blockSignals(True)
            self.rx_band.scan.setChecked(False)
            self.rx_band.scan.blockSignals(False)
            self.pan_resume = True
            self.log_line(T("Spectrum: an SSTV / HSmodem module is receiving, PLAY after it"))
            return
        if self.sdr_holder(source) is not None:
            self.rx_band.scan.blockSignals(True)
            self.rx_band.scan.setChecked(False)
            self.rx_band.scan.blockSignals(False)
            self.pan_resume = True                        # PLAY again when the SDR window closes
            self.rx_band.message = ""
            self.log_line(T("Spectrum: the {d} is used by an SDR window, the spectrum shows its band")
                          .format(d=source))
            return
        if self.rx_panel.running() and source == self.rx_panel.source.currentData() and source != "sdrplay":
            self.rx_panel.run_button.setChecked(False)   # one receiver cannot sweep and receive at the same time
        try:
            rng = dict(low=self.rx_band.low, high=self.rx_band.high)
            if self.rx_band.direct() and source not in ("sim", "batc") and not \
                    band_views.rx_reaches(source, self.rx_band.low, self.rx_band.high, self.pan_lo() or band_views.LNB_LO):
                raise ValueError(self.out_of_reach((self.rx_band.low + self.rx_band.high) / 2))
            if source == "sim":
                self.sweep = SimSweep(0, **rng)
            elif source == "batc":
                self.sweep = batc_wb.BatcSweep(**rng)
            elif source == "rtl":
                gain = self.store.value("rtl_gain", "30") if self.store else "30"
                self.sweep = PanoramaSweep(self.pan_lo(),
                                           None if str(gain) == "auto" else float(gain),
                                           int(float(self.store.value("rtl_ppm", 0))) if self.store else 0, **rng)
            elif source == "pluto":
                gain = self.store.value("pluto_rx_gain", "auto") if self.store else "auto"
                park = self.pluto_tx_downlink() if self.tx_shares_pan() and not self.rx_band.narrow() else None
                if park is not None and park[1] is None:
                    raise ValueError(T("Pluto transmitting above 1500 kS: its RX would change the TX clock, "
                                       "spectrum stopped until the end of the TX"))
                self.sweep = PlutoSweep(self.pan_lo(),
                                        None if str(gain) == "auto" else float(gain), self.pluto_uri(), **rng,
                                        wide=self.pluto_wide_ok() and park is None)
                if park is not None:
                    self.sweep.park(park[0])              # own downlink only, the rest at the noise floor
            elif source == "plutoplus":                   # v0.64.0: another board, free from the Pluto TX clock
                self.sweep = rx_band.PlusSweep(self.pan_lo(), self.store, **rng)
            elif source == "hackrf":
                st = self.store
                self.sweep = HackrfWide(self.pan_lo(),
                                        int(float(st.value("hackrf_lna", 24))) if st else 24,
                                        int(float(st.value("hackrf_vga", 20))) if st else 20,
                                        bool(st) and str(st.value("hackrf_rx_amp", "false")).lower() == "true", **rng)
            elif source == "sdrplay" and self.rx_band.direct():
                raise ValueError(T("SDRplay: the wide spectrum is for the QO-100 only; in this band the spectrum "
                                   "comes from the RX DSP MONITOR (RX START) or use the RTL, the Pluto or the HackRF"))
            elif source == "sdrplay":
                gain = self.store.value("sdrplay_gain", "auto") if self.store else "auto"
                self.sweep = SdrplayWide(self.pan_lo(),
                                         None if str(gain) == "auto" else float(gain),
                                         int(self.store.value("sdrplay_lna", 4)) if self.store else 4,
                                         str(self.store.value("sdrplay_ant", "A")) if self.store else "A", **rng)
            else:
                raise ValueError(T("SCAN needs the RTL-SDR, the Pluto, the SDRplay (or the simulation) as RX source"))
            c = self.pan_converter()
            if c is not None and source not in ("sim", "batc") and getattr(self.sweep, "park_dl", None) is None:
                self.sweep.only(c[1], c[2])               # v0.76.0
        except (ValueError, TypeError) as e:
            self.rx_band.message = str(e)
            self.rx_band.scan.blockSignals(True)
            self.rx_band.scan.setChecked(False)
            self.rx_band.scan.blockSignals(False)
            self.rx_band.update()
            return
        self.sweep_cycles = -1
        self.sweep_source = source
        self.sweep.start()
        self.rx_band.message = T("Scanning…")
        self.rx_band.update()
        self.sweep_timer.start()

    def pan_key(self):
        return str(self.store.value("pan_source", "auto")) if self.store else "rx"

    def pan_converter(self):
        """v0.76.0: (converter, low, high) in front of the receiver in the view shown, None = none."""
        import converters
        return converters.overlap("rx", self.rx_band.low, self.rx_band.high) if hasattr(self, "rx_band") else None

    def pan_lo(self):
        """LO of the spectrum: the LNB LO in the QO-100 views, 0 (direct) in the other bands."""
        c = self.pan_converter()
        if c is not None:
            return c[0]["rx"]["lo"]
        if hasattr(self, "rx_band") and self.rx_band.direct() and self.rx_band.view != "3cm":
            return 0.0                                    # (v0.56.0: 3 cm is received through the LNB too)
        return float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0

    def band_lo(self, mhz):
        """v0.56.0: LO between the antenna and the receiver for a frequency: the LNB on 3 cm, 0 (direct) below."""
        import converters
        import harmonic
        lnb = float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
        return converters.rx_lo(mhz, lnb if harmonic.in_3cm(mhz) else 0.0)       # (v0.76.0: transverter first)

    def access_now(self):
        """(LNB LO, TX switched on) for band_views.band_access."""
        import pluto_plus
        lo = float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
        return lo, self.board != "plutoplus" or pluto_plus.tx_enabled(self.store)

    def direct_device(self, low, high, sweep=False):
        """v0.28.0: the receiver for a band received directly = the RX tile, None when it does not tune there. v0.74.0:
        only that one, as the green RX lamp of the band says (before, the SDR of the TX could take its place without
        a word). sweep: the SDRplay wide spectrum is QO-100 only."""
        lo = self.band_lo(low)                            # v0.56.0: 3 cm through the LNB = IF range
        rx = self.rx_panel.source.currentData() if hasattr(self, "rx_panel") else None
        ok = rx in sdr_audio.RECEIVERS and not (sweep and rx == "sdrplay") and \
            band_views.rx_reaches(rx, low, high, lo or band_views.LNB_LO)
        return rx if ok else None

    def out_of_reach(self, mhz):
        """v0.74.0: 'the RTL does not receive this frequency: choose PLUTO, PLUTO+ or HACKRF'."""
        rx = self.rx_panel.source.currentData()
        lo = self.band_lo(mhz) or band_views.LNB_LO
        good = [self.SDR_NAMES.get(k, k) for k in band_views.receivers_for(mhz, mhz, lo) if k != rx]
        return T("{r} does not receive {f:.3f} MHz: choose another RX tile ({l})").format(
            r=self.SDR_NAMES.get(rx, str(rx)), f=mhz, l=", ".join(good) or "—")

    def pan_device(self):
        """Receiver of the panorama: the RX one, or another (e.g. the RTL on a splitter while the Pluto receives).
        auto (v0.15.0): the SDRplay gives the whole transponder itself; a narrow receiver (RTL, Pluto) leaves the
        WB spectrum to the BATC online monitor when internet is there, so the RX never stops the spectrum."""
        key, rx = self.pan_key(), self.rx_panel.source.currentData()
        wb = not (hasattr(self, "rx_band") and self.rx_band.narrow())
        if hasattr(self, "rx_band") and self.rx_band.direct():
            lo = self.band_lo(self.rx_band.low)           # v0.74.0: a second receiver chosen for the spectrum
            if key not in ("auto", "rx", "batc", "sdrplay", rx) and key in sdr_audio.RECEIVERS and \
                    band_views.covers(band_views.RX_RANGES.get(key, ()), self.rx_band.low - lo, self.rx_band.high - lo):
                return key                                # sweeps the whole band while the other one receives
            return self.direct_device(self.rx_band.low, self.rx_band.high, sweep=True) or rx
        if key == "auto":
            if rx in ("rtl", "pluto", "plutoplus", "hackrf") and wb and self.batc_ok and time.time() >= self.batc_down_until:
                return "batc"
            return rx
        if key == "batc" and not wb:
            return rx                                     # BATC monitor: WB only
        return rx if key == "rx" else key

    def probe_batc(self):
        """Internet towards the BATC server, in a thread (never in tests: PD4PDX_NO_BATC=1 or no settings)."""
        if not self.store or batc_wb.disabled():
            self.batc_ok = False
            return
        self.batc_probe_t = time.time()

        def run():
            self.batc_ok = batc_wb.reachable()
        threading.Thread(target=run, daemon=True).start()

    HACKRF_HALF_DUPLEX = "HackRF One: half duplex, it is transmitting (PTT STOP first)"

    def hackrf_busy(self, key):
        """The HackRF cannot receive while it transmits DATV (one RF path, half duplex)."""
        if key == "hackrf" and getattr(self, "board", "") == "hackrf" and \
                self.controller.state in ("starting", "running"):
            return T(self.HACKRF_HALF_DUPLEX)
        return ""

    def stop_scan_if_same(self):
        """Before an RX START: the sweep stops only if it uses the same receiver (the panorama then turns grey as
        it ages); with another panorama receiver both go on."""
        if self.sweep is not None and self.pan_device() == self.rx_panel.source.currentData() != "sdrplay":
            self.stop_scan()                              # (the SDRplay gives spectrum and RX from one stream)
            self.pan_resume = True                        # PLAY again when this RX ends
        self.pan_user_stop = False                        # v0.56.1: the BATC spectrum comes back during the RX
        self.rx_watch_t0, self.rx_absent_since = time.time(), None

    def batc_wanted_now(self):
        """v0.56.1 (the user, 29/12): in the QO-100 WB with the automatic spectrum receiver, the BATC spectrum is
        ALWAYS on when internet is there, also while the RX uses the Pluto / RTL / HackRF (before, a short BATC
        fault or a click while the local scan was running left the spectrum stopped and grey for the whole RX)."""
        return (self.pan_key() == "auto" and self.pan_device() == "batc"
                and not getattr(self, "pan_user_stop", False) and not self.pan_tx_parked
                and not self.module_busy())

    # Hand-over times (decided 10/12). After RX START the watch waits RX_GRACE_S (a 125 kS signal locks in ~6 s);
    # the signal is there while LOCK or S/N >= RX_PRESENT_DB; only when it is missing RX_END_S in a row the RX
    # stops and PLAY comes back (a short lock loss with the signal still on the air never ends the RX).
    RX_GRACE_S, RX_END_S, RX_PRESENT_DB, RESUME_S = 10.0, 6.0, 3.0, 0.5

    def watch_pan(self):
        now, rx = time.time(), self.rx_panel
        if self.store and now - self.batc_probe_t > 120:
            self.probe_batc()
        if getattr(self, "module_owner", None) and not self.module_busy():
            self.log_line(T("{m} ended: the main window can receive again").format(m=self.module_owner))
            self.module_owner = None                      # v0.29.0: the module ended, its panel goes away
            self.hide_module_panel()
        if self.sweep is not None and self.pan_key() == "auto" and not self.pan_tx_parked:
            want = self.pan_device()
            if want != self.sweep_source and not (rx.running() and rx.source.currentData() == want != "sdrplay"):
                self.stop_scan()                          # e.g. internet came back: BATC instead of the RTL sweep
                self.rx_band.scan.setChecked(True)
        elif self.sweep is None and self.batc_wanted_now() and (rx.running() or self.pan_resume):
            self.pan_resume = False                       # v0.56.1: BATC again at once, whatever stopped it
            self.rx_band.scan.setChecked(True)
        self.check_lnb(now)
        if rx.running():
            self.rx_idle_since = None
            same = self.pan_device() == rx.source.currentData()
            # v0.53.1: the spectrum is on another device (BATC online, a second receiver, the SDRplay stream): PLAY
            # comes back at once, the RX goes on (QO100 WB key after RX DSP MONITOR on the Pluto: grey spectrum)
            if self.pan_resume and self.sweep is None and (not same or self.pan_device() == "sdrplay") and \
                    not self.module_busy() and self.sdr_holder(self.pan_device()) is None:
                self.pan_resume = False
                self.rx_band.scan.setChecked(True)
                return
            if not (self.pan_resume and same) or now - self.rx_watch_t0 < self.RX_GRACE_S:
                self.rx_absent_since = None
                return
            present = rx.last_lock or (now - rx.last_snr_t < 2.0 and rx.last_snr >= self.RX_PRESENT_DB)
            if present:
                self.rx_absent_since = None
            elif self.rx_absent_since is None:
                self.rx_absent_since = now
            elif now - self.rx_absent_since >= self.RX_END_S:
                self.log_line(T("RX signal ended: back to the whole spectrum (PLAY)"))
                self.rx_absent_since = None
                rx.run_button.setChecked(False)
            return
        if self.rx_idle_since is None:
            self.rx_idle_since = now
        if self.module_busy():
            self.rx_idle_since = now                      # v0.29.0: PLAY only 0.5 s after the module ends
            return
        if self.sdr_holder(self.pan_device()) is not None:
            return                                        # an SDR window holds the device: PLAY after it
        if self.pan_resume and self.sweep is None and now - self.rx_idle_since >= self.RESUME_S:
            self.pan_resume = False
            self.rx_band.scan.setChecked(True)

    LNB_WAIT_S = 6.0                                     # v0.56.0: BATC sees a signal, our RX nothing, for 6 s

    def check_lnb(self, now):
        """v0.56.0 (the user, 29/12: bias-tee 18 V off, nothing received but the BATC spectrum still full of
        signals): in DATV QO-100 with the BATC spectrum, the BATC trace shows a signal where the RX is tuned and our
        receiver sees neither it nor any noise hump for LNB_WAIT_S: warning on the spectrum, the RX monitor and the
        log (once per RX START). It goes away as soon as our receiver sees something."""
        rx, band = self.rx_panel, self.rx_band
        alert = ""
        ok = (rx.running() and self.op_mode == op_modes.DATV_QO100 and self.sweep is not None
              and self.sweep_source == "batc" and band.sweep_fresh()
              and now - self.rx_watch_t0 > 4 and now - rx.last_snr_t < 2.0)
        seen = False
        if ok and not rx.last_lock and rx.last_snr < 1.0:
            try:
                hit = rx_band.detect_signal(band.freqs, band.sweep_db, rx.freq.value(), 0.03)
            except Exception:
                hit = None
            seen = hit is not None and abs(hit[0] - rx.freq.value()) < max(0.05, hit[1] / 2e6)
        if seen:
            if getattr(self, "lnb_since", None) is None:
                self.lnb_since = now
            elif now - self.lnb_since >= self.LNB_WAIT_S:
                alert = T("BATC sees a signal here, your receiver nothing (no noise either): LNB off? "
                          "(bias-tee 18 V, cable, receiver input)")
        else:
            self.lnb_since = None
        if alert != getattr(band, "lnb_alert", ""):
            band.lnb_alert = alert
            band.update()
            if alert and not getattr(self, "lnb_logged", False):
                self.log_line("⚠ " + alert)
                self.lnb_logged = True
        if not rx.running():
            self.lnb_logged = False
        rx.lnb_alert = alert

    def rx_live_spectrum(self, center, span, db):
        """Live RX spectrum laid over the band spectrum, only when the band spectrum cannot be live itself (one
        tuner). With the SDRplay the whole transponder is already live from the same stream: a pasted RX window
        only added steps and lines at its edges (10/12)."""
        if self.sweep is not None and self.pan_device() == "sdrplay" == self.rx_panel.source.currentData():
            return
        if self.sweep is not None and self.sweep_source == "batc":
            return                                        # the BATC trace is live over the whole transponder
        self.rx_band.set_live(center, span, db)
        # v0.74.0 (the user, 31/12: "8 MHz disappear in a view of 150"): the band received, enlarged under it
        if self.sdr_band_mode() and self.op_mode in op_modes.DATV_MODES and hasattr(self.rx_panel.engine and
                                                                                 self.rx_panel.engine.src, "wides_after"):
            sb, key = self.sdr_band, self.rx_panel.source.currentData()
            first = not sb.live()
            sb.set_band(center, span, db, self.SDR_NAMES.get(key, str(key).upper()))
            if first:
                self.band_room_timer.start()
            self.rx_band.set_sdr_band((sb.low, sb.high) if sb.isVisible() and not sb.alone else None)

    SDR_NAMES = {"rtl": "RTL", "sdrplay": "SDRplay", "pluto": "PLUTO", "plutoplus": "PLUTO+", "hackrf": "HACKRF", "sim": "SIM"}

    def sdr_band_click(self, mhz):
        """v0.74.0: a click in the enlarged band: in DVB-S2 the DATV RX goes on the signal, else the narrow receiver."""
        if self.op_mode not in op_modes.DATV_MODES:
            return self.listen_nb(mhz)
        sb = self.sdr_band
        import numpy as np
        half = sb.span / 2
        hit = rx_band.detect_signal(np.linspace(sb.centre - half, sb.centre + half, len(sb.db)), sb.db, mhz, 0.1) \
            if sb.db is not None else None
        self.rx_tune(round(hit[0], 3) if hit else round(mhz, 3),
                     int(hit[1]) if hit else int(self.rx_panel.sr.currentData()))

    def tx_shares_pan(self):
        """The Pluto transmits and is also the spectrum receiver."""
        return getattr(self, "board", "") == "pluto" and self.pan_device() == "pluto" and \
            self.controller.state in ("starting", "running", "stopping")

    def pluto_tx_downlink(self):
        """(own downlink MHz, SR) of the Pluto TX; SR None when its DAC clock is not the 2.4 MS/s of the RX."""
        import pluto
        try:
            freq, sr = float(self.widgets["freq"].value()), int(self.value("baud"))
        except (TypeError, ValueError, KeyError):
            return None
        return freq + DL_OFFSET, (sr if pluto.tx_rate(sr) == int(pluto.SHARED_RATE) else None)

    def pan_follow_tx(self):
        """Pluto TX with the Pluto as spectrum receiver: the spectrum shows only our own downlink (rest at the
        noise floor) during the TX, the whole transponder again after it. An RX running on the Pluto keeps it."""
        on = self.tx_shares_pan()
        if on == self.pan_tx_parked:
            return
        self.pan_tx_parked = on
        rx_has_it = self.rx_panel.running() and self.rx_panel.source.currentData() == "pluto"
        was = self.sweep is not None
        if was:
            self.stop_scan()
        if on:
            self.pan_resume = self.pan_resume or was
            if not rx_has_it:
                self.rx_band.scan.setChecked(True)        # parked on the own downlink (toggle_scan)
        elif self.pan_resume and not rx_has_it:
            self.pan_resume = False
            self.rx_band.scan.setChecked(True)

    def autostart_panorama(self):
        # never without settings (tests: settings_store=False must not open a real receiver)
        if not self.store or str(self.store.value("pan_autostart", "true")).lower() != "true":
            return
        if self.sweep is None and not self.rx_panel.running():
            self.rx_band.scan.setChecked(True)

    def stop_scan(self):
        sweep, self.sweep = self.sweep, None
        self.sweep_timer.stop()
        if sweep is not None:
            sweep.stop()
        if hasattr(self, "rx_band") and self.rx_band.scan.isChecked():
            self.rx_band.scan.blockSignals(True)
            self.rx_band.scan.setChecked(False)
            self.rx_band.scan.blockSignals(False)

    def sync_band_source(self, *_):
        key = self.rx_panel.source.currentData()
        self.rx_band.set_live_source({"rtl": "RTL", "pluto": "Pluto", "plutoplus": "PLUTO+", "sim": "SIM", "sdrplay": "SDRplay", "hackrf": "HackRF"}.get(key, str(key)))

    def poll_sweep(self):
        sw = self.sweep
        if sw is None:
            return
        if sw.error or not sw.is_alive():
            msg = sw.error or T("Scan stopped")
            self.stop_scan()
            if self.sweep_source == "batc" and self.pan_key() == "auto":
                self.batc_down_until = time.time() + 60   # no internet / BATC down: the local receiver for 60 s
                self.log_line(T("BATC online spectrum not available ({e}): local receiver").format(e=msg))
                rx = self.rx_panel
                if rx.running() and rx.source.currentData() == self.pan_device():
                    self.pan_resume = True                # never stop the RX for the spectrum: after it
                else:
                    self.rx_band.scan.setChecked(True)
                return
            self.rx_band.message = msg
            self.rx_band.update()
            return
        if sw.cycles != self.sweep_cycles and sw.cycles > 0:
            self.sweep_cycles = sw.cycles
            self.rx_band.set_sweep(sw.snapshot(), sw.NAME)
            if sw.note:
                self.rx_band.message = T(sw.note)

    def update_choices(self):
        if self._loading:
            return
        self._loading = True
        standard = self.value("standard")
        s2 = standard == "DVB-S2"
        if not s2:
            self.set_value("mod", "qpsk")
        mod, frame = self.value("mod"), self.value("frame")
        self.widgets["level_db"].set_modulation(mod)
        self.widgets["mod"].setEnabled(s2)
        for key in ("frame", "pilots"):
            self.widgets[key].setEnabled(s2)
        self.widgets["apsk_pl"].setEnabled(mod == "32apsk")
        fec = self.value("fec")
        self.widgets["fec"].clear()
        for rate in fec_choices(standard, mod, frame):
            self.widgets["fec"].addItem(rate, rate)
        self.set_value("fec", fec)
        rate_text = self.widgets["baud"].currentText()
        rates = tuple(r for r in BOARD_RATES.get(getattr(self, "board", "esp32c3"), BOARD_RATES["esp32c3"])
                      if mod != "32apsk" or r <= 250)
        self.widgets["baud"].clear()
        for rate in rates:
            self.widgets["baud"].addItem(f"{rate}", rate * 1000)
        self.widgets["baud"].setEditText(rate_text)
        self._loading = False
        self.settings_changed()

    def show_error(self, text):
        self.error.setText(text)
        self.error.setVisible(bool(text))

    def settings_changed(self):
        if self._loading or not hasattr(self, "estimate"):
            return
        try:
            settings = self.settings()
            source = settings.source
            self.source_pages.setCurrentIndex(SOURCE_PAGES.index(source))
            self.source_pages.updateGeometry()
            self.encoding_controls.setVisible(source in ENCODED_SOURCES)
            self.service_controls.setEnabled(source in ENCODED_SOURCES + ("ts_url",))
            self.service_controls.setToolTip("TS files keep their service metadata." if source == "ts" else "")
            self.widgets["audio_device"].setEnabled(IS_WINDOWS or settings.audio_source != "none")
            if hasattr(self, "preview"):                # TX spectrum with PTT off = preview of these settings
                self.preview.spectrum.set_preview(settings.freq, settings.baud,
                                                  settings.mod if settings.standard == "DVB-S2" else "qpsk",
                                                  settings.fec)
            if hasattr(self, "audio_meter"):
                live = self.isVisible() and source == "camera"
                self.audio_meter.set_input(settings.audio_source if live else None, settings.audio_device if live else None)
            self.bandplan.set_selection(settings.freq, settings.baud)
            mode, a = settings.resolve()
            dac_hz = 40e6 if getattr(self, "board", "") == "esp32c5" else mode.sample_hz      # C5: replay at 40 MS/s
            self.estimate.setText(f"{T('Setup')}: {settings.mod.upper()} · {mode.baud / 1000:g} kS/s · DAC {dac_hz / 1e6:g} MS/s · TS {mode.capacity / 1000:.1f} kb/s")
            if source in ENCODED_SOURCES:
                v = encoding_settings(mode.capacity, settings.width, settings.video_k, settings.fps)
                self.video_hint.setText(f"{T('Output')}: {v.width} px · {v.fps:g} fps · {v.video_bps / 1000:.0f} kb/s {T('video')} · {v.audio_k} kb/s {T('audio')}")
            elif source in ("ts", "ts_url"):
                self.video_hint.setText(f"{T('TS limit')}: {mode.capacity / 1000:.1f} kb/s · {T('no re-encoding')}")
            else:
                self.video_hint.setText("")
            self.show_error("")
        except (ValueError, TypeError, KeyError, SystemExit) as e:
            self.estimate.setText(T("Check TX settings"))
            self.show_error(str(e))

    def choose_file(self, key, filters):
        path, _ = W.QFileDialog.getOpenFileName(self, "Select file", self.value(key) or str(REPO), filters, options=W.QFileDialog.DontUseNativeDialog)
        if path:
            self.widgets[key].setText(path)

    # --- IP CAM -----------------------------------------------------------------------------------------------
    def build_ipcam_page(self, f):
        cams = W.QWidget()
        row = W.QHBoxLayout(cams)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.combo("ipcam", []), 1)
        manage = W.QPushButton("Cameras…")
        manage.setToolTip("Add / change cameras: name, address, port, path, user, password (local file only)")
        manage.clicked.connect(self.manage_ipcams)
        row.addWidget(manage)
        self.pair(f, 0, "Camera", cams)
        self.pair(f, 1, "Stream", self.check("ipcam_sub", "Secondary stream (lighter)"))
        self.widgets["ipcam_sub"].setToolTip("The camera's second, smaller stream: less CPU to decode")
        self.pair(f, 2, "Audio", self.combo("ipcam_audio", [("From the camera", "camera"), ("Silence", "none")]))
        test = W.QWidget()
        trow = W.QHBoxLayout(test)
        trow.setContentsMargins(0, 0, 0, 0)
        self.ipcam_test_button = W.QPushButton("TEST")
        self.ipcam_test_button.setToolTip("Connects to the camera (no TX): picture, codec, resolution, audio, errors")
        self.ipcam_test_button.clicked.connect(self.test_ipcam)
        trow.addWidget(self.ipcam_test_button)
        self.ipcam_result = W.QLabel()
        self.ipcam_result.setWordWrap(True)
        trow.addWidget(self.ipcam_result, 1)
        self.pair(f, 3, "Check", test)
        self.ipcam_picture = W.QLabel()
        self.ipcam_picture.setFixedSize(192, 108)
        self.ipcam_picture.setAlignment(QtCore.Qt.AlignCenter)
        self.ipcam_picture.setStyleSheet("background:#000; color:#777;")
        self.ipcam_picture.hide()
        f.addWidget(self.ipcam_picture, 4, 1, 1, 3)
        import ipcam_window
        self.ipcam_tester = ipcam_window.Tester(self)
        self.ipcam_tester.done.connect(self.ipcam_tested)
        self.ipcam_last = None
        self.refresh_ipcams(devices=False)

    def refresh_ipcams(self, select=None, devices=True):
        import ipcam
        if "ipcam" not in self.widgets:
            return
        was = self._loading
        self._loading = True
        w = self.widgets["ipcam"]
        current = select if select is not None else (w.currentData() or "")
        try:
            names = [c.name for c in ipcam.load_cameras()]
        except ValueError as e:
            names = []
            self.log_line(str(e))
        w.clear()
        for n in names:
            w.addItem(n, n)
        if not names:
            w.addItem(T("(no camera: press Cameras…)"), "")
        if current in names:
            w.setCurrentIndex(names.index(current))
        a = self.widgets["ipcam_audio"]
        chosen = a.currentData() or "camera"
        a.clear()
        a.addItem(T("From the camera"), "camera")
        a.addItem(T("Silence"), "none")
        if not devices:
            pass
        elif IS_WINDOWS:
            for name in list_audio_devices("dshow"):
                a.addItem(name, "dshow:" + name)
        else:
            for kind in ("pulse", "alsa"):
                for name in list_audio_devices(kind):
                    a.addItem(f"{kind}: {name}", f"{kind}:{name}")
        i = a.findData(chosen)
        if i < 0 and chosen not in ("camera", "none"):
            a.addItem(f"{chosen} ({T('not found')})", chosen)
            i = a.count() - 1
        a.setCurrentIndex(max(0, i))
        self._loading = was
        if not was:
            self.settings_changed()

    def manage_ipcams(self):
        import ipcam_window
        d = ipcam_window.IpCamDialog(self, self.widgets["ipcam"].currentData() or "")
        d.exec_()
        self.refresh_ipcams()

    def test_ipcam(self):
        import ipcam
        name = self.widgets["ipcam"].currentData()
        try:
            cam = ipcam.get_camera(name or "")
        except ValueError as e:
            self.ipcam_result.setText(str(e))
            return
        sub = self.widgets["ipcam_sub"].isChecked()
        if self.ipcam_tester.start(cam, sub):
            self.ipcam_test_button.setEnabled(False)
            self.ipcam_result.setStyleSheet("")
            self.ipcam_result.setText(T("Testing the camera…"))

    def ipcam_tested(self, result):
        import ipcam
        import ipcam_window
        self.ipcam_test_button.setEnabled(True)
        self.ipcam_last = result
        self.ipcam_picture.show()
        ipcam_window.show_result(result, self.ipcam_result, self.ipcam_picture)
        self.log_line("IP CAM " + (self.widgets["ipcam"].currentData() or "") + ": " + redact_all(ipcam_window.describe_local(result)))

    def refresh_devices(self):
        self._loading = True
        self.refresh_boards(force=True)
        if "camera" in self.widgets:
            camera = self.value("camera")
            w = self.widgets["camera"]
            w.clear()
            devices = camera_devices()
            for value, label in devices:
                w.addItem(label, value)
            fallback = devices[0][0] if devices else ("" if IS_WINDOWS else "/dev/video0")
            if IS_WINDOWS and camera.startswith("/"):
                camera = ""  # a Linux path from an old profile
            self.set_value("camera", camera or fallback)
        self._loading = False
        self.refresh_audio_devices()
        self.refresh_ipcams()

    def refresh_audio_devices(self):
        if "audio_device" not in self.widgets or self._loading:
            return
        if IS_WINDOWS:
            self._loading = True
            w = self.widgets["audio_device"]
            current = self.value("audio_device") if self.value("audio_source") == "dshow" else ""
            names = list_audio_devices("dshow")
            w.clear()
            w.addItem(T("Silence (no audio)"), "")
            for name in names:
                w.addItem(name, name)
            if current and current not in names:
                w.addItem(f"{current} ({T('not found')})", current)
            w.setCurrentIndex(max(0, w.findData(current)))
            self.set_value("audio_source", "dshow" if current else "none")
            self._loading = False
            self.settings_changed()
            return
        self._loading = True
        w = self.widgets["audio_device"]
        current = w.currentText().strip()
        source = self.value("audio_source")
        names = list_audio_devices(source) if source != "none" else ["default"]
        w.clear()
        for name in names:
            w.addItem(name, name)
        if current and (current in names or source != "dshow"):
            self.set_value("audio_device", current)
        elif names:
            w.setCurrentIndex(0)
        self._loading = False
        self.settings_changed()

    # --- look ---------------------------------------------------------------------------------------------
    def update_theme_button(self):
        self.theme_button.setText("⚙ ☰")
        self.theme_button.setToolTip(T("Menu: Settings · View · Tools · screenshot (F12)"))
        self.theme_button.setStyleSheet("font-size: 18px; padding: 2px 10px;")

    def set_theme(self, name):
        self.theme_name = name if name in theme.THEMES else "pd4pdx"
        apply_theme(W.QApplication.instance(), self.theme_name)
        for w in W.QApplication.topLevelWidgets():
            if w.isVisible():
                theme.dark_title_bar(w, True)            # v0.36.1: always dark, whatever the theme
        self.color_tiles()
        BandplanWidget.dark = theme.is_dark(self.theme_name)
        self.bandplan.update()
        self.update_theme_button()
        self.update_state(self.controller.state)
        if self.store:
            self.store.setValue("theme", self.theme_name)

    def ensure_cw(self):
        """CW TX (LMX2595 / Pluto / HackRF) and CW RX windows: created once, shown in the CW page (v0.30.0)."""
        import cw_window
        import cw_rx_window
        if getattr(self, "cw_win", None) is None:
            self.cw_win = cw_window.CwWindow(self.store, qrz=self.qrz)
            i18n.translate_tree(self.cw_win)                 # v0.26.0: 12 languages
            self.cw_win.resize(900, 420)
        if getattr(self, "cw_rx_win", None) is None:
            self.cw_rx_win = cw_rx_window.CwRxWindow(self.store, sdr_provider=self.monitor_sdr)
            i18n.translate_tree(self.cw_rx_win)
            self.cw_rx_win.resize(900, 420)
        return self.cw_win

    def monitor_sdr(self):
        """v0.33.0: the SdrAudio of the RX DSP MONITOR (None when it is off): the CW decoder reads its audio."""
        w = getattr(self, "sat_win", None)
        return None if w is None else w.mon

    def cw_carrier(self):
        """v0.33.0: the CW carrier the RX DSP MONITOR listens to (nominal MHz, without the Doppler), None if not
        listening in CW."""
        w = getattr(self, "sat_win", None)
        if w is None or w.mon_row is None or w.mmode.currentData() != "CW":
            return None
        dl, _dop, _known = w.predicted()                   # nominal (the monitor adds the Doppler by itself)
        return dl + (w.manual + w.follower.offset) / 1e6

    def cw_sync(self):
        """v0.33.0 (CW mode, every display refresh): the TX tile Pluto / HackRF is the CW transmitter (when the tile
        changes), and with TX⇄RX SYNC on the CW TX follows the listened carrier (QO-100 NB: its uplink)."""
        cw = getattr(self, "cw_win", None)
        if cw is None:
            return
        mon_on = self.monitor_sdr() is not None           # the RX DSP MONITOR just started: the decoder starts too
        if mon_on and not getattr(self, "_cw_mon_was", False):
            dec = getattr(self, "cw_rx_win", None)
            if dec is not None and not dec.start_button.isChecked():
                dec.source.setCurrentIndex(max(0, dec.source.findData("sdr")))
                dec.start_button.setChecked(True)
        self._cw_mon_was = mon_on
        if self.tx_on_air():
            return
        if self.board != getattr(self, "_cw_board_seen", None):
            self._cw_board_seen = self.board
            if self.board in band_views.SDR_TX and cw.tx_kind.currentData() != self.board:
                cw.tx_kind.setCurrentIndex(cw.tx_kind.findData(self.board))
                self.log_line(T("CW TX: {t} (the TX tile)").format(t=cw.tx_kind.currentText()))
        link = getattr(self.rx_band, "link", None)
        f = self.cw_carrier()
        if f is None or link is None or not link.isChecked():
            return
        tx = round(f - 8089.5, 6) if f > 10000 else round(f, 6)
        if abs(cw.freq.value() - tx) > 1e-6 and cw.freq.minimum() <= tx <= cw.freq.maximum():
            cw.freq.setValue(tx)

    def voice_sync(self):
        """v0.35.0 (FONIA mode): the TX tile Pluto / HackRF is the voice transmitter (when the tile changes), and with
        TX⇄RX SYNC on the voice TX follows the RX DSP MONITOR (direct bands: the same frequency; QO-100 NB: uplink)."""
        v = getattr(self, "voice", None)
        if v is None or v.on_air():
            return
        if self.board != getattr(self, "_voice_board_seen", None):
            self._voice_board_seen = self.board
            if self.board in band_views.SDR_TX and v.set_tx_kind(self.board):
                self.log_line(T("Voice TX: {t} (the TX tile)").format(t=v.tx_kind.currentText()))
        link = getattr(self.rx_band, "link", None)
        mon = self.monitor_sdr()
        hf = self.spectrum_view in band_views.HF_ORDER     # v0.61.0 (the user): on HF the voice TX follows the RX
        if mon is None or ((link is None or not link.isChecked()) and not hf):
            return
        tx = round(mon.dial - 8089.5, 6) if mon.dial > 10000 else round(mon.dial, 6)
        if abs(v.tx_freq.value() - tx) > 1e-6 and v.tx_freq.minimum() <= tx <= v.tx_freq.maximum():
            v.tx_freq.setValue(tx)

    def open_cw(self):
        """v0.30.0: the CW mode (its page holds CW TX and CW RX)."""
        self.ensure_cw()
        self.set_mode(op_modes.CW)
        if self.cw_win.isWindow():
            self.cw_win.show()
            self.cw_win.raise_()

    def open_cw_hackrf(self):
        """HackRF tile: CW TX window with the HackRF as transmitter (nothing is transmitted until TX CW / TUNE)."""
        self.open_cw()
        i = self.cw_win.tx_kind.findData("hackrf")
        if i >= 0 and self.cw_win.tx_kind.isEnabled():
            self.cw_win.tx_kind.setCurrentIndex(i)

    def open_cw_rx(self):
        self.open_cw()

    def open_sstv(self):
        """v0.30.0: the SSTV mode (its page holds the SSTV window)."""
        self.ensure_sstv()
        if self.op_mode not in op_modes.PICTURE_MODES:
            self.set_mode(op_modes.SSTV)
        if self.sstv_win.isWindow():
            self.sstv_win.show()
            self.sstv_win.raise_()

    def ensure_sstv(self):
        import sstv_window
        if getattr(self, "sstv_win", None) is None:
            self.sstv_win = sstv_window.SstvWindow(self.store, getattr(self, "sounds", None))
            # v0.49.0: the SSTV module keeps its own RF spectrum (the main window's panel is not used any more:
            # inside the main window the whole module takes the free lower part)
            self.sstv_win.rf_host = None
            self.sstv_win.takeover = self.module_takeover
            self.sstv_win.rx.show_sdr()
            i18n.translate_tree(self.sstv_win)                 # v0.26.0: 12 languages
            self.sstv_win.resize(1400, 860)
        return self.sstv_win

    def ensure_sats(self):
        """The Satellites window (hidden until asked) owns the RX DSP MONITOR logic; its page goes in the dock."""
        import sat_window
        if getattr(self, "sat_win", None) is None:
            self.sat_win = sat_window.SatWindow(self.store, getattr(self, "sounds", None), self.sstv_for_auto,
                                                monitor_host=self.show_sdr_dock,
                                               open_alerts=self.open_pass_alerts)
            self.sat_win.row_host = self.sat_row_mode            # v0.45.2
            self.sat_win.mode_hint = lambda: {op_modes.SSTV: "SSTV", op_modes.SSDV: "SSDV"}.get(self.op_mode)
            self.sat_win.log_hook = self.log_line                 # v0.53.0: rotator alarms in the log
            self.sat_win.mrx.currentIndexChanged.connect(lambda _i: self.monitor_rx_changed())   # v0.45.3
            self.sat_win.resize(1500, 900)
            i18n.translate_tree(self.sat_win.monitor_page)
            old = self.sdr_stack.widget(0)
            self.sdr_stack.insertWidget(0, self.sat_win.monitor_page)
            self.sdr_stack.removeWidget(old)
            if not getattr(self, "module_owner", None):
                self.sdr_stack.setCurrentIndex(0)
        return self.sat_win

    def show_sdr_dock(self):
        """Asked by the Satellites window (RX DSP MONITOR): the RX DSP MONITOR is the receiver of FONIA and CW (v0.30.0)."""
        self.ensure_sats()
        if self.op_mode not in op_modes.SDR_MONITOR_MODES:
            w = self.sat_win
            dl = w.mon_row[3] if w.mon_row is not None else None
            view = None
            if dl is not None:
                view = "qo100nb" if 10489.5 <= dl <= 10490.0 else band_views.view_for_frequency(dl, "")
            if not self.set_mode(op_modes.CW if w.mmode.currentData() == "CW" else op_modes.VOICE, view=view):
                return
        self.raw_sdr_dock()

    def open_feedback(self):
        """v0.43.0: registration, feedback, rank, medals, certificate and leaderboard."""
        import feedback_window
        w = getattr(self, "feedback_win", None)
        if w is None:
            w = self.feedback_win = feedback_window.FeedbackWindow(self.store, EDITION_VERSION)
        w.refresh()
        w.show()
        w.raise_()
        w.activateWindow()

    def open_sat_images(self, satellite=None):
        """v0.37.0: the user loads a picture for a satellite (checked, converted, with its credits)."""
        import sat_img_window
        w = getattr(self, "sat_img_win", None)
        if w is None:
            w = self.sat_img_win = sat_img_window.SatImageWindow(self, satellite)
            w.changed.connect(self.sat_images_changed)
        elif satellite:
            w.select(satellite)
        w.show()
        w.raise_()
        w.activateWindow()

    def sat_images_changed(self, _name):
        import source_info
        for top in W.QApplication.topLevelWidgets():
            for ph in top.findChildren(source_info.SatPhoto):
                if not getattr(ph, "no_edit", False):
                    ph.reload()

    def open_sondes(self):
        """v0.61.0 (phase F): RADIOSONDES window: SondeHub map and list, our RS41 decoder on the RX DSP MONITOR."""
        if getattr(self, "sonde_win", None) is None:
            import sonde_window
            self.sonde_win = sonde_window.SondeWindow(self)
        self.sonde_win.show()
        self.sonde_win.raise_()
        return self.sonde_win

    def ensure_pass_alerts(self):
        """v0.68.0: service of the pass alerts on the phone (ntfy, WhatsApp). The settings file is the user's: with
        test settings (ini file) the service exists only when PD4PDX_PASS_ALERTS gives another file."""
        if getattr(self, "pass_service", None) is None:
            real = self.store and self.store.format() == QtCore.QSettings.NativeFormat
            if not real and not os.environ.get("PD4PDX_PASS_ALERTS"):
                return None
            import pass_alerts_window
            self.pass_service = pass_alerts_window.AlertService(
                lambda: str(self.store.value("locator", "") or "") if self.store else "", self)
        return self.pass_service

    def open_pass_alerts(self):
        service = self.ensure_pass_alerts()
        if service is None:
            return None
        if getattr(self, "pass_win", None) is None:
            import pass_alerts_window
            self.pass_win = pass_alerts_window.PassAlertsWindow(service, self)
        self.pass_win.show()
        self.pass_win.raise_()
        return self.pass_win

    def open_own_signal(self):
        """v0.69.0: level of my own signal on the downlink of the transponder while I transmit."""
        if getattr(self, "own_win", None) is None:
            import own_window
            self.own_win = own_window.OwnWindow(self)
        self.own_win.show()
        self.own_win.raise_()
        return self.own_win

    def open_amsat(self):
        """v0.57.1: AMSAT live status of the satellites (status.amsat.org, read every hour) with the tiles."""
        if getattr(self, "amsat_win", None) is None:
            import amsat_window
            self.amsat_win = amsat_window.AmsatWindow(self)
        self.amsat_win.show()
        self.amsat_win.raise_()
        return self.amsat_win

    def open_sats(self):
        self.ensure_sats()
        self.sat_win.show()
        self.sat_win.raise_()
        return self.sat_win

    def open_rotator(self):
        """v0.53.0: header key ROTATOR = the ROTATOR window (satellite chosen or tracked, speed of the axes, alarms)."""
        w = self.ensure_sats()
        w.link_mhz = self.link_mhz
        return w.open_rotator_view(station=self.on_the_ground())

    def on_the_ground(self):
        """v0.74.0 (the user, 31/12): True when what we receive or transmit comes from a station on the ground."""
        mode = self.op_mode
        if mode == op_modes.DATV_QO100 or self.spectrum_view in ("qo100", "qo100nb"):
            return False
        if mode in op_modes.PICTURE_MODES:
            rx = getattr(getattr(self, "sstv_win", None), "rx", None)
            return rx is None or source_info.satellite_for(rx.preset.currentData(), rx.dial.value(), rx.lo.value()) is None
        if mode == op_modes.TLM:
            import packet_tlm
            tl = getattr(self, "tlm", None)
            return tl is not None and tl.sat.currentData() == packet_tlm.TERRESTRIAL
        sw = getattr(self, "sat_win", None)               # voice / CW on a transponder chosen in the list = satellite
        return mode == op_modes.DATV_TROPO or sw is None or sw.mon_row is None

    def link_mhz(self):
        """Frequency for the Fresnel zone of the path: the RX of the mode in use."""
        if self.op_mode in op_modes.DATV_MODES:
            return float(self.rx_panel.freq.value())
        rx = getattr(getattr(self, "sstv_win", None), "rx", None)
        if self.op_mode in op_modes.PICTURE_MODES and rx is not None:
            return float(rx.dial.value())
        lo, hi = band_views.VIEW_RANGE.get(self.spectrum_view, (0, 0))
        return (lo + hi) / 2

    def open_aprs(self):
        """v0.53.0: header key APRS = TELEMETRY mode with the terrestrial APRS / PACKET channels and MISSION CONTROL.
        The channel stays the one used last if it is already APRS / PACKET; nothing is started."""
        import packet_tlm
        if self.op_mode != op_modes.TLM and not self.set_mode(op_modes.TLM):
            return None
        if getattr(self, "tlm", None) is None:
            self.show_mode_page(op_modes.TLM)
        tl = self.tlm
        if tl.sat.currentData() != packet_tlm.TERRESTRIAL:
            if tl.running():
                tl.stop()
            tl.sat.setCurrentIndex(max(0, tl.sat.findData(packet_tlm.TERRESTRIAL)))
        if self.tlm_detached():
            self.show_tlm_full()
        return tl

    def sstv_for_auto(self):
        self.open_sstv()
        return self.sstv_win

    def align_nb_beacon(self, seen_mhz, limit=0.5):
        """v0.26.2: the NB BPSK beacon is seen at seen_mhz instead of 10489.750: the LNB LO of the Settings is
        corrected by the difference (LNB drift), and so are the SDR windows that use it; the spectrum restarts."""
        from rx_band import NB_BEACON_MHZ, BEACON_SEARCH_MHZ
        if time.time() < getattr(self, "align_hold_until", 0.0):
            self.log_line(T("Alignment: wait, the receiver is restarting with the new LO"))
            return                                        # v0.28.4: never twice on a spectrum taken with the old LO
        err = seen_mhz - NB_BEACON_MHZ
        if abs(err) > limit:                              # v0.28.2: the manual alignment may go beyond the search
            self.log_line(T("Alignment refused: {f:.4f} MHz is too far from the beacon 10489.750").format(f=seen_mhz))
            return
        old = float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
        # v0.28.3: the error is measured on the spectrum on screen, built with ITS LO: the scan (LNB LO of the
        # Settings) or, while an SDR window holds the receiver, that window's LO (before, only the Settings LO
        # was corrected: the RX DSP MONITOR spectrum never moved and every ALIGN added the same error again)
        holder = self.sdr_holder(self.pan_device()) if self.sweep is None else None
        used = float(getattr(holder, "lo_mhz", old)) if holder is not None else old
        # shown DL = IF + LO used, IF = RF - real LO  ->  shown error = LO used - real LO  ->  real LO = used - err
        # (v0.28.4: before it was used + err: every alignment doubled the error instead of removing it)
        new = round(used - err, 6)
        if self.store:
            self.store.setValue("lnb_lo", new)
        self.rx_band.beacon_note = ""
        self.log_line(T("NB beacon at {f:.4f} MHz ({e:+.0f} Hz): LNB LO {a:.6f} -> {b:.6f} MHz")
                      .format(f=seen_mhz, e=err * 1e6, a=used, b=new))
        self.sounds.play("slot")
        self.align_hold_until = time.time() + 3.0
        sw = getattr(self, "sat_win", None)
        if sw is not None and sw.mon is not None and sw.mlo.value() > 6000:
            sw.manual -= err * 1e6                        # v0.28.4: the RX DSP MONITOR stays on the same signal
        for win, attr in ((getattr(self, "sat_win", None), "mlo"),
                          (getattr(getattr(self, "sstv_win", None), "rx", None), "lo")):
            box = getattr(win, attr, None) if win is not None else None
            if box is not None and box.value() > 6000 and min(abs(box.value() - old), abs(box.value() - used)) < 0.6:
                box.setValue(new)                         # (the window reopens its receiver with the new LO)
        self.rx_band.shift_trace(err)                     # v0.28.2: the old trace moved to the new LO at once
        if self.sweep is not None:                        # the spectrum again with the new LO
            self.stop_scan()
            self.rx_band.scan.setChecked(True)

    def listen_nb(self, dl_mhz):
        """QO-100 NB: the SDR receiver of the Satellites window (RX DSP MONITOR) in USB on dl_mhz, LO of the LNB.
        v0.28.0: in the other bands directly (LO 0), on the chosen receiver that reaches the frequency."""
        if self.spectrum_view not in ("qo100", "qo100nb") and dl_mhz < 6000:
            return self.listen_band(dl_mhz)
        lnb = float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
        if self.op_mode in op_modes.PICTURE_MODES:      # v0.30.0: SSTV / SSDV mode = the SSTV RX tunes there
            self.picture_listen(dl_mhz, "USB", lnb)
            return
        w = self.ensure_sats()
        w.listen(dl_mhz, op_modes.demod_for(self.op_mode, "USB"), "QO-100 NB", lnb)
        self.rx_band.setFocus()                           # v0.28.4: the LO field no longer keeps the keyboard

    def listen_band(self, mhz):
        w = self.ensure_sats()
        kind = self.direct_device(mhz - 0.001, mhz + 0.001)
        if kind is None:
            self.log_line(self.out_of_reach(mhz))
            self.sounds.play("unlock")
            return
        if w.mrx.currentData() != kind:
            w.mrx.blockSignals(True)
            w.mrx.setCurrentIndex(max(0, w.mrx.findData(kind)))
            w.mrx.blockSignals(False)
        mode = op_modes.demod_for(self.op_mode, band_views.mode_for(self.spectrum_view, mhz))
        lo = self.band_lo(mhz)                            # v0.56.0: 3 cm through the LNB
        if self.op_mode in op_modes.PICTURE_MODES:      # v0.30.0: SSTV / SSDV mode = the SSTV RX tunes there
            self.picture_listen(mhz, band_views.mode_for(self.spectrum_view, mhz), lo, kind)
            return
        label = band_views.BAND_KEYS.get(self.spectrum_view, "")
        seg = band_views.segment_at(self.spectrum_view, mhz)
        w.listen(mhz, mode, f"{label} · {T(seg)}" if seg else label, lo)

    def tlm_listen(self, mhz, label="APRS / PACKET"):
        """v0.40.0: TELEMETRY on a terrestrial channel: RX DSP MONITOR in FM (wide enough for 9600) on the chosen
        receiver that reaches mhz, no LNB. False if none."""
        w = self.ensure_sats()
        kind = self.direct_device(mhz - 0.001, mhz + 0.001)
        if kind is None:
            self.log_line(self.out_of_reach(mhz))
            return False
        if w.mrx.currentData() != kind:
            w.mrx.blockSignals(True)
            w.mrx.setCurrentIndex(max(0, w.mrx.findData(kind)))
            w.mrx.blockSignals(False)
        w.listen(mhz, "FM", label, 0.0)
        return True

    def sat_row_mode(self, sat, row):
        """v0.45.2: a transmitter double clicked in SATELLITES: the OPERATING MODE follows its type. Returns True
        when the reception was taken over here (telemetry decoder, SSTV RX, DATV), False = RX DSP MONITOR goes on."""
        import sat_track as S
        dl = S.centre(row[3], row[4])
        mode = op_modes.mode_of_tx(row[0], row[5], row[6], dl)
        view = "qo100nb" if 10489.5 <= dl <= 10490.0 else "qo100" if mode == op_modes.DATV_QO100 else \
            band_views.view_for_frequency(dl, self.spectrum_view)
        if not self.set_mode(mode, view=view if view in VIEWS else None):
            return True                                   # refused (TX on the air): the receiver is not touched
        self.follow_rx_tile(self.rx_panel.source.currentData())   # v0.45.3: the receiver of the RX tile
        self.log_line(T("Satellite {s}: {t} -> mode {m}").format(s=sat, t=T(S.tx_label(row[0], row[6], row[7])),
                                                                   m=T(op_modes.LABELS[mode])))
        if mode in op_modes.DATV_MODES:
            return True                                   # DATV: the DATV RX of the main window, not the monitor
        if mode in op_modes.PICTURE_MODES:
            w = self.sat_win
            b = w.body(sat)
            dop = 0.0
            if b is not None and w.obs_ok:
                dop = S.state(b, w.obs, dl_mhz=dl)["dl_doppler_hz"]
            lo = float(self.store.value("lnb_lo", 9750.0)) if self.store and dl > 6000 else 0.0
            self.picture_listen(dl + dop / 1e6, "FM" if S.demod_of(row) == "FM" else "USB", lo)
            rx = self.sstv_win.rx
            self.pic_sat = [sat, dl, 0.0, rx.dial.value()] if b is not None and w.obs_ok else None
            rx.src_label = f"{sat} · {rx.src_label}"
            self.log_line(f"{sat} · {T(S.tx_label(row[0], row[6], row[7]))} · {rx.dial.value():.6f} MHz "
                          f"{rx.dmode.currentData()} · {rx.receiver.currentText()} · Doppler {dop / 1000:+.2f} kHz")
            return True
        if mode == op_modes.TLM:
            p = getattr(self, "tlm", None)
            if p is not None and p.select_source(sat, dl):
                p.start()                                 # decoder + RX DSP MONITOR with Doppler
                return True
        return False

    PIC_FAR_MHZ = 0.05                                    # tuned farther than this by the user = another station

    def follow_picture_sat(self):
        """v0.66.0 (every second): Doppler of the satellite chosen in SATELLITES on the SSTV / SSDV receiver. A small
        tuning by the user is kept as an offset; a far one, or SSTV AUTO, ends the following."""
        fol = getattr(self, "pic_sat", None)
        if fol is None:
            return
        import sat_track as S
        w, rx = self.sat_win, self.sstv_win.rx
        moved = rx.dial.value() - fol[3]
        if abs(moved) > self.PIC_FAR_MHZ or (w.auto is not None and w.auto.running):
            self.pic_sat = None
            return
        fol[2] += moved
        fol[3] = rx.dial.value()
        b = w.body(fol[0])
        if rx.sdr is None or b is None or not w.obs_ok:
            return
        f = fol[1] + fol[2] + S.state(b, w.obs, dl_mhz=fol[1])["dl_doppler_hz"] / 1e6
        if abs(f - fol[3]) > (50e-6 if rx.dmode.currentData() == "FM" else 5e-6):
            label = rx.src_label
            rx.dial.setValue(f)
            rx.src_label = label
            fol[3] = rx.dial.value()

    def tlm_view(self, mhz):
        """v0.45.1: TELEMETRY listening on mhz (downlink): the spectrum on that band (QO-100 NB for its beacons)."""
        view = "qo100nb" if 10489.5 <= mhz <= 10490.0 else band_views.view_for_frequency(mhz, self.spectrum_view)
        if view and view != self.spectrum_view and op_modes.allows(op_modes.TLM, view) and self.op_mode == op_modes.TLM:
            self.set_spectrum(view)

    def picture_listen(self, dial, mode, lo, kind=None):
        """SSTV / SSDV mode: a click on the spectrum tunes the SSTV RX (SDR source) and starts it."""
        rx = self.ensure_sstv().rx
        if kind is None:
            kind = self.rx_panel.source.currentData()
        ki = rx.receiver.findData(kind)
        if ki < 0:
            ki = rx.receiver.currentIndex()
        mi = max(0, rx.dmode.findData(mode))
        if rx.sdr is not None and ki == rx.receiver.currentIndex() and abs(rx.lo.value() - lo) <= 1e-6:
            rx.dmode.setCurrentIndex(mi)                  # same receiver: only a new tuning
            rx.dial.setValue(dial)
        else:
            # v0.66.0: stopped, all the settings together, then PLAY: a reception already running (sound card, another
            # receiver or LO) went on with its old settings
            if rx.start_button.isChecked():
                rx.stop(quiet=True)
            fields = (rx.source, rx.receiver, rx.lo, rx.dmode, rx.dial)
            for x in fields:
                x.blockSignals(True)
            rx.source.setCurrentIndex(max(0, rx.source.findData("sdr")))
            rx.receiver.setCurrentIndex(ki)
            rx.lo.setValue(lo)
            rx.dmode.setCurrentIndex(mi)
            rx.dial.setValue(dial)
            for x in fields:
                x.blockSignals(False)
            rx.sync_preset()
            rx.show_sdr()
        if not rx.start_button.isChecked():
            rx.start_button.setChecked(True)
        self.sounds.play("slot")

    def open_hsmodem(self):
        import hsmodem_window
        if getattr(self, "hs_win", None) is None:
            self.hs_win = hsmodem_window.HsModemWindow(self.store)
            self.hs_win.resize(760, 300)
        self.hs_win.show()
        self.hs_win.raise_()

    def open_settings(self):
        """Setup: language and zoom (applied by restarting the GUI), look (applied at once)."""
        import text_zoom
        store = self.store or QtCore.QSettings("SP8ESA", "ESP32-DATV")
        dlg = W.QDialog(self)
        dlg.setObjectName("settingsDialog")           # v0.61.0: its own text size (Ctrl + / - / 0), remembered
        self.sounds.play("page")
        dlg.setWindowTitle(T("Settings"))
        # sections on the left (sub-menus), one page each on the right, titled groups with dividing lines
        outer = W.QVBoxLayout(dlg)
        body = W.QHBoxLayout()
        outer.addLayout(body, 1)
        nav = W.QListWidget()
        nav.setObjectName("settingsNav")
        nav.setFixedWidth(220)
        stack = W.QStackedWidget()
        body.addWidget(nav)
        body.addWidget(stack, 1)
        P = {}

        def page(key, title):
            w = W.QWidget()
            lay = W.QFormLayout(w)
            lay.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            lay.setVerticalSpacing(8)
            lay.setContentsMargins(8, 4, 22, 8)
            scroll = W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(W.QFrame.NoFrame)
            scroll.setWidget(w)
            stack.addWidget(scroll)
            nav.addItem(title)
            P[key] = lay
            return lay

        def section(lay, title):
            head = W.QLabel(title)
            head.setObjectName("settingsSection")
            f = head.font()
            f.setBold(True)
            f.setPointSizeF(f.pointSizeF() * 1.15)
            head.setFont(f)
            line = W.QFrame()
            line.setFrameShape(W.QFrame.HLine)
            line.setFrameShadow(W.QFrame.Sunken)
            if lay.rowCount():
                lay.addRow(W.QLabel(""))
            lay.addRow(head)
            lay.addRow(line)

        for key, title in (("general", T("General")), ("tx", T("Transmission (TX)")), ("rx", T("Reception (RX)")),
                           ("rtl", "RTL-SDR"), ("pluto", "ADALM-Pluto"), ("plutoplus", "PLUTO+ (LAN)"),
                           ("hackrf", "HackRF One"), ("sdrplay", "SDRplay RSP"),
                           ("lmx", "LMX2595 (USBDAALBFER)"), ("band3cm", T("3 cm band")),
                           ("ptt", T("PTT relay / sequencer")), ("qrz", "QRZ.com"),
                           ("sounds", T("Sounds")), ("windows", T("Windows"))):
            page(key, title)
        nav.currentRowChanged.connect(stack.setCurrentIndex)
        section(P["general"], T("Station"))
        section(P["tx"], T("TX board"))
        section(P["rx"], T("LNB and spectrum"))
        section(P["rtl"], "RTL-SDR (RTL2832U)")
        section(P["pluto"], T("Connection"))
        section(P["sdrplay"], "RSPdx")
        section(P["sounds"], T("System sounds"))
        lang = W.QComboBox()
        for code, name in i18n.LANGUAGES:            # v0.26.0: 12 languages
            lang.addItem(name, code)
        lang.setCurrentIndex(lang.findData(i18n.LANG))
        zoom = W.QComboBox()
        current_zoom = int(store.value("zoom", 100))
        for z in sorted(set(ZOOM_CHOICES + (current_zoom,))):
            zoom.addItem(f"{z} %", z)
        zoom.setCurrentIndex(zoom.findData(current_zoom))
        look = W.QComboBox()
        for key, label in theme.THEME_LABELS.items():
            look.addItem(T(label), key)
        look.setCurrentIndex(look.findData(self.theme_name))
        look.currentIndexChanged.connect(lambda: self.set_theme(look.currentData()))
        board = W.QComboBox()
        for key, label in BOARD_LABELS.items():
            board.addItem(T(label), key)
        board.setCurrentIndex(board.findData(self.board))
        spectrum = W.QComboBox()
        for key, label in VIEW_LABELS.items():
            spectrum.addItem(T(label), key)
        spectrum.setCurrentIndex(spectrum.findData(self.spectrum_view))
        board.currentIndexChanged.connect(lambda: self.set_board(board.currentData()))
        spectrum.currentIndexChanged.connect(lambda: self.set_spectrum(spectrum.currentData(), to_beacon=True))
        qrz = W.QLineEdit(self.qrz)
        qrz.setMaxLength(12)
        qrz.setPlaceholderText("IZ7PDX")
        qrz.setValidator(QtGui.QRegExpValidator(QtCore.QRegExp("[A-Za-z0-9/]{0,12}")))
        qrz.textChanged.connect(lambda text: self.set_qrz(text))
        P["general"].addRow(T("Callsign (QRZ)"), qrz)
        loc = W.QLineEdit(str(self.store.value("locator", "") or "") if self.store else "")   # v0.57.0
        loc.setMaxLength(8)
        loc.setPlaceholderText("JN61FV")
        loc.setToolTip(T("Your locator: Satellites, TROPO and APRS use it"))
        loc.editingFinished.connect(lambda: self.set_locator(loc.text()))
        P["general"].addRow(T("Locator (QTH)"), loc)
        import first_run                                 # v0.67.0
        import station_report
        share = W.QCheckBox(T("Send my callsign and the data of this PC to the author of Pd4Pdx"))
        share.setChecked(station_report.allowed(self.store))
        share.setToolTip(T(first_run.SHARE_WHAT))
        share.toggled.connect(lambda on: first_run.set_share(self.store, on, getattr(self, "station_reporter", None)))
        P["general"].addRow("", share)
        splash_on = W.QCheckBox(T("Splash screen with the callsign at the start"))
        splash_on.setChecked(str(self.store.value("splash", "true") if self.store else "true").lower() == "true")
        splash_on.toggled.connect(lambda on: self.store and self.store.setValue("splash", "true" if on else "false"))
        P["general"].addRow("", splash_on)
        shot_row = W.QHBoxLayout()                       # v0.57.0: screenshots archive
        shot = W.QLineEdit(str(screenshots.shot_dir(self.store)))
        shot.setToolTip(T("F12 = window in use with its menus · F10 = only the open menu or window · F9 = all the monitors · Ctrl+F9 = this monitor · Shift+F12 = every window, one file each"))
        shot.editingFinished.connect(lambda: self.store.setValue("shot_dir", shot.text().strip()) if self.store else None)
        shot_browse = W.QPushButton(T("Browse"))

        def pick_shot():
            d = W.QFileDialog.getExistingDirectory(self, T("Screenshot folder"), shot.text())
            if d:
                shot.setText(d)
                if self.store:
                    self.store.setValue("shot_dir", d)
        shot_browse.clicked.connect(pick_shot)
        shot_open = W.QPushButton(T("Open"))
        shot_open.clicked.connect(self.open_shot_dir)
        shot_row.addWidget(shot, 1)
        shot_row.addWidget(shot_browse)
        shot_row.addWidget(shot_open)
        P["general"].addRow(T("Screenshots (F9 · F10 · F12)"), shot_row)
        wheel_row = W.QHBoxLayout()                      # v0.57.0: wheel fine tuning step
        wheel = W.QComboBox()
        for hz in sstv_widgets.WHEEL_STEPS:
            wheel.addItem(f"{hz} Hz" if hz < 1000 else f"{hz // 1000} kHz", hz)
        wheel.setCurrentIndex(max(0, wheel.findData(sstv_widgets.WHEEL["step"])))
        accel = W.QCheckBox(T("faster when turned fast"))
        accel.setChecked(sstv_widgets.WHEEL["accel"])

        def wheel_changed(_=None):
            sstv_widgets.set_wheel(wheel.currentData(), accel.isChecked())
            if self.store:
                self.store.setValue("wheel_step_hz", wheel.currentData())
                self.store.setValue("wheel_accel", "true" if accel.isChecked() else "false")
        wheel.currentIndexChanged.connect(wheel_changed)
        accel.toggled.connect(wheel_changed)
        wheel.setToolTip(T("Step of one wheel notch on the RF spectra (RX DSP MONITOR, SSTV...): Ctrl = /10, "
                           "Shift = x10"))
        wheel_row.addWidget(wheel)
        wheel_row.addWidget(accel)
        wheel_row.addStretch(1)
        P["general"].addRow(T("Mouse wheel tuning"), wheel_row)
        import band_memory                                                     # v0.60.0 (phase E)
        section(P["general"], T("Memory of each band"))
        bmem = W.QCheckBox(T("Remember for each band: RX receiver, TX board, gains and antenna of the SDRs, PTT relay"))
        bmem.setChecked(band_memory.enabled(store))
        bmem.toggled.connect(lambda on: store.setValue("band_memory", "true" if on else "false"))
        P["general"].addRow("", bmem)
        bforget = W.QPushButton(T("Forget the settings of all bands"))

        def forget_bands():
            n = len(band_memory.bands_saved(store))
            band_memory.forget(store)
            bforget.setText(T("Forgotten") + f": {n}")
        bforget.clicked.connect(forget_bands)
        P["general"].addRow("", bforget)
        P["tx"].addRow(T("Board"), board)
        swap_tx = W.QCheckBox(T("TX board changed while on air: stop and restart on the new board"))
        swap_rx = W.QCheckBox(T("RX receiver changed while receiving: restart the RX on it (off: RX stopped)"))
        swap_tx.setChecked(self.flag("tx_hot_swap", False))
        swap_rx.setChecked(self.flag("rx_hot_swap", True))

        def swaps(_=None):
            store.setValue("tx_hot_swap", swap_tx.isChecked())
            store.setValue("rx_hot_swap", swap_rx.isChecked())
            both = swap_tx.isChecked() and swap_rx.isChecked()
            self.swap_key.blockSignals(True)
            self.swap_key.setChecked(both)
            self.swap_key.blockSignals(False)
            self.set_swap(both, save=False)
        swap_tx.toggled.connect(swaps)
        swap_rx.toggled.connect(swaps)
        P["tx"].addRow(T("SWAP"), swap_tx)
        lnb = W.QDoubleSpinBox()
        lnb.setDecimals(3)
        lnb.setRange(0, 20000)
        lnb.setSuffix(" MHz")
        lnb.setValue(float(store.value("lnb_lo", 9750.0)))
        lnb.setToolTip(T("0 = no LNB: the RTL tunes the frequency itself"))
        lnb.valueChanged.connect(lambda v: store.setValue("lnb_lo", v))
        P["rx"].addRow(T("LNB LO"), lnb)
        section(P["windows"], T("Windows of the modules"))      # v0.45.0
        wbar = W.QComboBox()
        for key, label in (("auto", "Auto (only with one monitor)"), ("always", "Always"), ("off", "Off")):
            wbar.addItem(T(label), key)
        wbar.setCurrentIndex(max(0, wbar.findData(self.win_bar.mode)))
        wbar.currentIndexChanged.connect(lambda _i: self.set_winbar(wbar.currentData()))
        P["windows"].addRow(T("Window bar"), wbar)
        guides = W.QCheckBox(T("Guides when moving a panel"))
        guides.setChecked(self.dock_guide.on)
        guides.toggled.connect(self.set_guides)
        P["windows"].addRow("", guides)
        lstart = W.QComboBox()
        lstart.addItem(T("Last used"), self.WT.LAST)
        lstart.addItem(T("Factory layout (default)"), self.WT.FACTORY)
        for n in (self.layouts.names() if self.layouts else []):
            lstart.addItem(n, n)
        lstart.setCurrentIndex(max(0, lstart.findData(str(store.value("layout_startup", self.WT.LAST)))))
        lstart.currentIndexChanged.connect(lambda _i: store.setValue("layout_startup", lstart.currentData()))
        P["windows"].addRow(T("Layout at start"), lstart)
        fac = W.QPushButton(T("Factory layout (default)"))
        fac.clicked.connect(lambda: self.load_layout(self.WT.FACTORY))
        P["windows"].addRow("", fac)
        section(P["windows"], T("Text size of the windows and panels"))        # v0.56.0
        zlist = W.QLabel()
        zlist.setWordWrap(True)

        def show_zooms():
            z = self.text_zoom.zooms
            zlist.setText("\n".join(f"{T(text_zoom.NAMES[k]) if k in text_zoom.NAMES else k.replace('mode_', T('mode') + ' ')}: {v} %" for k, v in sorted(z.items()))
                          or T("All at 100 %"))
        show_zooms()
        P["windows"].addRow(T("Set"), zlist)
        zhelp = W.QLabel(T("Ctrl + / Ctrl - / Ctrl 0 on the window or panel under the mouse, or View > Text size. "
                           "Each window and each mode page remembers its own size."))
        zhelp.setWordWrap(True)
        P["windows"].addRow(zhelp)
        zreset = W.QPushButton(T("All windows and panels back to 100 %"))
        zreset.clicked.connect(lambda: (self.text_zoom.reset_all([(k, t) for k, _n, t in self.zoom_targets()]),
                                        show_zooms()))
        P["windows"].addRow("", zreset)
        pan = W.QComboBox()
        for key, label in (("auto", T("Automatic (SDRplay wide, else BATC online, else the RX)")),
                           ("rx", T("Same as the RX")), ("batc", T("BATC online (internet)")), ("rtl", "RTL-SDR"),
                           ("pluto", "ADALM-Pluto"), ("plutoplus", "PLUTO+ (LAN)"),
                           ("sdrplay", "SDRplay (10 MS/s)"), ("hackrf", "HackRF (10 MS/s)"),
                           ("sim", T("Simulation"))):
            pan.addItem(label, key)
        pan.setCurrentIndex(max(0, pan.findData(str(store.value("pan_source", "auto")))))
        pan.setToolTip(T("With the same receiver the spectrum stops while the RX decodes (one tuner); with a second "
                         "receiver on the LNB (splitter) the spectrum stays continuous during the RX. Automatic: "
                         "with the RTL or the Pluto the WB spectrum comes from the BATC online monitor (Goonhilly) "
                         "when internet is there, so it never stops"))
        pan.currentIndexChanged.connect(lambda _i: store.setValue("pan_source", pan.currentData()))
        P["rx"].addRow(T("Spectrum (PLAY) receiver"), pan)
        pauto = W.QCheckBox(T("Start the spectrum (PLAY) when the program starts"))
        pauto.setChecked(str(store.value("pan_autostart", "true")).lower() == "true")
        pauto.toggled.connect(lambda on: store.setValue("pan_autostart", on))
        P["rx"].addRow("", pauto)
        section(P["rx"], T("Receiver change"))
        P["rx"].addRow(T("SWAP"), swap_rx)
        rgain = W.QComboBox()
        rgain.addItem("Auto", "auto")
        for g in (0, 10, 20, 30, 35, 40, 45, 49.6):
            rgain.addItem(f"{g:g} dB", f"{g:g}")
        rgain.setCurrentIndex(max(0, rgain.findData(str(store.value("rtl_gain", "30")))))
        rgain.currentIndexChanged.connect(lambda: store.setValue("rtl_gain", rgain.currentData()))
        P["rtl"].addRow(T("Gain"), rgain)
        for k in ("rtl", "pluto", "plutoplus"):           # v0.65.0: measured corrections of each device
            self.edit_ppm_row(P[k], k)
        hwdec = W.QComboBox()
        for key, label in (("cpu", "CPU"), ("cuda", "GPU NVIDIA (CUDA / NVDEC)"), ("d3d11va", "GPU D3D11 (any card)"),
                           ("auto", "Auto")):
            hwdec.addItem(T(label), key)
        hwdec.setCurrentIndex(max(0, hwdec.findData(str(store.value("rx_hwdec", "cpu")))))
        hwdec.setToolTip(T("Video decoding of the RX monitor (from the next RX START). The DVB-S2 demodulator "
                           "(leandvb) always runs on the CPU."))
        hwdec.currentIndexChanged.connect(lambda: store.setValue("rx_hwdec", hwdec.currentData()))
        section(P["rx"], T("Video and player"))
        P["rx"].addRow(T("Video decoding"), hwdec)
        extp = W.QSpinBox()
        extp.setRange(1024, 65535)
        extp.setValue(int(store.value("rx_ext_port", 5004)))
        extp.setToolTip(T("Local UDP port of the external player (VLC: udp://@127.0.0.1:port)"))
        extp.valueChanged.connect(lambda v: store.setValue("rx_ext_port", v))
        P["rx"].addRow(T("External player UDP port"), extp)
        # ADALM-Pluto (RX and TX) and SDRplay (RX)
        puri = W.QLineEdit(self.pluto_uri())
        puri.setToolTip(f"{pluto.DEFAULT_URI} · usb: (libiio) · " + T("factory address") + f" {pluto.FACTORY_URI}")
        puri.editingFinished.connect(lambda: (store.setValue("pluto_uri", puri.text().strip() or pluto.DEFAULT_URI),
                                              self.probe_pluto()))
        P["pluto"].addRow(T("Address"), puri)
        self.plus_settings_page(P["plutoplus"], section)          # v0.64.0
        section(P["pluto"], T("Reception (RX)"))
        prg = W.QComboBox()
        prg.addItem(T("Automatic (AGC)"), "auto")
        for g in range(0, 74, 5):
            prg.addItem(f"{g} dB", str(g))
        prg.setCurrentIndex(max(0, prg.findData(str(store.value("pluto_rx_gain", "auto")))))
        prg.currentIndexChanged.connect(lambda _i: store.setValue("pluto_rx_gain", prg.currentData()))
        P["pluto"].addRow(T("RX gain"), prg)
        pwide = W.QCheckBox(T("Wide spectrum in the narrow modes: 4.8 MS/s, about 3.8 MHz (2.4 MS/s = about 1 MHz)"))
        pwide.setToolTip(T("RX DSP MONITOR, SSTV, satellites and the band spectrum with the Pluto at 4.8 MS/s. A narrow "
                           "TX of this program on the same Pluto follows that clock by itself. Not in DVB-S2 with the "
                           "Pluto as TX (the DATV TX needs 2.4 MS/s). Next reception start."))
        pwide.setChecked(str(store.value("pluto_wide", "true")).lower() == "true")
        pwide.toggled.connect(lambda on: store.setValue("pluto_wide", bool(on)))
        P["pluto"].addRow("", pwide)
        section(P["hackrf"], T("Reception (RX)"))
        hlna = W.QComboBox()
        for v in range(0, 41, 8):
            hlna.addItem(f"{v} dB", v)
        hlna.setCurrentIndex(max(0, hlna.findData(int(float(store.value("hackrf_lna", 24))))))
        hlna.currentIndexChanged.connect(lambda _i: store.setValue("hackrf_lna", hlna.currentData()))
        P["hackrf"].addRow(T("LNA gain"), hlna)
        hvga = W.QSpinBox()
        hvga.setRange(0, 62)
        hvga.setSingleStep(2)
        hvga.setSuffix(" dB")
        hvga.setValue(int(float(store.value("hackrf_vga", 20))))
        hvga.valueChanged.connect(lambda v: store.setValue("hackrf_vga", v))
        P["hackrf"].addRow(T("VGA gain"), hvga)
        hramp = W.QCheckBox(T("RX preamplifier (~+11 dB): only for weak signals, never with a strong LNB output"))
        hramp.setChecked(str(store.value("hackrf_rx_amp", "false")).lower() == "true")
        hramp.toggled.connect(lambda on: store.setValue("hackrf_rx_amp", "true" if on else "false"))
        P["hackrf"].addRow(T("RF amp"), hramp)
        section(P["hackrf"], T("Transmission (TX)"))
        htg = W.QDoubleSpinBox()
        htg.setRange(-47.0, 0.0)
        htg.setSingleStep(1.0)
        htg.setDecimals(0)
        htg.setSuffix(" dB")
        htg.setValue(float(store.value("hackrf_tx_gain", -20.0)))
        htg.setToolTip(T("HackRF TX level below the maximum (TX VGA 0..47 dB); the Level slider of the TX adds to it"))
        htg.valueChanged.connect(lambda v: store.setValue("hackrf_tx_gain", v))
        P["hackrf"].addRow(T("TX level"), htg)
        hamp = W.QCheckBox(T("RF amplifier (~+11 dB): only with an attenuator or a matched load on the output"))
        hamp.setChecked(str(store.value("hackrf_amp", "false")).lower() == "true")
        hamp.toggled.connect(lambda on: store.setValue("hackrf_amp", "true" if on else "false"))
        P["hackrf"].addRow(T("RF amp"), hamp)
        hnote = W.QLabel(T("DATV TX 1-6000 MHz, 25-2000 kS, 2.4 MS/s; the level is applied at PTT (no live change). "
                           "The HackRF has a carrier leak at the centre of the DATV channel."))
        hnote.setWordWrap(True)
        P["hackrf"].addRow(hnote)
        # v0.56.0 (the user, 29/12): 3 cm band, fundamental or 3rd harmonic
        section(P["band3cm"], T("3 cm TX (10000-10500 MHz)"))
        b3 = W.QComboBox()
        b3.addItem(T("3rd harmonic of the Pluto / HackRF (SDR on f / 3, pre-distorted samples)"), "harmonic3")
        b3.addItem(T("Fundamental (an SDR reaching 10 GHz, or the LMX2595 for a CW carrier only)"), "fundamental")
        b3.setCurrentIndex(max(0, b3.findData(str(store.value("band3cm_mode", "harmonic3")))))
        P["band3cm"].addRow(T("Mode"), b3)
        b3f = W.QComboBox()
        b3f.addItem(T("No suitable SDR yet (DATV / SSB / FM not possible in fundamental)"), "none")
        b3f.addItem(T("LMX2595: carrier only (CW, from the CW mode)"), "lmx")
        b3f.setCurrentIndex(max(0, b3f.findData(str(store.value("band3cm_fund", "none")))))
        P["band3cm"].addRow(T("Fundamental with"), b3f)
        b3note = W.QLabel(T("⚠ 3rd harmonic: a BAND-PASS filter for 10 GHz (or at least a high-pass that removes the "
                            "fundamental at f / 3 and the 2nd harmonic, plus a low-pass above 10.5 GHz) is ALWAYS "
                            "required on the output: the fundamental and the 2nd harmonic are much stronger than the "
                            "3rd. The SDR sends the cube root of the signal, so DVB-S2, SSB, FM and CW come out right "
                            "only on the 3rd harmonic. The TX display shows ×3 HARMONIC."))
        b3note.setWordWrap(True)
        b3note.setStyleSheet("color:#ff9a1f")
        P["band3cm"].addRow(b3note)
        b3rx = W.QLabel(T("RX on 3 cm: through the LNB of the QO-100 (IF = frequency - LNB LO, e.g. 10368.2 - 9750 = "
                          "618.2 MHz): any receiver."))
        b3rx.setWordWrap(True)
        P["band3cm"].addRow(b3rx)

        def b3_changed(_i=0):
            store.setValue("band3cm_mode", b3.currentData())
            store.setValue("band3cm_fund", b3f.currentData())
            self.apply_band3cm(log=True)
        b3.currentIndexChanged.connect(b3_changed)
        b3f.currentIndexChanged.connect(b3_changed)
        section(P["pluto"], T("Transmission (TX)"))
        ptg = W.QDoubleSpinBox()
        ptg.setRange(-89.75, 0.0)
        ptg.setSingleStep(1.0)
        ptg.setDecimals(2)
        ptg.setSuffix(" dB")
        ptg.setValue(float(store.value("pluto_tx_gain", -20.0)))
        ptg.setToolTip(T("TX attenuation of the Pluto: 0 dB = full power (about +7 dBm), -89.75 dB = minimum"))
        ptg.valueChanged.connect(lambda v: store.setValue("pluto_tx_gain", v))
        P["pluto"].addRow(T("TX level"), ptg)
        sant = W.QComboBox()
        for a in ("A", "B", "C"):
            sant.addItem(T("Antenna") + " " + a, a)
        sant.setCurrentIndex(max(0, sant.findData(str(store.value("sdrplay_ant", "A")))))
        sant.setToolTip(T("RSPdx input: A and B up to 2 GHz (bias-T only on B), C up to 200 MHz"))
        sant.currentIndexChanged.connect(lambda _i: store.setValue("sdrplay_ant", sant.currentData()))
        P["sdrplay"].addRow(T("Antenna input"), sant)
        slna = W.QSpinBox()
        slna.setRange(0, 20)                              # RSPdx 420-1000 MHz: states 0..20 (21+ = Init fails)
        slna.setValue(int(store.value("sdrplay_lna", 4)))
        slna.setToolTip(T("LNA state: 0 = most gain, 20 = most attenuation; raise it if a strong LNB overloads the RSP"))
        slna.valueChanged.connect(lambda v: store.setValue("sdrplay_lna", v))
        P["sdrplay"].addRow(T("LNA state"), slna)
        sg = W.QComboBox()
        sg.addItem(T("Automatic (AGC)"), "auto")
        for g in range(0, 61, 5):
            sg.addItem(f"{g} dB" + (" (" + T("minimum") + ")" if g == 0 else ""), str(g))
        sg.setCurrentIndex(max(0, sg.findData(str(store.value("sdrplay_gain", "auto")))))
        sg.currentIndexChanged.connect(lambda _i: store.setValue("sdrplay_gain", sg.currentData()))
        P["sdrplay"].addRow(T("RX gain"), sg)
        # Pd4Pdx system sounds: on/off, volume, a sound for every event (as SYSTEM / SUONI on the Pd4Pdx)
        snd_row = W.QHBoxLayout()
        snd_on = W.QCheckBox(T("On"))
        snd_on.setChecked(self.sounds.enabled())
        snd_on.toggled.connect(lambda on: store.setValue("snd_on", 1 if on else 0))
        snd_vol = W.QSpinBox()
        snd_vol.setRange(0, 10)
        snd_vol.setPrefix(T("Volume") + " ")
        snd_vol.setValue(self.sounds.value("snd_vol", 6))
        snd_vol.valueChanged.connect(lambda v: store.setValue("snd_vol", v))
        snd_row.addWidget(snd_on)
        snd_row.addWidget(snd_vol)
        snd_row.addStretch()
        P["sounds"].addRow(T("Sounds"), snd_row)
        section(P["sounds"], T("Sound cards"))                         # v0.51.0: separate cards
        import qt_audio
        outs = [d.deviceName() for d in qt_audio.QAudioDeviceInfo.availableDevices(qt_audio.QAudio.AudioOutput)]
        for role, label, tip in (("sounds", T("Program sounds"), T("TIC, DING, tones of the events")),
                                 ("radio", T("Radio audio"), T("DATV RX audio, RX DSP monitor, SSTV / CW listening"))):
            cb = W.QComboBox()
            cb.addItem(T("System default"), "")
            for o in outs:
                cb.addItem(o, o)
            cur = str(store.value("audio_out_" + role, "") or "")
            if cur and cb.findData(cur) < 0:
                cb.addItem(cur + " (" + T("not present") + ")", cur)
            cb.setCurrentIndex(max(0, cb.findData(cur)))
            cb.setToolTip(tip)
            cb.currentIndexChanged.connect(lambda _i, r=role, b=cb: (store.setValue("audio_out_" + r, b.currentData()),
                                                                     qt_audio.set_output(r, b.currentData()),
                                                                     r == "sounds" and self.sounds.play("slot")))
            P["sounds"].addRow(label, cb)
        rnote = W.QLabel(T("The radio audio card is used from the next start of a receiver."))
        rnote.setWordWrap(True)
        P["sounds"].addRow(rnote)
        section(P["sounds"], T("Sound of every event"))
        snd_grid = W.QGridLayout()
        for i, (event, (label, _default)) in enumerate(SOUND_EVENTS.items()):
            box = W.QComboBox()
            for k, name in enumerate(SOUND_NAMES):
                box.addItem(T(name), k)
            box.setCurrentIndex(self.sounds.sound_of(event))
            box.currentIndexChanged.connect(lambda _i, e=event, b=box: (store.setValue("snd_" + e, b.currentData()),
                                                                         self.sounds.play_sound(b.currentData())))
            snd_grid.addWidget(W.QLabel(T(label)), i // 2, (i % 2) * 2)
            snd_grid.addWidget(box, i // 2, (i % 2) * 2 + 1)
        P["sounds"].addRow(snd_grid)
        station =W.QPushButton(T("Antenna and sequencer (ESP32-C5)…"))
        station.setEnabled(self.board == "esp32c5")
        station.clicked.connect(self.open_station)
        board.currentIndexChanged.connect(lambda: station.setEnabled(board.currentData() == "esp32c5"))
        P["tx"].addRow(T("Band plan view"), spectrum)
        section(P["tx"], "ESP32-C5")
        P["tx"].addRow("", station)
        section(P["general"], T("Look"))
        P["general"].addRow(T("Language"), lang)
        P["general"].addRow(T("Zoom"), zoom)
        P["general"].addRow(T("Theme"), look)
        note = W.QLabel(T("Zoom and language are applied when the program restarts."))
        note.setWordWrap(True)
        P["general"].addRow(note)
        # LMX2595 synthesizer on the USBDAALBFER interface (same keys as the CW TX window)
        import lmx2595
        section(P["lmx"], T("Interface"))
        lport = W.QComboBox()
        lport.setEditable(True)
        last = str(store.value("lmx_port", ""))
        for prt in lmx2595.find_ports() + ([last] if last and last not in lmx2595.find_ports() else []):
            lport.addItem(prt)
        if last:
            lport.setCurrentText(last)
        lport.setToolTip(T("Raspberry Pi Pico (VID 2E8A) with the USBDAALBFER firmware; the same port SATSAGEN uses "
                           "(one program at a time)"))
        lport.currentTextChanged.connect(lambda t: store.setValue("lmx_port", t.strip()))
        P["lmx"].addRow(T("Serial port"), lport)
        section(P["lmx"], T("Reference"))
        lref = W.QDoubleSpinBox()
        lref.setRange(1, 1000)
        lref.setDecimals(6)
        lref.setSuffix(" MHz")
        lref.setValue(float(store.value("lmx_ref_mhz", 10.0)))
        lref.valueChanged.connect(lambda v: store.setValue("lmx_ref_mhz", v))
        P["lmx"].addRow(T("Reference frequency"), lref)
        lxo = W.QSpinBox()
        lxo.setRange(-8192, 8191)
        lxo.setSuffix(" Hz")
        lxo.setValue(int(store.value("lmx_xo_hz", 0)))
        lxo.valueChanged.connect(lambda v: store.setValue("lmx_xo_hz", v))
        P["lmx"].addRow(T("XO correction"), lxo)
        section(P["lmx"], T("Tools"))
        cw_open = W.QPushButton(T("CW TX (LMX2595 · Pluto · HackRF)") + "…")
        cw_open.clicked.connect(self.open_cw)
        P["lmx"].addRow("", cw_open)
        self.ptt_relay_page(P["ptt"], section, store)                       # v0.51.0
        self.qrz_page(P["qrz"], section)
        buttons = W.QDialogButtonBox()
        restart = buttons.addButton(T("Restart now"), W.QDialogButtonBox.AcceptRole)
        buttons.addButton(T("Close"), W.QDialogButtonBox.RejectRole)
        restart.clicked.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        outer.addWidget(buttons)
        for cb in dlg.findChildren(W.QComboBox):            # long entries must not widen the page
            cb.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(12)
        for sc in dlg.findChildren(W.QScrollArea):
            sc.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        nav.setCurrentRow(int(store.value("settings_page", 0)))
        nav.currentRowChanged.connect(lambda r: store.setValue("settings_page", r))
        dlg.resize(1180, 660)
        result = dlg.exec_()
        changed = lang.currentData() != i18n.LANG or zoom.currentData() != current_zoom
        store.setValue("lang", lang.currentData())
        store.setValue("zoom", zoom.currentData())
        store.sync()
        if result == W.QDialog.Accepted and changed:
            self.restart_gui()

    def open_station(self):
        """ESP32-C5 antenna output and relay sequencer: sent to the board before every TX (it keeps them in NVS)."""
        st = station_from_args(self.station)
        dlg = W.QDialog(self)
        self.sounds.play("page")
        dlg.setWindowTitle(T("Antenna and sequencer (ESP32-C5)"))
        form = W.QFormLayout(dlg)
        ants = {}
        for band, label in (("ant13", "RF output 13 cm"), ("ant6", "RF output 6 cm")):
            ant = W.QComboBox()
            ant.addItem("IPEX", 1)
            ant.addItem(T("PCB (ceramic antenna)"), 0)
            ant.setCurrentIndex(ant.findData(int(bool(st[band]))))
            form.addRow(T(label), ant)
            ants[band] = ant
        on = W.QCheckBox(T("Sequencer on (relays follow TX and RX)"))
        on.setChecked(bool(st["on"]))
        form.addRow(on)
        grid = W.QGridLayout()
        grid.addWidget(W.QLabel(T("Output")), 0, 0)
        grid.addWidget(W.QLabel(T("Used")), 0, 1)
        grid.addWidget(W.QLabel("GPIO"), 0, 2)
        used, pins = [], []
        for k, name in enumerate(STATION_OUTPUTS):
            grid.addWidget(W.QLabel(f"K{k + 1} {T(name)}"), k + 1, 0)
            u = W.QCheckBox()
            u.setChecked(bool(st["en"] >> k & 1))
            g = W.QComboBox()
            for pin in STATION_GPIO_OK:
                g.addItem(str(pin), pin)
            g.setCurrentIndex(max(0, g.findData(st["gpio"][k])))
            grid.addWidget(u, k + 1, 1)
            grid.addWidget(g, k + 1, 2)
            used.append(u)
            pins.append(g)
        box = W.QWidget()
        box.setLayout(grid)
        form.addRow(box)
        k5 = W.QComboBox()
        k5.addItem(T("on in TX (e.g. PA supply: last on, first off)"), 1)
        k5.addItem(T("on in RX"), 0)
        k5.setCurrentIndex(k5.findData(int(bool(st["k5tx"]))))
        form.addRow("K5 " + T("EXTRA"), k5)
        delays = []
        for i, label in enumerate(("d1: preamplifiers off → K2", "d2: K2 → K1", "d3: K1 → K5", "d4: K5 → RF")):
            sp = W.QSpinBox()
            sp.setRange(0, 1000)
            sp.setSuffix(" ms")
            sp.setValue(int(st["d"][i]))
            form.addRow(T(label), sp)
            delays.append(sp)
        hang = W.QSpinBox()
        hang.setRange(0, 3000)
        hang.setSuffix(" ms")
        hang.setValue(int(st["hang"]))
        form.addRow(T("Return to RX after the TX"), hang)
        note = W.QLabel(T("Outputs active HIGH, add external pull-downs: at rest (board off or rebooting) the station "
                          "is in RX with the PA off. RX → TX: preamplifiers off, d1, K2, d2, K1, d3, K5, d4, RF; "
                          "TX → RX in reverse order. Sent to the board at every TX start, which keeps them."))
        note.setWordWrap(True)
        form.addRow(note)
        err = W.QLabel()
        err.setStyleSheet("color:#d33")
        form.addRow(err)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        form.addRow(buttons)

        def accept():
            new = {"ant13": ants["ant13"].currentData(), "ant6": ants["ant6"].currentData(), "on": int(on.isChecked()),
                   "en": sum(1 << k for k, u in enumerate(used) if u.isChecked()), "k5tx": k5.currentData(),
                   "d": [sp.value() for sp in delays], "hang": hang.value(), "gpio": [g.currentData() for g in pins]}
            try:
                self.station = station_to_args(new)
            except ValueError as e:
                err.setText(T(str(e)))
                return
            if self.store:
                self.store.setValue("station2", self.station)
            dlg.accept()
        buttons.accepted.connect(accept)
        buttons.rejected.connect(dlg.reject)
        dlg.exec_()

    def update_displays(self):
        """The two frequency displays: TX = TX MHz field (ON AIR lit during the TX), RX = RX monitor (LOCK lit)."""
        if not hasattr(self, "rx_panel"):
            return
        self.mem_context_update()
        try:
            tx_mhz = float(self.value("freq"))
        except (TypeError, ValueError):
            tx_mhz = None
        try:
            baud = f"{int(self.value('baud')) / 1000:g} kS"
        except (TypeError, ValueError):
            baud = ""
        board = {"pluto": "PLUTO", "plutoplus": "PLUTO+"}[self.board] if self.board in ("pluto", "plutoplus") else str(self.board).replace("esp32", "").upper()
        on_air = self.controller.state in ("starting", "running")
        rx = self.rx_panel
        running = rx.running()
        # v0.29.1 (26/12, the user): the displays show the receiver / transmitter that is really working. An SDR
        # receiver of a tool (SSTV, SSDV, HSmodem) or of the RX DSP MONITOR tunes the device to its own frequency:
        # the RX display shows that one (dial as on the air, 10 Hz), not the DATV RX field.
        mtx = self.module_tx_kind()
        self.mode_keys_state(running)
        if self.op_mode == op_modes.CW and getattr(self, "cw_win", None) is not None:
            self.remember_band_freq()           # v0.61.0
            self.cw_sync()
            cw = self.cw_win
            busy = bool(self.tx_on_air())
            self.tx_display.set_state(cw.freq.value(), " · ".join(("CW", cw.tx_kind.currentText().split(" ")[0])),
                                      "ON AIR", busy, True, decimals=5)
        elif self.op_mode in op_modes.PICTURE_MODES and getattr(self, "sstv_win", None) is not None and not mtx:
            self.picture_sync()
            stx = self.sstv_win.tx
            self.tx_display.set_state(stx.up.value(), " · ".join((stx.side.currentText(),
                                      stx.output.currentText().split(" ")[0], self.op_mode.upper() + " TX")),
                                      "ON AIR", bool(self.tx_on_air()), True, decimals=5)
        elif self.op_mode == op_modes.VOICE and getattr(self, "voice", None) is not None:
            self.remember_band_freq()
            self.voice_sync()
            v = self.voice
            self.tx_display.set_state(v.tx_freq.value(), " · ".join((v.tx_label(), v.tx_kind.currentText().split(" ")[0],
                                      T("VOICE TX"))), "ON AIR", v.on_air(), True, decimals=5)
        elif self.op_mode == op_modes.FTX and getattr(self, "ftx", None) is not None:      # v0.75.0
            fx = self.ftx
            self.tx_display.set_state(fx.tx_dial_mhz(), " · ".join((fx.proto(), fx.tx_kind.currentText().split(" ")[0])),
                                      "ON AIR", fx.on_air(), True, decimals=5)
        elif mtx:
            stx = self.sstv_win.tx
            self.tx_display.set_state(stx.up.value(), " · ".join((stx.side.currentText(), mtx.upper(), "SSTV TX")),
                                      "ON AIR", True, True, decimals=5)
        else:
            self.tx_display.set_state(tx_mhz, " · ".join(x for x in (baud, str(self.value("mod") or "").upper(), board)
                                                         if x), "ON AIR", on_air, True)
        flowing = self.tx_flowing()
        self.tx_live.set_mode("live" if flowing else "")
        self.tx_display.set_pulse(flowing or (self.op_mode == op_modes.FTX and bool(self.tx_on_air())))                # v0.56.0: ON AIR fades slowly only in DVB-S2 on the air
        try:
            import harmonic
            f_tx = float(self.tx_display.text)
            self.tx_display.set_tag(self.if_tag("tx", f_tx) or (T("×3 HARMONIC") if harmonic.factor(f_tx) == 3 else
                                    T("3 cm FUNDAMENTAL") if harmonic.in_3cm(f_tx) else ""))
        except (TypeError, ValueError):
            self.tx_display.set_tag("")
        h = self.tx_display.height()
        self.tx_live.move(int(10 + (h - 2) * .62 + 6), 8)
        sdr = None
        if not running:
            active = sdr_audio.active()
            sdr = next((a for a in active if a.owner in self.MODULE_OWNERS), None) or \
                next((a for a in active), None)
        if sdr is None and self.op_mode in op_modes.PICTURE_MODES and getattr(self, "sstv_win", None) is not None:
            srx = self.sstv_win.rx                        # v0.30.0: the SSTV RX tuning also when it is stopped
            self.rx_display.set_state(srx.dial.value(), " · ".join((srx.dmode.currentData(),
                                      srx.receiver.currentText().split(" ")[0], "SSTV")), "RX", False, False,
                                      decimals=5)
        elif sdr is not None and self.op_mode == op_modes.CW and sdr is self.monitor_sdr() and \
                self.cw_carrier() is not None:            # v0.33.0: the CW carrier, not the dial 700 Hz below
            dev = {"rtl": "RTL", "pluto": "PLUTO", "plutoplus": "PLUTO+", "sdrplay": "SDRplay",
                   "hackrf": "HACKRF", "sim": "SIM"}.get(
                sdr.kind, str(sdr.kind).upper())
            self.rx_display.set_state(self.cw_carrier(), " · ".join(("CW", dev, "RX DSP MONITOR")), "RX", True, True,
                                      decimals=5)
        elif sdr is not None:
            dev = {"rtl": "RTL", "pluto": "PLUTO", "plutoplus": "PLUTO+", "sdrplay": "SDRplay",
                   "hackrf": "HACKRF", "sim": "SIM"}.get(
                sdr.kind, str(sdr.kind).upper())
            self.rx_display.set_state(sdr.dial, " · ".join((sdr.mode, dev, sdr.owner or "SDR")), "RX", True, True,
                                      decimals=5)
        else:
            sub = " · ".join(x for x in (rx.sr.currentText(), rx.source.currentText().split(" · ")[0]) if x)
            self.rx_display.set_state(rx.freq.value(), sub, "LOCK", bool(running and rx.last_lock), running)
        try:
            self.rx_display.set_tag(self.if_tag("rx", float(self.rx_display.text)))
        except (TypeError, ValueError):
            self.rx_display.set_tag("")
        rx_on = self.mode_rx_running(running)
        self.rx_start_button.setChecked(rx_on)
        self.rx_start_button.setText("RX STOP" if rx_on else "RX START")
        if hasattr(self, "band_selector"):
            rxk = rx.source.currentData()
            self.band_selector.update_access(rxk, rx.source.currentText().split(" · ")[0], self.board,
                                             T(BOARD_LABELS.get(self.board, self.board)).split(" (")[0],
                                             *self.access_now())
        scanning = self.sweep is not None
        self.play_button.setChecked(scanning)
        self.play_button.setText("■ STOP" if scanning else "▶ PLAY")

    def if_tag(self, side, mhz):
        """v0.76.0: 'IF 432.200' on the display, when the SDR works behind a converter."""
        import converters
        if side == "rx":
            lo = converters.rx_lo(mhz)
        elif self.tx_is_sdr():
            try:
                lo = converters.tx_lo(mhz)
            except ValueError:
                return T("OUT OF THE CONVERTER")
        else:
            lo = 0.0
        return f"IF {mhz - lo:.3f} · LO {lo:g}" if lo else ""

    def tx_is_sdr(self):
        """The transmitter of the mode shown is an SDR (not an ESP32 board, the LMX2595 or a sound card)."""
        w = {op_modes.CW: "cw_win", op_modes.VOICE: "voice", op_modes.FTX: "ftx"}.get(self.op_mode)
        if w is not None:
            box = getattr(getattr(self, w, None), "tx_kind", None)
        elif self.op_mode in op_modes.PICTURE_MODES:
            box = getattr(getattr(getattr(self, "sstv_win", None), "tx", None), "output", None)
        else:
            return self.board in band_views.SDR_TX
        return box is None or str(box.currentData()) in band_views.SDR_TX

    def display_step(self, side, d):
        """v0.41.0: a digit of a display moved (wheel / click on the drum): d MHz on the frequency that display
        shows in the operating mode. RX: the RX DSP MONITOR / SSTV RX / DATV RX field (a DATV RX restarts after a
        pause, as the fine tuning of the monitor window)."""
        def spin(w):
            w.setValue(round(w.value() + d, 6))
        if side == "tx":
            if self.op_mode == op_modes.CW and getattr(self, "cw_win", None) is not None:
                spin(self.cw_win.freq)
            elif self.op_mode in op_modes.PICTURE_MODES and getattr(self, "sstv_win", None) is not None:
                spin(self.sstv_win.tx.up)
            elif self.op_mode == op_modes.VOICE and getattr(self, "voice", None) is not None:
                spin(self.voice.tx_freq)
            elif self.op_mode in op_modes.DATV_MODES:
                d = max(d, 0.001) if d > 0 else min(d, -0.001)     # the DATV field has 3 decimals
                spin(self.widgets["freq"])
                self.follow_frequency()
            self.update_displays()
            return
        rx = self.rx_panel
        sw = getattr(self, "sat_win", None)
        if not rx.running() and sw is not None and sw.mon is not None and \
                (self.op_mode not in op_modes.PICTURE_MODES or getattr(self, "sstv_win", None) is None):
            sw.manual += d * 1e6                          # the monitor tick retunes (software mix or reopen)
        elif self.op_mode in op_modes.PICTURE_MODES and getattr(self, "sstv_win", None) is not None:
            spin(self.sstv_win.rx.dial)
        else:
            d = max(d, 0.001) if d > 0 else min(d, -0.001)
            spin(rx.freq)
            rx.live_change(700)
        self.update_displays()

    def mode_rx_running(self, datv_running):
        m = self.op_mode
        if m in op_modes.DATV_MODES:
            return datv_running
        if m in op_modes.PICTURE_MODES:
            win = getattr(self, "sstv_win", None)
            return bool(win is not None and win.rx.start_button.isChecked())
        w = getattr(self, "sat_win", None)
        return bool(w is not None and w.mon is not None)

    def mode_keys_state(self, datv_running):
        """PTT label of the non-DATV modes (the DATV one is set by update_state)."""
        if self.op_mode in op_modes.DATV_MODES:
            return
        on = bool(self.tx_on_air())
        self.start_button.setChecked(on)
        self.start_button.setText("PTT STOP" if on else "PTT")
        self.start_button.setEnabled(self.op_mode != op_modes.TLM or on)

    voices_checked = QtCore.Signal(object)

    def check_voices_at_start(self):
        """v0.57.0: in a thread, the 4 voices of the spoken alerts; missing = log line + the Voices window once."""
        import sat_voice
        if not hasattr(self, "_voices_hooked"):
            self._voices_hooked = True
            self.voices_checked.connect(self.voices_result)
        threading.Thread(target=lambda: self.voices_checked.emit(sat_voice.voice_status()), daemon=True).start()

    def voices_result(self, res):
        _slots, missing = res
        if not missing:
            return
        self.log_line(T("Spoken alerts: missing English voices of Windows") + f": {', '.join(missing)} · " +
                      T("Satellites → Voices… to install them"))
        import sat_window
        d = sat_window.voice_dialog(self)
        never = W.QCheckBox(T("Do not check at start"))
        never.toggled.connect(lambda on: self.store.setValue("voice_check_start", "false" if on else "true")
                              if self.store else None)
        d.layout().insertWidget(d.layout().count() - 1, never)
        self._voice_dialog = d

    def screenshot(self, every=False, what="window"):
        """v0.57.0: PNG of the active window (or of all of them, or of the monitors) in Pictures\\Pd4Pdx_Desktop\\Screenshots."""
        try:
            paths = screenshots.take(self, every=every, store=self.store, what=what)
        except OSError as e:
            self.log_line(T("Screenshot not saved") + f": {e}")
            return []
        try:
            self.sounds.play("slot")
        except Exception:
            pass
        for p in paths:
            self.log_line(T("Screenshot saved") + f": {p}")
        return paths

    def open_shot_dir(self):
        d = screenshots.shot_dir(self.store)
        d.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(d)))

    def set_locator(self, text):
        """v0.57.0: one locator for the whole program (Settings, first start, Satellites, TROPO)."""
        import tropo as tropo_mod
        s = str(text or "").strip().upper()
        if not tropo_mod.loc_ok(s) or not self.store:
            return False
        self.store.setValue("locator", s)
        sw = getattr(self, "sat_win", None)
        if sw is not None and sw.loc.text().strip().upper() != s:
            sw.loc.setText(s)
            sw.locator_changed()
        tp = getattr(self, "tropo", None)
        if tp is not None and hasattr(tp, "my_loc") and tp.my_loc.text().strip().upper() != s:
            tp.my_loc.setText(s)
        return True

    def set_qrz(self, text):
        self.qrz = "".join(ch for ch in str(text).upper() if ch.isalnum() or ch == "/")[:12]
        self.qrz_label.setText(self.qrz)
        self.qrz_label.setVisible(bool(self.qrz))
        self.setWindowTitle(f"{APP_TITLE} — " + (f"{self.qrz} — " if self.qrz else "") + f"v{EDITION_VERSION} — TX")
        if self.store:
            self.store.setValue("qrz", self.qrz)

    # --- boards on the USB ports (recognised by MAC, never opened except by "Identify") ----------------
    def board_port(self):
        """COM port of the selected board, or None when it is not connected (or not yet identified)."""
        if self.board == "pluto":
            return self.pluto_uri() if getattr(self, "pluto_found", None) else None
        if self.board == "plutoplus":                     # v0.72.0
            f = getattr(self, "plus_found", None)
            return pluto_plus.uri_of(self.store) if (f and not f["same"]) or self.plus_in_use() else None
        if self.board == "hackrf":
            return "hackrf" if getattr(self, "hackrf_found", False) else None
        p = boards.port_of(self.ports, self.board)
        return p.device if p else None

    def refresh_boards(self, force=False):
        known = boards.load_known(self.store)
        ports = boards.scan(known)
        try:
            rxp = receivers_present()
        except Exception:
            rxp = {"rtl": True, "sdrplay": True, "hackrf": True}         # unknown: never shown as absent
        rx_src = self.rx_panel.source.currentData() if hasattr(self, "rx_panel") else ""
        found = getattr(self, "pluto_found", None)
        plus = getattr(self, "plus_found", None)          # v0.64.0
        plus_ok = bool(plus and not plus["same"]) or (hasattr(self, "plus_timer") and self.plus_in_use())
        link = "" if not found else "USB" if rxp.get("pluto_usb") or self.pluto_uri().lower().startswith("usb:") else "LAN"
        sig = tuple((p.device, p.key, p.chip) for p in ports) + (bool(found), link, plus_ok, bool(plus), tuple(sorted(rxp.items())), rx_src,
                                                                 self.board)
        if not force and sig == getattr(self, "_ports_sig", None):
            return
        self._ports_sig, self.ports = sig, ports
        import hackrf
        hk, hk_lib = bool(rxp.get("hackrf")), hackrf.library_found()
        self.hackrf_found = hk and hk_lib
        for b in self.board_keys.buttons():
            if b.board == "hackrf":
                b.set_state(("✓" if hk_lib else T("driver?")) if hk else "—", absent=not self.hackrf_found,
                            tip=T("TX with") + " " + T(BOARD_LABELS["hackrf"]) + " — DATV · " +
                            T("CW and SSTV from the Tools menu") + " — " +
                            (T("connected") if hk else T("not connected")) + ("" if hk_lib else " · libhackrf: sdr/hackrf"))
                continue
            if b.board == "plutoplus":                    # v0.72.0
                ok = pluto_plus.tx_enabled(self.store)
                b.set_state(("✓ LAN" if ok else "TX OFF") if plus_ok else "—", absent=not (plus_ok and ok),
                            tip=T("TX with") + " PLUTO+ — " + (T("not connected") if not plus_ok else
                            f"{T('attenuation')} {pluto_plus.tx_level(self.store):.0f} dB" if ok else
                            T("PLUTO+: the transmission is off (Settings > PLUTO+ > Transmission)")))
                continue
            if b.board == "pluto":
                b.set_state("✓ " + link if found else "—", absent=not found,
                            tip=T("TX with") + " " + T(BOARD_LABELS["pluto"]) + " — " +
                            (f"{self.pluto_uri()} · {found[0]} · fw {found[2]}" if found
                             else T("not connected") + f" ({self.pluto_uri()})"))
                continue
            p = boards.port_of(ports, b.board)
            busy = p is not None and rx_src == "esp32c5" and b.board == "esp32c5"
            b.set_state(p.device if p else "—", absent=p is None, busy=busy,
                        tip=T("TX with") + " " + T(BOARD_LABELS[b.board]) + " — " +
                        (f"{p.device} ({p.serial})" if p else T("not connected")))
        sdrplay_ok = rxp.get("sdrplay") and __import__("rx_iq").sdrplay_api_installed()
        rx_state = {
            "rtl": ("✓" if rxp.get("rtl") else "—", not rxp.get("rtl"),
                    "RTL-SDR (RTL2832U) — " + T("receiver through the LNB (LNB LO in Settings)")),
            "pluto": ((link + " +TX" if self.board == "pluto" else "✓ " + link) if found else "—", not found,
                      T(BOARD_LABELS["pluto"]) + " — " + T("it can receive while it transmits (full duplex)") +
                      (f"\n{found[0]} · {self.pluto_uri()}" if found else "")),
            "plutoplus": ("✓ LAN" if plus_ok else "—", not plus_ok,
                          "PLUTO+ — " + (f"{plus['model']} · fw {plus['fw']} · {pluto_plus.uri_of(self.store)} · " +
                                         T("it can receive while it transmits (full duplex)") if plus_ok and plus else
                                         T("not connected") + " · " + T("Settings > PLUTO+"))),
            "sdrplay": (("✓" if sdrplay_ok else T("API?")) if rxp.get("sdrplay") else "—",
                        not sdrplay_ok, "SDRplay RSP — " + (T("through the SDRplay API 3.x") if sdrplay_ok else T(__import__("rx_iq").SDRPLAY_NEEDS_API))),
            "hackrf": (("✓" if hk_lib else T("driver?")) if hk else "—", not self.hackrf_found,
                       "HackRF One — " + T("receiver 1-6000 MHz, through the LNB (LNB LO in Settings)")),
            "sim": ("—", False, T("Simulation DVB-S2 (no RF)")),
        }
        for b in self.rx_keys.buttons():
            status, absent, tip = rx_state[b.source]
            b.set_state(status, absent=absent, tip=T("RX with") + " " + tip)
            b.setChecked(b.source == rx_src)
        unknown = [p for p in ports if p.chip is None]
        self.ports_button.setText(f"🔌 {len(unknown)} ?" if unknown else "🔌")
        self.ports_button.setProperty("attention", bool(unknown))
        self.ports_button.style().unpolish(self.ports_button)
        self.ports_button.style().polish(self.ports_button)
        self.ports_button.setToolTip(T("USB boards: identify an unknown board, assign it, refresh"))
        if self.controller.state == "idle":
            self.set_value("port", self.board_port() or "")
        tx = self.board_port()
        c5 = next((p.device for p in ports if p.chip == "esp32c5" and p.device != tx), None)
        self.rx_panel.set_esp_port(c5)

    def choose_rx(self, key):
        """RX tile: the receiver of the RX monitor. While receiving: restart on it (SWAP on) or stop the RX."""
        i = self.rx_panel.source.findData(key)
        if i >= 0 and self.rx_panel.running() and i != self.rx_panel.source.currentIndex() and                 not self.flag("rx_hot_swap", True):
            self.rx_panel.run_button.setChecked(False)
            self.log_line(T("RX stopped: new receiver chosen (SWAP off)"))
        if i >= 0:
            self.rx_panel.source.setCurrentIndex(i)
        self.follow_rx_tile(key, log=True)
        self.refresh_boards(force=True)

    # --- v0.67.0 (the user, 31/12): speed of the spectrum, 2 to 10 per second, lowered while the PC is overloaded ---
    def build_rate_menu(self):
        def saved(key, default):
            return str(self.store.value(key, default) if self.store else default)
        try:
            wanted = int(saved("spectrum_rate", spectrum_rate.DEFAULT))
        except ValueError:
            wanted = spectrum_rate.DEFAULT
        self.rate_gov = spectrum_rate.Governor(wanted, saved("spectrum_adapt", "true").lower() == "true")
        self.rate_menu = self.view_menu.addMenu(T("Spectrum and waterfall speed"))
        group = W.QActionGroup(self)
        for r in spectrum_rate.CHOICES:
            a = self.rate_menu.addAction(T("{n} times per second").format(n=r) +
                                         (" · " + T("standard") if r == spectrum_rate.DEFAULT else ""))
            a.setCheckable(True)
            a.setChecked(r == self.rate_gov.wanted)
            a.setData(r)
            group.addAction(a)
        group.triggered.connect(lambda a: self.set_spectrum_rate(a.data()))
        self.rate_menu.addSeparator()
        self.rate_adapt = self.rate_menu.addAction(T("Lower it by itself when the PC is overloaded"))
        self.rate_adapt.setCheckable(True)
        self.rate_adapt.setChecked(self.rate_gov.adapt)
        self.rate_adapt.toggled.connect(self.set_spectrum_adapt)
        self._lag_t, self._lag, self._lag_n = None, 0.0, 0
        self.lag_timer = QtCore.QTimer(self)              # how late the GUI is: what the eye sees on a slow PC
        self.lag_timer.setTimerType(QtCore.Qt.PreciseTimer)
        self.lag_timer.setInterval(100)
        self.lag_timer.timeout.connect(self.lag_tick)
        self.lag_timer.start()
        self.apply_spectrum_rate()

    def set_spectrum_rate(self, rate):
        self.rate_gov.set_wanted(int(rate))
        if self.store:
            self.store.setValue("spectrum_rate", self.rate_gov.wanted)
        self.apply_spectrum_rate()

    def set_spectrum_adapt(self, on):
        self.rate_gov.adapt = bool(on)
        self.rate_gov.set_wanted(self.rate_gov.wanted)
        if self.store:
            self.store.setValue("spectrum_adapt", "true" if on else "false")
        self.apply_spectrum_rate()

    def apply_spectrum_rate(self):
        rate = self.rate_gov.rate
        spectrum_rate.apply(rate)
        scroll_meter.LOWERED_FROM = self.rate_gov.wanted if self.rate_gov.lowered else 0
        for name, slowest in (("sdr_timer", 80), ("sweep_timer", 200)):       # they look for a new spectrum more
            t = getattr(self, name, None)                                     # often than it comes
            if t is not None:
                t.setTimerType(QtCore.Qt.PreciseTimer if rate > 4 else QtCore.Qt.CoarseTimer)
                t.setInterval(min(slowest, int(250 / rate) if rate > 4 else slowest))

    def lag_tick(self):
        now = time.monotonic()
        if self._lag_t is not None:
            self._lag += max(0.0, now - self._lag_t - .1)
            self._lag_n += 1
        self._lag_t = now
        if self._lag_n < 10:
            return
        lag, self._lag, self._lag_n = self._lag / self._lag_n, 0.0, 0
        old, gov, g = self.rate_gov.rate, self.rate_gov, self.sysmon.gpu.data or {}
        if gov.step(self.sysmon.cpu_p, g.get("gpu"), lag, now) != old:
            self.apply_spectrum_rate()
            if gov.lowered and not getattr(self, "_rate_logged", False):
                self._rate_logged = True
                self.log_line(T("PC overloaded: spectrum at {n} times per second (chosen: {w})")
                              .format(n=gov.rate, w=gov.wanted))

    def station_speed(self):
        """For the PC data of the station (only with the consent): what the waterfall really does."""
        v = self.rx_band.meter.value() or self.sdr_band.meter.value()
        return {"rate": round(v[0], 1) if v else self.rate_gov.rate, "pct": v[1] if v else None,
                "cpu": round(self.sysmon.cpu_p) if self.sysmon.cpu_p is not None else None}

    def set_scroll_meter(self, on):
        scroll_meter.ON = bool(on)
        if self.store:
            self.store.setValue("scroll_meter", "true" if on else "false")
        self.sdr_band.refresh()
        self.rx_band.update()

    def follow_rx_tile(self, key, log=False):
        """v0.45.3: the RX tile is the receiver of the mode in use too (RX DSP MONITOR of TELEMETRY / CW / VOICE, SSTV
        RX of SSTV / SSDV): a reception in progress stops and starts again on the new receiver."""
        import sdr_audio
        if key not in sdr_audio.RECEIVERS:
            return False
        if self.op_mode in op_modes.SDR_MONITOR_MODES and getattr(self, "sat_win", None) is not None:
            m = self.sat_win.mrx
            if m.currentData() != key:
                was = self.sat_win.mon is not None
                m.setCurrentIndex(max(0, m.findData(key)))     # saved; a running monitor reopens on it
                if log and was:
                    self.log_line(T("RX DSP MONITOR moved to {r}").format(r=m.currentText()))
                return True
        if self.op_mode in op_modes.PICTURE_MODES and getattr(self, "sstv_win", None) is not None:
            rx = self.sstv_win.rx
            if rx.receiver.currentData() != key:
                was = rx.start_button.isChecked()
                if was:
                    rx.start_button.setChecked(False)
                rx.receiver.setCurrentIndex(max(0, rx.receiver.findData(key)))
                if was:
                    rx.start_button.setChecked(True)
                    if log:
                        self.log_line(T("SSTV RX moved to {r}").format(r=rx.receiver.currentText()))
                return True
        return False

    def monitor_rx_changed(self):
        """v0.45.3: receiver chosen in the RX DSP MONITOR panel = the RX tile follows (same receiver everywhere)."""
        key = self.sat_win.mrx.currentData()
        if self.op_mode in op_modes.SDR_MONITOR_MODES and self.rx_panel.source.currentData() != key:
            i = self.rx_panel.source.findData(key)
            if i >= 0:
                self.rx_panel.source.setCurrentIndex(i)

    def color_tiles(self):
        c = theme.colors(self.theme_name)
        for group in (getattr(self, "board_keys", None), getattr(self, "rx_keys", None)):
            if group is not None:
                for b in group.buttons():
                    b.set_colors(c)
        for b in getattr(self, "tool_keys", {}).values():        # v0.53.0
            b.set_colors(c)

    def build_ports_menu(self):
        self.refresh_boards(force=True)
        menu = self.ports_menu
        menu.clear()
        idle = self.controller.state == "idle"
        if not self.ports:
            menu.addAction(T("No ESP32 board on USB")).setEnabled(False)
        for p in self.ports:
            name = T(BOARD_LABELS[p.chip]) if p.chip else T("unknown board")
            sub = menu.addMenu(f"{p.device} · {name} · {p.serial or p.description}")
            a = sub.addAction(T("Identify (opens the port: the board restarts)"), lambda d=p.device: self.identify_port(d))
            a.setEnabled(idle)
            sub.addSeparator()
            for chip in boards.CHIPS:
                a = sub.addAction(T("It is the") + " " + T(BOARD_LABELS[chip]), lambda k=p.key, c=chip: self.assign_port(k, c))
                a.setCheckable(True)
                a.setChecked(p.chip == chip)
            if p.chip:
                sub.addAction(T("Forget this board"), lambda k=p.key: self.assign_port(k, None))
        menu.addSeparator()
        menu.addAction(T("Refresh"), lambda: self.refresh_boards(force=True))

    def assign_port(self, key, chip):
        known = boards.load_known(self.store)
        if chip:
            known[key] = chip
        else:
            known.pop(key, None)
        boards.save_known(self.store, known)
        self.refresh_boards(force=True)

    def identify_port(self, device):
        if self.controller.state != "idle":
            return
        W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            chip = boards.identify(device)
        except (SystemExit, Exception) as e:
            chip, error = None, str(e)
        else:
            error = "" if chip else T("unknown chip")
        finally:
            W.QApplication.restoreOverrideCursor()
        p = next((x for x in self.ports if x.device == device), None)
        if chip and p:
            self.assign_port(p.key, chip)
            self.log_line(f"{device}: {T(BOARD_LABELS[chip])} ({p.serial})")
        else:
            self.log_line(f"{device}: {T('not identified')}: {error}")

    def export_settings(self):
        """v0.51.1: every setting (and the TX profile) in one file, to move the station to another PC."""
        import settings_io
        if not self.store:
            return
        self.save_preferences()
        name = f"Pd4Pdx_Desktop_settings_{time.strftime('%Y%m%d')}.json"
        start = os.path.join(str(self.store.value("settings_export_dir", Path.home() / "Documents")), name)
        path, _ = W.QFileDialog.getSaveFileName(self, T("Export settings"), start, "JSON (*.json)")
        if not path:
            return
        try:
            n = settings_io.export_settings(self.store, path, EDITION_VERSION, {"pluto_uri": self.pluto_uri()})
        except OSError as e:
            self.show_error(str(e))
            return
        self.store.setValue("settings_export_dir", os.path.dirname(path))
        self.log_line(f"{T('Settings exported')}: {n} · {path}")
        W.QMessageBox.information(self, T("Export settings"), f"{T('Settings exported')}: {n}\n{path}\n\n" + T(
            "Passwords are not in the file (QRZ.com account and IP cameras stay on this PC)."))

    def import_settings(self):
        import settings_io
        if not self.store:
            return
        path, _ = W.QFileDialog.getOpenFileName(self, T("Import settings"),
                                                str(self.store.value("settings_export_dir", Path.home() / "Documents")),
                                                "JSON (*.json)")
        if not path:
            return
        try:
            doc = settings_io.read_export(path)
        except (OSError, ValueError) as e:
            self.show_error(f"{T('Import settings')}: {e}")
            return
        ask = W.QMessageBox.question(self, T("Import settings"), "\n".join([
            f"{len(doc['settings'])} {T('settings')} · v{doc.get('program', '?')} · {doc.get('saved_utc', '')} UTC",
            "", T("The settings of this PC will be replaced. Window places stay those of this PC."),
            T("They are applied at the next start: restart now?")]),
            W.QMessageBox.Yes | W.QMessageBox.No | W.QMessageBox.Cancel)
        if ask == W.QMessageBox.Cancel:
            return
        try:
            settings_io.queue_import(path)
        except (OSError, ValueError) as e:
            self.show_error(str(e))
            return
        self.log_line(f"{T('Settings imported')}: {path} · {T('applied at the next start')}")
        if ask == W.QMessageBox.Yes:
            self.restart_gui()

    def show_credits(self):
        """v0.57.1: About window with clickable links (IZ7PDX - Pd4Pdx Desktop, SP8ESA), credits and licences."""
        import about_dialog
        d = about_dialog.AboutDialog(f"{APP_TITLE}", EDITION_VERSION,
                                     os.path.join(os.path.dirname(os.path.abspath(__file__)), "pd4pdx_logo.png"), self)
        d.exec()

    def flag(self, key, default):
        return str(self.store.value(key, default)).lower() == "true" if self.store not in (None, False) else default

    def set_board(self, board):
        board = board if board in BOARD_BANDS else "esp32c3"
        old = getattr(self, "board", None)
        on_air = hasattr(self, "controller") and self.controller.state in ("starting", "running")
        if on_air and board != old:
            if not self.flag("tx_hot_swap", False):              # change refused while on air (Settings / SWAP key)
                for b in self.board_keys.buttons():
                    b.setChecked(b.board == old)
                self.log_line(T("On air: PTT STOP before changing board (or turn on SWAP: stop and restart on the new board)"))
                return
            self._swap_restart = True                              # stop on A, start on B when A is idle
            self.stop_transmission()
        if hasattr(self, "widgets") and old and old != board and self.store:
            self.store.setValue(f"level_db_{old}", self.widgets["level_db"].value())   # TX level of each board
        self.board = board
        if old != board and hasattr(self, "rx_panel") and self.op_mode != op_modes.DATV_TROPO:
            self.narrow_pluto_rx()                        # (v0.75.1: on the terrestrial bands only at the PTT)
        if hasattr(self, "board_keys"):
            for b in self.board_keys.buttons():
                b.setChecked(b.board == self.board)
        self.apply_board()
        if self.store:
            self.store.setValue("board", self.board)
            saved = self.store.value(f"level_db_{self.board}", None)
            if saved is not None and old != self.board and hasattr(self, "widgets"):
                try:
                    self.widgets["level_db"].setValue(float(saved))
                except (TypeError, ValueError):
                    pass
        if hasattr(self, "ports_button"):
            self.refresh_boards(force=True)

    # --- v0.48.1: the S3 / C5 need the Pd4Pdx Desktop firmware: asked when the user clicks their tile -------------
    def check_board_firmware(self, chip):
        import board_fw
        if chip not in board_fw.REPOS or getattr(self, "_fw_thread", None) is not None:
            return
        on_air = hasattr(self, "controller") and self.controller.state in ("starting", "running")
        if on_air:
            return
        p = boards.port_of(getattr(self, "ports", []), chip)
        if p is None:
            return
        try:
            done = set(json.loads(self.store.value("board_fw_ok", "[]") or "[]")) if self.store else set()
        except (TypeError, ValueError):
            done = set()
        if p.key in done:                      # already found with our firmware: no new reset of the board
            return
        self.log_line(T("Checking the firmware of the board…") + f" {p.device}")
        box = {}

        def work():
            box["r"] = board_fw.probe(p.device, chip)
        self._fw_thread = threading.Thread(target=work, daemon=True)
        self._fw_thread.start()

        def poll():
            if self._fw_thread.is_alive():
                QtCore.QTimer.singleShot(200, poll)
                return
            self._fw_thread = None
            status, detail = box.get("r", ("busy", "?"))
            if status == "ok":
                done.add(p.key)
                if self.store:
                    self.store.setValue("board_fw_ok", json.dumps(sorted(done)))
                self.log_line(T("Pd4Pdx Desktop firmware found") + f": {board_fw.LABELS[chip]} {p.device}")
                return
            text = board_fw.advice(chip, status, detail, p.device)
            self.log_line(text)
            self.firmware_warning(chip, text)
        QtCore.QTimer.singleShot(200, poll)

    def tx_refused(self, text):
        """v0.77.0: PTT with an ESP32 tile outside DVB-S2. One message at a time, the program goes on behind it."""
        self.log_line(text.replace("\n\n", " "))
        old = getattr(self, "refused_box", None)
        if old is not None and alive(old) and old.isVisible():
            old.raise_()
            return
        box = self.refused_box = W.QMessageBox(W.QMessageBox.Critical, T("PTT not possible"), text, W.QMessageBox.Close, self)
        box.setModal(False)
        box.show()

    def firmware_warning(self, chip, text):
        import board_fw
        repo = board_fw.REPOS.get(chip, "")
        box = W.QMessageBox(W.QMessageBox.Warning, T("Board firmware"),
                            f"{text}\n\n{T('Firmware of this program')}: {board_fw.FOLDERS.get(chip, '')}/ "
                            f"(README, section ESP32 boards)\n{T('RF modulator')}: {repo}", W.QMessageBox.Close, self)
        web = box.addButton(T("Open the web installer"), W.QMessageBox.ActionRole)
        box.exec()
        if box.clickedButton() is web:                  # v0.49.1: Chrome / Edge, the page warns: not the beacon
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(board_fw.INSTALLER))

    def follow_frequency(self):
        if getattr(self, "split_bands", False):       # v0.47.3: TX on another band than the RX: the view stays
            return
        view = view_for_frequency(self.widgets["freq"].value(), self.spectrum_view)
        if view and view != self.spectrum_view:
            self.set_spectrum(view)

    # --- v0.47.3: the DATV TX follows the band; split / cross band from the displays ---------------------------------
    def zoom_targets(self):
        """v0.56.0: (key, name, widget) of every window / panel whose text size can be changed now."""
        import op_modes as OM
        import text_zoom
        import window_tools
        out = []
        if self.centralWidget() is not None and self.centralWidget().isVisible():
            out.append(("main_central", T("DATV panel (TX · source)"), self.centralWidget()))
        page = self.mode_stack.currentWidget() if hasattr(self, "mode_stack") else None
        if page is not None and self.mode_dock.isVisible():
            out.append(("mode_" + self.op_mode, T(OM.LABELS.get(self.op_mode, self.op_mode)), page))
        for d in (getattr(self, "sdr_dock", None), getattr(self, "preview_dock", None), self.log_dock):
            if d is not None and d.isVisible() and d.widget() is not None:
                out.append((d.objectName(), T(text_zoom.NAMES.get(d.objectName(), d.windowTitle())), d.widget()))
        for w in window_tools.module_windows(self):
            if w.isVisible():
                out.append((window_tools.window_key(w), w.windowTitle().replace("Pd4Pdx Desktop", "").strip(" ·—")
                            or window_tools.window_key(w), w))
        for w in W.QApplication.topLevelWidgets():        # v0.65.2: Settings, Frequency alignment ...
            if isinstance(w, W.QDialog) and w.isVisible() and self.zoom_target(w):
                out.append((self.zoom_target(w)[0], w.windowTitle(), w))
        return out

    def zoom_target(self, w):
        """v0.56.0: the zoom a widget belongs to: (key, target) or None."""
        import window_tools
        while w is not None:
            if isinstance(w, W.QDockWidget) and w.parent() is self:
                if w is getattr(self, "mode_dock", None):
                    page = self.mode_stack.currentWidget()
                    return ("mode_" + self.op_mode, page) if page is not None else None
                if w.objectName() == "topDock" or w.widget() is None:
                    return None
                return w.objectName(), w.widget()
            if w is self.centralWidget():
                return "main_central", w
            if w is self:
                return None
            if w.isWindow():
                if w.objectName() == "settingsDialog":       # v0.61.0 (the user): Ctrl +/- in SETUP too
                    return "settings", w
                if isinstance(w, (W.QMenu, W.QMessageBox, W.QFileDialog)) or w.windowType() == QtCore.Qt.Popup:
                    return None
                if type(w) is W.QDialog:                     # v0.65.2: the small dialogs share one size
                    return "dialogs", w
                return window_tools.window_key(w), w
            w = w.parentWidget()
        return None

    def fill_zoom_menu(self):
        m = self.zoom_menu
        m.clear()
        tz = self.text_zoom
        hint = m.addAction(T("Ctrl + / Ctrl - / Ctrl 0 on the window or panel under the mouse"))
        hint.setEnabled(False)
        for key, name, widget in self.zoom_targets():
            sub = m.addMenu(f"{name} · {tz.get(key)} %")
            for label, d in ((T("Larger") + "  A+", 1), (T("Smaller") + "  A−", -1), (T("Normal (100 %)"), 0)):
                sub.addAction(label, lambda k=key, t=widget, d=d: tz.step(k, d, t))
        m.addSeparator()
        m.addAction(T("All windows and panels back to 100 %"),
                    lambda: tz.reset_all([(k, t) for k, _n, t in self.zoom_targets()]))

    DATV_TX_DEFAULT = {"qo100": 2403.75, "4m": 70.25, "2m": 144.65, "70cm": 434.5, "23cm": 1255.0, "13cm": 2375.0,
                       "9cm": 3405.0, "6cm": 5750.0, "3cm": 10400.0}

    def apply_band3cm(self, log=False):
        """v0.56.0: 3 cm TX mode from the Settings into harmonic.CFG (used by every SDR sender)."""
        import harmonic
        mode = str(self.store.value("band3cm_mode", "harmonic3")) if self.store else "harmonic3"
        harmonic.CFG["mode"] = mode if mode in ("harmonic3", "fundamental") else "harmonic3"
        if hasattr(self, "band_selector"):
            self.band_selector._sig = None
            self.band_selector.update()
            for k in self.band_selector.keys.values():
                k.update()
        if log:
            self.log_line(T("3 cm band: TX on the 3rd harmonic (band-pass filter required)")
                          if harmonic.CFG["mode"] == "harmonic3" else
                          T("3 cm band: TX in fundamental (needs an SDR reaching 10 GHz; LMX2595 = CW carrier only)"))

    def tx_range(self, view):
        return band_views.VIEW_RANGE.get(view)        # qo100 = the WB uplink 2401-2410

    def tx_fits(self, f, view):
        rng = self.tx_range(view)
        if rng is None or not rng[0] <= f <= rng[1]:
            return False
        if view == "13cm" and self.op_mode == op_modes.DATV_TROPO and 2400.0 <= f <= 2410.0:
            return False                              # the QO-100 uplink is not a terrestrial 13 cm channel
        return True

    def remember_tx_freq(self, view=None):
        view = view or self.spectrum_view
        if not self.store or self.op_mode not in op_modes.DATV_MODES:
            return
        f = self.widgets["freq"].value()
        if self.tx_fits(f, view):
            self.store.setValue("tx_freq_" + view, f)

    def fit_tx_freq(self, view=None):
        """27/12 (the user): in DATV TROPO the TX stayed on the previous band after a band key (only 13/6 cm went
        to the beacon). Now the DATV TX goes to the last frequency used on that band, else the beacon / a default."""
        view = view or self.spectrum_view
        if self.op_mode not in op_modes.DATV_MODES or self.tx_range(view) is None:
            return
        f = self.widgets["freq"].value()
        if self.tx_fits(f, view):
            return
        try:
            last = float(self.store.value("tx_freq_" + view, 0) or 0) if self.store else 0.0
        except (TypeError, ValueError):
            last = 0.0
        lo, hi = self.tx_range(view)
        new = next(c for c in (last, VIEW_BEACON.get(view, 0.0), self.DATV_TX_DEFAULT.get(view, 0.0), (lo + hi) / 2)
                   if c and self.tx_fits(c, view))
        self.widgets["freq"].setValue(new)
        if not any(a <= new <= b for a, b in BOARD_BANDS[self.board]):
            self.log_line(T("TX {f:.3f} MHz: the chosen TX board does not transmit DATV on this band").format(f=new))

    def band_menu(self, side):
        """Click on TX / RX of a display: the band of that side only (SPLIT / CROSS BAND; SYNC goes off)."""
        rx_kind = self.rx_panel.source.currentData() if hasattr(self.rx_panel, "source") else "rtl"
        if self.op_mode == op_modes.DATV_QO100:
            views = ("qo100",)
        elif self.op_mode == op_modes.DATV_TROPO:
            views = op_modes.TROPO_VIEWS
        else:
            views = tuple(v for v in band_views.BAND_ORDER + band_views.HF_ORDER if op_modes.allows(self.op_mode, v))
        menu = W.QMenu(self)
        menu.addSection(T("TX band") if side == "tx" else T("RX band"))
        for v in views:
            rx_ok, tx_ok = band_views.band_access(v, rx_kind, self.board, *self.access_now())
            a = menu.addAction(band_views.BAND_KEYS[v])
            a.setEnabled(tx_ok if side == "tx" else rx_ok)
            a.triggered.connect(lambda _c=False, v=v: self.choose_side_band(side, v))
        disp = self.tx_display if side == "tx" else self.rx_display
        self.popup_menu(menu, disp.mapToGlobal(QtCore.QPoint(8, disp.height())))

    def popup_menu(self, menu, pos):              # replaced by the tests (a real menu waits for the mouse)
        menu.exec(pos)

    def choose_side_band(self, side, view):
        if self.tx_on_air() and side == "tx":
            self.log_line(T("Band not changed: {w} is on the air (PTT STOP first)").format(w=self.tx_on_air()))
            self.sounds.play("unlock")
            return
        rng = band_views.VIEW_RANGE.get(view)
        if self.op_mode in op_modes.DATV_MODES:
            if side == "tx":
                self.remember_tx_freq()
                self.split_bands = True
                self.fit_tx_freq(view)
            else:
                self.split_bands = True
                self.set_spectrum(view)                 # the view (and the RX field in TROPO) follows the RX
        else:
            if side == "tx":
                mark = dict((lbl, f) for f, lbl in band_views.VIEWS.get(view, {}).get("markers", ()))
                key = {op_modes.CW: "CW", op_modes.VOICE: "SSB"}.get(self.op_mode, "SSB")
                cur = self.mode_tx_freq()
                if cur is None or rng is None:
                    return
                new = mark.get(key) or mark.get("FM") or (rng[0] + rng[1]) / 2
                self.split_bands = True
                self.display_step("tx", new - cur)
            else:
                self.split_bands = True
                self.set_spectrum(view)
        if self.rx_band.link.isChecked():
            self.rx_band.link.setChecked(False)         # cross band = TX and RX free
        self.update_split_note()
        self.update_displays()

    def mode_tx_freq(self):
        if self.op_mode == op_modes.CW and getattr(self, "cw_win", None) is not None:
            return self.cw_win.freq.value()
        if self.op_mode in op_modes.PICTURE_MODES and getattr(self, "sstv_win", None) is not None:
            return self.sstv_win.tx.up.value()
        if self.op_mode == op_modes.VOICE and getattr(self, "voice", None) is not None:
            return self.voice.tx_freq.value()
        if self.op_mode in op_modes.DATV_MODES:
            return self.widgets["freq"].value()
        return None

    def update_split_note(self):
        tx = self.mode_tx_freq()
        tv = view_for_frequency(tx, self.spectrum_view) if tx else None
        if tv == "qo100" or (tx and 2400.0 <= tx <= 2410.0 and self.spectrum_view in band_views.QO100_VIEWS):
            tv = self.spectrum_view
        split = bool(getattr(self, "split_bands", False) and tv and tv != self.spectrum_view)
        if not split:
            self.split_bands = False
        if hasattr(self, "split_label"):
            self.split_label.setVisible(split)
            if split:
                self.split_label.setText("SPLIT · TX " + band_views.BAND_KEYS.get(tv, "?") +
                                         " · RX " + band_views.BAND_KEYS.get(self.spectrum_view, "?"))

    def set_spectrum(self, view, to_beacon=False):
        """to_beacon (view chosen in the settings): TX on the official beacon of the band, if the board has that band."""
        if hasattr(self, "mode_keys") and view in VIEWS and not op_modes.allows(self.op_mode, view):
            self.set_mode(op_modes.mode_for_view(view, self.op_mode), view=view)   # v0.30.0: the view brings its mode
            return
        self.pan_user_stop = False                        # v0.56.1: a band chosen = the spectrum may start again
        old_view = getattr(self, "spectrum_view", None)
        new_view = view if view in VIEWS else "qo100"
        if old_view and old_view != new_view and hasattr(self, "band_selector"):
            self.band_memory_switch(old_view, new_view)     # v0.60.0: settings of each band
        if old_view and hasattr(self, "widgets") and not getattr(self, "split_bands", False):
            self.remember_tx_freq(old_view)
        self.spectrum_view = view if view in VIEWS else "qo100"
        beacon = VIEW_BEACON.get(self.spectrum_view)
        if to_beacon and beacon and any(a <= beacon <= b for a, b in BOARD_BANDS[self.board]):
            self.widgets["freq"].setValue(beacon)
        self.bandplan.set_view(self.spectrum_view, self.board)
        self.fit_bandplan()
        self.update_rx_band()
        if self.store:
            self.store.setValue("spectrum", self.spectrum_view)
        if not getattr(self, "split_bands", False) and hasattr(self, "widgets"):
            self.fit_tx_freq()                        # v0.47.3: the DATV TX follows the band
        self.apply_click_rules()
        self.fit_rx_freq()
        self.apply_view_layout()
        fx = getattr(self, "ftx", None)
        if fx is not None and self.op_mode == op_modes.FTX and old_view != self.spectrum_view:
            fx.band_changed()                             # v0.62.0: the standard FT8 / FT4 dial of the band

    def apply_view_layout(self):
        """v0.30.0: the panels follow the OPERATING MODE (before v0.30.0 they followed the band view):
        DATV = TX / Source + TX PROGRAM · RX monitor; SSTV / SSDV / CW = their page (+ RF spectrum of the receiver);
        FONIA = RX DSP MONITOR."""
        if not hasattr(self, "mode_dock"):
            return
        mode = self.op_mode
        if mode == getattr(self, "_mode_layout", None):
            return
        prev = getattr(self, "_mode_layout", None)
        self._mode_layout = mode
        self.release_sdr_band()
        central = self.centralWidget()
        if hasattr(self, "preview_action"):
            self.preview_action.setEnabled(mode in op_modes.DATV_MODES)
            self.preview_action.setToolTip("" if mode in op_modes.DATV_MODES else
                                           T("Only in the DATV QO-100 and DATV TROPO modes"))
        if mode in op_modes.DATV_MODES:
            central.show()
            if getattr(self, "_preview_was", True):
                self.preview_dock.show()
                if not getattr(self, "_monitor_sized", False):     # v0.38.5: started in another mode
                    QtCore.QTimer.singleShot(0, self.size_monitor_dock)
            if mode == op_modes.DATV_TROPO:            # v0.31.0: TROPO page (station, rotator, QSO log) below
                self.show_mode_page(mode)
                QtCore.QTimer.singleShot(0, lambda: self.resizeDocks(
                    [self.mode_dock], [max(250, self.mode_stack.currentWidget().sizeHint().height())],
                    QtCore.Qt.Vertical))
            else:
                self.mode_dock.hide()
            if not getattr(self, "module_owner", None):
                self.sdr_dock.hide()
            return
        if prev is None or prev in op_modes.DATV_MODES:
            self._preview_was = prev is None or not self.preview_dock.isHidden()
        central.hide()
        self.preview_dock.hide()
        if mode in op_modes.PICTURE_MODES or mode in op_modes.SDR_MONITOR_MODES:
            self.show_mode_page(mode)
            if mode in op_modes.SDR_MONITOR_MODES:
                self.raw_sdr_dock()                         # CW / FONIA: the RX DSP MONITOR above the mode page
            else:                                           # v0.49.0: SSTV / SSDV have their own spectrum
                self.sdr_dock.hide()
        else:
            self.mode_dock.hide()
            self.raw_sdr_dock()
        w = getattr(self, "sat_win", None)
        if w is not None:                                   # v0.34.0: FONIA settings only in the FONIA mode
            v = getattr(self, "voice", None)
            w.mon_setup = v.apply if (mode == op_modes.VOICE and v is not None) else \
                self.ftx_monitor_setup if mode == op_modes.FTX else None
        QtCore.QTimer.singleShot(0, self.fill_sdr_dock)

    # --- operating modes (v0.30.0) -----------------------------------------------------------------------------------
    def tx_flowing(self):
        """v0.38.1: LIVE on the TX display. DATV: PTT on AND the transport stream really reaching the transmitter
        (the TX spectrum of tx_dvbs is made from the symbols sent to the board / the Pluto samples: data in the last
        2 s). The other modes: their transmitter on the air."""
        op = getattr(self, "op_mode", op_modes.DATV_QO100)
        if op in op_modes.DATV_MODES:
            if self.controller.state != "running":
                return False
            sp = getattr(getattr(self, "preview", None), "spectrum", None)
            return bool(sp is not None and sp.live and sp.msg and time.time() - sp.t < 2.0)
        return False        # v0.38.4 (the user): LIVE only for the video modes (DVB-S2, later DVB-T2), not narrow

    def tx_on_air(self):
        """Something of ours is transmitting (DATV, SSTV / SSDV, CW): '' = nothing, else what."""
        if self.cal_busy() and getattr(self.cal_win.job, "on_air", False):
            return T("Frequency alignment")
        if self.controller.state != "idle":
            return "DATV"
        win = getattr(self, "sstv_win", None)
        if win is not None and (win.tx.player.playing() or (win.tx.sender is not None and win.tx.sender.running)):
            return "SSTV / SSDV"
        if win is not None and getattr(getattr(win.tx, "playlist", None), "auto_on", False):
            return "SSTV AUTO"                               # v0.49.0: between two pictures of the TX AUTO
        cw = getattr(self, "cw_win", None)
        if cw is not None and (cw.keyer is not None or cw.sender is not None or cw.tune_button.isChecked()):
            return "CW"
        v = getattr(self, "voice", None)
        if v is not None and v.on_air():                  # v0.35.0
            return "VOICE"
        fx = getattr(self, "ftx", None)
        if fx is not None and fx.on_air():                # v0.62.0
            return self.ftx.proto()
        tl = getattr(self, "tlm", None)
        if tl is not None and getattr(tl, "digi_tx", None) is not None and tl.digi_tx.busy():
            return "APRS DIGI"                            # v0.51.0
        return ""

    # --- v0.60.0 (phase E): HF / MF / LF / VLF quick key and memory of the settings of each band --------------------
    def band_env_changed(self, env):
        """HF key (or F9): the last band used in that environment (40 m / 2 m the first time), if reachable."""
        st = self.store
        want = str(st.value("hf_last_view" if env == "hf" else "vhf_last_view",
                            "40m" if env == "hf" else "2m")) if st else ("40m" if env == "hf" else "2m")
        order = band_views.HF_ORDER if env == "hf" else band_views.BAND_ORDER
        keys = self.band_selector.keys
        if want not in order or not keys[want].usable():
            want = next((v for v in order if keys[v].usable()), None)
        if want is None:
            self.log_line(T("No chosen receiver reaches the HF / MF / LF / VLF bands: SDRplay (from 1 kHz) or "
                            "HackRF (from 1 MHz)") if env == "hf" else T("No chosen receiver reaches these bands"))
            return
        if want != self.spectrum_view:
            self.choose_band(want)

    def band_memory_switch(self, old_view, new_view):
        """Save the settings of the band left, bring back those of the new band (RX tile, TX board, SDR gains and
        antenna, PTT relay). Never while transmitting."""
        import band_memory
        st = self.store
        if not band_memory.enabled(st):
            return
        if new_view in band_views.HF_ORDER:
            st.setValue("hf_last_view", new_view)
        else:
            st.setValue("vhf_last_view", new_view)
        if self.tx_on_air():
            self.log_line(T("Band memory: not changed while {w} is on the air").format(w=self.tx_on_air()))
            return
        band_memory.save(st, old_view)
        ch = band_memory.changes(st, band_memory.load(st, new_view))
        if not ch:
            return
        rx = ch.pop("rx_source", None)
        board = ch.pop("board", None)
        for k, v in ch.items():
            st.setValue(k, v)
        done = dict(ch)
        if rx and rx != self.rx_panel.source.currentData():
            tile = next((b for b in self.rx_keys.buttons() if b.source == rx), None)
            if tile is not None and not tile.absent:
                self.choose_rx(rx)
                done["rx_source"] = rx
        if board and board != getattr(self, "board", None):
            tile = next((b for b in self.board_keys.buttons() if b.board == board), None)
            if tile is not None and not tile.absent:
                self.set_board(board)
                done["board"] = board
        if any(k in ch for k in band_memory.RELAY_KEYS):
            self.relay_apply()
        if done:
            self.log_line(T("Band {b}: its settings are back").format(b=band_views.BAND_KEYS.get(new_view, new_view))
                          + f" ({band_memory.describe(done)})")

    def choose_band(self, view):
        """A band key: the view, and the mode that works there (DATV QO-100 for the WB, FONIA for the NB from DATV...)."""
        mode = op_modes.mode_for_view(view, self.op_mode)
        if mode != self.op_mode:
            self.split_bands = False
            if not self.set_mode(mode, view=view):
                self.band_selector.set_current(self.spectrum_view) if hasattr(self.band_selector, "set_current") \
                    else None
                self.update_split_note()
                return
            self.update_split_note()
            QtCore.QTimer.singleShot(0, lambda: self.band_rx_start(view))
            return
        self.split_bands = False                      # v0.47.3: a band key = TX and RX on that band
        self.set_spectrum(view)
        self.update_split_note()
        QtCore.QTimer.singleShot(0, lambda: self.band_rx_start(view))

    def band_rx_center(self, view):
        """v0.52.0: the RX frequency a band key starts on: the centre of the band (downlink for QO-100). The WB in
        DVB-S2: the A71A beacon (the centre of the transponder is a free channel, the DATV RX would find nothing)."""
        if view == "qo100nb":
            return 10489.75
        if view == "qo100":
            return 10491.5 if self.op_mode in op_modes.DATV_MODES else 10495.0
        low, high = band_views.VIEW_RANGE.get(view, (None, None))
        if low is None:
            return None
        return round((low + high) / 2, 4)

    def band_last_freq(self, view):
        """v0.61.0: the last frequency used on a band (narrow modes, kept between sessions), None = never used."""
        if not self.store:
            return None
        try:
            f = float(self.store.value(f"band_last_{view}", 0) or 0)
        except (TypeError, ValueError):
            return None
        low, high = band_views.VIEW_RANGE.get(view, (None, None))
        return f if low is not None and low <= f <= high else None

    def remember_band_freq(self):
        """v0.61.0: the RX DSP MONITOR frequency of a direct band = the start of that band next time."""
        mon = self.monitor_sdr()
        view = getattr(self, "spectrum_view", None)
        if mon is None or not self.store or view in band_views.QO100_VIEWS or view not in band_views.VIEW_RANGE:
            return
        low, high = band_views.VIEW_RANGE[view]
        dial = getattr(mon, "dial", None)
        if dial is not None and low <= dial <= high and abs(dial - (self.band_last_freq(view) or -1)) > 1e-7:
            self.store.setValue(f"band_last_{view}", round(dial, 6))

    def band_rx_start(self, view):
        """v0.52.0 (the user, 29/12): a band key starts the receiver of the mode at the centre of the band.
        TELEMETRY: its decoder needs a source chosen in its page, so not started here."""
        if view != self.spectrum_view or self.op_mode == op_modes.TLM:
            return
        if self.op_mode == op_modes.FTX:                  # v0.62.0: the standard FT8 / FT4 dial of the band
            if getattr(self, "ftx", None) is None:
                self.show_mode_page(op_modes.FTX)
            self.ftx.to_standard(retune=False)
            if self.ftx.running():
                self.ftx.tune()
            else:
                self.ftx.start_btn.setChecked(True)
            self.update_displays()
            return
        f = self.band_rx_center(view)
        if f is None:
            return
        if self.op_mode not in op_modes.DATV_MODES and view not in band_views.QO100_VIEWS:
            f = self.band_last_freq(view) or f       # v0.61.0: the last one used there, the centre the first time
        if self.op_mode in op_modes.DATV_MODES:
            rx = self.rx_panel
            sr = 1500000 if view == "qo100" else int(rx.sr.currentData() or 333000)   # A71A = 1500 kS
            rx.tune(f, sr, start=True)
        elif view in ("qo100", "qo100nb"):
            self.listen_nb(f)
        else:
            self.listen_band(f)
        if self.op_mode == op_modes.CW and self.mode_rx_running(False):
            self.mode_rx_start(True)                      # + the CW decoder on the monitor audio
        self.update_displays()

    def set_mode(self, mode, view=None):
        """Change the OPERATING MODE: the reception of the old mode stops; refused while something transmits."""
        if mode not in op_modes.KEYS:
            return False
        if mode == self.op_mode:
            if view and view != self.spectrum_view:
                self.set_spectrum(view)
            if mode in op_modes.PICTURE_MODES and view is None and self.sstv_detached() and \
                    getattr(self, "sstv_win", None) is not None and self.sstv_win.isWindow():
                self.show_sstv_full()                     # v0.36.0: the key brings the closed window back
            if mode == op_modes.TLM and view is None and getattr(self, "tlm_page", None) is not None \
                    and self.tlm_detached():
                self.show_tlm_full()                      # v0.39.0: same for MISSION CONTROL
            self.mark_mode()
            return True
        on_air = self.tx_on_air()
        if on_air:
            self.log_line(T("Mode not changed: {w} is on the air (PTT STOP first)").format(w=on_air))
            self.sounds.play("unlock")
            self.mark_mode()
            return False
        old = self.op_mode
        stopped = self.stop_mode_rx(old, mode)
        self.remember_rx_freq(self.rx_panel.freq.value())       # v0.31.0: kept for the return to this mode
        self.op_mode = mode
        self._cw_board_seen = None                          # v0.33.0: entering CW, the TX tile chooses the CW TX
        self._cw_mon_was = False
        if self.store:
            self.store.setValue("op_mode", mode)
        self.rx_panel.direct_rx = mode == op_modes.DATV_TROPO
        view = view if view and op_modes.allows(mode, view) else op_modes.view_for(mode, self.spectrum_view)
        self.mark_mode()
        if view != self.spectrum_view:
            self.set_spectrum(view, to_beacon=mode in op_modes.DATV_MODES and view in ("13cm", "6cm"))
        else:
            self.apply_click_rules()
            if not getattr(self, "split_bands", False):
                self.fit_tx_freq()
        self.fit_rx_freq()
        self.apply_view_layout()
        self.sounds.play("page")
        self.log_line(T("Mode {m}").format(m=T(op_modes.LABELS[mode])) +
                      (" · " + T("stopped: {w}").format(w=", ".join(stopped)) if stopped else ""))
        return True

    def stop_mode_rx(self, old, new):
        """The receivers that do not belong to the new mode stop. Returns what was stopped."""
        out = []
        if new not in op_modes.DATV_MODES or (old in op_modes.DATV_MODES and new != old):
            if self.rx_panel.running():
                self.rx_panel.run_button.setChecked(False)
                out.append("DATV RX")
        win = getattr(self, "sstv_win", None)
        if win is not None and new not in op_modes.PICTURE_MODES and win.rx.start_button.isChecked():
            win.rx.start_button.setChecked(False)
            out.append("SSTV RX")
        w = getattr(self, "sat_win", None)
        if w is not None and w.mon is not None and (new not in op_modes.SDR_MONITOR_MODES or new != old):
            w.close_monitor()
            out.append("RX DSP MONITOR")
        cw = getattr(self, "cw_rx_win", None)
        if cw is not None and new != op_modes.CW and cw.start_button.isChecked():
            cw.start_button.setChecked(False)
            out.append("CW RX")
        tlm = getattr(self, "tlm", None)
        if tlm is not None and new != op_modes.TLM and tlm.running():
            tlm.stop()
            out.append("TELEMETRY")
        if tlm is not None and new != op_modes.TLM and getattr(self, "tlm_win", None) is not None:
            self.tlm_win.hide()                           # v0.39.0: MISSION CONTROL belongs to the TELEMETRY mode
        hs = getattr(self, "hs_win", None)
        if hs is not None and getattr(hs, "sdr", None) is not None:
            hs.stop()
            out.append("HSmodem")
        fx = getattr(self, "ftx", None)
        if fx is not None and new != op_modes.FTX:
            self.ftx_back()
        if fx is not None and new != op_modes.FTX and (fx.running() or fx.enable.isChecked()):
            fx.halt_tx()
            fx.start_btn.setChecked(False)
            out.append(fx.proto())
        return out

    def remember_rx_freq(self, f):
        """v0.31.0: the DATV RX frequency is kept per mode: QO-100 downlink, and per band in TROPO."""
        if not self.store or getattr(self, "_fitting_rx", False):
            return
        if self.op_mode == op_modes.DATV_QO100 and f >= 10489.0:
            self.store.setValue("rx_freq_qo100", f)
        elif self.op_mode == op_modes.DATV_TROPO:
            low, high = band_views.VIEW_RANGE.get(self.spectrum_view, (None, None))
            if low is not None and low <= f <= high:
                self.store.setValue("tropo_rx_" + self.spectrum_view, f)

    def fit_rx_freq(self):
        """v0.31.0: the DATV RX field follows the mode: TROPO = a frequency of the band (no LNB: before, the QO-100
        downlink 10497 stayed there), QO-100 = the last downlink."""
        rp = getattr(self, "rx_panel", None)
        if rp is None:
            return
        f, view = rp.freq.value(), self.spectrum_view

        def stored(key):
            try:
                return float(self.store.value(key, 0) or 0) if self.store else 0.0
            except (TypeError, ValueError):
                return 0.0
        if self.op_mode == op_modes.DATV_TROPO:
            low, high = band_views.VIEW_RANGE.get(view, (None, None))
            if low is None or low <= f <= high:
                return
            try:
                tx = float(self.value("freq"))
            except (TypeError, ValueError):
                tx = 0.0
            cands = (stored("tropo_rx_" + view), tx, VIEW_BEACON.get(view, 0.0), (low + high) / 2)
            new = next(c for c in cands if c and low <= c <= high)
        elif self.op_mode == op_modes.DATV_QO100:
            if f >= 10489.0:
                return
            new = stored("rx_freq_qo100") or 10491.5
        else:
            return
        self._fitting_rx = True
        try:
            rp.freq.setValue(new)
        finally:
            self._fitting_rx = False

    def mode_key_clicked(self, keys):
        """v0.52.0: a MODE key; the DVB-S2 key chooses QO-100 or TROPO from the band in use."""
        if len(keys) > 1:
            if self.op_mode in keys:
                return self.mark_mode()
            return self.set_mode(op_modes.datv_mode_for_view(self.spectrum_view))
        return self.set_mode(keys[0])

    def mark_mode(self):
        keys = getattr(self, "mode_keys", {})
        for b in set(keys.values()):
            b.setChecked(any(k == self.op_mode for k, kb in keys.items() if kb is b))
        notes = {op_modes.DATV_QO100: "", op_modes.DATV_TROPO: T("no LNB: the RX receives the band directly"),
                 op_modes.SSTV: "", op_modes.SSDV: "", op_modes.CW: "",
                 op_modes.VOICE: "", op_modes.TLM: T("receive only")}
        if self.op_mode == op_modes.DATV_TROPO and getattr(self, "spectrum_view", "") == "3cm":
            notes[op_modes.DATV_TROPO] = T("3 cm: RX through the LNB, TX on the 3rd harmonic (band-pass filter!)")
        if hasattr(self, "mode_note"):
            self.mode_note.setText(notes.get(self.op_mode, ""))

    def apply_click_rules(self):
        """DATV: a click on a signal tunes the DATV RX (also in the TROPO bands); other modes: the mode's receiver."""
        datv = self.op_mode in op_modes.DATV_MODES
        self.rx_band.click_datv = datv
        self.bandplan.datv_clicks = datv
        self.fit_bandplan()
        if hasattr(self, "band_room_timer"):
            self.band_room_timer.start()                  # v0.63.0: second spectrum of this mode

    def fit_bandplan(self):
        """v0.56.0 (the user, 29/12: "the APRS / QO-100 reception page in the MAIN WINDOW is very cut, can we move
        the QO-100 picture and the info somewhere else? let's try"): with TELEMETRY in the main window the band plan
        (the QO-100 picture with its notes) folds away: the receive spectrum under it stays, with the same x scale
        (the band plan keeps its width, only its height goes to 0)."""
        if not hasattr(self, "bandplan"):
            return
        fold = self.op_mode == op_modes.TLM and not self.tlm_detached()
        h = (0, 0) if fold else self.bandplan.heights()      # v0.76.0: lower in the terrestrial bands
        if (self.bandplan.minimumHeight(), self.bandplan.maximumHeight()) != h:
            self.bandplan.setMinimumHeight(h[0])
            self.bandplan.setMaximumHeight(h[1])
            if hasattr(self, "top_dock"):
                QtCore.QTimer.singleShot(0, lambda: self.resizeDocks(
                    [self.top_dock], [self.top_dock_height()], QtCore.Qt.Vertical))

    def show_mode_page(self, mode):
        key = "pictures" if mode in op_modes.PICTURE_MODES else "tropo" if mode == op_modes.DATV_TROPO else \
            "voice" if mode == op_modes.VOICE else "tlm" if mode == op_modes.TLM else \
            "ftx" if mode == op_modes.FTX else "cw"
        page = self.mode_pages.get(key)
        if page is None:
            page = self.make_tropo_page() if key == "tropo" else self.make_voice_page() if key == "voice" else \
                self.make_tlm_page() if key == "tlm" else self.make_ftx_page() if key == "ftx" else \
                self.make_mode_page(key)
            self.mode_pages[key] = page
            self.mode_stack.addWidget(page)
        self.mode_stack.setCurrentWidget(page)
        for i in range(self.mode_stack.count()):           # v0.34.0: hidden pages do not size the dock (the CW
            pg = self.mode_stack.widget(i)                  # page kept the FONIA page 700 px tall)
            pol = W.QSizePolicy.Preferred if pg is page else W.QSizePolicy.Ignored
            pg.setSizePolicy(pol, pol)
        self.mode_stack.adjustSize()
        if key == "pictures":
            tabs = self.sstv_win.tabs
            tabs.setCurrentWidget(self.sstv_win.ssdv if mode == op_modes.SSDV else self.sstv_win.rx)
            self.mode_dock.setWindowTitle("SSTV · SSDV")
            if self.sstv_detached():                      # v0.36.0: its own window, maximized
                if page.wins[0].parent() is page.body:
                    page.toggle()
                else:
                    self.show_sstv_full()
                self.mode_dock.hide()
                return
            QtCore.QTimer.singleShot(300, self.mode_page_room)  # v0.56.0: the page takes the room, not the log
        elif key == "tropo":
            self.mode_dock.setWindowTitle("DATV TROPO")
        elif key == "voice":
            self.mode_dock.setWindowTitle(T("VOICE FM·AM·SSB"))
        elif key == "ftx":
            self.mode_dock.setWindowTitle(op_modes.LABELS[op_modes.FTX])
            QtCore.QTimer.singleShot(300, self.mode_page_room)
        elif key == "tlm":
            self.mode_dock.setWindowTitle(T("TELEMETRY"))
            if self.tlm_detached():                       # v0.39.0: MISSION CONTROL window
                self.place_tlm(True)
                self.show_tlm_full()
                self.mode_dock.hide()
                return
            QtCore.QTimer.singleShot(300, self.mode_page_room)  # v0.56.0: MISSION CONTROL takes the room
        else:
            self.mode_dock.setWindowTitle("CW")
        self.mode_dock.show()
        self.mode_dock.raise_()
        self.voice_fit.timer.start(0)

    def mode_page_room(self):
        """v0.56.0: a page of the main window (SSTV, TELEMETRY) gets the height, the log goes to its minimum."""
        if self.mode_dock.isVisible():
            self.resizeDocks([self.mode_dock, self.log_dock],
                             [max(400, self.mode_dock.height() + self.log_dock.height() - 70), 70], QtCore.Qt.Vertical)

    def make_mode_page(self, key):
        """Page = the tool window(s) embedded; 'detach' puts them back in their own window."""
        page = W.QWidget()
        lay = W.QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = W.QHBoxLayout()
        bar.addStretch(1)
        detach = W.QToolButton()
        detach.setText("⧉ " + T("Detach in a window"))
        bar.addWidget(detach)
        lay.addLayout(bar)
        body = W.QSplitter(QtCore.Qt.Horizontal)
        lay.addWidget(body, 1)
        if key == "pictures":
            self.ensure_sstv()
            wins = [self.sstv_win]
        else:
            self.ensure_cw()
            wins = [self.cw_win, self.cw_rx_win]
        for win in wins:
            self.embed(win, body)
        page.wins, page.body = wins, body

        def toggle():
            if wins[0].parent() is body:
                for win in wins:
                    win.setParent(None)
                    win.setWindowFlags(QtCore.Qt.Window)
                    win.resize(1400 if win is getattr(self, "sstv_win", None) else 900, 860 if len(wins) == 1 else 420)
                    if key == "pictures":
                        self.show_sstv_full()
                    else:
                        win.show()
                detach.setText("⤓ " + T("Back in the main window"))
                if key == "pictures" and not self.sstv_detached():
                    self.sstv_sep_action.setChecked(True)   # v0.49.0: detached by hand = remembered
            else:
                for win in wins:
                    self.embed(win, body)
                detach.setText("⧉ " + T("Detach in a window"))
                if key == "pictures" and self.sstv_detached():
                    self.sstv_sep_action.setChecked(False)  # back in the main window = the user's choice
        detach.clicked.connect(toggle)
        page.toggle = toggle
        return page

    # --- v0.36.0: the SSTV / SSDV window on its own, maximized ------------------------------------------------
    def sstv_detached(self):
        """v0.49.0: inside the main window by default (the user detaches it by hand, and that is remembered)."""
        if self.store in (None, False):
            return False
        if self.store.value("sstv_embed_v049", None) is None:   # once: the old default (apart) goes back inside
            self.store.setValue("sstv_embed_v049", "1")
            self.store.setValue("sstv_detached", "false")
        return str(self.store.value("sstv_detached", "false")).lower() == "true"

    def set_sstv_detached(self, on):
        if self.store not in (None, False):
            self.store.setValue("sstv_detached", "true" if on else "false")
        page = getattr(self, "mode_pages", {}).get("pictures")
        if page is None:
            return
        inside = page.wins[0].parent() is page.body
        self.release_sdr_band()
        if on == inside:
            page.toggle()
        if self.op_mode in op_modes.PICTURE_MODES:
            if on:
                self.mode_dock.hide()
            else:
                self.show_mode_page(self.op_mode)
            self.band_room_timer.start()

    def sstv_screen(self):
        """Screen of the SSTV window: the one it was last on, else another screen than the main window's, else
        the same."""
        screens = W.QApplication.screens()
        want = str(self.store.value("sstv_screen", "")) if self.store not in (None, False) else ""
        for s in screens:
            if want and s.name() == want:
                return s
        mine = self.windowHandle().screen() if self.windowHandle() is not None else None
        for s in screens:
            if s is not mine:
                return s
        return mine or W.QApplication.primaryScreen()

    def show_sstv_full(self):
        win = self.sstv_win
        scr = self.sstv_screen()
        if scr is not None:
            win.setGeometry(scr.availableGeometry().adjusted(40, 40, -40, -40))
        win.showMaximized()
        win.raise_()
        win.activateWindow()
        if not getattr(win, "_screen_hook", False) and win.windowHandle() is not None:
            win._screen_hook = True
            win.windowHandle().screenChanged.connect(
                lambda s: self.store not in (None, False) and self.store.setValue("sstv_screen", s.name()))

    def make_voice_page(self):
        """v0.34.0: FONIA page = demodulator FM / AM / USB / LSB, filter, AGC, squelch, step, S-meter of the
        RX DSP MONITOR (which stays above it with its spectrum)."""
        import voice_panel
        self.voice = voice_panel.VoicePanel(self.store, self.ensure_sats, sounds=getattr(self, "sounds", None),
                                            log=self.log_line)
        self.voice.tx_changed.connect(lambda _on: self.update_displays())
        self.voice.dv_call = self.dv_calling              # v0.75.0
        i18n.translate_tree(self.voice)
        self.voice_fit.watch(self.voice)
        return self.voice

    def make_ftx_page(self):
        """v0.62.0: FT8 · FT4 page = decoder of the RX DSP MONITOR audio (USB 3 kHz), QSO, TX."""
        import ftx_panel
        self.ftx = ftx_panel.FtxPanel(self.store, listen=self.ftx_listen, monitor=self.monitor_sdr,
                                      view=lambda: self.spectrum_view, log=self.log_line,
                                      sounds=getattr(self, "sounds", None))
        self.ftx.tx_changed.connect(lambda _on: self.update_displays())
        i18n.translate_tree(self.ftx)
        self.ftx.full_asked.connect(self.ftx_full)        # v0.75.0: the panel sits in a page, or full screen
        page = W.QWidget()
        lay = W.QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        scroll = self.ftx_scroll = W.QScrollArea()        # a low window scrolls instead of growing past the screen
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        scroll.setWidget(self.ftx)
        lay.addWidget(scroll, 1)
        self.ftx_page, self.ftx_win = page, None
        self.ftx_back_btn = W.QPushButton("⤓ " + T("Back in the main window"))
        self.ftx_back_btn.clicked.connect(lambda _c=False: self.ftx_back())
        self.ftx_back_btn.hide()
        lay.addWidget(self.ftx_back_btn, 0, QtCore.Qt.AlignCenter)
        return page

    def ftx_full(self, screen=None):
        """v0.75.0 (the user, 31/12): FT8 / FT4 / FT2 full screen on any monitor. screen None = the one where it is, or
        back in the main window when it is already full screen."""
        import screen_picker
        if self.ftx_win is not None and screen is None:
            return self.ftx_back()
        if self.ftx_win is None:
            screen = screen or screen_picker.window_screen(self)
            win = self.ftx_win = FtxWindow(self.ftx_back)
            win.setWindowTitle("Pd4Pdx Desktop · " + op_modes.LABELS[op_modes.FTX])
            win.layout().addWidget(self.ftx_scroll.takeWidget())
            self.ftx.show()
            self.ftx_back_btn.show()
        screen_picker.move_to(self.ftx_win, screen, "full")

    def ftx_back(self):
        win = getattr(self, "ftx_win", None)
        if win is None:
            return
        self.ftx_win = None
        self.ftx_scroll.setWidget(self.ftx)
        self.ftx.show()
        self.ftx_back_btn.hide()
        win.done = True
        win.close()
        win.deleteLater()

    def dv_calling(self):
        """v0.75.0: the FreeDV calling frequency of the band shown (digital voice)."""
        import rade_dv
        f = rade_dv.CALLING_MHZ.get(self.spectrum_view)
        if f is None:
            self.log_line(T("No FreeDV calling frequency in this band"))
            return
        self.listen_nb(f)

    def ftx_listen(self, mhz):
        """v0.62.0: the RX DSP MONITOR in USB on the FT8 / FT4 dial (QO-100 NB through the LNB)."""
        w = self.ensure_sats()
        lo = float(self.store.value("lnb_lo", 9750.0)) if self.store and mhz > 10000 else 0.0
        if lo == 0.0:
            kind = self.direct_device(mhz - 0.001, mhz + 0.004)
            if kind is None:
                self.log_line(self.out_of_reach(mhz))
                return False
            if w.mrx.currentData() != kind:
                w.mrx.blockSignals(True)
                w.mrx.setCurrentIndex(max(0, w.mrx.findData(kind)))
                w.mrx.blockSignals(False)
        w.listen(mhz, "USB", self.ftx.proto() if getattr(self, "ftx", None) is not None else "FT8", lo)
        return True

    def ftx_monitor_setup(self, mon):
        mon.set_filter(3000, "USB")                       # 200-3000 Hz of audio: the whole FT8 / FT4 sub-band

    def make_tlm_page(self):
        """v0.37.0: TELEMETRY page = UmKA-1 GMSK USP decoder on the RX DSP MONITOR (values, frames, console, picture)."""
        import tlm_panel
        self.tlm = tlm_panel.TelemetryPanel(self.store, self.ensure_sats, log=self.log_line, band_host=self.tlm_listen,
                                            sounds=getattr(self, "sounds", None), view_host=self.tlm_view)
        i18n.translate_tree(self.tlm)
        import mission_control                            # v0.39.0: MISSION CONTROL in its own window
        page = W.QWidget()
        lay = W.QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = W.QHBoxLayout()
        bar.addStretch(1)
        self.tlm_detach = W.QToolButton()
        self.tlm_detach.setText("⧉ " + T("MISSION CONTROL in a separate window"))
        self.tlm_detach.clicked.connect(lambda: self.set_tlm_detached(True))
        bar.addWidget(self.tlm_detach)
        lay.addLayout(bar)
        # v0.56.0: in the main window the panel scrolls instead of pushing the window past the bottom of the screen
        # (MISSION CONTROL needs ~610 px: with the bars above the window grew to 1677-1708 px on a 1440 screen)
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        scroll.setMinimumHeight(160)
        inner = W.QWidget()
        body = W.QVBoxLayout(inner)
        body.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        page.body = body
        self.tlm_page = page
        self.tlm_win = mission_control.MissionControlWindow(self.tlm)
        self.tlm_win.setWindowIcon(self.windowIcon())
        self.tlm_win.back_requested.connect(lambda: self.set_tlm_detached(False))
        i18n.translate_tree(self.tlm_win)
        if not self.tlm_detached():
            self.place_tlm(False)
        return page

    def tlm_detached(self):
        if self.store in (None, False):
            return True
        return str(self.store.value("tlm_detached", "true")).lower() == "true"

    def place_tlm(self, detached):
        """The telemetry panel in the MISSION CONTROL window or in the page of the main window."""
        if detached:
            if self.tlm.parent() is not self.tlm_win:
                self.tlm_win.take(self.tlm)
        else:
            self.tlm_win.hide()
            if self.tlm.parent() is not self.tlm_page.body.parentWidget():
                self.tlm_page.body.addWidget(self.tlm, 1)
                self.tlm.show()

    def set_tlm_detached(self, on):
        if self.store not in (None, False):
            self.store.setValue("tlm_detached", "true" if on else "false")
        if getattr(self, "tlm_page", None) is None:
            return
        self.release_sdr_band()
        self.place_tlm(on)
        if self.op_mode == op_modes.TLM:
            self.show_mode_page(op_modes.TLM)
        self.fit_bandplan()
        self.band_room_timer.start()

    def show_tlm_full(self):
        win = self.tlm_win
        if not win.isVisible():
            scr = self.sstv_screen()
            if scr is not None:
                win.setGeometry(scr.availableGeometry().adjusted(40, 40, -40, -40))
            win.showMaximized()
        win.raise_()
        win.activateWindow()

    def make_tropo_page(self):
        """v0.31.0: DATV TROPO page = correspondent station (locator -> km / AZ), rotator GOTO, QSO and log."""
        import tropo_panel
        self.tropo = tropo_panel.TropoPanel(self.store, rx_info=self.tropo_rx_info, tx_info=self.tropo_tx_info,
                                            rotor_host=self.ensure_sats, log=self.log_line,
                                            sounds=getattr(self, "sounds", None))
        i18n.translate_tree(self.tropo)
        return self.tropo

    def tropo_rx_info(self):
        """What the DATV RX receives now, for the QSO of the TROPO page."""
        rp = self.rx_panel
        out = {"running": bool(rp.running()), "freq": float(rp.freq.value()),
               "sr_ks": int(round(float(rp.sr.currentData() or 0) / 1000)), "lock": False, "mer": None, "modcod": "", "service": ""}
        d = getattr(rp, "demod", None)
        if out["running"] and d is not None:
            import tropo
            info = d.info
            st = dict(info.status)
            if time.time() - info.stamp < 3:
                out["lock"] = st.get("LOCK", 0) >= 1
                if "MER" in st:
                    out["mer"] = float(st["MER"])
                if "MODCOD" in st:
                    out["modcod"] = tropo.modcod_name(st["MODCOD"])
            rinfo = getattr(getattr(d, "relay", None), "info", None)
            if rinfo is not None:
                out["service"] = " · ".join(x for x in (rinfo.name, rinfo.provider) if x)
        return out

    def tropo_tx_info(self):
        try:
            return {"freq": float(self.value("freq"))}
        except (TypeError, ValueError):
            return {"freq": 0.0}

    @staticmethod
    def embed(win, body):
        win.setWindowFlags(QtCore.Qt.Widget)
        body.addWidget(win)
        win.show()

    def raw_sdr_dock(self):
        """The RX DSP MONITOR dock shown without changing the mode."""
        self.ensure_sats()
        self.sdr_dock.show()
        self.sdr_dock.raise_()

    def mode_rx_start(self, on):
        """RX START / RX STOP of the display row: the receiver of the mode."""
        m = self.op_mode
        if m in op_modes.DATV_MODES:
            self.rx_panel.run_button.setChecked(on)
        elif m == op_modes.FTX:                           # v0.62.0
            if getattr(self, "ftx", None) is None:
                self.show_mode_page(op_modes.FTX)
            self.ftx.start_btn.setChecked(on)
            if not on:
                w = getattr(self, "sat_win", None)
                if w is not None and w.mon is not None:
                    w.mstart.setChecked(False)
        elif m == op_modes.TLM:
            if getattr(self, "tlm", None) is None:
                self.show_mode_page(op_modes.TLM)
            if on != self.tlm.running():
                self.tlm.start_btn.setChecked(on)
        elif m in op_modes.PICTURE_MODES:
            rx = self.ensure_sstv().rx
            if on and rx.source.currentData() != "sdr":
                rx.source.setCurrentIndex(max(0, rx.source.findData("sdr")))
            rx.start_button.setChecked(on)
        else:
            w = self.ensure_sats()
            if on and w.mmode.currentData() != "CW" and m == op_modes.CW:
                w.mmode.setCurrentIndex(max(0, w.mmode.findData("CW")))
            w.mstart.setChecked(on)
            if m == op_modes.CW:                          # v0.33.0: the CW decoder on the RX DSP MONITOR audio
                self.ensure_cw()
                dec = self.cw_rx_win
                if on and not dec.start_button.isChecked():
                    dec.source.setCurrentIndex(max(0, dec.source.findData("sdr")))
                    dec.start_button.setChecked(True)
                elif not on and dec.start_button.isChecked():
                    dec.start_button.setChecked(False)
        self.update_displays()

    def mode_ptt(self, _on=False):
        """PTT of the display row: the transmitter of the mode (SSTV / SSDV picture, CW text, DATV)."""
        m = self.op_mode
        if m in op_modes.DATV_MODES:
            return self.ptt_toggle()
        if m in op_modes.PICTURE_MODES:
            tx = self.ensure_sstv().tx
            if self.tx_on_air():
                tx.stop()
            else:
                tx.play()                                 # (Pluto / HackRF: it asks for a confirmation first)
        elif m == op_modes.TLM:
            self.log_line(T("TELEMETRY: receive only, nothing to transmit"))
        elif m == op_modes.FTX:                           # v0.62.0: enable / halt the FT8 / FT4 TX
            if getattr(self, "ftx", None) is None:
                self.show_mode_page(op_modes.FTX)
            self.ftx.ptt()
        elif m == op_modes.CW:
            cw = self.ensure_cw()
            if self.tx_on_air():
                cw.stop()
            else:
                cw.send()
        else:                                              # v0.35.0: voice TX with the microphone
            if getattr(self, "voice", None) is None:
                self.show_mode_page(op_modes.VOICE)
            self.voice.ptt_toggle()
        self.update_displays()

    def fill_sdr_dock(self):
        """NB view: the RX DSP MONITOR takes the height left by the hidden DATV panels (the log keeps its own)."""
        if self.spectrum_only() and self.top_dock.isVisible():     # v0.63.0: the spectrum takes the whole height
            log = self.log_dock.isVisible() and not self.log_dock.isFloating()
            docks = [self.top_dock] + ([self.log_dock] if log else [])
            self.resizeDocks(docks, [self.height(), 70][:len(docks)], QtCore.Qt.Vertical)
            return
        if not ((self.sdr_dock.isVisible() and not self.sdr_dock.isFloating()) or
                (self.mode_dock.isVisible() and not self.mode_dock.isFloating())):
            return
        log_h = self.log_dock.height() if self.log_dock.isVisible() and not self.log_dock.isFloating() else 0
        top_h = self.top_area.sizeHint().height()           # without the central widget the top dock would grow
        free = self.height() - (self.menuBar().height() if self.menuBar().isVisible() else 0) - top_h - log_h - 24
        if free > 120:
            docks, sizes = [self.top_dock], [top_h]
            both = self.sdr_dock.isVisible() and self.mode_dock.isVisible() and not self.mode_dock.isFloating()
            fixed = None                                    # v0.34.0: FONIA page = its own height, the rest
            if both and self.op_mode == op_modes.VOICE and getattr(self, "voice", None) is not None:
                fixed = min(free // 2, self.voice.sizeHint().height() + 40)     # to the RX DSP MONITOR spectrum
            if self.sdr_dock.isVisible() and not self.sdr_dock.isFloating():
                docks.append(self.sdr_dock)
                sizes.append((free - fixed if fixed else int(free * (.26 if self.op_mode == op_modes.FTX else .38))) if both else free)
            if self.mode_dock.isVisible() and not self.mode_dock.isFloating():
                docks.append(self.mode_dock)
                sizes.append(free - (sizes[-1] if both else 0))
            if log_h:
                docks, sizes = docks + [self.log_dock], sizes + [log_h]
            self.resizeDocks(docks, sizes, QtCore.Qt.Vertical)

    # --- memory keys (v0.27.0) ------------------------------------------------------------------------------------
    def mem_context(self):
        """v0.38.1: memories belong to the operating mode + band view in use."""
        op = getattr(self, "op_mode", op_modes.DATV_QO100)
        view = self.spectrum_view
        label = op_modes.LABELS.get(op, op) + " · " + {"qo100": "QO-100 WB", "qo100nb": "QO-100 NB"}.get(view, view)
        return f"{op}:{view}", T(op_modes.LABELS.get(op, op)) + label[len(op_modes.LABELS.get(op, op)):]

    def mem_context_update(self):
        if hasattr(self, "mem_keys"):
            self.mem_keys.set_context(*self.mem_context())

    def mem_snapshot(self):
        op = getattr(self, "op_mode", op_modes.DATV_QO100)
        m = {"view": self.spectrum_view, "op": op}
        if op in op_modes.DATV_MODES:                 # DATV: TX slot and RX of the DVB-S2 receiver
            try:
                m["tx"], m["baud"] = float(self.value("freq")), int(self.value("baud"))
            except (TypeError, ValueError):
                pass
            m["rx"] = self.rx_panel.freq.value()
            m["sr"] = int(self.rx_panel.sr.currentData() or 0)
        sw = getattr(self, "sstv_win", None)
        if op in op_modes.PICTURE_MODES and sw is not None:  # v0.50.1: SSTV / SSDV = the module's own RX and TX
            m["pic"] = {"dial": round(sw.rx.dial.value(), 6), "mode": sw.rx.dmode.currentData(),
                        "lo": sw.rx.lo.value(), "kind": sw.rx.receiver.currentData(),
                        "up": round(sw.tx.up.value(), 6), "side": sw.tx.side.currentText()}
            return m
        w = getattr(self, "sat_win", None)
        if w is not None and w.mon is not None and w.mon_row is not None and \
                (op not in op_modes.DATV_MODES or w.mon_row[0] == "DOWNLINK" or self.spectrum_view == "qo100nb"):
            import sat_track
            mode = w.mmode.currentData()
            # the frequency given to listen() + the clicks on the spectrum, without the Doppler (added again live)
            m["sdr"] = round(sat_track.centre(w.mon_row[3], w.mon_row[4]) + w.manual / 1e6, 6)
            m["mode"] = mode
            m["lo"] = w.mlo.value()
        return m

    def mem_recall(self, m):
        view = m.get("view")
        if view in VIEWS and view != self.spectrum_view:
            self.set_spectrum(view)
        datv = getattr(self, "op_mode", op_modes.DATV_QO100) in op_modes.DATV_MODES
        if m.get("tx") and datv and self.controller.state == "idle":
            self.widgets["freq"].setValue(float(m["tx"]))
            if m.get("baud"):
                self.set_value("baud", int(m["baud"]))
        if m.get("rx") and m.get("sr") and datv and view != "qo100nb":
            self.rx_panel.tune(float(m["rx"]), int(m["sr"]))
        if getattr(self, "op_mode", None) in op_modes.PICTURE_MODES and (m.get("pic") or m.get("sdr")):
            self.mem_recall_picture(m)                    # v0.50.1: one receiver, the SSTV module's
        elif m.get("sdr"):
            f = float(m["sdr"])
            lnb = float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
            lo = lnb if f > 10000 else float(m.get("lo", 0.0) or 0.0)
            self.ensure_sats().listen(f, m.get("mode", "USB"), "QO-100 NB" if f > 10000 else "MEM", lo)
        self.sounds.play("slot")
        self.update_displays()                            # v0.50.1: the displays change at once
        self.log_line(T("Memory recalled") + f": {m.get('name', '')} {m.get('view', '')} " +
                      (f"SDR {float(m['sdr']):.4f} {m.get('mode', '')}" if m.get("sdr") else
                       f"RX {float(m.get('rx', 0)):.4f}"))

    # --- v0.51.0: external PTT relay / sequencer on RTS / DTR ---------------------------------------------------
    def relay_settings(self):
        st = self.store
        g = (lambda k, d: st.value(k, d)) if st else (lambda k, d: d)
        return dict(enabled=str(g("ptt_relay_on", "false")).lower() == "true", port=str(g("ptt_relay_port", "") or ""),
                    line=str(g("ptt_relay_line", "RTS")), invert=str(g("ptt_relay_invert", "false")).lower() == "true",
                    pre_ms=int(g("ptt_relay_pre_ms", 60)), tail_ms=int(g("ptt_relay_tail_ms", 150)))

    def relay_apply(self):
        import ptt_relay
        if self.store is None:                          # tests without settings never open a port
            return
        if self.station_apply():                        # v0.73.0: STATION CONTROL in place of the single relay
            return
        r = ptt_relay.configure(**self.relay_settings())
        if r is not None and r.error:
            self.log_line(T("PTT relay") + f" {r.port}: {r.error}")
        elif r is not None:
            self.log_line(T("PTT relay") + f": {r.port} {r.line}" + (" " + T("inverted") if r.invert else ""))

    # --- v0.73.0: STATION CONTROL (station_ctl.py, station_window.py) --------------------------------------------
    def converters_apply(self, items):
        """v0.76.0: transverters / upconverters / downconverters of the station (converters.py)."""
        import converters
        old = [dict(c) for c in converters.ACTIVE]
        names = converters.apply(items)
        if [dict(c) for c in converters.ACTIVE] == old:
            return
        self.log_line("CONVERTERS: " + (" · ".join(names) or T("none, the SDR works at the antenna frequency")))
        if hasattr(self, "rx_panel"):
            self.rx_panel.live_restart()
        if self.sweep is not None:
            self.stop_scan()
            self.rx_band.scan.setChecked(True)

    def station_apply(self):
        """The relays of the active setup; False = STATION CONTROL is off. Unchanged = nothing moves."""
        import ptt_relay
        import station_ctl
        import station_window
        d = station_ctl.load(station_ctl.file_path(self.store))
        self.converters_apply(d["converters"])
        self.chain_apply(d)
        setup = d["setups"].get(d["active"]) if d["enabled"] else None
        sign = station_ctl.signature(setup, d["boards"]) if setup else None
        self._antennas = (setup or {}).get("auto") or {"on": False, "need": False, "bands": {}}
        self._ant_done = None                            # v0.80.0: the table may have changed
        if ptt_relay.station is not None:
            if sign is not None and sign == getattr(self, "_station_sign", None):
                for o, new in zip(ptt_relay.station.outs, setup["outputs"]):
                    o["name"] = new["name"]
                self.antennas_arm(ptt_relay.station)
                return True
            ptt_relay.station.close()
            ptt_relay.station = None
        self._station_sign = sign
        if setup is None:
            return False
        ptt_relay.configure(False)
        ptt_relay.on_blocked = lambda why: self.log_line("STATION CONTROL: " + T("the TX does not start") + f" · {station_window.error_text(why)}")
        ctl = ptt_relay.station = station_ctl.Controller(setup, d["boards"])
        self.antennas_arm(ctl)
        name = d["active"]

        def work():                                      # a board that is off must not stop the window
            self._station_news = (ctl, name, ctl.start())
        threading.Thread(target=work, daemon=True).start()
        return True

    station_sensors = None

    # v0.80.0: the antenna of each band (table of the setup, STATION CONTROL > ANTENNA OF EACH BAND)
    def antennas_arm(self, ctl):
        on = self._antennas["on"] and bool(self._antennas["bands"])
        ctl.plan = self.antennas_of_tx if on else None
        ctl.need = on and self._antennas["need"]

    def antennas_of_tx(self):
        """{group: antenna} for the frequency about to be transmitted, which can be on another band than the spectrum."""
        import band_views
        view = self.spectrum_view
        try:
            view = band_views.view_for_frequency(float(self.tx_display.text), view) or view
        except (TypeError, ValueError):
            pass
        want = self._antennas["bands"].get(view, {})
        if want != self._antennas["bands"].get(self.spectrum_view, {}):
            self._ant_done = None                        # back to the antenna of the RX when the TX is over
        return want

    def antenna_text(self):
        import band_views
        import station_window
        a = getattr(self, "_antennas", None)
        if not a or not a["on"]:
            return ""
        name = {**band_views.HF_KEYS, **band_views.BAND_KEYS}.get(self.spectrum_view, self.spectrum_view)
        want = a["bands"].get(self.spectrum_view, {})
        what = ", ".join(T("none (all off)") if n == "-" else n for n in want.values()) or T("leave as it is")
        return f"AUTO · {name} → {what}" + (f" · {station_window.error_text(self._ant_error)}" if getattr(self, "_ant_error", "") else "")

    def antennas_tick(self, st):
        """Band changed: 0.7 s later (going through the bands moves nothing) its antenna, never with something on the air."""
        if st is None or st.plan is None or getattr(self, "_ant_busy", False):
            return
        want = self._antennas["bands"].get(self.spectrum_view, {})
        key, now = (id(st), self.spectrum_view, repr(want)), time.monotonic()
        if key != getattr(self, "_ant_key", None):
            if getattr(self, "_ant_key", None) is not None:
                st.by_hand.clear()
            self._ant_key, self._ant_t, self._ant_done, self._ant_error = key, now, None, ""
        if self._ant_done == key or now - self._ant_t < 0.7 or st.keyed or self.tx_on_air():
            return
        want = {g: n for g, n in want.items() if g not in st.by_hand}
        self._ant_busy = True

        def work():
            try:
                st.arrange(want)
                self._ant_done, self._ant_error = key, ""
            except Exception as e:
                self._ant_t, self._ant_error = time.monotonic() + 5.0, str(e)        # once more later
            self._ant_busy = False
        threading.Thread(target=work, daemon=True).start()

    def chain_apply(self, d):
        """v0.79.0: the profile in use of the STATION window: highest level of the SDR, sensors with their alarms."""
        import ptt_relay
        import station_chain
        import station_ctl
        import tx_limit
        top = station_chain.level_limit(d)
        if top != tx_limit.limit():
            tx_limit.set_limit(top)
            self.log_line(T("STATION") + ": " + (T("highest level of the SDR") + f" {top:g} dB" if top is not None else T("no limit to the level of the SDR")))
        p = self._chain_profile = d["profiles"].get(d["profile_in_use"])
        wanted = {b["id"]: (b["p"]["board"], b["p"]["gpio"]) for b in (p or {}).get("blocks", []) if b["type"] == "sensor" and b["p"]["board"] in d["boards"]}
        sign = repr((wanted, {m: d["boards"][m] for m, _g in wanted.values()}))
        if sign == getattr(self, "_sensor_sign", None) and (self.station_sensors is not None or not wanted):
            return
        self._sensor_sign = sign
        if self.station_sensors is not None:
            self.station_sensors.close()
            self.station_sensors = None
        if wanted:
            self.station_sensors = station_ctl.Sensors(wanted, d["boards"], lambda: ptt_relay.station)

    def chain_tick(self):
        """Sensors above their alarm: told once; the TX stops if the block says so."""
        import station_chain
        s, p = self.station_sensors, getattr(self, "_chain_profile", None)
        found = station_chain.alarms(p, s.fresh(), bool(self.tx_on_air())) if s is not None and p else []
        names = {t.split(":")[0] for t, _stop in found}
        for text, stop in found:
            if text.split(":")[0] not in getattr(self, "_alarms", set()):
                self.log_line("⚠ " + T("STATION") + f" · {text}")
            if stop and self.tx_on_air():
                self.log_line(T("STATION") + ": " + T("alarm, TX stopped") + f" · {text}")
                self.stop_all_tx()
                break
        self._alarms = names

    def open_chain(self):
        import chain_window
        if getattr(self, "chain_win", None) is None:
            self.chain_win = chain_window.ChainWindow(self)
        self.chain_win.show()
        self.chain_win.raise_()
        self.chain_win.activateWindow()

    def station_tick(self):
        import ptt_relay
        self.chain_tick()
        news, self._station_news = getattr(self, "_station_news", None), None
        if news is not None and news[0] is ptt_relay.station:
            bad = [f"{o['name']}: {e}" for o, e in zip(news[0].outs, news[0].errors) if e]
            self.log_line(f"STATION CONTROL · {news[1]}: " + (" · ".join(bad) if bad else T("ready, relays at rest")))
        st = ptt_relay.station
        self.antennas_tick(st)
        if st is not None and st.lost and self.tx_on_air() and getattr(self, "_station_lost", None) != st.lost:
            self._station_lost = st.lost
            self.log_line("STATION CONTROL: " + T("relay lost, TX stopped") + f" · {st.lost}")
            self.stop_all_tx()
        elif st is not None and not st.lost:
            self._station_lost = None

    def stop_all_tx(self):
        """RF off now, whatever is transmitting."""
        if self.controller.state in ("starting", "running"):
            self.stop_transmission()
        for get in (lambda: self.sstv_win.tx.stop, lambda: self.cw_win.stop, lambda: self.voice.stop_tx,
                    lambda: self.ftx.halt_tx, lambda: self.tlm.digi_tx.stop):
            try:
                stop = get()
            except AttributeError:                       # that page was never opened
                continue
            try:
                stop()
            except Exception as e:
                self.log_line(f"TX STOP: {type(e).__name__}: {e}")

    def open_station(self):
        import station_window
        if getattr(self, "station_win", None) is None:
            self.station_win = station_window.StationWindow(self)
        self.station_win.show()
        self.station_win.raise_()
        self.station_win.activateWindow()

    def relay_before_tx(self, what=""):
        import ptt_relay
        if not ptt_relay.before_tx():
            r = ptt_relay.current()
            self.log_line(T("PTT relay not keyed") + f" ({what}): {r.error if r else ''}")

    def relay_tick(self):
        import ptt_relay
        self.station_tick()
        ptt_relay.tx_state(bool(self.tx_on_air()))

    def qrz_page(self, lay, section):
        """v0.51.0: the user's QRZ.com account for the callsign lookup (kept only on this PC)."""
        import qrz_lookup
        section(lay, T("QRZ.com account (XML data)"))
        user0, pw0 = qrz_lookup.load_account()
        user = W.QLineEdit(user0)
        user.setPlaceholderText(T("your QRZ.com username"))
        pw = W.QLineEdit(pw0)
        pw.setEchoMode(W.QLineEdit.Password)
        pw.setPlaceholderText(T("your QRZ.com password"))
        lay.addRow(T("Username"), user)
        lay.addRow(T("Password"), pw)
        save = W.QPushButton(T("Save"))
        test_call = W.QLineEdit(str(self.store.value("qrz", "") or "") if self.store else "")
        test = W.QPushButton(T("TEST lookup"))
        row = W.QHBoxLayout()
        row.addWidget(save)
        row.addWidget(test_call)
        row.addWidget(test)
        lay.addRow("", row)
        state = W.QLabel("")
        state.setWordWrap(True)
        lay.addRow("", state)
        note = W.QLabel(T("Full data (locator, address) needs a QRZ.com XML subscription; without it QRZ.com gives "
                          "only name and country. The password is kept on this PC only (encrypted with your "
                          "Windows account) and is sent only to xmldata.qrz.com."))
        note.setWordWrap(True)
        lay.addRow(note)

        def do_save():
            qrz_lookup.save_account(user.text(), pw.text())
            state.setText(T("Saved"))

        def do_test():
            do_save()
            try:
                info = qrz_lookup.Client(user.text().strip(), pw.text()).lookup(test_call.text())
                state.setText(" · ".join(str(v) for v in info.values()))
            except Exception as e:
                state.setText(str(e))
        save.clicked.connect(do_save)
        test.clicked.connect(do_test)

    def ptt_relay_page(self, lay, section, store):
        import ptt_relay
        from serial.tools import list_ports
        cfg = self.relay_settings()
        section(lay, "STATION CONTROL")                  # v0.73.0
        go = W.QPushButton(T("Several relays, antennas, sequence: open STATION CONTROL") + "…")
        go.clicked.connect(self.open_station)
        lay.addRow(go)
        section(lay, T("PTT relay on a serial port (RTS / DTR)"))
        if ptt_relay.station is not None:
            lay.addRow(W.QLabel(T("STATION CONTROL is on: this single relay is not used.")))
        on = W.QCheckBox(T("Key an external relay box (PA, coax relay) at every TX"))
        on.setChecked(cfg["enabled"])
        lay.addRow("", on)
        port = W.QComboBox()
        port.setEditable(True)
        ports = [(p.device, f"{p.device} · {p.description}") for p in sorted(list_ports.comports(), key=lambda p: p.device)]
        for dev, label in ports:
            port.addItem(label, dev)
        if cfg["port"] and port.findData(cfg["port"]) < 0:
            port.addItem(cfg["port"], cfg["port"])
        port.setCurrentIndex(max(0, port.findData(cfg["port"])))
        lay.addRow(T("Serial port"), port)
        line = W.QComboBox()
        line.addItems(ptt_relay.LINES)
        line.setCurrentText(cfg["line"])
        lay.addRow(T("Line"), line)
        inv = W.QCheckBox(T("Inverted (line low = TX)"))
        inv.setChecked(cfg["invert"])
        lay.addRow("", inv)
        section(lay, T("Sequencer"))
        pre = W.QSpinBox()
        pre.setRange(0, 2000)
        pre.setSuffix(" ms")
        pre.setValue(cfg["pre_ms"])
        lay.addRow(T("Relay → RF (pre-delay)"), pre)
        tail = W.QSpinBox()
        tail.setRange(0, 5000)
        tail.setSuffix(" ms")
        tail.setValue(cfg["tail_ms"])
        lay.addRow(T("RF off → relay off (tail)"), tail)
        state = W.QLabel("")
        state.setWordWrap(True)
        test = W.QPushButton(T("TEST: relay ON 1 s (no RF)"))
        lay.addRow("", test)
        lay.addRow("", state)
        note = W.QLabel(T("The port is opened with the line at rest: opening it never keys the relay. Every "
                          "transmitter (DATV, SSTV / SSDV, CW, VOICE) keys the relay, waits the pre-delay, then starts "
                          "the RF; after the RF the relay drops after the tail. IQ file outputs do not key it."))
        note.setWordWrap(True)
        lay.addRow(note)

        def save():
            dev = port.currentData() if port.currentIndex() >= 0 and port.currentText() == port.itemText(
                port.currentIndex()) else port.currentText().split(" · ")[0].strip()
            for k, v in (("ptt_relay_on", on.isChecked()), ("ptt_relay_port", dev or ""),
                         ("ptt_relay_line", line.currentText()), ("ptt_relay_invert", inv.isChecked()),
                         ("ptt_relay_pre_ms", pre.value()), ("ptt_relay_tail_ms", tail.value())):
                store.setValue(k, v)
            if not self.tx_on_air():
                self.relay_apply()
            r = ptt_relay.current()
            state.setText("" if r is None else (T("error") + ": " + r.error if r.error else T("port open, relay at rest")))
        for wdg, sig in ((on, "toggled"), (port, "currentIndexChanged"), (line, "currentIndexChanged"),
                         (inv, "toggled"), (pre, "valueChanged"), (tail, "valueChanged")):
            getattr(wdg, sig).connect(lambda *_: save())

        def do_test():
            if self.tx_on_air():
                state.setText(T("Not during a TX"))
                return
            save()
            r = ptt_relay.current()
            if r is None or not r.key(sleep=lambda s: None):
                state.setText(T("error") + ": " + (r.error if r else T("relay off or no port")))
                return
            state.setText(T("Relay ON (test)…"))
            QtCore.QTimer.singleShot(1000, lambda: (r.unkey_now(), state.setText(T("Relay OFF · test done"))))
        test.clicked.connect(do_test)

    def mem_recall_picture(self, m):
        """SSTV / SSDV mode: the memory tunes the SSTV RX (never a second receiver: the RX DSP MONITOR is stopped) and
        the SSTV TX; with TX⇄RX SYNC the TX goes on the RX frequency (QO-100 NB: its uplink)."""
        pic = m.get("pic") or {}
        sw = self.ensure_sstv()
        if "dial" in pic:
            dial, mode, lo = float(pic["dial"]), pic.get("mode") or "USB", float(pic.get("lo", 0.0) or 0.0)
        else:                                            # a memory of the RX DSP MONITOR (before v0.50.1)
            dial, mode = float(m["sdr"]), m.get("mode", "USB")
            lnb = float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
            lo = lnb if dial > 10000 else float(m.get("lo", 0.0) or 0.0)
        if self.monitor_sdr() is not None:
            self.sat_win.close_monitor()
        if not self.tx_on_air():
            if pic.get("up"):
                sw.tx.up.setValue(float(pic["up"]))
            i = sw.tx.side.findText(pic.get("side") or mode)
            if i >= 0:
                sw.tx.side.setCurrentIndex(i)
        self.picture_listen(dial, mode, lo, pic.get("kind") or None)
        self.picture_sync()

    def picture_sync(self):
        """v0.50.1 (SSTV / SSDV, every display refresh): with TX⇄RX SYNC on, the SSTV TX follows the SSTV RX
        (frequency and sideband; QO-100 NB: DL - 8089.5). Never while on the air."""
        sw = getattr(self, "sstv_win", None)
        link = getattr(getattr(self, "rx_band", None), "link", None)
        if sw is None or link is None or not link.isChecked() or self.tx_on_air():
            return
        f = sw.rx.dial.value()
        tx = round(f - 8089.5, 6) if f > 10000 else round(f, 6)
        up = sw.tx.up
        if abs(up.value() - tx) > 1e-6 and up.minimum() <= tx <= up.maximum():
            up.setValue(tx)
        mode = sw.rx.dmode.currentData()
        if mode == "FM" and not sw.tx.side.currentText().startswith("FM"):      # v0.57.0: FM TX too
            sw.tx.side.setCurrentIndex(sw.tx.side.findText("FM"))
        elif mode in ("USB", "LSB") and sw.tx.side.currentText() != mode:
            i = sw.tx.side.findText(mode)
            if i >= 0:
                sw.tx.side.setCurrentIndex(i)

    def apply_board(self):
        """TX frequency range and modulations of the chosen board."""
        bands = BOARD_BANDS[self.board]
        freq = self.widgets["freq"]
        freq.setRange(bands[0][0], bands[-1][1])
        mods = self.widgets["mod"]
        allowed = BOARD_MODS[self.board]
        for i in range(mods.count()):
            item = mods.model().item(i)
            if item is not None:
                item.setEnabled(mods.itemData(i) in allowed)
        if mods.currentData() not in allowed:
            mods.setCurrentIndex(mods.findData("qpsk"))
        self.bandplan.set_view(self.spectrum_view, self.board)
        self.update_rx_band()
        if hasattr(self, "estimate"):
            self.update_choices()                                         # SR list of the board

    def narrow_pluto_rx(self):
        """v0.74.0: before a DATV TX of a Pluto board its own wide reception goes back to the clock they share."""
        rp = self.rx_panel
        src = getattr(rp.engine, "src", None)
        if self.board in ("pluto", "plutoplus") and rp.running() and rp.source.currentData() == self.board and \
                getattr(getattr(src, "src", None), "wide", False):
            if self.board == "plutoplus" and not pluto_plus.tx_enabled(self.store):
                return                                    # that TX is refused anyway
            self._tx_soon = True                          # until widen_pluto_rx
            rp.restart_keep_player()
            if self.op_mode == op_modes.DATV_TROPO:
                self.log_line(T("{b}: RX at 2.4 MS/s during the TX (one clock for RX and TX), whole band again after it")
                              .format(b=T(BOARD_LABELS[self.board])))

    def widen_pluto_rx(self):
        """v0.75.1: the DATV TX is over (or did not start): the reception of the same board takes the whole band again."""
        if self.controller.state != "idle":
            return                                        # restarted, or on the air on another board (SWAP)
        self._tx_soon = False
        rp = self.rx_panel
        if getattr(self, "_rx_narrowed", False) and rp.running() and rp.source.currentData() == self.board:
            rp.restart_keep_player()
        self._rx_narrowed = False

    def check_board(self, settings):
        self.narrow_pluto_rx()
        if self.board == "hackrf" and ((self.rx_panel.running() and self.rx_panel.source.currentData() == "hackrf")
                                       or (self.sweep is not None and getattr(self, "sweep_source", "") == "hackrf")):
            raise ValueError(T("HackRF One: half duplex, it is receiving (RX STOP / spectrum STOP first)"))
        port = self.board_port()
        if self.board == "plutoplus":                     # v0.72.0: switch, address, wide RX
            pluto_plus.tx_check(self.store)
            if self.plus_in_use() and pluto.tx_rate(settings.baud) != int(pluto.SHARED_RATE):
                raise ValueError(T("PLUTO+: above 1500 kS RX STOP first (one clock for RX and TX)"))
        if port is None:
            raise ValueError(T(BOARD_LABELS[self.board]) + ": " + T("not connected or not identified (🔌 menu)"))
        settings.port = port
        self.set_value("port", port)
        low, high = BOARD_SR_LIMITS[self.board]
        if not low <= settings.baud <= high:
            raise ValueError(T("Symbol rate outside the range of the selected board") + f" ({T(BOARD_LABELS[self.board])}: "
                             f"{low / 1000:g}–{high / 1000:g} kS/s)")
        for view, top in band_views.DATV_MAX_SR.items():          # v0.56.0: DATV in the small 4 m / 2 m bands
            low_v, high_v = band_views.VIEW_RANGE[view]
            if low_v <= settings.freq <= high_v and settings.baud > top:
                raise ValueError(T("{band}: DATV up to {sr} kS (the band is {w:g} kHz wide)")
                                 .format(band=band_views.BAND_KEYS[view], sr=top // 1000,
                                         w=(high_v - low_v) * 1000))
        bands = BOARD_BANDS[self.board]
        half = settings.baud * 1.35 / 2e6
        if not any(a <= settings.freq - half and settings.freq + half <= b for a, b in bands):
            raise ValueError(T("Frequency outside the bands of the selected board") + " (" + T(BOARD_LABELS[self.board]) + ": "
                             + ", ".join(f"{a:g}–{b:g} MHz" for a, b in bands) + ")")
        if nb_blocked(settings.freq, settings.baud * 1.35):
            raise ValueError(T("QO-100 NB (2400.000–2400.500 MHz): narrow signals only, no DATV"))
        import harmonic
        if self.board in band_views.SDR_TX:               # v0.76.0: never direct in a band with a converter
            import converters
            lo = converters.tx_lo(settings.freq, settings.baud * 1.35 / 2e6)
            f_if = settings.freq - lo
            if lo and not band_views.covers(band_views.limits(band_views.TX_RANGES, self.board), f_if - half, f_if + half):
                raise ValueError(T("Frequency outside the bands of the selected board") + f" (IF {f_if:.3f} MHz)")
        else:
            lo = 0.0
        if not lo and harmonic.in_3cm(settings.freq) and harmonic.factor(settings.freq) == 1:
            raise ValueError(T("3 cm in fundamental: none of the supported SDRs reaches 10 GHz (the LMX2595 gives a "
                               "CW carrier only). SETTINGS > 3 cm band: 3rd harmonic"))
        if settings.mod not in BOARD_MODS[self.board]:
            raise ValueError(T("Modulation not supported by the selected board") + f": {settings.mod.upper()}")

    def restart_gui(self):
        if self.controller.state != "idle":
            W.QMessageBox.information(self, T("Settings"), T("Restart is not possible during TX: the change will apply at the next start."))
            return
        self.save_preferences()
        self.stop_source_test()
        self.preview.decoder.stop()
        import single_instance
        subprocess.Popen([sys.executable, "-B"] + sys.argv, cwd=os.getcwd(),
                         env=dict(os.environ, **{single_instance.RESTART_ENV: "1"}),   # waits for this copy
                         **({"creationflags": win_job.breakaway_flags()} if IS_WINDOWS else {}))
        W.QApplication.instance().quit()

    # --- PROGRAM / PREVIEW monitor --------------------------------------------------------------------------
    def source_test_command(self, settings, port):
        out = f"udp://127.0.0.1:{port}?pkt_size=1316"
        if settings.source == "ipcam":
            import ipcam
            mode, _ = settings.resolve()
            cam = ipcam.get_camera(settings.ipcam)
            has_audio = (getattr(self, "ipcam_last", None) or {}).get("audio") is not None
            return build_ipcam_command(settings.ipcam, mode.capacity, settings.width, settings.video_k, settings.fps,
                                       settings.ipcam_sub, settings.ipcam_audio, has_audio,
                                       settings.service_name, settings.service_provider, settings.encoder, out, cam)
        if settings.source in ("film", "test", "camera"):
            mode, _ = settings.resolve()
            value = getattr(settings, settings.source, "") if settings.source != "test" else ""
            size, fps, fmt, note = adapt_dshow_capture(settings.source, value, settings.camera_size,
                                                       settings.camera_fps, settings.camera_format)
            if note:
                self.log_line(f"camera: {note}")
            return build_media_command(settings.source, value, mode.capacity, settings.width, settings.video_k, settings.fps,
                                       size, fps, fmt,
                                       settings.audio_source, settings.audio_device,
                                       service_name=settings.service_name, service_provider=settings.service_provider,
                                       encoder=settings.encoder, output=out)
        if settings.source in ("ts", "ts_url"):
            value = settings.ts if settings.source == "ts" else settings.ts_url
            loop = ["-re", "-stream_loop", "-1"] if settings.source == "ts" else []
            return ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"] + loop + ["-i", value, "-c", "copy", "-f", "mpegts", out]
        raise ValueError("No video to preview for this source")

    def toggle_source_test(self, on):
        if not on:
            self.stop_source_test()
            return
        if self.controller.state != "idle":
            self.preview.test_button.setChecked(False)
            return
        try:
            settings = self.settings()
            settings.resolve(check_files=True)
            port = free_udp_port()
            command = self.source_test_command(settings, port)
            self.preview.start(port, "preview")
            self.test_proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.PIPE, **popen_flags())
            self.preview.info.setText(T("Source test") + " · " + (ENCODERS[settings.encoder][0] if settings.source in ENCODED_SOURCES else T("TS copy")))
            self.log_line(T("Source test (no TX)") + ": " + redact_all(" ".join(command)))
            self.test_timer = QtCore.QTimer(self)
            self.test_timer.timeout.connect(self.check_source_test)
            self.test_timer.start(500)
        except (ValueError, OSError, KeyError, SystemExit) as e:
            self.show_error(str(e))
            self.preview.test_button.setChecked(False)

    def check_source_test(self):
        if self.test_proc is not None and self.test_proc.poll() is not None:
            err = redact_all(self.test_proc.stderr.read().decode(errors="replace").strip())
            self.log_line(f"Source test ended (exit {self.test_proc.returncode})" + (": " + err if err else ""))
            if err:
                self.show_error(T("Source test failed · see log"))
            self.preview.test_button.setChecked(False)

    def stop_source_test(self):
        if getattr(self, "test_timer", None) is not None:
            self.test_timer.stop()
            self.test_timer = None
        proc, self.test_proc = self.test_proc, None
        if proc is not None:
            kill_tree(proc)
        if self.controller.state == "idle":
            self.preview.stop()

    def start_transmission(self):
        try:
            settings = self.settings()
            settings.resolve(check_files=True)
            self.check_board(settings)
            if shutil.which("ffmpeg") is None and settings.source in ENCODED_SOURCES + ("ts_url",):
                raise ValueError("FFmpeg not found")
            warning = channel_warning(settings.freq, settings.baud)
            if warning:
                answer = W.QMessageBox.question(
                    self, T("Check WB channel"), warning + "\n\n" + T("Start anyway?"),
                    W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No)
                if answer != W.QMessageBox.Yes:
                    return
            command = [sys.executable, "-u", "-B", str(SCRIPT)] + settings.argv()
            import harmonic
            import converters
            lo, harm = converters.tx_plan(settings.freq) if self.board in band_views.SDR_TX else (0.0, 1)
            if lo:                                           # v0.76.0
                command += ["--if-lo", f"{lo:.6f}"]
                self.log_line(T("TX through the converter: SDR on {f:.6f} MHz, LO {lo:.6f} MHz").format(f=settings.freq - lo, lo=lo))
            if harm == 3:                                    # v0.56.0: 3 cm on the 3rd harmonic of the SDR
                command += ["--harmonic", "3"]
                self.log_line(T("3 cm: TX on the 3rd harmonic, SDR on {f:.6f} MHz · band-pass filter required")
                              .format(f=settings.freq / 3))
            if self.board == "esp32c5":
                command += ["--station", station_to_args(station_from_args(self.station))]
            if self.preview.test_button.isChecked():
                self.preview.test_button.setChecked(False)  # free the camera before TX opens it
            if self.preview.enabled.isChecked() and settings.source not in ("null", "cw"):
                self.monitor_port = free_udp_port()
                command += ["--monitor-udp", f"127.0.0.1:{self.monitor_port}"]
            else:
                self.monitor_port = None
            self.spectrum_port = free_udp_port()                      # TX spectrum beside the TX PROGRAM video
            command += ["--spectrum-udp", f"127.0.0.1:{self.spectrum_port}"]
            self.preview.show_spectrum(self.spectrum_port)
            self.update_tx_level_text()
            self.relay_before_tx("DATV")                               # v0.51.0: relay ON + pre-delay
            self.controller.start(command)
            self.show_error("")
            self.save_preferences()
        except (ValueError, OSError, KeyError, SystemExit) as e:
            self.show_error(str(e))
        except RuntimeError as e:                                      # v0.73.0: STATION CONTROL, the RF does not start
            self.preview.show_spectrum(None)
            self.show_error(f"STATION CONTROL: {e}")
        finally:
            if self.controller.state == "idle":
                self.widen_pluto_rx()                                      # refused: the RX had already gone narrow

    def stop_transmission(self):
        self.controller.stop()

    def sync_changed(self, on):
        self.sync_key.blockSignals(True)
        self.sync_key.setChecked(on)
        self.sync_key.blockSignals(False)
        self.sync_key.setText(T("TX⇄RX SYNC") if on else T("TX · RX FREE"))

    def set_swap(self, on, save=True):
        self.swap_key.setText(T("SWAP ON") if on else T("SWAP OFF"))
        if save and self.store:
            self.store.setValue("tx_hot_swap", bool(on))
            self.store.setValue("rx_hot_swap", bool(on))

    def ptt_toggle(self, _on=False):
        """One PTT key: idle -> transmit, on air -> stop (as RX START / RX STOP)."""
        if self.controller.state == "idle":
            self.start_transmission()
        elif self.controller.state in ("starting", "running"):
            self.stop_transmission()
        self.update_state(self.controller.state)

    def update_state(self, state):
        labels = {"idle": "Stopped", "starting": "Starting…", "running": "On air", "stopping": "Stopping…"}
        if hasattr(self, "sounds") and state != getattr(self, "_last_state", "idle") and state in ("running", "idle"):
            self.sounds.play("tx_on" if state == "running" else "tx_off")
        self._last_state = state
        if state == "idle" and hasattr(self, "preview"):
            self.preview.show_spectrum(None)
        if state == "idle" and getattr(self, "_swap_restart", False):
            self._swap_restart = False
            self.log_line(T("SWAP: transmission restarted on") + " " + T(BOARD_LABELS.get(self.board, self.board)))
            QtCore.QTimer.singleShot(300, self.start_transmission)
        if state == "idle" and getattr(self, "_rx_narrowed", False):
            QtCore.QTimer.singleShot(800, lambda: alive(self) and self.widen_pluto_rx())   # after a restart or a SWAP
        if hasattr(self, "pan_watch"):
            self.pan_follow_tx()
        self.status.setText(T(labels[state]))
        fg, bg = theme.status_colors(self.theme_name)[state]
        self.status.setStyleSheet(f"color: {fg}; background: {bg};")
        if state == "starting" and self.monitor_port:
            self.preview.info.setText(f"TX program copy on udp 127.0.0.1:{self.monitor_port}")
            self.preview.start(self.monitor_port, "program")
        elif state == "idle" and self.test_proc is None and self.controller.pending is None:
            self.monitor_port = None
            self.preview.stop()
        self.start_button.setEnabled(state != "stopping")
        self.start_button.setChecked(state in ("starting", "running", "stopping"))
        self.start_button.setText("PTT STOP" if state in ("starting", "running", "stopping") else "PTT")
        self.stop_button.setEnabled(state != "idle")

    def log_line(self, line):
        if "rtsp" in line.lower():
            line = _URL_AUTH.sub(r"\1***@", line)      # IP CAM: never a password in the log
        self.log.appendPlainText(line)
        if line.startswith("OK QPSKT"):
            parts = line.split()
            values = dict(zip(parts[2::2], parts[3::2]))
            try:
                frequency = Settings.from_command(self.controller.live["command"]).freq
                prefix = f"TX {frequency:.3f} MHz"
            except (ValueError, TypeError, KeyError, StopIteration, SystemExit):
                prefix = "TX"
            self.actual.setText(f"{prefix}: {values.get('MOD', '')} · {float(values['BAUD']) / 1000:g} kS/s · DAC {float(values['OUT']) / 1e6:g} MS/s")
        match = re.search(r"ESP buffer (\d+)\.\.(\d+) pairs, TS packets: (\d+) from the source, (\d+) null", line)
        if match:
            lo, hi, packets, nulls = match.groups()
            self.buffer_label.setText(f"Buffer: {lo}–{hi} · TS: {packets}")
        if "Traceback" in line or line.startswith("ERR") or "does not answer" in line:
            self.show_error(T("TX error · see log"))

    def load_profile(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "Load profile", str(REPO), "TX profile (*.json)", options=W.QFileDialog.DontUseNativeDialog)
        if path:
            try:
                self.populate(Settings.from_profile(json.loads(Path(path).read_text())))
            except (ValueError, OSError, TypeError, KeyError, SystemExit) as e:
                self.show_error(str(e))

    def save_profile(self):
        try:
            settings = self.settings()
            settings.resolve()
            path, _ = W.QFileDialog.getSaveFileName(self, "Save profile", "tx.json", "TX profile (*.json)", options=W.QFileDialog.DontUseNativeDialog)
            if path:
                Path(path).write_text(json.dumps(settings.profile(), ensure_ascii=False, indent=2) + "\n")
        except (ValueError, OSError, SystemExit) as e:
            self.show_error(str(e))

    def save_preferences(self):
        if self.store:
            try:
                self.store.setValue("profile", json.dumps(self.settings().profile()))
                self.store.sync()
            except (ValueError, TypeError):
                pass

    def export_log(self):
        path, _ = W.QFileDialog.getSaveFileName(self, "Save log", "tx.log", "Log (*.log *.txt)", options=W.QFileDialog.DontUseNativeDialog)
        if path:
            try:
                Path(path).write_text(self.log.toPlainText() + "\n")
            except OSError as e:
                self.show_error(str(e))

    def transmission_finished(self):
        if self._closing:
            self.close()

    def audio_device_chosen(self):
        if self._loading:
            return
        self.set_value("audio_source", "dshow" if self.widgets["audio_device"].currentData() else "none")
        self.settings_changed()

    def showEvent(self, event):
        super().showEvent(event)
        QtCore.QTimer.singleShot(0, self.settings_changed)      # starts the audio meter of the chosen device
        QtCore.QTimer.singleShot(0, lambda: self.refresh_boards(force=True))   # TX port after the profile

    # --- v0.45.0: placing and finding the windows ------------------------------------------------------------
    def setup_window_tools(self):
        import window_tools as WT
        self.WT = WT
        self.setDockNestingEnabled(True)
        self.setDockOptions(self.dockOptions() | W.QMainWindow.AllowNestedDocks | W.QMainWindow.AllowTabbedDocks)
        self.dock_guide = WT.DockGuide(self, skip=[self.top_dock])
        self.dock_guide.on = self.flag("dock_guides", True)
        self.win_bar = WT.WindowBar(self)
        self.win_bar.mode = str(self.store.value("winbar_mode", "auto")) if self.store else "off"
        self.layouts = None
        self.layout_menu = self.view_menu.addMenu(T("Window layout"))
        self.layout_menu.aboutToShow.connect(self.fill_layout_menu)
        bar_menu = self.view_menu.addMenu(T("Window bar"))
        group = W.QActionGroup(self)
        self.winbar_actions = {}
        for key, label in (("auto", "Auto (only with one monitor)"), ("always", "Always"), ("off", "Off")):
            a = bar_menu.addAction(T(label))
            a.setCheckable(True)
            a.setChecked(self.win_bar.mode == key)
            a.triggered.connect(lambda _c=False, k=key: self.set_winbar(k))
            group.addAction(a)
            self.winbar_actions[key] = a
        self.guide_action = self.view_menu.addAction(T("Guides when moving a panel"))
        self.guide_action.setCheckable(True)
        self.guide_action.setChecked(self.dock_guide.on)
        self.guide_action.toggled.connect(self.set_guides)
        QtCore.QTimer.singleShot(700, self.layouts_ready)

    def layouts_ready(self):
        """The factory layout is what the program built; then the layout chosen for the start."""
        self.layouts = self.WT.Layouts(self, self.store if self.store else None)
        self.layout_watch = LayoutWatch(self.layouts, self)
        W.QApplication.instance().installEventFilter(self.layout_watch)
        start = str(self.store.value("layout_startup", self.WT.LAST)) if self.store else self.WT.FACTORY
        if start != self.WT.FACTORY and self.layouts.get(start):
            self.load_layout(start, quiet=True)
            on_main_monitor(self)                         # (a saved place on another monitor)

    def load_layout(self, name, quiet=False):
        if self.layouts is None or not self.layouts.load(name):
            return
        self.apply_view_layout()                          # the panels of the operating mode stay as they must be
        self.dock_guide.attach()
        if not quiet:
            self.log_line(T("Window layout") + ": " + (T("factory") if name == self.WT.FACTORY else name))

    def fill_layout_menu(self):
        m, WT = self.layout_menu, self.WT
        m.clear()
        m.addAction(T("Factory layout (default)"), lambda: self.load_layout(WT.FACTORY))
        names = self.layouts.names() if self.layouts else []
        if names:
            m.addSeparator()
            for n in names:
                m.addAction(n, lambda n=n: self.load_layout(n))
        m.addSeparator()
        m.addAction(T("Save the current layout as…"), self.save_layout_as)
        if names:
            dm = m.addMenu(T("Delete a saved layout"))
            for n in names:
                dm.addAction(n, lambda n=n: self.layouts.delete(n))
        sm = m.addMenu(T("Layout at start"))
        start = str(self.store.value("layout_startup", WT.LAST)) if self.store else WT.FACTORY
        for key, label in [(WT.LAST, T("Last used")), (WT.FACTORY, T("Factory layout (default)"))] + \
                [(n, n) for n in names]:
            a = sm.addAction(label, lambda k=key: self.store and self.store.setValue("layout_startup", k))
            a.setCheckable(True)
            a.setChecked(key == start)

    def save_layout_as(self, name=None):
        if self.layouts is None or not self.store:
            return
        if name is None:
            name, ok = W.QInputDialog.getText(self, T("Window layout"), T("Name of the layout"))
            if not ok:
                return
        name = name.strip()[:40]
        if not name:
            return
        self.layouts.save(name)
        self.log_line(T("Window layout saved") + f": {name}")

    def set_winbar(self, mode):
        self.win_bar.mode = mode
        if self.store:
            self.store.setValue("winbar_mode", mode)
        for k, a in self.winbar_actions.items():
            a.setChecked(k == mode)
        self.win_bar.refresh()

    def set_guides(self, on):
        self.dock_guide.on = bool(on)
        if self.store:
            self.store.setValue("dock_guides", bool(on))
        self.guide_action.blockSignals(True)
        self.guide_action.setChecked(bool(on))
        self.guide_action.blockSignals(False)

    def size_monitor_dock(self):
        """TX PROGRAM · RX monitor: the width the user left (dragged), else 46 % of the window (12/12: more room for
        the videos, the TX and Source panels are compact)."""
        saved = int(float(self.store.value("monitor_w", 0))) if self.store not in (None, False) else 0
        width = saved if saved >= 360 else max(500, int(self.width() * 0.46))
        if not self.preview_dock.isVisible():
            return                                  # v0.38.5: sized when it is first shown (DATV modes only)
        self._monitor_sized = True
        self.resizeDocks([self.preview_dock], [width], QtCore.Qt.Horizontal)

    def closeEvent(self, event):
        try:
            import ptt_relay
            ptt_relay.shutdown()                            # v0.51.0: relay at rest, port closed
        except Exception:
            pass
        if self.store not in (None, False) and self.preview_dock.isVisible() and not self.preview_dock.isFloating():
            self.store.setValue("monitor_w", self.preview_dock.width())
        if getattr(self, "layouts", None) is not None:   # v0.45.0: the layout of this session for the next start
            self.layouts.save_last()
        self.sysmon.gpu.stop()
        self.plus_timer.stop()
        if getattr(self, "pass_service", None) is not None:   # v0.68.0
            self.pass_service.shutdown()
        if self.cable_dhcp is not None:                    # v0.64.0
            self.cable_dhcp.stop()
        w = getattr(self, "sat_win", None)
        if w is not None:
            w.close_monitor()
            if w.rot is not None:
                w.rot.close()
            w.close()
        self.rx_panel.close_window()
        if getattr(self, "voice", None) is not None:     # v0.35.0: the voice TX stops with the window
            self.voice.shutdown()
        if getattr(self, "ftx", None) is not None:       # v0.62.0
            self.ftx_back()
            self.ftx.shutdown()
        if getattr(self, "tlm", None) is not None:       # v0.37.0
            self.tlm.shutdown()
            self.tlm_win.close()
        for name in ("sstv_win", "cw_win", "cw_rx_win", "hs_win"):     # v0.30.0: embedded tools stop too
            win = getattr(self, name, None)
            if win is not None:
                win.close()
        if hasattr(self, "audio_meter"):
            self.audio_meter.stop()
        self.stop_scan()
        self.rx_panel.stop()
        self.save_preferences()
        self.stop_source_test()
        self.preview.decoder.stop()
        if self.stop_on_close.isChecked() and self.controller.running():
            self._closing = True
            self.controller.stop()
            event.ignore()
        else:
            event.accept()


class LayoutWatch(QtCore.QObject):
    """v0.45.0: a module window that opens takes its place from the loaded layout (once)."""

    def __init__(self, layouts, parent=None):
        super().__init__(parent)
        self.layouts = layouts

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Show and self.layouts.pending and isinstance(obj, W.QWidget) and \
                obj.isWindow() and not isinstance(obj, (W.QDialog, W.QMenu)):
            self.layouts.window_shown(obj)
        return False


class DarkTitles(QtCore.QObject):
    """Dark Windows title bar on every window of the program (main, settings, floating monitor, detached tools,
    dialogs): always dark (v0.36.1), also when a widget becomes a window again (new native window)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sweep = QtCore.QTimer(self)                # v0.37.1: a window still light (new native window after
        self.sweep.setInterval(700)                     # a detach, re-created HWND) is fixed within a second
        self.sweep.timeout.connect(self.check_all)
        self.sweep.start()

    def check_all(self):
        for w in W.QApplication.topLevelWidgets():
            if theme.dark_title_needed(w):
                theme.dark_title_bar(w, True)

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Show, QtCore.QEvent.WinIdChange, QtCore.QEvent.WindowActivate) and \
                isinstance(obj, W.QWidget) and obj.isWindow() and obj.testAttribute(QtCore.Qt.WA_WState_Created) \
                and theme.dark_title_needed(obj):
            theme.dark_title_bar(obj, True)
        return False


def apply_theme(app, name):
    app.setStyle("Fusion")
    app.setPalette(theme.palette(name))
    app.setStyleSheet(theme.stylesheet(name))


def crash_log_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "state")
    d = os.path.join(base, "Pd4Pdx_Desktop")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "crash.log")


def install_crash_guard():
    """An exception in a Qt slot makes the Qt binding abort the whole program (no console with pythonw: it just vanishes).
    Errors go to crash.log and to the window log instead, and the program goes on; hard crashes are written by
    faulthandler to the same file."""
    import faulthandler
    import traceback
    path = crash_log_path()
    log = open(path, "a", encoding="utf-8", buffering=1)
    log.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} Pd4Pdx Desktop v{EDITION_VERSION} started\n")
    faulthandler.enable(log)

    def hook(kind, value, tb):
        text = "".join(traceback.format_exception(kind, value, tb))
        log.write(f"---- {time.strftime('%H:%M:%S')} unhandled error\n{text}")
        win = getattr(install_crash_guard, "window", None)
        try:
            if win is not None:
                win.log_line(f"ERROR (saved in {path}): {kind.__name__}: {value}")
        except Exception:
            pass
    sys.excepthook = hook
    return log


def install_stall_watch(app, log, limit_s=1.0):
    """v0.27.0: the GUI thread beats every 0.2 s; if it stops beating for more than `limit_s`, a watcher thread writes
    the GUI thread's stack to crash.log ("GUI frozen"), once per freeze, with its length when it ends. A ~3 s freeze
    seen by the user (24/12) was found by hand; the next one names itself."""
    import traceback
    main_id = threading.main_thread().ident
    beat = {"t": time.monotonic()}
    timer = QtCore.QTimer(app)
    timer.timeout.connect(lambda: beat.__setitem__("t", time.monotonic()))
    timer.start(200)
    app._stall_timer = timer

    def watch():
        frozen_since = None
        while True:
            time.sleep(0.25)
            late = time.monotonic() - beat["t"]
            if late > limit_s and frozen_since is None:
                frozen_since = beat["t"]
                frame = sys._current_frames().get(main_id)
                stack = "".join(traceback.format_stack(frame)) if frame is not None else "(no frame)\n"
                log.write(f"---- {time.strftime('%H:%M:%S')} GUI frozen > {limit_s:.1f} s, where:\n{stack}")
            elif late <= limit_s and frozen_since is not None:
                log.write(f"---- {time.strftime('%H:%M:%S')} GUI free again after "
                          f"{beat['t'] - frozen_since:.1f} s\n")
                frozen_since = None
    threading.Thread(target=watch, daemon=True, name="stall-watch").start()


def on_main_monitor(window):
    """v0.81.0 (the user, 01/01/2027): the program opens on the main monitor of Windows; without a place of its own a window goes
    where the mouse is."""
    scr = QtGui.QGuiApplication.primaryScreen()
    full, now = window.isMaximized(), window.screen()
    if window.isVisible() and now is scr:
        return
    if full:
        window.showNormal()
    a = scr.availableGeometry()
    w, h = min(window.width(), a.width() - 80), min(window.height(), a.height() - 80)
    window.setScreen(scr)
    window.setGeometry(a.x() + (a.width() - w) // 2, a.y() + (a.height() - h) // 2, w, h)
    if full:
        window.showMaximized()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-adopt", action="store_true", help="open without attaching to an existing transmitter")
    parser.add_argument("--profile", type=Path, help="open a saved profile without starting TX")
    args = parser.parse_args()
    initial = Settings.from_profile(json.loads(args.profile.read_text())) if args.profile else None
    QtCore.QLocale.setDefault(QtCore.QLocale(QtCore.QLocale.English, QtCore.QLocale.UnitedKingdom))
    if IS_WINDOWS:
        win_job.kill_children_on_exit()       # decoders, leandvb, players end with the GUI, however it ends
        try:  # own taskbar icon/group instead of python.exe
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("IZ7PDX.Pd4Pdx_Desktop")
        except (OSError, AttributeError):
            pass
    store = QtCore.QSettings("SP8ESA", "ESP32-DATV")
    system_lang = QtCore.QLocale.system().name()[:2]
    system_lang = system_lang if system_lang in dict(i18n.LANGUAGES) else "en"
    i18n.set_language(str(store.value("lang", system_lang)))
    try:
        zoom = int(store.value("zoom", 100))
    except (TypeError, ValueError):
        zoom = 100
    if 50 <= zoom <= 400 and zoom != 100 and "QT_SCALE_FACTOR" not in os.environ:
        os.environ["QT_SCALE_FACTOR"] = f"{zoom / 100:g}"  # must be set before QApplication
    W.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    W.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    W.QApplication.setAttribute(QtCore.Qt.AA_DontUseNativeDialogs, True)   # v0.36.1: file dialogs in the dark
    app = W.QApplication(sys.argv[:1])                                       # theme too (native ones were white)
    import single_instance
    if not single_instance.acquire():              # v0.47.2: two copies fought over the same receivers
        if not single_instance.bring_other_to_front():
            W.QMessageBox.information(None, "Pd4Pdx Desktop", T(
                "Pd4Pdx Desktop is already open. Two copies together retune the same receivers and transmitters."))
        return 0
    import settings_io
    try:
        imported = settings_io.apply_pending(store)  # v0.51.1: settings imported from another PC (after the
    except (OSError, ValueError) as e:               # old copy closed, so it cannot write its own values back)
        imported = None
        print("settings import failed:", e, file=sys.stderr)
    if imported:
        i18n.set_language(str(store.value("lang", system_lang)))
    crash_log = install_crash_guard()
    install_stall_watch(app, crash_log)
    icon = Path(__file__).with_name("pd4pdx_desktop.ico")
    if icon.exists():
        app.setWindowIcon(QtGui.QIcon(str(icon)))
    apply_theme(app, str(store.value("theme", "pd4pdx")) or "pd4pdx")
    titles = DarkTitles(app)
    app.installEventFilter(titles)
    # v0.56.0: the text size of each window / panel is in MainWindow.text_zoom (text_zoom.py, replaces window_zoom)
    import first_run                               # v0.50.0: callsign + language required at the first start
    if not first_run.register_if_needed(store):
        return 0
    film = None
    if str(store.value("splash", "true")).lower() == "true" and not os.environ.get("PD4PDX_NO_SPLASH"):
        import splash                                  # v0.67.0: the Pd4Pdx film with the callsign, own process
        film = splash.launch(str(store.value("qrz", "") or ""))
        window_shown = lambda: splash.finish(film)
    window = MainWindow(adopt=not args.no_adopt)
    install_crash_guard.window = window
    import screen_picker                           # v0.58.1: monitor key + F11 on every module window
    screens = screen_picker.ScreenTools(app, skip=[window])
    app.installEventFilter(screens)
    app.installEventFilter(KeySound(window.sounds, app))       # TIC on every key, as on the Pd4Pdx
    if initial is not None:
        window.populate(initial)

    on_main_monitor(window)
    if str(store.value("start_maximized", "true")).lower() == "true":
        window.showMaximized()                       # full screen work area (10/12)
    else:
        window.show()
    if film is not None:
        QtCore.QTimer.singleShot(300, window_shown)
    window.station_reporter = first_run.StationReporter(window, store, EDITION_VERSION)    # v0.67.0: with consent
    window.station_reporter.start()
    if not os.environ.get("PD4PDX_NO_UPDATE_CHECK"):  # v0.50.0: a newer release on GitHub? (asked in the background)
        window._update_notice = first_run.UpdateNotice(window, store, EDITION_VERSION)
        window._update_notice.start()
    if sys.platform == "win32" and not os.environ.get("PD4PDX_NO_VOICE") and \
            str(store.value("voice_check_start", "true")).lower() == "true":
        QtCore.QTimer.singleShot(8000, window.check_voices_at_start)   # v0.57.0: the 4 alert voices there?
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
