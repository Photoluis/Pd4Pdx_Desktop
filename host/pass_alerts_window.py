"""v0.68.0 (the user, 31/12): PASS ALERTS ON THE PHONE (Tools). Service + window; the engine is pass_alerts.py.

The service lives with the main window: it plans the passes of the next 3 days, keeps them scheduled on the ntfy
server (one round every hour, or 3 s after a change) and sends the WhatsApp messages at their time. All the network
work is in one thread. CPU: ~20 ms per satellite every hour.
"""
import copy
import datetime
import threading
import time

from qt import QtCore, QtGui
from qt import QtWidgets as W

import pass_alerts as P
import qr_small
import sat_track as S
import satellites
from i18n import T

ROUND_S = 3600
SETTLE_S = 3


class AlertService(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, locator, parent=None, call=P.http):
        """locator = function that gives the current locator of the station."""
        super().__init__(parent)
        self.locator, self.call = locator, call
        self.cfg, self.state = P.load()
        self.lock = threading.Lock()
        self.alerts, self.busy, self.closing = [], False, False
        self.next_round = 0.0 if self.cfg["on"] else None
        self.status, self.error = "", False
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(5000)
        QtCore.QTimer.singleShot(4000, self.tick)

    def set(self, **kw):
        """New settings: saved now, applied after SETTLE_S without other changes."""
        if all(self.cfg.get(k) == v for k, v in kw.items()):
            return
        self.cfg.update(kw)
        self.store()
        self.next_round = time.time() + SETTLE_S
        QtCore.QTimer.singleShot(int(SETTLE_S * 1000) + 50, self.tick)
        self.changed.emit()

    def store(self, _state=None):
        with self.lock:
            try:
                P.save(self.cfg, self.state)
            except OSError:
                pass

    def say(self, text, error=False):
        self.status, self.error = text, error
        if not self.closing:
            try:
                self.changed.emit()
            except RuntimeError:                # the program is closing
                pass

    def tick(self):
        if self.busy or self.closing:
            return
        now = time.time()
        due = P.due_whatsapp(self.alerts, self.state, now) if self.cfg["on"] and self.cfg["wa_on"] else []
        if due or (self.next_round is not None and now >= self.next_round):
            full = self.next_round is not None and now >= self.next_round
            if full:
                self.next_round = now + ROUND_S if self.cfg["on"] else None
            self.start(self.work, copy.deepcopy(self.cfg), due, full, self.locator())

    def start(self, fn, *args):
        self.busy = True

        def run():
            try:
                fn(*args)
            except Exception as e:                      # network, answers never seen: said in the window
                self.next_round = time.time() + 600 if self.cfg["on"] or self.state["sent"] else None
                self.say(f"{T('Not sent, new attempt in 10 minutes')}: {e}", True)
            finally:
                self.busy = False
        threading.Thread(target=run, daemon=True, name="pass-alerts").start()

    def work(self, cfg, due, full, locator):
        for a in due:
            self.store()
            ok, answer = P.whatsapp(cfg, a["title"] + "\n" + a["text"], self.call)
            self.say(T("WhatsApp sent") if ok else f"CallMeBot: {answer}", not ok)
        if not full:
            return
        if not cfg["on"]:
            self.alerts = []
            r = P.sync(cfg, self.state, [], call=self.call, stop=lambda: self.closing, log=self.store)
            self.store()
            if r["left"]:
                self.next_round = time.time() + P.NEXT_BURST_S
            self.say(T("Alerts off") + (f" · {r['left']} " + T("still to cancel") if r["left"] else ""), bool(r["left"]))
            return
        try:
            lat, lon = S.loc_to_ll(locator)
        except ValueError:
            self.next_round = time.time() + 30
            self.say(T("Set your locator in Settings"), True)
            return
        age = P.tle_age_h()
        if age is None or age > 24:
            try:
                satellites.update()
            except Exception:
                if age is None:
                    raise
        self.alerts = P.plan(cfg, lat, lon, satellites.read_tle(), S.read_tx())
        self.say(T("Sending…"))
        r = P.sync(cfg, self.state, self.alerts, call=self.call, stop=lambda: self.closing, log=self.store)
        self.store()
        if r["left"]:
            self.next_round = min(self.next_round or 9e18, time.time() + P.NEXT_BURST_S)
        n = datetime.datetime.now().strftime("%H:%M")
        if cfg["ntfy_on"]:
            self.say(f"{n} · {r['pending']} " + T("alerts scheduled on the server, they arrive also with the PC off")
                     + (f" · {r['left']} " + T("at the next round") if r["left"] else ""))
        else:
            self.say(f"{n} · {len(self.alerts)} " + T("alerts in the next 3 days"))

    def test(self, which):
        cfg = copy.deepcopy(self.cfg)
        title, text = T("Pd4Pdx Desktop: test alert"), T("The pass alerts reach this phone.")

        def go():
            if which == "ntfy":
                status, _ = P.ntfy_publish(P.server_of(cfg), cfg["topic"], title, text, call=self.call)
                ok, answer = 200 <= status < 300, f"HTTP {status}"
            else:
                ok, answer = P.whatsapp(cfg, title + "\n" + text, self.call)
            self.say(T("Test sent: look at the phone") if ok else f"{T('Test not sent')}: {answer}", not ok)
        if self.busy:
            self.say(T("Busy, try again in a moment"), True)
        else:
            self.start(go)

    def shutdown(self):
        self.closing = True
        self.timer.stop()


