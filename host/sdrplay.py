"""SDRplay RSP (RSPdx, RSP1A/1B, RSP2, RSPduo single tuner) straight through the SDRplay API 3.x with ctypes:
no SoapySDR and no SDRconnect needed. Needs the "SDRplay API" package (sdrplay.com, Downloads) and its service
(SDRplayAPIService on Windows, sdrplay_apiService on Linux).

SdrplaySource(freq_hz, sr, gain, lna, antenna).read(n) -> complex64, .rate = output sample rate, .close().
The stream callback runs on an API thread: it only copies the int16 I and Q into a ring buffer (memmove).
"""
import ctypes as C
import os
import sys
import threading
import time

import numpy as np

DLLS = (r"C:\Program Files\SDRplay\API\x64\sdrplay_api.dll", "/usr/local/lib/libsdrplay_api.so.3",
        "/usr/local/lib/libsdrplay_api.so")
API_VERSION = 3.15
HW = {1: "RSP1", 255: "RSP1A", 2: "RSP2", 3: "RSPduo", 4: "RSPdx", 6: "RSP1B", 7: "RSPdx-R2"}
ERRORS = {1: "Fail", 2: "InvalidParam", 3: "OutOfRange", 4: "GainUpdateError", 5: "RfUpdateError",
          6: "FsUpdateError", 7: "HwError", 8: "AliasingError", 9: "AlreadyInitialised", 10: "NotInitialised",
          11: "NotEnabled", 12: "HwVerError", 13: "OutOfMemError", 14: "ServiceNotResponding", 15: "StartPending",
          16: "StopPending", 17: "InvalidMode", 24: "InvalidServiceVersion"}
TUNER_A = 1
DUO_SINGLE = 1
# update reasons
UPD_FS, UPD_GR, UPD_FRF, UPD_BW, UPD_IF, UPD_DEC, UPD_AGC = 0x1, 0x8000, 0x20000, 0x40000, 0x80000, 0x800000, 0x1000000
UPD_EXT_NONE, UPD_DX_ANT = 0, 0x4
UPD_RSP2_ANT = 0x200
NEEDS_SERVICE = ("SDRplay: the SDRplay API service does not answer: start \"SDRplay API Service\" (services.msc) "
                 "or reboot the PC; close SDRconnect/SDRuno if they hold the RSP")


class DeviceT(C.Structure):
    _fields_ = [("SerNo", C.c_char * 64), ("hwVer", C.c_ubyte), ("tuner", C.c_int), ("rspDuoMode", C.c_int),
                ("valid", C.c_ubyte), ("rspDuoSampleFreq", C.c_double), ("dev", C.c_void_p)]


class FsFreqT(C.Structure):
    _fields_ = [("fsHz", C.c_double), ("syncUpdate", C.c_ubyte), ("reCal", C.c_ubyte)]


class SyncUpdateT(C.Structure):
    _fields_ = [("sampleNum", C.c_uint), ("period", C.c_uint)]


class ResetFlagsT(C.Structure):
    _fields_ = [("resetGainUpdate", C.c_ubyte), ("resetRfUpdate", C.c_ubyte), ("resetFsUpdate", C.c_ubyte)]


class Rsp1aParamsT(C.Structure):
    _fields_ = [("rfNotchEnable", C.c_ubyte), ("rfDabNotchEnable", C.c_ubyte)]


class Rsp2ParamsT(C.Structure):
    _fields_ = [("extRefOutputEn", C.c_ubyte)]


class RspDuoParamsT(C.Structure):
    _fields_ = [("extRefOutputEn", C.c_int)]


class RspDxParamsT(C.Structure):
    _fields_ = [("hdrEnable", C.c_ubyte), ("biasTEnable", C.c_ubyte), ("antennaSel", C.c_int),
                ("rfNotchEnable", C.c_ubyte), ("rfDabNotchEnable", C.c_ubyte)]


