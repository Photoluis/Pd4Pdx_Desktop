"""HackRF One (Great Scott Gadgets): presence on the USB and narrow-mode TX (CW, later SSTV/SSDV).

The device is driven by a helper process (hackrf_pipe.py) that gets interleaved int8 IQ on its stdin: libhackrf runs
outside the GUI. Range 1-6000 MHz; TX gain = IF VGA 0..47 dB + RF amplifier (~+11 dB, off by default).
On Windows the HackRF needs the WinUSB driver (installer, or Zadig) and libhackrf.dll + libusb-1.0.dll in
sdr/hackrf (from MSYS2 mingw-w64-ucrt-x86_64-hackrf). An IQ file ('file:PATH', complex64) replaces the device in tests.
The transmission runs only when the user presses TX or TUNE."""
import os
import subprocess
import sys
import threading
import time

import numpy as np

import sdr_tx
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
    return int(max(0, min(VGA_MAX, round(VGA_MAX + float(level_db)))))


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
        f_lo = self.dial * 1e6 - sdr_tx.LO_OFFSET
        n = int(sdr_tx.RATE * sdr_tx.BLOCK_S)
        try:
            if not RANGE_MHZ[0] <= self.dial <= RANGE_MHZ[1]:
                raise ValueError(f"HackRF: {self.dial:.3f} MHz outside 1..6000 MHz")
            file_out = self.uri.startswith("file:")
            self.log(f"HACKRF TX {self.dial:.6f} MHz (LO {f_lo / 1e6:.6f}), VGA {self.vga} dB, "
                     f"RF amp {'ON' if self.amp else 'off'}" + (" — IQ file, no RF" if file_out else ""))
            if file_out:
                with open(self.uri[5:], "wb") as f:
                    while self.running and not self.tones.done():
                        f.write(self.tones.next(n).tobytes())
                        self.sent_s = self.tones.pos / sdr_tx.RATE
                return
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.proc = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "hackrf_pipe.py"), str(int(f_lo)),
                                          str(int(sdr_tx.RATE)), str(self.vga), "1" if self.amp else "0"],
                                         stdin=subprocess.PIPE, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                         creationflags=flags)
            threading.Thread(target=self._status, daemon=True).start()
            while self.running and not self.tones.done() and not self.error:
                self.proc.stdin.write(to_int8(self.tones.next(n)))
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
