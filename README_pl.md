# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · Polski · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Krótkofalarska stacja DATV i wąskopasmowa na PC (**Windows 10/11 i Linux**) w stylu Pd4Pdx.

> 🎆 **Szczęśliwego Nowego Roku 2027 wszystkim krótkofalowcom i ich rodzinom!** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop **dopiero się narodził**: już działa, ale z Twoją pomocą może być znacznie lepszy. Użyj **Narzędzia → Opinie i stopnie**, aby zgłaszać błędy, pomysły i testy.

- **DATV TX** DVB-S / DVB-S2 z płytkami **ESP32-C3 / S3 / C5**, **ADALM-Pluto** lub **HackRF One**.
- **DATV RX** DVB-S2 z **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** lub **HackRF One** (widmo QO-100 WB, kliknij, aby dostroić).
- **Wąskie pasmo**: SSTV RX/TX, SSDV przez RTTY, dekoder CW, CW TX (LMX2595, Pluto, HackRF), obrazy HSmodem, **odbiornik SDR QO-100 NB** (SSB / CW).
- **Satelity**: przeloty i Doppler 60 satelitów, ich nadajniki (SatNOGS DB), **rotator** (Prosistel, Yaesu GS-232, SPID, Hamlib), **RX DSP MONITOR** śledzący sygnał, program **SSTV AUTO**.
- **Tryb pracy** (wiersz MODE): DATV QO-100, DATV TROPO (korespondent z lokatora, GOTO rotora, dziennik QSO wysyłany do Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: tylko jeden tryb naraz ma odbiornik, wyświetlacze, widmo i PTT.
- Interfejs w **12 językach** (Ustawienia → Język).

**Nowości 0.79-0.81**

- **STATION**: animowany schemat blokowy od SDR do anteny z mocami, EIRP, wzmocnieniem i ostrzeżeniami; 13 gotowych przykładów i własne modele. Przekaźniki koncentryczne A-B-C-D i **przyrządy pomiarowe** (watomierze, mierniki SWR, Bird 43, sztuczne obciążenia, analizator widma z sondami).
- **STATION CONTROL**: przełączniki antenowe z komendami szeregowymi, **antena dla każdego pasma**, przekaźniki bistabilne, schemat połączeń każdego przekaźnika.
- **Ruch rotora** (prędkość, kierunek, alarmy) także w ustawieniach ROTATOR.
- **Zrzuty ekranu** także z otwartymi menu: F12 okno, F10 menu, F9 wszystkie monitory, Shift+F12 każde okno. HF / VHF+ to teraz Shift+F9.

> ⚠ Moce, poziomy i SWR na schemacie to **szacunki z danych bloków**, a nie pomiary. Transwertery i czujniki mocy nie były jeszcze sprawdzone na prawdziwym sprzęcie.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Nowości 0.57-0.78**

- **Pasma HF, MF, LF i VLF**, pamięć każdego pasma, emisja **FT8 · FT4 · FT2** oraz **cyfrowa fonia** RADE z FreeDV.
- **PLUTO+ / LibreSDR w sieci**: odbiór 10 MS/s; nadawanie wyłączone, dopóki go nie włączysz.
- **ROTATOR** z trzema stronami: satelita, **stacja naziemna** (prawdziwy krajobraz, strefa Fresnela, profil terenu, QRZ.com) i ustawienia z presetami, Księżycem/Słońcem, wiatrem i zdalnym sterowaniem.
- **STATION CONTROL**: przekaźniki na portach szeregowych lub płytkach ESP32 / ESP8266, sekwencja TX, **transwertery** i konwertery z LO i p.cz.
- **Satelity**: 60 na liście, **powiadomienia o przelotach w telefonie**, status AMSAT, poziom **własnego sygnału** podczas nadawania.
- **Radiosondy**, mapa APRS ze śladami i trasami, FSK ID i redukcja szumu w SSTV.
- **Zestrojenie częstotliwości** między SDR, widmo całego odbieranego pasma, każde okno na dowolnym monitorze.

> ⚠ Sprawdzone dotąd **bez RF** lub tylko w symulacji: TX PLUTO+, przekaźniki i płytki PDX STATION, transwertery, FT2 i cyfrowa fonia w eterze. Pierwsza próba na sztucznym obciążeniu, i napisz, jak poszło.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Wersja **0.81.1** · Pełna dokumentacja jest w [README po angielsku](README.md).

## Satelity

![Satellites](docs/img/satellites.png)

Lista z wyszukiwaniem i filtrami trybu i pasma, AZ/EL teraz i najbliższy AOS dla Twojego lokatora; dla wybranego satelity pozycja, Doppler, najbliższe przeloty i nadajniki z downlinkiem skorygowanym o Doppler. *Aktualizuj elementy i nadajniki* pobiera elementy CelesTrak i nadajniki SatNOGS.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Dwuklik na nadajniku: odbiornik przechodzi na downlink z Dopplerem i właściwym demodulatorem (FM, USB, LSB, CW). **Śledź sygnał** trzyma najsilniejszy sygnał w oknie ±6 kHz (FM) lub ±3 kHz (SSB/CW). Kliknij widmo, aby przestroić, kółko do dostrajania.

### Rotator

![ROTATOR](docs/img/rotator.png)

Prosistel D (Wi-Fi lub USB, tylko azymut) lub Combi-Track (AZ + EL): GOTO, STOP i ŚLEDZENIE wybranego satelity, wstępne ustawienie na azymut AOS 5 minut wcześniej. Do sterownika trafiają tylko odczyty, GOTO i STOP.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Sam odbiera następnego satelitę SSTV (Doppler, rotator na życzenie), przechodzi do kolejnego, gdy nie słychać SSTV, i zapisuje obrazy w galerii.

## Odbiornik SDR QO-100 NB

![QO-100 NB](docs/img/nb_sdr.png)

Kliknięcie widma NB słucha w tym miejscu w USB, LSB, CW lub FM przez LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

![SSTV QSO](docs/img/sstv_qso.png)

RX z karty dźwiękowej, pliku lub SDR (Martin, Scottie, Robot, PD; VIS do 0 dB, także bez VIS), galeria z telemetrią, TX przez kartę dźwiękową, Pluto lub HackRF w SSB; podczas nadawania widać bieżącą linię (SSTV) lub pakiet (SSDV).

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

Dekoder CW i CW TX z Pluto, HackRF lub LMX2595: podczas nadawania tekst jest pokazywany na żywo (wysłane znaki na żółto, bieżący na czerwono z kodem Morse'a).

## Pomóż ulepszyć Pd4Pdx: opinie, stopnie i ranking

**Narzędzia → Opinie i stopnie**: oceń moduł, zgłoś błąd z krokami lub opisz test w eterze. Każda opinia daje punkty (1 ocena, 5 komentarz lub pomysł, 10 błąd lub test) i podnosi **stopień** od Recluta do Generale, z **10 medalami** do zdobycia. **Korzyści:** otrzymujesz stopnie, medale i **dyplom** PNG/PDF ze swoim znakiem; projekt dostaje prawdziwe testy na różnym sprzęcie, antenach i komputerach i szybciej poprawia błędy; wszyscy widzą [publiczny ranking](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), gdzie można pobrać dyplomy i medale. **Prywatność:** nic nie jest wysyłane przed rejestracją i WYŚLIJ; w rankingu tylko znak i punkty, i tylko jeśli tak wybierzesz.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Instalacja

Windows 10/11: instalator `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (bez uprawnień administratora) lub zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` z *Releases*, rozpakuj i uruchom `Pd4Pdx_Desktop.bat`; sterowniki przez `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licencja

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Zob. `LICENSE` i `THIRD_PARTY.md`. Tylko do użytku krótkofalarskiego, w granicach Twojej licencji.

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
