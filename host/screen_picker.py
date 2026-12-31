"""v0.58.1 (the user, 30/12): move any MODULE window to one of the monitors of the PC.

Every window of a module (SSTV, CW, Satellites, ROTATOR, AMSAT status, MISSION CONTROL, external RX monitor, ...)
gets a small monitor key in its top right corner. Click (left or right) = a picture of the monitors of this PC as
they are arranged in Windows (same numbers as Windows' Display settings, resolution, main monitor), the window drawn
on the monitor where it is now. Click on a monitor = the window goes there FULL SCREEN (or maximized / as a window,
chosen under the picture). F11 in the window = full screen on / off on its monitor.

Installed once on the application (`ScreenTools(app, skip=[main window])`): it sees every window when it is shown,
so new module windows get the key without any change in their code. Dialogs, menus, tooltips and floating panels
are left alone.
"""
import re

from qt import QtCore, QtGui
from qt import QtWidgets as W

from i18n import T

MODES = (("full", "FULL SCREEN"), ("max", "MAXIMIZED"), ("normal", "WINDOW"))
_mode = "full"


def open_cast_panel():
    """v0.60.0: the Cast panel of Windows (the same as Win+K): wireless displays (Miracast TV, adapter). The keys are
    sent to Windows itself; nothing is transmitted by this program. False where it does not exist."""
    import sys
    if sys.platform != "win32":
        return False
    import ctypes
    u = ctypes.windll.user32
    VK_LWIN, VK_K, UP = 0x5B, 0x4B, 0x0002
    u.keybd_event(VK_LWIN, 0, 0, 0)
    u.keybd_event(VK_K, 0, 0, 0)
    u.keybd_event(VK_K, 0, UP, 0)
    u.keybd_event(VK_LWIN, 0, UP, 0)
    return True


CAST_OPENER = open_cast_panel          # replaced by the tests (no real key press)


def screen_number(screen, index):
    """Number shown for a monitor: the one of Windows (\\\\.\\DISPLAY2 -> 2), otherwise the order of Qt + 1."""
    m = re.search(r"(\d+)\s*$", screen.name() or "")
    return int(m.group(1)) if m else index + 1


def screen_label(screen):
    g = screen.geometry()
    dpr = screen.devicePixelRatio()
    w, h = round(g.width() * dpr), round(g.height() * dpr)
    model = " ".join(x for x in ((screen.manufacturer() or "").strip(), (screen.model() or "").strip()) if x)
    hz = screen.refreshRate()
    return f"{w}×{h}" + (f" · {hz:.0f} Hz" if hz else "") + (f" · {model}" if model else "")


def window_screen(win):
    h = win.windowHandle()
    s = h.screen() if h is not None else None
    return s or QtGui.QGuiApplication.screenAt(win.geometry().center()) or QtGui.QGuiApplication.primaryScreen()


