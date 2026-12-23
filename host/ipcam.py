"""IP CAM source (RTSP) for Pd4Pdx Desktop.

Cameras are kept in a LOCAL file outside the repository (never in git): Windows
%LOCALAPPDATA%\\Pd4Pdx_Desktop\\ipcams.json, Linux ~/.config/pd4pdx_desktop/ipcams.json (mode 600),
or the file named by PD4PDX_IPCAM_FILE (tests). Each camera: name, host, port, path, sub_path (secondary,
lighter stream), user, password. The password is only in that file: the URL that carries it is built when
FFmpeg starts and every text that goes to a log or to the screen passes through redact().

FFmpeg: RTSP over TCP, low latency (nobuffer, small probe), 5 s socket timeout; the TX source restarts
FFmpeg when the stream stops (automatic reconnection, null packets meanwhile). Video is always re-encoded to
the size/bit rate of the chosen DVB mode; audio from the camera, from another input or silence (silence also
when the camera has no audio track).
"""
from dataclasses import dataclass, asdict, field
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000
SOCKET_TIMEOUT_US = 5_000_000
NAME_RE = re.compile(r"^[^\x00-\x1f|]{1,40}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.\-\[\]:]{1,253}$")


def config_path():
    env = os.environ.get("PD4PDX_IPCAM_FILE")
    if env:
        return Path(env)
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return Path(base) / "Pd4Pdx_Desktop" / "ipcams.json"
    return Path(os.path.expanduser("~")) / ".config" / "pd4pdx_desktop" / "ipcams.json"


@dataclass
class Camera:
    name: str
    host: str
    port: int = 554
    path: str = "/stream1"
    sub_path: str = "/stream2"
    user: str = ""
    password: str = field(default="", repr=False)     # never printed by repr()

    def check(self):
        if not NAME_RE.match(self.name or ""):
            raise ValueError("IP CAM: name of 1-40 characters, no '|'")
        if not HOST_RE.match(self.host or ""):
            raise ValueError("IP CAM: invalid address")
        if not 1 <= int(self.port) <= 65535:
            raise ValueError("IP CAM: port 1-65535")
        for p in (self.path, self.sub_path):
            if p and (not p.startswith("/") or any(c in p for c in " \t\r\n")):
                raise ValueError("IP CAM: the path starts with / and has no spaces")
        return self

    def url(self, sub=False, redacted=False):
        path = (self.sub_path if sub and self.sub_path else self.path) or "/"
        auth = ""
        if self.user or self.password:
            # user and password percent-encoded: an '@' in the user becomes %40, ':' %3A, '/' %2F
            pw = "***" if redacted else quote(self.password, safe="")
            auth = quote(self.user, safe="") + (":" + pw if self.password else "") + "@"
        host = f"[{self.host}]" if ":" in self.host and not self.host.startswith("[") else self.host
        return f"rtsp://{auth}{host}:{int(self.port)}{path}"


def load_cameras(path=None):
    p = Path(path) if path else config_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        raise ValueError(f"IP CAM: cannot read the camera file ({type(e).__name__})")
    cams = []
    for d in data.get("cameras", []) if isinstance(data, dict) else []:
        try:
            cams.append(Camera(**{k: d[k] for k in d if k in Camera.__dataclass_fields__}).check())
        except (TypeError, ValueError):
            continue
    return cams


def save_cameras(cams, path=None):
    p = Path(path) if path else config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    names = set()
    for c in cams:
        c.check()
        if c.name in names:
            raise ValueError(f"IP CAM: two cameras named {c.name}")
        names.add(c.name)
    tmp = p.with_suffix(".tmp")
    text = json.dumps({"version": 1, "cameras": [asdict(c) for c in cams]}, indent=1, ensure_ascii=False)
    if not IS_WINDOWS:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)
    if not IS_WINDOWS:
        os.chmod(p, 0o600)


def get_camera(name, path=None):
    for c in load_cameras(path):
        if c.name == name:
            return c
    raise ValueError(f"IP CAM: camera '{name}' not found in the local camera file")


_URL_AUTH = re.compile(r"(rtsps?://)[^/\s@]*@", re.I)


def redact(text, cams=None):
    """Removes credentials from any text that goes to a log or to the screen."""
    if not text:
        return text
    text = _URL_AUTH.sub(r"\1***@", text)
    for c in cams or []:
        for secret in (c.password, quote(c.password, safe="")):
            if secret and len(secret) >= 3:
                text = text.replace(secret, "***")
    return text


def input_args(cam, sub=False, low_latency=True):
    """FFmpeg input options for the camera: RTSP over TCP, 5 s timeout, low latency."""
    args = ["-rtsp_transport", "tcp", "-timeout", str(SOCKET_TIMEOUT_US)]
    if low_latency:
        args += ["-fflags", "nobuffer+genpts", "-flags", "low_delay", "-analyzeduration", "1000000",
                 "-probesize", "1000000"]
    return args + ["-i", cam.url(sub)]


def _run(cmd, timeout):
    return subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                          **({"creationflags": CREATE_NO_WINDOW} if IS_WINDOWS else {}))


