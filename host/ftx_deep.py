"""v0.70.0 (the user, 31/12): deep decoding of the weak FT8 / FT4 signals, after the fast decoder of ftx.py has taken
the others out of the audio.

For each candidate: complex baseband at 32 samples per symbol, time and frequency from the Costas tones, then the
symbol spectra exactly on the symbols (the fast decoder uses a grid of half symbols and a window: ~2 dB less). Soft
bits from 1, 2 and 3 symbols together (coherent), sum-product decoding of all of them in one batch, then:
  OSD = ordered statistics decoding: the 91 most reliable independent bits give the code word, trying up to two errors
        among them;
  a priori = the bits already known are fixed: "CQ ...", "MYCALL ...", "MYCALL DXCALL ..." (as WSJT-X).
More decodings tried = more chances that the 14-bit CRC is right by accident: OSD and a priori results must also agree
with the received bits (limits measured on noise, see test_ftx.py) and be a normal message with believable calls."""
import math
import re

import numpy as np

import ftx

NS = 32                                               # baseband samples per symbol
G = np.concatenate([np.eye(91, dtype=np.uint8), ftx.GEN], 0).T.copy()        # 91 x 174, systematic
_E_CHK, _E_VAR = np.nonzero(ftx.NM_MASK)[0], ftx.NM_IDX[ftx.NM_MASK]
_BIT = np.zeros((174, 83 * 7), np.float32)             # edges -> variables
_BIT[ftx.NM_IDX.reshape(-1)[ftx.NM_MASK.reshape(-1)], np.nonzero(ftx.NM_MASK.reshape(-1))[0]] = 1.0


def bp_batch(llr, iters=25):
    """Sum-product on many words at once: llr (n, 174), > 0 = bit 1. Returns (bits, converged)."""
    n = len(llr)
    lam = -llr.astype(np.float32)
    C = np.zeros((n, 83, 7), np.float32)
    bits = np.zeros((n, 174), np.uint8)
    good = np.zeros(n, bool)
    live = np.arange(n)
    for _ in range(iters):
        tot = lam[live] + C.reshape(len(live), -1) @ _BIT.T
        b = (tot < 0).astype(np.uint8)
        e = b[:, ftx.NM_IDX]
        e[:, ~ftx.NM_MASK] = 0
        done = ~((e.sum(2) & 1).any(1))
        if done.any():
            bits[live[done]] = b[done]
            good[live[done]] = True
            keep = ~done
            live, tot, C = live[keep], tot[keep], C[keep]
            if not len(live):
                break
        V = np.tanh(np.clip(tot[:, ftx.NM_IDX] - C, -18, 18) * 0.5)
        V[:, ~ftx.NM_MASK] = 1.0
        V = np.where(np.abs(V) < 1e-7, 1e-7, V)
        C = 2 * np.arctanh(np.clip(np.prod(V, axis=2, keepdims=True) / V, -0.99999, 0.99999))
        C[:, ~ftx.NM_MASK] = 0.0
    return bits, good


