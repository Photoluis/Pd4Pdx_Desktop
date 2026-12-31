"""PROGRAM / PREVIEW monitor for the IZ7PDX edition.

An FFmpeg decoder listens on a local UDP port and turns the transport stream into small RGB frames shown in a
Qt widget. During TX the transmitter copies the packets it really sends (--monitor-udp), so the window shows the
program on air, after encoding at the channel bit rate. Without TX, "Test source" runs the same encoder into the
same port: a preview of the source with no ESP and no RF.
"""
import os
import socket
import subprocess
import threading

import time

import numpy as np
from qt import QtCore, QtGui, QtWidgets as W

from tx_media import popen_flags
from av_decoder import AVDecoder
from i18n import T

import win_job
win_job.kill_children_on_exit()       # children end with this process, also outside tx_gui.main (tests, tools)

PREVIEW_W, PREVIEW_H = 640, 360


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


HWDEC = {"cpu": [], "cuda": ["-hwaccel", "cuda"], "d3d11va": ["-hwaccel", "d3d11va"], "auto": ["-hwaccel", "auto"]}


def decoder_command(port, width=PREVIEW_W, height=PREVIEW_H, fps=15, hwdec="cpu"):
    url = f"udp://127.0.0.1:{port}?fifo_size=1000000&overrun_nonfatal=1&timeout=0"
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps}")
    return ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
            "-max_error_rate", "1.0", "-fflags", "nobuffer", "-flags", "low_delay",
            "-probesize", "2000000", "-analyzeduration", "3000000"] + HWDEC.get(hwdec, []) + [
            "-i", url, "-map", "0:v:0?", "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]


class Decoder(QtCore.QObject):
    frame = QtCore.pyqtSignal(QtGui.QImage)
    ended = QtCore.pyqtSignal()

    def __init__(self, parent=None, width=PREVIEW_W, height=PREVIEW_H, fps=15):
        super().__init__(parent)
        self.proc = None
        self.port = None
        self.started = 0.0
        self.video_info = self.audio_info = ""
        self.w, self.h, self.fps = width, height, fps

    def start(self, port, hwdec="cpu"):
        self.stop()
        self.port, self.started = port, time.time()
        self.video_info = self.audio_info = ""
        self.proc = subprocess.Popen(decoder_command(port, self.w, self.h, self.fps, hwdec=hwdec), stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE, **popen_flags())
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._read_info, args=(self.proc,), daemon=True).start()

    def _read_info(self, proc):
        """Input stream description from ffmpeg's log: 'Video: h264 (High) ..., 1280x720 ..., 25 fps'."""
        import re
        try:
            for raw in iter(proc.stderr.readline, b""):
                line = raw.decode(errors="replace")
                if "Stream #0" not in line:
                    continue
                if "Video:" in line and not self.video_info:
                    codec = line.split("Video:")[1].strip().split()[0].strip(",")
                    size = re.search(r"(\d{2,5})x(\d{2,5})", line)
                    fps = re.search(r"([\d.]+) fps", line)
                    self.video_info = " ".join(x for x in (codec.upper().replace("HEVC", "H.265").replace("H264", "H.264"),
                                                             size.group(0) if size else "",
                                                             (fps.group(1) + " fps") if fps else "") if x)
                elif "Audio:" in line and not self.audio_info:
                    parts = [x.strip() for x in line.split("Audio:")[1].split(",")]
                    self.audio_info = " ".join(x for x in (parts[0].split()[0].upper(), parts[1] if len(parts) > 1 else "") if x)
        except (OSError, ValueError, IndexError):
            pass

    def _read(self, proc):
        w, h = self.w, self.h
        size = w * h * 3
        try:
            while True:
                data = proc.stdout.read(size)
                if not data or len(data) < size:
                    break
                image = QtGui.QImage(data, w, h, w * 3, QtGui.QImage.Format_RGB888).copy()
                self.frame.emit(image)
        except (OSError, ValueError):
            pass
        if proc is self.proc:
            self.ended.emit()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            kill_tree(proc)


