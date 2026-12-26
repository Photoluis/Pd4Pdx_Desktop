# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · Русский · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Любительская станция DATV и узкополосных видов связи для ПК (**Windows 10/11 и Linux**) в стиле Pd4Pdx (Portsdown 4 - IZ7PDX Edition).

- **DATV TX** DVB-S / DVB-S2 с платами **ESP32-C3 / S3 / C5**, **ADALM-Pluto** или **HackRF One**.
- **DATV RX** DVB-S2 с **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** или **HackRF One** (спектр QO-100 WB, щелчок для настройки).
- **Узкая полоса**: SSTV RX/TX, SSDV по RTTY, декодер CW, CW TX (LMX2595, Pluto, HackRF), изображения HSmodem, **SDR-приёмник QO-100 NB** (SSB / CW).
- **Спутники**: пролёты и Доплер 49 спутников, их передатчики (SatNOGS DB), **поворотное устройство** (Prosistel D, Combi-Track), **MONITOR SDR** со слежением за сигналом, программа **SSTV AUTO**.
- **Режим работы** (строка MODE): DATV QO-100, DATV TROPO (корреспондент по локатору, GOTO поворотного устройства, журнал QSO с передачей в Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, телефония: приёмник, индикаторы, спектр и PTT принадлежат только одному режиму.
- Интерфейс на **12 языках** (Настройки → Язык).

Версия **0.34.0** · Полная документация — в [README на английском](README.md).

## Спутники

![Satellites](docs/img/satellites.png)

Список с поиском и фильтрами по виду связи и диапазону, текущие AZ/EL и ближайший AOS для вашего локатора; для выбранного спутника — положение, Доплер, ближайшие пролёты и передатчики с downlink с поправкой на Доплер. *Обновить элементы и передатчики* загружает элементы CelesTrak и передатчики SatNOGS.

### MONITOR SDR

![MONITOR SDR](docs/img/monitor_sdr.png)

Двойной щелчок по передатчику: приёмник встаёт на downlink с учётом Доплера и с нужным демодулятором (FM, USB, LSB, CW). **Следить за сигналом** удерживает самый сильный сигнал в окне ±6 кГц (FM) или ±3 кГц (SSB/CW). Щелчок по спектру — перестройка, колесо — точная настройка.

### Поворотное устройство

Prosistel D (Wi-Fi или USB, только азимут) или Combi-Track (AZ + EL): GOTO, СТОП и СЛЕЖЕНИЕ за выбранным спутником с предварительной установкой на азимут AOS за 5 минут. Контроллеру отправляются только запросы положения, GOTO и СТОП.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Сам принимает следующий спутник с SSTV (Доплер, поворотка по желанию), переходит к следующему, если SSTV не слышно, и сохраняет изображения в галерею.

## SDR-приёмник QO-100 NB

![QO-100 NB](docs/img/nb_sdr.png)

Щелчок по спектру NB — прослушивание в этом месте в USB, LSB, CW или FM через LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

Приём со звуковой карты, из файла или с SDR (Martin, Scottie, Robot, PD; VIS до 0 дБ, также без VIS), галерея с телеметрией, передача через звуковую карту, Pluto или HackRF в SSB; во время передачи видна текущая строка (SSTV) или пакет (SSDV).

## CW

![CW TX](docs/img/cw_tx.png)

Декодер CW и CW TX с Pluto, HackRF или LMX2595: во время передачи текст показывается в реальном времени (переданные знаки жёлтым, текущий красным с кодом Морзе).

## Установка

Windows 10/11: установщик `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (без прав администратора) или zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` со страницы *Releases*, распакуйте и запустите `Pd4Pdx_Desktop.bat`; драйверы — `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Лицензия

Основано на **ESP32-DATV v0.1.1 от SP8ESA** (PolyForm Noncommercial 1.0.0, Required Notice: Copyright (c) 2026 SP8ESA, см. `LICENSE`); сторонние компоненты сохраняют свои лицензии (см. английский README). Только для любительской радиосвязи в рамках вашей лицензии.
