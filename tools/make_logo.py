"""host/pd4pdx_logo.png: the original Pd4Pdx Edition logo with DESKTOP in place of EDITION.

The DESKTOP letters are drawn with the geometry measured on EDITION (original 1536x1024 PNG): letter row y 556..673,
fill rows top 569-586 / middle 606-621 / bottom 641-659, vertical strokes 44 px, black outline 15 px with round
corners (dilation of the fill by a disc), 24 px corner cuts on the round letters, transparent counters, and the CRT
scanline texture of the E (taken row by row from its left stroke). Everything else is the original image.

    python tools/make_logo.py [original.png]
"""
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

SRC = "Logo retro CRT Pd4Pdx Edition.png"     # the original logo (not in git), or give its path as argument
OUT = Path(__file__).resolve().parents[1] / "host" / "pd4pdx_logo.png"

ROW = (555, 677)                     # EDITION row, cleared
TOP, MID, BOT = (569, 587), (606, 622), (641, 660)
Y0, Y1 = TOP[0], BOT[1]
V, T, CUT = 44, 15, 24               # vertical stroke, outline, corner cut
X0, X1 = 64, 1472                    # outer edges of the word (as EDITION)
GAP = 26                             # between the outlines of two letters


def glyph(ch, w):
    """Fill rectangles (x0, x1, y0, y1) of a letter, x relative to its fill origin, fill width w."""
    full = (Y0, Y1)
    inner = (TOP[1], BOT[0])                     # between the top and the bottom bar
    r = []
    if ch == "D":
        r = [(0, V, *full), (0, w - CUT, *TOP), (0, w - CUT, *BOT), (w - V, w, *inner)]
    elif ch == "E":
        r = [(0, V, *full), (0, w, *TOP), (0, int(w * .69), *MID), (0, w, *BOT)]
    elif ch == "S":
        r = [(CUT, w, *TOP), (0, V, TOP[1] - 4, MID[1]), (0, w, *MID), (w - V, w, MID[0], BOT[0] + 4),
             (0, w - CUT, *BOT)]
    elif ch == "K":
        k = int(w * .56)
        r = [(0, V, *full), (0, k, *MID),
             (k - 6, k - 6 + V, TOP[1] - 2, MID[0] + 2), (w - V, w, Y0, TOP[1] + 6),          # upper arm
             (k - 6, k - 6 + V, MID[1] - 2, BOT[0] + 2), (w - V, w, BOT[0] - 6, Y1)]          # lower arm
    elif ch == "T":
        r = [(0, w, *TOP), ((w - V) // 2, (w + V) // 2, *full)]
    elif ch == "O":
        r = [(CUT, w - CUT, *TOP), (CUT, w - CUT, *BOT), (0, V, *inner), (w - V, w, *inner)]
    elif ch == "P":
        r = [(0, V, *full), (0, w - CUT, *TOP), (0, w - CUT, *MID), (w - V, w, TOP[1], MID[0])]
    return r


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    src = QtGui.QImage(sys.argv[1] if len(sys.argv) > 1 else SRC).convertToFormat(QtGui.QImage.Format_ARGB32)
    texture = [src.pixel(100, y) for y in range(src.height())]          # the E's left stroke: CRT scanlines
    img = src.copy()
    p = QtGui.QPainter(img)
    p.setCompositionMode(QtGui.QPainter.CompositionMode_Clear)
    p.fillRect(QtCore.QRect(40, ROW[0], img.width() - 80, ROW[1] - ROW[0]), QtCore.Qt.transparent)
    p.setCompositionMode(QtGui.QPainter.CompositionMode_SourceOver)
    word = "DESKTOP"
    w = round((X1 - X0 + 1 - len(word) * 2 * T - (len(word) - 1) * GAP) / len(word))
    x = X0 + T
    rects = []
    for ch in word:
        rects += [(x + a, x + b, c, d) for a, b, c, d in glyph(ch, w)]
        x += w + 2 * T + GAP
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor(0, 0, 0))
    for a, b, c, d in rects:                                             # outline: fill dilated by a disc
        p.drawRoundedRect(QtCore.QRectF(a - T, c - T, b - a + 2 * T, d - c + 2 * T), T, T)
    p.setRenderHint(QtGui.QPainter.Antialiasing, False)
    for a, b, c, d in rects:
        for y in range(c, d):
            p.fillRect(QtCore.QRect(a, y, b - a, 1), QtGui.QColor.fromRgba(texture[y]))
    p.end()
    out = img.copy(56, 231, 1422, 600).scaledToHeight(180, QtCore.Qt.SmoothTransformation)
    out.save(str(OUT))
    img.save(str(OUT.with_name("pd4pdx_logo_full.png")))
    print(OUT, out.width(), out.height(), "letter fill width", w)


if __name__ == "__main__":
    main()
