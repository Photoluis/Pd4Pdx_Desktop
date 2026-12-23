"""Received TS -> picture and sound from ONE ffmpeg, in sync (v0.11).

ffmpeg reads the TS copy of the relay (UDP), writes the video as rgb24 frames on stdout and the audio as s16le
48 kHz stereo to a local TCP socket of this program. The presentation time of every picture (showinfo) and of the
first audio sample (ashowinfo) come from ffmpeg's log, so the pictures are shown when the sound reaches them: the
audio clock is the PTS of the sample playing now (first PTS + time processed by the sound card). The sound is
played by Qt (QAudioOutput): the volume changes at once, no new process, no gap.
Without an audio stream ffmpeg is started again with the video only and the pictures are shown as they come.
"""
import collections
import re
import socket
import subprocess
import threading
import time

from PyQt5 import QtCore, QtGui, QtMultimedia as M

from tx_media import popen_flags

import win_job
win_job.kill_children_on_exit()       # children end with this process, also outside tx_gui.main (tests, tools)

W_OUT, H_OUT, FPS = 1280, 720, 25
RATE = 48000
BPS = RATE * 4                                  # bytes per second, s16 stereo
# Play-out buffer (10/12): leandvb delivers the TS in bursts (one DVB-S2 frame plus LDPC at a time: gaps up to
# ~0.3 s measured with the SDRplay and the RTL). With 0.25 s of sound waiting the sound card ran dry at every
# gap, its clock stopped and the pictures stopped with it ("video a tratti": 17 pictures/s, 16 stops > 0.2 s in
# 20 s). Sound and pictures now play PLAYOUT_S behind the stream, the card holds CARD_S.
PLAYOUT_S, PLAYOUT_MAX_S, CARD_S = 0.6, 1.2, 0.3
HWDEC = {"cpu": [], "cuda": ["-hwaccel", "cuda"], "d3d11va": ["-hwaccel", "d3d11va"], "auto": ["-hwaccel", "auto"]}
PTS_RE = re.compile(r"pts_time:\s*(-?[\d.]+)")
N_RE = re.compile(r"\bn:\s*(\d+)")


