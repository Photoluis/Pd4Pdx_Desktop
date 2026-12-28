"""v0.49.0: TX SSTV / SSDV picture list (gallery with flags) and TX AUTO.

The pictures are copied into <SSTV folder>/tx_gallery; the order and the flags are kept in the settings
(`sstvtx_playlist`). TX AUTO sends the flagged pictures in order, one every N minutes (start to start; if a
transmission lasts longer, the next one starts right after it), for one cycle or, with LOOP, N cycles (0 = until
STOP). Every picture goes out with the mode, texts and output chosen in the TX tab."""
import json
import shutil
import time
from pathlib import Path

try:
    from qt import QtCore, QtGui, QtWidgets as W
except ImportError:                                   # the plan logic works without Qt (tests)
    QtCore = QtGui = W = None

try:
    from i18n import T
except ImportError:
    def T(text):
        return text

PICTURE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")
GAP_S = 3.0                                           # pause after a transmission that ran over the interval


class AutoPlan:
    """Order of the TX AUTO: which picture, which cycle, when. No Qt, no clock of its own (now is passed in)."""

    def __init__(self, items, every_s, loop=False, cycles=1):
        self.items = list(items)
        self.every_s = max(10.0, float(every_s))
        self.cycles = (int(cycles) if loop else 1)     # 0 = until STOP
        self.index = 0                                  # next picture
        self.cycle = 0                                  # cycles completed
        self.next_at = None                             # None = at once
        self.sent = 0

    def done(self):
        return not self.items or (self.cycles > 0 and self.cycle >= self.cycles)

    def due(self, now):
        return not self.done() and (self.next_at is None or now >= self.next_at)

    def take(self, now):
        """The picture to send now (and the plan moves on), or None."""
        if not self.due(now):
            return None
        item = self.items[self.index]
        self.next_at = now + self.every_s
        self.sent += 1
        self.index += 1
        if self.index >= len(self.items):
            self.index = 0
            self.cycle += 1
        return item

    def ended(self, now):
        """A transmission has ended: if it ran over the interval, the next one waits only GAP_S."""
        if self.next_at is not None and self.next_at <= now:       # the interval has already passed
            self.next_at = now + GAP_S

    def position(self):
        """(picture 1.., of, cycle 1.., of or 0) of the NEXT transmission."""
        return self.index + 1, len(self.items), self.cycle + 1, self.cycles


def unique_name(folder, name):
    p = Path(folder) / name
    stem, ext = p.stem, p.suffix
    n = 1
    while p.exists():
        n += 1
        p = Path(folder) / f"{stem}_{n}{ext}"
    return p


