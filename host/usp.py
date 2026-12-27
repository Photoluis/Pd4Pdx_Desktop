"""USP - Unified SPUTNIX Protocol, physical framing of UmKA-1 (RS40S) and other SPUTNIX satellites (v0.37.0).

Our own implementation (numpy only) from the public description of the protocol (SPUTNIX, "USP protocol
description" v1.04) and the published parameters:

  GMSK 9600 bit/s -> soft bits
  64-bit syncword | 64-bit PLS (frame length: code 0 = 48 data bytes, code 1 = 223) | payload
  payload = convolutional code k=7 r=1/2 (polynomials 79 / 109, the second output inverted; start state 0,
            truncated) of the CCSDS-scrambled Reed-Solomon (255,223) CCSDS codeword (dual basis), shortened to
            data + 32 parity bytes
  data = [2 bytes][length u16 LE][AX.25 frame (no flags, no CRC)][padding]

decode_soft(symbols) finds frames in a stream of soft bits (positive = 1; the polarity is found on the syncword);
encode_frame() builds the bits of a frame (tests). GmskBits turns a frequency-discriminator signal (FM audio of
SatNOGS, or our own FM demodulator of an SDR channel) into soft bits at 9600 bit/s."""
import numpy as np

BAUD = 9600
SYNC = np.array([int(c) for c in "0101000001110010111101100100101100101101100100001011000111110101"], np.int8)
SYNC_BIPOLAR = 2.0 * SYNC - 1.0
SYNC_MAX_ERR = 13                              # bit errors allowed in the 64-bit syncword

# --- PLS: 7 bits -> 64 bits (first-order Reed-Muller-like code), then scrambled -----------------------------------
_G = ("0011001100110011001100110011001100110011001100110011001"
      "1001100110000111100001111000011110000111100001111000011"
      "1100001111000011110000000011111111000000001111111100000"
      "0001111111100000000111111110000000000000000111111111111"
      "1111000000000000000011111111111111110000000000000000000"
      "0000000000000111111111111111111111111111111111111111111"
      "1111111111111111111111111111111111111111111111111111110"
      "1010101010101010101010101010101010101010101010101010101"
      "01010101")
G_PLS = np.array([int(c) for c in _G], np.uint8).reshape(-1, 64).T          # 64 x 7
PLS_SCRAMBLE = np.array([int(c) for c in "0111000110011101100000111100100101010011010000100010110111111010"],
                        np.uint8)
PLS_LEN = {0: 48, 1: 223}                     # code -> data bytes (the 1.04 document has them swapped)


def pls_bits(code):
    v = np.array([(code >> (6 - i)) & 1 for i in range(7)], np.uint8)
    return ((G_PLS @ v) % 2).astype(np.uint8) ^ PLS_SCRAMBLE


PLS_BIPOLAR = {c: 2.0 * pls_bits(c) - 1.0 for c in PLS_LEN}


# --- GF(256) and the CCSDS Reed-Solomon (255,223) -----------------------------------------------------------------
GF_POLY, FCR, PRIM, NROOTS = 0x187, 112, 11, 32
EXP = np.zeros(512, np.int32)
LOG = np.zeros(256, np.int32)
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= GF_POLY
EXP[255:510] = EXP[:255]
LOG[0] = -1

# dual basis <-> conventional (CCSDS): rows of the conversion matrix
_TAL = (0x8d, 0xef, 0xec, 0x86, 0xfa, 0x99, 0xaf, 0x7b)
TO_DUAL = np.zeros(256, np.uint8)
FROM_DUAL = np.zeros(256, np.uint8)
for _i in range(256):
    _v = 0
    for _j in range(8):
        if _i & (1 << _j):
            _v ^= _TAL[7 - _j]
    TO_DUAL[_i] = _v
    FROM_DUAL[_v] = _i


def gmul(a, b):
    return 0 if a == 0 or b == 0 else int(EXP[(LOG[a] + LOG[b]) % 255])


def gdiv(a, b):
    if a == 0:
        return 0
    return int(EXP[(LOG[a] - LOG[b]) % 255])


def gpow(e):
    return int(EXP[e % 255])


ROOTS = [gpow(PRIM * (FCR + j)) for j in range(NROOTS)]


def _genpoly():
    g = [1]
    for r in ROOTS:
        out = [0] * (len(g) + 1)
        for i, c in enumerate(g):                  # g(x) * (x - r), coefficients highest degree first
            out[i] ^= c
            out[i + 1] ^= gmul(c, r)
        g = out
    return g


GENPOLY = _genpoly()


