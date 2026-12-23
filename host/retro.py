"""Pd4Pdx look: pixel title with CRT scan lines and the rainbow stripes of the Pd4Pdx Edition logo (IZ7PDX)."""
from PyQt5 import QtCore, QtGui, QtWidgets as W

CREAM = QtGui.QColor("#f6edd3")
RAINBOW = ["#ff2d2d", "#ff9a1f", "#ffe23a", "#3cdc5a", "#2fa8ff", "#5b4dff"]
STRIPES = ["#ff2d2d", "#ffd21f", "#2f7bff"]


def pixel_text(text, rainbow_from, height_px, rainbow_to=None):
    """Draws text with a tiny non-antialiased font, then enlarges it with hard pixels."""
    font = QtGui.QFont("Courier New", 9, QtGui.QFont.Black)
    font.setStyleStrategy(QtGui.QFont.NoAntialias)
    font.setPixelSize(11)
    fm = QtGui.QFontMetrics(font)
    w, h = fm.horizontalAdvance(text) + 4, fm.height() + 2
    small = QtGui.QImage(w, h, QtGui.QImage.Format_ARGB32)
    small.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(small)
    p.setFont(font)
    x = 2
    end = len(text) if rainbow_to is None else rainbow_to
    for i, ch in enumerate(text):
        p.setPen(QtGui.QColor(RAINBOW[(i - rainbow_from) * len(RAINBOW) // max(1, end - rainbow_from)])
                 if rainbow_from <= i < end else CREAM)
        p.drawText(x, fm.ascent() + 1, ch)
        x += fm.horizontalAdvance(ch)
    p.end()
    scale = max(2, round(height_px / h))
    big = small.scaled(w * scale, h * scale, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.FastTransformation)
    out = QtGui.QImage(big.width() + 2 * scale, big.height() + 2 * scale, QtGui.QImage.Format_ARGB32)
    out.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(out)
    shadow = big.copy()  # black outline as in the logo
    sp = QtGui.QPainter(shadow)
    sp.setCompositionMode(QtGui.QPainter.CompositionMode_SourceIn)
    sp.fillRect(shadow.rect(), QtGui.QColor("#000000"))
    sp.end()
    for dx, dy in ((0, 0), (2, 0), (0, 2), (2, 2), (1, 0), (0, 1), (2, 1), (1, 2)):
        p.drawImage(dx * scale // 2, dy * scale // 2, shadow)
    p.drawImage(scale // 2, scale // 2, big)
    p.setCompositionMode(QtGui.QPainter.CompositionMode_SourceAtop)
    for y in range(0, out.height(), max(2, scale // 2)):  # CRT scan lines
        p.fillRect(0, y, out.width(), max(1, scale // 4), QtGui.QColor(0, 0, 0, 95))
    p.end()
    return out


class RetroTitle(W.QLabel):
    def __init__(self, text="DESKTOP", rainbow_from=6, rainbow_to=9, height_px=38, parent=None):
        super().__init__(parent)
        self.setPixmap(QtGui.QPixmap.fromImage(pixel_text(text, rainbow_from, height_px, rainbow_to)))
        self.setToolTip("Pd4Pdx Desktop by IZ7PDX")


class RainbowStripes(W.QWidget):
    """Three thin bars (red, yellow, blue) as under the Pd4Pdx Edition logo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(11)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        for i, c in enumerate(STRIPES):
            p.fillRect(0, i * 4, self.width(), 3, QtGui.QColor(c))
