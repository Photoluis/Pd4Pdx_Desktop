"""Windows: every child of the GUI (ffmpeg decoders, leandvb, audio meter, players) ends with the GUI, however the GUI
ends (closed, crashed, killed from the Task Manager). 12/12: a video decoder ffmpeg was left running after a close.

The GUI puts itself in a job object with KILL_ON_JOB_CLOSE: when its last handle closes (the GUI process exits) Windows
ends every process of the job. Processes that must outlive the GUI start with BREAKAWAY (the transmitter, kept on
air when "Stop TX on close" is off and adopted by the next GUI; the new GUI of "Restart now")."""
import os
import sys

BREAKAWAY = 0x01000000                     # CREATE_BREAKAWAY_FROM_JOB
_job = None                                 # handle kept for the whole life of the process


def kill_children_on_exit():
    """Returns True when the job is in place (Windows only)."""
    global _job
    if os.name != "nt" or _job is not None:
        return _job is not None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                                                          "OtherOperationCount", "ReadTransferCount",
                                                          "WriteTransferCount", "OtherTransferCount")]

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXTENDED(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return False
        info = EXTENDED()
        info.BasicLimitInformation.LimitFlags = 0x2000 | 0x0800   # KILL_ON_JOB_CLOSE | BREAKAWAY_OK
        if not k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(wintypes.HANDLE(job))
            return False
        if not k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(k32.GetCurrentProcess())):
            k32.CloseHandle(wintypes.HANDLE(job))
            return False
        _job = job
        return True
    except (OSError, AttributeError, ValueError):
        return False


def breakaway_flags(flags=0):
    """creationflags for a child that must outlive the GUI (only when the job is in place)."""
    return flags | BREAKAWAY if _job is not None else flags


if __name__ == "__main__":                 # python win_job.py: the child is killed when this process ends
    import subprocess
    import time
    print("job:", kill_children_on_exit())
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    free = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=breakaway_flags())
    print(f"child {child.pid} (killed at exit), breakaway {free.pid} (left running)")
    time.sleep(1)
