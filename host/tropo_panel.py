"""DATV TROPO page of the main window (v0.31.0): correspondent station (call, locator -> distance and azimuth),
rotator GOTO / STOP toward it, QSO with the reception data (frequency, SR, MODCOD, best MER, service) and the log.

The page gets from the main window:
  rx_info()  -> {"freq", "sr_ks", "lock", "mer", "modcod", "service", "running"} of the DATV RX
  tx_info()  -> {"freq"} of the TX (0 = unknown)
  rotor_host() -> the Satellites window (owner of the one rotator connection), or None
The rotator moves ONLY with the GOTO key of this page (or STOP); it never moves by itself.
"""
from qt import QtCore
from qt import QtWidgets as W

import json
import os

import adif
import tropo
from i18n import T


def big(label, px, bold=True, color=None):
    f = label.font()
    f.setPixelSize(px)
    f.setBold(bold)
    label.setFont(f)
    if color:
        label.setStyleSheet(f"color:{color}")
    return label


class TropoPanel(W.QWidget):
    logged = QtCore.pyqtSignal(dict)

    def __init__(self, store=None, rx_info=None, tx_info=None, rotor_host=None, log=None, sounds=None,
                 qso_log=None, parent=None):
        super().__init__(parent)
        self.store, self.rx_info, self.tx_info = store, rx_info, tx_info
        self.rotor_host, self.log, self.sounds = rotor_host, log, sounds
        self.qlog = qso_log if qso_log is not None else tropo.QsoLog()
        self.qso_start = None
        self.best_mer = None
        self.seen = {}                      # last RX data seen during the QSO
        lay = W.QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.addWidget(self.build_station(), 3)
        lay.addWidget(self.build_qso(), 3)
        lay.addWidget(self.build_log(), 4)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.update_path()
        self.fill_log()
        self.tick()

    # --- settings and helpers -----------------------------------------------------------------------------------------
    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def save(self, key, value):
        if self.store is not None:
            self.store.setValue(key, value)

    def say(self, text):
        if self.log is not None:
            self.log(text)

    def sound(self, ev):
        if self.sounds is not None:
            try:
                self.sounds.play(ev)
            except Exception:
                pass

    # --- correspondent station ----------------------------------------------------------------------------------------
    def build_station(self):
        box = W.QGroupBox(T("Correspondent station"))
        g = W.QGridLayout(box)
        self.call = W.QLineEdit(str(self.setting("tropo_call", "")))
        self.call.setPlaceholderText("N1CALL")
        self.call.setMaxLength(16)
        self.his_loc = W.QLineEdit(str(self.setting("tropo_loc", "")))
        self.his_loc.setPlaceholderText("JN61FV")
        self.his_loc.setMaxLength(8)
        self.my_loc = W.QLineEdit(str(self.setting("locator", "")))
        self.my_loc.setPlaceholderText("JN63GV")
        self.my_loc.setMaxLength(8)
        self.my_loc.setToolTip(T("Your locator (the same of the Satellites window)"))
        for w in (self.call, self.his_loc, self.my_loc):
            w.textEdited.connect(lambda _t, w=w: w.setText(w.text().upper()))
            w.textChanged.connect(lambda _t: self.update_path())
        self.call.editingFinished.connect(lambda: self.save("tropo_call", self.call.text().strip()))
        self.his_loc.editingFinished.connect(lambda: self.save("tropo_loc", self.his_loc.text().strip()))
        self.my_loc.editingFinished.connect(self.my_loc_done)
        self.path_lab = big(W.QLabel("—"), 22, color="#ffd21e")
        self.path_lab.setObjectName("tropoPath")
        self.back_lab = W.QLabel("")
        self.goto_btn = W.QPushButton(T("ROTATOR GOTO"))
        self.goto_btn.setToolTip(T("Turns the antenna to the azimuth of the correspondent (short path); "
                                   "the elevation is not changed"))
        self.goto_btn.clicked.connect(self.goto)
        self.stop_btn = W.QPushButton("STOP")
        self.stop_btn.setStyleSheet("background:#a02020;color:white")
        self.stop_btn.clicked.connect(self.rot_stop)
        self.conn_btn = W.QPushButton(T("CONNECT ROTATOR"))
        self.conn_btn.setToolTip(T("Connects the rotator chosen in ROTATOR → ROTATOR SETTINGS"))
        self.conn_btn.clicked.connect(self.rot_connect)
        self.rot_lab = W.QLabel(T("Rotator: not connected"))
        rows = ((T("Call"), self.call), (T("His locator"), self.his_loc), (T("My locator"), self.my_loc))
        for i, (t, w) in enumerate(rows):
            g.addWidget(W.QLabel(t), i, 0)
            g.addWidget(w, i, 1, 1, 2 if i else 1)
        self.qrz_btn = W.QPushButton("QRZ.com")                 # v0.51.0: name, country, locator of the call
        self.qrz_btn.setToolTip(T("Looks up the call on QRZ.com (your account in Settings > QRZ.com) and fills "
                                  "his locator"))
        self.qrz_btn.clicked.connect(self.qrz_lookup)
        g.addWidget(self.qrz_btn, 0, 2)
        self.qrz_lab = W.QLabel("")
        self.qrz_lab.setWordWrap(True)
        g.addWidget(self.qrz_lab, 8, 0, 1, 3)
        g.addWidget(self.path_lab, 3, 0, 1, 3)
        g.addWidget(self.back_lab, 4, 0, 1, 3)
        hb = W.QHBoxLayout()
        hb.addWidget(self.goto_btn, 2)
        hb.addWidget(self.stop_btn, 1)
        hb.addWidget(self.conn_btn, 2)
        g.addLayout(hb, 5, 0, 1, 3)
        g.addWidget(self.rot_lab, 6, 0, 1, 3)
        g.setRowStretch(7, 1)
        return box

    qrz_done = QtCore.pyqtSignal(object)

    def qrz_lookup(self):
        import threading
        import qrz_lookup
        call = self.call.text().strip().upper()
        if not call:
            return
        self.qrz_lab.setText("QRZ.com: " + T("looking up") + f" {call}…")
        self.qrz_btn.setEnabled(False)
        if not hasattr(self, "_qrz_hooked"):
            self._qrz_hooked = True
            self.qrz_done.connect(self.qrz_show)

        def work():
            try:
                user, pw = qrz_lookup.load_account()
                if getattr(self, "_qrz", None) is None or self._qrz.user != user:
                    self._qrz = qrz_lookup.Client(user, pw)
                self.qrz_done.emit(self._qrz.lookup(call))
            except Exception as e:
                self.qrz_done.emit(str(e))
        threading.Thread(target=work, daemon=True, name="qrz").start()

    def qrz_show(self, info):
        self.qrz_btn.setEnabled(True)
        if isinstance(info, str):
            self.qrz_lab.setText(info)
            return
        grid = info.get("grid", "")
        self.qrz_lab.setText(" · ".join(x for x in (info.get("call"), info.get("name"), info.get("qth"),
                                                      info.get("country"), grid) if x))
        if grid and tropo.loc_ok(grid.upper()):
            self.his_loc.setText(grid.upper())
            self.save("tropo_loc", grid.upper())

    def my_loc_done(self):
        s = self.my_loc.text().strip().upper()
        if tropo.loc_ok(s):
            self.save("locator", s)
            w = self.rotor_host() if self.rotor_host else None
            if w is not None and hasattr(w, "loc") and w.loc.text().strip().upper() != s:
                w.loc.setText(s)
                w.locator_changed()

    def current_path(self):
        try:
            return tropo.path(self.my_loc.text(), self.his_loc.text())
        except ValueError:
            return None

    def update_path(self):
        p = self.current_path()
        if p is None:
            mine, his = tropo.loc_ok(self.my_loc.text()), tropo.loc_ok(self.his_loc.text())
            self.path_lab.setText("—")
            self.back_lab.setText(T("Write your locator") if not mine else
                                  T("Write the locator of the correspondent") if not his else "")
            self.goto_btn.setEnabled(False)
            return None
        near = tropo.near(self.my_loc.text(), self.his_loc.text())
        if near:                                         # v0.77.0: AZ 0.0 would be an invented direction
            self.path_lab.setText(f"< {near['km']} km")
            self.back_lab.setText(T("Stations too close: no azimuth"))
            self.goto_btn.setEnabled(False)
            return None
        self.path_lab.setText(f"{p['km']:.0f} km   AZ {p['az']:.1f}°")
        self.back_lab.setText(T("His antenna toward you: AZ {a:.1f}° · long path {k:.0f} km")
                              .format(a=p["back_az"], k=p["long_km"]))
        self.goto_btn.setEnabled(True)
        return p

    # --- rotator (the connection of the Satellites window) ----------------------------------------------------------
    def rotor(self):
        w = self.rotor_host() if self.rotor_host else None
        return w, (getattr(w, "rot", None) if w is not None else None)

    def rot_connect(self):
        w, rot = self.rotor()
        if w is None:
            return
        if rot is None:
            w.rconnect.setChecked(True)
        w, rot = self.rotor()
        if rot is None:
            self.say(T("Rotator: choose and set it in ROTATOR → ROTATOR SETTINGS"))
            if hasattr(w, "open_rotor_settings"):
                w.open_rotor_settings()
        self.tick()

    def goto(self):
        p = self.update_path()
        if p is None:
            return False
        w, rot = self.rotor()
        if rot is None:
            self.say(T("Rotator not connected: CONNECT ROTATOR first"))
            self.sound("unlock")
            return False
        if getattr(w, "tracking", None):
            self.say(T("The rotator is tracking {s}: stop the tracking first").format(s=w.tracking))
            self.sound("unlock")
            return False
        ok = w.rotor_goto(round(p["az"], 1), None)
        self.say(f"TROPO GOTO AZ {p['az']:.1f}° → {self.call.text().strip() or self.his_loc.text().strip()}"
                 + ("" if ok else " · " + str(getattr(rot, "error", ""))))
        self.sound("slot")
        return ok

    def rot_stop(self):
        w, rot = self.rotor()
        if rot is not None:
            w.rotor_stop()
            self.say("TROPO STOP")

    # --- QSO ---------------------------------------------------------------------------------------------------------
    def build_qso(self):
        box = W.QGroupBox("QSO")
        g = W.QGridLayout(box)
        self.qso_btn = W.QPushButton(T("START QSO"))
        self.qso_btn.setCheckable(True)
        self.qso_btn.toggled.connect(self.qso_toggled)
        self.qso_time = big(W.QLabel("—"), 16)
        self.rx_lab = W.QLabel("")
        self.rx_lab.setWordWrap(True)
        self.rx_lab.setMinimumHeight(self.rx_lab.fontMetrics().lineSpacing() * 3 + 6)
        self.sent = W.QLineEdit()
        self.sent.setPlaceholderText(T("e.g. MER 9 / D5 / 59"))
        self.rcvd = W.QLineEdit()
        self.rcvd.setPlaceholderText(T("what he reports"))
        self.note = W.QLineEdit()
        self.note.setPlaceholderText(T("note (power, antenna, conditions...)"))
        self.save_btn = W.QPushButton(T("SAVE QSO"))
        self.save_btn.setStyleSheet("font-weight:bold")
        self.save_btn.clicked.connect(self.save_qso)
        g.addWidget(self.qso_btn, 0, 0)
        g.addWidget(self.qso_time, 0, 1)
        g.addWidget(self.rx_lab, 1, 0, 1, 2)
        rows = ((T("Report sent"), self.sent), (T("Report received"), self.rcvd), (T("Note"), self.note))
        for i, (t, w) in enumerate(rows, 2):
            g.addWidget(W.QLabel(t), i, 0)
            g.addWidget(w, i, 1)
        g.addWidget(self.save_btn, 5, 0, 1, 2)
        g.setRowStretch(6, 1)
        return box

    def qso_toggled(self, on):
        if on:
            self.qso_start = tropo.utc_now()
            self.best_mer = None
            self.seen = {}
            self.qso_btn.setText(T("QSO RUNNING"))
            self.qso_btn.setStyleSheet("background:#1f7a32;color:white;font-weight:bold")
            self.sound("slot")
        else:
            self.qso_btn.setText(T("START QSO"))
            self.qso_btn.setStyleSheet("")
        self.tick()

    def read_rx(self):
        try:
            return dict(self.rx_info()) if self.rx_info else {}
        except Exception:
            return {}

    def tick(self):
        for box, key in ((self.call, "tropo_call"), (self.his_loc, "tropo_loc")):      # v0.74.0: station chosen in the
            v = str(self.setting(key, "") or "")                                        # ROTATOR or SSTV window
            if self.store is not None and v != getattr(self, "_seen_" + key, None):
                setattr(self, "_seen_" + key, v)
                if not box.hasFocus() and box.text() != v:
                    box.setText(v)
        rx = self.read_rx()
        if rx.get("running"):
            if rx.get("lock") and rx.get("mer") is not None:
                if self.best_mer is None or rx["mer"] > self.best_mer:
                    self.best_mer = rx["mer"]
            for k in ("freq", "sr_ks", "modcod", "service"):
                if rx.get(k):
                    self.seen[k] = rx[k]
            mer = f"MER {rx['mer']:.1f} dB" if rx.get("mer") is not None else "MER —"
            self.rx_lab.setText(
                f"RX {rx.get('freq', 0):.3f} MHz · {rx.get('sr_ks', 0)} kS · "
                + ("LOCK" if rx.get("lock") else T("searching")) + f" · {mer}"
                + (f" · {rx['modcod']}" if rx.get("modcod") else "")
                + (f" · {rx['service']}" if rx.get("service") else "")
                + (f"\n{T('best MER of the QSO')}: {self.best_mer:.1f} dB" if self.best_mer is not None else ""))
        else:
            self.rx_lab.setText(T("DATV RX stopped: RX START to receive the correspondent")
                                + (f"\n{T('best MER of the QSO')}: {self.best_mer:.1f} dB"
                                   if self.best_mer is not None else ""))
        if self.qso_start is not None and self.qso_btn.isChecked():
            s = int((tropo.utc_now() - self.qso_start).total_seconds())
            self.qso_time.setText(f"{self.qso_start:%H:%M:%S} UTC · {s // 60:02d}:{s % 60:02d}")
        elif self.qso_start is None:
            self.qso_time.setText(f"{tropo.utc_now():%H:%M:%S} UTC")
        w, rot = self.rotor()
        if rot is None:
            self.rot_lab.setText(T("Rotator: not connected"))
            self.conn_btn.setVisible(True)
        else:
            self.conn_btn.setVisible(False)
            pos = f"AZ {rot.az:.1f}°" if getattr(rot, "online", False) and rot.az is not None else \
                (getattr(rot, "error", "") or "…")
            p = self.current_path()
            if p is not None and getattr(rot, "az", None) is not None and self.goto_btn.isEnabled():
                err = (p["az"] - rot.az + 180) % 360 - 180
                pos += "   " + T("error {e:+.1f}°").format(e=err)
            if getattr(w, "tracking", None):
                pos += "   " + T("(tracking {s})").format(s=w.tracking)
            self.rot_lab.setText(T("Rotator") + ": " + pos)

    def save_qso(self):
        call, his = self.call.text().strip().upper(), self.his_loc.text().strip().upper()
        if not call:
            self.say(T("QSO not saved: write the call of the correspondent"))
            self.sound("unlock")
            self.call.setFocus()
            return None
        rx = self.read_rx()
        seen = dict(self.seen)
        for k in ("freq", "sr_ks", "modcod", "service"):
            if rx.get(k) and k not in seen:
                seen[k] = rx[k]
        mer = self.best_mer
        if mer is None and rx.get("lock") and rx.get("mer") is not None:
            mer = rx["mer"]
        try:
            ftx = float((self.tx_info() or {}).get("freq", 0)) if self.tx_info else 0.0
        except Exception:
            ftx = 0.0
        end = tropo.utc_now()
        q = tropo.make_qso(call, his, self.my_loc.text(), self.qso_start or end, end,
                           freq_tx=ftx, freq_rx=seen.get("freq", 0.0), sr_ks=seen.get("sr_ks", 0),
                           modcod=seen.get("modcod", ""), mer_db=mer, rst_sent=self.sent.text(),
                           rst_rcvd=self.rcvd.text(), service=seen.get("service", ""), comment=self.note.text(),
                           my_call=str(self.setting("qrz", "")))
        try:
            q = self.qlog.add(q)
        except OSError as e:
            self.say(T("QSO not saved") + f": {e}")
            return None
        self.say(T("QSO saved") + f": {q['call']} {q['gridsquare']} "
                 + (f"{q['distance']} km " if q.get("distance") is not None else "")
                 + (f"MER {q['mer_db']:.1f} dB" if q.get("mer_db") is not None else ""))
        self.sound("lock")
        if self.qso_btn.isChecked():
            self.qso_btn.setChecked(False)
        self.qso_start = None
        self.best_mer = None
        self.seen = {}
        for w in (self.sent, self.rcvd, self.note):
            w.clear()
        self.fill_log()
        self.logged.emit(q)
        for t in self.targets():                 # v0.32.0: automatic sending to the logging programs
            if t.get("auto"):
                self.send_to(t, [q])
        return q

    # --- log ---------------------------------------------------------------------------------------------------------
    COLS = (("UTC", None), ("Call", "call"), ("Loc", "gridsquare"), ("km", "distance"), ("Band", "band"),
            ("MHz", "freq_rx"), ("kS", "sr_ks"), ("MODCOD", "modcod"), ("MER", "mer_db"), ("S", "rst_sent"),
            ("R", "rst_rcvd"), ("Log", "sent"), ("Note", "comment"))

    def build_log(self):
        box = W.QGroupBox(T("QSO log"))
        v = W.QVBoxLayout(box)
        self.table = W.QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels([T(c[0]) for c in self.COLS])
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemDoubleClicked.connect(self.reuse_row)
        self.table.setToolTip(T("Double click: the call and locator of that QSO go in the correspondent station"))
        v.addWidget(self.table, 1)
        hb = W.QHBoxLayout()
        self.count_lab = W.QLabel("")
        hb.addWidget(self.count_lab, 1)
        self.send_btn = W.QToolButton()
        self.send_btn.setText(T("Send to log") + " ▾")
        self.send_btn.setPopupMode(W.QToolButton.InstantPopup)
        self.send_btn.setToolTip(T("The selected QSO (or, with none selected, those not yet sent there) go to the "
                                   "logging program"))
        self.send_menu = W.QMenu(self.send_btn)
        self.send_menu.aboutToShow.connect(self.fill_send_menu)
        self.send_btn.setMenu(self.send_menu)
        hb.addWidget(self.send_btn)
        exp = W.QPushButton(T("Export ADIF…"))
        exp.clicked.connect(self.export_adif)
        hb.addWidget(exp)
        cfg = W.QPushButton(T("Log programs…"))
        cfg.clicked.connect(self.configure_targets)
        hb.addWidget(cfg)
        self.del_btn = W.QPushButton(T("Delete QSO"))
        self.del_btn.clicked.connect(self.delete_selected)
        hb.addWidget(self.del_btn)
        v.addLayout(hb)
        return box

    def fill_log(self):
        items = self.qlog.recent()
        self.table.setRowCount(len(items))
        for r, q in enumerate(items):
            for c, (_h, key) in enumerate(self.COLS):
                if key is None:
                    d, t = q.get("qso_date", ""), q.get("time_on", "")
                    text = f"{d[6:8]}/{d[4:6]} {t[0:2]}:{t[2:4]}" if len(d) == 8 and len(t) >= 4 else ""
                elif key == "sent":
                    text = ", ".join(sorted((q.get("sent") or {}).keys()))
                else:
                    v = q.get(key)
                    text = "" if v in (None, "", 0) else (f"{v:.3f}" if key == "freq_rx" else
                                                          f"{v:.1f}" if key == "mer_db" else str(v))
                it = W.QTableWidgetItem(text)
                if c == 0:
                    it.setData(QtCore.Qt.UserRole, q.get("id"))
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        n = len(self.qlog.items)
        self.count_lab.setText(T("{n} QSO in the log").format(n=n))

    def selected_ids(self):
        rows = sorted({i.row() for i in self.table.selectedItems()})
        return [self.table.item(r, 0).data(QtCore.Qt.UserRole) for r in rows if self.table.item(r, 0)]

    def delete_selected(self):
        ids = self.selected_ids()
        if not ids:
            return 0
        if W.QMessageBox.question(self, T("Delete QSO"), T("Delete {n} QSO from the log?").format(n=len(ids))) \
                != W.QMessageBox.Yes:
            return 0
        n = sum(1 for i in ids if self.qlog.delete(i))
        self.fill_log()
        self.say(T("{n} QSO deleted").format(n=n))
        return n

    def reuse_row(self, item):
        r = item.row()
        call, loc = self.table.item(r, 1), self.table.item(r, 2)
        if call is not None:
            self.call.setText(call.text())
            self.save("tropo_call", call.text())
        if loc is not None:
            self.his_loc.setText(loc.text())
            self.save("tropo_loc", loc.text())
        self.update_path()

    # --- logging programs (v0.32.0) -------------------------------------------------------------------------------
    def targets(self):
        try:
            t = json.loads(str(self.setting("log_targets", "") or ""))
            if isinstance(t, list) and all(isinstance(x, dict) for x in t) and t:
                return t
        except ValueError:
            pass
        docs = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.DocumentsLocation)
        return adif.default_targets(os.path.join(docs, "Pd4Pdx") if docs else "")

    def save_targets(self, targets):
        self.save("log_targets", json.dumps(targets))

    def fill_send_menu(self):
        self.send_menu.clear()
        for t in self.targets():
            where = t.get("path") if t.get("kind") == adif.FILE else f"{t.get('host')}:{t.get('port')}"
            act = self.send_menu.addAction(f"{t['name']}  ({where})")
            act.triggered.connect(lambda _c=False, t=t: self.send_selected(t))
        self.send_menu.addSeparator()
        self.send_menu.addAction(T("Log programs…")).triggered.connect(self.configure_targets)

    def send_selected(self, target):
        ids = self.selected_ids()
        qsos = self.qlog.by_ids(ids) if ids else \
            [q for q in self.qlog.items if target["name"] not in (q.get("sent") or {})]
        if not qsos:
            self.say(T("Nothing to send to {n}: every QSO is already there").format(n=target["name"]))
            return 0
        return self.send_to(target, qsos)

    def send_to(self, target, qsos):
        n, err = adif.send(target, qsos)
        if err:
            self.say(T("Log {n}: not sent ({e})").format(n=target["name"], e=err))
            self.sound("unlock")
            return 0
        self.qlog.mark_sent([q["id"] for q in qsos if q.get("id")], target["name"])
        where = target.get("path") if target.get("kind") == adif.FILE else \
            f"UDP {target.get('host')}:{target.get('port')}"
        self.say(T("{k} QSO sent to {n} ({w})").format(k=n, n=target["name"], w=where))
        self.fill_log()
        return n

    def export_adif(self):
        ids = self.selected_ids()
        qsos = self.qlog.by_ids(ids) if ids else list(self.qlog.items)
        if not qsos:
            return 0
        last = str(self.setting("adif_export_dir", "") or
                   QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.DocumentsLocation))
        name = os.path.join(last, f"pd4pdx_tropo_{tropo.utc_now():%Y%m%d_%H%M}.adi")
        path, _f = W.QFileDialog.getSaveFileName(self, T("Export ADIF…"), name, "ADIF (*.adi)")
        if not path:
            return 0
        n = adif.write_file(path, qsos, append=False)
        self.save("adif_export_dir", os.path.dirname(path))
        self.say(T("{k} QSO exported to {p}").format(k=n, p=path))
        return n

    def configure_targets(self):
        dlg = LogTargetsDialog(self.targets(), self)
        if dlg.exec_() == W.QDialog.Accepted:
            self.save_targets(dlg.result_targets())
            self.say(T("Logging programs saved"))


