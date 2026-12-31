"""v0.74.0 (the user, 31/12): the DVB-S2 reception shows the whole band the receiver can give, not only the channel.

The receiver runs at its widest rate (PLUTO+ 10 MS/s = 8 MHz flat, ADALM-Pluto on usb 4.8 MS/s = 3.84 MHz, RTL 2.4 MS/s
= 1.92 MHz); FastChannel takes the DVB-S2 channel out of it for leandvb and for the RX monitor, and every 0.25 s the
spectrum of everything received goes to the main window. No receiver is opened here: `wrap` takes one already open."""
import numpy as np

import sdr_audio
from sdrplay_hub import FastChannel

FLAT = 0.8                               # flat part of the output of FastChannel
ROOM = 1.3                               # channel wanted: 1.3 x the symbol rate (roll-off 0.35 at -6 dB and more)


def decim_for(rate, sr):
    """Largest decimation whose flat band still holds the whole signal (1 = none)."""
    return next((d for d in (8, 4, 2) if rate / d * FLAT >= sr * ROOM), 1)


class WideSource:
    """IQ source of the RxEngine: read(n) = the channel at `rate`; wides_after(last) = the spectra of the whole band."""
    BLOCK_S = sdr_audio.SdrAudio.BLOCK_S
    wide_spectrum = sdr_audio.SdrAudio.wide_spectrum
    wides_after = sdr_audio.SdrAudio.wides_after

    def __init__(self, src, sr, centre_mhz):
        self.src, self.hw_centre = src, centre_mhz
        self.decim = decim_for(src.rate, sr)
        self.rate = src.rate / self.decim
        self.ch = FastChannel(src.rate, self.decim, 0.0, n=65536, taps=513) if self.decim > 1 else None
        self.wide, self.wides, self.wide_t = None, (), 0.0
        self.block = int(src.rate * self.BLOCK_S)
        self.parts, self.have = [], 0

    def read(self, n):
        while self.have < n:
            x = self.src.read(self.block)
            self.wide_spectrum(x)
            y = self.ch.run(x) if self.ch is not None else x
            if len(y):
                self.parts.append(y)
                self.have += len(y)
        x = np.concatenate(self.parts)
        self.parts, self.have = ([x[n:]] if len(x) > n else []), len(x) - n
        return x[:n]

    def close(self):
        self.src.close()


def wrap(src, sr, centre_mhz):
    """The source with its wide spectrum, or the source itself when it gives little more than the channel."""
    return WideSource(src, sr, centre_mhz) if decim_for(src.rate, sr) > 1 else src
