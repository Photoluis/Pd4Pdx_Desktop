"""AX.25 packet reception (v0.40.0): AFSK 1200 (Bell 202, APRS on 144.800 / 145.825...) and G3RUH FSK / GFSK / GMSK
9600 / 4800 (satellite telemetry), HDLC framing, CRC-16 X.25, address field and APRS reader. Own code (numpy).

Chain: FM discriminator samples -> AfskSoft (1200 / 2200 Hz tone energies) or directly the discriminator (9600) ->
usp.GmskBits (clock recovery, soft bits) -> hard bits -> [G3RUH descrambler x^17 + x^12 + 1] -> NRZI decode ->
Hdlc (flags, bit unstuffing, FCS; a frame with a bad FCS whose address field looks valid is tried with every single
bit flipped). Receive only. The encoders at the end are for the tests (and nothing transmits them)."""
import math
import re

import numpy as np

import usp

# --- CRC-16 X.25 (HDLC FCS) ---------------------------------------------------------------------------------------
_CRC = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0x8408 if _c & 1 else _c >> 1
    _CRC.append(_c)


def crc_x25(data):
    c = 0xFFFF
    for b in data:
        c = (c >> 8) ^ _CRC[(c ^ b) & 0xFF]
    return c ^ 0xFFFF


def fcs_ok(frame):
    return len(frame) >= 3 and crc_x25(frame[:-2]) == (frame[-2] | frame[-1] << 8)


# --- address field -----------------------------------------------------------------------------------------------
def call_of(b7):
    """7 address bytes -> 'CALL-SSID' (SSID 0 omitted)."""
    c = "".join(chr(x >> 1) for x in b7[:6]).strip()
    ssid = (b7[6] >> 1) & 15
    return f"{c}-{ssid}" if ssid else c


def address_ok(frame):
    """Address field plausible: 2..10 calls of upper-case letters / digits / spaces, end bit where it belongs."""
    if len(frame) < 16:
        return False
    for i in range(10):
        a = frame[7 * i:7 * i + 7]
        if len(a) < 7:
            return False
        for x in a[:6]:
            ch = x >> 1
            if x & 1 or not (48 <= ch <= 57 or 65 <= ch <= 90 or ch == 32):
                return False
        if a[6] & 1:
            return i >= 1
    return False


def parse(frame):
    """Frame without FCS -> dict: dest, src, path (digipeaters, '*' = repeated), ctrl, pid, info (bytes), text."""
    calls, i = [], 0
    while i + 7 <= len(frame):
        a = frame[i:i + 7]
        calls.append((call_of(a), bool(a[6] & 0x80)))
        i += 7
        if a[6] & 1:
            break
    if len(calls) < 2:
        return None
    r = {"dest": calls[0][0], "src": calls[1][0],
         "path": [c + ("*" if h else "") for c, h in calls[2:]], "ctrl": None, "pid": None, "info": b""}
    if i < len(frame):
        r["ctrl"] = frame[i]
        i += 1
        if (r["ctrl"] & 1) == 0 or (r["ctrl"] & 0xEF) == 0x03:        # I frame or UI frame: PID + information
            if i < len(frame):
                r["pid"] = frame[i]
                i += 1
            r["info"] = bytes(frame[i:])
    r["text"] = printable(r["info"])
    return r


def printable(b):
    """Text if the information field is mostly printable ASCII, else hex."""
    if not b:
        return ""
    ok = sum(1 for x in b if 32 <= x < 127 or x in (9, 10, 13))
    if ok >= 0.85 * len(b):
        return "".join(chr(x) if 32 <= x < 127 else " " for x in b).rstrip()
    return "HEX " + b.hex(" ")


def header(r):
    p = ("," + ",".join(r["path"])) if r["path"] else ""
    return f"{r['src']}>{r['dest']}{p}"


