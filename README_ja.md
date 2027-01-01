# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · 日本語 · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

PC用のアマチュア無線 DATV・狭帯域ステーション（**Windows 10/11 と Linux**）。Pd4Pdx のスタイルです。

> 🎆 **2027年、すべてのアマチュア無線家とご家族の皆様、明けましておめでとうございます！** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop は**生まれたばかり**です。すでに動作しますが、皆さんの協力で大きく改善できます。不具合・アイデア・運用テストは **ツール → フィードバックと階級** からお寄せください。

- **DATV TX** DVB-S / DVB-S2：**ESP32-C3 / S3 / C5** ボード、**ADALM-Pluto**、**HackRF One**。
- **DATV RX** DVB-S2：**RTL-SDR**、**ADALM-Pluto**、**SDRplay RSP**、**HackRF One**（QO-100 WB スペクトラム、クリックで同調）。
- **狭帯域**：SSTV 送受信、RTTY による SSDV、CW デコーダ、CW 送信（LMX2595、Pluto、HackRF）、HSmodem 画像、**QO-100 NB SDR 受信機**（SSB / CW）。
- **衛星**：60 衛星のパスとドップラー、送信機一覧（SatNOGS DB）、**ローテーター**（Prosistel D、Combi-Track）、信号を追従する **RX DSP MONITOR**、**SSTV AUTO** プログラム。
- **運用モード**（MODE 行）：DATV QO-100、DATV TROPO（ロケーターから相手局、ローテーター GOTO、Log4OM / HRD Logbook / QARTest へ送る QSO ログ）、SSTV、SSDV、CW、音声：受信機・表示・スペクトラム・PTT は常に一つのモードだけが使います。
- インターフェースは **12 言語**（設定 → 言語）。

**0.79-0.81 の新機能**

- **STATION**: SDR からアンテナまでの動くブロック図。電力、EIRP、利得、警告を表示。13 種類の例と自作モデル。4 端子同軸リレー A-B-C-D と **測定器**（電力計、SWR 計、Bird 43、ダミーロード、スペクトラムアナライザとプローブ）。
- **STATION CONTROL**: シリアルコマンド式アンテナ切替器、**バンドごとのアンテナ**、ラッチングリレー、各リレーの配線図。
- **ローテーターの動き**（速度、方向、アラーム）を ROTATOR の設定ページにも表示。
- メニューを開いたままの**スクリーンショット**: F12 ウィンドウ、F10 メニュー、F9 全モニター、Shift+F12 全ウィンドウ。HF / VHF+ は Shift+F9 に変更。

> ⚠ ブロック図の電力、レベル、SWR は**ブロックのデータからの推定値**で、測定値ではありません。トランスバーターと電力センサーは実機では未確認です。

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**0.57-0.78 の新機能**

- **HF・MF・LF・VLF バンド**、バンドごとのメモリー、**FT8 · FT4 · FT2** モード、FreeDV の RADE による**デジタル音声**。
- **ネットワーク接続の PLUTO+ / LibreSDR**：10 MS/s 受信。送信は有効にするまでオフです。
- 3 ページ構成の **ROTATOR**：衛星、**地上局**（実際の地形、フレネルゾーン、地形断面、QRZ.com）、設定（プリセット、月・太陽、風、リモート操作）。
- **STATION CONTROL**：シリアルポートや ESP32 / ESP8266 ボードのリレー、送信シーケンス、LO と IF を持つ**トランスバーター**とコンバーター。
- **衛星**：60 衛星、**スマートフォンへのパス通知**、AMSAT ステータス、送信中の**自局信号**レベル。
- **ラジオゾンデ**、軌跡と経路付きの APRS 地図、SSTV の FSK ID とノイズ低減。
- SDR 間の**周波数合わせ**、受信帯域全体のスペクトラム、どのウィンドウも任意のモニターへ。

> ⚠ 次の機能は **RF なし**またはシミュレーションでのみ確認済みです：PLUTO+ の送信、リレーと PDX STATION ボード、トランスバーター、FT2 とデジタル音声の実運用。最初はダミーロードで試し、結果をお知らせください。

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

バージョン **0.81.1** · 完全なドキュメントは[英語の README](README.md) にあります。

## 衛星

![Satellites](docs/img/satellites.png)

検索とモード・バンドのフィルター付き一覧、あなたのロケーターでの現在の AZ/EL と次の AOS。選んだ衛星の位置、ドップラー、次のパス、ドップラー補正済みダウンリンク付きの送信機。*軌道要素と送信機を更新* で CelesTrak の軌道要素と SatNOGS の送信機を取得します。

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

送信機をダブルクリックすると、受信機がドップラー補正と適切な復調（FM、USB、LSB、CW）でダウンリンクに同調します。**信号追従** は予測周波数の ±6 kHz（FM）または ±3 kHz（SSB/CW）内の最も強い信号を保持します。スペクトラムをクリックで再同調、ホイールで微調整。

### ローテーター

![ROTATOR](docs/img/rotator.png)

Prosistel D（Wi-Fi または USB、方位のみ）または Combi-Track（AZ + EL）：選んだ衛星の GOTO、STOP、追尾。AOS の 5 分前に AOS 方位へ事前移動します。コントローラーには位置の読み取り、GOTO、STOP のみを送ります。

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

次の SSTV 衛星を自動で受信し（ドップラー、必要ならローテーター）、SSTV が聞こえなければ次の衛星へ移り、画像をギャラリーに保存します。

## QO-100 NB SDR 受信機

![QO-100 NB](docs/img/nb_sdr.png)

NB スペクトラムをクリックすると、LNB 経由でその場所を USB、LSB、CW、FM で受信します。

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

![SSTV QSO](docs/img/sstv_qso.png)

サウンドカード、ファイル、SDR から受信（Martin、Scottie、Robot、PD。VIS は 0 dB まで、VIS なしでも可）、テレメトリ付きギャラリー、サウンドカード・Pluto・HackRF（SSB）で送信。送信中は送出中のライン（SSTV）またはパケット（SSDV）を表示します。

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

CW デコーダと Pluto、HackRF、LMX2595 による CW 送信。送信中はテキストをリアルタイム表示します（送信済みの文字は黄色、送出中の文字は赤でモールス符号付き）。

## Pd4Pdx の改善に協力：フィードバック、階級、ランキング

**ツール → フィードバックと階級**：モジュールの評価、手順付きの不具合報告、実際の運用テストの報告ができます。フィードバックごとにポイント（評価 1、コメント・提案 5、不具合・テスト 10）が入り、**階級**が Recluta から Generale まで上がり、**10 個のメダル**があります。**メリット：** あなたは階級・メダル・コールサイン入りの**賞状** PNG/PDF を得られ、プロジェクトはさまざまな機器・アンテナ・PC での実際のテストを受けて早く不具合を直せます。誰でも賞状とメダルをダウンロードできる[公開ランキング](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec)を見られます。**プライバシー：** 登録して送信を押すまで何も送られません。ランキングに出るのはコールサインとポイントのみで、選んだ場合だけです。

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## インストール

Windows 10/11：インストーラー `Pd4Pdx.Desktop.Setup.X.Y.Z.exe`（管理者権限不要）、または zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` をダウンロードして展開し、`Pd4Pdx_Desktop.bat` を実行。ドライバーは `Installa_driver.bat`。Linux：`bash install_linux.sh`。

## ライセンス

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. `LICENSE` と `THIRD_PARTY.md` を参照してください。アマチュア無線の用途に限り、免許の範囲内でご使用ください。

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
