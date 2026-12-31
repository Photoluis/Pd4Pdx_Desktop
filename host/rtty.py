"""RTTY / FSK demodulator (audio at sstv.FS) for the balloon and QO-100 NB downlinks: 50..1200 baud, 7 or 8 data
bits, 1 / 1.5 / 2 stop bits, mark/space found by itself in the audio spectrum (or set by hand), reverse.

Two exact mixers to 0 Hz at the mark and space tones, moving average over one bit (the matched filter of a
rectangular bit), decision = |mark|^2 - |space|^2 normalised by their sum (independent of the level); UART framing on
the sample stream: idle mark, start bit = falling edge confirmed at half a bit, every bit sampled in its middle, stop
bit checked (bytes with a bad stop bit are kept but counted)."""
import numpy as np

import sstv

FS = sstv.FS
BAUDS = (50, 75, 100, 150, 200, 300, 600, 1200)


def find_tones(audio, baud, fs=FS, lo=300.0, hi=2800.0):
    """(mark, space) Hz from the strongest pair of peaks with a plausible shift (>= baud * 0.7), or None."""
    x = np.asarray(audio, np.float32)
    if len(x) < fs // 2:
        return None
    n = 4096
    segs = x[:len(x) // n * n].reshape(-1, n) * np.hanning(n)
    p = np.mean(np.abs(np.fft.rfft(segs, axis=1)) ** 2, 0)
    f = np.fft.rfftfreq(n, 1 / fs)
    sel = (f >= lo) & (f <= hi)
    p, f = p[sel], f[sel]
    k = max(1, int(25 / (fs / n)))                                       # 25 Hz smoothing
    ps = np.convolve(p, np.ones(2 * k + 1) / (2 * k + 1), "same")
    floor = np.median(ps)
    peaks = [i for i in range(1, len(ps) - 1) if ps[i] >= ps[i - 1] and ps[i] >= ps[i + 1] and ps[i] > 6 * floor]
    peaks.sort(key=lambda i: -ps[i])
    peaks = peaks[:8]
    best = None
    for a in range(len(peaks)):
        for b in range(a + 1, len(peaks)):
            fa, fb = f[peaks[a]], f[peaks[b]]
            if abs(fa - fb) < max(baud * 0.7, 60) or abs(fa - fb) > 1500:
                continue
            score = min(ps[peaks[a]], ps[peaks[b]])
            if best is None or score > best[0]:
                best = (score, peaks[a], peaks[b])
    if not best:
        return None

    # the FSK spectrum peaks are not exactly on the tones (modulation index): refine with the histogram of the
    # instantaneous frequency (where the signal is strong), its mode within +-100 Hz of each spectral peak
    X = np.fft.fft(x)
    X[len(x) // 2 + 1:] = 0
    X[1:len(x) // 2] *= 2
    z = np.fft.ifft(X)
    lag = 2
    inst = np.angle(z[lag:] * np.conj(z[:-lag])) * fs / (2 * np.pi * lag)
    m = max(1, int(fs / baud / 4))
    inst = np.convolve(inst, np.ones(m) / m, "same")
    env = np.abs(z[lag:])
    inst = inst[env > np.median(env)]

    def mode(f0):
        sel = inst[np.abs(inst - f0) <= 100]
        if len(sel) < 50:
            return float(f0)
        h, e = np.histogram(sel, bins=np.arange(f0 - 100, f0 + 102, 2.0))
        h = np.convolve(h, np.ones(5) / 5, "same")
        return float(e[np.argmax(h)] + 1.0)
    fa, fb = mode(f[best[1]]), mode(f[best[2]])
    return max(fa, fb), min(fa, fb)


class Rtty:
    """feed(audio) -> list of bytes decoded. mark = the higher tone unless `reverse`."""

    def __init__(self, baud=300, bits=8, stop=2.0, mark=None, space=None, reverse=False, fs=FS):
        self.fs, self.baud, self.bits, self.stop = fs, float(baud), int(bits), float(stop)
        self.reverse = reverse
        self.spb = fs / self.baud                                       # samples per bit
        self.auto = mark is None or space is None
        self.mark, self.space = (mark, space) if not self.auto else (None, None)
        self.ph = [0.0, 0.0]
        self.win = max(2, int(round(self.spb)))
        self.tail = [np.zeros(0, np.complex64), np.zeros(0, np.complex64)]
        self.hist = np.zeros(0, np.float32)                              # audio kept for the tone search
        self.d = np.zeros(0, np.float32)                                 # decisions not yet used by the UART
        self.state, self.pos, self.byte, self.nbit = "idle", 0.0, 0, 0
        self.prev = 1.0
        self.bytes_ok = self.bytes_bad = 0
        self.level = 0.0

    def set_tones(self, mark, space):
        self.mark, self.space = mark, space
        self.ph = [0.0, 0.0]

    def _mix(self, x, k, f):
        n = len(x)
        w = 2 * np.pi * f / self.fs
        ph = self.ph[k] + w * np.arange(n)
        self.ph[k] = float((self.ph[k] + w * n) % (2 * np.pi))
        return x * np.exp(-1j * ph).astype(np.complex64)

    def _energy(self, y, k):
        """Moving average over one bit, continuous across blocks."""
        z = np.concatenate([self.tail[k], y])
        c = np.concatenate([[0], np.cumsum(z)])
        out = (c[self.win:] - c[:-self.win]) / self.win
        self.tail[k] = z[-(self.win - 1):] if self.win > 1 else np.zeros(0, np.complex64)
        return np.abs(out[-len(y):]) ** 2 if len(out) >= len(y) else np.abs(out) ** 2

    def feed(self, x):
        x = np.asarray(x, np.float32)
        if self.auto:
            self.hist = np.concatenate([self.hist, x])[-self.fs * 4:]
            if self.mark is None and len(self.hist) >= self.fs * 2:
                t = find_tones(self.hist, self.baud, self.fs)
                if t:
                    self.set_tones(*t)
                    x = self.hist                     # decode also the audio used to find the tones
            if self.mark is None:
                return []
        em = self._energy(self._mix(x, 0, self.mark), 0)
        es = self._energy(self._mix(x, 1, self.space), 1)
        n = min(len(em), len(es))
        d = (em[:n] - es[:n]) / (em[:n] + es[:n] + 1e-12)
        if self.reverse:
            d = -d
        self.level = float(np.mean(em[:n] + es[:n])) if n else 0.0
        self.d = np.concatenate([self.d, d.astype(np.float32)])
        return self._uart()

    def _uart(self):
        out = []
        d, spb = self.d, self.spb
        i = 0.0
        while True:
            if self.state == "idle":
                j = int(i)
                if j >= len(d):
                    break
                seg = d[j:]
                prev = np.concatenate([[self.prev], seg[:-1]])
                edges = np.nonzero((prev > 0) & (seg <= 0))[0]
                if not len(edges):
                    self.prev = float(d[-1])
                    i = len(d)
                    break
                i = j + edges[0]
                self.state, self.pos = "start", i + spb / 2               # centre of the start bit
                self.prev = -1.0
            elif self.state == "start":
                if self.pos >= len(d):
                    break
                if d[int(self.pos)] > 0:                                  # glitch: back to idle
                    self.state = "idle"
                    i = self.pos
                    self.prev = 1.0
                    continue
                self.byte, self.nbit = 0, 0
                self.pos += spb
                self.state = "data"
            elif self.state == "data":
                if self.pos >= len(d):
                    break
                if d[int(self.pos)] > 0:
                    self.byte |= 1 << self.nbit
                self.nbit += 1
                self.pos += spb
                if self.nbit == self.bits:
                    self.state = "stop"
            elif self.state == "stop":
                if self.pos >= len(d):
                    break
                if d[int(self.pos)] > 0:
                    self.bytes_ok += 1
                else:
                    self.bytes_bad += 1
                out.append(self.byte)
                # look for the next start bit from the middle of the stop bit (1.5 / 2 stop bits included)
                i = self.pos
                self.prev = 1.0
                self.state = "idle"
        used = int(min(i if self.state == "idle" else self.pos, len(d))) - 2
        if used > 0:
            self.d = d[used:]
            if self.state != "idle":
                self.pos -= used
        return out


def encode(data, baud=300, bits=8, stop=2.0, mark=1700.0, space=1250.0, fs=FS, lead_s=1.0, amplitude=0.5):
    """FSK audio of a byte string (tests and the TX side): phase-continuous tones."""
    f = freq_track(data, baud, bits, stop, mark, space, fs, lead_s)
    return (amplitude * np.sin(np.cumsum(2 * np.pi * f / fs, dtype=np.float64))).astype(np.float32)


def freq_track(data, baud=300, bits=8, stop=2.0, mark=1700.0, space=1250.0, fs=FS, lead_s=1.0):
    """Tone frequency per sample of the FSK of `data` (mark idle before and after): sdr_tx builds the SSB IQ."""
    spb = fs / baud
    seq = [1] * int(lead_s * baud)
    for b in data:
        seq += [0] + [(b >> k) & 1 for k in range(bits)] + [1] * int(np.ceil(stop))
    seq += [1] * int(baud * 0.3)
    n = int(len(seq) * spb)
    idx = np.minimum((np.arange(n) / spb).astype(int), len(seq) - 1)
    return np.where(np.asarray(seq)[idx] == 1, mark, space).astype(np.float32)
