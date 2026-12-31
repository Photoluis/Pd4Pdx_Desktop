"""Speed of the spectrum and of the waterfalls (v0.67.0): 2 to 10 times per second, chosen by the user, and the
sensor that lowers it while the PC is overloaded.

The sensor looks at the CPU, the GPU and the delay of the GUI (how late its timers are): that delay is what is seen
as a jerky program on an old PC. It never goes above the chosen speed. No Qt here."""
RATES = (2, 3, 4, 6, 8, 10)
CHOICES = (2, 4, 6, 8, 10)
DEFAULT = 4

CPU_HIGH, GPU_HIGH, LAG_HIGH = 90, 97, .070         # %, %, s
CPU_OK, GPU_OK, LAG_OK = 70, 88, .025
DOWN_S, UP_S, UP_MAX_S = 3, 15, 240


def apply(rate):
    """The rhythm of the producer (SDR thread) and of the waterfalls."""
    import rx_band
    import sdr_audio
    sdr_audio.WIDE_EVERY_S = rx_band.ROW_S = 1.0 / rate


class Governor:
    def __init__(self, wanted=DEFAULT, adapt=True):
        self.adapt = adapt
        self.wait_up, self.t_up = UP_S, -1e9
        self.set_wanted(wanted)

    def set_wanted(self, wanted):
        self.wanted = wanted if wanted in RATES else DEFAULT
        self.rate = self.wanted
        self.bad = self.good = 0
        self.wait_up = UP_S

    @property
    def lowered(self):
        return self.rate < self.wanted

    def step(self, cpu, gpu, lag, now):
        """Once a second: cpu and gpu in % (None = not known), lag in s. Returns the rate to use now."""
        if not self.adapt:
            self.rate = self.wanted
            return self.rate
        high = (cpu or 0) >= CPU_HIGH or (gpu or 0) >= GPU_HIGH or lag >= LAG_HIGH
        ok = (cpu or 0) < CPU_OK and (gpu or 0) < GPU_OK and lag < LAG_OK
        self.bad = self.bad + 1 if high else 0
        self.good = self.good + 1 if ok else 0
        i = RATES.index(self.rate)
        if self.bad >= DOWN_S and i > 0:
            if now - self.t_up < 60:                      # the last step up was too much: wait longer before the next
                self.wait_up = min(UP_MAX_S, self.wait_up * 2)
            self.rate, self.bad, self.good = RATES[i - 1], 0, 0
        elif self.good >= self.wait_up and self.rate < self.wanted:
            self.rate, self.good, self.t_up = RATES[i + 1], 0, now
        return self.rate
