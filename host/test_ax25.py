"""AX.25 / APRS (v0.40.0): FCS, HDLC, G3RUH, AFSK 1200 and FSK 9600 through noise, APRS formats."""
import unittest

import numpy as np

import ax25


def line(frames, scr=False, gap=40):
    bits = np.concatenate([np.concatenate([ax25.hdlc_bits(f), np.array([0, 1, 1, 1, 1, 1, 1, 0] * gap, np.uint8)])
                           for f in frames])
    line_bits = ax25.nrzi_encode(bits)
    return ax25.g3ruh_scramble(line_bits) if scr else line_bits


def run(rx, x, blk=4800):
    out = []
    for i in range(0, len(x), blk):
        out += rx.push(x[i:i + blk])
    return out


class Ax25Tests(unittest.TestCase):
    def test_fcs_known(self):
        self.assertEqual(ax25.crc_x25(b"123456789"), 0x906E)       # CRC-16/X-25 check value

    def test_hdlc_roundtrip_and_stuffing(self):
        f = ax25.ui_frame("N0CALL-9", "APRS", "\xff\xfe~~ stuffing test \x7e\x7e", ["WIDE1-1"])
        h = ax25.Hdlc()
        data, _ = ax25.nrzi_decode(ax25.nrzi_encode(ax25.hdlc_bits(f)))
        got = h.push(data)
        self.assertEqual([g["frame"] for g in got], [f])
        r = ax25.parse(f)
        self.assertEqual((r["src"], r["dest"], r["path"]), ("N0CALL-9", "APRS", ["WIDE1-1"]))

    def test_one_bit_error_fixed(self):
        f = ax25.ui_frame("N0CALL", "CQ", "HELLO WORLD 1234567890")
        bits = ax25.hdlc_bits(f)
        bits[16 * 8 + 150] ^= 1                                     # inside the information field
        h = ax25.Hdlc()
        got = h.push(bits)
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["frame"], got[0]["fixed"]), (f, 1))

    def test_g3ruh_descrambler(self):
        bits = np.random.default_rng(1).integers(0, 2, 5000).astype(np.uint8)
        d = ax25.G3ruhDescrambler()
        out = np.concatenate([d.push(c) for c in np.array_split(ax25.g3ruh_scramble(bits), 7)])
        self.assertTrue(np.array_equal(out[17:], bits[17:]))

    def test_afsk1200_noise_and_clock(self):
        frames = [ax25.ui_frame("N0CALL-7", "APRS", f"!4903.50N/07201.75W-Test {i} 0123456789", ["WIDE2-1"])
                  for i in range(5)]
        fs = 48000.0
        a = ax25.afsk_audio(line(frames), fs * 1.0005)              # +500 ppm clock
        a = 0.5 * a + np.random.default_rng(2).normal(0, 0.25, len(a)).astype(np.float32)
        rx = ax25.PacketRx(fs, "AFSK 1200")
        got = run(rx, a)
        self.assertEqual([g["raw"] for g in got], frames)
        self.assertAlmostEqual(got[0]["aprs"]["lat"], 49.0583, places=3)

    def test_afsk1200_tilt(self):
        """De-emphasised audio: space tone 6 dB under the mark tone."""
        frames = [ax25.ui_frame("N0CALL", "APRS", ">status text here", [])]
        bits = line(frames)
        fs = 48000.0
        n = np.arange(int(len(bits) * fs / 1200))
        idx = np.minimum((n * 1200 / fs).astype(int), len(bits) - 1)
        mark = bits[idx] > 0
        f = np.where(mark, 1200.0, 2200.0)
        a = np.sin(np.cumsum(2 * np.pi * f / fs)) * np.where(mark, 1.0, 0.5)
        a = a + np.random.default_rng(3).normal(0, 0.1, len(a))
        got = run(ax25.PacketRx(fs, "AFSK 1200"), a.astype(np.float32))
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["aprs"]["text"], "status text here")

    def test_g3ruh9600_noise(self):
        frames = [ax25.ui_frame("N0SAT", "CQ", bytes(range(i, i + 120)), []) for i in range(4)]
        fs = 48000.0
        x = ax25.fsk_baseband(line(frames, scr=True), fs * 0.9997, 9600)
        x = x + np.random.default_rng(4).normal(0, 0.3, len(x)).astype(np.float32) + 0.2   # + frequency offset
        got = run(ax25.PacketRx(fs, "G3RUH 9600"), x)
        self.assertEqual([g["raw"] for g in got], frames)
        self.assertTrue(got[0]["text"].startswith("HEX "))

    def test_g3ruh9600_from_iq(self):
        """Through an FM modulator and a discriminator like the telemetry chain (IQ tap at 48 kHz)."""
        frames = [ax25.ui_frame("N0SAT-1", "TLM", "BATT=7.92V T=21C", [])]
        fs = 48000.0
        x = ax25.fsk_baseband(line(frames, scr=True), fs, 9600)
        ph = np.cumsum(2 * np.pi * 3500.0 * x / fs + 2 * np.pi * 1500.0 / fs)        # dev 3.5 kHz, 1.5 kHz off
        iq = np.exp(1j * ph) + (np.random.default_rng(5).normal(0, 0.15, (len(ph), 2)) @ [1, 1j])
        d = np.angle(iq[1:] * np.conj(iq[:-1])).astype(np.float32)
        got = run(ax25.PacketRx(fs, "G3RUH 9600"), d)
        self.assertEqual([g["text"] for g in got], ["BATT=7.92V T=21C"])

    def test_aprs_formats(self):
        def a(info, dest="APRS"):
            return ax25.aprs({"info": info.encode("latin-1") if isinstance(info, str) else info, "dest": dest})
        r = a("=4903.50N/07201.75W-PHG2360 comment")
        self.assertAlmostEqual(r["lat"], 49.058333, places=5)
        self.assertAlmostEqual(r["lon"], -72.029167, places=5)
        self.assertEqual((r["symbol"], r["comment"]), ("/-", "PHG2360 comment"))
        r = a("@092345z4903.50N/07201.75W>moving")
        self.assertEqual((r["time"], r["comment"]), ("092345z", "moving"))
        r = a("!/5L!!<*e7>7P[")                                     # APRS 1.0.1 spec compressed example
        self.assertAlmostEqual(r["lat"], 49.5, places=3)
        self.assertAlmostEqual(r["lon"], -72.75, places=3)
        r = a("`(#f!!!>/Mic-E test", "S32UVT")                        # 33 25.64 N, 112 07.74 W (+100, W)
        self.assertEqual((r["kind"], r["symbol"], r["comment"]), ("Mic-E", "/>", "Mic-E test"))
        self.assertAlmostEqual(r["lat"], 33 + 25.64 / 60, places=4)
        self.assertAlmostEqual(r["lon"], -(112 + 7.74 / 60), places=4)
        r = a(":N0CALL-9 :Hello there{42")
        self.assertEqual((r["to"], r["text"], r["msg_id"]), ("N0CALL-9", "Hello there", "42"))
        r = a("T#005,199,000,255,073,123,01101001")
        self.assertEqual((r["kind"], r["seq"], r["values"], r["bits"]), ("telemetry", "005", [199, 0, 255, 73, 123],
                                                                        "01101001"))
        r = a(";LEADER   *092345z4903.50N/07201.75W>object")
        self.assertEqual((r["kind"], r["name"], r["alive"]), ("object", "LEADER", True))

    def test_distance(self):
        km, az = ax25.distance(45.0, 9.0, 41.9, 12.5)
        self.assertTrue(440 < km < 470 and 130 < az < 150)


if __name__ == "__main__":
    unittest.main()
