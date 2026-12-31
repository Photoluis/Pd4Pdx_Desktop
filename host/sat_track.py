"""Satellite tracking for Pd4Pdx Desktop: transmitters, passes, Doppler, signal following, SSTV AUTO plan.

The same logic as the Pd4Pdx EXP v0121-v0125 (sattrack.py, SAT RX DSP MONITOR, SSTV AUTO TRACKING PROGRAM), with the
PyEphem SGP4 propagator. Elements come from satellites.read_tle() (CelesTrak, OMM -> TLE).

Transmitters: host/sat_tx.conf (SatNOGS DB + Pd4Pdx additions), refreshed from https://db.satnogs.org into the user
folder by update_tx(). One row: NAME|TYPE|UL_LO|UL_HI|DL_LO|DL_HI|MODE|CLASS|INV|BAUD|DESCRIPTION (MHz, 0 = none)."""
import datetime
import json
import math
import os
import urllib.request

import ephem
import numpy as np

import satellites

C = 299792458.0
HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED_TX = os.path.join(HERE, "sat_tx.conf")
URL_SATNOGS_TX = "https://db.satnogs.org/api/transmitters/?format=json"
TX_CLASSES = ("FM", "SSB", "CW", "SSTV", "SSDV", "APRS", "DATA", "DATV")
TX_BANDS = (("HF", 1.8, 30.0), ("2M", 144.0, 146.0), ("VHF", 30.0, 300.0), ("70CM", 430.0, 440.0),
            ("UHF", 300.0, 1000.0), ("23CM", 1240.0, 1300.0), ("L", 1000.0, 2000.0), ("13CM", 2300.0, 2450.0),
            ("S", 2000.0, 4000.0), ("6CM", 5650.0, 5925.0), ("C", 4000.0, 8000.0), ("3CM", 10000.0, 10500.0),
            ("X", 8000.0, 12000.0), ("SHF", 12000.0, 300000.0))
BAND_FILTERS = (("HF", ("HF",)), ("2 m", ("2M",)), ("70 cm", ("70CM",)), ("UHF", ("70CM", "UHF")),
                ("23 cm", ("23CM",)), ("13 cm", ("13CM",)), ("6 cm", ("6CM",)), ("3 cm", ("3CM",)))
HAM_RANGES = ((28.0, 29.7), (144.0, 146.0), (400.0, 403.0), (430.0, 440.0), (1240.0, 1300.0), (2300.0, 2450.0),
              (5650.0, 5925.0), (10000.0, 10500.0), (24000.0, 24250.0))
# words of the Pd4Pdx (Italian) file -> Desktop
_IT = {"RIPETITORE": "REPEATER", "DATI": "DATA", "FM STRETTA": "FM NARROW", "FM LARGA": "FM WIDE"}
TX_EXTRA = {
    "QO-100": [("TRANSPONDER", 2401.5, 2409.5, 10491.0, 10499.0, "DVB-S2", "DATV", 0, 0,
                "WB DATV transponder (AMSAT-DL), 2 MS/s max (Pd4Pdx addition)"),
               ("DOWNLINK", 0.0, 0.0, 10491.5, 10491.5, "DVB-S2 1500 kS", "DATV", 0, 0,
                "WB beacon A71A DVB-S2 QPSK 4/5 (Pd4Pdx addition)")],
}


# --- transmitters ------------------------------------------------------------------------------------------------
def tx_band(f):
    if not f:
        return ""
    for code, lo, hi in TX_BANDS:
        if lo <= f <= hi:
            return code
    return ""


def tx_ham(f):
    return any(lo <= f <= hi for lo, hi in HAM_RANGES)


def tx_class(mode, desc, dl, ul, typ=""):
    m, d = (mode or "").upper(), (desc or "").upper()
    if typ == "TRANSPONDER" and ul:
        return "CW" if m == "CW" else "DATV" if "DVB" in m else "SSB"
    if "DVB" in m:
        return "DATV"
    if "SSTV" in m or "SSTV" in d:
        return "SSTV"
    if "SSDV" in m or "SSDV" in d:
        return "SSDV"
    if "APRS" in d or "DIGIPEAT" in d or ("AFSK" in m and (abs(dl - 145.825) < 0.003 or abs(dl - 144.800) < 0.003)):
        return "APRS"
    if m in ("USB", "LSB", "SSB", "DSB") or ("TRANSPONDER" in d and m in ("", "CW")):
        return "SSB"
    if m == "CW":
        return "CW"
    if m in ("FM", "FMN", "NFM", "WFM"):
        return "FM"
    return "DATA"


