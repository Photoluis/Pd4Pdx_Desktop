# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · Italiano · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Stazione DATV e banda stretta radioamatoriale per il PC (**Windows 10/11 e Linux**) nello stile di Pd4Pdx.

> 🎆 **Buon anno 2027 a tutti i radioamatori e alle loro famiglie!** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop è **appena nato**: funziona già, ma può migliorare molto con il tuo aiuto. Usa **Strumenti → Feedback e gradi** per segnalare errori, idee e collaudi.

- **DATV TX** DVB-S / DVB-S2 con schede **ESP32-C3 / S3 / C5**, **ADALM-Pluto** o **HackRF One**.
- **DATV RX** DVB-S2 con **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** o **HackRF One** (spettro QO-100 WB, clic per sintonizzare).
- **Banda stretta**: SSTV RX/TX, SSDV su RTTY, decoder CW, CW TX (LMX2595, Pluto, HackRF), immagini HSmodem, **ricevitore SDR QO-100 NB** (SSB / CW).
- **Satelliti**: passaggi e Doppler di 60 satelliti, i loro trasmettitori (SatNOGS DB), **rotore** (Prosistel, Yaesu GS-232, SPID, Hamlib), **RX DSP MONITOR** che segue il segnale, programma **SSTV AUTO**.
- **Modalità operativa** (riga MODO): DATV QO-100, DATV TROPO (corrispondente dal locatore, GOTO del rotore, registro QSO inviato a Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: un solo modo alla volta possiede ricevitore, display, spettro e PTT.
- Interfaccia in **12 lingue** (Impostazioni → Lingua).

**Novità 0.79-0.81**

- **STATION**: schema a blocchi animato dall'SDR all'antenna, con potenze, EIRP, guadagno e avvisi; 13 esempi pronti e modelli tuoi. Relè coassiali A-B-C-D e **strumenti di misura** (wattmetri, rosmetri, Bird 43, carichi fittizi, analizzatore di spettro con sonde).
- **STATION CONTROL**: commutatori d'antenna con comandi seriali, **antenna di ogni banda**, relè bistabili, schema dei collegamenti di ogni relè.
- **Moto del rotore** (velocità, verso, allarmi) anche nelle impostazioni del ROTATOR.
- **Schermate** anche con i menu aperti: F12 finestra, F10 menu, F9 tutti i monitor, Maiusc+F12 ogni finestra. HF / VHF+ è ora Maiusc+F9.

> ⚠ Potenze, livelli e SWR dello schema sono **stime dai dati dei blocchi**, non misure. Transverter e sensori di potenza non ancora provati su apparati veri.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novità 0.57-0.78**

- **Bande HF, MF, LF e VLF**, memoria di ogni banda, modo **FT8 · FT4 · FT2** e **voce digitale** RADE di FreeDV.
- **PLUTO+ / LibreSDR in rete**: ricezione a 10 MS/s; trasmissione spenta finché non la abiliti.
- **ROTATOR** in tre pagine: satellite, **stazione a terra** (paesaggio reale, zona di Fresnel, profilo del terreno, QRZ.com) e impostazioni con preset, Luna/Sole, vento e controllo remoto.
- **STATION CONTROL**: relè su porte seriali o su schede ESP32 / ESP8266, sequenza di TX, **transverter** e convertitori con LO e IF.
- **Satelliti**: 60 in elenco, **avvisi dei passaggi sul telefono**, stato AMSAT, livello del **proprio segnale** mentre trasmetti.
- **Radiosonde**, mappa APRS con tracce e percorsi, FSK ID e riduzione del rumore in SSTV.
- **Allineamento delle frequenze** fra gli SDR, spettro di tutta la banda ricevuta, ogni finestra su qualsiasi monitor.

> ⚠ Provati finora **senza RF** o solo in simulazione: TX del PLUTO+, relè e schede PDX STATION, transverter, FT2 e voce digitale in aria. Prima prova su carico fittizio, e raccontaci com'è andata.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Versione **0.81.1** · La documentazione completa è nel [README in inglese](README.md).

## Satelliti

![Satellites](docs/img/satellites.png)

Elenco con ricerca e filtri per modo e banda, AZ/EL ora e prossimo AOS per il tuo locatore; per il satellite scelto posizione, Doppler, prossimi passaggi e trasmettitori con il downlink corretto dal Doppler. *Aggiorna elementi e trasmettitori* scarica gli elementi CelesTrak e i trasmettitori SatNOGS.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Doppio clic su un trasmettitore: il ricevitore va sul downlink con il Doppler e il demodulatore giusto (FM, USB, LSB, CW). **Segui il segnale** tiene il segnale più forte entro ±6 kHz (FM) o ±3 kHz (SSB/CW). Clic sullo spettro per risintonizzare, rotella per la sintonia fine.

### Rotore

![ROTATOR](docs/img/rotator.png)

Prosistel D (Wi-Fi o USB, solo azimut) o Combi-Track (AZ + EL): GOTO, STOP e TRACKING del satellite scelto, con preposizionamento sull'azimut dell'AOS 5 minuti prima. Al controller vanno solo letture, GOTO e STOP.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Riceve da solo il prossimo satellite SSTV (Doppler, rotore se voluto), passa al seguente se non sente SSTV e mette le immagini nella galleria.

## Ricevitore SDR QO-100 NB

![QO-100 NB](docs/img/nb_sdr.png)

Un clic sullo spettro NB ascolta lì in USB, LSB, CW o FM attraverso l'LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

![SSTV QSO](docs/img/sstv_qso.png)

RX dalla scheda audio, da file o da un SDR (Martin, Scottie, Robot, PD; VIS fino a 0 dB, anche senza VIS), galleria con telemetria, TX su scheda audio, Pluto o HackRF in SSB; durante l'invio si vede la riga (SSTV) o il pacchetto (SSDV) in aria.

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

Decoder CW e CW TX con Pluto, HackRF o LMX2595: durante la trasmissione il testo è mostrato dal vivo (caratteri inviati in giallo, quello in aria in rosso con il suo Morse).

## Aiuta a migliorare Pd4Pdx: feedback, gradi e classifica

**Strumenti → Feedback e gradi**: valuta un modulo, segnala un errore con i passi o racconta un collaudo in aria. Ogni feedback vale punti (1 valutazione, 5 commento o idea, 10 errore o collaudo) e fa salire di **grado** da Recluta a Generale, con **10 medaglie** da conquistare. **Vantaggi:** tu ottieni gradi, medaglie e una **pergamena** PNG/PDF col tuo nominativo; il progetto riceve prove vere su apparati, antenne e PC diversi e corregge prima gli errori; tutti vedono la [classifica pubblica](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), dove si scaricano pergamene e medaglie. **Privacy:** nulla parte prima della registrazione e del tasto INVIA; in classifica solo nominativo e punti, e solo se lo scegli.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Installazione

Windows 10/11: installatore `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (senza diritti di amministratore) oppure zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` dalla pagina *Releases*, estrailo e avvia `Pd4Pdx_Desktop.bat`; i driver con `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licenza

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Vedi `LICENSE` e `THIRD_PARTY.md`. Solo uso radioamatoriale, nei limiti della propria licenza.

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
