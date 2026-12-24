"""RX chain of the IZ7PDX edition, phase RX-1: I/Q sources and the analysis shown in the RX monitor
(spectrum, waterfall, IQ RAW, level and a rough S/N). No demodulation yet (RX-3: leandvb).

Sources:
  SimSource   QPSK RRC 0.35 with noise and a frequency offset (tests without RF)
  RtlSource   RTL2832U (pyrtlsdr): e.g. the IF of a QO-100 LNB, downlink - LO = 741.5..749.5 MHz
  (ESP32-C5 13 cm on the RX USB: phase RX-4)
"""
import math
import threading
import time

import numpy as np

import win_job
win_job.kill_children_on_exit()       # children end with this process, also outside tx_gui.main (tests, tools)

SOURCES = {"sim": "Simulation DVB-S2 (no RF)", "rtl": "RTL-SDR (RTL2832U)", "pluto": "ADALM-Pluto",
           "sdrplay": "SDRplay RSP", "hackrf": "HackRF One", "esp32c5": "ESP32-C5 13 cm (RX USB, coming)"}
SDRPLAY_RANGE_MHZ = (0.001, 2000.0)
HACKRF_RANGE_MHZ = (1.0, 6000.0)


def hackrf_rate(sr):
    """HackRF RX sample rate for a symbol rate (its minimum is 2 MS/s): 2.4 MS/s as the RTL above 400 kS."""
    return 2.4e6 if sr > 400e3 else 2.0e6
SDRPLAY_NEEDS_API = ("SDRplay: install the SDRplay API 3.x (sdrplay.com, Downloads, API): "
                     "SDRconnect alone does not give the IQ to other programs")
SDRPLAY_API_DLLS = (r"C:\Program Files\SDRplay\API\x64\sdrplay_api.dll", "/usr/local/lib/libsdrplay_api.so.3")


def sdrplay_api_installed():
    import os
    return any(os.path.exists(p) for p in SDRPLAY_API_DLLS)
RTL_RANGE_MHZ = (24.0, 1766.0)
FFT_N = 1024


def rtl_rate(sr):
    """RTL sample rate for a symbol rate, inside the stable RTL range (max 2.4 MS/s): 1500 kS (QO-100 WB beacon) runs
    at 1.6 samples/symbol, which leandvb decodes (self test: rx/selftest_s2.py --sr 1500000 --fs 2400000)."""
    return 2.4e6 if sr > 400e3 else 1.2e6 if sr > 150e3 else 1.024e6


def if_frequency(downlink_mhz, lnb_lo_mhz):
    """Frequency the RTL tunes to: the downlink minus the LNB local oscillator (0 = no LNB)."""
    if not lnb_lo_mhz or downlink_mhz <= lnb_lo_mhz:     # v0.26.0: below the LO = a direct frequency, not a DL
        return downlink_mhz
    return downlink_mhz - lnb_lo_mhz


def rx_downlink(freq_mhz, lnb_lo_mhz):
    """v0.26.0: a QO-100 uplink frequency (2400-2450) typed or synced in the RX field with an LNB = its downlink."""
    if lnb_lo_mhz and 2400.0 <= freq_mhz <= 2450.0:
        return round(freq_mhz + 8089.5, 6)
    return freq_mhz


def rrc_taps(sps, span=8, beta=0.35):
    t = (np.arange(span * sps + 1) - span * sps / 2) / sps
    h = np.empty_like(t)
    for k, x in enumerate(t):
        if abs(x) < 1e-9:
            h[k] = 1 - beta + 4 * beta / math.pi
        elif abs(abs(x) - 1 / (4 * beta)) < 1e-9:
            h[k] = beta / math.sqrt(2) * ((1 + 2 / math.pi) * math.sin(math.pi / (4 * beta))
                                          + (1 - 2 / math.pi) * math.cos(math.pi / (4 * beta)))
        else:
            h[k] = (math.sin(math.pi * x * (1 - beta)) + 4 * beta * x * math.cos(math.pi * x * (1 + beta))) / \
                   (math.pi * x * (1 - (4 * beta * x) ** 2))
    return h / math.sqrt(np.sum(h ** 2))


