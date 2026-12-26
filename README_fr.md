# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · Français · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Station radioamateur DATV et bande étroite pour PC (**Windows 10/11 et Linux**) dans le style de Pd4Pdx (Portsdown 4 - IZ7PDX Edition).

- **DATV TX** DVB-S / DVB-S2 avec cartes **ESP32-C3 / S3 / C5**, **ADALM-Pluto** ou **HackRF One**.
- **DATV RX** DVB-S2 avec **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** ou **HackRF One** (spectre QO-100 WB, clic pour accorder).
- **Bande étroite** : SSTV RX/TX, SSDV sur RTTY, décodeur CW, CW TX (LMX2595, Pluto, HackRF), images HSmodem, **récepteur SDR QO-100 NB** (SSB / CW).
- **Satellites** : passages et Doppler de 49 satellites, leurs émetteurs (SatNOGS DB), **rotator** (Prosistel D, Combi-Track), **MONITOR SDR** qui suit le signal, programme **SSTV AUTO**.
- **Mode opératoire** (ligne MODE) : DATV QO-100, DATV TROPO (correspondant d'après le locator, GOTO du rotator, journal des QSO envoyé à Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, phonie : un seul mode à la fois possède récepteur, afficheurs, spectre et PTT.
- Interface en **12 langues** (Paramètres → Langue).

Version **0.34.0** · La documentation complète est dans le [README en anglais](README.md).

## Satellites

![Satellites](docs/img/satellites.png)

Liste avec recherche et filtres par mode et bande, AZ/EL actuels et prochain AOS pour votre locator ; pour le satellite choisi : position, Doppler, prochains passages et émetteurs avec la descente corrigée du Doppler. *Mettre à jour éléments et émetteurs* télécharge les éléments CelesTrak et les émetteurs SatNOGS.

### MONITOR SDR

![MONITOR SDR](docs/img/monitor_sdr.png)

Double clic sur un émetteur : le récepteur se place sur la descente avec le Doppler et le bon démodulateur (FM, USB, LSB, CW). **Suivre le signal** garde le signal le plus fort dans ±6 kHz (FM) ou ±3 kHz (SSB/CW). Clic sur le spectre pour réaccorder, molette pour l'accord fin.

### Rotator

Prosistel D (Wi-Fi ou USB, azimut seul) ou Combi-Track (AZ + EL) : GOTO, STOP et SUIVI du satellite choisi, prépositionné sur l'azimut de l'AOS 5 minutes avant. Seules des lectures, GOTO et STOP sont envoyés au contrôleur.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Reçoit tout seul le prochain satellite SSTV (Doppler, rotator si souhaité), passe au suivant sans SSTV et range les images dans la galerie.

## Récepteur SDR QO-100 NB

![QO-100 NB](docs/img/nb_sdr.png)

Un clic sur le spectre NB écoute à cet endroit en USB, LSB, CW ou FM via le LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

RX depuis la carte son, un fichier ou un SDR (Martin, Scottie, Robot, PD ; VIS jusqu'à 0 dB, aussi sans VIS), galerie avec télémesure, TX vers la carte son, la Pluto ou la HackRF en SSB ; pendant l'envoi la ligne (SSTV) ou le paquet (SSDV) en cours est affiché.

## CW

![CW TX](docs/img/cw_tx.png)

Décodeur CW et CW TX avec Pluto, HackRF ou LMX2595 : pendant l'émission le texte s'affiche en direct (caractères envoyés en jaune, celui en cours en rouge avec son Morse).

## Installation

Windows 10/11 : installateur `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sans droits d'administrateur) ou zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` depuis *Releases*, extrayez-le et lancez `Pd4Pdx_Desktop.bat` ; pilotes avec `Installa_driver.bat`. Linux : `bash install_linux.sh`.

## Licence

Basé sur **ESP32-DATV v0.1.1 de SP8ESA** (PolyForm Noncommercial 1.0.0, Required Notice: Copyright (c) 2026 SP8ESA, voir `LICENSE`) ; les composants tiers gardent leurs licences (voir le README anglais). Usage radioamateur uniquement, dans les limites de votre licence.
