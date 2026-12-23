"""Portable package for Windows: the tools shipped next to the program come first in the PATH.

The portable zip (tools/make_portable.py) has python/ (embedded Python with the libraries) and ffmpeg/bin/ in the
program folder. Importing this module puts ffmpeg/bin in front of the PATH, so FFmpeg is found without installing it,
also by the child processes (TX controller, decoders, audio meter). Nothing changes in a development tree without them.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FFMPEG_BIN = os.path.join(ROOT, "ffmpeg", "bin")


def setup():
    """Prepends the bundled ffmpeg/bin to the PATH (once). True when the package carries its own FFmpeg."""
    if not os.path.isfile(os.path.join(FFMPEG_BIN, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")):
        return False
    path = os.environ.get("PATH", "")
    if FFMPEG_BIN.lower() not in [p.lower() for p in path.split(os.pathsep)]:
        os.environ["PATH"] = FFMPEG_BIN + os.pathsep + path
    return True


def is_portable():
    """True when running from the embedded Python of the portable package."""
    import sys
    return os.path.normcase(os.path.dirname(sys.executable)) == os.path.normcase(os.path.join(ROOT, "python"))


setup()