def explain(stderr, cam=None):
    """FFmpeg/ffprobe messages -> one clear sentence (no credentials)."""
    s = stderr or ""
    low = s.lower()
    if "401" in s or "unauthorized" in low:
        return "Wrong user or password (401 Unauthorized)"
    if "403" in s or "forbidden" in low:
        return "Access refused by the camera (403)"
    if "404" in s or ("not found" in low and "rtsp" in low):
        return "Stream path not found on the camera (404): check the path"
    if "connection refused" in low:
        return "Connection refused: the camera is on but the RTSP port is closed (check port and RTSP enabled)"
    if "timed out" in low or "timeout" in low or "operation not permitted" in low:
        return "No answer from the camera: check address, port and network"
    if "no route" in low or "unreachable" in low or "cannot assign" in low:
        return "Camera unreachable from this computer (network)"
    if "invalid data" in low:
        return "The camera answered but the stream cannot be read (unsupported codec?)"
    last = [ln for ln in s.strip().splitlines() if ln.strip()][-1:] or ["unknown error"]
    return redact(last[0], [cam] if cam else None)[:200]


def probe(cam, sub=False, timeout=15, ffprobe="ffprobe", ffmpeg="ffmpeg", snapshot=True):
    """PROVA: codec, resolution, fps, audio and one picture (PNG bytes). Never raises: returns a dict with
    ok, error, seconds, video {codec, width, height, fps}, audio {codec, rate, channels} or None, png."""
    t0 = time.monotonic()
    out = {"ok": False, "error": "", "video": None, "audio": None, "png": None, "seconds": 0.0, "sub": sub}
    cmd = [ffprobe, "-hide_banner", "-v", "error", "-rtsp_transport", "tcp", "-timeout", str(SOCKET_TIMEOUT_US),
           "-show_streams", "-of", "json", cam.url(sub)]
    try:
        r = _run(cmd, timeout)
    except subprocess.TimeoutExpired:
        out["error"] = "No answer from the camera within %d s: check address, port and network" % timeout
        out["seconds"] = time.monotonic() - t0
        return out
    except OSError as e:
        out["error"] = f"ffprobe not available ({type(e).__name__})"
        return out
    err = r.stderr.decode("utf-8", "replace")
    try:
        streams = json.loads(r.stdout.decode("utf-8", "replace") or "{}").get("streams", [])
    except ValueError:
        streams = []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v is None:
        out["error"] = explain(err, cam) if (err.strip() or r.returncode) else "No video stream from the camera"
        out["seconds"] = time.monotonic() - t0
        return out
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            n, d = (v.get(key) or "0/0").split("/")
            if float(d) > 0 and 0 < float(n) / float(d) <= 240:
                fps = float(n) / float(d)
                break
        except ValueError:
            pass
    out["video"] = {"codec": v.get("codec_name", "?"), "width": int(v.get("width") or 0),
                    "height": int(v.get("height") or 0), "fps": round(fps, 2)}
    if a is not None:
        out["audio"] = {"codec": a.get("codec_name", "?"), "rate": int(a.get("sample_rate") or 0),
                        "channels": int(a.get("channels") or 0)}
    out["ok"] = True
    if snapshot:
        snap = [ffmpeg, "-hide_banner", "-loglevel", "error"] + input_args(cam, sub) + \
               ["-an", "-frames:v", "1", "-vf", "scale=480:-2", "-f", "image2pipe", "-vcodec", "png", "-"]
        try:
            s = _run(snap, timeout)
            if s.stdout[:8] == b"\x89PNG\r\n\x1a\n":
                out["png"] = s.stdout
            else:
                out["error"] = "Stream found but no picture decoded: " + explain(s.stderr.decode("utf-8", "replace"), cam)
        except (subprocess.TimeoutExpired, OSError):
            out["error"] = "Stream found but no picture within %d s" % timeout
    out["seconds"] = time.monotonic() - t0
    return out


def describe(result):
    """One line for the GUI / log from probe()."""
    if not result["ok"]:
        return "ERROR: " + result["error"]
    v, a = result["video"], result["audio"]
    text = f"OK · {v['codec'].upper()} {v['width']}x{v['height']}" + (f" {v['fps']:g} fps" if v["fps"] else "")
    text += (f" · audio {a['codec'].upper()} {a['rate'] / 1000:g} kHz {a['channels']} ch" if a else " · no audio (silence will be sent)")
    text += f" · {'secondary' if result['sub'] else 'main'} stream · {result['seconds']:.1f} s"
    if result["error"]:
        text += " · " + result["error"]
    return text


AUDIO_CHOICES = ("camera", "none")      # plus "dshow:NAME" (Windows), "pulse:NAME" / "alsa:NAME" (Linux)


def check_audio(choice):
    if choice in AUDIO_CHOICES:
        return
    kind, _, name = (choice or "").partition(":")
    if kind not in (("dshow",) if IS_WINDOWS else ("pulse", "alsa")) or not name:
        raise ValueError("IP CAM audio: camera, none or an input device")


def build_command(cam, v, encode_tail, sub=False, audio="camera", has_audio=True, output="-", metadata=()):
    """FFmpeg command: camera -> re-encoded MPEG-TS sized for the DVB mode (v = tx_media.VideoEncoding,
    encode_tail = the tx_media encoder/mux options). Contains the password: never log it (use redact)."""
    check_audio(audio)
    layout = "stereo" if v.channels == 2 else "mono"
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-thread_queue_size", "512"] + input_args(cam, sub)
    if audio == "camera" and has_audio:
        maps = ["-map", "0:v:0", "-map", "0:a:0"]
    elif audio in ("camera", "none"):
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r={v.sample_rate}:cl={layout}"]
        maps = ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        kind, _, name = audio.partition(":")
        cmd += ["-thread_queue_size", "512", "-f", kind]
        if kind == "dshow":
            cmd += ["-audio_buffer_size", "50", "-i", f"audio={name}"]
        else:
            cmd += ["-i", name]
        maps = ["-map", "0:v:0", "-map", "1:a:0"]
    return cmd + maps + list(encode_tail) + list(metadata) + [output]
