"""BPSK / DBPSK demodulator (v0.42.0) for the FUNcube 1200 bps telemetry and the QO-100 / AO-40 400 bps beacon
(Manchester). Complex baseband in, soft symbols out (positive = 1). Our own code, numpy only:
- frequency: coarse offset from the line of z^2 (FFT over a few seconds), then a Costas loop on the symbols;
- RRC matched filter (alpha 0.35 by default; Manchester: matched to the split pulse);
- timing: Gardner loop with a cubic (Farrow) interpolator at 2 samples per symbol.
Differential decoding (DBPSK) is done here: soft d_k = Re(y_k * conj(y_{k-1})) / |y|. No Qt."""
import numpy as np


def rrc(alpha, sps, span=8):
    t = (np.arange(-span * sps, span * sps + 1)) / sps
    h = np.zeros_like(t)
    for i, x in enumerate(t):
        if abs(x) < 1e-9:
            h[i] = 1 - alpha + 4 * alpha / np.pi
        elif alpha and abs(abs(x) - 1 / (4 * alpha)) < 1e-9:
            h[i] = alpha / np.sqrt(2) * ((1 + 2 / np.pi) * np.sin(np.pi / (4 * alpha)) +
                                         (1 - 2 / np.pi) * np.cos(np.pi / (4 * alpha)))
        else:
            h[i] = (np.sin(np.pi * x * (1 - alpha)) + 4 * alpha * x * np.cos(np.pi * x * (1 + alpha))) / \
                   (np.pi * x * (1 - (4 * alpha * x) ** 2))
    return (h / np.sqrt(np.sum(h ** 2))).astype(np.float32)


def coarse_offset(z, fs, max_hz=3000.0, power=2):
    """Carrier offset (Hz) of a BPSK signal from the line of z^power."""
    n = 1 << int(np.ceil(np.log2(max(len(z), 1024))))
    X = np.abs(np.fft.fft(np.asarray(z, np.complex64) ** power, n))
    f = np.fft.fftfreq(n, 1 / fs)
    m = np.abs(f) < max_hz * power
    k = int(np.argmax(np.where(m, X, 0)))
    return f[k] / power, float(X[k] / (np.median(X[m]) + 1e-20))


def estimate_baud(z, fs, nominal, span=0.01):
    """Symbol rate from the line of |z|^2 near `nominal` (+-span): recordings are often resampled (SatNOGS audio of
    FUNcube: 1203.8 Bd for 1200). Returns (baud, strength over the median)."""
    e = np.abs(np.asarray(z, np.complex64)) ** 2
    e = e - e.mean()
    n = 1 << int(np.ceil(np.log2(max(len(e), 1024)) + 2))
    X = np.abs(np.fft.rfft(e, n))
    f = np.fft.rfftfreq(n, 1 / fs)
    m = np.abs(f - nominal) < nominal * span
    if not m.any():
        return nominal, 0.0
    k = int(np.argmax(np.where(m, X, 0)))
    wide = np.abs(f - nominal) < nominal * 0.2
    return float(f[k]), float(X[k] / (np.median(X[wide]) + 1e-20))


