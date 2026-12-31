"""v0.50.0: registration at the first start (callsign + language, both required) and the update notice."""
from qt import QtCore, QtGui, QtWidgets as W

import callsign
import i18n
import station_report
import tropo
from i18n import T

REG_KEY = "registered_v050"
SHARE_WHAT = ("Sent only with your consent: callsign, version of the program, operating system, CPU, GPU, RAM and measured "
              "speed. Never: name, e-mail, locator, files. IZ7PDX keeps them in a private Google Sheet, not public, to know "
              "on which PCs the program runs and to improve it. You can change your mind in Settings > Station: your row is "
              "then deleted.")


def needs_registration(store):
    """First start: never registered and no valid callsign saved yet (an existing station keeps its settings).
    v0.57.0: the locator is asked too (Satellites, TROPO, APRS use it from the start): a station registered before
    without a valid locator sees the dialog once more, with its callsign and language already filled."""
    if store is None:
        return False
    if not tropo.loc_ok(str(store.value("locator", "") or "")):
        return True
    if str(store.value(REG_KEY, "")) == "1":
        return False
    if callsign.valid(store.value("qrz", "")) and store.value("lang", None) is not None:
        store.setValue(REG_KEY, "1")                   # an installation from before v0.50.0
        return False
    return True


class RegistrationDialog(W.QDialog):
    """In English (the language is not chosen yet). Callsign required and valid; the language is proposed from the
    callsign prefix but must be chosen by hand."""

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("Pd4Pdx Desktop · first start")
        self.setMinimumWidth(560)
        lay = W.QVBoxLayout(self)
        head = W.QLabel("<h2>Welcome to Pd4Pdx Desktop</h2>"
                        "To start, enter your <b>amateur radio callsign</b>, your <b>locator</b> and choose the "
                        "<b>language</b> of the program. All are required.")
        head.setWordWrap(True)
        lay.addWidget(head)
        form = W.QFormLayout()
        self.call = W.QLineEdit(str(store.value("qrz", "") or "").upper())
        self.call.setPlaceholderText("e.g. IQ7GC")
        self.call.setMaxLength(16)
        f = self.call.font()
        f.setPointSizeF(f.pointSizeF() * 1.6)
        f.setBold(True)
        self.call.setFont(f)
        self.call.textEdited.connect(lambda t: self.call.setText(t.upper()))
        self.call.textChanged.connect(self.check)
        form.addRow("Callsign (QRZ)", self.call)
        self.call_note = W.QLabel("")
        form.addRow("", self.call_note)
        self.loc = W.QLineEdit(str(store.value("locator", "") or "").upper())
        self.loc.setPlaceholderText("e.g. JN61FV")
        self.loc.setMaxLength(8)
        self.loc.setFont(f)
        self.loc.textEdited.connect(lambda t: self.loc.setText(t.upper()))
        self.loc.textChanged.connect(self.check)
        form.addRow("Locator (QTH)", self.loc)
        self.loc_note = W.QLabel("")
        form.addRow("", self.loc_note)
        self.lang = W.QComboBox()
        self.lang.addItem("— choose the language —", "")
        for code, name in i18n.LANGUAGES:
            self.lang.addItem(name, code)
        old = str(store.value("lang", "") or "")
        if old and str(store.value(REG_KEY, "")) == "1":
            self.lang.setCurrentIndex(max(0, self.lang.findData(old)))
        self.lang.currentIndexChanged.connect(lambda _i: self.check())
        form.addRow("Language", self.lang)
        self.lang_note = W.QLabel("")
        self.lang_note.setWordWrap(True)
        form.addRow("", self.lang_note)
        lay.addLayout(form)
        self.share = W.QCheckBox("Send my callsign and the data of this PC to the author of Pd4Pdx (optional)")
        self.share.setChecked(station_report.allowed(store))
        lay.addWidget(self.share)
        what = W.QLabel(SHARE_WHAT)
        what.setWordWrap(True)
        what.setObjectName("monitorInfo")
        lay.addWidget(what)
        note = W.QLabel("The callsign goes in the splash screen, in the header, in the SSTV texts and in the QSO log. "
                        "Without the box above it stays on this PC. You can change everything later in Settings.")
        note.setWordWrap(True)
        note.setObjectName("monitorInfo")
        lay.addWidget(note)
        keys = W.QDialogButtonBox()
        self.ok = keys.addButton("Start Pd4Pdx Desktop", W.QDialogButtonBox.AcceptRole)
        quit_ = keys.addButton("Quit", W.QDialogButtonBox.RejectRole)
        self.ok.clicked.connect(self.accept)
        quit_.clicked.connect(self.reject)
        lay.addWidget(keys)
        self.check()

    def check(self):
        c = callsign.normalize(self.call.text())
        ok_call = callsign.valid(c)
        if not c:
            self.call_note.setText("Required.")
        elif ok_call:
            self.call_note.setText("<span style='color:#57ab5a'>✓ valid callsign</span>")
        else:
            self.call_note.setText("<span style='color:#e5534b'>Not a valid amateur radio callsign "
                                   "(examples: IQ7GC, DL1ABC, K1ABC, IQ7GC/P)</span>")
        if ok_call:
            sug = callsign.language_for(c)
            name = dict(i18n.LANGUAGES)[sug]
            self.lang_note.setText(f"Suggested from <b>{callsign.base_of(c)}</b>: <b>{name}</b> — choose it in the "
                                   f"list (or another one).")
            for i in range(1, self.lang.count()):          # the suggestion is marked, not chosen
                code = self.lang.itemData(i)
                label = dict(i18n.LANGUAGES)[code]
                self.lang.setItemText(i, f"{label}   ← suggested" if code == sug else label)
        else:
            self.lang_note.setText("")
        loc = self.loc.text().strip().upper()
        ok_loc = tropo.loc_ok(loc)
        self.loc_note.setText("Required: satellites, Doppler, TROPO and APRS distances are computed from it."
                              if not loc else "<span style='color:#57ab5a'>✓ valid locator</span>" if ok_loc else
                              "<span style='color:#e5534b'>Not a valid Maidenhead locator (4, 6 or 8 characters, "
                              "e.g. JN61FV)</span>")
        self.ok.setEnabled(ok_call and ok_loc and bool(self.lang.currentData()))

    def accept(self):
        c = callsign.normalize(self.call.text())
        loc = self.loc.text().strip().upper()
        if not callsign.valid(c) or not tropo.loc_ok(loc) or not self.lang.currentData():
            return
        self.store.setValue("qrz", c)
        self.store.setValue("locator", loc)
        self.store.setValue("lang", self.lang.currentData())
        self.store.setValue(REG_KEY, "1")
        self.store.setValue(station_report.KEY, "yes" if self.share.isChecked() else "no")
        self.store.sync()
        super().accept()


