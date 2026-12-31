#!/bin/bash
# PDX STATION firmware for the three chips -> docs/install/firmware/station (arduino-cli, cores esp32 3.3 and esp8266 3.1).
# The paths of this PC are taken out of the binaries. Usage: bash firmware_station/build.sh [arduino-cli] [work folder]
set -e
cd "$(dirname "$0")"
CLI=${1:-arduino-cli}; WORK=${2:-$(mktemp -d)}; OUT=../docs/install/firmware/station; mkdir -p "$OUT" "$WORK"
DATA=$("$CLI" config get directories.data | tr -d '\r'); HERE=$(pwd -W 2>/dev/null || pwd)
MAP="-fmacro-prefix-map=$DATA=core -fmacro-prefix-map=${DATA//\\//}=core -fmacro-prefix-map=$HERE=station -fmacro-prefix-map=${HERE//\//\\}=station"
one() {
  "$CLI" compile --fqbn "$1" --build-path "$WORK/$2" --warnings default --build-property "compiler.cpp.extra_flags=$MAP" \
    --build-property "compiler.c.extra_flags=$MAP" pdx_station > "$WORK/$2.log" 2>&1 || { grep -i error "$WORK/$2.log"; echo "$2 FAILED"; return 1; }
  cp "$WORK/$2/pdx_station.ino.bin" "$OUT/$2.bin"
  if [ "$2" != esp8266 ]; then
    cp "$WORK/$2/pdx_station.ino.bootloader.bin" "$OUT/$2_bootloader.bin"; cp "$WORK/$2/pdx_station.ino.partitions.bin" "$OUT/$2_partitions.bin"
    cp "$WORK/$2/boot_app0.bin" "$OUT/boot_app0.bin"
  fi
  echo "$2 ok"
}
one esp32:esp32:esp32 esp32 & A=$!
one esp32:esp32:esp32c3:CDCOnBoot=cdc esp32c3 & B=$!
one esp8266:esp8266:d1_mini esp8266 & C=$!
wait $A; wait $B; wait $C
if grep -aliE "$(basename "$HOME")" "$OUT"/*.bin; then echo "PERSONAL PATHS IN THE FILES ABOVE"; exit 1; fi
cd "$OUT/.." && { grep -v "station/" SHA256SUMS.txt; sha256sum station/*.bin; } > SHA256SUMS.new && mv SHA256SUMS.new SHA256SUMS.txt
