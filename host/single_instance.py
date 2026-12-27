"""v0.47.2: only one Pd4Pdx Desktop at a time.

27/12/2026: two copies were open together (v0.47.0 since 20:53 and v0.47.1 since 21:25). Both scanned their
spectrum with the same ADALM-Pluto: its RX LO changed 40 times in 10 s between 70 cm, 23, 13, 9 and 6 cm, and the
receiver of each copy got pieces of other bands = signals distorted in time and frequency, jerky spectrum.

acquire(wait_s) takes a lock file (QLockFile: a lock left by a crashed copy is recognised from its dead PID);
a second start brings the open window to the front and ends. The restart of the settings waits for the old copy."""
import os
from pathlib import Path

from qt import QtCore

TITLE_PREFIX = "Pd4Pdx Desktop"
RESTART_ENV = "PD4PDX_RESTART"          # set by restart_gui: the new copy waits for the old one to quit
_LOCK = None


def lock_path():
    p = os.environ.get("PD4PDX_INSTANCE_LOCK")
    if p:
        return Path(p)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".config")
    folder = Path(base) / ("Pd4Pdx_Desktop" if os.name == "nt" else "pd4pdx_desktop")
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "instance.lock"


def acquire(wait_s=None):
    """True = this is the only copy (the lock is kept until the process ends)."""
    global _LOCK
    if wait_s is None:
        wait_s = 15.0 if os.environ.pop(RESTART_ENV, "") else 0.5
    lock = QtCore.QLockFile(str(lock_path()))
    lock.setStaleLockTime(0)            # never "old by age": only a lock of a dead process is taken over
    if lock.tryLock(int(wait_s * 1000)):
        _LOCK = lock
        return True
    return False


def release():
    global _LOCK
    if _LOCK is not None:
        _LOCK.unlock()
        _LOCK = None


def other_windows():
    """Handles of the visible Pd4Pdx Desktop main windows of other processes (Windows only)."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found, me = [], os.getpid()
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if buf.value.startswith(TITLE_PREFIX + " —") and pid.value != me:
            found.append(hwnd)
        return True

    user32.EnumWindows(proc_t(each), 0)
    return found


def bring_other_to_front():
    """True if the window of the open copy was found and raised."""
    wins = other_windows()
    if not wins:
        return False
    import ctypes
    user32 = ctypes.windll.user32
    h = wins[0]
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)          # SW_RESTORE
    user32.SetForegroundWindow(h)
    return True
