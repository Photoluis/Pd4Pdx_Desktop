"""Online map tiles for the maps of the program (v0.48.0): Esri World Imagery and friends, the same sources used by
Leaflet / Folium, drawn natively with Qt (no browser).

- Tiles are downloaded in two background threads, kept in memory (LRU) and on disk for 30 days
  (%LOCALAPPDATA%\\Pd4Pdx_Desktop\\tiles, PD4PDX_TILE_DIR for the tests).
- Only the tile coordinates (z/x/y) go to the server, with a generic User-Agent: nothing about the station.
- Without internet the caller keeps its built-in offline map; a failed tile is retried after 60 s.
- PD4PDX_NO_MAP_TILES=1 (or PD4PDX_NO_BATC=1, set by the tests) = no network at all.
"""
import math
import os
import queue
import threading
import time
import urllib.request
from collections import OrderedDict

from qt import QtCore, QtGui

ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/"
ESRI_CREDIT = "Tiles © Esri — Esri, Maxar, Earthstar Geographics, and the GIS User Community"
STREET_CREDIT = "Tiles © Esri — Esri, HERE, Garmin, USGS, NGA, OpenStreetMap contributors"
# key: (label, base layer url, overlay url or None, max zoom, credit)
PROVIDERS = {
    "offline": ("Offline map (built-in)", None, None, 0, ""),
    "sat": ("Satellite (Esri World Imagery)", ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}", None, 18, ESRI_CREDIT),
    "sat_names": ("Satellite + names (Esri)", ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}",
                  ESRI + "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", 18, ESRI_CREDIT),
    "street": ("Streets (Esri World Street Map)", ESRI + "World_Street_Map/MapServer/tile/{z}/{y}/{x}", None, 18,
               STREET_CREDIT),
}
DEFAULT = "sat_names"
USER_AGENT = "Pd4Pdx-Desktop (amateur radio map)"
MAX_AGE_S = 30 * 86400
RETRY_S = 60.0
MAX_TILES = 160                       # per drawing: lower zoom if more would be needed


def network_allowed():
    return not (os.environ.get("PD4PDX_NO_MAP_TILES") or os.environ.get("PD4PDX_NO_BATC"))


def cache_dir():
    d = os.environ.get("PD4PDX_TILE_DIR")
    if d:
        return d
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "Pd4Pdx_Desktop", "tiles")


# --- Web Mercator ---------------------------------------------------------------------------------------------
def lon_to_x(lon, z):
    return (lon + 180.0) / 360.0 * (1 << z)


