# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · Deutsch · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Amateurfunk-Station für DATV und Schmalband am PC (**Windows 10/11 und Linux**) im Stil von Pd4Pdx (Portsdown 4 - IZ7PDX Edition).

- **DATV TX** DVB-S / DVB-S2 mit **ESP32-C3 / S3 / C5**, **ADALM-Pluto** oder **HackRF One**.
- **DATV RX** DVB-S2 mit **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** oder **HackRF One** (QO-100-WB-Spektrum, Klick zum Abstimmen).
- **Schmalband**: SSTV RX/TX, SSDV über RTTY, CW-Dekoder, CW TX (LMX2595, Pluto, HackRF), HSmodem-Bilder, **QO-100-NB-SDR-Empfänger** (SSB / CW).
- **Satelliten**: Überflüge und Doppler von 49 Satelliten, ihre Sender (SatNOGS DB), **Rotor** (Prosistel D, Combi-Track), **MONITOR SDR** mit Signalverfolgung, Programm **SSTV AUTO**.
- **Betriebsart** (MODE-Zeile): DATV QO-100, DATV TROPO (Gegenstation aus dem Locator, Rotor-GOTO, QSO-Log an Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, Sprechfunk: immer nur eine Betriebsart besitzt Empfänger, Anzeigen, Spektrum und PTT.
- Oberfläche in **12 Sprachen** (Einstellungen → Sprache).

Version **0.34.0** · Die vollständige Dokumentation steht im [englischen README](README.md).

## Satelliten

![Satellites](docs/img/satellites.png)

Liste mit Suche und Filtern nach Betriebsart und Band, AZ/EL jetzt und nächster AOS für Ihren Locator; für den gewählten Satelliten Position, Doppler, nächste Überflüge und Sender mit Doppler-korrigiertem Downlink. *Bahnelemente und Sender aktualisieren* lädt CelesTrak-Elemente und SatNOGS-Sender.

### MONITOR SDR

![MONITOR SDR](docs/img/monitor_sdr.png)

Doppelklick auf einen Sender: der Empfänger geht mit Doppler und passendem Demodulator (FM, USB, LSB, CW) auf den Downlink. **Signal folgen** hält das stärkste Signal innerhalb ±6 kHz (FM) bzw. ±3 kHz (SSB/CW). Klick ins Spektrum zum Abstimmen, Mausrad für die Feinabstimmung.

### Rotor

Prosistel D (WLAN oder USB, nur Azimut) oder Combi-Track (AZ + EL): GOTO, STOP und NACHFÜHRUNG des gewählten Satelliten, 5 Minuten vorher auf den AOS-Azimut vorpositioniert. An das Steuergerät gehen nur Abfragen, GOTO und STOP.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Empfängt selbstständig den nächsten SSTV-Satelliten (Doppler, Rotor auf Wunsch), wechselt zum nächsten, wenn kein SSTV zu hören ist, und legt die Bilder in der Galerie ab.

## QO-100-NB-SDR-Empfänger

![QO-100 NB](docs/img/nb_sdr.png)

Ein Klick ins NB-Spektrum hört dort in USB, LSB, CW oder FM über den LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

RX von Soundkarte, Datei oder SDR (Martin, Scottie, Robot, PD; VIS bis 0 dB, auch ohne VIS), Galerie mit Telemetrie, TX über Soundkarte, Pluto oder HackRF in SSB; beim Senden wird die Zeile (SSTV) bzw. das Paket (SSDV) angezeigt.

## CW

![CW TX](docs/img/cw_tx.png)

CW-Dekoder und CW TX mit Pluto, HackRF oder LMX2595: während der Sendung wird der Text live angezeigt (gesendete Zeichen gelb, das aktuelle rot mit seinem Morsecode).

## Installation

Windows 10/11: Installer `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (ohne Administratorrechte) oder zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` von *Releases* laden, entpacken, `Pd4Pdx_Desktop.bat` starten; Treiber mit `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Lizenz

Basiert auf **ESP32-DATV v0.1.1 von SP8ESA** (PolyForm Noncommercial 1.0.0, Required Notice: Copyright (c) 2026 SP8ESA, siehe `LICENSE`); Fremdkomponenten behalten ihre Lizenzen (siehe englisches README). Nur für den Amateurfunk, im Rahmen Ihrer Lizenz.
