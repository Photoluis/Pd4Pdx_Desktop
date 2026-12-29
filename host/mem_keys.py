"""Memory keys of the top bar (v0.27.0; contextual and editable from v0.38.1) and the UTC clock.

8 keys M1..M8 for EACH context = operating mode + band view (e.g. DATV QO-100 on the WB, VOICE on the NB, CW on
2 m): only the memories stored in the context in use are shown. Left click = recall; right click = menu (store what
is in use now, rename, edit the frequencies, clear). A memory is a small dict made by the main window (spectrum view,
RX downlink and SR, TX frequency and SR, SDR receiver frequency and mode, name); this module keeps, shows and returns
it. Saved as JSON in QSettings 'mem_keys_ctx' {context: [8 memories]}; the old 'mem_keys' (one list for
everything) is read once and put in the context of each memory's view."""
import json
import time

from qt import QtCore, QtGui, QtWidgets as W

from i18n import T

N_KEYS = 8
VIEW_SHORT = {"qo100": "WB", "qo100nb": "NB", "13cm": "13cm", "6cm": "6cm"}
SDR_MODES = ("USB", "LSB", "CW", "FM", "AM")


def describe(mem):
    """Second line of a key: the name, or the frequency ('89.7500 USB', '93.250 WB'...)."""
    if not mem:
        return "—"
    if mem.get("name"):
        return str(mem["name"])
    view = mem.get("view", "")
    pic = mem.get("pic") or {}
    if pic.get("dial"):                                # v0.50.1: SSTV / SSDV memory (module RX)
        f = float(pic["dial"])
        return (f"{f % 100:.4f}" if f > 1000 else f"{f:.4f}") + f" {pic.get('mode', '')}".rstrip()
    if mem.get("sdr"):
        f = float(mem["sdr"])
        return (f"{f % 100:.4f}" if f > 1000 else f"{f:.4f}") + f" {mem.get('mode', '')}".rstrip()
    if view in ("qo100", "") and mem.get("rx"):
        return f"{float(mem['rx']) % 100:.3f} {VIEW_SHORT.get(view, '')}".strip()
    if mem.get("rx"):
        return f"{float(mem['rx']):.3f}"
    if mem.get("tx"):
        return f"{float(mem['tx']):.3f} {VIEW_SHORT.get(view, '')}".strip()
    return VIEW_SHORT.get(view, view)


def tooltip(mem, ctx_label=""):
    head = (ctx_label + "\n") if ctx_label else ""
    if not mem:
        return head + T("Empty memory · right click = store what is in use now")
    rows = [str(mem["name"])] if mem.get("name") else []
    rows.append(T("Spectrum") + ": " + VIEW_SHORT.get(mem.get("view", ""), mem.get("view", "")))
    pic = mem.get("pic") or {}
    if pic.get("dial"):
        rows.append(f"RX {str(mem.get('op', 'SSTV')).upper()} {float(pic['dial']):.6f} MHz {pic.get('mode', '')}")
        if pic.get("up"):
            rows.append(f"TX {float(pic['up']):.6f} MHz {pic.get('side', '')}")
    if mem.get("sdr"):
        rows.append(f"SDR {float(mem['sdr']):.6f} MHz {mem.get('mode', '')}")
    if mem.get("rx"):
        rows.append(f"RX {float(mem['rx']):.4f} MHz · {int(mem.get('sr', 0)) / 1000:g} kS")
    if mem.get("tx"):
        rows.append(f"TX {float(mem['tx']):.4f} MHz · {int(mem.get('baud', 0)) / 1000:g} kS")
    if mem.get("t"):
        rows.append(T("stored") + " " + time.strftime("%d/%m %H:%M", time.localtime(mem["t"])))
    return head + "\n".join(rows) + "\n" + T("Left click = recall · right click = menu (store, rename, edit, clear)")


class MemKey(W.QToolButton):
    menu_requested = QtCore.pyqtSignal(int)

    def __init__(self, index, parent=None):
        super().__init__(parent)
        self.index = index
        self.setObjectName("memKey")
        self.setFixedSize(88, 34)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.RightButton:
            self.menu_requested.emit(self.index)
            e.accept()
            return
        super().mousePressEvent(e)


