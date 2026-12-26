"""CW RX: decodes Morse from an audio input (sound card, e.g. the audio of an SDR program through a virtual cable,
in CW or USB with the tone at 300..1200 Hz) or from a WAV file. Window of Pd4Pdx Desktop (menu Tools), also
runnable alone (python cw_rx_window.py [file.wav])."""
import os
import sys
import wave

import numpy as np
from PyQt5 import QtCore, QtGui
from PyQt5 import QtWidgets as W
from PyQt5 import QtMultimedia as M

import cw_decoder

FS = 8000


def read_wav(path):
    """Mono float samples at 8 kHz from a WAV file (16-bit or 8-bit PCM, any rate, first channel)."""
    with wave.open(str(path), "rb") as w:
        n, ch, sw, rate = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif sw == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2 ** 31
    else:
        raise ValueError(f"WAV: {8 * sw}-bit samples not supported")
    x = x[::ch]
    if rate != FS:                                          # linear resampling is enough for a 300..1200 Hz tone
        t = np.arange(0, len(x) / rate, 1 / FS)
        x = np.interp(t, np.arange(len(x)) / rate, x).astype(np.float32)
    return x


class CwRxWindow(W.QWidget):
    def __init__(self, store=None, parent=None, sdr_provider=None):
        super().__init__(parent, QtCore.Qt.Window)
        self.setWindowTitle("CW RX · decoder")
        self.store = store
        # v0.33.0: sdr_provider() -> the SdrAudio of the MONITOR SDR (CW mode of the main window) or None
        self.sdr_provider = sdr_provider
        self.tap_sdr = self.tap = self.resampler = None
        self.sdr_on = False
        self.dec = None
        self.audio = None
        self.io = None
        self.file_x = None
        self.file_pos = 0
        lay = W.QVBoxLayout(self)
        row = W.QHBoxLayout()
        self.source = W.QComboBox()
        if sdr_provider is not None:
            self.source.addItem("MONITOR SDR (CW)", "sdr")
        for dev in M.QAudioDeviceInfo.availableDevices(M.QAudio.AudioInput):
            self.source.addItem(dev.deviceName(), dev)
        self.source.addItem("WAV file…", "file")
        last = self.setting("cwrx_source", "")
        if last and self.source.findText(last) >= 0:
            self.source.setCurrentIndex(self.source.findText(last))
        self.start_button = W.QPushButton("START")
        self.start_button.setCheckable(True)
        self.start_button.toggled.connect(self.toggle)
        self.clear_button = W.QPushButton("CLEAR")
        row.addWidget(W.QLabel("Audio"))
        row.addWidget(self.source, 1)
        row.addWidget(self.start_button)
        row.addWidget(self.clear_button)
        lay.addLayout(row)
        opts = W.QHBoxLayout()
        self.tone = W.QSpinBox()
        self.tone.setRange(0, 1200)
        self.tone.setSuffix(" Hz")
        self.tone.setSpecialValueText("tone AUTO")
        self.tone.setValue(int(self.setting("cwrx_tone", 0)))
        self.speed = W.QLabel("— WPM")
        self.tone_now = W.QLabel("— Hz")
        self.snr = W.QProgressBar()
        self.snr.setRange(0, 30)
        self.snr.setFormat("S/N %v dB")
        opts.addWidget(self.tone)
        opts.addWidget(self.tone_now)
        opts.addWidget(self.speed)
        opts.addWidget(self.snr, 1)
        lay.addLayout(opts)
        self.text = W.QPlainTextEdit()
        self.text.setReadOnly(True)
        f = QtGui.QFont("Consolas")
        f.setPointSize(16)
        self.text.setFont(f)
        lay.addWidget(self.text, 1)
        self.clear_button.clicked.connect(self.text.clear)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)

    def setting(self, key, default):
        return self.store.value(key, default) if self.store is not None else default

    def toggle(self, on):
        if on:
            self.start()
        else:
            self.stop()

    def start(self, wav_path=None):
        self.dec = cw_decoder.CwDecoder(FS, tone_hz=self.tone.value() or None)
        src = self.source.currentData()
        if self.store is not None:
            self.store.setValue("cwrx_source", self.source.currentText())
            self.store.setValue("cwrx_tone", self.tone.value())
        if src == "sdr" and not wav_path:
            self.sdr_on = True
            self.attach_sdr()
            if self.tap is None:
                self.text.appendPlainText("[MONITOR SDR off: RX START]")
        elif wav_path or src == "file":
            path = wav_path or W.QFileDialog.getOpenFileName(self, "WAV", "", "WAV (*.wav)",
                                                             options=W.QFileDialog.DontUseNativeDialog)[0]
            if not path:
                self.start_button.setChecked(False)
                return
            try:
                self.file_x, self.file_pos = read_wav(path), 0
            except Exception as e:
                self.text.appendPlainText(f"[{e}]")
                self.start_button.setChecked(False)
                return
        else:
            fmt = M.QAudioFormat()
            fmt.setSampleRate(FS)
            fmt.setChannelCount(1)
            fmt.setSampleSize(16)
            fmt.setCodec("audio/pcm")
            fmt.setByteOrder(M.QAudioFormat.LittleEndian)
            fmt.setSampleType(M.QAudioFormat.SignedInt)
            if not src.isFormatSupported(fmt):
                fmt = src.nearestFormat(fmt)
            self.fmt = fmt
            self.audio = M.QAudioInput(src, fmt, self)
            self.io = self.audio.start()
        self.start_button.setText("STOP")
        self.timer.start()

    def stop(self):
        self.timer.stop()
        if self.audio:
            self.audio.stop()
        self.audio = self.io = None
        self.detach_sdr()
        self.sdr_on = False
        self.file_x = None
        if self.dec:
            self.show_text(self.dec.flush())
        self.start_button.blockSignals(True)
        self.start_button.setChecked(False)
        self.start_button.blockSignals(False)
        self.start_button.setText("START")

    def samples_from_input(self):
        data = bytes(self.io.readAll()) if self.io else b""
        if not data:
            return None
        f = self.fmt
        if f.sampleSize() == 16:
            x = np.frombuffer(data[:len(data) // 2 * 2], "<i2").astype(np.float32) / 32768
        elif f.sampleSize() == 32 and f.sampleType() == M.QAudioFormat.Float:
            x = np.frombuffer(data[:len(data) // 4 * 4], "<f4")
        elif f.sampleSize() == 32:
            x = np.frombuffer(data[:len(data) // 4 * 4], "<i4").astype(np.float32) / 2 ** 31
        else:
            x = (np.frombuffer(data, np.uint8).astype(np.float32) - 128) / 128
        x = x[::max(1, f.channelCount())]
        rate = f.sampleRate()
        if rate != FS:
            t = np.arange(0, len(x) / rate, 1 / FS)
            x = np.interp(t, np.arange(len(x)) / rate, x).astype(np.float32)
        return x

    def attach_sdr(self):
        """Reads the audio of the MONITOR SDR; it follows the monitor when it is reopened (new tuning)."""
        cur = self.sdr_provider() if self.sdr_provider else None
        if cur is self.tap_sdr and (cur is None or cur.running):
            return
        self.detach_sdr()
        if cur is not None and cur.running:
            import sdr_audio
            self.tap_sdr, self.tap = cur, cur.add_tap()
            self.resampler = sdr_audio.Resampler(sdr_audio.FS, FS)

    def detach_sdr(self):
        if self.tap_sdr is not None and self.tap is not None:
            self.tap_sdr.remove_tap(self.tap)
        self.tap_sdr = self.tap = self.resampler = None

    def samples_from_sdr(self):
        self.attach_sdr()
        if self.tap is None:
            return None
        a = self.tap_sdr.take_tap(self.tap)
        if not len(a):
            return None
        return np.asarray(self.resampler.run(a), np.float32)

    def poll(self):
        if self.sdr_on:
            x = self.samples_from_sdr()
            if x is None or not len(x):
                return
        elif self.file_x is not None:                         # file: in real time, 50 ms per tick
            n = int(FS * self.timer.interval() / 1000)
            x = self.file_x[self.file_pos:self.file_pos + n]
            self.file_pos += n
            if len(x) == 0:
                self.stop()
                return
        else:
            x = self.samples_from_input()
            if x is None:
                return
        self.show_text(self.dec.feed(x))
        d = self.dec
        self.speed.setText(f"{d.wpm:.0f} WPM")
        self.tone_now.setText(f"{d.tone_hz:.0f} Hz" if d.tone_hz else "— Hz")
        self.snr.setValue(int(max(0, min(30, d.snr_db))))

    def show_text(self, t):
        if t:
            c = self.text.textCursor()
            c.movePosition(QtGui.QTextCursor.End)
            c.insertText(t)
            self.text.setTextCursor(c)

    def closeEvent(self, e):
        self.stop()
        super().closeEvent(e)


def main():
    app = W.QApplication(sys.argv)
    try:
        import theme
        app.setStyle("Fusion")
        app.setPalette(theme.palette("pd4pdx"))
        app.setStyleSheet(theme.stylesheet("pd4pdx"))
    except Exception:
        pass
    store = QtCore.QSettings(os.environ["CW_INI"], QtCore.QSettings.IniFormat) if os.environ.get("CW_INI") else \
        QtCore.QSettings("SP8ESA", "ESP32-DATV")
    w = CwRxWindow(store)
    w.resize(900, 420)
    w.show()
    if len(sys.argv) > 1:
        w.start_button.blockSignals(True)
        w.start_button.setChecked(True)
        w.start_button.blockSignals(False)
        w.start(sys.argv[1])
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