class SimSource:
    """QPSK at `sr` with `sps` samples per symbol, AWGN for `snr_db` (in the signal band) and an offset."""

    def __init__(self, sr=333000, sps=4, snr_db=15.0, offset_hz=3000.0, seed=1):
        self.sr, self.sps = sr, sps
        self.rate = sr * sps
        self.snr_db, self.offset_hz = snr_db, offset_hz
        self.rng = np.random.default_rng(seed)
        self.taps = rrc_taps(sps)
        self.tail = np.zeros(len(self.taps) - 1, complex)
        self.phase = 0.0

    def read(self, n):
        nsym = n // self.sps + 1
        sym = ((self.rng.integers(0, 2, nsym) * 2 - 1) + 1j * (self.rng.integers(0, 2, nsym) * 2 - 1)) / math.sqrt(2)
        up = np.zeros(nsym * self.sps, complex)
        up[::self.sps] = sym * math.sqrt(self.sps)
        y = np.convolve(np.concatenate([self.tail, up]), self.taps, mode="valid")
        self.tail = up[-(len(self.taps) - 1):]
        y = y[:n]
        noise_sigma = math.sqrt(10 ** (-self.snr_db / 10) / 2)          # S/N in the symbol bandwidth (1/sps of fs)
        y = y + (self.rng.normal(0, noise_sigma, n) + 1j * self.rng.normal(0, noise_sigma, n)) * math.sqrt(self.sps)
        k = np.arange(n)
        y *= np.exp(1j * (self.phase + 2 * math.pi * self.offset_hz / self.rate * k))
        self.phase = (self.phase + 2 * math.pi * self.offset_hz / self.rate * n) % (2 * math.pi)
        time.sleep(n / self.rate)                                       # real time
        return (y * 0.25).astype(np.complex64)

    def close(self):
        pass


class S2SimSource:
    """A real DVB-S2 signal without RF: a test pattern TS (ffmpeg testsrc, looped) through the TX encoder of this host
    (QPSK, normal frames), RRC 0.35 at `sps`, noise for Es/N0 and an offset, in real time."""

    def __init__(self, sr=333000, sps=4, fec="3/4", esn0_db=12.0, offset_hz=2000.0, seed=1):
        import os
        import subprocess
        import tempfile
        import dvbs2
        from tx_media import popen_flags
        self.sr, self.sps, self.rate = sr, sps, sr * sps
        self.esn0_db, self.offset_hz = esn0_db, offset_hz
        kbps = dvbs2.ts_rate(sr, fec) / 1000 * .95
        path = os.path.join(tempfile.gettempdir(), f"pdx_rx_sim_{sr}_{fec.replace('/', '')}.ts")
        if not os.path.exists(path):
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                            "testsrc=size=640x360:rate=25:duration=10", "-f", "lavfi", "-i", "sine=frequency=1000:duration=10",
                            "-c:v", "libx264", "-b:v", f"{int(kbps * .75)}k", "-g", "25", "-c:a", "mp2", "-b:a", "64k",
                            "-muxrate", f"{int(kbps)}k", "-f", "mpegts", path], check=True, **popen_flags())
        with open(path, "rb") as f:
            self.ts = f.read()
        self.enc = dvbs2.Encoder(fec, "normal", False)
        self.taps = rrc_taps(sps)
        self.tail = np.zeros(len(self.taps) - 1, complex)
        self.pending = np.zeros(0, np.complex64)
        self.rng = np.random.default_rng(seed)
        self.phase = 0.0
        self.t_next = None

    def _frame(self):
        if not self.enc.ready():
            self.enc.push(self.ts)
        i, q = self.enc.plframe(self.enc.bbframe())
        sym = (i + 1j * q) / math.sqrt(2)
        up = np.zeros(len(sym) * self.sps, complex)
        up[::self.sps] = sym
        y = np.convolve(np.concatenate([self.tail, up]), self.taps, mode="valid")
        self.tail = up[-(len(self.taps) - 1):]
        return y

    def read(self, n):
        while len(self.pending) < n:
            self.pending = np.concatenate([self.pending, self._frame()])
        y, self.pending = self.pending[:n], self.pending[n:]
        n0 = 10 ** (-self.esn0_db / 10)
        # samples have power 1/sps (Es = 1 per symbol): noise per dimension N0/(2 sps)
        y = y + (self.rng.normal(0, 1, n) + 1j * self.rng.normal(0, 1, n)) * math.sqrt(n0 / 2 / self.sps)
        k = np.arange(n)
        y = y * np.exp(1j * (self.phase + 2 * math.pi * self.offset_hz / self.rate * k))
        self.phase = (self.phase + 2 * math.pi * self.offset_hz / self.rate * n) % (2 * math.pi)
        now = time.time()                                               # real time
        self.t_next = now if self.t_next is None else self.t_next
        self.t_next += n / self.rate
        if self.t_next > now:
            time.sleep(self.t_next - now)
        return (y * 0.3).astype(np.complex64)

    def close(self):
        pass


