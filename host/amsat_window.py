"""v0.57.1 (the user, 30/12): AMSAT STATUS window (Tools > AMSAT satellite status).

Every 60 minutes reads https://status.amsat.org/ (amsat_status.py) and shows one tile per satellite: its picture
(host/sat_img or the user's folder) in a ring with the colour of the AMSAT status, the name and one dot per mode.
Mouse over a tile: the picture grows smoothly and a card shows the modes with their last reports, the
transmitters of the Pd4Pdx list (type, mode, downlink / uplink), the next pass (AOS, max EL, LOS, AZ) and the
position now. Click: SATELLITE TRACKING (Satellites window on that satellite + ROTATOR window).
"""
import datetime
import os
import threading
import time

from qt import QtCore, QtGui
from qt import QtWidgets as W

import amsat_status as A
from i18n import T

REFRESH_S = 3600
TILE_W, TILE_H = 132, 158
PIC = 86
GROW = 1.28


def fmt_mhz(v):
    return f"{v:.4f}".rstrip("0").rstrip(".") if v else "—"


class SatTile(W.QWidget):
    clicked = QtCore.Signal(str)
    hovered = QtCore.Signal(object, bool)

    def __init__(self, name, sat, pix, parent=None):
        super().__init__(parent)
        self.name, self.sat, self.pix = name, sat, pix
        self.scale = 1.0
        self.status = A.overall(sat)
        self.setFixedSize(TILE_W, TILE_H)
        self.setMouseTracking(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.anim = QtCore.QVariantAnimation(self)
        self.anim.setDuration(180)
        self.anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self.set_scale)

    def set_scale(self, v):
        self.scale = float(v)
        self.update()

    def grow(self, on):
        self.anim.stop()
        self.anim.setStartValue(self.scale)
        self.anim.setEndValue(GROW if on else 1.0)
        self.anim.start()

    def enterEvent(self, e):
        self.grow(True)
        self.raise_()
        self.hovered.emit(self, True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.grow(False)
        self.hovered.emit(self, False)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton and self.rect().contains(e.position().toPoint()
                                                                       if hasattr(e, "position") else e.pos()):
            self.clicked.emit(self.name)

    def paintEvent(self, _e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        col = QtGui.QColor(A.STATUS_COLOR[self.status])
        d = PIC * (1 + (self.scale - 1) * 0.55)          # the picture grows inside the tile
        cx, cy = self.width() / 2, 8 + PIC / 2 + 2
        r = QtCore.QRectF(cx - d / 2, cy - d / 2, d, d)
        if self.scale > 1.01:
            glow = QtGui.QRadialGradient(QtCore.QPointF(cx, cy), d * 0.75)
            c2 = QtGui.QColor(col)
            c2.setAlpha(int(110 * (self.scale - 1) / (GROW - 1)))
            glow.setColorAt(0.6, c2)
            glow.setColorAt(1.0, QtGui.QColor(0, 0, 0, 0))
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QtCore.QPointF(cx, cy), d * 0.75, d * 0.75)
        path = QtGui.QPainterPath()
        path.addEllipse(r)
        p.save()
        p.setClipPath(path)
        p.fillRect(r, QtGui.QColor("#0b1320"))
        if self.pix is not None and not self.pix.isNull():
            p.drawPixmap(r, self.pix, QtCore.QRectF(self.pix.rect()))
        else:
            p.setPen(QtGui.QColor("#8fa3b8"))
            p.setFont(QtGui.QFont("Segoe UI", 11, QtGui.QFont.Bold))
            p.drawText(r, QtCore.Qt.AlignCenter, self.name[:8])
        p.restore()
        p.setBrush(QtCore.Qt.NoBrush)
        p.setPen(QtGui.QPen(col, 4))
        p.drawEllipse(r)
        # name and mode dots
        f = QtGui.QFont("Segoe UI", 9, QtGui.QFont.Bold)
        p.setFont(f)
        p.setPen(QtGui.QColor("#e6edf3"))
        ty = 8 + PIC + 12
        p.drawText(QtCore.QRectF(0, ty, self.width(), 18), QtCore.Qt.AlignCenter,
                   p.fontMetrics().elidedText(self.name, QtCore.Qt.ElideRight, self.width() - 6))
        modes = self.sat["modes"]
        n = len(modes)
        w = 10
        x0 = cx - (n * w + (n - 1) * 4) / 2
        for i, m in enumerate(modes):
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(A.STATUS_COLOR[m["status"]]))
            p.drawRoundedRect(QtCore.QRectF(x0 + i * (w + 4), ty + 22, w, 10), 3, 3)
        p.end()