# --- HDLC --------------------------------------------------------------------------------------------------------
class Hdlc:
    """Hard bits (after NRZI decoding) -> frames (bytes with FCS checked, FCS removed). `fixed` of the last frame."""
    MIN, MAX = 17, 400                                    # bytes with FCS (2 addresses + ctrl + FCS = 17)

    def __init__(self):
        self.reg = 0                                      # last 8 bits, newest in bit 7
        self.raw = []                                     # bits since the last flag
        self.n_bad = 0
        self.n_fixed = 0

    def push(self, bits):
        out = []
        raw = self.raw
        reg = self.reg
        for b in bits:
            b = int(b) & 1
            reg = (reg >> 1) | (b << 7)
            raw.append(b)
            if reg == 0x7E:                               # flag 01111110 (sent LSB first, symmetrical)
                fr = self.close(raw[:-8])
                if fr is not None:
                    out.append(fr)
                raw = []
            elif reg == 0xFE or reg == 0xFF:              # 7 ones: abort / idle
                raw = []
            if len(raw) > (self.MAX + 2) * 9:
                raw = []
        self.raw, self.reg = raw, reg
        return out

    def close(self, bits):
        if len(bits) < self.MIN * 8:
            return None
        data, ones = [], 0
        for b in bits:                                    # unstuff: drop the 0 after five 1s
            if ones == 5:
                ones = 0
                if b == 0:
                    continue
                return None                               # six 1s inside a frame
            data.append(b)
            ones = ones + 1 if b else 0
        if len(data) % 8 or not (self.MIN <= len(data) // 8 <= self.MAX):
            return None
        arr = np.packbits(np.array(data, np.uint8).reshape(-1, 8)[:, ::-1], axis=1).ravel()
        fr = bytearray(arr.tobytes())
        if fcs_ok(fr):
            return {"frame": bytes(fr[:-2]), "fixed": 0}
        if not address_ok(fr) or len(fr) > 330:
            self.n_bad += 1
            return None
        for k in range(len(fr) * 8):                      # one wrong bit (a common weak-signal error)
            fr[k >> 3] ^= 1 << (k & 7)
            if fcs_ok(fr):
                self.n_fixed += 1
                return {"frame": bytes(fr[:-2]), "fixed": 1}
            fr[k >> 3] ^= 1 << (k & 7)
        self.n_bad += 1
        return None


def nrzi_decode(bits, prev=0):
    """NRZI: no change = 1, change = 0. Returns (data bits, last line bit)."""
    b = np.asarray(bits, np.uint8)
    if len(b) == 0:
        return b, prev
    p = np.concatenate([[prev], b[:-1]]).astype(np.uint8)
    return (1 - (b ^ p)).astype(np.uint8), int(b[-1])


class G3ruhDescrambler:
    """Self-synchronising descrambler x^17 + x^12 + 1: out[n] = in[n] ^ in[n-12] ^ in[n-17]."""

    def __init__(self):
        self.hist = np.zeros(17, np.uint8)

    def push(self, bits):
        b = np.asarray(bits, np.uint8)
        x = np.concatenate([self.hist, b])
        out = x[17:] ^ x[5:-12] ^ x[:-17]
        self.hist = x[-17:]
        return out


# --- AFSK 1200 ---------------------------------------------------------------------------------------------------
class AfskSoft:
    """Audio (or FM discriminator) at fs -> mark/space soft signal at fs: (|1200| - |2200|) / (|1200| + |2200|) on a
    window of one bit. Ratio = independent of level and of the de-emphasis tilt between the two tones."""

    def __init__(self, fs, mark=1200.0, space=2200.0, baud=1200.0):
        self.fs = float(fs)
        self.n = max(2, int(round(fs / baud)))
        self.w = (2 * np.pi * mark / fs, 2 * np.pi * space / fs)
        self.ph = [0.0, 0.0]
        self.tail = [np.zeros(self.n - 1, np.complex64), np.zeros(self.n - 1, np.complex64)]

    def push(self, x):
        x = np.asarray(x, np.float32)
        if len(x) == 0:
            return np.zeros(0, np.float32)
        x = x - float(x.mean())
        mags = []
        k = np.arange(len(x))
        for j in range(2):
            z = (x * np.exp(-1j * (self.ph[j] + self.w[j] * k))).astype(np.complex64)
            self.ph[j] = (self.ph[j] + self.w[j] * len(x)) % (2 * np.pi)
            y = np.concatenate([self.tail[j], z])
            self.tail[j] = y[len(y) - (self.n - 1):]
            c = np.concatenate([[0], np.cumsum(y)])
            mags.append(np.abs(c[self.n:] - c[:-self.n]))
        m1, m2 = mags
        return ((m1 - m2) / (m1 + m2 + 1e-9)).astype(np.float32)


class ZcSlicer:
    """Bit clock for packets (bursts): low-pass, decimation to ~8 samples per bit, then a digital PLL nudged at each
    zero crossing of the soft signal (transition = bit boundary), sampling at mid-bit. Re-acquires within a few
    flags of every packet, unlike a block clock. `gain` = fraction of the phase error taken at each crossing."""

    def __init__(self, fs, baud, cut=0.75, gain=0.35, track_dc=False):
        self.baud = float(baud)
        self.dec = max(1, int(fs / (8 * baud)))
        self.fs2 = fs / self.dec
        self.h = usp.lowpass(cut * baud, fs, taps=int(4 * fs / baud) | 1)
        self.zi = np.zeros(len(self.h) - 1, np.float32)
        self.k = 0                                        # decimation phase carried between blocks
        self.step = baud / self.fs2                       # bit phase per sample
        self.ph = 0.0
        self.prev = 0.0
        self.gain = gain
        self.track_dc = track_dc
        self.dc = 0.0

    def push(self, x):
        x = np.asarray(x, np.float32)
        if len(x) == 0:
            return np.zeros(0, np.float32)
        y = np.concatenate([self.zi, x])
        f = np.convolve(y, self.h, mode="valid").astype(np.float32)
        self.zi = y[len(y) - (len(self.h) - 1):]
        f = f[self.k::self.dec]
        self.k = (self.k - len(x)) % self.dec
        if self.track_dc and len(f):
            self.dc += (float(np.median(f)) - self.dc) * min(1.0, len(f) / (self.fs2 * 0.3))
            f = f - self.dc
        out = []
        ph, prev, step, g = self.ph, self.prev, self.step, self.gain
        for v in f.tolist():
            if (v > 0) != (prev > 0):                     # crossing: the bit boundary should be at phase 0 / 1
                e = ph if ph < 0.5 else ph - 1.0
                ph -= g * e
            last = ph
            ph += step
            if last < 0.5 <= ph:                          # mid-bit
                out.append(v)
            if ph >= 1.0:
                ph -= 1.0
            prev = v
        self.ph, self.prev = ph, prev
        return np.array(out, np.float32)


# --- receiver chain ----------------------------------------------------------------------------------------------
MODES = {                                                # name -> (baud, afsk, g3ruh scrambler)
    "AFSK 1200": (1200, True, False),
    "G3RUH 9600": (9600, False, True),
    "G3RUH 4800": (4800, False, True),
    "G3RUH 2400": (2400, False, True),
    "FSK 1200": (1200, False, False),
}


VARIANTS = {          # (low-pass x baud, PLL gain or None = block clock of usp.GmskBits, AFSK window in bits)
    True: ((0.75, 0.35, 1.0), (0.5, 0.15, 1.0), (1.0, 0.6, 0.7)),             # chosen on real FO-126 passes
    False: ((0.6, None, 1.0), (0.8, None, 1.0), (0.8, 0.35, 1.0)),           # chosen on real LASARSAT passes
}


class _Branch:
    def __init__(self, fs, baud, afsk, scr, cut, gain, win):
        self.afsk = AfskSoft(fs, baud=baud / win) if afsk else None
        if gain is None:
            self.bits = usp.GmskBits(fs, baud)
            self.bits.h = usp.lowpass(cut * baud, fs)
            self.bits.zi = np.zeros(len(self.bits.h) - 1, np.float32)
        else:
            self.bits = ZcSlicer(fs, baud, cut=cut, gain=gain, track_dc=not afsk)
        self.desc = G3ruhDescrambler() if scr else None
        self.prev = 0
        self.hdlc = Hdlc()

    def push(self, x):
        if self.afsk is not None:
            x = self.afsk.push(x)
        soft = self.bits.push(x)
        if len(soft) == 0:
            return []
        hard = (soft > 0).astype(np.uint8)
        if self.desc is not None:
            hard = self.desc.push(hard)
        data, self.prev = nrzi_decode(hard, self.prev)
        return self.hdlc.push(data)


class PacketRx:
    """FM discriminator samples at fs -> AX.25 frames (parsed dicts with 'raw', 'fixed'). Three demodulators with
    different filters and clock loops run side by side (like the software TNCs); a frame found by several is given
    once. Both slicer polarities give the same NRZI data, so no polarity search."""

    def __init__(self, fs, mode="AFSK 1200"):
        self.fs = float(fs)
        self.mode = mode
        baud, afsk, scr = MODES[mode]
        self.branches = [_Branch(fs, baud, afsk, scr, *v) for v in VARIANTS[afsk]]
        self.recent = []                                  # raw frames of the last ~2 s (duplicates)
        self.t = 0.0
        self.n_frames = 0

    @property
    def hdlc(self):
        h = Hdlc()
        h.n_bad = sum(b.hdlc.n_bad for b in self.branches)
        h.n_fixed = sum(b.hdlc.n_fixed for b in self.branches)
        return h

    def push(self, disc):
        x = np.asarray(disc, np.float32)
        self.t += len(x) / self.fs
        self.recent = [(t, r) for t, r in self.recent if self.t - t < 3.0]
        out = []
        for br in self.branches:
            for f in br.push(x):
                if any(r == f["frame"] for _, r in self.recent):
                    continue
                self.recent.append((self.t, f["frame"]))
                r = parse(f["frame"])
                if r is None:
                    continue
                r["raw"], r["fixed"] = f["frame"], f["fixed"]
                if r["pid"] == 0xF0 and r["info"] and not r["text"].startswith("HEX "):
                    r["aprs"] = aprs(r)
                self.n_frames += 1
                out.append(r)
        return out


# --- APRS --------------------------------------------------------------------------------------------------------
def _b91(s):
    v = 0
    for ch in s:
        v = v * 91 + ord(ch) - 33
    return v


def _lat(s):
    """'4903.50N' (spaces = position ambiguity) -> degrees."""
    s = s.replace(" ", "0")
    v = int(s[0:2]) + float(s[2:7]) / 60
    return -v if s[7] in "Ss" else v


def _lon(s):
    s = s.replace(" ", "0")
    v = int(s[0:3]) + float(s[3:8]) / 60
    return -v if s[8] in "Ww" else v


def _position(p, r):
    """Uncompressed or compressed position at the start of p; fills r, returns the rest (comment)."""
    if len(p) >= 19 and p[0].isdigit() and p[7] in "NSns" and p[17] in "EWew":
        r["lat"], r["lon"] = _lat(p[0:8]), _lon(p[9:18])
        r["symbol"] = p[8] + p[18]
        return p[19:]
    if len(p) >= 13 and p[0] in "/\\ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij0123456789":
        try:
            r["lat"] = 90 - _b91(p[1:5]) / 380926.0
            r["lon"] = -180 + _b91(p[5:9]) / 190463.0
        except Exception:
            return p
        r["symbol"] = p[0] + p[9]
        r["compressed"] = True
        return p[13:]
    return p


def _mic_e(dest, info, r):
    d = dest.split("-")[0]
    if len(d) < 6 or len(info) < 9:
        return
    digs = []
    for ch in d[:6]:
        if ch.isdigit():
            digs.append(int(ch))
        elif "A" <= ch <= "J":
            digs.append(ord(ch) - 65)
        elif "P" <= ch <= "Y":
            digs.append(ord(ch) - 80)
        else:                                             # K, L, Z = ambiguity (space)
            digs.append(0)
    lat = digs[0] * 10 + digs[1] + (digs[2] * 10 + digs[3] + (digs[4] * 10 + digs[5]) / 100) / 60
    north = "P" <= d[3] <= "Z"
    lon_off = "P" <= d[4] <= "Z"
    west = "P" <= d[5] <= "Z"
    deg = info[1] - 28 + (100 if lon_off else 0)
    if 180 <= deg <= 189:
        deg -= 80
    elif 190 <= deg <= 199:
        deg -= 190
    mins = info[2] - 28
    if mins >= 60:
        mins -= 60
    lon = deg + (mins + (info[3] - 28) / 100) / 60
    sp, dc, se = info[4] - 28, info[5] - 28, info[6] - 28
    speed = sp * 10 + dc // 10
    if speed >= 800:
        speed -= 800
    course = (dc % 10) * 100 + se
    if course >= 400:
        course -= 400
    r.update(lat=lat if north else -lat, lon=-lon if west else lon, symbol=chr(info[8]) + chr(info[7]),
             speed_kmh=round(speed * 1.852), course=course, mic_e=True)
    rest = bytes(info[9:]).decode("latin-1", "replace")
    p0 = rest[:1] if rest[:1] in "`'>]" else ""          # radio type prefix comes before the altitude
    body = rest[len(p0):]
    m = re.match(r"^(...)\}", body)
    if m:
        try:
            r["alt_m"] = _b91(m.group(1)) - 10000
            body = body[m.end():]
        except Exception:
            pass
    rest, radio = mic_e_radio(p0 + body)
    if radio:
        r["radio"] = radio
    r["comment"] = rest.strip()


# Mic-E: the radio adds a type code around the comment (APRS 1.2 "Mic-E type codes", aprs.org/aprs12/mic-e-types):
# Kenwood = prefix '>' or ']' (+ optional last char), Yaesu and others = prefix '`' or "'" + 2-char suffix.
MIC_E_SUFFIX = {"_ ": "Yaesu VX-8", '_"': "Yaesu FTM-350", "_#": "Yaesu VX-8G", "_$": "Yaesu FT1D",
                "_%": "Yaesu FTM-400DR", "_)": "Yaesu FTM-100D", "_(": "Yaesu FT2D", "_0": "Yaesu FT3D",
                "_3": "Yaesu FT5D", "_1": "Yaesu FTM-300D", "_5": "Yaesu FTM-500D", "_4": "Yaesu FTM-200D",
                "|3": "Byonics TinyTrack3", "|4": "Byonics TinyTrack4", " X": "SainSonic AP510",
                "(5": "Anytone D578UV", "(8": "Anytone D878UV", ":4": "SCS P4dragon DR-7400",
                ":8": "SCS P4dragon DR-7800"}
MIC_E_KENWOOD = {">": ("Kenwood TH-D7A", {"=": "Kenwood TH-D72", "^": "Kenwood TH-D74", "&": "Kenwood TH-D75"}),
                 "]": ("Kenwood TM-D700", {"=": "Kenwood TM-D710"})}


def mic_e_radio(rest):
    """Mic-E comment -> (comment without the radio type code, radio name or '')."""
    if not rest:
        return rest, ""
    c0 = rest[0]
    if c0 in MIC_E_KENWOOD:
        name, last = MIC_E_KENWOOD[c0]
        body = rest[1:]
        if body and body[-1] in last:
            return body[:-1], last[body[-1]]
        return body, name
    if c0 in "`'":
        body = rest[1:]
        if len(body) >= 2 and body[-2:] in MIC_E_SUFFIX:
            return body[:-2], MIC_E_SUFFIX[body[-2:]]
        if len(body) >= 2 and body[-2] == "_":
            return body[:-2], "Yaesu"
        return body, ""
    return rest, ""


def aprs(frame):
    """APRS information field -> dict: type, lat, lon, symbol, comment, text, to, msg, tlm..."""
    info = frame["info"]
    if not info:
        return {}
    t = chr(info[0])
    s = info.decode("latin-1", "replace")
    r = {"type": t}
    try:
        if t in "`'\x1c\x1d":
            r["kind"] = "Mic-E"
            _mic_e(frame["dest"], info, r)
        elif t in "!=":
            r["kind"] = "position"
            r["comment"] = _position(s[1:], r).strip()
        elif t in "/@":
            r["kind"] = "position"
            r["time"] = s[1:8]
            r["comment"] = _position(s[8:], r).strip()
        elif t == ";" and len(s) >= 18:
            r["kind"] = "object"
            r["name"] = s[1:10].strip()
            r["alive"] = s[10] == "*"
            r["time"] = s[11:18]
            r["comment"] = _position(s[18:], r).strip()
        elif t == ")":
            r["kind"] = "item"
            m = re.match(r"\)([^!_]{3,9})([!_])", s)
            if m:
                r["name"] = m.group(1).strip()
                r["comment"] = _position(s[m.end():], r).strip()
        elif t == ":" and len(s) >= 11 and s[10] == ":":
            r["kind"] = "message"
            r["to"] = s[1:10].strip()
            body = s[11:]
            if "{" in body:
                body, r["msg_id"] = body.rsplit("{", 1)
            r["text"] = body
        elif t == ">":
            r["kind"] = "status"
            r["text"] = s[1:].strip()
        elif s.startswith("T#"):
            r["kind"] = "telemetry"
            p = s[2:].split(",")
            r["seq"] = p[0]
            r["values"] = [float(v) for v in p[1:6] if re.match(r"^-?\d+(\.\d+)?$", v.strip())]
            if len(p) > 6:
                r["bits"] = p[6][:8]
        elif t == "_":
            r["kind"] = "weather"
            r["text"] = s[1:]
        else:
            r["kind"] = "other"
            r["text"] = s
    except (ValueError, IndexError):
        r["kind"] = "error"
        r["text"] = s
    try:
        _extras(r)
    except (ValueError, IndexError):
        pass
    return r


# --- v0.59.0: course / speed, altitude and weather data (APRS 1.0.1 ch. 7 and 12) -----------------------------
_WX_LEN = {"c": 3, "s": 3, "g": 3, "t": 3, "r": 3, "p": 3, "P": 3, "h": 2, "b": 5, "L": 3, "l": 3}


def _num(v):
    v = v.strip()
    return float(v) if re.match(r"^-?\d+(\.\d+)?$", v) else None


def weather(s):
    """Weather fields 'c220s004g005t077r000p000P000h50b09900' -> (dict in metric units, rest of the text)."""
    raw, i = {}, 0
    while i < len(s) and s[i] in _WX_LEN:
        k, n = s[i], _WX_LEN[s[i]]
        field = s[i + 1:i + 1 + n]
        if len(field) < n or not re.match(r"^[-\d. ]+$", field):
            break
        raw[k] = _num(field)
        i += 1 + n
    wx = {}
    mph = 1.609344
    if raw.get("c") is not None:
        wx["wind_dir"] = raw["c"]
    if raw.get("s") is not None:
        wx["wind_kmh"] = round(raw["s"] * mph, 1)
    if raw.get("g") is not None:
        wx["gust_kmh"] = round(raw["g"] * mph, 1)
    if raw.get("t") is not None:
        wx["temp_c"] = round((raw["t"] - 32) * 5 / 9, 1)
    if raw.get("r") is not None:
        wx["rain1h_mm"] = round(raw["r"] * 0.254, 1)
    if raw.get("p") is not None:
        wx["rain24h_mm"] = round(raw["p"] * 0.254, 1)
    if raw.get("h") is not None:
        wx["hum"] = 100 if raw["h"] == 0 else int(raw["h"])
    if raw.get("b") is not None:
        wx["press_hpa"] = round(raw["b"] / 10, 1)
    return wx, s[i:]


def _extras(r):
    """Course/speed ('ccc/sss', knots), altitude ('/A=aaaaaa', feet) and weather of a position or a '_' report."""
    c = r.get("comment")
    if r.get("kind") == "weather":                        # positionless: _MMDDHHMM c... s... g... t...
        t = r.get("text", "")
        wx, rest = weather(t[8:] if re.match(r"^\d{8}", t) else t)
        if wx:
            r["wx"], r["comment"] = wx, rest.strip()
        return
    if not isinstance(c, str):
        return
    if str(r.get("symbol", ""))[1:2] == "_" and re.match(r"^[\d. ]{3}/[\d. ]{3}", c):   # weather station
        wx, rest = weather("c" + c[0:3] + "s" + c[4:7] + c[7:])
        if wx:
            r["wx"], c = wx, rest
    elif not r.get("mic_e"):
        m = re.match(r"^(\d{3})/(\d{3})", c)
        if m:
            crs, spd = int(m.group(1)), int(m.group(2))
            if crs <= 360:
                r["course"], r["speed_kmh"] = crs % 360, round(spd * 1.852)
                c = c[7:]
    m = re.search(r"/A=(-?\d{6})", c)
    if m:
        r["alt_m"] = round(int(m.group(1)) * 0.3048)
        c = c[:m.start()] + c[m.end():]
    r["comment"] = c.strip()


# APRS symbols (primary table '/', alternate '\\'): code -> (glyph, name). Only the common ones; others = a dot.
SYMBOLS = {"/>": ("🚗", "Car"), "/k": ("🚚", "Truck"), "/u": ("🚚", "Truck"), "/v": ("🚐", "Van"),
           "/j": ("🚙", "Jeep"), "/<": ("🏍", "Motorcycle"), "/b": ("🚲", "Bicycle"), "/[": ("🚶", "Person"),
           "/-": ("🏠", "House"), "/y": ("🏠", "House (Yagi)"), "/#": ("⭐", "Digipeater"),
           "\\#": ("⭐", "Digipeater"), "/&": ("◆", "Gateway"), "\\&": ("◆", "Gateway"), "/r": ("📡", "Repeater"),
           "/_": ("☁", "Weather station"), "\\_": ("☁", "Weather station"), "/O": ("🎈", "Balloon"),
           "/^": ("✈", "Aircraft"), "/'": ("✈", "Small aircraft"), "/X": ("🚁", "Helicopter"),
           "/Y": ("⛵", "Yacht"), "/s": ("🚢", "Ship"), "/R": ("🚐", "Camper"), "/a": ("🚑", "Ambulance"),
           "/f": ("🚒", "Fire truck"), "/U": ("🚌", "Bus"), "/=": ("🚆", "Train"), "/!": ("🚓", "Police"),
           "/`": ("📡", "Dish antenna"), "/n": ("📍", "Node"), "/l": ("💻", "Laptop"), "/$": ("☎", "Phone"),
           "/;": ("⛺", "Campground"), "/+": ("✚", "Red Cross"), "/h": ("🏥", "Hospital"), "/E": ("👁", "Eyeball"),
           "\\n": ("🔺", "Triangle"), "\\>": ("🚗", "Car"), "\\-": ("🏠", "House (HF)"), "/I": ("📶", "TCP/IP"),
           "\\S": ("🛰", "Satellite"), "/S": ("🚀", "Shuttle")}


def symbol_info(code):
    """(glyph, name) of an APRS symbol code like '/>'; overlay characters use the alternate table entry."""
    code = str(code or "")
    if len(code) < 2:
        return ("•", "")
    if code in SYMBOLS:
        return SYMBOLS[code]
    alt = "\\" + code[1]
    if code[0] not in "/\\" and alt in SYMBOLS:          # overlay (a letter or digit instead of '\\')
        return SYMBOLS[alt]
    return ("•", "")


def distance(lat1, lon1, lat2, lon2):
    """(km, azimuth degrees) on the great circle."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))
    az = math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                 math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) % 360
    return km, az


# --- encoders (tests only) ---------------------------------------------------------------------------------------
def enc_call(call, last=False, hbit=False):
    c, _, ssid = call.partition("-")
    b = [ord(ch) << 1 for ch in c.upper().ljust(6)[:6]]
    b.append(0x60 | ((int(ssid or 0) & 15) << 1) | (1 if last else 0) | (0x80 if hbit else 0))
    return bytes(b)


def ui_frame(src, dest, info, path=()):
    calls = [dest, src] + list(path)
    a = b"".join(enc_call(c, i == len(calls) - 1) for i, c in enumerate(calls))
    return a + b"\x03\xf0" + (info.encode("latin-1") if isinstance(info, str) else info)


def hdlc_bits(frame, flags=16):
    f = frame + bytes([crc_x25(frame) & 0xFF, crc_x25(frame) >> 8])
    out, ones = [], 0
    for byte in f:
        for k in range(8):
            b = (byte >> k) & 1
            out.append(b)
            ones = ones + 1 if b else 0
            if ones == 5:
                out.append(0)
                ones = 0
    flag = [0, 1, 1, 1, 1, 1, 1, 0]
    return np.array(flag * flags + out + flag * 4, np.uint8)


def nrzi_encode(bits, level=0):
    out = np.zeros(len(bits), np.uint8)
    for i, b in enumerate(bits):
        if not b:
            level ^= 1
        out[i] = level
    return out


def g3ruh_scramble(bits):
    reg = [0] * 17
    out = np.zeros(len(bits), np.uint8)
    for i, b in enumerate(bits):
        o = int(b) ^ reg[11] ^ reg[16]
        reg = [o] + reg[:-1]
        out[i] = o
    return out


def afsk_audio(line_bits, fs=48000.0, baud=1200.0):
    """Continuous-phase AFSK of the line bits (1 = mark 1200 Hz)."""
    n = np.arange(int(len(line_bits) * fs / baud))
    idx = np.minimum((n * baud / fs).astype(int), len(line_bits) - 1)
    f = np.where(np.asarray(line_bits)[idx] > 0, 1200.0, 2200.0)
    return np.sin(np.cumsum(2 * np.pi * f / fs, dtype=np.float64)).astype(np.float32)


def fsk_baseband(line_bits, fs=48000.0, baud=9600.0, bt=0.5):
    """NRZ +-1 with a Gaussian filter (GMSK-like), at fs: the FM discriminator of an ideal receiver."""
    sps = fs / baud
    n = np.arange(int(len(line_bits) * sps))
    idx = np.minimum((n / sps).astype(int), len(line_bits) - 1)
    x = 2.0 * np.asarray(line_bits, np.float32)[idx] - 1.0
    sig = math.sqrt(math.log(2)) / (2 * math.pi * bt) * sps
    k = np.arange(-int(3 * sig) - 1, int(3 * sig) + 2)
    g = np.exp(-k ** 2 / (2 * sig ** 2))
    return np.convolve(x, g / g.sum(), mode="same").astype(np.float32)
