import os
import re
import socket
import tempfile
import unittest

import adif
import tropo


def sample(**kw):
    t = tropo.utc_now().replace(year=2026, month=12, day=26, hour=15, minute=4, second=5)
    q = tropo.make_qso("N1CALL", "JN61FV", "JN63GV", t, freq_tx=2395.25, freq_rx=2395.25, sr_ks=333,
                       modcod="QPSK 2/3", mer_db=9.12, rst_sent="MER 9", rst_rcvd="D5", service="N1CALL · Città",
                       comment="10 W", my_call="N0CALL")
    q.update(kw)
    q["id"] = kw.get("id", "a")
    return q


def read(p):
    with open(p, encoding="ascii") as f:
        return f.read()


def fields(text):
    """{NAME: value} of an ADIF record, checking that every length is right."""
    out = {}
    for m in re.finditer(r"<([A-Z_]+):(\d+)>", text):
        n = int(m.group(2))
        v = text[m.end():m.end() + n]
        out[m.group(1)] = v
    return out


class AdifTests(unittest.TestCase):
    def test_record(self):
        r = adif.record(sample())
        self.assertTrue(r.endswith("<EOR>"))
        f = fields(r)
        self.assertEqual(f["CALL"], "N1CALL")
        self.assertEqual((f["QSO_DATE"], f["TIME_ON"]), ("20261226", "150405"))
        self.assertEqual((f["BAND"], f["FREQ"], f["MODE"]), ("13cm", "2395.250000", "ATV"))
        self.assertNotIn("FREQ_RX", f)                       # same as FREQ
        self.assertEqual((f["GRIDSQUARE"], f["MY_GRIDSQUARE"], f["STATION_CALLSIGN"]), ("JN61FV", "JN63GV", "N0CALL"))
        self.assertEqual((f["DISTANCE"], f["ANT_AZ"], f["PROP_MODE"]), ("222", "181.8", "TR"))
        self.assertEqual((f["RST_SENT"], f["RST_RCVD"]), ("MER 9", "D5"))
        self.assertIn("DATV DVB-S2, 333 kS, QPSK 2/3, MER 9.1 dB", f["COMMENT"])
        self.assertIn("Citta", f["COMMENT"])                 # ASCII only
        r.encode("ascii")

    def test_split_and_missing(self):
        f = fields(adif.record(sample(freq=2395.0, freq_rx=10491.5, gridsquare="", distance=None, mer_db=None)))
        self.assertEqual((f["FREQ_RX"], f["BAND_RX"]), ("10491.500000", "3cm"))
        self.assertNotIn("GRIDSQUARE", f)
        self.assertNotIn("DISTANCE", f)
        self.assertNotIn("MER", f["COMMENT"])

    def test_file_append(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x", "log.adi")
            adif.write_file(p, [sample()])
            adif.write_file(p, [sample(call="N2CALL")])
            text = read(p)
            self.assertEqual(text.count("<EOH>"), 1)
            self.assertEqual(text.count("<EOR>"), 2)
            self.assertIn("<PROGRAMID:14>Pd4Pdx Desktop", text)
            adif.write_file(p, [sample()], append=False)
            self.assertEqual(read(p).count("<EOR>"), 1)

    def test_wsjtx_message(self):
        rec = adif.record(sample())
        kind, cid, text = adif.parse_wsjtx(adif.wsjtx_logged_adif(rec))
        self.assertEqual((kind, cid), (12, "Pd4Pdx Desktop"))
        self.assertIn("<EOH>", text)
        self.assertIn(rec, text)

    def test_send_udp_and_file(self):
        rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx.bind(("127.0.0.1", 0))
        rx.settimeout(2)
        port = rx.getsockname()[1]
        try:
            n, err = adif.send({"name": "L", "kind": adif.UDP_ADIF, "host": "127.0.0.1", "port": port},
                               [sample(), sample(call="N2CALL")])
            self.assertEqual((n, err), (2, ""))
            a, b = rx.recv(65536).decode("ascii"), rx.recv(65536).decode("ascii")
            self.assertEqual((fields(a)["CALL"], fields(b)["CALL"]), ("N1CALL", "N2CALL"))
            n, err = adif.send({"name": "H", "kind": adif.UDP_WSJTX, "host": "127.0.0.1", "port": port}, [sample()])
            self.assertEqual(n, 1)
            self.assertEqual(adif.parse_wsjtx(rx.recv(65536))[0], 12)
        finally:
            rx.close()
        self.assertEqual(adif.send({"name": "X", "kind": adif.UDP_ADIF, "port": 0}, [sample()])[0], 0)
        self.assertEqual(adif.send({"name": "F", "kind": adif.FILE, "path": ""}, [sample()]), (0, "no file chosen"))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "q.adi")
            self.assertEqual(adif.send({"name": "F", "kind": adif.FILE, "path": p}, [sample()]), (1, ""))
            self.assertTrue(os.path.exists(p))

    def test_mark_sent(self):
        with tempfile.TemporaryDirectory() as d:
            fn = os.path.join(d, "q.jsonl")
            log = tropo.QsoLog(fn)
            a = log.add(sample(id="1"))
            log.add(sample(id="2"))
            self.assertEqual(log.mark_sent([a["id"]], "Log4OM"), 1)
            again = tropo.QsoLog(fn)
            self.assertIn("Log4OM", again.items[0]["sent"])
            self.assertNotIn("sent", again.items[1])
            self.assertEqual([q["id"] for q in again.by_ids(["2"])], ["2"])


if __name__ == "__main__":
    unittest.main()
