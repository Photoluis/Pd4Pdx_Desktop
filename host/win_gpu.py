"""Load and temperature of every GPU on Windows, whatever the maker (v0.67.0): the same sources of Task Manager.

Load: performance counters "GPU Engine" (pdh.dll), the busiest engine of each adapter. Name, memory and temperature:
D3DKMT calls of gdi32.dll (temperature: WDDM 2.4 drivers, Windows 10 1803 and later; many integrated GPUs give none).
No extra packages, no administrator rights."""
import ctypes
import re
from ctypes import wintypes as wt

_INST = re.compile(r"luid_0x([0-9a-f]+)_0x([0-9a-f]+)_phys_(\d+)_eng_(\d+)", re.I)


class _Luid(ctypes.Structure):
    _fields_ = [("lo", wt.DWORD), ("hi", wt.LONG)]


class _Adapter(ctypes.Structure):
    _fields_ = [("handle", wt.UINT), ("luid", _Luid), ("sources", wt.ULONG), ("precise", wt.BOOL)]


class _Enum(ctypes.Structure):
    _fields_ = [("n", wt.ULONG), ("adapters", ctypes.POINTER(_Adapter))]


class _Query(ctypes.Structure):
    _fields_ = [("handle", wt.UINT), ("type", wt.UINT), ("data", ctypes.c_void_p), ("size", wt.UINT)]


class _Registry(ctypes.Structure):
    _fields_ = [(k, ctypes.c_wchar * 260) for k in ("adapter", "bios", "dac", "chip")]


class _Segments(ctypes.Structure):
    _fields_ = [(k, ctypes.c_ulonglong) for k in ("video", "system", "shared")]


class _Perf(ctypes.Structure):
    _fields_ = [("phys", wt.ULONG)] + [(k, ctypes.c_ulonglong) for k in ("mclk", "mmax", "moc", "mbw", "pcie")] + \
               [("fan", wt.ULONG), ("power", wt.ULONG), ("temp", wt.ULONG), ("state", ctypes.c_ubyte)]


class _Value(ctypes.Structure):
    _fields_ = [("status", wt.DWORD), ("value", ctypes.c_double)]


class _Item(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("v", _Value)]


Q_SEGMENTS, Q_REGISTRY, Q_TYPE, Q_PERF = 3, 8, 15, 62


def by_adapter(items):
    """[(counter instance, %)] of all the processes -> {(luid high, luid low): % of the busiest engine}."""
    eng = {}
    for name, v in items:
        m = _INST.search(name or "")
        if m:
            k = (int(m[1], 16), int(m[2], 16), m[3], m[4])
            eng[k] = eng.get(k, 0.0) + v
    out = {}
    for (hi, lo, _p, _e), v in eng.items():
        out[(hi, lo)] = max(out.get((hi, lo), 0.0), min(100.0, v))
    return out


class WinGpus:
    """read() -> [{name, gpu (% or None), temp (°C or None), mem_total (MB)}], the biggest memory first."""

    def __init__(self):
        self.gdi, self.pdh = ctypes.windll.gdi32, ctypes.windll.pdh
        self.adapters = self._adapters()
        self.query, self.counter = ctypes.c_void_p(), ctypes.c_void_p()
        self.ok = self.pdh.PdhOpenQueryW(None, ctypes.c_size_t(0), ctypes.byref(self.query)) == 0 and \
            self.pdh.PdhAddEnglishCounterW(self.query, "\\GPU Engine(*)\\Utilization Percentage", ctypes.c_size_t(0),
                                           ctypes.byref(self.counter)) == 0
        if self.ok:
            self.pdh.PdhCollectQueryData(self.query)      # a rate counter needs two samples

    def _ask(self, handle, kind, data):
        q = _Query(handle, kind, ctypes.cast(ctypes.byref(data), ctypes.c_void_p), ctypes.sizeof(data))
        return self.gdi.D3DKMTQueryAdapterInfo(ctypes.byref(q)) == 0

    def _adapters(self):
        e = _Enum(0, None)
        if self.gdi.D3DKMTEnumAdapters2(ctypes.byref(e)) != 0 or not e.n:
            return []
        arr = (_Adapter * e.n)()
        e.adapters = arr
        if self.gdi.D3DKMTEnumAdapters2(ctypes.byref(e)) != 0:
            return []
        out = []
        for a in arr[:e.n]:
            kind, reg, seg = wt.UINT(0), _Registry(), _Segments()
            self._ask(a.handle, Q_TYPE, kind)
            if not kind.value & 1 or kind.value & 4:       # no 3D, or a software adapter (Basic Render Driver)
                continue
            self._ask(a.handle, Q_REGISTRY, reg)
            self._ask(a.handle, Q_SEGMENTS, seg)
            out.append({"handle": a.handle, "luid": (a.luid.hi & 0xFFFFFFFF, a.luid.lo),
                        "name": reg.adapter.strip() or "GPU", "mem_total": seg.video / 2 ** 20})
        out.sort(key=lambda g: -g["mem_total"])
        return out

    def _load(self):
        if not self.ok or self.pdh.PdhCollectQueryData(self.query) != 0:
            return None
        size, n = wt.DWORD(0), wt.DWORD(0)
        fmt = 0x200                                        # PDH_FMT_DOUBLE
        self.pdh.PdhGetFormattedCounterArrayW(self.counter, fmt, ctypes.byref(size), ctypes.byref(n), None)
        if not size.value:
            return None
        buf = ctypes.create_string_buffer(size.value + 4096)
        size = wt.DWORD(len(buf))
        if self.pdh.PdhGetFormattedCounterArrayW(self.counter, fmt, ctypes.byref(size), ctypes.byref(n), buf) != 0:
            return None
        items = ctypes.cast(buf, ctypes.POINTER(_Item))
        return by_adapter([(items[i].name, items[i].v.value) for i in range(n.value) if items[i].v.status in (0, 1)])

    def read(self):
        load = self._load()
        out = []
        for a in self.adapters:
            perf = _Perf()
            t = perf.temp / 10 if self._ask(a["handle"], Q_PERF, perf) else 0
            out.append({"name": a["name"], "gpu": None if load is None else load.get(a["luid"], 0.0),
                        "temp": t if 1 < t < 150 else None, "mem_total": a["mem_total"]})
        return out

    def close(self):
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
        for a in self.adapters:
            self.gdi.D3DKMTCloseAdapter(ctypes.byref(wt.UINT(a["handle"])))
        self.adapters = []
