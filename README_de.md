# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · Deutsch · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Amateurfunk-Station für DATV und Schmalband am PC (**Windows 10/11 und Linux**) im Stil von Pd4Pdx.

> 🎆 **Ein gutes neues Jahr 2027 allen Funkamateuren und ihren Familien!** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop ist **gerade erst geboren**: es funktioniert schon, kann aber mit Ihrer Hilfe noch viel besser werden. Nutzen Sie **Werkzeuge → Feedback und Dienstgrade** für Fehler, Ideen und Tests.

- **DATV TX** DVB-S / DVB-S2 mit **ESP32-C3 / S3 / C5**, **ADALM-Pluto** oder **HackRF One**.
- **DATV RX** DVB-S2 mit **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** oder **HackRF One** (QO-100-WB-Spektrum, Klick zum Abstimmen).
- **Schmalband**: SSTV RX/TX, SSDV über RTTY, CW-Dekoder, CW TX (LMX2595, Pluto, HackRF), HSmodem-Bilder, **QO-100-NB-SDR-Empfänger** (SSB / CW).
- **Satelliten**: Überflüge und Doppler von 60 Satelliten, ihre Sender (SatNOGS DB), **Rotor** (Prosistel, Yaesu GS-232, SPID, Hamlib), **RX DSP MONITOR** mit Signalverfolgung, Programm **SSTV AUTO**.
- **Betriebsart** (MODE-Zeile): DATV QO-100, DATV TROPO (Gegenstation aus dem Locator, Rotor-GOTO, QSO-Log an Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, Sprechfunk: immer nur eine Betriebsart besitzt Empfänger, Anzeigen, Spektrum und PTT.
- Oberfläche in **12 Sprachen** (Einstellungen → Sprache).

**Neu in 0.79-0.81**

- **STATION**: animiertes Blockschaltbild vom SDR bis zur Antenne mit Leistung, EIRP, Gewinn und Warnungen; 13 fertige Beispiele und eigene Modelle. Koaxrelais A-B-C-D und **Messgeräte** (Wattmeter, SWR-Meter, Bird 43, Dummy Loads, Spektrumanalysator mit Sonden).
- **STATION CONTROL**: Antennenumschalter mit seriellen Befehlen, **Antenne für jedes Band**, bistabile Relais, Anschlussplan für jedes Relais.
- **Rotorbewegung** (Geschwindigkeit, Richtung, Alarme) auch in den ROTATOR-Einstellungen.
- **Screenshots** auch mit offenen Menüs: F12 Fenster, F10 Menü, F9 alle Monitore, Umschalt+F12 jedes Fenster. HF / VHF+ liegt jetzt auf Umschalt+F9.

> ⚠ Leistungen, Pegel und SWR im Schaltbild sind **Schätzungen aus den Blockdaten**, keine Messungen. Transverter und Leistungssensoren noch nicht an echten Geräten getestet.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Neu in 0.57-0.78**

- **HF-, MF-, LF- und VLF-Bänder**, Speicher für jedes Band, Betriebsart **FT8 · FT4 · FT2** und **digitale Sprache** (RADE von FreeDV).
- **PLUTO+ / LibreSDR im Netzwerk**: Empfang mit 10 MS/s; Senden ist aus, bis Sie es freigeben.
- **ROTATOR** mit drei Seiten: Satellit, **Bodenstation** (echte Landschaft, Fresnelzone, Geländeprofil, QRZ.com) und Einstellungen mit Presets, Mond/Sonne, Wind und Fernsteuerung.
- **STATION CONTROL**: Relais an seriellen Ports oder ESP32- / ESP8266-Boards, Sendesequenz, **Transverter** und Konverter mit LO und ZF.
- **Satelliten**: 60 in der Liste, **Überflug-Alarme aufs Telefon**, AMSAT-Status, Pegel des **eigenen Signals** beim Senden.
- **Radiosonden**, APRS-Karte mit Spuren und Wegen, FSK-ID und Rauschminderung in SSTV.
- **Frequenzabgleich** zwischen den SDR, Spektrum der ganzen empfangenen Bandbreite, jedes Fenster auf jedem Monitor.

> ⚠ Bisher **ohne HF** oder nur simuliert getestet: PLUTO+ TX, Relais und PDX-STATION-Boards, Transverter, FT2 und digitale Sprache auf Sendung. Erster Versuch an einer Dummy Load, und bitte berichten.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Version **0.81.1** · Die vollständige Dokumentation steht im [englischen README](README.md).

## Satelliten

![Satellites](docs/img/satellites.png)

Liste mit Suche und Filtern nach Betriebsart und Band, AZ/EL jetzt und nächster AOS für Ihren Locator; für den gewählten Satelliten Position, Doppler, nächste Überflüge und Sender mit Doppler-korrigiertem Downlink. *Bahnelemente und Sender aktualisieren* lädt CelesTrak-Elemente und SatNOGS-Sender.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Doppelklick auf einen Sender: der Empfänger geht mit Doppler und passendem Demodulator (FM, USB, LSB, CW) auf den Downlink. **Signal folgen** hält das stärkste Signal innerhalb ±6 kHz (FM) bzw. ±3 kHz (SSB/CW). Klick ins Spektrum zum Abstimmen, Mausrad für die Feinabstimmung.

### Rotor

![ROTATOR](docs/img/rotator.png)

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

![SSTV QSO](docs/img/sstv_qso.png)

RX von Soundkarte, Datei oder SDR (Martin, Scottie, Robot, PD; VIS bis 0 dB, auch ohne VIS), Galerie mit Telemetrie, TX über Soundkarte, Pluto oder HackRF in SSB; beim Senden wird die Zeile (SSTV) bzw. das Paket (SSDV) angezeigt.

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

CW-Dekoder und CW TX mit Pluto, HackRF oder LMX2595: während der Sendung wird der Text live angezeigt (gesendete Zeichen gelb, das aktuelle rot mit seinem Morsecode).

## Pd4Pdx verbessern: Feedback, Dienstgrade und Rangliste

**Werkzeuge → Feedback und Dienstgrade**: ein Modul bewerten, einen Fehler mit den Schritten melden oder einen Test auf Sendung beschreiben. Jedes Feedback bringt Punkte (1 Bewertung, 5 Kommentar oder Idee, 10 Fehler oder Test) und hebt den **Dienstgrad** von Recluta bis Generale, mit **10 Medaillen**. **Vorteile:** Sie erhalten Dienstgrade, Medaillen und eine **Urkunde** PNG/PDF mit Ihrem Rufzeichen; das Projekt bekommt echte Tests mit verschiedenen Geräten, Antennen und PCs und behebt Fehler schneller; alle sehen die [öffentliche Rangliste](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec) mit Urkunden und Medaillen zum Herunterladen. **Datenschutz:** nichts wird vor der Registrierung und SENDEN übertragen; in der Rangliste nur Rufzeichen und Punkte, und nur wenn Sie es wählen.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Installation

Windows 10/11: Installer `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (ohne Administratorrechte) oder zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` von *Releases* laden, entpacken, `Pd4Pdx_Desktop.bat` starten; Treiber mit `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Lizenz

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Siehe `LICENSE` und `THIRD_PARTY.md`. Nur für den Amateurfunk, im Rahmen Ihrer Lizenz.

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
