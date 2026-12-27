"""Draws the Pd4Pdx Desktop icon from the logo: host/pd4pdx_desktop.ico (16..256 px, PNG entries) and
host/pd4pdx_desktop.png (256 px). "Pd4" cream over "Pdx" rainbow with the red/yellow/blue stripes of the
logo, on a dark rounded square. Small sizes (<= 32 px) show "Pdx" alone, which stays readable.

    .venv\\Scripts\\python.exe tools\\make_icon_pd4pdx.py
Needs host/pd4pdx_logo_full.png (full-resolution logo, not in git)."""
import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication(sys.argv[:1])
HOST = Path(__file__).resolve().parent.parent / "host"
LOGO = QtGui.QImage(str(HOST / "pd4pdx_logo_full.png"))
if LOGO.isNull():
    raise SystemExit("host/pd4pdx_logo_full.png missing")
PD4 = LOGO.copy(66, 240, 718, 313)        # letters 80..769 x 254..538 + the black outline
PDX = LOGO.copy(780, 240, 690, 313)       # letters 794..1455
STRIPES = ("#ff2a1f", "#ffd21f", "#21a8ff")


def draw(size):
    big = 1024
    img = QtGui.QImage(big, big, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.SmoothPixmapTransform)
    p.setPen(QtGui.QPen(QtGui.QColor("#3a3f48"), 14))
    p.setBrush(QtGui.QColor("#0b0c0f"))
    p.drawRoundedRect(QtCore.QRectF(10, 10, big - 20, big - 20), 150, 150)
    if size <= 32:
        w = 900
        h = round(PDX.height() * w / PDX.width())
        p.drawImage(QtCore.QRectF((big - w) / 2, (big - h) / 2 - 40, w, h), PDX)
        y = (big + h) / 2 - 10
        for c in STRIPES:
            p.fillRect(QtCore.QRectF(110, y, big - 220, 44), QtGui.QColor(c))
            y += 56
    else:
        w = 820
        for img_part, top in ((PD4, 80), (PDX, 445)):
            h = round(img_part.height() * w / img_part.width())
            p.drawImage(QtCore.QRectF((big - w) / 2, top, w, h), img_part)
        y = 822
        for c in STRIPES:
            p.fillRect(QtCore.QRectF(110, y, big - 220, 30), QtGui.QColor(c))
            y += 40
    p.end()
    return img.scaled(size, size, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)


def png_bytes(img):
    ba = QtCore.QByteArray()
    buf = QtCore.QBuffer(ba)
    buf.open(QtCore.QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def write_ico(path, sizes):
    pngs = [png_bytes(draw(s)) for s in sizes]
    head = struct.pack("<HHH", 0, 1, len(sizes))
    off = 6 + 16 * len(sizes)
    entries = b""
    for s, data in zip(sizes, pngs):
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), off)
        off += len(data)
    Path(path).write_bytes(head + entries + b"".join(pngs))


if __name__ == "__main__":
    write_ico(HOST / "pd4pdx_desktop.ico", (16, 20, 24, 32, 40, 48, 64, 128, 256))
    draw(256).save(str(HOST / "pd4pdx_desktop.png"))
    print("host/pd4pdx_desktop.ico + .png")
