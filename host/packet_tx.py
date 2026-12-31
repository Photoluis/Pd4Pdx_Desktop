"""v0.51.0: send AX.25 frames (APRS digipeater) in AFSK 1200 over FM with the Pluto, the HackRF or to an IQ file
(no RF). One frame at a time; the external PTT relay is keyed for real transmitters."""
import os
import tempfile

import numpy as np

import aprs_digi
import ax25
import tx_board
import voice_tx

FM_DEV = 3000.0
FILE_PATH = os.path.join(tempfile.gettempdir(), "pd4pdx_aprs_tx.cf32")


def frame_audio(frame, preamble_flags=40):
    """AFSK 1200 audio at the voice chain rate (12 kHz), level 0.9, with 50 ms of silence after."""
    a = ax25.afsk_audio(aprs_digi.afsk_line(frame, preamble_flags), fs=float(voice_tx.AF)) * 0.9
    return np.concatenate([a, np.zeros(int(0.05 * voice_tx.AF), np.float32)])


class PacketSender:
    def __init__(self, kind, dial_mhz, level_db, store=None, hackrf_amp=False, file_path=FILE_PATH, log=print,
                 make_sender=voice_tx.make_sender):
        self.kind, self.dial, self.level, self.store = kind, float(dial_mhz), float(level_db), store
        self.hackrf_amp, self.file_path, self.log = hackrf_amp, file_path, log
        self.make_sender = make_sender
        self.sender = None
        self.n_sent = 0

    def busy(self):
        return self.sender is not None and getattr(self.sender, "running", False)

    def send(self, frame):
        """Start sending one frame; False if the previous one is still on the air."""
        if self.busy() or tx_board.refused(self.kind, "APRS", quiet=True):
            return False
        iq = voice_tx.VoiceIq("FM", fm_dev=FM_DEV, finite=True, pace=(self.kind == "file"))
        iq.push(frame_audio(frame))
        if self.kind != "file":
            import ptt_relay
            import station_ctl
            try:
                ptt_relay.before_tx()
            except station_ctl.StationError:              # v0.73.0: no relays, no RF (the main window tells why)
                return False
        self.sender = self.make_sender(self.kind, iq, self.dial, self.level, self.store, self.hackrf_amp,
                                       self.file_path, log=self.log)
        self.sender.start()
        self.n_sent += 1
        return True

    def stop(self):
        if self.sender is not None:
            try:
                self.sender.stop()
            except Exception:
                pass
        self.sender = None
