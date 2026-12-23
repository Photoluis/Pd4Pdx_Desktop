"""SDRplay as the only receiver (v0.12.0): ONE 10 MS/s stream of the whole QO-100 WB transponder feeds both the
band spectrum (SdrplayWide in rx_band) and the RX channel for leandvb, cut out in software. The spectrum stays live
while the RX decodes, and the RSPdx never runs in its narrow mode.

  hub = WideHub.acquire(lnb_lo, gain_db, lna, antenna)   # opened once, shared (reference counted)
  ch = hub.channel(dl_mhz, sr)                           # read(n) / rate / close(), like the other RX sources
  hub.latest(n)                                          # newest n samples, for the spectrum
  hub.release()

Measured 10/12 on the RSPdx: 10 MS/s with 0 samples lost, 15 % of a core; the channel (one FFT per block,
overlap-save, the bins of the channel, a smaller inverse FFT) 17-20 % of a core, exact on a test tone (-140 dB).
"""
import threading
import time

import numpy as np

WIDE_RATE = 10.0e6
CENTER_DL = 10495.0                    # MHz: 10490..10500 inside the 8 MHz IF filter (flat +-4 MHz)
HALF_FLAT_MHZ = 4.6
BLOCK = 500_000                        # 0.05 s per hub step
CALIB_DL = 10480.0                     # MHz: no signals there (below the NB transponder), only the LNB noise
SHAPE_N = 2048


def channel_decim(sr):
    """Decimation from 10 MS/s for a symbol rate: >400 kS 2.5 MS/s (1500 kS = 1.67 samples/symbol, as the RTL at
    2.4), >150 kS 1.25 MS/s, below 0.625 MS/s."""
    return 4 if sr > 400e3 else (8 if sr > 150e3 else 16)


