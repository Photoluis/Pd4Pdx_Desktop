"""Draws host/esp32_datv.png and host/esp32_datv.ico (Qt only, no extra packages)."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

app = QtWidgets.QApplication(sys.argv[:1])
host = Path(__file__).resolve().parent.parent / "host"


def draw(size):
    img = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    s = size / 256
    p.setBrush(QtGui.QColor("#12161c"))
    p.setPen(QtGui.QPen(QtGui.QColor("#3fa7ff"), 8 * s))
    p.drawRoundedRect(QtCore.QRectF(8 * s, 8 * s, 240 * s, 240 * s), 40 * s, 40 * s)
    p.setBrush(QtCore.Qt.NoBrush)
    for i, color in enumerate(("#35d08a", "#3fa7ff", "#c0182a")):
        r = (34 + 26 * i) * s
        p.setPen(QtGui.QPen(QtGui.QBrush(QtGui.QColor(color)), 12 * s, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
        p.drawArc(QtCore.QRectF(128 * s - r, 100 * s - r, 2 * r, 2 * r), 40 * 16, 100 * 16)
    p.setBrush(QtGui.QColor("#dfe6ee"))
    p.setPen(QtCore.Qt.NoPen)
    p.drawEllipse(QtCore.QPointF(128 * s, 100 * s), 12 * s, 12 * s)
    font = QtGui.QFont("Arial", max(6, int(52 * s)), QtGui.QFont.Black)
    p.setFont(font)
    p.setPen(QtGui.QColor("#dfe6ee"))
    p.drawText(QtCore.QRectF(0, 140 * s, size, 80 * s), QtCore.Qt.AlignCenter, "DATV")
    p.end()
    return img


draw(256).save(str(host / "esp32_datv.png"))
ok = draw(256).save(str(host / "esp32_datv.ico"), "ICO")
print("png + ico:", ok)
