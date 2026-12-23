"""IP CAM: list of cameras (local file, password never shown) and the PROVA test (picture, codec, size, audio)."""
import threading

from PyQt5 import QtCore, QtGui
from PyQt5 import QtWidgets as W

import ipcam
from i18n import T, translate_tree


class Tester(QtCore.QObject):
    """ipcam.probe in a thread; done(dict) in the GUI thread."""
    done = QtCore.pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False

    def start(self, cam, sub=False):
        if self.busy:
            return False
        self.busy = True

        def work():
            try:
                result = ipcam.probe(cam, sub)
            except Exception as e:                       # never let a thread die silently
                result = {"ok": False, "error": ipcam.redact(str(e), [cam]), "video": None, "audio": None,
                          "png": None, "seconds": 0.0, "sub": sub}
            self.busy = False
            self.done.emit(result)
        threading.Thread(target=work, daemon=True).start()
        return True


def show_result(result, label, picture):
    """Writes the PROVA result into a label and a picture box (ERROR in red, OK in green)."""
    label.setText(describe_local(result))
    label.setStyleSheet("color:#ff5a4a;" if not result["ok"] else "color:#32ff6e;")
    pix = QtGui.QPixmap()
    if result.get("png") and pix.loadFromData(result["png"], "PNG"):
        picture.setPixmap(pix.scaled(picture.width(), picture.height(), QtCore.Qt.KeepAspectRatio,
                                     QtCore.Qt.SmoothTransformation))
    else:
        picture.setText(T("no picture"))


def describe_local(result):
    """ipcam.describe in the GUI language."""
    err = T(result["error"]) if result["error"] else ""
    if not result["ok"]:
        return T("ERROR") + ": " + err
    v, a = result["video"], result["audio"]
    text = f"OK · {v['codec'].upper()} {v['width']}x{v['height']}" + (f" {v['fps']:g} fps" if v["fps"] else "")
    text += (f" · audio {a['codec'].upper()} {a['rate'] / 1000:g} kHz {a['channels']} ch" if a
             else " · " + T("no audio (silence will be sent)"))
    text += " · " + T("secondary stream" if result["sub"] else "main stream") + f" · {result['seconds']:.1f} s"
    return text + (" · " + err if err else "")