class DevParamsT(C.Structure):
    _fields_ = [("ppm", C.c_double), ("fsFreq", FsFreqT), ("syncUpdate", SyncUpdateT), ("resetFlags", ResetFlagsT),
                ("mode", C.c_int), ("samplesPerPkt", C.c_uint), ("rsp1aParams", Rsp1aParamsT),
                ("rsp2Params", Rsp2ParamsT), ("rspDuoParams", RspDuoParamsT), ("rspDxParams", RspDxParamsT)]


class GainValuesT(C.Structure):
    _fields_ = [("curr", C.c_float), ("max", C.c_float), ("min", C.c_float)]


class GainT(C.Structure):
    _fields_ = [("gRdB", C.c_int), ("LNAstate", C.c_ubyte), ("syncUpdate", C.c_ubyte), ("minGr", C.c_int),
                ("gainVals", GainValuesT)]


class RfFreqT(C.Structure):
    _fields_ = [("rfHz", C.c_double), ("syncUpdate", C.c_ubyte)]


class DcOffsetTunerT(C.Structure):
    _fields_ = [("dcCal", C.c_ubyte), ("speedUp", C.c_ubyte), ("trackTime", C.c_int), ("refreshRateTime", C.c_int)]


class TunerParamsT(C.Structure):
    _fields_ = [("bwType", C.c_int), ("ifType", C.c_int), ("loMode", C.c_int), ("gain", GainT),
                ("rfFreq", RfFreqT), ("dcOffsetTuner", DcOffsetTunerT)]


class DcOffsetT(C.Structure):
    _fields_ = [("DCenable", C.c_ubyte), ("IQenable", C.c_ubyte)]


class DecimationT(C.Structure):
    _fields_ = [("enable", C.c_ubyte), ("decimationFactor", C.c_ubyte), ("wideBandSignal", C.c_ubyte)]


class AgcT(C.Structure):
    _fields_ = [("enable", C.c_int), ("setPoint_dBfs", C.c_int), ("attack_ms", C.c_ushort), ("decay_ms", C.c_ushort),
                ("decay_delay_ms", C.c_ushort), ("decay_threshold_dB", C.c_ushort), ("syncUpdate", C.c_int)]


class ControlParamsT(C.Structure):
    _fields_ = [("dcOffset", DcOffsetT), ("decimation", DecimationT), ("agc", AgcT), ("adsbMode", C.c_int)]


class Rsp1aTunerParamsT(C.Structure):
    _fields_ = [("biasTEnable", C.c_ubyte)]


class Rsp2TunerParamsT(C.Structure):
    _fields_ = [("biasTEnable", C.c_ubyte), ("amPortSel", C.c_int), ("antennaSel", C.c_int),
                ("rfNotchEnable", C.c_ubyte)]


class RspDuoResetSlaveFlagsT(C.Structure):
    _fields_ = [("resetGainUpdate", C.c_ubyte), ("resetRfUpdate", C.c_ubyte)]


class RspDuoTunerParamsT(C.Structure):
    _fields_ = [("biasTEnable", C.c_ubyte), ("tuner1AmPortSel", C.c_int), ("tuner1AmNotchEnable", C.c_ubyte),
                ("rfNotchEnable", C.c_ubyte), ("rfDabNotchEnable", C.c_ubyte),
                ("resetSlaveFlags", RspDuoResetSlaveFlagsT)]


class RspDxTunerParamsT(C.Structure):
    _fields_ = [("hdrBw", C.c_int)]


class RxChannelParamsT(C.Structure):
    _fields_ = [("tunerParams", TunerParamsT), ("ctrlParams", ControlParamsT),
                ("rsp1aTunerParams", Rsp1aTunerParamsT), ("rsp2TunerParams", Rsp2TunerParamsT),
                ("rspDuoTunerParams", RspDuoTunerParamsT), ("rspDxTunerParams", RspDxTunerParamsT)]


class DeviceParamsT(C.Structure):
    _fields_ = [("devParams", C.POINTER(DevParamsT)), ("rxChannelA", C.POINTER(RxChannelParamsT)),
                ("rxChannelB", C.POINTER(RxChannelParamsT))]


