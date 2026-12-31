"""DATV TROPO (v0.31.0): path to the correspondent station from the Maidenhead locators and the QSO log.

The log is a JSON-lines file (one QSO per line) with ADIF names for the fields, so the export to the logging
programs (phase 3: Log4OM, HRD Logbook, QARTest) is a plain mapping:
%LOCALAPPDATA%\\Pd4Pdx_Desktop\\tropo_qso.jsonl (Linux ~/.local/state/Pd4Pdx_Desktop), PD4PDX_QSO_LOG for the tests.
"""
import datetime
import json
import math
import os
import threading

EARTH_KM = 6371.0

# DVB-S2 MODCOD numbers (EN 302 307 table 12) -> text
_MC = ((1, "QPSK 1/4"), (2, "QPSK 1/3"), (3, "QPSK 2/5"), (4, "QPSK 1/2"), (5, "QPSK 3/5"), (6, "QPSK 2/3"),
       (7, "QPSK 3/4"), (8, "QPSK 4/5"), (9, "QPSK 5/6"), (10, "QPSK 8/9"), (11, "QPSK 9/10"), (12, "8PSK 3/5"),
       (13, "8PSK 2/3"), (14, "8PSK 3/4"), (15, "8PSK 5/6"), (16, "8PSK 8/9"), (17, "8PSK 9/10"),
       (18, "16APSK 2/3"), (19, "16APSK 3/4"), (20, "16APSK 4/5"), (21, "16APSK 5/6"), (22, "16APSK 8/9"),
       (23, "16APSK 9/10"), (24, "32APSK 3/4"), (25, "32APSK 4/5"), (26, "32APSK 5/6"), (27, "32APSK 8/9"),
       (28, "32APSK 9/10"))
MODCODS = dict(_MC)

# ADIF band names of the bands where TROPO works (MHz ranges of ADIF 3.1)
ADIF_BANDS = (("70cm", 420, 450), ("33cm", 902, 928), ("23cm", 1240, 1300), ("13cm", 2300, 2450),
              ("9cm", 3300, 3500), ("6cm", 5650, 5925), ("3cm", 10000, 10500), ("1.25cm", 24000, 24250))


def modcod_name(n):
    try:
        return MODCODS.get(int(round(float(n))), "")
    except (TypeError, ValueError):
        return ""


def adif_band(mhz):
    for name, lo, hi in ADIF_BANDS:
        if lo <= mhz <= hi:
            return name
    return ""


def loc_ok(loc):
    s = (loc or "").strip().upper()
    if len(s) not in (4, 6, 8):
        return False
    if not ("A" <= s[0] <= "R" and "A" <= s[1] <= "R" and s[2:4].isdigit()):
        return False
    if len(s) >= 6 and not ("A" <= s[4] <= "X" and "A" <= s[5] <= "X"):
        return False
    return len(s) < 8 or s[6:8].isdigit()


def loc_to_ll(loc):
    """Centre of a 4, 6 or 8 character locator: (lat, lon) degrees. ValueError if not a locator."""
    s = (loc or "").strip().upper()
    if not loc_ok(s):
        raise ValueError("locator " + str(loc))
    lon = -180.0 + (ord(s[0]) - 65) * 20 + int(s[2]) * 2
    lat = -90.0 + (ord(s[1]) - 65) * 10 + int(s[3])
    w, h = 2.0, 1.0
    if len(s) >= 6:
        w, h = w / 24, h / 24
        lon += (ord(s[4]) - 65) * w
        lat += (ord(s[5]) - 65) * h
    if len(s) == 8:
        w, h = w / 10, h / 10
        lon += int(s[6]) * w
        lat += int(s[7]) * h
    return lat + h / 2, lon + w / 2


