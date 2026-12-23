import os
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5 import QtCore, QtWidgets  # noqa: E402

import cw_window  # noqa: E402
import lmx2595 as L  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class CwWindowTest(unittest.TestCase):
    def make(self):
        self.fake = L.FakeSerial()
        w = cw_window.CwWindow(None, qrz="IZ0TEST", serial_factory=lambda *a, **k: self.fake)
        w.port.setCurrentText("COMX")
        return w

    def test_nothing_until_connect_and_tx_keys_then_off(self):
        w = self.make()
        self.assertFalse(w.tx_button.isEnabled())
        w.connect_button.setChecked(True)
        self.assertIn("LMX2595", w.dev_label.text())
        self.assertEqual(self.fake.outa, 0)
        self.assertTrue(w.tx_button.isEnabled())
        w.wpm.setValue(40)
        w.text.setPlainText("E {QRZ}")
        self.assertIn("E IZ0TEST", w.info.text())
        w.send()
        self.assertEqual((self.fake.fkhz, self.fake.ref_hz), (10_368_200, 10_000_000))
        t = time.time()
        while w.keyer is not None and time.time() - t < 10:
            app.processEvents()
            time.sleep(0.01)
        self.assertIsNone(w.keyer)
        self.assertEqual(self.fake.outa, 0)
        self.assertEqual(w.state.text(), "RF OFF")
        w.close()
        self.assertTrue(self.fake.closed)

    def test_tune_stop_and_bands(self):
        w = self.make()
        w.connect_button.setChecked(True)
        w.tune_button.setChecked(True)
        self.assertEqual(self.fake.outa, 1)
        w.stop()
        self.assertEqual(self.fake.outa, 0)
        w.band.setCurrentIndex(1)                         # 1,2 cm: x2 -> LMX 12024,1 MHz
        self.assertEqual(w.mult.value(), 2)
        self.assertAlmostEqual(w.lmx_hz(), 12_024_100_000)
        self.assertIn("x2", w.synth_label.text())
        w.mult.setValue(1)                                # 24 GHz direct is out of range: TX disabled
        self.assertFalse(w.tx_button.isEnabled())
        w.close()

    def test_completion_proposes_abbreviations(self):
        w = self.make()
        w.text.setPlainText("")
        w.text.setFocus()
        w.text.completer.setCompletionPrefix("QR")
        keys = {w.text.completer.completionModel().index(i, 0).data(QtCore.Qt.UserRole)
                for i in range(w.text.completer.completionCount())}
        self.assertTrue({"QRZ", "QRP", "QRT"} <= keys)
        w.close()


if __name__ == "__main__":
    unittest.main()
