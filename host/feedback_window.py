"""v0.43.0: Tools -> Feedback and ranks: registration, feedback, my rank with medals and certificate, leaderboard."""
import math
import os
import threading
from pathlib import Path

from qt import QtCore, QtGui, QtWidgets as W

import feedback as F
import i18n
from i18n import T

# v0.47.3: short privacy notice of the registration (the user's text, adapted to what the program really does)
PRIVACY_EN = ("Privacy (EU Regulation 2016/679, GDPR). Callsign, name, optional e-mail and feedbacks are used only to "
              "manage the contributions and the ranks; IZ7PDX keeps them in a Google Sheet. The public leaderboard "
              "shows only callsign, rank and points, and only if you choose so. Never given to third parties for "
              "commercial purposes. Access, correction or deletion: write to iz7pdx@gmail.com.")
PRIVACY_IT = ("Privacy (Reg. UE 2016/679, GDPR). Nominativo, nome, e-mail facoltativa e feedback servono solo a gestire "
              "i contributi e i gradi; li conserva IZ7PDX su un Foglio Google. In classifica pubblica compaiono solo "
              "nominativo, grado e punti, e solo se lo scegli. Nessuna cessione a terzi per fini commerciali. Accesso, "
              "modifica o cancellazione: scrivi a iz7pdx@gmail.com.")

i18n.IT.update({
    "Feedback and ranks": "Feedback e gradi",
    "SEND": "INVIA", "MY RANK": "IL MIO GRADO", "LEADERBOARD": "CLASSIFICA", "REGISTRATION": "REGISTRAZIONE",
    "Rating only": "Solo valutazione", "Comment": "Commento", "Suggestion": "Suggerimento",
    "Bug report (with the steps)": "Segnalazione di errore (con i passi)",
    "Module review (tested on the air)": "Collaudo di un modulo (provato in aria)",
    "Type": "Tipo", "Module": "Modulo", "Rating": "Valutazione", "Text": "Testo",
    "Send": "Invia", "Refresh": "Aggiorna", "Register": "Registrati", "Forget me on this PC": "Dimentica su questo PC",
    "Callsign": "Nominativo", "Name": "Nome", "E-mail (optional)": "E-mail (facoltativa)",
    "Server address": "Indirizzo del server",
    "I agree that callsign, name and feedbacks are stored by the author of Pd4Pdx Desktop to improve the program":
        "Acconsento che nominativo, nome e feedback siano conservati dall'autore di Pd4Pdx Desktop per migliorare il programma",
    "Show me in the public leaderboard (callsign and points only)":
        "Mostrami nella classifica pubblica (solo nominativo e punti)",
    "I accept the privacy notice": "Accetto l'informativa privacy",
    PRIVACY_EN: PRIVACY_IT,
    "Accept the privacy notice first": "Prima accetta l'informativa privacy",
    "Register first (REGISTRATION tab)": "Prima registrati (scheda REGISTRAZIONE)",
    "Medals": "Medaglie", "Modules to review": "Moduli da collaudare",
    "Certificate PNG…": "Attestato PNG…", "Certificate PDF…": "Attestato PDF…",
    "points": "punti", "to the next rank": "al grado successivo", "highest rank": "grado massimo",
    "waiting to be sent": "in attesa di invio",
    "Nothing is sent until you press Send. Without internet the feedback waits and leaves with the next Send.":
        "Nulla viene inviato finché non premi Invia. Senza internet il feedback aspetta e parte con l'Invia successivo.",
    "1 point = rating · 5 = comment or suggestion (20+ characters) · 10 = bug with the steps or module review (40+)":
        "1 punto = valutazione · 5 = commento o suggerimento (20+ caratteri) · 10 = errore con i passi o collaudo di un modulo (40+)",
    "First feedback": "Primo feedback", "Bug hunter": "Cacciatore di errori", "Exterminator": "Disinfestatore",
    "Reviewer": "Collaudatore", "Field tester": "Collaudatore sul campo", "Loyal": "Fedele",
    "Inventor": "Inventore", "QO-100 operator": "Operatore QO-100", "Satellite chaser": "Cacciatore di satelliti",
    "General": "Generale",
    "Certificate": "Attestato",
    "Cosmic (dark)": "Stile cosmico (scuro)", "Orbital (light)": "Stile orbitale (chiaro)",
    "Public leaderboard (browser)": "Classifica pubblica (browser)",
    "Opens the public page in the default browser: leaderboard, scrolls and medals to download":
        "Apre la pagina pubblica nel browser predefinito: classifica, pergamene e medaglie da scaricare",
    "No address of the feedback server": "Manca l'indirizzo del server dei feedback",
    "send the first feedback": "invia il primo feedback",
    "send a bug report with the steps": "invia una segnalazione di errore con i passi",
    "send 5 bug reports": "invia 5 segnalazioni di errore",
    "review 5 different modules": "collauda 5 moduli diversi",
    "review all the modules": "collauda tutti i moduli",
    "send 10 feedbacks": "invia 10 feedback",
    "send 5 suggestions": "invia 5 suggerimenti",
    "review a module on QO-100 (DATV TX, DATV RX or RX DSP MONITOR)": "collauda un modulo sul QO-100 (DATV TX, DATV RX o RX DSP MONITOR)",
    "review Satellites, Rotator or Telemetry": "collauda Satelliti, Rotore o Telemetria",
    "reach the rank of Generale": "raggiungi il grado di Generale", "has reached the rank of": "ha raggiunto il grado di",
    "with": "con", "Pos.": "Pos.", "Rank": "Grado", "Points": "Punti",
})


