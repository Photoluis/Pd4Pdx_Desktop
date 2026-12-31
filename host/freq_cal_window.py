"""v0.65.0: Tools > Frequency alignment. Two measures (a short carrier of the Pluto received by another SDR; the QO-100
NB beacons) and the corrections kept on this PC. The Pluto transmits only when the key here is pressed."""
import time

import freq_cal as F
import i18n
from i18n import T
from qt import QtCore, QtWidgets as W

NAMES = {"pluto": "PLUTO", "plutoplus": "PLUTO+", "rtl": "RTL-SDR"}
BANDS = (("70 cm", 430.0, 440.0, 433.900), ("23 cm", 1240.0, 1300.0, 1297.900), ("13 cm", 2300.0, 2450.0, 2306.900),
         ("2 m", 144.0, 146.0, 144.950), ("6 cm", 5650.0, 5850.0, 5668.900))


def device_key(win, kind):
    """Key of the correction of a device: a Pluto by its serial (the one connected, else the last one corrected)."""
    if kind == "rtl":
        return "rtl"
    s = (win.plus_found or {}).get("serial", "") if kind == "plutoplus" else (win.pluto_found or ("", "", ""))[1]
    return F.ad_key(s) or next((k for k, v in F.load().items() if v.get("name") == NAMES[kind]), "")


class PpmRow(W.QWidget):
    """Settings: [ppm in force] [Frequency alignment...] and where the value comes from."""
    def __init__(self, win, kind):
        super().__init__()
        self.win, self.kind, self.last = win, kind, None
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = W.QHBoxLayout()
        lay.addLayout(row)
        self.box = W.QDoubleSpinBox()
        self.box.setRange(-F.MAX_PPM, F.MAX_PPM)
        self.box.setDecimals(3)
        self.box.setSingleStep(0.1)
        self.box.setSuffix(" ppm")
        self.box.setKeyboardTracking(False)
        self.box.valueChanged.connect(self.typed)
        self.go = W.QPushButton("🎯 " + T("Frequency alignment") + "…")
        self.go.clicked.connect(win.open_freq_cal)
        row.addWidget(self.box, 1)
        row.addWidget(self.go, 1)
        self.how = W.QLabel()
        self.how.setWordWrap(True)
        lay.addWidget(self.how)
        self.refresh()
        self.timer = QtCore.QTimer(self)                  # the alignment window or another page may change it
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)

    def refresh(self):
        k = device_key(self.win, self.kind)
        now = (k, F.load().get(k) if k else None)
        if now == self.last:
            return
        self.last = now
        v = now[1] or {}
        self.box.blockSignals(True)
        self.box.setValue(v.get("ppm", 0.0))
        self.box.blockSignals(False)
        self.box.setEnabled(bool(k))
        self.how.setText(T("Connect the device once to give it a correction") if not k else
                         f"{v.get('how', '')} · {v.get('when', '')}" if v else T("none"))

    def typed(self, value):
        k = device_key(self.win, self.kind)
        if k and abs(value - F.ppm(k)) > 5e-4:
            F.save(k, value if value else None, T("by hand"), NAMES[self.kind])
            self.win.log_line(T("Frequency correction: {d} {v}").format(d=NAMES[self.kind], v=f"{value:+.3f} ppm"))
            self.refresh()


