"""v0.75.0 (the user, 31/12): digital voice (DV) = RADE V1 / V2, the FreeDV mode heard on the QO-100 narrow band around
10489.640 MHz (and on HF). RADE = neural speech coder + OFDM, about 1.4 kHz of an SSB channel.

The codec is librade (https://github.com/freedv/rade_c, BSD-2-Clause, with a private Opus, BSD-3-Clause), loaded with
ctypes from sdr/rade (built by tools/build_rade.sh). Everything here is audio, no RF:
  Rx: receiver audio of the USB channel (12 kHz) -> 8 kHz -> modem -> features -> speech 16 kHz -> 12 kHz
  Tx: microphone audio (12 kHz) -> 16 kHz -> features -> modem 8 kHz (complex, the upper sideband) -> 12 kHz
V1 and V2 are two waveforms that do not understand each other: in AUTO both are searched and the one in sync speaks.
A RADE receiver takes only a small error of the dial: until one is in sync a bank of receivers shifted by OFFSETS looks
for the signal; then only that one runs. state()["foff"] = how far the signal is from the dial.
The end of an over is marked (EOO); in V1 it could carry the callsign, whose FreeDV coding is not done here."""
import ctypes as C
import os
import sys
import threading

import numpy as np

import voice_tx

HERE = os.path.dirname(os.path.abspath(__file__))
AF = 12000                                  # audio rate of the monitor and of the voice TX
FS_MODEM, FS_SPEECH = 8000, 16000
NB_FEATURES, FRAME = 36, 160                # features and samples of 10 ms of speech
V1, V2, AUTO = "RADE V1", "RADE V2", "AUTO"
MODES = (AUTO, V1, V2)
# FreeDV calling frequencies (list of freedv-gui); LSB below 10 MHz, USB above
CALLING_MHZ = {"160m": 1.870, "80m": 3.643, "40m": 7.177, "20m": 14.236, "17m": 18.118, "15m": 21.313, "12m": 24.933,
               "10m": 28.330, "qo100nb": 10489.640, "qo100": 10489.640}
OFFSETS = tuple(range(-300, 301, 60))        # Hz, receivers of the search
V2_BAND = (1062.0, 1938.0)                  # Hz of audio
HOLD_S = 0.36                               # s in sync before a receiver is chosen
FLAG_V2, FLAG_QUIET = 0x10, 0x08
_lib, _err = None, ""
_lock = threading.Lock()


class Comp(C.Structure):
    _fields_ = [("real", C.c_float), ("imag", C.c_float)]


def lib_path():
    p = os.environ.get("PD4PDX_RADE_LIB")
    return p or os.path.join(HERE, "..", "sdr", "rade", "librade.dll" if os.name == "nt" else "librade.so")


def load():
    """The library, or None (error() says why)."""
    global _lib, _err
    with _lock:
        if _lib is not None:
            return _lib
        path = os.path.abspath(lib_path())
        if not os.path.isfile(path):
            _err = "librade not found (tools/build_rade.sh)"
            return None
        try:
            lib = (C.WinDLL if sys.platform == "win32" else C.CDLL)(path)
            fp, vp, i = C.POINTER(C.c_float), C.c_void_p, C.c_int
            cp, ip, sp = C.POINTER(Comp), C.POINTER(C.c_int), C.POINTER(C.c_int16)
            for name, res, args in (
                    ("rade_initialize", None, ()), ("rade_open", vp, (C.c_char_p, i)), ("rade_close", None, (vp,)),
                    ("rade_version", i, ()), ("rade_version_minor", i, ()), ("rade_n_tx_out", i, (vp,)),
                    ("rade_n_tx_eoo_out", i, (vp,)), ("rade_nin_max", i, (vp,)), ("rade_n_features_in_out", i, (vp,)),
                    ("rade_n_eoo_bits", i, (vp,)), ("rade_tx", i, (vp, cp, fp)), ("rade_tx_eoo", i, (vp, cp)),
                    ("rade_nin", i, (vp,)), ("rade_rx", i, (vp, fp, ip, fp, cp)), ("rade_sync", i, (vp,)),
                    ("rade_freq_offset", C.c_float, (vp,)), ("rade_snrdB_3k_est", C.c_float, (vp,)),
                    ("rade_mistune", i, (vp,)), ("rade_tx_set_data_symbol", None, (vp, C.c_float)),
                    ("rade_speech_enc_open", vp, ()), ("rade_speech_enc_close", None, (vp,)),
                    ("rade_speech_enc_reset", None, (vp,)), ("rade_speech_enc_frame", None, (vp, sp, fp)),
                    ("rade_speech_dec_open", vp, ()), ("rade_speech_dec_close", None, (vp,)),
                    ("rade_speech_dec_reset", None, (vp,)), ("rade_speech_dec_frame", None, (vp, fp, fp))):
                f = getattr(lib, name)
                f.restype, f.argtypes = res, args
            lib.rade_initialize()
            _lib = lib
        except (OSError, AttributeError) as e:
            _err = f"librade: {e}"
            return None
        return _lib


