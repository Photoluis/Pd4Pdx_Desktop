"""v0.61.0 (phase F, the user 30/12): Vaisala RS41 radiosonde decoder, our own code (numpy).

The RS41 sends GFSK at 4800 bit/s (about +-2.4 kHz) in 400-406 MHz, one frame per second. A frame is 320 bytes
(518 with extra data), each byte sent with the least significant bit first, all bytes XOR-ed with a 64-byte mask.
After the 8-byte header and 48 bytes of Reed-Solomon parity come blocks: id, length, data, CRC-16 (CCITT, init
0xFFFF) of the data. Used here:
  0x79 status: frame number, serial (8 characters), battery (0.1 V)
  0x7C GPS time: GPS week, time of week (ms)
  0x7B GPS position: ECEF X Y Z (cm), velocity (cm/s), satellites
The protocol constants (header, mask, block layout) are the public ones of the RS41 documented by the
radiosonde community (rs1729/RS, auto_rx); no code was copied. The Reed-Solomon parity is not used: a block
with a wrong CRC is dropped. Temperature and humidity need the calibration of each sonde (sent in 51 pieces):
not decoded locally (SondeHub has them).
The demodulator reuses usp.GmskBits (FM discriminator -> soft bits).
"""
import datetime
import math

import numpy as np

import usp

BAUD = 4800
FRAME_LEN = 320
HEADER_BITS = "0000100001101101010100111000100001000100011010010100100000011111"
HEADER_BYTES = bytes((0x86, 0x35, 0xF4, 0x40, 0x93, 0xDF, 0x1A, 0x60))
MASK = bytes((0x96, 0x83, 0x3E, 0x51, 0xB1, 0x49, 0x08, 0x98, 0x32, 0x05, 0x59, 0x0E, 0xF9, 0x44, 0xC6, 0x26,
              0x21, 0x60, 0xC2, 0xEA, 0x79, 0x5D, 0x6D, 0xA1, 0x54, 0x69, 0x47, 0x0C, 0xDC, 0xE8, 0x5C, 0xF1,
              0xF7, 0x76, 0x82, 0x7F, 0x07, 0x99, 0xA2, 0x2C, 0x93, 0x7C, 0x30, 0x63, 0xF5, 0x10, 0x2E, 0x61,
              0xD0, 0xBC, 0xB4, 0xB6, 0x06, 0xAA, 0xF4, 0x23, 0x78, 0x6E, 0x3B, 0xAE, 0xBF, 0x7B, 0x4C, 0xC1))
BLOCKS_AT = 0x39
MAX_HEADER_ERR = 5
GPS_EPOCH = datetime.datetime(1980, 1, 6)
LEAP_S = 18


def crc16(data):
    rem = 0xFFFF
    for b in data:
        rem ^= b << 8
        for _ in range(8):
            rem = ((rem << 1) ^ 0x1021) if rem & 0x8000 else (rem << 1)
            rem &= 0xFFFF
    return rem


def xor_mask(data):
    return bytes(b ^ MASK[i % 64] for i, b in enumerate(data))


def ecef_to_geo(x, y, z):
    """WGS84 ECEF (m) -> lat, lon (degrees), height (m)."""
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    b = a * (1 - f)
    ep2 = (a * a - b * b) / (b * b)
    p = math.hypot(x, y)
    th = math.atan2(z * a, p * b)
    lat = math.atan2(z + ep2 * b * math.sin(th) ** 3, p - e2 * a * math.cos(th) ** 3)
    lon = math.atan2(y, x)
    n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    h = p / math.cos(lat) - n if abs(math.cos(lat)) > 1e-9 else abs(z) - b
    return math.degrees(lat), math.degrees(lon), h


def geo_to_ecef(lat, lon, h):
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    la, lo = math.radians(lat), math.radians(lon)
    n = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
    return ((n + h) * math.cos(la) * math.cos(lo), (n + h) * math.cos(la) * math.sin(lo),
            (n * (1 - e2) + h) * math.sin(la))


def _i16(b):
    v = b[0] | b[1] << 8
    return v - 65536 if v & 0x8000 else v


def _i32(b):
    v = int.from_bytes(b[:4], "little")
    return v - (1 << 32) if v & 0x80000000 else v


