#!/bin/bash
# ESP32_PDX_DATV RX-3: leandvb (leansdr v0078 of Pd4Pdx, false-lock fix) + ldpc_tool (xdsopl-LDPC-pabr) for Windows,
# built with the MSYS2 POSIX runtime (fork/pipe of the LDPC helper). Run from MSYS2:  bash rx/build_windows.sh
set -e
cd "$(dirname "$0")"
OUT=$PWD/bin
ARCH="-march=x86-64-v3"
cd leansdr/src/apps
g++ -O3 $ARCH -I.. -DLEANSDR_EXTENSIONS -D_GNU_SOURCE -w leandvb.cc -o "$OUT/leandvb.exe"
cd ../../../ldpc
LF="-std=c++17 -include cstdint -pthread -Ofast -fno-exceptions -fno-rtti $ARCH -w"
for f in tables_handler itls_handler mods_handler; do g++ $LF -c $f.cc -o /tmp/pdx_$f.o; done
g++ $LF ldpc_tool.cc /tmp/pdx_tables_handler.o /tmp/pdx_itls_handler.o /tmp/pdx_mods_handler.o -o "$OUT/ldpc_tool.exe"
cp /usr/bin/msys-2.0.dll /usr/bin/msys-stdc++-6.dll /usr/bin/msys-gcc_s-seh-1.dll "$OUT/" 2>/dev/null || true
cd "$OUT" && ls -la && sha256sum leandvb.exe ldpc_tool.exe
