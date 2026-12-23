"""FFmpeg inputs and channel-sized video encoding shared by the CLI and GUI.

IZ7PDX edition: camera capture via V4L2 (Linux) or DirectShow (Windows: webcams, OBS Virtual Camera, NDI,
HDMI grabbers), selectable H.264/H.265 encoders on CPU or NVIDIA NVENC.
"""
from dataclasses import dataclass
from pathlib import Path
import re
import os
import shutil
import subprocess
from urllib.parse import urlsplit

DEFAULT_SERVICE_NAME = "ESP32-C3 DATV"
DEFAULT_SERVICE_PROVIDER = "ESP32-DATV"

IS_WINDOWS = os.name == "nt"
CAMERA_FORMATS = ("auto", "mjpeg", "yuyv422", "nv12", "h264")
AUDIO_SOURCES = ("none", "pulse", "alsa", "dshow")
PLATFORM_AUDIO_SOURCES = ("none", "dshow") if IS_WINDOWS else ("none", "pulse", "alsa")
# key -> (label, ffmpeg encoder)
ENCODERS = {
    "x264": ("H.264 CPU (x264)", "libx264"),
    "x265": ("H.265 CPU (x265)", "libx265"),
    "h264_nvenc": ("H.264 NVENC", "h264_nvenc"),
    "hevc_nvenc": ("H.265 NVENC", "hevc_nvenc"),
}
CREATE_NO_WINDOW = 0x08000000


def popen_flags():
    """Children without a console window on Windows, in their own session on Linux."""
    return {"creationflags": CREATE_NO_WINDOW} if IS_WINDOWS else {"start_new_session": True}


def ffmpeg_path():
    return shutil.which("ffmpeg")


def available_encoders(ffmpeg="ffmpeg"):
    """Encoder keys this FFmpeg build offers (NVENC is listed only if compiled in; a GPU is still needed)."""
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
                             timeout=10, **({"creationflags": CREATE_NO_WINDOW} if IS_WINDOWS else {})).stdout
    except (OSError, subprocess.SubprocessError):
        return ["x264"]
    return [key for key, (_, name) in ENCODERS.items() if re.search(rf"\s{name}\s", out)] or ["x264"]