def register_if_needed(store):
    """True = go on (registered now or before), False = the user quit."""
    if not needs_registration(store):
        return True
    d = RegistrationDialog(store)
    if d.exec() != W.QDialog.Accepted:
        return False
    i18n.set_language(str(store.value("lang", "en")))
    return True


# --- station data for the author (v0.67.0) ------------------------------------------------------------------------
def set_share(store, on, reporter=None):
    if not store:
        return
    store.setValue(station_report.KEY, "yes" if on else "no")
    if reporter is not None:
        reporter.changed()


class StationReporter(QtCore.QObject):
    """Asks once the stations registered before v0.67.0, then sends (at most once a week, or when something changed)."""

    def __init__(self, window, store, version):
        super().__init__(window)
        self.window, self.store, self.version = window, store, version
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.work)

    def start(self, delay_ms=20000):
        if str(self.store.value(station_report.KEY, "")) not in ("yes", "no"):
            QtCore.QTimer.singleShot(12000, self.ask)
        self.timer.start(delay_ms)

    def changed(self):
        self.timer.start(3000)

    def ask(self):
        box = W.QMessageBox(self.window)
        box.setIcon(W.QMessageBox.Question)
        box.setWindowTitle("Pd4Pdx Desktop")
        box.setText("<b>" + T("Send my callsign and the data of this PC to the author of Pd4Pdx") + "?</b>")
        box.setInformativeText(T(SHARE_WHAT))
        yes = box.addButton(T("Yes, send them"), W.QMessageBox.AcceptRole)
        no = box.addButton(T("No"), W.QMessageBox.RejectRole)
        box.setEscapeButton(no)
        box.exec()
        if box.clickedButton() in (yes, no):
            set_share(self.store, box.clickedButton() is yes, self)

    def work(self):
        import feedback_window
        url = feedback_window.server_url(self.store)
        if not station_report.allowed(self.store):
            if str(self.store.value(station_report.KEY, "")) == "no":
                station_report.in_background(station_report.forget, self.store, url)
            return
        call, speed = str(self.store.value("qrz", "") or ""), self.window.station_speed()
        gpu = self.window.sysmon.gpu
        names = [g["name"] for g in gpu.all] or [gpu.name]
        station_report.in_background(lambda: station_report.send(
            self.store, station_report.collect(call, self.version, names, speed), url))


# --- update notice ------------------------------------------------------------------------------------------------
class UpdateNotice(QtCore.QObject):
    found = QtCore.pyqtSignal(dict)

    def __init__(self, window, store, version):
        super().__init__(window)
        self.window, self.store, self.version = window, store, version
        self.found.connect(self.show)

    def start(self, delay_ms=6000):
        if str(self.store.value("update_check", "true")).lower() != "true":
            return
        QtCore.QTimer.singleShot(delay_ms, self.ask)

    def ask(self):
        import threading
        import update_check

        def work():
            info = update_check.fetch()
            if info and update_check.newer(info["version"], self.version) and \
                    str(self.store.value("update_skip", "")) != info["version"]:
                self.found.emit(info)
        threading.Thread(target=work, daemon=True, name="update-check").start()

    def show(self, info):
        box = W.QMessageBox(self.window)
        box.setIcon(W.QMessageBox.Information)
        box.setWindowTitle(T("New version of Pd4Pdx Desktop"))
        box.setText("<b>" + T("Pd4Pdx Desktop {new} is available (you have {cur}).").format(
            new=info["version"], cur=self.version) + "</b>")
        box.setInformativeText(T("It improves the performance, adds new tools and answers the improvement requests of "
                                 "the verified users who contribute to Pd4Pdx."))
        if info.get("notes"):
            box.setDetailedText(info["notes"])
        get = box.addButton(T("Download"), W.QMessageBox.AcceptRole)
        box.addButton(T("Later"), W.QMessageBox.RejectRole)
        skip = box.addButton(T("Skip this version"), W.QMessageBox.DestructiveRole)
        never = W.QCheckBox(T("Check for updates at every start"))
        never.setChecked(True)
        box.setCheckBox(never)
        box.exec()
        self.store.setValue("update_check", "true" if never.isChecked() else "false")
        if box.clickedButton() is get:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(info["url"]))
        elif box.clickedButton() is skip:
            self.store.setValue("update_skip", info["version"])