class AudioOut:
    """Audio of the received TS on the PC speakers: ffplay without a window reads its own copy of the TS (UDP)."""

    def __init__(self):
        self.proc, self.port, self.started = None, None, 0.0

    def start(self, port, volume):
        self.stop()
        self.port, self.started = port, time.time()
        self.proc = subprocess.Popen(
            ["ffplay", "-hide_banner", "-loglevel", "error", "-nodisp", "-vn", "-sn", "-fflags", "nobuffer",
             "-probesize", "3000000", "-analyzeduration", "3000000", "-volume", str(int(volume)),
             f"udp://127.0.0.1:{port}?fifo_size=1000000&overrun_nonfatal=1"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **popen_flags())

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            kill_tree(proc)


def kill_tree(proc, wait=2):
    """Stop a child and, on Windows, everything it started."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=0x08000000)
        else:
            proc.terminate()
        proc.wait(timeout=wait)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


class PreviewPanel(W.QWidget):
    """Video area with a tally bar: PROGRAM (red, on air), PREVIEW (amber, local test), idle."""
    test_requested = QtCore.pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "idle"
        self.last = None
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        self.tally = W.QLabel("NO SIGNAL")
        self.tally.setObjectName("tally")
        self.tally.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(self.tally)
        self.view = W.QLabel()
        self.view.setObjectName("monitor")
        self.view.setAlignment(QtCore.Qt.AlignCenter)
        self.view.setMinimumSize(320, 180)
        self.view.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        vrow = W.QHBoxLayout()            # 16:9 window, height follows the width (resizeEvent); TX spectrum beside it
        vrow.setSpacing(4)
        vrow.addWidget(self.view, 1)
        self.spectrum = TxSpectrumView()
        self.spectrum.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        vrow.addWidget(self.spectrum, 1)              # v0.52.0 (the user): only on the air, PTT off = hidden
        self.spectrum.hide()
        layout.addLayout(vrow)
        self.vrow = vrow                              # v0.54.0: video over spectrum when the column is wide
        row = W.QHBoxLayout()
        self.enabled = W.QCheckBox("Show program during TX")
        self.enabled.setChecked(True)
        row.addWidget(self.enabled)
        row.addStretch()
        self.test_button = W.QPushButton("Test source (no TX)")
        self.test_button.setCheckable(True)
        self.test_button.setMinimumWidth(190)
        self.test_button.toggled.connect(lambda on: self.test_button.setText(T("Stop test") if on else T("Test source (no TX)")))
        self.test_button.toggled.connect(self.test_requested.emit)
        row.addWidget(self.test_button)
        layout.addLayout(row)
        self.info = W.QLabel("")
        self.info.setObjectName("monitorInfo")
        layout.addWidget(self.info)
        self.decoder = Decoder(self)
        self.decoder.frame.connect(self.show_frame)
        self.frames = 0
        self.set_mode("idle")

    def set_mode(self, mode, text=""):
        self.mode = mode
        labels = {"idle": "NO SIGNAL", "program": "● PROGRAM — ON AIR", "preview": "PREVIEW — NO TX",
                  "waiting": "WAITING FOR VIDEO…"}
        self.tally.setText(T(labels.get(mode, mode)))
        self.tally.setProperty("mode", mode)
        self.tally.style().unpolish(self.tally)
        self.tally.style().polish(self.tally)
        self.info.setText(text)
        if mode == "idle":
            self.last = None
            self.view.clear()

    def start(self, port, mode):
        self.frames = 0
        self.set_mode("waiting", self.info.text())
        self._target = mode
        self.decoder.start(port)

    def stop(self):
        self.decoder.stop()
        self.set_mode("idle")

    def show_frame(self, image):
        if self.mode == "idle":
            return
        if self.mode == "waiting":
            self.set_mode(getattr(self, "_target", "program"), self.info.text())
        self.frames += 1
        self.last = image
        self.render()

    def render(self):
        if self.last is not None:
            pix = QtGui.QPixmap.fromImage(self.last)
            self.view.setPixmap(pix.scaled(self.view.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))

    def set_video_height(self, height):
        if self.view.height() != height:
            self.view.setFixedHeight(height)
            self.spectrum.setFixedHeight(height)
            self.render()

    def show_spectrum(self, port):
        """port: TX on air, real spectrum; None: PTT off, preview of the settings."""
        if port:
            self.spectrum.start(port)
        else:
            self.spectrum.stop()
        self.spectrum.setVisible(bool(port))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.render()


class TxSpectrumView(W.QWidget):
    """Spectrum of our own transmission, next to the TX PROGRAM video (12/12). Data from tx_dvbs --spectrum-udp:
    ESP32 = computed from the symbols sent to the board (same RRC 0.35 shaping as the firmware), Pluto = the very IQ
    samples of the DAC. Two scales: uplink (13 cm, what goes out) on top, downlink (3 cm, where QO-100 repeats it)
    below."""

    DL_OFFSET = 8089.5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sock = None
        self.msg, self.t = None, 0.0
        self.preview = None                  # PTT off: spectrum of the settings (frequency, SR, modulation)
        self.level_text = ""
        self.setMinimumSize(160, 90)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)

    def start(self, port):
        import socket
        self.stop()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", port))
        self.sock.setblocking(False)
        self.msg, self.t = None, 0.0
        self.timer.start()
        self.update()

    def stop(self):
        self.timer.stop()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None
        self.msg = None
        self.update()

    def poll(self):
        import json
        got = None
        while self.sock is not None:
            try:
                got = self.sock.recv(65536)
            except (BlockingIOError, OSError):
                break
            try:
                self.msg, self.t = json.loads(got), time.time()
            except ValueError:
                pass
        if got is not None or (self.msg and time.time() - self.t > 2):
            self.update()

    def set_preview(self, freq_mhz, sr, mod, fec):
        """Settings changed: what the transmission will look like (shown while no TX data arrive)."""
        key = (round(float(freq_mhz), 6), int(sr), mod, fec)
        if self.preview is not None and self.preview["key"] == key:
            return
        try:
            import tx_spectrum
            db, fs = tx_spectrum.preview_db(int(sr), mod, fec)
        except Exception:
            return
        self.preview = {"key": key, "f": key[0], "sr": key[1], "fs": fs, "kind": "preview",
                        "db": [float(v) for v in db]}
        self.update()

    @property
    def live(self):
        return self.sock is not None

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        small = QtGui.QFont("Sans Serif")
        small.setPixelSize(max(9, min(13, h // 16)))
        p.setFont(small)
        m = self.msg
        preview = False
        if not m and self.preview is not None:
            m, preview = self.preview, True
        if not m:
            p.setPen(QtGui.QColor("#6f8696"))
            p.drawText(self.rect(), QtCore.Qt.AlignCenter, T("TX spectrum: waiting for the transmission"))
            return
        top, bottom = 18, h - 18
        db = np.asarray(m["db"], float)
        fs, sr, f0 = float(m["fs"]), float(m["sr"]), float(m["f"])
        span = min(fs, max(2.2 * sr, 1.35 * sr * 1.5))                   # Hz shown around the TX frequency
        n = len(db)
        fx = (np.arange(n) - n / 2) * fs / n
        sel = np.abs(fx) <= span / 2
        xs = (fx[sel] / span + .5) * w
        ys = top + (-np.maximum(db[sel], -60) / 60) * (bottom - top)
        # grid: 10 dB, and the occupied band (SR x 1.35)
        p.setPen(QtGui.QPen(QtGui.QColor("#1e3a50"), 1))
        for k in range(1, 6):
            y = top + k / 6 * (bottom - top)
            p.drawLine(QtCore.QPointF(0, y), QtCore.QPointF(w, y))
        p.setPen(QtGui.QPen(QtGui.QColor("#5a6b78"), 1, QtCore.Qt.DashLine))
        for s in (-1, 1):
            x = (s * sr * 1.35 / 2 / span + .5) * w
            p.drawLine(QtCore.QPointF(x, top), QtCore.QPointF(x, bottom))
        path = QtGui.QPainterPath(QtCore.QPointF(xs[0], bottom))
        for x, y in zip(xs, ys):
            path.lineTo(QtCore.QPointF(x, y))
        path.lineTo(QtCore.QPointF(xs[-1], bottom))
        stale = not preview and time.time() - self.t > 2
        col = QtGui.QColor("#e0a020" if preview else "#6f7f8a" if stale else "#ff3426")
        fill = QtGui.QColor(col)
        fill.setAlpha(60)
        p.fillPath(path, fill)
        p.setPen(QtGui.QPen(col, 1.4))
        p.drawPath(path)
        # scales: UL 13 cm on top, DL 3 cm below (QO-100 uplink only)
        p.setPen(QtGui.QColor("#ff8a7a"))
        p.drawText(QtCore.QRectF(4, 1, w - 8, 16), QtCore.Qt.AlignLeft, f"UL {f0 - span / 2e6:.3f}")
        p.drawText(QtCore.QRectF(4, 1, w - 8, 16), QtCore.Qt.AlignCenter, f"TX {f0:.3f} MHz")
        p.drawText(QtCore.QRectF(4, 1, w - 8, 16), QtCore.Qt.AlignRight, f"{f0 + span / 2e6:.3f}")
        if 2400.0 <= f0 <= 2450.0:
            dl = f0 + self.DL_OFFSET
            p.setPen(QtGui.QColor("#37beff"))
            p.drawText(QtCore.QRectF(4, h - 17, w - 8, 16), QtCore.Qt.AlignLeft, f"DL {dl - span / 2e6:.3f}")
            p.drawText(QtCore.QRectF(4, h - 17, w - 8, 16), QtCore.Qt.AlignCenter, f"QO-100 DL {dl:.3f} MHz")
            p.drawText(QtCore.QRectF(4, h - 17, w - 8, 16), QtCore.Qt.AlignRight, f"{dl + span / 2e6:.3f}")
        src = (T("PTT OFF · preview of the settings") if preview else T("Pluto: real DAC samples")
               if m.get("kind") == "pluto" else T("HackRF: the IQ samples sent") if m.get("kind") == "hackrf"
               else T("ESP32: computed from the symbols sent"))
        info = f"{sr / 1000:g} kS · {src}" + (f" · {self.level_text}" if self.level_text and not preview else "")
        if stale:
            info = T("no data for") + f" {int(time.time() - self.t)} s · " + info
        p.setPen(QtGui.QColor("#9fb4c2"))
        p.drawText(QtCore.QRectF(6, top + 2, w - 12, 16), QtCore.Qt.AlignRight, info)


class ScopeSquare(W.QWidget):
    """Square scope as in the Pd4Pdx DATV RX monitor: PSK SYMBOLS (constellation) or IQ RAW, with persistence.
    feed(points) takes (i, q) pairs in -1..1; without data it shows the empty graticule."""

    BINS = 128                       # density grid (cells) over -RANGE..RANGE on both axes
    RANGE = 1.0 / .9                 # same scale as before: a point at 1.0 sits at 45 % of the side from the centre
    DECAY = .90                     # persistence: each new block adds to the faded previous ones

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.title = title
        self.points = []
        self.live = False
        self.hist = None
        self.image = None
        self.setMinimumSize(120, 120)

    @staticmethod
    def _lut():
        """Density colours: deep blue (few hits) -> cyan -> green -> yellow -> red (the centre of a cluster)."""
        stops = [(0.0, (10, 40, 230)), (.22, (0, 150, 255)), (.42, (0, 225, 200)), (.58, (60, 235, 60)),
                 (.75, (250, 240, 20)), (.88, (255, 140, 0)), (1.0, (240, 30, 20))]
        lut = np.zeros((256, 4), np.uint8)
        for k in range(256):
            t = k / 255
            for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
                if t <= t1:
                    a = (t - t0) / (t1 - t0)
                    lut[k, :3] = [int(c0[j] + (c1[j] - c0[j]) * a) for j in range(3)]
                    break
            lut[k, 3] = 255
        return lut

    def _accumulate(self, points, keep):
        pts = np.asarray(points, np.float32).reshape(-1, 2) if len(points) else np.zeros((0, 2), np.float32)
        h, _, _ = np.histogram2d(-pts[:, 1], pts[:, 0], bins=self.BINS,
                                 range=[[-self.RANGE, self.RANGE], [-self.RANGE, self.RANGE]])
        self.hist = h if self.hist is None or not keep else self.hist * self.DECAY + h
        self.image = None

    def _render(self):
        h = self.hist
        if h is None or not h.any():
            return None
        # colour = local density (histogram smoothed over ~7 cells), drawn only where points fell: scattered dots,
        # blue at the edge of a cluster, red at its centre
        k = np.array([1, 4, 8, 10, 8, 4, 1], np.float32)
        k /= k.sum()
        s = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 0, h)
        s = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 1, s)
        v = np.clip((s / (float(s.max()) or 1.0)) ** .7, 0, 1)
        if not hasattr(ScopeSquare, "LUT"):
            ScopeSquare.LUT = self._lut()
        rgba = ScopeSquare.LUT[(v * 255).astype(np.uint8)]
        rgba[h < 0.25, 3] = 0                                            # empty cells: background shows through
        rgba = np.ascontiguousarray(rgba[:, :, [2, 1, 0, 3]])            # QImage ARGB32 is B,G,R,A in memory
        img = QtGui.QImage(rgba.data, self.BINS, self.BINS, self.BINS * 4, QtGui.QImage.Format_ARGB32).copy()
        return img

    def feed(self, points):
        self.points = list(points)[-4000:]
        self._accumulate(self.points, True)
        self.live = True
        self.update()

    def clear(self):
        self.points, self.live, self.hist, self.image = [], False, None, None
        self.update()

    def set_points(self, points):
        """New block of points, added to the faded density of the previous blocks."""
        self.points, self.live = list(points), True
        self._accumulate(self.points, True)
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        side = min(self.width(), self.height())
        r = QtCore.QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        p.fillRect(r, QtGui.QColor("#050608"))
        c = r.center()
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 14), 1))       # barely visible axes
        p.drawLine(QtCore.QPointF(r.left(), c.y()), QtCore.QPointF(r.right(), c.y()))
        p.drawLine(QtCore.QPointF(c.x(), r.top()), QtCore.QPointF(c.x(), r.bottom()))
        p.setPen(QtGui.QPen(QtGui.QColor("#2a2f38"), 1))
        p.drawRect(r.adjusted(0, 0, -1, -1))
        if self.points:
            if self.image is None:
                self.image = self._render()
            if self.image is not None:
                p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                p.drawImage(r.adjusted(1, 1, -1, -1), self.image)
        p.setPen(QtGui.QColor("#37beff" if self.live else "#788c96"))
        p.setFont(QtGui.QFont("Sans Serif", 9, QtGui.QFont.Bold))
        p.drawText(r.adjusted(6, 4, -6, -4), QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft, T(self.title))
        if not self.points:
            p.setPen(QtGui.QColor("#4a5a66"))
            p.setFont(QtGui.QFont("Sans Serif", 8))
            p.drawText(r, QtCore.Qt.AlignCenter, T("no data"))


class SpectrumView(W.QWidget):
    """RX spectrum (upper 45 %) and waterfall, in the 16:9 area of the RX monitor until the video exists (RX-3).
    A click on a signal asks to centre the RX on it (signal clicked: MHz, SR)."""
    clicked = QtCore.pyqtSignal(float, int)
    osd_toggled = QtCore.pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.osd = None                     # dict: name, provider, streams, lock, mer, snr, extra
        self.osd_on = True
        self.setMinimumSize(160, 90)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        self.db = None
        self.water = None
        self.center_mhz, self.span_hz, self.sr = 0.0, 0.0, 0.0
        self.message = T("RX stopped")
        self.notice = ""                    # e.g. "station on air without a program", drawn over the spectrum
        self.frame, self.frame_t = None, 0.0
        self.strip = True                   # spectrum strip over the lower part of the picture (False: it is beside)

    def set_message(self, text):
        self.message, self.db, self.water, self.frame = text, None, None, None
        self.update()

    def set_frame(self, image):
        """Decoded RX video: shown full size, the spectrum moves to a strip over its lower part."""
        self.frame, self.frame_t = image, time.time()
        self.update()

    def video_live(self):
        return self.frame is not None and time.time() - self.frame_t < 2.0

    def set_osd(self, on):
        self.osd_on = bool(on)
        self.update()

    def mouseDoubleClickEvent(self, event):
        self.set_osd(not self.osd_on)       # double click: information on / off
        self.osd_toggled.emit(self.osd_on)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.RightButton:
            self.set_osd(not self.osd_on)   # right click: information on / off
            self.osd_toggled.emit(self.osd_on)
            event.accept()
            return
        if event.button() == QtCore.Qt.LeftButton and self.video_live() and not self.strip:
            event.accept()                  # picture only (the spectrum is beside it): no tuning
            return
        if event.button() == QtCore.Qt.LeftButton and self.db is not None and self.span_hz:
            import rx_band
            half = self.span_hz / 2e6
            freqs = np.linspace(self.center_mhz - half, self.center_mhz + half, len(self.db))
            f = self.center_mhz - half + event.pos().x() / max(1, self.width()) * 2 * half
            hit = rx_band.detect_signal(freqs, self.db, f, search_mhz=0.1)
            if hit:
                self.clicked.emit(round(hit[0], 3), int(hit[1]))
            event.accept()
            return
        super().mousePressEvent(event)

    def feed(self, db, center_mhz, span_hz, sr):
        self.db, self.center_mhz, self.span_hz, self.sr = db, center_mhz, span_hz, sr
        w = max(16, self.width())
        row = QtGui.QImage(w, 1, QtGui.QImage.Format_RGB32)
        lo, hi = float(np.percentile(db, 10)) - 3, float(np.max(db)) + 3
        idx = np.clip(((np.interp(np.linspace(0, len(db) - 1, w), np.arange(len(db)), db) - lo) / max(hi - lo, 1e-6)
                       * 255), 0, 255).astype(np.uint8)
        lut = WATER_LUT
        for x in range(w):
            row.setPixel(x, 0, lut[idx[x]])
        h = max(1, int(self.height() * .55))
        if self.water is None or self.water.width() != w or self.water.height() != h:
            self.water = QtGui.QImage(w, h, QtGui.QImage.Format_RGB32)
            self.water.fill(QtGui.QColor("#05080c"))
        p = QtGui.QPainter(self.water)
        p.drawImage(0, 1, self.water.copy(0, 0, w, h - 1))
        p.drawImage(0, 0, row)
        p.end()
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        self.paint_main(p)
        p.resetTransform()
        if self.osd_on and self.osd and self.video_live():
            self.paint_osd(p)
        if self.notice and not self.video_live():
            f = QtGui.QFont("Sans Serif")
            f.setPixelSize(max(12, min(26, self.width() // 30)))
            f.setBold(True)
            p.setFont(f)
            box = QtCore.QRectF(8, self.height() * .18, self.width() - 16, self.height() * .3)
            p.fillRect(box, QtGui.QColor(0, 0, 0, 170))
            p.setPen(QtGui.QColor("#ffb020"))
            p.drawText(box, QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap,
                       self.notice + "\n" + (T("the station sends a damaged or undecodable video")
                                              if self.notice.startswith(T("TS received but no picture"))
                                              else T("LOCK and TS are fine: there is no video or audio to show")))

    def paint_osd(self, p):
        """Service and reception information over the picture (right click / double click: off and on)."""
        o, r = self.osd, getattr(self, "video_rect", None) or self.rect()
        scale = max(.55, min(1.6, r.width() / 640))
        big = QtGui.QFont("Sans Serif")
        big.setPixelSize(int(22 * scale))
        big.setBold(True)
        small = QtGui.QFont("Sans Serif")
        small.setPixelSize(int(13 * scale))
        m = int(8 * scale)
        lines = [(o.get("name") or T("RX"), big, "#ffffff")]
        if o.get("provider"):
            lines.append((o["provider"], small, "#c8d6e0"))
        if o.get("streams"):
            lines.append((o["streams"], small, "#c8d6e0"))
        w = max(QtGui.QFontMetrics(f).horizontalAdvance(t) for t, f, _c in lines) + 2 * m
        h = sum(QtGui.QFontMetrics(f).height() for _t, f, _c in lines) + 2 * m
        box = QtCore.QRectF(r.left() + m, r.top() + m, w, h)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(0, 0, 0, 150))
        p.drawRoundedRect(box, 6, 6)
        y = box.top() + m
        for t, f, c in lines:
            p.setFont(f)
            p.setPen(QtGui.QColor(c))
            fh = QtGui.QFontMetrics(f).height()
            p.drawText(QtCore.QRectF(box.left() + m, y, w, fh), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, t)
            y += fh
        # right: LOCK, MER and S/N, large
        rows = [("LOCK" if o.get("lock") else "NO LOCK", "#3cdc78" if o.get("lock") else "#ff5a3c"),
                (f"MER {o['mer']}", "#ffffff") if o.get("mer") else None,
                (f"S/N {o['snr']}", "#ffffff") if o.get("snr") else None,
                (o["extra"], "#c8d6e0") if o.get("extra") else None]
        rows = [x for x in rows if x]
        fm = QtGui.QFontMetrics(big)
        rw = max(fm.horizontalAdvance(t) for t, _c in rows[:3]) + 2 * m
        if o.get("extra"):
            rw = max(rw, QtGui.QFontMetrics(small).horizontalAdvance(o["extra"]) + 2 * m)
        rh = fm.height() * min(3, len(rows)) + (QtGui.QFontMetrics(small).height() if o.get("extra") else 0) + 2 * m
        rbox = QtCore.QRectF(r.right() - rw - m, r.top() + m, rw, rh)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(0, 0, 0, 150))
        p.drawRoundedRect(rbox, 6, 6)
        y = rbox.top() + m
        for t, c in rows:
            f = small if t == o.get("extra") else big
            p.setFont(f)
            p.setPen(QtGui.QColor(c))
            fh = QtGui.QFontMetrics(f).height()
            p.drawText(QtCore.QRectF(rbox.left(), y, rw - m, fh), QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, t)
            y += fh

    def paint_main(self, p):
        r = self.rect()
        p.fillRect(r, QtGui.QColor("#05080c"))
        video = self.video_live()
        if video:
            img = self.frame.scaled(r.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
            self.video_rect = QtCore.QRect((r.width() - img.width()) // 2, (r.height() - img.height()) // 2,
                                           img.width(), img.height())
            p.drawImage(self.video_rect.topLeft(), img)
        if video and (not self.osd_on or not self.strip):   # right click: clean picture; or spectrum beside the video
            return
        if self.db is None:
            if not video:
                p.setPen(QtGui.QColor("#788c96"))
                p.drawText(r, QtCore.Qt.AlignCenter, self.message)
            return
        if video:                                       # spectrum strip over the lower 22 % of the picture
            strip = int(r.height() * .22)
            p.translate(0, r.height() - strip)
            p.fillRect(QtCore.QRect(0, 0, r.width(), strip), QtGui.QColor(5, 8, 12, 170))
            r = QtCore.QRect(0, 0, r.width(), strip)
        top_h = int(r.height() * (1.0 if video else .45))
        db = self.db
        lo, hi = float(np.percentile(db, 10)) - 3, float(np.max(db)) + 6
        w = r.width()
        # occupied band of the expected signal (RRC 0.35)
        if self.span_hz and self.sr:
            bw = self.sr * 1.35 / self.span_hz * w
            p.fillRect(QtCore.QRectF(w / 2 - bw / 2, 0, bw, top_h), QtGui.QColor(55, 190, 255, 28))
        p.setPen(QtGui.QPen(QtGui.QColor("#1e3a50"), 1))
        for k in range(1, 4):
            p.drawLine(0, top_h * k // 4, w, top_h * k // 4)
        p.drawLine(w // 2, 0, w // 2, top_h)
        xs = np.linspace(0, w - 1, len(db))
        ys = top_h - (db - lo) / max(hi - lo, 1e-6) * (top_h - 4)
        path = QtGui.QPainterPath(QtCore.QPointF(xs[0], ys[0]))
        for x, y in zip(xs[1:], ys[1:]):
            path.lineTo(float(x), float(y))
        p.setPen(QtGui.QPen(QtGui.QColor("#3cdc78"), 1.2))
        p.drawPath(path)
        if self.water is not None and not video:
            p.drawImage(QtCore.QRectF(0, top_h, w, r.height() - top_h), self.water)
        p.setPen(QtGui.QColor("#9fb4c2"))
        p.setFont(QtGui.QFont("Sans Serif", 8))
        half = self.span_hz / 2e6
        p.drawText(QtCore.QRectF(4, 2, 120, 14), QtCore.Qt.AlignLeft, f"{self.center_mhz - half:.3f}")
        p.drawText(QtCore.QRectF(w / 2 - 60, 2, 120, 14), QtCore.Qt.AlignCenter, f"{self.center_mhz:.3f} MHz")
        p.drawText(QtCore.QRectF(w - 124, 2, 120, 14), QtCore.Qt.AlignRight, f"{self.center_mhz + half:.3f}")


def _water_lut():
    lut = []
    for v in range(256):
        t = v / 255
        r = int(255 * min(1, max(0, 2 * t - .8)))
        g = int(255 * min(1, max(0, 2 * t - .3)) * .95)
        b = int(255 * min(1, max(0, .35 + 1.3 * t if t < .5 else 1.2 - 1.2 * t)))
        lut.append(QtGui.qRgb(r, g, b))
    return lut


WATER_LUT = _water_lut()



def tune_step_khz(modifiers):
    """Fine tuning step: 10 kHz, Ctrl 1 kHz, Shift 100 kHz."""
    if modifiers & QtCore.Qt.ControlModifier:
        return 1
    if modifiers & QtCore.Qt.ShiftModifier:
        return 100
    return 10


class WindowView(SpectrumView):
    """The picture of the RX monitor window: right click = telemetry on/off, double click = full screen,
    wheel / arrows = fine tuning, click on a signal in the spectrum = tune to it."""
    fullscreen = QtCore.pyqtSignal()
    nudge = QtCore.pyqtSignal(int)                  # kHz

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.hint, self.hint_t, self.hint_s = "", 0.0, 2.0
        self.setMouseTracking(True)
        self.idle = QtCore.QTimer(self, singleShot=True, interval=2500, timeout=self.hide_cursor)

    def show_hint(self, text, seconds=2.0):
        self.hint, self.hint_t, self.hint_s = text, time.time(), seconds
        self.update()
        QtCore.QTimer.singleShot(int(seconds * 1000) + 100, self.update)

    def hide_cursor(self):
        if self.video_live():                        # the arrow does not stay over the picture
            self.setCursor(QtCore.Qt.BlankCursor)

    def mouseMoveEvent(self, event):
        self.unsetCursor()
        self.idle.start()
        super().mouseMoveEvent(event)

    def wheelEvent(self, event):
        d = event.angleDelta().y() or event.angleDelta().x()
        if d:
            # Shift turns the wheel into a horizontal one on some systems: both axes are read
            self.nudge.emit((1 if d > 0 else -1) * tune_step_khz(event.modifiers()))
        event.accept()

    def mousePressEvent(self, event):
        # over a picture only the spectrum strip (lower 22 %) tunes: a click to focus the window must not retune
        if event.button() == QtCore.Qt.LeftButton and self.video_live() and \
                (not self.osd_on or event.pos().y() < self.height() * .78):
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.hint and time.time() - self.hint_t < self.hint_s:
            p = QtGui.QPainter(self)
            f = QtGui.QFont("Sans Serif")
            f.setPixelSize(max(14, min(34, self.width() // 28)))
            f.setBold(True)
            p.setFont(f)
            lines = self.hint.split("\n")
            if len(lines) > 1:                        # the help: smaller
                f.setPixelSize(max(12, min(22, self.width() // 60)))
                p.setFont(f)
            fm = QtGui.QFontMetrics(f)
            w = min(self.width() - 16, max(fm.horizontalAdvance(x) for x in lines) + 30)
            h = fm.height() * len(lines) + 14
            box = QtCore.QRect((self.width() - w) // 2, int(self.height() * .76) - h - 8, w, h)   # over the spectrum strip
            p.fillRect(box, QtGui.QColor(0, 0, 0, 190))
            p.setPen(QtGui.QColor("#32ff6e"))
            p.drawText(box, QtCore.Qt.AlignCenter, self.hint)
            p.end()

    def mouseDoubleClickEvent(self, event):
        self.fullscreen.emit()


class RxMonitorWindow(W.QWidget):
    """Received video in a window of its own, to drag to an external monitor: the 1280x720 pictures of the RX
    A/V decoder (in sync with the sound), the same telemetry as the RX monitor over the picture."""
    closed = QtCore.pyqtSignal()

    def __init__(self, osd_on=True):
        super().__init__(None, QtCore.Qt.Window)
        self.setWindowTitle("Pd4Pdx Desktop · RX monitor")
        self.setObjectName("rxMonitorWindow")
        self.setStyleSheet("QWidget#rxMonitorWindow { background: #05080c; }")   # not inherited by tooltips
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = WindowView(self)
        self.view.set_osd(osd_on)
        self.view.set_message(T("RX stopped"))
        # 21/12: no tooltip over the picture (it appeared as a black box when the mouse moved on the video): the
        # commands are shown for a few seconds when the window opens
        self.help_text = (T("Right click: telemetry and spectrum on/off · double click or F: full screen · Esc: window") + "\n" +
                          T("Wheel or ←/→: fine tuning 10 kHz (Ctrl 1 kHz, Shift 100 kHz) · click on a signal: tune to it"))
        QtCore.QTimer.singleShot(300, lambda: self.view.show_hint(self.help_text, 6.0))
        self.view.fullscreen.connect(self.toggle_full)
        lay.addWidget(self.view)
        self.resize(960, 540)

    def toggle_full(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
        elif event.key() == QtCore.Qt.Key_F:
            self.toggle_full()
        elif event.key() in (QtCore.Qt.Key_Left, QtCore.Qt.Key_Right, QtCore.Qt.Key_Down, QtCore.Qt.Key_Up):
            up = event.key() in (QtCore.Qt.Key_Right, QtCore.Qt.Key_Up)
            self.view.nudge.emit((1 if up else -1) * tune_step_khz(event.modifiers()))
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)

def ti_video_hint(demod):
    try:
        return demod.relay.info.video
    except Exception:
        return ""


class RxPanel(W.QWidget):
    """RX monitor: source, frequency, SR and start (RX-1: spectrum, waterfall and IQ RAW; LOCK/MER/video in RX-3),
    status line, constellation and IQ squares."""
    spectrum = QtCore.pyqtSignal(float, float, object)      # center MHz, span Hz, dB (for the band spectrum)
    lock_changed = QtCore.pyqtSignal(bool)
    tuned = QtCore.pyqtSignal(float, int, bool)              # downlink MHz, SR, running
    clicked_tune = QtCore.pyqtSignal(float, int)              # v0.54.0: a click on a signal (TX⇄RX SYNC)

    def __init__(self, parent=None, store=None):
        super().__init__(parent)
        import rx_iq
        self.rx_iq, self.store, self.engine = rx_iq, (store or None), None
        store = self.store
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        self.tally = W.QLabel(T("RX — NO SIGNAL"))
        self.tally.setObjectName("tally")
        self.tally.setAlignment(QtCore.Qt.AlignCenter)
        self.tally.setProperty("mode", "idle")
        layout.addWidget(self.tally)
        ctl = W.QHBoxLayout()
        ctl.setSpacing(4)
        self.source = W.QComboBox()
        for key, label in rx_iq.SOURCES.items():
            self.source.addItem(T(label), key)
        self.freq = W.QDoubleSpinBox()
        self.freq.setDecimals(3)
        self.freq.setRange(24.0, 12000.0)
        self.freq.setSuffix(" MHz")
        self.freq.setToolTip(T("Downlink frequency (with an LNB: the RTL tunes downlink - LNB LO, set in Settings)"))
        self.sr = W.QComboBox()
        for v in (66, 125, 250, 333, 500, 1000, 1500):
            self.sr.addItem(f"{v} kS", v * 1000)
        self.run_button = W.QPushButton(T("RX START"))
        self.run_button.setCheckable(True)
        self.run_button.toggled.connect(self.toggle)
        for w in (self.source, self.sr):
            w.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(5)
        self.freq.setMinimumWidth(60)
        self.run_button.setMinimumWidth(40)
        ctl.addWidget(self.source, 3)
        ctl.addWidget(self.freq, 3)
        ctl.addWidget(self.sr, 2)
        ctl.addWidget(self.run_button, 2)
        layout.addLayout(ctl)
        if store is not None:
            self.source.setCurrentIndex(max(0, self.source.findData(store.value("rx_source", "sim"))))
            self.freq.setValue(float(store.value("rx_freq", 10497.75)))
            self.sr.setCurrentIndex(max(0, self.sr.findData(int(store.value("rx_sr", 333000)))))
        else:
            self.freq.setValue(10497.75)
            self.sr.setCurrentIndex(self.sr.findData(333000))
        self.view = SpectrumView()
        self.view.setObjectName("monitor")
        self.view.clicked.connect(self.click_tune)
        self.view.setToolTip(T("Click a signal to centre the RX on it"))
        self.before_start = None
        self.busy_check = None                       # (key) -> why this receiver cannot start now (HackRF in TX)
        self.wide_ok = lambda kind: False        # v0.74.0: set by the main window (one clock with a Pluto DATV TX)
        self.direct_rx = False                   # v0.30.0: DATV TROPO = the band received directly, no LNB
        self.freq.valueChanged.connect(lambda _v: self.emit_tuned())
        self.sr.currentIndexChanged.connect(lambda _i: self.emit_tuned())
        # with the RX running a new SR, frequency or source restarts it by itself (no STOP needed); the frequency
        # waits until the typing/scrolling pauses
        self.retune_timer = QtCore.QTimer(self)
        self.retune_timer.setSingleShot(True)
        self.retune_timer.timeout.connect(self.live_restart)
        self.freq.valueChanged.connect(lambda _v: self.live_change(700))
        self.sr.currentIndexChanged.connect(lambda _i: self.live_change(0))
        self.source.currentIndexChanged.connect(lambda _i: self.live_change(0))
        # 21/12: with a picture the RX spectrum goes BESIDE the video (like TX PROGRAM | TX spectrum), not over it
        self.side = SpectrumView()
        self.side.setObjectName("monitor")
        self.side.set_osd(False)
        self.side.clicked.connect(self.click_tune)
        self.side.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        self.side.hide()
        vrow = W.QHBoxLayout()
        vrow.setSpacing(4)
        vrow.addWidget(self.view, 1)
        vrow.addWidget(self.side, 1)
        layout.addLayout(vrow)
        self.vrow = vrow                             # v0.54.0: video over spectrum when the column is wide
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.refresh)
        self.status = W.QLabel("LOCK —   MER — dB   SR —   offset —")
        self.status.setObjectName("monitorInfo")
        self.status.setWordWrap(True)
        srow = W.QHBoxLayout()
        srow.setSpacing(4)
        srow.addWidget(self.status, 1)
        self.player_button = W.QToolButton()
        self.player_button.setObjectName("playerKey")
        self.player_button.setText("📺 " + T("PLAYER") + " ▾")
        self.player_button.setToolTip(T("Show the received TS in an external window (with audio) or in VLC"))
        self.player_button.setPopupMode(W.QToolButton.InstantPopup)
        menu = W.QMenu(self.player_button)
        menu.addAction(T("Pd4Pdx window with telemetry (external monitor)"), lambda: self.open_player("window"))
        menu.addAction(T("External window with audio (ffplay)"), lambda: self.open_player("ffplay"))
        menu.addAction(T("VLC"), lambda: self.open_player("vlc"))
        menu.addAction(T("UDP output only (other players)"), lambda: self.open_player("udp"))
        menu.addSeparator()
        menu.addAction(T("Close the external player"), self.close_player)
        self.player_button.setMenu(menu)
        layout.addLayout(srow)
        import textwrap
        self.autoplay = W.QCheckBox("\n".join(textwrap.wrap(T("Play automatically in the player window"), 26)))
        self.autoplay.setObjectName("autoPlay")
        self.autoplay.setToolTip(T("At the first LOCK the received audio/video opens by itself in the last player "
                                   "chosen (ffplay or VLC); if you close the window it stays closed until the next "
                                   "RX START"))
        self.autoplay.setChecked(str(self.setting("rx_autoplay", "false")).lower() == "true")
        self.autoplay.toggled.connect(self.autoplay_toggled)
        self.auto_opened = False                     # auto-play done for this RX START (closing it is respected)
        self.player = None
        self.player_kind = ""
        self.monwin = None                           # Pd4Pdx RX monitor window (external monitor)
        self.last_lock = False
        self.last_snr, self.last_snr_t = 0.0, 0.0
        self.status.setTextFormat(QtCore.Qt.RichText)
        self.view.set_osd(str(self.setting("rx_osd", "true")).lower() == "true")
        self.view.osd_toggled.connect(lambda on: self.store is not None and self.store.setValue("rx_osd", on))
        row = W.QHBoxLayout()
        row.setSpacing(6)
        self.constellation = ScopeSquare("PSK SYMBOLS")
        self.iq = ScopeSquare("IQ RAW")
        row.addWidget(self.constellation)
        row.addWidget(self.iq)
        self.player_box = box = W.QWidget()          # player controls beside the squares: they take no height
        box.setSizePolicy(W.QSizePolicy.Preferred, W.QSizePolicy.Ignored)
        side = W.QVBoxLayout(box)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(6)
        side.addWidget(self.player_button, 0, QtCore.Qt.AlignLeft)
        side.addWidget(self.autoplay, 0, QtCore.Qt.AlignLeft)
        arow = W.QHBoxLayout()                       # audio of the RX on the PC speakers
        arow.setSpacing(6)
        self.audio_button = W.QToolButton()
        self.audio_button.setObjectName("audioKey")
        self.audio_button.setCheckable(True)
        self.audio_button.setChecked(str(self.setting("rx_audio", "true")).lower() == "true")
        self.audio_button.setToolTip(T("Audio of the received signal on the PC speakers (silent while an external "
                                       "player is open)"))
        self.audio_button.toggled.connect(self.audio_toggled)
        self.audio_vol = W.QSlider(QtCore.Qt.Horizontal)
        self.audio_vol.setRange(0, 100)
        self.audio_vol.setValue(int(float(self.setting("rx_audio_vol", 80))))
        self.audio_vol.setFixedWidth(110)
        self.audio_vol.setToolTip(T("RX audio volume"))
        self.audio_vol.sliderReleased.connect(self.audio_volume_changed)
        arow.addWidget(self.audio_button)
        arow.addWidget(self.audio_vol)
        arow.addStretch(1)
        side.addLayout(arow)
        side.addStretch(1)
        self.audio = AudioOut()
        self.audio_port = None
        self.audio_restarts = 0
        self.update_audio_button()
        row.addWidget(box, 1)
        layout.addLayout(row)

    def click_tune(self, f, sr):
        """A click on a signal of the RX monitor spectrum: centre the RX there, then tell the main window (SYNC)."""
        self.tune(f, sr)
        self.clicked_tune.emit(float(f), int(sr))

    def set_sizes(self, video_height, square, cap=None, side_height=None):
        square = max(square, self.player_box.sizeHint().height())     # the player controls always fit beside
        if cap is not None:                     # v0.38.3: never wider than the column (it made the dock grow)
            square = min(square, cap)
        if self.view.height() != video_height:
            self.view.setFixedHeight(video_height)
        side_height = video_height if side_height is None else side_height   # v0.54.0: shorter under the picture
        if self.side.height() != side_height:
            self.side.setFixedHeight(side_height)
        for sq in (self.constellation, self.iq):
            if sq.width() != square or sq.height() != square:
                sq.setFixedSize(square, square)

    def set_esp_port(self, device):
        """COM port of an ESP32-C5 free for the reception (not the TX board), or None."""
        i = self.source.findData("esp32c5")
        if i >= 0:
            self.source.setItemText(i, T("ESP32-C5 13 cm") + (f" · {device}" if device else " · " + T("not connected")) + " (RX-4)")
        self.esp_port = device

    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def nudge(self, khz):
        """Fine tuning from the monitor window: the frequency moves at once, the RX restarts after a pause of 0.7 s
        (several wheel steps = one restart)."""
        self.freq.setValue(round(self.freq.value() + khz / 1000, 3))
        if self.monwin is not None:
            self.monwin.view.show_hint(f"{self.freq.value():.3f} MHz   ({khz:+d} kHz)")

    def live_change(self, delay_ms):
        if self.running():
            self.retune_timer.start(delay_ms)

    def live_restart(self):
        if self.running():
            self.restart_keep_player()

    def restart_keep_player(self):
        """Stop and start again for a new SR/frequency/source: an open external player stays open and gets the
        new stream on the same UDP port."""
        self.keep_player = True
        try:
            self.run_button.setChecked(False)
            self.run_button.setChecked(True)
        finally:
            self.keep_player = False
        d = getattr(self, "demod", None)
        if not self.running():
            self.close_player()                      # the new start failed: nothing to show
        elif d is not None and (self.player is not None or self.player_kind == "udp"):
            d.relay.external = ("127.0.0.1", self.ext_port())
            self.auto_opened = True                  # already showing: the auto-play does not open a second one

    def toggle(self, on):
        if on:
            self.start()
        else:
            self.stop()

    def running(self):
        return self.engine is not None

    def emit_tuned(self):
        if self.sr.currentData():
            self.tuned.emit(self.freq.value(), int(self.sr.currentData()), self.running())

    def tune(self, dl_mhz, sr, start=False):
        """New downlink frequency / SR (band spectrum or monitor click, linked TX slot): restart the RX if it runs."""
        sr = int(sr)
        if self.sr.findData(sr) < 0:
            rates = sorted({int(self.sr.itemData(i)) for i in range(self.sr.count())} | {sr})
            self.sr.blockSignals(True)
            self.sr.clear()
            for v in rates:
                self.sr.addItem(f"{v / 1000:g} kS", v)
            self.sr.blockSignals(False)
        was = self.running()
        self.freq.blockSignals(True)                 # one restart below, not one per field
        self.sr.blockSignals(True)
        self.freq.setValue(dl_mhz)
        self.sr.setCurrentIndex(self.sr.findData(sr))
        self.freq.blockSignals(False)
        self.sr.blockSignals(False)
        self.retune_timer.stop()
        if was:
            self.restart_keep_player()
        elif start:
            self.run_button.setChecked(True)
        self.emit_tuned()

    def lnb_lo(self):
        """LNB LO in MHz (0 = direct reception: DATV TROPO)."""
        return 0.0 if self.direct_rx else float(self.setting("lnb_lo", 9750.0))

    def rx_lo(self, mhz):
        """v0.76.0: LO in front of the receiver for mhz: a converter of the station, else the LNB (0 = direct)."""
        import converters
        return converters.rx_lo(mhz, self.lnb_lo())

    def board_sr(self, sr):
        """v0.75.1: the Pluto boards halve 2.4 MS/s by themselves up to 400 kS: on the terrestrial bands no, so also the
        narrow reception (TX of the same board on the air, network link) shows its 1.92 MHz."""
        return max(sr, 500000) if self.direct_rx else sr

    def has_band(self):
        """The running reception gives more than its channel (datv_wide)."""
        return self.engine is not None and hasattr(self.engine.src, "wides_after")

    def start(self):
        if self.before_start:
            self.before_start()
        rx = self.rx_iq
        key, sr, f = self.source.currentData(), int(self.sr.currentData()), self.freq.value()
        if key != "sim":                       # v0.26.0: 2400.216 (uplink) with the LNB -> 10489.716 (downlink)
            dl = rx.rx_downlink(f, self.lnb_lo())
            if dl != f:
                self.freq.blockSignals(True)
                self.freq.setValue(dl)
                self.freq.blockSignals(False)
                f = dl
        if self.store is not None:
            for k, v in (("rx_source", key), ("rx_freq", f), ("rx_sr", sr)):
                self.store.setValue(k, v)
        try:
            why = self.busy_check(key) if self.busy_check and key != "hackrf" else ""
            if why:                            # v0.29.0: an SSTV / HSmodem module receives with this device
                raise ValueError(why)
            if key == "sim":
                src = rx.S2SimSource(sr=sr, sps=4 if sr <= 500000 else 2, fec="3/4", esn0_db=12.0, offset_hz=sr * .006)
                self.span_center = f
            elif key == "rtl":
                lo = self.rx_lo(f)
                f_if = rx.if_frequency(f, lo)
                if not rx.RTL_RANGE_MHZ[0] <= f_if <= rx.RTL_RANGE_MHZ[1]:
                    raise ValueError(T("RTL frequency outside 24..1766 MHz") + f": {f_if:.3f} MHz (LNB LO {lo:g})")
                gain = self.setting("rtl_gain", "30")
                rate = 2.4e6 if self.direct_rx else rx.rtl_rate(sr)     # v0.74.0: the widest
                src = rx.RtlSource(f_if * 1e6, rate, None if str(gain) == "auto" else float(gain),
                                   int(float(self.setting("rtl_ppm", 0))))
                self.span_center = f
            elif key == "pluto":
                import pluto
                lo = self.rx_lo(f)
                f_if = rx.if_frequency(f, lo)
                if not pluto.RANGE_MHZ[0] <= f_if <= pluto.RANGE_MHZ[1]:
                    raise ValueError(T("Pluto frequency outside 70..6000 MHz") + f": {f_if:.3f} MHz (LNB LO {lo:g})")
                gain = self.setting("pluto_rx_gain", "auto")
                src = pluto.PlutoRx(f_if * 1e6, self.board_sr(sr), None if str(gain) == "auto" else float(gain),
                                    str(self.setting("pluto_uri", pluto.DEFAULT_URI)), wide=self.wide_ok("pluto"))
                self.span_center = f
            elif key == "plutoplus":              # v0.64.0
                import pluto_plus
                lo = self.rx_lo(f)
                f_if = rx.if_frequency(f, lo)
                if not 70.0 <= f_if <= 6000.0:
                    raise ValueError(T("Pluto frequency outside 70..6000 MHz") + f": {f_if:.3f} MHz (LNB LO {lo:g})")
                src = pluto_plus.open_rx(self.store, f_if * 1e6, self.board_sr(sr), wide=self.wide_ok("plutoplus"),
                                         tx_idle=True)                                # v0.74.0: 8 MHz
                self.span_center = f
            elif key == "hackrf":
                why = self.busy_check("hackrf") if self.busy_check else ""
                if why:
                    raise ValueError(why)
                lo = self.rx_lo(f)
                f_if = rx.if_frequency(f, lo)
                if not rx.HACKRF_RANGE_MHZ[0] <= f_if <= rx.HACKRF_RANGE_MHZ[1]:
                    raise ValueError(T("HackRF frequency outside 1..6000 MHz") + f": {f_if:.3f} MHz (LNB LO {lo:g})")
                src = rx.HackrfSource(f_if * 1e6, 10e6 if self.direct_rx else rx.hackrf_rate(sr), int(float(self.setting("hackrf_lna", 24))),
                                      int(float(self.setting("hackrf_vga", 20))),
                                      str(self.setting("hackrf_rx_amp", "false")).lower() == "true")
                self.span_center = f
            elif key == "sdrplay":
                lo = self.rx_lo(f)
                f_if = rx.if_frequency(f, lo)
                if not rx.SDRPLAY_RANGE_MHZ[0] <= f_if <= rx.SDRPLAY_RANGE_MHZ[1]:
                    raise ValueError(T("SDRplay frequency outside 0..2000 MHz") + f": {f_if:.3f} MHz (LNB LO {lo:g})")
                if lo != self.lnb_lo():            # v0.76.0: its shared stream is made for the QO-100 LNB
                    raise ValueError(T("SDRplay: DVB-S2 through a converter is not possible, choose another RX tile"))
                gain = self.setting("sdrplay_gain", "auto")
                import sdrplay_hub                    # a channel of the one 10 MS/s stream (spectrum stays live)
                src = sdrplay_hub.open_channel(f, sr, lo, None if str(gain) == "auto" else float(gain),
                                               int(self.setting("sdrplay_lna", 4)), str(self.setting("sdrplay_ant", "A")))
                self.span_center = f
            else:
                raise ValueError(T("ESP32-C5 reception: phase RX-4 (not yet available)"))
        except Exception as e:
            self.view.set_message(f"{type(e).__name__}: {e}" if not isinstance(e, ValueError) else str(e))
            self.run_button.blockSignals(True)
            self.run_button.setChecked(False)
            self.run_button.blockSignals(False)
            return
        if key in ("pluto", "plutoplus") and getattr(src, "wide", False) or \
                key in ("rtl", "hackrf", "pluto", "plutoplus") and self.direct_rx:
            import datv_wide                             # v0.74.0: channel for the demodulator, whole band on screen
            src = datv_wide.wrap(src, sr, f)
        self.demod, self.decoder = None, None
        self.demod_error = ""
        try:
            import rx_s2
            port = free_udp_port()
            self.dec_port = port
            self.decoder = AVDecoder(self)                # picture and sound from one ffmpeg, in sync
            self.decoder.frame.connect(self.view.set_frame)
            self.decoder.start(port, self.setting("rx_hwdec", "cpu"))
            self.dec_restarts = 0
            self.ts_rate, self.ts_mark = 0.0, (time.time(), 0)
            self.demod = rx_s2.Demod(sr, src.rate, port)
            self.attach_window()
        except Exception as e:                       # no leandvb: spectrum only
            self.demod_error = f"{type(e).__name__}: {e}"
        self.engine = rx.RxEngine(src, sr, demod=self.demod)
        self.engine.start()
        self.auto_opened = False
        self.audio_port, self.audio_restarts = None, 0
        self.sync_audio()
        self.run_button.setText(T("RX STOP"))
        self.set_tally("search")
        self.timer.start()
        self.emit_tuned()

    def set_tally(self, state):
        text, mode = {"search": (T("RX — SEARCHING DVB-S2…"), "waiting"), "lock": (T("● RX — LOCK"), "lock"),
                      "spectrum": (T("RX — SPECTRUM ONLY (no leandvb)"), "preview"),
                      "idle": (T("RX — NO SIGNAL"), "idle")}[state]
        if self.tally.text() != text:
            self.tally.setText(text)
            self.tally.setProperty("mode", mode)
            self.tally.style().unpolish(self.tally)
            self.tally.style().polish(self.tally)

    def ext_port(self):
        return int(self.setting("rx_ext_port", 5004))

    def update_audio_button(self):
        on = self.audio_button.isChecked()
        self.audio_button.setText(("🔊 " if on else "🔇 ") + T("Audio"))

    def audio_wanted(self):
        """Internal audio: key on, RX with a demodulator, no external player (it has its own audio)."""
        return (self.audio_button.isChecked() and getattr(self, "demod", None) is not None and self.player is None
                and self.player_kind != "udp")

    def sync_audio(self):
        """Internal audio on/off to match audio_wanted(): the A/V decoder always decodes the sound (it is the
        clock of the pictures), it is only made silent."""
        dec = getattr(self, "decoder", None)
        if dec is not None:
            dec.set_volume(self.audio_vol.value() / 100)
            dec.set_audible(self.audio_wanted() and not getattr(self, "stopping", False))

    def audio_toggled(self, on):
        if self.store is not None:
            self.store.setValue("rx_audio", bool(on))
        self.update_audio_button()
        self.sync_audio()

    def audio_volume_changed(self):
        if self.store is not None:
            self.store.setValue("rx_audio_vol", self.audio_vol.value())
        if getattr(self, "decoder", None) is not None:
            self.decoder.set_volume(self.audio_vol.value() / 100)   # at once, no restart

    def autoplay_toggled(self, on):
        if self.store is not None:
            self.store.setValue("rx_autoplay", bool(on))
        if on and self.last_lock and self.player is None and getattr(self, "demod", None) is not None:
            self.auto_opened = True                  # ticked while already locked: open now
            self.open_player(self.auto_kind())

    def auto_kind(self):
        kind = str(self.setting("rx_player_kind", "ffplay"))
        return kind if kind in ("ffplay", "vlc", "window") else "ffplay"

    def maybe_autoplay(self, lock, ts_live):
        if lock and ts_live and self.autoplay.isChecked() and not self.auto_opened and self.player is None \
                and self.monwin is None:
            self.auto_opened = True
            self.open_player(self.auto_kind())

    @staticmethod
    def empty_text(kind):
        if kind == "f5oeo":
            return T("Station on air without a program (F5OEO filler only)")
        if kind == "filler":
            return T("Station on air without a program (null packets only)")
        return ""

    def open_player(self, kind):
        """External view of the received TS: the relay of the demodulator also sends it to 127.0.0.1:rx_ext_port."""
        import shutil
        if kind == "window":
            self.open_window()
            return
        d = getattr(self, "demod", None)
        if d is None:
            self.status.setText(T("Start the RX first: the external player shows the received TS"))
            return
        self.close_player(resync=False)
        port = self.ext_port()
        url = f"udp://127.0.0.1:{port}"
        d.relay.external = ("127.0.0.1", port)
        self.player_kind = kind
        if kind in ("ffplay", "vlc") and self.store is not None:
            self.store.setValue("rx_player_kind", kind)          # the auto-play uses the last player chosen
        try:
            if kind == "ffplay":
                self.player = subprocess.Popen(
                    ["ffplay", "-hide_banner", "-loglevel", "error", "-fflags", "nobuffer", "-flags", "low_delay",
                     "-framedrop", "-probesize", "5000000", "-analyzeduration", "6000000",
                     "-window_title", "Pd4Pdx Desktop · RX", "-x", "960", "-y", "540",
                     url + "?fifo_size=1000000&overrun_nonfatal=1"], stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **popen_flags())
            elif kind == "vlc":
                vlc = shutil.which("vlc") or next((p for p in (r"C:\Program Files\VideoLAN\VLC\vlc.exe",
                                                               r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe")
                                                   if os.path.exists(p)), None)
                if not vlc:
                    raise FileNotFoundError(T("VLC not found: install it or use the external window"))
                self.player = subprocess.Popen([vlc, "--network-caching=300", f"udp://@127.0.0.1:{port}"],
                                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                               stderr=subprocess.DEVNULL)
            self.player_button.setToolTip(T("External player") + f": {url}")
        except (OSError, FileNotFoundError) as e:
            d.relay.external = None
            self.player = None
            self.player_kind = ""
            self.status.setText(str(e))
            self.sync_audio()
            return
        self.player_button.setText("📺 " + T("PLAYER") + f" · {port} ▾")
        self.sync_audio()                            # the external player has its own audio: internal one silent

    def open_window(self):
        """The Pd4Pdx RX monitor window (with the telemetry, for an external monitor): the internal audio goes on."""
        if self.store is not None:
            self.store.setValue("rx_player_kind", "window")
        if self.monwin is None:
            self.monwin = RxMonitorWindow(str(self.setting("rx_ext_osd", "true")).lower() == "true")
            self.monwin.view.osd_toggled.connect(lambda on: self.store is not None and self.store.setValue("rx_ext_osd", on))
            self.monwin.closed.connect(self.window_closed)
            self.monwin.view.nudge.connect(self.nudge)
            self.monwin.view.clicked.connect(self.click_tune)
            self.monwin.show()
        else:
            self.monwin.showNormal()
            self.monwin.raise_()
            self.monwin.activateWindow()
        self.attach_window()

    def attach_window(self):
        dec = getattr(self, "decoder", None)
        if self.monwin is not None and dec is not None and not getattr(self.monwin, "attached", None) is dec:
            dec.frame.connect(self.monwin.view.set_frame)
            self.monwin.attached = dec

    def window_closed(self):
        win, self.monwin = self.monwin, None
        dec = getattr(win, "attached", None)
        if dec is not None:
            try:
                dec.frame.disconnect(win.view.set_frame)
            except TypeError:
                pass

    def close_window(self):
        if self.monwin is not None:
            self.monwin.close()

    def close_player(self, resync=True):
        proc, self.player = self.player, None
        if proc is not None:
            kill_tree(proc)
        d = getattr(self, "demod", None)
        if d is not None:
            d.relay.external = None
        self.player_kind = ""
        self.player_button.setText("📺 " + T("PLAYER") + " ▾")
        if resync:
            self.sync_audio()                        # back to the internal audio (if the RX runs)

    def stop(self):
        self.audio.stop()
        self.audio_port = None
        self.stopping = True
        try:
            self._stop()
        finally:
            self.stopping = False

    def _stop(self):
        if not getattr(self, "keep_player", False):
            self.close_player()
            if self.monwin is not None:
                self.monwin.view.osd = None
                self.monwin.view.set_message(T("RX stopped"))
        self.view.osd = None
        if self.last_lock:
            self.last_lock = False
            self.lock_changed.emit(False)
        if self.engine:
            self.engine.stop(wait_s=4.0)             # RTL released before a SCAN or a new RX opens it again
            self.engine = None
        for name in ("demod", "decoder"):
            obj = getattr(self, name, None)
            if obj is not None:
                obj.stop()
            setattr(self, name, None)
        self.constellation.clear()
        self.timer.stop()
        self.run_button.setText(T("RX START"))
        for w in (self.source, self.freq, self.sr):
            w.setEnabled(True)
        self.set_tally("idle")
        self.view.set_message(T("RX stopped"))
        self.side.hide()
        self.view.strip = True
        self.iq.clear()
        self.status.setText("LOCK —   MER — dB   SR —   offset —")
        self.emit_tuned()

    def refresh(self):
        e = self.engine
        if e is None:
            return
        if e.error:
            msg = e.error
            self.stop()
            self.view.set_message(msg)
            return
        snap = e.snapshot()
        if not snap:
            return
        if hasattr(e.src, "wides_after"):                # v0.74.0: the whole band received, each spectrum once
            for w in e.src.wides_after(getattr(self, "_wide_last", None)):
                self._wide_last = w
                self.spectrum.emit(*w)
        now = time.time()                             # v0.67.0: looked for 20 times per second, drawn once each (the
        if snap.get("t") == getattr(self, "_drawn_t", None) and now - self._drawn_at < .25:    # state goes on)
            return
        self._drawn_t, self._drawn_at = snap.get("t"), now
        # only the flat part of the receiver band (central 80 %): at the edges the analog filter and the
        # decimation filter roll off, and the noise inside them looked like a 1 MHz wide signal ("panettone")
        db_all = snap["db"]
        k = int(len(db_all) * self.rx_iq.EDGE_CUT)
        db, span = db_all[k:len(db_all) - k], snap["rate"] * (len(db_all) - 2 * k) / len(db_all)
        self.view.feed(db, self.span_center, span, e.sr)
        side = self.view.video_live() and getattr(self, "side_room", True)   # v0.57.0: only if it fits
        if side != self.side.isVisible():
            self.side.setVisible(side)
            self.view.strip = not side
        if side:
            self.side.feed(db, self.span_center, span, e.sr)
        if self.monwin is not None:                  # the external window too: never a stale "RX stopped"
            self.monwin.view.feed(db, self.span_center, span, e.sr)
        if snap.get("t") != getattr(self, "_emitted_t", None):      # v0.66.0: each analysis once
            self._emitted_t = snap.get("t")
            if not hasattr(e.src, "wides_after"):
                self.spectrum.emit(self.span_center, span, db)
        self.iq.set_points(snap["iq"])
        d = self.demod
        if d is None:
            self.set_tally("spectrum")
            self.status.setText(f"LOCK —   S/N {snap['snr']:.1f} dB   {snap['level']:.1f} dBFS   SR {e.sr / 1000:g} kS")
            return
        st, info = d.info.status, d.info
        fresh = time.time() - info.stamp < 3
        lock = fresh and st.get("LOCK", 0) >= 1
        self.set_tally("lock" if lock else "search")
        if info.symbols and fresh:
            self.constellation.set_points(info.symbols)
        mer = f"{st['MER']:.1f}" if fresh and "MER" in st else "—"
        off = f"{st['FREQ'] / 1000:+.1f} kHz" if fresh and "FREQ" in st else "—"
        # TS rate from the relay and watchdog of the video decoder: with LOCK and TS arriving but no picture for
        # 5 s (decoder ended, stream changed codec or size), start it again
        now = time.time()
        t_mark, b_mark = self.ts_mark
        if now - t_mark >= 1.0:
            self.ts_rate = (d.relay.bytes - b_mark) * 8 / (now - t_mark) / 1000
            self.ts_mark = (now, d.relay.bytes)
        ts_live = now - d.relay.last < 1.0
        dec = self.decoder
        empty = d.relay.info.empty if ts_live else ""
        if dec is not None and lock and ts_live and not empty and now - dec.started > 12 and \
                (not dec.running() or now - self.view.frame_t > 6):
            dec.start(self.dec_port, self.setting("rx_hwdec", "cpu"))
            self.dec_restarts += 1
        if self.player is not None and self.player.poll() is not None and self.player_kind == "ffplay":
            self.close_player()                  # window closed by the user
        late = f"   {T('dropped')} {d.dropped}" if d.dropped else ""
        late += f"   TS {self.ts_rate:.0f} kb/s" if ts_live else "   TS —"
        if self.dec_restarts:
            late += f"   video ↻{self.dec_restarts}"
        self.view.notice = self.empty_text(empty) if lock else getattr(self, "lnb_alert", "")
        waiting = lock and ts_live and not empty and dec is not None and now - self.view.frame_t > 4
        if not waiting:
            self.nopic_since = None
        elif getattr(self, "nopic_since", None) is None:
            self.nopic_since = now
        if waiting and now - self.nopic_since > 4:            # also across the decoder restarts of the watchdog
            # LOCK and TS but no picture: say so (corrupted video at the station, unknown codec...) instead of
            # an empty or stale screen
            vi = dec.video_info or ti_video_hint(d)
            self.view.notice = T("TS received but no picture") + (f" · {vi}" if vi else "")
        if self.monwin is not None:
            self.monwin.view.notice = self.view.notice
        dead = "" if d.running() else "   leandvb: " + " | ".join(info.log[-2:])
        if lock != self.last_lock:
            self.last_lock = lock
            self.lock_changed.emit(lock)
        self.maybe_autoplay(lock, ts_live)
        ti = d.relay.info
        dec = self.decoder
        streams = " · ".join(x for x in ((dec.video_info if dec else "") or ti.video,
                                          (dec.audio_info if dec else "") or ti.audio) if x)
        snr = f"{snap['snr']:.1f} dB"
        self.last_snr, self.last_snr_t = float(snap["snr"]), now      # read by the "signal ended" watch of the GUI
        self.view.osd = {"name": ti.name, "provider": ti.provider, "streams": streams, "lock": lock,
                         "mer": f"{mer} dB" if mer != "—" else "", "snr": snr,
                         "extra": f"{e.sr / 1000:g} kS · {self.freq.value():.3f} MHz · {off}"}
        if self.monwin is not None:
            self.monwin.view.osd = self.view.osd
            self.monwin.view.update()
        badge = ("<span style='background:#14a04a;color:white;font-weight:bold'>&nbsp;LOCK&nbsp;</span>" if lock else
                 "<span style='background:#b4321e;color:white;font-weight:bold'>&nbsp;NO LOCK&nbsp;</span>")
        name = f"&nbsp;&nbsp;<b>{ti.name}</b>" + (f" <span style='color:#9fb4c2'>({ti.provider})</span>" if ti.provider else "")             if ti.name else ""
        if self.view.notice:
            name = f"&nbsp;&nbsp;<b style='color:#ffb020'>{self.view.notice}</b>"
        self.status.setText(
            f"{badge}&nbsp;&nbsp;<span style='font-size:15pt;font-weight:bold'>MER {mer} dB</span>"
            f"&nbsp;&nbsp;<span style='font-size:15pt;font-weight:bold'>S/N {snr}</span>{name}<br>"
            f"<span style='color:#9fb4c2'>SR {e.sr / 1000:g} kS &nbsp; offset {off}{late}{dead}"
            + (f" &nbsp; {streams}" if streams else "") + "</span>")


class MonitorColumn(W.QWidget):
    """TX PROGRAM monitor and RX monitor; the two 16:9 videos and the two squares are sized to fill the column
    width, scaled down together when the height is not enough (no empty space around the video).
    v0.54.0 (the user, 29/12: "TX PROGRAM and RX monitor still cut in the main window"): docked in the main window
    the column is wide and low (about 1180 x 810 at 2560 x 1440), so the two monitors stacked fought for the height
    (TX tiny with PTT off, RX squeezed on the air, squares under the bottom below 1440). A wide column now shows
    them SIDE BY SIDE (TX left, RX right), each with its video OVER its spectrum; a tall one (detached window) keeps
    them stacked as before."""

    WIDE_ON, WIDE_OFF = 1.30, 1.18                 # width / height ratio to go side by side, and back (hysteresis)

    def __init__(self, tx_panel, rx_panel, parent=None):
        super().__init__(parent)
        self.tx, self.rx = tx_panel, rx_panel
        self.wide = False
        layout = W.QBoxLayout(W.QBoxLayout.TopToBottom, self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.cells = []
        for title, panel in (("TX PROGRAM monitor", tx_panel), ("RX monitor", rx_panel)):
            cell = W.QWidget()
            v = W.QVBoxLayout(cell)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(2)
            head = W.QLabel(T(title))
            head.setObjectName("monitorHead")
            v.addWidget(head)
            v.addWidget(panel)
            v.addStretch(1)
            layout.addWidget(cell, 1)
            self.cells.append(cell)
        self.set_wide(False)

    def set_wide(self, on):
        self.wide = bool(on)
        lay = self.layout()
        lay.setDirection(W.QBoxLayout.LeftToRight if on else W.QBoxLayout.TopToBottom)
        lay.setSpacing(8 if on else 2)
        # stacked: the cells keep their height and the space left goes under them; side by side: half width each
        lay.setStretch(0, 1 if on else 0)
        lay.setStretch(1, 1 if on else 0)
        if not on and lay.count() == 2:
            lay.addStretch(1)
        elif on and lay.count() == 3:
            lay.takeAt(2)
        for p in (self.tx, self.rx):
            p.vrow.setDirection(W.QBoxLayout.TopToBottom if on else W.QBoxLayout.LeftToRight)

    def panel_min_width(self):
        return max(self.tx.minimumSizeHint().width(), self.rx.minimumSizeHint().width())

    def minimumSizeHint(self):
        """The minimum of the stacked arrangement: a narrower dock goes back to stacked, it is never cut."""
        h = super().minimumSizeHint()
        return QtCore.QSize(self.panel_min_width(), h.height() if not self.wide else 120)

    def want_wide(self, width, height):
        if width < 2 * self.panel_min_width() + 24:
            return False
        ratio = width / max(1, height)
        return ratio >= (self.WIDE_OFF if self.wide else self.WIDE_ON)

    def fit(self, width, height):
        """Size the videos and squares for the visible area (width x height of the dock), never for the column's
        own height: fixed heights would otherwise push the dock, and the window, past the bottom of the screen."""
        wide = self.want_wide(width, height)
        if wide != self.wide:
            self.set_wide(wide)
        if self.wide:
            return self.fit_wide(width, height)
        self.rx.side_room = True                      # stacked: the spectrum beside the picture as before
        w = max(160, width - 12)
        video, square = w * 9 // 16, min((w - 6) // 2, int(w * .30))
        square = min(square, max(48, (w - self.rx.player_box.sizeHint().width() - 48) // 2))
        # v0.53.1: off the air the TX PROGRAM preview is half width too (it took the whole width when the TX
        # spectrum was hidden in v0.52.0 and pushed the RX monitor and its PLAYER keys under the bottom)
        tx_video = (w - 4) // 2 * 9 // 16
        if self.rx.side.isVisible():                                                   # RX video | RX spectrum
            video = (w - 4) // 2 * 9 // 16
        # v0.38.3: the two squares + the player column must fit the width: with a narrow column the squares, never
        # smaller than the player column, were wider than the dock, the dock grew, the squares grew again (every 1 s)
        cap = max(48, (w - self.rx.player_box.sizeHint().width() - 48) // 2)
        sq_min = min(self.rx.player_box.sizeHint().height(), cap)     # the squares never go below the player column
        row = max(self.rx.constellation.height(), sq_min)
        fixed = self.tx.view.height() + self.rx.view.height() + row
        overhead = self.layout().sizeHint().height() - fixed
        avail = height - overhead - 12
        # the RX video has priority: first the TX monitor gets smaller (down to 35 %), then the squares (40 %, not
        # below the player column), then the two videos together: the squares always stay inside the visible area
        tx_v, rx_v, sq = tx_video, video, max(square, sq_min)
        on_air = self.tx.spectrum.live               # in TX the TX PROGRAM + TX spectrum row has priority
        if tx_v + rx_v + sq > avail:
            if on_air:
                rx_v = max(int(video * .35), avail - tx_v - sq)
            else:
                tx_v = max(int(tx_video * .3), avail - rx_v - sq)
                if tx_v + rx_v + sq > avail:        # PTT off: TX preview spectrum still readable, RX gives some room
                    rx_v = max(int(video * .7), avail - tx_v - sq)
        if tx_v + rx_v + sq > avail:
            sq = max(int(square * .4), sq_min, avail - rx_v - tx_v)
        if tx_v + rx_v + sq > avail:
            k = max(0.1, (avail - sq) / max(1, tx_v + rx_v))
            tx_v, rx_v = int(tx_v * k), int(rx_v * k)
        self.tx.set_video_height(tx_v)
        self.rx.set_sizes(rx_v, min(sq, cap), cap)

    def fit_wide(self, width, height):
        """Side by side: each monitor in half the width, video over spectrum; each half fits the height alone."""
        half = (width - 8) // 2
        w = max(160, half - 12)                      # the panels have 6 px margins
        video = w * 9 // 16
        avail = height - 8
        # TX: video (+ spectrum under it on the air) + tally, check box, info
        n_tx = 2 if self.tx.spectrum.isVisible() else 1
        tx_over = self.cells[0].sizeHint().height() - self.tx.view.height() * n_tx
        tx_v = min(video, max(60, (avail - tx_over) // n_tx))
        # RX: video (+ spectrum under it with a picture) + status + squares beside the player keys
        n_rx = 2 if self.rx.side.isVisible() else 1
        cap = max(48, (w - self.rx.player_box.sizeHint().width() - 48) // 2)
        sq_min = min(self.rx.player_box.sizeHint().height(), cap)
        square = min((w - 6) // 2, int(w * .30), cap)
        row = max(self.rx.constellation.height(), sq_min)
        rx_over = self.cells[1].sizeHint().height() - self.rx.view.height() - \
            (self.rx.side.height() if n_rx == 2 else 0) - row
        sq = max(square, sq_min)
        # v0.57.0: a short dock (1600x900) cannot hold picture + spectrum under it + squares even at their minimum:
        # then the spectrum goes back to the strip over the picture (as with the panels stacked)
        room = int(60 * 1.4) + sq_min + rx_over + 8 <= avail
        if room != getattr(self.rx, "side_room", True):
            self.rx.side_room = room
            if not room and n_rx == 2:
                self.rx.side.hide()
                self.rx.view.strip = True
                n_rx = 1
                rx_over = self.cells[1].sizeHint().height() - self.rx.view.height() - row
        rx_v, side_k = video, (1.0 if n_rx == 2 else 0.0)
        need = lambda: int(rx_v * (1 + side_k)) + sq + rx_over
        if need() > avail:                           # first the squares (down to the player column),
            sq = max(sq_min, avail - int(rx_v * (1 + side_k)) - rx_over)
        if need() > avail and side_k:                # then the spectrum under the picture (down to 40 %),
            side_k = max(0.4, (avail - sq - rx_over) / max(1, rx_v) - 1)
        if need() > avail:                           # then the picture
            rx_v = max(60, int((avail - sq - rx_over) / (1 + side_k)))
        self.tx.set_video_height(tx_v)
        self.rx.set_sizes(rx_v, min(sq, cap), cap, side_height=max(40, int(rx_v * side_k)) if side_k else None)


class MonitorScroll(W.QScrollArea):
    """Holds the MonitorColumn: its minimum height no longer reaches the main window (at the smallest scale a
    vertical scroll bar appears instead of a window taller than the screen)."""

    def __init__(self, column, parent=None):
        super().__init__(parent)
        self.column = column
        self.setWidget(column)
        self.setWidgetResizable(True)
        self.setFrameShape(W.QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setMinimumHeight(120)
        self.refit = QtCore.QTimer(self)            # the status lines change height while the RX runs
        self.refit.timeout.connect(lambda: self.column.fit(self.viewport().width(), self.viewport().height()))
        self.refit.start(1000)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.column.fit(self.viewport().width(), self.viewport().height())

    def sizeHint(self):
        return QtCore.QSize(500, 300)

    def minimumSizeHint(self):
        return QtCore.QSize(self.column.minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width(), 120)