def available():
    return load() is not None


def error():
    return _err


def _ptr(a, t=C.c_float):
    return a.ctypes.data_as(C.POINTER(t))


class Resample:
    """Streaming rational resampler up/down (Kaiser FIR, images below ~-70 dB), real or complex."""

    def __init__(self, up, down, taps=24):
        self.up, self.down = up, down
        m = max(up, down)
        n = 2 * taps * m + 1
        t = np.arange(n) - n // 2
        self.h = (0.92 / m * np.sinc(0.92 / m * t) * np.kaiser(n, 7.5) * up).astype(np.float64)
        self.k = -(-n // up)                              # input samples under the filter
        self.reset()

    def reset(self):
        self.hist = np.zeros(self.k - 1)
        self.pos = 0                                      # phase of the next output (1/up input samples)

    def run(self, x):
        x = np.asarray(x)
        if len(x) == 0:
            return np.zeros(0, x.dtype)
        y = np.concatenate([self.hist, x])
        last = len(x) * self.up                           # outputs at input times < len(x)
        t = np.arange(self.pos, last, self.down)
        self.pos = (t[-1] + self.down if len(t) else self.pos) - last
        i, p = t // self.up + self.k - 1, t % self.up
        out = np.zeros(len(t), np.complex128 if np.iscomplexobj(y) else np.float64)
        for j in range(self.k):
            idx = p + j * self.up
            ok = idx < len(self.h)
            out[ok] += y[i[ok] - j] * self.h[idx[ok]]
        self.hist = y[len(y) - (self.k - 1):]
        return out


class Receiver:
    """One RADE receiver (V1 or V2): run(audio 8 kHz) -> speech at 16 kHz."""

    def __init__(self, v2=False, shift=0.0):
        self.shift, self.phase, self.synced = float(shift), 0.0, 0     # synced = samples in sync
        self.lib = load()
        if self.lib is None:
            raise RuntimeError(error())
        self.v2, self.name = v2, V2 if v2 else V1
        self.r = self.lib.rade_open(b"", FLAG_QUIET | (FLAG_V2 if v2 else 0))
        self.dec = self.lib.rade_speech_dec_open()
        if not self.r or not self.dec:
            raise RuntimeError("librade: out of memory")
        self.nf = self.lib.rade_n_features_in_out(self.r)
        self.feat = np.zeros(self.nf, np.float32)
        self.eoo = np.zeros(max(1, self.lib.rade_n_eoo_bits(self.r)), np.float32)
        self.iq = np.zeros(self.lib.rade_nin_max(self.r) * 2, np.float32)
        self.buf = np.zeros(0, np.complex64)
        self.sync, self.snr, self.foff, self.mistune, self.overs = False, 0.0, 0.0, 0, 0
        self.lost = False                                  # an over ended since the last reset of the vocoder

    def run(self, x):
        """x: analytic signal (the real audio + its Hilbert transform)."""
        lib, out = self.lib, []
        x = np.asarray(x, np.complex64)
        if self.shift and len(x):
            w = 2 * np.pi * self.shift / FS_MODEM
            x = (x * np.exp(-1j * (self.phase + w * np.arange(len(x))))).astype(np.complex64)
            self.phase = float((self.phase + w * len(x)) % (2 * np.pi))
        self.buf = np.concatenate([self.buf, x])
        pcm = np.zeros(FRAME, np.float32)
        while True:
            n = lib.rade_nin(self.r)
            if len(self.buf) < n:
                break
            self.iq[0:2 * n:2], self.iq[1:2 * n:2] = self.buf[:n].real, self.buf[:n].imag
            self.buf = self.buf[n:]
            end = C.c_int(0)
            got = lib.rade_rx(self.r, _ptr(self.feat), C.byref(end), _ptr(self.eoo), _ptr(self.iq, Comp))
            self.sync = bool(lib.rade_sync(self.r))
            self.synced = self.synced + n if self.sync else 0
            if self.sync:
                self.snr = float(lib.rade_snrdB_3k_est(self.r))
                self.foff = float(lib.rade_freq_offset(self.r))
            self.mistune = int(lib.rade_mistune(self.r))
            if end.value:
                self.overs += 1
            if got > 0:
                if self.lost:
                    lib.rade_speech_dec_reset(self.dec)
                    self.lost = False
                for k in range(got // NB_FEATURES):
                    f = self.feat[k * NB_FEATURES:(k + 1) * NB_FEATURES].copy()
                    lib.rade_speech_dec_frame(self.dec, _ptr(f), _ptr(pcm))
                    out.append(pcm.copy())
            elif not self.sync:
                self.lost = True
        return np.concatenate(out) if out else np.zeros(0, np.float32)

    def close(self):
        if self.r:
            self.lib.rade_close(self.r)
            self.lib.rade_speech_dec_close(self.dec)
        self.r = self.dec = None


def band_offset(z, width=V2_BAND):
    """Hz from its nominal place of a flat signal in the band `width`, from the spectrum of `z` (8 kHz, analytic)."""
    n = 512
    if len(z) < 2 * n:
        return 0.0
    w = np.hanning(n)
    p = np.mean([np.abs(np.fft.fft(z[i:i + n] * w)) ** 2 for i in range(0, len(z) - n, n // 2)], 0)
    f = np.arange(200.0, 2801.0, 5.0)
    c = np.concatenate([[0.0], np.cumsum(np.interp(f, np.arange(n) * FS_MODEM / n, p))])
    k = int(round((width[1] - width[0]) / 5))
    d = np.arange(-330.0, 331.0, 5.0)
    i = np.round((width[0] + d - 200) / 5).astype(int)
    e = c[i + k] - c[i]
    top = d[e > e.max() - 0.02 * (e.max() - e.min())]      # middle of the flat top
    return float(top.mean())


class Rx:
    """Receiver audio at AF (USB) -> decoded speech at AF."""

    def __init__(self, mode=AUTO, fs=AF, search=True):
        if fs != AF:
            raise ValueError("audio at 12 kHz")
        self.mode, self.search = mode if mode in MODES else AUTO, search
        self.down, self.up = Resample(2, 3), Resample(3, 4)
        n = np.arange(127) - 63                            # analytic band-pass 150..2850 Hz
        self.hilbert = voice_tx.Fir(voice_tx.lowpass(1350.0, FS_MODEM, 127) * np.exp(2j * np.pi * 1500 / FS_MODEM * n) * 2)
        self.active, self.bank, self.overs = None, [], 0
        self.recent = np.zeros(0, np.complex128)
        self.fill()

    def fill(self):
        """The receivers of the search."""
        for r in self.bank:
            r.close()
        kinds = (False, True) if self.mode == AUTO else (self.mode == V2,)
        self.bank = [Receiver(v, o) for v in kinds for o in (OFFSETS if self.search else (0,))]

    def run(self, a):
        x = self.hilbert.run(self.down.run(np.asarray(a, np.float64)))
        if self.active is None:
            self.recent = np.concatenate([self.recent, x])[-int(1.2 * FS_MODEM):]
            outs = [(r, r.run(x)) for r in self.bank]
            ok = [r for r in self.bank if r.sync]
            if not any(r.synced >= HOLD_S * FS_MODEM for r in ok):
                return np.zeros(0, np.float32)
            # neighbours of the search may be in sync on the same signal: the best S/N, then the nearest one
            same = [r for r in ok if r.v2 == max(ok, key=lambda q: q.synced).v2]
            if same[0].v2:                                 # V2 also syncs one or more carriers (62.5 Hz) away
                at = band_offset(self.recent)
                self.active = min(same, key=lambda q: abs(q.shift + q.foff - at))
            else:
                best = max(q.snr for q in same)
                self.active = min((q for q in same if q.snr > best - 1.0), key=lambda q: abs(q.foff))
            for r in self.bank:
                if r is not self.active:
                    r.close()
            self.bank = []
            s = next(o for r, o in outs if r is self.active)
        else:
            s = self.active.run(x)
            if not self.active.sync:                       # over: search again
                self.overs += 1
                self.active.close()
                self.active = None
                self.fill()
        return np.clip(self.up.run(s), -1, 1).astype(np.float32) if len(s) else np.zeros(0, np.float32)

    def state(self):
        """dict: sync, mode, snr (dB in 3 kHz, V1 only), foff (Hz from the dial), overs."""
        r = self.active
        return {"sync": r is not None, "mode": r.name if r else "", "snr": r.snr if r and not r.v2 else None,
                "foff": r.shift + r.foff if r else 0.0, "overs": self.overs}

    def close(self):
        for r in self.bank + ([self.active] if self.active else []):
            r.close()
        self.bank, self.active = [], None


class Tx:
    """Microphone audio at AF -> complex modem signal at AF (upper sideband only, ~0.75..2.25 kHz), peak ~1."""

    def __init__(self, mode=V1):
        self.lib = load()
        if self.lib is None:
            raise RuntimeError(error())
        self.v2, self.mode = mode == V2, V2 if mode == V2 else V1
        self.r = self.lib.rade_open(b"", FLAG_QUIET | (FLAG_V2 if self.v2 else 0))
        self.enc = self.lib.rade_speech_enc_open()
        if not self.r or not self.enc:
            raise RuntimeError("librade: out of memory")
        self.nf = self.lib.rade_n_features_in_out(self.r)
        self.up, self.res = Resample(4, 3), Resample(3, 2)
        n = np.arange(255) - 127                           # V1 is clipped: its splatter out of 700..2300 Hz is removed
        self.bpf = voice_tx.Fir(voice_tx.lowpass(800.0, AF, 255) * np.exp(2j * np.pi * 1500 / AF * n))
        self.level = 0.95 if self.v2 else 0.75
        self.pcm = np.zeros(0, np.int16)
        self.feat = []
        self.out = np.zeros(max(self.lib.rade_n_tx_out(self.r), self.lib.rade_n_tx_eoo_out(self.r), 1) * 2, np.float32)

    def _iq(self, n):
        z = self.out[0:2 * n:2] + 1j * self.out[1:2 * n:2]
        return z.astype(np.complex128)

    def shape(self, z):
        return self.bpf.run(self.res.run(z)) * self.level

    def run(self, a):
        """Audio in, modem samples out (in bursts of one modem frame)."""
        s = self.up.run(np.asarray(a, np.float64))
        self.pcm = np.concatenate([self.pcm, np.clip(np.round(s * 32767), -32768, 32767).astype(np.int16)])
        parts = []
        f = np.zeros(NB_FEATURES, np.float32)
        while len(self.pcm) >= FRAME:
            block, self.pcm = self.pcm[:FRAME].copy(), self.pcm[FRAME:]
            self.lib.rade_speech_enc_frame(self.enc, _ptr(block, C.c_int16), _ptr(f))
            self.feat.append(f.copy())
            if len(self.feat) * NB_FEATURES == self.nf:
                v = np.concatenate(self.feat)
                self.feat = []
                if self.v2:
                    self.lib.rade_tx_set_data_symbol(self.r, 1.0)
                n = self.lib.rade_tx(self.r, _ptr(self.out, Comp), _ptr(v))
                parts.append(self._iq(n))
        return self.shape(np.concatenate(parts)) if parts else np.zeros(0, np.complex128)

    def finish(self):
        """End of the over: the last speech, the end marker and the tail of the resampler."""
        parts = [self.run(np.zeros(int(AF * 0.12)))]
        if not self.v2:
            n = self.lib.rade_tx_eoo(self.r, _ptr(self.out, Comp))
            parts.append(self.shape(self._iq(n)))
        parts.append(self.shape(np.zeros(400, np.complex128)))
        return np.concatenate(parts)

    def close(self):
        if self.r:
            self.lib.rade_close(self.r)
            self.lib.rade_speech_enc_close(self.enc)
        self.r = self.enc = None


class DvIq(voice_tx.VoiceIq):
    """IQ source of the SDR senders for the digital voice, on the USB dial: as voice_tx.VoiceIq, but the speech is coded
    when it arrives (push) and next() takes modem samples: a hole in the microphone never cuts a modem frame."""
    PREFILL_S = 0.26

    def __init__(self, mode=V1, sideband="USB", **k):
        super().__init__(sideband, **k)
        self.tx = Tx(mode)
        self.dv_mode, self.started, self.filled = self.tx.mode, False, False
        self.modem = np.zeros(0, np.complex128)

    def push(self, audio):
        if not self.started or self.stopping:              # the board is still starting: that speech is not sent late
            return
        z = self.tx.run(audio)
        with self.lock:
            self.modem = np.concatenate([self.modem, z])

    def take(self, n):
        with self.lock:
            if not self.filled and (len(self.modem) >= self.PREFILL_S * AF or self.stopping):
                self.filled = True
            a = self.modem[:n] if self.filled else self.modem[:0]
            self.modem = self.modem[len(a):]
        return np.concatenate([a, np.zeros(n - len(a))]) if len(a) < n else a

    def baseband(self, a):
        return np.conj(a) if self.mode == "LSB" else np.asarray(a, np.complex128)

    def next(self, n):
        self.started = True
        return super().next(n)

    def ramping(self):
        return self.stopping and not len(self.modem)

    def stop(self):
        if self.stopping:
            return
        z = self.tx.finish()                               # last words + end of over, then the ramp
        with self.lock:
            self.modem = np.concatenate([self.modem, z])
        self.stopping = True
