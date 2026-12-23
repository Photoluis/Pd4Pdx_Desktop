"""Download the Windows build of HSmodem / oscardata (DJ0ABR, GPL-3.0) into sdr/hsmodem (outside git).

HSmodem stays a SEPARATE program (its licence is GPL-3.0, Pd4Pdx Desktop is PolyForm Noncommercial): Pd4Pdx
only sends it the audio of its SSB demodulator through an audio device (virtual cable) and starts oscardata.exe.
Source: https://github.com/dj0abr/SSB_HighSpeed_Modem (folder WinRelease). SHA-256 of every file -> SHA256SUMS.
Debug files (.pdb .iobj .ipdb) are not downloaded."""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

REPO = "dj0abr/SSB_HighSpeed_Modem"
DEST = Path(__file__).resolve().parent.parent / "sdr" / "hsmodem"
SKIP = (".pdb", ".iobj", ".ipdb")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Pd4Pdx-Desktop-tools"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def walk(path, dest):
    for item in json.loads(get(f"https://api.github.com/repos/{REPO}/contents/{path}")):
        if item["type"] == "dir":
            yield from walk(item["path"], dest / item["name"])
        elif not item["name"].lower().endswith(SKIP):
            yield item, dest / item["name"]


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    commit = json.loads(get(f"https://api.github.com/repos/{REPO}/commits?path=WinRelease&per_page=1"))[0]
    sums = [f"# {REPO} WinRelease at commit {commit['sha']} ({commit['commit']['committer']['date']})"]
    for item, target in walk("WinRelease", DEST):
        data = get(item["download_url"])
        if len(data) != item["size"]:
            sys.exit(f"size mismatch for {item['path']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        h = hashlib.sha256(data).hexdigest()
        sums.append(f"{h}  {target.relative_to(DEST).as_posix()}")
        print(f"{h[:16]}  {item['size']:>9}  {target.relative_to(DEST).as_posix()}")
    (DEST / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="ascii")
    print("ok ->", DEST)


if __name__ == "__main__":
    main()
