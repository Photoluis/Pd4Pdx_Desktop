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
import batc_wb
import rx_band
import pluto
import sdr_audio
import i18n
from i18n import T
from sysmon import SysMonitor
from mem_keys import MemoryKeys, UtcClock
from live_badge import LiveBadge
from band_selector import BandSelector
import band_views
import op_modes
from freq_display import FreqDisplay, TX_RED, RX_GREEN
from device_tiles import DeviceTile, SideLabel, TX_COLOR, RX_COLOR, receivers_present
from sounds import Sounds, KeySound, EVENTS as SOUND_EVENTS, NAMES as SOUND_NAMES

ZOOM_CHOICES = (70, 80, 90, 100, 110,   # v0.47.5: 70-90 % for screens narrower than the 2050 px window
                125, 150, 175, 200, 225, 250)

PLATFORM_NAME = "Windows" if os.name == "nt" else "Linux"
APP_TITLE = "Pd4Pdx Desktop"
EDITION = "by IZ7PDX"
EDITION_VERSION = "0.56.3"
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
        menu.addAction(T("Credits and license") + "…", self.show_credits)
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
        tools.addAction(T("QO-100 NB SDR receiver (SSB · CW)") + "…", lambda: self.listen_nb(10489.750))
        tools.addSeparator()
        tools.addAction(T("Feedback and ranks") + "…", self.open_feedback)
        heading = W.QHBoxLayout()
        self.logo = W.QLabel()              # the Pd4Pdx logo with DESKTOP in place of EDITION (tools/make_logo.py)
        logo = QtGui.QPixmap(str(Path(__file__).with_name("pd4pdx_logo.png")))
        if not logo.isNull():
            dpr = self.devicePixelRatioF() or 1.0
            logo = logo.scaledToHeight(int(66 * dpr), QtCore.Qt.SmoothTransformation)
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
        for key, name in (("rtl", "RTL"), ("pluto", "PLUTO"), ("sdrplay", "SDRplay"), ("hackrf", "HACKRF"), ("sim", "SIM")):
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
            b = DeviceTile(key, {"pluto": "PLUTO", "hackrf": "HACKRF"}.get(key, key.replace("esp32", "").upper()), "tx")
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
        self.theme_button.clicked.connect(self.open_settings)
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
        band_row.addWidget(self.band_selector)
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
            b.setFixedSize(132, 34)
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
        self.sync_key.setChecked(self.rx_band.link.isChecked())
        self.sync_key.toggled.connect(self.rx_band.link.setChecked)
        self.rx_band.link.toggled.connect(self.sync_changed)
        self.sync_changed(self.rx_band.link.isChecked())
        swap = self.flag("tx_hot_swap", False) and self.flag("rx_hot_swap", True)
        self.swap_key.setChecked(swap)
        self.set_swap(swap, save=False)
        top_layout.addStretch(1)                # a taller dock never spreads the header and the displays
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
        self.sdr_dock.hide()
        self.sdr_dock.visibilityChanged.connect(lambda v: v and self.ensure_sats())
        # v0.30.0: pages of the operating modes without DATV (SSTV / SSDV window, CW TX + CW RX), detachable
        self.mode_dock = W.QDockWidget("", self)
        self.mode_dock.setObjectName("modeDock")
        self.mode_stack = W.QStackedWidget()
        self.mode_pages = {}
        self.mode_dock.setWidget(self.mode_stack)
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
        self.text_zoom = text_zoom.TextZoom(self.store if self.store not in (None, False) else None,
                                            self.zoom_target, self)
        self.zoom_menu = self.view_menu.addMenu(T("Text size"))
        self.zoom_menu.aboutToShow.connect(self.fill_zoom_menu)
        self.osd_action = self.view_menu.addAction(T("Information over the RX video"))
        self.osd_action.setCheckable(True)
        self.osd_action.setShortcut("Ctrl+I")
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
        sdr_audio.PLUTO_WIDE_OK = self.pluto_wide_ok              # v0.55.0: wide Pluto RX, not under a DATV TX
        self.sdr_timer = QtCore.QTimer(self)
        self.sdr_timer.setInterval(250)
        self.sdr_timer.timeout.connect(self.sdr_feed)
        self.sdr_timer.start()
        self.rx_panel.spectrum.connect(self.rx_live_spectrum)
        self.rx_panel.tuned.connect(self.rx_band.set_rx)
        self.rx_panel.emit_tuned()
        self.rx_panel.source.currentIndexChanged.connect(lambda _i: self.refresh_boards(force=True))
        self.rx_panel.source.currentIndexChanged.connect(self.sync_band_source)
        self.sync_band_source()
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
        level = self.widgets["level_db"].value() if hasattr(self, "widgets") and "level_db" in self.widgets else 0.0
        return max(-89.75, min(0.0, base + level))

    def update_tx_level_text(self):
        if not hasattr(self, "preview"):
            return
        if getattr(self, "board", "") == "pluto":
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
        if getattr(self, "board", "") == "pluto":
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
                self.rx_band.set_view(v, low, high)
                if was:
                    self.rx_band.scan.setChecked(True)      # the spectrum goes on in the new view
            self.rx_band.update()
        if hasattr(self, "top_dock"):
            QtCore.QTimer.singleShot(0, lambda: self.resizeDocks(
                [self.top_dock], [self.top_area.sizeHint().height()], QtCore.Qt.Vertical))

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

    SHARED_TUNERS = ("rtl", "pluto", "hackrf")          # one tuner: sweep or SDR receiver, never both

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
        if snd is not None and getattr(snd, "running", False) and tx.output.currentData() in ("pluto", "hackrf"):
            return tx.output.currentData()
        return ""

    def module_busy(self):
        return self.module_holder() is not None or bool(self.module_tx_kind())

    def rx_busy(self, key):
        """Why the DATV RX cannot start on this receiver now ('' = it can)."""
        why = self.hackrf_busy(key)
        if why:
            return why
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
        self.rx_band.set_sdr_marks(marks)
        holder = self.module_holder() or self.sdr_holder(self.pan_device())
        if holder is not None and holder.wide is not None and self.sweep is None:
            c, span, db = holder.wide                     # (hw centre already in downlink MHz, as the dial)
            self.rx_band.set_live(c, span, db)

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
            if tx is None or tx.output.currentData() not in ("pluto", "hackrf"):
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
            elif source == "hackrf":
                st = self.store
                self.sweep = HackrfWide(self.pan_lo(),
                                        int(float(st.value("hackrf_lna", 24))) if st else 24,
                                        int(float(st.value("hackrf_vga", 20))) if st else 20,
                                        bool(st) and str(st.value("hackrf_rx_amp", "false")).lower() == "true", **rng)
            elif source == "sdrplay" and self.rx_band.direct():
                raise ValueError(T("SDRplay: the wide spectrum is for the QO-100 only; in this band use the RTL, "
                                   "the Pluto or the HackRF (the RX DSP MONITOR can still use the SDRplay)"))
            elif source == "sdrplay":
                gain = self.store.value("sdrplay_gain", "auto") if self.store else "auto"
                self.sweep = SdrplayWide(self.pan_lo(),
                                         None if str(gain) == "auto" else float(gain),
                                         int(self.store.value("sdrplay_lna", 4)) if self.store else 4,
                                         str(self.store.value("sdrplay_ant", "A")) if self.store else "A", **rng)
            else:
                raise ValueError(T("SCAN needs the RTL-SDR, the Pluto, the SDRplay (or the simulation) as RX source"))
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

    def pan_lo(self):
        """LO of the spectrum: the LNB LO in the QO-100 views, 0 (direct) in the other bands."""
        if hasattr(self, "rx_band") and self.rx_band.direct() and self.rx_band.view != "3cm":
            return 0.0                                    # (v0.56.0: 3 cm is received through the LNB too)
        return float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0

    def band_lo(self, mhz):
        """v0.56.0: LO between the antenna and the receiver for a frequency: the LNB on 3 cm, 0 (direct) below."""
        import harmonic
        if harmonic.in_3cm(mhz):
            return float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
        return 0.0

    def direct_device(self, low, high, sweep=False):
        """v0.28.0: the receiver for a band received directly: among the chosen RX receiver and the TX board when it
        is an SDR (Pluto, HackRF), the one reaching low..high with the widest tuning span. sweep: the SDRplay wide
        spectrum is QO-100 only. None = none of them."""
        lo = self.band_lo(low)                            # v0.56.0: 3 cm through the LNB = IF range
        low, high = low - lo, high - lo
        cands = []
        rx = self.rx_panel.source.currentData() if hasattr(self, "rx_panel") else None
        if rx:
            cands.append(rx)
        if getattr(self, "board", "") in ("pluto", "hackrf"):
            cands.append(self.board)
        best = None
        for k in cands:
            if sweep and k == "sdrplay":
                continue
            r = band_views.RX_RANGES.get(k, ())
            if k in sdr_audio.RECEIVERS and band_views.covers(r, low, high) and \
                    (best is None or band_views.span_of(r) > band_views.span_of(band_views.RX_RANGES[best])):
                best = k
        return best

    def pan_device(self):
        """Receiver of the panorama: the RX one, or another (e.g. the RTL on a splitter while the Pluto receives).
        auto (v0.15.0): the SDRplay gives the whole transponder itself; a narrow receiver (RTL, Pluto) leaves the
        WB spectrum to the BATC online monitor when internet is there, so the RX never stops the spectrum."""
        key, rx = self.pan_key(), self.rx_panel.source.currentData()
        wb = not (hasattr(self, "rx_band") and self.rx_band.narrow())
        if hasattr(self, "rx_band") and self.rx_band.direct():
            return self.direct_device(self.rx_band.low, self.rx_band.high, sweep=True) or rx
        if key == "auto":
            if rx in ("rtl", "pluto", "hackrf") and wb and self.batc_ok and time.time() >= self.batc_down_until:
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
        self.rx_band.set_live_source({"rtl": "RTL", "pluto": "Pluto", "sim": "SIM", "sdrplay": "SDRplay", "hackrf": "HackRF"}.get(key, str(key)))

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
        self.theme_button.setText("⚙")
        self.theme_button.setToolTip(T("Settings"))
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
            if self.board in ("pluto", "hackrf") and cw.tx_kind.currentData() != self.board:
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
            if self.board in ("pluto", "hackrf") and v.set_tx_kind(self.board):
                self.log_line(T("Voice TX: {t} (the TX tile)").format(t=v.tx_kind.currentText()))
        link = getattr(self.rx_band, "link", None)
        mon = self.monitor_sdr()
        if mon is None or link is None or not link.isChecked():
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
                                                monitor_host=self.show_sdr_dock)
            self.sat_win.row_host = self.sat_row_mode            # v0.45.2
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

    def open_sats(self):
        self.ensure_sats()
        self.sat_win.show()
        self.sat_win.raise_()
        return self.sat_win

    def open_rotator(self):
        """v0.53.0: header key ROTATOR = the ROTATOR window (satellite chosen or tracked, speed of the axes, alarms)."""
        return self.ensure_sats().open_rotator_view()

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

    def align_nb_beacon(self, seen_mhz):
        """v0.26.2: the NB BPSK beacon is seen at seen_mhz instead of 10489.750: the LNB LO of the Settings is
        corrected by the difference (LNB drift), and so are the SDR windows that use it; the spectrum restarts."""
        from rx_band import NB_BEACON_MHZ, BEACON_SEARCH_MHZ
        if time.time() < getattr(self, "align_hold_until", 0.0):
            self.log_line(T("Alignment: wait, the receiver is restarting with the new LO"))
            return                                        # v0.28.4: never twice on a spectrum taken with the old LO
        err = seen_mhz - NB_BEACON_MHZ
        if abs(err) > 0.5:                                # v0.28.2: the manual alignment may go beyond the search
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
            self.log_line(T("No chosen receiver reaches {f:.4f} MHz (RX tiles, or the Pluto / HackRF as TX)")
                          .format(f=mhz))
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
            self.log_line(T("No chosen receiver reaches {f:.4f} MHz (RX tiles, or the Pluto / HackRF as TX)")
                          .format(f=mhz))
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
            return True
        if mode == op_modes.TLM:
            p = getattr(self, "tlm", None)
            if p is not None and p.select_source(sat, dl):
                p.start()                                 # decoder + RX DSP MONITOR with Doppler
                return True
        return False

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
        for wdg, fn in ((rx.source, lambda: rx.source.setCurrentIndex(max(0, rx.source.findData("sdr")))),
                        (rx.receiver, lambda: rx.receiver.findData(kind) >= 0 and
                         rx.receiver.setCurrentIndex(rx.receiver.findData(kind)))):
            fn()
        if abs(rx.lo.value() - lo) > 1e-6:
            rx.lo.setValue(lo)
        rx.dmode.setCurrentIndex(max(0, rx.dmode.findData(mode)))
        rx.dial.setValue(dial)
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
        store = self.store or QtCore.QSettings("SP8ESA", "ESP32-DATV")
        dlg = W.QDialog(self)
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
                           ("rtl", "RTL-SDR"), ("pluto", "ADALM-Pluto"), ("hackrf", "HackRF One"), ("sdrplay", "SDRplay RSP"),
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
            zlist.setText("\n".join(f"{k.replace('mode_', T('mode') + ' ')}: {v} %" for k, v in sorted(z.items()))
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
                           ("pluto", "ADALM-Pluto"), ("sdrplay", "SDRplay (10 MS/s)"), ("hackrf", "HackRF (10 MS/s)"),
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
        rppm = W.QSpinBox()
        rppm.setRange(-200, 200)
        rppm.setSuffix(" ppm")
        rppm.setValue(int(float(store.value("rtl_ppm", 0))))
        rppm.valueChanged.connect(lambda v: store.setValue("rtl_ppm", v))
        P["rtl"].addRow(T("Frequency correction"), rppm)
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
        board = "PLUTO" if self.board == "pluto" else str(self.board).replace("esp32", "").upper()
        on_air = self.controller.state in ("starting", "running")
        rx = self.rx_panel
        running = rx.running()
        # v0.29.1 (26/12, the user): the displays show the receiver / transmitter that is really working. An SDR
        # receiver of a tool (SSTV, SSDV, HSmodem) or of the RX DSP MONITOR tunes the device to its own frequency:
        # the RX display shows that one (dial as on the air, 10 Hz), not the DATV RX field.
        mtx = self.module_tx_kind()
        self.mode_keys_state(running)
        if self.op_mode == op_modes.CW and getattr(self, "cw_win", None) is not None:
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
            self.voice_sync()
            v = self.voice
            self.tx_display.set_state(v.tx_freq.value(), " · ".join((v.tx_mode(), v.tx_kind.currentText().split(" ")[0],
                                      T("VOICE TX"))), "ON AIR", v.on_air(), True, decimals=5)
        elif mtx:
            stx = self.sstv_win.tx
            self.tx_display.set_state(stx.up.value(), " · ".join((stx.side.currentText(), mtx.upper(), "SSTV TX")),
                                      "ON AIR", True, True, decimals=5)
        else:
            self.tx_display.set_state(tx_mhz, " · ".join(x for x in (baud, str(self.value("mod") or "").upper(), board)
                                                         if x), "ON AIR", on_air, True)
        flowing = self.tx_flowing()
        self.tx_live.set_mode("live" if flowing else "")
        self.tx_display.set_pulse(flowing)                # v0.56.0: ON AIR fades slowly only in DVB-S2 on the air
        try:
            import harmonic
            f_tx = float(self.tx_display.text)
            self.tx_display.set_tag(T("×3 HARMONIC") if harmonic.factor(f_tx) == 3 else
                                    T("3 cm FUNDAMENTAL") if harmonic.in_3cm(f_tx) else "")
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
            dev = {"rtl": "RTL", "pluto": "PLUTO", "sdrplay": "SDRplay", "hackrf": "HACKRF", "sim": "SIM"}.get(
                sdr.kind, str(sdr.kind).upper())
            self.rx_display.set_state(self.cw_carrier(), " · ".join(("CW", dev, "RX DSP MONITOR")), "RX", True, True,
                                      decimals=5)
        elif sdr is not None:
            dev = {"rtl": "RTL", "pluto": "PLUTO", "sdrplay": "SDRplay", "hackrf": "HACKRF", "sim": "SIM"}.get(
                sdr.kind, str(sdr.kind).upper())
            self.rx_display.set_state(sdr.dial, " · ".join((sdr.mode, dev, sdr.owner or "SDR")), "RX", True, True,
                                      decimals=5)
        else:
            sub = " · ".join(x for x in (rx.sr.currentText(), rx.source.currentText().split(" · ")[0]) if x)
            self.rx_display.set_state(rx.freq.value(), sub, "LOCK", bool(running and rx.last_lock), running)
        rx_on = self.mode_rx_running(running)
        self.rx_start_button.setChecked(rx_on)
        self.rx_start_button.setText("RX STOP" if rx_on else "RX START")
        if hasattr(self, "band_selector"):
            rxk = rx.source.currentData()
            self.band_selector.update_access(rxk, rx.source.currentText().split(" · ")[0], self.board,
                                             T(BOARD_LABELS.get(self.board, self.board)).split(" (")[0])
        scanning = self.sweep is not None
        self.play_button.setChecked(scanning)
        self.play_button.setText("■ STOP" if scanning else "▶ PLAY")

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
        sig = tuple((p.device, p.key, p.chip) for p in ports) + (bool(found), tuple(sorted(rxp.items())), rx_src,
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
            if b.board == "pluto":
                b.set_state("✓" if found else "—", absent=not found,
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
            "pluto": (("✓ +TX" if self.board == "pluto" else "✓") if found else "—", not found,
                      T(BOARD_LABELS["pluto"]) + " — " + T("it can receive while it transmits (full duplex)")),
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
        W.QMessageBox.about(self, T("Credits and license"),
            f"<b>{APP_TITLE}</b> {EDITION} · v{EDITION_VERSION}<br>"
            "Pd4Pdx · Portsdown 4 - IZ7PDX Edition, desktop version<br><br>"
            "ESP32 DATV transmitter based on <b>ESP32-DATV v0.1.1 by SP8ESA</b><br>https://github.com/SP8ESA/ESP32-DATV<br><br>"
            "License: <b>PolyForm Noncommercial 1.0.0</b><br>Required Notice: Copyright (c) 2026 SP8ESA<br><br>"
            "ESP32-S3 / ESP32-C5 firmware and IZ7PDX edition: Luigi D'Arcangelo IZ7PDX")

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
                if isinstance(w, (W.QDialog, W.QMenu)):
                    return None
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
            views = tuple(v for v in band_views.BAND_ORDER if op_modes.allows(self.op_mode, v))
        menu = W.QMenu(self)
        menu.addSection(T("TX band") if side == "tx" else T("RX band"))
        for v in views:
            rx_ok, tx_ok = band_views.band_access(v, rx_kind, self.board)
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
        if old_view and hasattr(self, "widgets") and not getattr(self, "split_bands", False):
            self.remember_tx_freq(old_view)
        self.spectrum_view = view if view in VIEWS else "qo100"
        beacon = VIEW_BEACON.get(self.spectrum_view)
        if to_beacon and beacon and any(a <= beacon <= b for a, b in BOARD_BANDS[self.board]):
            self.widgets["freq"].setValue(beacon)
        self.bandplan.set_view(self.spectrum_view, self.board)
        self.update_rx_band()
        if self.store:
            self.store.setValue("spectrum", self.spectrum_view)
        if not getattr(self, "split_bands", False) and hasattr(self, "widgets"):
            self.fit_tx_freq()                        # v0.47.3: the DATV TX follows the band
        self.apply_click_rules()
        self.fit_rx_freq()
        self.apply_view_layout()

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
            w.mon_setup = v.apply if (mode == op_modes.VOICE and v is not None) else None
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
        tl = getattr(self, "tlm", None)
        if tl is not None and getattr(tl, "digi_tx", None) is not None and tl.digi_tx.busy():
            return "APRS DIGI"                            # v0.51.0
        return ""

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

    def band_rx_start(self, view):
        """v0.52.0 (the user, 29/12): a band key starts the receiver of the mode at the centre of the band.
        TELEMETRY: its decoder needs a source chosen in its page, so not started here."""
        if view != self.spectrum_view or self.op_mode == op_modes.TLM:
            return
        f = self.band_rx_center(view)
        if f is None:
            return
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

    def fit_bandplan(self):
        """v0.56.0 (the user, 29/12: "the APRS / QO-100 reception page in the MAIN WINDOW is very cut, can we move
        the QO-100 picture and the info somewhere else? let's try"): with TELEMETRY in the main window the band plan
        (the QO-100 picture with its notes) folds away: the receive spectrum under it stays, with the same x scale
        (the band plan keeps its width, only its height goes to 0)."""
        if not hasattr(self, "bandplan"):
            return
        fold = self.op_mode == op_modes.TLM and not self.tlm_detached()
        h = (0, 0) if fold else (190, 205)
        if (self.bandplan.minimumHeight(), self.bandplan.maximumHeight()) != h:
            self.bandplan.setMinimumHeight(h[0])
            self.bandplan.setMaximumHeight(h[1])
            if hasattr(self, "top_dock"):
                QtCore.QTimer.singleShot(0, lambda: self.resizeDocks(
                    [self.top_dock], [self.top_area.sizeHint().height()], QtCore.Qt.Vertical))

    def show_mode_page(self, mode):
        key = "pictures" if mode in op_modes.PICTURE_MODES else "tropo" if mode == op_modes.DATV_TROPO else \
            "voice" if mode == op_modes.VOICE else "tlm" if mode == op_modes.TLM else "cw"
        page = self.mode_pages.get(key)
        if page is None:
            page = self.make_tropo_page() if key == "tropo" else self.make_voice_page() if key == "voice" else \
                self.make_tlm_page() if key == "tlm" else self.make_mode_page(key)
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
        if on == inside:
            page.toggle()
        if self.op_mode in op_modes.PICTURE_MODES:
            if on:
                self.mode_dock.hide()
            else:
                self.show_mode_page(self.op_mode)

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
        i18n.translate_tree(self.voice)
        return self.voice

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
        self.place_tlm(on)
        if self.op_mode == op_modes.TLM:
            self.show_mode_page(op_modes.TLM)
        self.fit_bandplan()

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
        if not ((self.sdr_dock.isVisible() and not self.sdr_dock.isFloating()) or
                (self.mode_dock.isVisible() and not self.mode_dock.isFloating())):
            return
        log_h = self.log_dock.height() if self.log_dock.isVisible() and not self.log_dock.isFloating() else 0
        top_h = self.top_area.sizeHint().height()           # without the central widget the top dock would grow
        free = self.height() - self.menuBar().height() - top_h - log_h - 24
        if free > 120:
            docks, sizes = [self.top_dock], [top_h]
            both = self.sdr_dock.isVisible() and self.mode_dock.isVisible() and not self.mode_dock.isFloating()
            fixed = None                                    # v0.34.0: FONIA page = its own height, the rest
            if both and self.op_mode == op_modes.VOICE and getattr(self, "voice", None) is not None:
                fixed = min(free // 2, self.voice.sizeHint().height() + 40)     # to the RX DSP MONITOR spectrum
            if self.sdr_dock.isVisible() and not self.sdr_dock.isFloating():
                docks.append(self.sdr_dock)
                sizes.append((free - fixed if fixed else int(free * .38)) if both else free)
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
        r = ptt_relay.configure(**self.relay_settings())
        if r is not None and r.error:
            self.log_line(T("PTT relay") + f" {r.port}: {r.error}")
        elif r is not None:
            self.log_line(T("PTT relay") + f": {r.port} {r.line}" + (" " + T("inverted") if r.invert else ""))

    def relay_before_tx(self, what=""):
        import ptt_relay
        if not ptt_relay.before_tx():
            r = ptt_relay.current()
            self.log_line(T("PTT relay not keyed") + f" ({what}): {r.error if r else ''}")

    def relay_tick(self):
        import ptt_relay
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
        section(lay, T("PTT relay on a serial port (RTS / DTR)"))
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
        if mode in ("USB", "LSB") and sw.tx.side.currentText() != mode:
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

    def check_board(self, settings):
        if self.board == "hackrf" and ((self.rx_panel.running() and self.rx_panel.source.currentData() == "hackrf")
                                       or (self.sweep is not None and getattr(self, "sweep_source", "") == "hackrf")):
            raise ValueError(T("HackRF One: half duplex, it is receiving (RX STOP / spectrum STOP first)"))
        port = self.board_port()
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
        if harmonic.in_3cm(settings.freq) and harmonic.factor(settings.freq) == 1:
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
            if harmonic.factor(settings.freq) == 3:          # v0.56.0: 3 cm on the 3rd harmonic of the SDR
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
        w = getattr(self, "sat_win", None)
        if w is not None:
            w.close_monitor()
            if w.rot is not None:
                w.rot.close()
            w.close()
        self.rx_panel.close_window()
        if getattr(self, "voice", None) is not None:     # v0.35.0: the voice TX stops with the window
            self.voice.shutdown()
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
    window = MainWindow(adopt=not args.no_adopt)
    install_crash_guard.window = window
    app.installEventFilter(KeySound(window.sounds, app))       # TIC on every key, as on the Pd4Pdx
    if initial is not None:
        window.populate(initial)

    if str(store.value("start_maximized", "true")).lower() == "true":
        window.showMaximized()                       # full screen work area (10/12)
    else:
        window.show()
    if not os.environ.get("PD4PDX_NO_UPDATE_CHECK"):  # v0.50.0: a newer release on GitHub? (asked in the background)
        window._update_notice = first_run.UpdateNotice(window, store, EDITION_VERSION)
        window._update_notice.start()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
