"""v0.74.0 (the user, 31/12): the radio path between two ground stations: terrain profile with the first Fresnel zone, and
the real landscape between the two (satellite picture on the real heights) seen from above. No widgets here.

Heights: "Terrain Tiles" (Terrarium PNG) of the AWS Open Data programme, free, no key. Pictures: the Esri tiles of
map_tiles.py. Only tile numbers (z/x/y) go to the servers, never callsigns or locators; everything is kept on disk as the
other map tiles. Without internet: smooth ground and the built-in map.

Propagation figures: 4/3 Earth, first Fresnel zone, free-space loss, single knife-edge of ITU-R P.526 at the worst
obstacle. The heights are those of the centre of each locator: an estimate, not a link budget."""
import concurrent.futures
import math
import os
import time
import urllib.request

import numpy as np

import map_tiles as MT
from qt import QtGui

R = 6371.0                                           # km
KR = R * 4 / 3
TERRAIN = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
TERRAIN_CREDIT = "Terrain Tiles: Mapzen, AWS Open Data (SRTM, GMTED2010, ETOPO1 and others)"
IMAGERY = MT.PROVIDERS["sat"][1]
MAX_3D_KM = 1500.0                                   # longer: the world map with the great circle
HERE = os.path.dirname(os.path.abspath(__file__))


# --- sphere ---------------------------------------------------------------------------------------------------------
def destination(lat, lon, az, km):
    """Point at `km` from (lat, lon) towards `az` (degrees, arrays allowed)."""
    la, lo, a, d = np.radians(lat), np.radians(lon), np.radians(az), np.asarray(km) / R
    s = np.sin(la) * np.cos(d) + np.cos(la) * np.sin(d) * np.cos(a)
    lo2 = lo + np.arctan2(np.sin(a) * np.sin(d) * np.cos(la), np.cos(d) - np.sin(la) * s)
    return np.degrees(np.arcsin(np.clip(s, -1, 1))), (np.degrees(lo2) + 180) % 360 - 180


def inverse(lat1, lon1, lat2, lon2):
    """(km, azimuth from point 1)."""
    a, b, d = np.radians(lat1), np.radians(lat2), np.radians(np.asarray(lon2) - lon1)
    h = np.sin((b - a) / 2) ** 2 + np.cos(a) * np.cos(b) * np.sin(d / 2) ** 2
    az = np.degrees(np.arctan2(np.sin(d) * np.cos(b), np.cos(a) * np.sin(b) - np.sin(a) * np.cos(b) * np.cos(d))) % 360
    return 2 * R * np.arcsin(np.sqrt(np.clip(h, 0, 1))), az


