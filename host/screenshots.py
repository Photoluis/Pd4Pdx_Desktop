"""v0.57.0: screenshots of the program windows, archived on the PC.

F12 (or ⚙ ☰ → Screenshot of the window) = the window under use (the active one, or the main window); Shift+F12 =
every open window of the program, one file each. PNG files in the system Pictures folder, sub folder
Pd4Pdx_Desktop\\Screenshots (QSettings `shot_dir` to change it; env PD4PDX_SHOT_DIR for the tests). Nothing leaves
the PC.
"""
import os
import re
import time
from pathlib import Path

from qt import QtCore, QtWidgets as W


def default_dir():
    env = os.environ.get("PD4PDX_SHOT_DIR")
    if env:
        return Path(env)
    pics = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.PicturesLocation) or str(Path.home())
    return Path(pics) / "Pd4Pdx_Desktop" / "Screenshots"


def shot_dir(store=None):
    d = str(store.value("shot_dir", "") or "") if store not in (None, False) else ""
    return Path(d) if d and not os.environ.get("PD4PDX_SHOT_DIR") else default_dir()


def safe_name(title):
    t = re.sub(r"[^A-Za-z0-9._ -]+", " ", str(title or "window")).strip()
    t = re.sub(r"\s+", "_", t)[:48]
    return t or "window"


def program_windows():
    """The visible top level windows of the program (no menus, tooltips or popups)."""
    out = []
    for w in W.QApplication.topLevelWidgets():
        if not w.isVisible() or w.isMinimized() or w.width() < 80 or w.height() < 60:
            continue
        if isinstance(w, (W.QMenu,)) or w.windowFlags() & QtCore.Qt.ToolTip == QtCore.Qt.ToolTip:
            continue
        if (w.windowFlags() & QtCore.Qt.Popup) == QtCore.Qt.Popup:
            continue
        if w.objectName() in ("guideOverlay", "windowBar"):
            continue
        out.append(w)
    return out


def save_window(widget, folder, stamp=None):
    """PNG of one window; returns the path."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = stamp or time.strftime("%Y%m%d_%H%M%S")
    name = safe_name(widget.windowTitle() or widget.objectName() or type(widget).__name__)
    path = folder / f"{stamp}_{name}.png"
    n = 2
    while path.exists():
        path = folder / f"{stamp}_{name}_{n}.png"
        n += 1
    img = widget.grab()
    if img.isNull() or not img.save(str(path), "PNG"):
        raise OSError(f"cannot save {path}")
    return path


def take(main, every=False, store=None):
    """The active window (or `main`) or every open window. Returns the list of the saved paths."""
    folder = shot_dir(store)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    if every:
        wins = program_windows() or [main]
    else:
        w = W.QApplication.activeWindow()
        if w is None or not w.isVisible() or isinstance(w, W.QMenu):
            w = main
        wins = [w]
    return [save_window(w, folder, stamp) for w in wins]