def av_command(port, audio_port=None, hwdec="cpu"):
    url = f"udp://127.0.0.1:{port}?fifo_size=1000000&overrun_nonfatal=1&timeout=0"
    vf = (f"scale={W_OUT}:{H_OUT}:force_original_aspect_ratio=decrease,"
          f"pad={W_OUT}:{H_OUT}:(ow-iw)/2:(oh-ih)/2,fps={FPS},showinfo")
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
           # 21/12: no discardcorrupt: with a few TS continuity errors it dropped nearly every video packet, the
           # H.264 headers were lost and ffmpeg stopped the video ("decode error rate exceeds maximum"); a damaged
           # packet now shows as a glitch and the decoder never gives up (max_error_rate 1)
           "-max_error_rate", "1.0", "-fflags", "nobuffer", "-flags", "low_delay",
           "-probesize", "2000000", "-analyzeduration", "3000000"] + HWDEC.get(hwdec, []) + [
           "-copyts",              # the same time line for picture and sound (without it the two outputs differ by s)
           "-i", url, "-map", "0:v:0?", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    if audio_port:
        cmd += ["-map", "0:a:0?", "-af", f"aresample={RATE}:async=1000,ashowinfo", "-ac", "2", "-f", "s16le",
                f"tcp://127.0.0.1:{audio_port}"]
    return cmd


class AVDecoder(QtCore.QObject):
    frame = QtCore.pyqtSignal(QtGui.QImage)
    ended = QtCore.pyqtSignal()
    _restart = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self.port = None
        self.hwdec = "cpu"
        self.started = 0.0
        self.video_info = self.audio_info = ""
        self.with_audio = True
        self.lock = threading.Lock()
        # ffmpeg's log comes late and in blocks (pipe): it is used only for the time of the FIRST picture and the
        # FIRST sound sample; then the pictures follow at 1/FPS (fps filter) and the sound at BPS bytes per second
        self.frames = collections.deque()           # (picture number, QImage) waiting for their time
        self.nv = 0                                 # pictures read from ffmpeg
        self.v0 = None                              # PTS of picture number 0
        self.pcm = bytearray()
        self.a0 = None                              # PTS of the first sound byte of the stream
        self.a_off = 0                              # bytes of the stream already taken from the front of self.pcm
        self.clock_base = None                      # PTS of the first byte given to the sound card
        self.vclock = None                          # without sound: (wall time, PTS) of the picture clock
        self.sclock = None                          # with sound: (wall time, PTS), a smooth copy of the sound clock
        self.volume, self.audible = 0.8, True
        self.out = None
        self.dev = None
        self.srv = None
        self.gen = 0
        self.last_data = 0.0                         # last picture or sound from ffmpeg (0 = none yet)
        self.restarts = 0
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self.pump)
        self._restart.connect(self._video_only)

    # --- control ------------------------------------------------------------------------------------------
    def start(self, port, hwdec="cpu"):
        self.stop()
        self.port, self.hwdec, self.started = port, hwdec, time.time()
        self.video_info = self.audio_info = ""
        self.gen += 1
        gen = self.gen
        with self.lock:
            self.frames.clear()
            self.nv, self.v0 = 0, None
            self.pcm = bytearray()
            self.a0, self.a_off = None, 0
        self.clock_base = None
        self.vclock = self.sclock = None
        self.last_data = 0.0
        self._close_audio()
        audio_port = None
        if self.with_audio:
            self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.srv.bind(("127.0.0.1", 0))
            self.srv.listen(1)
            audio_port = self.srv.getsockname()[1]
            threading.Thread(target=self._read_audio, args=(self.srv, gen), daemon=True).start()
        self.proc = subprocess.Popen(av_command(port, audio_port, hwdec), stdout=subprocess.PIPE,
                                     stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, **popen_flags())
        threading.Thread(target=self._read_video, args=(self.proc, gen), daemon=True).start()
        threading.Thread(target=self._read_info, args=(self.proc, gen), daemon=True).start()
        self.timer.start()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        self.gen += 1
        self.timer.stop()
        proc, self.proc = self.proc, None
        if proc is not None:
            from tx_preview import kill_tree
            kill_tree(proc)
        srv, self.srv = self.srv, None
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
        self._close_audio()

    def set_volume(self, volume):
        """0..1 (slider position), applied at once with a perceptual curve."""
        self.volume = max(0.0, min(1.0, float(volume)))
        self._apply_volume()

    def set_audible(self, on):
        """False: the sound is still decoded (the clock of the pictures goes on) but silent."""
        self.audible = bool(on)
        self._apply_volume()

    def _apply_volume(self):
        if self.out is not None:
            v = M.QAudio.convertVolume(self.volume, M.QAudio.LogarithmicVolumeScale, M.QAudio.LinearVolumeScale)
            self.out.setVolume(v if self.audible else 0.0)

    # --- threads ------------------------------------------------------------------------------------------
    def _read_info(self, proc, gen):
        try:
            for raw in iter(proc.stderr.readline, b""):
                if gen != self.gen:
                    break
                line = raw.decode(errors="replace")
                if "showinfo" in line and "pts_time" in line:
                    m, n = PTS_RE.search(line), N_RE.search(line)
                    if not m or not n:
                        continue
                    pts, k = float(m.group(1)), int(n.group(1))
                    with self.lock:
                        if "ashowinfo" in line:
                            if self.a0 is None and k == 0:
                                self.a0 = pts
                        else:
                            self.v0 = pts - k / FPS          # kept up to date (follows a jump of the times)
                    continue
                if "does not contain any stream" in line or "Output file #1 does not contain" in line:
                    self.with_audio = False
                    self._restart.emit()                  # no audio in this TS: video only
                    break
                if "Stream #0" not in line:
                    continue
                if "Video:" in line and not self.video_info:
                    codec = line.split("Video:")[1].strip().split()[0].strip(",")
                    size = re.search(r"(\d{2,5})x(\d{2,5})", line)
                    fps = re.search(r"([\d.]+) fps", line)
                    self.video_info = " ".join(x for x in (codec.upper().replace("HEVC", "H.265").replace("H264", "H.264"),
                                                             size.group(0) if size else "",
                                                             (fps.group(1) + " fps") if fps else "") if x)
                elif "Audio:" in line and not self.audio_info:
                    parts = [x.strip() for x in line.split("Audio:")[1].split(",")]
                    self.audio_info = " ".join(x for x in (parts[0].split()[0].upper(), parts[1] if len(parts) > 1 else "") if x)
        except (OSError, ValueError, IndexError):
            pass

    def _read_video(self, proc, gen):
        size = W_OUT * H_OUT * 3
        try:
            while gen == self.gen:
                data = proc.stdout.read(size)
                if not data or len(data) < size:
                    break
                image = QtGui.QImage(data, W_OUT, H_OUT, W_OUT * 3, QtGui.QImage.Format_RGB888).copy()
                self.last_data = time.time()
                with self.lock:                                   # never wait here: ffmpeg would stop
                    self.frames.append((self.nv, image))
                    self.nv += 1
                    while len(self.frames) > 60:
                        self.frames.popleft()
        except (OSError, ValueError):
            pass
        if gen == self.gen:
            self.ended.emit()

    def _read_audio(self, srv, gen):
        try:
            srv.settimeout(None)                              # until ffmpeg connects or stop() closes it
            conn, _addr = srv.accept()
        except OSError:
            return
        try:
            conn.settimeout(1.0)
            while gen == self.gen:
                try:
                    data = conn.recv(65536)
                except socket.timeout:
                    continue
                if not data:
                    break
                self.last_data = time.time()
                with self.lock:
                    self.pcm += data
                    extra = len(self.pcm) - int(BPS * 2)          # never more than 2 s waiting
                    if extra > 0:
                        extra -= extra % 4
                        del self.pcm[:extra]
                        self.a_off += extra
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    # --- sound card and pictures (GUI thread) -------------------------------------------------------------
    def _open_audio(self):
        fmt = M.QAudioFormat()
        fmt.setSampleRate(RATE)
        fmt.setChannelCount(2)
        fmt.setSampleSize(16)
        fmt.setCodec("audio/pcm")
        fmt.setByteOrder(M.QAudioFormat.LittleEndian)
        fmt.setSampleType(M.QAudioFormat.SignedInt)
        self.out = M.QAudioOutput(fmt, self)
        self.out.setBufferSize(int(BPS * CARD_S))
        self._apply_volume()
        self.dev = self.out.start()

    def _close_audio(self):
        out, self.out, self.dev = self.out, None, None
        if out is not None:
            out.stop()
            out.deleteLater()

    def audio_clock(self):
        """PTS of the sample the sound card plays now, or None (no sound yet)."""
        if self.out is None or self.clock_base is None:
            return None
        return self.clock_base + self.out.processedUSecs() / 1e6

    def smooth_clock(self):
        """The sound clock as the pictures need it. On Windows processedUSecs() moves in steps (60 ms typical) and
        stands still up to ~0.35 s while the sound plays (measured 10/12), so the pictures came in pairs and stops.
        Here the clock runs on the PC time and is pulled slowly (5 % per call) towards the sound clock; a difference
        over 0.5 s (start, skip of the sound) takes it at once."""
        a = self.audio_clock()
        if a is None:
            self.sclock = None
            return None
        now = time.perf_counter()
        if self.sclock is None:
            self.sclock = (now, a)
            return a
        cur = self.sclock[1] + (now - self.sclock[0])
        err = a - cur
        cur = a if abs(err) > 0.5 else cur + 0.05 * err
        self.sclock = (now, cur)
        return cur

    def pump(self):
        # time line broken (the TS times jumped back: the station restarted its encoder, a looped file...):
        # with -copyts ffmpeg then waits for times it has already passed; start it again at once
        if self.last_data and time.time() - self.last_data > 2.5 and self.running():
            self.restarts += 1
            self.start(self.port, self.hwdec)
            return
        # sound: keep the card fed; it starts with PLAYOUT_S waiting (rides over the bursts of the TS)
        chunk = b""
        with self.lock:
            ready = self.a0 is not None and len(self.pcm) >= BPS * PLAYOUT_S
            if ready and self.out is None:
                start_audio = True
            else:
                start_audio = False
        if start_audio:
            self._open_audio()
        if self.out is not None and self.dev is not None:
            with self.lock:
                if self.a0 is not None:
                    # latency: PLAYOUT_S at the start; later, if the sound waiting grows past PLAYOUT_MAX_S (clock
                    # of the transmitter faster than the sound card), back to PLAYOUT_S: one short skip
                    limit = PLAYOUT_S if self.clock_base is None else (
                        PLAYOUT_S if len(self.pcm) > BPS * PLAYOUT_MAX_S else None)
                    if limit is not None:
                        backlog = len(self.pcm) - int(BPS * limit)
                        if backlog > 0:
                            backlog -= backlog % 4
                            del self.pcm[:backlog]
                            self.a_off += backlog
                            if self.clock_base is not None:
                                self.clock_base += backlog / BPS      # the skipped sound is never played
                    n = min(self.out.bytesFree(), len(self.pcm))
                    n -= n % 4
                    if n > 0:
                        if self.clock_base is None:
                            self.clock_base = self.a0 + self.a_off / BPS
                        chunk = bytes(self.pcm[:n])
                        del self.pcm[:n]
                        self.a_off += n
            if chunk:
                self.dev.write(chunk)
        # pictures: the last one whose time has come, on the sound clock; without sound on a clock of their own that
        # runs PLAYOUT_S behind the first picture (shown at a steady 1/FPS, not in the bursts they arrive in)
        clock = self.smooth_clock()
        with self.lock:
            v0 = self.v0
            first = self.frames[0][0] if self.frames else None
            waiting = len(self.frames)
        if clock is None and v0 is not None and first is not None and (self.out is None and not self.with_audio):
            now = time.perf_counter()
            if self.vclock is None or waiting > FPS * 2:            # start, or far behind: take the clock again
                self.vclock = (now + PLAYOUT_S, v0 + first / FPS)
            clock = self.vclock[1] + (now - self.vclock[0])
        show = None
        with self.lock:
            while self.frames:
                k, img = self.frames[0]
                pts = None if v0 is None else v0 + k / FPS
                if clock is None or pts is None or pts <= clock or pts - clock > 3.0 and len(self.frames) >= 50:
                    show = self.frames.popleft()[1]               # due (or no clock / times broken: no wait)
                    continue
                break
        if show is not None:
            self.frame.emit(show)

    def _video_only(self):
        if self.port is not None:
            self.start(self.port, self.hwdec)
