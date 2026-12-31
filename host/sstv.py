"""SSTV: modes, encoder (for the TX, later) and decoder (RX) of Pd4Pdx Desktop.

Written from the published timings of the modes (Martin, Scottie, Robot, PD), not from other programs' code.
Audio in: mono float samples at FS (12 kHz; other rates through `resample`). The decoder:
  - FM discriminator (mix to 1700 Hz, low-pass, phase difference) -> frequency track;
  - VIS code search (leader 1900 Hz, start bit 1200 Hz, 7 bits + even parity at 30 ms, stop bit) -> mode;
  - the picture is read from the track frame by frame at the nominal timing, then corrected for the sound
    card clock (slant): the sync pulses of every frame are found and a line t = t0 + k*T is fitted to them.
"""
import math
from dataclasses import dataclass, field

import numpy as np

FS = 12000
BLACK, WHITE = 1500.0, 2300.0
SYNC, PORCH = 1200.0, 1500.0


@dataclass
class Mode:
    name: str
    vis: int
    width: int
    height: int
    color: str                    # "GBR" (three RGB channels), "R36", "R72", "PD" (Y/V/U/Y over two lines)
    segments: list                # one frame: ("t", Hz, ms) tone, ("s", channel, ms) scan, ("y", Hz, ms) sync
    pre: list = field(default_factory=list)   # tones once before the first frame (Scottie: a sync)
    lines_per_frame: int = 1

    @property
    def frame_ms(self):
        return sum(s[2] for s in self.segments)

    @property
    def frames(self):
        return self.height // self.lines_per_frame

    @property
    def seconds(self):
        return (sum(s[2] for s in self.pre) + self.frames * self.frame_ms) / 1000

    def offsets(self):
        """Start (ms from the frame start) of every segment."""
        out, t = [], 0.0
        for s in self.segments:
            out.append(t)
            t += s[2]
        return out

    def sync(self):
        """(offset ms, length ms) of the first sync of the frame."""
        for off, s in zip(self.offsets(), self.segments):
            if s[0] == "y":
                return off, s[2]
        raise ValueError(self.name)


def _martin(name, vis, scan):
    return Mode(name, vis, 320, 256, "GBR", [("y", SYNC, 4.862), ("t", PORCH, 0.572), ("s", "G", scan),
                                             ("t", PORCH, 0.572), ("s", "B", scan), ("t", PORCH, 0.572),
                                             ("s", "R", scan), ("t", PORCH, 0.572)])


def _scottie(name, vis, scan):
    return Mode(name, vis, 320, 256, "GBR", [("t", PORCH, 1.5), ("s", "G", scan), ("t", PORCH, 1.5),
                                             ("s", "B", scan), ("y", SYNC, 9.0), ("t", PORCH, 1.5),
                                             ("s", "R", scan)], pre=[("y", SYNC, 9.0)])


def _pd(name, vis, w, h, scan):
    return Mode(name, vis, w, h, "PD", [("y", SYNC, 20.0), ("t", PORCH, 2.08), ("s", "Y0", scan),
                                        ("s", "V", scan), ("s", "U", scan), ("s", "Y1", scan)], lines_per_frame=2)


MODES = [
    _martin("Martin M1", 44, 146.432),
    _martin("Martin M2", 40, 73.216),
    _scottie("Scottie S1", 60, 138.24),
    _scottie("Scottie S2", 56, 88.064),
    _scottie("Scottie DX", 76, 345.6),
    Mode("Robot 36", 8, 320, 240, "R36",
         [("y", SYNC, 9.0), ("t", PORCH, 3.0), ("s", "Y0", 88.0), ("t", 1500.0, 4.5), ("t", 1900.0, 1.5),
          ("s", "V", 44.0),
          ("y", SYNC, 9.0), ("t", PORCH, 3.0), ("s", "Y1", 88.0), ("t", 2300.0, 4.5), ("t", 1900.0, 1.5),
          ("s", "U", 44.0)], lines_per_frame=2),
    Mode("Robot 72", 12, 320, 240, "R72",
         [("y", SYNC, 9.0), ("t", PORCH, 3.0), ("s", "Y0", 138.0), ("t", 1500.0, 4.5), ("t", 1900.0, 1.5),
          ("s", "V", 69.0), ("t", 2300.0, 4.5), ("t", 1900.0, 1.5), ("s", "U", 69.0)]),
    _pd("PD 50", 93, 320, 256, 91.52),
    _pd("PD 90", 99, 320, 256, 170.24),
    _pd("PD 120", 95, 640, 496, 121.6),
    _pd("PD 160", 98, 512, 400, 195.584),
    _pd("PD 180", 96, 640, 496, 183.04),
    _pd("PD 240", 97, 640, 496, 244.48),
]
BY_VIS = {m.vis: m for m in MODES}
BY_NAME = {m.name: m for m in MODES}


