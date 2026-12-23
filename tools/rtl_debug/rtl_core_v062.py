"""RTL Debug - receive chain FROZEN at Pd4Pdx Desktop v0.6.2 (06/12/2026, tag v0.6.2), the last version that decoded
the QO-100 WB beacon live with the RTL without breaks (20909 TS packets in 15 s, 0 samples lost).

Copied from host/rx_iq.py and host/rx_s2.py of tag v0.6.2: RtlSource, analyse, RxEngine, leandvb_args, InfoReader,
Demod. Only additions (marked ADDED) are measurements: they never change the samples that reach leandvb.
The later GUI (BATC, SDRplay, panorama, A/V decoder...) is not used at all.
"""
import hashlib
import math
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000
HERE = Path(__file__).resolve().parent
# leandvb / ldpc_tool: rx/bin of Pd4Pdx Desktop (same SHA-256 as at v0.6.1/v0.6.2, checked by binaries_ok())
BIN = HERE.parent.parent / "rx" / "bin"
V062_SHA = {"leandvb.exe": "425f8dc782cfbaf488472c62aee1009e61f65084d06b3da74fdfe4374d394ab2",
            "ldpc_tool.exe": "8fcfcf257767cf9d8773464ef41c40b8befa7b0a5ed48881bed721748376af67"}
FFT_N = 1024


def popen_flags():
    return {"creationflags": CREATE_NO_WINDOW} if IS_WINDOWS else {"start_new_session": True}


def rtl_rate(sr):
    """v0.6.2: 2.4 MS/s above 400 kS (1500 kS = 1.6 samples/symbol), 1.2 MS/s above 150 kS, else 1.024 MS/s."""
    return 2.4e6 if sr > 400e3 else 1.2e6 if sr > 150e3 else 1.024e6


def binaries_ok():
    """ADDED: [(name, sha_short, same_as_v062)] of the leandvb binaries used."""
    out = []
    for name, ref in V062_SHA.items():
        p = BIN / name
        if not p.exists():
            out.append((name, "missing", False))
            continue
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        out.append((name, h[:8], h == ref))
    return out


