"""v0.73.0: STATION CONTROL with fake serial ports and fake boards (no real port, no network outside this PC, no RF)."""
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

import ptt_relay
import station_ctl as sc


class Port:
    """Fake serial port; log = (time, port, line, level) once open."""
    log, gone, opened = [], set(), []

    def __init__(self):
        self.port, self.is_open, self._l = None, False, {"rts": True, "dtr": True}

    def _set(self, k, v):
        self._l[k] = v
        if self.is_open:
            Port.log.append((time.monotonic(), self.port, k.upper(), v))

    rts = property(lambda s: s._l["rts"], lambda s, v: s._set("rts", v))
    dtr = property(lambda s: s._l["dtr"], lambda s, v: s._set("dtr", v))

    def open(self):
        if self.port in Port.gone:
            raise OSError("could not open port")
        Port.opened.append((self.port, dict(self._l)))
        self.is_open = True

    @property
    def in_waiting(self):
        if self.port in Port.gone:
            raise OSError("ClearCommError failed")
        return 0

    def close(self):
        self.is_open = False


class FakeBoard:
    """PDX STATION board as seen by the PC; ask() stands for the HTTP request."""

    def __init__(self, mac="AA", key="k" * 8):
        self.mac, self.key, self.on, self.log, self.off_line, self.host = mac, key, 0, [], False, "10.0.0.1"

    def ask(self, host, line, key, timeout=0):
        if self.off_line or host != self.host:
            raise OSError("timed out")
        if key != self.key:
            return {"ok": False, "error": "key"}
        self.log.append(line)
        w = line.split()
        if w[0] == "SET":
            bit = 1 << int(w[1]) - 1
            self.on = self.on | bit if w[2] == "1" else self.on & ~bit
        return {"ok": True, "mac": self.mac, "on": self.on}


def out(name, port="COM5", line="RTS", **k):
    return sc.clean_output(dict(name=name, port=port, line=line, **k))


def until(fn, s=3.0):
    end = time.monotonic() + s
    while not fn() and time.monotonic() < end:
        time.sleep(0.005)
    return fn()


