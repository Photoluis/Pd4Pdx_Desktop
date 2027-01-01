"""v0.56.0 (the user, 29/12): text size of each window and module, remembered in the settings.

A "target" is a module window (SSTV, satellites, rotator, mission control, CW ...) or a panel of the main window
(the page of the current operating mode, RX DSP MONITOR, TX PROGRAM, Log). Its zoom (50..250 %, 100 = as the rest of
the program) scales the fonts of all its widgets, each from the size it had first, and a window in proportion. Drawn instruments (spectra, displays, maps)
keep their own sizes.

Ctrl + plus / Ctrl + minus / Ctrl + 0 act on the window or panel under the mouse (else the one with the focus);
the View menu has the same commands; Settings > Windows lists every zoom set and resets them.
QSettings key `text_zoom` = JSON {key: percent}."""
import json
import re
import weakref

from qt import QtCore, QtGui
from qt import QtWidgets as W

STEPS = (50, 60, 70, 80, 90, 100, 110, 125, 140, 160, 180, 200, 225, 250)
NAMES = {"programDock": "TX PROGRAM · RX monitor", "sdrDock": "RX DSP MONITOR", "logDock": "Log", "settings": "Settings",
         "FreqCalWindow": "Frequency alignment", "dialogs": "Other dialogs"}


TEXT_WIDGETS = (W.QLabel, W.QAbstractButton, W.QComboBox, W.QAbstractSpinBox, W.QLineEdit, W.QListWidget)
PX = re.compile(r"(font-size\s*:\s*)(\d+(?:\.\d+)?)px")
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


HOLDERS = (W.QComboBox, W.QAbstractSpinBox)


def inner(w):
    """v0.78.1: the text field inside an editable list or a number box: it has the size of its holder, never its own
    (scaled as a widget of its own it became twice as large)."""
    return isinstance(w, W.QLineEdit) and isinstance(w.parentWidget(), HOLDERS)


def px_fonts(sheet, pct):
    return PX.sub(lambda m: f"{m.group(1)}{max(6, round(float(m.group(2)) * pct / 100))}px", sheet)


