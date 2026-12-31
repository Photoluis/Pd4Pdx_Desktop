"""Voice TX of Pd4Pdx Desktop (v0.35.0, phase 5b of the operating modes): microphone -> SSB / AM / FM IQ for the
ADALM-Pluto or the HackRF (through sdr_tx.PlutoSender / hackrf.HackrfSender, which pull blocks with next(n)), or an
IQ file (no RF, for the tests).

Chain (all ours, numpy only):
  microphone (any rate) -> anti-alias low-pass -> 12 kHz -> band-pass 250..2800 Hz -> mic gain -> compressor
  (optional, ~+20 dB max) -> soft clip
  USB / LSB: analytic signal by a complex band-pass FIR (only the upper sideband; LSB = conjugate), 12 kHz
  AM: (carrier + 0.8 x audio), 12 kHz
  FM: audio to 48 kHz, CTCSS tone added (optional), phase = integral of the deviation, 48 kHz
  -> polyphase interpolator (x200 or x50, Kaiser FIR, images below -70 dB) -> 2.4 MS/s -> +LO_OFFSET (the SDR LO
  sits 100 kHz below the dial, its leakage stays out of the channel) -> magnitude limiter (never over AMPLITUDE).
The microphone arrives in bursts: the IQ source keeps a small queue (silence when it is empty, the oldest audio
dropped when it grows over MAX_QUEUE_S). stop() ends with a 10 ms ramp."""
import collections
import threading
import time

import numpy as np

import sdr_tx

AF = 12000                     # audio rate of the chain
FM_AF = 48000
MODES = ("USB", "LSB", "AM", "FM")
CTCSS = (0.0, 67.0, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8,
         118.8, 123.0, 127.3, 131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 162.2, 167.9, 173.8, 179.9, 186.2, 192.8,
         203.5, 210.7, 218.1, 225.7, 233.6, 241.8, 250.3)
FM_DEVIATIONS = (2500.0, 5000.0)
MAX_QUEUE_S = 0.5
KEEP_QUEUE_S = 0.15


def lowpass(cut_hz, fs, taps, beta=8.0):
    t = np.arange(taps) - (taps - 1) / 2
    h = 2 * cut_hz / fs * np.sinc(2 * cut_hz / fs * t) * np.kaiser(taps, beta)
    return (h / h.sum()).astype(np.float64)


class Fir:
    """Streaming FIR (real or complex taps) with the history kept between blocks."""

    def __init__(self, h):
        self.h = np.asarray(h)
        self.hist = np.zeros(len(self.h) - 1, np.complex128 if np.iscomplexobj(self.h) else np.float64)

    def run(self, x):
        if len(x) == 0:
            return np.zeros(0, self.hist.dtype if not np.iscomplexobj(x) else np.complex128)
        if np.iscomplexobj(x) and not np.iscomplexobj(self.hist):
            self.hist = self.hist.astype(np.complex128)
        y = np.concatenate([self.hist, x])
        out = np.convolve(y, self.h, mode="valid")
        self.hist = y[len(y) - (len(self.h) - 1):]
        return out


class Interp:
    """Polyphase interpolator by `up` (complex): x at fs -> y at fs*up, FIR cut at 0.45 fs, image rejection ~70 dB."""

    def __init__(self, up, per_phase=16, cut=0.42):
        self.up = int(up)
        n = self.up * per_phase
        h = lowpass(cut / self.up, 1.0, n, beta=7.5) * self.up
        self.poly = h.reshape(per_phase, self.up).astype(np.float32)     # poly[j, p] = h[j*up + p]
        self.hist = np.zeros(per_phase - 1, np.complex64)

    def run(self, x):
        if len(x) == 0:
            return np.zeros(0, np.complex64)
        k = self.poly.shape[0]
        y = np.concatenate([self.hist, np.asarray(x, np.complex64)])
        out = np.zeros((len(x), self.up), np.complex64)
        for j in range(k):                                   # out[i, p] = sum_j x[i - j] h[j*up + p]
            out += y[k - 1 - j:k - 1 - j + len(x), None] * self.poly[j][None, :]
        self.hist = y[len(y) - (k - 1):]
        return out.reshape(-1)