# ---------------------------------------------------------------- RTL source (v0.6.2 + counters)
class RtlSource:
    def __init__(self, freq_hz, rate, gain_db=30.0, ppm=0, record=None, async_read=False):
        from rtlsdr import RtlSdr                                       # pyrtlsdr (+ pyrtlsdrlib on Windows)
        last = None
        for _ in range(15):                                             # ADDED: wait if just released
            try:
                self.sdr = RtlSdr()
                break
            except Exception as e:
                last = e
                time.sleep(0.2)
        else:
            raise IOError(f"RTL not available (used by another program?): {last}")
        self.sdr.sample_rate = rate
        if ppm:
            self.sdr.freq_correction = int(ppm)
        self.sdr.center_freq = freq_hz
        self.sdr.gain = "auto" if gain_db is None else gain_db
        self.rate = self.sdr.sample_rate
        self.lock = threading.Condition()
        self.chunks, self.have, self.lost = [], 0, 0
        self.max_bytes = int(self.rate * 2 * 2)
        self.error, self.running = "", True
        # ADDED counters (reader thread): bytes delivered by the USB since the first block, clipped bytes, DC
        self.t0 = self.t_last = None
        self.counted = 0
        self.bytes_in = 0
        self.clip_bytes = 0
        self.dc_i = self.dc_q = 127.4
        self.record = record                                            # ADDED: open file -> raw u8 copy
        self.async_read = async_read                                    # ADDED: rtlsdr_read_async, 16 queued buffers
        self.thread = threading.Thread(target=self._reader_async if async_read else self._reader, daemon=True)
        self.thread.start()

    def _reader(self):
        size = 262144 * 2
        while self.running:
            try:
                data = bytes(self.sdr.read_bytes(size))
            except Exception as e:                                       # unplugged
                self.error = str(e) or "RTL read error"
                break
            self._got(data)
        with self.lock:
            self.running = False
            self.lock.notify_all()

    def _got(self, data):
        now = time.perf_counter()
        if self.t0 is None:
            self.t0 = now                                           # clock starts at the end of the first block
        else:
            self.counted += len(data)                               # bytes that arrived after it
            self.t_last = now
        self.bytes_in += len(data)
        u = np.frombuffer(data[:65536], np.uint8)
        self.clip_bytes += int(np.count_nonzero((u == 0) | (u == 255))) * (len(data) / max(1, len(u)))
        self.dc_i, self.dc_q = float(u[0::2].mean()), float(u[1::2].mean())
        rec = self.record
        if rec is not None:
            try:
                rec.write(data)
            except Exception:
                self.record = None
        with self.lock:
            self.chunks.append(data)
            self.have += len(data)
            while self.have > self.max_bytes and len(self.chunks) > 1:
                old = self.chunks.pop(0)
                self.have -= len(old)
                self.lost += len(old) // 2
            self.lock.notify_all()

    def _reader_async(self):
        """ADDED: librtlsdr's own asynchronous reading (as rtl_sdr.exe, SDR#): 16 USB transfers of 256 KB always queued,
        so a pause of Python (GIL, GUI) up to ~0.8 s loses nothing. pyrtlsdr's read_bytes_async is not used (access
        violation on Windows): own ctypes prototype without py_object."""
        import ctypes
        from rtlsdr.librtlsdr import librtlsdr
        cb_t = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint32, ctypes.c_void_p)
        read_async = librtlsdr["rtlsdr_read_async"]
        read_async.restype = ctypes.c_int
        read_async.argtypes = [ctypes.c_void_p, cb_t, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        self._cancel = librtlsdr["rtlsdr_cancel_async"]
        self._cancel.restype = ctypes.c_int
        self._cancel.argtypes = [ctypes.c_void_p]
        self._dev = ctypes.cast(self.sdr.dev_p, ctypes.c_void_p)

        def cb(buf, n, ctx):
            if not self.running:
                self._cancel(self._dev)
                return
            self._got(ctypes.string_at(buf, n))

        self._cb = cb_t(cb)                                             # keep a reference while librtlsdr uses it
        librtlsdr.rtlsdr_reset_buffer(self.sdr.dev_p)
        r = read_async(self._dev, self._cb, None, 16, 262144)
        if r != 0 and self.running:
            self.error = f"RTL async read ended ({r})"
        with self.lock:
            self.running = False
            self.lock.notify_all()

    def delivery(self):
        """ADDED: samples delivered / (rate x time) in %. Below 100 % = samples lost before the program (USB)."""
        if self.t_last is None:
            return 0.0, 0.0
        el = self.t_last - self.t0                                      # measured at block arrivals (no tick bias)
        return (100.0 * self.counted / 2 / (self.rate * el) if el > 0 else 0.0), el

    def read(self, n):
        need = int(n) * 2
        with self.lock:
            while self.have < need:
                if not self.running:
                    raise IOError(self.error or "RTL stopped")
                self.lock.wait(1.0)
            raw = b"".join(self.chunks)
            out, rest = raw[:need], raw[need:]
            self.chunks, self.have = ([rest] if rest else []), len(rest)
        u = np.frombuffer(out, np.uint8).astype(np.float32)
        x = (u[0::2] - 127.4) / 128.0 + 1j * ((u[1::2] - 127.4) / 128.0)
        return x.astype(np.complex64)

    def close(self):
        self.running = False
        if self.async_read:
            # rtlsdr_close while rtlsdr_read_async is still inside = access violation: cancel, wait for it to return
            t_end = time.time() + 8
            while self.thread.is_alive() and time.time() < t_end:
                if getattr(self, "_cancel", None):
                    self._cancel(self._dev)
                self.thread.join(0.5)
            if self.thread.is_alive():
                self.error = "RTL async read did not stop: device left open"
                return
        else:
            self.thread.join(2)
        try:
            self.sdr.close()
        except Exception:
            pass


class FileSource:
    """ADDED: a recorded .u8 file played at the real rate (same path to leandvb as the RTL)."""

    def __init__(self, path, rate, realtime=True):
        self.f = open(path, "rb")
        self.rate, self.realtime = rate, realtime
        self.t0 = time.perf_counter()
        self.done = 0
        self.lost = 0
        self.bytes_in = self.clip_bytes = 0
        self.dc_i = self.dc_q = 127.4
        self.eof = False

    def delivery(self):
        return 100.0, time.perf_counter() - self.t0

    def read(self, n):
        data = self.f.read(int(n) * 2)
        if len(data) < int(n) * 2:
            self.eof = True
            raise IOError("end of file")
        self.done += int(n)
        self.bytes_in += len(data)
        if self.realtime:
            wait = self.t0 + self.done / self.rate - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
        u = np.frombuffer(data, np.uint8)
        self.dc_i, self.dc_q = float(u[0::2].mean()), float(u[1::2].mean())
        self.clip_bytes += int(np.count_nonzero((u == 0) | (u == 255)))
        uf = u.astype(np.float32)
        return ((uf[0::2] - 127.4) / 128.0 + 1j * ((uf[1::2] - 127.4) / 128.0)).astype(np.complex64)

    def close(self):
        self.f.close()


# ---------------------------------------------------------------- analysis and engine (v0.6.2)
def analyse(x, sr, rate, avg=None, alpha=0.3):
    n = len(x) // FFT_N * FFT_N
    seg = x[:n].reshape(-1, FFT_N) * np.hanning(FFT_N)
    p = np.mean(np.abs(np.fft.fft(seg, axis=1)) ** 2, axis=0)
    p = np.fft.fftshift(p) / FFT_N ** 2 + 1e-20
    avg = p if avg is None or len(avg) != len(p) else (1 - alpha) * avg + alpha * p
    db = 10 * np.log10(avg)
    half = min(FFT_N // 2 - 1, int(sr * 1.35 / 2 / rate * FFT_N))
    c = FFT_N // 2
    inband = avg[c - half:c + half + 1] if half > 0 else avg[c:c + 1]
    out = np.concatenate([avg[:max(1, c - half - 2)], avg[c + half + 2:]])
    noise = float(np.median(out)) if len(out) else float(np.median(avg))
    snr = 10 * math.log10(max(float(np.mean(inband)) / noise - 1, 1e-3))
    level = 10 * math.log10(float(np.mean(np.abs(x) ** 2)) + 1e-20)
    return avg, db, level, snr


class RxEngine(threading.Thread):
    def __init__(self, source, sr, block=None, demod=None):
        super().__init__(daemon=True)
        self.src, self.sr, self.demod = source, sr, demod
        self.block = block or int(source.rate / 10) // FFT_N * FFT_N or FFT_N * 16
        self.lock = threading.Lock()
        self.stop_ev = threading.Event()
        self.latest = None
        self.error = ""

    def run(self):
        avg = None
        try:
            while not self.stop_ev.is_set():
                x = self.src.read(self.block)
                if self.demod is not None:
                    self.demod.feed(x)
                avg, db, level, snr = analyse(x, self.sr, self.src.rate, avg)
                with self.lock:
                    self.latest = {"db": db, "level": level, "snr": snr, "rate": self.src.rate, "t": time.time()}
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        finally:
            self.src.close()

    def snapshot(self):
        with self.lock:
            return self.latest

    def stop(self):
        self.stop_ev.set()


# ---------------------------------------------------------------- leandvb (v0.6.2)
def tool(name):
    local = BIN / (name + (".exe" if IS_WINDOWS else ""))
    if local.exists():
        return str(local)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"{name} not found in {BIN}")


def msys_path(path):
    return str(path).replace("\\", "/")


def leandvb_args(sr, fs, fmt="u8", modcods=None, framesizes=3, nhelpers=2, batch=4):
    args = [tool("leandvb"), f"--{fmt}", "-f", f"{fs:.0f}", "--sr", f"{sr:.0f}", "--standard", "DVB-S2",
            "--sampler", "rrc", "--framesizes", str(framesizes), "--ldpc-helper", msys_path(tool("ldpc_tool")),
            "--nhelpers", str(nhelpers), "--fd-info", "2", "--fd-const", "2"]
    if modcods:
        args += ["--modcods", str(modcods)]
    if batch != 32:
        args += ["--ldpc-batch", str(batch)]
    return args


class InfoReader(threading.Thread):
    KEYS = ("FREQ", "SS", "MER", "FRAMELOCK", "LOCK", "LOCKTIME", "CNR", "VBER", "MODCOD", "FRAMES")

    def __init__(self, stream):
        super().__init__(daemon=True)
        self.stream = stream
        self.status = {}
        self.symbols = []
        self.stamp = 0.0
        self.log = []
        self.framelock_losses = 0                                       # ADDED
        self.ldpc_fail = 0                                              # ADDED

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
                    v = float(rest.split()[0])
                except (ValueError, IndexError):
                    continue
                if head == "FRAMELOCK" and v == 0 and self.status.get("FRAMELOCK") == 1:
                    self.framelock_losses += 1
                self.status[head] = v
                self.stamp = time.time()
            elif head != "CONST":
                if "converging" in line:
                    self.ldpc_fail += 1
                self.log = (self.log + [line])[-30:]


def stop(proc):
    if proc is None:
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, **popen_flags())
    else:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