def list_dshow_devices(ffmpeg="ffmpeg"):
    """DirectShow (video, audio) device names as reported by FFmpeg; empty lists when unavailable."""
    try:
        err = subprocess.run([ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                             creationflags=CREATE_NO_WINDOW if IS_WINDOWS else 0).stderr
    except (OSError, subprocess.SubprocessError):
        return [], []
    return parse_dshow_devices(err)


def parse_dshow_devices(text):
    video, audio, section = [], [], None
    for line in text.splitlines():
        if "DirectShow video devices" in line:
            section = video
        elif "DirectShow audio devices" in line:
            section = audio
        if "Alternative name" in line:
            continue
        m = re.search(r'"([^"]+)"(?:\s+\((video|audio|none)\))?', line)
        if not m:
            continue
        target = {"video": video, "audio": audio}.get(m.group(2)) if m.group(2) else section
        if target is not None and m.group(1) not in target:
            target.append(m.group(1))
    return video, audio


def parse_dshow_options(text):
    """Capture modes from 'ffmpeg -f dshow -list_options true': dicts with fmt, w, h, fps_min, fps_max."""
    modes = []
    for line in text.splitlines():
        m = re.search(r"(pixel_format|vcodec)=(\S+)\s+min s=(\d+)x(\d+) fps=([\d.]+)\s+max s=(\d+)x(\d+) fps=([\d.]+)", line)
        if not m:
            continue
        fmt = m.group(2)
        fps_lo, fps_hi = sorted((float(m.group(5)), float(m.group(8))))
        for w, h in {(int(m.group(3)), int(m.group(4))), (int(m.group(6)), int(m.group(7)))}:
            modes.append({"fmt": fmt, "w": w, "h": h, "fps_min": fps_lo, "fps_max": fps_hi})
    return modes


def list_dshow_options(device, ffmpeg="ffmpeg"):
    try:
        err = subprocess.run([ffmpeg, "-hide_banner", "-f", "dshow", "-list_options", "true", "-i", f"video={device}"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                             creationflags=CREATE_NO_WINDOW if IS_WINDOWS else 0).stderr
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_dshow_options(err)


def fit_dshow_capture(modes, camera_size, camera_fps, camera_format):
    """Adapts the requested size/fps/format to what the DirectShow device offers (e.g. OBS Virtual Camera
    only gives its own output size): returns (size, fps, format, note); note is "" when nothing changed."""
    if not modes or (camera_size == "auto" and camera_format == "auto"):
        return camera_size, camera_fps, camera_format, ""
    usable = [m for m in modes if camera_format == "auto" or m["fmt"] == camera_format]
    fmt = camera_format
    if not usable:
        usable, fmt = modes, "auto"
    if camera_size == "auto":
        return camera_size, camera_fps, fmt, "" if fmt == camera_format else f"format {camera_format} not offered, using auto"
    w, h = (int(x) for x in camera_size.split("x"))
    same = [m for m in usable if (m["w"], m["h"]) == (w, h)]
    if any(m["fps_min"] <= camera_fps <= m["fps_max"] for m in same):
        return camera_size, camera_fps, fmt, "" if fmt == camera_format else f"format {camera_format} not offered, using auto"
    pick = min(same or usable, key=lambda m: (abs(m["w"] * m["h"] - w * h), -m["fps_max"]))
    fps = min(max(camera_fps, pick["fps_min"]), pick["fps_max"])
    size = f"{pick['w']}x{pick['h']}"
    return size, fps, fmt, f"{camera_size}@{camera_fps:g} not offered by the device, using {size}@{fps:g}" + (
        f" ({pick['fmt']})" if fmt == "auto" and camera_format != "auto" else "")


def adapt_dshow_capture(kind, value, camera_size, camera_fps, camera_format, windows=IS_WINDOWS):
    """Queries the device only for a Windows camera source; otherwise returns the values unchanged."""
    if kind != "camera" or not windows or not value:
        return camera_size, camera_fps, camera_format, ""
    return fit_dshow_capture(list_dshow_options(value), camera_size, camera_fps, camera_format)


def list_audio_devices(source):
    """Capture devices for the audio back-end: dshow names, PulseAudio sources or ALSA PCM names."""
    if source == "dshow":
        return list_dshow_devices()[1]
    try:
        if source == "pulse":
            out = subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, text=True, timeout=5).stdout
            return ["default"] + [ln.split("\t")[1] for ln in out.splitlines() if "\t" in ln]
        if source == "alsa":
            out = subprocess.run(["arecord", "-L"], capture_output=True, text=True, timeout=5).stdout
            return [ln for ln in out.splitlines() if ln and not ln.startswith(" ")]
    except (OSError, subprocess.SubprocessError, IndexError):
        pass
    return ["default"]


def validate_service_metadata(service_name, service_provider):
    for label, value in (("Service name", service_name), ("Service provider", service_provider)):
        if not isinstance(value, str) or "\0" in value:
            raise ValueError(f"{label} must be text without NUL characters")


@dataclass(frozen=True)
class VideoEncoding:
    mux: int
    width: int
    fps: float
    video_bps: int
    audio_k: int
    channels: int
    sample_rate: int
    pat_period: float


def encoding_settings(cap, width=640, video_k=0, output_fps=0):
    mux = int(cap * .965)
    if mux >= 600_000:
        aud, channels, rate, fps, pat, w = 96, 2, 48000, 25, .2, width
    elif mux >= 200_000:
        aud, channels, rate, fps, pat, w = 32, 1, 24000, 15, .5, min(width, 320)
    else:
        aud, channels, rate, fps, pat, w = (8 if mux < 40_000 else 16), 1, 16000, 10, 1., min(width, 160)
    psi = int(3 * 188 * 8 / pat)
    budget = mux - aud * 1000 - psi
    vb = video_k * 1000 if video_k else int(budget * .88)
    if vb < 6000:
        raise ValueError(f"Channel capacity {cap / 1000:.1f} kb/s is too small for video")
    if vb > budget:
        raise ValueError(f"Video bitrate exceeds channel capacity: maximum {max(0, budget) // 1000} kb/s")
    if not 32 <= width <= 4096 or width % 2:
        raise ValueError("Video width must be an even number from 32 to 4096")
    if output_fps and not 1 <= output_fps <= 60:
        raise ValueError("Output FPS must be 0 (automatic) or 1..60")
    return VideoEncoding(mux, w, output_fps or fps, vb, aud, channels, rate, pat)


def is_ts_url(value):
    return urlsplit(value).scheme.lower() in ("udp", "rtp", "tcp", "http", "https")


def validate_source(kind, value, camera_size="640x480", camera_fps=30, camera_format="auto", audio_source="none"):
    if kind in ("film", "ts") and value != "-" and not (kind == "ts" and is_ts_url(value)):
        p = Path(value)
        if not p.is_file() or p.stat().st_size == 0:
            raise ValueError(f"Source file does not exist or is empty: {value}")
        if kind == "ts":
            with p.open("rb") as f:
                head = f.read(65536)
            if not any(head[i] == 0x47 and head[i + 188] == 0x47
                       for i in range(max(0, len(head) - 188))):
                raise ValueError("TS input must contain 188-byte MPEG transport packets")
    if kind == "camera":
        if camera_size != "auto" and not re.fullmatch(r"\d{2,4}x\d{2,4}", camera_size):
            raise ValueError("Camera size must have the form 640x480 (or auto)")
        if not 1 <= camera_fps <= 120:
            raise ValueError("Camera FPS must be 1..120")
        if camera_format not in CAMERA_FORMATS:
            raise ValueError("Unsupported camera input format")
        if audio_source not in PLATFORM_AUDIO_SOURCES:
            raise ValueError("Camera audio source must be " + ", ".join(PLATFORM_AUDIO_SOURCES))
        if IS_WINDOWS:
            if not value or value.startswith(("/", "\\")):
                raise ValueError(f"Choose a DirectShow camera (Refresh lists them), not a path: {value}")
        elif not Path(value).exists():
            raise ValueError(f"Camera device does not exist: {value}")


def build_media_command(kind, value, cap, width=640, video_k=0, output_fps=0,
                        camera_size="640x480", camera_fps=30, camera_format="auto",
                        audio_source="none", audio_device="default",
                        service_name=DEFAULT_SERVICE_NAME, service_provider=DEFAULT_SERVICE_PROVIDER,
                        encoder="x264", output="-", windows=IS_WINDOWS):
    validate_service_metadata(service_name, service_provider)
    if encoder not in ENCODERS:
        raise ValueError("Encoder must be one of " + ", ".join(ENCODERS))
    metadata = ["-metadata", f"service_provider={service_provider}", "-metadata", f"service_name={service_name}"]
    prefix = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"]
    if kind == "ts" and is_ts_url(value):
        return prefix + ["-i", value, "-map", "0:v?", "-map", "0:a?", "-c", "copy", "-f", "mpegts"] + metadata + [output]
    if kind not in ("film", "test", "camera"):
        return None
    v = encoding_settings(cap, width, video_k, output_fps)
    if kind == "film":
        inputs = ["-re", "-stream_loop", "-1", "-i", value]
        maps = ["-map", "0:v:0", "-map", "0:a:0?"]
    elif kind == "test":
        inputs = ["-re", "-f", "lavfi", "-i", f"testsrc2=size={v.width}x{(v.width * 9 // 16) // 2 * 2}:rate={v.fps}",
                  "-re", "-f", "lavfi", "-i", f"sine=frequency=800:sample_rate={v.sample_rate}"]
        maps = ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        layout = "stereo" if v.channels == 2 else "mono"
        silence = ["-re", "-f", "lavfi", "-i", f"anullsrc=r={v.sample_rate}:cl={layout}"]
        if windows:
            inputs = ["-thread_queue_size", "512", "-f", "dshow", "-rtbufsize", "256M"]
            if camera_size != "auto":
                inputs += ["-video_size", camera_size, "-framerate", f"{camera_fps:g}"]
            if camera_format in ("mjpeg", "h264"):
                inputs += ["-vcodec", camera_format]
            elif camera_format != "auto":
                inputs += ["-pixel_format", camera_format]
            if audio_source == "dshow":
                # One dshow input with both pins. The pins can still use different clocks (OBS Virtual Camera stamps
                # its video about 2x the audio device clock: the muxer then held the video back and the preview/TX
                # had no picture): stamp both with the wall clock, audio in 50 ms packets for regular stamps.
                inputs[0:0] = ["-use_wallclock_as_timestamps", "1"]
                inputs += ["-audio_buffer_size", "50", "-i", f"video={value}:audio={audio_device}"]
                maps = ["-map", "0:v:0", "-map", "0:a:0"]
            else:
                inputs += ["-i", f"video={value}"] + silence
                maps = ["-map", "0:v:0", "-map", "1:a:0"]
        else:
            inputs = ["-thread_queue_size", "512", "-f", "v4l2"]
            if camera_size != "auto":
                inputs += ["-framerate", str(camera_fps), "-video_size", camera_size]
            if camera_format != "auto":
                inputs += ["-input_format", camera_format]
            inputs += ["-i", value]
            if audio_source == "none":
                inputs += silence
            else:
                inputs += ["-thread_queue_size", "512", "-f", audio_source, "-i", audio_device]
            maps = ["-map", "0:v:0", "-map", "1:a:0"]
    return prefix + inputs + maps + encode_tail(v, encoder, live=kind == "camera") + metadata + [output]


def encode_tail(v, encoder, live):
    """Video/audio encoding and MPEG-TS mux options sized for the channel (shared by camera, file, IP CAM)."""
    encode = ["-vf", f"scale={v.width}:-2,fps={v.fps}"] + video_encoder_args(encoder, v)
    if live:
        encode += ["-af", "aresample=async=1000"]
    encode += ["-c:a", "mp2", "-b:a", f"{v.audio_k}k", "-ac", str(v.channels), "-ar", str(v.sample_rate),
               "-f", "mpegts", "-muxrate", str(v.mux), "-pcr_period", "40" if v.audio_k > 50 else "100",
               "-pat_period", str(v.pat_period), "-mpegts_flags", "+resend_headers"]
    return encode


def build_ipcam_command(name, cap, width=640, video_k=0, output_fps=0, sub=False, audio="camera", has_audio=True,
                        service_name=DEFAULT_SERVICE_NAME, service_provider=DEFAULT_SERVICE_PROVIDER,
                        encoder="x264", output="-", camera=None):
    """IP CAM (RTSP) -> TS sized for the DVB mode. The result holds the password: never print it."""
    import ipcam
    validate_service_metadata(service_name, service_provider)
    if encoder not in ENCODERS:
        raise ValueError("Encoder must be one of " + ", ".join(ENCODERS))
    cam = camera or ipcam.get_camera(name)
    v = encoding_settings(cap, width, video_k, output_fps)
    metadata = ["-metadata", f"service_provider={service_provider}", "-metadata", f"service_name={service_name}"]
    return ipcam.build_command(cam, v, encode_tail(v, encoder, live=True), sub, audio, has_audio, output, metadata)


def video_encoder_args(encoder, v):
    """Constant bit rate video sized for the multiplex; GOP of 2 s."""
    gop = str(round(2 * v.fps))
    rate = ["-b:v", str(v.video_bps), "-maxrate", str(v.video_bps), "-bufsize", str(v.video_bps // 2)]
    if encoder == "x264":
        return (["-c:v", "libx264", "-preset", "veryfast", "-profile:v", "main", "-g", gop, "-bf", "2"] + rate
                + ["-x264-params", "nal-hrd=cbr:force-cfr=1", "-pix_fmt", "yuv420p"])
    if encoder == "x265":
        return (["-c:v", "libx265", "-preset", "veryfast", "-profile:v", "main", "-g", gop, "-bf", "2"] + rate
                + ["-x265-params", "log-level=error:hrd=1:strict-cbr=1:repeat-headers=1", "-pix_fmt", "yuv420p"])
    # NVENC: low-latency CBR, no B-frames (lower delay, steadier TS), headers on every IDR.
    name = ENCODERS[encoder][1]
    return (["-c:v", name, "-preset", "p4", "-tune", "ll", "-profile:v", "main", "-rc", "cbr", "-g", gop,
             "-bf", "0", "-forced-idr", "1"] + rate + ["-pix_fmt", "yuv420p"])

