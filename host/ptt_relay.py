"""v0.51.0: external PTT / relay box (e.g. a SPINNER coax relay + PA) keyed by the RTS and/or DTR line of a serial
port (USB-RS232 adapter). Sequence: relay ON -> wait PRE ms -> RF; RF off -> wait TAIL ms -> relay OFF.

The port is opened with the lines already at rest (pyserial applies rts/dtr before opening), so opening the port
never keys the relay. Closing the port (also when the program dies) drops the lines: rest for a non inverted relay.
One relay for the whole program: every transmitter calls before_tx() just before its RF starts."""
import threading
import time

LINES = ("RTS", "DTR", "RTS+DTR")
_relay = None
station = None                  # v0.73.0: station_ctl.Controller, in place of the single relay
on_blocked = None               # called with the reason when the station stops a TX
_lock = threading.Lock()


class PttRelay:
    def __init__(self, port, line="RTS", invert=False, pre_ms=60, tail_ms=150, serial_factory=None):
        self.port, self.line, self.invert = port, line if line in LINES else "RTS", bool(invert)
        self.pre_s, self.tail_s = max(0, int(pre_ms)) / 1000.0, max(0, int(tail_ms)) / 1000.0
        self.factory = serial_factory
        self.ser = None
        self.keyed = False
        self.release_at = None
        self.error = ""

    def _level(self, on):
        return bool(on) != self.invert                 # electrical level of the line

    def _set(self, on):
        lvl = self._level(on)
        if "RTS" in self.line:
            self.ser.rts = lvl
        if "DTR" in self.line:
            self.ser.dtr = lvl

    def open(self):
        if self.ser is not None:
            return True
        try:
            if self.factory is not None:
                s = self.factory()
            else:
                import serial
                s = serial.Serial()
            s.port = self.port
            s.baudrate = 9600
            rest = self._level(False)
            s.rts = rest if "RTS" in self.line else False
            s.dtr = rest if "DTR" in self.line else False
            s.open()
            self.ser = s
            self.keyed = False
            self.error = ""
            return True
        except Exception as e:                          # no port, busy, driver refused (PL2303TA on Windows 11...)
            self.ser = None
            self.error = str(e)
            return False

    def key(self, sleep=time.sleep):
        """Relay ON, then the pre-delay (only if it was off): the RF may start after this returns."""
        self.release_at = None
        if self.keyed:
            return True
        if not self.open():
            return False
        try:
            self._set(True)
        except Exception as e:
            self.error = str(e)
            return False
        self.keyed = True
        if self.pre_s:
            sleep(self.pre_s)
        return True

    def unkey_later(self, now=None):
        """RF ended: the relay drops after the tail (poll() does it)."""
        if self.keyed and self.release_at is None:
            self.release_at = (time.monotonic() if now is None else now) + self.tail_s

    def poll(self, now=None):
        now = time.monotonic() if now is None else now
        if self.keyed and self.release_at is not None and now >= self.release_at:
            self.unkey_now()

    def unkey_now(self):
        self.release_at = None
        if self.ser is not None:
            try:
                self._set(False)
            except Exception as e:
                self.error = str(e)
        self.keyed = False

    def close(self):
        self.unkey_now()
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None


def configure(enabled, port="", line="RTS", invert=False, pre_ms=60, tail_ms=150, serial_factory=None):
    """(Re)build the program's relay from the settings; enabled False or no port = none."""
    global _relay
    with _lock:
        if _relay is not None:
            _relay.close()
            _relay = None
        if enabled and port:
            _relay = PttRelay(port, line, invert, pre_ms, tail_ms, serial_factory)
            _relay.open()
        return _relay


def current():
    return _relay


def before_tx():
    """Called by every transmitter just before its RF: keys the relay and waits the pre-delay. True also without a
    relay configured; False only if a configured relay could not be keyed (the caller logs it, the TX goes on).
    v0.73.0: with STATION CONTROL on, its sequence; it raises station_ctl.StationError = the RF must not start."""
    if station is not None:
        try:
            return station.key()
        except Exception as e:
            if on_blocked is not None:
                on_blocked(str(e))
            raise
    r = _relay
    return True if r is None else r.key()


def tx_state(on_air, now=None):
    """Called often by the main window with 'something is on the air'."""
    if station is not None:
        station.tx_state(on_air)
        return
    r = _relay
    if r is None:
        return
    if on_air:
        r.release_at = None
    else:
        r.unkey_later(now)
        r.poll(now)


def shutdown():
    global station
    if station is not None:
        station.close()
        station = None
    configure(False)
