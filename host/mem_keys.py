"""Memory keys of the top bar (v0.27.0) and the UTC clock.

8 keys M1..M8: right click = store what is in use now, left click = recall it. A memory is a small dict made by the
main window (spectrum view, RX downlink and SR, TX frequency and SR, and in the QO-100 NB the SDR receiver frequency
and mode); this module only keeps, shows and returns it. Saved as JSON in QSettings 'mem_keys'."""
import json
import time

from PyQt5 import QtCore, QtGui, QtWidgets as W

from i18n import T

N_KEYS = 8
VIEW_SHORT = {"qo100": "WB", "qo100nb": "NB", "13cm": "13cm", "6cm": "6cm"}


def describe(mem):
    """Second line of a key: frequency shown in the key ('89.7500 USB', '93.250 WB'...)."""
    if not mem:
        return "—"
    view = mem.get("view", "")
    if view == "qo100nb" and mem.get("sdr"):
        f = float(mem["sdr"])
        return f"{f % 100:.4f} {mem.get('mode', '')}".strip()
    if view in ("qo100", "") and mem.get("rx"):
        return f"{float(mem['rx']) % 100:.3f} {VIEW_SHORT.get(view, '')}".strip()
    if mem.get("tx"):
        return f"{float(mem['tx']):.3f} {VIEW_SHORT.get(view, '')}".strip()
    return VIEW_SHORT.get(view, view)


def tooltip(mem):
    if not mem:
        return T("Empty memory · right click = store what is in use now")
    rows = [T("Spectrum") + ": " + VIEW_SHORT.get(mem.get("view", ""), mem.get("view", ""))]
    if mem.get("sdr"):
        rows.append(f"SDR {float(mem['sdr']):.6f} MHz {mem.get('mode', '')}")
    if mem.get("rx"):
        rows.append(f"RX {float(mem['rx']):.4f} MHz · {int(mem.get('sr', 0)) / 1000:g} kS")
    if mem.get("tx"):
        rows.append(f"TX {float(mem['tx']):.4f} MHz · {int(mem.get('baud', 0)) / 1000:g} kS")
    if mem.get("t"):
        rows.append(T("stored") + " " + time.strftime("%d/%m %H:%M", time.localtime(mem["t"])))
    return "\n".join(rows) + "\n" + T("Left click = recall · right click = store again")


class MemKey(W.QToolButton):
    store_requested = QtCore.pyqtSignal(int)

    def __init__(self, index, parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("memKey")
        self.setFixedSize(88, 34)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.RightButton:
            self.store_requested.emit(self.index)
            e.accept()
            return
        super().mousePressEvent(e)


class MemoryKeys(W.QWidget):
    """2 rows x 4 keys (or one row of 8). recall(dict) when a stored key is clicked; snapshot() is asked to the main window."""
    recall = QtCore.pyqtSignal(dict)

    def __init__(self, store=None, snapshot=None, parent=None, rows=2):
        super().__init__(parent)
        self.store = store
        self.snapshot = snapshot              # callable -> dict of what is in use now
        self.mems = self.load()
        grid = W.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self.keys = []
        for i in range(N_KEYS):
            k = MemKey(i)
            if rows == 1:
                k.setFixedSize(72, 50)
            k.clicked.connect(lambda _=False, i=i: self.on_click(i))
            k.store_requested.connect(self.store_now)
            per = (N_KEYS + rows - 1) // rows
            grid.addWidget(k, i // per, i % per)
            self.keys.append(k)
        self.refresh()

    def load(self):
        try:
            raw = self.store.value("mem_keys", "") if self.store not in (None, False) else ""
            data = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            data = []
        data = [d if isinstance(d, dict) else None for d in data][:N_KEYS]
        return data + [None] * (N_KEYS - len(data))

    def save(self):
        if self.store not in (None, False):
            self.store.setValue("mem_keys", json.dumps(self.mems))

    def refresh(self):
        for i, k in enumerate(self.keys):
            m = self.mems[i]
            k.setText(f"M{i + 1}\n{describe(m)}" if m else f"M{i + 1}")
            k.setToolTip(tooltip(m))
            k.setProperty("empty", not m)
            k.style().unpolish(k)
            k.style().polish(k)

    def store_now(self, i):
        if self.snapshot is None:
            return
        mem = dict(self.snapshot() or {})
        if not mem:
            return
        mem["t"] = time.time()
        self.mems[i] = mem
        self.save()
        self.refresh()

    def on_click(self, i):
        m = self.mems[i]
        if m:
            self.recall.emit(dict(m))
        else:
            W.QToolTip.showText(QtGui.QCursor.pos(), T("Empty memory · right click = store what is in use now"),
                                self.keys[i])


class UtcClock(W.QLabel):
    """UTC time, large, refreshed on the second."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("utcClock")
        f = self.font()
        f.setPixelSize(22)
        f.setBold(True)
        self.setFont(f)
        self.setStyleSheet("color:#ffd23c")
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.setToolTip(T("UTC time (for the satellite passes and the logs)"))
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)
        self.tick()

    def tick(self):
        t = time.strftime("%H:%M:%S", time.gmtime())
        if t != self.text().split(" ")[0]:
            self.setText(t + " UTC")
