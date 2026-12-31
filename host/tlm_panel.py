"""TELEMETRY page of the main window (v0.37.0): UmKA-1 (RS40S) GMSK 9600 / 4800 USP telemetry.

Receiver = the RX DSP MONITOR on the UmKA-1 telemetry downlink (437.625 MHz, Doppler from the orbit), read through an
IQ tap of its channel: FM discriminator -> usp.GmskBits -> usp.Deframer -> umka_tlm.Sink (CSV log and pictures).
A recording (FM audio, e.g. a SatNOGS .ogg) can be decoded too. Receive only."""
import os
import queue
import threading
import time

import numpy as np
from qt import QtCore, QtGui
from qt import QtWidgets as W

import ao40_tlm
import mission_control
import packet_tlm
import umka_tlm
import usp
from ax25 import header as ax25_header
from i18n import T

SATS = {"UMKA-1": {"dl": 437.625, "modes": (("GMSK USP 9600", 9600), ("GMSK USP 4800", 4800))}}
UMKA = "UMKA-1"


def catalogue(txs=None):
    """v0.40.0: [(name, [(label, cfg)])]: UmKA-1 (USP), the AX.25 satellites of the transmitter list, then the
    terrestrial APRS / packet channels (tropo). cfg = {'kind': 'usp'|'ax25', 'baud'|'mode', 'dl', 'free'}."""
    if txs is None:
        try:
            import sat_track
            txs = sat_track.read_tx()
        except Exception:
            txs = {}
    out = [(UMKA, [(f"{lab} · {SATS[UMKA]['dl']:.3f} MHz", {"kind": "usp", "baud": b, "dl": SATS[UMKA]["dl"]})
                   for lab, b in SATS[UMKA]["modes"]])]
    for name, rows in ao40_tlm.sources(txs).items():          # v0.42.0: QO-100 PSK beacon, FUNcube (AO-40 format)
        out.append((name, [(lab, {"kind": "ao40", "mode": m, "dl": dl}) for lab, m, dl, _lnb in rows]))
    for name, rows in packet_tlm.sources(txs).items():
        if name != UMKA:
            ent = [(lab, {"kind": "ax25", "mode": m, "dl": dl}) for lab, m, dl in rows]
            old = [x for x in out if x[0] == name]
            if old:
                old[0][1].extend(ent)
            else:
                out.append((name, ent))
    out.append((packet_tlm.TERRESTRIAL, [(lab, {"kind": "ax25", "mode": m, "dl": f, "free": True})
                                         for lab, f, m in packet_tlm.TERRESTRIAL_CH]))
    return out

# (key, label, unit) of the values table, in groups
GROUPS = (
    ("On board", (("OBC_TIME", "On-board clock (UTC)", ""), ("UPTIME_S", "Uptime", "s"),
                  ("OBC_TEMP_C", "OBC temperature", "°C"), ("BAUD", "Downlink speed", "bit/s"),
                  ("TLM_CNT", "Telemetry counter", ""), ("PS_RESETS", "Power supply resets", ""),
                  ("SUN", "Sun / shadow", ""))),
    ("Battery", (("BAT_V", "Battery voltage", "V"), ("BAT_MA", "Battery current", "mA"),
                 ("BEACON_VBAT_V", "Battery (beacon)", "V"),
                 ("F_CARICATORE", "Charger", ""), ("F_BAT_MINIMA", "Battery low", ""),
                 ("F_BAT_CRITICA", "Battery critical", ""))),
    ("Solar panels", (("SB1_V", "Panel 1", "V"), ("SB1_MA", "Panel 1", "mA"), ("SB2_V", "Panel 2", "V"),
                      ("SB2_MA", "Panel 2", "mA"), ("SB3_V", "Panel 3", "V"), ("SB3_MA", "Panel 3", "mA"))),
    ("Power channels", (("CH1_MA", "Channel 1", "mA"), ("CH2_MA", "Channel 2", "mA"), ("CH3_MA", "Channel 3", "mA"),
                        ("CH4_MA", "Channel 4", "mA"), ("F_CH1", "Channel 1", ""), ("F_CH2", "Channel 2", ""),
                        ("F_CH3", "Channel 3", ""), ("F_CH4", "Channel 4", ""))),
    ("Battery temperatures (raw)", (("T_BAT1_RAW", "Sensor 1", ""), ("T_BAT2_RAW", "Sensor 2", ""),
                                    ("T_BAT3_RAW", "Sensor 3", ""), ("T_BAT4_RAW", "Sensor 4", ""))),
)
ON_OFF = {"SI": "YES", "NO": "NO", "ON": "ON", "OFF": "OFF", "SOLE": "SUN", "OMBRA": "SHADOW"}



BIG = 1.3                                                # v0.47.4: telemetry controls 30 % larger


def enlarge(wd, k=BIG, height=40):
    f = wd.font()
    size = f.pointSizeF() if f.pointSizeF() > 0 else 9.0
    f.setPointSizeF(size * k)
    wd.setFont(f)
    wd.setMinimumHeight(height)

