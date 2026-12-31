"""v0.62.0 (the user, 30/12, phase G): FT8 and FT4, our own encoder and decoder (numpy only).

Protocol (from the published WSJT-X description and the ft8_lib tables in ftx_tables.py, MIT):
  * message 77 bits (standard: two calls + grid / report / RRR / RR73 / 73; free text 13 characters; non standard
    calls with a hash), CRC-14 (poly 0x2757) on the message followed by 5 zero bits, LDPC (174,91);
  * FT8: 8-GFSK (BT 2), 6.25 Hz tones, 0.16 s symbols, 79 symbols = Costas 7x7 at 0, 36, 72 + 58 data symbols of
    3 bits (Gray code), 15 s slots, signal starting 0.5 s after the slot;
  * FT4: 4-GFSK (BT 1), 20.833 Hz tones, 0.048 s symbols, 105 symbols = ramp + 4 different Costas 4x4 + 87 data
    symbols of 2 bits + ramp, 7.5 s slots; the message is XOR'ed with a fixed sequence before the CRC;
  * FT2 (v0.75.0; mode by IU8LMC): FT4 with symbols of 288 samples at 12 kHz (24 ms, 41.667 Hz tones) and 3.75 s
    slots: same Costas, Gray, XOR sequence and code. Signal of ~2.5 s, ~167 Hz wide.
Decoder: spectrogram at half a symbol and half a tone, candidates from the Costas sync (score in dB against the
neighbouring tones and symbols), soft bits = best tone with the bit at 1 minus best with the bit at 0, normalised,
sum-product belief propagation, CRC; decoded signals are subtracted and a second pass looks under them.
"""
import math
import numpy as np

import ftx_tables as TB

FS = 12000                                  # audio rate of the decoder and of the generator

# ---- protocol constants ------------------------------------------------------------------------------------------
FT8, FT4, FT2 = "FT8", "FT4", "FT2"
COSTAS8 = (3, 1, 4, 0, 6, 5, 2)
COSTAS4 = ((0, 1, 3, 2), (1, 0, 2, 3), (2, 3, 1, 0), (3, 2, 0, 1))
GRAY8 = (0, 1, 3, 2, 5, 6, 4, 7)
GRAY4 = (0, 1, 3, 2)
FT4_XOR = bytes((0x4A, 0x5E, 0x89, 0xB4, 0xB0, 0x8A, 0x79, 0x55, 0xBE, 0x28))
PROTO = {
    FT8: dict(sym_s=0.160, slot_s=15.0, tones=8, nn=79, bits=3, bt=2.0, start_s=0.5,
              sync=[(36 * m + k, COSTAS8[k]) for m in range(3) for k in range(7)],
              data=list(range(7, 36)) + list(range(43, 72))),
    FT4: dict(sym_s=0.048, slot_s=7.5, tones=4, nn=105, bits=2, bt=1.0, start_s=0.5,
              sync=[(1 + 33 * m + k, COSTAS4[m][k]) for m in range(4) for k in range(4)],
              data=list(range(5, 34)) + list(range(38, 67)) + list(range(71, 100))),
}
PROTO[FT2] = dict(PROTO[FT4], sym_s=0.024, slot_s=3.75)
FOUR_TONES = (FT4, FT2)                               # 4-GFSK, message XOR'ed
for _p in PROTO.values():
    _p["sps"] = int(round(_p["sym_s"] * FS))          # samples per symbol: FT8 1920, FT4 576, FT2 288
    _p["spacing"] = 1.0 / _p["sym_s"]                 # tone spacing Hz: FT8 6.25, FT4 20.833

NTOKENS, MAX22, MAXGRID4 = 2063592, 4194304, 32400

# ---- LDPC ----------------------------------------------------------------------------------------------------------
GEN = np.array([[(int(h, 16) >> (95 - i)) & 1 for i in range(91)] for h in TB.GENERATOR_HEX], np.uint8)   # 83 x 91
NM = np.array(TB.NM, np.int64) - 1                     # 83 x 7, -1 = unused
NM_MASK = NM >= 0
NM_IDX = np.where(NM_MASK, NM, 0)


def crc14(bits):
    """CRC-14 (poly 0x2757, as WSJT-X) of a bit sequence."""
    rem = 0
    for b in bits:
        rem ^= int(b) << 13
        rem = ((rem << 1) ^ 0x2757) if rem & 0x2000 else (rem << 1)
        rem &= 0x3FFF
    return rem