RTL_BUSY = "RTL busy: another program (SDR#, DVBS GUI...) is using it, or it was not released yet"


def open_rtl(wait_s=3.0):
    """RtlSdr() with retries: right after an RX stop or a SCAN stop the previous handle may still be closing
    (Windows/WinUSB answers LIBUSB_ERROR_ACCESS meanwhile). After wait_s the error says the RTL is busy."""
    from rtlsdr import RtlSdr                                           # pyrtlsdr (+ pyrtlsdrlib on Windows)
    end = time.time() + wait_s
    while True:
        try:
            return RtlSdr()
        except Exception as e:
            busy = "ACCESS" in str(e) or "BUSY" in str(e).upper()
            if not busy:
                raise
            if time.time() >= end:
                try:
                    from i18n import T
                except Exception:
                    T = str
                raise IOError(T(RTL_BUSY) + f" — {e}")
            time.sleep(0.25)


class RtlSourceInProcess:
    # 21/12/2026: read with librtlsdr's asynchronous loop (16 USB transfers of 256 KB always queued). The synchronous
    # read_bytes() back to back lost ~1 % of the samples whenever Python was busy (GUI, analysis): beacon 1500 kS with
    # the same RTL and signal, recordings decoded offline: sync 77 TS packets/s and 26 frame-lock losses in 20 s,
    # async 1574 packets/s and none (tools/rtl_debug). ASYNC = False goes back to the old reading.
    ASYNC = True

    def __init__(self, freq_hz, rate, gain_db=30.0, ppm=0):
        self.sdr = open_rtl()
        self.sdr.sample_rate = rate
        if ppm:
            self.sdr.freq_correction = int(ppm)
        self.sdr.center_freq = freq_hz
        self.sdr.gain = "auto" if gain_db is None else gain_db
        self.rate = self.sdr.sample_rate
        # The RTL streams without pause: a thread reads raw bytes back to back (read_samples() with work in between
        # lost 18 % of the samples -> leandvb framed but gave no TS). The buffer keeps at most ~2 s (old data dropped).
        self.lock = threading.Condition()
        self.chunks, self.have, self.lost = [], 0, 0
        self.max_bytes = int(self.rate * 2 * 2)
        self.error, self.running = "", True
        self.async_read = self.ASYNC
        self.thread = threading.Thread(target=self._reader_async if self.async_read else self._reader, daemon=True)
        self.thread.start()

    def _push(self, data):
        with self.lock:
            self.chunks.append(data)
            self.have += len(data)
            while self.have > self.max_bytes and len(self.chunks) > 1:
                old = self.chunks.pop(0)
                self.have -= len(old)
                self.lost += len(old) // 2
            self.lock.notify_all()

    def _reader_async(self):
        """rtlsdr_read_async with an own ctypes prototype (pyrtlsdr's read_bytes_async: access violation on Windows)."""
        import ctypes
        try:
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
                self._push(ctypes.string_at(buf, n))

            self._cb = cb_t(cb)                                         # kept alive while librtlsdr calls it
            librtlsdr.rtlsdr_reset_buffer(self.sdr.dev_p)
            r = read_async(self._dev, self._cb, None, 16, 262144)
            if r != 0 and self.running:
                self.error = f"RTL read error ({r})"
        except Exception as e:
            self.error = str(e) or "RTL read error"
        with self.lock:
            self.running = False
            self.lock.notify_all()

    def _reader(self):
        size = 262144 * 2
        while self.running:
            try:
                data = bytes(self.sdr.read_bytes(size))
            except Exception as e:                                       # unplugged
                self.error = str(e) or "RTL read error"
                break
            with self.lock:
                self.chunks.append(data)
                self.have += len(data)
                while self.have > self.max_bytes and len(self.chunks) > 1:
                    old = self.chunks.pop(0)
                    self.have -= len(old)
                    self.lost += len(old) // 2
                self.lock.notify_all()
        with self.lock:
            self.running = False
            self.lock.notify_all()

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
            # rtlsdr_close while rtlsdr_read_async is still running = access violation: cancel and wait for it
            t_end = time.time() + 8
            while self.thread.is_alive() and time.time() < t_end:
                if getattr(self, "_cancel", None):
                    try:
                        self._cancel(self._dev)
                    except Exception:
                        pass
                self.thread.join(0.5)
            if self.thread.is_alive():
                return                                                  # never close under a running read
        else:
            self.thread.join(2)
        try:
            self.sdr.close()
        except Exception:
            pass


