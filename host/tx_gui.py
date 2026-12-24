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
    from PyQt5 import QtCore, QtGui, QtWidgets as W
except ImportError:
    raise SystemExit("GUI requires PyQt5: python3 -m pip install -r host/requirements-gui.txt")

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
import i18n
from i18n import T
from sysmon import SysMonitor
from freq_display import FreqDisplay, TX_RED, RX_GREEN
from device_tiles import DeviceTile, SideLabel, TX_COLOR, RX_COLOR, receivers_present
from sounds import Sounds, KeySound, EVENTS as SOUND_EVENTS, NAMES as SOUND_NAMES

ZOOM_CHOICES = (100, 110, 125, 150, 175, 200, 225, 250)

PLATFORM_NAME = "Windows" if os.name == "nt" else "Linux"
APP_TITLE = "Pd4Pdx Desktop"
EDITION = "by IZ7PDX"
EDITION_VERSION = "0.26.0"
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
        menu.addAction(T("Credits and license") + "…", self.show_credits)
        self.view_menu = self.menuBar().addMenu(T("View"))
        tools = self.menuBar().addMenu(T("Tools"))
        tools.addAction(T("CW TX (LMX2595 · Pluto · HackRF)") + "…", self.open_cw)
        tools.addAction(T("CW RX (decoder)") + "…", self.open_cw_rx)
        tools.addSeparator()
        tools.addAction(T("SSTV (RX · TX · gallery)") + "…", self.open_sstv)
        tools.addAction(T("HSmodem (DJ0ABR) · NB pictures") + "…", self.open_hsmodem)
        tools.addSeparator()
        tools.addAction(T("Satellites (tracking · rotator · MONITOR SDR · SSTV AUTO)") + "…", self.open_sats)
        tools.addAction(T("QO-100 NB SDR receiver (SSB · CW)") + "…", lambda: self.listen_nb(10489.750))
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
        # TX group (who transmits) and RX group (who receives): independent, they can work at the same time
        heading.addWidget(SideLabel("TX", TX_COLOR))
        self.board_keys = W.QButtonGroup(self)
        self.board_keys.setExclusive(True)
        for key in BOARD_LABELS:
            b = DeviceTile(key, {"pluto": "PLUTO", "hackrf": "HACKRF"}.get(key, key.replace("esp32", "").upper()), "tx")
            b.setToolTip(T(BOARD_LABELS[key]))
            b.clicked.connect(lambda _=False, k=key: self.set_board(k))
            self.board_keys.addButton(b)
            heading.addWidget(b)
            b.board = key
        # v0.25.0: the HackRF One is a DATV TX board like the Pluto (tx_dvbs.py --hackrf); CW/SSTV from the Tools menu
        heading.addSpacing(16)
        heading.addWidget(SideLabel("RX", RX_COLOR))
        self.rx_keys = W.QButtonGroup(self)
        self.rx_keys.setExclusive(True)
        for key, name in (("rtl", "RTL"), ("pluto", "PLUTO"), ("sdrplay", "SDRplay"), ("hackrf", "HACKRF"), ("sim", "SIM")):
            b = DeviceTile(key, name, "rx")
            b.clicked.connect(lambda _=False, k=key: self.choose_rx(k))
            self.rx_keys.addButton(b)
            heading.addWidget(b)
            b.source = key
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
        freq_row = W.QHBoxLayout()
        freq_row.addStretch(1)
        self.tx_display = FreqDisplay("TX", TX_RED)
        self.rx_display = FreqDisplay("RX", RX_GREEN)
        self.tx_display.setToolTip(T("TX frequency (uplink)"))
        self.rx_display.setToolTip(T("RX frequency (downlink)"))
        self.start_button = W.QPushButton("PTT")
        self.start_button.setObjectName("start")
        self.start_button.setCheckable(True)
        self.start_button.setToolTip(T("PTT: press to transmit, press again to stop"))
        self.start_button.clicked.connect(self.ptt_toggle)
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
        self.rx_start_button.clicked.connect(lambda on: self.rx_panel.run_button.setChecked(on))
        for b in (self.start_button, self.stop_button, self.play_button, self.rx_start_button):
            b.setFixedHeight(72)
            b.setMinimumWidth(118)
            f = b.font()
            f.setPointSize(f.pointSize() + 3)
            f.setBold(True)
            b.setFont(f)
        self.stop_button.hide()                  # one PTT key (10/12); kept for the code paths that use it
        freq_row.addWidget(self.start_button)
        freq_row.addSpacing(10)
        freq_row.addWidget(self.tx_display)
        freq_row.addSpacing(16)
        freq_row.addWidget(self.play_button)
        freq_row.addSpacing(16)
        freq_row.addWidget(self.rx_display)
        freq_row.addSpacing(10)
        freq_row.addWidget(self.rx_start_button)
        freq_row.addSpacing(16)
        # spectrum selector (4 views for now): QO-100 WB / NB, 13 cm, 6 cm
        views = W.QGridLayout()
        views.setSpacing(4)
        self.view_keys = W.QButtonGroup(self)
        self.view_keys.setExclusive(True)
        for i, (key, text) in enumerate((("qo100", "WB"), ("qo100nb", "NB"), ("13cm", "13 cm"), ("6cm", "6 cm"))):
            b = W.QToolButton()
            b.setObjectName("viewKey")
            b.setText(text)
            b.setCheckable(True)
            b.setFixedSize(66, 34)
            b.setToolTip(T("Spectrum") + ": " + T(VIEW_LABELS.get(key, key)))
            b.view = key
            b.clicked.connect(lambda _=False, k=key: self.set_spectrum(k, to_beacon=k in ("13cm", "6cm")))
            self.view_keys.addButton(b)
            views.addWidget(b, i // 2, i % 2)
        freq_row.addLayout(views)
        freq_row.addSpacing(10)
        modes = W.QVBoxLayout()
        modes.setSpacing(4)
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
        modes.addWidget(self.sync_key)
        modes.addWidget(self.swap_key)
        freq_row.addLayout(modes)
        freq_row.addStretch(1)
        top_layout.addLayout(freq_row)
        self.display_timer = QtCore.QTimer(self)
        self.display_timer.timeout.connect(self.update_displays)
        self.display_timer.start(200)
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
        QtCore.QTimer.singleShot(400, self.size_monitor_dock)
        self.preview_button.clicked.connect(lambda: (self.preview_dock.show(), self.preview_dock.raise_()))
        # View menu: log, monitor, information over the RX video
        for dock, label in ((self.log_dock, "Log"), (self.preview_dock, "TX PROGRAM · RX monitor")):
            act = dock.toggleViewAction()
            act.setText(T(label))
            self.view_menu.addAction(act)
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
        self.log_dock.visibilityChanged.connect(lambda v: self.store not in (None, False) and not self.isMinimized()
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
        self.rx_band.nb_listen.connect(self.listen_nb)
        self.rx_band.scan_toggled.connect(self.toggle_scan)
        self.rx_band.link.setChecked(str(self.store.value("rx_link", "false")).lower() == "true" if self.store else False)
        self.rx_band.link_toggled.connect(lambda on: self.store and self.store.setValue("rx_link", on))
        self.rx_panel.before_start = self.stop_scan_if_same
        self.rx_panel.busy_check = self.hackrf_busy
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
        self.pan_watch = QtCore.QTimer(self)
        self.pan_watch.setInterval(500)
        self.pan_watch.timeout.connect(self.watch_pan)
        self.pan_watch.start()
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
        self.pluto_timer.timeout.connect(lambda: self.controller.state == "idle" and self.probe_pluto())
        self.pluto_timer.start()
        if not os.environ.get("PD4PDX_NO_PLUTO_PROBE"):
            self.probe_pluto()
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

    def pluto_uri(self):
        return str(self.store.value("pluto_uri", "ip:192.168.3.1")) if self.store else "ip:192.168.3.1"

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

    # --- QO-100 WB receive spectrum ---------------------------------------------------------------------------
    def update_rx_band(self):
        if hasattr(self, "view_keys"):
            for b in self.view_keys.buttons():
                b.setChecked(b.view == self.spectrum_view)
        if hasattr(self, "rx_band"):
            show = self.spectrum_view in ("qo100", "qo100nb")
            self.rx_band.setVisible(show)
            if show and self.rx_band.view != self.spectrum_view:
                was = self.sweep is not None
                self.stop_scan()
                self.rx_band.set_view(self.spectrum_view)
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
        if self.rx_band.link.isChecked() and self.controller.state == "idle":
            from qo100_bandplan import CHANNELS, BEACON_UPLINK, UPLINK_MIN, UPLINK_MAX
            ul = dl - DL_OFFSET
            if abs(ul - BEACON_UPLINK) < 0.9 or not UPLINK_MIN <= ul <= UPLINK_MAX:
                self.log_line(T("RX on the beacon (or outside the WB uplink): the TX slot is not moved"))
                return
            near = min(CHANNELS, key=lambda c: abs(c.uplink - ul))
            self.widgets["freq"].setValue(near.uplink if abs(near.uplink - ul) < 0.06 else round(ul, 3))
            if sr // 1000 in BOARD_RATES.get(self.board, ()):
                self.set_value("baud", sr)
            self.settings_changed()

    def toggle_scan(self, on):
        if not on:
            self.pan_resume = False                       # the user stopped the spectrum: it stays stopped
            self.stop_scan()
            return
        source = self.pan_device()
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
                self.sweep = PanoramaSweep(float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0,
                                           None if str(gain) == "auto" else float(gain),
                                           int(float(self.store.value("rtl_ppm", 0))) if self.store else 0, **rng)
            elif source == "pluto":
                gain = self.store.value("pluto_rx_gain", "auto") if self.store else "auto"
                park = self.pluto_tx_downlink() if self.tx_shares_pan() and not self.rx_band.nb() else None
                if park is not None and park[1] is None:
                    raise ValueError(T("Pluto transmitting above 1500 kS: its RX would change the TX clock, "
                                       "spectrum stopped until the end of the TX"))
                self.sweep = PlutoSweep(float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0,
                                        None if str(gain) == "auto" else float(gain), self.pluto_uri(), **rng)
                if park is not None:
                    self.sweep.park(park[0])              # own downlink only, the rest at the noise floor
            elif source == "hackrf":
                st = self.store
                self.sweep = HackrfWide(float(st.value("lnb_lo", 9750.0)) if st else 9750.0,
                                        int(float(st.value("hackrf_lna", 24))) if st else 24,
                                        int(float(st.value("hackrf_vga", 20))) if st else 20,
                                        bool(st) and str(st.value("hackrf_rx_amp", "false")).lower() == "true", **rng)
            elif source == "sdrplay":
                gain = self.store.value("sdrplay_gain", "auto") if self.store else "auto"
                self.sweep = SdrplayWide(float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0,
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

    def pan_device(self):
        """Receiver of the panorama: the RX one, or another (e.g. the RTL on a splitter while the Pluto receives).
        auto (v0.15.0): the SDRplay gives the whole transponder itself; a narrow receiver (RTL, Pluto) leaves the
        WB spectrum to the BATC online monitor when internet is there, so the RX never stops the spectrum."""
        key, rx = self.pan_key(), self.rx_panel.source.currentData()
        wb = not (hasattr(self, "rx_band") and self.rx_band.nb())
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
        self.rx_watch_t0, self.rx_absent_since = time.time(), None

    # Hand-over times (decided 10/12). After RX START the watch waits RX_GRACE_S (a 125 kS signal locks in ~6 s);
    # the signal is there while LOCK or S/N >= RX_PRESENT_DB; only when it is missing RX_END_S in a row the RX
    # stops and PLAY comes back (a short lock loss with the signal still on the air never ends the RX).
    RX_GRACE_S, RX_END_S, RX_PRESENT_DB, RESUME_S = 10.0, 6.0, 3.0, 0.5

    def watch_pan(self):
        now, rx = time.time(), self.rx_panel
        if self.store and now - self.batc_probe_t > 120:
            self.probe_batc()
        if self.sweep is not None and self.pan_key() == "auto" and not self.pan_tx_parked:
            want = self.pan_device()
            if want != self.sweep_source and not (rx.running() and rx.source.currentData() == want != "sdrplay"):
                self.stop_scan()                          # e.g. internet came back: BATC instead of the RTL sweep
                self.rx_band.scan.setChecked(True)
        if rx.running():
            self.rx_idle_since = None
            same = self.pan_device() == rx.source.currentData()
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
        if self.pan_resume and self.sweep is None and now - self.rx_idle_since >= self.RESUME_S:
            self.pan_resume = False
            self.rx_band.scan.setChecked(True)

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
                theme.dark_title_bar(w, theme.is_dark(self.theme_name))
        self.color_tiles()
        BandplanWidget.dark = theme.is_dark(self.theme_name)
        self.bandplan.update()
        self.update_theme_button()
        self.update_state(self.controller.state)
        if self.store:
            self.store.setValue("theme", self.theme_name)

    def open_cw(self):
        """CW TX window of the LMX2595 (USBDAALBFER): one only, kept while the GUI is open."""
        import cw_window
        if getattr(self, "cw_win", None) is None:
            self.cw_win = cw_window.CwWindow(self.store, qrz=self.qrz)
            i18n.translate_tree(self.cw_win)                 # v0.26.0: 12 languages
            self.cw_win.resize(900, 420)
        self.cw_win.show()
        self.cw_win.raise_()

    def open_cw_hackrf(self):
        """HackRF tile: CW TX window with the HackRF as transmitter (nothing is transmitted until TX CW / TUNE)."""
        self.open_cw()
        i = self.cw_win.tx_kind.findData("hackrf")
        if i >= 0 and self.cw_win.tx_kind.isEnabled():
            self.cw_win.tx_kind.setCurrentIndex(i)

    def open_cw_rx(self):
        import cw_rx_window
        if getattr(self, "cw_rx_win", None) is None:
            self.cw_rx_win = cw_rx_window.CwRxWindow(self.store)
            i18n.translate_tree(self.cw_rx_win)                 # v0.26.0: 12 languages
            self.cw_rx_win.resize(900, 420)
        self.cw_rx_win.show()
        self.cw_rx_win.raise_()

    def open_sstv(self):
        import sstv_window
        if getattr(self, "sstv_win", None) is None:
            self.sstv_win = sstv_window.SstvWindow(self.store, getattr(self, "sounds", None))
            i18n.translate_tree(self.sstv_win)                 # v0.26.0: 12 languages
            self.sstv_win.resize(1400, 860)
        self.sstv_win.show()
        self.sstv_win.raise_()

    def open_sats(self):
        import sat_window
        if getattr(self, "sat_win", None) is None:
            self.sat_win = sat_window.SatWindow(self.store, getattr(self, "sounds", None), self.sstv_for_auto)
            self.sat_win.resize(1500, 900)
        self.sat_win.show()
        self.sat_win.raise_()
        return self.sat_win

    def sstv_for_auto(self):
        self.open_sstv()
        return self.sstv_win

    def listen_nb(self, dl_mhz):
        """QO-100 NB: the SDR receiver of the Satellites window (MONITOR SDR) in USB on dl_mhz, LO of the LNB."""
        w = self.open_sats()
        w.listen(dl_mhz, "USB", "QO-100 NB", float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0)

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
                           ("lmx", "LMX2595 (USBDAALBFER)"), ("sounds", T("Sounds"))):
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
        puri.setToolTip("ip:192.168.3.1 · usb: (libiio)")
        puri.editingFinished.connect(lambda: (store.setValue("pluto_uri", puri.text().strip() or "ip:192.168.3.1"),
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
        self.tx_display.set_state(tx_mhz, " · ".join(x for x in (baud, str(self.value("mod") or "").upper(), board) if x),
                                  "ON AIR", on_air, True)
        rx = self.rx_panel
        running = rx.running()
        sub = " · ".join(x for x in (rx.sr.currentText(), rx.source.currentText().split(" · ")[0]) if x)
        self.rx_display.set_state(rx.freq.value(), sub, "LOCK", bool(running and rx.last_lock), running)
        self.rx_start_button.setChecked(running)
        self.rx_start_button.setText("RX STOP" if running else "RX START")
        scanning = self.sweep is not None
        self.play_button.setChecked(scanning)
        self.play_button.setText("■ STOP" if scanning else "▶ PLAY")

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
        self.refresh_boards(force=True)

    def color_tiles(self):
        c = theme.colors(self.theme_name)
        for group in (getattr(self, "board_keys", None), getattr(self, "rx_keys", None)):
            if group is not None:
                for b in group.buttons():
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

    def follow_frequency(self):
        view = view_for_frequency(self.widgets["freq"].value(), self.spectrum_view)
        if view and view != self.spectrum_view:
            self.set_spectrum(view)

    def set_spectrum(self, view, to_beacon=False):
        """to_beacon (view chosen in the settings): TX on the official beacon of the band, if the board has that band."""
        self.spectrum_view = view if view in VIEWS else "qo100"
        beacon = VIEW_BEACON.get(self.spectrum_view)
        if to_beacon and beacon and any(a <= beacon <= b for a, b in BOARD_BANDS[self.board]):
            self.widgets["freq"].setValue(beacon)
        self.bandplan.set_view(self.spectrum_view, self.board)
        self.update_rx_band()
        if self.store:
            self.store.setValue("spectrum", self.spectrum_view)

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
        bands = BOARD_BANDS[self.board]
        half = settings.baud * 1.35 / 2e6
        if not any(a <= settings.freq - half and settings.freq + half <= b for a, b in bands):
            raise ValueError(T("Frequency outside the bands of the selected board") + " (" + T(BOARD_LABELS[self.board]) + ": "
                             + ", ".join(f"{a:g}–{b:g} MHz" for a, b in bands) + ")")
        if nb_blocked(settings.freq, settings.baud * 1.35):
            raise ValueError(T("QO-100 NB (2400.000–2400.500 MHz): narrow signals only, no DATV"))
        if settings.mod not in BOARD_MODS[self.board]:
            raise ValueError(T("Modulation not supported by the selected board") + f": {settings.mod.upper()}")

    def restart_gui(self):
        if self.controller.state != "idle":
            W.QMessageBox.information(self, T("Settings"), T("Restart is not possible during TX: the change will apply at the next start."))
            return
        self.save_preferences()
        self.stop_source_test()
        self.preview.decoder.stop()
        subprocess.Popen([sys.executable, "-B"] + sys.argv, cwd=os.getcwd(),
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

    def size_monitor_dock(self):
        """TX PROGRAM · RX monitor: the width the user left (dragged), else 46 % of the window (12/12: more room for
        the videos, the TX and Source panels are compact)."""
        saved = int(float(self.store.value("monitor_w", 0))) if self.store not in (None, False) else 0
        width = saved if saved >= 360 else max(500, int(self.width() * 0.46))
        self.resizeDocks([self.preview_dock], [width], QtCore.Qt.Horizontal)

    def closeEvent(self, event):
        if self.store not in (None, False) and self.preview_dock.isVisible() and not self.preview_dock.isFloating():
            self.store.setValue("monitor_w", self.preview_dock.width())
        self.sysmon.gpu.stop()
        self.rx_panel.close_window()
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
    """An exception in a Qt slot makes PyQt5 abort the whole program (no console with pythonw: it just vanishes).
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
    app = W.QApplication(sys.argv[:1])
    crash_log = install_crash_guard()
    icon = Path(__file__).with_name("esp32_datv.ico")
    if icon.exists():
        app.setWindowIcon(QtGui.QIcon(str(icon)))
    apply_theme(app, str(store.value("theme", "pd4pdx")) or "pd4pdx")
    window = MainWindow(adopt=not args.no_adopt)
    install_crash_guard.window = window
    app.installEventFilter(KeySound(window.sounds, app))       # TIC on every key, as on the Pd4Pdx
    if initial is not None:
        window.populate(initial)

    class DarkTitles(QtCore.QObject):
        """Dark Windows title bar on every window of the program (main, settings, floating monitor...)."""

        def eventFilter(self, obj, event):
            if event.type() == QtCore.QEvent.Show and isinstance(obj, W.QWidget) and obj.isWindow():
                theme.dark_title_bar(obj, theme.is_dark(window.theme_name))
            return False

    titles = DarkTitles(app)
    app.installEventFilter(titles)
    if str(store.value("start_maximized", "true")).lower() == "true":
        window.showMaximized()                       # full screen work area (10/12)
    else:
        window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
