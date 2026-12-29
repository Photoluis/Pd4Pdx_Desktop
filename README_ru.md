# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · Русский · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Любительская станция DATV и узкополосных видов связи для ПК (**Windows 10/11 и Linux**) в стиле Pd4Pdx.

> 🐣 Pd4Pdx Desktop **только что родился**: он уже работает, но с вашей помощью может стать намного лучше. Сообщайте об ошибках, идеях и испытаниях через **Инструменты → Отзывы и звания**.

- **DATV TX** DVB-S / DVB-S2 с платами **ESP32-C3 / S3 / C5**, **ADALM-Pluto** или **HackRF One**.
- **DATV RX** DVB-S2 с **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** или **HackRF One** (спектр QO-100 WB, щелчок для настройки).
- **Узкая полоса**: SSTV RX/TX, SSDV по RTTY, декодер CW, CW TX (LMX2595, Pluto, HackRF), изображения HSmodem, **SDR-приёмник QO-100 NB** (SSB / CW).
- **Спутники**: пролёты и Доплер 49 спутников, их передатчики (SatNOGS DB), **поворотное устройство** (Prosistel D, Combi-Track), **RX DSP MONITOR** со слежением за сигналом, программа **SSTV AUTO**.
- **Режим работы** (строка MODE): DATV QO-100, DATV TROPO (корреспондент по локатору, GOTO поворотного устройства, журнал QSO с передачей в Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, телефония: приёмник, индикаторы, спектр и PTT принадлежат только одному режиму.
- Интерфейс на **12 языках** (Настройки → Язык).

**Новое в 0.54-0.56**: DVB-S2 на всех наземных диапазонах от 4 м до 3 см (3 см также на **3-й гармонике** с Pluto/HackRF: нужен полосовой фильтр), мониторы TX PROGRAM и RX рядом, ON AIR с плавным миганием, **шумоподавление** NR 1/2/3 в RX DSP MONITOR, размер текста для каждого окна (Ctrl +/-/0), **SSTV QSO** (позывной читается с принятой картинки, CQ / ответ с миниатюрой / TNX QSO 73) и галерея **QR-кодов**, предупреждение «LNB выключен?», спектр BATC в WB всегда включён, Pluto 4,8 MS/s по USB, исправлен S-метр на непрерывных сигналах.

Версия **0.56.3** · Полная документация — в [README на английском](README.md).

## Спутники

![Satellites](docs/img/satellites.png)

Список с поиском и фильтрами по виду связи и диапазону, текущие AZ/EL и ближайший AOS для вашего локатора; для выбранного спутника — положение, Доплер, ближайшие пролёты и передатчики с downlink с поправкой на Доплер. *Обновить элементы и передатчики* загружает элементы CelesTrak и передатчики SatNOGS.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Двойной щелчок по передатчику: приёмник встаёт на downlink с учётом Доплера и с нужным демодулятором (FM, USB, LSB, CW). **Следить за сигналом** удерживает самый сильный сигнал в окне ±6 кГц (FM) или ±3 кГц (SSB/CW). Щелчок по спектру — перестройка, колесо — точная настройка.

### Поворотное устройство

![ROTATOR](docs/img/rotator.png)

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

![SSTV QSO](docs/img/sstv_qso.png)

Приём со звуковой карты, из файла или с SDR (Martin, Scottie, Robot, PD; VIS до 0 дБ, также без VIS), галерея с телеметрией, передача через звуковую карту, Pluto или HackRF в SSB; во время передачи видна текущая строка (SSTV) или пакет (SSDV).

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

Декодер CW и CW TX с Pluto, HackRF или LMX2595: во время передачи текст показывается в реальном времени (переданные знаки жёлтым, текущий красным с кодом Морзе).

## Помогите улучшить Pd4Pdx: отзывы, звания и рейтинг

**Инструменты → Отзывы и звания**: оцените модуль, сообщите об ошибке с шагами или опишите испытание в эфире. Каждый отзыв приносит очки (1 оценка, 5 комментарий или идея, 10 ошибка или испытание) и повышает **звание** от Recluta до Generale, с **10 медалями**. **Преимущества:** вы получаете звания, медали и **грамоту** PNG/PDF со своим позывным; проект получает реальные испытания на разной аппаратуре, антеннах и ПК и быстрее исправляет ошибки; все видят [публичный рейтинг](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), где можно скачать грамоты и медали. **Конфиденциальность:** ничего не отправляется до регистрации и кнопки ОТПРАВИТЬ; в рейтинге только позывной и очки, и только если вы это выбрали.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Установка

Windows 10/11: установщик `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (без прав администратора) или zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` со страницы *Releases*, распакуйте и запустите `Pd4Pdx_Desktop.bat`; драйверы — `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Лицензия

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. См. `LICENSE` и `THIRD_PARTY.md`. Только для любительской радиосвязи в рамках вашей лицензии.