class FreqCalWindow(W.QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.store = win, win.store
        self.job, self.pair, self.beacon = None, None, None
        self.setWindowTitle(T("Frequency alignment"))
        self.setModal(True)                               # nothing else may take the two devices meanwhile
        outer = W.QVBoxLayout(self)                       # v0.65.2: scrolls when the text is larger than the screen
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(W.QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.page = W.QWidget()
        self.scroll.setWidget(self.page)
        outer.addWidget(self.scroll)
        lay = W.QVBoxLayout(self.page)
        intro = W.QLabel(T("Every SDR has its own crystal: some kHz of difference at 2.3 GHz are normal. The correction of "
                           "each device stays on this PC and is used in RX and in TX. Let the devices warm up 15 minutes."))
        intro.setWordWrap(True)
        lay.addWidget(intro)

        g1 = W.QGroupBox(T("1 · Two SDRs: test carrier of the PLUTO"))
        f1 = W.QFormLayout(g1)
        self.rx = W.QComboBox()
        self.band = W.QComboBox()
        for name, lo, hi, f in BANDS:
            self.band.addItem(f"{name} · {lo:g}–{hi:g} MHz", (lo, hi, f))
        self.freq = W.QDoubleSpinBox()
        self.freq.setDecimals(4)
        self.freq.setSuffix(" MHz")
        self.level = W.QSpinBox()
        self.level.setRange(-89, 0)
        self.level.setValue(-50)
        self.level.setSuffix(" dB")
        f1.addRow(T("Transmitter"), W.QLabel("PLUTO"))
        f1.addRow(T("Receiver"), self.rx)
        f1.addRow(T("Test band"), self.band)
        f1.addRow(T("Frequency"), self.freq)
        f1.addRow(T("TX level"), self.level)
        warn = W.QLabel(T("The PLUTO transmits a carrier for about 4 seconds: choose a free frequency you may use, with the "
                          "power amplifier off. Keep the antennas some metres apart, or use a cable with at least 60 dB."))
        warn.setWordWrap(True)
        f1.addRow(warn)
        self.go = W.QPushButton(T("TRANSMIT 4 s AND MEASURE"))
        self.go.clicked.connect(self.start_pair)
        f1.addRow(self.go)
        self.out1 = W.QLabel("—")
        self.out1.setWordWrap(True)
        f1.addRow(T("Result"), self.out1)
        r1 = W.QHBoxLayout()
        self.fix_rx = W.QPushButton()
        self.fix_tx = W.QPushButton(T("Correct the PLUTO"))
        self.fix_rx.clicked.connect(lambda: self.apply_pair(False))
        self.fix_tx.clicked.connect(lambda: self.apply_pair(True))
        r1.addWidget(self.fix_rx)
        r1.addWidget(self.fix_tx)
        f1.addRow(T("Correct"), r1)
        lay.addWidget(g1)

        g2 = W.QGroupBox(T("2 · QO-100: central beacon 10489.750 (reception only)"))
        f2 = W.QFormLayout(g2)
        self.rx2 = W.QComboBox()
        f2.addRow(T("Receiver behind the LNB"), self.rx2)
        self.go2 = W.QPushButton(T("SEARCH THE BEACONS"))
        self.go2.setToolTip(T("Finds the three beacons of the NB transponder also when they are out of the screen "
                              "(up to 1.9 MHz of error)"))
        self.go2.clicked.connect(self.start_beacon)
        f2.addRow(self.go2)
        self.out2 = W.QLabel("—")
        self.out2.setWordWrap(True)
        f2.addRow(T("Result"), self.out2)
        r2 = W.QHBoxLayout()
        self.fix_dev = W.QPushButton()
        self.fix_lnb = W.QPushButton(T("Correct the LNB"))
        self.fix_dev.clicked.connect(lambda: self.apply_beacon(False))
        self.fix_lnb.clicked.connect(lambda: self.apply_beacon(True))
        r2.addWidget(self.fix_dev)
        r2.addWidget(self.fix_lnb)
        f2.addRow(T("Correct"), r2)
        hint = W.QLabel(T("LNB: when this is the only receiver, or all of them are off by the same amount. Receiver: when "
                          "another SDR is already right on the same LNB (e.g. the PLUTO in place, the RTL not)."))
        hint.setWordWrap(True)
        f2.addRow(hint)
        lay.addWidget(g2)

        g3 = W.QGroupBox(T("Corrections on this PC"))
        self.grid = W.QGridLayout(g3)
        lay.addWidget(g3)
        close = W.QPushButton(T("Close"))
        close.clicked.connect(self.close)
        row = W.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.poll)
        self.band.currentIndexChanged.connect(lambda _i: self.band_changed())
        self.rx.currentIndexChanged.connect(lambda _i: self.rx_changed())
        self.rx2.currentIndexChanged.connect(lambda _i: self.names())
        self.refresh()

    # ---- what is there ----
    def present(self):
        w, out = self.win, []
        for b in w.rx_keys.buttons():
            if b.source in NAMES and not b.absent:
                out.append(b.source)
        return out

    def key(self, kind):
        if kind == "rtl":
            return "rtl"
        w = self.win
        s = (w.plus_found or {}).get("serial", "") if kind == "plutoplus" else (w.pluto_found or ("", "", ""))[1]
        return F.ad_key(s)

    def refresh(self):
        here = self.present()
        for box, kinds in ((self.rx, [k for k in ("plutoplus", "rtl") if k in here]),
                           (self.rx2, [k for k in ("rtl", "pluto", "plutoplus") if k in here])):
            cur = box.currentData()
            box.blockSignals(True)
            box.clear()
            for k in kinds:
                box.addItem(NAMES[k], k)
            box.setCurrentIndex(max(0, box.findData(cur if cur else self.win.rx_panel.source.currentData())))
            box.blockSignals(False)
        self.rx_changed()
        self.show_table()

    def rx_changed(self):
        i = 1 if self.rx.currentData() == "rtl" else 2        # as high as the receiver goes: finer measure
        if self.band.currentIndex() != i:
            self.band.setCurrentIndex(i)
        else:
            self.band_changed()

    def band_changed(self):
        lo, hi, f = self.band.currentData()
        self.freq.setRange(lo + 0.05, hi - 0.05)
        self.freq.setValue(f)
        self.pair = None
        self.names()

    def names(self):
        k1, k2 = self.rx.currentData(), self.rx2.currentData()
        self.fix_rx.setText(T("Correct the {d}").format(d=NAMES.get(k1, "—")))
        self.fix_dev.setText(T("Correct the {d}").format(d=NAMES.get(k2, "—")))
        if self.beacon and self.beacon["kind"] != k2:
            self.beacon = None
        busy = self.job is not None
        self.go.setEnabled(not busy and "pluto" in self.present() and k1 is not None)
        self.go2.setEnabled(not busy and k2 is not None)
        for b in (self.fix_rx, self.fix_tx):
            b.setEnabled(not busy and self.pair is not None)
        self.fix_dev.setEnabled(not busy and self.beacon is not None and
                                abs(F.ppm(self.key(k2)) + self.beacon["ppm"]) <= F.MAX_PPM)
        self.fix_lnb.setEnabled(not busy and self.beacon is not None)

    def show_table(self):
        while self.grid.count():
            x = self.grid.takeAt(0).widget()
            if x is not None:
                x.hide()
                x.deleteLater()
        d = F.load()
        if not d:
            self.grid.addWidget(W.QLabel(T("none")), 0, 0)
        for r, (k, v) in enumerate(sorted(d.items())):
            self.grid.addWidget(W.QLabel(v.get("name") or k), r, 0)
            box = W.QDoubleSpinBox()
            box.setRange(-F.MAX_PPM, F.MAX_PPM)
            box.setDecimals(3)
            box.setSingleStep(0.01)
            box.setSuffix(" ppm")
            box.setValue(v["ppm"])
            box.editingFinished.connect(lambda k=k, v=v, b=box: abs(b.value() - F.ppm(k)) > 5e-4 and
                                        self.store_ppm(k, b.value(), T("by hand"), v.get("name", "")))
            self.grid.addWidget(box, r, 1)
            self.grid.addWidget(W.QLabel(f"{v.get('how', '')} · {v.get('when', '')}"), r, 2)
            b = W.QPushButton(T("Remove"))
            b.clicked.connect(lambda _=False, k=k: self.store_ppm(k, None, "", ""))
            self.grid.addWidget(b, r, 3)
        QtCore.QTimer.singleShot(0, self.fit)

    def fit(self):
        """As tall as its text needs (it was cut after a second correction), never more than the screen."""
        lay = self.page.layout()
        lay.activate()
        room = self.screen().availableGeometry() if hasattr(self, "screen") else QtCore.QRect(0, 0, 1920, 1040)
        w = min(max(self.width(), lay.minimumSize().width() + 24), room.width() - 16)
        h = max(lay.totalHeightForWidth(w), lay.totalMinimumSize().height())
        self.page.setMinimumHeight(0)
        self.resize(w, min(h + 4, room.height() - 48))

    def store_ppm(self, key, value, how, name):
        F.save(key, value, how, name)
        self.pair = self.beacon = None
        self.win.log_line(T("Frequency correction: {d} {v}").format(
            d=name or F.load().get(key, {}).get("name", key), v=f"{value:+.3f} ppm" if value is not None else "0 ppm"))
        QtCore.QTimer.singleShot(0, lambda: (self.show_table(), self.names()))

    # ---- measures ----
    def ready(self, out):
        why = self.win.tx_on_air()
        if why:
            out.setText(T("Stop the transmission first") + f" ({why})")
            return False
        if self.win.module_busy():
            out.setText(T("Another window is receiving: stop it first"))
            return False
        self.win.module_takeover(T("Frequency alignment"), None)       # one receiver at a time (logged)
        return True

    def start_pair(self):
        if self.job is not None or not self.ready(self.out1):
            return
        f = round(self.freq.value(), 4)
        self.pair = None
        self.win.log_line(T("Frequency alignment: PLUTO test carrier on {f:.4f} MHz, {l} dB, about 4 s").format(
            f=f, l=self.level.value()))
        self.job = F.PairTest(self.rx.currentData(), f, self.level.value(), self.win.pluto_uri(), self.store)
        self.run_job()

    def start_beacon(self):
        if self.job is not None or not self.ready(self.out2):
            return
        self.beacon = None
        lo = float(self.store.value("lnb_lo", 9750.0)) if self.store else 9750.0
        self.job = F.BeaconTest(self.rx2.currentData(), lo, self.store)
        self.run_job()

    def run_job(self):
        self.job_t = time.monotonic()
        self.job.start()
        self.names()
        self.timer.start()

    def error_text(self, j):
        return {"none": T("Carrier not received: bring the antennas closer or raise the level (10 dB at a time)"),
                "strong": T("Signal too strong for the receiver: lower the level or move the antennas apart"),
                "unstable": T("The frequency is moving: let the devices warm up and repeat"),
                "rtl": T("The RTL is stuck: unplug it, plug it in again and repeat"),
                "nobeacon": T("Beacons not found: check dish, LNB supply (12 V vertical = NB) and gain"),
                }.get(j.error, T("The device does not answer")) + (f" ({j.detail})" if j.detail else "")

    def poll(self):
        j = self.job
        if j is None:
            self.timer.stop()
            return
        pair = isinstance(j, F.PairTest)
        out = self.out1 if pair else self.out2
        if not j.done and time.monotonic() - self.job_t > 60:         # a device that stopped giving samples
            j.cancel()
            self.job = None
            self.timer.stop()
            out.setText(T("The device does not answer"))
            self.names()
            return
        if not j.done:
            out.setText((T("ON AIR: test carrier") if pair and j.on_air else T("Measuring…")) +
                        (f" {j.step}" if not pair else ""))
            return
        self.job = None
        self.timer.stop()
        r = j.result
        if not r:
            out.setText(self.error_text(j) if j.error else T("stopped"))
        elif pair:
            self.pair = dict(r, kind=j.kind)
            out.setText(T("{d} shows the PLUTO at {f:.5f} MHz: {e:+.2f} kHz = {p:+.2f} ppm (S/N {s:.0f} dB)").format(
                d=NAMES[j.kind], f=r["shown_hz"] / 1e6, e=r["err_hz"] / 1e3, p=r["ppm"], s=r["snr"]))
        else:
            self.beacon = dict(r, kind=j.kind)
            out.setText(T("Central beacon seen at {f:.5f} MHz: {e:+.2f} kHz = {p:+.1f} ppm of the receiver").format(
                f=r["shown_mhz"], e=r["err_mhz"] * 1e3, p=r["ppm"]))
        self.names()

    def apply_pair(self, tx):
        """Receiver fast by e against the transmitter: e on the receiver, or -e on the transmitter."""
        r = self.pair
        if not r:
            return
        kind = "pluto" if tx else r["kind"]
        k = self.key(kind)
        if not k:
            self.out1.setText(T("The device does not answer"))
            return
        try:
            self.store_ppm(k, F.ppm(k) + (-r["ppm"] if tx else r["ppm"]),
                           T("PLUTO carrier {f:.1f} MHz").format(f=self.freq.value()), NAMES[kind])
        except ValueError as e:
            self.out1.setText(str(e))
            return
        self.out1.setText(T("Corrected. Repeat the measure to check it"))

    def apply_beacon(self, lnb):
        r = self.beacon
        if not r:
            return
        if lnb:
            self.beacon = None
            self.win.align_nb_beacon(r["shown_mhz"], limit=2.0)
            self.names()
        else:
            k = self.key(r["kind"])
            if not k:
                self.out2.setText(T("The device does not answer"))
                return
            self.store_ppm(k, F.ppm(k) + r["ppm"], T("QO-100 beacon"), NAMES[r["kind"]])
        self.out2.setText(T("Corrected. Repeat the measure to check it"))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        lay = self.page.layout()
        if lay.hasHeightForWidth():                       # wrapped labels never squeezed: the page scrolls instead
            self.page.setMinimumHeight(lay.totalHeightForWidth(self.scroll.viewport().width()))

    def closeEvent(self, e):
        if self.job is not None:
            self.job.cancel()
            self.job = None
        super().closeEvent(e)


def open_window(win):
    w = getattr(win, "cal_win", None)
    if w is None:
        w = win.cal_win = FreqCalWindow(win)
        i18n.translate_tree(w)
    w.refresh()
    if w.width() < 560 or not w.isVisible():
        w.resize(560, w.height())
    w.show()
    w.raise_()
    return w
