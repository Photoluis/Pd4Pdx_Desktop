"""v0.51.0: zoom of each window on its own (text size): Ctrl + / Ctrl - / Ctrl 0 on the active window, remembered
per window (QSettings 'zoom_win/<window class>'). The global zoom of Settings (whole program, at restart) stays.
Ctrl + wheel is not used: the spectra use it for fine tuning."""
from qt import QtCore, QtGui
from qt import QtWidgets as W

STEPS = (70, 80, 90, 100, 110, 125, 140, 160, 180, 200)


def key_of(win):
    return "zoom_win/" + (win.objectName() or type(win).__name__)


class WindowZoom(QtCore.QObject):
    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.store = store if store not in (None, False) else None
        self.base = {}                                       # window -> its own font before any zoom

    def zoom_of(self, win):
        try:
            return int(self.store.value(key_of(win), 100)) if self.store else 100
        except (TypeError, ValueError):
            return 100

    def apply(self, win, pct=None):
        pct = self.zoom_of(win) if pct is None else pct
        if win not in self.base:
            if pct == 100:
                return
            self.base[win] = QtGui.QFont(win.font())
            win.destroyed.connect(lambda *_a, w=win: self.base.pop(w, None))
        f = QtGui.QFont(self.base[win])
        size = f.pointSizeF() if f.pointSizeF() > 0 else 9.0
        f.setPointSizeF(size * pct / 100.0)
        win.setFont(f)

    def step(self, win, d):
        cur = self.zoom_of(win)
        if d == 0:
            new = 100
        else:
            i = min(range(len(STEPS)), key=lambda k: abs(STEPS[k] - cur))
            new = STEPS[max(0, min(len(STEPS) - 1, i + d))]
        if self.store:
            self.store.setValue(key_of(win), new)
        self.apply(win, new)
        return new

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QtCore.QEvent.Show and isinstance(obj, W.QWidget) and obj.isWindow():
            self.apply(obj)
        elif t == QtCore.QEvent.KeyPress and ev.modifiers() & QtCore.Qt.ControlModifier:
            k = ev.key()
            d = 1 if k in (QtCore.Qt.Key_Plus, QtCore.Qt.Key_Equal) else -1 if k == QtCore.Qt.Key_Minus else \
                0 if k == QtCore.Qt.Key_0 else None
            if d is not None and isinstance(obj, W.QWidget):
                win = obj.window()
                if win is not None and not getattr(self, "_busy", False):
                    self._busy = True
                    try:
                        self.step(win, d)
                    finally:
                        self._busy = False
                    return True
        return False
