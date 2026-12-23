#!/bin/sh
# Builds the USBDAALBFER firmware (IU1KVL, used by SATSAGEN) for the Raspberry Pi Pico 2 (RP2350) that drives
# the LMX2595. Needs the arduino-pico core (rp2040:rp2040, 6.5.0 on 22/12/2026) in the Arduino IDE's arduino-cli.
# Sources and builds stay in firmware_pico/ (outside git: third-party code). Building does not touch the board.
set -e
AC="/c/Program Files/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"
CF="$HOME/.arduinoIDE/arduino-cli.yaml"
SRC=${1:-firmware_pico/src_51/usbdaalbfer5.1}
OUT=${2:-firmware_pico/build_51}
"$AC" --config-file "$CF" compile --fqbn rp2040:rp2040:rpipico2 --output-dir "$OUT" "$SRC"
sha256sum "$OUT"/*.uf2
