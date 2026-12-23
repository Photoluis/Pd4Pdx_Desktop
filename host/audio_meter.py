"""Audio input meter in the style of OBS: two LED bars (L/R), -60..0 dBFS, green / yellow from -20 / red from -9,
peak held for 1.5 s. The level comes from its own small ffmpeg capture of the chosen device (48 kHz s16 stereo)."""
import math
import subprocess
import threading
import time

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets as W

from tx_media import popen_flags

import win_job
win_job.kill_children_on_exit()       # children end with this process, also outside tx_gui.main (tests, tools)

DB_MIN = -60.0
YELLOW_DB, RED_DB = -20.0, -9.0
HOLD_S = 1.5
RATE, CHUNK = 48000, 2400                                      # 50 ms


def peak_db(block):
    """Peak per channel of an (n, 2) int16 block, in dBFS (DB_MIN for silence)."""
    if not len(block):
        return [DB_MIN, DB_MIN]
    peaks = np.max(np.abs(block.astype(np.int32)), axis=0) / 32768.0
    return [max(DB_MIN, 20 * math.log10(p)) if p > 0 else DB_MIN for p in peaks]


def input_args(audio_source, device):
    if audio_source == "dshow":
        return ["-f", "dshow", "-audio_buffer_size", "50", "-i", f"audio={device}"]
    return ["-f", audio_source, "-i", device or "default"]


class LevelReader(threading.Thread):
    def __init__(self, audio_source, device, ffmpeg="ffmpeg"):
        super().__init__(daemon=True)
        self.cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"] + input_args(audio_source, device) + \
                   ["-vn", "-ac", "2", "-ar", str(RATE), "-f", "s16le", "-"]
        self.levels = [DB_MIN, DB_MIN]
        self.stamp = 0.0
        self.error = ""
        self.proc = None
        self.stopped = False

    def run(self):
        try:
            self.proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **popen_flags())
        except OSError as e:
            self.error = str(e)
            return
        size = CHUNK * 4
        while not self.stopped:
            data = self.proc.stdout.read(size)
            if not data or len(data) < 4:
                break
            block = np.frombuffer(data[:len(data) // 4 * 4], dtype="<i2").reshape(-1, 2)
            self.levels, self.stamp = peak_db(block), time.time()
        if not self.stopped:
            err = (self.proc.stderr.read() or b"").decode(errors="replace").strip().splitlines()
            self.error = err[-1] if err else "audio capture ended"

    def stop(self):
        self.stopped = True
        p = self.proc
        if p and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass


class AudioMeter(W.QWidget):
    """set_input(audio_source, device) starts/restarts the capture; set_input(None, None) stops it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(34)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        self.reader, self.key = None, None
        self.levels = [DB_MIN, DB_MIN]
        self.peaks = [[DB_MIN, 0.0], [DB_MIN, 0.0]]
        self.message = ""
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)

    def sizeHint(self):
        return QtCore.QSize(300, 34)

    def set_input(self, audio_source, device):
        key = (audio_source, device) if audio_source and audio_source != "none" and device else None
        if key == self.key:
            return
        self.stop()
        self.key = key
        if key is None:
            self.message = ""
            self.update()
            return
        self.message = ""
        self.reader = LevelReader(*key)
        self.reader.start()
        self.timer.start()

    def stop(self):
        if self.reader:
            self.reader.stop()
            self.reader = None
        self.timer.stop()
        self.levels = [DB_MIN, DB_MIN]
        self.peaks = [[DB_MIN, 0.0], [DB_MIN, 0.0]]
        self.update()

    def poll(self):
        r = self.reader
        if r is None:
            return
        now = time.time()
        if r.error:
            self.message = r.error[:120]
            self.reader = None
            self.timer.stop()
            self.levels = [DB_MIN, DB_MIN]
        else:
            fresh = now - r.stamp < 0.5
            new = r.levels if fresh else [DB_MIN, DB_MIN]
            # fast attack, falling 1.5 dB per 50 ms like a PPM
            self.levels = [n if n > o else max(n, o - 1.5) for n, o in zip(new, self.levels)]
            for k, lv in enumerate(self.levels):
                if lv >= self.peaks[k][0] or now - self.peaks[k][1] > HOLD_S:
                    self.peaks[k] = [lv, now]
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        r = self.rect().adjusted(16, 1, -1, -11)
        p.fillRect(self.rect(), QtGui.QColor("#05080c"))
        span = -DB_MIN
        bar_h = (r.height() - 2) / 2
        seg = 4
        n = max(10, int(r.width() / seg))
        p.setFont(QtGui.QFont("Sans Serif", 7))
        for ch in range(2):
            y = r.top() + ch * (bar_h + 2)
            p.setPen(QtGui.QColor("#9fb4c2"))
            p.drawText(QtCore.QRectF(2, y, 12, bar_h), QtCore.Qt.AlignCenter, "LR"[ch])
            lit = (self.levels[ch] - DB_MIN) / span
            for i in range(n):
                f0 = i / n
                db = DB_MIN + f0 * span
                on = f0 < lit
                base = QtGui.QColor("#3cdc5a") if db < YELLOW_DB else QtGui.QColor("#ffd21f") if db < RED_DB \
                    else QtGui.QColor("#ff3b3b")
                if not on:
                    base = base.darker(420)
                p.fillRect(QtCore.QRectF(r.left() + i * r.width() / n, y, r.width() / n - 1, bar_h), base)
            pk = self.peaks[ch][0]
            if pk > DB_MIN + 0.5:
                x = r.left() + (pk - DB_MIN) / span * r.width()
                p.fillRect(QtCore.QRectF(min(x, r.right() - 2), y, 2, bar_h), QtGui.QColor("#ffffff"))
        p.setPen(QtGui.QColor("#788c96"))
        for db in range(-60, 1, 10):
            x = r.left() + (db - DB_MIN) / span * r.width()
            p.drawText(QtCore.QRectF(x - 14, r.bottom() + 1, 28, 10), QtCore.Qt.AlignCenter, str(db))
        if self.message or self.key is None:
            p.setPen(QtGui.QColor("#ff9a1f" if self.message else "#788c96"))
            p.drawText(r, QtCore.Qt.AlignCenter, self.message or "—")
