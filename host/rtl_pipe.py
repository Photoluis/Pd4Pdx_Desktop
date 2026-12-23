"""RTL-SDR reader in its own process: raw u8 I/Q on stdout, status lines on stderr, stops when stdin closes.

Why a process (21/12/2026): rtlsdr_close() of the Windows librtlsdr crashed twice in the GUI process after an
asynchronous read (access violation writing 0x24, in a retune): the whole GUI died and the dead process kept the
RTL busy. Here a crash only ends this helper; Windows closes its USB handle and the RTL is free again.
The reading is librtlsdr's asynchronous loop (16 transfers of 256 KB always queued: no samples lost while the
consumer is busy), with an own ctypes prototype (pyrtlsdr's read_bytes_async crashes on Windows).

stderr: "OK rate=<Hz> gain=<dB>" once the RTL streams, "LOST <bytes>" when the pipe could not keep up (data dropped
here, never blocking the USB loop), "ERR <message>" on failure."""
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
    a = ap.parse_args()
    err = sys.stderr
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from rx_iq import open_rtl
        sdr = open_rtl()
        sdr.sample_rate = a.rate
        if a.ppm:
            sdr.freq_correction = a.ppm
        sdr.center_freq = a.freq
        sdr.gain = "auto" if a.gain == "auto" else float(a.gain)
        from rtlsdr.librtlsdr import librtlsdr
        cb_t = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint32, ctypes.c_void_p)
        read_async = librtlsdr["rtlsdr_read_async"]
        read_async.restype = ctypes.c_int
        read_async.argtypes = [ctypes.c_void_p, cb_t, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        cancel = librtlsdr["rtlsdr_cancel_async"]
        cancel.restype = ctypes.c_int
        cancel.argtypes = [ctypes.c_void_p]
        dev = ctypes.cast(sdr.dev_p, ctypes.c_void_p)
        rate = sdr.sample_rate
        gain = "auto" if a.gain == "auto" else sdr.gain
    except Exception as e:
        err.write(f"ERR {e}\n")
        err.flush()
        os._exit(2)

    q = queue.Queue()
    limit = int(rate * 2 * QUEUE_S)
    state = {"queued": 0, "lost": 0, "stop": False}
    lock = threading.Lock()

    def cb(buf, n, _ctx):
        if state["stop"]:
            cancel(dev)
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
        cancel(dev)

    threading.Thread(target=writer, daemon=True).start()
    threading.Thread(target=watch_stdin, daemon=True).start()
    keep = cb_t(cb)
    librtlsdr.rtlsdr_reset_buffer(sdr.dev_p)
    err.write(f"OK rate={rate:.0f} gain={gain}\n")
    err.flush()
    r = read_async(dev, keep, None, 16, 262144)
    if r != 0 and not state["stop"]:
        err.write(f"ERR RTL read error ({r})\n")
        err.flush()
    q.put(None)
    try:
        sdr.close()
    except Exception:
        pass
    os._exit(0)                                              # no interpreter shutdown with C threads around


if __name__ == "__main__":
    main()
