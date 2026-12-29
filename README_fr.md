# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · Français · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Station radioamateur DATV et bande étroite pour PC (**Windows 10/11 et Linux**) dans le style de Pd4Pdx.

> 🐣 Pd4Pdx Desktop **vient de naître** : il fonctionne déjà, mais peut beaucoup s'améliorer avec votre aide. Utilisez **Outils → Feedback et grades** pour signaler erreurs, idées et essais.

- **DATV TX** DVB-S / DVB-S2 avec cartes **ESP32-C3 / S3 / C5**, **ADALM-Pluto** ou **HackRF One**.
- **DATV RX** DVB-S2 avec **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** ou **HackRF One** (spectre QO-100 WB, clic pour accorder).
- **Bande étroite** : SSTV RX/TX, SSDV sur RTTY, décodeur CW, CW TX (LMX2595, Pluto, HackRF), images HSmodem, **récepteur SDR QO-100 NB** (SSB / CW).
- **Satellites** : passages et Doppler de 49 satellites, leurs émetteurs (SatNOGS DB), **rotator** (Prosistel D, Combi-Track), **RX DSP MONITOR** qui suit le signal, programme **SSTV AUTO**.
- **Mode opératoire** (ligne MODE) : DATV QO-100, DATV TROPO (correspondant d'après le locator, GOTO du rotator, journal des QSO envoyé à Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, phonie : un seul mode à la fois possède récepteur, afficheurs, spectre et PTT.
- Interface en **12 langues** (Paramètres → Langue).

**Nouveautés 0.54-0.56** : DVB-S2 sur toutes les bandes terrestres de 4 m à 3 cm (3 cm aussi en **3e harmonique** avec Pluto/HackRF : filtre passe-bande obligatoire), moniteurs TX PROGRAM et RX côte à côte, ON AIR en fondu, **réduction de bruit** NR 1/2/3 dans le RX DSP MONITOR, taille du texte par fenêtre (Ctrl +/-/0), **QSO SSTV** (indicatif lu dans l'image reçue, CQ / réponse avec vignette / TNX QSO 73) et galerie de **QR codes**, alerte « LNB éteint ? », spectre BATC toujours actif en WB, Pluto à 4,8 MS/s en USB, S-mètre corrigé sur les signaux continus.

Version **0.56.3** · La documentation complète est dans le [README en anglais](README.md).

## Satellites

![Satellites](docs/img/satellites.png)

Liste avec recherche et filtres par mode et bande, AZ/EL actuels et prochain AOS pour votre locator ; pour le satellite choisi : position, Doppler, prochains passages et émetteurs avec la descente corrigée du Doppler. *Mettre à jour éléments et émetteurs* télécharge les éléments CelesTrak et les émetteurs SatNOGS.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Double clic sur un émetteur : le récepteur se place sur la descente avec le Doppler et le bon démodulateur (FM, USB, LSB, CW). **Suivre le signal** garde le signal le plus fort dans ±6 kHz (FM) ou ±3 kHz (SSB/CW). Clic sur le spectre pour réaccorder, molette pour l'accord fin.

### Rotator

![ROTATOR](docs/img/rotator.png)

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

![SSTV QSO](docs/img/sstv_qso.png)

RX depuis la carte son, un fichier ou un SDR (Martin, Scottie, Robot, PD ; VIS jusqu'à 0 dB, aussi sans VIS), galerie avec télémesure, TX vers la carte son, la Pluto ou la HackRF en SSB ; pendant l'envoi la ligne (SSTV) ou le paquet (SSDV) en cours est affiché.

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

Décodeur CW et CW TX avec Pluto, HackRF ou LMX2595 : pendant l'émission le texte s'affiche en direct (caractères envoyés en jaune, celui en cours en rouge avec son Morse).

## Aidez à améliorer Pd4Pdx : retours, grades et classement

**Outils → Retours et grades** : notez un module, signalez une erreur avec les étapes ou décrivez un essai en l'air. Chaque retour vaut des points (1 note, 5 commentaire ou idée, 10 erreur ou essai) et fait monter en **grade** de Recluta à Generale, avec **10 médailles** à gagner. **Avantages :** vous obtenez grades, médailles et un **parchemin** PNG/PDF à votre indicatif ; le projet reçoit de vrais essais sur des appareils, antennes et PC différents et corrige plus vite ; tout le monde voit le [classement public](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), où l'on télécharge parchemins et médailles. **Confidentialité :** rien ne part avant l'inscription et ENVOYER ; au classement seulement indicatif et points, et seulement si vous le choisissez.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Installation

Windows 10/11 : installateur `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sans droits d'administrateur) ou zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` depuis *Releases*, extrayez-le et lancez `Pd4Pdx_Desktop.bat` ; pilotes avec `Installa_driver.bat`. Linux : `bash install_linux.sh`.

## Licence

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Voir `LICENSE` et `THIRD_PARTY.md`. Usage radioamateur uniquement, dans les limites de votre licence.