class TlmChain:
    """IQ (complex at fs, centred on the signal) or FM audio -> decoded UmKA-1 frames. No Qt, no threads."""

    def __init__(self, fs, baud=9600, write=True, src="SDR"):
        self.fs, self.baud = float(fs), baud
        self.bits = usp.GmskBits(self.fs, baud)
        self.dfr = usp.Deframer()
        self.sink = umka_tlm.Sink(src, write=write)
        self.prev = np.complex64(0)
        self.level = 0.0

    def push_iq(self, iq):
        iq = np.asarray(iq, np.complex64)
        if len(iq) == 0:
            return []
        z = np.concatenate([[self.prev], iq])
        self.prev = iq[-1]
        self.level = float(10 * np.log10(np.mean(np.abs(iq) ** 2) + 1e-20))
        d = np.angle(z[1:] * np.conj(z[:-1])).astype(np.float32)        # discriminator (any scale: GmskBits normalises)
        return self.push_audio(d)

    def push_audio(self, a):
        out = []
        for r in self.dfr.push(self.bits.push(np.asarray(a, np.float32))):
            fr = self.sink.add(r["ax25"])
            if fr is not None:
                fr["RS_FIXED"] = r["rs_fixed"]
                out.append(fr)
        return out


class Worker(threading.Thread):
    """Decodes off the GUI thread: from an SdrAudio IQ tap, or from a recording."""

    def __init__(self, chain, sdr=None, audio=None, rate=1.0):
        super().__init__(daemon=True)
        self.chain, self.sdr, self.audio, self.rate = chain, sdr, audio, rate
        self.q = queue.Queue()
        self.running = True
        self.tap = sdr.add_iq_tap() if sdr is not None else None

    def run(self):
        try:
            if self.audio is not None:
                if hasattr(self.chain, "prime_audio"):
                    self.chain.prime_audio(self.audio)
                blk = int(self.chain.fs * 0.5)
                for i in range(0, len(self.audio), blk):
                    if not self.running:
                        break
                    for fr in self.chain.push_audio(self.audio[i:i + blk]):
                        self.q.put(("frame", fr))
                    self.q.put(("progress", min(1.0, (i + blk) / len(self.audio))))
                self.q.put(("end", ""))
                return
            while self.running:
                x = self.sdr.take_iq_tap(self.tap)
                if len(x):
                    for fr in self.chain.push_iq(x):
                        self.q.put(("frame", fr))
                    self.q.put(("level", self.chain.level))
                else:
                    time.sleep(0.05)
        except Exception as e:                          # shown in the page, never a crash of the GUI
            self.q.put(("error", f"{type(e).__name__}: {e}"))

    def stop(self):
        self.running = False
        if self.sdr is not None and self.tap is not None:
            self.sdr.remove_iq_tap(self.tap)


class BigMapWindow(W.QWidget):
    """v0.51.0: the APRS map alone, as large as the screen (wheel = zoom, drag = move, right click = views)."""

    def __init__(self, store=None):
        super().__init__(None, QtCore.Qt.Window)
        self.setWindowTitle("Pd4Pdx Desktop · APRS " + T("map"))
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.map = mission_control.MapTile()
        self.map.set_store(store)
        lay.addWidget(self.map)
        self.resize(1400, 900)