# --- tiles as numpy arrays ------------------------------------------------------------------------------------------
class Tiles:
    """Tiles read together (disk, then network) and sampled at any set of points. Used in a worker thread only."""

    def __init__(self, fetch=None):
        self.fetch = fetch or MT.TileStore.http
        self.net = fetch is not None or MT.network_allowed()
        self.mem, self.failed, self.missing = {}, {}, 0

    def _load(self, key):
        tpl, z, x, y = key
        p = MT.TileStore.path(tpl if "/services/" in tpl else tpl.replace("/{z}", "/tile/{z}"), z, x, y)
        data = None
        try:
            if os.path.getmtime(p) > time.time() - MT.MAX_AGE_S:
                with open(p, "rb") as f:
                    data = f.read()
        except OSError:
            pass
        if data is None and self.net and self.failed.get(key, 0) < time.time():
            try:
                data = self.fetch(tpl.format(z=z, x=x, y=y))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                tmp = f"{p}.{os.getpid()}.tmp"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, p)
            except Exception:                            # noqa: BLE001 - no internet, 404, full disk
                self.failed[key] = time.time() + MT.RETRY_S
        q = QtGui.QImage.fromData(data) if data else QtGui.QImage()
        if q.isNull():
            return key, None
        q = q.convertToFormat(QtGui.QImage.Format_RGB888)
        a = np.frombuffer(bytes(q.constBits()), np.uint8).reshape(q.height(), q.bytesPerLine())
        return key, a[:, :q.width() * 3].reshape(q.height(), q.width(), 3)

    def get(self, keys):
        want = [k for k in keys if k not in self.mem]
        if want:
            if len(self.mem) > 500:
                self.mem.clear()
                want = list(keys)
            with concurrent.futures.ThreadPoolExecutor(8) as ex:
                for k, a in ex.map(self._load, want):
                    if a is not None:
                        self.mem[k] = a
                    else:
                        self.missing += 1
        return self.mem

    def sample(self, tpl, lat, lon, z, max_tiles=200, smooth=False):
        """RGB (n, 3) float32 at the points, zoom z for each; nan where the tile is missing."""
        lat, lon = np.ravel(lat), np.ravel(lon)
        z = np.broadcast_to(np.asarray(z, np.int64), lat.shape).copy() if np.ndim(z) == 0 else np.ravel(z).astype(np.int64)
        la = np.radians(np.clip(lat, -85, 85))
        fx, fy = (lon + 180) / 360, .5 - np.log(np.tan(np.pi / 4 + la / 2)) / (2 * np.pi)
        while True:
            n = 2.0 ** z
            px, py = np.clip(fx * n, 0, n - 1e-6), np.clip(fy * n, 0, n - 1e-6)
            tx, ty = px.astype(np.int64), py.astype(np.int64)
            code = (z << 48) | (tx << 24) | ty
            uniq, inv = np.unique(code, return_inverse=True)
            if len(uniq) <= max_tiles or z.max() <= 1:
                break
            z = np.maximum(z - 1, 1)
        keys = [(tpl, int(c >> 48), int(c >> 24 & 0xFFFFFF), int(c & 0xFFFFFF)) for c in uniq]
        mem = self.get(keys)
        out = np.full((len(lat), 3), np.nan, np.float32)
        order = np.argsort(inv, kind="stable")
        ends = np.searchsorted(inv[order], np.arange(len(uniq) + 1))
        for i, k in enumerate(keys):
            a = mem.get(k)
            if a is None:
                continue
            s = order[ends[i]:ends[i + 1]]
            u, v = (px[s] - tx[s]) * a.shape[1] - .5, (py[s] - ty[s]) * a.shape[0] - .5
            if not smooth:
                out[s] = a[np.clip(np.rint(v), 0, a.shape[0] - 1).astype(int), np.clip(np.rint(u), 0, a.shape[1] - 1).astype(int)]
                continue
            u, v = np.clip(u, 0, a.shape[1] - 1.001), np.clip(v, 0, a.shape[0] - 1.001)
            iu, iv = u.astype(int), v.astype(int)
            du, dv = (u - iu)[:, None].astype(np.float32), (v - iv)[:, None].astype(np.float32)
            out[s] = (a[iv, iu] * (1 - du) + a[iv, iu + 1] * du) * (1 - dv) + (a[iv + 1, iu] * (1 - du) + a[iv + 1, iu + 1] * du) * dv
        return out

    def heights(self, lat, lon, z, max_tiles=120):
        """Metres above the sea (the sea = 0); 0 where unknown. The bilinear mix is made on the metres' linear code."""
        c = self.sample(TERRAIN, lat, lon, z, max_tiles, smooth=True)
        h = c[:, 0] * 256 + c[:, 1] + c[:, 2] / 256 - 32768
        return np.maximum(np.nan_to_num(h, nan=0.0), 0.0).reshape(np.shape(lat))


def zoom_for_km(km_per_px, lat, top):
    """Tile zoom whose pixels are about this size."""
    return np.clip(np.rint(np.log2(156.543 * math.cos(math.radians(lat)) / np.maximum(km_per_px, 1e-6))), 1, top).astype(np.int64)


