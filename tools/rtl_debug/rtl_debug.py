"""Pd4Pdx RTL Debug - minimal RTL-SDR DVB-S2 receiver for diagnosis, with the receive chain of Pd4Pdx Desktop v0.6.2
(rtl_core_v062.py). Only RX: it never transmits and never touches the boards, the Pluto or the SDRplay.

What it shows, per run: LOCK / MER / modcod, TS packets per second, continuity errors, TS stalls, frame-lock losses,
LDPC failures, USB delivery (% of the nominal rate: below 100 = samples lost before the program), buffer and queue
losses, level dBFS, clipped samples, DC. Every second a line goes to logs/rtl_debug_<time>.csv.
REC saves the raw RTL bytes (.u8 + .json) in rec/; DECODE decodes a recording offline (no real time);
AUTO TEST runs several settings 20 s each on the same signal and writes a comparison table.
"""
import csv
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

import rtl_core_v062 as core

VERSION = "1.1.0 (chain v0.6.2)"
HERE = Path(__file__).resolve().parent
LOGS, REC = HERE / "logs", HERE / "rec"
UDP_IN, UDP_PLAYER = 5610, 5611
SRS = [1500, 1000, 500, 333, 250, 125]
RATES = [("auto", "Auto (v0.6.2: 2.4 MS/s > 400 kS)"), (2400000, "2.4 MS/s"), (2048000, "2.048 MS/s"),
         (1920000, "1.92 MS/s"), (1536000, "1.536 MS/s"), (1200000, "1.2 MS/s")]
# R820T/R820T2 tuner steps (librtlsdr): any other value is rounded to one of these by the driver
GAINS = ["auto", 0.0, 0.9, 1.4, 2.7, 3.7, 7.7, 8.7, 12.5, 14.4, 15.7, 16.6, 19.7, 20.7, 22.9, 25.4, 28.0, 29.7, 32.8,
         33.8, 36.4, 37.2, 38.6, 40.2, 42.1, 43.4, 43.9, 44.5, 48.0, 49.6]
AUTOTEST_S = 20


def settings():
    path = os.environ.get("RTL_DEBUG_INI") or str(HERE / "rtl_debug.ini")
    return QtCore.QSettings(path, QtCore.QSettings.IniFormat)


# ------------------------------------------------------------------ one receive run
class Run:
    def __init__(self, cfg, record_path=None, file_path=None):
        self.cfg = cfg
        sr = cfg["sr"] * 1000
        rate = core.rtl_rate(sr) if cfg["rate"] == "auto" else float(cfg["rate"])
        self.rec_file = open(record_path, "wb") if record_path else None
        if file_path:
            meta = json.loads(Path(file_path).with_suffix(".json").read_text()) if Path(file_path).with_suffix(".json").exists() else {}
            rate = float(meta.get("rate", rate))
            self.src = core.FileSource(file_path, rate)
        else:
            if_hz = (cfg["dl"] - cfg["lo"]) * 1e6 if cfg["lo"] else cfg["dl"] * 1e6
            gain = None if cfg["gain"] == "auto" else float(cfg["gain"])
            self.src = core.RtlSource(if_hz, rate, gain, cfg["ppm"], record=self.rec_file,
                                      async_read=cfg.get("usb") == "async")
        self.rate = self.src.rate
        self.ts = core.TsMonitor(UDP_IN, UDP_PLAYER)
        self.ts.start()
        self.demod = core.Demod(sr, self.rate, UDP_IN, fmt=cfg["fmt"], batch=cfg["batch"])
        self.engine = core.RxEngine(self.src, sr, demod=self.demod)
        self.engine.start()
        self.t0 = time.time()
        self.mers = []
        self.locked_s = 0.0

    def stats(self):
        st = self.demod.info.status
        dl, el = self.src.delivery()
        snap = self.engine.snapshot() or {}
        tot = max(1, self.src.bytes_in)
        elapsed = time.time() - self.t0
        ts_el = max(0.1, elapsed - 1.0)
        return {
            "t": round(elapsed, 1),
            "lock": int(st.get("LOCK", 0)), "framelock": int(st.get("FRAMELOCK", 0)),
            "mer": st.get("MER"), "modcod": st.get("MODCOD"), "freq_khz": (st.get("FREQ") or 0) / 1000,
            "pkts": self.ts.packets, "pkt_s": round(self.ts.packets / ts_el, 1), "cc_err": self.ts.cc_err,
            "tei": self.ts.tei, "stalls": self.ts.stalls, "longest_s": round(self.ts.longest, 2),
            "fl_loss": self.demod.info.framelock_losses, "ldpc_fail": self.demod.info.ldpc_fail,
            "delivery": round(dl, 4), "buf_lost": self.src.lost, "q_drop": self.demod.dropped,
            "level": snap.get("level"), "snr": snap.get("snr"),
            "clip": round(100.0 * self.src.clip_bytes / tot, 3), "dc_i": round(self.src.dc_i, 1),
            "dc_q": round(self.src.dc_q, 1), "rate": self.rate, "error": self.engine.error,
            "demod_alive": self.demod.running(),
        }

    def stop(self):
        self.engine.stop()
        self.demod.stop()
        self.engine.join(3)
        self.ts.close()
        if self.rec_file:
            self.src.record = None
            self.rec_file.close()


