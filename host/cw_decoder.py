"""CW (Morse) decoder for audio from a receiver (SSB/CW demodulator), built to behave like a trained ear:
- finds the tone by itself (300..1200 Hz) and follows slow drift;
- envelope through a filter matched to the dot length (narrower at low speed = more sensitivity);
- threshold that follows noise and fading (QSB) separately;
- speed estimated continuously from the marks and gaps (hand keying, 5..50 WPM, any dash/dot weight);
- no hard dot/dash decision: a beam search scores every reading of a word (timing likelihood of every element +
  how frequent each character is + a bonus for known words, Q codes and callsign patterns) and keeps the best,
  as an operator who "hears" the word rather than counting dots. Glitches shorter than a third of a dot are merged.

Use: d = CwDecoder(fs); text = d.feed(samples) (float array, any block size) -> new decoded text; d.flush() at the
end. d.wpm, d.tone_hz, d.snr_db: current estimates. synth() makes test signals (hand keying, QSB, noise)."""
import math
import re

import numpy as np

MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
    "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....",
    "7": "--...", "8": "---..", "9": "----.", "/": "-..-.", "?": "..--..", ".": ".-.-.-", ",": "--..--",
    "=": "-...-", "+": ".-.-.", "-": "-....-", "<SK>": "...-.-", "<KN>": "-.--.",
}
CODE = {v: k for k, v in MORSE.items()}
PREFIXES = {c[:i] for c in MORSE.values() for i in range(1, len(c) + 1)}
# relative frequency in amateur CW traffic (letters of English text + callsign digits and signs), smoothed
FREQ = dict(E=12, T=9, A=8, O=7.5, I=7, N=7, S=6.5, R=6.5, H=5, D=4.5, L=4, C=3.5, U=3, M=2.5, W=2.4, F=2.2,
            G=2, Y=2, P=2, B=1.5, V=1.2, K=2.5, J=0.5, X=0.6, Q=1.2, Z=0.4)
FREQ.update({str(d): 1.5 for d in range(10)})
FREQ.update({"5": 3, "9": 2.5, "7": 2, "/": 0.8, "?": 0.6, "=": 0.6, "+": 0.5, ".": 0.2, ",": 0.2, "-": 0.1,
             "<SK>": 0.4, "<KN>": 0.3})
_TOT = sum(FREQ.values())
LOGP = {k: math.log(v / _TOT) for k, v in FREQ.items()}
WORDS = set("""CQ DE K KN AR SK BK R RR TU TNX TKS FB UR RST 5NN 599 579 589 559 73 88 GM GA GE GN OM YL HR HW ES PSE
AGN NR NAME OP RIG ANT PWR WX TEST QRL QRM QRN QRO QRP QRQ QRS QRT QRV QRX QRZ QSB QSL QSO QSY QTH LOC GL CUL DR VY
WID SRI BCN EME MS DX THE AND IS IN TO FOR MY ON VVV QRZ? HW? 1 2 3 4 5 TEMP SUNNY CLOUDY RAIN NW OK BT""".split())
CALL = re.compile(r"^([A-Z]{1,2}|[0-9][A-Z]|[A-Z][0-9])[0-9][A-Z]{1,4}(/[A-Z0-9]{1,4})?$")


# ------------------------------------------------------------------------------------------------ test signals
def synth(text, wpm=20, fs=8000, tone=700.0, snr_db=10.0, bw_hz=500.0, jitter=0.0, weight=3.0, qsb_db=0.0,
          qsb_hz=0.2, drift_hz=0.0, rise_s=0.005, seed=1, lead_s=1.0):
    """Keyed tone with raised-cosine edges. jitter: std of each element length (fraction, hand keying); weight: dash
    length in dots; snr_db: tone power over the noise power in bw_hz (the usual 'SNR in 500 Hz')."""
    rng = np.random.default_rng(seed)
    dot = 1.2 / wpm
    seq = []
    words = text.upper().split()
    for wi, w in enumerate(words):
        if wi:
            seq.append((0, 7))
        toks = re.findall(r"<[A-Z]+>|.", w)
        for li, ch in enumerate(toks):
            if li:
                seq.append((0, 3))
            code = MORSE.get(ch, "")
            for ei, e in enumerate(code):
                if ei:
                    seq.append((0, 1))
                seq.append((1, 1 if e == "." else weight))
    key = [np.zeros(int(lead_s * fs))]
    for on, u in seq:
        d = u * dot * max(0.3, 1 + jitter * rng.standard_normal())
        n = max(1, int(d * fs))
        key.append(np.full(n, float(on)))
    key.append(np.zeros(int(lead_s * fs)))
    k = np.concatenate(key)
    r = max(1, int(rise_s * fs))
    win = np.hanning(2 * r)
    k = np.convolve(k, win / win.sum(), mode="same")
    t = np.arange(len(k)) / fs
    phase = 2 * np.pi * (tone * t + 0.5 * drift_hz * t * t / max(t[-1], 1e-9))
    amp = 10 ** (qsb_db * (np.sin(2 * np.pi * qsb_hz * t) - 1) / 40)            # 0 .. -qsb_db
    s = k * amp * np.sin(phase)
    noise_pow = 0.5 / 10 ** (snr_db / 10) * (fs / 2) / bw_hz                     # tone power 0.5 vs noise in bw
    return (s + rng.standard_normal(len(s)) * math.sqrt(noise_pow)).astype(np.float32)


