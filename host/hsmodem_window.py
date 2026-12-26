"""HSmodem (DJ0ABR) with the receivers of Pd4Pdx Desktop: menu Tools -> HSmodem.

HSmodem / oscardata is a SEPARATE program (GPL-3.0, in sdr/hsmodem, tools/get_hsmodem.py): on QO-100 NB it sends
pictures and files in 2.7 kHz (BPSK/QPSK/8APSK 1200..7200 bit/s, e.g. the AMSAT-DL multimedia beacon). This
window demodulates USB from our SDR (RTL, Pluto, SDRplay; wide passband 100..3100 Hz) and plays the audio on an
output device; HSmodem reads it from the twin input of a virtual audio cable (e.g. VB-Audio Virtual Cable:
'CABLE Input' here, 'CABLE Output' in oscardata -> Setup -> RX audio). Receive only: nothing is transmitted."""
import os
import subprocess
from pathlib import Path

import numpy as np
from PyQt5 import QtCore
from PyQt5 import QtMultimedia as M
from PyQt5 import QtWidgets as W

import sdr_audio
from i18n import T, translate_tree
from sstv_widgets import LiveOut

HS_DIR = Path(__file__).resolve().parent.parent / "sdr" / "hsmodem"
BAND = (100.0, 3100.0)                       # HSmodem uses the whole 2.7 kHz SSB channel
DEFAULT_DIAL = 10489.995                     # AMSAT-DL multimedia beacon (HSmodem), QO-100 NB downlink
VIRTUAL_HINTS = ("cable", "vb-audio", "voicemeeter", "virtual")


def output_devices():
    seen, out = set(), []
    for d in M.QAudioDeviceInfo.availableDevices(M.QAudio.AudioOutput):
        if d.deviceName() not in seen:
            seen.add(d.deviceName())
            out.append(d)
    return out


def is_virtual(name):
    return any(h in name.lower() for h in VIRTUAL_HINTS)


