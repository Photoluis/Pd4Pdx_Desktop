# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · [Português](README_pt.md) · [Nederlands](README_nl.md) · Polski · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Krótkofalarska stacja DATV i wąskopasmowa na PC (**Windows 10/11 i Linux**) w stylu Pd4Pdx.

> 🐣 Pd4Pdx Desktop **dopiero się narodził**: już działa, ale z Twoją pomocą może być znacznie lepszy. Użyj **Narzędzia → Opinie i stopnie**, aby zgłaszać błędy, pomysły i testy.

- **DATV TX** DVB-S / DVB-S2 z płytkami **ESP32-C3 / S3 / C5**, **ADALM-Pluto** lub **HackRF One**.
- **DATV RX** DVB-S2 z **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** lub **HackRF One** (widmo QO-100 WB, kliknij, aby dostroić).
- **Wąskie pasmo**: SSTV RX/TX, SSDV przez RTTY, dekoder CW, CW TX (LMX2595, Pluto, HackRF), obrazy HSmodem, **odbiornik SDR QO-100 NB** (SSB / CW).
- **Satelity**: przeloty i Doppler 49 satelitów, ich nadajniki (SatNOGS DB), **rotator** (Prosistel D, Combi-Track), **RX DSP MONITOR** śledzący sygnał, program **SSTV AUTO**.
- **Tryb pracy** (wiersz MODE): DATV QO-100, DATV TROPO (korespondent z lokatora, GOTO rotora, dziennik QSO wysyłany do Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: tylko jeden tryb naraz ma odbiornik, wyświetlacze, widmo i PTT.
- Interfejs w **12 językach** (Ustawienia → Język).

**Nowości 0.54-0.56**: DVB-S2 na wszystkich pasmach naziemnych od 4 m do 3 cm (3 cm także na **3. harmonicznej** z Pluto/HackRF: wymagany filtr pasmowy), monitory TX PROGRAM i RX obok siebie, ON AIR z wygaszaniem, **redukcja szumu** NR 1/2/3 w RX DSP MONITOR, rozmiar tekstu dla każdego okna (Ctrl +/-/0), **QSO SSTV** (znak odczytany z odebranego obrazu, CQ / odpowiedź z miniaturą / TNX QSO 73) i galeria **kodów QR**, ostrzeżenie „LNB wyłączony?”, widmo BATC zawsze włączone w WB, Pluto 4,8 MS/s przez USB, poprawiony S-metr przy sygnałach ciągłych.

Wersja **0.56.3** · Pełna dokumentacja jest w [README po angielsku](README.md).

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
