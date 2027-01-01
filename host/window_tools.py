"""v0.45.0: placing and finding the windows of the modules.

- DockGuide: while a panel (QDockWidget) is dragged, a guide over the main window shows where it can go: the four
  edges of the window, and on the panel under the mouse five targets (left / right / above / below = beside it,
  centre = on top of it as a tab). The place under the mouse is drawn in yellow; releasing the mouse there puts
  the panel in it. Released elsewhere = a free window, as before. Qt's own blue preview is off while dragging.
- Layouts: the factory layout (from the program itself: it cannot be deleted or changed) and the user's named
  layouts (position of the panels, size of the main window and of the module windows), the last one at closing.
- WindowBar (v0.81.0): a column on the right edge of the main window with one key per open window (main window, free
  panels, module windows): a click brings that window to the front. Half transparent, solid under the mouse; 3 s later
  it slides out of the window and leaves a small handle. Auto = only with one monitor; always; off.
"""
import base64
import json
import re
import sys

from qt import QtCore, QtGui
from qt import QtWidgets as W

from i18n import T

FACTORY = "__factory__"
LAST = "__last__"


def left_down():
    """Left mouse button pressed now (also during the native move of a window on Windows)."""
    if sys.platform == "win32":
        try:
            import ctypes
            return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
        except (AttributeError, OSError):
            pass
    return bool(W.QApplication.mouseButtons() & QtCore.Qt.LeftButton)


# --- dock guide -----------------------------------------------------------------------------------------------
class GuideOverlay(W.QWidget):
    """Transparent window over the main window: targets and the preview of the place (global coordinates)."""
    ICON = 40

    def __init__(self):
        super().__init__(None, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowStaysOnTopHint |
                         QtCore.Qt.WindowTransparentForInput | QtCore.Qt.WindowDoesNotAcceptFocus |
                         QtCore.Qt.NoDropShadowWindowHint)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
        self.targets = []            # [{"kind", "side", "area", "dock", "icon": QRect, "preview": QRect, "text"}]
        self.hot = None

    def set_targets(self, rect, targets):
        self.setGeometry(rect)
        self.targets = targets
        self.hot = None
        self.update()

    def hit(self, gpos):
        for t in self.targets:
            if t["icon"].adjusted(-6, -6, 6, 6).contains(gpos):
                return t
        return None

    def set_hot(self, t):
        if t is not self.hot:
            self.hot = t
            self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        off = self.geometry().topLeft()
        if self.hot is not None:
            r = QtCore.QRectF(self.hot["preview"].translated(-off))
            p.fillRect(r, QtGui.QColor(242, 196, 40, 70))
            p.setPen(QtGui.QPen(QtGui.QColor(242, 196, 40), 3))
            p.drawRect(r.adjusted(1.5, 1.5, -1.5, -1.5))
            f = p.font()
            f.setPixelSize(18)
            f.setBold(True)
            p.setFont(f)
            tr = QtCore.QRectF(r.center().x() - 260, r.center().y() + 34, 520, 30)
            p.fillRect(tr, QtGui.QColor(10, 14, 20, 210))
            p.setPen(QtGui.QColor(242, 196, 40))
            p.drawText(tr, QtCore.Qt.AlignCenter, self.hot["text"])
        compass = {}
        for t in self.targets:
            if t["kind"] != "edge":
                compass.setdefault(id(t["dock"]), []).append(t)
        for group in compass.values():                  # dark cross behind the five targets of a panel
            box = group[0]["icon"]
            for t in group[1:]:
                box = box.united(t["icon"])
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(10, 14, 20, 170))
            p.drawRoundedRect(QtCore.QRectF(box.translated(-off)).adjusted(-6, -6, 6, 6), 10, 10)
        for t in self.targets:
            paint_target(p, QtCore.QRectF(t["icon"].translated(-off)), t["side"], t is self.hot)


