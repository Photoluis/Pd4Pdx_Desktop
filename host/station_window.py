"""STATION CONTROL window (v0.73.0): named setups, outputs, sequence, PDX STATION boards. The engine is station_ctl.py."""
import copy
import os
import threading
import time
from functools import partial

import ptt_relay
import station_ctl as sc
from i18n import T
from qt import QtCore, QtGui, QtWidgets as W

BG, PANEL, LINE, TEXT, MUTED = "#07090d", "#0f141d", "#2a3445", "#f6edd3", "#8f98a6"
YELLOW, CYAN, RED, GREEN, AMBER = "#ffd21f", "#38d6ff", "#ff4b3a", "#32ff6e", "#ff9a1f"
INSTALLER = "https://photoluis.github.io/Pd4Pdx_Desktop/install/station.html"
DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "install")
FW_FILES = {"ESP32": "firmware/station/esp32.bin", "ESP32-C3": "firmware/station/esp32c3.bin",
            "ESP8266": "firmware/station/esp8266.bin"}
# usual GPIO of the relay boards: (text, chip, pins, level that switches the relay on)
PIN_SETS = [("ESP32 · 4 · GPIO 25 26 27 32", "ESP32", "25,26,27,32", "LOW"),
            ("ESP32 · 8 · GPIO 25 26 27 32 33 16 17 18", "ESP32", "25,26,27,32,33,16,17,18", "LOW"),
            ("ESP32-C3 · 4 · GPIO 4 5 6 7", "ESP32-C3", "4,5,6,7", "LOW"),
            ("D1 mini / NodeMCU · 4 · D1 D2 D5 D6", "ESP8266", "5,4,14,12", "LOW"),
            ("ESP-01 · 1 · GPIO 0", "ESP8266", "0", "LOW")]


def role_text(r):
    return {"tx": T("TX (sequence)"), "rx": T("RX only (preamplifier)"), "manual": T("By hand (antenna, power)")}[r]


class Rows(W.QWidget):
    """The outputs: LED, name, wire, state key."""
    picked = QtCore.pyqtSignal(int)
    switched = QtCore.pyqtSignal(int)
    H = 58

    def __init__(self, win):
        super().__init__()
        self.win = win

    def fit(self):
        self.setMinimumHeight(max(1, len(self.win.outs())) * self.H + 8)
        self.update()

    def key_rect(self, i):
        w = min(150, self.width() * 34 // 100)
        return QtCore.QRect(self.width() - w - 14, 4 + i * self.H + 11, w, 34)

    def mousePressEvent(self, e):
        i = (e.pos().y() - 4) // self.H
        if 0 <= i < len(self.win.outs()):
            self.picked.emit(i)
            if self.key_rect(i).contains(e.pos()) and self.win.outs()[i]["role"] == "manual":
                self.switched.emit(i)

    def text(self, p, r, s, color, px, bold=False, align=QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter):
        f = QtGui.QFont(self.font())
        f.setBold(bold)
        f.setPixelSize(px)
        p.setFont(f)
        p.setPen(QtGui.QColor(color))
        p.drawText(r, align, QtGui.QFontMetrics(f).elidedText(s, QtCore.Qt.ElideRight, r.width()))

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(BG))
        ctl = self.win.controller()
        for i, o in enumerate(self.win.outs()):
            r = QtCore.QRectF(6, 4 + i * self.H, self.width() - 12, self.H - 6)
            state, err = self.win.state(i)
            tx = o["role"] == "tx"
            color = RED if err else MUTED if state is None else (RED if tx else YELLOW) if state else GREEN if tx else MUTED
            p.setPen(QtGui.QPen(QtGui.QColor(CYAN if i == self.win.current else LINE), 2 if i == self.win.current else 1))
            p.setBrush(QtGui.QColor(PANEL))
            p.drawRoundedRect(r, 9, 9)
            dot = QtCore.QPointF(r.left() + 20, r.center().y())
            p.setPen(QtCore.Qt.NoPen)
            if state and not err:
                halo = QtGui.QColor(color)
                halo.setAlpha(60)
                p.setBrush(halo)
                p.drawEllipse(dot, 12, 12)
            p.setBrush(QtGui.QColor(color if (state is not None or err) else "#39414e"))
            p.drawEllipse(dot, 6.5, 6.5)
            k = self.key_rect(i)
            x = int(r.left()) + 42
            self.text(p, QtCore.QRect(x, int(r.top()) + 5, k.left() - x - 8, 22), o["name"], TEXT, 16, True)
            wire = self.win.wire(o) + (f" · {T('group')} {o['group']}" if o["role"] == "manual" and o["group"] else "")
            self.text(p, QtCore.QRect(x, int(r.top()) + 27, k.left() - x - 8, 20), T(err) if err else wire,
                      RED if err else MUTED, 13)
            if ctl is None:
                label = {"tx": "TX", "rx": "RX", "manual": T("BY HAND")}[o["role"]]
            elif state is None:
                label = "—"
            else:
                label = (("TX" if state else T("AT REST")) if tx else (T("ON") if state else T("OFF")))
            on = state is not None and not err and (state or tx)
            p.setPen(QtGui.QPen(QtGui.QColor(color if on else LINE), 2 if on else 1))
            p.setBrush(QtGui.QColor("#1b2230" if o["role"] == "manual" else "#0b0f16"))
            p.drawRoundedRect(QtCore.QRectF(k), 7, 7)
            self.text(p, k.adjusted(6, 0, -6, 0), label, color if on else TEXT, 14, True, QtCore.Qt.AlignCenter)