def int_bits(v, n):
    return [(v >> (n - 1 - i)) & 1 for i in range(n)]


def bits_int(bits):
    v = 0
    for b in bits:
        v = (v << 1) | int(b)
    return v


def ft4_xor_bits():
    return int_bits(int.from_bytes(FT4_XOR, "big") >> 3, 77)


def encode174(msg77, proto=FT8):
    """77 message bits -> 174 codeword bits (with CRC and LDPC parity)."""
    m = list(msg77)
    if proto in FOUR_TONES:
        m = [a ^ b for a, b in zip(m, ft4_xor_bits())]
    a91 = np.array(m + int_bits(crc14(m + [0] * 5), 14), np.uint8)
    par = (GEN.astype(np.int64) @ a91) & 1
    return np.concatenate([a91, par.astype(np.uint8)])


def parity_ok(cw):
    return not np.any(np.where(NM_MASK, cw[NM_IDX], 0).sum(1) & 1)


def bp_decode(llr, iters=30):
    """Sum-product decoding. llr > 0 = bit 1 (as the soft bits). Returns (174 bits, parity errors)."""
    lam = -np.asarray(llr, np.float64)                # standard sign: > 0 = bit 0
    C = np.zeros(NM.shape)
    best, best_err = None, 999
    for _ in range(iters):
        tot = lam + np.bincount(NM_IDX[NM_MASK], weights=C[NM_MASK], minlength=174)
        bits = (tot < 0).astype(np.uint8)
        err = int((np.where(NM_MASK, bits[NM_IDX], 0).sum(1) & 1).sum())
        if err < best_err:
            best, best_err = bits, err
        if err == 0:
            break
        V = tot[NM_IDX] - C
        T = np.where(NM_MASK, np.tanh(np.clip(V, -40, 40) / 2), 1.0)
        T = np.where(np.abs(T) < 1e-12, 1e-12, T)
        P = np.prod(T, axis=1, keepdims=True) / T
        C = np.where(NM_MASK, 2 * np.arctanh(np.clip(P, -0.999999, 0.999999)), 0.0)
    return best, best_err


def check_crc(cw):
    if not any(cw):                                       # v0.75.0: a steady carrier = all zeros, a valid codeword
        return False
    a = list(cw[:77])
    return crc14(a + [0] * 5) == bits_int(cw[77:91])


# ---- characters, calls, grids --------------------------------------------------------------------------------------
A_FULL = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ+-./?"
A_AN_SP = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
A_AN = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
A_NUM = "0123456789"
A_LET_SP = " ABCDEFGHIJKLMNOPQRSTUVWXYZ"
A_AN_SP_SL = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ/"


def call_hashes(call):
    """22, 12 and 10 bit hashes of a call (as WSJT-X), or None."""
    n = 0
    c = call.strip().upper()[:11]
    for ch in c:
        j = A_AN_SP_SL.find(ch)
        if j < 0:
            return None
        n = 38 * n + j
    n *= 38 ** (11 - len(c))
    n22 = ((47055833459 * n) & 0xFFFFFFFFFFFFFFFF) >> (64 - 22)
    return n22, n22 >> 10, n22 >> 12


class CallHash:
    """Calls seen, by hash: lets <...> show the call when it was heard before in full."""

    def __init__(self):
        self.h22, self.h12, self.h10 = {}, {}, {}

    def save(self, call):
        call = call.strip().upper()
        if len(call) < 3 or call.startswith("<"):
            return
        h = call_hashes(call)
        if h:
            self.h22[h[0]], self.h12[h[1]], self.h10[h[2]] = call, call, call

    def look(self, kind, v):
        c = {22: self.h22, 12: self.h12, 10: self.h10}[kind].get(v)
        return f"<{c}>" if c else "<...>"


def pack_basecall(c):
    n = len(c)
    if n < 3:
        return -1
    c6 = [" "] * 6
    if c.startswith("3DA0") and 4 < n <= 7:
        s = "3D0" + c[4:]
        c6[:len(s)] = s
    elif c.startswith("3X") and c[2:3].isalpha() and n <= 7:
        s = "Q" + c[2:]
        c6[:len(s)] = s
    elif c[2:3].isdigit() and n <= 6:
        c6[:n] = c
    elif c[1:2].isdigit() and n <= 5:
        c6[1:1 + n] = c
    c6 = "".join(c6)
    idx = [A_AN_SP.find(c6[0]), A_AN.find(c6[1]), A_NUM.find(c6[2]),
           A_LET_SP.find(c6[3]), A_LET_SP.find(c6[4]), A_LET_SP.find(c6[5])]
    if min(idx) < 0 or c6[2] == " ":
        return -1
    v = idx[0]
    for i, base in ((1, 36), (2, 10), (3, 27), (4, 27), (5, 27)):
        v = v * base + idx[i]
    return v


