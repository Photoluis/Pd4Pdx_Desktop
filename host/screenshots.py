"""v0.57.0: screenshots of the program windows, archived on the PC.

v0.81.0, also with a menu or a dialog open (Keys sees the key before they do):
  F12        the window under use with its open menus and lists; a dialog is taken over the window behind it
  F10        only the open menu (or the dialog, or the window): nothing else
  F9         every monitor of the PC in one picture, as they are arranged in Windows
  Ctrl+F9    only the monitor where the mouse is
  Shift+F12  every open window of the program, one file each
F9 and Ctrl+F9 take what is on the monitors, other programs included. PNG files in the system Pictures folder, sub folder
Pd4Pdx_Desktop\\Screenshots (QSettings `shot_dir` to change it; env PD4PDX_SHOT_DIR for the tests). Nothing leaves
the PC.
"""
import os
import re
import time
from pathlib import Path

from qt import QtCore, QtGui, QtWidgets as W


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


def free_path(folder, title, stamp=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{stamp or time.strftime('%Y%m%d_%H%M%S')}_{safe_name(title)}"
    path, n = folder / f"{name}.png", 2
    while path.exists():
        path = folder / f"{name}_{n}.png"
        n += 1
    return path


def save(img, folder, title, stamp=None):
    """PNG of a picture; returns the path. (quality 80 = light compression: three monitors in a fraction of a second)"""
    path = free_path(folder, title, stamp)
    if img.isNull() or not img.save(str(path), "PNG", 80):
        raise OSError(f"cannot save {path}")
    return path


def title_of(w):
    return w.windowTitle() or w.objectName() or type(w).__name__


def save_window(widget, folder, stamp=None):
    return save(widget.grab(), folder, title_of(widget), stamp)


def popups():
    """Menus, lists and balloons open now, the first opened first."""
    top = W.QApplication.activePopupWidget()
    out = [w for w in W.QApplication.topLevelWidgets() if w.isVisible() and w is not top and w.width() > 4 and w.height() > 4 and
           (isinstance(w, W.QMenu) or w.windowType() in (QtCore.Qt.Popup, QtCore.Qt.ToolTip))]
    def depth(w):                                        # a submenu lies over the menu that opened it
        n = 0
        while isinstance(w, W.QMenu) and isinstance(w.parentWidget(), W.QMenu):
            w, n = w.parentWidget(), n + 1
        return n
    return sorted(out, key=depth) + ([top] if top is not None and top.isVisible() else [])


def window_in_use(main):
    w = W.QApplication.activeWindow()
    return main if w is None or not w.isVisible() or w.windowType() in (QtCore.Qt.Popup, QtCore.Qt.ToolTip) else w


def area(w):
    return QtCore.QRect(w.mapToGlobal(QtCore.QPoint(0, 0)), w.size())


def picture(widgets):
    """The widgets one over the other, where they are on the screen."""
    box = QtCore.QRect()
    for w in widgets:
        box = box.united(area(w))
    k = max(w.devicePixelRatioF() for w in widgets)
    img = QtGui.QImage(box.size() * k, QtGui.QImage.Format_RGB32)
    img.setDevicePixelRatio(k)
    img.fill(QtGui.QColor("#0a0e14"))
    p = QtGui.QPainter(img)
    for w in widgets:
        p.drawPixmap(area(w).topLeft() - box.topLeft(), w.grab())
    p.end()
    return img


def native(screen):
    """Rectangle of a monitor in real pixels (Qt: position in real pixels, size in its own points)."""
    g, k = screen.geometry(), screen.devicePixelRatio()
    return QtCore.QRect(g.x(), g.y(), round(g.width() * k), round(g.height() * k))


def monitors(screens):
    """What is on these monitors in one picture, arranged as in Windows."""
    box = QtCore.QRect()
    for s in screens:
        box = box.united(native(s))
    img = QtGui.QImage(box.size(), QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor("black"))
    p = QtGui.QPainter(img)
    for s in screens:
        shot = s.grabWindow(0)
        shot.setDevicePixelRatio(1.0)
        p.drawPixmap(native(s).translated(-box.topLeft()), shot)
    p.end()
    return img


def take(main, every=False, store=None, what="window"):
    """what: window | single | monitors | monitor. Returns the list of the saved paths."""
    folder, stamp = shot_dir(store), time.strftime("%Y%m%d_%H%M%S")
    if every:
        return [save_window(w, folder, stamp) for w in program_windows() or [main]]
    if what in ("monitors", "monitor"):
        here = QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos()) or QtGui.QGuiApplication.primaryScreen()
        screens = QtGui.QGuiApplication.screens() if what == "monitors" else [here]
        name = "monitors" if what == "monitors" else "monitor_" + re.sub(r"\W+", "", here.name() or "1")
        return [save(monitors(screens), folder, name, stamp)]
    win, over = window_in_use(main), popups()
    if what == "single":
        w = next((w for w in reversed(over) if w.windowType() != QtCore.Qt.ToolTip), win)
        return [save(picture([w]), folder, ("menu " + getattr(w, "title", str)() if isinstance(w, W.QMenu) else "") or title_of(w), stamp)]
    behind = []
    w = win
    while isinstance(w, W.QDialog) and w.parentWidget() is not None and w.parentWidget().window().isVisible():
        w = w.parentWidget().window()
        behind.insert(0, w)
    return [save(picture([*behind, win, *over]), folder, title_of(win), stamp)]


class Keys(QtCore.QObject):
    """The keys of the screenshots, for the whole application: a shortcut of Qt does not work while a menu or a dialog is open."""
    NO, CTRL, SHIFT = QtCore.Qt.NoModifier, QtCore.Qt.ControlModifier, QtCore.Qt.ShiftModifier
    TABLE = ((QtCore.Qt.Key_F12, NO, "window"), (QtCore.Qt.Key_F12, SHIFT, "every"), (QtCore.Qt.Key_F10, NO, "single"),
             (QtCore.Qt.Key_F9, NO, "monitors"), (QtCore.Qt.Key_F9, CTRL, "monitor"))

    def __init__(self, take_, parent=None):
        super().__init__(parent)
        self.take = take_

    def eventFilter(self, _obj, e):
        if e.type() == QtCore.QEvent.KeyPress:
            what = next((w for k, m, w in self.TABLE if k == e.key() and m == e.modifiers()), None)
            if what:
                if not e.isAutoRepeat():
                    self.take(what)
                return True
        return False