def ll_to_loc(lat, lon, n=6):
    lon = max(-180.0, min(179.999999, lon)) + 180.0
    lat = max(-90.0, min(89.999999, lat)) + 90.0
    s = chr(65 + int(lon // 20)) + chr(65 + int(lat // 10))
    lon, lat = lon % 20, lat % 10
    s += str(int(lon // 2)) + str(int(lat // 1))
    if n >= 6:
        lon, lat = (lon % 2) * 12, (lat % 1) * 24
        s += chr(97 + int(lon)) + chr(97 + int(lat))
    return s[:2] + s[2:4] + s[4:].lower()


def path(my_loc, his_loc):
    """Great circle from my locator to his: {'km', 'az' (short path, degrees from N), 'back_az', 'long_km'}."""
    la1, lo1 = map(math.radians, loc_to_ll(my_loc))
    la2, lo2 = map(math.radians, loc_to_ll(his_loc))
    dlo = lo2 - lo1
    a = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
    d = 2 * math.asin(min(1.0, math.sqrt(a)))

    def bearing(p1, l1, p2, l2):
        y = math.sin(l2 - l1) * math.cos(p2)
        x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(l2 - l1)
        return math.degrees(math.atan2(y, x)) % 360

    km = d * EARTH_KM
    return {"km": km, "az": bearing(la1, lo1, la2, lo2) if km > 0.05 else 0.0,
            "back_az": bearing(la2, lo2, la1, lo1) if km > 0.05 else 0.0,
            "long_km": 2 * math.pi * EARTH_KM - km}


def cell_km(loc):
    """Diagonal of the square of a locator: inside it the station can be anywhere."""
    lat, _lon = loc_to_ll(loc)
    h = 1.0 / {4: 1, 6: 24, 8: 240}[len(loc.strip())]
    return math.hypot(h, 2 * h * math.cos(math.radians(lat))) * math.pi / 180 * EARTH_KM


NEAR_KM = 1.0


def near(my_loc, his_loc):
    """v0.77.0: the locators do not tell the two stations apart (same square, or centres closer than NEAR_KM): no path and
    no azimuth. {'same', 'km': whole kilometres they are surely within}, or None. ValueError if not locators."""
    a, b = my_loc.strip().upper(), his_loc.strip().upper()
    km, n = path(a, b)["km"], min(len(a), len(b))
    same = a[:n] == b[:n]
    if not same and km >= NEAR_KM:
        return None
    cell = max(cell_km(a), cell_km(b))
    return {"same": same, "km": math.ceil(cell if same else km + cell), "chars": n}


# --- QSO log ----------------------------------------------------------------------------------------------------------
FIELDS = ("call", "gridsquare", "my_gridsquare", "my_call", "qso_date", "time_on", "time_off", "band", "freq",
          "freq_rx", "mode", "submode", "rst_sent", "rst_rcvd", "distance", "ant_az", "sr_ks", "modcod", "mer_db",
          "service", "comment")


def log_path():
    p = os.environ.get("PD4PDX_QSO_LOG")
    if p:
        return p
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "Pd4Pdx_Desktop", "tropo_qso.jsonl")


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def make_qso(call, his_loc, my_loc, start, end=None, freq_tx=0.0, freq_rx=0.0, sr_ks=0, modcod="", mer_db=None,
             rst_sent="", rst_rcvd="", service="", comment="", my_call=""):
    """A QSO record (ADIF field names). start/end = aware UTC datetimes."""
    end = end or start
    q = {"call": call.strip().upper(), "gridsquare": his_loc.strip().upper(), "my_gridsquare": my_loc.strip().upper(),
         "my_call": my_call.strip().upper(),
         "qso_date": start.strftime("%Y%m%d"), "time_on": start.strftime("%H%M%S"), "time_off": end.strftime("%H%M%S"),
         "qso_date_off": end.strftime("%Y%m%d"),
         "freq": round(float(freq_tx or freq_rx or 0), 6), "freq_rx": round(float(freq_rx or 0), 6),
         "mode": "DATV", "submode": "DVB-S2", "rst_sent": rst_sent.strip(), "rst_rcvd": rst_rcvd.strip(),
         "sr_ks": int(sr_ks or 0), "modcod": modcod, "mer_db": None if mer_db is None else round(float(mer_db), 1),
         "service": service.strip(), "comment": comment.strip()}
    q["band"] = adif_band(q["freq"]) or adif_band(q["freq_rx"])
    try:
        p = path(q["my_gridsquare"], q["gridsquare"])
        q["distance"] = round(p["km"])
        q["ant_az"] = None if near(q["my_gridsquare"], q["gridsquare"]) else round(p["az"], 1)
    except ValueError:
        q["distance"], q["ant_az"] = None, None
    return q


class QsoLog:
    """The QSO list kept in a JSON-lines file; every change is written at once (append, or rewrite on delete)."""

    def __init__(self, filename=None):
        self.path = filename or log_path()
        self.lock = threading.Lock()
        self.items = self._read()

    def _read(self):
        out = []
        try:
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        q = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(q, dict):
                        out.append(q)
        except OSError:
            pass
        return out

    def add(self, q):
        with self.lock:
            q = dict(q)
            q.setdefault("id", f"{q.get('qso_date', '')}{q.get('time_on', '')}-{len(self.items)}")
            d = os.path.dirname(self.path)
            if d:
                os.makedirs(d, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
            self.items.append(q)
            return q

    def delete(self, qid):
        with self.lock:
            keep = [q for q in self.items if q.get("id") != qid]
            if len(keep) == len(self.items):
                return False
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                for q in keep:
                    f.write(json.dumps(q, ensure_ascii=False) + "\n")
            os.replace(tmp, self.path)
            self.items = keep
            return True

    def _rewrite(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for q in self.items:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)

    def mark_sent(self, ids, target, when=None):
        """v0.32.0: remembers that these QSOs went to a logging program: q['sent'][target] = UTC time."""
        stamp = (when or utc_now()).strftime("%Y-%m-%d %H:%M:%S")
        ids = set(ids)
        with self.lock:
            n = 0
            for q in self.items:
                if q.get("id") in ids:
                    q.setdefault("sent", {})[target] = stamp
                    n += 1
            if n:
                self._rewrite()
            return n

    def by_ids(self, ids):
        ids = set(ids)
        return [q for q in self.items if q.get("id") in ids]

    def recent(self, n=200):
        return list(reversed(self.items[-n:]))