def cq_modifier(tok):
    """'CQ DX' / 'CQ 123' -> value, else -1."""
    rest = tok[3:]
    if not rest or len(rest) > 4 or not rest.isalnum():
        return -1
    if rest.isdigit():
        return int(rest) if len(rest) == 3 else -1
    if rest.isalpha():
        m = 0
        for ch in rest:
            m = 27 * m + (ord(ch) - 64)
        return 1000 + m
    return -1


def pack28(call, hashes=None):
    """-> (n28, ip) or (-1, 0)."""
    c = call.strip().upper()
    if c in ("DE", "QRZ", "CQ"):
        return ("DE", "QRZ", "CQ").index(c), 0
    if c.startswith("CQ ") and len(c) < 8:
        v = cq_modifier(c)
        return (3 + v, 0) if v >= 0 else (-1, 0)
    ip, base = 0, c
    if c.endswith("/P") or c.endswith("/R"):
        ip, base = 1, c[:-2]
    n = pack_basecall(base)
    if n >= 0:
        if hashes is not None:
            hashes.save(c)
        return NTOKENS + MAX22 + n, ip
    if 3 <= len(c) <= 11 and call_hashes(c):
        if hashes is not None:
            hashes.save(c)
        return NTOKENS + call_hashes(c)[0], 0
    return -1, 0


def unpack28(n28, ip, i3, hashes=None):
    if n28 < NTOKENS:
        if n28 <= 2:
            return ("DE", "QRZ", "CQ")[n28]
        if n28 <= 1002:
            return f"CQ {n28 - 3:03d}"
        if n28 <= 532443:
            n = n28 - 1003
            s = ""
            for _ in range(4):
                s = A_LET_SP[n % 27] + s
                n //= 27
            return "CQ " + s.strip()
        return None
    n28 -= NTOKENS
    if n28 < MAX22:
        return hashes.look(22, n28) if hashes else "<...>"
    n = n28 - MAX22
    c = [""] * 6
    c[5] = A_LET_SP[n % 27]; n //= 27
    c[4] = A_LET_SP[n % 27]; n //= 27
    c[3] = A_LET_SP[n % 27]; n //= 27
    c[2] = A_NUM[n % 10]; n //= 10
    c[1] = A_AN[n % 36]; n //= 36
    if n >= 37:
        return None
    c[0] = A_AN_SP[n % 37]
    s = "".join(c)
    if s.startswith("3D0") and s[3] != " ":
        s = "3DA0" + s[3:].strip()
    elif s[0] == "Q" and s[1].isalpha():
        s = "3X" + s[1:].strip()
    s = s.strip()
    if len(s) < 3:
        return None
    if ip:
        if i3 == 1:
            s += "/R"
        elif i3 == 2:
            s += "/P"
        else:
            return None
    if hashes is not None:
        hashes.save(s)
    return s


def pack_grid(extra):
    e = (extra or "").strip().upper()
    if not e:
        return MAXGRID4 + 1
    if e in ("RRR", "RR73", "73"):
        return MAXGRID4 + {"RRR": 2, "RR73": 3, "73": 4}[e]
    if len(e) == 4 and "A" <= e[0] <= "R" and "A" <= e[1] <= "R" and e[2:].isdigit():
        return ((ord(e[0]) - 65) * 18 + ord(e[1]) - 65) * 100 + int(e[2:])
    if e.startswith("R ") and len(e) == 6:
        g = pack_grid(e[2:])
        return g | 0x8000 if g <= MAXGRID4 else -1
    ir = 0
    if e.startswith("R") and len(e) > 1 and e[1] in "+-":
        ir, e = 1, e[1:]
    try:
        dd = int(e)
    except ValueError:
        return -1
    if not (e[0] in "+-") or not -30 <= dd <= 49:
        return -1
    return (MAXGRID4 + 35 + dd) | (0x8000 if ir else 0)