def tx_mode_label(mode, baud, desc, typ="", ul=0.0):
    m, d = (mode or "").upper(), (desc or "").upper()
    if typ == "TRANSPONDER" and ul and m not in ("CW", "DVB-S2"):
        return "SSB" if "SSB" in d or m in ("USB", "LSB", "FM", "") else "SSB/DIGI"
    if m in ("FMN", "NFM"):
        return "FM NARROW"
    if m == "WFM" or (m == "FM" and ("WIDE" in d or "WFM" in d)):
        return "FM WIDE"
    if m in ("USB", "LSB"):
        return "SSB " + m
    if m == "UNKNOWN" or not m:
        m = "?"
    b = int(baud) if baud else 0
    if b and m not in ("FM", "CW", "SSTV", "SSDV", "DVB-S2"):
        return ("%s %d" % (m, b))[:22]
    return m[:22]


def tx_type(t, ul):
    if not ul:
        return "DOWNLINK"
    return "TRANSPONDER" if (t or "").lower() == "transponder" else "REPEATER"


def tx_label(typ, cls, inv):
    """What the transmitter is, for the tables."""
    if typ == "TRANSPONDER":
        return "DATV WB" if cls == "DATV" else "LINEAR INVERTING" if inv else "LINEAR"
    if typ == "REPEATER":
        return {"APRS": "APRS DIGIPEATER", "FM": "FM REPEATER", "DATA": "DATA TRANSCEIVER"}.get(cls, "REPEATER")
    return {"CW": "CW BEACON", "DATA": "TELEMETRY", "SSTV": "SSTV", "SSDV": "SSDV", "DATV": "DATV",
            "APRS": "APRS", "FM": "FM DOWNLINK", "SSB": "SSB DOWNLINK"}.get(cls, "DOWNLINK")


def sat_rows_of(txs, any_service):
    rows, seen = [], set()
    for x in txs:
        if not x.get("alive") or x.get("status") != "active":
            continue
        ul_lo = (x.get("uplink_low") or 0) / 1e6
        ul_hi = (x.get("uplink_high") or x.get("uplink_low") or 0) / 1e6
        dl_lo = (x.get("downlink_low") or 0) / 1e6
        dl_hi = (x.get("downlink_high") or x.get("downlink_low") or 0) / 1e6
        if not dl_lo and not ul_lo:
            continue
        svc = (x.get("service") or "Unknown").lower()
        in_ham = (not dl_lo or tx_ham(dl_lo)) and (not ul_lo or tx_ham(ul_lo))
        if svc != "amateur" and not (in_ham and (svc == "unknown" or any_service)):
            continue
        desc = " ".join((x.get("description") or "").replace("|", "/").split())[:60]
        typ = tx_type(x.get("type"), ul_lo)
        cls = tx_class(x.get("mode"), desc, dl_lo, ul_lo, typ)
        mode = tx_mode_label(x.get("mode"), x.get("baud"), desc, typ, ul_lo)
        key = (typ, round(ul_lo, 4), round(dl_lo, 4), mode)
        if key in seen:
            continue
        seen.add(key)
        rows.append((typ, ul_lo, ul_hi, dl_lo, dl_hi, mode, cls, 1 if x.get("invert") else 0,
                     int(x.get("baud") or 0), desc))
    return rows


def satnogs_rows(data):
    """{name: [rows]} for the listed satellites (by NORAD) from the SatNOGS transmitters JSON."""
    by_norad = {}
    for x in data:
        for k in (x.get("norad_cat_id"), x.get("norad_follow_id")):
            if k:
                by_norad.setdefault(int(k), []).append(x)
    order = {"TRANSPONDER": 0, "REPEATER": 1, "DOWNLINK": 2}
    prio = {"SSB": 0, "FM": 1, "APRS": 2, "SSTV": 3, "SSDV": 4, "DATV": 5, "CW": 6, "DATA": 7}
    out = {}
    for s in satellites.SATELLITES:
        n, cat = s[0], s[1]
        txs = by_norad.get(int(cat), [])
        rows = sat_rows_of(txs, False) or sat_rows_of(txs, True)
        have = {(r[0], round(r[3], 3)) for r in rows}
        rows += [r for r in TX_EXTRA.get(n.upper(), []) if (r[0], round(r[3], 3)) not in have]
        rows.sort(key=lambda r: (order.get(r[0], 3), prio.get(r[6], 9), r[3] or r[1]))
        out[n] = rows
    return out


