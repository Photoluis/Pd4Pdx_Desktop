# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · Čeština · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Radioamatérská stanice DATV a úzkopásmových provozů pro PC (**Windows 10/11 a Linux**) ve stylu Pd4Pdx.

> 🎆 **Šťastný nový rok 2027 všem radioamatérům a jejich rodinám!** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop **se právě narodil**: už funguje, ale s vaší pomocí se může hodně zlepšit. Chyby, nápady a zkoušky hlaste přes **Nástroje → Zpětná vazba a hodnosti**.

- **DATV TX** DVB-S / DVB-S2 s deskami **ESP32-C3 / S3 / C5**, **ADALM-Pluto** nebo **HackRF One**.
- **DATV RX** DVB-S2 s **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** nebo **HackRF One** (spektrum QO-100 WB, kliknutím naladíte).
- **Úzké pásmo**: SSTV RX/TX, SSDV přes RTTY, dekodér CW, CW TX (LMX2595, Pluto, HackRF), obrázky HSmodem, **přijímač SDR QO-100 NB** (SSB / CW).
- **Družice**: přelety a Doppler 60 družic, jejich vysílače (SatNOGS DB), **rotátor** (Prosistel, Yaesu GS-232, SPID, Hamlib), **RX DSP MONITOR** sledující signál, program **SSTV AUTO**.
- **Provozní režim** (řádek MODE): DATV QO-100, DATV TROPO (protistanice z lokátoru, GOTO rotátoru, deník QSO odesílaný do Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fone: vždy jen jeden režim vlastní přijímač, displeje, spektrum a PTT.
- Rozhraní ve **12 jazycích** (Nastavení → Jazyk).

**Novinky 0.79-0.81**

- **STATION**: animované blokové schéma od SDR k anténě s výkony, EIRP, ziskem a varováními; 13 hotových příkladů a vlastní modely. Koaxiální relé A-B-C-D a **měřicí přístroje** (wattmetry, měřiče PSV, Bird 43, umělé zátěže, spektrální analyzátor se sondami).
- **STATION CONTROL**: anténní přepínače se sériovými příkazy, **anténa pro každé pásmo**, bistabilní relé, schéma zapojení každého relé.
- **Pohyb rotátoru** (rychlost, směr, alarmy) také v nastavení ROTATOR.
- **Snímky obrazovky** i s otevřenými nabídkami: F12 okno, F10 nabídka, F9 všechny monitory, Shift+F12 každé okno. HF / VHF+ je nyní Shift+F9.

> ⚠ Výkony, úrovně a PSV ve schématu jsou **odhady z údajů bloků**, ne měření. Transvertory a snímače výkonu zatím nebyly vyzkoušeny na skutečných zařízeních.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novinky 0.57-0.78**

- **Pásma HF, MF, LF a VLF**, paměť každého pásma, provoz **FT8 · FT4 · FT2** a **digitální hlas** RADE z FreeDV.
- **PLUTO+ / LibreSDR po síti**: příjem 10 MS/s; vysílání vypnuté, dokud ho nepovolíte.
- **ROTATOR** se třemi stránkami: družice, **pozemní stanice** (skutečná krajina, Fresnelova zóna, profil terénu, QRZ.com) a nastavení s předvolbami, Měsícem/Sluncem, větrem a dálkovým ovládáním.
- **STATION CONTROL**: relé na sériových portech nebo deskách ESP32 / ESP8266, sekvence TX, **transvertory** a konvertory s LO a MF.
- **Družice**: 60 v seznamu, **upozornění na přelety v telefonu**, stav AMSAT, úroveň **vlastního signálu** při vysílání.
- **Radiosondy**, mapa APRS se stopami a cestami, FSK ID a potlačení šumu v SSTV.
- **Sladění kmitočtů** mezi SDR, spektrum celého přijímaného pásma, každé okno na libovolném monitoru.

> ⚠ Zatím vyzkoušeno **bez RF** nebo jen v simulaci: TX PLUTO+, relé a desky PDX STATION, transvertory, FT2 a digitální hlas na pásmu. První zkoušku dělejte do umělé zátěže a dejte nám vědět.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Verze **0.81.1** · Úplná dokumentace je v [anglickém README](README.md).

## Družice

![Satellites](docs/img/satellites.png)

Seznam s hledáním a filtry podle provozu a pásma, AZ/EL nyní a další AOS pro váš lokátor; pro zvolenou družici poloha, Doppler, další přelety a vysílače s downlinkem opraveným o Doppler. *Aktualizovat elementy a vysílače* stáhne elementy CelesTrak a vysílače SatNOGS.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Dvojklik na vysílač: přijímač se naladí na downlink s Dopplerem a správným demodulátorem (FM, USB, LSB, CW). **Sledovat signál** drží nejsilnější signál v okně ±6 kHz (FM) nebo ±3 kHz (SSB/CW). Kliknutím do spektra přeladíte, kolečkem jemně dolaďujete.

### Rotátor

![ROTATOR](docs/img/rotator.png)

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

![SSTV QSO](docs/img/sstv_qso.png)

RX ze zvukové karty, souboru nebo SDR (Martin, Scottie, Robot, PD; VIS do 0 dB, i bez VIS), galerie s telemetrií, TX zvukovou kartou, Pluto nebo HackRF v SSB; při vysílání se zobrazuje aktuální řádek (SSTV) nebo paket (SSDV).

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

Dekodér CW a CW TX s Pluto, HackRF nebo LMX2595: během vysílání se text zobrazuje živě (odeslané znaky žlutě, aktuální červeně s Morseovým kódem).

## Pomozte zlepšit Pd4Pdx: zpětná vazba, hodnosti a žebříček

**Nástroje → Zpětná vazba a hodnosti**: ohodnoťte modul, nahlaste chybu s postupem nebo popište zkoušku na pásmu. Každá zpětná vazba dává body (1 hodnocení, 5 komentář nebo nápad, 10 chyba nebo zkouška) a zvyšuje **hodnost** od Recluta po Generale, s **10 medailemi**. **Výhody:** získáte hodnosti, medaile a **diplom** PNG/PDF se svou značkou; projekt dostane skutečné zkoušky s různými zařízeními, anténami a PC a opraví chyby dříve; všichni vidí [veřejný žebříček](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), kde lze stáhnout diplomy a medaile. **Soukromí:** nic se neodešle před registrací a ODESLAT; v žebříčku jen značka a body, a jen pokud si to zvolíte.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Instalace

Windows 10/11: instalátor `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (bez práv správce) nebo zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` z *Releases*, rozbalte a spusťte `Pd4Pdx_Desktop.bat`; ovladače přes `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licence

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Viz `LICENSE` a `THIRD_PARTY.md`. Pouze pro radioamatérský provoz v mezích vaší licence.

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