PRIVACY_MAIL = "iz7pdx@gmail.com"


def server_url(store):
    url = ""
    if store:
        url = str(store.value("feedback_url", "") or "")
    if not url and os.environ.get("PD4PDX_FEEDBACK_DIR"):
        return ""          # v0.47.0: tests (data folder in the scratchpad) never reach the real server
    return url or F.FEEDBACK_URL


class RankBadge(W.QWidget):
    """The insignia of a rank: chevrons for Caporale..Maresciallo, stars for the officers, wreath for Generale."""

    def __init__(self, size=120, parent=None):
        super().__init__(parent)
        self.idx = 0
        self.setFixedSize(size, size)

    def set_rank(self, idx):
        self.idx = idx
        self.update()

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        paint_badge(p, QtCore.QRectF(self.rect()).adjusted(3, 3, -3, -3), self.idx)


def star(p, c, r, color):
    pts = [QtCore.QPointF(c.x() + (r if i % 2 == 0 else r * .42) * math.sin(i * math.pi / 5),
                          c.y() - (r if i % 2 == 0 else r * .42) * math.cos(i * math.pi / 5)) for i in range(10)]
    p.setBrush(color)
    p.setPen(QtGui.QPen(QtGui.QColor(60, 40, 0), max(1.0, r * .08)))
    p.drawPolygon(QtGui.QPolygonF(pts))


def paint_badge(p, r, idx):
    gold, dark = QtGui.QColor(242, 196, 40), QtGui.QColor(24, 34, 52)
    p.setPen(QtGui.QPen(gold, max(2.0, r.width() * .03)))
    p.setBrush(dark)
    p.drawEllipse(r)
    c, w = r.center(), r.width()
    if idx == 0:
        f = QtGui.QFont("Sans Serif")
        f.setPixelSize(int(w * .38))
        f.setBold(True)
        p.setFont(f)
        p.setPen(gold)
        p.drawText(r, QtCore.Qt.AlignCenter, "R")
    elif idx <= 3:                                     # Caporale 1 .. Maresciallo 3 chevrons
        pen = QtGui.QPen(gold, w * .07, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(QtCore.Qt.NoBrush)
        for i in range(idx):
            y = c.y() - w * .12 * (idx - 1) / 2 + i * w * .12 - w * .04
            p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(c.x() - w * .25, y), QtCore.QPointF(c.x(), y + w * .14),
                                            QtCore.QPointF(c.x() + w * .25, y)]))
    elif idx < 9:                                      # Sottotenente 1 .. Colonnello 5 stars
        n = idx - 3
        rs = w * (.13 if n <= 3 else .1 if n == 4 else .082)
        xs = [c.x() + (i - (n - 1) / 2) * rs * 2.1 for i in range(n)]
        for x in xs:
            star(p, QtCore.QPointF(x, c.y()), rs, gold)
    else:                                              # Generale: wreath and a big star
        p.setPen(QtGui.QPen(gold, w * .03))
        p.setBrush(QtCore.Qt.NoBrush)
        for deg in range(160, 381, 18):                # leaves around the lower part of the circle
            if abs(deg - 270) < 8:
                continue
            a = math.radians(deg)
            p.drawEllipse(QtCore.QPointF(c.x() + math.cos(a) * w * .36, c.y() - math.sin(a) * w * .36),
                          w * .04, w * .04)
        star(p, c, w * .22, gold)


