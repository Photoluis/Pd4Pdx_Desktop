"""RX-3: DVB-S2 demodulator = leandvb (leansdr v0078 of Pd4Pdx, false-lock fix) + ldpc_tool, built for Windows in rx/bin
(MSYS2 runtime) or taken from the PATH on Linux.

start_leandvb() takes I/Q on stdin (u8 RTL, s16 or f32), gives the TS on stdout and, on stderr, the status (--fd-info 2:
FREQ, SS, MER, FRAMELOCK, LOCK, ...) and the constellation (--fd-const 2: 'SYMBOLS n i,q ...'), parsed by InfoReader.
"""
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from tx_media import popen_flags

import win_job
win_job.kill_children_on_exit()       # children end with this process, also outside tx_gui.main (tests, tools)

BIN = Path(__file__).resolve().parent.parent / "rx" / "bin"
IS_WINDOWS = os.name == "nt"


def tool(name):
    """Path of leandvb / ldpc_tool: rx/bin (Windows build) or the PATH."""
    local = BIN / (name + (".exe" if IS_WINDOWS else ""))
    if local.exists():
        return str(local)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"{name} not found (build it with rx/build_windows.sh in MSYS2)")


def msys_path(path):
    """Path for the execve() of the MSYS2 runtime of leandvb: C:/a/b (forward slashes; outside an MSYS2 install there is
    no /c/ mount)."""
    return str(path).replace("\\", "/")


def leandvb_args(sr, fs, fmt="u8", modcods=None, framesizes=3, nhelpers=2, batch=1):
    args = [tool("leandvb"), f"--{fmt}", "-f", f"{fs:.0f}", "--sr", f"{sr:.0f}", "--standard", "DVB-S2",
            "--sampler", "rrc", "--framesizes", str(framesizes), "--ldpc-helper", msys_path(tool("ldpc_tool")),
            "--nhelpers", str(nhelpers), "--fd-info", "2", "--fd-const", "2"]
    if modcods:
        args += ["--modcods", str(modcods)]
    if batch != 32:
        args += ["--ldpc-batch", str(batch)]
    return args


def start_leandvb(sr, fs, fmt="u8", stdout=subprocess.PIPE, **kw):
    return subprocess.Popen(leandvb_args(sr, fs, fmt, **kw), stdin=subprocess.PIPE, stdout=stdout,
                            stderr=subprocess.PIPE, cwd=str(BIN) if BIN.exists() else None, **popen_flags())


class InfoReader(threading.Thread):
    """Status and constellation from leandvb's stderr. status: dict (MER, LOCK, FREQ, ...), symbols: [(i, q)] -1..1."""

    KEYS = ("FREQ", "SS", "MER", "FRAMELOCK", "LOCK", "LOCKTIME", "CNR", "VBER", "MODCOD", "FRAMES")

    def __init__(self, stream):
        super().__init__(daemon=True)
        self.stream = stream
        self.status = {}
        self.symbols = []
        self.stamp = 0.0
        self.log = []

    def run(self):
        for raw in iter(self.stream.readline, b""):
            line = raw.decode(errors="replace").strip()
            if not line:
                continue
            head, _, rest = line.partition(" ")
            if head == "SYMBOLS":
                pts = []
                for pair in rest.split()[1:]:
                    try:
                        i, q = pair.split(",")
                        pts.append((float(i), float(q)))
                    except ValueError:
                        pass
                if pts:
                    m = max(max(abs(i), abs(q)) for i, q in pts) or 1.0
                    self.symbols = [(i / m * .9, -q / m * .9) for i, q in pts]
            elif head in self.KEYS:
                try:
                    self.status[head] = float(rest.split()[0])
                except (ValueError, IndexError):
                    pass
                self.stamp = time.time()
            elif head != "CONST":
                self.log = (self.log + [line])[-30:]


def stop(proc):
    """Stop leandvb and its LDPC helpers (on Windows they are separate processes: kill the tree)."""
    if proc is None or proc.poll() is not None and not IS_WINDOWS:
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, **popen_flags())
    else:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def dvb_text(raw):
    """DVB string (EN 300 468 annex A): an optional leading character table byte, then text (latin-1 / UTF-8)."""
    if raw and raw[0] < 0x20:
        table, raw = raw[0], raw[1:]
        if table == 0x15:
            return raw.decode("utf-8", "replace").strip()
    return raw.decode("latin-1", "replace").strip()


