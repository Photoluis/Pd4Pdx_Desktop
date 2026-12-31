"""Builds the portable Windows package: dist/Pd4Pdx_Desktop-vX.Y.Z-win64.zip (+ SHA-256).

    .venv\\Scripts\\python.exe tools\\make_portable.py [--no-zip] [--keep]

Unzip it anywhere and start Pd4Pdx_Desktop.bat: nothing to install for the program itself.
Contents:
  program          the committed tree (git archive HEAD: commit first)
  python/          official embedded Python (same version as .venv) + the libraries of .venv (no pip)
  ffmpeg/          FFmpeg full_build-shared (Gyan, GPL), first in the PATH (host/portable.py)
  rx/bin           leandvb + ldpc_tool (Windows build, GPL)
  sdr/libiio       ADALM-Pluto libiio 0.26 (LGPL)       sdr/hackrf   libhackrf + libusb (GPL-2.0 / LGPL)
  sdr/ssdv         ssdv decoder (GPL-3.0)                sdr/hsmodem  HSmodem/oscardata (GPL-3.0)
  sdr/wdi          wdi-simple (libwdi, LGPL) for the WinUSB drivers of RTL-SDR and HackRF
  sdr/picotool     picotool (BSD-3)
NOT inside (licences): SDRplay API, VB-CABLE, ADALM-Pluto USB drivers -> Installa_driver.ps1 gets them from the
official sites (Pluto from the ADI GitHub release, checked by SHA-256) or opens the download page.
Downloads are cached in dist/cache and checked by SHA-256.
"""
import argparse
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
CACHE = DIST / "cache"

PY_VER = "3.14.3"
PY_URL = f"https://www.python.org/ftp/python/{PY_VER}/python-{PY_VER}-embed-amd64.zip"
PY_SHA = "ad4961a479dedbeb7c7d113253f8db1b1935586b73c27488712beec4f2c894e6"
FF_VER = "9.1"
FF_URL = f"https://github.com/GyanD/codexffmpeg/releases/download/{FF_VER}/ffmpeg-{FF_VER}-full_build-shared.zip"
FF_SHA = "d010a19b78d5eae62dca8d4c7f195acd56dae8ed6fb85f72821edd9437da2898"

# Built or downloaded parts of the tree that are not in git (dir, files that must be there)
LOCAL_PARTS = [
    ("rx/bin", ["leandvb.exe", "ldpc_tool.exe", "msys-2.0.dll"]),
    ("sdr/libiio", ["libiio.dll"]),
    ("sdr/hackrf", ["libhackrf.dll", "libusb-1.0.dll"]),
    ("sdr/ssdv", ["ssdv.exe"]),
    ("sdr/hsmodem", ["hsmodem.exe"]),
    ("sdr/rade", ["librade.dll"]),          # v0.75.0: digital voice (tools/build_rade.sh)
    ("sdr/wdi", ["wdi-simple.exe"]),
    ("sdr/picotool", []),
]
SKIP_SITE = {"pip", "setuptools", "_distutils_hack", "__pycache__",
             "PyQt5", "PyQt5_Qt5", "pyqt5_sip", "rtlsdr", "pyrtlsdr"}   # v0.46.0: PySide6; RTL via rtl_pipe.py
SKIP_SUFFIX = (".pyc", ".pdb")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(url, digest):
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / url.rsplit("/", 1)[1]
    if not out.exists():
        print("download", url)
        tmp = out.with_suffix(out.suffix + ".part")
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        tmp.replace(out)
    got = sha256(out)
    if got != digest:
        raise SystemExit(f"SHA-256 of {out.name} is {got}, expected {digest}: delete it and retry")
    return out


def venv_site():
    site = ROOT / ".venv" / "Lib" / "site-packages"
    exe = ROOT / ".venv" / "Scripts" / "python.exe"
    ver = subprocess.run([str(exe), "-c", "import sys;print('%d.%d.%d'%sys.version_info[:3])"],
                         capture_output=True, text=True, check=True).stdout.strip()
    if ver != PY_VER:
        raise SystemExit(f".venv is Python {ver}, the embedded one is {PY_VER}: binary modules would not load")
    return site


def copy_tree(src, dst):
    def ignore(d, names):
        return [n for n in names if n in SKIP_SITE or n.endswith(SKIP_SUFFIX) or n.endswith(".dist-info") and n.split("-")[0] in SKIP_SITE]
    shutil.copytree(src, dst, ignore=ignore, dirs_exist_ok=True)


def git_tree(dst):
    if subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip():
        print("WARNING: uncommitted changes are not included", file=sys.stderr)
    data = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(dst, filter="data")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-zip", action="store_true", help="only the folder dist/<name>")
    ap.add_argument("--keep", action="store_true", help="keep the folder after zipping")
    args = ap.parse_args()
    version = re.search(r'EDITION_VERSION = "([^"]+)"', (ROOT / "host/tx_gui.py").read_text(encoding="utf-8")).group(1)
    name = f"Pd4Pdx_Desktop-v{version}-win64"
    out = DIST / name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    missing = [f"{d}/{f}" for d, files in LOCAL_PARTS for f in files if not (ROOT / d / f).exists()]
    if missing:
        raise SystemExit("missing local parts (build/download them first): " + ", ".join(missing))

    print("program (git HEAD)")
    git_tree(out)
    for d, _ in LOCAL_PARTS:
        if (ROOT / d).exists():
            print("local", d)
            copy_tree(ROOT / d, out / d)

    print("python", PY_VER)
    with zipfile.ZipFile(fetch(PY_URL, PY_SHA)) as z:
        z.extractall(out / "python")
    # Without the ._pth file the embedded Python works like a normal one: Lib\site-packages and the script folder
    # (host/) are on sys.path, so the program and its helper processes (sys.executable) import as in .venv.
    for pth in (out / "python").glob("*._pth"):
        pth.unlink()
    copy_tree(venv_site(), out / "python" / "Lib" / "site-packages")

    print("ffmpeg", FF_VER)
    with zipfile.ZipFile(fetch(FF_URL, FF_SHA)) as z:
        top = z.namelist()[0].split("/")[0]
        for m in z.infolist():
            rel = m.filename[len(top) + 1:]
            if not rel or m.is_dir() or not (rel.startswith("bin/") or rel == "LICENSE"):
                continue
            target = out / "ffmpeg" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as s, open(target, "wb") as d:
                shutil.copyfileobj(s, d)

    (out / "PORTABLE.txt").write_text(
        f"Pd4Pdx Desktop v{version} - portable package for Windows 10/11 x64\n"
        f"Python {PY_VER} (embedded) - FFmpeg {FF_VER} full_build-shared (Gyan)\n"
        "Start: Pd4Pdx_Desktop.bat   Drivers (RTL-SDR, HackRF, ADALM-Pluto, SDRplay API, VB-CABLE): Installa_driver.bat\n"
        "Shortcuts on the Desktop and in the Start menu: install_windows.ps1 (nothing else is installed)\n", encoding="utf-8")

    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"folder {out}  {size / 1e6:.0f} MB")
    if args.no_zip:
        return
    zpath = DIST / f"{name}.zip"
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f"{name}/{f.relative_to(out).as_posix()}")
    digest = sha256(zpath)
    (DIST / f"{name}.zip.sha256").write_text(f"{digest}  {zpath.name}\n")
    print(f"{zpath.name}  {zpath.stat().st_size / 1e6:.0f} MB  SHA-256 {digest}")
    if not args.keep:
        shutil.rmtree(out)


if __name__ == "__main__":
    main()
