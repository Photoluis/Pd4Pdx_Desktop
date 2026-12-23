"""QO-100 WB spectrum from the BATC online monitor (Goonhilly ground station), v0.15.0.

wss://eshail.batc.org.uk/wb/fft, sub-protocol "fft": one binary message every 0.25 s = 922 little-endian uint16,
10490.5-10499.5 MHz (point i at 10490.5 + (i + 1) / 922 * 9 MHz, as the BATC page draws it), 0 = no data.
The values are a log scale: the page counts 3276.8 per "dB" step in its own signal detection; here the scale is
BATC_PER_DB, chosen so the beacon stands ~15 dB over the floor as on the page (not a calibrated dB).

Used as the spectrum receiver when the local receiver sees only 2.4 MHz at a time (RTL, Pluto): the whole
transponder stays live while the RTL / Pluto decodes a signal. Needs internet; no local RF.
"""
import base64
import os
import socket
import ssl
import struct
import threading
import time

import numpy as np

from rx_band import PanoramaSweep, PAN_LOW, PAN_HIGH

HOST, PATH, PROTOCOL = "eshail.batc.org.uk", "/wb/fft", "fft"
LOW, HIGH, POINTS = 10490.5, 10499.5, 922
BATC_PER_DB = 1638.4
TIMEOUT_S = 8.0


def disabled():
    """Tests and offline use: PD4PDX_NO_BATC=1 never opens a connection."""
    return os.environ.get("PD4PDX_NO_BATC", "") == "1"


def reachable(timeout=2.0):
    """Internet towards the BATC server (TCP 443), without sending anything."""
    if disabled():
        return False
    try:
        socket.create_connection((HOST, 443), timeout=timeout).close()
        return True
    except OSError:
        return False


def freqs():
    return LOW + (np.arange(POINTS) + 1) / POINTS * (HIGH - LOW)


class BatcSocket:
    """Minimal WebSocket client (TLS) for the binary FFT feed."""

    def __init__(self, timeout=TIMEOUT_S):
        raw = socket.create_connection((HOST, 443), timeout=timeout)
        self.s = ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {PATH} HTTP/1.1\r\nHost: {HOST}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                        f"Sec-WebSocket-Protocol: {PROTOCOL}\r\nOrigin: https://{HOST}\r\n"
                        f"User-Agent: Pd4Pdx-Desktop\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(4096)
            if not chunk:
                raise ConnectionError("BATC: connection closed during the handshake")
            head += chunk
        head, self.buf = head.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("BATC: refused: " + head.split(b"\r\n", 1)[0].decode("latin-1"))

    def _need(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(1 << 16)
            if not chunk:
                raise ConnectionError("BATC: connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send(self, opcode, payload=b""):
        mask = os.urandom(4)
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.s.sendall(struct.pack("!BB", 0x80 | opcode, 0x80 | len(payload)) + mask + data)

    def frame(self):
        """Next FFT frame (np.uint16 array)."""
        while True:
            b0, b1 = self._need(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._need(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._need(8))[0]
            mask = self._need(4) if b1 & 0x80 else None
            data = self._need(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x9:
                self._send(0xA, data[:125])
            elif op == 0x8:
                raise ConnectionError("BATC: closed by the server")
            elif op == 0x2 and len(data) >= 2:
                return np.frombuffer(data[: len(data) // 2 * 2], "<u2")

    def close(self):
        try:
            self._send(0x8)
        except OSError:
            pass
        try:
            self.s.close()
        except OSError:
            pass


def to_db(frame):
    """uint16 frame -> (MHz, dB) of the valid points (0 = no data at the edges)."""
    f = LOW + (np.arange(len(frame)) + 1) / len(frame) * (HIGH - LOW)
    good = frame > 0
    return f[good], frame[good].astype(np.float64) / BATC_PER_DB


class BatcSweep(PanoramaSweep):
    """Spectrum receiver 'BATC online': the same interface as the local sweeps (db, cycles, error, snapshot)."""

    NAME = "BATC"

    def __init__(self, low=PAN_LOW, high=PAN_HIGH):
        super().__init__(0.0, low=low, high=high)
        self.centers = [(LOW + HIGH) / 2]
        self.half = (HIGH - LOW) / 2
        self.last_frame_t = 0.0

    def open(self):
        if disabled():
            raise ConnectionError("BATC online disabled (PD4PDX_NO_BATC)")
        return BatcSocket()

    def measure(self, sock, center):
        fr = sock.frame()
        self.last_frame_t = time.time()
        f, db = to_db(fr)
        if len(f) < 16:
            raise ConnectionError("BATC: empty frame")
        return f, db

    def stitch(self, parts):
        f, db, _c = parts[0]
        out = np.full(len(self.freqs), np.nan)
        inside = (self.freqs >= f[0]) & (self.freqs <= f[-1])
        out[inside] = np.interp(self.freqs[inside], f, db)
        good = np.isfinite(out)
        if good.any():
            out -= float(np.percentile(out[good], 10))
        return out                      # outside 10490.5-10499.5: no data (NaN), not invented
