"""v0.46.0: sound cards with Qt 6 (PySide6) behind the names of the Qt 5 QtMultimedia used by the program.

Qt 6 replaced QAudioDeviceInfo / QAudioOutput / QAudioInput with QAudioDevice + QMediaDevices / QAudioSink /
QAudioSource, and the format has one "sample format" (UInt8, Int16, Int32, Float) instead of size + type + byte order
+ codec. The modules use `import qt_audio as M` and keep the Qt 5 calls they had:
  M.QAudioFormat()  setSampleRate / setChannelCount / setSampleSize / setSampleType / setCodec / setByteOrder,
                    sampleRate / channelCount / sampleSize / sampleType
  M.QAudioDeviceInfo.availableDevices(M.QAudio.AudioOutput | AudioInput), defaultOutputDevice(), defaultInputDevice();
                    a device: deviceName(), isFormatSupported(fmt), nearestFormat(fmt), preferredFormat()
  M.QAudioOutput(fmt, parent) or (device, fmt, parent) = QAudioSink; M.QAudioInput(device, fmt, parent) = QAudioSource
  M.QAudio.convertVolume, M.QSoundEffect"""
from PySide6 import QtMultimedia as _Q

QSoundEffect = _Q.QSoundEffect


class QAudio:
    AudioOutput, AudioInput = "out", "in"
    LogarithmicVolumeScale = _Q.QtAudio.VolumeScale.LogarithmicVolumeScale
    LinearVolumeScale = _Q.QtAudio.VolumeScale.LinearVolumeScale
    convertVolume = staticmethod(_Q.QtAudio.convertVolume)


class QAudioFormat(_Q.QAudioFormat):
    LittleEndian, BigEndian = 0, 1
    SignedInt, UnSignedInt, Float = "int", "uint", "float"

    def __init__(self, other=None):
        super().__init__(other) if other is not None else super().__init__()
        self._size = self.bytesPerSample() * 8 or 16
        self._type = self.sampleType()

    def _apply(self):
        S = _Q.QAudioFormat.SampleFormat
        if self._type == self.Float:
            self.setSampleFormat(S.Float)
        elif self._size == 8:
            self.setSampleFormat(S.UInt8)
        elif self._size == 32:
            self.setSampleFormat(S.Int32)
        else:
            self.setSampleFormat(S.Int16)

    def setSampleSize(self, bits):
        self._size = int(bits)
        self._apply()

    def setSampleType(self, t):
        self._type = t
        self._apply()

    def setCodec(self, _codec):
        pass

    def setByteOrder(self, _order):
        pass

    def sampleSize(self):
        return self.bytesPerSample() * 8

    def sampleType(self):
        S = _Q.QAudioFormat.SampleFormat
        f = self.sampleFormat()
        return self.Float if f == S.Float else self.UnSignedInt if f == S.UInt8 else self.SignedInt


class Device:
    """A sound card (QAudioDevice) with the Qt 5 names."""

    def __init__(self, dev):
        self.dev = dev

    def deviceName(self):
        return self.dev.description()

    def isNull(self):
        return self.dev.isNull()

    def isFormatSupported(self, fmt):
        return self.dev.isFormatSupported(fmt)

    def preferredFormat(self):
        return QAudioFormat(self.dev.preferredFormat())

    def nearestFormat(self, fmt):
        """Qt 6 has no nearestFormat: the wanted rate and channels with a supported sample format, else the
        preferred format of the card."""
        for sf in (_Q.QAudioFormat.SampleFormat.Int16, _Q.QAudioFormat.SampleFormat.Float,
                   _Q.QAudioFormat.SampleFormat.Int32):
            f = QAudioFormat(fmt)
            f.setSampleFormat(sf)
            if self.dev.isFormatSupported(f):
                return f
        for rate in (fmt.sampleRate(), 48000, 44100):
            f = QAudioFormat(self.dev.preferredFormat())
            f.setSampleRate(rate)
            f.setChannelCount(fmt.channelCount())
            if self.dev.isFormatSupported(f):
                return f
        return self.preferredFormat()

    def __eq__(self, other):
        return isinstance(other, Device) and self.dev.id() == other.dev.id()

    def __hash__(self):
        return hash(bytes(self.dev.id()))


class QAudioDeviceInfo:
    @staticmethod
    def availableDevices(mode):
        devs = _Q.QMediaDevices.audioOutputs() if mode == QAudio.AudioOutput else _Q.QMediaDevices.audioInputs()
        return [Device(d) for d in devs]

    @staticmethod
    def defaultOutputDevice():
        return Device(_Q.QMediaDevices.defaultAudioOutput())

    @staticmethod
    def defaultInputDevice():
        return Device(_Q.QMediaDevices.defaultAudioInput())


# v0.51.0: separate sound cards for the program sounds and for the radio audio (description, "" = system default)
OUTPUTS = {"sounds": "", "radio": ""}


def set_output(role, description):
    OUTPUTS[role] = str(description or "")


def output_for(role):
    """The device chosen for 'sounds' or 'radio' (wrapped), the system default if not chosen or not present."""
    want = OUTPUTS.get(role, "")
    if want:
        for d in _Q.QMediaDevices.audioOutputs():
            if d.description() == want:
                return Device(d)
    return Device(_Q.QMediaDevices.defaultAudioOutput())


def _raw(device):
    return device.dev if isinstance(device, Device) else device


def QAudioOutput(*args):
    """QAudioOutput(fmt, parent) or QAudioOutput(device, fmt, parent) -> QAudioSink."""
    if args and isinstance(args[0], _Q.QAudioFormat):
        fmt, rest = args[0], args[1:]
        return _Q.QAudioSink(output_for("radio").dev, fmt, *rest)     # v0.51.0: the radio card
    device, fmt, *rest = args
    return _Q.QAudioSink(_raw(device), fmt, *rest)


def QAudioInput(device, fmt, *rest):
    return _Q.QAudioSource(_raw(device), fmt, *rest)