def unpack_grid(igrid, ir):
    if igrid <= MAXGRID4:
        n = igrid
        d4 = n % 10; n //= 10
        d3 = n % 10; n //= 10
        c2 = chr(65 + n % 18); n //= 18
        c1 = chr(65 + n % 18)
        return ("R " if ir else "") + f"{c1}{c2}{d3}{d4}"
    irpt = igrid - MAXGRID4
    if irpt == 1:
        return ""
    if irpt in (2, 3, 4):
        return ("RRR", "RR73", "73")[irpt - 2]
    return ("R" if ir else "") + f"{irpt - 35:+03d}"


def pack_message(text, hashes=None):
    """Text -> 77 bits (standard, non standard call, or free text). Raises ValueError."""
    t = " ".join(text.strip().upper().split())
    if not t:
        raise ValueError("empty message")
    toks = t.split(" ")
    if toks and toks[0] == "CQ" and len(toks) >= 3 and cq_modifier("CQ " + toks[1]) >= 0 and len(toks) <= 4:
        toks = ["CQ " + toks[1]] + toks[2:]
    if 2 <= len(toks) <= 3 or (len(toks) == 4 and toks[2] == "R"):
        if len(toks) == 4:
            toks = [toks[0], toks[1], "R " + toks[3]]
        to, de = toks[0], toks[1]
        extra = toks[2] if len(toks) == 3 else ""
        bits = _pack_std(to, de, extra, hashes)
        if bits is None:
            bits = _pack_nonstd(to, de, extra, hashes)
        if bits is not None:
            return bits
    return _pack_free(t)


def _pack_std(to, de, extra, hashes):
    na, ipa = pack28(to, hashes)
    nb, ipb = pack28(de, hashes)
    if na < 0 or nb < 0:
        return None
    if NTOKENS <= nb < NTOKENS + MAX22:          # 'de' only as a hash: needs the non standard message
        return None
    if NTOKENS <= na < NTOKENS + MAX22 and not to.startswith("<"):
        return None
    i3 = 2 if (to.endswith("/P") or de.endswith("/P")) else 1
    g = pack_grid(extra)
    if g < 0:
        return None
    ir = (g >> 15) & 1
    g &= 0x7FFF
    return int_bits(na, 28) + [ipa] + int_bits(nb, 28) + [ipb] + [ir] + int_bits(g, 15) + int_bits(i3, 3)


def _pack_nonstd(to, de, extra, hashes):
    icq = 1 if (to == "CQ" or to.startswith("CQ ")) else 0
    if not icq and len(to) < 3 or len(de) < 3:
        return None

    def callish(c):                             # a call has letters AND a digit (else: free text, as WSJT-X)
        c = c.strip("<>")
        return any(ch.isdigit() for ch in c) and any(ch.isalpha() for ch in c)
    if not callish(de) or (not icq and not callish(to)):
        return None
    if icq:
        iflip, n12, c58 = 0, 0, de
    else:
        iflip = 1 if de.startswith("<") else 0
        c12 = (de if iflip else to).strip("<>")
        c58 = (to if iflip else de).strip("<>")
        h = call_hashes(c12)
        if not h:
            return None
        n12 = h[1]
    if len(c58) > 11:
        return None
    n58 = 0
    for ch in c58:
        j = A_AN_SP_SL.find(ch)
        if j < 0:
            return None
        n58 = n58 * 38 + j
    n58 *= 1                                    # left aligned as WSJT-X: no padding (right aligned on unpack)
    if hashes is not None:
        hashes.save(c58)
        if not icq:
            hashes.save(c12)
    nrpt = 0 if icq else {"RRR": 1, "RR73": 2, "73": 3}.get(extra, 0)
    if not icq and extra and nrpt == 0:
        return None
    return int_bits(n12, 12) + int_bits(n58, 58) + [iflip] + int_bits(nrpt, 2) + [icq] + int_bits(4, 3)


def _pack_free(t):
    if len(t) > 13:
        raise ValueError("free text: at most 13 characters")
    v = 0
    for ch in t.ljust(13):
        j = A_FULL.find(ch)
        if j < 0:
            raise ValueError(f"character not allowed: {ch!r}")
        v = v * 42 + j
    return int_bits(v, 71) + [0, 0, 0] + [0, 0, 0]


