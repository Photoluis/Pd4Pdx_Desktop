"""Packet telemetry sources and chain (v0.40.0): AX.25 satellites of the transmitter list (AFSK 1200, G3RUH 9600 /
4800 / 2400) and terrestrial APRS / packet (tropo) on a free frequency. Heard stations with distance and azimuth
from the own locator, CSV log. No Qt. Receive only."""
import csv
import json
import datetime
import os
import time

import numpy as np

import ax25

BASE = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Pd4Pdx_Desktop", "packet")
DIR = os.environ.get("PD4PDX_PACKET_DIR", BASE)

TERRESTRIAL = "APRS / PACKET"                        # pseudo satellite name of the terrestrial (tropo) group
TERRESTRIAL_CH = (                                   # (label, MHz, mode)
    ("APRS 144.800 · IARU R1 (Europe, Africa)", 144.800, "AFSK 1200"),
    ("APRS 144.390 · Americas", 144.390, "AFSK 1200"),
    ("APRS 145.175 · Australia", 145.175, "AFSK 1200"),
    ("APRS 145.825 · ISS and satellites", 145.825, "AFSK 1200"),
    ("APRS 432.500 · 70 cm", 432.500, "AFSK 1200"),
    ("Packet 1200 AFSK · free frequency", 144.800, "AFSK 1200"),
    ("Packet 9600 G3RUH · free frequency", 432.500, "G3RUH 9600"),
)
SKIP = ("USP", "AX.100", "GENESIS", "OQPSK", "OFDM", "BPSK", "QPSK", "SSTV", "SSDV")


def packet_mode(row):
    """Transmitter row of sat_track.read_tx -> AX.25 mode of ax25.MODES, or None."""
    mode, baud = (row[5] or "").upper(), int(row[8] or 0)
    if any(k in mode for k in SKIP):
        return None
    if "AFSK" in mode and baud in (0, 1200):
        return "AFSK 1200"
    if any(k in mode for k in ("FSK", "GMSK", "GFSK", "MSK")) and baud in (9600, 4800, 2400):
        return f"G3RUH {baud}"
    return None


def sources(txs):
    """{satellite: [(label, mode, dl MHz)]} for the AX.25 transmitters of the list (downlinks / repeaters)."""
    out = {}
    for name, rows in sorted(txs.items()):
        for r in rows:
            m = packet_mode(r)
            dl = (r[3] + r[4]) / 2 if r[4] else r[3]
            if m is None or dl <= 0:
                continue
            label = f"{m} · {dl:.3f} MHz · {r[9][:40]}".rstrip(" ·")
            if all(abs(x[2] - dl) > 1e-4 or x[1] != m for x in out.get(name, [])):
                out.setdefault(name, []).append((label, m, dl))
    return out


class PacketChain:
    """IQ of the RX DSP MONITOR channel (complex at fs) or FM audio -> frame dicts for the telemetry page."""

    def __init__(self, fs, mode, write=True, src="SDR", freq=0.0):
        self.fs, self.mode, self.src, self.freq = float(fs), mode, src, freq
        self.rx = ax25.PacketRx(self.fs, mode)
        self.prev = np.complex64(0)
        self.level = 0.0
        self.write = write
        self.sink = None                                  # tlm_panel looks for sink.files (UmKA pictures): none

    def push_iq(self, iq):
        iq = np.asarray(iq, np.complex64)
        if len(iq) == 0:
            return []
        z = np.concatenate([[self.prev], iq])
        self.prev = iq[-1]
        self.level = float(10 * np.log10(np.mean(np.abs(iq) ** 2) + 1e-20))
        return self.push_audio(np.angle(z[1:] * np.conj(z[:-1])).astype(np.float32))

    def push_audio(self, a):
        out = []
        for r in self.rx.push(np.asarray(a, np.float32)):
            ap = r.get("aprs") or {}
            fr = {"RX_UTC": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), "AX25": r,
                  "MSG": [ap.get("kind", "AX.25") if ap else "AX.25"], "FRAME_LEN": len(r["raw"]) + 2,
                  "RS_FIXED": r["fixed"]}
            out.append(fr)
            if self.write:
                self.log(fr)
        return out

    def log(self, fr):
        r = fr["AX25"]
        path = os.path.join(DIR, "packets_%s.csv" % fr["RX_UTC"][:10].replace("-", ""))
        try:
            os.makedirs(DIR, exist_ok=True)
            new = not os.path.exists(path)
            with open(path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["utc", "source", "mhz", "mode", "from", "to", "path", "text", "raw_hex"])
                w.writerow([fr["RX_UTC"], self.src, f"{self.freq:.4f}", self.mode, r["src"], r["dest"],
                            ",".join(r["path"]), r["text"], r["raw"].hex()])
        except OSError:
            pass


