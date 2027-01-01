"""v0.78.1: the text of editable lists and number boxes follows the zoom of its window once, not twice."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from qt import QtWidgets as W  # noqa: E402
import text_zoom  # noqa: E402


class InnerFields(unittest.TestCase):
    def test_once(self):
        app = W.QApplication.instance() or W.QApplication([])
        sheet = app.styleSheet()
        app.setStyleSheet("QComboBox { padding: 1px }")   # as the program: fonts are not inherited
        win = W.QWidget()
        lay = W.QVBoxLayout(win)
        z = text_zoom.TextZoom(None, resolve=lambda w: ("k", win) if w.window() is win else None)
        try:
            z.set("k", 180, win)
            win.show()
            page = W.QWidget()                            # added after the zoom, as the ROTATOR SETTINGS page
            pl = W.QVBoxLayout(page)
            boxes = [W.QComboBox(), W.QComboBox(), W.QSpinBox()]
            boxes[1].setEditable(True)
            boxes[1].addItem("COM14")
            size = boxes[0].font().pointSizeF()
            for b in boxes:
                pl.addWidget(b)
            lay.addWidget(page)
            page.show()
            for pct in (180, 100, 250, 100, 140):
                if pct != 180:
                    z.set("k", pct, win)
                boxes[1].setEditable(False)
                boxes[1].setEditable(True)                # a new inner field
                app.processEvents()
                for b in boxes:
                    self.assertAlmostEqual(b.font().pointSizeF(), size * pct / 100, delta=.1, msg=f"{pct} {type(b).__name__}")
                    for e in b.findChildren(W.QLineEdit):
                        self.assertAlmostEqual(e.font().pointSizeF(), b.font().pointSizeF(), delta=.1, msg=f"{pct} {type(b).__name__}")
        finally:
            app.removeEventFilter(z)
            app.setStyleSheet(sheet)
            win.close()


if __name__ == "__main__":
    unittest.main()