class Sequence(W.QWidget):
    """RX -> TX -> RX: a line for each relay, and the RF inside them."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMinimumHeight(150)

    def lanes(self):
        s = self.win.setup()
        outs = [o for o in s["outputs"] if o["role"] != "manual"] if s else []
        rf = max([o["on_ms"] for o in outs], default=0) + (s["rf_gap_ms"] if s else 0)
        return outs, rf, max([o["off_ms"] for o in outs], default=0)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(QtGui.QColor(LINE), 1))
        p.setBrush(QtGui.QColor(PANEL))
        p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)
        outs, rf, tail = self.lanes()
        f = QtGui.QFont(self.font())
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        fm = QtGui.QFontMetrics(f)
        n = len(outs) + 1
        x0, x1 = 12 + min(150, self.width() // 4), self.width() - 14
        full0, full1, x0, x1 = x0, x1, x0 + 30, x1 - 30        # a piece of reception before and after
        mid = (x1 - x0) * .24                                 # the RF lasts as long as you want: fixed width
        k = (x1 - x0 - mid) / max(1.0, rf + tail + 1.0)
        h = min(30.0, (self.height() - 34) / n)
        ctl = self.win.controller()
        keyed = ctl is not None and ctl.keyed
        for i, o in enumerate(outs + [None]):
            y = 10 + i * h
            name = o["name"] if o else "RF"
            p.setPen(QtGui.QColor(TEXT))
            p.drawText(QtCore.QRectF(12, y, full0 - 20, h), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                       fm.elidedText(name, QtCore.Qt.ElideRight, int(full0 - 20)))
            lane = QtCore.QRectF(full0, y + h * .2, full1 - full0, h * .6)
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor("#1a2230"))
            p.drawRoundedRect(lane, 4, 4)
            a = x0 + (o["on_ms"] if o else rf) * k
            b = x0 + rf * k + mid + (o["off_ms"] * k if o else 0)
            col = QtGui.QColor(RED if o is None else CYAN if o["role"] == "tx" else GREEN)
            if not keyed:
                col = col.darker(150)
            p.setBrush(col)
            if o is not None and o["role"] == "rx":           # on in reception: before and after
                p.drawRoundedRect(QtCore.QRectF(full0, lane.top(), a - full0, lane.height()), 4, 4)
                p.drawRoundedRect(QtCore.QRectF(b, lane.top(), full1 - b, lane.height()), 4, 4)
            else:
                p.drawRoundedRect(QtCore.QRectF(a, lane.top(), max(2.0, b - a), lane.height()), 4, 4)
        p.setPen(QtGui.QColor(MUTED))
        y = 10 + n * h
        p.drawText(QtCore.QRectF(x0, y, 80, 20), QtCore.Qt.AlignLeft, "0 ms")
        p.drawText(QtCore.QRectF(x0 + rf * k + 4, y, mid, 20), QtCore.Qt.AlignLeft, f"RF +{rf} ms")
        p.drawText(QtCore.QRectF(full1 - 130, y, 130, 20), QtCore.Qt.AlignRight, f"{T('end')} +{tail} ms")


class StationWindow(W.QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.path = sc.file_path(main.store)
        self.d = sc.load(self.path)
        self.current, self.filling, self.message, self.busy = 0, False, "", False
        self.setWindowTitle("Pd4Pdx Desktop · STATION CONTROL")
        v = W.QVBoxLayout(self)
        top = W.QHBoxLayout()
        title = W.QLabel("STATION CONTROL")
        title.setStyleSheet(f"color:{YELLOW}; font-size:20px; font-weight:bold")
        top.addWidget(title)
        top.addStretch(1)
        self.on_key = W.QPushButton()
        self.on_key.setCheckable(True)
        self.on_key.clicked.connect(self.toggle_on)
        top.addWidget(self.on_key)
        v.addLayout(top)
        row = W.QHBoxLayout()
        row.addWidget(W.QLabel(T("Station setup")))
        self.combo = W.QComboBox()
        self.combo.setMinimumWidth(220)
        self.combo.activated.connect(self.choose)
        row.addWidget(self.combo, 1)
        self.setup_keys = []
        for text, fn in ((T("NEW"), self.new), (T("SAVE AS"), self.save_as), (T("RENAME"), self.rename),
                         (T("DELETE"), self.delete)):
            b = W.QPushButton(text)
            b.clicked.connect(partial(self.call, fn))
            row.addWidget(b)
            self.setup_keys.append(b)
        v.addLayout(row)
        self.status = W.QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(24)
        v.addWidget(self.status)
        body = W.QHBoxLayout()
        left = W.QVBoxLayout()
        self.rows = Rows(self)
        self.rows.picked.connect(self.pick)
        self.rows.switched.connect(self.switch)
        area = W.QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(self.rows)
        area.setFrameShape(W.QFrame.NoFrame)
        left.addWidget(area, 1)
        keys = W.QHBoxLayout()
        self.add_key = W.QPushButton("+ " + T("ADD AN OUTPUT"))
        self.add_key.clicked.connect(partial(self.call, self.add))
        keys.addWidget(self.add_key)
        self.boards_key = W.QPushButton(T("ESP32 / ESP8266 BOARDS") + "…")
        self.boards_key.clicked.connect(partial(self.call, self.open_boards))
        keys.addWidget(self.boards_key)
        self.conv_key = W.QPushButton(T("CONVERTERS · LO / IF") + "…")          # v0.76.0
        self.conv_key.clicked.connect(partial(self.call, self.open_converters))
        left.addWidget(self.conv_key)
        left.addLayout(keys)
        body.addLayout(left, 5)
        right = W.QVBoxLayout()
        self.seq = Sequence(self)
        right.addWidget(self.seq, 1)
        gap = W.QHBoxLayout()
        gap.addWidget(W.QLabel(T("Last relay → RF")))
        self.gap = self.spin()
        self.gap.valueChanged.connect(self.edited)
        gap.addWidget(self.gap)
        gap.addStretch(1)
        self.test_key = W.QPushButton(T("TRY THE SEQUENCE (no RF)"))
        self.test_key.clicked.connect(partial(self.call, self.test))
        gap.addWidget(self.test_key)
        right.addLayout(gap)
        self.form_box = W.QGroupBox(T("Output"))
        f = W.QFormLayout(self.form_box)
        self.name = W.QLineEdit()
        self.name.setMaxLength(24)
        f.addRow(T("Name"), self.name)
        self.role = W.QComboBox()
        for r in sc.ROLES:
            self.role.addItem(role_text(r), r)
        f.addRow(T("Use"), self.role)
        self.wire_box = W.QComboBox()
        f.addRow(T("Connection"), self.wire_box)
        self.pin = W.QComboBox()
        f.addRow(T("Line / relay"), self.pin)
        self.invert = W.QCheckBox(T("Inverted (line low = on)"))
        f.addRow("", self.invert)
        self.group = W.QLineEdit()
        self.group.setMaxLength(16)
        self.group.setPlaceholderText(T("e.g. ANT: only one on at a time"))
        f.addRow(T("Group"), self.group)
        times = W.QHBoxLayout()
        self.on_ms, self.off_ms = self.spin(), self.spin()
        for text, w in ((T("switched after"), self.on_ms), (T("back after"), self.off_ms)):
            times.addWidget(W.QLabel(text))
            times.addWidget(w)
        times.addStretch(1)
        f.addRow(T("Times"), times)
        self.remove_key = W.QPushButton(T("REMOVE THIS OUTPUT"))
        self.remove_key.clicked.connect(partial(self.call, self.remove))
        f.addRow("", self.remove_key)
        right.addWidget(self.form_box)
        body.addLayout(right, 6)
        v.addLayout(body, 1)
        note = W.QLabel(T("If a relay does not answer the RF does not start; if it is lost during the TX, the TX stops. "
                          "Changes are saved in the setup."))
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{AMBER}")
        v.addWidget(note)
        self.name.textEdited.connect(self.edited)
        self.group.textEdited.connect(self.edited)
        self.invert.toggled.connect(self.edited)
        self.role.activated.connect(self.edited)
        self.wire_box.activated.connect(self.wire_chosen)
        self.pin.activated.connect(self.edited)
        self.on_ms.valueChanged.connect(self.edited)
        self.off_ms.valueChanged.connect(self.edited)
        self.apply_timer = QtCore.QTimer(self)
        self.apply_timer.setSingleShot(True)
        self.apply_timer.timeout.connect(self.apply)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(150)
        self.resize(1040, 660)
        self.fill()

    @staticmethod
    def call(fn, *_checked):
        fn()

    @staticmethod
    def spin():
        s = W.QSpinBox()
        s.setRange(0, sc.MAX_MS)
        s.setSingleStep(10)
        s.setSuffix(" ms")
        return s

    # --- data
    def setup(self):
        return self.d["setups"].get(self.d["active"])

    def outs(self):
        s = self.setup()
        return s["outputs"] if s else []

    def controller(self):
        """The running controller, if it has the outputs shown here."""
        c = ptt_relay.station
        return c if c is not None and self.d["enabled"] and len(c.outs) == len(self.outs()) else None

    def state(self, i):
        c = self.controller()
        if c is None:
            return None, next((t for k, t in sc.problems(self.setup()) if k == i), "")
        return c.on[i], c.errors[i]

    def wire(self, o):
        if o["kind"] == "serial":
            return f"{o['port'] or '—'} · {o['line']}" + (" · " + T("inverted") if o["invert"] else "")
        b = self.d["boards"].get(o["board"])
        return f"{b['name'] if b else '—'} · {T('relay')} {o['ch']}"

    def on_air(self):
        c = ptt_relay.station
        return bool(self.main.tx_on_air()) or (c is not None and c.keyed)

    # --- window
    def fill(self):
        self.filling = True
        self.combo.clear()
        for n in self.d["setups"]:
            self.combo.addItem(n)
        self.combo.setCurrentText(self.d["active"])
        s = self.setup()
        self.gap.setValue(s["rf_gap_ms"] if s else 60)
        self.current = max(0, min(self.current, len(self.outs()) - 1))
        self.filling = False
        self.rows.fit()
        self.fill_form()
        self.refresh()

    def fill_form(self):
        o = self.outs()[self.current] if self.outs() else None
        self.form_box.setEnabled(o is not None)
        if o is None:
            return
        self.filling = True
        self.name.setText(o["name"])
        self.role.setCurrentIndex(self.role.findData(o["role"]))
        self.wire_box.clear()
        try:
            from serial.tools import list_ports
            ports = [(p.device, f"{p.device} · {p.description}") for p in sorted(list_ports.comports(), key=lambda p: p.device)]
        except Exception:
            ports = []
        for dev, text in ports:
            self.wire_box.addItem(text, ("serial", dev))
        for mac, b in self.d["boards"].items():
            self.wire_box.addItem(f"{b['name']} · {b['chip']} · {b['host']}", ("esp", mac))
        want = (o["kind"], o["port"] if o["kind"] == "serial" else o["board"])
        idx = next((i for i in range(self.wire_box.count()) if tuple(self.wire_box.itemData(i)) == want), -1)
        if idx < 0:
            text = want[1] + " · " + T("not connected") if want[1] else T("choose…")
            self.wire_box.insertItem(0, text, want)
            idx = 0
        self.wire_box.setCurrentIndex(idx)
        self.fill_pins(o)
        self.invert.setChecked(o["invert"])
        self.group.setText(o["group"])
        self.on_ms.setValue(o["on_ms"])
        self.off_ms.setValue(o["off_ms"])
        self.filling = False
        self.show_fields(o)

    def fill_pins(self, o):
        self.pin.clear()
        if o["kind"] == "serial":
            for ln in ("RTS", "DTR"):
                self.pin.addItem(ln, ln)
            self.pin.setCurrentIndex(self.pin.findData(o["line"]))
        else:
            n = (self.d["boards"].get(o["board"]) or {}).get("n") or 8
            for ch in range(1, max(n, o["ch"]) + 1):
                self.pin.addItem(f"{T('relay')} {ch}", ch)
            self.pin.setCurrentIndex(self.pin.findData(o["ch"]))

    def show_fields(self, o):
        self.invert.setEnabled(o["kind"] == "serial")
        self.group.setEnabled(o["role"] == "manual")
        self.on_ms.setEnabled(o["role"] != "manual")
        self.off_ms.setEnabled(o["role"] != "manual")

    def refresh(self):
        if not self.isVisible() and self.status.text():
            return
        c, air, s = self.controller(), self.on_air(), self.setup()
        if c is None:
            text, col = T("OFF: the relays are not driven") if s else T("Make the first setup: NEW"), MUTED
        elif c.lost or any(c.errors):
            text, col = c.lost or " · ".join(f"{o['name']}: {T(e)}" for o, e in zip(c.outs, c.errors) if e), RED
        elif c.keyed:
            text, col = T("TX: relays switched"), RED
        elif any(x is None for x in c.on):
            text, col = T("connecting…"), AMBER
        else:
            text, col = T("RECEPTION: relays at rest"), GREEN
        if self.message:
            text += " · " + self.message
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{col}; font-size:15px; font-weight:bold")
        self.on_key.setChecked(self.d["enabled"])
        self.on_key.setText("● " + T("STATION ON") if self.d["enabled"] else T("STATION OFF"))
        self.on_key.setStyleSheet(f"background:#0f3d1e; color:{GREEN}; font-weight:bold" if self.d["enabled"] else "")
        self.on_key.setEnabled(bool(s) and not air)
        free = not air and not self.busy
        for i, b in enumerate(self.setup_keys):
            b.setEnabled(free and (i == 0 or bool(s)))
        self.combo.setEnabled(free)
        self.add_key.setEnabled(free and bool(s) and len(self.outs()) < 16)
        self.boards_key.setEnabled(free)
        self.form_box.setEnabled(free and bool(self.outs()))
        self.gap.setEnabled(free and bool(s))
        self.test_key.setEnabled(free and c is not None)
        self.rows.update()
        self.seq.update()

    # --- edits
    def save(self):
        self.d = sc.clean(self.d)
        try:
            sc.save(self.path, self.d)
        except OSError as e:
            self.message = str(e)

    def edited(self, *_a):
        if self.filling or not self.setup():
            return
        self.setup()["rf_gap_ms"] = self.gap.value()
        if self.outs():
            o = self.outs()[self.current]
            o.update(name=self.name.text().strip() or o["name"], role=self.role.currentData(), invert=self.invert.isChecked(),
                     group=self.group.text().strip(), on_ms=self.on_ms.value(), off_ms=self.off_ms.value())
            if self.pin.currentIndex() >= 0:
                o["line" if o["kind"] == "serial" else "ch"] = self.pin.currentData()
            self.show_fields(o)
        self.save()
        self.rows.update()
        self.seq.update()
        self.apply_timer.start(700)                           # (not at every key: the relays go back to rest)

    def wire_chosen(self, *_a):
        if self.filling or not self.outs():
            return
        o = self.outs()[self.current]
        kind, where = self.wire_box.currentData()
        o["kind"] = kind
        o["port" if kind == "serial" else "board"] = where
        if kind == "esp":
            self.invert.setChecked(False)
        self.filling = True
        self.fill_pins(o)
        self.filling = False
        self.edited()

    def apply(self):
        if self.on_air():
            self.apply_timer.start(700)
            return
        self.main.relay_apply()

    def pick(self, i):
        self.current = i
        self.fill_form()
        self.rows.update()

    def changed(self):
        self.message = ""
        self.save()
        self.fill()
        self.apply_timer.start(50)

    def toggle_on(self, on):
        if self.on_air() or not self.setup():
            return self.refresh()
        bad = sc.problems(self.setup())
        if on and (bad or not self.outs()):
            self.message = f"{self.outs()[bad[0][0]]['name']}: {T(bad[0][1])}" if bad else T("no outputs yet")
            self.d["enabled"] = False
            return self.refresh()
        self.d["enabled"] = bool(on)
        self.changed()

    def ask_name(self, title, text=""):
        name, ok = W.QInputDialog.getText(self, title, T("Name of the setup"), W.QLineEdit.Normal, text)
        name = " ".join(str(name).split())[:40]
        if not ok or not name:
            return None
        if name in self.d["setups"] and name != text:
            self.message = T("this name is already used")
            self.refresh()
            return None
        return name

    def new(self):
        name = self.ask_name(T("New setup"))
        if name:
            first = not self.d["setups"]
            self.d["setups"][name] = sc.from_relay(self.main.relay_settings()) if first else {"rf_gap_ms": 60, "outputs": []}
            self.d.update(active=name, enabled=False)
            self.current = 0
            self.changed()

    def save_as(self):
        name = self.ask_name(T("SAVE AS"))
        if name:
            self.d["setups"][name] = copy.deepcopy(self.setup())
            self.d["active"] = name
            self.changed()

    def rename(self):
        old = self.d["active"]
        name = self.ask_name(T("RENAME"), old)
        if name and name != old:
            self.d["setups"] = {name if k == old else k: s for k, s in self.d["setups"].items()}
            self.d["active"] = name
            self.changed()

    def delete(self):
        q = W.QMessageBox.question(self, T("DELETE"), T("Delete the setup {n}?").format(n=self.d["active"]),
                                   W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No)
        if q == W.QMessageBox.Yes:
            self.d["setups"].pop(self.d["active"], None)
            self.d.update(active=next(iter(self.d["setups"]), ""), enabled=False)
            self.current = 0
            self.changed()

    def choose(self, *_a):
        if not self.filling and self.combo.currentText() != self.d["active"]:
            self.d["active"] = self.combo.currentText()
            if sc.problems(self.setup()) or not self.outs():
                self.d["enabled"] = False
            self.current = 0
            self.changed()

    def add(self):
        last = max([o["on_ms"] for o in self.outs() if o["role"] == "tx"], default=-60)
        self.outs().append(sc.clean_output({"name": f"{T('OUTPUT')} {len(self.outs()) + 1}", "on_ms": last + 60}))
        self.current = len(self.outs()) - 1
        self.d["enabled"] = False                             # (it has no wire yet)
        self.changed()

    def remove(self):
        if self.outs():
            self.outs().pop(self.current)
            if not self.outs():
                self.d["enabled"] = False
            self.changed()

    # --- relays
    def in_thread(self, fn):
        def work():
            try:
                fn()
                self.message = ""
            except Exception as e:
                self.message = T(str(e))
            self.busy = False
        self.busy = True
        threading.Thread(target=work, daemon=True).start()

    def switch(self, i):
        c = self.controller()
        if c is None or self.busy:
            return
        if self.on_air():
            self.message = T("not during a TX")
            return
        self.in_thread(lambda: c.set_manual(i, not c.on[i]))

    def test(self):
        c = self.controller()
        if c is not None and not self.on_air():
            self.in_thread(c.test)

    def open_converters(self):
        import converters_window
        converters_window.ConvertersWindow(self.main, self).exec_()
        self.d["converters"] = sc.load(self.path)["converters"]      # this window writes the whole file

    def open_boards(self):
        BoardsDialog(self).exec_()
        self.changed()


_server = None


def local_installer():
    """The install page from this PC when it is here (Web Serial works on 127.0.0.1), else the one on GitHub."""
    global _server
    if not os.path.exists(os.path.join(DOCS, "station.html")):
        return INSTALLER
    if _server is None:
        import http.server

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=DOCS, **k)

            def log_message(self, *_a):
                pass
        _server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        threading.Thread(target=_server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{_server.server_address[1]}/station.html"


class BoardsDialog(W.QDialog):
    """PDX STATION boards: firmware, first configuration over USB, search on the network, update over Wi-Fi."""
    usb_factory = None

    def __init__(self, win):
        super().__init__(win)
        self.win, self.d = win, win.d
        self.news, self.busy, self.info = [], False, None
        self.setWindowTitle("Pd4Pdx Desktop · " + T("ESP32 / ESP8266 BOARDS"))
        v = W.QVBoxLayout(self)
        self.list = W.QListWidget()
        self.list.setMinimumHeight(110)
        v.addWidget(self.list, 1)
        row = W.QHBoxLayout()
        self.keys = []
        for text, fn in ((T("SEARCH THE NETWORK"), self.search), (T("UPDATE THE FIRMWARE OVER WI-FI"), self.update_fw),
                         (T("FORGET"), self.forget)):
            b = W.QPushButton(text)
            b.clicked.connect(partial(win.call, fn))
            row.addWidget(b)
            self.keys.append(b)
        v.addLayout(row)
        box = W.QGroupBox(T("New board (USB cable)"))
        f = W.QFormLayout(box)
        b = W.QPushButton("1 · " + T("INSTALL THE FIRMWARE FROM THE BROWSER"))
        b.clicked.connect(partial(win.call, self.install))
        f.addRow(b)
        self.port = W.QComboBox()
        f.addRow(T("Serial port"), self.port)
        b = W.QPushButton("2 · " + T("READ THE BOARD"))
        b.clicked.connect(partial(win.call, self.read_usb))
        self.keys.append(b)
        f.addRow(b)
        self.name = W.QLineEdit("STATION")
        self.name.setMaxLength(24)
        self.name.setValidator(QtGui.QRegularExpressionValidator(QtCore.QRegularExpression("[A-Za-z0-9 _-]{1,24}"), self))
        f.addRow(T("Name"), self.name)
        self.sets = W.QComboBox()
        for text, chip, pins, low in PIN_SETS:
            self.sets.addItem(text, (chip, pins, low))
        self.sets.activated.connect(self.set_chosen)
        f.addRow(T("Relays"), self.sets)
        self.pins = W.QLineEdit(PIN_SETS[0][2])
        f.addRow("GPIO", self.pins)
        self.low = W.QComboBox()
        self.low.addItem(T("low level = relay on (most relay boards)"), "LOW")
        self.low.addItem(T("high level = relay on (MOSFET, transistor)"), "HIGH")
        f.addRow(T("Level"), self.low)
        self.link = W.QComboBox()
        self.link.addItem("Wi-Fi", "wifi")
        self.link.addItem("USB", "usb")
        self.link.activated.connect(self.show_link)
        f.addRow(T("Connection"), self.link)
        self.ssid, self.pw = W.QLineEdit(), W.QLineEdit()
        self.pw.setEchoMode(W.QLineEdit.Password)
        f.addRow(T("Wi-Fi network (2.4 GHz)"), self.ssid)
        f.addRow(T("Wi-Fi password"), self.pw)
        b = W.QPushButton("3 · " + T("WRITE THE SETTINGS IN THE BOARD"))
        b.clicked.connect(partial(win.call, self.write_usb))
        self.keys.append(b)
        f.addRow(b)
        v.addWidget(box)
        self.state = W.QLabel(T("The Wi-Fi password goes only into the board. Without the PC the TX relays go back to rest in "
                                "5 seconds."))
        self.state.setWordWrap(True)
        self.state.setMinimumHeight(40)
        v.addWidget(self.state)
        self.fill_ports()
        self.fill_list()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(100)
        self.resize(620, 640)

    def fill_ports(self):
        self.port.clear()
        try:
            from serial.tools import list_ports
            for p in sorted(list_ports.comports(), key=lambda p: p.device):
                self.port.addItem(f"{p.device} · {p.description}", p.device)
        except Exception:
            pass

    def fill_list(self):
        self.list.clear()
        for mac, b in self.d["boards"].items():
            it = W.QListWidgetItem(f"{b['name']} · {b['chip']} · {b['host']} · {b['n']} {T('relays')}" +
                                   ("" if b["key"] else " · " + T("no key: configure it over USB")))
            it.setData(QtCore.Qt.UserRole, mac)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def set_chosen(self, *_a):
        _chip, pins, low = self.sets.currentData()
        self.pins.setText(pins)
        self.low.setCurrentIndex(self.low.findData(low))

    def show_link(self, *_a):
        for w in (self.ssid, self.pw):
            w.setEnabled(self.link.currentData() == "wifi")

    # work in a thread: the results come back through self.news
    def run(self, text, fn):
        if self.busy:
            return
        self.busy = True
        self.state.setText(text)

        def work():
            try:
                self.news.append(fn())
            except Exception as e:
                self.news.append(lambda e=e: self.state.setText(T("error") + ": " + T(str(e))))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        self.ticks = getattr(self, "ticks", 0) + 1
        if self.ticks % 20 == 0 and not self.busy and not self.port.view().isVisible():      # a board just plugged in
            try:
                from serial.tools import list_ports
                now = {p.device for p in list_ports.comports()}
            except Exception:
                now = None
            if now is not None and now != {self.port.itemData(i) for i in range(self.port.count())}:
                old = self.port.currentData()
                self.fill_ports()
                self.port.setCurrentIndex(max(0, self.port.findData(old)))
        for b in self.keys:
            b.setEnabled(not self.busy)
        while self.news:
            fn = self.news.pop(0)
            self.busy = False
            fn()

    def done(self, r):
        if not self.busy:                                     # (a thread still owns the serial port)
            super().done(r)

    def install(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(local_installer()))

    def remember(self, i, host, key=None):
        old = self.d["boards"].get(i["mac"], {})
        self.d["boards"][i["mac"]] = {"name": i["name"], "chip": i["chip"], "host": host, "n": len(i.get("pins", [])),
                                      "key": key if key is not None else old.get("key", "")}
        self.win.save()
        self.d = self.win.d
        self.fill_list()

    def search(self):
        def work():
            found = sc.discover(1.2)

            def show():
                for i in found:
                    self.remember(i, i["ip"])
                self.state.setText(T("Boards found: {n}").format(n=len(found)))
            return show
        self.run(T("searching…"), work)

    def usb(self, port):
        u = sc.UsbBoard(port, self.usb_factory)
        end = time.monotonic() + 5                            # (some boards restart when the port opens)
        while True:
            try:
                i = u.ask("INFO", 0.7)
                if i.get("fw") == sc.FW:
                    return u, i
            except TimeoutError:
                pass
            except Exception:
                u.close()
                raise
            if time.monotonic() > end:
                u.close()
                raise TimeoutError(T("this board does not have the PDX STATION firmware"))

    def free_port(self, port):
        """The controller may be using this very board."""
        c = ptt_relay.station
        if c is not None and not c.keyed:
            for b in c.boards.values():
                if b.cfg.get("host") == "usb:" + port:
                    b.close()

    def read_usb(self):
        port = self.port.currentData()
        if not port:
            self.fill_ports()
            return
        self.free_port(port)

        def work():
            u, i = self.usb(port)
            u.close()

            def show():
                self.info = i
                k = next((n for n in range(self.sets.count()) if self.sets.itemData(n)[0] == i["chip"]), -1)
                if i.get("pins"):
                    self.pins.setText(",".join(str(p) for p in i["pins"]))
                    self.low.setCurrentIndex(self.low.findData("LOW" if i.get("low") else "HIGH"))
                    self.name.setText(i["name"])
                elif k >= 0:
                    self.sets.setCurrentIndex(k)
                    self.set_chosen()
                self.state.setText(f"{i['chip']} · {i['name']} · {i['ver']} · {i['mac']}" + (f" · {i['ip']}" if i["ip"] else ""))
            return show
        self.run(T("reading…"), work)

    def write_usb(self):
        port, wifi = self.port.currentData(), self.link.currentData() == "wifi"
        name, ssid, pw = self.name.text().strip(), self.ssid.text(), self.pw.text()
        if not port or not name or (wifi and not ssid):
            self.state.setText(T("Serial port, name and Wi-Fi network are needed"))
            return
        pins = f"PINS {self.low.currentData()} {self.pins.text().replace(' ', '')}"
        self.free_port(port)

        def work():
            u, i = self.usb(port)
            try:
                key = sc.new_key()
                for line in [pins, f"NAME {name}", f"KEY {key}"] + ([f"WIFI {ssid}\t{pw}"] if wifi else []):
                    r = u.ask(line, 2.0)
                    if not r.get("ok"):
                        raise sc.StationError(r.get("error", "?"))
                end = time.monotonic() + 25
                while wifi:
                    i = u.ask("INFO", 2.0)
                    if i.get("ip"):
                        break
                    if time.monotonic() > end:
                        raise TimeoutError(T("the board does not join the Wi-Fi network: check name and password (2.4 GHz)"))
                    time.sleep(0.5)
                else:
                    i = u.ask("INFO", 2.0)
            finally:
                u.close()

            def show():
                self.pw.clear()
                self.remember(i, i["ip"] if wifi else "usb:" + port, key)
                self.state.setText(T("Ready") + f": {i['name']} · {i['ip'] if wifi else port}")
            return show
        self.run(T("writing…"), work)

    def chosen(self):
        it = self.list.currentItem()
        return it.data(QtCore.Qt.UserRole) if it is not None else None

    def forget(self):
        mac = self.chosen()
        if mac and any(o["kind"] == "esp" and o["board"] == mac for s in self.d["setups"].values() for o in s["outputs"]):
            self.state.setText(T("This board is used by a setup"))
        elif mac:
            self.d["boards"].pop(mac)
            self.win.save()
            self.d = self.win.d
            self.fill_list()

    def update_fw(self):
        b = self.d["boards"].get(self.chosen() or "")
        path = os.path.join(DOCS, FW_FILES.get(b["chip"], "")) if b else ""
        if not b or b["host"].startswith("usb:") or not os.path.isfile(path):
            self.state.setText(T("Over Wi-Fi only: choose a board of the network (firmware file needed on this PC)"))
            return
        q = W.QMessageBox.question(self, b["name"], T("Install the PDX STATION firmware in {n} ({h})?").format(
            n=b["name"], h=b["host"]), W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No)
        if q != W.QMessageBox.Yes:
            return

        def work():
            with open(path, "rb") as f:
                sc.upload_firmware(b["host"], b["key"], f.read())
            return lambda: self.state.setText(T("Firmware sent: the board restarts"))
        self.run(T("writing…"), work)