def cer(ref, hyp):
    """Character error rate (Levenshtein / length of the reference), spaces included."""
    a, b = ref.upper().split(), hyp.upper().split()
    a, b = " ".join(a), " ".join(b)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / max(1, len(a))


# ------------------------------------------------------------------------------------------------ decoder
class CwDecoder:
    FRAME_S = 0.002                   # envelope step (2 ms)
    OUTLIER = math.log(0.1) - 2.5     # log likelihood of a duration that fits no element (noise)
    FILTER_DOTS = 0.85                # envelope filter length (near the matched filter of a dot)
    MIN_FIT = -0.8                    # mean timing log-likelihood per element below which a word is not printed
    SQUELCH = 2.6                     # signal level / noise (amplitude) needed to key

    def __init__(self, fs=8000, tone_hz=None, wpm=20.0, f_lo=300.0, f_hi=1200.0):
        self.fs = int(fs)
        self.f_lo, self.f_hi = f_lo, f_hi
        self.tone_hz = tone_hz
        self.tone_fixed = tone_hz is not None
        self.wpm = float(wpm)
        self.snr_db = 0.0
        self.buf = np.zeros(0, np.float32)     # audio not yet turned into envelope frames
        self.phase = 0.0
        self.env = []                          # envelope frames (amplitude) not yet segmented
        self.noise = None
        self.sig = None
        self.sig_t = 0
        self.ring = []
        self.nf = 0
        self.state = 0
        self.run = 0                           # frames in the current state
        self.segs = []                         # (on, seconds) of the current word
        self.out = []
        self.marks = []                        # recent mark lengths (s), for the speed
        self.gaps = []
        self.spec = None
        self.lp = None
        self.lp_len = 0
        self.frames = []                       # (amplitude, noise, signal) of every envelope frame (soft decoding)
        self.f_base = 0                        # absolute index of frames[0]
        self.fi = 0                            # absolute index of the next frame
        self.word_f0 = None                    # frame where the first mark of the current word started

    # -- tone
    def _find_tone(self, x):
        n = 4096
        if len(x) < n:
            return
        seg = x[-n:] * np.hanning(n)
        p = np.abs(np.fft.rfft(seg)) ** 2
        self.spec = p if self.spec is None else 0.8 * self.spec + 0.2 * p
        f = np.fft.rfftfreq(n, 1 / self.fs)
        band = (f >= self.f_lo) & (f <= self.f_hi)
        i = np.argmax(np.where(band, self.spec, 0))
        if 0 < i < len(p) - 1:                                     # parabolic interpolation of the peak
            a, b, c = np.log(self.spec[i - 1:i + 2] + 1e-20)
            i = i + 0.5 * (a - c) / (a - 2 * b + c + 1e-20)
        f0 = i * self.fs / n
        if self.tone_hz is None or abs(f0 - self.tone_hz) > 60:
            self.tone_hz = f0
        else:
            self.tone_hz += 0.2 * (f0 - self.tone_hz)

    # -- envelope: mix to 0 Hz, boxcar of about 0.6 dot (matched to the dot), one value per 2 ms
    def _envelope(self, x):
        hop = int(self.FRAME_S * self.fs)
        n = (len(x) // hop) * hop
        if n == 0:
            return []
        t = np.arange(n) / self.fs
        w = 2 * np.pi * self.tone_hz
        z = x[:n] * np.exp(-1j * (w * t + self.phase))
        self.phase = (self.phase + w * n / self.fs) % (2 * np.pi)
        dot = 1.2 / self.wpm
        L_new = max(hop, int(self.FILTER_DOTS * dot * self.fs))
        if not self.lp_len or abs(L_new - self.lp_len) > 0.15 * self.lp_len:    # change only on a real change
            self.lp_len = L_new
        L = self.lp_len
        keep = int(self.FILTER_DOTS * 1.2 / 5 * self.fs)                  # raw history for the longest filter (5 WPM)
        if self.lp is None:
            self.lp = np.zeros(keep, complex)
        zz = np.concatenate([self.lp, z])
        c = np.cumsum(np.concatenate([[0], zz]))
        avg = (c[L:] - c[:-L]) / L
        self.lp = zz[-keep:]
        a = np.abs(avg)
        # one value per hop, aligned with the end of each hop
        start = len(zz) - n - (L - 1)                        # avg[k] ends at zz[k + L - 1]
        idx = np.arange(hop - 1, n, hop) + start
        idx = idx[idx >= 0]
        return list(a[idx]) if len(idx) else []

    # -- adaptive threshold: two clusters (noise, keyed signal) in the last 2 s of envelope, recomputed every 50 ms;
    # the signal level is held through long gaps and follows fading (QSB) from mark to mark
    def _threshold(self, a):
        self.ring.append(a)
        if len(self.ring) > 1000:
            del self.ring[:len(self.ring) - 1000]
        self.nf += 1
        if self.nf % 10 == 0 and len(self.ring) >= 100:
            # window: about 12 dots (follows fading), at least 0.3 s, at most the 2 s kept
            W = int(min(1000, max(150, 12 * 1.2 / self.wpm / self.FRAME_S)))
            v = np.array(self.ring[-W:])
            lo, hi = np.percentile(v, 25), np.percentile(v, 95)
            for _ in range(8):
                mid = (lo + hi) / 2
                n_, s_ = v[v <= mid], v[v > mid]
                lo = n_.mean() if len(n_) else lo
                hi = s_.mean() if len(s_) else hi
            frac = np.mean(v > (lo + hi) / 2)
            if hi > self.SQUELCH * lo and 0.08 < frac < 0.85:          # a keyed signal is in the window
                self.sig = hi if self.sig is None else 0.3 * self.sig + 0.7 * hi
                self.noise = lo
                self.sig_t = self.nf
            else:
                self.noise = float(np.median(v)) if self.sig is None else min(float(np.median(v)), self.noise * 1.5)
                if self.sig is not None and self.nf - self.sig_t > 2500:  # no signal for 5 s: forget the level
                    self.sig = None
        if self.state and self.run > 3 and self.sig is not None:        # follow fading during long marks
            self.sig += 0.01 * (a - self.sig)
        if self.sig is None or self.noise is None:
            self.snr_db = 0.0
            return float("inf"), float("inf")
        self.snr_db = 20 * math.log10(self.sig / max(self.noise, 1e-12))
        d = self.sig - self.noise
        return self.noise + 0.55 * d, self.noise + 0.35 * d

    def feed(self, x):
        x = np.asarray(x, np.float32)
        self.buf = np.concatenate([self.buf, x])
        self.hist = np.concatenate([getattr(self, "hist", np.zeros(0, np.float32)), x])[-4096:]
        if not self.tone_fixed:
            self._find_tone(self.hist)
        if self.tone_hz is None:
            self.buf = self.buf[-8192:]
            return ""
        hop = int(self.FRAME_S * self.fs)
        n = (len(self.buf) // hop) * hop
        frames = self._envelope(self.buf[:n])
        self.buf = self.buf[n:]
        for a in frames:
            hi, lo = self._threshold(a)
            self.frames.append((a, self.noise if self.noise is not None else -1.0,
                                self.sig if self.sig is not None else -1.0))       # -1: level not known yet
            self.fi += 1
            if len(self.frames) > 40000:                                   # 80 s kept
                cut = len(self.frames) - 30000
                del self.frames[:cut]
                self.f_base += cut
            s = 1 if (a > hi or (self.state and a > lo)) else 0
            if s == self.state:
                self.run += 1
                if not s and self.run * self.FRAME_S > 5 * 1.2 / self.wpm and self.segs:
                    self._word_end(self.fi - self.run)
                continue
            self._segment(self.state, self.run * self.FRAME_S)
            if s and not self.segs:
                self.word_f0 = self.fi - 1
            self.state, self.run = s, 1
        return self._take()

    def flush(self):
        end = self.fi - (self.run if not self.state else 0)
        self._segment(self.state, self.run * self.FRAME_S)
        self.state, self.run = 0, 0
        if self.segs:
            self._word_end(end)
        return self._take()

    def _take(self):
        t = "".join(self.out)
        self.out = []
        return t

    # -- segments: glitches shorter than a third of a dot are merged into the neighbours
    def _segment(self, on, dur):
        if dur <= 0:
            return
        dot = 1.2 / self.wpm
        if not self.segs:
            if on:
                self.segs.append([1, dur])
            return
        if dur < 0.33 * dot:
            # a glitch: give its time to the previous segment (a mark dropout or a noise spike in a gap)
            self.segs[-1][1] += dur
            self._pending_merge = True
            return
        if self.segs[-1][0] == on:
            self.segs[-1][1] += dur
        else:
            self.segs.append([on, dur])
            self.history = (getattr(self, "history", []) + [tuple(self.segs[-2])])[-40:]
            self.n_closed = getattr(self, "n_closed", 0) + 1
            if self.n_closed % 6 == 0:
                self._fit_timing(self.history)

    # -- timing model: dot, dash weight and filter shift that best explain the recent durations
    def _fit_timing(self, segs):
        """Grid search: marks are 1 or W dots, gaps 1, 3 or 7 dots; the envelope filter adds 'delta' to every
        mark and takes it from every gap. Score = sum of log mixture likelihoods (log-normal timing)."""
        if sum(1 for on, _d in segs if on) < 5:
            return
        m = np.array([d for on, d in segs if on])
        g = np.array([d for on, d in segs if not on and d < 12 * 1.2 / 5])
        best = None
        cur = None                                               # best score at the speed in use
        for wpm in sorted(set(np.arange(5, 61, 0.5)) | {self.wpm}):
            dot = 1.2 / wpm
            for w in (2.5, 3.0, 3.5, 4.0):
                for k in (-0.3, -0.15, 0.0, 0.15, 0.3):
                    delta = k * dot
                    mm = np.log(np.maximum(m - delta, 1e-3) / dot)
                    sc = np.sum(np.logaddexp(np.logaddexp(math.log(0.5) - mm ** 2 / 0.18,
                                                          math.log(0.4) - (mm - math.log(w)) ** 2 / 0.18),
                                             self.OUTLIER))                       # glitches and noise fragments
                    if len(g):
                        gg = np.log(np.maximum(g + delta, 1e-3) / dot)
                        sc += np.sum(np.logaddexp(np.logaddexp(np.logaddexp(
                            math.log(0.5) - gg ** 2 / 0.35, math.log(0.27) - (gg - math.log(3)) ** 2 / 0.35),
                            math.log(0.13) - (gg - math.log(7)) ** 2 / 0.35), self.OUTLIER))
                    if best is None or sc > best[0]:
                        best = (sc, wpm, w, delta)
                    if wpm == self.wpm and (cur is None or sc > cur):
                        cur = sc
        _sc, wpm, w, delta = best
        # a new speed must explain the durations clearly better than the one in use (one log unit per element):
        # noise fragments fit a faster speed slightly better, the faster speed shortened the envelope filter,
        # which made more fragments (it ran away to 60 WPM at -6 dB)
        def fits(speed, ww, dl):                                # share of marks that are a dot or a dash
            mm_ = np.log(np.maximum(m - dl, 1e-3) / (1.2 / speed))
            return np.mean((np.abs(mm_) < 0.4) | (np.abs(mm_ - math.log(ww)) < 0.4))
        cur_fit = fits(self.wpm, getattr(self, "weight", 3.0), getattr(self, "delta", 0.0))
        # the margin only while the speed in use explains the marks (else the sender changed speed: move freely)
        # and only on a weak signal (envelope S/N under 14 dB): a strong one makes no noise fragments
        if self.snr_db < 14 and cur_fit >= 0.45 and abs(wpm / self.wpm - 1) > 0.04 and _sc - cur < 1.0 * len(segs):
            wpm = self.wpm
        # an operator does not change speed abruptly: at most +-20 % per update (noise cannot run away with it)
        wpm = min(self.wpm * 1.2, max(self.wpm / 1.2, float(wpm)))
        self.wpm, self.weight, self.delta = wpm, float(w), float(delta) * (1.2 / wpm) / (1.2 / float(best[1]))

    # -- beam search over the readings of a word
    def _word_end(self, end=None):
        segs = [tuple(s) for s in self.segs]
        self.segs = []
        if not segs:
            return
        f0, self.word_f0 = self.word_f0, None
        if self.SOFT and end is not None and f0 is not None and f0 - 1 >= self.f_base:
            self._soft_word(f0, end)
            return
        if not segs[-1][0]:
            segs = segs[:-1]
        if not segs:
            return
        dot = 1.2 / self.wpm
        # the speed may have changed while the word was collected: split it again at the long gaps
        words, cur = [], []
        for on, d in segs:
            if not on and d + getattr(self, "delta", 0.0) > 5 * dot:
                if cur:
                    words.append(cur)
                cur = []
            elif on or cur:
                cur.append((on, d))
        if cur:
            words.append(cur)
        for w_segs in words:
            if len(words) > 1 or w_segs is not segs:
                self._decode_word(w_segs)
        return

    def _decode_word(self, segs):
        if segs and not segs[-1][0]:
            segs = segs[:-1]
        if not segs:
            return
        dot = 1.2 / self.wpm
        w = getattr(self, "weight", 3.0)
        delta = getattr(self, "delta", 0.0)
        segs = [(on, d - delta if on else d + delta) for on, d in segs]
        best = self._beam(segs, dot, w)
        if best:
            if self.out or getattr(self, "_started", False):
                self.out.append(" ")
            self.out.append(best)
            self._started = True

    # -- soft decoding: the frames of the word are read again without any hard on/off decision. A beam search over
    # the frames chooses together where every mark and gap begins and ends and which Morse reading they make:
    # each frame adds how well its level fits "on" or "off", each finished element how well its length fits a dot,
    # dash or gap, each character how frequent it is. A noise spike or a dropout of a few frames costs little when
    # the reading around it is good (the hard threshold turned it into an extra element)
    SOFT = True
    SOFT_SIGMA = 0.6                  # spread of the envelope (in noise amplitudes)
    SOFT_CLIP = 6.0                   # most one block can say for "on" or "off" (log)
    SOFT_WIDTH = 160
    SOFT_MIN = 20.0                   # best reading over "all noise" (log) needed to print the word

    def _soft_word(self, f0, end):
        dot = 1.2 / self.wpm
        w = getattr(self, "weight", 3.0)
        per = dot / self.FRAME_S
        step = max(1, int(round(per / 8)))                       # about 8 blocks per dot
        a0 = max(self.f_base, f0 - int(1.5 * per))
        a1 = min(self.fi, end + int(2.0 * per))
        fr = np.array(self.frames[a0 - self.f_base:a1 - self.f_base], np.float64)
        nb = len(fr) // step
        if nb < 3:
            return
        if self.noise is not None and self.sig is not None:     # levels not known yet (first word): the present ones
            fr[fr[:, 1] < 0, 1] = self.noise
            fr[fr[:, 2] < 0, 2] = self.sig
        if (fr[:, 1:] < 0).any():
            return
        fr = fr[:nb * step].reshape(nb, step, 3).mean(1)
        a, n, sg = fr[:, 0], fr[:, 1], np.maximum(fr[:, 2], fr[:, 1] * 1.5)
        sigma = self.SOFT_SIGMA * n
        # the envelope filter makes neighbouring frames alike: count each block as step*hop/L independent samples
        kappa = min(1.0, step * self.FRAME_S * self.fs / max(1, self.lp_len))
        llr = kappa * ((a - n) ** 2 - (a - sg) ** 2) / (2 * sigma ** 2)
        llr = np.clip(llr, -self.SOFT_CLIP, self.SOFT_CLIP)
        on_ll, off_ll = llr / 2, -llr / 2
        bt = step * self.FRAME_S
        sm, sgp = 0.30, 0.42
        min_run = 0.33 * dot / bt
        ll = self._ll
        # hypothesis key: (text, code, state, run) -> score; run = -1: leading silence (its length is free)
        hyps = {("", "", 0, -1): 0.0}
        for i in range(nb):
            new = {}

            def put(k, v):
                if v > new.get(k, -1e18):
                    new[k] = v
            lon, loff = on_ll[i], off_ll[i]
            for (txt, code, st, run), sc in hyps.items():
                if st:
                    if run * bt < 6 * w * dot / 3 + 2 * dot:             # a mark longer than a long dash: dropped
                        put((txt, code, 1, run + 1), sc + lon)
                    if run >= min_run:
                        d = run * bt
                        for e, u in ((".", 1), ("-", w)):
                            if code + e in PREFIXES:
                                put((txt, code + e, 0, 1), sc + ll(d, u, dot, sm) + loff)
                else:
                    put((txt, code, 0, run + 1 if run >= 0 else -1), sc + loff)
                    if run < 0:
                        put((txt, code, 1, 1), sc + lon)
                    elif run >= min_run:
                        d = run * bt
                        put((txt, code, 1, 1), sc + ll(d, 1, dot, sgp) + lon)         # next element
                        ch = CODE.get(code)
                        if ch:
                            c = sc + 0.6 * LOGP.get(ch, -8) + lon
                            put((txt + ch, "", 1, 1), c + ll(d, 3, dot, sgp))          # next character
                            if d > 4.5 * dot:                                          # next word (rare here:
                                put((txt + ch + " ", "", 1, 1), c + ll(d, 7, dot, sgp) - 3.0)  # words end at 5 dots)
            if len(new) > self.SOFT_WIDTH:
                hyps = dict(sorted(new.items(), key=lambda kv: -kv[1])[:self.SOFT_WIDTH])
            else:
                hyps = new
        final = []
        for (txt, code, st, run), sc in hyps.items():
            if st:
                if run < min_run:
                    continue
                d = run * bt
                opts = [(sc + ll(d, u, dot, sm), code + e) for e, u in ((".", 1), ("-", w)) if code + e in PREFIXES]
            else:
                opts = [(sc, code)]
            for sc2, c2 in opts:
                ch = CODE.get(c2)
                if not ch:
                    continue
                t = txt + ch
                wd = t.split(" ")[-1]
                bonus = 2.5 if (wd in WORDS or CALL.match(wd)) else 0.0
                final.append((sc2 + 0.6 * LOGP.get(ch, -8) + bonus, t))
        if not final:
            return
        sc, t = max(final)
        if sc - float(off_ll.sum()) < self.SOFT_MIN:            # not clearly better than noise alone
            return
        t = " ".join(t.split())
        if t:
            if self.out or getattr(self, "_started", False):
                self.out.append(" ")
            self.out.append(t)
            self._started = True

    @staticmethod
    def _ll(dur, units, dot, sigma):
        r = math.log(max(dur, 1e-4) / (units * dot))
        return -r * r / (2 * sigma * sigma)

    def _beam(self, segs, dot, w, width=64):
        sm, sg = 0.30, 0.42                                 # timing spread of marks / gaps (log scale)
        beams = [(0.0, "", "")]                             # (score, text, current code)
        for on, d in segs:
            nb = []
            if on:
                ldot, ldash = self._ll(d, 1, dot, sm), self._ll(d, w, dot, sm)
                for sc, txt, code in beams:
                    for e, l in ((".", ldot), ("-", ldash)):
                        if code + e in PREFIXES:
                            nb.append((sc + l, txt, code + e))
            else:
                l1, l3 = (self._ll(d, u, dot, sg) for u in (1, 3))
                for sc, txt, code in beams:
                    nb.append((sc + l1, txt, code))                                   # same character
                    ch = CODE.get(code)
                    if ch:
                        nb.append((sc + l3 + 0.6 * LOGP.get(ch, -8), txt + ch, ""))   # next character
            nb.sort(key=lambda b: -b[0])
            beams = nb[:width]
            if not beams:
                return "?"
        final = []
        for sc, txt, code in beams:
            ch = CODE.get(code)
            if ch:
                t = txt + ch
                bonus = 2.5 if (t in WORDS or CALL.match(t)) else 0.0
                final.append((sc + 0.6 * LOGP.get(ch, -8) + bonus, t))
        if not final:
            return "?"
        sc, t = max(final)
        if sc / len(segs) < self.MIN_FIT:                    # nothing that sounds like Morse: print nothing
            return ""
        return t