class QrView(W.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.m = None
        self.setFixedSize(156, 156)

    def set_text(self, text):
        try:
            self.m = qr_small.matrix(text)
        except ValueError:
            self.m = None
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtCore.Qt.white)            # always dark on white: needed by the cameras
        if self.m:
            n = len(self.m) + 8
            k = max(1, self.width() // n)
            o = (self.width() - k * n) // 2 + 4 * k
            for r, row in enumerate(self.m):
                for c, dark in enumerate(row):
                    if dark:
                        p.fillRect(o + c * k, o + r * k, k, k, QtCore.Qt.black)


class PassAlertsWindow(W.QDialog):
    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.s = service
        self.loading = True
        self.setWindowTitle("Pd4Pdx Desktop · " + T("Pass alerts on the phone"))
        c = service.cfg
        root = W.QVBoxLayout(self)
        self.on = W.QCheckBox(T("Pass alerts on"))
        self.on.setStyleSheet("font-weight: bold;")
        self.on.setChecked(c["on"])
        self.state_lbl = W.QLabel()
        self.state_lbl.setWordWrap(True)
        top = W.QHBoxLayout()
        top.addWidget(self.on)
        top.addWidget(self.state_lbl, 1)
        root.addLayout(top)
        body = W.QHBoxLayout()
        root.addLayout(body, 1)

        # satellites
        box = W.QGroupBox(T("Satellites"))
        v = W.QVBoxLayout(box)
        self.find = W.QLineEdit()
        self.find.setPlaceholderText(T("Search"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self.filter)
        v.addWidget(self.find)
        self.list = W.QListWidget()
        tx = S.read_tx()
        for s in satellites.SATELLITES:
            if s[0] == "QO-100":                            # geostationary: no passes
                continue
            cls, _ = S.tx_tags(tx.get(s[0].upper(), []))
            it = W.QListWidgetItem(s[0] + ("   " + " ".join(cls) if cls else ""))
            it.setData(QtCore.Qt.UserRole, s[0])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if s[0] in c["sats"] else QtCore.Qt.Unchecked)
            self.list.addItem(it)
        self.list.itemChanged.connect(self.apply)
        v.addWidget(self.list, 1)
        box.setMinimumWidth(290)
        body.addWidget(box, 2)

        # when
        mid = W.QVBoxLayout()
        body.addLayout(mid, 3)
        box = W.QGroupBox(T("When"))
        f = W.QFormLayout(box)
        self.el = self.spin(0, 85, c["min_el"], "°")
        f.addRow(T("Minimum elevation of the pass"), self.el)
        leads = (list(c["leads"]) + [0, 0])[:2]
        self.l1, self.l2 = self.spin(0, 180, leads[0], " min"), self.spin(0, 180, leads[1], " min")
        for w in (self.l1, self.l2):
            w.setSpecialValueText(T("Off"))
        f.addRow(T("First alert before AOS"), self.l1)
        f.addRow(T("Second alert before AOS"), self.l2)
        self.q_on = W.QCheckBox(T("Quiet hours"))
        self.q_on.setChecked(c["quiet_on"])
        self.q_on.toggled.connect(self.apply)
        self.q1, self.q2 = self.spin(0, 23, c["quiet_from"], ":00"), self.spin(0, 23, c["quiet_to"], ":00")
        h = W.QHBoxLayout()
        h.addWidget(self.q1)
        h.addWidget(W.QLabel("→"))
        h.addWidget(self.q2)
        f.addRow(self.q_on, h)
        mid.addWidget(box)

        # WhatsApp
        self.wa = W.QGroupBox(T("WhatsApp (CallMeBot, personal use)"))
        self.wa.setCheckable(True)
        self.wa.setChecked(c["wa_on"])
        self.wa.toggled.connect(self.apply)
        f = W.QFormLayout(self.wa)
        self.phone = W.QLineEdit(c["wa_phone"])
        self.phone.setPlaceholderText("+39…")
        self.key = W.QLineEdit(c["wa_key"])
        self.key.setEchoMode(W.QLineEdit.PasswordEchoOnEdit)
        for w in (self.phone, self.key):
            w.editingFinished.connect(self.apply)
        f.addRow(T("Phone number"), self.phone)
        f.addRow("API key", self.key)
        note = W.QLabel(T("Free service of others: number and messages pass through it. It works only while this "
                          "program is open."))
        note.setWordWrap(True)
        f.addRow(note)
        h = W.QHBoxLayout()
        b = W.QPushButton(T("How to get the API key"))
        b.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(
            QtCore.QUrl("https://www.callmebot.com/blog/free-api-whatsapp-messages/")))
        h.addWidget(b)
        b = W.QPushButton(T("Send a test"))
        b.clicked.connect(lambda: (self.apply(), self.s.test("wa")))
        h.addWidget(b)
        f.addRow(h)
        mid.addWidget(self.wa)
        mid.addStretch(1)

        # ntfy
        self.nt = W.QGroupBox(T("Phone notification (ntfy app, iPhone and Android)"))
        self.nt.setCheckable(True)
        self.nt.setChecked(c["ntfy_on"])
        self.nt.toggled.connect(self.apply)
        v = W.QVBoxLayout(self.nt)
        steps = W.QLabel("\n".join((
            "1. " + T("Install the free app «ntfy» from App Store or Google Play."),
            "2. " + T("In the app press + and write the channel below (or read the QR code)."),
            "3. " + T("Allow the notifications and press «Send a test»."))))
        steps.setWordWrap(True)
        v.addWidget(steps)
        self.topic = W.QLineEdit()
        self.topic.setReadOnly(True)
        self.topic.setStyleSheet("font-weight: bold;")
        v.addWidget(self.topic)
        h = W.QHBoxLayout()
        self.qr = QrView()
        h.addWidget(self.qr)
        col = W.QVBoxLayout()
        for text, fn in ((T("Copy the channel"), self.copy), (T("New channel"), self.new_topic),
                         (T("Send a test"), lambda: (self.apply(), self.s.test("ntfy")))):
            b = W.QPushButton(text)
            b.clicked.connect(fn)
            col.addWidget(b)
        col.addStretch(1)
        h.addLayout(col, 1)
        v.addLayout(h)
        self.server = W.QLineEdit(c["server"])
        self.server.editingFinished.connect(self.apply)
        h = W.QHBoxLayout()
        h.addWidget(W.QLabel(T("Server")))
        h.addWidget(self.server, 1)
        v.addLayout(h)
        note = W.QLabel(T("Who knows the channel name can read the alerts: keep it private. Callsign and locator are "
                          "never sent. Open the program at least every 3 days to schedule the next passes."))
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        body.addWidget(self.nt, 3)

        self.table = W.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([T("Alert"), T("Satellite"), "MAX", T("Message")])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(W.QAbstractItemView.NoSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(150)
        root.addWidget(self.table, 1)
        self.on.toggled.connect(self.apply)
        self.s.changed.connect(self.refresh)
        self.loading = False
        self.refresh()
        self.resize(1100, 740)

    def spin(self, lo, hi, val, suffix):
        w = W.QSpinBox()
        w.setRange(lo, hi)
        w.setValue(int(val))
        w.setSuffix(suffix)
        w.valueChanged.connect(self.apply)
        return w

    def filter(self, text):
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(text.strip().upper() not in it.text().upper())

    def chosen(self):
        return [self.list.item(i).data(QtCore.Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == QtCore.Qt.Checked]

    def apply(self, *_):
        if self.loading:
            return
        self.s.set(on=self.on.isChecked(), sats=self.chosen(), min_el=self.el.value(),
                   leads=[self.l1.value(), self.l2.value()], quiet_on=self.q_on.isChecked(),
                   quiet_from=self.q1.value(), quiet_to=self.q2.value(), ntfy_on=self.nt.isChecked(),
                   server=self.server.text().strip() or P.DEFAULTS["server"], wa_on=self.wa.isChecked(),
                   wa_phone=self.phone.text().strip(), wa_key=self.key.text().strip())

    def copy(self):
        W.QApplication.clipboard().setText(self.s.cfg["topic"])

    def new_topic(self):
        if W.QMessageBox.question(self, self.windowTitle(), T(
                "A new channel must be added again in the app on every phone. Go on?")) == W.QMessageBox.Yes:
            self.s.set(topic=P.new_topic())

    def refresh(self):
        c = self.s.cfg
        self.topic.setText(c["topic"])
        self.qr.set_text(P.channel_url(c))
        self.state_lbl.setText(self.s.status or (T("Waiting…") if c["on"] else T("Alerts off")))
        self.state_lbl.setStyleSheet("color: %s;" % ("#ff7a6b" if self.s.error else "#7fe08a" if c["on"] else "#9aa4ad"))
        rows = [a for a in self.s.alerts if a["at"] > time.time()][:P.MAX_PENDING] if c["on"] else []
        self.table.setRowCount(len(rows))
        for i, a in enumerate(rows):
            when = datetime.datetime.fromtimestamp(a["at"]).strftime("%d/%m %H:%M")
            for j, text in enumerate((when, a["sat"], f"{a['el']:.0f}°", a["text"].replace("\n", " · "))):
                self.table.setItem(i, j, W.QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
