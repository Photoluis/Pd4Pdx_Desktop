"""v0.51.0: PTT relay on RTS/DTR with a fake serial port (no real port is opened)."""
import unittest

import ptt_relay


class FakeSerial:
    log = []

    def __init__(self):
        self.port = None
        self.baudrate = 0
        self._rts = self._dtr = None
        self.is_open = False

    @property
    def rts(self):
        return self._rts

    @rts.setter
    def rts(self, v):
        self._rts = v
        FakeSerial.log.append(("rts", v, self.is_open))

    @property
    def dtr(self):
        return self._dtr

    @dtr.setter
    def dtr(self, v):
        self._dtr = v
        FakeSerial.log.append(("dtr", v, self.is_open))

    def open(self):
        self.is_open = True

    def close(self):
        self.is_open = False


class RelayTests(unittest.TestCase):
    def setUp(self):
        FakeSerial.log = []

    def tearDown(self):
        ptt_relay.configure(False)

    def test_open_never_keys(self):
        r = ptt_relay.PttRelay("COMX", "RTS", False, 0, 0, FakeSerial)
        self.assertTrue(r.open())
        self.assertFalse(r.ser.rts)
        self.assertTrue(all(v is False for k, v, _o in FakeSerial.log))
        r2 = ptt_relay.PttRelay("COMX", "RTS", True, 0, 0, FakeSerial)   # inverted: rest = high, set BEFORE open
        r2.open()
        self.assertTrue(r2.ser.rts)
        self.assertIn(("rts", True, False), FakeSerial.log)

    def test_sequence_pre_and_tail(self):
        waits = []
        r = ptt_relay.PttRelay("COMX", "RTS", False, 80, 200, FakeSerial)
        self.assertTrue(r.key(sleep=waits.append))
        self.assertTrue(r.ser.rts and r.keyed)
        self.assertEqual(waits, [0.08])
        r.key(sleep=waits.append)                       # already keyed: no second wait
        self.assertEqual(waits, [0.08])
        r.unkey_later(now=10.0)
        r.poll(now=10.1)
        self.assertTrue(r.ser.rts)                      # tail not over
        r.poll(now=10.25)
        self.assertFalse(r.ser.rts or r.keyed)

    def test_dtr_and_both(self):
        r = ptt_relay.PttRelay("COMX", "DTR", False, 0, 0, FakeSerial)
        r.key()
        self.assertTrue(r.ser.dtr)
        self.assertFalse(r.ser.rts)
        r = ptt_relay.PttRelay("COMX", "RTS+DTR", False, 0, 0, FakeSerial)
        r.key()
        self.assertTrue(r.ser.dtr and r.ser.rts)

    def test_module_api(self):
        self.assertTrue(ptt_relay.before_tx())          # no relay = go on
        r = ptt_relay.configure(True, "COMX", "RTS", False, 0, 100, FakeSerial)
        self.assertTrue(ptt_relay.before_tx())
        self.assertTrue(r.ser.rts)
        ptt_relay.tx_state(True, now=1.0)
        ptt_relay.tx_state(False, now=2.0)
        self.assertTrue(r.ser.rts)
        ptt_relay.tx_state(False, now=2.2)
        self.assertFalse(r.ser.rts)
        ptt_relay.shutdown()
        self.assertIsNone(ptt_relay.current())

    def test_bad_port(self):
        def boom():
            raise OSError("driver refused")
        r = ptt_relay.configure(True, "COMX", "RTS", False, 0, 0, lambda: type("S", (), {
            "port": None, "rts": False, "dtr": False, "open": lambda self: boom()})())
        self.assertFalse(ptt_relay.before_tx())
        self.assertIn("driver refused", r.error)


if __name__ == "__main__":
    unittest.main()