def rs_encode(data):
    """Parity (32 bytes, conventional basis) of `data` (conventional basis, highest degree first)."""
    par = [0] * NROOTS
    for d in data:
        f = d ^ par[0]
        par = par[1:] + [0]
        if f:
            for i in range(NROOTS):
                par[i] ^= gmul(f, GENPOLY[i + 1])
    return bytes(par)


def rs_decode(cw):
    """Correct a codeword (conventional basis, any length <= 255: shortened). (bytes, n_corrected) or (None, -1)."""
    r = list(cw)
    n = len(r)
    synd = []
    for root in ROOTS:
        s = 0
        for c in r:
            s = gmul(s, root) ^ c
        synd.append(s)
    if not any(synd):
        return bytes(r), 0
    # Berlekamp-Massey
    lam, b, L, m, bb = [1] + [0] * NROOTS, [1] + [0] * NROOTS, 0, 1, 1
    for k in range(NROOTS):
        d = synd[k]
        for i in range(1, L + 1):
            d ^= gmul(lam[i], synd[k - i])
        if d == 0:
            m += 1
            continue
        coef = gdiv(d, bb)
        t = lam[:]
        for i in range(m, NROOTS + 1):
            lam[i] ^= gmul(coef, b[i - m])
        if 2 * L <= k:
            L, b, bb, m = k + 1 - L, t, d, 1
        else:
            m += 1
    lam = lam[:L + 1]
    # Chien search over the positions of this (shortened) codeword: degree dg = n - 1 - p, Y = alpha^(PRIM*dg)
    locs = []
    for p in range(n):
        dg = n - 1 - p
        yinv = gpow(-PRIM * dg)
        v = 0
        for c in reversed(lam):
            v = gmul(v, yinv) ^ c
        if v == 0:
            locs.append((p, dg))
    if len(locs) != L:
        return None, -1
    # Forney: e = Y^(1-FCR) * Omega(Y^-1) / Lambda'(Y^-1)
    omega = [0] * NROOTS
    for i in range(NROOTS):
        for j in range(min(i, L) + 1):
            omega[i] ^= gmul(lam[j], synd[i - j])
    for p, dg in locs:
        yinv = gpow(-PRIM * dg)
        num = 0
        for c in reversed(omega):
            num = gmul(num, yinv) ^ c
        den = 0
        for i in range(1, L + 1, 2):                       # formal derivative: odd terms
            den ^= gmul(lam[i], gpow(-PRIM * dg * (i - 1)))
        if den == 0:
            return None, -1
        e = gmul(gpow(PRIM * dg * (1 - FCR)), gdiv(num, den))
        r[p] ^= e
    return bytes(r), len(locs)


def rs_decode_dual(cw):
    """CCSDS (dual basis) codeword -> (data bytes, n corrected) or (None, -1)."""
    conv = bytes(FROM_DUAL[np.frombuffer(bytes(cw), np.uint8)])
    out, n = rs_decode(conv)
    if out is None:
        return None, -1
    return bytes(TO_DUAL[np.frombuffer(out[:-NROOTS], np.uint8)]), n


def rs_encode_dual(data):
    conv = bytes(FROM_DUAL[np.frombuffer(bytes(data), np.uint8)])
    return bytes(data) + bytes(TO_DUAL[np.frombuffer(rs_encode(conv), np.uint8)])


# --- CCSDS scrambler (x^8 + x^7 + x^5 + x^3 + 1, all ones) ----------------------------------------------------------
def _pn(n=255):
    sr, out = 0xFF, bytearray()
    for _ in range(n):
        byte = 0
        for _b in range(8):
            bit = sr & 1                          # bits come out of the low end
            byte = (byte << 1) | bit
            fb = ((sr >> 0) ^ (sr >> 3) ^ (sr >> 5) ^ (sr >> 7)) & 1
            sr = (sr >> 1) | (fb << 7)
        out.append(byte)
    return np.frombuffer(bytes(out), np.uint8)


PN = _pn()


def scramble(data):
    a = np.frombuffer(bytes(data), np.uint8)
    return bytes(a ^ PN[:len(a)])


# --- convolutional code k=7 r=1/2 (79, 109 inverted) and Viterbi ---------------------------------------------------
POLY = (79, 109)
INVERT = (False, True)
_parity = np.array([bin(i).count("1") & 1 for i in range(128)], np.uint8)
# register sr7 = ((state << 1) | bit) & 127, newest bit in the low end; next state = sr7 & 63
_S = np.arange(64)
_OUT = np.zeros((64, 2, 2), np.float32)        # [state, bit, output] as +-1
for _s in range(64):
    for _b in range(2):
        _sr = ((_s << 1) | _b) & 127
        for _k in range(2):
            o = _parity[_sr & POLY[_k]] ^ INVERT[_k]
            _OUT[_s, _b, _k] = 2.0 * o - 1.0


