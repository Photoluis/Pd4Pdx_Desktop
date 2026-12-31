"""CPU and GPU load in the header (no extra packages).

CPU: GetSystemTimes on Windows, /proc/stat on Linux; temperature: cpu_temp.py. GPU, read by a thread every 2 s:
nvidia-smi (load, NVENC, NVDEC, temperature, memory), else on any maker the Windows counters of the Task Manager
(win_gpu.py, v0.67.0) or /sys on Linux (AMD). What is not given by the PC shows "—" and the tooltip says why.
"""
import glob
import os
import shutil
import subprocess
import threading
import time

from i18n import T
from qt import QtCore, QtGui, QtWidgets as W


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


def find_nvidia_smi():
    """Not always in the PATH (old drivers)."""
    exe = shutil.which("nvidia-smi")
    if exe or os.name != "nt":
        return exe
    for base, tail in (("SystemRoot", r"System32\nvidia-smi.exe"), ("ProgramFiles", r"NVIDIA Corporation\NVSMI\nvidia-smi.exe")):
        p = os.path.join(os.environ.get(base, ""), tail)
        if os.path.isfile(p):
            return p
    return None


def linux_gpus(root="/sys/class/drm"):
    """AMD (amdgpu) load, and the temperature of any GPU with a hwmon sensor."""
    out = []
    for dev in sorted(glob.glob(os.path.join(root, "card[0-9]", "device"))):
        def num(path):
            try:
                with open(path) as f:
                    return float(f.read())
            except (OSError, ValueError):
                return None
        load = num(os.path.join(dev, "gpu_busy_percent"))
        temps = [num(p) for p in glob.glob(os.path.join(dev, "hwmon", "hwmon*", "temp1_input"))]
        mem = num(os.path.join(dev, "mem_info_vram_total"))
        temp = next((t / 1000 for t in temps if t), None)
        if load is not None or temp is not None:
            out.append({"name": "GPU " + os.path.basename(os.path.dirname(dev)), "gpu": load, "temp": temp,
                        "mem_total": (mem or 0) / 2 ** 20})
    return sorted(out, key=lambda g: -g["mem_total"])


class GpuReader(threading.Thread):
    QUERY = "utilization.gpu,utilization.encoder,utilization.decoder,temperature.gpu,memory.used,memory.total"

    def __init__(self, period=2.0):
        super().__init__(daemon=True)
        self.exe = find_nvidia_smi()
        self.period = period
        self.data, self.name = None, ""
        self.all, self.error = [], ""                     # v0.67.0: every GPU of the PC
        self.cpu_temp, self.cpu_source = None, ""
        self._stop = threading.Event()

    def run(self):
        flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
        if self.exe:
            try:
                self.name = subprocess.run([self.exe, "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                                           text=True, timeout=5, **flags).stdout.strip().splitlines()[0]
            except (OSError, subprocess.SubprocessError, IndexError):
                pass
        win = None
        if os.name == "nt":
            try:
                import win_gpu
                win = win_gpu.WinGpus()
            except Exception as e:                        # very old Windows
                self.error = f"{type(e).__name__}: {e}"
        import cpu_temp
        cpu = cpu_temp.CpuTemp()
        while not self._stop.is_set():
            try:
                self.cpu_temp, self.cpu_source = cpu.read()
            except Exception:
                self.cpu_temp = None
            try:
                self.all = win.read() if win is not None else linux_gpus() if os.name != "nt" else []
            except Exception as e:
                self.all, self.error = [], f"{type(e).__name__}: {e}"
            d = self.nvidia(flags) if self.exe else None
            if d is None and self.all:                    # no NVIDIA: the GPU with the most memory
                g = self.all[0]
                self.name = g["name"]
                d = {k: g[k] for k in ("gpu", "temp") if g.get(k) is not None}
            self.data = d
            self._stop.wait(self.period)
        if win is not None:
            win.close()

    def nvidia(self, flags):
        try:
            r = subprocess.run([self.exe, f"--query-gpu={self.QUERY}", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=5, **flags)
            lines = r.stdout.strip().splitlines()
            d = parse_nvidia(lines[0]) if lines else {}
            return d if "gpu" in d else None
        except (OSError, subprocess.SubprocessError):
            return None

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
        self.setMinimumSize(224, 44)
        self.setSizePolicy(W.QSizePolicy.Fixed, W.QSizePolicy.Fixed)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)

    def sizeHint(self):
        return QtCore.QSize(244, 46)

    def tick(self):
        p = self.cpu.percent()
        if p is not None:
            self.cpu_hist = (self.cpu_hist + [p])[-2:]     # 2 s average: steadier to read
            self.cpu_p = sum(self.cpu_hist) / len(self.cpu_hist)
        g = self.gpu.data
        tip = f"CPU {self.cpu_p:.0f} %" if self.cpu_p is not None else "CPU —"
        if self.gpu.cpu_temp is not None:
            tip += f", {self.gpu.cpu_temp:.0f} °C ({self.gpu.cpu_source})"
        elif os.name == "nt":
            tip += "\n" + T("CPU temperature: Windows does not give it. Keep Core Temp or LibreHardwareMonitor (with "
                            "Options > Remote Web Server on) open and it appears here")
        if g and "mem_used" in g:
            tip += (f"\n{self.gpu.name}: GPU {g.get('gpu', 0):.0f} %, NVENC {g.get('enc', 0):.0f} %, "
                    f"NVDEC {g.get('dec', 0):.0f} %, {g.get('temp', 0):.0f} °C, "
                    f"VRAM {g.get('mem_used', 0) / 1024:.1f}/{g.get('mem_total', 0) / 1024:.1f} GB")
        else:
            for a in self.gpu.all:
                tip += f"\n{a['name']}: GPU " + (f"{a['gpu']:.0f} %" if a["gpu"] is not None else "—") + \
                    (f", {a['temp']:.0f} °C" if a["temp"] is not None else ", " + T("temperature not given by its driver"))
            if not self.gpu.all:
                tip += "\nGPU: " + (self.gpu.error or T("no GPU with its own driver found"))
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
        bx, bw = 42, w - 42 - 122
        p.fillRect(QtCore.QRectF(bx, y + 4, bw, 10), QtGui.QColor("#1b2430"))
        if value is not None:
            p.fillRect(QtCore.QRectF(bx, y + 4, bw * value / 100, 10), level_color(value))
        p.setPen(self.palette().color(QtGui.QPalette.WindowText))
        p.drawText(QtCore.QRectF(bx + bw + 6, y, 120, 18), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                   (f"{value:3.0f} %" if value is not None else "—") + extra)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        t = self.gpu.cpu_temp
        self.bar(p, 2, "CPU", self.cpu_p, f"  {t:.0f}°C" if t is not None else "  —°C")
        g = self.gpu.data
        extra = f"  {g['temp']:.0f}°C" if g and "temp" in g else "  —°C"
        if g and g.get("enc", 0):
            extra += f" E{g.get('enc', 0):.0f}"         # (NVDEC and memory in the tooltip)
        self.bar(p, 24, "GPU", g.get("gpu") if g else None, extra)

    def closeEvent(self, event):
        self.gpu.stop()
        super().closeEvent(event)