def unpack_message(b, hashes=None):
    """77 bits -> text, or None if the type is not handled."""
    i3 = bits_int(b[74:77])
    n3 = bits_int(b[71:74])
    if i3 in (1, 2):
        a = unpack28(bits_int(b[0:28]), b[28], i3, hashes)
        c = unpack28(bits_int(b[29:57]), b[57], i3, hashes)
        if a is None or c is None:
            return None
        g = unpack_grid(bits_int(b[59:74]), b[58])
        return " ".join(x for x in (a, c, g) if x)
    if i3 == 4:
        n12 = bits_int(b[0:12])
        n58 = bits_int(b[12:70])
        iflip, nrpt, icq = b[70], bits_int(b[71:73]), b[73]
        s = ""
        for _ in range(11):
            s = A_AN_SP_SL[n58 % 38] + s
            n58 //= 38
        c58 = s.strip()
        if hashes is not None:
            hashes.save(c58)
        c12 = hashes.look(12, n12) if hashes else "<...>"
        if icq:
            return f"CQ {c58}"
        a, c = (c58, c12) if iflip else (c12, c58)
        return " ".join(x for x in (a, c, ("", "RRR", "RR73", "73")[nrpt]) if x)
    if i3 == 0 and n3 == 0:
        v = bits_int(b[0:71])
        s = ""
        for _ in range(13):
            s = A_FULL[v % 42] + s
            v //= 42
        return s.strip()
    if i3 == 0 and n3 == 5:
        return "TLM " + format(bits_int(b[0:71]), "018X")
    return None


# ---- tones and waveform --------------------------------------------------------------------------------------------
def tones_for(cw, proto=FT8):
    p = PROTO[proto]
    out = np.zeros(p["nn"], np.int64)
    for s, t in p["sync"]:
        out[s] = t
    gray = GRAY8 if proto == FT8 else GRAY4
    nb = p["bits"]
    for i, s in enumerate(p["data"]):
        out[s] = gray[bits_int(cw[nb * i:nb * i + nb])]
    return out


def encode_message(text, proto=FT8, hashes=None):
    """Text -> (channel tones, 77 bits)."""
    b = pack_message(text, hashes)
    return tones_for(encode174(b, proto), proto), b


def _gfsk_pulse(bt, t):
    k = math.pi * math.sqrt(2.0 / math.log(2.0))
    from math import erf
    return np.array([(erf(k * bt * (x + 0.5)) - erf(k * bt * (x - 0.5))) / 2 for x in t])


def synth(tones, f0, proto=FT8, fs=FS, amp=1.0):
    """GFSK audio of a tone sequence at base frequency f0 (Hz). Continuous phase, ramped ends."""
    phase, env = synth_phase(tones, f0, proto, fs)
    return (amp * env * np.sin(phase)).astype(np.float32)


_PULSES = {}


def synth_phase(tones, f0, proto=FT8, fs=FS):
    """Phase (rad) and envelope (ramps) of the GFSK signal."""
    p = PROTO[proto]
    nsps = int(round(p["sym_s"] * fs))
    n = len(tones)
    key = (proto, fs)
    if key not in _PULSES:
        _PULSES[key] = _gfsk_pulse(p["bt"], np.arange(3 * nsps) / nsps - 1.5)
    pulse = _PULSES[key]
    hm = 2 * math.pi / nsps
    dphi = np.full((n + 2) * nsps, 2 * math.pi * f0 / fs)
    ext = np.concatenate([[tones[0]], tones, [tones[-1]]])
    for i, tn in enumerate(ext):
        dphi[i * nsps:i * nsps + 3 * nsps] += hm * tn * pulse[:min(3 * nsps, len(dphi) - i * nsps)]
    dphi = dphi[nsps:nsps + n * nsps]
    phase = np.concatenate([[0.0], np.cumsum(dphi)[:-1]])
    env = np.ones(len(phase))
    r = nsps // 8
    ramp = (1 - np.cos(np.linspace(0, math.pi, r))) / 2
    env[:r] *= ramp
    env[-r:] *= ramp[::-1]
    return phase, env


def slot_audio(messages, proto=FT8, fs=FS, snr_db=None, seed=0, length_s=None):
    """Test helper: one slot with signals [(text, f0 Hz, dt s, snr dB 2500 Hz)] + white noise."""
    p = PROTO[proto]
    n = int((length_s or p["slot_s"]) * fs)
    rng = np.random.default_rng(seed)
    sig = rng.normal(0, 1, n)                           # noise: unit power in fs/2
    for text, f0, dt, snr in messages:
        tn, _b = encode_message(text, proto)
        y = synth(tn, f0, proto, fs).astype(np.float64)
        noise_2500 = 2500 / (fs / 2)                     # noise power in 2500 Hz
        a = math.sqrt(2 * noise_2500 * 10 ** (snr / 10))
        i0 = int((p["start_s"] + dt) * fs)
        seg = y * a
        if i0 < 0:
            seg, i0 = seg[-i0:], 0
        m = min(len(seg), n - i0)
        sig[i0:i0 + m] += seg[:m]
    return (sig / 8).astype(np.float32)