# --- colour -------------------------------------------------------------------------------------------------------
def to_level(freq):
    return np.clip((np.asarray(freq, np.float32) - BLACK) * (255 / (WHITE - BLACK)), 0, 255)


def to_freq(level):
    return BLACK + np.asarray(level, np.float32) * ((WHITE - BLACK) / 255)


def yuv_to_rgb(y, u, v):
    r = y + 1.402 * (v - 128)
    g = y - 0.344136 * (u - 128) - 0.714136 * (v - 128)
    b = y + 1.772 * (u - 128)
    return np.clip(np.stack([r, g, b], -1), 0, 255)


def rgb_to_yuv(rgb):
    r, g, b = (rgb[..., i].astype(np.float32) for i in range(3))
    y = .299 * r + .587 * g + .114 * b
    return y, (b - y) / 1.772 + 128, (r - y) / 1.402 + 128


def frame_channels(mode, img, k):
    """Levels 0..255 of every scan channel of frame k (img: height x width x 3 RGB)."""
    n = mode.lines_per_frame
    rows = img[k * n:(k + 1) * n].astype(np.float32)
    if mode.color == "GBR":
        return {"R": rows[0, :, 0], "G": rows[0, :, 1], "B": rows[0, :, 2]}
    y, u, v = rgb_to_yuv(rows)
    if mode.color == "R72":
        return {"Y0": y[0], "U": u[0], "V": v[0]}
    return {"Y0": y[0], "Y1": y[1], "U": (u[0] + u[1]) / 2, "V": (v[0] + v[1]) / 2}       # R36 and PD


def frame_rows(mode, ch):
    """RGB rows of one frame from its channels (inverse of frame_channels)."""
    if mode.color == "GBR":
        return np.stack([ch["R"], ch["G"], ch["B"]], -1)[None]
    if mode.color == "R72":
        return yuv_to_rgb(ch["Y0"], ch["U"], ch["V"])[None]
    w = len(ch["Y0"])
    u, v = (np.interp(np.linspace(0, len(c) - 1, w), np.arange(len(c)), c) for c in (ch["U"], ch["V"]))
    return np.stack([yuv_to_rgb(ch["Y0"], u, v), yuv_to_rgb(ch["Y1"], u, v)])


# --- encoder ------------------------------------------------------------------------------------------------------
def vis_tones(code):
    bits = [(code >> i) & 1 for i in range(7)]
    bits.append(sum(bits) & 1)                                # even parity
    return [("t", 1900.0, 300.0), ("t", 1200.0, 10.0), ("t", 1900.0, 300.0), ("t", 1200.0, 30.0)] + \
           [("t", 1100.0 if b else 1300.0, 30.0) for b in bits] + [("t", 1200.0, 30.0)]


def fit_image(img, mode):
    """Resize (nearest, keeping it simple) an RGB array to the size of the mode."""
    img = np.asarray(img)
    ys = (np.arange(mode.height) * img.shape[0] / mode.height).astype(int)
    xs = (np.arange(mode.width) * img.shape[1] / mode.width).astype(int)
    return img[ys][:, xs, :3]


def encode(img, mode, fs=FS, amplitude=0.7, max_seconds=None):
    """Audio (float32) of a whole transmission: VIS + picture. img: RGB array (any size, resized)."""
    f = freq_track(img, mode, fs, max_seconds)
    phase = np.cumsum(2 * np.pi * f / fs, dtype=np.float64)        # v0.71.0: in 32 bits the tones of the long
    #                                                                modes went up to 63 Hz off
    return (amplitude * np.sin(phase)).astype(np.float32)


