"""CONVERTERS window (v0.76.0), from STATION CONTROL: transverters, upconverters and downconverters with their LO and IF. The
numbers and the rules are in converters.py; the relays of the station stay in STATION CONTROL."""
import converters as cv
import station_ctl as sc
from i18n import T
from qt import QtCore, QtGui, QtWidgets as W
from station_window import AMBER, BG, GREEN, LINE, MUTED, PANEL, RED, TEXT, YELLOW


class ChainView(W.QWidget):
    """SDR - converter - antenna, one line for TX and one for RX, with the frequencies at the centre of the range."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMinimumSize(560, 210)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(BG))
        c = self.win.current()
        w, row = self.width(), (self.height() - 12) / 2

        def text(r, s, color, px, bold=False):
            f = QtGui.QFont("Sans Serif")
            f.setPixelSize(px)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(QtGui.QColor(color))
            p.drawText(r, QtCore.Qt.AlignCenter, QtGui.QFontMetrics(f).elidedText(s, QtCore.Qt.ElideRight, int(r.width())))

        for k, side in enumerate(cv.SIDES):
            s = c[side] if c else None
            on = bool(s and c["on"])
            color = (RED if side == "tx" else GREEN) if on else MUTED
            y, h = 6 + k * row, row - 8
            if s:
                a, b = cv.antenna(s)
                f_if = (s["low"] + s["high"]) / 2
                boxes = [("SDR", f"IF {f_if:.3f} MHz", f"{s['low']:g}–{s['high']:g}"),
                         (c["name"], f"LO {s['lo']:.6f}".rstrip("0").rstrip(".") + " MHz", "IF + LO" if side == "tx" else "RF − LO"),
                         (T("ANTENNA"), f"{s['lo'] + f_if:.3f} MHz", f"{a:g}–{b:g}")]
            else:
                boxes = [("SDR", side.upper(), ""), (T("ANTENNA"), T("direct, or through the LNB") if side == "rx" else T("direct"), "")]
            bw = min(200.0, (w - 60 - 40 * (len(boxes) - 1)) / len(boxes))
            gap = (w - 60 - bw * len(boxes)) / (len(boxes) - 1)
            text(QtCore.QRectF(4, y, 46, h), side.upper(), color, 17, True)
            for i, (name, big, small) in enumerate(boxes):
                x = 54 + i * (bw + gap)
                if i:
                    x0, x1, ym = x - gap + 3, x - 3, y + h / 2
                    p.setPen(QtGui.QPen(QtGui.QColor(color), 3 if on else 1.5))
                    p.drawLine(QtCore.QPointF(x0, ym), QtCore.QPointF(x1, ym))
                    tip, d = (x1, -8) if side == "tx" else (x0, 8)
                    p.drawLine(QtCore.QPointF(tip, ym), QtCore.QPointF(tip + d, ym - 5))
                    p.drawLine(QtCore.QPointF(tip, ym), QtCore.QPointF(tip + d, ym + 5))
                r = QtCore.QRectF(x, y, bw, h)
                p.setPen(QtGui.QPen(QtGui.QColor(color if on else LINE), 1.6))
                p.setBrush(QtGui.QColor(PANEL))
                p.drawRoundedRect(r, 8, 8)
                text(QtCore.QRectF(x + 6, y + 6, bw - 12, h * .3), name, TEXT if s else MUTED, 14, True)
                text(QtCore.QRectF(x + 6, y + h * .36, bw - 12, h * .3), big, color, 15, True)
                text(QtCore.QRectF(x + 6, y + h * .66, bw - 12, h * .28), small, MUTED, 12)


class ConvertersWindow(W.QDialog):
    def __init__(self, main, parent=None):
        super().__init__(parent or main)
        self.main, self.filling = main, False
        self.path = sc.file_path(main.store)
        self.items = sc.load(self.path)["converters"]
        self.setWindowTitle("Pd4Pdx Desktop · CONVERTERS")
        v = W.QVBoxLayout(self)
        title = W.QLabel(T("CONVERTERS · transverter, upconverter, downconverter"))
        title.setStyleSheet(f"color:{YELLOW}; font-size:20px; font-weight:bold")
        v.addWidget(title)
        text = W.QLabel(T("The program always shows the frequency at the antenna; the SDR works at the IF. In a band with a "
                          "converter switched on, a TX outside its range is refused."))
        text.setWordWrap(True)
        v.addWidget(text)
        body = W.QHBoxLayout()
        v.addLayout(body, 1)
        left = W.QVBoxLayout()
        self.list = W.QListWidget()
        self.list.setMinimumWidth(330)
        self.list.currentRowChanged.connect(lambda _i: self.fill_form())
        self.list.itemChanged.connect(self.ticked)
        left.addWidget(self.list, 1)
        self.add_key = W.QPushButton("+ " + T("ADD A CONVERTER"))
        menu = W.QMenu(self.add_key)
        for plan in cv.PLANS:
            menu.addAction(plan[0]).triggered.connect(lambda _c=False, p=plan: self.add(p))
        self.add_key.setMenu(menu)
        left.addWidget(self.add_key)
        body.addLayout(left, 2)
        right = W.QVBoxLayout()
        self.view = ChainView(self)
        right.addWidget(self.view, 1)
        self.form = W.QGroupBox(T("Converter"))
        g = W.QGridLayout(self.form)
        g.addWidget(W.QLabel(T("Name")), 0, 0)
        self.name = W.QLineEdit()
        self.name.setMaxLength(28)
        self.name.textEdited.connect(self.edited)
        g.addWidget(self.name, 0, 1, 1, 3)
        for k, t in enumerate(("LO", T("IF from"), T("IF to"))):
            g.addWidget(W.QLabel(t), 1, k + 1)
        self.side = {}
        for r, s in enumerate(cv.SIDES):
            box = W.QCheckBox(s.upper())
            box.toggled.connect(self.edited)
            g.addWidget(box, r + 2, 0)
            spins = []
            for k in range(3):
                sp = W.QDoubleSpinBox()
                sp.setDecimals(6 if k == 0 else 3)
                sp.setRange(0.0, 99999.0)
                sp.setSuffix(" MHz")
                sp.setKeyboardTracking(False)
                sp.setMinimumWidth(150)
                sp.valueChanged.connect(self.edited)
                g.addWidget(sp, r + 2, k + 1)
                spins.append(sp)
            self.side[s] = (box, spins)
        self.remove_key = W.QPushButton(T("REMOVE THIS CONVERTER"))
        self.remove_key.clicked.connect(lambda _c=False: self.remove())
        g.addWidget(self.remove_key, 4, 1, 1, 3)
        right.addWidget(self.form)
        body.addLayout(right, 3)
        self.status = W.QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(24)
        v.addWidget(self.status)
        note = W.QLabel(T("Before the first TX check the drive: an SDR gives a few milliwatts, many transverters want 0.2–5 W "
                          "and others are damaged above a few milliwatts. With one IF socket for RX and TX a relay is "
                          "needed (STATION CONTROL)."))
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{AMBER}")
        v.addWidget(note)
        self.save_timer = QtCore.QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save)
        self.air_timer = QtCore.QTimer(self)
        self.air_timer.timeout.connect(self.show_state)
        self.air_timer.start(300)
        self.resize(1040, 620)
        self.fill(0)

    # --- data
    def index(self):
        i = self.list.currentRow()
        return i if 0 <= i < len(self.items) else -1

    def current(self):
        i = self.index()
        return self.items[i] if i >= 0 else None

    def fill(self, row):
        self.filling = True
        self.list.clear()
        for c in self.items:
            it = W.QListWidgetItem()
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            self.list.addItem(it)
        self.filling = False
        self.list.setCurrentRow(min(row, len(self.items) - 1))
        self.fill_form()

    def label_rows(self):
        self.filling = True
        for i, c in enumerate(self.items):
            it = self.list.item(i)
            parts = [f"{s.upper()} {cv.antenna(c[s])[0]:g}–{cv.antenna(c[s])[1]:g}" for s in cv.SIDES if c[s]]
            if len(parts) == 2 and cv.antenna(c["tx"]) == cv.antenna(c["rx"]):
                parts = ["TX RX" + parts[0][2:]]
            it.setText(c["name"] + "\n" + (" · ".join(parts) or "—"))
            it.setCheckState(QtCore.Qt.Checked if c["on"] else QtCore.Qt.Unchecked)
        self.filling = False

    def fill_form(self):
        if self.filling:
            return
        self.filling = True
        c = self.current()
        self.name.setText(c["name"] if c else "")
        for s, (box, spins) in self.side.items():
            v = c[s] if c else None
            box.setChecked(v is not None)
            for sp, k in zip(spins, ("lo", "low", "high")):
                if v is not None or c is None:
                    sp.setValue(v[k] if v else 0.0)
        self.filling = False
        self.label_rows()
        self.show_state()

    def show_state(self):
        c, air = self.current(), bool(self.main.tx_on_air())
        self.form.setEnabled(c is not None and not air)
        self.list.setEnabled(not air)
        self.add_key.setEnabled(not air)
        for box, spins in self.side.values():
            for sp in spins:
                sp.setEnabled(box.isChecked())
        why = cv.problem(self.items, self.index()) if c else ""
        text, color = (T("not during a TX"), AMBER) if air else ("", TEXT) if c is None else (T(why), RED) if why else \
            (T("ON: used from now"), GREEN) if c["on"] else (T("OFF: tick it in the list to use it"), MUTED)
        if (text, color) != getattr(self, "_shown", None):
            self._shown = (text, color)
            self.status.setText(text)
            self.status.setStyleSheet(f"color:{color}; font-weight:bold")
        self.view.update()

    def edited(self, *_a):
        c = self.current()
        if self.filling or c is None:
            return
        c["name"] = self.name.text().strip() or "LO"
        for s, (box, spins) in self.side.items():
            c[s] = {k: round(sp.value(), 6) for sp, k in zip(spins, ("lo", "low", "high"))} if box.isChecked() else None
        if c["on"] and cv.problem(self.items, self.index()):
            c["on"] = False                               # never half working: tick it again when it is right
        self.changed()

    def ticked(self, it):
        i = self.list.row(it)
        if self.filling or not 0 <= i < len(self.items):
            return
        on = it.checkState() == QtCore.Qt.Checked
        self.items[i]["on"] = on and not cv.problem(self.items, i)
        self.list.setCurrentRow(i)
        self.changed()

    def changed(self):
        self.label_rows()
        self.show_state()
        self.save_timer.start(300)

    def add(self, plan):
        self.items.append(cv.from_plan(plan))
        self.fill(len(self.items) - 1)
        self.changed()

    def remove(self):
        i = self.index()
        if i >= 0:
            del self.items[i]
            self.fill(max(0, i - 1))
            self.changed()

    def save(self):
        if self.main.tx_on_air():                         # never under a TX: after it
            self.save_timer.start(500)
            return
        d = sc.load(self.path)
        d["converters"] = self.items
        try:
            sc.save(self.path, d)
        except OSError as e:
            self.status.setText(str(e))
            return
        self.main.converters_apply(self.items)

    def done(self, r):
        if self.save_timer.isActive():
            self.save_timer.stop()
            self.save()
        super().done(r)