class EditDialog(W.QDialog):
    """Name and frequencies of a memory (only the fields the memory has)."""

    def __init__(self, mem, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("Edit memory"))
        self.mem = dict(mem)
        f = W.QFormLayout(self)
        self.name = W.QLineEdit(str(mem.get("name", "")))
        self.name.setMaxLength(12)
        self.name.setPlaceholderText(T("shown on the key (max 12)"))
        f.addRow(T("Name"), self.name)
        self.fields = {}

        def spin(key, lo, hi, dec, suffix):
            w = W.QDoubleSpinBox()
            w.setRange(lo, hi)
            w.setDecimals(dec)
            w.setSuffix(suffix)
            w.setValue(float(mem[key]))
            self.fields[key] = w
            return w
        if mem.get("sdr"):
            f.addRow("SDR", spin("sdr", 0.1, 30000.0, 6, " MHz"))
            self.mode = W.QComboBox()
            self.mode.addItems(SDR_MODES)
            self.mode.setCurrentText(str(mem.get("mode", "USB")))
            f.addRow(T("Mode"), self.mode)
        pic = mem.get("pic") or {}
        self.pic_fields = {}
        for key, label in (("dial", "RX"), ("up", "TX")):
            if pic.get(key):
                w = W.QDoubleSpinBox()
                w.setRange(0.1, 30000.0)
                w.setDecimals(6)
                w.setSuffix(" MHz")
                w.setValue(float(pic[key]))
                self.pic_fields[key] = w
                f.addRow(label, w)
        if mem.get("rx"):
            f.addRow("RX", spin("rx", 0.1, 30000.0, 4, " MHz"))
            if mem.get("sr"):
                self.fields["sr"] = W.QSpinBox()
                self.fields["sr"].setRange(25, 4000)
                self.fields["sr"].setSuffix(" kS")
                self.fields["sr"].setValue(int(mem["sr"]) // 1000)
                f.addRow("SR RX", self.fields["sr"])
        if mem.get("tx"):
            f.addRow("TX", spin("tx", 0.1, 30000.0, 4, " MHz"))
        bb = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def result_mem(self):
        m = dict(self.mem)
        n = self.name.text().strip()
        if n:
            m["name"] = n
        else:
            m.pop("name", None)
        for k, w in self.fields.items():
            m[k] = int(w.value()) * 1000 if k == "sr" else round(float(w.value()), 6)
        if self.pic_fields:
            m["pic"] = dict(m.get("pic") or {})
            for k, w in self.pic_fields.items():
                m["pic"][k] = round(float(w.value()), 6)
        if "sdr" in m and hasattr(self, "mode"):
            m["mode"] = self.mode.currentText()
        return m


class MemoryKeys(W.QWidget):
    """8 keys of the context in use. recall(dict) when a stored key is clicked; snapshot() is asked to the main
    window; set_context(key, label) when the mode or the band view changes."""
    recall = QtCore.pyqtSignal(dict)

    def __init__(self, store=None, snapshot=None, parent=None, rows=2, context=""):
        super().__init__(parent)
        self.store = store
        self.snapshot = snapshot              # callable -> dict of what is in use now
        self.ctx, self.ctx_label = context, ""
        self.all = self.load()
        grid = W.QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self.keys = []
        for i in range(N_KEYS):
            k = MemKey(i)
            if rows == 1:
                k.setFixedSize(86, 78)          # v0.47.3: +20 %
            k.clicked.connect(lambda _=False, i=i: self.on_click(i))
            k.menu_requested.connect(self.menu)
            per = (N_KEYS + rows - 1) // rows
            grid.addWidget(k, i // per, i % per)
            self.keys.append(k)
        self.refresh()

    # --- storage ------------------------------------------------------------------------------------------------
    @staticmethod
    def old_context(mem):
        """Context of a memory of the old single list (before v0.38.1)."""
        import op_modes as O
        view = mem.get("view", "qo100")
        op = mem.get("op") or (O.VOICE if mem.get("sdr") else O.mode_for_view(view, O.DATV_QO100))
        return f"{op}:{view}"

    def load(self):
        if self.store in (None, False):
            return {}
        try:
            raw = self.store.value("mem_keys_ctx", "")
            data = json.loads(raw) if raw else None
        except (TypeError, ValueError):
            data = None
        if isinstance(data, dict):
            return {k: self.fix(v) for k, v in data.items() if isinstance(k, str)}
        out = {}                                       # first start: the old list goes to each memory's context
        try:
            raw = self.store.value("mem_keys", "")
            old = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            old = []
        for m in old if isinstance(old, list) else []:
            if isinstance(m, dict) and m:
                lst = out.setdefault(self.old_context(m), [None] * N_KEYS)
                if None in lst:
                    lst[lst.index(None)] = m
        if out:
            self.store.setValue("mem_keys_ctx", json.dumps(out))
        return out

    @staticmethod
    def fix(lst):
        lst = [d if isinstance(d, dict) and d else None for d in (lst if isinstance(lst, list) else [])][:N_KEYS]
        return lst + [None] * (N_KEYS - len(lst))

    def save(self):
        if self.store not in (None, False):
            self.store.setValue("mem_keys_ctx", json.dumps({k: v for k, v in self.all.items() if any(v)}))

    @property
    def mems(self):
        return self.all.setdefault(self.ctx, [None] * N_KEYS)

    def set_context(self, ctx, label=""):
        if ctx == self.ctx and label == self.ctx_label:
            return
        self.ctx, self.ctx_label = ctx, label
        self.refresh()

    # --- keys -----------------------------------------------------------------------------------------------------
    def refresh(self):
        for i, k in enumerate(self.keys):
            m = self.mems[i]
            k.setText(f"M{i + 1}\n{describe(m)}" if m else f"M{i + 1}")
            k.setToolTip(tooltip(m, self.ctx_label))
            k.setProperty("empty", not m)
            k.style().unpolish(k)
            k.style().polish(k)

    def store_now(self, i):
        if self.snapshot is None:
            return
        mem = dict(self.snapshot() or {})
        if not mem:
            return
        old = self.mems[i] or {}
        if old.get("name"):
            mem.setdefault("name", old["name"])
        mem["t"] = time.time()
        self.mems[i] = mem
        self.save()
        self.refresh()

    def clear(self, i):
        self.mems[i] = None
        self.save()
        self.refresh()

    def edit(self, i, dialog=None):
        m = self.mems[i]
        if not m:
            return False
        dlg = dialog or EditDialog(m, self)
        if dialog is None and dlg.exec_() != W.QDialog.Accepted:
            return False
        self.mems[i] = dlg.result_mem()
        self.save()
        self.refresh()
        return True

    def rename(self, i):
        m = self.mems[i]
        if not m:
            return False
        text, ok = W.QInputDialog.getText(self, T("Rename memory"), T("Name (max 12, empty = frequency)"),
                                          text=str(m.get("name", "")))
        if not ok:
            return False
        if text.strip():
            m["name"] = text.strip()[:12]
        else:
            m.pop("name", None)
        self.save()
        self.refresh()
        return True

    def menu_actions(self, i):
        """[(text, callable)] of the right click menu (also used by the tests)."""
        m = self.mems[i]
        acts = []
        if m:
            acts.append((T("Recall"), lambda: self.recall.emit(dict(m))))
        acts.append((T("Store what is in use now") if not m else T("Store again (overwrite)"),
                     lambda: self.store_now(i)))
        if m:
            acts += [(T("Rename…"), lambda: self.rename(i)), (T("Edit frequencies…"), lambda: self.edit(i)),
                     (T("Clear"), lambda: self.clear(i))]
        return acts

    def menu(self, i):
        menu = W.QMenu(self)
        if self.ctx_label:
            title = menu.addAction(f"M{i + 1} · {self.ctx_label}")
            title.setEnabled(False)
            menu.addSeparator()
        for text, fn in self.menu_actions(i):
            menu.addAction(text).triggered.connect(lambda _c=False, fn=fn: fn())
        menu.popup(self.keys[i].mapToGlobal(QtCore.QPoint(0, self.keys[i].height())))
        self._menu = menu
        return menu

    def on_click(self, i):
        m = self.mems[i]
        if m:
            self.recall.emit(dict(m))
        else:
            W.QToolTip.showText(QtGui.QCursor.pos(), T("Empty memory · right click = store what is in use now"),
                                self.keys[i])


class UtcClock(W.QLabel):
    """UTC time, large, refreshed on the second."""

    def __init__(self, parent=None, big=False):
        super().__init__(parent)
        self.setObjectName("utcClock")
        self.big = big
        self._t = ""
        f = self.font()
        f.setPixelSize(22)
        f.setBold(True)
        self.setFont(f)
        self.setStyleSheet("color:#ffd23c")
        self.setAlignment(QtCore.Qt.AlignCenter)
        if big:                                       # v0.52.0: in the display row, 72 px tall; fixed size = the
            self.setFixedSize(230, 72)                # text changing every second never relayouts the window
            self.setTextFormat(QtCore.Qt.RichText)
        self.setToolTip(T("UTC time (for the satellite passes and the logs)"))
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)
        self.tick()

    def tick(self):
        t = time.strftime("%H:%M:%S", time.gmtime())
        if t == self._t:
            return
        self._t = t
        if self.big:
            self.setText(f"<div style='font-size:38px;font-weight:bold;line-height:100%'>{t}</div>"
                         "<div style='font-size:13px;color:#9fb4c2'>UTC</div>")
        else:
            self.setText(t + " UTC")
