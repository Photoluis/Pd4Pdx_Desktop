# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · 中文*

![Pd4Pdx Desktop](docs/img/main_en.png)

面向 PC 的业余无线电 DATV 与窄带电台（**Windows 10/11 和 Linux**），采用 Pd4Pdx 风格。

> 🎆 **祝全体业余无线电爱好者及家人 2027 年新年快乐！** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop **刚刚诞生**：已经可以使用，但在您的帮助下还能大幅改进。请通过 **工具 → 反馈与军衔** 报告错误、想法和测试结果。

- **DATV 发射** DVB-S / DVB-S2：**ESP32-C3 / S3 / C5** 板卡、**ADALM-Pluto** 或 **HackRF One**。
- **DATV 接收** DVB-S2：**RTL-SDR**、**ADALM-Pluto**、**SDRplay RSP** 或 **HackRF One**（QO-100 宽带频谱，点击即可调谐）。
- **窄带**：SSTV 收发、基于 RTTY 的 SSDV、CW 解码、CW 发射（LMX2595、Pluto、HackRF）、HSmodem 图像、**QO-100 窄带 SDR 接收机**（SSB / CW）。
- **卫星**：60 颗卫星的过境与多普勒、其发射机列表（SatNOGS DB）、**天线转台**（Prosistel D、Combi-Track）、跟踪信号的 **RX DSP MONITOR**、**SSTV AUTO** 程序。
- **操作模式**（MODE 行）：DATV QO-100、DATV TROPO（由网格定位对方台站、旋转器 GOTO、QSO 日志发送到 Log4OM / HRD Logbook / QARTest）、SSTV、SSDV、CW、话音：接收机、显示、频谱和 PTT 每次只属于一个模式。
- 界面支持 **12 种语言**（设置 → 语言）。

**0.79-0.81 新功能**

- **STATION**: 从 SDR 到天线的动画框图，显示功率、EIRP、增益和警告；13 个现成示例，可保存自己的模型。四端口同轴继电器 A-B-C-D 和**测量仪器**（功率计、驻波表、Bird 43、假负载、带探头的频谱分析仪）。
- **STATION CONTROL**: 串口命令天线切换器、**每个波段的天线**、双稳态继电器、每个继电器的接线图。
- **旋转器运动**（速度、方向、报警）也显示在 ROTATOR 设置页。
- 菜单打开时也能**截图**：F12 窗口，F10 菜单，F9 所有显示器，Shift+F12 每个窗口。HF / VHF+ 现为 Shift+F9。

> ⚠ 框图中的功率、电平和驻波比是**根据模块数据的估算**，不是测量值。变频器和功率传感器尚未在真实设备上测试。

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**0.57-0.78 新功能**

- **HF、MF、LF、VLF 波段**，每个波段的记忆，**FT8 · FT4 · FT2** 模式，以及 FreeDV 的 RADE **数字语音**。
- **网络连接的 PLUTO+ / LibreSDR**：10 MS/s 接收；发射默认关闭，需手动启用。
- **ROTATOR** 分为三页：卫星、**地面站**（真实地貌、菲涅耳区、地形剖面、QRZ.com）和设置（预设、月亮/太阳、风、远程控制）。
- **STATION CONTROL**：串口或 ESP32 / ESP8266 板上的继电器、发射时序、带 LO 和 IF 的**变频器（transverter）**。
- **卫星**：列表 60 颗，**过境提醒发送到手机**，AMSAT 状态，发射时显示**自己信号**的电平。
- **无线电探空仪**，带轨迹和路径的 APRS 地图，SSTV 的 FSK ID 与降噪。
- 各 SDR 之间的**频率校准**，整个接收带宽的频谱，任何窗口可放到任意显示器。

> ⚠ 以下功能目前仅在**无射频**或模拟条件下测试：PLUTO+ 发射、继电器与 PDX STATION 板、变频器、FT2 与数字语音的实际空中使用。首次请接假负载测试，并告诉我们结果。

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

版本 **0.81.1** · 完整文档见[英文 README](README.md)。

## 卫星

![Satellites](docs/img/satellites.png)

带搜索及模式、频段筛选的列表，按您的网格坐标显示当前方位/仰角和下次 AOS；所选卫星的位置、多普勒、下次过境以及已做多普勒校正的下行发射机。*更新轨道根数与发射机* 会下载 CelesTrak 轨道根数和 SatNOGS 发射机。

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

双击某个发射机：接收机按多普勒校正并用合适的解调方式（FM、USB、LSB、CW）调到下行频率。**跟踪信号** 在预测频率 ±6 kHz（FM）或 ±3 kHz（SSB/CW）范围内锁定最强信号。点击频谱重新调谐，滚轮微调。

### 天线转台

![ROTATOR](docs/img/rotator.png)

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

![SSTV QSO](docs/img/sstv_qso.png)

从声卡、文件或 SDR 接收（Martin、Scottie、Robot、PD；VIS 低至 0 dB，也可无 VIS），带遥测的图库，通过声卡、Pluto 或 HackRF（SSB）发射；发送时显示正在发出的行（SSTV）或数据包（SSDV）。

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

CW 解码器以及使用 Pluto、HackRF 或 LMX2595 的 CW 发射：发射过程中实时显示文字（已发字符为黄色，当前字符为红色并附莫尔斯码）。

## 帮助改进 Pd4Pdx：反馈、军衔与排行榜

**工具 → 反馈与军衔**：为模块评分、报告带步骤的错误，或描述一次实际上空测试。每条反馈都有积分（评分 1，评论或建议 5，错误或测试 10），**军衔**从 Recluta 升到 Generale，共有 **10 枚奖章**。**好处：** 你获得军衔、奖章和带呼号的**奖状** PNG/PDF；项目获得不同设备、天线和电脑上的真实测试，更快修正错误；所有人都能看到[公开排行榜](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec)并下载奖状和奖章。**隐私：** 注册并按发送之前不会发出任何内容；排行榜只显示呼号和积分，且仅在你选择时显示。

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## 安装

Windows 10/11：安装程序 `Pd4Pdx.Desktop.Setup.X.Y.Z.exe`（无需管理员权限），或 zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip`，解压后运行 `Pd4Pdx_Desktop.bat`；驱动用 `Installa_driver.bat` 安装。Linux：`bash install_linux.sh`。

## 许可

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. 见 `LICENSE` 和 `THIRD_PARTY.md`。仅限业余无线电用途，并须在您的执照范围内使用。

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