class StationTest(unittest.TestCase):
    def setUp(self):
        Port.log.clear()
        Port.gone.clear()
        Port.opened.clear()
        self.made = []

    def tearDown(self):
        ptt_relay.station = ptt_relay.on_blocked = None
        for c in self.made:
            c.close()

    def make(self, outs, gap=20, boards=None, ask=None, find=lambda: []):
        c = sc.Controller({"rf_gap_ms": gap, "outputs": outs}, boards or {}, Port, ask, find)
        self.made.append(c)
        return c

    def test_opening_moves_nothing(self):
        c = self.make([out("A"), out("B", line="DTR", invert=True)])
        self.assertTrue(c.start())
        self.assertEqual(Port.opened, [("COM5", {"rts": False, "dtr": True})])       # one port, both lines at rest
        self.assertEqual({(x[2], x[3]) for x in Port.log}, {("RTS", False), ("DTR", True)})

    def test_sequence_order_and_times(self):
        c = self.make([out("PA", "COM6", on_ms=80, off_ms=0), out("ANT", on_ms=0, off_ms=90),
                       out("LNA", "COM6", "DTR", role="rx", on_ms=0, off_ms=120), out("AUX", line="DTR", role="manual")], gap=30)
        c.start()
        self.assertEqual(c.on, [False, False, True, False])                          # the preamplifier is on in reception
        Port.log.clear()
        t0 = time.monotonic()
        self.assertTrue(c.key())
        self.assertGreaterEqual(time.monotonic() - t0, 0.108)                        # 80 ms + 30 ms
        self.assertEqual([(p, l, v) for _t, p, l, v in Port.log], [("COM5", "RTS", True), ("COM6", "DTR", False), ("COM6", "RTS", True)])
        self.assertGreaterEqual(Port.log[2][0] - t0, 0.078)
        n = len(Port.log)
        c.key()                                                                      # already switched: nothing
        c.tx_state(True)
        self.assertEqual(len(Port.log), n)
        t1 = time.monotonic()
        c.tx_state(False)
        self.assertTrue(until(lambda: not c.keyed))
        self.assertEqual([(p, l, v) for _t, p, l, v in Port.log[n:]], [("COM6", "RTS", False), ("COM5", "RTS", False), ("COM6", "DTR", True)])
        self.assertGreaterEqual(Port.log[n + 1][0] - t1, 0.088)
        self.assertEqual(c.on, [False, False, True, False])

    def test_new_tx_during_the_release(self):
        """PTT again while the relays go back: no relay may drop after key() has returned."""
        for wait in (0.0, 0.02, 0.05, 0.051, 0.06, 0.1):
            c = self.make([out("PA", on_ms=0, off_ms=0), out("ANT", line="DTR", on_ms=0, off_ms=50)], gap=0)
            c.start()
            c.key()
            c.tx_state(False)
            time.sleep(wait)
            c.key()
            time.sleep(0.12)
            self.assertEqual((c.on, c.keyed), ([True, True], True), wait)
            self.assertTrue(c.ports["COM5"].ser.rts and c.ports["COM5"].ser.dtr)
            c.close()

    def test_no_answer_no_rf(self):
        c = self.make([out("ANT", on_ms=0), out("PA", "COM6", on_ms=10)])
        Port.gone.add("COM6")
        self.assertFalse(c.start())
        ptt_relay.station, said = c, []
        ptt_relay.on_blocked = said.append
        with self.assertRaises(sc.StationError):
            ptt_relay.before_tx()
        self.assertIn("PA", said[0])
        self.assertFalse(c.keyed)
        self.assertEqual(c.on[0], False)                                             # the antenna relay went back
        Port.gone.clear()                                                            # plugged in again: it works
        self.assertTrue(ptt_relay.before_tx())

    def test_unplugged_during_the_tx(self):
        c = self.make([out("ANT")])
        c.start()
        c.key()
        self.assertEqual(c.lost, "")
        Port.gone.add("COM5")
        self.assertTrue(until(lambda: c.lost, 2.0))
        c.tx_state(False)
        self.assertTrue(until(lambda: not c.keyed))
        self.assertRaises(sc.StationError, c.key)

    def test_antenna_group(self):
        c = self.make([out("ANT 1", role="manual", group="ANT"), out("ANT 2", line="DTR", role="manual", group="ANT"),
                       out("PSU", "COM6", role="manual"), out("PTT", "COM7")])
        c.start()
        c.set_manual(0, True)
        c.set_manual(2, True)
        Port.log.clear()
        c.set_manual(1, True)
        self.assertEqual([(l, v) for _t, _p, l, v in Port.log], [("RTS", False), ("DTR", True)])     # opens, then closes
        self.assertEqual(c.on, [False, True, True, False])
        c.key()
        self.assertRaises(sc.StationError, c.set_manual, 0, True)                    # not during a TX
        self.assertEqual(c.on, [False, True, True, True])
        self.assertRaises(sc.StationError, c.set_manual, 3, True)

    def test_try_without_rf(self):
        c = self.make([out("PTT")])
        c.start()
        c.test(0.1)
        c.tx_state(False)
        self.assertTrue(c.keyed)                                                     # held, although nothing is on the air
        time.sleep(0.12)
        c.tx_state(False)
        self.assertTrue(until(lambda: not c.keyed))

    def test_close_leaves_everything_off(self):
        c = self.make([out("PTT"), out("LNA", line="DTR", role="rx")])
        c.start()
        c.key()
        ser = c.ports["COM5"].ser
        c.close()
        self.assertEqual((ser.rts, ser.dtr, ser.is_open), (False, False, False))

    def esp(self, name="PA", ch=1, **k):
        return sc.clean_output(dict(name=name, kind="esp", board="AA", ch=ch, **k))

    def test_controller_with_commands(self):
        """An antenna switch that answers ANT=n: group of antennas, no answer = error, its own panel is followed."""
        import queue

        class Switch:
            sent, mute, levels, box = [], False, [], queue.Queue()
            in_waiting = 0
            rts = dtr = True

            def open(self):
                Switch.levels.append((self.rts, self.dtr, self.baudrate))

            def read(self, _n):
                try:
                    return Switch.box.get(timeout=0.02)
                except queue.Empty:
                    return b""

            def write(self, data):
                Switch.sent.append(data)
                if not Switch.mute:
                    Switch.box.put(b"STATUS,MODE=MAN,ANT=" + data.strip()[1:] + b",TX=0\r\n")

            def close(self):
                pass
        a = [sc.clean_output(dict(name=f"ANT {i}", kind="text", port="COM3", role="manual", group="ANT", on_cmd=f"A{i}\\n", on_ok=f"ANT={i}")) for i in (1, 2, 12)]
        self.assertEqual(sc.problems({"outputs": a, "rf_gap_ms": 0}), [])
        self.assertTrue(sc.problems({"outputs": a + [out("PTT", "COM3")], "rf_gap_ms": 0}))           # RTS of the same port
        c = sc.Controller({"outputs": a, "rf_gap_ms": 0}, {}, serial_factory=Switch)
        self.addCleanup(c.close)
        c.start()
        self.assertEqual(Switch.sent, [])                                                       # nothing sent by opening
        c.set_manual(0, True)
        self.assertEqual((Switch.sent, Switch.levels), ([b"A1\n"], [(False, False, 115200)]))
        c.set_manual(2, True)
        time.sleep(0.1)
        self.assertEqual(c.on, [False, False, True])                                             # ANT=12 is not ANT=1
        Switch.box.put(b"STATUS,MODE=MAN,ANT=2,TX=0\r\n")                                       # turned by hand
        time.sleep(0.1)
        self.assertEqual(c.on, [False, True, False])
        Switch.box.put(b"ERR,MANUAL\r\n")
        Switch.mute = True
        t0 = time.monotonic()
        with self.assertRaisesRegex(sc.StationError, "refuses: ERR,MANUAL"):
            real, Switch.write = Switch.write, lambda s, d: Switch.box.put(b"ERR,MANUAL\r\n")
            try:
                c.set_manual(0, True)
            finally:
                Switch.write = real
        self.assertLess(time.monotonic() - t0, 1)
        n = len(Switch.sent)
        with self.assertRaises(sc.StationError):
            c.set_manual(0, True)
        c.close()
        self.assertEqual(len(Switch.sent), n + 1)                                                # closing leaves the antenna in use
        x = sc.switch_outputs("COM3", 115200, ["A", "B"], "ANT{n}\\nSTATUS\\n", "ANT={n}", "OFF\\nSTATUS\\n", "ANT=0", "ANT")[1]
        self.assertEqual([sc.told(x, s) for s in ("STATUS,MODE=AUTO,ANT=2,TX=0", "STATUS,MODE=AUTO,ANT=0,TX=0", "STATUS,ANT=1", "PONG")],
                         [True, False, False, None])
        self.assertEqual(sc.unescape(r"\xA0\x01A\r\n\\"), b"\xa0\x01A\r\n\\")

    def antennas(self, need=True):
        outs = sc.switch_outputs("COM3", 9600, ["A", "B", "C"], "ANT{n}\\n", "", "OFF\\n", "", "ANT")
        c = sc.Controller({"outputs": outs + [sc.clean_output({"name": "PTT", "kind": "text", "port": "COM3", "on_cmd": "TX", "off_cmd": "RX"})], "rf_gap_ms": 0},
                          sleep=lambda _s: None)
        c.sent = []

        def write(i, v):
            c.sent.append((c.outs[i]["name"], v))
            c.on[i] = v
        c.write, c.need = write, need
        c.on = [True, False, False, False]
        return c

    def test_antenna_of_the_band(self):
        """v0.80.0"""
        c = self.antennas()
        c.arrange({"ANT": "A"})
        self.assertEqual(c.sent, [])                                       # already so
        c.arrange({"ANT": "B"})
        self.assertEqual(c.sent, [("A", False), ("B", True)])              # first off, then on
        c.plan = lambda: {"ANT": "C"}
        c.key()
        self.assertEqual(c.sent[2:], [("B", False), ("C", True), ("PTT", True)])
        with self.assertRaises(sc.StationError):
            c.arrange({"ANT": "A"})                                        # never during a TX
        c.closed = True

    def test_antenna_by_hand_or_lost(self):
        c = self.antennas()
        c.plan = lambda: {"ANT": "B"}
        c.set_manual(2, True)
        with self.assertRaisesRegex(sc.StationError, "by hand"):
            c.key()
        self.assertNotIn(("PTT", True), c.sent)
        c.need = False
        c.key()                                                            # the choice by hand stays
        self.assertTrue(c.on[2] and not c.on[1])
        c.closed = True
        c = self.antennas()
        c.plan, real = (lambda: {"ANT": "B"}), c.write

        def cut(i, v):
            real(i, v)
            if i == 3 and v:                                               # a PTT that opens the whole switch
                c.on[:3] = [False] * 3
        c.write = cut
        with self.assertRaisesRegex(sc.StationError, "not connected"):
            c.key()
        self.assertEqual((c.on[3], c.keyed), (False, False))
        c.plan = lambda: {"ANT": "-"}
        with self.assertRaisesRegex(sc.StationError, "no antenna"):
            c.key()
        c.closed = True

    def test_old_file_and_table(self):
        d = sc.clean({"setups": {"a": {"outputs": [{"name": "X", "role": "rx", "kind": "text", "port": "COM3", "off_cmd": "OFF"},
                                                   {"name": "Y", "role": "manual", "kind": "text", "port": "COM3", "off_cmd": "OFF", "group": "ANT"}],
                                       "auto": {"on": 1, "bands": {"20m": {"ANT": "Y"}, "x": 3}}}}})
        s = d["setups"]["a"]
        self.assertEqual(s["auto"], {"on": True, "need": True, "bands": {"20m": {"ANT": "Y"}}})
        self.assertEqual((sc.cut_by_tx(s), sc.groups(s)), (["X"], {"ANT": ["Y"]}))
        self.assertIsNone(s["outputs"][0]["wiring"])

    def test_text_port_closed_by_its_reader(self):
        """v0.79.1: closing the port under a read of another thread crashed the program."""
        import threading
        log = []

        class Slow:
            in_waiting = 0

            def open(self):
                pass

            def read(self, _n):
                log.append("read")
                time.sleep(0.05)
                log.append("end")
                return b""

            def close(self):
                log.append(threading.current_thread().name)
        t = sc.TextPort("COM3", 9600, Slow)
        for _ in range(3):
            t.open()
            name = t.reader.name
            time.sleep(0.02)
            t.close()
            self.assertEqual(log[-2:], ["end", name])                      # after the read, by the same thread, before close() returns

    def test_bistable_two_coils(self):
        """Pulses, never both coils together, position sent to rest at the start, at the end and after an error."""
        c = self.make([out("SPINNER", latch=True, pulse_ms=40), out("PA", "COM6", on_ms=60)])
        self.assertTrue(c.start())
        self.assertEqual(Port.opened[0], ("COM5", {"rts": False, "dtr": False}))     # no coil fed by opening the port
        mine = lambda: [(t, ln, v) for t, p, ln, v in Port.log if p == "COM5"]       # noqa: E731
        up = lambda: [(ln, v) for _t, ln, v in mine()]                               # noqa: E731
        self.assertEqual(up(), [("RTS", False), ("DTR", True), ("DTR", False)])      # to rest: the position was not known
        Port.log.clear()
        c.key()
        self.assertEqual(up(), [("DTR", False), ("RTS", True), ("RTS", False)])
        t = mine()
        self.assertTrue(0.035 < t[2][0] - t[1][0] < 0.15, t)
        self.assertEqual(c.on, [True, True])
        Port.log.clear()
        c.tx_state(False)
        self.assertTrue(until(lambda: not c.keyed))
        self.assertEqual(up()[-3:], [("RTS", False), ("DTR", True), ("DTR", False)])
        Port.gone.add("COM6")                                                        # the PA is not there: the relay goes back
        Port.log.clear()
        self.assertRaises(sc.StationError, c.key)
        self.assertEqual([x for x in up() if x[1]], [("RTS", True), ("DTR", True)])
        Port.log.clear()
        c.close()
        self.assertEqual([x for x in up() if x[1]], [("DTR", True)])
        self.assertEqual(sc.problems({"outputs": [out("A", latch=True), out("B", line="DTR")]}), [(1, "same relay as another output")])
        inv = self.make([out("S", latch=True, invert=True, pulse_ms=10)])
        inv.start()
        self.assertEqual(Port.opened[-1], ("COM5", {"rts": True, "dtr": True}))      # inverted driver: coils off = lines high
        self.assertTrue(inv.ports["COM5"].ser.rts and inv.ports["COM5"].ser.dtr)

    def test_bistable_on_a_board(self):
        b = FakeBoard()
        cfg = {"AA": {"name": "S", "host": "10.0.0.1", "key": b.key, "chip": "ESP32", "n": 4}}
        c = self.make([self.esp("SP", 1, latch=True, ch2=3, pulse_ms=20), self.esp("PA", 2, on_ms=5)], boards=cfg, ask=b.ask)
        self.assertTrue(c.start())
        b.log.clear()
        c.key()
        self.assertEqual([x for x in b.log if x.startswith("SET")][:3], ["SET 3 0 0", "SET 1 1 20", "SET 1 0 0"])   # fake: no timer
        self.assertEqual(b.on, 0b010)
        self.assertTrue(until(lambda: any(x.startswith("KEEP") for x in b.log)))
        time.sleep(0.1)
        self.assertEqual(c.lost, "")                                                 # its coil is off and it is not "dropped"
        c.tx_state(False)
        self.assertTrue(until(lambda: not c.keyed))
        self.assertIn("SET 3 1 20", b.log)

    def test_position_contacts(self):
        made = []

        class WithContacts(Port):
            stuck = False

            def __init__(self):
                super().__init__()
                made.append(self)
            cts = property(lambda s: False if s.stuck else s._l["rts"])
        c = sc.Controller({"rf_gap_ms": 0, "outputs": [out("ANT", sense="CTS")]}, {}, WithContacts)
        self.made.append(c)
        self.assertTrue(c.start())
        self.assertTrue(c.key())
        made[0].stuck = True                                                         # it drops during the TX
        self.assertTrue(until(lambda: c.lost, 2.0))
        c.tx_state(False)
        self.assertTrue(until(lambda: not c.keyed))
        self.assertRaises(sc.StationError, c.key)
        self.assertEqual(out("X", sense="CTS", sense_low=True)["sense_low"], True)

    def test_sensors(self):
        said = []

        def ask(host, line, key, timeout=0):
            said.append(line)
            return {"ok": True, "mac": "AA", "mv": [750, 1200]}
        s = sc.Sensors({"f": ("AA", 34.0), "r": ("AA", 35.0), "x": ("BB", 1.0)}, {"AA": {"host": "h", "key": "k"}}, ask=ask, find=lambda: [])
        self.assertTrue(until(lambda: s.fresh()))
        self.assertEqual((s.fresh(), said[0]), ({"f": 750.0, "r": 1200.0}, "ADC 34,35"))
        s.close()

    def test_board(self):
        b = FakeBoard()
        cfg = {"AA": {"name": "S", "host": "10.0.0.1", "key": b.key, "chip": "ESP32", "n": 4}}
        c = self.make([self.esp(), self.esp("ANT", 2, role="manual"), self.esp("LNA", 3, role="rx")], boards=cfg, ask=b.ask)
        self.assertTrue(c.start())
        c.set_manual(1, True)
        b.log.clear()
        c.key()
        self.assertIn(f"SET 1 1 {sc.TTL_MS}", b.log)                                 # the TX relay drops without the PC
        self.assertIn("SET 3 0 0", b.log)
        self.assertTrue(until(lambda: f"KEEP {sc.TTL_MS}" in b.log))
        c.tx_state(False)
        self.assertTrue(until(lambda: not c.keyed))
        self.assertEqual(b.on, 0b110)
        c.key()
        b.on = 0                                                                     # the board restarted during the TX
        self.assertTrue(until(lambda: c.lost, 2.0))

    def test_board_silent_and_moved(self):
        b = FakeBoard()
        cfg = {"AA": {"name": "S", "host": "10.0.0.1", "key": b.key, "chip": "ESP32", "n": 4}}
        outs = [self.esp(), self.esp("X", 2, on_ms=5), self.esp("Y", 3, on_ms=9)]
        c = self.make(outs, boards=cfg, ask=b.ask, find=lambda: [{"mac": "AA", "ip": b.host}])
        b.off_line = True
        c.start()
        t0 = time.monotonic()
        self.assertRaises(sc.StationError, c.key)
        self.assertLess(time.monotonic() - t0, 1.0)
        b.off_line, b.host = False, "10.0.0.77"                                      # another address from the router
        self.assertTrue(c.key())
        self.assertEqual(c.boards["AA"].cfg["host"], "10.0.0.77")
        b.off_line = True
        t0 = time.monotonic()
        self.assertTrue(until(lambda: c.lost, 5.0))
        self.assertLess(time.monotonic() - t0, sc.TTL_MS / 1000 - 1)                 # RF off before the board drops the relays

    def test_wrong_key_or_board(self):
        b = FakeBoard()
        for cfg in ({"host": b.host, "key": "wrong"}, {"host": b.host, "key": b.key}):
            c = self.make([sc.clean_output(dict(name="PA", kind="esp", board="AA" if cfg["key"] == "wrong" else "BB"))],
                          boards={"AA": cfg, "BB": cfg}, ask=b.ask)
            self.assertFalse(c.start())

    def test_file(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "x", "station.json")
            self.assertEqual(sc.load(p), {"enabled": False, "active": "", "setups": {}, "boards": {}, "converters": [], "wirings": {},
                                          "profiles": {}, "models": [], "profile_in_use": "", "profile_shown": ""})
            d = {"enabled": True, "active": "QO-100", "boards": {"AA": {"name": "S", "host": "h", "key": "k", "n": 4}},
                 "setups": {"QO-100": {"rf_gap_ms": 40, "outputs": [out("A"), {"kind": "esp", "invert": True, "ch": 99, "on_ms": "x"}]}}}
            sc.save(p, d)
            r = sc.load(p)
            self.assertTrue(r["enabled"])
            o = r["setups"]["QO-100"]["outputs"][1]
            self.assertEqual((o["ch"], o["on_ms"], o["invert"]), (8, 0, False))      # a board never has an inverted output
            for bad in ("", "[]", '{"setups": 3}', '{"setups": {"a": null}, "boards": []}'):
                with open(p, "w") as f:
                    f.write(bad)
                sc.load(p)
        s = sc.from_relay(dict(port="COM5", line="RTS+DTR", invert=False, pre_ms=60, tail_ms=150))
        self.assertEqual([(o["line"], o["off_ms"]) for o in s["outputs"]], [("RTS", 150), ("DTR", 150)])
        self.assertEqual(sc.problems({"outputs": [out("A"), out("B"), out("C", "")]}),
                         [(1, "same relay as another output"), (2, "no serial port")])

    def test_http_and_update(self):
        got = {}

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.update(path=self.path, key=self.headers["X-Key"], body=self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "on": 1}).encode())

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        real = sc.http.client.HTTPConnection
        try:
            sc.http.client.HTTPConnection = lambda host, port, timeout: real(host, srv.server_address[1], timeout=timeout)
            self.assertEqual(sc.ask_http("127.0.0.1", "SET 1 1 0", "secret")["on"], 1)
            self.assertEqual((got["path"], got["key"], got["body"]), ("/cmd", "secret", b"SET 1 1 0"))
            sc.upload_firmware("127.0.0.1", "secret", b"\xe9firmware")
            self.assertTrue(got["path"].startswith("/update?md5=") and b"\r\n\r\n\xe9firmware\r\n--" in got["body"])
        finally:
            sc.http.client.HTTPConnection = real
            srv.shutdown()
            srv.server_close()