class FeedbackWindow(W.QWidget):
    sent = QtCore.pyqtSignal(int, int, str)
    board = QtCore.pyqtSignal(object, str)

    def __init__(self, store=None, version="", folder=None, post=None, get=None, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.setObjectName("feedbackWindow")
        self.setWindowTitle("Pd4Pdx Desktop · " + T("Feedback and ranks"))
        self.store, self.version = store, version
        self.fb = F.Store(folder)
        self.post, self.get = post, get                # tests: fake server
        self.busy = False
        tabs = self.tabs = W.QTabWidget()
        tabs.addTab(self.make_send(), T("SEND"))
        tabs.addTab(self.make_rank(), T("MY RANK"))
        tabs.addTab(self.make_board(), T("LEADERBOARD"))
        tabs.addTab(self.make_reg(), T("REGISTRATION"))
        lay = W.QVBoxLayout(self)
        lay.addWidget(tabs)
        self.status = W.QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.sent.connect(self.after_send)
        self.board.connect(self.after_board)
        self.resize(900, 640)
        self.refresh()
        if not self.fb.registered():
            tabs.setCurrentIndex(3)

    # --- SEND
    def make_send(self):
        w = W.QWidget()
        f = W.QFormLayout(w)
        self.kind = W.QComboBox()
        for k, (label, pts) in F.KINDS.items():
            self.kind.addItem(f"{T(label)} · {pts} {T('points')}", k)
        self.module = W.QComboBox()
        for m in F.MODULES:
            self.module.addItem(T(m), m)
        self.rating = W.QComboBox()
        for i in range(5, 0, -1):
            self.rating.addItem("★" * i + "☆" * (5 - i), i)
        self.text = W.QPlainTextEdit()
        self.text.setPlaceholderText(T("Text"))
        self.text.textChanged.connect(self.preview_points)
        self.kind.currentIndexChanged.connect(self.preview_points)
        self.pts_label = W.QLabel()
        self.send_button = W.QPushButton(T("Send"))
        self.send_button.setObjectName("primaryKey")
        self.send_button.clicked.connect(self.send)
        note = W.QLabel(T("1 point = rating · 5 = comment or suggestion (20+ characters) · 10 = bug with the steps "
                          "or module review (40+)") + "\n" + T("Nothing is sent until you press Send. Without "
                                                             "internet the feedback waits and leaves with the next Send."))
        note.setWordWrap(True)
        f.addRow(T("Type"), self.kind)
        f.addRow(T("Module"), self.module)
        f.addRow(T("Rating"), self.rating)
        f.addRow(T("Text"), self.text)
        row = W.QHBoxLayout()
        row.addWidget(self.pts_label, 1)
        row.addWidget(self.send_button)
        f.addRow(row)
        f.addRow(note)
        return w

    def preview_points(self):
        item = {"kind": self.kind.currentData(), "text": self.text.toPlainText()}
        k = item["kind"]
        need = F.MIN_TEXT.get(k, 0)
        n = len(item["text"].strip())
        extra = f" · {n}/{need}" if need else ""
        self.pts_label.setText(f"+{F.points_of(item)} {T('points')}{extra}")

    def send(self):
        if not self.fb.registered():
            self.say(T("Register first (REGISTRATION tab)"))
            self.tabs.setCurrentIndex(3)
            return
        k = self.kind.currentData()
        if k != "rating" and not self.text.toPlainText().strip():
            self.say(T("Text") + "?")
            return
        self.fb.add(k, self.module.currentData(), self.rating.currentData(), self.text.toPlainText(), self.version)
        self.text.clear()
        self.flush()

    def flush(self):
        if self.busy:
            return
        self.busy = True
        self.send_button.setEnabled(False)
        url = server_url(self.store)

        def run():
            try:
                s, left, err = self.fb.flush(url, self.post)
            except Exception as e:                      # never down the GUI
                s, left, err = 0, len(self.fb.outbox()), str(e)
            self.sent.emit(s, left, err)
        threading.Thread(target=run, daemon=True).start()

    def after_send(self, sent, left, err):
        self.busy = False
        self.send_button.setEnabled(True)
        msg = f"{T('Send')}: {sent}"
        if left:
            msg += f" · {left} {T('waiting to be sent')}" + (f" ({err})" if err else "")
        self.say(msg)
        self.refresh()

    # --- MY RANK
    def make_rank(self):
        w = W.QWidget()
        lay = W.QHBoxLayout(w)
        left = W.QVBoxLayout()
        self.badge = RankBadge(150)
        self.rank_name = W.QLabel()
        self.rank_name.setObjectName("rankName")
        self.rank_name.setStyleSheet("font-family: 'Segoe UI'; font-size: 22px; font-weight: bold; color: #f2c428;")
        self.rank_pts = W.QLabel()
        self.rank_bar = W.QProgressBar()
        self.rank_bar.setTextVisible(True)
        b_png = W.QPushButton(T("Certificate PNG…"))
        b_pdf = W.QPushButton(T("Certificate PDF…"))
        b_png.clicked.connect(lambda: self.save_certificate("png"))
        b_pdf.clicked.connect(lambda: self.save_certificate("pdf"))
        b_web = self.web_button()
        self.cert_combo = W.QComboBox()                # v0.47.4: background style of the certificate
        for key, label in self.STYLES:
            self.cert_combo.addItem(T(label), key)
        self.cert_combo.setCurrentIndex(max(0, self.cert_combo.findData(self.cert_style())))
        self.cert_combo.currentIndexChanged.connect(
            lambda _i: self.store and self.store.setValue("cert_style", self.cert_combo.currentData()))
        for x in (self.badge, self.rank_name, self.rank_pts, self.rank_bar, self.cert_combo, b_png, b_pdf, b_web):
            left.addWidget(x, 0, QtCore.Qt.AlignHCenter if x in (self.badge, self.rank_name) else QtCore.Qt.Alignment())
        left.addStretch(1)
        lay.addLayout(left, 2)
        right = W.QVBoxLayout()
        right.addWidget(W.QLabel(T("Medals")))
        self.medals = W.QListWidget()
        right.addWidget(self.medals, 1)
        right.addWidget(W.QLabel(T("Modules to review")))
        self.modules = W.QListWidget()
        right.addWidget(self.modules, 1)
        lay.addLayout(right, 3)
        return w

    # --- LEADERBOARD
    def make_board(self):
        w = W.QWidget()
        lay = W.QVBoxLayout(w)
        self.table = W.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([T("Pos."), T("Callsign"), T("Rank"), T("Points"), T("Medals")])
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        b = W.QPushButton(T("Refresh"))
        b.clicked.connect(self.load_board)
        lay.addWidget(self.table, 1)
        row = W.QHBoxLayout()
        row.addWidget(self.web_button())
        row.addStretch(1)
        row.addWidget(b)
        lay.addLayout(row)
        return w

    def web_button(self):
        """v0.47.1: the public page (leaderboard, scrolls and medals) in the default browser."""
        b = W.QPushButton("🌐 " + T("Public leaderboard (browser)"))
        b.setObjectName("webBoard")
        b.setToolTip(T("Opens the public page in the default browser: leaderboard, scrolls and medals to download"))
        b.clicked.connect(self.open_web)
        return b

    def page_url(self):
        url = server_url(self.store)
        return url.split("?")[0] if url else ""

    def open_web(self):
        url = self.page_url()
        if not url:
            self.say(T("No address of the feedback server"))
            return
        self.opener(QtCore.QUrl(url))

    @staticmethod
    def opener(qurl):
        QtGui.QDesktopServices.openUrl(qurl)

    def load_board(self):
        url = server_url(self.store)

        def run():
            try:
                self.board.emit(F.leaderboard(url, self.get), "")
            except Exception as e:
                self.board.emit(None, str(e))
        threading.Thread(target=run, daemon=True).start()

    def after_board(self, rows, err):
        if rows is None:
            self.say(f"{T('LEADERBOARD')}: {err}")
            return
        me = self.fb.profile().get("call")
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, v in enumerate((i + 1, r["call"], r["rank"], r["points"], r["medals"])):
                it = W.QTableWidgetItem(str(v))
                if r["call"] == me:
                    it.setForeground(QtGui.QColor("#f2c428"))
                self.table.setItem(i, j, it)
        self.say(f"{T('LEADERBOARD')}: {len(rows)}")

    # --- REGISTRATION
    def make_reg(self):
        w = W.QWidget()
        f = W.QFormLayout(w)
        p = self.fb.profile()
        qrz = str(self.store.value("qrz", "") or "") if self.store else ""
        self.r_call = W.QLineEdit(p.get("call") or qrz)
        self.r_name = W.QLineEdit(p.get("name", ""))
        self.r_mail = W.QLineEdit(p.get("email", ""))
        self.r_consent = W.QCheckBox(T("I agree that callsign, name and feedbacks are stored by the author of "
                                       "Pd4Pdx Desktop to improve the program"))
        self.r_consent.setChecked(bool(p.get("consent")))
        self.r_public = W.QCheckBox(T("Show me in the public leaderboard (callsign and points only)"))
        self.r_public.setChecked(bool(p.get("public", True)))
        for c in (self.r_consent, self.r_public):
            c.setStyleSheet("QCheckBox { spacing: 8px; }")
        self.r_url = W.QLineEdit(server_url(self.store))
        self.r_url.setPlaceholderText("https://script.google.com/macros/s/…/exec")
        reg = W.QPushButton(T("Register"))
        reg.setObjectName("primaryKey")
        reg.clicked.connect(self.register)
        forget = W.QPushButton(T("Forget me on this PC"))
        forget.clicked.connect(self.forget)
        f.addRow(T("Callsign"), self.r_call)
        f.addRow(T("Name"), self.r_name)
        f.addRow(T("E-mail (optional)"), self.r_mail)
        self.r_privacy = W.QLabel(T(PRIVACY_EN))
        self.r_privacy.setObjectName("privacyNote")
        self.r_privacy.setWordWrap(True)
        self.r_privacy.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        pf = self.r_privacy.font()
        pf.setPointSizeF(max(7.0, pf.pointSizeF() * .82))
        self.r_privacy.setFont(pf)
        self.r_privacy.setStyleSheet("color:#9fb4c2")
        self.r_privacy_ok = W.QCheckBox(T("I accept the privacy notice"))
        self.r_privacy_ok.setChecked(bool(p.get("privacy")))
        self.r_privacy_ok.setStyleSheet("QCheckBox { spacing: 8px; }")
        f.addRow(self.r_consent)
        f.addRow(self.r_public)
        f.addRow(self.r_privacy)
        f.addRow(self.r_privacy_ok)
        f.addRow(T("Server address"), self.r_url)
        row = W.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(forget)
        row.addWidget(reg)
        f.addRow(row)
        return w

    def register(self):
        if not self.r_privacy_ok.isChecked():
            self.say(T("Accept the privacy notice first"))
            return
        try:
            self.fb.register(self.r_call.text(), self.r_name.text(), self.r_consent.isChecked(),
                             self.r_public.isChecked(), self.r_mail.text(), privacy=True)
        except ValueError as e:
            self.say(str(e))
            return
        if self.store:
            self.store.setValue("feedback_url", self.r_url.text().strip())
        self.say(T("Register") + ": OK")
        self.refresh()
        self.tabs.setCurrentIndex(0)

    def forget(self):
        self.fb.forget()
        self.r_consent.setChecked(False)
        self.r_privacy_ok.setChecked(False)
        self.refresh()

    # --- common
    def say(self, text):
        self.status.setText(text)

    def total(self):
        p = self.fb.profile()
        return max(int(p.get("server_points", 0)), self.fb.points())

    def refresh(self):
        self.preview_points()
        pts = self.total()
        idx, name, lo, nxt = F.rank_of(pts)
        self.badge.set_rank(idx)
        call = self.fb.profile().get("call", "")
        self.rank_name.setText(f"{call}  ·  {name}" if call else name)
        self.rank_pts.setText(f"{pts} {T('points')}" + (f" · {nxt - pts} {T('to the next rank')}" if nxt
                                                        else f" · {T('highest rank')}"))
        self.rank_bar.setRange(lo, nxt if nxt is not None else max(lo, pts))
        self.rank_bar.setValue(pts)
        self.rank_bar.setFormat(f"{pts} / {nxt}" if nxt is not None else f"{pts}")
        hist = self.fb.history()
        got = {m[0] for m in F.medals_of(hist)}
        self.medals.clear()
        for key, label, how in F.MEDALS:
            it = W.QListWidgetItem(("🏅 " if key in got else "▫ ") + T(label) + " — " + T(how))
            if key not in got:
                it.setForeground(QtGui.QColor("#6c7480"))
            self.medals.addItem(it)
        done = {h.get("module") for h in hist if h.get("kind") == "review" and F.points_of(h) >= 10}
        self.modules.clear()
        for m in F.REVIEW_MODULES:
            it = W.QListWidgetItem(("✔ " if m in done else "· ") + T(m))
            if m in done:
                it.setForeground(QtGui.QColor("#32ff6e"))
            self.modules.addItem(it)
        left = len(self.fb.outbox())
        if left:
            self.say(f"{left} {T('waiting to be sent')}")

    # v0.47.4: backgrounds per rank made by the user (folder Pd4Pdx_certificate_award): "certificate" = dark cosmic
    # (light texts), "scroll" = bright orbital (dark texts). The user's full-size folder wins over the program copy.
    STYLES = (("certificate", "Cosmic (dark)"), ("scroll", "Orbital (light)"))

    @staticmethod
    def award_dirs():
        out = []
        base = os.environ.get("LOCALAPPDATA")
        if base:
            out.append(Path(base) / "Pd4Pdx_Desktop" / "Pd4Pdx_certificate_award")
        out.append(Path(__file__).with_name("awards"))
        return out

    @classmethod
    def award_background(cls, style, idx):
        """(QImage or None, credit line) of the rank idx (0 = Recluta)."""
        import json
        for d in cls.award_dirs():
            folder = d / style
            if not folder.is_dir():
                continue
            hits = sorted(folder.glob(f"{idx + 1:02d}_*.jpg")) + sorted(folder.glob(f"{idx + 1:02d}_*.png"))
            if hits:
                img = QtGui.QImage(str(hits[0]))
                if not img.isNull():
                    credit = ""
                    try:
                        cj = json.loads((Path(__file__).with_name("awards") / "credits.json").read_text("utf-8"))
                        credit = cj.get(str(idx + 1), {}).get("credit", "")
                    except (OSError, ValueError):
                        pass
                    return img, credit
        return None, ""

    def cert_style(self):
        st = str(self.store.value("cert_style", "certificate")) if self.store else "certificate"
        return st if st in dict(self.STYLES) else "certificate"

    def certificate(self, style=None):
        """The certificate as a QImage (A4 landscape at 150 dpi)."""
        style = style or self.cert_style()
        W_, H_ = 1754, 1240
        img = QtGui.QImage(W_, H_, QtGui.QImage.Format_RGB32)
        img.fill(QtGui.QColor(16, 22, 32))
        p = QtGui.QPainter(img)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        pts = self.total()
        idx, name, _lo, _nxt = F.rank_of(pts)
        prof = self.fb.profile()
        bg, credit = self.award_background(style, idx)
        light = style == "scroll"
        if light:
            ink, soft, gold = QtGui.QColor(18, 32, 58), QtGui.QColor(60, 74, 96), QtGui.QColor(150, 100, 0)
        else:
            ink, soft, gold = QtGui.QColor(255, 255, 255), QtGui.QColor(214, 224, 238), QtGui.QColor(246, 202, 52)
        if bg is not None:
            p.drawImage(QtCore.QRect(0, 0, W_, H_), bg)
            # soft panel behind the texts: always readable, whatever is under it (Earth, satellites)
            panel = QtCore.QRectF(W_ * .2, 70, W_ * .6, H_ - 150)
            grad = QtGui.QLinearGradient(panel.topLeft(), panel.bottomLeft())
            base = QtGui.QColor(250, 248, 240) if light else QtGui.QColor(4, 10, 24)
            for t, a in ((0.0, 150), (0.5, 175), (1.0, 150)):
                c = QtGui.QColor(base)
                c.setAlpha(a)
                grad.setColorAt(t, c)
            p.setPen(QtGui.QPen(QtGui.QColor(gold.red(), gold.green(), gold.blue(), 150), 2))
            p.setBrush(QtGui.QBrush(grad))
            p.drawRoundedRect(panel, 28, 28)
        else:                                          # no backgrounds: the frame of v0.43.0
            p.setPen(QtGui.QPen(gold, 10))
            p.drawRect(40, 40, 1674, 1160)
            p.setPen(QtGui.QPen(gold, 3))
            p.drawRect(62, 62, 1630, 1116)
        logo = QtGui.QImage(str(Path(__file__).with_name("pd4pdx_logo.png")))
        if not logo.isNull():
            logo = logo.scaledToHeight(150, QtCore.Qt.SmoothTransformation)
            p.drawImage(int((W_ - logo.width()) / 2), 100, logo)

        def text(y, s, size, color=None, bold=False):
            f = QtGui.QFont("Segoe UI")             # lining figures: N0CALL, never NoCALL
            f.setStyleHint(QtGui.QFont.SansSerif)
            f.setPixelSize(size)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(color or soft)
            p.drawText(QtCore.QRectF(W_ * .2 + 20, y, W_ * .6 - 40, size * 1.5), QtCore.Qt.AlignCenter, s)
        text(275, T("Certificate").upper(), 62, gold, True)
        text(380, prof.get("call", ""), 96, ink, True)
        text(510, prof.get("name", ""), 44)
        text(585, T("has reached the rank of"), 38)
        paint_badge(p, QtCore.QRectF(W_ / 2 - 105, 650, 210, 210), idx)
        text(870, name.upper(), 70, gold, True)
        n = len(F.medals_of(self.fb.history()))
        text(975, f"{T('with')} {pts} {T('points')} · {T('Medals')}: {n}", 34)
        text(1030, f"Pd4Pdx Desktop by IZ7PDX · {self.version} · {F.now()[:10]}", 26)
        if credit:
            f = QtGui.QFont("Segoe UI")
            f.setPixelSize(15)
            p.setFont(f)
            c = QtGui.QColor(ink)
            c.setAlpha(190)
            p.setPen(c)
            p.drawText(QtCore.QRectF(40, H_ - 40, W_ - 80, 24), QtCore.Qt.AlignCenter, credit)
        p.end()
        return img

    def save_certificate(self, kind, path=None):
        if path is None:
            call = self.fb.profile().get("call", "pd4pdx") or "pd4pdx"
            path, _ = W.QFileDialog.getSaveFileName(self, T("Certificate"), f"{call}_certificate.{kind}",
                                                    "PDF (*.pdf)" if kind == "pdf" else "PNG (*.png)")
            if not path:
                return None
        img = self.certificate()
        if kind == "png":
            img.save(path, "PNG")
        else:
            pdf = QtGui.QPdfWriter(path)
            pdf.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
            pdf.setPageOrientation(QtGui.QPageLayout.Landscape)
            pdf.setResolution(150)
            p = QtGui.QPainter(pdf)
            r = p.viewport()
            sz = img.size().scaled(r.size(), QtCore.Qt.KeepAspectRatio)
            p.drawImage(QtCore.QRect(r.x(), r.y(), sz.width(), sz.height()), img)
            p.end()
        self.say(f"{T('Certificate')}: {path}")
        return path