def user_tx_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache")
    return os.path.join(base, "Pd4Pdx_Desktop", "sat_tx.conf")


def write_tx(path, rows_by_name, source):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Pd4Pdx Desktop - satellite transmitters (%s)\n" % source)
        f.write("# NAME|TYPE|UL_LO|UL_HI|DL_LO|DL_HI|MODE|CLASS|INV|BAUD|DESCRIPTION  (MHz, 0 = none)\n")
        for n in rows_by_name:
            for r in rows_by_name[n]:
                f.write("%s|%s|%.4f|%.4f|%.4f|%.4f|%s|%s|%d|%d|%s\n" % ((n,) + tuple(r)))
    os.replace(tmp, path)


def read_tx(path=None):
    """{NAME: [rows]}: the user file (updated) if there is one, else the bundled one. v0.58.1: satellites added to
    the list after the user file was written take their rows from the bundled file."""
    if path is None:
        if os.path.exists(user_tx_path()):
            out = _read_tx_file(user_tx_path())
            for k, v in _read_tx_file(BUNDLED_TX).items():
                out.setdefault(k, v)
            return out
        path = BUNDLED_TX
    return _read_tx_file(path)


def _read_tx_file(path):
    out = {}
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return out
    for line in lines:
        if line.startswith("#") or "|" not in line:
            continue
        p = line.split("|")
        if len(p) < 11:
            continue
        try:
            r = (_IT.get(p[1], p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5]), _IT.get(p[6], p[6]),
                 _IT.get(p[7], p[7]), int(p[8]), int(p[9]), "|".join(p[10:]))
        except ValueError:
            continue
        out.setdefault(p[0].strip().upper(), []).append(r)
    return out


