#!/bin/sh
# Builds the reference SSDV decoder (Philip Heron, GPL-3.0, https://codeberg.org/fsphil/ssdv) into sdr/ssdv
# (outside git). Pd4Pdx Desktop runs it as a separate program (`ssdv -d packets.bin image.jpg`) to rebuild the JPEG
# and to correct packets with its Reed-Solomon code. Windows: run from the MSYS2 UCRT64 shell (gcc); Linux: gcc/make.
set -e
cd "$(dirname "$0")/.."
mkdir -p sdr/ssdv/src
tmp=$(mktemp -d)
curl -sSL -o "$tmp/ssdv.tar.gz" https://codeberg.org/fsphil/ssdv/archive/master.tar.gz
tar xzf "$tmp/ssdv.tar.gz" -C "$tmp"
cp "$tmp"/ssdv/*.c "$tmp"/ssdv/*.h "$tmp"/ssdv/COPYING "$tmp"/ssdv/README sdr/ssdv/src/
rm -rf "$tmp"
case "$(uname -s)" in
  MINGW*|MSYS*) out=sdr/ssdv/ssdv.exe; static=-static ;;
  *) out=sdr/ssdv/ssdv; static= ;;
esac
gcc -O2 -Wall $static -o "$out" sdr/ssdv/src/main.c sdr/ssdv/src/ssdv.c sdr/ssdv/src/rs8.c
echo "built $out"