class RtlSource:
    """RTL-SDR read by a helper process (rtl_pipe.py: librtlsdr asynchronous loop, raw u8 on a pipe).
    21/12/2026: rtlsdr_close() crashed twice in the GUI process (access violation at a retune): the GUI vanished and
    its dead process kept the RTL busy ("RTL busy ... LIBUSB_ERROR_ACCESS"). In a helper, a crash ends only the
    helper and Windows frees the RTL when it exits. Same interface as before: rate, read(n), lost, error, close()."""

    START_S = 8.0

    def __init__(self, freq_hz, rate, gain_db=30.0, ppm=0):
        import subprocess
        import sys
        from pathlib import Path
        args = [sys.executable, "-u", "-B", str(Path(__file__).with_name("rtl_pipe.py")), "--freq", f"{freq_hz:.0f}",
                "--rate", f"{rate:.0f}", "--gain", "auto" if gain_db is None else f"{gain_db:g}", "--ppm", str(int(ppm))]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        import os
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     bufsize=0, creationflags=flags, env=env)
        self.lock = threading.Condition()
        self.chunks, self.have, self.lost = [], 0, 0
        self.error, self.running = "", True
        self.ready = threading.Event()
        self.rate = float(rate)
        threading.Thread(target=self._status, daemon=True).start()
        if not self.ready.wait(self.START_S) or self.error:
            msg = self.error or "RTL helper did not start"
            self.close()
            raise IOError(msg)
        self.max_bytes = int(self.rate * 2 * 2)
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()

    def _status(self):
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("OK"):
                for kv in line.split()[1:]:
                    k, _, v = kv.partition("=")
                    if k == "rate":
                        self.rate = float(v)
                self.ready.set()
            elif line.startswith("ERR"):
                self.error = line[4:]
                self.ready.set()
            elif line.startswith("LOST"):
                self.lost = int(line.split()[1]) // 2
        if not self.ready.is_set():
            self.error = self.error or "RTL helper ended"
            self.ready.set()
        with self.lock:
            self.running = False
            if not self.error:
                self.error = "RTL helper ended"
            self.lock.notify_all()

    def _reader(self):
        out = self.proc.stdout
        while self.running:
            b = out.read(65536)
            if not b:
                break
            with self.lock:
                self.chunks.append(b)
                self.have += len(b)
                while self.have > self.max_bytes and len(self.chunks) > 1:
                    old = self.chunks.pop(0)
                    self.have -= len(old)
                    self.lost += len(old) // 2
                self.lock.notify_all()
        with self.lock:
            self.running = False
            self.lock.notify_all()

    read = RtlSourceInProcess.read

    def close(self):
        self.running = False
        p = self.proc
        try:
            p.stdin.close()                                  # the helper cancels the USB loop and exits
        except Exception:
            pass
        try:
            p.wait(2.0)
        except Exception:
            p.kill()
            try:
                p.wait(2.0)
            except Exception:
                pass
        for f in (p.stdout, p.stderr):
            try:
                f.close()
            except Exception:
                pass


