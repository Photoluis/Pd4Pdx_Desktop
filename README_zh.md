# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · 中文*

![Pd4Pdx Desktop](docs/img/main_en.png)

面向 PC 的业余无线电 DATV 与窄带电台（**Windows 10/11 和 Linux**），采用 Pd4Pdx（Portsdown 4 - IZ7PDX Edition）风格。

- **DATV 发射** DVB-S / DVB-S2：**ESP32-C3 / S3 / C5** 板卡、**ADALM-Pluto** 或 **HackRF One**。
- **DATV 接收** DVB-S2：**RTL-SDR**、**ADALM-Pluto**、**SDRplay RSP** 或 **HackRF One**（QO-100 宽带频谱，点击即可调谐）。
- **窄带**：SSTV 收发、基于 RTTY 的 SSDV、CW 解码、CW 发射（LMX2595、Pluto、HackRF）、HSmodem 图像、**QO-100 窄带 SDR 接收机**（SSB / CW）。
- **卫星**：49 颗卫星的过境与多普勒、其发射机列表（SatNOGS DB）、**天线转台**（Prosistel D、Combi-Track）、跟踪信号的 **MONITOR SDR**、**SSTV AUTO** 程序。
- **操作模式**（MODE 行）：DATV QO-100、DATV TROPO（由网格定位对方台站、旋转器 GOTO、QSO 日志发送到 Log4OM / HRD Logbook / QARTest）、SSTV、SSDV、CW、话音：接收机、显示、频谱和 PTT 每次只属于一个模式。
- 界面支持 **12 种语言**（设置 → 语言）。

版本 **0.34.0** · 完整文档见[英文 README](README.md)。

## 卫星

![Satellites](docs/img/satellites.png)

带搜索及模式、频段筛选的列表，按您的网格坐标显示当前方位/仰角和下次 AOS；所选卫星的位置、多普勒、下次过境以及已做多普勒校正的下行发射机。*更新轨道根数与发射机* 会下载 CelesTrak 轨道根数和 SatNOGS 发射机。

### MONITOR SDR

![MONITOR SDR](docs/img/monitor_sdr.png)

双击某个发射机：接收机按多普勒校正并用合适的解调方式（FM、USB、LSB、CW）调到下行频率。**跟踪信号** 在预测频率 ±6 kHz（FM）或 ±3 kHz（SSB/CW）范围内锁定最强信号。点击频谱重新调谐，滚轮微调。

### 天线转台

Prosistel D（Wi-Fi 或 USB，仅方位）或 Combi-Track（方位 + 仰角）：对所选卫星执行 GOTO、STOP 和跟踪，并提前 5 分钟转到 AOS 方位。发送给控制器的只有位置查询、GOTO 和 STOP。

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

自动接收下一颗 SSTV 卫星（多普勒，可选转台），若听不到 SSTV 则切换到下一颗，并把图像存入图库。

## QO-100 窄带 SDR 接收机

![QO-100 NB](docs/img/nb_sdr.png)

点击窄带频谱即可通过 LNB 在该处以 USB、LSB、CW 或 FM 收听。

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

从声卡、文件或 SDR 接收（Martin、Scottie、Robot、PD；VIS 低至 0 dB，也可无 VIS），带遥测的图库，通过声卡、Pluto 或 HackRF（SSB）发射；发送时显示正在发出的行（SSTV）或数据包（SSDV）。

## CW

![CW TX](docs/img/cw_tx.png)

CW 解码器以及使用 Pluto、HackRF 或 LMX2595 的 CW 发射：发射过程中实时显示文字（已发字符为黄色，当前字符为红色并附莫尔斯码）。

## 安装

Windows 10/11：安装程序 `Pd4Pdx.Desktop.Setup.X.Y.Z.exe`（无需管理员权限），或 zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip`，解压后运行 `Pd4Pdx_Desktop.bat`；驱动用 `Installa_driver.bat` 安装。Linux：`bash install_linux.sh`。

## 许可

基于 **SP8ESA 的 ESP32-DATV v0.1.1**（PolyForm Noncommercial 1.0.0，Required Notice: Copyright (c) 2026 SP8ESA，见 `LICENSE`）；第三方组件保留各自的许可（见英文 README）。仅限业余无线电用途，并须在您的执照范围内使用。