class IpCamDialog(W.QDialog):
    """Add / change / delete cameras. Name, address, port, main and secondary path, user, password."""

    def __init__(self, parent=None, select=""):
        super().__init__(parent)
        self.setWindowTitle(T("IP CAM (RTSP) cameras"))
        self.setMinimumWidth(780)
        try:
            self.cams = ipcam.load_cameras()
            self.load_error = ""
        except ValueError as e:
            self.cams, self.load_error = [], str(e)
        lay = W.QHBoxLayout(self)
        left = W.QVBoxLayout()
        self.list = W.QListWidget()
        self.list.currentRowChanged.connect(self.show_cam)
        left.addWidget(self.list)
        row = W.QHBoxLayout()
        b_new, b_del = W.QPushButton(T("New")), W.QPushButton(T("Delete"))
        b_new.clicked.connect(self.new_cam)
        b_del.clicked.connect(self.delete_cam)
        row.addWidget(b_new)
        row.addWidget(b_del)
        left.addLayout(row)
        lay.addLayout(left, 1)

        right = W.QVBoxLayout()
        form = W.QFormLayout()
        self.f_name = W.QLineEdit()
        self.f_host = W.QLineEdit()
        self.f_host.setPlaceholderText("192.168.1.100")
        self.f_port = W.QSpinBox()
        self.f_port.setRange(1, 65535)
        self.f_port.setValue(554)
        self.f_path = W.QLineEdit("/stream1")
        self.f_sub = W.QLineEdit("/stream2")
        self.f_user = W.QLineEdit()
        self.f_user.setToolTip(T("Any character is allowed: '@' and ':' are encoded in the URL (%40, %3A)"))
        self.f_pass = W.QLineEdit()
        self.f_pass.setEchoMode(W.QLineEdit.Password)
        form.addRow(T("Name"), self.f_name)
        form.addRow(T("Address"), self.f_host)
        form.addRow(T("Port"), self.f_port)
        form.addRow(T("Path (main stream)"), self.f_path)
        form.addRow(T("Path (secondary stream)"), self.f_sub)
        form.addRow(T("User"), self.f_user)
        form.addRow(T("Password"), self.f_pass)
        right.addLayout(form)
        note = W.QLabel(T("The password is kept only in this local file, never in logs or on screen:") + "\n" +
                        str(ipcam.config_path()))
        note.setWordWrap(True)
        note.setStyleSheet("color:#9aa;")
        right.addWidget(note)
        keys = W.QHBoxLayout()
        b_save = W.QPushButton(T("Save"))
        b_save.clicked.connect(self.save_cam)
        self.b_test = W.QPushButton(T("TEST main"))
        self.b_test_sub = W.QPushButton(T("TEST secondary"))
        self.b_test.clicked.connect(lambda: self.test(False))
        self.b_test_sub.clicked.connect(lambda: self.test(True))
        for b in (b_save, self.b_test, self.b_test_sub):
            keys.addWidget(b)
        right.addLayout(keys)
        self.result = W.QLabel(self.load_error)
        self.result.setWordWrap(True)
        right.addWidget(self.result)
        self.picture = W.QLabel()
        self.picture.setFixedSize(384, 216)
        self.picture.setAlignment(QtCore.Qt.AlignCenter)
        self.picture.setStyleSheet("background:#000; color:#777;")
        right.addWidget(self.picture, 0, QtCore.Qt.AlignHCenter)
        close = W.QDialogButtonBox(W.QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        right.addWidget(close)
        lay.addLayout(right, 2)
        self.tester = Tester(self)
        self.tester.done.connect(self.tested)
        self.fill(select)
        translate_tree(self)

    def fill(self, select=""):
        self.list.clear()
        for c in self.cams:
            self.list.addItem(c.name)
        names = [c.name for c in self.cams]
        if names:
            self.list.setCurrentRow(names.index(select) if select in names else 0)
        else:
            self.new_cam()

    def show_cam(self, row):
        if not 0 <= row < len(self.cams):
            return
        c = self.cams[row]
        self.f_name.setText(c.name)
        self.f_host.setText(c.host)
        self.f_port.setValue(int(c.port))
        self.f_path.setText(c.path)
        self.f_sub.setText(c.sub_path)
        self.f_user.setText(c.user)
        self.f_pass.clear()
        self.f_pass.setPlaceholderText(T("(saved: leave empty to keep it)") if c.password else "")

    def new_cam(self):
        self.list.setCurrentRow(-1)
        self.f_name.setText(T("Camera") + f" {len(self.cams) + 1}")
        for w in (self.f_host, self.f_user, self.f_pass):
            w.clear()
        self.f_pass.setPlaceholderText("")
        self.f_port.setValue(554)
        self.f_path.setText("/stream1")
        self.f_sub.setText("/stream2")

    def form_cam(self):
        row = self.list.currentRow()
        old = self.cams[row] if 0 <= row < len(self.cams) else None
        password = self.f_pass.text() or (old.password if old else "")
        return ipcam.Camera(self.f_name.text().strip(), self.f_host.text().strip(), self.f_port.value(),
                            self.f_path.text().strip(), self.f_sub.text().strip(), self.f_user.text(), password).check()

    def save_cam(self):
        try:
            cam = self.form_cam()
            row = self.list.currentRow()
            cams = list(self.cams)
            if 0 <= row < len(cams):
                cams[row] = cam
            else:
                cams.append(cam)
            ipcam.save_cameras(cams)
            self.cams = cams
            self.fill(cam.name)
            self.result.setStyleSheet("")
            self.result.setText(T("Saved"))
        except (ValueError, OSError) as e:
            self.result.setStyleSheet("color:#ff5a4a;")
            self.result.setText(ipcam.redact(str(e), self.cams))

    def delete_cam(self):
        row = self.list.currentRow()
        if not 0 <= row < len(self.cams):
            return
        cams = self.cams[:row] + self.cams[row + 1:]
        try:
            ipcam.save_cameras(cams)
            self.cams = cams
            self.fill()
        except (ValueError, OSError) as e:
            self.result.setText(str(e))

    def test(self, sub):
        try:
            cam = self.form_cam()
        except ValueError as e:
            self.result.setText(str(e))
            return
        if self.tester.start(cam, sub):
            self.result.setStyleSheet("")
            self.result.setText(T("Testing the camera…"))
            self.picture.clear()

    def tested(self, result):
        show_result(result, self.result, self.picture)

    def names(self):
        return [c.name for c in self.cams]