def freq_track(img, mode, fs=FS, max_seconds=None):
    """Instantaneous audio frequency (Hz, one value per sample at fs) of a whole transmission. SSTV is one tone at a
    time: its SSB signal is exp(j * phase) with constant envelope (sdr_tx.py builds the IQ from this track)."""
    img = fit_image(img, mode)
    pieces, t = [], 0.0                                       # t: time in ms, kept exact (no rounding drift)

    def add(kind, value, ms, levels=None):
        nonlocal t
        n0, n1 = int(round(t * fs / 1000)), int(round((t + ms) * fs / 1000))
        if kind == "s":
            pos = (np.arange(n0, n1) / fs * 1000 - t) / ms * len(levels)
            pieces.append(to_freq(levels[np.clip(pos.astype(int), 0, len(levels) - 1)]))
        else:
            pieces.append(np.full(n1 - n0, value, np.float32))
        t += ms

    for kind, hz, ms in vis_tones(mode.vis) + mode.pre:
        add(kind, hz, ms)
    for k in range(mode.frames):
        if max_seconds is not None and t > max_seconds * 1000:       # preview: only the beginning
            break
        ch = frame_channels(mode, img, k)
        for kind, v, ms in mode.segments:
            add(kind, v, ms, ch.get(v) if kind == "s" else None)
    return np.concatenate(pieces).astype(np.float32)


# --- decoder ------------------------------------------------------------------------------------------------------
def lowpass_taps(cut_hz, fs, n=63):
    k = np.arange(n) - (n - 1) / 2
    h = np.sinc(2 * cut_hz / fs * k) * np.hamming(n)
    return (h / h.sum()).astype(np.float32)


def resample(x, rate, fs=FS):
    """Mono float samples at another rate -> fs (low-pass first when going down)."""
    x = np.asarray(x, np.float32)
    if rate == fs or len(x) == 0:
        return x
    if rate > fs:
        x = np.convolve(x, lowpass_taps(0.45 * fs, rate, 101), "same")
    t = np.arange(0, len(x) / rate, 1 / fs)
    return np.interp(t, np.arange(len(x)) / rate, x).astype(np.float32)


AUDIO_FILES = "*.wav *.flac *.mp3 *.ogg *.oga *.opus *.m4a *.aac *.wma *.aiff *.aif"


def read_audio(path, fs=FS):
    """Mono float samples at fs from any audio file ffmpeg can read (WAV, FLAC, MP3, OGG...); WAV also without
    ffmpeg. Raises ValueError with a readable message."""
    import subprocess
    import wave
    try:
        cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn",
               "-ac", "1", "-ar", str(fs), "-f", "s16le", "-"]
        flags = {"creationflags": 0x08000000} if hasattr(subprocess, "STARTUPINFO") else {}
        r = subprocess.run(cmd, capture_output=True, timeout=300, **flags)
        if r.returncode == 0 and r.stdout:
            return np.frombuffer(r.stdout, "<i2").astype(np.float32) / 32768
        err = r.stderr.decode(errors="replace").strip().splitlines()
        if not str(path).lower().endswith(".wav"):
            raise ValueError(err[-1] if err else "ffmpeg: no audio")
    except FileNotFoundError:
        if not str(path).lower().endswith(".wav"):
            raise ValueError("ffmpeg not found: only WAV files can be read")
    with wave.open(str(path), "rb") as w:                    # WAV without ffmpeg
        n, ch, sw, rate = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif sw == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2 ** 31
    else:
        raise ValueError(f"WAV: {8 * sw}-bit samples not supported")
    return resample(x[::ch], rate, fs)


def write_wav(path, x, fs=FS):
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fs)
        w.writeframes((np.clip(np.asarray(x), -1, 1) * 32767).astype("<i2").tobytes())


class Discriminator:
    """Streaming FM discriminator: frequency (Hz) for every input sample."""
    CENTER = 1700.0
    # products y[n]*conj(y[n-LAG]) for the interval means: at lag 6 the filtered noise is uncorrelated (lag 1:
    # 0.95, it pulled every frequency towards the centre on weak signals); unambiguous range 1700 +- 1000 Hz
    LAG = 6

    def __init__(self, fs=FS):
        self.fs = fs
        self.taps = lowpass_taps(1100, fs)
        self.n = 0
        self.tail = np.zeros(len(self.taps) - 1, np.complex64)
        self.last = np.complex64(1)
        self.hist = np.ones(self.LAG, np.complex64)

    def feed(self, x):
        x = np.asarray(x, np.float32)
        t = (self.n + np.arange(len(x))) / self.fs
        self.n += len(x)
        z = x * np.exp(-2j * np.pi * self.CENTER * t).astype(np.complex64)
        zz = np.concatenate([self.tail, z])
        self.tail = zz[len(zz) - len(self.tail):]
        y = np.convolve(zz, self.taps, "valid")
        prev = np.concatenate([[self.last], y[:-1]])
        self.last = y[-1] if len(y) else self.last
        d = y * np.conj(prev)
        yy = np.concatenate([self.hist, y.astype(np.complex64)])
        self.hist = yy[len(yy) - self.LAG:]
        self.product = (yy[self.LAG:] * np.conj(yy[:-self.LAG])).astype(np.complex64)   # see SstvDecoder.means
        # power of the same pairs: |sum product| / sum power = A^2 / (A^2 + noise) on a steady tone (S/N, see snr)
        self.power = ((np.abs(yy[self.LAG:]) ** 2 + np.abs(yy[:-self.LAG]) ** 2) / 2).astype(np.float32)
        return (self.CENTER + np.angle(d) * self.fs / (2 * np.pi)).astype(np.float32)