def paint_target(p, r, side, hot):
    """An icon: a window with the place of the panel filled (left/right/top/bottom/centre)."""
    accent = QtGui.QColor(242, 196, 40) if hot else QtGui.QColor(70, 140, 255)
    p.setPen(QtGui.QPen(accent, 2))
    p.setBrush(QtGui.QColor(22, 30, 44, 235))
    p.drawRoundedRect(r, 6, 6)
    inner = r.adjusted(7, 7, -7, -7)
    p.setPen(QtGui.QPen(QtGui.QColor(200, 210, 225), 1.2))
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawRect(inner)
    w, h = inner.width(), inner.height()
    fill = {"left": QtCore.QRectF(inner.x(), inner.y(), w * .4, h),
            "right": QtCore.QRectF(inner.right() - w * .4, inner.y(), w * .4, h),
            "top": QtCore.QRectF(inner.x(), inner.y(), w, h * .4),
            "bottom": QtCore.QRectF(inner.x(), inner.bottom() - h * .4, w, h * .4),
            "center": inner.adjusted(w * .2, h * .2, -w * .2, -h * .2)}[side]
    p.fillRect(fill, accent)
    if side == "center":                               # a tab on top
        p.fillRect(QtCore.QRectF(fill.x(), fill.y() - 4, fill.width() * .45, 4), accent)


AREAS = {"left": QtCore.Qt.LeftDockWidgetArea, "right": QtCore.Qt.RightDockWidgetArea,
         "top": QtCore.Qt.TopDockWidgetArea, "bottom": QtCore.Qt.BottomDockWidgetArea}
SIDE_TEXT = {"left": "Dock on the left of the window", "right": "Dock on the right of the window",
             "top": "Dock at the top of the window", "bottom": "Dock at the bottom of the window"}