class StreamCbParamsT(C.Structure):
    _fields_ = [("firstSampleNum", C.c_uint), ("grChanged", C.c_int), ("rfChanged", C.c_int),
                ("fsChanged", C.c_int), ("numSamples", C.c_uint)]


STREAM_CB = C.CFUNCTYPE(None, C.POINTER(C.c_short), C.POINTER(C.c_short), C.POINTER(StreamCbParamsT), C.c_uint,
                        C.c_uint, C.c_void_p)
EVENT_CB = C.CFUNCTYPE(None, C.c_int, C.c_int, C.c_void_p, C.c_void_p)


class CallbackFnsT(C.Structure):
    _fields_ = [("StreamACbFn", STREAM_CB), ("StreamBCbFn", STREAM_CB), ("EventCbFn", EVENT_CB)]


_lib = None


def library():
    """The API dll/so, loaded once (None when the SDRplay API is not installed)."""
    global _lib
    if _lib is None:
        for p in DLLS:
            if os.path.exists(p):
                if sys.platform == "win32":
                    os.add_dll_directory(os.path.dirname(p))
                lib = C.CDLL(p)
                E = C.c_int
                for name, args in (("sdrplay_api_Open", []), ("sdrplay_api_Close", []),
                                   ("sdrplay_api_ApiVersion", [C.POINTER(C.c_float)]),
                                   ("sdrplay_api_LockDeviceApi", []), ("sdrplay_api_UnlockDeviceApi", []),
                                   ("sdrplay_api_GetDevices", [C.POINTER(DeviceT), C.POINTER(C.c_uint), C.c_uint]),
                                   ("sdrplay_api_SelectDevice", [C.POINTER(DeviceT)]),
                                   ("sdrplay_api_ReleaseDevice", [C.POINTER(DeviceT)]),
                                   ("sdrplay_api_GetDeviceParams", [C.c_void_p, C.POINTER(C.POINTER(DeviceParamsT))]),
                                   ("sdrplay_api_Init", [C.c_void_p, C.POINTER(CallbackFnsT), C.c_void_p]),
                                   ("sdrplay_api_Uninit", [C.c_void_p]),
                                   ("sdrplay_api_Update", [C.c_void_p, C.c_int, C.c_uint, C.c_uint])):
                    f = getattr(lib, name)
                    f.argtypes, f.restype = args, E
                lib.sdrplay_api_GetErrorString.argtypes, lib.sdrplay_api_GetErrorString.restype = [C.c_int], C.c_char_p
                _lib = lib
                break
    return _lib


def installed():
    return any(os.path.exists(p) for p in DLLS)


def _check(err, what):
    if err:
        lib = library()
        try:
            msg = lib.sdrplay_api_GetErrorString(err).decode(errors="replace")
        except Exception:
            msg = ERRORS.get(err, str(err))
        raise IOError(f"SDRplay {what}: {msg}")


def _tr(text):
    try:
        from i18n import T
        return T(text)
    except Exception:
        return text


class Api:
    """sdrplay_api_Open/Close around a block; Open fails when the service does not run."""

    def __enter__(self):
        lib = library()
        if lib is None:
            from rx_iq import SDRPLAY_NEEDS_API
            raise ValueError(_tr(SDRPLAY_NEEDS_API))
        err = lib.sdrplay_api_Open()
        if err:
            raise IOError(_tr(NEEDS_SERVICE) + f" ({ERRORS.get(err, err)})")
        self.lib = lib
        return lib

    def __exit__(self, *exc):
        self.lib.sdrplay_api_Close()


def list_devices():
    """[(serial, model name)] of the RSPs the API sees (opens and closes the API)."""
    with Api() as lib:
        devs, n = (DeviceT * 16)(), C.c_uint(0)
        lib.sdrplay_api_LockDeviceApi()
        try:
            _check(lib.sdrplay_api_GetDevices(devs, C.byref(n), 16), "GetDevices")
        finally:
            lib.sdrplay_api_UnlockDeviceApi()
        return [(devs[i].SerNo.decode(errors="replace"), HW.get(devs[i].hwVer, f"RSP hw {devs[i].hwVer}"))
                for i in range(n.value)]