def osd(llr, order=2):
    """The best code word with up to `order` errors in the most reliable basis: (bits, distance, hard errors)."""
    w = np.abs(llr)
    hard = (llr > 0).astype(np.uint8)
    perm = np.argsort(-w, kind="stable")
    M = np.packbits(G[:, perm], axis=1)                # rows as bytes: the elimination is a XOR
    basis, row = [], 0
    for c in range(174):
        col = (M[:, c >> 3] >> (7 - (c & 7))) & 1
        r = np.nonzero(col[row:])[0]
        if not len(r):
            continue
        r = r[0] + row
        if r != row:
            M[[row, r]] = M[[r, row]]
            col[[row, r]] = col[[r, row]]
        col[row] = 0
        M[col.astype(bool)] ^= M[row]
        basis.append(c)
        row += 1
        if row == 91:
            break
    R = np.unpackbits(M, axis=1)[:, :174]
    h, wp = hard[perm], w[perm]
    base = (h[basis] @ R) & 1
    diff = base ^ h
    s = np.where(diff, -wp, wp)                        # change of the distance when a bit of the word flips
    d0 = float(wp[diff.astype(bool)].sum())
    best = (d0, ())
    if order >= 1:
        Rf = R.astype(np.float32)
        d1 = Rf @ s
        k = int(np.argmin(d1))
        best = min(best, (d0 + float(d1[k]), (k,)))
        if order >= 2:                                 # flips of i and j: d1[i] + d1[j] - 2 sum(s over both)
            d2 = d1[:, None] + d1[None, :] - 2 * ((Rf * s) @ Rf.T)
            np.fill_diagonal(d2, 1e9)
            k = int(np.argmin(d2))
            best = min(best, (d0 + float(d2.flat[k]), (k // 91, k % 91)))
    word = base.copy()
    for k in best[1]:
        word ^= R[k]
    cw = np.zeros(174, np.uint8)
    cw[perm] = word
    return cw, best[0], int((word != h).sum())


class Front:
    """Baseband of the candidates from one FFT of the slot."""

    def __init__(self, audio, proto):
        p = self.p = ftx.PROTO[proto]
        self.dec = p["sps"] // NS
        m = {ftx.FT8: 3200, ftx.FT4: 5376, ftx.FT2: 5376}[proto]
        while m * self.dec < len(audio):
            m += 128
        self.m, self.n = m, m * self.dec
        self.X = np.fft.rfft(audio, self.n)
        self.fs = ftx.FS / self.dec
        self.bin = ftx.FS / self.n

    def baseband(self, f0):
        p, m = self.p, self.m
        k0 = int(round(f0 / self.bin))
        lo = int(1.5 * p["spacing"] / self.bin)
        hi = int((p["tones"] + 0.5) * p["spacing"] / self.bin)
        k = np.arange(-lo, hi)
        ok = (k0 + k > 0) & (k0 + k < len(self.X))
        Y = np.zeros(m, np.complex64)
        v = self.X[(k0 + k)[ok]]
        t = max(2, lo // 3)
        ramp = np.ones(len(k), np.float32)
        ramp[:t] = np.sin(np.linspace(0, np.pi / 2, t)) ** 2
        ramp[-t:] = ramp[:t][::-1]
        Y[k[ok]] = v * ramp[ok]
        return np.fft.ifft(Y).astype(np.complex64), k0 * self.bin


class Deep:
    def __init__(self, proto):
        self.proto, self.p = proto, ftx.PROTO[proto]
        p = self.p
        n = np.arange(NS)
        self.tone = np.exp(-2j * np.pi * np.outer(np.arange(p["tones"]), n) / NS).astype(np.complex64)
        self.sync_s = np.array([s for s, _t in p["sync"]])
        self.sync_t = np.array([t for _s, t in p["sync"]])
        gray = ftx.GRAY8 if proto == ftx.FT8 else ftx.GRAY4
        self.nb = p["bits"]
        g = np.array(gray)
        v = 2 ** self.nb
        # tones of each value of a group of 1, 2, 3 symbols (FT4: 1, 2, 4), and the bits of the value
        self.groups = []
        for size in ((1, 2, 3) if proto == ftx.FT8 else (1, 2, 4)):
            vals = np.arange(v ** size)
            digits = np.stack([(vals // v ** (size - 1 - i)) % v for i in range(size)], 1)
            bits = np.stack([(vals >> (size * self.nb - 1 - i)) & 1 for i in range(size * self.nb)], 1).astype(bool)
            self.groups.append((size, g[digits], bits))
        d = np.array(p["data"])                         # runs of consecutive data symbols
        self.runs = np.split(np.arange(len(d)), np.nonzero(np.diff(d) > 1)[0] + 1)
        self.data = d

    def powers(self, z, j0, df, symbols, fs):
        """|tone amplitude| of the Costas tones for the start samples j0 (array): (len(j0), symbols)"""
        idx = j0[:, None, None] + self.sync_s[symbols][None, :, None] * NS + np.arange(NS)[None, None, :]
        ok = (idx >= 0) & (idx < len(z))
        x = np.where(ok, z[np.clip(idx, 0, len(z) - 1)], 0)
        ref = self.tone[self.sync_t[symbols]] * np.exp(-2j * np.pi * df / fs * np.arange(NS)).astype(np.complex64)
        c = (x * ref[None]).sum(2)
        return c.real ** 2 + c.imag ** 2

    def align(self, z, j, fs):
        """Start sample and frequency error (Hz) of the best Costas sync near sample j."""
        every = np.arange(len(self.sync_s))
        js = j + np.arange(-20, 21, 2)
        j = int(js[np.argmax(self.powers(z, js, 0.0, every, fs).sum(1))])
        sp = self.p["spacing"]
        dfs = np.linspace(-0.5, 0.5, 11) * sp
        best = max(((float(self.powers(z, np.array([j]), df, every, fs).sum()), df) for df in dfs))
        df = best[1]
        js = j + np.arange(-3, 4)
        j = int(js[np.argmax(self.powers(z, js, df, every, fs).sum(1))])
        return j, df

    def symbols(self, z, j, df, fs):
        """Complex amplitude of every tone of every symbol (nn, tones), and how many Costas tones are the strongest."""
        nn = self.p["nn"]
        idx = j + np.arange(nn * NS)
        ok = (idx >= 0) & (idx < len(z))
        x = np.where(ok, z[np.clip(idx, 0, len(z) - 1)], 0) * np.exp(-2j * np.pi * df / fs * np.arange(nn * NS))
        c = x.reshape(nn, NS) @ self.tone.T
        a = np.abs(c)
        return c, a, int((a[self.sync_s].argmax(1) == self.sync_t).sum())

    def soft(self, c):
        """Soft bits (3, 174): from groups of 1, 2, 3 symbols, each normalised."""
        out = np.zeros((len(self.groups), 174), np.float32)
        cd = c[self.data]
        for gi, (size, tones, bits) in enumerate(self.groups):
            for run in self.runs:
                starts = np.arange(run[0], run[-1] + 1, size)
                starts = np.minimum(starts, run[-1] + 1 - size)       # the last group overlaps the one before
                amp = sum(cd[starts + i][:, tones[:, i]] for i in range(size))
                s = np.abs(amp)
                for b in range(size * self.nb):
                    v = s[:, bits[:, b]].max(1) - s[:, ~bits[:, b]].max(1)
                    out[gi, starts * self.nb + b] = v
        sd = np.sqrt((out ** 2).mean(1, keepdims=True) - out.mean(1, keepdims=True) ** 2)
        return out / np.maximum(sd, 1e-9) * 2.83


CALL = re.compile(r"^(?:[A-Z]{1,2}|[A-Z][0-9]|[0-9][A-Z]{1,2})[0-9][A-Z]{1,3}$")


def callish(c):
    c = c.strip("<>")
    if c in ("...", ""):
        return False
    return any(CALL.match(x) for x in re.split("/", c))


def believable(text):
    """Normal message: CQ or a call, a call, then grid / report / RRR / RR73 / 73. Everything else is refused after
    OSD or a priori decoding: a wrong word that passes the CRC is nearly always strange."""
    t = text.split()
    if not 2 <= len(t) <= 4 or "..." in text:
        return False
    if t[0] == "CQ":
        t = t[1:]
        if len(t) >= 2 and not callish(t[0]) and re.fullmatch(r"[A-Z]{1,4}|\d{3}", t[0]):
            t = t[1:]
        return bool(t) and callish(t[0]) and (len(t) == 1 or (len(t) == 2 and bool(re.fullmatch("[A-R]{2}[0-9]{2}", t[1]))))
    if len(t) not in (2, 3) or not callish(t[0]) or not callish(t[1]):
        return False
    if len(t) == 2:
        return True
    if re.fullmatch(r"R?[+-]\d\d", t[2]):
        return abs(int(t[2].lstrip("R"))) <= 35
    return bool(re.fullmatch(r"RRR|RR73|73|[A-R]{2}[0-9]{2}", t[2]))


def known_bits(proto, mycall="", dxcall="", hashes=None):
    """[(name, mask 174, value 174)] of the a priori hypotheses."""
    out = []
    xor = ftx.ft4_xor_bits() if proto in ftx.FOUR_TONES else [0] * 77

    def add(name, text, spans):
        try:
            b = ftx.pack_message(text, hashes)
        except Exception:
            return
        mask, val = np.zeros(174, bool), np.zeros(174, np.uint8)
        for a, z in spans:
            mask[a:z] = True
        val[:77] = [x ^ y for x, y in zip(b, xor)]
        if list(b[74:77]) == [0, 0, 1]:                # standard message only (i3 = 1)
            out.append((name, mask, val))
    add("CQ", "CQ K1ABC FN42", ((0, 29), (74, 77)))
    if mycall:
        add("MY", f"{mycall} K1ABC FN42", ((0, 29), (74, 77)))
        if dxcall and dxcall != mycall:
            add("DX", f"{mycall} {dxcall} RRR", ((0, 58), (74, 77)))
    return out


# limits for OSD / a priori words: hard errors among the 174 bits and distance per unit of reliability
MAX_HARD = {"osd": 34, "CQ": 34, "MY": 38, "DX": 50}
MAX_DIST = {"osd": 0.125, "CQ": 0.125, "MY": 0.16, "DX": 0.22}


def decode(dec, audio, found, t_offset_s=0.0, mycall="", dxcall="", stop=lambda: False, max_osd=60, trace=None):
    """The messages that the fast decoder left in `audio` (its signals already subtracted). dec = ftx.Decoder."""
    proto, p = dec.proto, ftx.PROTO[dec.proto]
    deep = Deep(proto)
    seen = {d.text for d in found}
    ap = known_bits(proto, mycall, dxcall, dec.hashes)
    out = []
    for round_no in range(2):
        P, hop, binhz = ftx.spectrogram(audio, proto)
        D = 10 * np.log10(P + 1e-12)
        dec._fill = float(np.median(D))
        dec._b0, dec._b1 = int(dec.f_lo / binhz), int(dec.f_hi / binhz)
        low, dec.min_score = dec.min_score, min(dec.min_score, 1.3)
        try:
            cands = dec.candidates(P, hop, binhz)
        finally:
            dec.min_score = low
        front = Front(audio, proto)
        items = []
        used = set()
        for t, f, sc in cands:
            if stop():
                return out
            z, f0 = front.baseband(f * binhz)
            j, df = deep.align(z, int(round((t * hop + p["sps"] / 2) / front.dec)), front.fs)
            key = (round(j / 8), round((f0 + df) / p["spacing"] * 4))
            if key in used:
                continue
            used.add(key)
            c, a, ns = deep.symbols(z, j, df, front.fs)
            if ns < len(deep.sync_s) * 0.33:
                continue
            items.append((j * front.dec, f0 + df, sc, ns, deep.soft(c)))
        if not items:
            break
        L = np.concatenate([it[4] for it in items])            # (3 n, 174)
        bits, good = bp_batch(L)
        ng = len(deep.groups)
        new, todo = [], []
        for i, it in enumerate(items):
            hit = None
            for g in range(ng):
                k = i * ng + g
                if good[k] and ftx.check_crc(bits[k]):
                    hit = (bits[k], "", g)
                    break
            if hit is None:
                todo.append(i)
            else:
                new += accept(dec, hit[0], it, "", seen, audio, P, hop, t_offset_s, strict=False)
        # a priori words: known bits fixed at a high reliability, BP in one batch
        if ap and todo:
            A, who = [], []
            for i in todo:
                for name, mask, val in ap:
                    for g in range(ng):
                        x = items[i][4][g].copy()
                        x[mask] = np.where(val[mask], 1, -1) * np.abs(x).max() * 1.05
                        A.append(x)
                        who.append((i, name, g))
            bits, good = bp_batch(np.array(A))
            taken = set()
            for k in np.nonzero(good)[0]:
                i, name, g = who[k]
                if i in taken or not ftx.check_crc(bits[k]):
                    continue
                if check(bits[k], items[i][4][g], name, trace):
                    r = accept(dec, bits[k], items[i], name, seen, audio, P, hop, t_offset_s)
                    if r:
                        new += r
                        taken.add(i)
            todo = [i for i in todo if i not in taken]
        todo.sort(key=lambda i: -items[i][3])
        for i in todo[:max_osd]:
            if stop():
                return out + new
            tried = [("osd", None, None)] + ([(n, m, v) for n, m, v in ap] if items[i][3] >= len(deep.sync_s) * 0.4 else [])
            done = False
            for name, mask, val in tried:
                for g in range(ng):
                    x = items[i][4][g]
                    if mask is not None:
                        x = x.copy()
                        x[mask] = np.where(val[mask], 1, -1) * np.abs(x).max() * 1.05
                    cw, _d, _h = osd(x)
                    if not cw.any() or not ftx.check_crc(cw) or not check(cw, items[i][4][g], name, trace):
                        continue
                    r = accept(dec, cw, items[i], name, seen, audio, P, hop, t_offset_s)
                    if r:
                        new += r
                        done = True
                        break
                if done:
                    break
        out += new
        if not new:
            break
        for d in new:
            ftx.subtract(audio, d, proto)
    return out


def check(cw, llr, name, trace=None):
    """The word against the received soft bits (without the known ones fixed)."""
    wrong = (llr > 0) != (cw > 0)
    hard = int(wrong.sum())
    dist = float(np.abs(llr)[wrong].sum() / np.abs(llr).sum())
    if trace is not None:
        trace.append((name, hard, dist, cw.copy()))
    return hard <= MAX_HARD[name] and dist <= MAX_DIST[name]


def accept(dec, cw, item, name, seen, audio, P, hop, t_offset_s, strict=True):
    proto, p = dec.proto, ftx.PROTO[dec.proto]
    b = [int(x) for x in cw[:77]]
    if proto in ftx.FOUR_TONES:
        b = [x ^ y for x, y in zip(b, ftx.ft4_xor_bits())]
    if not any(b):
        return []
    text = ftx.unpack_message(b, dec.hashes)
    if text is None or text in seen or (strict and not believable(text)):
        return []
    seen.add(text)
    tn = ftx.tones_for(cw, proto)
    start, f = item[0], item[1]
    d = ftx.Decode(proto=proto, text=text, snr=-24, dt=start / ftx.FS - p["start_s"] + t_offset_s, freq=f, bits=b,
                   tones=tn, score=item[2], pass_no=3, ap=name)
    ftx.refine(audio, d, proto, t_offset_s)
    rows = int(round((d._j - p["sps"] / 2) / hop)) + 2 * np.arange(p["nn"])
    ok = (rows >= 0) & (rows < P.shape[0])
    snr = dec.snr_of(P, rows[ok], int(round(d.freq / (ftx.FS / (2 * p["sps"])))), tn[ok])
    d.snr = int(round(max(-24, min(49, snr))))
    return [d]
