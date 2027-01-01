"""HackRF One (Great Scott Gadgets): presence on the USB, narrow-mode TX (CW, SSTV, SSDV) and DATV TX (HackrfTx).

The device is driven by a helper process (hackrf_pipe.py) that gets interleaved int8 IQ on its stdin: libhackrf runs
outside the GUI. Range 1-6000 MHz; TX gain = IF VGA 0..47 dB + RF amplifier (~+11 dB, off by default).
On Windows the HackRF needs the WinUSB driver (installer, or Zadig) and libhackrf.dll + libusb-1.0.dll in
sdr/hackrf (from MSYS2 mingw-w64-ucrt-x86_64-hackrf). An IQ file ('file:PATH', complex64) replaces the device in tests.
The transmission runs only when the user presses TX or TUNE."""
import math
import os
import subprocess
import sys
import threading
import time

import numpy as np

import sdr_tx
import tx_limit
import win_job
win_job.kill_children_on_exit()       # the helper (and its TX) ends with this process

USB_ID = "VID_1D50&PID_6089"
RANGE_MHZ = (1.0, 6000.0)
VGA_MAX = 47
SCALE = 127 / (sdr_tx.AMPLITUDE * 1.05)          # sdr_tx amplitudes (<= AMPLITUDE) -> int8 without clipping
HERE = os.path.dirname(os.path.abspath(__file__))
DLL_DIR = os.path.join(HERE, "..", "sdr", "hackrf")


def library_found():
    if os.name != "nt":
        return True
    return any(os.path.exists(os.path.join(d, "libhackrf.dll")) for d in (DLL_DIR, r"C:\msys64\ucrt64\bin"))


def present(ids=None):
    import device_tiles
    ids = device_tiles.present_usb_ids() if ids is None else ids
    return any(USB_ID in i for i in ids)


def to_int8(iq):
    """complex IQ (amplitude <= sdr_tx.AMPLITUDE) -> interleaved int8 bytes."""
    out = np.empty(2 * len(iq), np.float32)
    out[0::2], out[1::2] = iq.real * SCALE, iq.imag * SCALE
    return np.clip(np.round(out), -127, 127).astype(np.int8).tobytes()


def gain_split(level_db):
    """Level 0..-47 dB below the maximum (amp off) -> VGA dB."""
    return int(max(0, min(VGA_MAX, math.floor(VGA_MAX + tx_limit.cap(level_db) + 0.5))))


class HackrfSender(threading.Thread):
    """Sends an IQ source (sdr_tx.ToneIq, sdr_cw.CwIq) on the HackRF; uri 'file:PATH' = IQ file, no RF.
    Interface as sdr_tx.PlutoSender: running, error, sent_s, stop()."""

    def __init__(self, tones, dial_mhz, level_db, amp=False, uri="hackrf", log=print):
        super().__init__(daemon=True)
        self.tones, self.dial, self.vga, self.amp, self.uri, self.log = (tones, dial_mhz, gain_split(level_db),
                                                                        bool(amp), uri, log)
        self.running = True
        self.error = ""
        self.sent_s = 0.0
        self.proc = None
        self.lines = []

    def _status(self):
        for raw in self.proc.stderr:
            line = raw.decode(errors="replace").strip()
            self.lines.append(line)
            if line.startswith("ERR"):
                self.error = self.error or line[4:]
            elif line.startswith("OK"):
                self.log("HackRF " + line[3:])
            elif line.startswith("UNDERRUN"):
                self.log("HackRF " + line.lower())

    def run(self):
        import converters
        import harmonic as H
        try:
            lo, h = converters.tx_plan(self.dial)         # v0.56.0: 3 cm = f / 3 with cube-root samples; v0.76.0: IF
        except ValueError as e:
            self.error, self.running = str(e), False
            return
        root = H.Root(h) if h > 1 else None
        f_lo = ((self.dial - lo) * 1e6 - sdr_tx.LO_OFFSET) / h
        if lo:
            self.log(f"CONVERTER: SDR at {self.dial - lo:.6f} MHz + LO {lo:.6f} = {self.dial:.6f} MHz")
        n = int(sdr_tx.RATE * sdr_tx.BLOCK_S)
        nxt = (lambda k: root.run(self.tones.next(k))) if root else self.tones.next
        try:
            if not RANGE_MHZ[0] <= (self.dial - lo) / h <= RANGE_MHZ[1]:
                raise ValueError(f"HackRF: {self.dial:.3f} MHz outside 1..6000 MHz")
            file_out = self.uri.startswith("file:")
            self.log(f"HACKRF TX {self.dial:.6f} MHz (LO {f_lo / 1e6:.6f}), VGA {self.vga} dB, "
                     f"RF amp {'ON' if self.amp else 'off'}" + (" — IQ file, no RF" if file_out else ""))
            if file_out:
                with open(self.uri[5:], "wb") as f:
                    while self.running and not self.tones.done():
                        f.write(nxt(n).astype(np.complex64).tobytes())
                        self.sent_s = self.tones.pos / sdr_tx.RATE
                return
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.proc = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "hackrf_pipe.py"), str(int(f_lo)),
                                          str(int(sdr_tx.RATE)), str(self.vga), "1" if self.amp else "0"],
                                         stdin=subprocess.PIPE, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                         creationflags=flags)
            threading.Thread(target=self._status, daemon=True).start()
            while self.running and not self.tones.done() and not self.error:
                self.proc.stdin.write(to_int8(nxt(n)))
                self.sent_s = self.tones.pos / sdr_tx.RATE
                if self.proc.poll() is not None:
                    self.error = self.error or "HackRF helper ended"
                    break
        except Exception as e:
            self.error = self.error or f"{type(e).__name__}: {e}"
        finally:
            if self.proc is not None:
                try:
                    self.proc.stdin.close()               # the helper sends what is queued, then stops and closes
                except Exception:
                    pass
                try:
                    self.proc.wait(timeout=4)
                except Exception:
                    self.proc.kill()
                time.sleep(0.05)
            self.running = False
            self.log("HACKRF TX END" + (f" ({self.error})" if self.error else ""))

    def stop(self):
        self.running = False
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.stdin.close()
            except Exception:
                pass
        self.join(timeout=5)
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()


