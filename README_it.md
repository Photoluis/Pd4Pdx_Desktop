# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · Italiano · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Stazione DATV e banda stretta radioamatoriale per il PC (**Windows 10/11 e Linux**) nello stile di Pd4Pdx.

> 🐣 Pd4Pdx Desktop è **appena nato**: funziona già, ma può migliorare molto con il tuo aiuto. Usa **Strumenti → Feedback e gradi** per segnalare errori, idee e collaudi.

- **DATV TX** DVB-S / DVB-S2 con schede **ESP32-C3 / S3 / C5**, **ADALM-Pluto** o **HackRF One**.
- **DATV RX** DVB-S2 con **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** o **HackRF One** (spettro QO-100 WB, clic per sintonizzare).
- **Banda stretta**: SSTV RX/TX, SSDV su RTTY, decoder CW, CW TX (LMX2595, Pluto, HackRF), immagini HSmodem, **ricevitore SDR QO-100 NB** (SSB / CW).
- **Satelliti**: passaggi e Doppler di 49 satelliti, i loro trasmettitori (SatNOGS DB), **rotore** (Prosistel D, Combi-Track), **RX DSP MONITOR** che segue il segnale, programma **SSTV AUTO**.
- **Modalità operativa** (riga MODO): DATV QO-100, DATV TROPO (corrispondente dal locatore, GOTO del rotore, registro QSO inviato a Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: un solo modo alla volta possiede ricevitore, display, spettro e PTT.
- Interfaccia in **12 lingue** (Impostazioni → Lingua).

**Novità 0.54-0.56**: DVB-S2 su tutte le bande terrestri da 4 m a 3 cm (3 cm anche in **3a armonica** con Pluto/HackRF: serve un filtro passa banda), monitor TX PROGRAM e RX affiancati, ON AIR a dissolvenza, **riduzione del rumore** NR 1/2/3 nel RX DSP MONITOR, dimensione del testo di ogni finestra (Ctrl +/-/0), **QSO SSTV** (nominativo letto dall'immagine ricevuta, CQ / risposta con miniatura / TNX QSO 73) e galleria di **QR code**, avviso «LNB spento?», spettro BATC sempre acceso nel WB, Pluto a 4,8 MS/s con il collegamento USB, S-meter corretto sui segnali continui.

Versione **0.56.3** · La documentazione completa è nel [README in inglese](README.md).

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