class DockGuide(QtCore.QObject):
    """Watches the panels of a QMainWindow; during a drag shows the guide and docks the panel on release."""

    def __init__(self, mw, skip=()):
        super().__init__(mw)
        self.mw, self.skip = mw, set(skip)
        self.on = True
        self.overlay = GuideOverlay()
        self.dragging = None
        self.saved_areas = None
        self.cursor = QtGui.QCursor.pos                 # tests replace cursor and button
        self.button = left_down
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.poll)
        self.docks = []
        self.attach()

    def attach(self):
        for d in self.mw.findChildren(W.QDockWidget):
            if d in self.docks or d in self.skip or not d.features() & W.QDockWidget.DockWidgetMovable:
                continue
            self.docks.append(d)
            d.installEventFilter(self)
            d.topLevelChanged.connect(lambda floating, d=d: floating and self.maybe_start(d))

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Move and isinstance(obj, W.QDockWidget) and obj.isFloating():
            self.maybe_start(obj)
        return False

    def maybe_start(self, dock):
        if not self.on or self.dragging is not None or not self.button() or not self.mw.isVisible():
            return
        self.start(dock)

    def start(self, dock):
        self.dragging = dock
        self.saved_areas = dock.allowedAreas()
        dock.setAllowedAreas(QtCore.Qt.NoDockWidgetArea)    # no blue preview of Qt, no docking by Qt
        self.overlay.set_targets(self.window_rect(), self.targets_for(dock))
        self.overlay.show()
        self.overlay.raise_()
        self.timer.start()

    def window_rect(self):
        mw = self.mw
        return QtCore.QRect(mw.mapToGlobal(QtCore.QPoint(0, 0)), mw.size())

    def edge_targets(self):
        r = self.window_rect()
        mb = self.mw.menuBar()
        top = mb.height() if mb and mb.isVisible() else 0
        inner = r.adjusted(8, top + 8, -8, -8)
        s, out = GuideOverlay.ICON, []
        c = inner.center()
        place = {"left": QtCore.QPoint(inner.left(), c.y() - s // 2),
                 "right": QtCore.QPoint(inner.right() - s, c.y() - s // 2),
                 "top": QtCore.QPoint(c.x() - s // 2, inner.top() + int(inner.height() * .22)),
                 "bottom": QtCore.QPoint(c.x() - s // 2, inner.bottom() - s)}
        prev = {"left": QtCore.QRect(r.left(), r.top() + top, r.width() // 4, r.height() - top),
                "right": QtCore.QRect(r.right() - r.width() // 4, r.top() + top, r.width() // 4, r.height() - top),
                "top": QtCore.QRect(r.left(), r.top() + top, r.width(), r.height() // 4),
                "bottom": QtCore.QRect(r.left(), r.bottom() - r.height() // 4, r.width(), r.height() // 4)}
        for side in ("left", "right", "top", "bottom"):
            out.append({"kind": "edge", "side": side, "area": AREAS[side], "dock": None,
                        "icon": QtCore.QRect(place[side], QtCore.QSize(s, s)), "preview": prev[side],
                        "text": T(SIDE_TEXT[side])})
        return out

    def dock_targets(self, target):
        g = QtCore.QRect(target.mapToGlobal(QtCore.QPoint(0, 0)), target.size())
        s, gap = GuideOverlay.ICON, 6
        c = g.center()
        name = target.windowTitle() or T("this panel")
        pos = {"center": (0, 0), "left": (-(s + gap), 0), "right": (s + gap, 0), "top": (0, -(s + gap)),
               "bottom": (0, s + gap)}
        half = {"left": QtCore.QRect(g.left(), g.top(), g.width() // 2, g.height()),
                "right": QtCore.QRect(g.center().x(), g.top(), g.width() // 2, g.height()),
                "top": QtCore.QRect(g.left(), g.top(), g.width(), g.height() // 2),
                "bottom": QtCore.QRect(g.left(), g.center().y(), g.width(), g.height() // 2), "center": g}
        text = {"left": "On the left of {n}", "right": "On the right of {n}", "top": "Above {n}",
                "bottom": "Below {n}", "center": "On top of {n} (tab)"}
        out = []
        for side, (dx, dy) in pos.items():
            icon = QtCore.QRect(c.x() - s // 2 + dx, c.y() - s // 2 + dy, s, s)
            out.append({"kind": "tab" if side == "center" else "split", "side": side, "area": None, "dock": target,
                        "icon": icon, "preview": half[side], "text": T(text[side]).format(n=name)})
        return out

    def targets_for(self, dock):
        out = self.edge_targets()
        for d in self.mw.findChildren(W.QDockWidget):
            if d is dock or d in self.skip or d.isFloating() or not d.isVisible() or d.width() < 120 or \
                    d.height() < 120 or not d.features() & W.QDockWidget.DockWidgetMovable:
                continue
            out += self.dock_targets(d)
        return out

    def poll(self):
        if self.dragging is None:
            self.timer.stop()
            return
        if self.button():
            self.overlay.set_hot(self.overlay.hit(self.cursor()))
            return
        self.finish()

    def finish(self):
        dock, t = self.dragging, self.overlay.hot
        self.timer.stop()
        self.overlay.hide()
        dock.setAllowedAreas(self.saved_areas if self.saved_areas is not None else QtCore.Qt.AllDockWidgetAreas)
        self.dragging = None
        if t is not None:
            QtCore.QTimer.singleShot(0, lambda: self.apply(dock, t))

    def apply(self, dock, t):
        """Put the panel in the place of the target (also called by the tests)."""
        mw = self.mw
        dock.setFloating(False)                    # (addDockWidget / splitDockWidget leave a floating panel free)
        if t["kind"] == "edge":
            orient = QtCore.Qt.Vertical if t["side"] in ("top", "bottom") else QtCore.Qt.Horizontal
            mw.addDockWidget(t["area"], dock, orient)
        elif t["kind"] == "tab":
            mw.tabifyDockWidget(t["dock"], dock)
        else:
            target = t["dock"]
            area = mw.dockWidgetArea(target)
            orient = QtCore.Qt.Horizontal if t["side"] in ("left", "right") else QtCore.Qt.Vertical
            mw.addDockWidget(area, dock)
            mw.splitDockWidget(target, dock, orient)           # dock after (right / below) the target
            if t["side"] in ("left", "top"):
                mw.splitDockWidget(dock, target, orient)       # then the target after it
        dock.show()
        dock.raise_()


# --- layouts --------------------------------------------------------------------------------------------------
def b64(data):
    return base64.b64encode(bytes(data)).decode("ascii")


def unb64(text):
    return QtCore.QByteArray(base64.b64decode(text.encode("ascii")))


def window_key(w):
    return w.objectName() or type(w).__name__


def module_windows(mw):
    """Top-level windows of the program other than the main one (module windows, not dialogs or popups)."""
    out = []
    for w in W.QApplication.topLevelWidgets():
        if w is mw or isinstance(w, (W.QDialog, W.QMenu, GuideOverlay, W.QDockWidget)) or not w.isWindow():
            continue
        if w.windowType() not in (QtCore.Qt.Window, QtCore.Qt.Tool):
            continue
        if not w.windowTitle():
            continue
        out.append(w)
    return out


class Layouts:
    """Factory layout (captured from the program at start) and the user's layouts in QSettings 'layouts'."""

    def __init__(self, mw, store):
        self.mw, self.store = mw, store
        self.factory = {"state": b64(mw.saveState(1)), "geom": "", "windows": {}}
        self.pending = {}                       # geometry of module windows not open yet: applied when they open

    def all(self):
        try:
            return json.loads(str(self.store.value("layouts", "{}") or "{}")) if self.store else {}
        except ValueError:
            return {}

    def names(self):
        return sorted(k for k in self.all() if k not in (FACTORY, LAST))

    def capture(self):
        mw = self.mw
        wins = {}
        for w in module_windows(mw):
            if w.isVisible():
                wins[window_key(w)] = b64(w.saveGeometry())
        return {"state": b64(mw.saveState(1)), "geom": b64(mw.saveGeometry()), "windows": wins}

    def save(self, name):
        if not name or name in (FACTORY, LAST):
            raise ValueError("name")
        d = self.all()
        d[name] = self.capture()
        self.store.setValue("layouts", json.dumps(d))

    def save_last(self):
        if self.store:
            d = self.all()
            d[LAST] = self.capture()
            self.store.setValue("layouts", json.dumps(d))

    def delete(self, name):
        if name in (FACTORY, LAST):
            raise ValueError("the factory layout cannot be deleted")
        d = self.all()
        d.pop(name, None)
        self.store.setValue("layouts", json.dumps(d))

    def get(self, name):
        return self.factory if name == FACTORY else self.all().get(name)

    def load(self, name):
        lay = self.get(name)
        if not lay:
            return False
        mw = self.mw
        if lay.get("geom") and not mw.isMaximized():
            mw.restoreGeometry(unb64(lay["geom"]))
        for d in mw.findChildren(W.QDockWidget):          # the panels of the layout: docked first
            if d.isFloating() and name == FACTORY:
                d.setFloating(False)
        ok = mw.restoreState(unb64(lay["state"]), 1)
        self.pending = dict(lay.get("windows", {}))
        open_now = {window_key(w): w for w in module_windows(mw)}
        for key, g in list(self.pending.items()):
            if key in open_now:
                open_now[key].restoreGeometry(unb64(g))
                self.pending.pop(key)
        return ok

    def window_shown(self, w):
        """A module window opens: its place from the loaded layout, once."""
        g = self.pending.pop(window_key(w), None)
        if g:
            w.restoreGeometry(unb64(g))


# --- window bar -----------------------------------------------------------------------------------------------
KNOWN = {  # class or object name: (label, colour)
    "MainWindow": ("MAIN", "#f2c428"), "SatWindow": ("SATELLITES", "#3fa7ff"), "SstvWindow": ("SSTV", "#c86bff"),
    "MissionControlWindow": ("MISSION CONTROL", "#32ff6e"), "RotatorView": ("ROTATOR", "#ff9f40"), "CwWindow": ("CW TX", "#ff3426"),
    "CwRxWindow": ("CW RX", "#32ff6e"), "FeedbackWindow": ("FEEDBACK", "#f2c428"), "SatImageWindow": ("SAT IMAGES", "#9cc8ff"),
    "RxMonitorWindow": ("RX MONITOR", "#32ff6e"), "HsmodemWindow": ("HSMODEM", "#c86bff"), "IpCamWindow": ("IP CAM", "#9cc8ff"),
    "logDock": ("LOG", "#9aa4b5"), "programDock": ("TX PROGRAM", "#ff3426"), "sdrDock": ("RX DSP MONITOR", "#32ff6e"),
    "modeDock": ("MODE", "#f2c428"), "feedbackWindow": ("FEEDBACK", "#f2c428"), "ChainWindow": ("STATION", "#ff9f40"),
}


def label_of(w):
    for k in (w.objectName(), type(w).__name__):
        if k in KNOWN:
            return T(KNOWN[k][0]), KNOWN[k][1]
    parts = [x.strip() for x in re.split(r"[—·|]", (w.windowTitle() or "?").replace("Pd4Pdx Desktop", "")) if x.strip()]
    return (parts[0] if parts else "?").upper(), "#9aa4b5"


class WinIcon(W.QToolButton):
    """One window: its colour and its name, written whole."""
    PX, H = 13, 34

    def __init__(self, win, bar):
        super().__init__(bar)
        self.win, self.bar = win, bar
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip(win.windowTitle() or window_key(win))

    def text_font(self):
        f = QtGui.QFont(self.font())
        f.setPixelSize(self.PX)
        f.setBold(True)
        return f

    def wanted_width(self):
        return QtGui.QFontMetrics(self.text_font()).horizontalAdvance(label_of(self.win)[0]) + 36

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setOpacity(self.bar.opacity())
        label, col = label_of(self.win)
        active = self.win.isActiveWindow() or (isinstance(self.win, W.QDockWidget) and not self.win.isFloating()
                                               and self.win.isVisible() and not self.win.visibleRegion().isEmpty())
        mini = self.win.isMinimized() or not self.win.isVisible()
        r = QtCore.QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QtGui.QPen(QtGui.QColor(242, 196, 40) if active else QtGui.QColor(60, 70, 86), 2 if active else 1))
        p.setBrush(QtGui.QColor("#243044" if self.underMouse() else "#101620"))
        p.drawRoundedRect(r, 6, 6)
        c = QtGui.QColor(col)
        if mini:
            c.setAlpha(110)
        p.fillRect(QtCore.QRectF(r.x() + 6, r.y() + 7, 5, r.height() - 14), c)
        p.setPen(QtGui.QColor(230, 236, 244) if not mini else QtGui.QColor(150, 160, 175))
        p.setFont(self.text_font())
        p.drawText(r.adjusted(18, 0, -6, 0), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, label)


class WindowBar(W.QWidget):
    """Names of the open windows, on the right edge of the main window."""
    HANDLE, STAY_MS, SLIDE_MS = 12, 3000, 260

    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.setObjectName("windowBar")
        self.setAttribute(QtCore.Qt.WA_NoSystemBackground)
        self.col = W.QVBoxLayout(self)
        self.col.setContentsMargins(self.HANDLE + 4, 6, 6, 6)
        self.col.setSpacing(4)
        self.mode = "auto"
        self.icons, self.out = [], False                     # out = slid out of the window, only the handle is left
        self.leave = QtCore.QTimer(self)
        self.leave.setSingleShot(True)
        self.leave.timeout.connect(lambda: self.slide(True))
        self.move_ = QtCore.QPropertyAnimation(self, b"pos", self)
        self.move_.setDuration(self.SLIDE_MS)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(800)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        mw.installEventFilter(self)
        self.hide()

    def wanted(self):
        if self.mode == "off":
            return False
        if self.mode == "always":
            return True
        return len(W.QApplication.screens()) <= 1

    def opacity(self):
        return 1.0 if self.underMouse() else 0.5

    def windows(self):
        out = [self.mw]
        for d in self.mw.findChildren(W.QDockWidget):
            if d.objectName() in ("topDock",) or not d.isVisible() and not d.isFloating():
                continue
            if d.isFloating() or self.mw.tabifiedDockWidgets(d):
                out.append(d)
        for w in module_windows(self.mw):
            if w.isVisible() or w.isMinimized():
                out.append(w)
        return out

    def refresh(self):
        wins = self.windows() if self.wanted() else []
        if len(wins) <= 1:                              # only the main window: nothing to choose
            self.hide()
            return
        if [i.win for i in self.icons] != wins:
            for i in self.icons:
                self.col.removeWidget(i)
                i.hide()
                i.setParent(None)
                i.deleteLater()
            self.icons = []
            for w in wins:
                b = WinIcon(w, self)
                b.clicked.connect(lambda _c=False, w=w: self.bring(w))
                self.col.addWidget(b)
                self.icons.append(b)
                b.show()
            self.out = False                            # a window was opened or closed: seen for 3 s
            self.leave.start(self.STAY_MS)
        width = max(i.wanted_width() for i in self.icons)
        if any(i.width() != width for i in self.icons):
            for i in self.icons:
                i.setFixedSize(width, WinIcon.H)
        for i in self.icons:
            i.update()
        self.place()
        self.show()
        self.raise_()

    def spot(self):
        return QtCore.QPoint(self.mw.width() - (self.HANDLE if self.out else self.width()), (self.mw.height() - self.height()) // 2)

    def place(self):
        n = len(self.icons)                             # (the layout has not been done yet for the new keys)
        w = max((i.width() for i in self.icons), default=0) + self.HANDLE + 10
        self.resize(w, n * WinIcon.H + max(0, n - 1) * 4 + 12)
        if self.move_.state() != QtCore.QAbstractAnimation.Running:
            self.move(self.spot())

    def slide(self, out):
        if self.out != out:
            self.out = out
            self.move_.stop()
            self.move_.setStartValue(self.pos())
            self.move_.setEndValue(self.spot())
            self.move_.start()
            self.update()

    def enterEvent(self, e):
        super().enterEvent(e)
        self.slide(False)
        self.leave.start(self.STAY_MS)
        self.repaint_all()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.repaint_all()

    def repaint_all(self):
        self.update()
        for i in self.icons:
            i.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setOpacity(self.opacity())
        h = min(64.0, self.height() - 4.0)
        grip = QtCore.QRectF(1, (self.height() - h) / 2, self.HANDLE + 8, h)
        p.setPen(QtGui.QPen(QtGui.QColor("#f2c428"), 1.4))
        p.setBrush(QtGui.QColor("#101620"))
        p.drawRoundedRect(grip, 6, 6)
        p.setPen(QtCore.Qt.NoPen)
        if not self.out or self.move_.state() == QtCore.QAbstractAnimation.Running:
            p.setBrush(QtGui.QColor(10, 14, 20, 200))
            p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(self.HANDLE, 1, -1, -1), 8, 8)
        p.setBrush(QtGui.QColor("#f2c428"))
        x, y, d = 3.5, self.height() / 2, 1 if self.out else -1
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x + 3 + 3 * d, y - 6), QtCore.QPointF(x + 3 + 3 * d, y + 6), QtCore.QPointF(x + 3 - 3 * d, y)]))

    def eventFilter(self, obj, ev):
        if obj is self.mw and ev.type() == QtCore.QEvent.Resize and self.isVisible():
            self.move_.stop()
            self.place()
        return False

    def bring(self, w):
        self.leave.start(self.STAY_MS)
        if isinstance(w, W.QDockWidget) and not w.isFloating():
            w.show()
            w.raise_()
            return
        if w.isMinimized():
            w.showNormal()
        w.show()
        w.raise_()
        w.activateWindow()
