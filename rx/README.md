# RX chain (RX-3): leandvb + ldpc_tool

- `leansdr/` = leansdr of Pd4Pdx v0078 (false-lock fix, `--ldpc-batch`), GPL-3.0 (pabr), from `Pd4Pdx/jetson/rx/leansdr_v0078`.
- `ldpc/` = xdsopl-LDPC-pabr (`ldpc_tool`, Ahmet Inan / pabr), from `Pd4Pdx/rx_pi/src/xdsopl-LDPC-pabr`.
- `patches/` = changes for Windows: no `F_SETPIPE_SZ` on MSYS2 (pipes of 64 KiB: frames to and from the LDPC helper in
  pieces, helper I/O in two threads so leandvb and the helper never block each other) and `ldpc_tool --batch 1..32`.
  On Linux (`F_SETPIPE_SZ` defined) the code is the original one.
- Build on Windows: install MSYS2, `pacman -S gcc make` in the MSYS shell, then `bash rx/build_windows.sh`
  → `rx/bin/leandvb.exe`, `ldpc_tool.exe` and the MSYS2 runtime DLLs.
- Self test without RF: `python rx/selftest_s2.py [--sr 333000 --fec 3/4 --esn0 10 --offset 2000]`
  (host DVB-S2 encoder → RRC + noise → leandvb → TS compared with the TS sent).
