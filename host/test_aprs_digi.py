"""v0.51.0: APRS digipeater rules, frame rebuild, AFSK round trip, persistent stations."""
import os
import tempfile
import unittest

import numpy as np

import aprs_digi
import ax25
import packet_tlm


def heard(path, src="N1CALL-9", dest="APRS", info=b"!4100.00N/01600.00E>test"):
    return ax25.parse(aprs_digi.build(dest, src, path, info))


class DigiTests(unittest.TestCase):
    def test_build_parse_roundtrip(self):
        r = heard(["N2CALL*", "WIDE2-1"])
        self.assertEqual(r["path"], ["N2CALL*", "WIDE2-1"])
        self.assertEqual(r["src"], "N1CALL-9")

    def test_fillin(self):
        d = aprs_digi.Digipeater("N3CALL-10", "fillin", clock=lambda: 0.0)
        out = ax25.parse(d.handle(heard(["WIDE1-1", "WIDE2-1"])))
        self.assertEqual(out["path"], ["N3CALL-10*", "WIDE1*", "WIDE2-1"])
        self.assertIsNone(d.handle(heard(["WIDE2-2"])))            # fill-in never repeats WIDE2-N

    def test_wide(self):
        d = aprs_digi.Digipeater("N3CALL", "wide", max_hops=2, clock=lambda: 0.0)
        out = ax25.parse(d.handle(heard(["WIDE2-2"])))
        self.assertEqual(out["path"], ["N3CALL*", "WIDE2-1"])
        out = ax25.parse(d.handle(heard(["N2CALL*", "WIDE2*", "WIDE2-1"], info=b">other")))
        self.assertEqual(out["path"], ["N2CALL*", "WIDE2*", "N3CALL*", "WIDE2*"])
        self.assertIsNone(d.handle(heard(["WIDE3-3"], info=b">x")))  # over max hops

    def test_never_own_or_twice(self):
        t = [0.0]
        d = aprs_digi.Digipeater("N3CALL", "fillin", clock=lambda: t[0])
        self.assertIsNone(d.handle(heard(["WIDE1-1"], src="N3CALL")))
        self.assertIsNone(d.handle(heard(["N3CALL*", "WIDE1-1"])))
        self.assertIsNotNone(d.handle(heard(["WIDE1-1"])))
        self.assertIsNone(d.handle(heard(["WIDE1-1"])))              # dupe
        t[0] = 31.0
        self.assertIsNotNone(d.handle(heard(["WIDE1-1"])))
        self.assertIsNone(d.handle(heard([], info=b">no path")))
        self.assertIsNone(d.handle(heard(["WIDE1-1*"], info=b">used")))

    def test_direct_call(self):
        d = aprs_digi.Digipeater("N3CALL", "fillin", aliases=("RELAY",), clock=lambda: 0.0)
        self.assertEqual(ax25.parse(d.handle(heard(["N3CALL", "WIDE2-1"])))["path"], ["N3CALL*", "WIDE2-1"])
        self.assertEqual(ax25.parse(d.handle(heard(["RELAY"], info=b">a")))["path"], ["N3CALL*"])

    def test_afsk_roundtrip(self):
        frame = aprs_digi.build("APRS", "N1CALL-9", ["N3CALL*", "WIDE1*"], b">digipeated by Pd4Pdx")
        audio = ax25.afsk_audio(aprs_digi.afsk_line(frame), fs=12000.0)
        audio = np.concatenate([np.zeros(2400, np.float32), audio, np.zeros(2400, np.float32)])
        rx = packet_tlm.PacketChain(12000.0, "AFSK 1200", write=False)
        got = rx.push_audio(audio)
        texts = [f["AX25"]["text"] for f in (got or [])]
        self.assertIn(">digipeated by Pd4Pdx", texts)


class StationsStoreTests(unittest.TestCase):
    def test_save_load(self):
        path = os.path.join(tempfile.mkdtemp(), "stations.json")
        s = packet_tlm.Stations((41.0, 16.0))
        r = heard(["WIDE1-1"])
        r["aprs"] = ax25.aprs(r)
        s.add(r, t=1000.0)
        s.save(path)
        s2 = packet_tlm.Stations((41.0, 16.0))
        s2.load(path, now=1000.0 + 3600)
        self.assertIn("N1CALL-9", s2.by)
        s3 = packet_tlm.Stations()
        s3.load(path, now=1000.0 + 3 * 86400)                       # older than KEEP_S: dropped
        self.assertNotIn("N1CALL-9", s3.by)


if __name__ == "__main__":
    unittest.main()


class PacketTxTests(unittest.TestCase):
    def test_fm_iq_roundtrip(self):
        """Digipeated frame -> FM IQ (as sent to the Pluto) -> our FM receiver -> the same frame."""
        import packet_tx
        import sdr_tx
        import voice_tx
        frame = aprs_digi.build("APRS", "N1CALL-9", ["N3CALL*", "WIDE1*"], b">over the air test")
        iq = voice_tx.VoiceIq("FM", fm_dev=packet_tx.FM_DEV, finite=True)
        iq.push(packet_tx.frame_audio(frame))
        parts = []
        while not iq.done():
            parts.append(iq.next(240000))
        z = np.concatenate(parts).astype(np.complex128)
        n = np.arange(len(z))
        z = z * np.exp(-2j * np.pi * sdr_tx.LO_OFFSET / sdr_tx.RATE * n)       # back to baseband
        dec = int(sdr_tx.RATE // 48000)
        z = z[:len(z) // dec * dec].reshape(-1, dec).mean(axis=1)            # 48 kS/s
        rx = packet_tlm.PacketChain(48000.0, "AFSK 1200", write=False)
        got = rx.push_iq(np.concatenate([np.zeros(4800, np.complex64), z.astype(np.complex64),
                                         np.zeros(4800, np.complex64)]))
        self.assertIn(">over the air test", [f["AX25"]["text"] for f in got])

    def test_sender_one_at_a_time(self):
        import packet_tx
        made = []

        class Fake:
            running = True

            def start(self):
                pass

            def stop(self):
                self.running = False

        def mk(kind, iq, dial, level, store, amp, path, log=None):
            made.append((kind, dial))
            return Fake()
        s = packet_tx.PacketSender("file", 144.8, -10, make_sender=mk)
        fr = aprs_digi.build("APRS", "N1CALL", [], b">x")
        self.assertTrue(s.send(fr))
        self.assertFalse(s.send(fr))                                         # still on the air
        s.sender.running = False
        self.assertTrue(s.send(fr))
        self.assertEqual(made, [("file", 144.8), ("file", 144.8)])
