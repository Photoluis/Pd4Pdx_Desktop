"""Callsign and PC data for the author (v0.67.0), only with the consent of the user.

Asked at the first start (box not ticked) and once to the stations registered before; changed in Settings > Station.
Sent: callsign, version, system, CPU, GPU, RAM and the measured speed: exactly what payload() returns, shown to the user.
Never: name, e-mail, locator, IP written in the sheet, files, settings. One row per PC in the private sheet of the
author (tools/feedback/Code.gs); consent removed = the row is deleted from the server."""
import json
import os
import platform
import threading
import time
import uuid

KEY = "station_share"                      # "yes" / "no" / not there = never asked
ID_KEY, LAST_KEY = "station_id", "station_sent"
EVERY_S = 7 * 86400


def cpu_name():
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return " ".join(winreg.QueryValueEx(k, "ProcessorNameString")[0].split())
        except OSError:
            pass
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.lower().startswith(("model name", "model\t")):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def ram_gb():
    if os.name == "nt":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + \
                       [(k, ctypes.c_ulonglong) for k in ("total", "avail", "pt", "pa", "vt", "va", "ve")]
        s = Status(size=ctypes.sizeof(Status))
        return round(s.total / 2 ** 30, 1) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else 0
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30, 1)
    except (ValueError, OSError, AttributeError):
        return 0


def benchmark(seconds=.25):
    """Spectra (8192 points, as the SDR ones) per millisecond on one core: the work of the receiver."""
    import numpy as np
    x = (np.random.default_rng(1).standard_normal((8, 8192, 2)).astype(np.float32) @ np.array([1, 1j])).astype(np.complex64)
    n, t0 = 0, time.perf_counter()
    while time.perf_counter() - t0 < seconds:
        np.log10((np.abs(np.fft.fft(x, axis=1)) ** 2).mean(axis=0) + 1e-9)
        n += 8
    return round(n / (time.perf_counter() - t0) / 1000, 2)


def pc_class(score, cores, ram):
    """LOW / MEDIUM / HIGH: what to expect from the program on this PC."""
    if score < 2 or cores < 4 or ram and ram < 6:
        return "LOW"
    return "HIGH" if score >= 5 and cores >= 8 and (not ram or ram >= 14) else "MEDIUM"


def station_id(store):
    s = str(store.value(ID_KEY, "") or "")
    if len(s) != 32:
        s = uuid.uuid4().hex
        store.setValue(ID_KEY, s)
    return s


def collect(call, version, gpus=(), speed=None):
    """What describes the station and the PC. speed = {"rate", "pct", "cpu"} measured by the main window."""
    score, cores, ram = benchmark(), os.cpu_count() or 1, ram_gb()
    speed = speed or {}
    return {"call": str(call).strip().upper(), "version": version,
            "os": f"{platform.system()} {platform.release()} {platform.version()}"[:60], "cpu": cpu_name()[:80],
            "threads": cores, "ram_gb": ram, "gpu": " + ".join(g for g in gpus if g)[:120], "score": score,
            "class": pc_class(score, cores, ram), "rate": speed.get("rate"), "rate_pct": speed.get("pct"),
            "cpu_load": speed.get("cpu")}


def same_station(data):
    """The part that, when changed, is worth a new message."""
    return json.dumps([data.get(k) for k in ("call", "version", "os", "cpu", "threads", "ram_gb", "gpu")])


def due(store, data, now=None):
    now = time.time() if now is None else now
    try:
        last = json.loads(str(store.value(LAST_KEY, "") or "{}"))
    except ValueError:
        last = {}
    return last.get("what") != same_station(data) or not 0 <= now - last.get("t", 0) < EVERY_S


def allowed(store):
    return bool(store) and str(store.value(KEY, "")) == "yes"


def send(store, data, url, post=None, now=None):
    """True = the server has it. Without the consent nothing is sent, whoever calls."""
    import callsign
    if not allowed(store) or not url or not callsign.valid(data.get("call", "")) or not due(store, data, now):
        return False
    if post is None:
        from feedback import http_post as post
    try:
        if not post(url, {"action": "station", "token": station_id(store), **data}, 15).get("ok"):
            return False                                  # server not updated yet: tried again at the next start
    except Exception:                                     # no internet
        return False
    store.setValue(LAST_KEY, json.dumps({"t": time.time() if now is None else now, "what": same_station(data)}))
    return True


def forget(store, url, post=None):
    """Consent removed: the row of this PC is deleted from the server. True = done (or never sent)."""
    if not str(store.value(LAST_KEY, "") or ""):
        return True
    if post is None:
        from feedback import http_post as post
    try:
        if not post(url, {"action": "station_forget", "token": station_id(store)}, 15).get("ok"):
            return False
    except Exception:
        return False
    store.setValue(LAST_KEY, "")
    return True


def in_background(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True, name="station-report").start()
