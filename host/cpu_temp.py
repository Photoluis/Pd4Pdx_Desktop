"""Temperature of the CPU (v0.67.0).

Linux: hwmon (coretemp, k10temp, zenpower, cpu_thermal). Windows gives no CPU temperature to a normal program (it needs a
kernel driver): it is read from a monitor program that has one, if it is running: Core Temp (shared memory) or
LibreHardwareMonitor with its web server on (Options > Remote Web Server, port 8085, this PC only). The ACPI thermal
zone of Windows is not used: on most PCs it is a fixed number, not the CPU."""
import ctypes
import glob
import json
import os
import struct
import time
import urllib.request

LHM_URL = "http://127.0.0.1:8085/data.json"
HWMON = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "soc_thermal")
CORETEMP_SIZE = 2692                      # CORE_TEMP_SHARED_DATA


def parse_coretemp(raw):
    """Hottest core in °C from the shared memory of Core Temp, or None."""
    if len(raw) < CORETEMP_SIZE - 6:
        return None
    ncore, ncpu = struct.unpack_from("<2I", raw, 1536)
    n = ncore * max(1, ncpu)
    if not 0 < n <= 256:
        return None
    temps = list(struct.unpack_from(f"<{n}f", raw, 1544))
    fahrenheit, delta = raw[2684], raw[2685]
    if delta:                             # distance from the maximum of each CPU
        tj = struct.unpack_from("<128I", raw, 1024)
        temps = [tj[min(i // ncore, 127)] - t for i, t in enumerate(temps)]
    if fahrenheit:
        temps = [(t - 32) / 1.8 for t in temps]
    t = max(temps)
    return t if 1 < t < 130 else None


def parse_lhm(tree):
    """CPU package (or hottest core) in °C from data.json of LibreHardwareMonitor, or None."""
    found = []

    def walk(node, cpu):
        ident = str(node.get("SensorId") or "")
        cpu = cpu or "cpu" in str(node.get("ImageURL") or "").lower() or "cpu/" in ident
        text = str(node.get("Text") or "")
        if cpu and "/temperature/" in ident and "distance" not in text.lower():
            try:
                found.append((text, float(str(node.get("Value")).split()[0].replace(",", "."))))
            except (ValueError, IndexError):
                pass
        for c in node.get("Children") or ():
            walk(c, cpu)
    walk(tree, False)
    good = [(n, v) for n, v in found if 1 < v < 130]
    for want in ("package", "tctl", "tdie"):
        for n, v in good:
            if want in n.lower():
                return v
    return max((v for _n, v in good), default=None)


def read_hwmon(root="/sys/class/hwmon"):
    best = None
    for d in glob.glob(os.path.join(root, "hwmon*")):
        try:
            with open(os.path.join(d, "name")) as f:
                if f.read().strip() not in HWMON:
                    continue
        except OSError:
            continue
        for p in glob.glob(os.path.join(d, "temp*_input")):
            try:
                with open(p) as f:
                    t = int(f.read()) / 1000
            except (OSError, ValueError):
                continue
            if 1 < t < 130:
                best = t if best is None else max(best, t)
    return best


def _coretemp():
    k = ctypes.windll.kernel32
    k.OpenFileMappingW.restype = k.MapViewOfFile.restype = ctypes.c_void_p
    k.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_size_t]
    k.UnmapViewOfFile.argtypes = k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.OpenFileMappingW(4, False, "CoreTempMappingObjectEx") or k.OpenFileMappingW(4, False, "CoreTempMappingObject")
    if not h:
        return None
    try:
        p = k.MapViewOfFile(h, 4, 0, 0, 0)
        if not p:
            return None
        try:
            return parse_coretemp(ctypes.string_at(p, CORETEMP_SIZE - 4))
        finally:
            k.UnmapViewOfFile(p)
    finally:
        k.CloseHandle(h)


class CpuTemp:
    """read() -> (°C or None, source). Called by the thread of the system meter."""

    def __init__(self):
        self.next_lhm = 0.0

    def read(self):
        if os.name != "nt":
            return read_hwmon(), "hwmon"
        t = _coretemp()
        if t is not None:
            return t, "Core Temp"
        now = time.monotonic()
        if now >= self.next_lhm:
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(LHM_URL, timeout=.5) as r:
                    t = parse_lhm(json.loads(r.read(4_000_000).decode("utf-8", "replace")))
                if t is not None:
                    return t, "LibreHardwareMonitor"
            except (OSError, ValueError, AttributeError):
                pass
            self.next_lhm = now + 30                      # not running: asked again later
        return None, ""