class Demod:
    """v0.6.2: f32 I/Q through a lossy queue of 24 blocks (never blocks the SDR), TS to UDP 127.0.0.1:udp_port."""

    def __init__(self, sr, fs, udp_port, fmt="f32", **kw):
        import queue
        self.sr, self.fs, self.udp_port, self.fmt = sr, fs, udp_port, fmt
        self.queue = queue.Queue(maxsize=24)
        self.dropped = 0
        self.args = leandvb_args(sr, fs, fmt, **kw) + ["--ts-udp", f"127.0.0.1:{udp_port}"]
        self.proc = subprocess.Popen(self.args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE, cwd=str(BIN) if BIN.exists() else None, **popen_flags())
        self.info = InfoReader(self.proc.stderr)
        self.info.start()
        self.writer = threading.Thread(target=self._write, daemon=True)
        self.writer.start()

    def feed(self, x):
        if self.fmt == "u8":                                            # ADDED option: same bytes as the RTL gives
            x = np.clip(np.round(np.stack([x.real, x.imag], 1).ravel() * 128.0 + 127.4), 0, 255).astype(np.uint8)
        try:
            self.queue.put_nowait(x.tobytes())
        except Exception:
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


# ---------------------------------------------------------------- ADDED: TS counter + relay to a player
class TsMonitor(threading.Thread):
    """Receives leandvb's TS on udp_in, counts packets, continuity errors (per PID), TEI and stalls; copies every
    datagram to udp_out (ffplay / VLC) when a player is open."""

    def __init__(self, udp_in, udp_out):
        import socket
        super().__init__(daemon=True)
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)   # Windows default 64 KB drops datagrams
        self.rx.bind(("127.0.0.1", udp_in))
        self.rx.settimeout(0.2)
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.out = ("127.0.0.1", udp_out)
        self.forward = False
        self.running = True
        self.reset()

    def reset(self):
        self.packets = self.cc_err = self.tei = 0
        self.cc = {}
        self.last = None
        self.stalls = 0
        self.longest = 0.0
        self.t_first = None

    def run(self):
        while self.running:
            try:
                data = self.rx.recv(65536)
            except OSError:
                continue
            now = time.time()
            if self.last is not None:
                gap = now - self.last
                if gap > 0.5:
                    self.stalls += 1
                self.longest = max(self.longest, gap)
            if self.t_first is None:
                self.t_first = now
            self.last = now
            if self.forward:
                try:
                    self.tx.sendto(data, self.out)
                except OSError:
                    pass
            for k in range(0, len(data) - 187, 188):
                if data[k] != 0x47:
                    continue
                self.packets += 1
                b1 = data[k + 1]
                if b1 & 0x80:
                    self.tei += 1
                pid = ((b1 & 0x1F) << 8) | data[k + 2]
                if pid == 0x1FFF:
                    continue
                afc = (data[k + 3] >> 4) & 3
                cc = data[k + 3] & 0x0F
                if afc & 1:
                    prev = self.cc.get(pid)
                    if prev is not None and cc != (prev + 1) & 0x0F and cc != prev:
                        self.cc_err += 1
                    self.cc[pid] = cc

    def close(self):
        self.running = False
        try:
            self.rx.close()
        except OSError:
            pass


def decode_file(path, sr, fs, batch=4, seconds=None, timeout=300):
    """ADDED: offline decode of a recorded .u8 file (no real time): TS packets, frame-lock losses, LDPC failures."""
    args = leandvb_args(sr, fs, "u8", batch=batch)
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         cwd=str(BIN) if BIN.exists() else None, **popen_flags())
    info = InfoReader(p.stderr)
    info.start()
    out = bytearray()
    rd = threading.Thread(target=lambda: out.extend(p.stdout.read() or b""), daemon=True)
    rd.start()
    n = 0
    try:
        with open(path, "rb") as f:
            limit = int(seconds * fs * 2) if seconds else None
            while True:
                chunk = f.read(1 << 20)
                if not chunk or (limit is not None and n >= limit):
                    break
                p.stdin.write(chunk)
                n += len(chunk)
        p.stdin.close()
        rd.join(timeout)
    finally:
        stop(p)
    pk = len(out) // 188
    dur = n / 2 / fs
    return {"seconds": round(dur, 2), "packets": pk, "pkt_s": round(pk / dur, 1) if dur else 0,
            "framelock_losses": info.framelock_losses, "ldpc_fail": info.ldpc_fail,
            "mer": info.status.get("MER"), "args": " ".join(args[1:])}
