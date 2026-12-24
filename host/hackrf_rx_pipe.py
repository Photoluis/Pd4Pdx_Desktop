"""HackRF One RX helper process: libhackrf asynchronous RX -> interleaved int8 IQ on stdout; stops when stdin closes.

    python hackrf_rx_pipe.py --freq HZ --rate HZ [--lna DB] [--vga DB] [--amp]

As rtl_pipe.py for the RTL: a crash in libusb/libhackrf ends only this process and Windows frees the device.
stderr: "OK rate=<Hz> board=<id> fw=<version>" once streaming, "LOST <bytes>" when the pipe could not keep up (data
dropped here, never blocking the USB callback), "ERR <text>" on failure. Receive only: the HackRF never transmits here
(hackrf_start_rx; TX amp and TX path are not touched, the RF amp is the RX preamplifier when --amp)."""
import argparse
import ctypes as C
import os
import queue
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE_S = 2.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--freq", type=float, required=True)
    ap.add_argument("--rate", type=float, required=True)
    ap.add_argument("--lna", type=int, default=24)          # 0..40 dB, steps of 8
    ap.add_argument("--vga", type=int, default=20)          # 0..62 dB, steps of 2
    ap.add_argument("--amp", action="store_true")           # RX RF preamplifier (~+11 dB)
    a = ap.parse_args()
    err = sys.stderr

    def say(text):
        err.write(text + "\n")
        err.flush()

    if not 1e6 <= a.freq <= 6e9 or not 2e6 <= a.rate <= 20e6:
        say("ERR frequency 1-6000 MHz, sample rate 2-20 MS/s")
        return 2
    sys.path.insert(0, HERE)
    from hackrf_pipe import load, Transfer, CB
    lib = load()
    lib.hackrf_set_freq.argtypes = [C.c_void_p, C.c_uint64]
    lib.hackrf_set_sample_rate.argtypes = [C.c_void_p, C.c_double]
    lib.hackrf_set_lna_gain.argtypes = lib.hackrf_set_vga_gain.argtypes = [C.c_void_p, C.c_uint32]
    lib.hackrf_set_amp_enable.argtypes = [C.c_void_p, C.c_uint8]
    lib.hackrf_set_baseband_filter_bandwidth.argtypes = [C.c_void_p, C.c_uint32]
    lib.hackrf_compute_baseband_filter_bw.argtypes = [C.c_uint32]
    lib.hackrf_compute_baseband_filter_bw.restype = C.c_uint32
    lib.hackrf_start_rx.argtypes = [C.c_void_p, CB, C.c_void_p]
    lib.hackrf_stop_rx.argtypes = lib.hackrf_close.argtypes = lib.hackrf_is_streaming.argtypes = [C.c_void_p]
    lib.hackrf_board_id_read.argtypes = [C.c_void_p, C.POINTER(C.c_uint8)]
    lib.hackrf_version_string_read.argtypes = [C.c_void_p, C.c_char_p, C.c_uint8]
    lib.hackrf_error_name.restype = C.c_char_p

    def check(r, what):
        if r != 0:
            raise RuntimeError(f"{what}: {lib.hackrf_error_name(r).decode(errors='replace')}")

    q = queue.Queue()
    limit = int(a.rate * 2 * QUEUE_S)
    state = {"queued": 0, "lost": 0, "stop": False}
    lock = threading.Lock()

    @CB
    def callback(tp):
        if state["stop"]:
            return -1                                             # ends the streaming
        t = tp.contents
        n = t.valid_length
        with lock:
            if state["queued"] + n > limit:                        # consumer too slow: drop, never block the USB
                state["lost"] += n
                return 0
            state["queued"] += n
        q.put(C.string_at(t.buffer, n))
        return 0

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
            except (OSError, ValueError):
                state["stop"] = True
                return
            if lost != reported:
                reported = lost
                say(f"LOST {lost}")

    dev = C.c_void_p()
    try:
        check(lib.hackrf_init(), "init")
        check(lib.hackrf_open(C.byref(dev)), "open (HackRF not connected, busy, or no WinUSB driver)")
    except Exception as e:
        say(f"ERR {e}")
        os._exit(2)
    try:
        bid, ver = C.c_uint8(), C.create_string_buffer(255)
        lib.hackrf_board_id_read(dev, C.byref(bid))
        lib.hackrf_version_string_read(dev, ver, 255)
        check(lib.hackrf_set_sample_rate(dev, a.rate), "sample rate")
        bw = lib.hackrf_compute_baseband_filter_bw(int(a.rate * 0.75))
        check(lib.hackrf_set_baseband_filter_bandwidth(dev, bw), "baseband filter")
        check(lib.hackrf_set_freq(dev, int(a.freq)), "frequency")
        check(lib.hackrf_set_lna_gain(dev, max(0, min(40, a.lna)) // 8 * 8), "LNA gain")
        check(lib.hackrf_set_vga_gain(dev, max(0, min(62, a.vga)) // 2 * 2), "VGA gain")
        check(lib.hackrf_set_amp_enable(dev, 1 if a.amp else 0), "RF amp")
        threading.Thread(target=writer, daemon=True).start()
        check(lib.hackrf_start_rx(dev, callback, None), "start RX")
        say(f"OK rate={a.rate:.0f} board={bid.value} fw={ver.value.decode(errors='replace')} filter={bw}")
        stop_evt = threading.Event()
        threading.Thread(target=lambda: (sys.stdin.buffer.read(), stop_evt.set()), daemon=True).start()
        while not stop_evt.wait(0.2) and not state["stop"]:
            if lib.hackrf_is_streaming(dev) != 1:
                say("ERR streaming stopped (USB)")
                break
        state["stop"] = True
        lib.hackrf_stop_rx(dev)
    except Exception as e:
        say(f"ERR {e}")
    finally:
        try:
            lib.hackrf_set_amp_enable(dev, 0)
            lib.hackrf_close(dev)
            lib.hackrf_exit()
        except Exception:
            pass
        q.put(None)
        os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