class TelemetryPanel(W.QWidget):
    """Satellite + mode, RX START / STOP (RX DSP MONITOR), decode a recording, values, frame log, console, picture."""

    def __init__(self, store=None, sats_host=None, log=None, sounds=None, parent=None, band_host=None, txs=None,
                 view_host=None):
        super().__init__(parent)
        self.band_host = band_host                      # v0.40.0: RX DSP MONITOR on a free frequency (terrestrial)
        self.cat = catalogue(txs)
        self.stations = packet_tlm.Stations()
        self.lines = []
        self.setObjectName("telemetryPanel")
        self.store, self.sats_host, self.log, self.sounds = store, sats_host, log, sounds
        self.view_host = view_host
        self.worker, self.sdr, self.chain = None, None, None
        self.values, self.n_frames, self.n_tlm, self.last_t = {}, 0, 0, None
        self.img_dirty, self.last_img_save = False, 0.0
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)

        top = W.QHBoxLayout()
        top.addWidget(W.QLabel(T("Satellite")))
        self.sat = W.QComboBox()
        for name, _rows in self.cat:
            label = T(name) if name == packet_tlm.TERRESTRIAL else name
            if name == "QO-100":                          # v0.45.0: well visible (AO-40 format beacon)
                label = "QO-100 · " + T("BPSK beacon (AO-40 format)")
            self.sat.addItem(label, name)
        top.addWidget(self.sat)
        self.mode = W.QComboBox()
        self.mode.setMinimumContentsLength(28)
        self.mode.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        top.addWidget(self.mode)
        self.freq = W.QDoubleSpinBox()                    # v0.40.0: terrestrial channels: free frequency
        self.freq.setDecimals(4)
        self.freq.setRange(1.0, 6000.0)
        self.freq.setSuffix(" MHz")
        top.addWidget(self.freq)
        self.sat.currentIndexChanged.connect(self.fill_modes)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.start_btn = W.QPushButton("▶ RX START")
        self.start_btn.setCheckable(True)
        self.start_btn.toggled.connect(self.toggle)
        top.addWidget(self.start_btn)
        self.file_btn = W.QPushButton(T("Decode a recording") + "…")
        self.file_btn.clicked.connect(self.choose_file)
        top.addWidget(self.file_btn)
        self.folder_btn = W.QPushButton(T("Open folder"))
        self.folder_btn.clicked.connect(self.open_folder)
        top.addWidget(self.folder_btn)
        top.addStretch(1)
        lay.addLayout(top)
        for i in range(top.count()):                     # v0.47.4: controls ~30 % larger (the user, 27/12)
            wd = top.itemAt(i).widget()
            if wd is not None:
                enlarge(wd)

        self.aprs_row = W.QWidget()                       # v0.51.0: APRS: big map, sounds, digipeater
        ar = W.QHBoxLayout(self.aprs_row)
        ar.setContentsMargins(0, 0, 0, 0)
        self.bigmap_btn = W.QPushButton("🗺 " + T("Big map"))
        self.bigmap_btn.clicked.connect(self.open_big_map)
        ar.addWidget(self.bigmap_btn)
        self.snd_box = W.QCheckBox(T("Sounds (new station, message for me, digipeated)"))
        self.snd_box.setChecked(self.get("aprs_sounds", "true") == "true")
        self.snd_box.toggled.connect(lambda on: self.put("aprs_sounds", "true" if on else "false"))
        ar.addWidget(self.snd_box)
        ar.addSpacing(20)
        self.digi_btn = W.QPushButton("DIGI OFF")
        self.digi_btn.setCheckable(True)
        self.digi_btn.toggled.connect(self.digi_toggled)
        ar.addWidget(self.digi_btn)
        self.digi_set = W.QPushButton(T("Digipeater") + "…")
        self.digi_set.clicked.connect(self.digi_settings)
        ar.addWidget(self.digi_set)
        self.digi_state = W.QLabel("")
        ar.addWidget(self.digi_state)
        ar.addStretch(1)
        lay.addWidget(self.aprs_row)
        self.digi, self.digi_tx, self.big_map = None, None, None
        self.saved_at = 0.0

        self.state = W.QLabel(T("stopped"))
        self.state.setObjectName("tlmState")
        f = self.state.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.state.setFont(f)
        lay.addWidget(self.state)

        self.tabs = W.QTabWidget()                       # v0.39.0: MISSION CONTROL (graphics) + DATA (tables)
        self.tabs.setObjectName("tlmTabs")
        self.tabs.setStyleSheet("QTabBar::tab { padding: 9px 22px; font-size: 13pt; font-weight: bold; }")
        lay.addWidget(self.tabs, 1)
        self.dash = mission_control.Dashboard()
        self.pdash = mission_control.PacketDashboard()
        self.pdash.map.set_store(self.store)              # v0.48.0: map type remembered (aprs_map)
        self.dash_stack = W.QStackedWidget()
        self.dash_stack.addWidget(self.dash)
        self.dash_stack.addWidget(self.pdash)
        self.bdash = mission_control.BeaconDashboard()     # v0.42.0: AO-40 format beacons
        self.dash_stack.addWidget(self.bdash)
        self.tabs.addTab(self.dash_stack, "MISSION CONTROL")
        body = W.QSplitter(QtCore.Qt.Horizontal)
        self.tabs.addTab(body, T("DATA"))
        self.history = []
        self.table = W.QTreeWidget()
        self.table.setHeaderLabels([T("Value"), "", T("Unit")])
        self.table.setRootIsDecorated(True)
        self.items = {}
        for g, rows in GROUPS:
            gi = W.QTreeWidgetItem([T(g)])
            gi.setFirstColumnSpanned(True)
            self.table.addTopLevelItem(gi)
            for key, label, unit in rows:
                it = W.QTreeWidgetItem([T(label), "—", unit])
                gi.addChild(it)
                self.items[key] = it
            gi.setExpanded(True)
        self.table.header().setSectionResizeMode(0, W.QHeaderView.ResizeToContents)
        self.table.setColumnWidth(1, 190)
        self.st_tree = W.QTreeWidget()                   # v0.40.0: packet modes: the heard stations
        self.st_tree.setHeaderLabels([T("Station"), T("Last"), "km", "AZ", T("Type"), T("Frames"), T("Info")])
        self.st_tree.setRootIsDecorated(False)
        self.left_stack = W.QStackedWidget()
        self.left_stack.addWidget(self.table)
        self.left_stack.addWidget(self.st_tree)
        self.blocks_view = W.QPlainTextEdit()              # v0.42.0: the decoded beacon blocks, as text
        self.blocks_view.setReadOnly(True)
        self.blocks_view.setMaximumBlockCount(2000)
        self.blocks_view.setFont(QtGui.QFont("Consolas", 10))
        self.left_stack.addWidget(self.blocks_view)
        body.addWidget(self.left_stack)

        mid = W.QSplitter(QtCore.Qt.Vertical)
        self.frames = W.QTreeWidget()
        self.frames.setHeaderLabels([T("Time (UTC)"), T("Messages"), T("Bytes"), "RS"])
        self.frames.setRootIsDecorated(False)
        mid.addWidget(self.frames)
        self.console = W.QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(400)
        self.console.setPlaceholderText(T("On-board console"))
        mid.addWidget(self.console)
        body.addWidget(mid)

        right = W.QWidget()
        rl = W.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.pic = W.QLabel(T("No picture yet"))
        self.pic.setAlignment(QtCore.Qt.AlignCenter)
        self.pic.setMinimumSize(240, 180)
        self.pic.setStyleSheet("background:#05080c; color:#7f8c99;")
        rl.addWidget(self.pic, 1)
        self.pic_info = W.QLabel("")
        self.pic_info.setWordWrap(True)
        rl.addWidget(self.pic_info)
        body.addWidget(right)
        body.setSizes([380, 420, 320])

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.poll)
        self.fill_modes()

    # --- sources (v0.40.0) ------------------------------------------------------------------------------------------
    def sat_name(self):
        return self.sat.currentData() or self.sat.currentText()

    def select_source(self, sat, dl):
        """v0.45.2: choose satellite and source on the downlink dl (MHz) from the SATELLITES window; False if absent."""
        i = self.sat.findData(sat)
        if i < 0:
            i = self.sat.findData(str(sat).upper())
        if i < 0:
            return False
        self.sat.setCurrentIndex(i)
        for j in range(self.mode.count()):
            c = self.mode.itemData(j) or {}
            if abs(float(c.get("dl", 0)) - dl) < 0.003:
                self.mode.setCurrentIndex(j)
                return True
        return False

    def cfg(self):
        return self.mode.currentData() or {"kind": "usp", "baud": 9600, "dl": SATS[UMKA]["dl"]}

    def is_packet(self):
        return self.cfg()["kind"] == "ax25"

    def is_beacon(self):
        return self.cfg()["kind"] == "ao40"

    def fill_modes(self):
        rows = dict(self.cat).get(self.sat_name(), [])
        self.mode.blockSignals(True)
        self.mode.clear()
        for label, cfg in rows:
            self.mode.addItem(T(label) if cfg.get("free") else label, cfg)
        self.mode.blockSignals(False)
        self.mode_changed()

    def mode_changed(self):
        c = self.cfg()
        free = bool(c.get("free"))
        self.freq.setVisible(free)
        if free:
            key = "tlm_free_" + c["mode"].replace(" ", "_") + "_" + f"{c['dl']:.3f}"
            v = self.store.value(key, c["dl"]) if self.store not in (None, False) else c["dl"]
            self.freq.setValue(float(v))
        pk = self.is_packet()
        self.aprs_row.setVisible(pk)
        if not pk and self.digi_btn.isChecked():
            self.digi_btn.setChecked(False)
        page = 2 if self.is_beacon() else 1 if pk else 0
        self.dash_stack.setCurrentIndex(page)
        self.left_stack.setCurrentIndex(page)
        if self.running():
            self.stop()

    def freq_mhz(self):
        c = self.cfg()
        return self.freq.value() if c.get("free") else c["dl"]

    def my_ll(self):
        try:
            import tropo
            loc = str(self.store.value("locator", "")) if self.store not in (None, False) else ""
            return tropo.loc_to_ll(loc) if loc else None
        except Exception:
            return None

    def make_chain(self, fs, src):
        c = self.cfg()
        if c["kind"] == "usp":
            return TlmChain(fs, c["baud"], src=src)
        if c["kind"] == "ao40":
            return ao40_tlm.Ao40Chain(fs, c["mode"], src=src, freq=self.freq_mhz())
        return packet_tlm.PacketChain(fs, c["mode"], src=src, freq=self.freq_mhz())

    # --- receiver --------------------------------------------------------------------------------------------------
    def running(self):
        return self.worker is not None

    def set_button(self, on):
        self.start_btn.blockSignals(True)
        self.start_btn.setChecked(on)
        self.start_btn.blockSignals(False)
        self.start_btn.setText("■ RX STOP" if on else "▶ RX START")

    def toggle(self, on):
        self.start() if on else self.stop()

    def start(self):
        """RX DSP MONITOR on the telemetry downlink (FM, Doppler), then the decoder on its IQ."""
        self.stop()
        w = self.sats_host() if self.sats_host else None
        if w is None:
            self.state.setText(T("No satellite window"))
            self.set_button(False)
            return False
        c = self.cfg()
        if c.get("free"):                                  # v0.40.0: terrestrial APRS / packet (tropo)
            f = self.freq_mhz()
            if self.store not in (None, False):
                self.store.setValue("tlm_free_" + c["mode"].replace(" ", "_") + "_" + f"{c['dl']:.3f}", f)
            ok = self.band_host(f) if self.band_host else (w.listen(f, "FM", c["mode"], 0.0) or True)
            if ok is False:
                self.state.setText(T("No chosen receiver reaches {f:.4f} MHz").format(f=f))
                self.set_button(False)
                return False
        else:
            match = "USP %d" % c["baud"] if c["kind"] == "usp" else "BPSK" if c["kind"] == "ao40" else ""
            mode = "USB" if c["kind"] == "ao40" else "FM"      # BPSK: SSB channel (heard as the usual tone)
            if not w.listen_tx(self.sat_name(), match, mode=mode, dl=c["dl"]):
                self.state.setText(T("Transmitter not in the list") + f": {match or c['mode']}")
                self.set_button(False)
                return False
        if w.mon is None:
            self.state.setText(w.mstate.text() or T("receiver not open"))
            self.set_button(False)
            return False
        self.reset()
        self.attach(w.mon)
        if self.view_host is not None:                     # v0.45.1: the spectrum goes to the band listened to
            self.view_host(f if c.get("free") else c["dl"])
        self.set_button(True)
        return True

    def reset(self):
        """A new reception or recording: counters, log, console and values start again."""
        self.values, self.n_frames, self.n_tlm, self.last_t = {}, 0, 0, None
        self.history = []
        self.stations = packet_tlm.Stations(self.my_ll())
        self.stations_kept = self.is_packet() and self.sat_name() == packet_tlm.TERRESTRIAL
        if self.stations_kept:
            self.stations.load()                          # v0.51.0: the stations of the last 48 h
            for s in self.stations.recent():
                self.fill_station(s)
        self.lines = []
        self.n_fixed = 0
        self.beacon = {"unc": 0, "crc": 0, "fec": 0, "rs": 0, "title": "", "text": []}
        self.blocks_view.clear()
        self.st_tree.clear()
        self.show_dash()
        self.frames.clear()
        self.console.clear()
        for it in self.items.values():
            it.setText(1, "—")
        self.pic.clear()
        self.pic.setText(T("No picture yet"))
        self.pic_info.setText("")

    def attach(self, sdr):
        """Decoder on the IQ of this receiver (again when the RX DSP MONITOR reopens)."""
        if self.worker is not None:
            self.worker.stop()
        self.sdr = sdr
        self.chain = self.make_chain(sdr.mid, getattr(sdr, "kind", "SDR"))
        self.worker = Worker(self.chain, sdr=sdr)
        self.worker.start()
        self.state.setText(T("Searching") + f" · {self.sat.currentText()} · {sdr.dial:.4f} MHz")
        self.stations.my_ll = self.my_ll()
        self.timer.start()
        if self.log:
            self.log(f"TELEMETRY: {self.sat.currentText()} {self.mode.currentText()} on {getattr(sdr, 'kind', 'SDR')}")

    def stop(self, close_monitor=True):
        if self.worker is not None:
            self.worker.stop()
        self.worker = None
        if close_monitor and self.sdr is not None and self.sats_host:
            w = self.sats_host()
            if w is not None and w.mon is self.sdr:
                w.close_monitor()
        self.sdr = None
        self.save_pictures()
        self.timer.stop()
        if getattr(self, "stations_kept", False) and self.stations.by:   # only a list made on the terrestrial channels
            self.stations.save()                          # v0.51.0
        self.set_button(False)
        if self.n_frames == 0:
            self.state.setText(T("stopped"))
        self.show_dash()

    def choose_file(self):
        path, _ = W.QFileDialog.getOpenFileName(self, T("Decode a recording"), "",
                                                T("FM audio") + " (*.ogg *.wav *.flac *.mp3)")
        if path:
            self.decode_file(path)

    def decode_file(self, path):
        """FM audio recording (SatNOGS .ogg, own WAV): decoded at full speed in the background."""
        import sstv
        self.stop()
        try:
            a = sstv.read_audio(path, fs=48000)
        except Exception as e:
            self.state.setText(f"{T('Recording')}: {e}")
            return False
        self.reset()
        self.chain = self.make_chain(48000, "FILE " + os.path.basename(path))
        self.worker = Worker(self.chain, audio=a)
        self.worker.start()
        self.state.setText(T("Decoding") + f" {os.path.basename(path)} …")
        self.timer.start()
        return True

    # --- results ---------------------------------------------------------------------------------------------------
    def poll(self):
        w = self.worker
        if w is None:
            return
        if self.sdr is not None and self.sats_host:            # the RX DSP MONITOR reopened (retune, new receiver)
            sw = self.sats_host()
            if sw is not None and sw.mon is not None and sw.mon is not self.sdr:
                self.attach(sw.mon)
                return
            if sw is not None and sw.mon is None:
                self.stop(close_monitor=False)
                self.state.setText(T("RX DSP MONITOR stopped"))
                return
        level = None
        while True:
            try:
                kind, v = w.q.get_nowait()
            except queue.Empty:
                break
            if kind == "frame":
                self.add_frame(v)
            elif kind == "level":
                level = v
            elif kind == "progress":
                self.state.setText(T("Decoding") + f" {v * 100:.0f} % · {self.n_frames} " + T("frames"))
            elif kind == "end":
                self.worker = None
                self.timer.stop()
                self.save_pictures()
                more = (f", {len(self.stations.by)} " + T("stations")) if self.is_packet() else \
                    (f", CRC OK {self.beacon['crc']}, FEC {self.beacon['fec']}") if self.is_beacon() else \
                    (f", {self.n_tlm} " + T("with telemetry"))
                self.state.setText(T("Recording decoded") + f": {self.n_frames} " + T("frames") + more)
                self.show_dash()
                return
            elif kind == "error":
                self.state.setText(v)
        if self.sdr is not None:
            age = "" if self.last_t is None else " · " + T("last frame") + f" {time.time() - self.last_t:.0f} s"
            self.state.setText(f"{self.sat.currentText()} · {self.sdr.dial:.4f} MHz · {self.n_frames} " +
                               T("frames") + age + ("" if level is None else f" · {level:.0f} dBFS"))
        self.show_dash()
        if self.img_dirty and time.time() - self.last_img_save > 5:
            self.save_pictures()

    def add_frame(self, fr):
        self.n_frames += 1
        self.last_t = time.time()
        if "AX25" in fr:                                  # v0.40.0: AX.25 / APRS
            return self.add_packet(fr)
        if "AO40" in fr:                                  # v0.42.0: QO-100 PSK beacon / FUNcube
            return self.add_block(fr)
        msgs = [m for m in fr.get("MSG", [])]
        it = W.QTreeWidgetItem([fr.get("RX_UTC", "")[11:], " ".join(msgs), str(fr.get("FRAME_LEN", "")),
                                str(fr.get("RS_FIXED", ""))])
        self.frames.insertTopLevelItem(0, it)
        while self.frames.topLevelItemCount() > 300:
            self.frames.takeTopLevelItem(self.frames.topLevelItemCount() - 1)
        if "CONSOLE" in fr:
            self.console.appendPlainText(f"[{fr.get('RX_UTC', '')[11:]}] {fr['CONSOLE'].strip()}")
        if any(m.startswith("FILE") for m in msgs):
            self.img_dirty = True
        if "BAT_V" in fr or "OBC_TIME" in fr:
            self.n_tlm += 1
            self.values.update(fr)
            t = mission_control.num(self.values.get("OBC_TS"))
            if t:
                self.history = [h for h in self.history if h[0] != t] + [(t, dict(self.values))]
                self.history.sort(key=lambda h: h[0])
                del self.history[:-2000]
            self.show_values()
        if self.sounds is not None and self.n_frames == 1:
            try:
                self.sounds.play("lock")
            except Exception:
                pass

    def add_block(self, fr):
        a = fr["AO40"]
        b = self.beacon
        if a["kind"] == "UNCODED":
            b["unc"] += 1
            b["crc"] += int(a["ok"])
        else:
            b["fec"] += 1
            b["rs"] += a["fixed"]
        title, lines = ao40_tlm.describe(a["data"], a["kind"])
        good = a["ok"]
        if good:
            b["title"] = f"{fr['RX_UTC'][11:]} · {a['kind']} · {title}".rstrip(" ·")
            b["text"] = lines
        state = ("CRC OK" if a["ok"] else "CRC ERR") if a["kind"] == "UNCODED" else f"RS {a['fixed']}"
        txt = f"{a['kind']} {state} · {title or (lines[0][:60] if lines else '')}"
        self.lines.insert(0, (fr["RX_UTC"][11:], txt))
        del self.lines[200:]
        it = W.QTreeWidgetItem([fr["RX_UTC"][11:], txt[:120], str(len(a["data"])), str(a["fixed"])])
        self.frames.insertTopLevelItem(0, it)
        while self.frames.topLevelItemCount() > 300:
            self.frames.takeTopLevelItem(self.frames.topLevelItemCount() - 1)
        self.blocks_view.appendPlainText(f"[{fr['RX_UTC']}] {a['kind']} {state} {title}\n" + "\n".join(lines) + "\n")
        if self.sounds is not None and self.n_frames == 1:
            try:
                self.sounds.play("lock")
            except Exception:
                pass

    def add_packet(self, fr):
        r = fr["AX25"]
        self.n_fixed += r.get("fixed", 0)
        new = r["src"] not in self.stations.by
        s = self.stations.add(r)
        self.aprs_events(r, new)
        txt = f"{ax25_header(r)}: {r['text']}"
        self.lines.insert(0, (fr["RX_UTC"][11:], txt))
        del self.lines[200:]
        it = W.QTreeWidgetItem([fr["RX_UTC"][11:], txt[:120], str(fr["FRAME_LEN"]), "1 bit" if r["fixed"] else ""])
        self.frames.insertTopLevelItem(0, it)
        while self.frames.topLevelItemCount() > 300:
            self.frames.takeTopLevelItem(self.frames.topLevelItemCount() - 1)
        self.console.appendPlainText(f"[{fr['RX_UTC'][11:]}] {txt}")
        self.fill_station(s)
        if self.sounds is not None and self.n_frames == 1:
            try:
                self.sounds.play("lock")
            except Exception:
                pass

    # --- v0.51.0: APRS extras -------------------------------------------------------------------------------------
    def get(self, key, default=""):
        return str(self.store.value(key, default)).lower() if self.store not in (None, False) else default

    def put(self, key, value):
        if self.store not in (None, False):
            self.store.setValue(key, value)

    def mycall(self):
        call = str(self.store.value("aprs_digi_call", "") or "") if self.store not in (None, False) else ""
        if not call and self.store not in (None, False):
            call = str(self.store.value("qrz", "") or "")
        return call.strip().upper()

    def play(self, ev):
        if self.sounds is not None and self.snd_box.isChecked():
            try:
                self.sounds.play(ev)
            except Exception:
                pass

    def aprs_events(self, r, new):
        """New station = DING, message for my call = three tones, digipeated by us = TX tone; stations saved."""
        ap = r.get("aprs") or {}
        me = self.mycall().partition("-")[0]
        if ap.get("kind") == "message" and me and str(ap.get("to", "")).upper().partition("-")[0] == me:
            self.play("lock")
            if self.log:
                self.log(T("APRS message for you") + f" {r['src']}: {ap.get('text', '')}")
        elif new:
            self.play("slot")
        if self.digi is not None and not r.get("fixed"):
            frame = self.digi.handle(r)
            if frame is not None:
                ok = self.digi_tx.send(frame)
                self.digi_state.setText(T("repeated") + f": {self.digi.n_repeated} · {r['src']}" +
                                        ("" if ok else " · " + T("busy, skipped")))
                if ok:
                    self.play("tx_on")
        if time.time() - self.saved_at > 10 and getattr(self, "stations_kept", False):
            self.saved_at = time.time()
            self.stations.save()

    def digi_toggled(self, on):
        import aprs_digi
        import packet_tx
        import tx_board
        if on:
            call = self.mycall()
            if not call or call in ("N0CALL", "NOCALL"):
                self.digi_state.setText(T("Set your callsign first (Digipeater…)"))
                self.digi_btn.setChecked(False)
                return
            if self.sat_name() != packet_tlm.TERRESTRIAL:
                self.digi_state.setText(T("Digipeater only on the terrestrial channels"))
                self.digi_btn.setChecked(False)
                return
            kind = self.get("aprs_digi_tx", "file")
            if tx_board.refused(kind, "APRS"):             # v0.77.0: ESP32 as TX tile
                self.digi_btn.setChecked(False)
                return
            self.digi = aprs_digi.Digipeater(call, self.get("aprs_digi_mode", "fillin"))
            self.digi_tx = packet_tx.PacketSender(kind, self.freq_mhz(), float(self.get("aprs_digi_level", "-10")),
                                                  self.store, log=lambda *_: None)
            self.digi_state.setText(f"{call} · {T('fill-in WIDE1-1') if self.digi.mode == 'fillin' else 'WIDEn-N'}"
                                    f" · {kind.upper()} {self.freq_mhz():.4f} MHz")
        else:
            if self.digi_tx is not None:
                self.digi_tx.stop()
            self.digi = self.digi_tx = None
            self.digi_state.setText("")
        self.digi_btn.setText("DIGI ON" if on else "DIGI OFF")
        self.digi_btn.setStyleSheet("background:#a02020;color:white;font-weight:bold" if on else "")

    def digi_settings(self):
        d = W.QDialog(self)
        d.setWindowTitle(T("APRS digipeater"))
        f = W.QFormLayout(d)
        call = W.QLineEdit(self.mycall())
        call.setPlaceholderText("N0CALL-10")
        f.addRow(T("Digipeater callsign (with SSID)"), call)
        mode = W.QComboBox()
        mode.addItem(T("Fill-in: WIDE1-1 only (home station)"), "fillin")
        mode.addItem(T("WIDE1-1 and WIDEn-N up to 2 hops (high site)"), "wide")
        mode.setCurrentIndex(max(0, mode.findData(self.get("aprs_digi_mode", "fillin"))))
        f.addRow(T("Rules"), mode)
        tx = W.QComboBox()
        for k, label in (("file", T("IQ file (test, no RF)")), ("pluto", "ADALM-Pluto FM"), ("plutoplus", "PLUTO+ FM"),
                         ("hackrf", "HackRF One FM")):
            tx.addItem(label, k)
        tx.setCurrentIndex(max(0, tx.findData(self.get("aprs_digi_tx", "file"))))
        f.addRow(T("Transmitter"), tx)
        lvl = W.QDoubleSpinBox()
        lvl.setRange(-60, 0)
        lvl.setSuffix(" dB")
        lvl.setValue(float(self.get("aprs_digi_level", "-10")))
        f.addRow(T("Level"), lvl)
        note = W.QLabel(T("Only for a licensed station on its own frequency (144.800 in Europe). The frame is sent "
                          "on the frequency listened to, in FM AFSK 1200, with the PTT relay if configured. "
                          "Own frames and frames already repeated are never sent again; the same frame not twice "
                          "in 30 s. HackRF: half duplex, prefer the Pluto."))
        note.setWordWrap(True)
        f.addRow(note)
        bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if d.exec() == W.QDialog.Accepted:
            self.put("aprs_digi_call", call.text().strip().upper())
            self.put("aprs_digi_mode", mode.currentData())
            self.put("aprs_digi_tx", tx.currentData())
            self.put("aprs_digi_level", lvl.value())
            if self.digi_btn.isChecked():                  # applied at once
                self.digi_btn.setChecked(False)
                self.digi_btn.setChecked(True)

    def open_big_map(self):
        if self.big_map is None:
            self.big_map = BigMapWindow(self.store)
        self.big_map.showMaximized()
        self.big_map.raise_()
        self.show_dash()

    def fill_station(self, s):
        items = self.st_tree.findItems(s["call"], QtCore.Qt.MatchExactly, 0)
        it = items[0] if items else W.QTreeWidgetItem([s["call"]])
        if not items:
            self.st_tree.insertTopLevelItem(0, it)
        vals = (s["call"], time.strftime("%H:%M:%S", time.gmtime(s["last"])),
                f"{s['km']:.0f}" if s.get("km") is not None else "", f"{s['az']:.0f}" if s.get("az") is not None
                else "", T(s.get("kind", "")), str(s["n"]), s.get("comment") or s.get("text") or "")
        for i, v in enumerate(vals):
            it.setText(i, v[:100])

    def show_values(self):
        for key, it in self.items.items():
            v = self.values.get(key)
            if v is None:
                continue
            txt = T(ON_OFF.get(str(v), str(v)))
            if key == "UPTIME_S":
                d, r = divmod(int(v), 86400)
                txt = f"{d} d {r // 3600:02d}:{r % 3600 // 60:02d}:{r % 60:02d}"
            it.setText(1, txt)
            warn = (key == "F_BAT_CRITICA" and v == "SI") or (key == "F_BAT_MINIMA" and v == "SI")
            it.setForeground(1, QtGui.QBrush(QtGui.QColor("#ff6b5e" if warn else "#ffd23c")))

    def meter(self):
        """v0.51.0: (dBFS, S/N, squelch) of the receiver for the S-meter tile, None when not receiving."""
        try:
            return self.sdr.meter() if self.sdr is not None else None
        except Exception:
            return None

    def show_dash(self):
        """Values of the MISSION CONTROL tiles (+ frames, telemetry frames, age of the last frame)."""
        if self.is_beacon():
            b = getattr(self, "beacon", {"unc": 0, "crc": 0, "fec": 0, "rs": 0, "title": "", "text": []})
            m = getattr(self.chain, "measured", {}) if self.chain is not None else {}
            self.bdash.set_values({"_UNC": b["unc"], "_CRC": b["crc"], "_FEC": b["fec"], "_RS": b["rs"],
                                   "_BAUD": f"{m['baud']:.1f} Bd" if m.get("baud") else "—",
                                   "_OFF": f"{float(m['offset_hz']):+.0f} Hz" if "offset_hz" in m else "—",
                                   "_AGE": "—" if self.last_t is None else f"{time.time() - self.last_t:.0f} s",
                                   "_TEXT": b["text"], "_TEXT_TITLE": b["title"], "_lines": self.lines,
                                   "_SM": self.meter()})
            return
        if self.is_packet():
            pv = {"_st": self.stations, "_lines": self.lines, "_FRAMES": self.n_frames,
                  "_FIXED": getattr(self, "n_fixed", 0), "_SM": self.meter(),
                  "_AGE": "—" if self.last_t is None else f"{time.time() - self.last_t:.0f} s"}
            self.pdash.set_values(pv)
            if self.big_map is not None and self.big_map.isVisible():
                self.big_map.map.set_values(pv)
            return
        v = dict(self.values)
        v["_FRAMES"], v["_TLM"] = self.n_frames, self.n_tlm
        v["_SM"] = self.meter()
        v["_AGE"] = "—" if self.last_t is None else f"{time.time() - self.last_t:.0f} s"
        self.dash.set_values(v, self.history)

    def header_text(self):
        if self.cfg().get("free"):
            return f"{self.mode.currentText().split(' · ')[0]} · {self.freq_mhz():.4f} MHz"
        return f"{self.sat.currentText()} · {self.mode.currentText()}"

    def rx_state(self):
        """(text, colour) of the header light: receiving (frames in the last 60 s), searching, decoding, stopped."""
        if self.worker is None:
            return T("STOPPED"), "#6f8696"
        if self.sdr is None:
            return T("DECODING A RECORDING"), "#ffd23c"
        if self.last_t is not None and time.time() - self.last_t < 60:
            return T("RECEIVING"), "#32ff6e"
        return T("SEARCHING"), "#ffb020"

    def save_pictures(self):
        """Pictures put together so far: saved in the telemetry folder, the newest one shown."""
        ch = self.chain
        if ch is None or not self.img_dirty or getattr(ch, "sink", None) is None:
            return
        self.img_dirty, self.last_img_save = False, time.time()
        try:
            imgs = ch.sink.files.save(umka_tlm.IMGDIR)
        except OSError as e:
            self.pic_info.setText(str(e))
            return
        if not imgs:
            return
        path, got, size, nb, jpg = imgs[-1]
        pm = QtGui.QPixmap(path)
        if not pm.isNull():
            self.pic.setPixmap(pm.scaled(self.pic.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
        else:
            self.pic.setText(T("Picture incomplete"))
        self.pic_info.setText(f"{os.path.basename(path)} · {got}/{size} " + T("bytes") + f" · {nb} " + T("blocks") +
                              ("" if jpg else " · " + T("no JPEG start yet")))

    def open_folder(self):
        os.makedirs(umka_tlm.BASE, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(umka_tlm.BASE))

    def shutdown(self):
        if self.digi_btn.isChecked():
            self.digi_btn.setChecked(False)
        self.stop()
