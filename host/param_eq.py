"""v0.57.0 (the user, 30/12): parametric equaliser of the received audio (voice FM/AM/SSB, QO-100 NB, CW) in the
RX DSP MONITOR, after the noise reduction, only for what you hear (the decoders keep the untouched audio).

Our own DSP (numpy only, no scipy). Up to 5 bands, each one low shelf / peak / high shelf / low cut / high cut
with frequency, gain (dB) and Q, like the RBJ "Audio EQ cookbook" biquads. The magnitude of the chain of biquads is
evaluated on a fine grid and turned into a linear phase FIR (255 taps at 12 kHz = 10.6 ms of delay), run by
overlap-save FFT blocks: the same response as the analogue-style filters, with no phase distortion and with a cost
independent of the number of bands. A limiter keeps a boosted band from clipping the sound card.
"""
import json

import numpy as np

TAPS = 255
NFFT = 1024
TYPES = ["peak", "lowshelf", "highshelf", "lowcut", "highcut"]
TYPE_LABELS = {"peak": "Peak", "lowshelf": "Low shelf", "highshelf": "High shelf", "lowcut": "Low cut",
               "highcut": "High cut"}

# presets: list of bands (type, Hz, dB, Q)
PRESETS = {
    "flat": ("Flat (off)", []),
    "ssb": ("SSB voice", [("lowcut", 250, 0, 0.7), ("peak", 600, -2, 1.0), ("peak", 1800, 3, 1.2),
                          ("highshelf", 2700, -4, 0.7)]),
    "qo100": ("QO-100 NB", [("lowcut", 200, 0, 0.7), ("peak", 350, -4, 1.0), ("peak", 1400, 2, 1.0),
                            ("peak", 2300, 4, 1.4), ("highcut", 3000, 0, 0.7)]),
    "fm": ("FM voice", [("lowcut", 300, 0, 0.7), ("peak", 2000, 2, 1.0), ("highcut", 3400, 0, 0.7)]),
    "am": ("AM broadcast", [("lowshelf", 200, 3, 0.7), ("peak", 3000, 2, 0.8)]),
    "cw": ("CW 700 Hz", [("peak", 700, 8, 4.0), ("lowcut", 400, 0, 1.0), ("highcut", 1100, 0, 1.0)]),
    "bright": ("Bright (clarity)", [("lowcut", 300, 0, 0.7), ("peak", 2500, 5, 0.9)]),
}


def norm_band(b):
    """(type, f, g, q) or a dict -> dict with the limits applied."""
    if isinstance(b, dict):
        t, f, g, q, on = b.get("type", "peak"), b.get("f", 1000), b.get("g", 0), b.get("q", 1.0), b.get("on", True)
    else:
        t, f, g, q = b
        on = True
    t = t if t in TYPES else "peak"
    return {"type": t, "f": float(min(5500.0, max(40.0, f))), "g": float(min(15.0, max(-24.0, g))),
            "q": float(min(10.0, max(0.2, q))), "on": bool(on)}


def preset_bands(key):
    return [norm_band(b) for b in PRESETS.get(key, PRESETS["flat"])[1]]