class SoapySource:
    """Any SoapySDR device (SDRplay RSP: driver=sdrplay, SDRplay API 3.x + SoapySDRPlay3): read(n) -> complex64."""

    def __init__(self, freq_hz, rate, gain_db=None, args="driver=sdrplay"):
        try:
            import SoapySDR
        except ImportError:
            try:
                from i18n import T
            except Exception:
                T = str
            raise ValueError(T(SDRPLAY_NEEDS_API))
        from SoapySDR import SOAPY_SDR_RX, SOAPY_SDR_CF32
        self.S, self.RX = SoapySDR, SOAPY_SDR_RX
        found = SoapySDR.Device.enumerate(args)
        if not found:
            raise ValueError("SDRplay: no device (" + args + ")")
        self.dev = SoapySDR.Device(found[0])
        self.dev.setSampleRate(SOAPY_SDR_RX, 0, rate)
        self.dev.setFrequency(SOAPY_SDR_RX, 0, freq_hz)
        if gain_db is None:
            self.dev.setGainMode(SOAPY_SDR_RX, 0, True)
        else:
            self.dev.setGainMode(SOAPY_SDR_RX, 0, False)
            self.dev.setGain(SOAPY_SDR_RX, 0, float(gain_db))
        self.rate = self.dev.getSampleRate(SOAPY_SDR_RX, 0)
        self.stream = self.dev.setupStream(SOAPY_SDR_RX, SOAPY_SDR_CF32)
        self.dev.activateStream(self.stream)
        self.lock = threading.Condition()
        self.chunks, self.have, self.lost = [], 0, 0
        self.error, self.running = "", True
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()

    def _reader(self):
        buf = np.empty(65536, np.complex64)
        while self.running:
            r = self.dev.readStream(self.stream, [buf], len(buf), timeoutUs=1000000)
            if r.ret < 0:
                if r.ret == -4:                                         # overflow: samples lost, go on
                    self.lost += 1
                    continue
                if r.ret == -1:                                         # timeout
                    continue
                self.error = f"SoapySDR error {r.ret}"
                break
            with self.lock:
                self.chunks.append(buf[:r.ret].copy())
                self.have += r.ret
                while self.have > self.rate * 2 and len(self.chunks) > 1:
                    self.have -= len(self.chunks.pop(0))
                self.lock.notify_all()
        with self.lock:
            self.running = False
            self.lock.notify_all()

    def read(self, n):
        n = int(n)
        with self.lock:
            while self.have < n:
                if not self.running:
                    raise IOError(self.error or "SDRplay stopped")
                self.lock.wait(1.0)
            x = np.concatenate(self.chunks)
            out, rest = x[:n], x[n:]
            self.chunks, self.have = ([rest] if len(rest) else []), len(rest)
        return out

    def close(self):
        self.running = False
        self.thread.join(2)
        try:
            self.dev.deactivateStream(self.stream)
            self.dev.closeStream(self.stream)
        except Exception:
            pass


EDGE_CUT = 0.10            # each edge of the receiver band not shown nor used for the noise: filter roll-off