if W is not None:
    class PlaylistBox(W.QWidget):
        chosen = QtCore.pyqtSignal(str)               # a picture clicked: show it in the TX tab
        changed = QtCore.pyqtSignal()

        def __init__(self, tab):
            super().__init__()
            self.tab = tab
            self.win = tab.win
            self.plan = None
            self.waiting_end = False
            lay = W.QHBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            self.list = W.QListWidget()
            self.list.setObjectName("sstvTxList")
            self.list.setViewMode(W.QListView.IconMode)
            self.list.setFlow(W.QListView.LeftToRight)
            self.list.setWrapping(False)
            self.list.setIconSize(QtCore.QSize(112, 84))
            self.list.setGridSize(QtCore.QSize(132, 124))
            self.list.setMovement(W.QListView.Static)
            self.list.setResizeMode(W.QListView.Adjust)
            self.list.setSelectionMode(W.QAbstractItemView.SingleSelection)
            self.list.setMinimumHeight(140)
            self.list.setToolTip(T("Tick the pictures of the TX AUTO list; click = show it in the TX tab"))
            self.list.itemClicked.connect(lambda it: self.chosen.emit(it.data(QtCore.Qt.UserRole)))
            self.list.itemChanged.connect(lambda _it: self.save())
            lay.addWidget(self.list, 1)
            col = W.QGridLayout()
            add = W.QPushButton(T("Add pictures…"))
            add.clicked.connect(self.add_files)
            cur = W.QPushButton(T("Add this one"))
            cur.setToolTip(T("Add the picture loaded in the TX tab (or the test card)"))
            cur.clicked.connect(self.add_current)
            left = W.QPushButton("◀")
            left.setToolTip(T("Earlier in the list"))
            left.clicked.connect(lambda: self.move(-1))
            right = W.QPushButton("▶")
            right.setToolTip(T("Later in the list"))
            right.clicked.connect(lambda: self.move(1))
            rem = W.QPushButton(T("Remove"))
            rem.clicked.connect(self.remove)
            col.addWidget(add, 0, 0, 1, 2)
            col.addWidget(cur, 0, 2, 1, 2)
            col.addWidget(left, 1, 0)
            col.addWidget(right, 1, 1)
            col.addWidget(rem, 1, 2, 1, 2)
            self.every = W.QDoubleSpinBox()
            self.every.setRange(0.5, 1440.0)
            self.every.setDecimals(1)
            self.every.setSingleStep(0.5)
            self.every.setSuffix(" min")
            self.every.setValue(float(self.win.setting("sstvtx_auto_every", 5.0)))
            self.every.setToolTip(T("One transmission every N minutes (from start to start)"))
            self.loop = W.QCheckBox("LOOP")
            self.loop.setChecked(str(self.win.setting("sstvtx_auto_loop", "false")).lower() == "true")
            self.loop.setToolTip(T("Repeat the cycle of the ticked pictures"))
            self.cycles = W.QSpinBox()
            self.cycles.setRange(0, 999)
            self.cycles.setSpecialValueText("∞")
            self.cycles.setPrefix("x ")
            self.cycles.setValue(int(self.win.setting("sstvtx_auto_cycles", 3)))
            self.cycles.setToolTip(T("Number of cycles (∞ = until STOP)"))
            self.loop.toggled.connect(lambda on: self.cycles.setEnabled(on))
            self.cycles.setEnabled(self.loop.isChecked())
            col.addWidget(W.QLabel(T("Every")), 2, 0)
            col.addWidget(self.every, 2, 1)
            col.addWidget(self.loop, 2, 2)
            col.addWidget(self.cycles, 2, 3)
            self.auto_key = W.QPushButton("▶ TX AUTO")
            self.auto_key.setCheckable(True)
            self.auto_key.setObjectName("txAuto")
            self.auto_key.setStyleSheet("QPushButton#txAuto { background:#6a1d12; color:white; font-weight:bold; }"
                                        "QPushButton#txAuto:checked { background:#d23c1e; }")
            self.auto_key.toggled.connect(self.toggle_auto)
            col.addWidget(self.auto_key, 3, 0, 1, 4)
            self.status = W.QLabel(T("TX AUTO off"))
            self.status.setWordWrap(True)
            self.status.setMinimumWidth(260)
            col.addWidget(self.status, 4, 0, 1, 4)
            for w_, key in ((self.every, "sstvtx_auto_every"),):
                w_.valueChanged.connect(lambda v, k=key: self.win.save_setting(k, v))
            self.loop.toggled.connect(lambda on: self.win.save_setting("sstvtx_auto_loop", "true" if on else "false"))
            self.cycles.valueChanged.connect(lambda v: self.win.save_setting("sstvtx_auto_cycles", v))
            box = W.QWidget()
            box.setLayout(col)
            box.setMaximumWidth(380)
            lay.addWidget(box)
            self.timer = QtCore.QTimer(self)
            self.timer.setInterval(500)
            self.timer.timeout.connect(self.tick)
            self.load()

        # --- the list ------------------------------------------------------------------------------------------
        def folder(self, make=True):
            d = Path(self.win.folder()) / "tx_gallery"
            if make:                                  # created with the first picture added
                d.mkdir(parents=True, exist_ok=True)
            return d

        def load(self):
            self.list.blockSignals(True)
            self.list.clear()
            d = self.folder(make=False)
            try:
                saved = json.loads(self.win.setting("sstvtx_playlist", "[]") or "[]")
            except (TypeError, ValueError):
                saved = []
            seen = set()
            for e in saved:
                f = d / str(e.get("file", ""))
                if f.is_file() and f.name not in seen:
                    seen.add(f.name)
                    self.add_item(f, bool(e.get("on", True)))
            for f in (sorted(d.iterdir()) if d.is_dir() else []):
                if f.suffix.lower() in PICTURE_EXT and f.name not in seen:
                    self.add_item(f, False)
            self.list.blockSignals(False)
            self.number()

        def add_item(self, path, on=True):
            img = QtGui.QImage(str(path))
            it = W.QListWidgetItem()
            if not img.isNull():
                it.setIcon(QtGui.QIcon(QtGui.QPixmap.fromImage(
                    img.scaled(224, 168, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))))
            it.setData(QtCore.Qt.UserRole, str(path))
            it.setToolTip(Path(path).name)
            it.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
            self.list.addItem(it)
            return it

        def number(self):
            self.list.blockSignals(True)
            n = 0
            for i in range(self.list.count()):
                it = self.list.item(i)
                name = Path(it.data(QtCore.Qt.UserRole)).stem[:14]
                if it.checkState() == QtCore.Qt.Checked:
                    n += 1
                    it.setText(f"{n} · {name}")
                else:
                    it.setText(name)
            self.list.blockSignals(False)

        def save(self):
            self.number()
            data = [{"file": Path(self.list.item(i).data(QtCore.Qt.UserRole)).name,
                     "on": self.list.item(i).checkState() == QtCore.Qt.Checked} for i in range(self.list.count())]
            self.win.save_setting("sstvtx_playlist", json.dumps(data))
            self.changed.emit()

        def add_paths(self, paths):
            for p in paths:
                p = Path(p)
                if p.suffix.lower() not in PICTURE_EXT or QtGui.QImage(str(p)).isNull():
                    continue
                dst = unique_name(self.folder(), p.name)
                shutil.copy2(p, dst)
                self.add_item(dst, True)
            self.save()

        def add_files(self):
            paths = W.QFileDialog.getOpenFileNames(self, T("Pictures"), str(self.win.setting("sstvtx_dir", "")),
                                                   T("Pictures") + " (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
                                                   options=W.QFileDialog.DontUseNativeDialog)[0]
            if paths:
                self.win.save_setting("sstvtx_dir", str(Path(paths[0]).parent))
                self.add_paths(paths)

        def add_current(self):
            tab = self.tab
            img = tab.source_image if tab.source_image is not None else tab.test_card(640, 496)
            dst = unique_name(self.folder(), time.strftime("TX_%Y%m%d_%H%M%S.png"))
            img.save(str(dst), "PNG")
            self.add_item(dst, True)
            self.save()

        def move(self, d):
            r = self.list.currentRow()
            if r < 0 or not 0 <= r + d < self.list.count():
                return
            self.list.blockSignals(True)
            it = self.list.takeItem(r)
            self.list.insertItem(r + d, it)
            self.list.setCurrentRow(r + d)
            self.list.blockSignals(False)
            self.save()

        def remove(self):
            r = self.list.currentRow()
            if r < 0:
                return
            it = self.list.takeItem(r)
            try:
                Path(it.data(QtCore.Qt.UserRole)).unlink()
            except OSError:
                pass
            self.save()

        def flagged(self):
            return [self.list.item(i).data(QtCore.Qt.UserRole) for i in range(self.list.count())
                    if self.list.item(i).checkState() == QtCore.Qt.Checked]

        # --- TX AUTO -------------------------------------------------------------------------------------------
        @property
        def auto_on(self):
            return self.plan is not None

        def toggle_auto(self, on):
            if on and self.plan is None:
                items = self.flagged()
                if not items:
                    self.auto_key.setChecked(False)
                    self.status.setText(T("TX AUTO: tick at least one picture"))
                    return
                self.plan = AutoPlan(items, self.every.value() * 60, self.loop.isChecked(), self.cycles.value())
                self.waiting_end = False
                self.auto_key.setText("■ " + T("STOP TX AUTO"))
                self.timer.start()
                self.tick()
            elif not on and self.plan is not None:
                self.stop_auto()

        def stop_auto(self, text=None):
            if self.plan is None:
                return
            self.plan = None
            self.waiting_end = False
            self.timer.stop()
            self.auto_key.blockSignals(True)
            self.auto_key.setChecked(False)
            self.auto_key.blockSignals(False)
            self.auto_key.setText("▶ TX AUTO")
            self.status.setText(text or T("TX AUTO stopped"))

        def tick(self):
            plan = self.plan
            if plan is None:
                return
            now = time.monotonic()
            if self.tab.on_air():
                self.waiting_end = True
                return
            if self.waiting_end:                          # a transmission has just ended
                self.waiting_end = False
                plan.ended(now)
            if plan.done():
                self.stop_auto(T("TX AUTO finished: {n} transmissions").format(n=plan.sent))
                return
            if plan.due(now):
                i, n, c, cn = plan.position()
                path = plan.take(now)
                self.select(path)
                self.tab.send_picture(path)
                self.waiting_end = self.tab.on_air()
                self.status.setText(T("TX AUTO: picture {i}/{n} · cycle {c}/{cn} on the air")
                                    .format(i=i, n=n, c=c, cn=cn or "∞"))
                return
            i, n, c, cn = plan.position()
            left = max(0, int(plan.next_at - now))
            self.status.setText(T("TX AUTO: next picture {i}/{n} · cycle {c}/{cn} in {t}")
                                .format(i=i, n=n, c=c, cn=cn or "∞", t=f"{left // 60:02d}:{left % 60:02d}"))

        def select(self, path):
            for i in range(self.list.count()):
                if self.list.item(i).data(QtCore.Qt.UserRole) == path:
                    self.list.setCurrentRow(i)
                    self.list.scrollToItem(self.list.item(i))