# ------------------------------------------------------------------ small views
class Spectrum(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.db = None
        self.sr_frac = 0.5
        self.setMinimumHeight(170)

    def set(self, db, sr_frac):
        self.db, self.sr_frac = db, sr_frac
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(10, 14, 20))
        w, h = self.width(), self.height()
        p.setPen(QtGui.QColor(40, 60, 80))
        for k in range(1, 8):
            p.drawLine(0, int(h * k / 8), w, int(h * k / 8))
        bw = self.sr_frac * 1.35 * w
        p.fillRect(QtCore.QRectF(w / 2 - bw / 2, 0, bw, h), QtGui.QColor(50, 90, 140, 50))
        if self.db is None:
            return
        db = list(self.db)
        top = max(db) + 3
        bottom = top - 50
        path = QtGui.QPainterPath()
        for i, v in enumerate(db):
            x = i * w / (len(db) - 1)
            y = h * (top - v) / (top - bottom)
            path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
        p.setPen(QtGui.QPen(QtGui.QColor(80, 255, 140), 1.2))
        p.drawPath(path)
        p.setPen(QtGui.QColor(160, 180, 200))
        p.drawText(6, 14, "10 dB/div")


class Constellation(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.pts = []
        self.setFixedSize(170, 170)

    def set(self, pts):
        self.pts = pts
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(10, 14, 20))
        s = self.width()
        p.setPen(QtGui.QColor(40, 60, 80))
        p.drawLine(s // 2, 0, s // 2, s)
        p.drawLine(0, s // 2, s, s // 2)
        p.setPen(QtGui.QColor(255, 200, 60))
        for i, q in self.pts[:2000]:
            p.drawPoint(QtCore.QPointF(s / 2 + i * s / 2, s / 2 + q * s / 2))


# ------------------------------------------------------------------ main window
class Main(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Pd4Pdx RTL Debug {VERSION} - RX only")
        self.st = settings()
        self.run = None
        self.player = None
        self.csv = None
        self.csv_f = None
        self.auto = []            # pending auto-test configs
        self.auto_rows = []
        self.auto_end = 0.0
        self.rec_stop_at = 0.0
        self.rec_path = None
        self.build()
        self.timer = QtCore.QTimer(self, interval=500, timeout=self.tick)
        self.timer.start()
        bins = core.binaries_ok()
        self.log("leandvb binaries: " + ", ".join(f"{n} {h} {'= v0.6.2' if ok else 'DIFFERENT from v0.6.2!'}"
                                                   for n, h, ok in bins))

    # -- layout
    def build(self):
        c = QtWidgets.QWidget()
        self.setCentralWidget(c)
        lay = QtWidgets.QVBoxLayout(c)
        form = QtWidgets.QGridLayout()
        lay.addLayout(form)
        self.dl = QtWidgets.QDoubleSpinBox(decimals=3, minimum=24, maximum=20000, singleStep=0.25)
        self.dl.setValue(float(self.st.value("dl", 10491.5)))
        self.lo = QtWidgets.QDoubleSpinBox(decimals=3, minimum=0, maximum=20000)
        self.lo.setValue(float(self.st.value("lo", 9750.0)))
        self.sr = QtWidgets.QComboBox()
        for s in SRS:
            self.sr.addItem(f"{s} kS", s)
        self.sr.setCurrentIndex(max(0, self.sr.findData(int(self.st.value("sr", 1500)))))
        self.rate = QtWidgets.QComboBox()
        for v, t in RATES:
            self.rate.addItem(t, v)
        self.rate.setCurrentIndex(max(0, self.rate.findText(str(self.st.value("rate_text", RATES[0][1])))))
        self.gain = QtWidgets.QComboBox()
        for g in GAINS:
            self.gain.addItem("Auto" if g == "auto" else f"{g:.1f} dB", g)
        self.gain.setCurrentIndex(max(0, self.gain.findText(str(self.st.value("gain_text", "19.7 dB")))))
        self.ppm = QtWidgets.QSpinBox(minimum=-200, maximum=200)
        self.ppm.setValue(int(self.st.value("ppm", 0)))
        self.batch = QtWidgets.QComboBox()
        self.batch.addItem("4 (v0.6.2)", 4)
        self.batch.addItem("1 (from v0.6.3)", 1)
        self.batch.setCurrentIndex(int(self.st.value("batch_idx", 0)))
        self.fmt = QtWidgets.QComboBox()
        self.fmt.addItem("f32 (v0.6.2)", "f32")
        self.fmt.addItem("u8 (raw RTL bytes)", "u8")
        self.fmt.setCurrentIndex(int(self.st.value("fmt_idx", 0)))
        self.usb = QtWidgets.QComboBox()
        self.usb.addItem("sync (v0.6.2)", "sync")
        self.usb.addItem("async 16 buffers", "async")
        self.usb.setToolTip("sync = read_bytes back to back (v0.6.2 .. v0.15.0): a pause of Python loses samples.\n"
                            "async = librtlsdr keeps 16 USB transfers queued (as rtl_sdr.exe / SDR#)")
        self.usb.setCurrentIndex(int(self.st.value("usb_idx", 0)))
        row = [("Downlink MHz", self.dl), ("LNB LO MHz (0 = none)", self.lo), ("SR", self.sr),
               ("RTL rate", self.rate), ("RTL gain", self.gain), ("ppm", self.ppm), ("LDPC batch", self.batch),
               ("To leandvb", self.fmt), ("USB read", self.usb)]
        for k, (t, w) in enumerate(row):
            form.addWidget(QtWidgets.QLabel(t), 0, k)
            form.addWidget(w, 1, k)

        keys = QtWidgets.QHBoxLayout()
        lay.addLayout(keys)
        self.start_b = QtWidgets.QPushButton("START RX", clicked=self.toggle)
        self.video_b = QtWidgets.QPushButton("VIDEO (ffplay)", clicked=self.video)
        self.rec_b = QtWidgets.QPushButton("REC IQ 10 s", clicked=self.record)
        self.dec_b = QtWidgets.QPushButton("DECODE FILE...", clicked=self.decode)
        self.play_b = QtWidgets.QPushButton("PLAY FILE (real time)...", clicked=self.play_file)
        self.auto_b = QtWidgets.QPushButton(f"AUTO TEST (7 x {AUTOTEST_S} s)", clicked=self.autotest)
        for b in (self.start_b, self.video_b, self.rec_b, self.dec_b, self.play_b, self.auto_b):
            b.setMinimumHeight(34)
            keys.addWidget(b)

        mid = QtWidgets.QHBoxLayout()
        lay.addLayout(mid, 1)
        self.spec = Spectrum()
        mid.addWidget(self.spec, 1)
        self.const = Constellation()
        mid.addWidget(self.const)
        self.big = QtWidgets.QLabel("STOPPED")
        f = self.big.font()
        f.setPointSize(16)
        f.setBold(True)
        self.big.setFont(f)
        lay.addWidget(self.big)
        self.stat = QtWidgets.QLabel("")
        self.stat.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.stat.setFont(QtGui.QFont("Consolas", 10))
        lay.addWidget(self.stat)
        self.logw = QtWidgets.QPlainTextEdit(readOnly=True)
        self.logw.setFont(QtGui.QFont("Consolas", 9))
        self.logw.setMaximumBlockCount(2000)
        lay.addWidget(self.logw, 1)
        self.resize(1250, 800)

    def log(self, s):
        self.logw.appendPlainText(time.strftime("%H:%M:%S ") + s)

    def cfg(self):
        return {"dl": self.dl.value(), "lo": self.lo.value(), "sr": self.sr.currentData(),
                "rate": self.rate.currentData(), "gain": self.gain.currentData(), "ppm": self.ppm.value(),
                "batch": self.batch.currentData(), "fmt": self.fmt.currentData(),
                "usb": self.usb.currentData()}

    def save(self):
        s = self.st
        s.setValue("dl", self.dl.value())
        s.setValue("lo", self.lo.value())
        s.setValue("sr", self.sr.currentData())
        s.setValue("rate_text", self.rate.currentText())
        s.setValue("gain_text", self.gain.currentText())
        s.setValue("ppm", self.ppm.value())
        s.setValue("batch_idx", self.batch.currentIndex())
        s.setValue("fmt_idx", self.fmt.currentIndex())
        s.setValue("usb_idx", self.usb.currentIndex())

    # -- start / stop
    def start(self, cfg=None, file_path=None, record_path=None, tag="manual"):
        cfg = cfg or self.cfg()
        self.stop()
        try:
            self.run = Run(cfg, record_path=record_path, file_path=file_path)
        except Exception as e:
            self.log(f"START failed: {type(e).__name__}: {e}")
            self.run = None
            return False
        LOGS.mkdir(exist_ok=True)
        path = LOGS / time.strftime(f"rtl_debug_%Y%m%d_%H%M%S_{tag}.csv")
        self.csv_f = open(path, "w", newline="")
        self.csv = None
        self.csv_path = path
        self.log(f"START {tag}: " + json.dumps(cfg) + f"  rate {self.run.rate:.0f}"
                 + (f"  file {file_path}" if file_path else "") + f"\n    leandvb {' '.join(self.run.demod.args[1:])}")
        self.start_b.setText("STOP RX")
        self.save()
        return True

    def stop(self):
        if self.run is None:
            return None
        s = self.run.stats()
        self.run.stop()
        self.run = None
        if self.csv_f:
            self.csv_f.close()
            self.csv_f = None
        self.log("STOP  " + summary(s) + f"\n    log {self.csv_path}")
        self.start_b.setText("START RX")
        self.big.setText("STOPPED")
        return s

    def toggle(self):
        if self.run:
            self.auto = []
            self.stop()
        else:
            self.start()

    # -- per-tick update
    def tick(self):
        if not self.run:
            return
        r = self.run
        s = r.stats()
        snap = r.engine.snapshot()
        if snap:
            self.spec.set(snap["db"], r.cfg["sr"] * 1000 / r.rate)
        self.const.set(r.demod.info.symbols)
        if s["mer"] is not None and s["lock"]:
            r.mers.append(s["mer"])
        locked = "LOCK" if s["lock"] else "SEARCH"
        mer = f"MER {s['mer']:.1f} dB" if s["mer"] is not None else "MER --"
        self.big.setText(f"{locked}   {mer}   TS {s['pkt_s']:.0f} pkt/s   stalls {s['stalls']} (max {s['longest_s']} s)")
        self.big.setStyleSheet("color:#2c2" if s["lock"] and s["pkt_s"] > 300 else "color:#e80" if s["lock"] else "color:#c33")
        lvl = f"{s['level']:.1f}" if s["level"] is not None else "--"
        snr = f"{s['snr']:.1f}" if s["snr"] is not None else "--"
        self.stat.setText(
            f"t {s['t']:6.1f} s  rate {s['rate']:.0f}  modcod {s['modcod']}  offset {s['freq_khz']:+.1f} kHz\n"
            f"TS packets {s['pkts']}  CC errors {s['cc_err']}  TEI {s['tei']}  frame-lock losses {s['fl_loss']}  "
            f"LDPC failures {s['ldpc_fail']}\n"
            f"USB delivery {s['delivery']:.3f} %  buffer lost {s['buf_lost']}  queue drops {s['q_drop']}  "
            f"level {lvl} dBFS  clipped {s['clip']:.3f} %  DC {s['dc_i']}/{s['dc_q']}  S/N {snr} dB"
            + (f"\nERROR {s['error']}" if s["error"] else "") + ("" if s["demod_alive"] else "\nleandvb ENDED"))
        if self.csv_f:
            if self.csv is None:
                self.csv = csv.DictWriter(self.csv_f, fieldnames=list(s.keys()))
                self.csv.writeheader()
            if int(s["t"] * 2) % 2 == 0:
                self.csv.writerow(s)
        if self.rec_stop_at and time.time() >= self.rec_stop_at:
            self.rec_stop_at = 0
            self.stop()
            self.log(f"REC saved {self.rec_path} ({self.rec_path.stat().st_size / 1e6:.0f} MB)")
            self.rec_b.setEnabled(True)
        if isinstance(r.src, core.FileSource) and r.src.eof:
            self.stop()
        if self.auto_end and time.time() >= self.auto_end:
            self.auto_next()

    # -- tools
    def video(self):
        if self.player and self.player.poll() is None:
            self.player.terminate()
            self.player = None
            if self.run:
                self.run.ts.forward = False
            return
        exe = "ffplay"
        self.player = subprocess.Popen([exe, "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer",
                                        "-window_title", "RTL Debug video",
                                        f"udp://127.0.0.1:{UDP_PLAYER}?overrun_nonfatal=1&fifo_size=500000"])
        if self.run:
            self.run.ts.forward = True
        self.log("ffplay opened on the TS (close it with VIDEO again)")

    def record(self):
        if self.run is not None and isinstance(self.run.src, core.FileSource):
            return
        REC.mkdir(exist_ok=True)
        cfg = self.cfg()
        sr = cfg["sr"] * 1000
        rate = core.rtl_rate(sr) if cfg["rate"] == "auto" else float(cfg["rate"])
        base = REC / time.strftime(f"rtl_%Y%m%d_%H%M%S_{cfg['dl'] * 1000:.0f}kHz_{cfg['sr']}kS_{int(rate)}")
        self.rec_path = base.with_suffix(".u8")
        meta = dict(cfg, rate=rate, chain="v0.6.2")
        base.with_suffix(".json").write_text(json.dumps(meta, indent=1))
        if self.start(cfg, record_path=self.rec_path, tag="rec"):
            self.rec_stop_at = time.time() + 10.0
            self.rec_b.setEnabled(False)
            self.log(f"REC 10 s -> {self.rec_path}")

    def pick_file(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "RTL recording", str(REC), "RTL IQ (*.u8)")
        return p

    def decode(self):
        p = self.pick_file()
        if not p:
            return
        meta_p = Path(p).with_suffix(".json")
        meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
        sr = (meta.get("sr") or self.sr.currentData()) * 1000
        rate = float(meta.get("rate") or core.rtl_rate(sr))
        self.log(f"DECODE {p} (offline, batch {self.batch.currentData()})...")
        QtWidgets.QApplication.processEvents()
        r = core.decode_file(p, sr, rate, batch=self.batch.currentData())
        self.log("DECODE result: " + json.dumps(r))

    def play_file(self):
        p = self.pick_file()
        if p:
            self.start(file_path=p, tag="file")

    # -- automatic comparison
    def autotest(self):
        base = self.cfg()
        g = base["gain"]
        v062 = dict(base, rate="auto", batch=4, fmt="f32", usb="sync")
        tests = [("v0.6.2 exact", v062),
                 ("ASYNC USB", dict(v062, usb="async")),
                 ("ASYNC + batch 1", dict(v062, usb="async", batch=1)),
                 ("ASYNC + 2.048", dict(v062, usb="async", rate=2048000)),
                 ("v0.6.2 again", v062),
                 ("ASYNC again", dict(v062, usb="async")),
                 ("ASYNC gain 8.7", dict(v062, usb="async", gain=8.7))]
        if base["sr"] <= 400:
            tests = [t for t in tests if "2.048" not in t[0]]
        self.auto = tests
        self.auto_rows = []
        self.log(f"AUTO TEST: {len(tests)} runs x {AUTOTEST_S} s, gain chosen {g}")
        self.auto_next()

    def auto_next(self):
        if self.run is not None and self.auto_end:
            s = self.stop()
            name = self.auto_name
            mers = self.auto_mers
            s["test"] = name
            s["mer_med"] = round(statistics.median(mers), 2) if mers else None
            s["mer_min"] = round(min(mers), 2) if mers else None
            self.auto_rows.append(s)
        self.auto_end = 0
        if not self.auto:
            if self.auto_rows:
                self.auto_report()
            return
        name, cfg = self.auto.pop(0)
        self.auto_name = name
        if self.start(cfg, tag="auto"):
            self.auto_mers = self.run.mers
            self.auto_end = time.time() + AUTOTEST_S
        else:
            self.auto = []

    def auto_report(self):
        LOGS.mkdir(exist_ok=True)
        path = LOGS / time.strftime("autotest_%Y%m%d_%H%M%S.csv")
        keys = ["test", "rate", "pkt_s", "cc_err", "stalls", "longest_s", "fl_loss", "ldpc_fail", "mer_med",
                "mer_min", "delivery", "buf_lost", "q_drop", "level", "clip"]
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
            w.writeheader()
            w.writerows(self.auto_rows)
        lines = ["AUTO TEST result (" + str(path) + ")",
                 f"{'test':18} {'rate':>8} {'pkt/s':>7} {'CC':>5} {'stalls':>6} {'max s':>6} {'FLloss':>6} "
                 f"{'LDPCf':>6} {'MER':>5} {'MERmin':>6} {'USB %':>8} {'lost':>6} {'qdrop':>5}"]
        for r in self.auto_rows:
            lines.append(f"{r['test']:18} {r['rate']:8.0f} {r['pkt_s']:7.0f} {r['cc_err']:5d} {r['stalls']:6d} "
                         f"{r['longest_s']:6.2f} {r['fl_loss']:6d} {r['ldpc_fail']:6d} {fmt(r['mer_med']):>5} "
                         f"{fmt(r['mer_min']):>6} {r['delivery']:8.3f} {r['buf_lost']:6d} {r['q_drop']:5d}")
        self.log("\n".join(lines))

    def closeEvent(self, e):
        self.auto = []
        self.auto_end = 0
        self.stop()
        if self.player and self.player.poll() is None:
            self.player.terminate()
        super().closeEvent(e)


def fmt(v):
    return "--" if v is None else f"{v:.1f}"


def summary(s):
    return (f"{s['t']} s: TS {s['pkts']} ({s['pkt_s']}/s) CC {s['cc_err']} stalls {s['stalls']} max {s['longest_s']} s "
            f"FL-loss {s['fl_loss']} LDPC-fail {s['ldpc_fail']} USB {s['delivery']} % lost {s['buf_lost']} "
            f"qdrop {s['q_drop']} clip {s['clip']} %")


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    w = Main()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
