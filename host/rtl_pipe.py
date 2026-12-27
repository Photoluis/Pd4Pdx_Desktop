# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 IZ7PDX
"""RTL-SDR reader in its own process: raw u8 I/Q on stdout, status lines on stderr, stops when stdin closes.

Why a process (21/12/2026): rtlsdr_close() of the Windows librtlsdr crashed twice in the GUI process after an
asynchronous read (access violation writing 0x24, in a retune): the whole GUI died and the dead process kept the
RTL busy. Here a crash only ends this helper; Windows closes its USB handle and the RTL is free again.
The reading is librtlsdr's asynchronous loop (16 transfers of 256 KB always queued: no samples lost while the
consumer is busy), with an own ctypes prototype (pyrtlsdr's read_bytes_async crashes on Windows).

stderr: "OK rate=<Hz> gain=<dB>" once the RTL streams, "LOST <bytes>" when the pipe could not keep up (data dropped
here, never blocking the USB loop), "ERR <message>" on failure.

v0.46.0: a separate program under GPL-2.0-or-later with rtlsdr_lib.py (own ctypes binding to librtlsdr, GPL-2.0-or-
later): Pd4Pdx Desktop (PolyForm Noncommercial) never loads librtlsdr, it only reads this program's pipe. Nothing of
Pd4Pdx Desktop is imported here. --mode sweep (the RTL panorama): stdin lines "M <Hz> <settle bytes> <bytes>" ->
the RTL is tuned, settle bytes are read and dropped, then <bytes> are written on stdout; EOF ends."""
import argparse
import ctypes
import os
import queue
import sys
import threading

QUEUE_S = 2.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--freq", type=float, required=True)
    ap.add_argument("--rate", type=float, required=True)
    ap.add_argument("--gain", default="auto")
    ap.add_argument("--ppm", type=int, default=0)
    ap.add_argument("--mode", default="stream", choices=("stream", "sweep"))
    a = ap.parse_args()
    err = sys.stderr
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from rtlsdr_lib import Rtl
        sdr = Rtl()
        rate = sdr.set_rate(a.rate)
        sdr.set_ppm(a.ppm)
        sdr.set_freq(a.freq)
        gain = sdr.set_gain("auto" if a.gain == "auto" else float(a.gain))
    except Exception as e:
        err.write(f"ERR {e}\n")
        err.flush()
        os._exit(2)

    if a.mode == "sweep":
        sweep(sdr, rate, gain, err)

    q = queue.Queue()
    limit = int(rate * 2 * QUEUE_S)
    state = {"queued": 0, "lost": 0, "stop": False}
    lock = threading.Lock()

    def cb(buf, n):
        if state["stop"]:
            sdr.cancel()
            return
        with lock:
            if state["queued"] + n > limit:                  # consumer too slow: drop here, never block the USB loop
                state["lost"] += n
                return
            state["queued"] += n
        q.put(ctypes.string_at(buf, n))

    def writer():
        out = sys.stdout.buffer
        reported = 0
        while True:
            b = q.get()
            if b is None:
                return
            with lock:
                state["queued"] -= len(b)
                lost = state["lost"]
            try:
                out.write(b)
                out.flush()
            except OSError:                                  # the GUI closed the pipe
                state["stop"] = True
                return
            if lost != reported:
                err.write(f"LOST {lost}\n")
                err.flush()
                reported = lost

    def watch_stdin():
        try:
            sys.stdin.buffer.read()                          # returns when the GUI closes stdin (or dies)
        except Exception:
            pass
        state["stop"] = True
        sdr.cancel()

    threading.Thread(target=writer, daemon=True).start()
    threading.Thread(target=watch_stdin, daemon=True).start()
    sdr.reset()
    err.write(f"OK rate={rate:.0f} gain={gain}\n")
    err.flush()
    r = sdr.read_async(cb, 16, 262144)
    if r != 0 and not state["stop"]:
        err.write(f"ERR RTL read error ({r})\n")
        err.flush()
    q.put(None)
    try:
        sdr.close()
    except Exception:
        pass
    os._exit(0)                                              # no interpreter shutdown with C threads around


def sweep(sdr, rate, gain, err):
    """Request / answer: tune, drop the settle bytes, send the measurement bytes."""
    sdr.reset()
    err.write(f"OK rate={rate:.0f} gain={gain}\n")
    err.flush()
    out = sys.stdout.buffer
    try:
        for line in sys.stdin:
            parts = line.split()
            if len(parts) != 4 or parts[0] != "M":
                continue
            sdr.set_freq(float(parts[1]))
            sdr.read(int(parts[2]))
            data = sdr.read(int(parts[3]))
            out.write(data)
            out.flush()
    except Exception as e:                               # pipe closed by the GUI, or an RTL error
        err.write(f"ERR {e}\n")
        err.flush()
    try:
        sdr.close()
    except Exception:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
