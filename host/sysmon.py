"""CPU and GPU load in the header (no extra packages).

CPU: GetSystemTimes on Windows, /proc/stat on Linux. GPU (NVIDIA): nvidia-smi read by a thread every 2 s
(load, NVENC, NVDEC, temperature, memory); without nvidia-smi the GPU part shows "—".
"""
import os
import shutil
import subprocess
import threading
import time

from PyQt5 import QtCore, QtGui, QtWidgets as W


def _cpu_times():
    """(idle, total) since boot."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None

        def v(ft):
            return (ft.dwHighDateTime << 32) | ft.dwLowDateTime
        return v(idle), v(kernel) + v(user)             # kernel time includes idle time
    try:
        with open("/proc/stat") as f:
            vals = [int(x) for x in f.readline().split()[1:]]
        return vals[3] + (vals[4] if len(vals) > 4 else 0), sum(vals)
    except (OSError, ValueError):
        return None


class CpuMeter:
    def __init__(self):
        self.last = _cpu_times()

    def percent(self):
        now = _cpu_times()
        if now is None or self.last is None:
            return None
        di, dt = now[0] - self.last[0], now[1] - self.last[1]
        self.last = now
        return None if dt <= 0 else max(0.0, min(100.0, 100.0 * (1 - di / dt)))


def parse_nvidia(line):
    """'18, 0, 5, 28, 2851, 24564' -> dict (fields: gpu, enc, dec, temp, mem_used, mem_total)."""
    keys = ("gpu", "enc", "dec", "temp", "mem_used", "mem_total")
    out = {}
    for k, x in zip(keys, line.split(",")):
        try:
            out[k] = float(x)
        except ValueError:
            pass
    return out


class GpuReader(threading.Thread):
    QUERY = "utilization.gpu,utilization.encoder,utilization.decoder,temperature.gpu,memory.used,memory.total"

    def __init__(self, period=2.0):
        super().__init__(daemon=True)
        self.exe = shutil.which("nvidia-smi")
        self.period = period
        self.data, self.name = None, ""
        self._stop = threading.Event()

    def run(self):
        flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
        if self.exe:
            try:
                self.name = subprocess.run([self.exe, "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                                           text=True, timeout=5, **flags).stdout.strip().splitlines()[0]
            except (OSError, subprocess.SubprocessError, IndexError):
                pass
        while self.exe and not self._stop.is_set():
            try:
                r = subprocess.run([self.exe, f"--query-gpu={self.QUERY}", "--format=csv,noheader,nounits"],
                                   capture_output=True, text=True, timeout=5, **flags)
                lines = r.stdout.strip().splitlines()
                self.data = parse_nvidia(lines[0]) if lines else None
            except (OSError, subprocess.SubprocessError):
                self.data = None
            self._stop.wait(self.period)

    def stop(self):
        self._stop.set()


def level_color(p):
    return QtGui.QColor("#3cdc78" if p < 60 else "#ffd23c" if p < 85 else "#ff5a3c")


class SysMonitor(W.QWidget):
    """Two small bars: CPU and GPU (with NVENC / NVDEC load and temperature in the text and the tooltip)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cpu = CpuMeter()
        self.gpu = GpuReader()
        self.gpu.start()
        self.cpu_p, self.cpu_hist = None, []
        self.setMinimumSize(210, 44)
        self.setSizePolicy(W.QSizePolicy.Fixed, W.QSizePolicy.Fixed)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)

    def sizeHint(self):
        return QtCore.QSize(230, 46)

    def tick(self):
        p = self.cpu.percent()
        if p is not None:
            self.cpu_hist = (self.cpu_hist + [p])[-2:]     # 2 s average: steadier to read
            self.cpu_p = sum(self.cpu_hist) / len(self.cpu_hist)
        g = self.gpu.data
        tip = f"CPU {self.cpu_p:.0f} %" if self.cpu_p is not None else "CPU —"
        if g:
            tip += (f"\n{self.gpu.name}: GPU {g.get('gpu', 0):.0f} %, NVENC {g.get('enc', 0):.0f} %, "
                    f"NVDEC {g.get('dec', 0):.0f} %, {g.get('temp', 0):.0f} °C, "
                    f"VRAM {g.get('mem_used', 0) / 1024:.1f}/{g.get('mem_total', 0) / 1024:.1f} GB")
        else:
            tip += "\nGPU: nvidia-smi " + ("—" if self.gpu.exe else "not found")
        self.setToolTip(tip)
        self.update()

    def bar(self, p, y, label, value, extra):
        w = self.width()
        f = QtGui.QFont(self.font())
        f.setPixelSize(15)
        f.setBold(True)
        p.setFont(f)
        p.setPen(self.palette().color(QtGui.QPalette.Disabled, QtGui.QPalette.WindowText))
        p.drawText(QtCore.QRectF(0, y, 40, 18), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, label)
        bx, bw = 42, w - 42 - 118
        p.fillRect(QtCore.QRectF(bx, y + 4, bw, 10), QtGui.QColor("#1b2430"))
        if value is not None:
            p.fillRect(QtCore.QRectF(bx, y + 4, bw * value / 100, 10), level_color(value))
        p.setPen(self.palette().color(QtGui.QPalette.WindowText))
        p.drawText(QtCore.QRectF(bx + bw + 6, y, 120, 18), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                   (f"{value:3.0f} %" if value is not None else "—") + extra)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        self.bar(p, 2, "CPU", self.cpu_p, "")
        g = self.gpu.data
        extra = f"  {g.get('temp', 0):.0f}°C" if g else ""
        if g and (g.get("enc", 0) or g.get("dec", 0)):
            extra = f"  E{g.get('enc', 0):.0f} D{g.get('dec', 0):.0f}"
        self.bar(p, 24, "GPU", g.get("gpu") if g else None, extra)

    def closeEvent(self, event):
        self.gpu.stop()
        super().closeEvent(event)
