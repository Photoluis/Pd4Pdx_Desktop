# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · Nederlands · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Zendamateurstation voor DATV en smalband op de pc (**Windows 10/11 en Linux**) in de stijl van Pd4Pdx.

> 🎆 **Gelukkig nieuwjaar 2027 aan alle zendamateurs en hun families!** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop is **net geboren**: het werkt al, maar kan met jouw hulp nog veel beter worden. Gebruik **Extra → Feedback en rangen** voor fouten, ideeën en tests.

- **DATV TX** DVB-S / DVB-S2 met **ESP32-C3 / S3 / C5**-borden, **ADALM-Pluto** of **HackRF One**.
- **DATV RX** DVB-S2 met **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** of **HackRF One** (QO-100 WB-spectrum, klik om af te stemmen).
- **Smalband**: SSTV RX/TX, SSDV via RTTY, CW-decoder, CW TX (LMX2595, Pluto, HackRF), HSmodem-beelden, **QO-100 NB SDR-ontvanger** (SSB / CW).
- **Satellieten**: overgangen en Doppler van 60 satellieten, hun zenders (SatNOGS DB), **rotor** (Prosistel, Yaesu GS-232, SPID, Hamlib), **RX DSP MONITOR** die het signaal volgt, programma **SSTV AUTO**.
- **Werkmodus** (MODE-rij): DATV QO-100, DATV TROPO (tegenstation uit de locator, rotor-GOTO, QSO-log naar Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, telefonie: steeds één modus bezit ontvanger, displays, spectrum en PTT.
- Interface in **12 talen** (Instellingen → Taal).

**Nieuw in 0.79-0.81**

- **STATION**: geanimeerd blokschema van de SDR tot de antenne, met vermogens, EIRP, versterking en waarschuwingen; 13 kant-en-klare voorbeelden en eigen modellen. Coaxrelais A-B-C-D en **meetinstrumenten** (wattmeters, SWR-meters, Bird 43, dummyloads, spectrumanalyser met probes).
- **STATION CONTROL**: antenneschakelaars met seriële commando's, **antenne per band**, bistabiele relais, aansluitschema van elk relais.
- **Rotorbeweging** (snelheid, richting, alarmen) ook in de ROTATOR-instellingen.
- **Schermafbeeldingen** ook met open menu's: F12 venster, F10 menu, F9 alle monitoren, Shift+F12 elk venster. HF / VHF+ is nu Shift+F9.

> ⚠ Vermogens, niveaus en SWR in het schema zijn **schattingen uit de gegevens van de blokken**, geen metingen. Transverters en vermogenssensoren nog niet op echte apparatuur getest.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Nieuw in 0.57-0.78**

- **HF-, MF-, LF- en VLF-banden**, geheugen per band, mode **FT8 · FT4 · FT2** en **digitale spraak** (RADE van FreeDV).
- **PLUTO+ / LibreSDR via het netwerk**: ontvangst met 10 MS/s; zenden staat uit tot u het inschakelt.
- **ROTATOR** met drie pagina's: satelliet, **grondstation** (echt landschap, fresnelzone, terreinprofiel, QRZ.com) en instellingen met presets, maan/zon, wind en afstandsbediening.
- **STATION CONTROL**: relais op seriële poorten of ESP32- / ESP8266-borden, zendvolgorde, **transverters** en converters met LO en MF.
- **Satellieten**: 60 in de lijst, **meldingen van overgangen op de telefoon**, AMSAT-status, niveau van het **eigen signaal** tijdens het zenden.
- **Radiosondes**, APRS-kaart met sporen en paden, FSK ID en ruisonderdrukking in SSTV.
- **Frequenties gelijkzetten** tussen de SDR's, spectrum van de hele ontvangen band, elk venster op elke monitor.

> ⚠ Tot nu toe **zonder RF** of alleen gesimuleerd getest: TX van de PLUTO+, relais en PDX STATION-borden, transverters, FT2 en digitale spraak in de lucht. Eerste proef op een dummyload, en laat het ons weten.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Versie **0.81.1** · De volledige documentatie staat in de [Engelse README](README.md).

## Satellieten

![Satellites](docs/img/satellites.png)

Lijst met zoeken en filters op modus en band, AZ/EL nu en volgende AOS voor uw locator; voor de gekozen satelliet positie, Doppler, volgende overgangen en zenders met de voor Doppler gecorrigeerde downlink. *Elementen en zenders bijwerken* haalt CelesTrak-elementen en SatNOGS-zenders op.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Dubbelklik op een zender: de ontvanger gaat naar de downlink met Doppler en de juiste demodulator (FM, USB, LSB, CW). **Signaal volgen** houdt het sterkste signaal binnen ±6 kHz (FM) of ±3 kHz (SSB/CW). Klik in het spectrum om af te stemmen, scrollwiel voor fijnafstemming.

### Rotor

![ROTATOR](docs/img/rotator.png)

Prosistel D (wifi of USB, alleen azimut) of Combi-Track (AZ + EL): GOTO, STOP en VOLGEN van de gekozen satelliet, 5 minuten vooraf op het AOS-azimut gezet. Naar de controller gaan alleen uitlezingen, GOTO en STOP.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Ontvangt zelf de volgende SSTV-satelliet (Doppler, rotor indien gewenst), gaat naar de volgende als er geen SSTV klinkt en zet de beelden in de galerij.

## QO-100 NB SDR-ontvanger

![QO-100 NB](docs/img/nb_sdr.png)

Een klik in het NB-spectrum luistert daar in USB, LSB, CW of FM via de LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

![SSTV QSO](docs/img/sstv_qso.png)

RX van geluidskaart, bestand of SDR (Martin, Scottie, Robot, PD; VIS tot 0 dB, ook zonder VIS), galerij met telemetrie, TX via geluidskaart, Pluto of HackRF in SSB; tijdens het zenden ziet u de lijn (SSTV) of het pakket (SSDV) in de lucht.

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

CW-decoder en CW TX met Pluto, HackRF of LMX2595: tijdens het zenden wordt de tekst live getoond (verzonden tekens geel, het huidige rood met zijn morse).

## Help Pd4Pdx verbeteren: feedback, rangen en ranglijst

**Extra → Feedback en rangen**: beoordeel een module, meld een fout met de stappen of beschrijf een test in de lucht. Elke feedback levert punten op (1 beoordeling, 5 opmerking of idee, 10 fout of test) en verhoogt de **rang** van Recluta tot Generale, met **10 medailles**. **Voordelen:** u krijgt rangen, medailles en een **oorkonde** PNG/PDF met uw roepnaam; het project krijgt echte tests met verschillende apparatuur, antennes en pc's en lost fouten sneller op; iedereen ziet de [openbare ranglijst](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec) met oorkondes en medailles om te downloaden. **Privacy:** er gaat niets weg vóór registratie en VERZENDEN; in de ranglijst alleen roepnaam en punten, en alleen als u dat kiest.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Installatie

Windows 10/11: installatieprogramma `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (zonder beheerdersrechten) of zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` via *Releases*, pak uit en start `Pd4Pdx_Desktop.bat`; stuurprogramma's met `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licentie

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Zie `LICENSE` en `THIRD_PARTY.md`. Alleen voor zendamateurgebruik, binnen uw vergunning.

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