class SstvDecoder:
    """feed(samples) -> list of events: ("vis" or "sync", mode name), ("frame", k), ("done", reason), ("abort", reason)
    (a start from the syncs dropped: too short, or its VIS came after it).
    Attributes: mode, image (height x width x 3 uint8, being filled), frames_done, slant_ppm."""
    KEEP_S = 12.0                    # track kept while waiting for a VIS (also used by the start without VIS)
    SYNC_EVERY_S = 1.0               # how often the start without VIS is tried
    SYNC_MIN = 8                     # syncs in a row at the period of one mode to start without VIS
    LOST_FRAMES = 12                 # frames in a row without a sync -> picture ended
    SYNC_BACK_S = 10.0               # start without VIS: syncs searched this far back (< KEEP_S)
    # AFC: a transmission heard off frequency (24/12, QO-100 NB: -257..+112 Hz) moves every tone: VIS leader and
    # syncs are searched up to MAX_OFFSET away and all the frequencies of the picture are read minus foff
    MAX_OFFSET = 350.0
    NOISE_SNR_DB = 1.0               # a picture started from the syncs whose syncs are weaker than this is noise
    NOISE_PPM = 1500.0               # ... or whose clock is further off than this (real cards: a few hundred ppm)

    def __init__(self, fs=FS):
        self.fs = fs
        self.disc = Discriminator(fs)
        self.delay = (len(self.disc.taps) - 1) / 2         # group delay of the low-pass (samples)
        self.f = np.zeros(0, np.float32)
        # running sum of the products y[n]*conj(y[n-1]) (c[i] = sum of the first i). The frequency over an interval
        # is the angle of their sum ("pulse pair"): unlike the mean of the instantaneous frequencies it is not pulled
        # towards the centre by the noise of a weak signal, and the FM clicks (low amplitude) weigh little
        self.c = np.zeros(1, np.complex128)
        self.cp = np.zeros(1, np.float64)                  # running sum of the power of the same pairs
        self.sync_snr = []                                 # S/N (3 kHz) measured on every sync pulse found
        self.wscale = None
        self.base = 0                                      # absolute index of f[0]
        self.vis_next = 0
        self.mode = None
        self.image = None
        self.frames_done = 0
        self.slant_ppm = 0.0
        self.syncs = {}
        self.last_freq = 0.0
        self.auto_sync = True             # start a picture already in progress (no VIS) from its sync pulses
        self.started_by = ""
        self.after_pic = 0                # end of the last picture: its syncs never start a new one
        self.foff = 0.0                   # AFC: tone offset of the picture (Hz), taken off every measured frequency
        self.sync_freq = []               # raw frequency of the last sync pulses (drift of the offset)

    # track helpers (absolute sample indexes)
    @property
    def end(self):
        return self.base + len(self.f)

    def means(self, starts, length):
        """Mean frequency over [s, s+length) for many s (absolute, float)."""
        starts = np.asarray(starts, np.float64)
        a = np.clip(starts - self.base, 0, len(self.c) - 1)
        b = np.clip(a + length, 0, len(self.c) - 1)
        z = self.interp(self.c, b) - self.interp(self.c, a)
        return Discriminator.CENTER + np.angle(z) * self.fs / (2 * np.pi * Discriminator.LAG) - self.foff

    NOISE_BW = 2200.0                # equivalent noise bandwidth of the 1100 Hz complex low-pass

    def coherence(self, starts, length):
        """|sum of the products| / sum of their power over [s, s+length) for many s: ~1 on one steady tone, low when
        the window holds two tones (their vectors cancel and the angle of the sum is meaningless)."""
        starts = np.asarray(starts, np.float64)
        a = np.clip(starts - self.base, 0, len(self.c) - 1)
        b = np.clip(a + length, 0, len(self.c) - 1)
        z = np.abs(self.interp(self.c, b) - self.interp(self.c, a))
        p = self.interp(self.cp, b) - self.interp(self.cp, a)
        return z / np.maximum(p, 1e-12)

    def tone_snr(self, start, length):
        """S/N in 3 kHz of a steady tone over [start, start+length): R = |sum y y*_L| / sum power = S / (S + N)."""
        a = float(np.clip(start - self.base, 0, len(self.c) - 1))
        b = float(np.clip(a + length, 0, len(self.c) - 1))
        z = abs(self.interp(self.c, np.array([b]))[0] - self.interp(self.c, np.array([a]))[0])
        p = self.interp(self.cp, np.array([b]))[0] - self.interp(self.cp, np.array([a]))[0]
        if p <= 0:
            return None
        r = min(max(z / p, 1e-6), 1 - 1e-6)
        return 10 * np.log10(r / (1 - r) * self.NOISE_BW / 3000.0)

    def snr_db(self):
        """Median S/N of the sync pulses of the picture (None before the first ones)."""
        return float(np.median(self.sync_snr)) if self.sync_snr else None

    @staticmethod
    def interp(c, x):
        i = np.minimum(x.astype(np.int64), len(c) - 2)
        return c[i] + (c[i + 1] - c[i]) * (x - i)

    def trim(self, cut):
        if cut > 0:
            self.f, self.base = self.f[cut:], self.base + cut
            self.c = self.c[cut:] - self.c[cut]
            self.cp = self.cp[cut:] - self.cp[cut]

    def ms(self, v):
        return v * self.fs / 1000

    # main entry
    def feed(self, x):
        fr = self.disc.feed(x)
        if len(fr):
            self.last_freq = float(np.median(fr[-min(len(fr), 240):]))
        d = self.disc.product.astype(np.complex128)
        if len(d):                                           # slow normalisation: a louder input changes nothing
            m = float(np.mean(np.abs(d))) + 1e-12
            self.wscale = m if self.wscale is None else 0.98 * self.wscale + 0.02 * m
            d = d / self.wscale
        pw = self.disc.power.astype(np.float64) / (self.wscale or 1.0)
        self.f = np.concatenate([self.f, fr])
        self.c = np.concatenate([self.c, self.c[-1] + np.cumsum(d)])
        self.cp = np.concatenate([self.cp, self.cp[-1] + np.cumsum(pw)])
        events = []
        if self.mode is None or self.started_by == "sync":     # a VIS always wins over a start from the syncs
            was = self.mode
            events += self.search_vis()
            if was is not None and self.started_by == "VIS":
                events.insert(len(events) - 1, ("abort", "VIS found"))
        if self.mode is None and self.auto_sync and self.end - getattr(self, "sync_tried", 0) > self.SYNC_EVERY_S * self.fs:
            self.sync_tried = self.end
            events += self.search_sync()
        if self.mode is not None:
            events += self.decode_frames()
        if self.mode is None:                               # trim while waiting
            keep = int(self.KEEP_S * self.fs)
            self.trim(len(self.f) - keep)
        return events

    # --- VIS ------------------------------------------------------------------------------------------------------
    def search_vis(self):
        ms = self.ms
        lo = max(self.vis_next, self.base + ms(300))
        hi = self.end - ms(300)
        if hi <= lo:
            return []
        s = np.arange(lo, hi, ms(1))                        # candidate start of the start bit
        self.vis_next = hi
        f0, self.foff = self.foff, 0.0                      # raw frequencies: the offset comes from the leader
        try:
            lead = self.means(s - ms(280), ms(260))
            off = lead - 1900                               # AFC: the 1900 Hz leader gives the offset
            ok = (np.abs(off) < self.MAX_OFFSET) & (self.coherence(s - ms(280), ms(260)) > 0.3)
            start = self.means(s + ms(3), ms(24)) - off
            ok &= np.abs(start - 1200) < 80
            stop = self.means(s + ms(273), ms(24)) - off
            ok &= np.abs(stop - 1200) < 80
            bits = np.stack([self.means(s + ms(33 + 30 * i), ms(24)) for i in range(8)]) - off
            ok &= np.all((bits > 1020) & (bits < 1380), axis=0)
        finally:
            self.foff = f0
        for i in np.nonzero(ok)[0]:
            b = (bits[:, i] < 1200).astype(int)
            if b[:7].sum() % 2 != b[7]:
                continue
            code = int(sum(int(v) << j for j, v in enumerate(b[:7])))
            mode = BY_VIS.get(code)
            if mode is None:
                continue
            self.foff = float(off[i])
            s0 = self.refine_vis(float(s[i]), b)
            self.begin(mode, s0 + ms(300))
            self.started_by = "VIS"
            self.pic_start = s0 - ms(610)                  # start of the VIS leader (input sample index)
            return [("vis", mode.name)]
        return []

    def refine_vis(self, s, bits):
        """Start bit edge to the sample: best match of the ideal VIS (break + start + bits) around s."""
        ms = self.ms
        tones = [(-310, 1200, 10), (-300, 1900, 300), (0, 1200, 30)] + \
                [(30 + 30 * i, 1100 if bits[i] else 1300, 30) for i in range(8)] + [(270, 1200, 30)]
        best, cost_best = s, None
        for d in np.arange(-ms(12), ms(12), 1.0):
            cost = 0.0
            for t0, hz, L in tones:
                m = self.means([s + d + ms(t0 + 2)], ms(L - 4))[0]
                cost += (m - hz) ** 2 * L
            if cost_best is None or cost < cost_best:
                best, cost_best = s + d, cost
        return best

    # --- start without VIS --------------------------------------------------------------------------------------------
    def sync_starts(self, lo):
        """Start (absolute, ms precision) of every sync pulse after lo: >= 4 ms at 1200 Hz."""
        ms = self.ms
        t = np.arange(max(lo, self.base), self.end - ms(5), ms(1))
        if len(t) < 10:
            return np.zeros(0)
        low = np.nonzero(self.means(t, ms(4)) < 1300)[0]
        if len(low) == 0:
            return np.zeros(0)
        first = low[np.r_[True, np.diff(low) > 3]]
        return t[first]

    def search_sync(self):
        """A picture already in progress: syncs at the frame period of one mode, SYNC_MIN or more in a row. The sync
        is the lowest tone of SSTV: its offset is guessed from the lowest frequencies of the last 5 s (AFC) and a few
        thresholds around it are tried."""
        ms = self.ms
        # v0.28.5: 10 s back (it was 5 s: 8 syncs of PD 180 / PD 240 take 5.3 / 7 s, they never started)
        lo = max(self.after_pic, self.end - ms(self.SYNC_BACK_S * 1000), self.base)
        t = np.arange(lo, self.end - ms(5), ms(1))
        if len(t) < 10:
            return []
        self.foff = 0.0
        low = float(np.percentile(self.means(t, ms(4)), 1.5))
        guess = float(np.clip(round((low - 1200) / 25) * 25, -self.MAX_OFFSET, self.MAX_OFFSET))
        best = None
        for trial in sorted({0.0, guess - 50, guess, guess + 50}, key=lambda v: abs(v - guess)):
            if abs(trial) > self.MAX_OFFSET:
                continue
            self.foff = trial
            found = self.search_sync_at(lo)
            if found is not None and (best is None or found[0] > best[0]):
                best = found + (trial,)
        self.foff = 0.0
        if best is None:
            return []
        n_hit, m, s0, hits, trial = best
        q = [self.tone_snr(h + ms(1), ms(3)) for h in hits]  # the noise also has a comb of "syncs" now and then
        q = [v for v in q if v is not None]
        if not q or float(np.median(q)) < self.NOISE_SNR_DB:
            return []
        f = self.means(np.asarray(hits) + ms(1), ms(3))     # raw: foff is 0 here
        self.foff = float(np.median(f) - 1200) if len(f) else trial
        off, L = m.sync()
        if m.color == "R36":                                   # which half: separator 1500 = first, 2300 = second
            sep = self.means([s0 + ms(100.5)], ms(3.5))[0]
            if sep > 1900:
                s0 -= ms(150)
        self.begin(m, s0 - ms(off) - ms(sum(t[2] for t in m.pre)))
        self.started_by = "sync"
        self.pic_start = self.t0
        return [("sync", m.name)]

    def search_sync_at(self, lo):
        """(n_hit, mode, first sync, syncs on the comb) with the current foff, or None."""
        ms = self.ms
        starts = self.sync_starts(lo)
        if len(starts) < self.SYNC_MIN:
            return None
        best = None
        for m in MODES:
            P = ms(m.frame_ms / 2 if m.color == "R36" else m.frame_ms)      # Robot 36: a sync every half frame
            if P * (self.SYNC_MIN - 1) > self.end - starts[0]:
                continue
            tol = P * .004 + ms(1.5)
            for s0 in starts[:len(starts) - self.SYNC_MIN + 1]:
                j = np.round((starts - s0) / P)
                hit = (j >= 0) & (np.abs(starts - s0 - j * P) < tol)
                n_exp = int((self.end - ms(5) - s0) // P) + 1
                n_hit = len(set(j[hit].astype(int)))
                if n_hit >= self.SYNC_MIN and n_hit >= .6 * n_exp and (best is None or n_hit > best[0]):
                    best = (n_hit, m, float(s0), starts[hit])
                    break
        return best

    # --- picture --------------------------------------------------------------------------------------------------
    def begin(self, mode, t_img):
        self.mode = mode
        self.image = np.zeros((mode.height, mode.width, 3), np.uint8)
        self.frames_done = 0
        self.T_nom = self.ms(mode.frame_ms)
        self.T = self.T_nom
        self.t0 = t_img + self.ms(sum(s[2] for s in mode.pre))
        self.syncs = {}
        self.sync_snr = []
        self.sync_q = {}
        self.sync_freq = []
        self.missing = 0
        self.slant_ppm = 0.0
        self.trim(int(t_img - self.fs) - self.base)          # drop the track before the picture (1 s margin)

    SYNC_GATE_DB = 8.0               # a sync weaker than the median of the picture minus this is noise ...
    SYNC_GATE_MIN_DB = -1.0          # ... and never weaker than this (pure noise: median -3.5, 90 % under -0.4 dB)

    def sync_gate(self):
        """v0.28.5: the noise heard after the end of a transmission finds a 'sync' in ~90 % of the frames (26/12):
        the picture never ended (LOST_FRAMES) and noise lines were added at its bottom. Once the picture has 8
        syncs, a sync counts only if it is not much weaker than the picture's own syncs."""
        if len(self.sync_snr) < 8:
            return -99.0
        return max(self.SYNC_GATE_MIN_DB, float(np.median(self.sync_snr)) - self.SYNC_GATE_DB)

    def find_sync(self, k):
        off, L = self.mode.sync()
        p = self.t0 + k * self.T + self.ms(off) * self.T / self.T_nom
        cand = np.arange(p - self.ms(15), p + self.ms(15), 0.5)
        m = self.means(cand, self.ms(L))
        m = np.where(self.coherence(cand, self.ms(L)) > 0.3, m, 9999.0)   # not a window across two tones
        i = int(np.argmin(m))
        if m[i] < 1330:
            self.sync_at = (float(cand[i]), self.ms(L))                   # the pulse itself (S/N)
            return float(cand[i]) - self.ms(off) * self.T / self.T_nom
        return None

    def refit(self):
        if len(self.syncs) < 6:
            return
        k = np.array(sorted(self.syncs), np.float64)
        t = np.array([self.syncs[i] for i in k.astype(int)])
        keep = np.ones(len(k), bool)
        for _ in range(3):
            A = np.stack([np.ones(keep.sum()), k[keep]], 1)
            (t0, T), *_ = np.linalg.lstsq(A, t[keep], rcond=None)
            r = np.abs(t - (t0 + T * k))
            keep = r < max(self.ms(2), 3 * np.median(r[keep]) + 1)
            if keep.sum() < 6:
                return
        if abs(T / self.T_nom - 1) < 0.02:
            self.t0, self.T = float(t0), float(T)
            self.slant_ppm = (T / self.T_nom - 1) * 1e6

    def render(self, k):
        mode, scale = self.mode, self.T / self.T_nom
        start = self.t0 + k * self.T
        ch = {}
        for off, (kind, v, L) in zip(mode.offsets(), mode.segments):
            if kind != "s":
                continue
            w = mode.width if mode.color == "GBR" or v.startswith("Y") or mode.color == "R72" else mode.width
            a = start + self.ms(off) * scale
            edges = a + self.ms(L) * scale * np.arange(w + 1) / w
            ch[v] = to_level(self.means(edges[:-1], edges[1] - edges[0]))
        rows = frame_rows(mode, ch)
        n = mode.lines_per_frame
        self.image[k * n:(k + 1) * n] = np.clip(rows, 0, 255).astype(np.uint8)

    def decode_frames(self):
        events = []
        mode = self.mode
        while self.frames_done < mode.frames:
            k = self.frames_done
            if self.end < self.t0 + (k + 1) * self.T + self.ms(20):
                break
            s = self.find_sync(k)
            q = None
            if s is not None:
                at, L = self.sync_at                            # S/N on the middle of the pulse (no edges)
                q = self.tone_snr(at + L * .2, L * .6)
                gate = self.sync_gate()
                if q is not None and q < gate:                  # v0.28.5: a "sync" of the noise after the end
                    s = None
                else:
                    if q is not None:
                        self.sync_snr.append(q)
                    if q is not None and q >= 3.0:        # AFC only from real pulses (noise "syncs" pull it away)
                        self.sync_freq = (self.sync_freq + [self.means([at + L * .2], L * .6)[0] + self.foff])[-24:]
            if s is not None:
                self.syncs[k] = s
                self.sync_q[k] = q
                self.missing = 0
            else:
                self.missing += 1
            self.render(k)
            self.frames_done += 1
            events.append(("frame", k))
            if self.frames_done % 8 == 0:
                T_old, f_old = self.T, self.foff
                self.refit()
                if len(self.sync_freq) >= 8:                  # AFC: the offset follows a slow drift (LNB)
                    f = float(np.median(self.sync_freq)) - 1200
                    if abs(f - self.foff) > 10 and abs(f) < self.MAX_OFFSET:
                        self.foff = f
                if abs(self.T - T_old) > 0.05 or self.foff != f_old:   # timing or tones corrected: draw again
                    for j in range(self.frames_done):
                        self.render(j)
            if self.started_by == "sync" and self.frames_done == self.MIN_SYNC_FRAMES:
                q = self.snr_db()
                if q is None or q < self.NOISE_SNR_DB or abs(self.slant_ppm) > self.NOISE_PPM:
                    return events + self.drop("noise")
            if self.missing >= self.LOST_FRAMES:
                return events + self.finish("signal lost")
        if self.frames_done >= mode.frames:
            return events + self.finish("complete")
        return events

    MIN_SYNC_FRAMES = 20             # a picture started from the syncs and shorter than this is not kept

    def drop(self, reason):
        """A start from the syncs that is not a picture: nothing kept, the search goes on after it."""
        self.mode = None
        self.vis_next = max(self.vis_next, self.base)
        self.after_pic = int(self.t0 + self.frames_done * self.T)
        self.foff = 0.0
        return [("abort", reason)]

    def finish(self, reason):
        if self.started_by == "sync" and self.frames_done < self.MIN_SYNC_FRAMES:
            return self.drop("too short")
        self.refit()
        for j in range(self.frames_done):
            self.render(j)
        # v0.28.5 (26/12, pictures "in pieces"): the frames after the last sync are the noise heard after the end of
        # the transmission (LOST_FRAMES of them): they are blanked and not counted
        n = self.mode.lines_per_frame
        valid = (max(self.syncs) + 1) if self.syncs else self.frames_done
        valid = min(valid, self.frames_done)
        if reason != "complete" and valid < self.frames_done:
            self.image[valid * n:] = 0
        else:
            valid = self.frames_done
        # a picture joined late (started from its syncs, no VIS) whose transmission then ENDED: what was received
        # is the end of the picture, so it goes to the bottom (before, it was always drawn from the top line)
        placed, first = "top", 0
        if self.started_by == "sync" and reason == "signal lost" and valid < self.mode.frames:
            # v0.72.0: lines of noise taken before the first real sync (the level was not known yet): left out
            gate = self.sync_gate()
            first = next((k for k in sorted(self.sync_q) if self.sync_q[k] is not None and self.sync_q[k] >= gate), 0)
            first = first if first < valid else 0
            rows = (valid - first) * n
            self.image[-rows:] = self.image[first * n:valid * n].copy()
            self.image[:-rows] = 0
            placed = "bottom"
        self.last_image, self.last_mode = self.image.copy(), self.mode
        self.last_end = int(self.t0 + valid * self.T)          # v0.71.0: the FSK ID starts here
        # for the archive: input samples of the transmission, how it started, clock error, lines
        self.last_span = (int(self.pic_start), int(self.t0 + self.frames_done * self.T))
        self.last_info = {"mode": self.mode.name, "vis": self.mode.vis, "start": self.started_by,
                          "lines": min(self.mode.height, (valid - first) * n), "placed": placed,
                          "height": self.mode.height, "width": self.mode.width, "end": reason,
                          "clock_ppm": round(self.slant_ppm, 1), "tone_offset_hz": round(self.foff),
                          "syncs_found": len(self.syncs), "frames": self.frames_done,
                          "snr_db": round(self.snr_db(), 1) if self.snr_db() is not None else None}
        self.mode = None
        self.vis_next = self.after_pic = int(self.t0 + self.frames_done * self.T)
        self.foff = 0.0
        return [("done", reason)]

    def flush(self):
        """End of the audio: close a picture being received."""
        if self.mode is not None and self.frames_done:
            return self.finish("audio ended")
        return []