class FastChannel:
    """Overlap-save channeliser: FFT of n per block, the n/decim bins around the channel times the low-pass filter,
    inverse FFT of n/decim = the channel at fs/decim. Phase kept continuous between blocks."""

    def __init__(self, fs, decim, f_off_hz, n=8192, taps=1025, bw=0.8):
        self.n, self.d, self.m = n, decim, taps
        step = n - (taps - 1)
        self.step = step - step % decim
        t = np.arange(taps) - taps // 2
        h = np.sinc(t * bw / decim) * np.kaiser(taps, 8.0)              # flat to +-0.4 x the output rate
        h /= h.sum()
        H = np.fft.fft(h, n).astype(np.complex64)
        self.k0 = int(round(f_off_hz / fs * n))
        self.nb = n // decim
        rel = np.arange(-self.nb // 2, self.nb // 2)
        self.idx = (rel + self.k0) % n
        self.hsel = H[rel % n]
        self.hist = np.zeros(taps - 1, np.complex64)
        self.buf = np.zeros(0, np.complex64)
        self.phase = 0.0
        self.rate = fs / decim
        self.offset_hz = self.k0 * fs / n                               # real centre (bin grid, <= fs/2n away)
        self.skip = (taps - 1) // decim

    def run(self, x):
        self.buf = np.concatenate([self.buf, x]) if len(self.buf) else x
        out = []
        while len(self.buf) >= self.step:
            blk = np.concatenate([self.hist, self.buf[:self.step]])
            if len(blk) < self.n:
                blk = np.concatenate([blk, np.zeros(self.n - len(blk), np.complex64)])
            X = np.fft.fft(blk)
            y = np.fft.ifft(np.fft.ifftshift(X[self.idx] * self.hsel)) * (self.nb / self.n)
            y = y[self.skip:self.skip + self.step // self.d]
            y *= np.complex64(np.exp(-2j * np.pi * self.phase))
            self.phase = (self.phase + self.k0 * self.step / self.n) % 1.0
            out.append(y.astype(np.complex64))
            self.hist = self.buf[self.step - (self.m - 1):self.step]
            self.buf = self.buf[self.step:]
        return np.concatenate(out) if out else np.zeros(0, np.complex64)


class HubChannel:
    """One RX channel from the hub: `read(n)` -> complex64 at `rate`, `close()`."""

    def __init__(self, hub, dl_mhz, sr):
        center = getattr(hub, "center", CENTER_DL)
        off = dl_mhz - center
        if abs(off) + sr * 0.675e-6 > HALF_FLAT_MHZ + 0.4:
            raise ValueError(f"SDRplay: {dl_mhz:.3f} MHz outside the 10 MS/s band {center - 5:g}..{center + 5:g}")
        self.hub = hub
        self.fc = FastChannel(WIDE_RATE, channel_decim(sr), off * 1e6)
        self.rate = self.fc.rate
        self.cond = threading.Condition()
        self.chunks, self.have, self.lost = [], 0, 0
        self.max_samples = int(self.rate * 2)
        self.closed = False

    def push(self, x):                                                   # hub thread
        y = self.fc.run(x)
        with self.cond:
            self.chunks.append(y)
            self.have += len(y)
            while self.have > self.max_samples and len(self.chunks) > 1:
                old = self.chunks.pop(0)
                self.have -= len(old)
                self.lost += len(old)
            self.cond.notify_all()

    def wake(self):
        with self.cond:
            self.cond.notify_all()

    def read(self, n):
        n = int(n)
        end = time.time() + 3.0
        with self.cond:
            while self.have < n:
                if self.closed or not self.hub.running:
                    raise IOError(self.hub.error or "SDRplay stopped")
                if time.time() > end:
                    raise IOError(self.hub.error or "SDRplay: no samples (3 s)")
                self.cond.wait(0.5)
            x = np.concatenate(self.chunks)
            out, rest = x[:n], x[n:]
            self.chunks, self.have = ([rest] if len(rest) else []), len(rest)
        return out

    def close(self):
        if not self.closed:
            self.closed = True
            self.hub.remove(self)
            self.hub.release()


class HubRef:
    """Handle of a spectrum user (rx_band.SdrplayWide): `latest(n)`, `close()`."""

    def __init__(self, hub):
        self.hub = hub

    def latest(self, n):
        return self.hub.latest(n)

    def shape_at(self, f_off_mhz):
        return self.hub.shape_at(f_off_mhz)

    def retune(self, center):
        return self.hub.retune(center)

    def skip(self):
        pass

    def close(self):
        if self.hub is not None:
            self.hub.release()
            self.hub = None


class WideHub(threading.Thread):
    _hub = None
    _glock = threading.Lock()

    @classmethod
    def acquire(cls, lnb_lo_mhz, gain_db=None, lna=4, antenna="A"):
        """The shared hub (opened on first use with these settings; later users share it as it is)."""
        with cls._glock:
            hub = cls._hub
            if hub is None or not hub.running:
                hub = cls(lnb_lo_mhz, gain_db, lna, antenna)
                cls._hub = hub
            hub.refs += 1
            return hub

    def __init__(self, lnb_lo_mhz, gain_db, lna, antenna):
        super().__init__(daemon=True)
        import sdrplay
        self.lo = float(lnb_lo_mhz)
        self.settings = (self.lo, gain_db, lna, antenna)
        self.src = sdrplay.SdrplaySource((CALIB_DL - self.lo) * 1e6, 0, gain_db, lna, antenna, wide=True)
        try:
            self.shape = self.measure_shape()
            self.src.tune((CENTER_DL - self.lo) * 1e6)
            time.sleep(0.15)
            self.src.skip()
        except Exception:
            self.src.close()
            raise
        self.refs, self.channels = 0, []
        self.center = CENTER_DL
        self.lock = threading.Lock()
        self.last = np.zeros(0, np.complex64)
        self.recent = []                                                 # last blocks (~0.2 s) for the spectrum
        self.running, self.error = True, ""
        self.start()

    def measure_shape(self):
        """IF filter shape (dB, SHAPE_N points over the 10 MHz, fftshifted, 0 dB in the middle) from the noise
        of an empty part of the band: the spectrum is divided by it, so a signal near the band edge keeps its
        real -3 dB width (the WB beacon at 10491.5 sits on the 8 MHz filter slope)."""
        time.sleep(0.25)
        self.src.skip()
        x = self.src.read(SHAPE_N * 200)
        fr = x.reshape(-1, SHAPE_N) * np.hanning(SHAPE_N).astype(np.float32)
        p = np.fft.fftshift(np.median(np.abs(np.fft.fft(fr, axis=1)) ** 2, axis=0))
        db = 10 * np.log10(p + 1e-20)
        k = 41                                                           # ~0.2 MHz running median: no spurs
        pad = np.pad(db, k // 2, mode="edge")
        sm = np.array([np.median(pad[i:i + k]) for i in range(SHAPE_N)])
        mid = SHAPE_N // 2
        return sm - float(np.median(sm[mid - SHAPE_N // 8:mid + SHAPE_N // 8]))

    def shape_at(self, f_off_mhz):
        """Filter shape (dB) at offsets (MHz) from the centre; at most 15 dB corrected (beyond: the band edge)."""
        grid = (np.arange(SHAPE_N) - SHAPE_N // 2) * WIDE_RATE / SHAPE_N / 1e6
        return np.maximum(np.interp(f_off_mhz, grid, self.shape), -15.0)

    def run(self):
        try:
            while self.running:
                x = self.src.read(BLOCK)
                with self.lock:
                    self.last = x
                    self.recent.append(x)
                    del self.recent[:-4]
                    chans = list(self.channels)
                for ch in chans:
                    ch.push(x)
        except Exception as e:
            if self.running:
                self.error = f"SDRplay: {e}"
        finally:
            self.running = False
            with self.lock:
                chans = list(self.channels)
            for ch in chans:
                ch.wake()
            try:
                self.src.close()
            except Exception:
                pass

    def retune(self, center):
        """Move the stream to another centre (spectrum view NB / WB). Refused (False) while an RX channel uses it."""
        if abs(center - self.center) < 1e-6:
            return True
        with self.lock:
            if self.channels:
                return False
            self.src.tune((center - self.lo) * 1e6)
            self.center = center
            self.recent, self.last = [], np.zeros(0, np.complex64)
        time.sleep(0.12)
        self.src.skip()
        return True

    def channel(self, dl_mhz, sr):
        if self.center != CENTER_DL:
            self.retune(CENTER_DL)                                       # the RX is on the WB: its centre (if free)
        ch = HubChannel(self, dl_mhz, sr)
        with WideHub._glock:
            self.refs += 1
        with self.lock:
            self.channels.append(ch)
        return ch

    def ref(self):
        return HubRef(self)

    def remove(self, ch):
        with self.lock:
            if ch in self.channels:
                self.channels.remove(ch)

    def latest(self, n):
        end = time.time() + 3.0
        while True:
            with self.lock:
                x = self.last if n <= len(self.last) else (np.concatenate(self.recent) if self.recent else self.last)
            if len(x) >= n:
                return x[-n:]
            if not self.running or time.time() > end:
                raise IOError(self.error or "SDRplay: no samples")
            time.sleep(0.05)

    def release(self):
        with WideHub._glock:
            self.refs -= 1
            if self.refs > 0:
                return
            if WideHub._hub is self:
                WideHub._hub = None
        self.running = False
        self.join(3)


def open_channel(dl_mhz, sr, lnb_lo_mhz, gain_db=None, lna=4, antenna="A"):
    """RX source for the RX monitor: a channel of the shared 10 MS/s stream."""
    hub = WideHub.acquire(lnb_lo_mhz, gain_db, lna, antenna)
    try:
        ch = hub.channel(dl_mhz, sr)
    finally:
        hub.release()                                                    # the channel holds its own reference
    return ch
