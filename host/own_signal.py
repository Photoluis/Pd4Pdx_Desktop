"""v0.69.0 (the user, 31/12): MONITOR OF MY OWN SIGNAL while transmitting through a transponder (no Qt here).

From the spectra of whatever receives the downlink at that moment (full duplex): is my signal there, how strong it is
against the beacon (QO-100: never above it) and over the noise, and for CW / FT8 how far it is from where it should be.
"There" means that the power in my channel rose with the PTT: it is compared with the seconds before. Someone already in
the channel is told apart ("busy"); the figure of a voice signal is the peak of the last seconds.
Transponders: QO-100 NB and WB (uplink + 8089.5 MHz) and the linear / FM ones of the satellite list, inverting or not,
with the Doppler of both ways. Direct bands: nothing (no downlink of my own to measure)."""
import time

import numpy as np

QO100_SHIFT = 8089.5
NB_BEACON = (10489.750, 1.6e3)            # BPSK beacon of the NB transponder: MHz, half width Hz
WB_BEACON = (10491.500, 600e3)            # A71A: the flat part of 1500 kS
C_KMS = 299792.458
# half channel of each kind of transmission, Hz from the dial (uplink side)
BANDS = {"USB": (300.0, 2700.0), "LSB": (-2700.0, -300.0), "CW": (-400.0, 400.0), "AM": (-3000.0, 3000.0),
         "FM": (-6000.0, 6000.0)}
RISE_DB = 4.0                             # the channel must rise this much with the PTT
MIN_SNR_DB = 3.0
WAIT_S = 2.0                              # space delay (QO-100 0.25 s) + buffers of the receiver
HOLD_S = 3.0
NONE, WAIT, HEARD, MISSING, BUSY = "none", "wait", "heard", "missing", "busy"


def band_of(side, tone_hz=None):
    """(low, high) Hz from the dial. tone_hz = FT8 / FT4 audio offset (50 Hz wide signal)."""
    if tone_hz is not None:
        return tone_hz - 5.0, tone_hz + 55.0
    return BANDS.get(side, BANDS["FM"] if str(side).startswith("FM") else BANDS["USB"])


def downlink(ul_mhz, row=None, rate_kms=0.0):
    """Where an uplink frequency comes down (MHz as received here), or None when it is not in the transponder.
    row = transmitter of the satellite list (type, ul lo, ul hi, dl lo, dl hi, mode, class, inverting, ...)."""
    if row is None:
        return ul_mhz + QO100_SHIFT if 2400.0 <= ul_mhz <= 2410.0 else None
    u0, u1, d0, d1, inv = float(row[1]), float(row[2]), float(row[3]), float(row[4]), bool(row[7])
    if not u0 or not d0:
        return None
    u1, d1 = u1 or u0, d1 or d0
    k = 1.0 - rate_kms / C_KMS
    at_sat = ul_mhz * k
    if not u0 - 0.02 <= at_sat <= u1 + 0.02:
        return None
    if d1 - d0 < 0.004:                                    # one channel (FM repeater): one downlink
        dl = (d0 + d1) / 2
    else:
        dl = d1 - (at_sat - u0) if inv else d0 + (at_sat - u0)
    return dl * k


def channel(ul_mhz, side, row=None, rate_kms=0.0, tone_hz=None, sr=None):
    """(low MHz, high MHz) of my signal on the downlink, or None. sr = symbol rate of a DATV carrier."""
    a, b = (-0.4 * sr, 0.4 * sr) if sr else band_of(side, tone_hz)
    edges = [downlink(ul_mhz + x / 1e6, row, rate_kms) for x in (a, b)]
    if None in edges:
        return None
    if row is not None and abs(edges[1] - edges[0]) * 1e6 < 1:            # FM channel: its own width
        return edges[0] + a / 1e6, edges[0] + b / 1e6
    return min(edges), max(edges)


def density(f, lin, lo, hi):
    """(mean power of the bins in lo..hi, number of bins)"""
    sel = (f >= lo) & (f <= hi) & np.isfinite(lin)
    n = int(sel.sum())
    return (float(lin[sel].mean()) if n else float("nan")), n


def noise(f, lin, lo, hi, margin_mhz):
    """Noise density around a channel: the quiet part (30th percentile, corrected to a mean) outside it."""
    sel = np.isfinite(lin) & (f > lo - margin_mhz) & (f < hi + margin_mhz) & ((f < lo - 3e-4) | (f > hi + 3e-4))
    if sel.sum() < 12:
        return float("nan")
    return float(np.percentile(lin[sel], 30)) * 1.1