class HsModemWindow(W.QWidget):
    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle(T("HSmodem (DJ0ABR) · audio from the Pd4Pdx receivers"))
        lay = W.QVBoxLayout(self)
        form = W.QGridLayout()
        self.receiver = W.QComboBox()
        for k, label in sdr_audio.RECEIVERS.items():
            self.receiver.addItem(label, k)
        self.receiver.setCurrentIndex(max(0, self.receiver.findData(self.setting("hs_kind", "sdrplay"))))
        self.dial = W.QDoubleSpinBox()
        self.dial.setRange(100, 11000)
        self.dial.setDecimals(6)
        self.dial.setSingleStep(0.0001)
        self.dial.setSuffix(" MHz")
        self.dial.setValue(float(self.setting("hs_dial", DEFAULT_DIAL)))
        self.dial.setToolTip(T("Suppressed carrier (USB). AMSAT-DL multimedia beacon: 10489.995"))
        self.out = W.QComboBox()
        self.fill_outputs()
        self.vol = W.QSlider(QtCore.Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(self.setting("hs_vol", 70)))
        form.addWidget(W.QLabel(T("Receiver")), 0, 0)
        form.addWidget(self.receiver, 0, 1)
        form.addWidget(W.QLabel(T("Dial")), 0, 2)
        form.addWidget(self.dial, 0, 3)
        form.addWidget(W.QLabel(T("Audio to HSmodem")), 1, 0)
        form.addWidget(self.out, 1, 1, 1, 3)
        form.addWidget(W.QLabel(T("Level")), 2, 0)
        form.addWidget(self.vol, 2, 1, 1, 3)
        lay.addLayout(form)
        self.note = W.QLabel()
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        keys = W.QHBoxLayout()
        self.run = W.QPushButton(T("RX START"))
        self.run.setCheckable(True)
        self.run.toggled.connect(self.toggle)
        self.launch = W.QPushButton(T("Open HSmodem (oscardata)"))
        self.launch.clicked.connect(self.open_hsmodem)
        keys.addWidget(self.run)
        keys.addWidget(self.launch)
        lay.addLayout(keys)
        self.level = W.QProgressBar()
        self.level.setRange(0, 100)
        self.level.setFormat(T("audio level") + " %p %")
        lay.addWidget(self.level)
        self.state = W.QLabel(T("stopped"))
        lay.addWidget(self.state)
        self.sdr = None
        self.live = LiveOut(self)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)
        self.dial.valueChanged.connect(self.dial_changed)
        self.vol.valueChanged.connect(lambda v: self.live.out is not None and self.live.out.setVolume(v / 100))
        self.update_note()
        translate_tree(self)

    def setting(self, key, default):
        return self.store.value(key, default) if self.store not in (None, False) else default

    def save(self, key, value):
        if self.store not in (None, False):
            self.store.setValue(key, value)

    def fill_outputs(self):
        self.out.clear()
        want = self.setting("hs_out", "")
        devs = output_devices()
        virtual = [d for d in devs if is_virtual(d.deviceName())]
        for d in virtual + [d for d in devs if d not in virtual]:
            self.out.addItem(d.deviceName() + ("" if is_virtual(d.deviceName()) else "  " + T("(speakers: only to listen)")), d.deviceName())
        i = self.out.findData(want)
        self.out.setCurrentIndex(i if i >= 0 else 0)
        self.has_virtual = bool(virtual)

    def update_note(self):
        parts = []
        if not (HS_DIR / "oscardata.exe").exists():
            parts.append(T("HSmodem is not in sdr/hsmodem: run tools/get_hsmodem.py"))
        if not self.has_virtual:
            parts.append(T("No virtual audio cable found: install one (e.g. VB-Audio Virtual Cable), then choose "
                           "'CABLE Input' here and 'CABLE Output' as RX audio in oscardata -> Setup"))
        else:
            parts.append(T("In oscardata -> Setup choose the twin input of the cable as RX audio (e.g. CABLE Output)"))
        parts.append(T("Receive only: Pd4Pdx does not transmit HSmodem"))
        self.note.setText("\n".join(parts))

    def device(self):
        name = self.out.currentData()
        return next((d for d in output_devices() if d.deviceName() == name), None)

    def toggle(self, on):
        if not on:
            self.stop()
            return
        kind, dial = self.receiver.currentData(), self.dial.value()
        self.save("hs_kind", kind)
        self.save("hs_dial", dial)
        self.save("hs_out", self.out.currentData() or "")
        self.save("hs_vol", self.vol.value())
        try:
            self.sdr = sdr_audio.SdrAudio(kind, dial, "USB", self.store, band=BAND, owner="HSmodem")
        except Exception as e:
            self.state.setText(T("Receiver error") + f": {e}")
            self.run.setChecked(False)
            return
        self.live.start(self.device(), self.vol.value() / 100)
        self.state.setText(f"{self.receiver.currentText()} · {dial:.6f} MHz USB 100-3100 Hz → {self.out.currentData()}")
        self.timer.start()
        self.run.setText(T("RX STOP"))

    def dial_changed(self, v):
        if self.sdr is not None and not self.sdr.set_dial(v):
            self.state.setText(T("Outside the receiver window: RX STOP and START to retune"))

    def poll(self):
        if self.sdr is None:
            return
        if self.sdr.error or not self.sdr.running:
            self.state.setText(T("Receiver error") + ": " + (self.sdr.error or T("stopped")))
            self.run.setChecked(False)
            return
        a = self.sdr.take()
        if len(a):
            self.live.write(a)
            self.level.setValue(int(min(100, np.sqrt(np.mean(a ** 2)) / 0.3 * 70)))

    def stop(self):
        self.timer.stop()
        self.live.stop()
        if self.sdr is not None:
            self.sdr.close()
            self.sdr = None
        self.run.setText(T("RX START"))
        self.state.setText(T("stopped"))
        self.level.setValue(0)

    def open_hsmodem(self):
        exe = HS_DIR / "oscardata.exe"
        if not exe.exists():
            self.update_note()
            return
        flags = 0
        if os.name == "nt":
            import win_job
            flags = win_job.breakaway_flags()          # oscardata stays open if Pd4Pdx is closed
        subprocess.Popen([str(exe)], cwd=str(HS_DIR), creationflags=flags)
        self.state.setText(T("oscardata started (it starts hsmodem.exe by itself)"))

    def closeEvent(self, e):
        self.run.setChecked(False)
        super().closeEvent(e)
