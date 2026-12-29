"""v0.56.0 (the user, 29/12): digital noise reduction of the received audio in the narrow modes (SSB, CW, AM, FM)
on every band, like the DNR of the modern transceivers. Our own DSP (numpy only).

Short-time spectral attenuation: STFT of 256 samples at 12 kHz (21 ms), hop 128, sqrt-Hann windows (perfect
reconstruction). The noise spectrum is followed in each bin by a minimum tracker of the smoothed power (it drops at
once to a quieter value and climbs slowly, ~3 dB/s, so speech and CW never become "noise"). The gain of each bin is
a decision-directed Wiener gain (Ephraim-Malah) with over-subtraction and a floor that set the strength:

  level 1 = light   (floor -10 dB, over-subtraction 1.0)
  level 2 = medium  (floor -16 dB, 1.5)
  level 3 = strong  (floor -22 dB, 2.2)

The gains are smoothed across frequency and time to avoid "musical noise". Only the audio to the speakers goes
through it: the decoders (SSTV, SSDV, CW, telemetry) keep the untouched audio. Latency 21 ms."""

import numpy as np

N, HOP = 256, 128
LEVELS = {0: None, 1: (10 ** (-10 / 20), 1.0), 2: (10 ** (-16 / 20), 1.5), 3: (10 ** (-22 / 20), 2.2)}
LABELS = {0: "NR OFF", 1: "NR 1", 2: "NR 2", 3: "NR 3"}


class NoiseReducer:
    def __init__(self, fs=12000, level=2):
        self.fs = fs
        self.win = np.sqrt(np.hanning(N + 1)[:N]).astype(np.float64)    # sqrt-Hann, 50 % overlap = unity
        self.set_level(level)
        self.reset()

    def set_level(self, level):
        self.level = int(level) if int(level) in LEVELS else 0

    def reset(self):
        self.inbuf = np.zeros(N - HOP)                    # the last N - HOP samples of the input
        self.outbuf = np.zeros(N)                         # overlap-add tail
        self.p = None                                     # smoothed power per bin
        self.noise = None
        self.gain = np.ones(N // 2 + 1)
        self.post_prev = None
        self.frames = 0
        self.queue = np.zeros(0)
        frame_s = HOP / self.fs
        self.climb = 10 ** (3.0 / 10 * frame_s)           # noise estimate may rise 3 dB per second

    def run(self, x):
        """Audio block (float, any length) -> the same number of samples, delayed by N - HOP (21 ms at 12 kHz)."""
        x = np.asarray(x, np.float64)
        if self.level == 0 or not len(x):
            return x.astype(np.float32)
        floor, over = LEVELS[self.level]
        data = np.concatenate([self.inbuf, x])
        out = []
        pos = 0
        while pos + N <= len(data):
            frame = data[pos:pos + N] * self.win
            spec = np.fft.rfft(frame)
            pw = spec.real ** 2 + spec.imag ** 2
            if self.p is None:
                self.p = pw.copy()
                self.noise = pw.copy() + 1e-12
                self.post_prev = np.ones_like(pw)
            self.p = 0.7 * self.p + 0.3 * pw
            self.noise = np.where(self.p < self.noise, self.p, self.noise * self.climb) + 1e-12
            self.frames += 1
            post = pw / (over * self.noise)
            prio = 0.96 * self.gain ** 2 * self.post_prev + 0.04 * np.maximum(post - 1.0, 0.0)
            g = prio / (1.0 + prio)
            g = np.convolve(g, (0.25, 0.5, 0.25), mode="same")             # across frequency: no musical noise
            g = np.maximum(g, floor)
            if self.frames < 8:                           # learning the noise: let the audio through
                g = np.ones_like(g)
            self.gain, self.post_prev = g, post
            y = np.fft.irfft(spec * g, N) * self.win
            self.outbuf += y
            out.append(self.outbuf[:HOP].copy())
            self.outbuf = np.concatenate([self.outbuf[HOP:], np.zeros(HOP)])
            pos += HOP
        self.inbuf = data[pos:]
        res = np.concatenate(out) if out else np.zeros(0)
        # keep the block length: a short block gives fewer samples now and more next time; pad / hold in a queue
        self.queue = np.concatenate([self.queue, res])
        n = min(len(x), len(self.queue))
        y, self.queue = self.queue[:n], self.queue[n:]
        return y.astype(np.float32)