def update_tx(path=None, get=None):
    """Transmitters from SatNOGS DB into the user file; returns the number of rows. Raises without an answer."""
    get = get or satellites.fetch
    data = json.loads(get(URL_SATNOGS_TX))
    rows = satnogs_rows(data)
    n = sum(len(v) for v in rows.values())
    if n < 20:
        raise IOError("SatNOGS answer too short")
    write_tx(path or user_tx_path(), rows, "SatNOGS DB %s UTC + Pd4Pdx additions" %
             datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M"))
    return n


def tx_tags(rows):
    """(classes, bands) of a satellite's transmitters, for the filters."""
    cls, bands = [], []
    for r in rows:
        if r[6] not in cls:
            cls.append(r[6])
        for f in (r[1], r[3]):
            b = tx_band(f)
            if b and b not in bands:
                bands.append(b)
    return [c for c in TX_CLASSES if c in cls], bands


def centre(lo, hi):
    return (lo + hi) / 2 if hi and hi != lo else lo


def demod_of(row):
    """Demodulator of the monitor for a transmitter row: FM / USB / LSB / CW."""
    cls, mode = row[6], (row[5] or "").upper()
    if cls in ("FM", "SSTV", "APRS") or mode.startswith("FM") or "AFSK" in mode:
        return "FM"
    if cls == "CW" or mode == "CW":
        return "CW"
    if "LSB" in mode:
        return "LSB"
    return "USB"


# --- position and passes -------------------------------------------------------------------------------------------
def utcnow():
    return datetime.datetime.utcnow().replace(microsecond=0)


def loc_to_ll(loc):
    """Centre of a 4 or 6 character Maidenhead locator (as the Pd4Pdx)."""
    s = (loc or "").strip().upper()
    if len(s) not in (4, 6) or not (s[:2].isalpha() and s[2:4].isdigit()):
        raise ValueError("locator " + str(loc))
    a, b = ord(s[0]) - 65, ord(s[1]) - 65
    c, d = int(s[2]), int(s[3])
    if len(s) == 6:
        e, f = ord(s[4]) - 65, ord(s[5]) - 65
        return -90.0 + b * 10 + d + f * (2.5 / 60) + 1.25 / 60, -180.0 + a * 20 + c * 2 + e * (5.0 / 60) + 2.5 / 60
    return -90.0 + b * 10 + d + 0.5, -180.0 + a * 20 + c * 2 + 1.0


def observer(lat, lon, alt=0.0, when=None):
    o = ephem.Observer()
    o.lat, o.lon = str(lat), str(lon)
    o.elevation = alt
    o.pressure = 0              # geometric elevation (antenna pointing, no refraction)
    o.horizon = "0"
    o.date = when or utcnow()
    return o


def body(name, tle=None):
    """ephem body of a listed satellite (None without elements)."""
    s = satellites.by_name(name)
    if s is None:
        return None
    tle = satellites.read_tle() if tle is None else tle
    if s[1] not in tle:
        return None
    nm, l1, l2 = tle[s[1]]
    return ephem.readtle(nm, l1, l2)


def state(sat, obs, when=None, dl_mhz=0.0, ul_mhz=0.0):
    """az, el (degrees), range km, range rate km/s, Doppler of the downlink and of the uplink (Hz, to add)."""
    obs.date = when or utcnow()
    sat.compute(obs)
    rv = sat.range_velocity
    return {"az": math.degrees(sat.az), "el": math.degrees(sat.alt), "range_km": sat.range / 1000.0,
            "rate_kms": rv / 1000.0, "dl_doppler_hz": -rv / C * dl_mhz * 1e6 if dl_mhz else 0.0,
            "ul_doppler_hz": rv / C * ul_mhz * 1e6 if ul_mhz else 0.0,
            "sublat": math.degrees(sat.sublat), "sublon": math.degrees(sat.sublong),
            "alt_km": sat.elevation / 1000.0, "eclipsed": bool(sat.eclipsed)}


def _alt(sat, obs, t):
    obs.date = t
    sat.compute(obs)
    return sat.alt


def _refine(sat, obs, t0, t1, rising):
    for _ in range(40):
        tm = (t0 + t1) / 2
        if (_alt(sat, obs, tm) > 0) == rising:
            t1 = tm
        else:
            t0 = tm
        if (t1 - t0) * 86400 < 0.5:
            break
    return ephem.Date((t0 + t1) / 2)


def passes(sat, obs, start=None, hours=24, n=5):
    """[(aos, tca, maxel, los, az_aos, az_los)] as datetime UTC; the first can be the one in progress."""
    step = 30.0 / 86400
    t = ephem.Date(start or utcnow())
    end = t + hours / 24.0
    up = _alt(sat, obs, t) > 0
    aos, out = None, []
    if up:
        tb = t
        while tb > t - 2 / 24.0 and _alt(sat, obs, tb - step) > 0:
            tb -= step
        aos = _refine(sat, obs, tb - step, tb, True)
    while t < end and len(out) < n:
        t2 = t + step
        u2 = _alt(sat, obs, t2) > 0
        if not up and u2:
            aos = _refine(sat, obs, t, t2, True)
        elif up and not u2 and aos is not None:
            los = _refine(sat, obs, t, t2, False)
            best, bt, tt = -1.0, aos, aos
            while tt <= los:
                a = _alt(sat, obs, tt)
                if a > best:
                    best, bt = a, tt
                tt += 10.0 / 86400
            azs = []
            for when in (aos, los):
                obs.date = when
                sat.compute(obs)
                azs.append(math.degrees(sat.az))
            out.append((ephem.Date(aos).datetime(), ephem.Date(bt).datetime(), math.degrees(best),
                        ephem.Date(los).datetime(), azs[0], azs[1]))
            aos = None
        t, up = t2, u2
    return out


# --- signal following (the Spectrum HD v0.9.3 TRACK_WIN algorithm) ------------------------------------------------
LOCK_DB, LOST_DB, FOLLOW_GAIN = 6.0, 4.0, 0.3


def window_hz(cls, doppler_known):
    """Half width of the search window: +-6 kHz FM / +-3 kHz SSB-CW with Doppler; without it the Doppler range."""
    if doppler_known:
        return 6000.0 if cls in ("FM", "SSTV", "APRS") else 3000.0
    return 12000.0


def peak_in_window(spec_db, rate, offset_hz, half_hz):
    """(peak offset Hz, S/N dB) of the strongest bin within offset +- half (spectrum fftshifted, 0 Hz in the middle)."""
    n = len(spec_db)
    if n < 8:
        return offset_hz, 0.0
    f = (np.arange(n) - n // 2) * rate / n
    sel = np.where(np.abs(f - offset_hz) <= half_hz)[0]
    if len(sel) < 3:
        return offset_hz, 0.0
    floor = float(np.median(spec_db))
    i = sel[int(np.argmax(spec_db[sel]))]
    y0, y1, y2 = spec_db[max(i - 1, 0)], spec_db[i], spec_db[min(i + 1, n - 1)]
    den = y0 - 2 * y1 + y2
    d = 0.5 * (y0 - y2) / den if den < 0 else 0.0
    return float(f[i] + d * rate / n), float(y1 - floor)


class Follower:
    """Cursor that follows the signal in the window around the predicted frequency (lock >= 6 dB, lost < 4 dB)."""

    def __init__(self):
        self.locked = False
        self.offset = 0.0         # Hz of the cursor from the predicted frequency
        self.snr = 0.0
        self.peak = 0.0

    def reset(self):
        self.locked, self.offset = False, 0.0

    def step(self, spec_db, rate, half_hz, follow=True, centre_hz=0.0):
        """spec_db: spectrum around the predicted frequency at centre_hz of the spectrum. Returns the cursor offset."""
        pk, snr = peak_in_window(spec_db, rate, centre_hz, half_hz)
        self.peak, self.snr = pk - centre_hz, snr
        if snr >= LOCK_DB:
            self.locked = True
        elif snr < LOST_DB:
            self.locked = False
        if not follow:
            self.offset = 0.0
        elif self.locked:
            self.offset += FOLLOW_GAIN * (self.peak - self.offset)
        else:
            self.offset = 0.0
        return self.offset


def spectrum_db(iq, nfft=2048):
    """Averaged power spectrum (dB, fftshifted) of complex samples."""
    x = np.asarray(iq, np.complex64)
    if len(x) < nfft:
        nfft = max(64, 1 << int(math.log2(max(len(x), 64))))
        if len(x) < nfft:
            return np.zeros(0)
    k = len(x) // nfft
    w = np.hanning(nfft).astype(np.float32)
    p = np.zeros(nfft)
    for j in range(k):
        p += np.abs(np.fft.fft(x[j * nfft:(j + 1) * nfft] * w)) ** 2
    return 10 * np.log10(np.fft.fftshift(p / k) + 1e-20)


# --- SSTV AUTO plan -----------------------------------------------------------------------------------------------
LEAD_S, END_AFTER_LOS_S = 180, 20


def sstv_transmitters(txs=None):
    """{name: (dl MHz, label)} for the satellites with an SSTV transmitter (first SSTV row)."""
    txs = read_tx() if txs is None else txs
    out = {}
    for s in satellites.SATELLITES:
        for r in txs.get(s[0].upper(), []):
            if r[6] == "SSTV" and r[3]:
                out[s[0]] = (centre(r[3], r[4]), tx_label(r[0], r[6], r[7]))
                break
        else:
            if s[3] == "SSTV" and s[5]:
                out[s[0]] = (satellites.SSTV_DL.get(s[0], s[5]), "SSTV")
    return out


def sstv_plan(obs, now=None, hours=12, min_el=15.0, skip=(), tle=None, txs=None):
    """Upcoming SSTV passes [(aos, los, maxel, name, dl)] sorted by AOS: max EL >= min_el, LOS > 120 s away,
    passes in `skip` ((name, aos) already done or given up) left out."""
    now = now or utcnow()
    tle = satellites.read_tle() if tle is None else tle
    out = []
    for name, (dl, _label) in sstv_transmitters(txs).items():
        b = body(name, tle)
        if b is None:
            continue
        try:
            for aos, _tca, maxel, los, _a, _b in passes(b, obs, now, hours, 6):
                if maxel >= min_el and (los - now).total_seconds() > 120 and (name, aos.replace(microsecond=0)) \
                        not in skip:
                    out.append((aos.replace(microsecond=0), los.replace(microsecond=0), maxel, name, dl))
        except (ValueError, RuntimeError):
            continue
    out.sort()
    return out
