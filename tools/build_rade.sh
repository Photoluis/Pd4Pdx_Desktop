#!/bin/sh
# v0.75.0: builds librade (RADE V1 / V2 = FreeDV digital voice, https://github.com/freedv/rade_c, BSD-2-Clause) with
# its private copy of Opus 1.6.1 (BSD-3-Clause) into sdr/rade (outside git). Pd4Pdx Desktop loads it with ctypes
# (host/rade_dv.py). Needs gcc, make, curl, git; on Windows MSYS2 UCRT64:
#   C:\msys64\usr\bin\bash.exe tools/build_rade.sh
# RADE_SRC / OPUS_TAR = a checkout and a tarball already downloaded (no network). WORK = build folder.
set -e
export LC_ALL=C
case "$(uname -s)" in
  MINGW*|MSYS*) win=1; export PATH="/ucrt64/bin:/usr/bin:$PATH"; out=librade.dll ;;
  *) win=; out=librade.so ;;
esac
root=$(cd "$(dirname "$0")/.." && pwd)
work=${WORK:-$(mktemp -d)}
mkdir -p "$work/tmp" "$work/obj" "$root/sdr/rade"
if [ -n "$win" ]; then TMP="$(cygpath -m "$work/tmp")"; TEMP="$TMP"; export TMP TEMP; fi
RADE_COMMIT=9728c2867f72f66288421479e32ecb16eb7755fb
OPUS_SHA=6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1
if [ -z "$RADE_SRC" ]; then
  RADE_SRC="$work/rade_c"
  [ -d "$RADE_SRC" ] || git clone -q https://github.com/freedv/rade_c "$RADE_SRC"
  git -C "$RADE_SRC" checkout -q "$RADE_COMMIT"
fi
if [ -z "$OPUS_TAR" ]; then
  OPUS_TAR="$work/opus.tar.gz"
  [ -f "$OPUS_TAR" ] || curl -sSL -o "$OPUS_TAR" https://downloads.xiph.org/releases/opus/opus-1.6.1.tar.gz
fi
echo "$OPUS_SHA  $OPUS_TAR" | sha256sum -c -
opus="$work/opus-1.6.1"
[ -d "$opus" ] || tar xzf "$OPUS_TAR" -C "$work"
cd "$opus"
# as rade_c/cmake/PatchOpus.cmake: the RADE V2 decoder needs a larger scratch buffer
sed -i 's/^#define MAX_CONV_INPUTS_ALL .*/#define MAX_CONV_INPUTS_ALL 2048/' dnn/nnet.c
[ -f Makefile ] || ./configure --disable-maintainer-mode --with-pic --enable-osce --enable-dred --disable-shared \
  --disable-doc --disable-extra-programs CFLAGS="-O3" > conf.log 2>&1 || { tail -20 conf.log; exit 1; }
[ -f .libs/libopus.a ] || make -j8 > make.log 2>&1 || { tail -30 make.log; exit 1; }
r="$RADE_SRC/src"
cd "$work/obj"
for f in rade_api rade_speech rade_enc rade_dec rade_enc_data rade_dec_data rade_dsp rade_ofdm rade_bpf rade_acq \
         rade_tx rade_rx rade_enc_v2 rade_dec_v2 rade_sync rade_enc_v2_data rade_dec_v2_data rade_sync_data \
         rade_v2_ofdm rade_tx_v2 rade_rx_v2; do echo $f; done |
  xargs -P 8 -I{} gcc -O3 -fPIC -fvisibility=hidden -DIS_BUILDING_RADE_API=1 -I"$opus" -I"$opus/dnn" \
    -I"$opus/celt" -I"$opus/silk" -I"$opus/include" -I"$r" -c "$r/{}.c" -o {}.o
if [ -n "$win" ]; then
  gcc -shared -static -s -o "$root/sdr/rade/$out" ./*.o "$opus/.libs/libopus.a" -lssp -lm
else
  gcc -shared -s -Wl,--version-script="$r/rade.map" -o "$root/sdr/rade/$out" ./*.o "$opus/.libs/libopus.a" -lm
fi
cp "$RADE_SRC/LICENSE" "$root/sdr/rade/LICENSE.rade"
cp "$opus/COPYING" "$root/sdr/rade/COPYING.opus"
ls -la "$root/sdr/rade"