def conv_encode(bits):
    s, out = 0, []
    for b in bits:
        sr = ((s << 1) | int(b)) & 127
        out += [int(_parity[sr & POLY[0]] ^ INVERT[0]), int(_parity[sr & POLY[1]] ^ INVERT[1])]
        s = sr & 63
    return np.array(out, np.uint8)


_NS = np.arange(64)
_P0 = _NS >> 1                                  # predecessors of each next state
_P1 = (_NS >> 1) | 32
_BIT = _NS & 1


def viterbi(soft):
    """Soft symbols (2 per bit, positive = 1) -> bits. Start state 0, truncated (best final state)."""
    soft = np.asarray(soft, np.float32)
    n = len(soft) // 2
    pm = np.full(64, -1e30, np.float32)
    pm[0] = 0.0
    dec = np.zeros((n, 64), np.uint8)
    o0, o1 = _OUT[_P0, _BIT], _OUT[_P1, _BIT]          # (64, 2)
    for t in range(n):
        r = soft[2 * t:2 * t + 2]
        m0 = pm[_P0] + o0 @ r
        m1 = pm[_P1] + o1 @ r
        sel = m1 > m0
        dec[t] = sel
        pm = np.where(sel, m1, m0)
        pm -= pm.max()
    s = int(np.argmax(pm))
    bits = np.zeros(n, np.uint8)
    for t in range(n - 1, -1, -1):
        bits[t] = s & 1
        s = (s >> 1) | (32 if dec[t, s] else 0)
    return bits


# --- frames -----------------------------------------------------------------------------------------------------
def encode_frame(ax25, head=b"\x00\x00"):
    """Bits (0/1) of a USP frame carrying an AX.25 frame (tests and loopback)."""
    body = bytes(head[:2]) + len(ax25).to_bytes(2, "little") + bytes(ax25)
    code = 0 if len(body) <= 48 else 1
    n = PLS_LEN[code]
    if len(body) > n:
        raise ValueError("AX.25 frame too long for USP")
    data = body + bytes(n - len(body))
    cw = scramble(rs_encode_dual(data))
    coded = conv_encode(np.unpackbits(np.frombuffer(cw, np.uint8)))
    return np.concatenate([SYNC.astype(np.uint8), pls_bits(code), coded])


def frame_symbols(code):
    return 8 * 2 * (PLS_LEN[code] + NROOTS)


def decode_payload(pls_soft, payload_soft):
    """PLS (64 soft) + following soft symbols -> dict or None."""
    code = max(PLS_LEN, key=lambda c: float(np.dot(pls_soft, PLS_BIPOLAR[c])))
    need = frame_symbols(code)
    if len(payload_soft) < need:
        return {"need": need}
    bits = viterbi(payload_soft[:need])
    cw = scramble(np.packbits(bits).tobytes())
    data, nerr = rs_decode_dual(cw)
    if data is None:
        return {"ok": False, "code": code, "need": need}
    ln = int.from_bytes(data[2:4], "little")
    if ln > len(data) - 4:
        return {"ok": False, "code": code, "need": need, "why": "length"}
    return {"ok": True, "code": code, "need": need, "rs_fixed": nerr, "head": data[:2], "ax25": data[4:4 + ln]}


class Deframer:
    """Streaming: push soft symbols, get decoded frames (dicts with ax25, rs_fixed, sync_err, inverted, pos)."""

    def __init__(self, max_err=SYNC_MAX_ERR):
        self.buf = np.zeros(0, np.float32)
        self.base = 0                              # stream position of buf[0]
        self.min_corr = 64 - 2 * max_err           # bipolar correlation of a syncword with max_err errors
        self.frames, self.bad = 0, 0

    def push(self, soft):
        self.buf = np.concatenate([self.buf, np.asarray(soft, np.float32)])
        out = []
        i = 0
        hard = np.sign(self.buf)
        while len(self.buf) - i >= 64 + 64:
            n = len(self.buf) - 64 - i
            if n <= 0:
                break
            win = np.lib.stride_tricks.sliding_window_view(hard[i:i + n + 63], 64)
            corr = win @ SYNC_BIPOLAR
            hit = np.nonzero(np.abs(corr) >= self.min_corr)[0]
            if len(hit) == 0:
                i += n
                break
            j = i + int(hit[0])
            inv = corr[hit[0]] < 0
            seg = self.buf[j + 64:]
            if inv:
                seg = -seg
            if len(seg) < 64 + frame_symbols(0):
                i = j
                break
            r = decode_payload(seg[:64], seg[64:])
            if "ok" not in r:                       # wait for the rest of the frame
                i = j
                break
            if r["ok"]:
                r.update(sync_err=int((64 - abs(corr[hit[0]])) / 2), inverted=bool(inv), pos=self.base + j)
                out.append(r)
                self.frames += 1
                i = j + 128 + r["need"]
            else:
                self.bad += 1
                i = j + 1
        if i > 0:
            self.buf = self.buf[i:]
            self.base += i
        if len(self.buf) > 200000:                  # nothing found for long: keep only the tail
            cut = len(self.buf) - 10000
            self.buf = self.buf[cut:]
            self.base += cut
        return out


