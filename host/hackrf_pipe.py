"""HackRF One TX helper process: interleaved int8 IQ on stdin -> HackRF (libhackrf, async USB callback).

    python hackrf_pipe.py FREQ_HZ RATE VGA_DB AMP(0|1)

Runs apart from the GUI (as rtl_pipe.py for the RTL): a crash in libusb/libhackrf ends only this process and Windows
frees the device. Status lines on stderr: "OK <board> <firmware>", "UNDERRUN n", "ERR <text>", "END".
The TX stops when stdin closes (after the queued samples are sent) and on any error; the HackRF is always closed.
Missing samples in the callback are sent as zeros (no carrier)."""
import collections
import ctypes as C
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DLL_DIRS = [os.path.join(HERE, "..", "sdr", "hackrf"), r"C:\msys64\ucrt64\bin"]


def load():
    if os.name == "nt":
        for d in DLL_DIRS:
            if os.path.exists(os.path.join(d, "libhackrf.dll")):
                os.add_dll_directory(os.path.abspath(d))
                return C.CDLL(os.path.join(os.path.abspath(d), "libhackrf.dll"))
        return C.CDLL("libhackrf.dll")
    return C.CDLL("libhackrf.so.0")


class Transfer(C.Structure):
    _fields_ = [("device", C.c_void_p), ("buffer", C.POINTER(C.c_uint8)), ("buffer_length", C.c_int),
                ("valid_length", C.c_int), ("rx_ctx", C.c_void_p), ("tx_ctx", C.c_void_p)]


CB = C.CFUNCTYPE(C.c_int, C.POINTER(Transfer))
QUEUE_MAX = 16                     # chunks of 64 KiB = ~0.2 s at 2.4 MS/s: stdin back-pressure keeps the rate


def say(*a):
    print(*a, file=sys.stderr, flush=True)


def main():
    freq, rate, vga, amp = int(float(sys.argv[1])), float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    if not 1_000_000 <= freq <= 6_000_000_000 or not 0 <= vga <= 47:
        say("ERR frequency 1-6000 MHz, VGA 0-47 dB")
        return 2
    lib = load()
    for name in ("hackrf_set_freq",):
        getattr(lib, name).argtypes = [C.c_void_p, C.c_uint64]
    lib.hackrf_set_sample_rate.argtypes = [C.c_void_p, C.c_double]
    lib.hackrf_set_txvga_gain.argtypes = [C.c_void_p, C.c_uint32]
    lib.hackrf_set_amp_enable.argtypes = [C.c_void_p, C.c_uint8]
    lib.hackrf_start_tx.argtypes = [C.c_void_p, CB, C.c_void_p]
    lib.hackrf_stop_tx.argtypes = lib.hackrf_close.argtypes = lib.hackrf_is_streaming.argtypes = [C.c_void_p]
    lib.hackrf_board_id_read.argtypes = [C.c_void_p, C.POINTER(C.c_uint8)]
    lib.hackrf_version_string_read.argtypes = [C.c_void_p, C.c_char_p, C.c_uint8]
    lib.hackrf_error_name.restype = C.c_char_p

    def check(r, what):
        if r != 0:
            raise RuntimeError(f"{what}: {lib.hackrf_error_name(r).decode(errors='replace')}")

    queue, cond = collections.deque(), threading.Condition()
    state = {"eof": False, "under": 0, "started": False, "pending": b""}

    def reader():
        while True:
            data = sys.stdin.buffer.read1(65536) if hasattr(sys.stdin.buffer, "read1") else sys.stdin.buffer.read(65536)
            with cond:
                if not data:
                    state["eof"] = True
                    cond.notify_all()
                    return
                while len(queue) >= QUEUE_MAX:
                    cond.wait(0.5)
                queue.append(data)

    @CB
    def callback(tp):
        t = tp.contents
        n, out, got = t.buffer_length, bytearray(), state["pending"]
        with cond:
            while len(got) < n and queue:
                got += queue.popleft()
            cond.notify_all()
        out, state["pending"] = got[:n], got[n:]
        if len(out) < n:
            if state["started"] and not state["eof"]:
                state["under"] += 1
            out = bytes(out) + bytes(n - len(out))
        C.memmove(t.buffer, bytes(out), n)
        t.valid_length = n
        state["started"] = True
        return 0

    dev = C.c_void_p()
    check(lib.hackrf_init(), "init")
    try:
        check(lib.hackrf_open(C.byref(dev)), "open (HackRF not connected, busy, or no WinUSB driver)")
        try:
            bid, ver = C.c_uint8(), C.create_string_buffer(255)
            lib.hackrf_board_id_read(dev, C.byref(bid))
            lib.hackrf_version_string_read(dev, ver, 255)
            check(lib.hackrf_set_sample_rate(dev, rate), "sample rate")
            check(lib.hackrf_set_freq(dev, freq), "frequency")
            check(lib.hackrf_set_txvga_gain(dev, vga), "TX VGA")
            check(lib.hackrf_set_amp_enable(dev, 1 if amp else 0), "RF amp")
            threading.Thread(target=reader, daemon=True).start()
            # wait for the first samples, so the carrier never starts with a block of zeros + click
            t0 = time.time()
            while not queue and not state["eof"] and time.time() - t0 < 5:
                time.sleep(0.01)
            check(lib.hackrf_start_tx(dev, callback, None), "start TX")
            say(f"OK board {bid.value} firmware {ver.value.decode(errors='replace')}")
            last_under = 0
            while True:
                time.sleep(0.05)
                if state["under"] != last_under:
                    last_under = state["under"]
                    say(f"UNDERRUN {last_under}")
                if lib.hackrf_is_streaming(dev) != 1:              # HACKRF_TRUE = 1
                    say("ERR streaming stopped (USB)")
                    break
                with cond:
                    if state["eof"] and not queue and not state["pending"]:
                        break
            time.sleep(0.15)                                        # the last USB transfers leave the device
            lib.hackrf_stop_tx(dev)
        finally:
            lib.hackrf_set_amp_enable(dev, 0)
            lib.hackrf_close(dev)
    except Exception as e:
        say(f"ERR {e}")
        return 1
    finally:
        lib.hackrf_exit()
        say("END")
    return 0


if __name__ == "__main__":
    code = main()
    sys.stderr.flush()
    os._exit(code)