def parse_sdt(section):
    """Services of an SDT section (table 0x42, starting at table_id): [(service_id, provider, name)]."""
    out = []
    if len(section) < 11 or section[0] != 0x42:
        return out
    length = ((section[1] & 0x0F) << 8) | section[2]
    end = min(len(section), 3 + length - 4)                 # without the CRC
    k = 11
    while k + 5 <= end:
        sid = (section[k] << 8) | section[k + 1]
        dlen = ((section[k + 3] & 0x0F) << 8) | section[k + 4]
        d, dend = k + 5, min(end, k + 5 + dlen)
        provider = name = ""
        while d + 2 <= dend:
            tag, ln = section[d], section[d + 1]
            body = section[d + 2:d + 2 + ln]
            if tag == 0x48 and len(body) >= 2:
                pl = body[1]
                provider = dvb_text(bytes(body[2:2 + pl]))
                nl = body[2 + pl] if len(body) > 2 + pl else 0
                name = dvb_text(bytes(body[3 + pl:3 + pl + nl]))
            d += 2 + ln
        out.append((sid, provider, name))
        k = dend
    return out


PMT_TYPES = {0x01: "MPEG-1", 0x02: "MPEG-2", 0x1B: "H.264", 0x24: "H.265", 0x03: "MPEG audio", 0x04: "MPEG-2 audio", 0x0F: "AAC",
             0x11: "AAC-LATM", 0x81: "AC-3", 0x06: "PES"}


class TsInfo:
    """Service name / provider (SDT) and stream types (PAT -> PMT) of the received TS, read from the datagrams."""

    def __init__(self):
        self.provider = self.name = ""
        self.video = self.audio = ""
        self.pmt_pids = set()
        self.parts = {}                      # pid -> bytes of a section being assembled
        self.stamp = 0.0
        # stream with nothing to show (11/12: a station on air with the F5OEO filler only, PID 0x1FFE "F5OEO..."):
        # counted over windows of WINDOW_S; `empty` = "f5oeo" / "filler" / "" (normal TS)
        self.win_t, self.win_n, self.win_fill, self.win_f5, self.win_pat = time.time(), 0, 0, 0, 0
        self.empty = ""

    WINDOW_S = 3.0

    def check_window(self):
        now = time.time()
        if now - self.win_t < self.WINDOW_S:
            return
        if self.win_n >= 100:                # enough packets to judge (100 x 188 B in 3 s = 50 kb/s)
            only_fill = self.win_pat == 0 and self.win_fill >= 0.98 * self.win_n
            self.empty = ("f5oeo" if self.win_f5 >= 0.5 * self.win_n else "filler") if only_fill else ""
        self.win_t, self.win_n, self.win_fill, self.win_f5, self.win_pat = now, 0, 0, 0, 0

    def feed(self, data):
        for k in range(0, len(data) - 187, 188):
            p = data[k:k + 188]
            if p[0] != 0x47:
                continue
            pid = ((p[1] & 0x1F) << 8) | p[2]
            self.win_n += 1
            if pid == 0:
                self.win_pat += 1
            elif pid in (0x1FFE, 0x1FFF):
                self.win_fill += 1
                if p[4:9] == b"F5OEO":
                    self.win_f5 += 1
            if pid not in (0x00, 0x11) and pid not in self.pmt_pids:
                continue
            afc = (p[3] >> 4) & 3
            pos = 4 + (1 + p[4] if afc == 3 else 0)
            if afc not in (1, 3) or pos >= 188:
                continue
            payload = p[pos:]
            if p[1] & 0x40:                  # section starts here (after the pointer field)
                self.parts[pid] = bytes(payload[1 + payload[0]:])
            elif pid in self.parts:
                self.parts[pid] += bytes(payload)
            else:
                continue
            sec = self.parts[pid]
            if len(sec) >= 3 and len(sec) >= 3 + (((sec[1] & 0x0F) << 8) | sec[2]):
                self.section(pid, sec)
                del self.parts[pid]
        self.check_window()

    def section(self, pid, sec):
        length = ((sec[1] & 0x0F) << 8) | sec[2]
        if pid == 0 and sec[0] == 0x00:
            for k in range(8, 3 + length - 4, 4):
                if (sec[k] << 8 | sec[k + 1]) != 0:
                    self.pmt_pids.add(((sec[k + 2] & 0x1F) << 8) | sec[k + 3])
        elif pid == 0x11 and sec[0] == 0x42:
            services = parse_sdt(sec)
            if services:
                self.provider, self.name = services[0][1], services[0][2]
                self.stamp = time.time()
        elif sec[0] == 0x02:
            info_len = ((sec[10] & 0x0F) << 8) | sec[11]
            k = 12 + info_len
            video = audio = ""
            while k + 5 <= 3 + length - 4:
                st = sec[k]
                es_len = ((sec[k + 3] & 0x0F) << 8) | sec[k + 4]
                name = PMT_TYPES.get(st, f"0x{st:02X}")
                if st in (0x01, 0x02, 0x1B, 0x24) and not video:
                    video = name
                elif st in (0x03, 0x04, 0x0F, 0x11, 0x81) and not audio:
                    audio = name
                k += 5 + es_len
            self.video, self.audio = video, audio
            self.stamp = time.time()