class SatCard(W.QFrame):
    """Card shown beside the tile under the mouse."""

    def __init__(self, parent=None):
        super().__init__(parent, QtCore.Qt.ToolTip | QtCore.Qt.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
        self.setObjectName("amsatCard")
        self.setStyleSheet("QFrame#amsatCard{background:#0d1522;border:1px solid #3d5a80;border-radius:8px}"
                           " QLabel{color:#dfe6ee;background:transparent}")
        lay = W.QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        self.text = W.QLabel()
        self.text.setTextFormat(QtCore.Qt.RichText)
        self.text.setWordWrap(True)
        self.text.setFixedWidth(400)
        lay.addWidget(self.text)

    def show_for(self, tile, html):
        self.text.setText(html)
        self.adjustSize()
        g = tile.mapToGlobal(QtCore.QPoint(tile.width() + 6, 0))
        scr = (tile.screen() or QtGui.QGuiApplication.primaryScreen()).availableGeometry()
        x, y = g.x(), g.y()
        if x + self.width() > scr.right():
            x = tile.mapToGlobal(QtCore.QPoint(-self.width() - 6, 0)).x()
        y = max(scr.top(), min(y, scr.bottom() - self.height()))
        self.move(x, y)
        self.show()
        self.raise_()


class AmsatWindow(W.QWidget):
    def __init__(self, main=None, parent=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.main = main
        self.setWindowTitle("Pd4Pdx Desktop · " + T("AMSAT satellite status"))
        self.resize(1180, 760)
        self.data, self.fetched = A.load_cache()
        self.error = ""
        self.busy = False
        self.last_try = 0.0
        self.filter = "all"
        self.tiles = []
        self.pix_cache = {}
        self.setObjectName("amsatWin")
        self.setStyleSheet("QWidget#amsatWin{background:#070c14} QWidget#amsatWin QLabel{color:#dfe6ee}")
        lay = W.QVBoxLayout(self)
        head = W.QHBoxLayout()
        title = W.QLabel(T("AMSAT SATELLITE STATUS"))
        title.setStyleSheet("font-size:20px;font-weight:bold;color:#ffc93c")
        head.addWidget(title)
        head.addSpacing(16)
        self.when = W.QLabel("")
        head.addWidget(self.when)
        head.addStretch(1)
        self.fkeys = W.QButtonGroup(self)
        for k, label in (("all", "ALL"), ("active", "Active"), ("beacon", "Telemetry / beacon only"),
                         ("not_heard", "Not heard")):
            b = W.QPushButton(T(label))
            b.setCheckable(True)
            b.kind = k
            if k != "all":
                b.setStyleSheet(f"QPushButton{{border-left:6px solid {A.STATUS_COLOR[k]}}}")
            self.fkeys.addButton(b)
            head.addWidget(b)
            if k == "all":
                b.setChecked(True)
        self.fkeys.buttonClicked.connect(self.set_filter)
        upd = W.QPushButton(T("Update now"))
        upd.clicked.connect(lambda: self.refresh(force=True))
        head.addWidget(upd)
        lay.addLayout(head)
        legend = W.QLabel(" · ".join(f'<span style="color:{A.STATUS_COLOR[k]}">●</span> {T(A.STATUS_TEXT[k])}'
                                     for k in ("active", "beacon", "not_heard", "conflict", "none")) +
                          " · " + T("mouse over = card, click = SATELLITE TRACKING") +
                          ' · <a style="color:#7cc4ff" href="https://status.amsat.org/">status.amsat.org</a>')
        legend.setOpenExternalLinks(True)
        lay.addWidget(legend)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea{background:#070c14;border:0}")
        self.grid_host = W.QWidget()
        self.grid_host.setStyleSheet("background:#070c14")
        self.grid = W.QGridLayout(self.grid_host)
        self.grid.setSpacing(8)
        self.grid.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.scroll.setWidget(self.grid_host)
        lay.addWidget(self.scroll, 1)
        self.card = SatCard()
        self.cols = 0
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(30 * 1000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.poll = QtCore.QTimer(self)
        self.poll.setInterval(300)
        self.poll.timeout.connect(self.check_done)
        self.rebuild()
        QtCore.QTimer.singleShot(0, self.refresh)

    # --- data -------------------------------------------------------------------------------------------------
    def age_s(self):
        if not self.fetched:
            return 1e9
        try:
            t = datetime.datetime.strptime(self.fetched, "%Y-%m-%d %H:%M")
        except ValueError:
            return 1e9
        return (datetime.datetime.utcnow() - t).total_seconds()

    def refresh(self, force=False):
        """Fetch when the data is older than an hour (or on request); never more than once a minute."""
        if self.busy or os.environ.get("PD4PDX_NO_AMSAT"):
            return
        if not force and self.age_s() < REFRESH_S:
            self.show_when()
            return
        if time.time() - self.last_try < (5 if force else 60):
            return
        self.last_try = time.time()
        self.busy = True
        self.when.setText(T("Reading status.amsat.org…"))

        def run():
            try:
                self._new = A.update()
                self.error = ""
            except Exception as e:
                self._new = None
                self.error = str(e)[:90]
            self.busy = False
        threading.Thread(target=run, daemon=True).start()
        self.poll.start()

    def check_done(self):
        if self.busy:
            return
        self.poll.stop()
        if getattr(self, "_new", None):
            self.data, self.fetched = self._new
            self._new = None
            self.rebuild()
        self.show_when()

    def show_when(self):
        if self.fetched:
            nxt = max(0, int((REFRESH_S - self.age_s()) / 60))
            txt = f"{T('updated')} {self.fetched} UTC · {T('next in')} {nxt} min · {len(self.data)} {T('satellites')}"
        else:
            txt = T("No data yet")
        if self.error:
            txt += f" · ⚠ {self.error}"
        self.when.setText(txt)

    def set_data(self, data, fetched):
        """For the tests and for an update from outside."""
        self.data, self.fetched = data, fetched
        self.rebuild()
        self.show_when()

    # --- tiles ------------------------------------------------------------------------------------------------
    def pixmap(self, name):
        if name not in self.pix_cache:
            pm = None
            try:
                import source_info
                path = source_info.photo_path(name)
                if path:
                    pm = QtGui.QPixmap(str(path))
                    if not pm.isNull():
                        side = min(pm.width(), pm.height())
                        pm = pm.copy((pm.width() - side) // 2, (pm.height() - side) // 2, side, side).scaled(
                            int(PIC * GROW * 1.2), int(PIC * GROW * 1.2), QtCore.Qt.KeepAspectRatio,
                            QtCore.Qt.SmoothTransformation)
            except Exception:
                pm = None
            self.pix_cache[name] = pm
        return self.pix_cache[name]

    def set_filter(self, b):
        self.filter = b.kind
        self.rebuild()

    def rebuild(self):
        for t in self.tiles:
            t.setParent(None)
            t.deleteLater()
        self.tiles = []
        order = {"active": 0, "beacon": 1, "conflict": 2, "not_heard": 3, "none": 4}
        items = sorted(self.data.items(), key=lambda kv: (order[A.overall(kv[1])], kv[0]))
        for name, sat in items:
            if self.filter != "all" and A.overall(sat) != self.filter and not (
                    self.filter == "beacon" and A.overall(sat) == "conflict"):
                continue
            t = SatTile(name, sat, self.pixmap(name))
            t.clicked.connect(self.open_tracking)
            t.hovered.connect(self.hover)
            self.tiles.append(t)
        self.cols = 0
        self.lay_tiles()
        self.show_when()

    def lay_tiles(self):
        cols = max(1, (self.scroll.viewport().width() - 16) // (TILE_W + 8))
        if cols == self.cols and all(t.parent() is self.grid_host for t in self.tiles):
            return
        self.cols = cols
        for i, t in enumerate(self.tiles):
            self.grid.addWidget(t, i // cols, i % cols)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.lay_tiles()

    # --- card -------------------------------------------------------------------------------------------------
    def sat_window(self):
        if self.main is None:
            return None
        return getattr(self.main, "sat_win", None) or (self.main.ensure_sats() if hasattr(self.main, "ensure_sats")
                                                       else None)

    def card_html(self, name, sat):
        st = A.overall(sat)
        h = [f'<div style="font-size:17px;font-weight:bold;color:#ffc93c">{name}'
             + (f' <span style="color:#8fa3b8;font-size:12px">AMSAT {sat["amsat"]}</span>'
                if sat["amsat"].upper() != name else "") + "</div>",
             f'<div style="color:{A.STATUS_COLOR[st]};font-weight:bold">● {T(A.STATUS_TEXT[st])}</div>']
        h.append('<table cellspacing="0" cellpadding="2">')
        for m in sat["modes"]:
            r = m["reports"][0] if m["reports"] else None
            last = (f'{r["call"]} {r["grid"]} · {r["time"][5:]} UTC · {T(r["status"])}' if r else "—")
            h.append(f'<tr><td><span style="color:{A.STATUS_COLOR[m["status"]]}">■</span> <b>{m["mode"]}</b></td>'
                     f'<td style="color:#aab6c4">{last}</td></tr>')
        h.append("</table>")
        sw = self.sat_window()
        if sw is not None:
            try:
                import sat_track as S
                rows = sw.sat_rows(name)[:5]
                if rows:
                    h.append(f'<div style="margin-top:6px;color:#7cc4ff"><b>{T("Transmitters")}</b></div>'
                             '<table cellspacing="0" cellpadding="1">')
                    for r in rows:
                        dl, ul = S.centre(r[3], r[4]), S.centre(r[1], r[2])
                        h.append(f"<tr><td>{T(S.tx_label(r[0], r[6], r[7]))}</td><td>{r[5]}</td>"
                                 f"<td>DL {fmt_mhz(dl)}</td><td>{'UL ' + fmt_mhz(ul) if ul else ''}</td></tr>")
                    h.append("</table>")
                b = sw.body(name)
                if b is not None and sw.obs_ok:
                    now = S.state(b, sw.obs)
                    vis = now["el"] >= 0
                    h.append(f'<div style="margin-top:6px"><b>{T("Now")}</b>: AZ {now["az"]:.0f}° EL '
                             f'{now["el"]:+.0f}° · {now["range_km"]:.0f} km' +
                             (f' · <span style="color:#43d65a">{T("IN VIEW")}</span>' if vis else "") + "</div>")
                    p = sw.next_pass.get(name)
                    if p is None:
                        ps = S.passes(b, S.observer(str(sw.obs.lat), str(sw.obs.lon)), None, 24, 1)
                        p = ps[0] if ps else None
                    if p:
                        aos, _tca, mx, los, az0, az1 = p
                        mins = int((aos - S.utcnow()).total_seconds() / 60)
                        h.append(f"<div><b>{T('Next pass')}</b>: AOS {aos:%d/%m %H:%M} UTC "
                                 f"({T('in')} {mins // 60} h {mins % 60:02d} min) · "
                                 f"<b>EL MAX {mx:.0f}°</b> · LOS {los:%H:%M} · AZ {az0:.0f}° → {az1:.0f}°</div>")
                elif b is None:
                    h.append(f'<div style="color:#8fa3b8">{T("No orbital elements in Pd4Pdx for this satellite")}</div>')
            except Exception as e:
                h.append(f'<div style="color:#8fa3b8">{e}</div>')
        h.append(f'<div style="margin-top:6px;color:#8fa3b8">{T("Click = SATELLITE TRACKING")}</div>')
        return "".join(h)

    def hover(self, tile, on):
        if on:
            self.card.show_for(tile, self.card_html(tile.name, tile.sat))
        else:
            self.card.hide()

    def open_tracking(self, name):
        self.card.hide()
        if self.main is None:
            return
        sw = self.main.open_sats() if hasattr(self.main, "open_sats") else None
        if sw is None:
            return
        tb = getattr(sw, "table", None)
        if tb is not None:
            for r in range(tb.rowCount()):
                it = tb.item(r, 0)
                if it is not None and it.data(QtCore.Qt.UserRole) == name:
                    tb.setCurrentCell(r, 0)
                    sw.choose()
                    break
            sw.tabs.setCurrentIndex(0)
        if sw.body(name) is not None:
            sw.open_rotator_view(name)

    def hideEvent(self, e):
        self.card.hide()
        super().hideEvent(e)

    def closeEvent(self, e):
        self.card.hide()
        super().closeEvent(e)