def parse_frame(frame):
    """Descrambled frame bytes -> dict (only blocks with a good CRC), or None when nothing is usable."""
    if len(frame) < BLOCKS_AT + 4:
        return None
    out = {"type": "RS41", "crc_ok": [], "crc_bad": []}
    p = BLOCKS_AT
    while p + 4 <= len(frame):
        bid, ln = frame[p], frame[p + 1]
        if bid == 0x76 or ln == 0 or p + 4 + ln > len(frame):
            break
        data = frame[p + 2:p + 2 + ln]
        crc = frame[p + 2 + ln] | frame[p + 3 + ln] << 8
        if crc16(data) != crc:
            out["crc_bad"].append(bid)
        else:
            out["crc_ok"].append(bid)
            if bid == 0x79 and ln >= 12:
                out["frame"] = data[0] | data[1] << 8
                ser = bytes(data[2:10]).decode("ascii", "replace").strip("\x00 ")
                if ser.isalnum():
                    out["serial"] = ser
                out["batt_v"] = data[10] / 10.0
            elif bid == 0x7C and ln >= 6:
                week = data[0] | data[1] << 8
                tow = int.from_bytes(data[2:6], "little")
                t = GPS_EPOCH + datetime.timedelta(weeks=week, milliseconds=tow) - datetime.timedelta(seconds=LEAP_S)
                if 2000 < t.year < 2100:
                    out["time"] = t
            elif bid == 0x7B and ln >= 19:
                x, y, z = (_i32(data[4 * k:4 * k + 4]) / 100.0 for k in range(3))
                v = [_i16(data[12 + 2 * k:14 + 2 * k]) / 100.0 for k in range(3)]
                if abs(x) + abs(y) + abs(z) > 1e6:
                    lat, lon, alt = ecef_to_geo(x, y, z)
                    if -1000 < alt < 80000:
                        phi, lam = math.radians(lat), math.radians(lon)
                        vn = -v[0] * math.sin(phi) * math.cos(lam) - v[1] * math.sin(phi) * math.sin(lam) \
                            + v[2] * math.cos(phi)
                        ve = -v[0] * math.sin(lam) + v[1] * math.cos(lam)
                        vu = v[0] * math.cos(phi) * math.cos(lam) + v[1] * math.cos(phi) * math.sin(lam) \
                            + v[2] * math.sin(phi)
                        out.update(lat=lat, lon=lon, alt=alt, vel_h=math.hypot(vn, ve), vel_v=vu,
                                   heading=(math.degrees(math.atan2(ve, vn)) + 360) % 360, sats=data[18])
        p += ln + 4
    return out if out["crc_ok"] else None


# --- encoder / modulator: only for the tests ---------------------------------------------------------------------
def _block(bid, data):
    data = bytes(data)
    c = crc16(data)
    return bytes((bid, len(data))) + data + bytes((c & 0xFF, c >> 8))


def build_frame(serial="T1234567", frame_nb=100, lat=41.9, lon=12.5, alt=12000.0, vel=(3.0, -4.0, 5.0),
                when=None, batt=2.9, sats=9):
    """A standard 320-byte frame (descrambled) with status, GPS time and GPS position blocks."""
    when = when or datetime.datetime(2026, 12, 30, 12, 0, 0)
    f = bytearray(HEADER_BYTES) + bytearray(48) + bytearray((0x0F,))
    st = bytearray(0x28)
    st[0:2] = frame_nb.to_bytes(2, "little")
    st[2:10] = serial.encode()[:8].ljust(8, b"\x00")
    st[10] = int(round(batt * 10))
    f += _block(0x79, st)
    f += _block(0x7A, bytes(0x2A))
    gt = (when + datetime.timedelta(seconds=LEAP_S)) - GPS_EPOCH
    week, rest = divmod(gt.total_seconds(), 7 * 86400)
    g1 = bytearray(0x1E)
    g1[0:2] = int(week).to_bytes(2, "little")
    g1[2:6] = int(round(rest * 1000)).to_bytes(4, "little")
    f += _block(0x7C, g1)
    f += _block(0x7D, bytes(0x59))
    x, y, z = geo_to_ecef(lat, lon, alt)
    phi, lam = math.radians(lat), math.radians(lon)
    vn, ve, vu = vel
    vx = -vn * math.sin(phi) * math.cos(lam) - ve * math.sin(lam) + vu * math.cos(phi) * math.cos(lam)
    vy = -vn * math.sin(phi) * math.sin(lam) + ve * math.cos(lam) + vu * math.cos(phi) * math.sin(lam)
    vz = vn * math.cos(phi) + vu * math.sin(phi)
    g3 = bytearray(0x15)
    for k, c in enumerate((x, y, z)):
        g3[4 * k:4 * k + 4] = int(round(c * 100)).to_bytes(4, "little", signed=True)
    for k, c in enumerate((vx, vy, vz)):
        g3[12 + 2 * k:14 + 2 * k] = int(round(c * 100)).to_bytes(2, "little", signed=True)
    g3[18] = sats
    f += _block(0x7B, g3)
    f += bytes((0x76, FRAME_LEN - len(f) - 4)) + bytes(FRAME_LEN - len(f) - 4) + b"\x00\x00"
    return bytes(f[:FRAME_LEN])