class TsRelay(threading.Thread):
    """leandvb sends the TS here; the relay copies every datagram to the internal decoder and, when `external` is set,
    to an external player (VLC / ffplay) on another local port. Counts the bytes (TS rate) and the time of the last
    datagram. Separate sockets for receive and send: on Windows a datagram to a closed port makes the next recv of
    the same socket fail (WSAECONNRESET)."""

    def __init__(self, target_port):
        import socket
        super().__init__(daemon=True)
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
        self.rx.bind(("127.0.0.1", 0))
        self.rx.settimeout(0.5)
        self.port = self.rx.getsockname()[1]
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.targets = [("127.0.0.1", target_port)]
        self.external = None                    # ("127.0.0.1", port) or None
        self.bytes, self.last = 0, 0.0
        self.info = TsInfo()
        self.running = True

    def run(self):
        while self.running:
            try:
                data = self.rx.recv(65536)
            except OSError:                     # timeout (or a reset reported by Windows): keep listening
                continue
            self.bytes += len(data)
            self.last = time.time()
            try:
                self.info.feed(data)
            except (IndexError, ValueError):
                pass
            for addr in self.targets + ([self.external] if self.external else []):
                try:
                    self.tx.sendto(data, addr)
                except OSError:
                    pass

    def stop(self):
        self.running = False
        for s in (self.rx, self.tx):
            try:
                s.close()
            except OSError:
                pass


class Demod:
    """leandvb fed from the RX engine: feed() queues the I/Q (dropping blocks when leandvb is late, never blocking the
    SDR), the TS goes to UDP 127.0.0.1:udp_port (7 packets per datagram) for the video decoder."""

    def __init__(self, sr, fs, udp_port, **kw):
        import queue
        self.sr, self.fs, self.udp_port = sr, fs, udp_port
        self.queue = queue.Queue(maxsize=24)
        self.dropped = 0
        self.relay = TsRelay(udp_port)
        self.relay.start()
        args = leandvb_args(sr, fs, "f32", **kw) + ["--ts-udp", f"127.0.0.1:{self.relay.port}"]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                     cwd=str(BIN) if BIN.exists() else None, **popen_flags())
        self.info = InfoReader(self.proc.stderr)
        self.info.start()
        self.writer = threading.Thread(target=self._write, daemon=True)
        self.writer.start()

    def feed(self, x):
        try:
            self.queue.put_nowait(x.tobytes())
        except Exception:                       # queue.Full: leandvb behind, keep the SDR running
            self.dropped += 1

    def _write(self):
        while True:
            data = self.queue.get()
            if data is None:
                break
            try:
                self.proc.stdin.write(data)
            except (OSError, ValueError):
                break

    def running(self):
        return self.proc.poll() is None

    def stop(self):
        try:
            self.queue.put_nowait(None)
        except Exception:
            pass
        stop(self.proc)
        self.relay.stop()