GXX = shutil.which("g++") or next((p for p in ("C:/msys64/ucrt64/bin/g++.exe",) if os.path.exists(p)), None)


@unittest.skipUnless(GXX, "no g++ on this PC")
class FirmwareTest(unittest.TestCase):
    """The real logic of the firmware (station_core.h), built for the PC."""
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.exe = os.path.join(cls.dir, "core.exe")
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "firmware_station", "test_core.cpp")
        env = dict(os.environ, PATH=os.path.dirname(GXX) + os.pathsep + os.environ["PATH"])
        subprocess.run([GXX, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-static", "-o", cls.exe, src], check=True, env=env)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_lines(self, *lines):
        r = subprocess.run([self.exe], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout
        return [json.loads(x) if x.startswith("{") else x for x in r.splitlines()]

    def test_rest_and_time_limit(self):
        r = self.run_lines("0 U PINS LOW 4,5", "0 W", "0 K SET 1 1 500", "0 K SET 2 1 0", "0 W", "400 K KEEP 500", "899 T",
                           "900 T", "900 W", "4294967290 K SET 1 1 100", "50 T", "95 T")
        self.assertEqual(r[1], "4H 5H ")                                             # relay ON = low: at rest high, no pulse
        self.assertEqual(r[4], "4L 5L ")
        self.assertEqual([x["on"] for x in r[5:8]], [3, 3, 2])                       # TX relay dropped, antenna still there
        self.assertEqual((r[8], r[7]["trips"]), ("4H ", 1))
        self.assertEqual([x["on"] for x in r[9:]], [3, 3, 2])                        # also when the clock of the chip wraps

    def test_key_and_limits(self):
        r = self.run_lines("0 N INFO", "0 N SET 1 1 0", "0 K WIFI a\tb", "0 U KEY short", "0 U KEY abcdefgh", "0 Q abcdefgh",
                           "0 Q abcdefg", "0 Q ", "0 U PINS HIGH 6", "0 U PINS HIGH 4,4", "0 U PINS HIGH 4,", "0 U SET 1 1 0",
                           "0 U PINS HIGH 12", "0 U SET 2 1 0", "0 U SET 1 2 0", "0 U SET 1 1 99999", "0 U SET 1 1 0 x",
                           "0 U NAME a\"b", "0 U NAME Shack 1", "0 U WIFI net\tpass word", "0 U " + "x" * 300, "0 B", "0 W")
        ok = [x["ok"] if isinstance(x, dict) else x for x in r]
        self.assertEqual(ok[:11], [True, False, False, False, True, "1", "0", "0", False, False, True])
        self.assertEqual(ok[11:21], [True, True, False, False, False, False, False, True, True, False])
        self.assertEqual((r[21]["name"], r[21]["pins"], r[21]["wifi"], r[21]["on"]), ("Shack 1", [12], True, 0))
        self.assertNotIn("pass word", json.dumps(r))                                 # the password never comes out
        self.assertIn("4Z", r[22])                                                   # a GPIO no more used is released

    def test_analog_inputs(self):
        r = self.run_lines("0 N ADC 34", "0 K ADC 34,35", "0 U PINS HIGH 16", "0 K ADC 16", "0 K ADC 34,", "0 K ADC 99", "0 K ADC ", "0 U ADC 34,34,34,34,34,34,34,34,34")
        self.assertEqual([x["ok"] for x in r], [False, True, True, False, True, False, False, False])
        self.assertEqual(r[1]["mv"], [340, 350])

    def test_with_the_controller(self):
        """station_ctl.py against the real logic of the board."""
        p = subprocess.Popen([self.exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        lock, t0 = threading.Lock(), time.monotonic()

        def ask(host, line, key, timeout=0, who="K"):
            with lock:
                p.stdin.write(f"{int((time.monotonic() - t0) * 1000)} {who} {line}\n")
                p.stdin.flush()
                return json.loads(p.stdout.readline())
        try:
            mac = ask("", "PINS LOW 4,5", "", who="U")["mac"]
            o = [sc.clean_output(dict(name=n, kind="esp", board=mac, ch=i + 1, role=r)) for i, (n, r) in enumerate((("PA", "tx"), ("LNA", "rx")))]
            c = sc.Controller({"rf_gap_ms": 0, "outputs": o}, {mac: {"host": "x", "key": "k"}}, None, ask, lambda: [])
            self.assertTrue(c.start())
            self.assertEqual(ask("", "INFO", "")["on"], 2)
            c.key()
            self.assertEqual(ask("", "INFO", "")["on"], 1)
            c.tx_state(False)
            self.assertTrue(until(lambda: not c.keyed))
            self.assertEqual((ask("", "INFO", "")["on"], c.lost), (2, ""))
            c.close()
            self.assertEqual(ask("", "INFO", "")["on"], 0)
        finally:
            p.stdin.close()
            p.wait(5)
            p.stdout.close()


class TakeRelayTest(unittest.TestCase):
    """v0.81.0: a SPINNER on the RTS line, described as a controller with commands, never moved."""
    CFG = dict(enabled=True, port="COM7", line="RTS", invert=False, pre_ms=80, tail_ms=300)

    def test_correct(self):
        s = {"rf_gap_ms": 60, "outputs": [sc.clean_output(dict(name="LNA", port="COM5", role="rx")), sc.clean_output(dict(name="ANT 1", kind="text", port="COM7", on_cmd="ANT1\\n", off_cmd="OFF\\n", on_ok="ANT=1"))]}
        self.assertEqual(sc.same_as_relay(s, self.CFG), [1])
        self.assertEqual(sc.same_as_relay(s, {**self.CFG, "enabled": False}), [])
        self.assertEqual(sc.take_relay(s, self.CFG), 1)
        o = s["outputs"][1]
        self.assertEqual((o["name"], o["kind"], o["port"], o["line"], o["role"], o["off_ms"], o["on_cmd"], s["rf_gap_ms"]), ("ANT 1", "serial", "COM7", "RTS", "tx", 300, "", 80))
        self.assertEqual((sc.same_as_relay(s, self.CFG), sc.problems(s)), ([], []))

    def test_add(self):
        s = {"rf_gap_ms": 100, "outputs": [sc.clean_output(dict(name="PTT RTS", port="COM5"))]}
        self.assertEqual(sc.take_relay(s, {**self.CFG, "line": "RTS+DTR"}), 1)
        self.assertEqual([(o["name"], o["line"]) for o in s["outputs"]], [("PTT RTS", "RTS"), ("PTT RTS 2", "RTS"), ("PTT DTR", "DTR")])
        self.assertEqual(s["rf_gap_ms"], 100)


if __name__ == "__main__":
    unittest.main()
