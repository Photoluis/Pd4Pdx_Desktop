"""v0.61.0 (phase F, the user 30/12): radiosondes - SondeHub online data, local RS41 frames, landing estimate.

SondeHub v2 (open API of Project Horus, data shared by the receiving stations):
  GET https://api.v2.sondehub.org/sondes?lat=..&lon=..&distance=metres&last=seconds  -> {serial: last telemetry}
  GET https://api.v2.sondehub.org/sondes/telemetry?duration=6h&serial=XXX           -> gzip JSON {serial: {time: t}}
SondeHub's own landing predictor (Tawhiri) is limited to its site: here a simple estimate (constant wind,
descent speed growing with the thin air as exp(h / 2H)), shown as an estimate. radiosondy.info has no open API:
only a link to the page of the sonde. Nothing is ever sent (no upload of our frames).
Types seen in SondeHub: RS41 (Vaisala), RS92, M10 / M20 (Meteomodem), DFM (Graw), iMS-100 / RS-11G (Meisei),
LMS6, MRZ... Locally only the RS41 is decoded (rs41.py); the others come from SondeHub.
"""
import datetime
import gzip
import json
import math
import threading
import time
import urllib.request

API = "https://api.v2.sondehub.org"
UA = "Pd4Pdx-Desktop"
TIMEOUT_S = 20
H_SCALE = 7238.0                     # density scale height (m)
STALE_S = 600                        # a sonde not heard for 10 min = grey
TRACK_MAX = 4000
BAND_MHZ = (400.0, 406.0)

TYPE_INFO = {"RS41": ("Vaisala", "GFSK 4800 Bd", True), "RS92": ("Vaisala", "GFSK 4800 Bd", False),
             "M10": ("Meteomodem", "FSK 9600 Bd", False), "M20": ("Meteomodem", "FSK 9600 Bd", False),
             "DFM": ("Graw", "FSK 2500 Bd", False), "iMS100": ("Meisei", "FSK 2400 Bd", False),
             "IMS100": ("Meisei", "FSK 2400 Bd", False), "RS11G": ("Meisei", "FSK 2400 Bd", False),
             "LMS6": ("Lockheed Martin", "FSK", False), "MRZ": ("Meteo-Radiy", "FSK", False)}


def type_info(t):
    """(maker, modulation, decoded here)"""
    t = (t or "").upper().replace("-", "")
    for k, v in TYPE_INFO.items():
        if t.startswith(k.upper()):
            return v
    return ("", "", False)


def _get(url, timeout=TIMEOUT_S):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return json.loads(data.decode("utf-8"))


def fetch_nearby(lat, lon, km=300, last_s=10800, get=_get):
    url = f"{API}/sondes?lat={lat:.3f}&lon={lon:.3f}&distance={int(km * 1000)}&last={int(last_s)}"
    d = get(url)
    return d if isinstance(d, dict) else {}


def fetch_track(serial, hours=6, get=_get):
    url = f"{API}/sondes/telemetry?duration={int(hours)}h&serial={urllib.request.quote(serial)}"
    d = get(url)
    pts = (d or {}).get(serial) or {}
    return [pts[k] for k in sorted(pts)]


def page_links(serial):
    q = urllib.request.quote(serial)
    return {"SondeHub": f"https://sondehub.org/?sondehub=1#!f={q}&mz=9&qm=All&q={q}",
            "radiosondy.info": f"https://radiosondy.info/sonde_archive.php?sondenumber={q}"}


def parse_time(s):
    if isinstance(s, datetime.datetime):
        return s
    try:
        return datetime.datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def distance_az(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))
    az = math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                 math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)))
    return km, (az + 360) % 360


def elevation(lat1, lon1, h1, lat2, lon2, h2):
    """Elevation angle (degrees) of a point at height h2 seen from h1, with the curvature of the Earth."""
    km, _ = distance_az(lat1, lon1, lat2, lon2)
    r = 6371000.0
    th = km * 1000 / r
    a, b = r + h1, r + h2
    d = math.sqrt(max(1e-6, a * a + b * b - 2 * a * b * math.cos(th)))
    return math.degrees(math.asin(max(-1.0, min(1.0, (b * math.cos(th) - a) / d))))


def move(lat, lon, km, az):
    p1, l1 = math.radians(lat), math.radians(lon)
    d, b = km / 6371.0, math.radians(az)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def fall_time_s(alt_m, vv, ground_m=0.0):
    """Time to the ground for a descending sonde: v(h) = v0 * exp(h / 2H), v0 (sea level) from the speed now."""
    if vv >= -0.5 or alt_m <= ground_m:
        return None
    k = 2 * H_SCALE
    v0 = -vv * math.exp(-alt_m / k)
    return k / v0 * (math.exp(-ground_m / k) - math.exp(-alt_m / k))


