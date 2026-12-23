"""SDRplay RSP receivers through SDRconnect (GUI or headless) and its WebSocket API (port 5454).

No SDRplay API 3.x and no SoapySDR: SDRconnect owns the RSP and sends the IQ over a WebSocket.
Text messages are JSON {"event_type", "property", "value"[, "device"]}; binary messages start with a little
endian uint16 type: 1 audio 48 kHz s16 stereo, 2 IQ s16 interleaved (IQIQ), 3 spectrum bins (primary device).

The WebSocket client is a minimal RFC 6455 one (text out, binary/text in, ping/pong): stdlib only.
"""
import base64
import json
import os
import socket
import struct
import subprocess
import threading
import time

import numpy as np

PORT = 5454
HEADLESS = r"C:\Program Files\SDRplay\SDRconnect\SDRconnect_headless.exe"
GUI_EXE = r"C:\Program Files\SDRplay\SDRconnect\SDRconnect.exe"
RANGE_MHZ = (0.001, 2000.0)
RATES = (2.0e6, 3.0e6, 4.0e6, 5.0e6, 6.0e6, 7.0e6, 8.0e6, 9.0e6, 10.0e6)


class WebSocket:
    def __init__(self, host="127.0.0.1", port=PORT, timeout=3.0, user=None, password=None, path="/"):
        self.s = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        auth = ""
        if user:
            auth = "Authorization: Basic " + base64.b64encode(f"{user}:{password or ''}".encode()).decode() + "\r\n"
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{auth}\r\n")
        self.s.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(4096)
            if not chunk:
                raise ConnectionError("SDRconnect: WebSocket handshake closed")
            head += chunk
        head, self.buf = head.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("SDRconnect: WebSocket refused: " + head.split(b"\r\n", 1)[0].decode("latin-1"))
        self.s.settimeout(None)
        self.send_lock = threading.Lock()

    def _send_frame(self, opcode, payload):
        mask = os.urandom(4)
        n = len(payload)
        if n < 126:
            hdr = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            hdr = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            hdr = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self.send_lock:
            self.s.sendall(hdr + mask + data)

    def send_json(self, obj):
        self._send_frame(0x1, json.dumps(obj).encode())

    def _need(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(1 << 20)
            if not chunk:
                raise ConnectionError("SDRconnect: connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        """Next complete message: ('text', str) or ('binary', bytes)."""
        parts, kind = [], None
        while True:
            b0, b1 = self._need(2)
            fin, op, n = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._need(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._need(8))[0]
            mask = self._need(4) if b1 & 0x80 else None
            data = self._need(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x9:                                               # ping
                self._send_frame(0xA, data)
                continue
            if op == 0x8:
                raise ConnectionError("SDRconnect: connection closed by the server")
            if op in (0x1, 0x2):
                kind = "text" if op == 0x1 else "binary"
            if op in (0x0, 0x1, 0x2):
                parts.append(data)
                if fin:
                    payload = b"".join(parts)
                    return (kind, payload.decode("utf-8", "replace") if kind == "text" else payload)

    def close(self):
        try:
            self._send_frame(0x8, b"")
        except OSError:
            pass
        try:
            self.s.close()
        except OSError:
            pass


def server_up(port=PORT):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
        return True
    except OSError:
        return False


def installed():
    return os.path.exists(HEADLESS)


def ensure_server(port=PORT, wait_s=12.0):
    """SDRconnect GUI or headless already listening -> None; otherwise start the headless one (returns it)."""
    if server_up(port):
        return None
    if not installed():
        raise ValueError("SDRplay: SDRconnect is not installed (sdrplay.com)")
    flags = 0x08000000 if os.name == "nt" else 0                          # CREATE_NO_WINDOW
    proc = subprocess.Popen([HEADLESS, f"--websocket_port={port}"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    end = time.time() + wait_s
    while time.time() < end:
        if server_up(port):
            return proc
        if proc.poll() is not None:
            raise IOError("SDRplay: SDRconnect headless ended at once")
        time.sleep(0.2)
    proc.kill()
    raise IOError("SDRplay: SDRconnect headless does not answer on port %d" % port)


class SdrConnectSource:
    """RX source with the same interface as RtlSource: .rate, read(n) -> complex64, close()."""

    def __init__(self, freq_hz, rate=2.0e6, lna_state=None, port=PORT):
        self.server = ensure_server(port)
        self.ws = WebSocket(port=port)
        self.props = {}
        self.cond = threading.Condition()
        self.chunks, self.have, self.lost, self.error, self.running = [], 0, 0, "", True
        self.iq_count, self.iq_t0 = 0, None
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()
        devices = self.get("valid_devices", 4.0)
        if not devices:
            self.close()
            raise ValueError("SDRplay: SDRconnect sees no RSP (connected? used by another program?)")
        if not self.get("active_device", 2.0):
            self.ws.send_json({"event_type": "selected_device", "property": "", "value": "0"})
        self.set("device_sample_rate", float(rate))
        self.set("device_center_frequency", int(freq_hz))
        self.set("device_vfo_frequency", int(freq_hz))
        if lna_state is not None:
            self.set("lna_state", int(lna_state))
        self.ws.send_json({"event_type": "device_stream_enable", "property": "", "value": "true"})
        self.ws.send_json({"event_type": "iq_stream_enable", "property": "", "value": "true"})
        r = self.get("device_sample_rate", 2.0)
        self.rate = float(r) if r else float(rate)
        self.max = int(self.rate * 2)

    def set(self, prop, value):
        self.ws.send_json({"event_type": "set_property", "property": prop, "value": str(value)})

    def get(self, prop, wait_s=1.0):
        with self.cond:
            self.props.pop(prop, None)
        self.ws.send_json({"event_type": "get_property", "property": prop, "value": ""})
        end = time.time() + wait_s
        with self.cond:
            while prop not in self.props and time.time() < end and self.running:
                self.cond.wait(0.1)
            return self.props.get(prop)

    def _reader(self):
        try:
            while self.running:
                kind, data = self.ws.recv()
                if kind == "text":
                    try:
                        msg = json.loads(data)
                    except ValueError:
                        continue
                    with self.cond:
                        if msg.get("property"):
                            self.props[msg["property"]] = msg.get("value")
                        self.cond.notify_all()
                    continue
                if len(data) < 2 or struct.unpack_from("<H", data)[0] != 2:
                    continue
                x = np.frombuffer(data, "<i2", offset=2).astype(np.float32) / 32768.0
                x = (x[0::2] + 1j * x[1::2]).astype(np.complex64)
                with self.cond:
                    if self.iq_t0 is None:
                        self.iq_t0 = time.time()
                    self.iq_count += len(x)
                    self.chunks.append(x)
                    self.have += len(x)
                    while self.have > getattr(self, "max", 4_000_000) and len(self.chunks) > 1:
                        old = self.chunks.pop(0)
                        self.have -= len(old)
                        self.lost += len(old)
                    self.cond.notify_all()
        except Exception as e:
            if self.running:
                self.error = str(e) or "SDRconnect read error"
        with self.cond:
            self.running = False
            self.cond.notify_all()

    def measured_rate(self):
        with self.cond:
            if self.iq_t0 is None:
                return 0.0
            return self.iq_count / max(1e-3, time.time() - self.iq_t0)

    def read(self, n):
        n = int(n)
        with self.cond:
            while self.have < n:
                if not self.running:
                    raise IOError(self.error or "SDRplay stopped")
                self.cond.wait(1.0)
            x = np.concatenate(self.chunks)
            out, rest = x[:n], x[n:]
            self.chunks, self.have = ([rest] if len(rest) else []), len(rest)
        return out

    def close(self):
        if not self.running and self.ws is None:
            return
        self.running = False
        try:
            self.ws.send_json({"event_type": "iq_stream_enable", "property": "", "value": "false"})
            self.ws.send_json({"event_type": "device_stream_enable", "property": "", "value": "false"})
        except Exception:
            pass
        self.ws.close()
        self.thread.join(2)
        if self.server is not None:                    # headless started by us: stop it (frees the RSP)
            try:
                self.server.terminate()
                self.server.wait(3)
            except Exception:
                try:
                    self.server.kill()
                except Exception:
                    pass
            self.server = None