class OwnSignal:
    """feed() with every spectrum, also before the PTT (the reference of the free channel); then .state, .snr_db,
    .rel_db (against the beacon: total power in NB, density in WB), .err_hz, .history [(time, rel or snr)]."""

    def __init__(self):
        self.clear()
        self.history = []

    def clear(self):
        self.state, self.snr_db, self.rel_db, self.err_hz = NONE, None, None, None
        self.before, self.peaks, self.beacons = [], [], []
        self.base, self.t_on, self.chan, self.was_on = None, 0.0, None, False

    def feed(self, centre_mhz, span_hz, db, chan, on_air, now=None, tone_mhz=None, wide=False):
        """chan = channel(); tone_mhz = where the carrier of a CW / FT8 signal should be; wide = DATV in the WB."""
        now = time.time() if now is None else now
        if chan is None:
            self.clear()
            return self.state
        width = chan[1] - chan[0]
        if self.chan is None or abs(chan[0] - self.chan[0]) > max(2e-4, 0.3 * width):    # another channel
            keep = self.was_on
            self.clear()
            self.was_on = keep
            self.t_on = now
        self.chan = chan
        n = len(db)
        f = centre_mhz + (np.arange(n) - n / 2) * span_hz / n / 1e6
        step = span_hz / n / 1e6
        pad = 0.0 if wide else 1.0e-4                      # 100 Hz more on each side: residual error of the LNB
        lo, hi = chan[0] - max(pad, step / 2), chan[1] + max(pad, step / 2)
        if lo < f[0] or hi > f[-1]:
            self.state = NONE                              # my downlink is outside the band received now
            self.was_on = on_air
            return self.state
        lin = 10.0 ** (np.asarray(db, float) / 10.0)
        nz = noise(f, lin, lo, hi, 2.0 if wide else 0.02)
        dens, bins = density(f, lin, lo, hi)
        if not np.isfinite(nz) or not bins:
            self.state = NONE
            return self.state
        power = max(0.0, dens - nz) * (1.0 if wide else bins * step)
        snr = dens / nz
        if on_air and not self.was_on:
            self.t_on = now
            ref = [p for t, p in self.before if now - t < 4.0]
            self.base = float(np.median(ref)) if ref else None
            self.peaks = []
            self.err_hz = None
        if not on_air:
            if self.was_on:                                # tail of my own signal: not a reference
                self.before = []
                self.t_off = now
            if now - getattr(self, "t_off", 0.0) > 1.5:
                self.before = [(t, p) for t, p in self.before if now - t < 4.0] + [(now, snr)]
            self.was_on = False
            self.state = NONE
            return self.state
        self.was_on = True
        # beacon: mean of the last seconds, only when its band is received and it is not my own channel
        self.rel_db_now = None
        b, half = WB_BEACON if wide else NB_BEACON
        b0, b1 = b - half / 1e6, b + half / 1e6
        if 10480 < centre_mhz < 10510 and b0 > f[0] and b1 < f[-1] and (hi < b0 or lo > b1):
            bd, bn = density(f, lin, b0, b1)
            bz = noise(f, lin, b0, b1, 2.0 if wide else 0.02)
            if bn and np.isfinite(bz) and bd > 2 * bz:
                self.beacons = self.beacons[-19:] + [(bd - bz) * (1.0 if wide else bn * step)]
        self.peaks = [x for x in self.peaks if now - x[0] < HOLD_S] + [(now, power, snr)]
        best = max(self.peaks, key=lambda x: x[1])
        self.snr_db = 10 * np.log10(max(best[2], 1e-6))
        rise = 10 * np.log10(max(best[2], 1e-9) / self.base) if self.base else self.snr_db
        there = self.snr_db >= MIN_SNR_DB and rise >= RISE_DB
        if there:
            self.state = HEARD
        elif now - self.t_on < WAIT_S:
            self.state = WAIT
        else:
            self.state = BUSY if self.base and 10 * np.log10(self.base) >= MIN_SNR_DB else MISSING
        self.rel_db = None
        if there and self.beacons and best[1] > 0:
            self.rel_db = 10 * np.log10(best[1] / float(np.mean(self.beacons)))
        if there and tone_mhz is not None:
            near = np.abs(f - tone_mhz) < 6e-4
            if near.sum() > 4:
                v = np.where(near, lin, 0.0)
                i = int(np.argmax(v))
                sel = np.abs(f - f[i]) < max(1e-4, 1.5 * step)
                w = np.clip(lin[sel] - nz, 0, None)
                if w.sum() > 0 and v[i] > 4 * nz:
                    e = (float((f[sel] * w).sum() / w.sum()) - tone_mhz) * 1e6
                    self.err_hz = e if self.err_hz is None else 0.7 * self.err_hz + 0.3 * e
        self.history = [h for h in self.history if now - h[0] < 120] + [(now, self.rel_db if self.rel_db is not None
                                                                         else self.snr_db if there else None)]
        return self.state

    def verdict(self, wide=False):
        """"ok", "near" or "over" the level allowed against the beacon ("" = no beacon to compare).
        NB: not stronger than the beacon. WB: density at least 1 dB below the beacon."""
        if self.state != HEARD or self.rel_db is None:
            return ""
        limit = -1.0 if wide else 0.0
        return "over" if self.rel_db > limit else "near" if self.rel_db > limit - 2.0 else "ok"