def lat_to_y(lat, z):
    lat = max(-85.0511, min(85.0511, lat))
    s = math.sin(math.radians(lat))
    return (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * (1 << z)


def x_to_lon(x, z):
    return x / (1 << z) * 360.0 - 180.0


def y_to_lat(y, z):
    n = math.pi - 2 * math.pi * y / (1 << z)
    return math.degrees(math.atan(math.sinh(n)))


def zoom_for(px_per_deg_lon, max_zoom):
    """Smallest zoom whose tiles are at least as sharp as the screen."""
    if px_per_deg_lon <= 0:
        return 0
    z = math.ceil(math.log2(max(1e-9, px_per_deg_lon * 360.0 / 256.0)))
    return max(1, min(max_zoom, z))


def tiles_for(bounds, z):
    """(x, y) of the tiles that cover bounds = (lat0, lat1, lon0, lon1)."""
    la0, la1, lo0, lo1 = bounds
    n = 1 << z
    x0, x1 = int(math.floor(lon_to_x(lo0, z))), int(math.floor(lon_to_x(lo1, z)))
    y0, y1 = int(math.floor(lat_to_y(la1, z))), int(math.floor(lat_to_y(la0, z)))
    return [(x, y) for y in range(max(0, y0), min(n - 1, y1) + 1) for x in range(max(0, x0), min(n - 1, x1) + 1)]


def tile_bounds(x, y, z):
    """(lat_top, lat_bottom, lon_left, lon_right) of a tile."""
    return y_to_lat(y, z), y_to_lat(y + 1, z), x_to_lon(x, z), x_to_lon(x + 1, z)


class _Signal(QtCore.QObject):
    ready = QtCore.pyqtSignal()


class TileStore:
    """One per process (`TileStore.get()`): asynchronous tile images by (url template, z, x, y)."""
    _one = None

    @classmethod
    def get(cls):
        if cls._one is None:
            cls._one = cls()
        return cls._one

    def __init__(self, fetch=None, workers=2, mem=400):
        self.sig = _Signal()
        self.ready = self.sig.ready
        self.mem = OrderedDict()
        self.mem_max = mem
        self.failed = {}
        self.pending = set()
        self.lock = threading.Lock()
        self.q = queue.LifoQueue()                       # newest requests first: the view the user is looking at
        self.fetch = fetch or self.http
        self.errors = 0
        self.downloads = 0
        for _ in range(workers):
            threading.Thread(target=self.worker, daemon=True, name="map-tiles").start()

    @staticmethod
    def http(url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.read()

    @staticmethod
    def path(tpl, z, x, y):
        layer = "".join(c if c.isalnum() else "_" for c in tpl.split("/services/")[-1].split("/tile/")[0])
        return os.path.join(cache_dir(), layer, str(z), str(x), f"{y}.img")

    def image(self, tpl, z, x, y):
        """QImage if ready (memory or disk), else None and the tile is requested."""
        key = (tpl, z, x, y)
        with self.lock:
            img = self.mem.get(key)
            if img is not None:
                self.mem.move_to_end(key)
                return img
        p = self.path(tpl, z, x, y)
        try:
            fresh = os.path.getmtime(p) > time.time() - MAX_AGE_S
        except OSError:
            fresh = False
        if fresh:
            img = QtGui.QImage(p)
            if not img.isNull():
                self.remember(key, img)
                return img
        if not network_allowed():
            return None
        with self.lock:
            if key in self.pending or self.failed.get(key, 0) > time.time():
                return None
            self.pending.add(key)
        self.q.put(key)
        return None

    def remember(self, key, img):
        with self.lock:
            self.mem[key] = img
            self.mem.move_to_end(key)
            while len(self.mem) > self.mem_max:
                self.mem.popitem(last=False)

    def worker(self):
        while True:
            key = self.q.get()
            tpl, z, x, y = key
            ok = False
            try:
                data = self.fetch(tpl.format(z=z, x=x, y=y))
                img = QtGui.QImage.fromData(data)
                if not img.isNull():
                    p = self.path(tpl, z, x, y)
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p, "wb") as fh:
                        fh.write(data)
                    self.remember(key, img)
                    self.downloads += 1
                    ok = True
            except Exception:                            # noqa: BLE001 - no internet, 404, timeout: retry later
                pass
            with self.lock:
                self.pending.discard(key)
                if not ok:
                    self.failed[key] = time.time() + RETRY_S
                    self.errors += 1
            if ok:
                self.sig.ready.emit()


def draw_tiles(p, r, bounds, xy, provider, store=None):
    """Draws the tiles of `provider` over r (bounds = lat0, lat1, lon0, lon1; xy(lat, lon) -> QPointF).
    Returns (tiles drawn, tiles wanted, credit text)."""
    label, base, over, max_zoom, credit = PROVIDERS.get(provider, PROVIDERS["offline"])
    if not base:
        return 0, 0, ""
    store = store or TileStore.get()
    la0, la1, lo0, lo1 = bounds
    z = zoom_for(r.width() / max(1e-9, lo1 - lo0), max_zoom)
    tiles = tiles_for(bounds, z)
    while len(tiles) > MAX_TILES and z > 1:
        z -= 1
        tiles = tiles_for(bounds, z)
    drawn = 0
    p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
    for tpl in (base, over) if over else (base,):
        for x, y in tiles:
            img = store.image(tpl, z, x, y)
            if img is None and tpl == base:              # a coarser tile already in memory, until the sharp one
                img, src = _parent(store, tpl, z, x, y)
            else:
                src = None
            if img is None:
                continue
            t0, t1, l0, l1 = tile_bounds(x, y, z)
            a, b = xy(t0, l0), xy(t1, l1)
            dst = QtCore.QRectF(a, b).normalized()
            if src is None:
                p.drawImage(dst, img)
            else:
                p.drawImage(dst, img, src)
            if tpl == base:
                drawn += 1
    return drawn, len(tiles), credit


def _parent(store, tpl, z, x, y):
    """Part of a lower-zoom tile already in memory (never a download)."""
    for up in range(1, 7):
        if z - up < 0:
            break
        key = (tpl, z - up, x >> up, y >> up)
        with store.lock:
            img = store.mem.get(key)
        if img is not None:
            f = 1 << up
            s = img.width() / f
            return img, QtCore.QRectF((x % f) * s, (y % f) * s, s, s)
    return None, None