class HackrfTx:
    """DVB-S/S2 IQ to the HackRF, same interface as pluto.PlutoTx (used by pluto.transmit for tx_dvbs.py --hackrf).
    write(complex samples) blocks at the pace of the DAC (back-pressure of the helper's stdin); uri 'file:PATH' =
    complex64 IQ to a file, no RF. Level: gain_db 0 .. -47 dB below the maximum (TX VGA), + RF amp if `amp`.
    The level is set at the start (the helper has no live control): set_gain only records it.
    The HackRF has a carrier leak at the LO, here in the middle of the DATV channel (as any zero-IF transmitter)."""
    NAME = "HACKRF"
    PEAK = 127 / 1.5                          # shaper peaks 1.02 (integer sps) .. 1.43 (FracShaper, 1000 kS): no clipping

    def __init__(self, freq_hz, rate, gain_db=-20.0, uri="hackrf", amp=False, log=print):
        self.rate, self.file, self.proc = rate, None, None
        self.block = 1 << 16
        self.pending = np.zeros(0, np.complex64)
        self.sent = 0
        self.gain_db = max(-float(VGA_MAX), min(0.0, tx_limit.cap(gain_db)))
        self.error = ""
        if not RANGE_MHZ[0] * 1e6 <= freq_hz <= RANGE_MHZ[1] * 1e6:
            raise ValueError(f"HackRF: {freq_hz / 1e6:.3f} MHz outside 1..6000 MHz")
        if uri.startswith("file:"):
            self.file = open(uri[5:], "wb")
            return
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "hackrf_pipe.py"), str(int(freq_hz)),
                                      str(int(rate)), str(gain_split(self.gain_db)), "1" if amp else "0"],
                                     stdin=subprocess.PIPE, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     creationflags=flags)
        self.log = log

        def status():
            for raw in self.proc.stderr:
                line = raw.decode(errors="replace").strip()
                if line.startswith("ERR"):
                    self.error = self.error or line[4:]
                elif line.startswith(("OK", "UNDERRUN")):
                    self.log("  HackRF " + line.lower() if line.startswith("UNDERRUN") else "  HackRF " + line[3:])
        threading.Thread(target=status, daemon=True).start()

    def set_gain(self, gain_db):
        self.gain_db = max(-float(VGA_MAX), min(0.0, tx_limit.cap(gain_db)))
        return self.gain_db

    def foreign_change(self):
        """Why the TX cannot go on (helper error or ended), None = all well."""
        if self.proc is None:
            return None
        if self.error:
            return self.error
        if self.proc.poll() is not None:
            return "HackRF helper ended"
        return None

    def write(self, x):
        if getattr(self, "root", None) is not None:      # v0.56.0: 3 cm on the 3rd harmonic (harmonic.py)
            x = self.root.run(x)
        self.pending = np.concatenate([self.pending, x]) if len(self.pending) else x
        while len(self.pending) >= self.block:
            blk, self.pending = self.pending[:self.block], self.pending[self.block:]
            if self.file:
                self.file.write(blk.astype(np.complex64).tobytes())
            else:
                v = np.empty(2 * len(blk), np.float32)
                v[0::2], v[1::2] = blk.real * self.PEAK, blk.imag * self.PEAK
                try:
                    self.proc.stdin.write(np.clip(np.round(v), -127, 127).astype(np.int8).tobytes())
                except (OSError, ValueError):
                    self.error = self.error or "HackRF helper closed the stream"
                    return
            self.sent += len(blk)

    def close(self):
        """End: the helper sends what is queued, switches the RF amp off and closes the HackRF."""
        if self.file:
            self.file.close()
            self.file = None
            return
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=4)
        except Exception:
            self.proc.kill()
        self.proc = None
