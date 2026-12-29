"""v0.56.0 (the user, 29/12): the 3 cm band (10000-10500 MHz) with the 3rd harmonic of an SDR (Pluto, HackRF).

The SDR is tuned to f / 3 and its complex samples are the CUBE ROOT of the wanted signal: magnitude ** (1/3) and
the (unwrapped, continuous) phase / 3. A frequency tripler (or the 3rd harmonic of the SDR output, picked by a band-
pass filter) raises the signal to the cube: (|x|^(1/3) e^(j phi/3))^3 = |x| e^(j phi) at 3 x f / 3 = f, so DVB-S2,
SSB, FM, AM and CW come out right on 3 cm. A plain 3rd harmonic WITHOUT this pre-distortion would triple the phase
(8PSK scrambled, SSB unreadable, FM deviation x 3).

A band-pass (or at least low-pass above 10.5 GHz plus the rejection of the fundamental) filter is ALWAYS needed:
the fundamental at f / 3 and the 2nd harmonic are much stronger than the 3rd.

Settings (QSettings, applied by the main window): band3cm_mode = harmonic3 (default) | fundamental. Fundamental =
an SDR reaching 10 GHz itself (none of the supported ones today) or the LMX2595 for a CW carrier only."""

import numpy as np

BAND_3CM = (10000.0, 10500.0)
CFG = {"mode": "harmonic3"}


def in_3cm(mhz):
    return BAND_3CM[0] <= float(mhz) <= BAND_3CM[1]


def factor(mhz):
    """Harmonic used to reach mhz with the SDR: 3 on the 3 cm band in harmonic3 mode, 1 otherwise."""
    return 3 if in_3cm(mhz) and CFG.get("mode", "harmonic3") == "harmonic3" else 1


class Root:
    """Streaming n-th root of a complex signal with a continuous phase across blocks."""

    def __init__(self, n=3):
        self.n = int(n)
        self.last = None                                  # last unwrapped phase of the previous block

    def run(self, x):
        x = np.asarray(x, np.complex64)
        if self.n <= 1 or not len(x):
            return x
        ph = np.angle(x).astype(np.float64)
        if self.last is not None:                         # continue the unwrap from the previous block
            ph = np.concatenate([[self.last], ph])
            ph = np.unwrap(ph)[1:]
        else:
            ph = np.unwrap(ph)
        self.last = float(ph[-1])
        mag = np.abs(x).astype(np.float64) ** (1.0 / self.n)
        return (mag * np.exp(1j * ph / self.n)).astype(np.complex64)


def power(x, n=3):
    """What the tripler does (for the tests): x ** n."""
    return np.asarray(x, np.complex128) ** n