# --- profile and propagation ----------------------------------------------------------------------------------------
def profile(a, b, h1_m, h2_m, mhz, tiles=None, n=500):
    """a, b = (lat, lon). dict: d (km), ground (m), bulge (m, 4/3 Earth), los (m), f1 (m), km, az, and the verdict."""
    km, az = (float(v) for v in inverse(a[0], a[1], b[0], b[1]))
    km = max(km, 0.05)
    d = np.linspace(0, km, n)
    lat, lon = destination(a[0], a[1], az, d)
    known = False
    ground = np.zeros(n)
    if tiles is not None:
        before = tiles.missing
        ground = tiles.heights(lat, lon, int(zoom_for_km(max(km / n, .03), a[0], 12)))
        known = tiles.missing == before
    d2 = km - d
    bulge = d * d2 / (2 * KR) * 1000
    los = (ground[0] + h1_m) + ((ground[-1] + h2_m) - (ground[0] + h1_m)) * d / km
    ghz = max(mhz, .1) / 1000
    f1 = 17.32 * np.sqrt(np.maximum(d * d2, 0) / (ghz * km))
    clear = los - ground - bulge
    inner = slice(max(1, n // 100), n - max(1, n // 100))
    ratio = clear[inner] / np.maximum(f1[inner], 1e-3)
    i = int(np.argmin(ratio)) + inner.start
    worst = float(ratio.min())
    v = -worst * math.sqrt(2)
    knife = 6.9 + 20 * math.log10(math.sqrt((v - .1) ** 2 + 1) + v - .1) if v > -.78 else 0.0
    radio_horizon = 4.12 * (math.sqrt(max(0, h1_m)) + math.sqrt(max(0, h2_m)))
    return {"km": km, "az": az, "lat": lat, "lon": lon, "d": d, "ground": ground, "bulge": bulge, "los": los, "f1": f1,
            "known": known, "mhz": mhz, "h1": h1_m, "h2": h2_m, "worst": worst, "worst_km": float(d[i]),
            "worst_m": float(clear[i]), "worst_ground": float(ground[i]), "f1_mid": float(f1.max()),
            "bulge_mid": float(bulge.max()), "fspl": 32.45 + 20 * math.log10(km) + 20 * math.log10(max(mhz, .1)),
            "knife": knife, "horizon": radio_horizon,
            "state": "clear" if worst >= .6 else "partial" if worst >= 0 else "blocked"}


# --- the camera -----------------------------------------------------------------------------------------------------
class Camera:
    """Behind and above station A, B towards the far right. Vertical lines stay vertical (shifted lens), so each pixel
    column is one direction on the ground. All in km; heights of the ground are multiplied by `exag`."""

    def __init__(self, a, b, w, h, za=0.0, zb=0.0, top=0.0):
        self.a, self.b, self.w, self.h = a, b, w, h
        km, az = (float(v) for v in inverse(a[0], a[1], b[0], b[1]))
        self.km = km
        self.exag = float(np.clip(km / 60, 1, 5))
        za, zb, top = (v * self.exag / 1000 for v in (za, zb, top))
        for near in np.arange(.28, 1.6, .06):            # further back until the two stations fit the picture
            vb = near + .86
            self.alt = max(.11 * km, 1.45 * (vb * km) ** 2 / (2 * R), top + .05 * km)
            th = .3
            for _ in range(20):                          # angle that puts B on the right third
                th = math.asin(min(.95, .31 * math.cos(th) + .61 * near))
            self.view = az - math.degrees(th)
            ua, va = -.3 * near * km, near * km
            self.lat, self.lon = (float(x) for x in destination(a[0], a[1], self.view + math.degrees(math.atan2(-ua, -va)),
                                                                math.hypot(ua, va)))
            pa, pb = self.uvw(a[0], a[1], za), self.uvw(b[0], b[1], zb)
            self.f = .58 * w / max(1e-6, pb[0] / pb[1] - pa[0] / pa[1])
            self.cx = .21 * w - self.f * pa[0] / pa[1]
            if self.f * (pa[2] / pa[1] - pb[2] / pb[1]) <= .46 * h:
                break
        self.cy = .84 * h - self.f * pa[2] / pa[1]

    def uvw(self, lat, lon, z):
        """Right, forward, down (km) from the camera of a point at z km (already multiplied)."""
        d, az = inverse(self.lat, self.lon, lat, lon)
        phi, t = np.asarray(d) / R, np.radians(np.asarray(az) - self.view)
        g = (R + z) * np.sin(phi)
        return g * np.sin(t), g * np.cos(t), self.alt - ((R + z) * np.cos(phi) - R)

    def px(self, u, v, w):
        return self.cx + self.f * u / v, self.cy + self.f * w / v


def _offline(lat, lon):
    q = QtGui.QImage(os.path.join(HERE, "maps", "world_light_2048x1024.jpg")).convertToFormat(QtGui.QImage.Format_RGB888)
    a = np.frombuffer(bytes(q.constBits()), np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 3]
    a = a.reshape(q.height(), q.width(), 3)
    return a[np.clip((90 - lat) / 180 * a.shape[0], 0, a.shape[0] - 1).astype(int),
             np.clip((lon + 180) / 360 * a.shape[1], 0, a.shape[1] - 1).astype(int)].astype(np.float32)


def landscape(a, b, w, h, tiles, heights=(0.0, 0.0, 0.0)):
    """(RGB array h x w x 3, Camera). Each column marches away from the camera over the curved Earth; what rises above all
    that is nearer is seen."""
    cam = Camera(a, b, w, h, *heights)
    far = 1.02 * R * math.acos(R / (R + cam.alt)) + 60
    near = cam.alt * cam.f / max(1.0, h - cam.cy) * .5
    s = np.geomspace(max(near, .002 * cam.km), far, 640)
    cols = np.unique(np.linspace(0, w - 1, max(2, w // 4)).astype(int))
    t = np.arctan((np.arange(w) - cam.cx) / cam.f)
    lat, lon = destination(cam.lat, cam.lon, (cam.view + np.degrees(t[cols]))[None, :], s[:, None])
    zoom = zoom_for_km(np.maximum(np.gradient(s) * .5, s / cam.f * 2), cam.lat, 12)
    lo = tiles.heights(lat, lon, np.broadcast_to(zoom[:, None], lat.shape))
    k = np.interp(np.arange(w), cols, np.arange(len(cols)))
    i0 = np.minimum(k.astype(int), len(cols) - 2)
    fr = (k - i0)[None, :]
    z = lo[:, i0] * (1 - fr) + lo[:, i0 + 1] * fr                             # metres, every column
    zk = z * cam.exag / 1000
    phi = (s / R)[:, None]
    fwd = (R + zk) * np.sin(phi) * np.cos(t)[None, :]
    y = cam.cy + cam.f * (cam.alt - ((R + zk) * np.cos(phi) - R)) / fwd
    up = np.minimum.accumulate(y, axis=0)
    rows = np.arange(h) + .5
    dist = np.full((h, w), np.nan)
    light = np.ones((h, w), np.float32)
    slope = np.clip(np.gradient(zk, axis=0) / np.gradient(s)[:, None] * 1.2 -
                    np.gradient(zk, axis=1) / (s[:, None] / cam.f) * .9, -1, 1)
    for c in range(w):
        i = np.searchsorted(-up[:, c], -rows)                                   # first step at or above the row
        ok = i < len(s)
        j = np.minimum(i, len(s) - 1)
        p = np.maximum(j - 1, 0)
        y1, y0 = up[j, c], up[p, c]
        q = np.where((y0 > y1) & (y[p, c] <= y0 + 1e-9), (y0 - rows) / np.maximum(y0 - y1, 1e-9), 1.0)
        dist[ok, c] = (s[p] + (s[j] - s[p]) * np.clip(q, 0, 1))[ok]
        light[:, c] = 1 + .35 * slope[j, c]
    seen = np.isfinite(dist)
    rr, cc = np.nonzero(seen)
    dd = dist[seen]
    la, lo_ = destination(cam.lat, cam.lon, cam.view + np.degrees(t[cc]), dd)
    dv = np.abs(np.gradient(np.where(seen, dist, far), axis=0))[seen]
    size = np.sqrt(dd / cam.f * np.clip(dv, dd / cam.f, dd / cam.f * 12))       # km of ground in this pixel
    rgb = tiles.sample(IMAGERY, la, lo_, zoom_for_km(size, cam.lat, 16), 220)
    hole = ~np.isfinite(rgb[:, 0])
    if hole.any():
        rgb[hole] = _offline(la[hole], lo_[hole])
    rgb = np.clip(rgb * 1.12 * light[seen][:, None], 0, 255)
    haze = (1 - np.exp(-1.1 * dd / (cam.km * 1.6 + .25 * far)))[:, None] ** 1.6 * .8
    rgb = rgb * (1 - haze) + np.array([150, 188, 224], np.float32) * haze
    edge = np.where(seen.any(0), seen.argmax(0), h).astype(float)
    m = w // 5 | 1                                       # smooth horizon: no stripes in the sky over each peak
    edge = np.convolve(np.pad(edge, m // 2, mode="edge"), np.hanning(m + 2)[1:-1] / np.hanning(m + 2).sum(), mode="valid")
    up_px = np.maximum(edge[None, :] - np.arange(h)[:, None], 0) / (.22 * h)
    k1, k2 = np.exp(-up_px * 7)[..., None], np.exp(-up_px * 1.7)[..., None]
    img = (np.array([6, 14, 40]) * (1 - k2) + np.array([52, 116, 196]) * k2) * (1 - k1) + np.array([205, 226, 244]) * k1
    img[rr, cc] = rgb
    return np.clip(img, 0, 255).astype(np.uint8), cam


# --- the beam (drawn over the landscape) ----------------------------------------------------------------------------
class Beam:
    """Schematic first Fresnel zone in the picture: axis, outline and rings in pixels. Wider than the real one."""

    def __init__(self, cam, za_m, zb_m, mast_a, mast_b, n=90):
        """mast_*: height in pixels of the antenna above the ground at A and B."""
        km, az = (float(v) for v in inverse(*cam.a, *cam.b))
        t = np.linspace(0, 1, n)
        lat, lon = destination(cam.a[0], cam.a[1], az, t * km)
        ends = []
        for p, z, m in ((cam.a, za_m, mast_a), (cam.b, zb_m, mast_b)):
            base = z * cam.exag / 1000
            u, v, w = cam.uvw(p[0], p[1], base)
            ends.append((base, base + m * float(v) / cam.f))
        self.foot = [tuple(float(q) for q in cam.px(*cam.uvw(p[0], p[1], e[0]))) for p, e in zip((cam.a, cam.b), ends)]
        alt = ends[0][1] + (ends[1][1] - ends[0][1]) * t + .022 * km * 4 * t * (1 - t)
        self.p = np.stack([np.asarray(q, float) for q in cam.uvw(lat, lon, alt)], axis=1)
        self.r = .04 * km * 2 * np.sqrt(t * (1 - t))
        tan = np.gradient(self.p, axis=0)
        tan /= np.linalg.norm(tan, axis=1)[:, None]
        n1 = np.cross(tan, np.array([0.0, 0.0, 1.0]))
        self.n1 = n1 / np.linalg.norm(n1, axis=1)[:, None]
        self.n2 = np.cross(tan, self.n1)
        self.cam, self.t = cam, t
        self.axis = np.stack(cam.px(self.p[:, 0], self.p[:, 1], self.p[:, 2]), axis=1)
        d = np.gradient(self.axis, axis=0)
        d /= np.maximum(np.linalg.norm(d, axis=1), 1e-9)[:, None]
        side = np.stack([-d[:, 1], d[:, 0]], axis=1) * (self.r * cam.f / self.p[:, 1])[:, None]
        self.outline = np.concatenate([self.axis + side, (self.axis - side)[::-1]])

    def ring(self, t, k=1.0, m=48):
        """Circle around the axis at t (0..1), in pixels."""
        c = [np.interp(t, self.t, self.p[:, j]) for j in range(3)]
        n1 = [np.interp(t, self.t, self.n1[:, j]) for j in range(3)]
        n2 = [np.interp(t, self.t, self.n2[:, j]) for j in range(3)]
        r = float(np.interp(t, self.t, self.r)) * k
        g = np.linspace(0, 2 * np.pi, m)
        q = np.array(c)[None] + r * (np.cos(g)[:, None] * np.array(n1)[None] + np.sin(g)[:, None] * np.array(n2)[None])
        return np.stack(self.cam.px(q[:, 0], q[:, 1], q[:, 2]), axis=1)
