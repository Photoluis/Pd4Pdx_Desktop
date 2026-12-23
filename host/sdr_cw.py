"""CW (A1A) through an SDR transmitter (ADALM-Pluto, HackRF One, or an IQ file for tests).

The carrier is exactly on the dial: the SDR LO sits sdr_tx.LO_OFFSET below (its leakage stays out of the channel)
and the carrier is made in software at +LO_OFFSET. Keying with shaped edges: the on/off keying of lmx_cw.elements is
smoothed with a raised-cosine (Hann) window RISE_S long, so the edges have no clicks (occupied bandwidth ~ 2 / RISE_S).
The envelope of one pass is built at ENV_RATE and interpolated to the SDR rate block by block; repeat_s > 0 sends
the text again after that pause (beacon). stop() ramps the carrier down in RISE_S, then the source ends.

Interface as sdr_tx.ToneIq (seconds, done, next, pos): the same senders (sdr_tx.PlutoSender, hackrf.HackrfSender)
transmit it. The transmission runs only when the user presses TX CW or TUNE (tests write to a file)."""
import math

import numpy as np

import lmx_cw
import sdr_tx

ENV_RATE = 48000
RISE_S = 0.005


def keying_envelope(text, wpm, rise_s=RISE_S, rate=ENV_RATE):
    """Envelope 0..1 of one pass of `text` at `wpm` (PARIS), sampled at `rate`, with Hann-shaped edges."""
    if not 5 <= wpm <= 40:
        raise ValueError("CW 5..40 WPM")
    els = lmx_cw.elements(text)
    if not els:
        raise ValueError("CW: empty text")
    unit = 1.2 / wpm
    r = max(1, int(round(rise_s * rate)))
    total = sum(u for _on, u in els) * unit
    key = np.zeros(int(math.ceil(total * rate)) + 2 * r, np.float32)
    t = 0.0
    for on, units in els:
        if on:
            a, b = int(round(t * rate)) + r, int(round((t + units * unit) * rate)) + r
            key[a:b] = 1.0
        t += units * unit
    w = np.hanning(r + 2)[1:-1]
    env = np.convolve(key, w / w.sum(), mode="same").astype(np.float32)
    return np.clip(env, 0.0, 1.0)


class CwIq:
    """Keyed carrier at `offset_hz` as complex IQ at `rate`. tune=True: steady carrier until stop()."""

    def __init__(self, text="", wpm=20, repeat_s=0.0, tune=False, rate=sdr_tx.RATE, offset_hz=sdr_tx.LO_OFFSET,
                 amplitude=sdr_tx.AMPLITUDE, rise_s=RISE_S):
        self.rate, self.off, self.amp, self.tune = float(rate), float(offset_hz), float(amplitude), bool(tune)
        self.rise = max(1e-4, float(rise_s))
        self.env = None if tune else keying_envelope(text, wpm, rise_s)
        self.pass_s = 0.0 if tune else len(self.env) / ENV_RATE
        self.period_s = self.pass_s + float(repeat_s) if repeat_s and repeat_s > 0 else 0.0
        self.pos = 0
        self.phase = 0.0
        self.stopping_at = None                       # sample where stop() was asked
        self.finished = False

    def seconds(self):
        return math.inf if self.tune or self.period_s else self.pass_s

    def stop(self):
        if self.stopping_at is None:
            self.stopping_at = self.pos

    def done(self):
        return self.finished

    def _envelope(self, t):
        """Envelope at times t (s from the start)."""
        if self.tune:
            e = np.minimum(1.0, t / self.rise)
            e = 0.5 - 0.5 * np.cos(np.pi * e)
        else:
            tp = np.mod(t, self.period_s) if self.period_s else t
            e = np.interp(tp * ENV_RATE, np.arange(len(self.env)), self.env, left=0.0, right=0.0)
        if self.stopping_at is not None:
            down = 1.0 - np.clip((t - self.stopping_at / self.rate) / self.rise, 0.0, 1.0)
            e = e * (0.5 - 0.5 * np.cos(np.pi * down))
        return e

    def next(self, n):
        n = int(n)
        if self.finished or n <= 0:
            return np.zeros(0, np.complex64)
        end = None
        if self.stopping_at is not None:
            end = self.stopping_at + int(self.rise * self.rate) + 1
        elif not self.tune and not self.period_s:
            end = int(self.pass_s * self.rate)
        if end is not None:
            n = min(n, end - self.pos)
            if n <= 0:
                self.finished = True
                return np.zeros(0, np.complex64)
        t = (self.pos + np.arange(n)) / self.rate
        ph = self.phase + 2 * np.pi * self.off * (np.arange(1, n + 1) / self.rate)
        self.phase = float(ph[-1] % (2 * np.pi))
        self.pos += n
        if end is not None and self.pos >= end:
            self.finished = True
        return (self.amp * self._envelope(t) * np.exp(1j * ph)).astype(np.complex64)
