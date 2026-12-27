#!/usr/bin/env bash
# Pd4Pdx Desktop by IZ7PDX - installer for Linux (Debian, Ubuntu, Raspberry Pi OS)
# Based on ESP32-DATV v0.1.1 by SP8ESA (PolyForm Noncommercial 1.0.0)
#   bash install_linux.sh            # asks before using sudo
#   bash install_linux.sh --no-apt   # only launcher and menu entry
# v0.46.0: PySide6 (Qt for Python, LGPL) from pip in a .venv; pyserial/numpy/ffmpeg/librtlsdr from the distribution.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
echo "Pd4Pdx Desktop by IZ7PDX - installation in $root"

if [[ "${1:-}" != "--no-apt" ]]; then
    pkgs="python3 python3-venv python3-pip python3-serial python3-numpy ffmpeg librtlsdr0 libxcb-cursor0"
    missing=""
    for p in $pkgs; do dpkg -s "$p" >/dev/null 2>&1 || missing="$missing $p"; done
    if [[ -n "$missing" ]]; then
        read -r -p "Install with apt:$missing ? [y/N] " ok
        if [[ "$ok" =~ ^[yYsS] ]]; then
            sudo apt-get update && sudo apt-get install -y $missing
        fi
    fi
    if ! id -nG "$USER" | grep -qw dialout; then
        read -r -p "Add $USER to the dialout group (USB serial access, needs a new login)? [y/N] " ok
        [[ "$ok" =~ ^[yYsS] ]] && sudo usermod -aG dialout "$USER"
    fi
fi

if [[ ! -x "$root/.venv/bin/python" ]]; then
    python3 -m venv --system-site-packages "$root/.venv"
fi
"$root/.venv/bin/python" -m pip install --quiet "PySide6-Essentials==6.12.1" "PySide6-Addons==6.12.1" ephem
"$root/.venv/bin/python" -c 'import PySide6, serial, numpy; print("Python packages OK")'
command -v ffmpeg >/dev/null && ffmpeg -hide_banner -encoders 2>/dev/null | grep -Eo ' (libx264|libx265|h264_nvenc|hevc_nvenc) ' | tr -d ' ' | paste -sd, | sed 's/^/FFmpeg encoders: /' || echo "FFmpeg not found"

chmod +x "$root/uruchom_nadajnik.sh"
apps="$HOME/.local/share/applications"
mkdir -p "$apps"
desktop="[Desktop Entry]
Type=Application
Name=Pd4Pdx Desktop
Comment=Pd4Pdx Desktop by IZ7PDX (DVB-S/S2 transmitter)
Exec=$root/uruchom_nadajnik.sh
Path=$root
Icon=$root/host/esp32_datv.png
Terminal=false
Categories=HamRadio;AudioVideo;"
echo "$desktop" > "$apps/esp32_pdx_datv.desktop"
if [[ -d "$HOME/Desktop" ]]; then
    echo "$desktop" > "$HOME/Desktop/esp32_pdx_datv.desktop"
    chmod +x "$HOME/Desktop/esp32_pdx_datv.desktop"
fi
echo "Done. Start: menu entry 'Pd4Pdx Desktop' or $root/uruchom_nadajnik.sh"