# --- GMSK: discriminator signal -> soft bits ---------------------------------------------------------------------
def lowpass(cut, fs, taps=63):
    t = np.arange(taps) - (taps - 1) / 2
    h = 2 * cut / fs * np.sinc(2 * cut / fs * t) * np.hamming(taps)
    return (h / h.sum()).astype(np.float32)


class GmskBits:
    """Frequency-discriminator samples at `fs` (any level, any DC = frequency offset) -> soft bits at BAUD.
    DC removed by a slow average, low-pass 0.6 x baud, interpolation x8, symbol timing chosen per block of 64
    symbols at the phase of the largest eye opening (kept continuous), soft value normalised by the average."""

    def __init__(self, fs, baud=BAUD, up=8):
        self.fs, self.baud, self.up = float(fs), float(baud), up
        self.h = lowpass(0.6 * baud, fs)              # 0.6: best on real UmKA-1 passes (151/159 frames)
        self.zi = np.zeros(len(self.h) - 1, np.float32)
        self.dc = None                                 # frequency offset: set by the first block, then tracked
        self.track_dc = True                           # v0.40.0: off for AFSK (the tone ratio is centred already)
        self.sps = self.fs * up / self.baud            # samples per symbol after interpolation
        self.buf = np.zeros(0, np.float32)
        self.t = 0.0                                   # next symbol time in buf (fractional index)
        self.phase = None
        self.level = 1.0

    def push(self, x):
        x = np.asarray(x, np.float32)
        if len(x) == 0:
            return np.zeros(0, np.float32)
        y = np.concatenate([self.zi, x])
        f = np.convolve(y, self.h, mode="valid").astype(np.float32)
        self.zi = y[len(y) - (len(self.h) - 1):]
        if self.track_dc:
            a = min(1.0, len(f) / (self.fs * 0.5))     # ~0.5 s average for the DC
            self.dc = float(f.mean()) if self.dc is None else self.dc + (float(f.mean()) - self.dc) * a
        else:
            self.dc = 0.0
        f -= self.dc
        n = len(f)
        xi = np.arange(n * self.up) / self.up
        u = np.interp(xi, np.arange(n), f).astype(np.float32)
        self.buf = np.concatenate([self.buf, u])
        out = []
        blk = int(64 * self.sps)
        while len(self.buf) - self.t > blk + self.sps:
            start = int(self.t)
            seg = self.buf[start:start + blk]
            sp = self.sps
            k = int(sp)
            m = len(seg) // k
            if self.phase is None:                    # first block: pick the phase with the widest eye
                eye = [np.mean(np.abs(seg[p::k][:m])) for p in range(k)]
                self.phase = float(np.argmax(eye))
            # early / late correction of the phase on this block
            pts = self.phase + sp * np.arange(64)
            pts = pts[pts < len(seg) - 2]
            def at(q):
                return np.interp(q, np.arange(len(seg)), seg)
            e, l = np.abs(at(pts - sp / 4)), np.abs(at(pts + sp / 4))
            err = float(np.mean(l - e)) / (float(np.mean(np.abs(at(pts)))) + 1e-9)
            self.phase += 0.5 * err * sp / 4
            pts = self.phase + sp * np.arange(64)
            v = at(pts)
            self.level += (float(np.mean(np.abs(v))) - self.level) * 0.2
            out.append(v / (self.level + 1e-9))
            self.t = start + 64 * sp
            if self.phase > sp:                        # keep the phase within one symbol (same instants)
                self.phase -= sp
                self.t += sp
            elif self.phase < 0:
                self.phase += sp
                self.t -= sp
        drop = int(self.t) - int(2 * self.sps)
        if drop > 0:
            self.buf = self.buf[drop:]
            self.t -= drop
        return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)
