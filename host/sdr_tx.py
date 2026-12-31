"""Narrow-mode TX through the ADALM-Pluto (SSTV in SSB, RTTY/FSK; QO-100 NB uplink 2400.xxx MHz or any band).

SSTV and FSK are one tone at a time: the SSB signal of a tone at f Hz is exp(+j 2 pi f t) (USB; LSB = -f), so the
IQ is built directly from the frequency track with constant envelope: no sideband filter, no images, no peaks for the
PA. The Pluto LO sits LO_OFFSET below the dial (its leakage stays out of the channel); the track is moved up by that
offset in software. Rate = pluto.SHARED_RATE (2.4 MS/s, the same clock as a Pluto RX: an RX on the same Pluto keeps
working). Output also to an IQ file ('file:PATH', complex64) = no RF, for tests.

The transmission runs only when the user presses TX in the SSTV window (never from tests: they use the file)."""
import threading
import time

import numpy as np

import pluto

RATE = pluto.SHARED_RATE
LO_OFFSET = 100e3
BLOCK_S = 0.1
AMPLITUDE = 1.4                            # x pluto.PlutoTx.PEAK = 0.68 of the DAC full scale (constant envelope)


class ToneIq:
    """Frequency track (Hz at `fs`) -> complex IQ at `rate`, `offset_hz` added, in blocks (phase continuous)."""

    def __init__(self, track, fs, rate=RATE, offset_hz=LO_OFFSET, lsb=False, amplitude=AMPLITUDE):
        self.track = np.asarray(track, np.float64) * (-1 if lsb else 1)
        self.fs, self.rate, self.off, self.amp = float(fs), float(rate), float(offset_hz), amplitude
        self.pos = 0                                                    # output samples done
        self.phase = 0.0
        self.total = int(len(self.track) * self.rate / self.fs)

    def seconds(self):
        return self.total / self.rate

    def done(self):
        return self.pos >= self.total

    def next(self, n):
        n = min(int(n), self.total - self.pos)
        if n <= 0:
            return np.zeros(0, np.complex64)
        t = (self.pos + np.arange(n)) * (self.fs / self.rate)           # position in the track
        f = np.interp(t, np.arange(len(self.track)), self.track) + self.off
        ph = self.phase + np.cumsum(2 * np.pi * f / self.rate)
        self.phase = float(ph[-1] % (2 * np.pi))
        self.pos += n
        return (self.amp * np.exp(1j * ph)).astype(np.complex64)


FM_DEVIATIONS = {"FM": 2500.0, "FM wide": 5000.0}       # v0.57.0: peak deviation (12.5 / 25 kHz channels)


class FmToneIq(ToneIq):
    """v0.57.0 (the user, 30/12): SSTV / FSK in FM. The audio of the tones (constant amplitude, its own phase)
    modulates the carrier: instantaneous frequency = offset + deviation x audio. No pre-emphasis (an FM receiver
    with de-emphasis loses ~1-2 dB on the white tones only; the SSTV decoders follow the frequency, not the level).
    Same interface as ToneIq (next, done, seconds, pos)."""

    def __init__(self, track, fs, rate=RATE, offset_hz=LO_OFFSET, deviation=2500.0, amplitude=AMPLITUDE):
        super().__init__(track, fs, rate, offset_hz, False, amplitude)
        tr = np.asarray(track, np.float64)
        self.audio = np.sin(np.cumsum(2 * np.pi * tr / float(fs), dtype=np.float64))       # the SSTV audio, phase continuous
        self.dev = float(deviation)

    def next(self, n):
        n = min(int(n), self.total - self.pos)
        if n <= 0:
            return np.zeros(0, np.complex64)
        t = (self.pos + np.arange(n)) * (self.fs / self.rate)
        a = np.interp(t, np.arange(len(self.audio)), self.audio)
        f = self.off + self.dev * a
        ph = self.phase + np.cumsum(2 * np.pi * f / self.rate)
        self.phase = float(ph[-1] % (2 * np.pi))
        self.pos += n
        return (self.amp * np.exp(1j * ph)).astype(np.complex64)


def make_tones(track, fs, side):
    """ToneIq for USB / LSB, FmToneIq for 'FM' / 'FM wide'."""
    if side in FM_DEVIATIONS:
        return FmToneIq(track, fs, deviation=FM_DEVIATIONS[side])
    return ToneIq(track, fs, lsb=side == "LSB")


class PlutoSender(threading.Thread):
    """Sends a ToneIq on the Pluto (or to 'file:PATH'). stop() ends at once; always muted at the end."""

    def __init__(self, tones, dial_mhz, gain_db, uri=pluto.DEFAULT_URI, log=print,
                 open_tx=None):
        super().__init__(daemon=True)
        self.open_tx = open_tx                        # v0.72.0: open_tx(freq_hz, rate, gain_db): the PLUTO+
        self.tones, self.dial, self.gain, self.uri, self.log = tones, dial_mhz, gain_db, uri, log
        self.running = True
        self.error = ""
        self.sent_s = 0.0
        self.tx = None

    def run(self):
        try:
            import converters
            import harmonic as H
            lo, h = converters.tx_plan(self.dial)         # v0.56.0: 3 cm = f / 3 with cube-root samples; v0.76.0: IF
            f = ((self.dial - lo) * 1e6 - LO_OFFSET) / h
            if lo:
                self.log(f"CONVERTER: SDR at {self.dial - lo:.6f} MHz + LO {lo:.6f} = {self.dial:.6f} MHz")
            self.tx = self.open_tx(f, RATE, self.gain) if self.open_tx else pluto.PlutoTx(f, RATE, self.gain, self.uri)
            if h > 1:
                self.tx.root = H.Root(h)
                self.log(f"3rd HARMONIC: Pluto on {(self.dial * 1e6 - LO_OFFSET) / h / 1e6:.6f} MHz x {h}; "
                         "band-pass filter required")
            kind = "FM" if isinstance(self.tones, FmToneIq) else "SSB"
            self.log(f"PLUTO {kind} TX {self.dial:.6f} MHz (LO {self.dial - LO_OFFSET / 1e6:.6f}), "
                     f"{self.tones.seconds():.0f} s, attenuation {self.gain:g} dB" +
                     (" — IQ file, no RF" if self.uri.startswith("file:") else ""))
            t_chk = time.time()
            n = int(RATE * BLOCK_S)
            while self.running and not self.tones.done():
                self.tx.write(self.tones.next(n))
                self.sent_s = self.tones.pos / RATE
                if time.time() - t_chk > 1.0:
                    t_chk = time.time()
                    why = self.tx.foreign_change()
                    if why:
                        self.error = "another program changed the Pluto: " + why
                        break
            if self.running and not self.error:
                self.tx.write(np.zeros(self.tx.block, np.complex64))          # push the last partial block out
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        finally:
            try:
                if self.tx is not None:
                    self.tx.close()
            except Exception:
                pass
            self.running = False
            self.log("PLUTO SSB TX END" + (f" ({self.error})" if self.error else ""))

    def stop(self):
        self.running = False
        self.join(timeout=3)


def plus_sender(tones, dial_mhz, gain_db, store, log=print):
    """v0.72.0: the same sender on the PLUTO+ (address, switch and checks of its Settings page)."""
    import pluto_plus
    return PlutoSender(tones, dial_mhz, gain_db, pluto_plus.uri_of(store), log=log,
                       open_tx=lambda f, rate, gain: pluto_plus.open_tx(store, f, rate, gain))