def landing_estimate(s, ground_m=0.0):
    """Descending sonde -> (lat, lon, seconds). Wind = the horizontal speed now, kept constant (rough)."""
    if not s.get("descending") or s.get("lat") is None:
        return None
    t = fall_time_s(s["alt"], s.get("vel_v", 0.0), ground_m)
    if t is None:
        return None
    km = s.get("vel_h", 0.0) * t * 0.6 / 1000      # the wind weakens lower down: 60 % of the speed at height
    lat, lon = move(s["lat"], s["lon"], km, s.get("heading", 0.0))
    return lat, lon, t


class Sondes:
    """All the sondes seen (SondeHub and local frames), with their tracks. Thread-safe."""

    def __init__(self):
        self.lock = threading.Lock()
        self.items = {}
        self.err = ""
        self.fetched = 0.0
        self.busy = False

    def _put(self, serial, rec, src):
        t = parse_time(rec.get("datetime")) or rec.get("time") or datetime.datetime.utcnow()
        lat, lon, alt = rec.get("lat"), rec.get("lon"), rec.get("alt")
        if lat is None or lon is None:
            return
        s = self.items.setdefault(serial, {"serial": serial, "track": [], "src": set(), "max_alt": 0.0})
        if s.get("t") and t < s["t"]:
            return
        s.update(t=t, lat=float(lat), lon=float(lon), alt=float(alt or 0.0), src=s["src"] | {src})
        for k in ("type", "subtype", "frequency", "vel_h", "vel_v", "heading", "temp", "humidity", "batt", "sats",
                  "uploader_callsign", "frame", "burst_timer"):
            if rec.get(k) is not None:
                s[k] = rec[k]
        s["type"] = s.get("type") or rec.get("type") or "?"
        s["max_alt"] = max(s["max_alt"], s["alt"])
        s["burst"] = s["max_alt"] - s["alt"] > 300
        s["descending"] = (s.get("vel_v", 0.0) < -1.0) or s["burst"]
        tr = s["track"]
        if not tr or (t - tr[-1][0]).total_seconds() >= 5:
            tr.append((t, s["lat"], s["lon"], s["alt"]))
            if len(tr) > TRACK_MAX:
                del tr[:len(tr) - TRACK_MAX]
        if src == "local":
            s["local_t"] = time.time()

    def add_sondehub(self, d):
        with self.lock:
            for serial, rec in d.items():
                if isinstance(rec, dict):
                    self._put(rec.get("serial") or serial, rec, "SondeHub")

    def add_track(self, serial, pts):
        with self.lock:
            s = self.items.get(serial)
            if s is None:
                return
            old = s["track"]
            new = []
            for p in pts:
                t = parse_time(p.get("datetime"))
                if t is None or p.get("lat") is None:
                    continue
                if new and (t - new[-1][0]).total_seconds() < 5:
                    continue
                new.append((t, float(p["lat"]), float(p["lon"]), float(p.get("alt") or 0)))
                s["max_alt"] = max(s["max_alt"], float(p.get("alt") or 0))
            first = new[0][0] if new else None
            keep = [p for p in old if first is None or p[0] > new[-1][0]]
            s["track"] = (new + keep)[-TRACK_MAX:]
            s["burst"] = s["max_alt"] - s.get("alt", 0) > 300
            s["descending"] = (s.get("vel_v", 0.0) < -1.0) or s["burst"]

    def add_local(self, fr, freq_mhz=0.0):
        """A frame of rs41.Rs41Rx (with position)."""
        if not fr.get("serial") or fr.get("lat") is None:
            return None
        rec = dict(fr)
        rec["datetime"] = fr.get("time") or fr.get("rx_utc")
        rec["batt"] = fr.get("batt_v")
        if freq_mhz:
            rec["frequency"] = round(freq_mhz, 3)
        with self.lock:
            self._put(fr["serial"], rec, "local")
            return self.items.get(fr["serial"])

    def snapshot(self):
        with self.lock:
            return [dict(s, track=list(s["track"]), src=set(s["src"])) for s in self.items.values()]

    def get(self, serial):
        with self.lock:
            s = self.items.get(serial)
            return dict(s, track=list(s["track"]), src=set(s["src"])) if s else None

    def refresh_async(self, lat, lon, km, last_s=10800, get=_get, done=None):
        if self.busy:
            return False
        self.busy = True

        def run():
            try:
                d = fetch_nearby(lat, lon, km, last_s, get)
                self.add_sondehub(d)
                self.err = ""
            except Exception as e:                    # network down: the local data stay
                self.err = f"{type(e).__name__}: {e}"
            self.fetched = time.time()
            self.busy = False
            if done:
                done()
        threading.Thread(target=run, daemon=True).start()
        return True

    def track_async(self, serial, hours=6, get=_get, done=None):
        def run():
            try:
                self.add_track(serial, fetch_track(serial, hours, get))
                self.err = ""
            except Exception as e:
                self.err = f"{type(e).__name__}: {e}"
            if done:
                done()
        threading.Thread(target=run, daemon=True).start()