class Stations:
    """Heard stations: call -> dict(last, n, lat, lon, km, az, kind, comment, symbol, tlm, bits, text, via)."""

    def __init__(self, my_ll=None):
        self.my_ll = my_ll
        self.by = {}
        self.n_pos = self.n_msg = self.n_tlm = 0

    def add(self, r, t=None):
        t = time.time() if t is None else t
        ap = r.get("aprs") or {}
        src = ap.get("name") if ap.get("kind") in ("object", "item") and ap.get("name") else r["src"]
        s = self.by.setdefault(src, {"call": src, "n": 0, "first": t})
        s["n"] += 1
        s["last"] = t
        s["via"] = ",".join(p for p in r["path"] if p.endswith("*")) or "direct"
        s["digis"] = [p.rstrip("*") for p in r["path"] if p.endswith("*")]      # v0.59.0: digipeaters used
        s["kind"] = ap.get("kind", "AX.25")
        if ap.get("lat") is not None and ap.get("lon") is not None:
            s["lat"], s["lon"] = ap["lat"], ap["lon"]
            s["symbol"] = ap.get("symbol", "")
            self.n_pos += 1
            if self.my_ll is not None:
                s["km"], s["az"] = ax25.distance(self.my_ll[0], self.my_ll[1], s["lat"], s["lon"])
            self.track(s, t)
        for k in ("speed_kmh", "course", "alt_m", "wx"):          # v0.59.0
            if ap.get(k) is not None:
                s[k] = ap[k]
            elif k in ("speed_kmh", "course") and ap.get("lat") is not None:
                s.pop(k, None)
        if ap.get("radio"):                             # v0.42.0: Mic-E radio type code
            s["radio"] = ap["radio"]
        if ap.get("comment"):
            s["comment"] = ap["comment"]
        if ap.get("kind") == "message":
            self.n_msg += 1
            s["comment"] = f"→ {ap.get('to', '')}: {ap.get('text', '')}"
        elif ap.get("kind") == "status":
            s["comment"] = ap.get("text", "")
        elif ap.get("kind") == "telemetry":
            self.n_tlm += 1
            s["tlm"], s["bits"], s["seq"] = ap.get("values", []), ap.get("bits", ""), ap.get("seq", "")
        elif not ap:
            s["text"] = r["text"]
            s["fields"] = fields(r["text"])
        return s

    TRACK_MAX = 300                                       # v0.59.0: points kept per station
    TRACK_MIN_M = 25                                      # a new point only after 25 m (or 10 min)

    def track(self, s, t):
        """v0.59.0: position history (t, lat, lon) of a station, as the tracks of aprs.fi."""
        tr = s.setdefault("track", [])
        if tr:
            t0, la, lo = tr[-1]
            km, _az = ax25.distance(la, lo, s["lat"], s["lon"])
            if km * 1000 < self.TRACK_MIN_M and t - t0 < 600:
                return
        tr.append([t, round(s["lat"], 6), round(s["lon"], 6)])
        cut = t - self.KEEP_S
        while tr and (len(tr) > self.TRACK_MAX or tr[0][0] < cut):
            tr.pop(0)

    def position_of(self, call):
        """(lat, lon) of a call heard with a position (exact, then without SSID), for the digipeater paths."""
        s = self.by.get(call)
        if s is None and "-" not in call:
            for k, v in self.by.items():
                if k.partition("-")[0] == call and v.get("lat") is not None:
                    s = v
                    break
        if s is not None and s.get("lat") is not None:
            return s["lat"], s["lon"]
        return None

    def recent(self, n=200):
        return sorted(self.by.values(), key=lambda s: -s["last"])[:n]

    KEEP_S = 48 * 3600                                    # v0.51.0: stations kept between sessions (48 h)

    def save(self, path=None):
        path = path or os.path.join(DIR, "stations.json")
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            keep = {k: {a: b for a, b in v.items() if isinstance(b, (str, int, float, list, dict, type(None)))}
                    for k, v in self.by.items()}
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(keep, f)
            os.replace(tmp, path)
        except OSError:
            pass

    def load(self, path=None, now=None):
        path = path or os.path.join(DIR, "stations.json")
        now = time.time() if now is None else now
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        for k, v in data.items():
            if isinstance(v, dict) and now - float(v.get("last", 0)) <= self.KEEP_S:
                if self.my_ll is not None and v.get("lat") is not None:
                    v["km"], v["az"] = ax25.distance(self.my_ll[0], self.my_ll[1], v["lat"], v["lon"])
                self.by[k] = v


def fields(text):
    """Telemetry text of a satellite beacon -> [(label, value)]: 'K=V' pairs, else 'TAG,v1,v2,...' lists."""
    if not text or text.startswith("HEX "):
        return []
    out = []
    pairs = [p.strip() for p in text.replace(";", ",").replace(" ", ",").split(",") if p.strip()]
    if sum("=" in p or ":" in p for p in pairs) >= 2:
        for p in pairs:
            k, sep, v = p.replace(":", "=", 1).partition("=")
            if sep:
                out.append((k.strip(), v.strip()))
        return out
    if len(pairs) >= 3:
        tag = pairs[0] if not _isnum(pairs[0]) else "V"
        vals = pairs[1:] if tag != "V" else pairs
        for i, v in enumerate(vals[:24]):
            out.append((f"{tag}{i + 1}", v))
    return out


def _isnum(s):
    try:
        float(s)
        return True
    except ValueError:
        return False
