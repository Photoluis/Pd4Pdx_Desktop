"""v0.56.0 (the user, 29/12): text size of each window and module, remembered in the settings.

A "target" is a module window (SSTV, satellites, rotator, mission control, CW ...) or a panel of the main window
(the page of the current operating mode, RX DSP MONITOR, TX PROGRAM, Log). Its zoom (50..250 %, 100 = as the rest of
the program) scales the fonts of all its widgets: the ones that inherit the font through the window's own font, the
ones with a font of their own (big labels) from the size they had first. Drawn instruments (spectra, displays, maps)
keep their own sizes.

Ctrl + plus / Ctrl + minus / Ctrl + 0 act on the window or panel under the mouse (else the one with the focus);
the View menu has the same commands; Settings > Windows lists every zoom set and resets them.
QSettings key `text_zoom` = JSON {key: percent}."""
import json
import weakref

from qt import QtCore, QtGui
from qt import QtWidgets as W

STEPS = (50, 60, 70, 80, 90, 100, 110, 125, 140, 160, 180, 200, 225, 250)
NAMES = {"programDock": "TX PROGRAM · RX monitor", "sdrDock": "RX DSP MONITOR", "logDock": "Log"}


def scaled(font, pct):
    f = QtGui.QFont(font)
    if f.pixelSize() > 0:
        f.setPixelSize(max(6, round(f.pixelSize() * pct / 100)))
    elif f.pointSizeF() > 0:
        f.setPointSizeF(max(5.0, f.pointSizeF() * pct / 100))
    return f


class TextZoom(QtCore.QObject):
    changed = QtCore.pyqtSignal(str, int)

    def __init__(self, store=None, resolve=None, parent=None):
        """resolve(widget) -> (key, target widget) or None: which zoom a widget belongs to."""
        super().__init__(parent)
        self.store = store
        self.resolve = resolve
        self.bases = weakref.WeakKeyDictionary()          # widget -> its own font before any zoom
        self.applied = weakref.WeakKeyDictionary()        # target -> percent applied
        try:
            self.zooms = {k: int(v) for k, v in json.loads(str(store.value("text_zoom", "{}") or "{}")).items()}
        except (ValueError, TypeError, AttributeError):
            self.zooms = {}
        if store is not None and store.value("text_zoom") is None:  # v0.51.0 window zooms: zoom_win/<window>
            try:
                for k in store.allKeys():
                    if k.startswith("zoom_win/") and k != "zoom_win/MainWindow":
                        pct = int(store.value(k, 100))
                        if pct != 100:
                            self.zooms[k.split("/", 1)[1]] = pct
                store.setValue("text_zoom", json.dumps(self.zooms, sort_keys=True))
            except (TypeError, ValueError):
                pass
        app = W.QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # ---- values
    def get(self, key):
        return int(self.zooms.get(key, 100))

    def set(self, key, pct, target=None):
        pct = int(min(STEPS[-1], max(STEPS[0], pct)))
        if pct == 100:
            self.zooms.pop(key, None)
        else:
            self.zooms[key] = pct
        if self.store is not None:
            self.store.setValue("text_zoom", json.dumps(self.zooms, sort_keys=True))
        if target is not None:
            self.apply(target, pct)
        self.changed.emit(key, pct)
        return pct

    def step(self, key, direction, target=None):
        cur = self.get(key)
        if direction == 0:
            return self.set(key, 100, target)
        if direction > 0:
            nxt = next((s for s in STEPS if s > cur), STEPS[-1])
        else:
            nxt = next((s for s in reversed(STEPS) if s < cur), STEPS[0])
        return self.set(key, nxt, target)

    def reset_all(self, targets=()):
        self.zooms = {}
        if self.store is not None:
            self.store.setValue("text_zoom", "{}")
        for key, t in targets:
            self.apply(t, 100)
            self.changed.emit(key, 100)

    # ---- fonts
    def apply(self, target, pct=None, key=None):
        if target is None:
            return
        if pct is None:
            pct = self.get(key)
        widgets = [target] + target.findChildren(W.QWidget)
        own = []
        for w in widgets:
            if w is target:
                continue
            if w in self.bases:
                own.append(w)
            elif w.testAttribute(QtCore.Qt.WA_SetFont):
                self.bases[w] = QtGui.QFont(w.font())     # a font of its own (big label ...): remember it once
                own.append(w)
        if target not in self.bases:
            self.bases[target] = QtGui.QFont(target.font()) if target.testAttribute(QtCore.Qt.WA_SetFont) \
                else QtGui.QFont(W.QApplication.font())
        target.setFont(scaled(self.bases[target], pct))
        for w in own:
            w.setFont(scaled(self.bases[w], pct))
        self.applied[target] = pct

    def refresh(self, key, target):
        """A target shown (again): apply its zoom (new children with their own font get it too)."""
        pct = self.get(key)
        if pct != 100 or self.applied.get(target, 100) != 100:
            self.apply(target, pct)

    # ---- which target
    def target_at(self, widget=None):
        if self.resolve is None:
            return None
        if widget is None:
            widget = W.QApplication.widgetAt(QtGui.QCursor.pos()) or W.QApplication.focusWidget()
        return self.resolve(widget) if widget is not None else None

    def zoom_here(self, direction, widget=None):
        hit = self.target_at(widget)
        if not hit:
            return None
        key, target = hit
        return key, self.step(key, direction, target)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QtCore.QEvent.KeyPress and ev.modifiers() & QtCore.Qt.ControlModifier \
                and not ev.modifiers() & QtCore.Qt.AltModifier and isinstance(obj, W.QWidget):
            k = ev.key()
            d = 1 if k in (QtCore.Qt.Key_Plus, QtCore.Qt.Key_Equal) else -1 if k == QtCore.Qt.Key_Minus \
                else 0 if k == QtCore.Qt.Key_0 else None
            if d is not None and not isinstance(obj, (W.QLineEdit, W.QAbstractSpinBox, W.QTextEdit,
                                                       W.QPlainTextEdit)) and self.zoom_here(d) is not None:
                return True
        elif t == QtCore.QEvent.Show and isinstance(obj, W.QWidget) and self.resolve is not None:
            hit = self.resolve(obj)
            if hit and hit[1] is obj:
                self.refresh(*hit)
        return False