def frame_bits(frame):
    x = xor_mask(frame)
    return np.array([(b >> i) & 1 for b in x for i in range(8)], np.uint8)


def modulate(frames, fs=48000.0, dev=2400.0, snr_db=None, offset_hz=0.0, seed=1):
    """Frames -> complex baseband GFSK (BT 0.5) like the sonde, with preamble and optional noise."""
    bits = []
    for fr in frames:
        bits += [i & 1 for i in range(320)]                     # 0101... between frames
        bits += list(frame_bits(fr))
    bits += [i & 1 for i in range(640)]                          # idle after the last frame
    sps = fs / BAUD
    n = int(len(bits) * sps)
    idx = np.minimum((np.arange(n) / sps).astype(int), len(bits) - 1)
    nrz = np.array(bits, np.float32)[idx] * 2 - 1
    bt, span = 0.5, 4
    t = np.arange(-span * sps, span * sps + 1) / sps
    g = np.exp(-(2 * math.pi ** 2 * bt ** 2 / math.log(2)) * t ** 2)
    g /= g.sum()
    f = np.convolve(nrz, g, mode="same") * dev + offset_hz
    ph = 2 * math.pi * np.cumsum(f) / fs
    iq = np.exp(1j * ph).astype(np.complex64)
    if snr_db is not None:
        rng = np.random.default_rng(seed)
        nv = 10 ** (-snr_db / 20) / math.sqrt(2)                 # S/N in the whole fs band
        iq = iq + (rng.normal(0, nv, n) + 1j * rng.normal(0, nv, n)).astype(np.complex64)
    return iq


# --- receiver ---------------------------------------------------------------------------------------------------
class Rs41Rx:
    """Channel IQ (complex, at fs, centred on the sonde) -> list of parsed frames."""

    def __init__(self, fs):
        self.fs = float(fs)
        self.pre = usp.lowpass(6500.0, self.fs, 63).astype(np.complex64)
        self.zi = np.zeros(len(self.pre) - 1, np.complex64)
        self.prev = np.complex64(1)
        self.bits = usp.GmskBits(self.fs, BAUD)
        self.hard = np.zeros(0, np.int8)
        self.ref = np.array([1 if c == "1" else -1 for c in HEADER_BITS], np.int8)
        self.n_frames = 0
        self.n_bad = 0
        self.level = -120.0

    def push_iq(self, iq):
        iq = np.asarray(iq, np.complex64)
        if len(iq) == 0:
            return []
        self.level = float(10 * np.log10(np.mean(np.abs(iq) ** 2) + 1e-20))
        y = np.concatenate([self.zi, iq])
        f = np.convolve(y, self.pre, mode="valid").astype(np.complex64)
        self.zi = y[len(y) - (len(self.pre) - 1):]
        z = np.concatenate([[self.prev], f])
        self.prev = f[-1]
        d = np.angle(z[1:] * np.conj(z[:-1])).astype(np.float32)
        return self.push_disc(d)

    def push_disc(self, d):
        soft = self.bits.push(d)
        if len(soft):
            self.hard = np.concatenate([self.hard, np.where(soft > 0, 1, -1).astype(np.int8)])
        return self.scan()

    def scan(self):
        out = []
        need = FRAME_LEN * 8
        while len(self.hard) >= need:
            c = np.correlate(self.hard[:len(self.hard) - need + 64].astype(np.int32), self.ref.astype(np.int32),
                             mode="valid")
            if len(c) == 0:
                break
            k = int(np.argmax(np.abs(c)))
            if 64 - abs(int(c[k])) > 2 * MAX_HEADER_ERR:              # no header: keep only the tail
                self.hard = self.hard[len(c):]
                break
            sign = 1 if c[k] > 0 else -1
            b = (self.hard[k:k + need] * sign > 0).astype(np.uint8).reshape(-1, 8)
            raw = bytes(int(v) for v in (b * (1 << np.arange(8))).sum(axis=1))
            fr = xor_mask(raw)
            r = parse_frame(fr)
            if r is not None:
                self.n_frames += 1
                r["rx_utc"] = datetime.datetime.utcnow()
                out.append(r)
                self.hard = self.hard[k + need:]
            else:
                self.n_bad += 1
                self.hard = self.hard[k + 64:]
        if len(self.hard) > 4 * (need + 64):
            self.hard = self.hard[-(need + 64):]
        return out
