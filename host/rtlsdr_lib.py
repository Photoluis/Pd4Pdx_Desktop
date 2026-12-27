# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 IZ7PDX
"""v0.46.0: own ctypes binding to librtlsdr (osmocom rtl-sdr, GPL-2.0-or-later), used ONLY by the helper program
rtl_pipe.py. Both files are a separate program under GPL-2.0-or-later: Pd4Pdx Desktop (PolyForm Noncommercial) never
loads librtlsdr in its own process, it talks to rtl_pipe.py through a pipe (raw I/Q on stdout, status on stderr).

The library is looked for in: PD4PDX_RTLSDR_DLL, sdr/rtlsdr of the program, the pyrtlsdrlib package (Windows DLL),
then the system (librtlsdr.so on Linux)."""
import ctypes
import ctypes.util
import glob
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_lib = None


def candidates():
    env = os.environ.get("PD4PDX_RTLSDR_DLL")
    if env:
        yield env
    root = os.path.dirname(HERE)
    for pat in ("sdr/rtlsdr/*rtlsdr*.dll", "sdr/rtlsdr/*rtlsdr*.so*"):
        yield from sorted(glob.glob(os.path.join(root, pat)))
    for p in sys.path:
        d = os.path.join(p, "pyrtlsdrlib", "lib")
        if os.path.isdir(d):
            yield from sorted(glob.glob(os.path.join(d, "*w64*.dll" if sys.maxsize > 2 ** 32 else "*w32*.dll")))
            yield from sorted(glob.glob(os.path.join(d, "*.so*")))
    name = ctypes.util.find_library("rtlsdr")
    if name:
        yield name
    yield "librtlsdr.so.0"


def lib():
    global _lib
    if _lib is not None:
        return _lib
    errors = []
    for path in candidates():
        try:
            L = ctypes.CDLL(path)
            break
        except OSError as e:
            errors.append(f"{path}: {e}")
    else:
        raise OSError("librtlsdr not found (" + "; ".join(errors[-3:]) + ")")
    P, I, U = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32
    sig = {
        "rtlsdr_get_device_count": (U, []),
        "rtlsdr_open": (I, [ctypes.POINTER(P), U]),
        "rtlsdr_close": (I, [P]),
        "rtlsdr_set_sample_rate": (I, [P, U]),
        "rtlsdr_get_sample_rate": (U, [P]),
        "rtlsdr_set_center_freq": (I, [P, U]),
        "rtlsdr_get_center_freq": (U, [P]),
        "rtlsdr_set_freq_correction": (I, [P, I]),
        "rtlsdr_set_tuner_gain_mode": (I, [P, I]),
        "rtlsdr_get_tuner_gains": (I, [P, ctypes.POINTER(I)]),
        "rtlsdr_set_tuner_gain": (I, [P, I]),
        "rtlsdr_get_tuner_gain": (I, [P]),
        "rtlsdr_reset_buffer": (I, [P]),
        "rtlsdr_read_sync": (I, [P, P, I, ctypes.POINTER(I)]),
        "rtlsdr_cancel_async": (I, [P]),
    }
    for name, (res, args) in sig.items():
        f = getattr(L, name)
        f.restype, f.argtypes = res, args
    L.CB = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint32, ctypes.c_void_p)
    L.rtlsdr_read_async.restype = I
    L.rtlsdr_read_async.argtypes = [P, L.CB, P, U, U]
    _lib = L
    return L


class Rtl:
    """One RTL-SDR dongle: rate, frequency, gain ('auto' or dB = nearest tuner gain), ppm, synchronous and
    asynchronous reading."""

    def __init__(self, index=0, wait_s=3.0):
        L = self.L = lib()
        if L.rtlsdr_get_device_count() < 1:
            raise IOError("No RTL-SDR found on USB")
        self.dev = ctypes.c_void_p()
        end = time.time() + wait_s
        while True:
            r = L.rtlsdr_open(ctypes.byref(self.dev), index)
            if r == 0:
                break
            if time.time() >= end:                  # Windows / WinUSB: the previous handle may still be closing
                raise IOError(f"RTL busy: another program is using it, or it was not released yet (open {r})")
            time.sleep(0.25)

    def set_rate(self, hz):
        if self.L.rtlsdr_set_sample_rate(self.dev, int(hz)) != 0:
            raise IOError(f"RTL: sample rate {hz:.0f} not accepted")
        return self.L.rtlsdr_get_sample_rate(self.dev)

    def set_freq(self, hz):
        if self.L.rtlsdr_set_center_freq(self.dev, int(round(hz))) != 0:
            raise IOError(f"RTL: frequency {hz / 1e6:.4f} MHz not accepted")

    def set_ppm(self, ppm):
        if int(ppm):
            self.L.rtlsdr_set_freq_correction(self.dev, int(ppm))

    def gains(self):
        n = self.L.rtlsdr_get_tuner_gains(self.dev, None)
        buf = (ctypes.c_int * max(1, n))()
        n = self.L.rtlsdr_get_tuner_gains(self.dev, buf)
        return [buf[i] / 10 for i in range(max(0, n))]

    def set_gain(self, gain):
        """'auto' = AGC of the tuner; a number = the nearest gain of the tuner (dB). Returns what was set."""
        if gain in (None, "auto"):
            self.L.rtlsdr_set_tuner_gain_mode(self.dev, 0)
            return "auto"
        self.L.rtlsdr_set_tuner_gain_mode(self.dev, 1)
        g = self.gains()
        val = min(g, key=lambda x: abs(x - float(gain))) if g else float(gain)
        self.L.rtlsdr_set_tuner_gain(self.dev, int(round(val * 10)))
        return val

    def reset(self):
        self.L.rtlsdr_reset_buffer(self.dev)

    def read(self, n):
        """Synchronous read of n bytes (n a multiple of 512)."""
        n = (int(n) + 511) // 512 * 512
        buf = ctypes.create_string_buffer(n)
        got = ctypes.c_int(0)
        r = self.L.rtlsdr_read_sync(self.dev, buf, n, ctypes.byref(got))
        if r != 0:
            raise IOError(f"RTL read error ({r})")
        return buf.raw[:got.value]

    def read_async(self, callback, buffers=16, size=262144):
        """Blocks until cancel(); callback(pointer, length) from the USB thread."""
        self.cb = self.L.CB(lambda b, n, _c: callback(b, n))      # kept alive while librtlsdr calls it
        return self.L.rtlsdr_read_async(self.dev, self.cb, None, buffers, size)

    def cancel(self):
        self.L.rtlsdr_cancel_async(self.dev)

    def close(self):
        if self.dev:
            self.L.rtlsdr_close(self.dev)
            self.dev = ctypes.c_void_p()