def move_to(win, screen, mode="full"):
    """Window to `screen`: full screen, maximized or as a window centred on it."""
    if screen is None:
        return
    if win.isFullScreen() or win.isMaximized() or win.isMinimized():
        win.showNormal()
    geo = screen.availableGeometry()
    h = win.windowHandle()
    if h is not None:
        h.setScreen(screen)
    w = min(win.width(), int(geo.width() * 0.9))
    hh = min(win.height(), int(geo.height() * 0.9))
    win.setGeometry(geo.x() + (geo.width() - w) // 2, geo.y() + (geo.height() - hh) // 2, w, hh)
    if mode == "full":
        win.showFullScreen()
    elif mode == "max":
        win.showMaximized()
    else:
        win.show()
    win.raise_()
    win.activateWindow()


def toggle_full(win):
    if win.isFullScreen():
        win.showNormal()
    else:
        move_to(win, window_screen(win), "full")


class MonitorMap(W.QWidget):
    """The monitors as they are arranged, the window on its monitor; click = `picked(index)`."""
    picked = QtCore.Signal(int)

    def __init__(self, screens, current=None, parent=None):
        super().__init__(parent)
        self.screens = list(screens)
        self.current = current
        self.hover = -1
        self.rects = []
        self.setMouseTracking(True)
        self.setMinimumSize(560, 300)
        self.setCursor(QtCore.Qt.PointingHandCursor)

    def layout_rects(self):
        geos = [s.geometry() for s in self.screens]
        if not geos:
            return []
        u = geos[0]
        for g in geos[1:]:
            u = u.united(g)
        pad, stand = 18, 34
        aw, ah = self.width() - 2 * pad, self.height() - 2 * pad - stand
        k = min(aw / max(1, u.width()), ah / max(1, u.height()))
        ox = pad + (aw - u.width() * k) / 2
        oy = pad + (ah - u.height() * k) / 2
        gap = 7
        return [QtCore.QRectF(ox + (g.x() - u.x()) * k + gap / 2, oy + (g.y() - u.y()) * k + gap / 2,
                              g.width() * k - gap, g.height() * k - gap) for g in geos]

    def index_at(self, pt):
        for i, r in enumerate(self.rects):
            if r.contains(QtCore.QPointF(pt)):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self.index_at(e.position().toPoint() if hasattr(e, "position") else e.pos())
        if i != self.hover:
            self.hover = i
            self.update()

    def leaveEvent(self, e):
        self.hover = -1
        self.update()

    def mouseReleaseEvent(self, e):
        i = self.index_at(e.position().toPoint() if hasattr(e, "position") else e.pos())
        if i >= 0:
            self.picked.emit(i)

    def paintEvent(self, _e):
        self.rects = self.layout_rects()
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#0e1726"))
        primary = QtGui.QGuiApplication.primaryScreen()
        for i, (s, r) in enumerate(zip(self.screens, self.rects)):
            hov, cur = i == self.hover, s is self.current
            # stand
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor("#3a4a5e"))
            nw = max(10.0, r.width() * 0.1)
            p.drawRect(QtCore.QRectF(r.center().x() - nw / 2, r.bottom(), nw, 12))
            bw = max(30.0, r.width() * 0.3)
            p.drawRoundedRect(QtCore.QRectF(r.center().x() - bw / 2, r.bottom() + 12, bw, 7), 3, 3)
            # screen
            p.setBrush(QtGui.QColor("#1a2a40" if hov else "#141c28"))
            p.setPen(QtGui.QPen(QtGui.QColor("#4fc3ff" if hov else ("#5b7a9e" if cur else "#3a4a5e")), 5))
            p.drawRoundedRect(r, 6, 6)
            if cur:                                     # the window, where it is now
                wr = QtCore.QRectF(r.x() + r.width() * 0.12, r.y() + r.height() * 0.14, r.width() * 0.62,
                                   r.height() * 0.55)
                p.setPen(QtGui.QPen(QtGui.QColor("#4fc3ff"), 1.5))
                p.setBrush(QtGui.QColor("#1f3f8a"))
                p.drawRoundedRect(wr, 3, 3)
                bar = QtCore.QRectF(wr.x(), wr.y(), wr.width(), min(14.0, wr.height() * 0.2))
                p.setBrush(QtGui.QColor("#2f6ae0"))
                p.drawRect(bar)
                p.setPen(QtGui.QColor("#e6edf3"))
                f = QtGui.QFont("Segoe UI", 7, QtGui.QFont.Bold)
                p.setFont(f)
                p.drawText(bar.adjusted(4, 0, -4, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                           T("this window"))
            n = screen_number(s, i)
            f = QtGui.QFont("Segoe UI", 10 if r.height() > 70 else 8, QtGui.QFont.Bold)
            p.setFont(f)
            p.setPen(QtGui.QColor("#e6edf3" if hov else "#aab6c4"))
            title = f"{T('Monitor')} {n}" + (f" · {T('main')}" if s is primary else "")
            p.drawText(r.adjusted(8, 0, -8, -22), QtCore.Qt.AlignBottom | QtCore.Qt.AlignLeft, title)
            p.setFont(QtGui.QFont("Segoe UI", 8))
            p.setPen(QtGui.QColor("#8fa3b8"))
            p.drawText(r.adjusted(8, 0, -8, -7), QtCore.Qt.AlignBottom | QtCore.Qt.AlignLeft,
                       p.fontMetrics().elidedText(screen_label(s), QtCore.Qt.ElideRight, int(r.width() - 16)))
            if hov:
                p.setFont(QtGui.QFont("Segoe UI", 11, QtGui.QFont.Bold))
                p.setPen(QtGui.QColor("#4fc3ff"))
                p.drawText(r, QtCore.Qt.AlignCenter, "⤢ " + T(dict(MODES)[_mode]))
        p.end()


class ScreenPopup(W.QFrame):
    def __init__(self, win, parent=None):
        super().__init__(parent, QtCore.Qt.Popup)
        self.win, self.mover = win, move_to
        self.setObjectName("screenPopup")
        self.setStyleSheet("QFrame#screenPopup{background:#0e1726;border:1px solid #3d5a80;border-radius:8px}"
                           " QLabel{color:#dfe6ee;background:transparent}")
        lay = W.QVBoxLayout(self)
        t = W.QLabel(T("Move this window to:") + f"  <b>{win.windowTitle() or ''}</b>")
        lay.addWidget(t)
        self.map = MonitorMap(QtGui.QGuiApplication.screens(), window_screen(win))
        n = len(self.map.screens)
        self.map.setMinimumSize(560 if n < 3 else 720, 300 if n < 4 else 380)
        self.map.picked.connect(self.pick)
        lay.addWidget(self.map, 1)
        row = W.QHBoxLayout()
        self.keys = W.QButtonGroup(self)
        for k, label in MODES:
            b = W.QPushButton(T(label))
            b.setCheckable(True)
            b.setChecked(k == _mode)
            b.mode = k
            self.keys.addButton(b)
            row.addWidget(b)
        self.keys.buttonClicked.connect(self.set_mode)
        row.addStretch(1)
        row.addWidget(W.QLabel(T("F11 = full screen on / off")))
        lay.addLayout(row)
        import sys
        if sys.platform == "win32":                       # v0.60.0: TV on the Wi-Fi (Miracast) = one more monitor
            crow = W.QHBoxLayout()
            self.cast = W.QPushButton("📺 " + T("Cast to TV"))
            self.cast.setObjectName("castKey")
            self.cast.setStyleSheet("QPushButton#castKey{background:#1f3f8a;color:white;border:1px solid #4fc3ff;"
                                    "border-radius:5px;padding:5px 12px;font-weight:bold}"
                                    " QPushButton#castKey:hover{background:#2d5bc0}")
            self.cast.setToolTip(T("Opens the Cast panel of Windows (Win+K): choose the TV, then Win+P → Extend"))
            self.cast.clicked.connect(self.cast_tv)
            crow.addWidget(self.cast)
            help_ = W.QLabel(T("Choose the TV, then Win+P → Extend: the TV becomes one more monitor in this "
                               "picture. Delay 0.1–0.3 s; on old PCs without a hardware video encoder it loads the CPU."))
            help_.setWordWrap(True)
            help_.setStyleSheet("color:#9fb4c2")
            crow.addWidget(help_, 1)
            lay.addLayout(crow)

    def cast_tv(self):
        self.close()
        QtCore.QTimer.singleShot(200, CAST_OPENER)        # after the popup has gone (focus back to Windows)

    def set_mode(self, b):
        global _mode
        _mode = b.mode
        self.map.update()

    def pick(self, i):
        self.hide()
        self.mover(self.win, self.map.screens[i], _mode)
        self.close()


class ScreenKey(W.QToolButton):
    """Monitor icon in the top right corner of a module window."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName("screenKey")
        self.setFixedSize(30, 22)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip(T("Monitor: move this window to another monitor (full screen). F11 = full screen on / off"))
        self.setStyleSheet("QToolButton#screenKey{background:rgba(14,23,38,170);border:1px solid #3d5a80;"
                           "border-radius:4px} QToolButton#screenKey:hover{background:#1f3f8a;border-color:#4fc3ff}")
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _p: self.open())
        self.clicked.connect(self.open)
        self.place()

    def place(self):
        self.move(self.win.width() - self.width() - 6, 4)
        self.raise_()

    def open(self):
        pop = ScreenPopup(self.win)
        pop.adjustSize()
        g = self.mapToGlobal(QtCore.QPoint(self.width(), self.height() + 4))
        scr = window_screen(self.win).availableGeometry()
        x = max(scr.left(), min(g.x() - pop.width(), scr.right() - pop.width()))
        y = max(scr.top(), min(g.y(), scr.bottom() - pop.height()))
        pop.move(x, y)
        pop.show()
        self.popup = pop
        return pop

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(QtGui.QColor("#cfe3ff"), 1.6))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawRoundedRect(QtCore.QRectF(7, 4, 16, 10), 1.5, 1.5)
        p.drawLine(QtCore.QPointF(15, 14), QtCore.QPointF(15, 17))
        p.drawLine(QtCore.QPointF(11, 17.5), QtCore.QPointF(19, 17.5))
        p.end()


class DockKey(ScreenKey):
    """v0.76.0 (the user, 31/12): the same key on a panel of the main window (RX DSP MONITOR), in its title bar: the panel
    leaves the main window and goes to the monitor chosen; the popup also takes it back."""

    def __init__(self, dock):
        super().__init__(dock)
        self.setFixedSize(30, 19)
        dock.installEventFilter(self)
        dock.topLevelChanged.connect(lambda _f: self.place())
        self.sc = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key_F11), dock)
        self.sc.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
        self.sc.activated.connect(lambda: toggle_full(dock) if dock.isFloating() else self.go(window_screen(dock), "full"))
        self.show()

    def place(self):
        page = self.win.widget()
        # floating with the title bar of Windows: a strip of its own over the page, or it would cover the keys there
        strip = self.height() + 6 if self.win.isFloating() and self.win.titleBarWidget() is None and \
            page.y() < self.height() else 0
        if page.contentsMargins().top() != strip:
            page.setContentsMargins(0, strip, 0, 0)
        self.move(self.win.width() - self.width() - (8 if strip else 48), 2)     # left of the float and close keys
        self.raise_()

    def go(self, screen, mode):
        if not self.win.isFloating():
            self.win.setFloating(True)
        move_to(self.win, screen, mode)

    def back(self):
        if self.win.isFullScreen() or self.win.isMaximized():
            self.win.showNormal()
        self.win.setFloating(False)
        self.popup.close()

    def open(self):
        pop = super().open()
        pop.mover = lambda _w, screen, mode: self.go(screen, mode)
        if self.win.isFloating():
            b = W.QPushButton("⤓ " + T("Back in the main window"))
            b.clicked.connect(lambda _c=False: self.back())
            pop.layout().addWidget(b)
            pop.adjustSize()
        return pop

    def eventFilter(self, obj, event):
        if obj is self.win and event.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            self.place()
        return False


class ScreenTools(QtCore.QObject):
    """Application event filter: the monitor key and F11 on every module window."""

    def __init__(self, app, skip=()):
        super().__init__(app)
        self.skip = [w for w in skip if w is not None]
        self.keys = {}

    @staticmethod
    def wanted(w):
        if not isinstance(w, W.QWidget) or not w.isWindow() or isinstance(w, (W.QDialog, W.QMenu)):
            return False
        if w.windowType() != QtCore.Qt.Window or w.property("pdx_no_screen_key"):
            return False
        return True

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QtCore.QEvent.Show and obj not in self.skip and self.wanted(obj):
            key = self.keys.get(id(obj))
            if key is None or key.parent() is not obj:
                key = ScreenKey(obj)
                key.show()
                self.keys[id(obj)] = key
                sc = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key_F11), obj)
                sc.setContext(QtCore.Qt.WindowShortcut)
                sc.activated.connect(lambda w=obj: toggle_full(w))
                obj.destroyed.connect(lambda _o=None, k=id(obj): self.keys.pop(k, None))
            key.place()
        elif t in (QtCore.QEvent.Resize, QtCore.QEvent.LayoutRequest) and id(obj) in self.keys \
                and isinstance(obj, W.QWidget) and obj.isWindow():
            self.keys[id(obj)].place()
        return False
