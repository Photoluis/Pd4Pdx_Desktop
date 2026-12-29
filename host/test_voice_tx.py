"""Voice TX (v0.35.0): microphone chain and SSB / AM / FM IQ, checked on the IQ only (no RF)."""
import unittest

import numpy as np

import sdr_audio
import sdr_tx
import voice_tx as V

RATE = sdr_tx.RATE
OFF = sdr_tx.LO_OFFSET


def tone(f, s=1.0, fs=V.AF, amp=0.5):
    return amp * np.sin(2 * np.pi * f * np.arange(int(fs * s)) / fs)


def iq_of(mode, audio, **kw):
    src = V.VoiceIq(mode, finite=True, **kw)
    src.push(audio)
    out = []
    while not src.done():
        out.append(src.next(int(RATE * 0.1)))
    return np.concatenate(out)


def spectrum(x, nfft=1 << 18):
    x = x[len(x) // 4:len(x) // 4 + nfft]
    p = np.abs(np.fft.fftshift(np.fft.fft(x * np.hanning(len(x)), nfft))) ** 2
    f = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / RATE))
    return f, 10 * np.log10(p + 1e-30)


def level(f, db, at, width=30.0):
    sel = np.abs(f - at) < width
    return float(db[sel].max())


class VoiceTxTests(unittest.TestCase):
    def test_usb_one_sideband_no_carrier(self):
        f, db = spectrum(iq_of("USB", tone(1000, 2)))
        want = level(f, db, OFF + 1000)
        self.assertLess(level(f, db, OFF - 1000), want - 45)        # opposite sideband
        self.assertLess(level(f, db, OFF), want - 45)               # carrier
        self.assertAlmostEqual(f[np.argmax(db)], OFF + 1000, delta=10)

    def test_lsb(self):
        f, db = spectrum(iq_of("LSB", tone(1000, 2)))
        self.assertAlmostEqual(f[np.argmax(db)], OFF - 1000, delta=20)
        self.assertLess(level(f, db, OFF + 1000), level(f, db, OFF - 1000) - 45)

    def test_am_carrier_and_sidebands(self):
        f, db = spectrum(iq_of("AM", tone(1000, 2, amp=1.0)))
        c = level(f, db, OFF)
        self.assertAlmostEqual(f[np.argmax(db)], OFF, delta=20)
        for sb in (OFF - 1000, OFF + 1000):
            self.assertGreater(level(f, db, sb), c - 10)            # 0.45 / 2 of 0.55 -> ~ -7.7 dBc

    def test_fm_deviation_and_ctcss(self):
        x = iq_of("FM", tone(1000, 2, amp=1.0), fm_dev=2500.0, ctcss=88.5)
        x = x * np.exp(-2j * np.pi * OFF * np.arange(len(x)) / RATE)
        d = np.angle(x[1:] * np.conj(x[:-1])) * RATE / (2 * np.pi)   # instantaneous frequency, Hz
        d = d[len(d) // 4:-len(d) // 4]
        self.assertLess(np.abs(d).max(), 2500 * 1.05)
        self.assertGreater(np.abs(d).max(), 2500 * 0.85)
        dec = d[:len(d) // 200 * 200].reshape(-1, 200).mean(1)      # 12 kHz
        sp = np.abs(np.fft.rfft(dec * np.hanning(len(dec))))
        fr = np.fft.rfftfreq(len(dec), 200 / RATE)
        k = lambda hz: sp[np.argmin(np.abs(fr - hz))]
        self.assertGreater(k(1000), 3 * k(500))
        self.assertGreater(k(88.5), 5 * k(60))                      # the CTCSS tone is there

    def test_out_of_channel_clean(self):
        """Two tones in USB: nothing over -60 dBc farther than 6 kHz from the channel (interpolator images)."""
        a = tone(700, 2, amp=0.4) + tone(1900, 2, amp=0.4)
        f, db = spectrum(iq_of("USB", a))
        top = db.max()
        far = np.abs(f - OFF - 1500) > 6000
        self.assertLess(db[far].max(), top - 60)

    def test_limiter(self):
        for mode in V.MODES:
            x = iq_of(mode, tone(1000, 0.5, amp=3.0))
            self.assertLessEqual(float(np.abs(x).max()), sdr_tx.AMPLITUDE + 1e-4, mode)

    def test_queue_and_stop(self):
        src = V.VoiceIq("USB")
        src.push(tone(1000, 2))
        self.assertLessEqual(src.queued, V.MAX_QUEUE_S * V.AF)       # the microphone ran ahead: old audio dropped
        self.assertGreater(src.dropped_s, 1.0)
        y = src.next(int(RATE * 0.5))                                # queue empty -> silence, never short
        self.assertEqual(len(y), int(RATE * 0.5))
        src.stop()
        tail = []
        for _ in range(5):
            tail.append(src.next(int(RATE * 0.05)))
            if src.done():
                break
        self.assertTrue(src.done())
        self.assertLess(float(np.abs(tail[-1][-100:]).max()), 1e-3)

    def test_mic_chain(self):
        mic = V.MicChain(48000, compressor=False)
        x = tone(1000, 1, fs=48000) + tone(100, 1, fs=48000)
        a = mic.run(x)
        self.assertAlmostEqual(len(a), V.AF, delta=5)
        sp = np.abs(np.fft.rfft(a[2000:] * np.hanning(len(a) - 2000)))
        fr = np.fft.rfftfreq(len(a) - 2000, 1 / V.AF)
        k = lambda hz: sp[np.argmin(np.abs(fr - hz))]
        self.assertGreater(k(1000), 30 * k(100))                     # hum cut by the 250 Hz edge
        self.assertGreater(mic.peak_db, -12)

    def test_compressor_lifts_a_quiet_voice(self):
        quiet = tone(800, 1, fs=48000, amp=0.01)
        a_off = V.MicChain(48000, compressor=False).run(quiet)
        a_on = V.MicChain(48000, compressor=True).run(quiet)
        rms = lambda a: float(np.sqrt(np.mean(a[len(a) // 2:] ** 2)))
        self.assertGreater(rms(a_on), 5 * rms(a_off))                # up to +20 dB, 0.5 s release

    def test_equaliser_profiles(self):
        """v0.51.0: DX profile lowers 400 Hz and raises 2.5 kHz against Flat."""
        def level(eq, hz):
            a = V.MicChain(48000, compressor=False, eq=eq).run(tone(hz, 1, fs=48000, amp=0.1))
            return 20 * np.log10(float(np.sqrt(np.mean(a[len(a) // 2:] ** 2))))
        self.assertLess(level("dx", 400) - level("flat", 400), -4)
        self.assertGreater(level("dx", 2500) - level("flat", 2500), 4)
        self.assertAlmostEqual(level("flat", 1000), level("dx", 1000), delta=4)

    def test_noise_gate(self):
        """v0.51.0: room noise under the gate is lowered ~30 dB, a voice passes, word ends are not chopped."""
        rng = np.random.default_rng(1)
        noise = rng.normal(0, 0.0005, 48000)                         # ~ -66 dBFS
        rms = lambda a: float(np.sqrt(np.mean(a[len(a) // 2:] ** 2)))
        off = V.MicChain(48000, compressor=False, gate_db=0).run(noise)
        on = V.MicChain(48000, compressor=False, gate_db=-50).run(noise)
        self.assertLess(20 * np.log10(rms(on) / rms(off)), -20)
        m = V.MicChain(48000, compressor=False, gate_db=-50)
        voice = m.run(tone(1000, 0.5, fs=48000, amp=0.05))
        self.assertGreater(rms(voice), 0.02)
        tail = m.run(noise[:4800])                                    # 100 ms after the word: still open (hang)
        self.assertGreater(m.gate_gain, 0.5)

    def test_compressor_depth(self):
        quiet = tone(800, 2, fs=48000, amp=0.003)
        rms = lambda a: float(np.sqrt(np.mean(a[len(a) // 2:] ** 2)))
        light = rms(V.MicChain(48000, comp_db=6).run(quiet))
        deep = rms(V.MicChain(48000, comp_db=26).run(quiet))
        self.assertGreater(20 * np.log10(deep / light), 12)

    def test_round_trip_with_our_receiver(self):
        """USB IQ -> our SSB demodulator (as the RX DSP MONITOR): the tone comes back."""
        x = iq_of("USB", tone(1200, 2))
        d = sdr_audio.Demod(RATE, "USB")
        d.offset_hz = OFF
        blk = int(RATE * 0.05)
        a = np.concatenate([d.audio(d.baseband(x[i:i + blk])) for i in range(0, len(x), blk)])
        a = a[len(a) // 3:]
        sp = np.abs(np.fft.rfft(a * np.hanning(len(a))))
        fr = np.fft.rfftfreq(len(a), 1 / sdr_audio.FS)
        self.assertAlmostEqual(fr[np.argmax(sp)], 1200, delta=10)


if __name__ == "__main__":
    unittest.main()
