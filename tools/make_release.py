"""Builds dist/Pd4Pdx_Desktop-vX.Y.Z.zip and .tar.gz from the committed tree (git archive) + SHA-256.

    python tools/make_release.py            # version from host/tx_gui.py EDITION_VERSION
Commit first: uncommitted changes are not in the package.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
version = re.search(r'EDITION_VERSION = "([^"]+)"', (root / "host/tx_gui.py").read_text(encoding="utf-8")).group(1)
name = f"Pd4Pdx_Desktop-v{version}"
dist = root / "dist"
dist.mkdir(exist_ok=True)
if subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root, capture_output=True, text=True).stdout.strip():
    print("WARNING: uncommitted changes are not included", file=sys.stderr)
for fmt in ("zip", "tar.gz"):
    out = dist / f"{name}.{fmt}"
    subprocess.run(["git", "archive", f"--format={fmt}", f"--prefix={name}/", "-o", str(out), "HEAD"], cwd=root, check=True)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"{out.name}  {out.stat().st_size // 1024} KB  SHA-256 {digest}")