def app_rules(sheet, pct):
    """The font sizes in px of the application's style sheet, scaled, to be put on a window or panel."""
    out = []
    for sel, body in RULE.findall(sheet or ""):
        m = PX.search(body)
        if m:
            out.append(f"{sel.strip()} {{ {px_fonts(m.group(0), pct)}; }}")
    return "\n".join(out)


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
        self.working = False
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
            old = self.applied.get(target, 100)
            self.apply(target, pct)
            self.resize_window(target, old, pct)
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
            old = self.applied.get(t, 100)
            self.apply(t, 100)
            self.resize_window(t, old, 100)
            self.changed.emit(key, 100)

    # ---- sizes
    # v0.65.2 (the user, 31/12): with a style sheet on the application Qt does not pass the font of a window on to its
    # widgets: only the titles with a font of their own grew. Now every widget gets its size, the sizes in px of the
    # style sheets and the fixed widths / heights of the text widgets follow, and a dialog grows in proportion.
    def base(self, w):
        b = self.bases.get(w)
        if b is None:
            b = self.bases[w] = {"font": QtGui.QFont(w.font()), "own": w.testAttribute(QtCore.Qt.WA_SetFont)}
        return b

    def _sheet(self, w, b, pct, extra=""):
        """The widget's own style sheet with its px font sizes scaled (+ the rules of the application for a target)."""
        cur = w.styleSheet()
        if cur != b.get("sheet_set"):                     # the first time, or changed by the program since
            b["sheet"] = cur
        new = px_fonts(b["sheet"], pct) if pct != 100 else b["sheet"]
        if extra:
            new = extra + "\n" + (new if "{" in new else ("* { " + new + " }" if new.strip() else ""))
        if new != cur:
            w.setStyleSheet(new)
        b["sheet_set"] = new

    def _fixed(self, w, b, pct):
        if not isinstance(w, TEXT_WIDGETS) or (isinstance(w, W.QLabel) and not w.text()):
            return
        cur = (w.minimumWidth(), w.maximumWidth(), w.minimumHeight(), w.maximumHeight())
        if cur != b.get("fix_set"):
            b["fix"] = cur
        new = tuple(v if v in (0, W.QWIDGETSIZE_MAX if hasattr(W, "QWIDGETSIZE_MAX") else 16777215)
                    else max(1, round(v * pct / 100)) for v in b["fix"])
        if new != cur:
            w.setMinimumSize(0, 0)
            w.setMaximumSize(new[1], new[3])
            w.setMinimumSize(new[0], new[2])
        b["fix_set"] = new

    def _one(self, w, pct):
        b = self.base(w)
        if "{" in w.styleSheet() or "font" in w.styleSheet() or "sheet_set" in b:
            self._sheet(w, b, pct)
        if pct == 100 and not b["own"]:
            w.setFont(QtGui.QFont())                      # as if never touched: follows the program again
        else:
            f = scaled(b["font"], pct)
            if not b["own"]:                              # only the size: bold and family stay of the style sheet
                g = QtGui.QFont()
                if f.pixelSize() > 0:
                    g.setPixelSize(f.pixelSize())
                else:
                    g.setPointSizeF(f.pointSizeF())
                f = g
            w.setFont(f)
        self._fixed(w, b, pct)
        for e in w.findChildren(W.QLineEdit, options=QtCore.Qt.FindDirectChildrenOnly) if isinstance(w, HOLDERS) else ():
            e.setFont(w.font())

    def apply(self, target, pct=None, key=None):
        if target is None:
            return
        if pct is None:
            pct = self.get(key)
        self.working = True
        try:
            widgets = [target] + [w for w in target.findChildren(W.QWidget) if self.mine(w, target)]
            for w in widgets:
                self.base(w)                              # all the sizes first: changing one may change another
            app = W.QApplication.instance()
            self._sheet(target, self.base(target), pct, app_rules(app.styleSheet(), pct) if pct != 100 else "")
            for w in widgets:
                if w is target:
                    b = self.base(w)
                    w.setFont(scaled(b["font"], pct) if b["own"] or pct != 100 else QtGui.QFont())
                else:
                    self._one(w, pct)
            self.applied[target] = pct
        finally:
            self.working = False

    @staticmethod
    def mine(w, target):
        """Not the widgets of another window (a dialog child of a window has a size of its own)."""
        return w.window() is target.window() and not inner(w)

    def resize_window(self, target, old, new):
        """A window follows its text in proportion, inside the screen."""
        if old == new or not target.isWindow() or target.isMaximized() or target.isFullScreen():
            return
        scr = target.screen() if hasattr(target, "screen") else None
        room = scr.availableGeometry() if scr is not None else QtCore.QRect(0, 0, 1920, 1040)
        ww, hh = round(target.width() * new / old), round(target.height() * new / old)
        ww, hh = min(ww, room.width() - 16), min(hh, room.height() - 48)
        c = target.geometry().center()
        target.resize(ww, hh)
        if target.isVisible():
            target.move(max(room.left() + 4, min(c.x() - ww // 2, room.right() - ww - 8)),
                        max(room.top() + 4, min(c.y() - hh // 2 - 16, room.bottom() - hh - 40)))

    def refresh(self, key, target):
        """A target shown (again): apply its zoom (new children get it too)."""
        pct, old = self.get(key), self.applied.get(target, 100)
        if pct != 100 or old != 100:
            self.apply(target, pct)
            if isinstance(target, W.QDialog):             # (the module windows remember their own geometry)
                self.resize_window(target, old, pct)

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
            if d is not None and self.zoom_here(d) is not None:       # also with the cursor in a field
                return True
        elif t == QtCore.QEvent.Show and isinstance(obj, W.QLineEdit) and inner(obj):
            if obj.parentWidget() in self.bases:          # Qt makes this field again with a new style
                obj.setFont(obj.parentWidget().font())
        elif t == QtCore.QEvent.Show and isinstance(obj, W.QWidget) and self.resolve is not None:
            hit = self.resolve(obj)
            if hit and hit[1] is obj:
                self.refresh(*hit)
            elif hit and not self.working and obj not in self.bases and self.applied.get(hit[1], 100) != 100:
                pct = self.applied[hit[1]]                # a widget created after the zoom
                new = [w for w in [obj] + obj.findChildren(W.QWidget) if w not in self.bases and self.mine(w, hit[1])]
                for w in new:
                    self.base(w)                          # v0.78.1: all the sizes first, as in apply (the text of an
                for w in new:                             # editable list was scaled twice)
                    self._one(w, pct)
        return False
