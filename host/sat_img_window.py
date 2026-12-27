"""Satellite images (v0.37.0): the user loads a picture for a satellite of the list.

The picture is checked (format, size, proportions, weight), converted like the images shipped with the program
(800 x 800 JPEG, proportional, on a dark matte, no cropping, at most ~300 KB) and saved with its credits in the
user's folder (source_info.photo_dirs()[user]): it then wins over the program's image. Nothing is sent anywhere."""
import json
import os
import pathlib

from qt import QtCore, QtGui
from qt import QtWidgets as W

import satellites
import source_info as si
from i18n import T

IN_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
MAX_IN_MB = 15                 # file chosen by the user
MIN_SIDE = 400                 # shorter side of the original, px
GOOD_SIDE = 800                # recommended shorter side
MAX_RATIO = 2.5                # longer side / shorter side
OUT_SIDE = 800                 # saved image: square, px (as the pictures of the program)
OUT_MAX_KB = 300               # saved image: target weight
MATTE = "#05080c"

TYPES = (("PHOTO", "Photograph of the satellite"), ("AI_RENDER", "AI rendering"), ("PHOTO_DETAIL", "Photograph of a detail"),
         ("RENDER", "Render / illustration"), ("SCHEMATIC", "Technical drawing"))
LICENSES = (("Own photo (author = me)", "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
            ("CC0", "CC0", "https://creativecommons.org/publicdomain/zero/1.0/"),
            ("CC BY 4.0", "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
            ("CC BY-SA 4.0", "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/"),
            ("CC BY 3.0", "CC BY 3.0", "https://creativecommons.org/licenses/by/3.0/"),
            ("Public domain (e.g. NASA)", "Public domain", ""),
            ("Permission of the owner", "Used with permission", ""),
            ("Personal use only (not to publish)", "Personal use only", ""))

RULES = ("Format: JPG, PNG, WebP or BMP, at most %d MB.\n"
         "Size: shorter side at least %d px (%d px or more recommended).\n"
         "Proportions: from 1:%.1f to %.1f:1; the picture is not cropped: it is fitted in a %d x %d square on a "
         "dark background.\n"
         "Saved as JPEG of about %d KB at most.\n"
         "Use only pictures you may use: your own, free licences (CC0, CC BY, CC BY-SA, public domain) or with "
         "permission. Give author and source: they appear under the photo.") % (
    MAX_IN_MB, MIN_SIDE, GOOD_SIDE, MAX_RATIO, MAX_RATIO, OUT_SIDE, OUT_SIDE, OUT_MAX_KB)


def user_dir():
    """The user's folder (the first one searched that is not forced by the environment)."""
    if os.name == "nt":
        return pathlib.Path(os.environ.get("LOCALAPPDATA", str(pathlib.Path.home()))) / "Pd4Pdx_Desktop" / "sat_img"
    return pathlib.Path.home() / ".config" / "pd4pdx_desktop" / "sat_img"


def check_image(path):
    """(QImage or None, list of errors, list of warnings) for a chosen file."""
    errors, warns = [], []
    p = pathlib.Path(path)
    if p.suffix.lower() not in IN_EXT:
        errors.append(T("format not accepted") + f" ({p.suffix or '?'})")
        return None, errors, warns
    try:
        mb = p.stat().st_size / 1e6
    except OSError as e:
        return None, [str(e)], warns
    if mb > MAX_IN_MB:
        errors.append(T("file too heavy") + f": {mb:.1f} MB > {MAX_IN_MB} MB")
    rd = QtGui.QImageReader(str(p))
    rd.setAutoTransform(True)                          # EXIF orientation
    img = rd.read()
    if img.isNull():
        errors.append(T("not a readable picture") + f": {rd.errorString()}")
        return None, errors, warns
    w, h = img.width(), img.height()
    short, long_ = min(w, h), max(w, h)
    if short < MIN_SIDE:
        errors.append(T("too small") + f": {w} x {h} px (" + T("shorter side at least") + f" {MIN_SIDE} px)")
    elif short < GOOD_SIDE:
        warns.append(T("small") + f": {w} x {h} px (" + T("recommended") + f" {GOOD_SIDE} px)")
    if long_ / short > MAX_RATIO:
        errors.append(T("proportions too long") + f": {long_ / short:.1f}:1 (max {MAX_RATIO:.1f}:1)")
    return img, errors, warns


def to_square(img, side=OUT_SIDE):
    """Proportional scale into a square on the dark matte (no crop, never enlarged beyond 2x)."""
    out = QtGui.QImage(side, side, QtGui.QImage.Format_RGB32)
    out.fill(QtGui.QColor(MATTE))
    s = img.size().scaled(side, side, QtCore.Qt.KeepAspectRatio)
    k = min(s.width() / img.width(), 2.0)
    s = QtCore.QSize(max(1, round(img.width() * k)), max(1, round(img.height() * k)))
    p = QtGui.QPainter(out)
    p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
    p.drawImage(QtCore.QRect((side - s.width()) // 2, (side - s.height()) // 2, s.width(), s.height()), img)
    p.end()
    return out


def jpeg_bytes(img, max_kb=OUT_MAX_KB):
    """JPEG of the image, quality lowered from 90 until it fits max_kb (never under 60)."""
    data = b""
    for q in (90, 85, 80, 75, 70, 65, 60):
        buf = QtCore.QBuffer()
        buf.open(QtCore.QIODevice.WriteOnly)
        img.save(buf, "JPG", q)
        data = bytes(buf.data())
        if len(data) <= max_kb * 1024:
            break
    return data


def read_credits(folder):
    try:
        with open(folder / "credits.json", encoding="utf-8") as f:
            rows = json.load(f)
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def write_credits(folder, rows):
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "credits.json.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    os.replace(tmp, folder / "credits.json")


def save_user_image(name, img, credit, folder=None):
    """Save the converted picture as NAME.jpg in the user's folder and its credit in credits.json. Returns path."""
    folder = folder or user_dir()
    folder.mkdir(parents=True, exist_ok=True)
    norm = si.photo_norm(name)
    for f in folder.iterdir():                          # one picture per satellite in this folder
        if f.is_file() and f.suffix.lower() in si.PHOTO_EXT and si.photo_norm(f.stem) == norm:
            f.unlink()
    path = folder / f"{name}.jpg"
    data = jpeg_bytes(to_square(img))
    tmp = path.with_suffix(".jpg.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    rows = [r for r in read_credits(folder) if si.photo_norm(r.get("satellite", "")) != norm]
    e = dict(credit)
    e.update(satellite=name, file=path.name, output_size=f"{OUT_SIDE}x{OUT_SIDE}", bytes=len(data),
             changes="proportional scale, dark matte to square, JPEG (Pd4Pdx Desktop)")
    rows.append(e)
    write_credits(folder, rows)
    return path


def remove_user_image(name, folder=None):
    folder = folder or user_dir()
    norm = si.photo_norm(name)
    n = 0
    if folder.is_dir():
        for f in folder.iterdir():
            if f.is_file() and f.suffix.lower() in si.PHOTO_EXT and si.photo_norm(f.stem) == norm:
                f.unlink()
                n += 1
    rows = read_credits(folder)
    keep = [r for r in rows if si.photo_norm(r.get("satellite", "")) != norm]
    if len(keep) != len(rows):
        write_credits(folder, keep)
    return n


def user_has(name, folder=None):
    folder = folder or user_dir()
    norm = si.photo_norm(name)
    try:
        return any(f.suffix.lower() in si.PHOTO_EXT and si.photo_norm(f.stem) == norm for f in folder.iterdir())
    except OSError:
        return False


class SatImageWindow(W.QDialog):
    """List of satellites with the state of their picture; choose a file, check, credits, save."""

    changed = QtCore.pyqtSignal(str)

    def __init__(self, parent=None, satellite=None, folder=None):
        super().__init__(parent)
        self.setObjectName("satImageWindow")
        self.setWindowTitle(T("Satellite images"))
        self.folder = folder or user_dir()
        self.img = None
        self.resize(980, 640)
        lay = W.QHBoxLayout(self)
        left = W.QVBoxLayout()
        self.search = W.QLineEdit()
        self.search.setPlaceholderText(T("Search"))
        self.search.textChanged.connect(self.fill)
        left.addWidget(self.search)
        self.list = W.QListWidget()
        self.list.setMinimumWidth(250)
        self.list.currentItemChanged.connect(self.pick)
        left.addWidget(self.list, 1)
        lay.addLayout(left)

        mid = W.QVBoxLayout()
        self.photo = si.SatPhoto()
        self.photo.no_edit = True
        self.photo.setMinimumSize(320, 320)
        mid.addWidget(self.photo, 1)
        self.state = W.QLabel("")
        self.state.setWordWrap(True)
        mid.addWidget(self.state)
        lay.addLayout(mid, 1)

        right = W.QVBoxLayout()
        rules = W.QLabel(T("Rules") + ":\n" + T(RULES))
        rules.setWordWrap(True)
        rules.setObjectName("satImageRules")
        right.addWidget(rules)
        self.pick_btn = W.QPushButton(T("Choose picture") + "…")
        self.pick_btn.clicked.connect(self.choose)
        right.addWidget(self.pick_btn)
        self.check = W.QLabel("")
        self.check.setWordWrap(True)
        right.addWidget(self.check)
        form = W.QFormLayout()
        self.kind = W.QComboBox()
        for k, label in TYPES:
            self.kind.addItem(T(label), k)
        form.addRow(T("Type"), self.kind)
        self.author = W.QLineEdit()
        form.addRow(T("Author"), self.author)
        self.lic = W.QComboBox()
        for label, lic, url in LICENSES:
            self.lic.addItem(T(label), (lic, url))
        form.addRow(T("Licence"), self.lic)
        self.source = W.QLineEdit()
        self.source.setPlaceholderText("https://…")
        form.addRow(T("Source"), self.source)
        right.addLayout(form)
        row = W.QHBoxLayout()
        self.save_btn = W.QPushButton(T("Save"))
        self.save_btn.clicked.connect(self.save)
        self.save_btn.setEnabled(False)
        self.del_btn = W.QPushButton(T("Remove my picture"))
        self.del_btn.clicked.connect(self.remove)
        row.addWidget(self.save_btn)
        row.addWidget(self.del_btn)
        right.addLayout(row)
        folder_btn = W.QPushButton(T("Open folder"))
        folder_btn.clicked.connect(self.open_folder)
        right.addWidget(folder_btn)
        right.addStretch(1)
        box = W.QWidget()
        box.setLayout(right)
        box.setMaximumWidth(440)
        lay.addWidget(box)
        self.fill()
        if satellite:
            self.select(satellite)
        elif self.list.count():
            self.list.setCurrentRow(0)

    def name(self):
        it = self.list.currentItem()
        return it.data(QtCore.Qt.UserRole) if it else ""

    def fill(self):
        cur = self.name()
        want = self.search.text().strip().lower()
        self.list.blockSignals(True)
        self.list.clear()
        for s in satellites.SATELLITES:
            if want and want not in s[0].lower():
                continue
            if user_has(s[0], self.folder):
                mark = "● " + T("mine")
            elif si.photo_path(s[0]):
                mark = "○ " + T("program")
            else:
                mark = "— " + T("none")
            it = W.QListWidgetItem(f"{s[0]}    {mark}")
            it.setData(QtCore.Qt.UserRole, s[0])
            self.list.addItem(it)
        self.list.blockSignals(False)
        if cur:
            self.select(cur)

    def select(self, name):
        for i in range(self.list.count()):
            if si.photo_norm(self.list.item(i).data(QtCore.Qt.UserRole)) == si.photo_norm(name):
                self.list.setCurrentRow(i)
                return

    def pick(self, *_a):
        name = self.name()
        self.img = None
        self.save_btn.setEnabled(False)
        self.check.setText("")
        self.photo.name = None                         # force a reload (same name, new file)
        self.photo.set_satellite(name)
        self.del_btn.setEnabled(user_has(name, self.folder))
        self.state.setText((T("Image") + ": " + str(self.photo.path)) if self.photo.path else T("photo not available"))

    def choose(self):
        if not self.name():
            return
        path, _ = W.QFileDialog.getOpenFileName(self, T("Choose picture"), str(pathlib.Path.home()),
                                                T("Pictures") + " (*.jpg *.jpeg *.png *.webp *.bmp)")
        if path:
            self.load(path)

    def load(self, path):
        img, errors, warns = check_image(path)
        lines = [f"✖ {e}" for e in errors] + [f"⚠ {w}" for w in warns]
        if img is not None and not errors:
            data = jpeg_bytes(to_square(img))
            lines.append("✔ " + T("accepted") + f": {img.width()} x {img.height()} px → {OUT_SIDE} x {OUT_SIDE}, "
                         f"{len(data) // 1024} KB")
            self.img = img
            prev = to_square(img, 600)
            self.photo.pix, self.photo.path, self.photo.credit = QtGui.QPixmap.fromImage(prev), path, ""
            self.photo.update()
            self.state.setText(T("Preview") + f": {pathlib.Path(path).name}")
        else:
            self.img = None
        self.check.setText("\n".join(lines))
        self.check.setStyleSheet("color:#ff6b5e;" if errors else "")
        self.save_btn.setEnabled(self.img is not None)

    def credit(self):
        lic, url = self.lic.currentData()
        author = self.author.text().strip()
        if self.lic.currentIndex() == 0 and not author:
            author = T("own photo")
        return {"asset_type": self.kind.currentData(), "author": author, "license": lic, "license_url": url,
                "source_page": self.source.text().strip(), "source_title": "", "status": "USER"}

    def save(self):
        name = self.name()
        if self.img is None or not name:
            return
        if not self.author.text().strip() and self.lic.currentIndex() != 0:
            W.QMessageBox.warning(self, T("Satellite images"), T("Write the author of the picture."))
            return
        path = save_user_image(name, self.img, self.credit(), self.folder)
        self.img = None
        self.fill()
        self.pick()
        self.state.setText(T("Saved") + f": {path}")
        self.changed.emit(name)

    def remove(self):
        name = self.name()
        if name and remove_user_image(name, self.folder):
            self.fill()
            self.pick()
            self.changed.emit(name)

    def open_folder(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.folder)))