class LogTargetsDialog(W.QDialog):
    """Where the QSOs go: name, kind (UDP ADIF / UDP WSJT-X / ADIF file), address or file, send at SAVE QSO."""

    def __init__(self, targets, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("Log programs…"))
        lay = W.QVBoxLayout(self)
        lay.addWidget(W.QLabel(T(
            "Log4OM: Settings > Software integration > Connections > UDP inbound, type ADIF_MESSAGE, same port.\n"
            "HRD Logbook: Tools > Configure > QSO Forwarding > UDP Receive, port 2333.\n"
            "QARTest: File > Import ADIF of the file written here.")))
        g = W.QGridLayout()
        for c, h in enumerate((T("At SAVE QSO"), T("Name"), T("Kind"), T("Address / file"), T("Port"), "")):
            g.addWidget(W.QLabel(h), 0, c)
        self.rows = []
        for r, t in enumerate(targets, 1):
            auto = W.QCheckBox()
            auto.setChecked(bool(t.get("auto")))
            name = W.QLineEdit(str(t.get("name", "")))
            kind = W.QComboBox()
            for k, label in adif.KIND_LABELS:
                kind.addItem(T(label), k)
            kind.setCurrentIndex(max(0, kind.findData(t.get("kind", adif.UDP_ADIF))))
            where = W.QLineEdit(str(t.get("path", "") if t.get("kind") == adif.FILE else t.get("host", "127.0.0.1")))
            port = W.QSpinBox()
            port.setRange(1, 65535)
            port.setValue(int(t.get("port", 2236) or 2236))
            browse = W.QPushButton("…")
            browse.clicked.connect(lambda _c=False, w=where: self.browse(w))
            for c, w in enumerate((auto, name, kind, where, port, browse)):
                g.addWidget(w, r, c)
            row = {"auto": auto, "name": name, "kind": kind, "where": where, "port": port, "browse": browse,
                   "other": dict(t)}
            kind.currentIndexChanged.connect(lambda _i, row=row: self.kind_changed(row))
            self.rows.append(row)
            self.kind_changed(row, first=True)
        lay.addLayout(g)
        bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def kind_changed(self, row, first=False):
        is_file = row["kind"].currentData() == adif.FILE
        row["port"].setEnabled(not is_file)
        row["browse"].setEnabled(is_file)
        if not first:
            row["where"].setText(row["other"].get("path", "") if is_file else row["other"].get("host", "127.0.0.1"))
        if not is_file and row["kind"].currentData() == adif.UDP_WSJTX and not first:
            row["port"].setValue(2333)

    def browse(self, where):
        path, _f = W.QFileDialog.getSaveFileName(self, T("ADIF file"), where.text(), "ADIF (*.adi)",
                                                 options=W.QFileDialog.DontConfirmOverwrite)
        if path:
            where.setText(path)

    def result_targets(self):
        out = []
        for row in self.rows:
            k = row["kind"].currentData()
            t = {"name": row["name"].text().strip() or "Log", "kind": k, "auto": row["auto"].isChecked()}
            if k == adif.FILE:
                t["path"] = row["where"].text().strip()
            else:
                t["host"] = row["where"].text().strip() or "127.0.0.1"
                t["port"] = row["port"].value()
            out.append(t)
        return out