def analyse(x, sr, rate, avg=None, alpha=0.3):
    """Spectrum (dB, FFT_N bins centred), IQ RAW points (-1..1), level dBFS and a rough S/N in the signal band."""
    n = len(x) // FFT_N * FFT_N
    seg = x[:n].reshape(-1, FFT_N) * np.hanning(FFT_N)
    p = np.mean(np.abs(np.fft.fft(seg, axis=1)) ** 2, axis=0)
    p = np.fft.fftshift(p) / FFT_N ** 2 + 1e-20
    avg = p if avg is None or len(avg) != len(p) else (1 - alpha) * avg + alpha * p
    db = 10 * np.log10(avg)
    half = min(FFT_N // 2 - 1, int(sr * 1.35 / 2 / rate * FFT_N))     # occupied band around the centre
    c = FFT_N // 2
    inband = avg[c - half:c + half + 1] if half > 0 else avg[c:c + 1]
    edge = int(FFT_N * EDGE_CUT)                                     # noise only from the flat part of the band
    out = np.concatenate([avg[edge:max(edge + 1, c - half - 2)], avg[c + half + 2:FFT_N - edge]])
    noise = float(np.median(out)) if len(out) else float(np.median(avg))
    snr = 10 * math.log10(max(float(np.mean(inband)) / noise - 1, 1e-3))
    level = 10 * math.log10(float(np.mean(np.abs(x) ** 2)) + 1e-20)
    step = max(1, len(x) // 600)
    pts = x[::step][:600]
    scale = float(np.percentile(np.abs(pts), 99)) or 1.0
    pts = pts / (scale * 1.1)
    return avg, db, [(float(v.real), float(v.imag)) for v in pts], level, snr


class RxEngine(threading.Thread):
    """Reads blocks from a source and keeps the latest analysis for the GUI (poll `snapshot()`)."""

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
                avg, db, pts, level, snr = analyse(x, self.sr, self.src.rate, avg)
                with self.lock:
                    self.latest = {"db": db, "iq": pts, "level": level, "snr": snr, "rate": self.src.rate, "t": time.time()}
        except Exception as e:                                           # device unplugged, driver missing...
            self.error = f"{type(e).__name__}: {e}"
        finally:
            self.src.close()

    def snapshot(self):
        with self.lock:
            return self.latest

    def stop(self, wait_s=0.0):
        """wait_s > 0: also wait for the source to be closed (the RTL can then be opened again at once)."""
        self.stop_ev.set()
        if wait_s > 0 and self.is_alive() and threading.current_thread() is not self:
            self.join(wait_s)


class HackrfSource(RtlSource):
    """HackRF One read by a helper process (hackrf_rx_pipe.py: libhackrf asynchronous RX, int8 I/Q on a pipe).
    Same interface as RtlSource: rate, read(n), lost, error, close(). Receive only."""

    def __init__(self, freq_hz, rate, lna_db=24, vga_db=20, amp=False):
        import os
        import subprocess
        import sys
        from pathlib import Path
        args = [sys.executable, "-u", "-B", str(Path(__file__).with_name("hackrf_rx_pipe.py")), "--freq", f"{freq_hz:.0f}",
                "--rate", f"{rate:.0f}", "--lna", str(int(lna_db)), "--vga", str(int(vga_db))] + (["--amp"] if amp else [])
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     bufsize=0, creationflags=flags, env=env)
        self.lock = threading.Condition()
        self.chunks, self.have, self.lost = [], 0, 0
        self.error, self.running = "", True
        self.ready = threading.Event()
        self.rate = float(rate)
        threading.Thread(target=self._status, daemon=True).start()
        if not self.ready.wait(self.START_S) or self.error:
            msg = self.error or "HackRF helper did not start"
            self.close()
            raise IOError(msg)
        self.max_bytes = int(self.rate * 2 * 2)
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()

    def read(self, n):
        need = int(n) * 2
        with self.lock:
            while self.have < need:
                if not self.running:
                    raise IOError(self.error or "HackRF stopped")
                self.lock.wait(1.0)
            raw = b"".join(self.chunks)
            out, rest = raw[:need], raw[need:]
            self.chunks, self.have = ([rest] if rest else []), len(rest)
        v = np.frombuffer(out, np.int8).astype(np.float32) / 128.0
        return (v[0::2] + 1j * v[1::2]).astype(np.complex64)
