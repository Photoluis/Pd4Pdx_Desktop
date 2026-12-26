# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · Čeština · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Radioamatérská stanice DATV a úzkopásmových provozů pro PC (**Windows 10/11 a Linux**) ve stylu Pd4Pdx (Portsdown 4 - IZ7PDX Edition).

- **DATV TX** DVB-S / DVB-S2 s deskami **ESP32-C3 / S3 / C5**, **ADALM-Pluto** nebo **HackRF One**.
- **DATV RX** DVB-S2 s **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** nebo **HackRF One** (spektrum QO-100 WB, kliknutím naladíte).
- **Úzké pásmo**: SSTV RX/TX, SSDV přes RTTY, dekodér CW, CW TX (LMX2595, Pluto, HackRF), obrázky HSmodem, **přijímač SDR QO-100 NB** (SSB / CW).
- **Družice**: přelety a Doppler 49 družic, jejich vysílače (SatNOGS DB), **rotátor** (Prosistel D, Combi-Track), **MONITOR SDR** sledující signál, program **SSTV AUTO**.
- **Provozní režim** (řádek MODE): DATV QO-100, DATV TROPO (protistanice z lokátoru, GOTO rotátoru, deník QSO odesílaný do Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fone: vždy jen jeden režim vlastní přijímač, displeje, spektrum a PTT.
- Rozhraní ve **12 jazycích** (Nastavení → Jazyk).

Verze **0.34.0** · Úplná dokumentace je v [anglickém README](README.md).

## Družice

![Satellites](docs/img/satellites.png)

Seznam s hledáním a filtry podle provozu a pásma, AZ/EL nyní a další AOS pro váš lokátor; pro zvolenou družici poloha, Doppler, další přelety a vysílače s downlinkem opraveným o Doppler. *Aktualizovat elementy a vysílače* stáhne elementy CelesTrak a vysílače SatNOGS.

### MONITOR SDR

![MONITOR SDR](docs/img/monitor_sdr.png)

Dvojklik na vysílač: přijímač se naladí na downlink s Dopplerem a správným demodulátorem (FM, USB, LSB, CW). **Sledovat signál** drží nejsilnější signál v okně ±6 kHz (FM) nebo ±3 kHz (SSB/CW). Kliknutím do spektra přeladíte, kolečkem jemně dolaďujete.

### Rotátor

Prosistel D (Wi-Fi nebo USB, jen azimut) nebo Combi-Track (AZ + EL): GOTO, STOP a SLEDOVÁNÍ zvolené družice, 5 minut předem natočeno na azimut AOS. Do řídicí jednotky jdou jen dotazy, GOTO a STOP.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Sám přijímá další družici se SSTV (Doppler, rotátor podle volby), přejde na další, když SSTV neslyší, a ukládá obrázky do galerie.

## Přijímač SDR QO-100 NB

![QO-100 NB](docs/img/nb_sdr.png)

Kliknutím do spektra NB posloucháte na tom místě v USB, LSB, CW nebo FM přes LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

RX ze zvukové karty, souboru nebo SDR (Martin, Scottie, Robot, PD; VIS do 0 dB, i bez VIS), galerie s telemetrií, TX zvukovou kartou, Pluto nebo HackRF v SSB; při vysílání se zobrazuje aktuální řádek (SSTV) nebo paket (SSDV).

## CW

![CW TX](docs/img/cw_tx.png)

Dekodér CW a CW TX s Pluto, HackRF nebo LMX2595: během vysílání se text zobrazuje živě (odeslané znaky žlutě, aktuální červeně s Morseovým kódem).

## Instalace

Windows 10/11: instalátor `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (bez práv správce) nebo zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` z *Releases*, rozbalte a spusťte `Pd4Pdx_Desktop.bat`; ovladače přes `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licence

Založeno na **ESP32-DATV v0.1.1 od SP8ESA** (PolyForm Noncommercial 1.0.0, Required Notice: Copyright (c) 2026 SP8ESA, viz `LICENSE`); části třetích stran mají vlastní licence (viz anglické README). Pouze pro radioamatérský provoz v mezích vaší licence.
