"""Spectrum of the signal being transmitted, sent to the GUI (TX spectrum next to the TX PROGRAM monitor, 12/12).

ESP32 boards: the RF is made by the firmware from the symbols the host sends, with RRC 0.35 shaping; the spectrum is
computed here from those same symbols with the same shaping (an exact copy of the modulation; the RF impairments of
the board, phase noise, spurs, are not in it). ADALM-Pluto: computed from the very IQ samples sent to the DAC.

The real-time TX loops only hand over a small piece every ~0.3 s (feed_bytes / feed_iq, no work): a thread does the
FFT and sends one UDP datagram (JSON) to the GUI."""
import json
import queue
import socket
import threading
import time

import numpy as np

NFFT = 512
PERIOD_S = 0.3


class SpectrumSender(threading.Thread):
    def __init__(self, addr, freq_mhz, sr, mod="qpsk", fec="3/4", kind="symbols", level_db=0.0):
        super().__init__(daemon=True)
        host, port = addr.rsplit(":", 1) if isinstance(addr, str) else addr
        self.addr = (host, int(port))
        self.freq, self.sr, self.mod, self.fec, self.kind = float(freq_mhz), int(sr), mod, fec, kind
        self.level_db = float(level_db)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.q = queue.Queue(maxsize=2)
        self.t_last = 0.0
        self.acc = bytearray()               # small USB writes (C5: tens of bytes) collected up to 8 KB
        self.avg = None
        self.running = True
        self.start()

    # --- called from the TX loops (cheap) --------------------------------------------------------------------
    def due(self):
        return time.time() - self.t_last >= PERIOD_S

    def feed_bytes(self, data):
        """Symbol bytes as sent to the ESP32 (the format of the host encoders). The boards often take only a few
        tens of bytes per write: the pieces are collected (only when a spectrum is due) up to 8 KB."""
        if not self.due():
            return
        self.acc += data[:8192 - len(self.acc)]
        if len(self.acc) >= 8192:
            self.t_last = time.time()
            self._put(("bytes", bytes(self.acc)))
            self.acc = bytearray()

    def feed_iq(self, x, fs):
        """Complex samples as sent to the Pluto DAC (fs = DAC sample rate)."""
        if self.due() and len(x) >= NFFT * 8:
            self.t_last = time.time()
            self._put(("iq", np.array(x[:NFFT * 64], np.complex64), float(fs)))

    def set_level(self, level_db):
        self.level_db = float(level_db)

    def _put(self, item):
        try:
            self.q.put_nowait(item)
        except queue.Full:
            pass

    # --- thread ------------------------------------------------------------------------------------------------
    def run(self):
        while self.running:
            try:
                item = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                if item[0] == "bytes":
                    x, fs = self.shape(item[1])
                else:
                    x, fs = item[1], item[2]
                db = spectrum_db(x, self.avg)
                if db is None:
                    continue
                self.avg = db
                msg = {"f": self.freq, "sr": self.sr, "fs": fs, "kind": self.kind, "level": self.level_db,
                       "db": [round(float(v), 1) for v in db]}
                self.sock.sendto(json.dumps(msg).encode("ascii"), self.addr)
            except Exception:                    # never disturb the transmission
                pass

    def shape(self, data):
        import pluto                             # symbol mapping and RRC shaper of the Pluto TX (same modulation)
        sym = pluto.symbols(data, self.mod, self.fec)
        return pluto.Shaper(4).run(sym), self.sr * 4.0

    def stop(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass


def preview_db(sr, mod="qpsk", fec="3/4"):
    """Spectrum of the configured signal with random symbols (TX spectrum while the PTT is off): (db, fs)."""
    import pluto
    data = np.random.default_rng(7).integers(0, 256, 16384, dtype=np.uint8).tobytes()
    try:
        sym = pluto.symbols(data, mod, fec)
    except Exception:
        sym = pluto.symbols(data, "qpsk", "3/4")
    x = pluto.Shaper(4).run(sym)
    return spectrum_db(x), sr * 4.0


def spectrum_db(x, prev=None):
    """Averaged power spectrum (dB, peak at 0), NFFT bins over the sample rate, smoothed with the previous one."""
    n = len(x) // NFFT
    if n < 2:
        return None
    seg = np.asarray(x[:n * NFFT]).reshape(n, NFFT) * np.hanning(NFFT)
    p = np.fft.fftshift((np.abs(np.fft.fft(seg, axis=1)) ** 2).mean(0))
    db = 10 * np.log10(p / max(p.max(), 1e-30) + 1e-12)
    if prev is not None and len(prev) == len(db):
        db = 10 * np.log10(0.6 * 10 ** (prev / 10) + 0.4 * 10 ** (db / 10))
        db -= db.max()
    return np.maximum(db, -70.0)