# ---- decoder ---------------------------------------------------------------------------------------------------------
class Decode:
    __slots__ = ("proto", "text", "snr", "dt", "freq", "bits", "tones", "score", "pass_no", "ap", "_j")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    def __repr__(self):
        return f"{self.snr:+3d} {self.dt:+.1f} {self.freq:6.0f} {self.text}"


def spectrogram(audio, proto):
    """Power (linear) at half a symbol x half a tone: rows = time steps, cols = bins of spacing/2."""
    p = PROTO[proto]
    nsps = p["sps"]
    nfft, hop = 2 * nsps, nsps // 2
    a = np.asarray(audio, np.float64)
    nt = max(1, (len(a) - nfft) // hop + 1)
    win = np.hanning(nfft)
    idx = np.arange(nfft)[None, :] + hop * np.arange(nt)[:, None]
    frames = a[np.minimum(idx, len(a) - 1)] * win
    X = np.fft.rfft(frames, axis=1)
    return (X.real ** 2 + X.imag ** 2), hop, FS / nfft


class Decoder:
    """Decoder of one slot of audio at 12 kHz. f_lo/f_hi = audio band searched (Hz)."""

    def __init__(self, proto=FT8, f_lo=200.0, f_hi=3000.0, max_cand=160, min_score=2.5, iters=30, passes=2, deep=False):
        self.deep = deep                             # v0.70.0: weak signals too (ftx_deep.py), slower
        self.proto, self.f_lo, self.f_hi = proto, f_lo, f_hi
        self.max_cand, self.min_score, self.iters, self.passes = max_cand, min_score, iters, passes
        self.hashes = CallHash()

    def candidates(self, P, hop, binhz):
        p = PROTO[self.proto]
        nt_sym = p["tones"]
        D = 10 * np.log10(P + 1e-12)
        pad = 2 * 12
        fill = np.median(D)
        Dp = np.vstack([np.full((pad, D.shape[1]), fill), D, np.full((2 * p["nn"] + pad, D.shape[1]), fill)])
        c0 = max(1, int(self.f_lo / binhz))
        c1 = min(D.shape[1] - 2 * nt_sym - 2, int(self.f_hi / binhz))
        if c1 <= c0:
            return []
        nt = max(1, D.shape[0] + pad - p["nn"])
        nf = c1 - c0
        score = np.zeros((nt, nf))
        cnt = 0
        last = {}
        for s, tone in p["sync"]:
            r = 2 * s
            col = c0 + 2 * tone
            here = Dp[r:r + nt, col:col + nf]
            terms = []
            if tone > 0:
                terms.append(Dp[r:r + nt, col - 2:col - 2 + nf])
            if tone < nt_sym - 1:
                terms.append(Dp[r:r + nt, col + 2:col + 2 + nf])
            if r >= 2:
                terms.append(Dp[r - 2:r - 2 + nt, col:col + nf])
            terms.append(Dp[r + 2:r + 2 + nt, col:col + nf])
            for tm in terms:
                score += here - tm
                cnt += 1
        score /= max(cnt, 1)
        # local maxima over 3x3, above the threshold
        sp = np.pad(score, 1, constant_values=-1e9)
        mx = np.max(np.stack([sp[1 + dy:1 + dy + nt, 1 + dx:1 + dx + nf]
                              for dy in (-1, 0, 1) for dx in (-1, 0, 1)]), axis=0)
        ok = (score >= mx) & (score >= self.min_score)
        ys, xs = np.nonzero(ok)
        order = np.argsort(-score[ys, xs])[:self.max_cand]
        return [(int(ys[i]) - pad, int(xs[i]) + c0, float(score[ys[i], xs[i]])) for i in order]

    def tone_matrix(self, D, t, f):
        """dB of every tone of every symbol of a candidate: (nn, tones)."""
        p = PROTO[self.proto]
        rows = t + 2 * np.arange(p["nn"])
        cols = f + 2 * np.arange(p["tones"])
        valid = (rows >= 0) & (rows < D.shape[0])
        out = np.full((p["nn"], p["tones"]), self._fill)
        out[valid] = D[rows[valid]][:, cols]
        return out

    def soft_bits(self, M):
        """Soft bits: log of the summed power of the tones with the bit at 1 minus with the bit at 0 (log-sum-exp
        of the levels; measured on real 20 m recordings slightly better than the best-tone difference)."""
        p = PROTO[self.proto]
        data = M[p["data"]]
        gray = GRAY8 if self.proto == FT8 else GRAY4
        x = data[:, list(gray)] * (math.log(10) / 10)      # x[:, j] = ln(power) of the tone carrying the value j
        x = x - x.max(1, keepdims=True)
        e = np.exp(x)
        nb = p["bits"]
        vals = np.arange(2 ** nb)
        llr = np.zeros((len(p["data"]), nb))
        for k in range(nb):
            bit = (vals >> (nb - 1 - k)) & 1
            llr[:, k] = np.log(e[:, bit == 1].sum(1) + 1e-30) - np.log(e[:, bit == 0].sum(1) + 1e-30)
        llr = llr.reshape(-1)
        var = np.var(llr)
        if var > 0:
            llr *= math.sqrt(24.0 / var)
        return llr

    SNR_K, SNR_C = 1.0, -26.8                             # set on synthetic signals of known S/N in 2500 Hz (0..-18 dB)

    def snr_of(self, P, rows, f, tn):
        """S/N in 2500 Hz: mean power of the sent tones against the median of the band at the same moments."""
        if not len(rows):
            return -30.0
        sig = P[rows, f + 2 * tn].mean()
        noi = float(np.median(P[rows][:, self._b0:self._b1]))
        r = max(sig / max(noi, 1e-30) - 1, 1e-4)
        wide = 10 * math.log10(PROTO[self.proto]["spacing"] / 6.25)      # FT4 bins 3.3 x wider than FT8
        return self.SNR_K * 10 * math.log10(r) + self.SNR_C + wide

    def decode(self, audio, t_offset_s=0.0, first=None, mycall="", dxcall="", stop=lambda: False):
        """All messages in one slot. audio starts at the slot start (+ t_offset_s). v0.70.0: with deep, first(list) is
        called with the fast decodes, then the weak signals are searched; mycall / dxcall = a priori decoding."""
        p = PROTO[self.proto]
        a = np.asarray(audio, np.float64).copy()
        found, seen = [], set()
        for pass_no in range(1, self.passes + 1):
            P, hop, binhz = spectrogram(a, self.proto)
            D = 10 * np.log10(P + 1e-12)
            self._fill = float(np.median(D))
            self._b0, self._b1 = int(self.f_lo / binhz), int(self.f_hi / binhz)
            new = []
            for t, f, sc in self.candidates(P, hop, binhz):
                M = self.tone_matrix(D, t, f)
                llr = self.soft_bits(M)
                cw, err = bp_decode(llr, self.iters)
                if err or not check_crc(cw):
                    continue
                b = list(cw[:77])
                if self.proto in FOUR_TONES:
                    b = [x ^ y for x, y in zip(b, ft4_xor_bits())]
                if not any(b):
                    continue
                text = unpack_message(b, self.hashes)
                if text is None:
                    text = f"[i3={bits_int(b[74:77])} n3={bits_int(b[71:74])}]"
                if text in seen:
                    continue
                seen.add(text)
                tn = tones_for(cw, self.proto) if self.proto == FT8 else tones_for(encode174(b, self.proto), self.proto)
                rows = t + 2 * np.arange(p["nn"])
                ok = (rows >= 0) & (rows < P.shape[0])
                snr = self.snr_of(P, rows[ok], f, tn[ok])
                d = Decode(proto=self.proto, text=text, snr=int(round(max(-30, min(49, snr)))),
                           dt=t * hop / FS - p["start_s"] + t_offset_s, freq=f * binhz, bits=b, tones=tn,
                           score=sc, pass_no=pass_no)
                refine(a, d, self.proto, t_offset_s)      # exact time and frequency (report and subtraction)
                new.append(d)
            found += new
            if not new or (pass_no == self.passes and not self.deep):
                break
            for d in new:
                subtract(a, d, self.proto)
        if self.deep:
            if first is not None:
                first(list(found))
            import ftx_deep
            found += ftx_deep.decode(self, a, found, t_offset_s, mycall, dxcall, stop)
        return found


def _reference(d, proto):
    """Complex reference of a decoded signal at 0 Hz offset error: (z, envelope)."""
    phase, env = synth_phase(d.tones, d.freq, proto, FS)
    return env * np.exp(1j * phase)


def _metric(audio, z, j, dfs, qn, chunk_q):
    """Correlation of the audio with the reference starting at sample j, for each frequency error in dfs (Hz):
    sums over quarter symbols (phase almost constant within), rotated by -df, added coherently over chunk_q
    quarters (8 symbols) and in power over the chunks: tolerant to the small frequency errors left. -1 = outside."""
    a0, b0 = max(0, j), min(len(audio), j + len(z))
    if b0 - a0 < len(z) // 2:
        return np.full(len(dfs), -1.0)
    prod = audio[a0:b0] * np.conj(z[a0 - j:b0 - j])
    n = len(prod) // qn
    q = prod[:n * qn].reshape(n, qn).sum(1)
    t = (np.arange(n) + 0.5) * qn / FS
    rot = np.exp(-2j * np.pi * np.outer(dfs, t)) * q[None, :]
    m = n // chunk_q
    if m == 0:
        return np.abs(rot.sum(1)) ** 2
    c = rot[:, :m * chunk_q].reshape(len(dfs), m, chunk_q).sum(2)
    return (np.abs(c) ** 2).sum(1)


def refine(audio, d, proto, t_offset_s=0.0):
    """v0.62.0: time (+-1 symbol) and frequency (+-1/2 tone) of a decoded signal from the correlation with its
    own waveform; the spectrogram grid alone gives dt in 1/2 symbol and f in 1/2 tone steps (the subtraction
    then left most of the signal in)."""
    p = PROTO[proto]
    nsps, sp = p["sps"], p["spacing"]
    z = _reference(d, proto)
    qn, cq = max(1, nsps // 4), 32
    j0 = int(round((d.dt - t_offset_s + p["start_s"]) * FS))
    best = (-1.0, j0, 0.0)
    for jspan, jstep, fc_span, fstep in ((nsps, nsps // 8, sp / 2, sp / 16), (nsps // 8, nsps // 64, sp / 16, sp / 128)):
        jc, fc = best[1], best[2]
        dfs = np.arange(fc - fc_span, fc + fc_span + 1e-9, fstep)
        for j in range(jc - jspan, jc + jspan + 1, max(1, jstep)):
            m = _metric(audio, z, j, dfs, qn, cq)
            k = int(np.argmax(m))
            if m[k] > best[0]:
                best = (float(m[k]), j, float(dfs[k]))
    _c, j, df = best
    d.dt = round(j / FS - p["start_s"] + t_offset_s, 2)
    d.freq = d.freq + df
    d._j = j - int(round(t_offset_s * FS))


def subtract(audio, d, proto):
    """Removes a decoded signal from the audio (after refine): amplitude and phase followed with a one symbol
    average."""
    p = PROTO[proto]
    nsps = p["sps"]
    z = _reference(d, proto)
    j = getattr(d, "_j", None)
    if j is None:
        j = int(round((d.dt + p["start_s"]) * FS))
    a0, b0 = max(0, j), min(len(audio), j + len(z))
    if b0 <= a0:
        return
    zz = z[a0 - j:b0 - j]
    seg = audio[a0:b0]
    c = _avg(seg * np.conj(zz), nsps) * 2              # complex amplitude, one symbol average
    audio[a0:b0] = seg - (c * zz).real


def _avg(x, n):
    """Centred moving average over n samples (cumulative sums)."""
    c = np.concatenate([[0.0], np.cumsum(x)])
    h = n // 2
    i = np.arange(len(x))
    lo, hi = np.maximum(i - h, 0), np.minimum(i + h, len(x))
    return (c[hi] - c[lo]) / (hi - lo)


def decode_wav(path, proto=FT8, **kw):
    import wave
    with wave.open(str(path), "rb") as w:
        fs, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    a = np.frombuffer(raw, {2: np.int16, 4: np.int32}[sw]).astype(np.float64)
    if ch > 1:
        a = a.reshape(-1, ch)[:, 0]
    if fs != FS:                                       # files at other rates: linear interpolation
        n2 = int(len(a) * FS / fs)
        a = np.interp(np.arange(n2) * fs / FS, np.arange(len(a)), a)
    return Decoder(proto, **kw).decode(a / 32768.0)