class BpskDemod:
    """Stream: push(complex baseband at fs) -> soft symbols. fs must be >= 4 x baud.
    manchester: the symbol is a +/- split pulse (AO-40 / QO-100 400 bps beacon)."""

    def __init__(self, fs, baud, differential=True, manchester=False, alpha=0.35, loop_bw=0.01, costas_bw=0.02):
        self.fs, self.baud = float(fs), float(baud)
        self.differential, self.manchester = differential, manchester
        # Manchester: matched filter = the split pulse (+ half, - half): no ISI at the symbol instants and the Gardner
        # detector still sees the slope at the middle (checked by hand on the autocorrelation T-3|t|, |t|-T)
        self.sps_in = self.fs / self.baud
        self.slips = 0
        self.e_on = self.e_mid = 0.0                     # energies at the symbol and middle instants (false lock)
        if manchester:
            L = max(2, int(round(self.sps_in)))
            h = np.concatenate([np.ones(L // 2), -np.ones(L - L // 2)])
            self.h = (h / np.sqrt(L)).astype(np.float32)
        else:
            self.h = rrc(alpha, self.sps_in, 6)
        self.zi = np.zeros(len(self.h) - 1, np.complex64)
        # 2 samples per symbol after the matched filter (interpolated)
        self.mu = 0.0                                   # fractional position in input samples
        self.step = self.sps_in / 2                     # input samples per half symbol
        self.buf = np.zeros(0, np.complex64)
        self.pos = 0.0                                  # next sample time in buf (input samples)
        self.half = 0                                   # 0: on-time sample next, 1: mid sample next
        self.prev_on = 0j
        self.mid = 0j
        # Gardner loop (PI)
        zeta, bn = 0.707, loop_bw
        th = bn / (zeta + 1 / (4 * zeta))
        self.kp = 4 * zeta * th / (1 + 2 * zeta * th + th * th)
        self.ki = 4 * th * th / (1 + 2 * zeta * th + th * th)
        self.tacc = 0.0
        # Costas / FLL on the symbols
        th = costas_bw / (zeta + 1 / (4 * zeta))
        self.ckp = 4 * zeta * th / (1 + 2 * zeta * th + th * th)
        self.cki = 4 * th * th / (1 + 2 * zeta * th + th * th)
        self.phase = 0.0
        self.freq = 0.0                                 # rad per symbol
        self.nco = 0.0                                  # input NCO phase (rad)
        self.f_in = 0.0                                 # coarse offset (Hz), set from outside
        self.prev_sym = 1 + 0j
        self.level = 1e-12
        self.n_in = 0

    def set_offset(self, hz):
        self.f_in = float(hz)

    def push(self, z):
        z = np.asarray(z, np.complex64)
        if len(z) == 0:
            return np.zeros(0, np.float32)
        # remove the coarse offset
        n = np.arange(len(z))
        w = 2 * np.pi * self.f_in / self.fs
        z = z * np.exp(-1j * (self.nco + w * n)).astype(np.complex64)
        self.nco = float((self.nco + w * len(z)) % (2 * np.pi))
        # matched filter (streaming)
        x = np.concatenate([self.zi, z])
        y = np.convolve(x, self.h, "valid").astype(np.complex64)
        self.zi = x[-(len(self.h) - 1):]
        self.buf = np.concatenate([self.buf, y])
        out = []
        buf = self.buf
        p = self.pos
        nb = len(buf)
        while p + 2 < nb:
            i = int(p)
            f = p - i
            if i < 1:
                p += self.step
                continue
            # cubic (Catmull-Rom) interpolation
            a0, a1, a2, a3 = buf[i - 1], buf[i], buf[i + 1], buf[i + 2]
            s = a1 + 0.5 * f * (a2 - a0 + f * (2 * a0 - 5 * a1 + 4 * a2 - a3 + f * (3 * (a1 - a2) + a3 - a0)))
            if self.half == 0:
                on = s
                # Gardner error with the previous on-time and the mid sample
                e = ((self.prev_on - on) * np.conj(self.mid)).real
                lv = self.level
                e = max(-1.0, min(1.0, e / (lv * lv + 1e-20)))
                self.tacc = max(-0.1, min(0.1, self.tacc + self.ki * e))
                adj = self.kp * e + self.tacc
                adj = max(-0.1, min(0.1, adj))
                self.prev_on = on
                # symbol: carrier (Costas) for coherent use, level
                a_on = abs(on)
                self.level = (0.995 * self.level + 0.005 * a_on) if self.n_in > 20 else \
                    max(self.level * self.n_in / (self.n_in + 1) + a_on / (self.n_in + 1), 1e-12)
                self.n_in += 1
                r = on * np.exp(-1j * self.phase)
                err = np.sign(r.real) * r.imag / (abs(r) + 1e-20)
                self.freq += self.cki * err
                self.phase += self.freq + self.ckp * err
                if self.manchester:                       # locked half a symbol off? (middle stronger)
                    self.e_on = 0.99 * self.e_on + 0.01 * abs(on) ** 2
                    self.e_mid = 0.99 * self.e_mid + 0.01 * abs(self.mid) ** 2
                    if self.n_in > 300 and self.e_mid > 1.5 * self.e_on:
                        self.e_on, self.e_mid = self.e_mid, self.e_on
                        self.slips += 1
                        p += self.step
                if self.differential:
                    d = on * np.conj(self.prev_sym)
                    self.prev_sym = on
                    out.append(d.real / (self.level * self.level + 1e-20))
                else:
                    out.append(r.real / (self.level + 1e-20))
                self.half = 1
                p += self.step * (1 + adj)
            else:
                self.mid = s
                self.half = 0
                p += self.step
        keep = max(0, int(p) - 4)
        self.buf = buf[keep:]
        self.pos = p - keep
        return np.asarray(out, np.float32)


# --- test signals ---------------------------------------------------------------------------------------------------
def modulate(bits, fs, baud, differential=True, manchester=False, alpha=0.35):
    """Bits -> complex baseband at fs (test only). DBPSK: a 1 keeps the phase, a 0 flips it? No: the transmitted
    symbol is s_k = s_{k-1} * (+1 if bit else -1), so the receiver's Re(y_k y*_{k-1}) > 0 means 1."""
    bits = np.asarray(bits, np.int8)
    b = 2 * bits - 1
    if differential:
        s = np.cumprod(b).astype(np.float32)
    else:
        s = b.astype(np.float32)
    sps = fs / baud
    n = int(len(s) * sps) + 1
    t = np.arange(n) / sps
    k = np.minimum((t).astype(int), len(s) - 1)
    if manchester:
        frac = t - np.floor(t)
        x = s[k] * np.where(frac < 0.5, 1.0, -1.0)
        lp = rrc(alpha, sps / 2, 4)
        return np.convolve(x, lp, "same").astype(np.complex64)
    up = np.zeros(n, np.float32)
    idx = (np.arange(len(s)) * sps).astype(int)
    up[idx] = s
    return np.convolve(up, rrc(alpha, sps, 6), "same").astype(np.complex64)


class BlockDemod(BpskDemod):
    """Feed-forward timing (v0.42.0): for each block of N symbols the sampling phase that maximises the energy of
    the matched-filter output, searched near the previous one (the clock drift is followed block by block).
    Better than the Gardner loop at low S/N and on the Manchester pulse. Same push() / output as BpskDemod."""
    N = 128
    PHASES = 32

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.t0 = None                                   # position (input samples, in buf) of the next symbol
        self.drift = 0.0                                 # samples per block of timing drift (followed)

    def set_baud(self, baud):
        """A measured symbol rate (estimate_baud): the symbol spacing changes, the filter stays."""
        self.baud = float(baud)
        self.sps_in = self.fs / self.baud

    def push(self, z):
        z = np.asarray(z, np.complex64)
        if len(z) == 0:
            return np.zeros(0, np.float32)
        n = np.arange(len(z))
        w = 2 * np.pi * self.f_in / self.fs
        z = z * np.exp(-1j * (self.nco + w * n)).astype(np.complex64)
        self.nco = float((self.nco + w * len(z)) % (2 * np.pi))
        x = np.concatenate([self.zi, z])
        y = np.convolve(x, self.h, "valid").astype(np.complex64)
        self.zi = x[-(len(self.h) - 1):]
        self.buf = np.concatenate([self.buf, y])
        sps = self.sps_in
        out = []
        e = np.abs(self.buf) ** 2
        while True:
            need = (self.N + 2) * sps + 2
            start = 0.0 if self.t0 is None else self.t0
            if len(self.buf) - start < need:
                break
            if self.t0 is None:
                cands = np.arange(self.PHASES) * sps / self.PHASES
            else:                                        # near the predicted phase: +-1/4 symbol
                cands = self.t0 + self.drift + (np.arange(self.PHASES) - self.PHASES / 2) * sps / (2 * self.PHASES)
                cands = cands[cands >= 0]
            kk = np.arange(self.N) * sps
            best, bm = cands[0], -1.0
            for c in cands:
                m = float(np.sum(np.interp(c + kk, np.arange(len(e)), e)))
                if m > bm:
                    best, bm = c, m
            pos = best + kk
            idx = np.arange(len(self.buf))
            ys = np.interp(pos, idx, self.buf.real) + 1j * np.interp(pos, idx, self.buf.imag)
            lv = np.sqrt(np.mean(np.abs(ys) ** 2)) + 1e-20
            self.level = lv if self.n_in == 0 else 0.8 * self.level + 0.2 * lv
            self.n_in += len(ys)
            for v in ys:
                if self.differential:
                    d = v * np.conj(self.prev_sym)
                    self.prev_sym = v
                    out.append(d.real / (self.level * self.level))
                else:
                    r = v * np.exp(-1j * self.phase)
                    err = np.sign(r.real) * r.imag / (abs(r) + 1e-20)
                    self.freq += self.cki * err
                    self.phase += self.freq + self.ckp * err
                    out.append(r.real / self.level)
            if self.t0 is not None:                      # follow the drift (slowly)
                self.drift += 0.3 * (best - (self.t0 + self.drift))
                self.drift = max(-sps / 4, min(sps / 4, self.drift))
            nxt = best + self.N * sps
            cut = max(0, int(nxt) - int(2 * sps))
            self.buf = self.buf[cut:]
            e = e[cut:]
            self.t0 = nxt - cut
        return np.asarray(out, np.float32)
