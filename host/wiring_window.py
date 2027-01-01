"""v0.80.0: wiring diagram of a relay (STATION CONTROL > WIRING DIAGRAM): board, driver, resistors, diode, coil or control inputs, pins,
supply and fuse, drawn from the data of wiring.py while they are typed. Nothing here moves a relay."""
import copy
from functools import partial

import wiring as wr
from i18n import T
from qt import QtCore, QtGui, QtWidgets as W
from station_window import AMBER, BG, CYAN, GREEN, LINE, MUTED, PANEL, RED, TEXT, YELLOW

RF, PF, CO = QtCore.QRectF, QtCore.QPointF, QtGui.QColor
MID = QtCore.Qt.AlignCenter
LEFT = QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter
RIGHT = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter
VW, VH = 1100.0, 600.0
Y_PLUS, Y1, Y2, Y_MINUS = 150.0, 240.0, 350.0, 430.0      # height of the pins of the relay
RX0 = 640.0                                                # left side of the relay


def n(v, unit=""):
    return f"{v:g}" + (f" {unit}" if unit else "")


class Drawing(W.QWidget):
    clicked = QtCore.pyqtSignal(str)

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMinimumSize(560, 306)
        self.setMouseTracking(True)
        self.spots = []                                    # (rectangle, field)

    def scale(self, w, h):
        k = min(w / VW, h / VH)
        return k, (w - VW * k) / 2, (h - VH * k) / 2

    def spot(self, pos):
        k, dx, dy = self.scale(self.width(), self.height())
        q = PF((pos.x() - dx) / k, (pos.y() - dy) / k)
        return next((f for r, f in reversed(self.spots) if r.contains(q)), "")

    def mouseMoveEvent(self, e):
        self.setCursor(QtCore.Qt.PointingHandCursor if self.spot(e.pos()) else QtCore.Qt.ArrowCursor)

    def mousePressEvent(self, e):
        f = self.spot(e.pos())
        if f:
            self.clicked.emit(f)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        self.render_to(p, self.width(), self.height())
        p.end()

    def render_to(self, p, w, h):
        p.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.TextAntialiasing)
        p.fillRect(RF(0, 0, w, h), CO(BG))
        k, dx, dy = self.scale(w, h)
        p.translate(dx, dy)
        p.scale(k, k)
        self.p, self.spots = p, []
        self.draw(self.win.w, self.win.tx)

    # --- pieces
    def text(self, x, y, w, h, s, color=TEXT, px=15, bold=False, al=LEFT, field=""):
        f = QtGui.QFont("Segoe UI")
        f.setStyleHint(QtGui.QFont.SansSerif)
        f.setBold(bold)
        f.setPixelSize(px)
        while px > 10 and QtGui.QFontMetricsF(f).horizontalAdvance(s) > w:
            px -= 1
            f.setPixelSize(px)
        self.p.setFont(f)
        self.p.setPen(CO(color))
        self.p.drawText(RF(x, y, w, h), al, QtGui.QFontMetricsF(f).elidedText(s, QtCore.Qt.ElideRight, w))
        if field:
            self.spots.append((RF(x, y, w, h), field))

    def pen(self, color, w=2.5, style=QtCore.Qt.SolidLine):
        self.p.setPen(QtGui.QPen(CO(color), w, style, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
        self.p.setBrush(QtCore.Qt.NoBrush)

    def line(self, color, *pts):
        self.pen(color)
        self.p.drawPolyline(QtGui.QPolygonF([PF(*q) for q in pts]))

    def dot(self, x, y, color):
        self.p.setPen(QtCore.Qt.NoPen)
        self.p.setBrush(CO(color))
        self.p.drawEllipse(PF(x, y), 4, 4)

    def box(self, x, y, w, h, color=LINE, fill=PANEL, style=QtCore.Qt.SolidLine, r=8):
        self.p.setPen(QtGui.QPen(CO(color), 2, style))
        self.p.setBrush(CO(fill) if fill else QtCore.Qt.NoBrush)
        self.p.drawRoundedRect(RF(x, y, w, h), r, r)

    def ground(self, x, y, color=MUTED):
        self.line(color, (x, y), (x, y + 12))
        for i, a in enumerate((12, 7, 3)):
            self.line(color, (x - a, y + 12 + i * 5), (x + a, y + 12 + i * 5))

    def plus(self, x, y, s, color=RED):
        self.line(color, (x, y), (x, y - 14))
        self.line(color, (x - 9, y - 14), (x + 9, y - 14))
        self.text(x - 40, y - 34, 80, 18, s, color, 13, True, MID)

    def resistor(self, x, y, color, value, field):
        self.box(x, y - 9, 46, 18, color, BG, r=2)
        self.text(x - 20, y - 31, 86, 20, n(value, "Ω"), YELLOW, 14, True, MID)
        self.spots.append((RF(x - 10, y - 32, 66, 44), field))

    def pin(self, x, y, s, field, color=TEXT):
        self.box(x - 21, y - 13, 42, 26, "#c9a24a", "#2b2410", r=5)
        self.text(x - 19, y - 12, 38, 24, s, color, 14, True, MID, field)

    def diode(self, x, y, color, up):
        d = -1 if up else 1                                # the bar on the positive side
        self.pen(color)
        self.p.setBrush(CO(BG))
        self.p.drawPolygon(QtGui.QPolygonF([PF(x - 9 * d, y - 9), PF(x - 9 * d, y + 9), PF(x + 9 * d, y)]))
        self.line(color, (x + 9 * d, y - 10), (x + 9 * d, y + 10))

    # --- the whole
    def draw(self, w, tx):
        bi, coil, low = w["kind"] == "bistable", w["drive"] == "coil", w["active"] == "gnd"
        on1, on2 = tx, bi and not tx
        hot = lambda on: YELLOW if on else "#5b6678"     # noqa: E731
        lanes = [(Y1, on1, "TX", "g_tx", "p_tx")] + ([(Y2, on2, "RX", "g_rx", "p_rx")] if bi else [])
        # supply and fuse
        self.box(30, 24, 190, 76, RED)
        self.text(42, 30, 166, 24, T("POWER SUPPLY"), RED, 15, True, field="supply_v")
        self.text(42, 56, 166, 30, f"{n(w['supply_v'], 'V')} · {n(w['supply_a'], 'A')}", TEXT, 20, True, field="supply_v")
        rail = 62
        self.line(RED, (220, rail), (300, rail))
        if w["fuse_a"]:
            self.box(300, rail - 10, 60, 20, RED, BG, r=9)
            self.line(RED, (300, rail), (360, rail))
            self.text(280, rail - 33, 100, 20, T("FUSE") + " " + n(w["fuse_a"], "A"), YELLOW, 14, True, MID, "fuse_a")
        else:
            self.line(RED, (300, rail), (360, rail))
            self.text(280, rail - 30, 100, 20, T("NO FUSE"), AMBER, 14, True, MID, "fuse_a")
        need_plus = low or not coil
        need_minus = not low or not coil
        if need_plus:
            self.line(RED, (360, rail), (590, rail), (590, Y_PLUS), (RX0 - 21, Y_PLUS))
        else:
            self.line(RED, (360, rail), (420, rail))
            self.text(428, rail - 12, 180, 24, T("to the driver"), RED, 14, True)
        # board
        self.box(30, 180, 190, 290, CYAN)
        self.text(42, 186, 166, 24, T(wr.SPEC["board"][2][w["board"]]), CYAN, 15, True, field="board")
        self.text(42, 430, 120, 28, "GND", TEXT, 14, True)
        self.line(MUTED, (125, 470), (125, 480))
        self.ground(125, 480)
        # one lane for each control
        for y, on, name, g, pn in lanes:
            self.pin(200, y, "", g)
            self.text(42, y - 14, 134, 28, w[g], YELLOW if on else TEXT, 17, True, RIGHT, g)
            c = hot(on)
            self.driver(w, y, c)
            if w["r_pin"]:
                self.line(c, (440, y), (500, y))
                self.resistor(500, y, c, w["r_pin"], "r_pin")
                self.line(c, (546, y), (RX0 - 21, y))
            else:
                self.line(c, (440, y), (RX0 - 21, y))
        # relay
        self.box(RX0, 110, 430, 440, GREEN if not tx else RED, PANEL, r=12)
        self.text(RX0 + 30, 116, 380, 26, self.win.title, TEXT, 18, True)
        self.text(RX0 + 240, 142, 180, 20, T("BISTABLE") if bi else T("NORMAL"), YELLOW, 14, True, RIGHT, "kind")
        if need_plus:
            self.pin(RX0, Y_PLUS, w["p_plus"], "p_plus")
        if need_minus:
            self.pin(RX0, Y_MINUS, w["p_minus"], "p_minus")
            self.line(MUTED, (RX0 - 21, Y_MINUS), (590, Y_MINUS), (590, Y_MINUS + 22))
            self.ground(590, Y_MINUS + 22)
        bus = RX0 + 190
        for y, on, name, g, pn in lanes:
            self.pin(RX0, y, w[pn], pn)
        if coil:
            top = Y_PLUS if low else Y_MINUS
            col = RED if low else MUTED
            ys = [q[0] for q in lanes]
            self.line(col, (RX0 + 21, top), (bus, top), (bus, max(ys) if low else min(ys)))
            for y, on, name, g, pn in lanes:
                c = hot(on)
                self.line(c, (RX0 + 21, y), (RX0 + 80, y))
                self.pen(c, 3)
                path = QtGui.QPainterPath(PF(RX0 + 80, y))
                for i in range(4):
                    path.arcTo(RF(RX0 + 80 + i * 18, y - 9, 18, 18), 180, -180)
                self.p.drawPath(path)
                self.line(c, (RX0 + 152, y), (bus, y))
                self.dot(bus, y, col)
                self.text(RX0 + 60, y + 10, 120, 20, f"{T('COIL')} {name}" if bi else T("COIL"), c if on else MUTED, 13, True, MID, "coil_v")
                if w["diode"] != "none":
                    dy = y - 34
                    dc = TEXT if w["diode"] == "ext" else MUTED
                    self.line(dc, (RX0 + 50, y), (RX0 + 50, dy), (RX0 + 170, dy), (RX0 + 170, y))
                    self.diode(RX0 + 110, dy, dc, not low)
                    self.spots.append((RF(RX0 + 90, dy - 14, 40, 28), "diode"))
            self.text(RX0 + 30, 452, 180, 20, f"{n(w['coil_v'], 'V')} ({n(w['v_min'])}–{n(w['v_max'])}) · {n(w['coil_ma'], 'mA')}", YELLOW, 15, True, field="coil_v")
        else:
            self.box(RX0 + 50, Y_PLUS + 22, 150, Y_MINUS - Y_PLUS - 10, MUTED, BG)
            self.text(RX0 + 56, 300 if not bi else 272, 138, 22, T("ELECTRONICS"), TEXT, 14, True, MID, "drive")
            self.text(RX0 + 56, 322 if not bi else 294, 138, 20, f"{n(w['v_min'])}–{n(w['v_max'])} V", YELLOW, 14, True, MID, "v_min")
            for y, on, *_r in lanes:
                self.line(hot(on), (RX0 + 21, y), (RX0 + 50, y))
            self.line(RED, (RX0 + 21, Y_PLUS), (RX0 + 125, Y_PLUS), (RX0 + 125, Y_PLUS + 22))
            self.line(MUTED, (RX0 + 21, Y_MINUS), (RX0 + 50, Y_MINUS))
        # the coax contact
        cx, c0 = RX0 + 400, RX0 + 268
        self.text(c0 - 46, 174, 190, 20, T("RF CONTACT"), MUTED, 13, True, MID)
        for y, name, on in ((240, "TX", tx), (350, "RX", not tx)):
            self.ring(c0, y, (RED if tx else GREEN) if on else "#5b6678")
            self.text(c0 - 20, y - 36, 40, 20, name, (RED if tx else GREEN) if on else MUTED, 15, True, MID)
        self.ring(cx, 295, RED if tx else GREEN)
        self.text(cx - 32, 310, 64, 20, "ANT", TEXT, 14, True, MID)
        self.pen(RED if tx else GREEN, 6)
        self.p.drawLine(PF(cx - 14, 295), PF(c0 + 14, 240 if tx else 350))
        # position contacts
        if w["sense"] == "yes":
            self.text(RX0 + 30, 482, 190, 20, T("POSITION CONTACTS"), MUTED, 13, True, LEFT, "sense")
            xs = ((RX0 + 60, "p_sc", "C"), (RX0 + 190, "p_stx", "TX"), (RX0 + 320, "p_srx", "RX"))
            for x, f, name in xs:
                self.pin(x, 524, w[f], f)
                self.text(x + 26, 512, 60, 24, name, TEXT if name == "C" or (name == "TX") == tx else MUTED, 14, True)
        self.text(30, 560, 1040, 30, w["note"] or T("Click on a part to change it"), MUTED, 15)
        state = T("TX") if tx else (T("RX") if bi else T("RX, at rest"))
        self.text(440, 480, 190, 30, T("Shown:") + " " + state, RED if tx else GREEN, 17, True, MID)

    def ring(self, x, y, color):
        self.p.setPen(QtGui.QPen(CO("#c9a24a"), 3))
        self.p.setBrush(CO("#2b2410"))
        self.p.drawEllipse(PF(x, y), 12, 12)
        self.dot(x, y, color)

    def driver(self, w, y, c):
        """From the pin of the board (221) to x = 440."""
        d, r = w["driver"], w["r_drive"]
        gnd, sup = w["active"] == "gnd", n(w["supply_v"], "V")
        self.spots.append((RF(300, y - 38, 140, 76), "driver"))
        if d == "none":
            self.line(c, (221, y), (440, y))
            return
        x = 221
        if d not in ("module", "own") and r:
            self.line(c, (x, y), (236, y))
            self.resistor(236, y, c, r, "r_drive")
            x = 282
        self.line(c, (x, y), (320, y))
        if d in ("npn", "nmos"):
            self.pen(c)
            self.p.setBrush(CO(BG))
            self.p.drawEllipse(PF(346, y), 30, 30)
            self.line(c, (320, y), (336, y))
            self.line(c, (336, y - 15), (336, y + 15))
            if d == "nmos":
                self.line(c, (342, y - 15), (342, y + 15))
            a = 342 if d == "nmos" else 336
            self.line(c, (a, y - 7), (360, y - 18), (360, y - 30), (400, y - 30), (400, y), (440, y))
            self.line(c, (a, y + 7), (360, y + 18), (360, y + 30))
            self.ground(360, y + 30)
            self.text(378, y + 8, 60, 20, "NPN" if d == "npn" else "N-MOS", TEXT, 13, True)
        elif d == "opto":
            self.box(320, y - 32, 90, 64, c, BG)
            self.diode(338, y - 6, c, False)
            self.ground(338, y + 32)
            self.line(c, (338, y + 4), (338, y + 32))
            self.line(CYAN, (356, y - 4), (370, y - 4))
            self.line(c, (378, y - 16), (378, y + 14))
            if gnd:
                self.line(c, (378, y - 8), (392, y - 20), (424, y - 20), (424, y), (440, y))
                self.line(c, (378, y + 6), (392, y + 18), (392, y + 32))
                self.ground(392, y + 32)
            else:
                self.line(c, (378, y - 8), (392, y - 18), (392, y - 32))
                self.plus(392, y - 32, sup)
                self.line(c, (378, y + 6), (392, y + 18), (424, y + 18), (424, y), (440, y))
            self.text(318, y + 33 if not gnd else y - 52, 96, 18, T("OPTO"), TEXT, 13, True, MID)
        else:
            self.box(320, y - 32, 110, 64, c, BG)
            if d == "high":
                self.plus(375, y - 32, sup)
            self.line(c, (430, y), (440, y))
            a, b = {"high": ("NPN + PNP", T("high side")), "module": (T("RELAY MODULE"), T("contact")), "own": (T("MY HARDWARE"), T("transparent"))}[d]
            self.text(324, y - 24, 102, 22, a, TEXT, 14, True, MID)
            self.text(324, y, 102, 20, b, MUTED, 12, False, MID)
            if d == "module":
                if gnd:
                    self.ground(375, y + 32)
                else:
                    self.plus(375, y - 32, sup)


class WiringWindow(W.QDialog):
    """Of the output chosen in STATION CONTROL. The data go in its setup; the relays of the library can be kept."""

    def __init__(self, station, o):
        super().__init__(station)
        self.station, self.o = station, o
        self.w = wr.clean(o.get("wiring")) or wr.first(o)
        self.title, self.tx, self.filling = o["name"], False, False
        self.setWindowTitle("Pd4Pdx Desktop · " + T("WIRING DIAGRAM") + " · " + o["name"])
        v = W.QVBoxLayout(self)
        top = W.QHBoxLayout()
        self.lib = W.QPushButton(T("START FROM A RELAY"))
        self.menu = W.QMenu(self.lib)
        self.menu.aboutToShow.connect(self.fill_menu)
        self.lib.setMenu(self.menu)
        top.addWidget(self.lib)
        self.show_key = W.QPushButton()
        self.show_key.clicked.connect(lambda *_a: self.turn())
        top.addWidget(self.show_key)
        top.addStretch(1)
        self.keys = [self.lib, self.show_key]
        for text, fn in ((T("KEEP IN THE LIBRARY") + "…", self.keep), (T("SAVE THE PICTURE") + "…", self.picture), (T("CLOSE"), self.accept)):
            b = W.QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda *_a, fn=fn: fn())
            top.addWidget(b)
            self.keys.append(b)
        v.addLayout(top)
        body = W.QHBoxLayout()
        left = W.QVBoxLayout()
        self.pic = Drawing(self)
        self.pic.clicked.connect(self.go)
        left.addWidget(self.pic, 5)
        self.news = W.QTextBrowser()
        left.addWidget(self.news, 2)
        body.addLayout(left, 7)
        self.area = W.QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        form = W.QWidget()
        f = self.form = W.QFormLayout(form)
        f.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        self.fields = {}
        for title, keys in wr.GROUPS:
            lab = W.QLabel(T(title))
            lab.setStyleSheet(f"color:{YELLOW}; font-weight:bold")
            f.addRow(lab)
            for k in keys:
                kind, _default, more, label = wr.SPEC[k]
                if kind == "choice":
                    x = W.QComboBox()
                    x.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
                    for a, t in more.items():
                        x.addItem(T(t), a)
                    x.activated.connect(lambda _i, k=k, x=x: self.put(k, x.currentData()))
                elif kind == "num":
                    x = W.QDoubleSpinBox()
                    x.setRange(0, 1e6)
                    x.setDecimals(0 if more in ("Ω", "ms") else 2)
                    x.setSuffix(" " + more)
                    x.setKeyboardTracking(False)
                    x.valueChanged.connect(partial(self.put, k))
                else:
                    x = W.QLineEdit()
                    x.setMaxLength(200 if k == "note" else 16)
                    x.textEdited.connect(partial(self.put, k))
                x.setFocusPolicy(QtCore.Qt.StrongFocus)
                x.installEventFilter(self)
                lab = W.QLabel(T(label))
                lab.setWordWrap(True)
                lab.setFixedWidth(190)
                lab.setMinimumHeight(lab.heightForWidth(190))
                f.addRow(lab, x)
                self.fields[k] = x
        self.area.setWidget(form)
        self.area.setMinimumWidth(480)
        body.addWidget(self.area, 3)
        v.addLayout(body, 1)
        self.fill()
        self.resize(1480, 820)

    def eventFilter(self, o, e):
        if e.type() == QtCore.QEvent.Wheel and not o.hasFocus():       # the wheel scrolls the form
            e.ignore()
            return True
        return super().eventFilter(o, e)

    def fill(self):
        self.filling = True
        for k, x in self.fields.items():
            kind = wr.SPEC[k][0]
            if kind == "choice":
                x.setCurrentIndex(x.findData(self.w[k]))
            elif kind == "num":
                x.setValue(self.w[k])
            else:
                x.setText(self.w[k])
        self.filling = False
        self.refresh()

    def refresh(self):
        on = set(wr.used(self.w))
        for k, x in self.fields.items():
            self.form.setRowVisible(x, k in on)
        self.show_key.setText(T("SHOW RX") if self.tx else T("SHOW TX"))
        mark = {"bad": ("✖", RED), "warn": ("⚠", AMBER), "ok": ("✓", GREEN), "info": ("•", TEXT)}
        rows = sorted(wr.check(self.w, self.o), key=lambda r: list(mark).index(r[0]))
        html = "".join(f"<div style='color:{mark[a][1]}'><b>{mark[a][0]}</b> {T(t).format(**x)}</div>" for a, t, x in rows)
        self.news.setHtml(f"<div style='font-size:15px'>{html}<div style='color:{MUTED}'>" +
                          T("Calculated from the data typed here: check the data sheet of the relay before connecting it.") + "</div></div>")
        self.pic.update()

    def put(self, k, v):
        if self.filling or self.w[k] == v:
            return
        self.w = wr.clean({**self.w, k: v})
        self.save()

    def save(self):
        self.station.put_wiring(self.o, copy.deepcopy(self.w))
        self.refresh()

    def turn(self):
        self.tx = not self.tx
        self.refresh()

    def go(self, k):
        x = self.fields[k]
        if self.form.isRowVisible(x):
            self.area.ensureWidgetVisible(x, 20, 120)
            x.setFocus()
            if hasattr(x, "selectAll"):
                x.selectAll()

    # --- library
    def fill_menu(self):
        self.menu.clear()
        for name, x in wr.PRESETS.items():
            self.menu.addAction(T(name)).triggered.connect(lambda *_a, x=x: self.start(x))
        mine = self.station.d["wirings"]
        if mine:
            self.menu.addSeparator()
            for name, x in mine.items():
                self.menu.addAction("★ " + name).triggered.connect(lambda *_a, x=x: self.start(x))
            sub = self.menu.addMenu(T("DELETE FROM THE LIBRARY"))
            for name in mine:
                sub.addAction("★ " + name).triggered.connect(lambda *_a, name=name: self.station.keep_wiring(name, None))

    def start(self, x):
        """The relay changes; board and its pins stay those of this output."""
        here = {k: self.w[k] for k in ("board", "g_tx", "g_rx")}
        self.w = wr.clean({**x, **here})
        self.save()
        self.fill()

    def keep(self):
        name, ok = W.QInputDialog.getText(self, T("KEEP IN THE LIBRARY"), T("Name of the relay"), W.QLineEdit.Normal, self.title)
        name = " ".join(str(name).split())[:40]
        if ok and name:
            self.station.keep_wiring(name, copy.deepcopy(self.w))

    def picture(self):
        fn = W.QFileDialog.getSaveFileName(self, T("SAVE THE PICTURE"), "wiring.png", "PNG (*.png)")[0]
        if fn:
            self.image().save(fn)

    def image(self):
        im = QtGui.QImage(2200, 1200, QtGui.QImage.Format_RGB32)
        p = QtGui.QPainter(im)
        self.pic.render_to(p, 2200, 1200)
        p.end()
        self.pic.update()
        return im