# v0.51.0: voice processing. Equaliser profiles = (Hz, dB) points inside the 250..2800 Hz voice band.
EQ_PROFILES = {
    "flat": [],
    "dx": [(250, -10), (400, -6), (800, -2), (1500, 0), (2200, 5), (2700, 6)],          # punch for weak signals
    "ragchew": [(250, 2), (500, 2), (1000, 0), (2000, -1), (2700, -3)],                 # warm, easy listening
    "ssb_contest": [(250, -14), (500, -8), (900, -3), (1600, 1), (2300, 6), (2700, 7)],
    "fm": [(250, -4), (600, 0), (2000, 2), (2700, 3)],
}
EQ_NAMES = {"flat": "Flat", "dx": "DX (presence)", "ragchew": "Ragchew (warm)", "ssb_contest": "Contest SSB",
            "fm": "FM repeater"}
GATE_LEVELS = (0, -60, -55, -50, -45, -40, -35)           # dBFS of the band-passed microphone, 0 = off
COMP_DEPTHS = (6, 10, 15, 20, 26)                         # maximum gain of the compressor, dB


def eq_taps(points, fs=None, taps=129):
    """Linear-phase FIR from the (Hz, dB) points (straight lines in log frequency, ends held)."""
    fs = fs or AF
    if not points:
        h = np.zeros(taps)
        h[taps // 2] = 1.0
        return h
    n = 4096
    f = np.linspace(0, fs / 2, n // 2 + 1)
    fp = np.array([p[0] for p in points], float)
    gp = np.array([p[1] for p in points], float)
    g_db = np.interp(np.log10(np.maximum(f, 1.0)), np.log10(fp), gp)
    resp = 10 ** (g_db / 20)
    h = np.fft.irfft(resp, n)
    h = np.roll(h, taps // 2)[:taps] * np.kaiser(taps, 6.0)
    return h


class MicChain:
    """Microphone samples at `fs_in` -> processed audio at AF (band-pass, equaliser, noise gate, gain, compressor,
    soft clip) + meter."""

    def __init__(self, fs_in, gain_db=0.0, compressor=True, eq="flat", gate_db=0, comp_db=20,
                 wide=False):
        """wide = 80..5400 Hz: the speech coder of the digital voice wants all of it (v0.75.0)."""
        self.fs_in = float(fs_in)
        self.aa = Fir(lowpass(5500.0 if wide else 3400.0, self.fs_in, 127)) if self.fs_in > AF * 1.01 else None
        self.step = self.fs_in / AF
        self.t = 0.0
        self.last = np.zeros(1, np.float64)
        bp = lowpass(1275.0, AF, 255) * np.cos(2 * np.pi * 1525.0 / AF * (np.arange(255) - 127)) * 2
        if wide:
            bp = lowpass(5400.0, AF, 255) - lowpass(80.0, AF, 255)
        self.bp = Fir(bp)                                    # 250..2800 Hz
        self.gain = 10 ** (gain_db / 20)
        self.compressor = compressor
        self.comp_gain = 1.0
        self.peak_db, self.rms_db = -120.0, -120.0
        self.set_eq(eq)
        self.gate_db = float(gate_db)
        self.gate_gain = 1.0
        self.gate_open = True
        self.hang = 0.0
        self.comp_max = 10 ** (float(comp_db) / 20)

    def set_eq(self, name):
        self.eq_name = name if name in EQ_PROFILES else "flat"
        self.eq = Fir(eq_taps(EQ_PROFILES[self.eq_name])) if EQ_PROFILES[self.eq_name] else None

    def set_gate_db(self, db):
        self.gate_db = float(db)

    def set_comp_db(self, db):
        self.comp_max = 10 ** (float(db) / 20)

    def set_gain_db(self, db):
        self.gain = 10 ** (float(db) / 20)

    def resample(self, x):
        if abs(self.step - 1) < 1e-9:
            return x
        y = np.concatenate([self.last, x])
        n = int(np.floor((len(y) - 1 - self.t) / self.step)) + 1
        if n <= 0:
            self.last = y[-1:]
            self.t -= len(x)
            return np.zeros(0, np.float64)
        pos = self.t + self.step * np.arange(n)
        out = np.interp(pos, np.arange(len(y)), y)
        self.t = pos[-1] + self.step - (len(y) - 1)
        self.last = y[-1:]
        return out

    def run(self, x):
        x = np.asarray(x, np.float64)
        if self.aa is not None:
            x = self.aa.run(x)
        a = self.bp.run(self.resample(x))
        if len(a) == 0:
            return a
        if self.gate_db < 0:                                 # noise gate on the microphone level (before the gain)
            blk = AF // 100
            out = np.empty_like(a)
            for i in range(0, len(a), blk):
                seg = a[i:i + blk]
                lev = 20 * np.log10(float(np.sqrt(np.mean(seg ** 2))) + 1e-12)
                dt = len(seg) / AF
                if lev >= self.gate_db:
                    self.gate_open, self.hang = True, 0.25    # 250 ms hang: no chopped word ends
                elif lev < self.gate_db - 4:
                    self.hang -= dt
                    if self.hang <= 0:
                        self.gate_open = False
                want = 1.0 if self.gate_open else 0.03       # -30 dB when closed
                k = dt / (0.005 if want > self.gate_gain else 0.12)
                g0 = self.gate_gain
                self.gate_gain += (want - self.gate_gain) * min(1.0, k)
                out[i:i + blk] = seg * np.linspace(g0, self.gate_gain, len(seg))
            a = out
        if self.eq is not None:
            a = self.eq.run(a)
        a = a * self.gain
        if self.compressor:                                  # ~10 ms blocks: fast attack, 0.5 s release, +20 dB max
            out = np.empty_like(a)
            blk = AF // 100
            for i in range(0, len(a), blk):
                seg = a[i:i + blk]
                r = float(np.sqrt(np.mean(seg ** 2))) + 1e-9
                want = min(self.comp_max, 0.3 / r)
                if want < self.comp_gain:
                    self.comp_gain = want
                else:
                    self.comp_gain += (want - self.comp_gain) * (len(seg) / AF) / 0.5
                out[i:i + blk] = seg * self.comp_gain
            a = out
        a = np.tanh(a * 1.2) / np.tanh(1.2)                  # soft clip at full scale
        self.peak_db = 20 * np.log10(float(np.abs(a).max()) + 1e-9)
        self.rms_db = 20 * np.log10(float(np.sqrt(np.mean(a ** 2))) + 1e-9)
        return a


class VoiceIq:
    """Processed audio at AF (push) -> IQ at `rate` for the SDR senders (next(n)). finite=True: done when the queue
    is empty (files and tests); otherwise silence until stop()."""

    def __init__(self, mode="USB", fm_dev=2500.0, ctcss=0.0, rate=sdr_tx.RATE, offset_hz=sdr_tx.LO_OFFSET,
                 amplitude=sdr_tx.AMPLITUDE, finite=False, pace=False):
        if mode not in MODES:
            raise ValueError(f"voice TX mode {mode}")
        self.mode, self.fm_dev, self.ctcss = mode, float(fm_dev), float(ctcss)
        self.rate, self.off, self.amp, self.finite = float(rate), float(offset_hz), float(amplitude), finite
        self.fm = mode == "FM"
        self.base = FM_AF if self.fm else AF
        up = self.rate / self.base
        if abs(up - round(up)) > 1e-9:
            raise ValueError("rate must be a multiple of the audio rate")
        self.interp = Interp(int(round(up)))
        if mode in ("USB", "LSB"):                           # analytic band-pass 250..2850 Hz
            n = np.arange(255) - 127
            self.ssb = Fir(lowpass(1300.0, AF, 255) * np.exp(2j * np.pi * 1550.0 / AF * n) * 2)
        if self.fm:
            self.up4 = Interp(4, per_phase=24, cut=0.36)     # 12 -> 48 kHz (audio, real through the complex path)
            self.fm_phase = 0.0
            self.tone_phase = 0.0
        self.queue = collections.deque()
        self.queued = 0
        self.lock = threading.Lock()
        self.pending = np.zeros(0, np.complex128)            # baseband at self.base not yet interpolated
        self.out = np.zeros(0, np.complex64)                 # IQ at rate ready
        self.phase = 0.0
        self.pos = 0
        self.stopping = False
        self.finished = False
        self.ramp = 1.0
        self.dropped_s = 0.0
        self.pace = pace                                     # IQ file: real time (the senders write files at once)
        self.t0 = None

    # --- input ---------------------------------------------------------------------------------------------------
    def push(self, audio):
        a = np.asarray(audio, np.float64)
        if len(a) == 0:
            return
        with self.lock:
            self.queue.append(a)
            self.queued += len(a)
            if not self.finite and self.queued > MAX_QUEUE_S * AF:   # the microphone clock runs ahead: drop old audio
                while self.queued > KEEP_QUEUE_S * AF and self.queue:
                    old = self.queue.popleft()
                    self.queued -= len(old)
                    self.dropped_s += len(old) / AF

    def take(self, n):
        with self.lock:
            parts, got = [], 0
            while self.queue and got < n:
                a = self.queue.popleft()
                if got + len(a) > n:
                    self.queue.appendleft(a[n - got:])
                    a = a[:n - got]
                parts.append(a)
                got += len(a)
            self.queued -= got
        a = np.concatenate(parts) if parts else np.zeros(0, np.float64)
        if len(a) < n and not self.finite:
            a = np.concatenate([a, np.zeros(n - len(a))])
        return a

    def stop(self):
        self.stopping = True

    def ramping(self):
        """The final ramp may start (v0.75.0: the digital voice sends its last frames first)."""
        return self.stopping

    def done(self):
        return self.finished

    def seconds(self):
        return float("inf")

    # --- modulation ---------------------------------------------------------------------------------------------
    def baseband(self, a):
        """Audio at AF -> complex baseband at self.base (peak ~1)."""
        if self.mode == "USB":
            return self.ssb.run(a)
        if self.mode == "LSB":
            return np.conj(self.ssb.run(a))
        if self.mode == "AM":
            return (0.55 + 0.45 * np.clip(a, -1, 1)).astype(np.complex128)
        b = self.up4.run(a.astype(np.complex128)).real.astype(np.float64)       # FM at 48 kHz
        if self.ctcss > 0:
            t = np.arange(1, len(b) + 1) / FM_AF
            tone = 0.12 * np.sin(self.tone_phase + 2 * np.pi * self.ctcss * t)
            self.tone_phase = float((self.tone_phase + 2 * np.pi * self.ctcss * len(b) / FM_AF) % (2 * np.pi))
            b = 0.88 * np.clip(b, -1, 1) + tone
        ph = self.fm_phase + np.cumsum(2 * np.pi * self.fm_dev * np.clip(b, -1, 1) / FM_AF)
        if len(ph):
            self.fm_phase = float(ph[-1] % (2 * np.pi))
        return np.exp(1j * ph)

    def next(self, n):
        n = int(n)
        if self.finished or n <= 0:
            return np.zeros(0, np.complex64)
        if self.pace:
            if self.t0 is None:
                self.t0 = time.monotonic()
            ahead = self.pos / self.rate - (time.monotonic() - self.t0) - 0.2
            if ahead > 0:
                time.sleep(ahead)
        up = self.interp.up
        while len(self.out) < n:
            need = (n - len(self.out)) // up + 1
            a_n = need if not self.fm else max(1, need // 4 + 1)
            a = self.take(a_n)
            if len(a) == 0:                                  # finite source empty
                self.stopping = True
                break
            self.out = np.concatenate([self.out, self.interp.run(self.baseband(a))])
        y = self.out[:n]
        self.out = self.out[len(y):]
        if len(y) < n and self.ramping():
            y = np.concatenate([y, np.zeros(min(n - len(y), int(0.01 * self.rate)), np.complex64)])
        m = len(y)
        if m == 0:
            self.finished = True
            return y
        if not hasattr(self, "lo") or len(self.lo) < m:      # LO table: OFFSET is an exact divisor of the rate
            per = int(round(self.rate / np.gcd(int(self.rate), int(self.off)))) if self.off else 1
            reps = int(np.ceil((m + per) / per))
            self.lo = np.tile(np.exp(2j * np.pi * self.off * np.arange(per) / self.rate).astype(np.complex64), reps)
            self.lo_per = per
        k0 = self.pos % self.lo_per
        y = y * self.lo[k0:k0 + m] * np.float32(self.amp)
        mag = np.abs(y)
        over = mag > self.amp                                # limiter: never over the amplitude of the senders
        if over.any():
            y[over] *= self.amp / mag[over]
        if self.ramping():                                   # 10 ms ramp down, then finished
            k = int(0.01 * self.rate)
            r = np.clip(self.ramp - np.arange(1, m + 1) / k, 0.0, 1.0)
            self.ramp = float(r[-1])
            y = y * r
            if self.ramp <= 0:
                self.finished = True
        self.pos += m
        return y.astype(np.complex64)


def make_sender(kind, iq, dial_mhz, level_db, store=None, hackrf_amp=False, file_path="", log=print):
    """The SDR sender of the voice TX: 'pluto', 'hackrf' or 'file' (IQ file through the Pluto path, no RF)."""
    if kind == "hackrf":
        import hackrf
        return hackrf.HackrfSender(iq, dial_mhz, level_db, hackrf_amp, log=log)
    if kind == "plutoplus":                                  # v0.72.0
        return sdr_tx.plus_sender(iq, dial_mhz, level_db, store, log=log)
    import pluto
    uri = str(store.value("pluto_uri", pluto.DEFAULT_URI)) if store is not None else pluto.DEFAULT_URI
    if kind == "file":
        uri = "file:" + file_path
    return sdr_tx.PlutoSender(iq, dial_mhz, level_db, uri, log=log)