def biquad(t, f, g, q, fs):
    """RBJ cookbook coefficients (b0, b1, b2, a0, a1, a2)."""
    a = 10 ** (g / 40.0)
    w = 2 * np.pi * f / fs
    c, s = np.cos(w), np.sin(w)
    al = s / (2 * q)
    if t == "peak":
        return 1 + al * a, -2 * c, 1 - al * a, 1 + al / a, -2 * c, 1 - al / a
    if t == "lowcut":
        return (1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + al, -2 * c, 1 - al
    if t == "highcut":
        return (1 - c) / 2, 1 - c, (1 - c) / 2, 1 + al, -2 * c, 1 - al
    sa = 2 * np.sqrt(a) * al
    if t == "lowshelf":
        return (a * ((a + 1) - (a - 1) * c + sa), 2 * a * ((a - 1) - (a + 1) * c), a * ((a + 1) - (a - 1) * c - sa),
                (a + 1) + (a - 1) * c + sa, -2 * ((a - 1) + (a + 1) * c), (a + 1) + (a - 1) * c - sa)
    return (a * ((a + 1) + (a - 1) * c + sa), -2 * a * ((a - 1) + (a + 1) * c), a * ((a + 1) + (a - 1) * c - sa),
            (a + 1) - (a - 1) * c + sa, 2 * ((a - 1) - (a + 1) * c), (a + 1) - (a - 1) * c - sa)


def response_db(bands, fs, freqs):
    """Magnitude (dB) of the chain at the given frequencies (Hz)."""
    z = np.exp(-1j * 2 * np.pi * np.asarray(freqs, float) / fs)
    h = np.ones(len(z), complex)
    for b in bands:
        b = norm_band(b)
        if not b["on"]:
            continue
        b0, b1, b2, a0, a1, a2 = biquad(b["type"], b["f"], b["g"], b["q"], fs)
        h *= (b0 + b1 * z + b2 * z * z) / (a0 + a1 * z + a2 * z * z)
    return 20 * np.log10(np.maximum(np.abs(h), 1e-9))


def design_fir(bands, fs, taps=TAPS):
    """Linear phase FIR with the magnitude of the bands (frequency sampling + Hann window)."""
    n = 2048
    f = np.arange(n // 2 + 1) * fs / n
    mag = 10 ** (response_db(bands, fs, f) / 20)
    h = np.fft.irfft(mag, n)
    h = np.roll(h, taps // 2)[:taps] * np.hanning(taps + 2)[1:-1]
    return h


class ParamEq:
    """Streaming equaliser: run(blocks of float audio) -> same length, delayed by TAPS // 2 samples."""

    def __init__(self, fs=12000, bands=None):
        self.fs = fs
        self.set_bands(bands or [])

    @property
    def active(self):
        return any(b["on"] and (abs(b["g"]) > 0.05 or b["type"] in ("lowcut", "highcut")) for b in self.bands)

    def set_bands(self, bands):
        self.bands = [norm_band(b) for b in bands][:5]
        self.h = design_fir(self.bands, self.fs) if self.active else None
        self.H = np.fft.rfft(self.h, NFFT) if self.h is not None else None
        self.reset()

    def reset(self):
        self.tail = np.zeros(TAPS - 1)
        self.peak = 0.0

    def to_json(self):
        return json.dumps(self.bands)

    @staticmethod
    def from_json(text, fs=12000):
        try:
            bands = json.loads(text) if text else []
        except ValueError:
            bands = []
        return ParamEq(fs, bands if isinstance(bands, list) else [])

    def run(self, x):
        x = np.asarray(x, np.float32)
        if self.H is None or not len(x):
            return x
        out = []
        step = NFFT - (TAPS - 1)
        buf = np.concatenate([self.tail, x.astype(np.float64)])
        pos = 0
        while pos + TAPS - 1 < len(buf):
            seg = buf[pos:pos + NFFT]
            m = len(seg) - (TAPS - 1)
            if len(seg) < NFFT:
                seg = np.concatenate([seg, np.zeros(NFFT - len(seg))])
            y = np.fft.irfft(np.fft.rfft(seg) * self.H, NFFT)[TAPS - 1:TAPS - 1 + m]
            out.append(y)
            pos += m if m < step else step
        self.tail = buf[-(TAPS - 1):]
        y = np.concatenate(out) if out else np.zeros(0)
        p = float(np.max(np.abs(y))) if len(y) else 0.0         # soft limiter (a boost must not clip)
        self.peak = max(p, self.peak * 0.995)
        if self.peak > 0.95:
            y = y * (0.95 / self.peak)
        return y.astype(np.float32)