def plan(sr):
    """(ADC rate, decimation, IF bandwidth kHz, output rate) for a DVB-S2 symbol rate: 2.4 MS/s or less after the
    decimation, like the RTL (leandvb at 1.6..9 samples/symbol); 1.5 MS (WB beacon) at 3.0 MS/s, 2 samples/symbol."""
    if sr > 1100e3:
        return 6.0e6, 2, 5000, 3.0e6
    if sr > 400e3:
        return 2.4e6, 1, 1536, 2.4e6
    if sr > 150e3:
        return 2.4e6, 2, 600, 1.2e6
    return 2.048e6, 2, 600, 1.024e6


def gain_reduction(gain_db):
    """UI gain 0..60 dB -> IF gain reduction gRdB 59..20 (more gain = less reduction)."""
    g = max(0.0, min(60.0, float(gain_db)))
    return int(round(59 - g * 39 / 60))


class SdrplaySource:
    def __init__(self, freq_hz, sr, gain_db=None, lna=4, antenna="A", serial="", wide=False):
        self.lib = lib = library()
        if lib is None:
            from rx_iq import SDRPLAY_NEEDS_API
            raise ValueError(_tr(SDRPLAY_NEEDS_API))
        # wide: the whole QO-100 WB transponder for the spectrum (10 MS/s, IF filter 8 MHz, 0.5 s ring)
        fs, dec, bw, self.rate = (10.0e6, 1, 8000, 10.0e6) if wide else plan(sr)
        self.lost, self.error, self.running = 0, "", False
        self.ring = np.zeros((2, int(self.rate * (0.5 if wide else 2))), np.int16)        # I and Q
        self.size = self.ring.shape[1]
        self.wpos = self.rpos = 0                                       # absolute sample counters
        self.cond = threading.Condition()
        self.opened = self.selected = self.inited = False
        err = lib.sdrplay_api_Open()
        if err:
            raise IOError(_tr(NEEDS_SERVICE) + f" ({ERRORS.get(err, err)})")
        self.opened = True
        try:
            self._open(freq_hz, fs, dec, bw, gain_db, lna, antenna, serial)
        except Exception:
            self.close()
            raise

    def _open(self, freq_hz, fs, dec, bw, gain_db, lna, antenna, serial):
        lib = self.lib
        devs, n = (DeviceT * 16)(), C.c_uint(0)
        lib.sdrplay_api_LockDeviceApi()
        try:
            _check(lib.sdrplay_api_GetDevices(devs, C.byref(n), 16), "GetDevices")
            pick = [i for i in range(n.value) if not serial or devs[i].SerNo.decode(errors="replace") == serial]
            if not pick:
                raise IOError(_tr("SDRplay: no RSP found (USB cable, or SDRconnect/SDRuno holding it)"))
            self.dev = DeviceT.from_buffer_copy(devs[pick[0]])
            self.hw = self.dev.hwVer
            if self.hw == 3:                                             # RSPduo: tuner A alone
                self.dev.tuner, self.dev.rspDuoMode = TUNER_A, DUO_SINGLE
            _check(lib.sdrplay_api_SelectDevice(C.byref(self.dev)), "SelectDevice")
            self.selected = True
        finally:
            lib.sdrplay_api_UnlockDeviceApi()
        self.model = HW.get(self.hw, f"RSP hw {self.hw}")
        self.serial = self.dev.SerNo.decode(errors="replace")
        pp = C.POINTER(DeviceParamsT)()
        _check(lib.sdrplay_api_GetDeviceParams(self.dev.dev, C.byref(pp)), "GetDeviceParams")
        p = pp.contents
        d, ch = p.devParams.contents, p.rxChannelA.contents
        d.fsFreq.fsHz = fs
        t = ch.tunerParams
        t.bwType, t.ifType, t.loMode = bw, 0, 1                         # zero IF, LO auto
        t.rfFreq.rfHz = float(freq_hz)
        t.gain.LNAstate = int(lna)
        ctl = ch.ctrlParams
        ctl.decimation.enable = 1 if dec > 1 else 0
        ctl.decimation.decimationFactor = int(dec)
        ctl.decimation.wideBandSignal = 1
        ctl.dcOffset.DCenable = ctl.dcOffset.IQenable = 1
        if gain_db is None:
            ctl.agc.enable, ctl.agc.setPoint_dBfs = 3, -30               # AGC 5 Hz
            t.gain.gRdB = 40
        else:
            ctl.agc.enable = 0
            t.gain.gRdB = gain_reduction(gain_db)
        ant = {"A": 0, "B": 1, "C": 2}.get(str(antenna).upper(), 0)
        if self.hw in (4, 7):
            d.rspDxParams.antennaSel = ant
        elif self.hw == 2:
            ch.rsp2TunerParams.antennaSel = 6 if ant == 1 else 5
        self.params = pp
        self.cb = CallbackFnsT(STREAM_CB(self._stream), STREAM_CB(self._stream_b), EVENT_CB(self._event))
        self.running = True
        _check(lib.sdrplay_api_Init(self.dev.dev, C.byref(self.cb), None), "Init")
        self.inited = True

    # --- API thread ---
    def _stream(self, xi, xq, params, n, reset, ctx):
        try:
            w, size = self.wpos, self.size
            k = w % size
            m = min(n, size - k)
            base_i, base_q = self.ring[0].ctypes.data, self.ring[1].ctypes.data
            C.memmove(base_i + 2 * k, xi, 2 * m)
            C.memmove(base_q + 2 * k, xq, 2 * m)
            if m < n:
                C.memmove(base_i, C.addressof(xi.contents) + 2 * m, 2 * (n - m))
                C.memmove(base_q, C.addressof(xq.contents) + 2 * m, 2 * (n - m))
            with self.cond:
                self.wpos = w + n
                if self.wpos - self.rpos > size:                         # reader too slow: drop the oldest
                    self.lost += self.wpos - self.rpos - size
                    self.rpos = self.wpos - size
                self.cond.notify_all()
        except Exception as e:
            self.error = str(e)

    def _stream_b(self, xi, xq, params, n, reset, ctx):
        pass

    def _event(self, event, tuner, params, ctx):
        if event == 2:                                                   # DeviceRemoved
            self.error = "SDRplay: RSP removed"
            with self.cond:
                self.running = False
                self.cond.notify_all()
        elif event == 4:
            self.error = "SDRplay: device failure"
            with self.cond:
                self.running = False
                self.cond.notify_all()

    # --- consumer ---
    def read(self, n):
        n = int(n)
        with self.cond:
            end = time.time() + 3.0
            while self.wpos - self.rpos < n:
                if not self.running:
                    raise IOError(self.error or "SDRplay stopped")
                if time.time() > end:
                    raise IOError(self.error or "SDRplay: no samples (3 s)")
                self.cond.wait(0.5)
            r = self.rpos
            self.rpos = r + n
        k = r % self.size
        idx = (k + np.arange(n)) % self.size if k + n > self.size else slice(k, k + n)
        x = np.empty(n, np.complex64)
        x.real = self.ring[0, idx] / 32768.0
        x.imag = self.ring[1, idx] / 32768.0
        return x

    def skip(self):
        """Drop the samples not read yet: the next read() returns new ones."""
        with self.cond:
            self.rpos = self.wpos

    def tune(self, freq_hz):
        self.params.contents.rxChannelA.contents.tunerParams.rfFreq.rfHz = float(freq_hz)
        _check(self.lib.sdrplay_api_Update(self.dev.dev, TUNER_A, UPD_FRF, UPD_EXT_NONE), "Update Frf")

    def close(self):
        with self.cond:
            self.running = False
            self.cond.notify_all()
        lib = self.lib
        if self.inited:
            lib.sdrplay_api_Uninit(self.dev.dev)
            self.inited = False
        if self.selected:
            lib.sdrplay_api_LockDeviceApi()
            lib.sdrplay_api_ReleaseDevice(C.byref(self.dev))
            lib.sdrplay_api_UnlockDeviceApi()
            self.selected = False
        if self.opened:
            lib.sdrplay_api_Close()
            self.opened = False
