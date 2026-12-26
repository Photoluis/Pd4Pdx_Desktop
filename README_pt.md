# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · Português · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Estação de radioamador DATV e banda estreita para PC (**Windows 10/11 e Linux**) no estilo do Pd4Pdx (Portsdown 4 - IZ7PDX Edition).

- **DATV TX** DVB-S / DVB-S2 com placas **ESP32-C3 / S3 / C5**, **ADALM-Pluto** ou **HackRF One**.
- **DATV RX** DVB-S2 com **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** ou **HackRF One** (espetro QO-100 WB, clique para sintonizar).
- **Banda estreita**: SSTV RX/TX, SSDV sobre RTTY, descodificador CW, CW TX (LMX2595, Pluto, HackRF), imagens HSmodem, **recetor SDR QO-100 NB** (SSB / CW).
- **Satélites**: passagens e Doppler de 49 satélites, os seus transmissores (SatNOGS DB), **rotor** (Prosistel D, Combi-Track), **MONITOR SDR** que segue o sinal, programa **SSTV AUTO**.
- **Modo operativo** (linha MODO): DATV QO-100, DATV TROPO (correspondente a partir do locator, GOTO do rotor, registo de QSO enviado para Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: um só modo de cada vez possui recetor, mostradores, espectro e PTT.
- Interface em **12 idiomas** (Definições → Idioma).

Versão **0.34.0** · A documentação completa está no [README em inglês](README.md).

## Satélites

![Satellites](docs/img/satellites.png)

Lista com pesquisa e filtros por modo e banda, AZ/EL atuais e próximo AOS para o seu locator; para o satélite escolhido posição, Doppler, próximas passagens e transmissores com o downlink corrigido pelo Doppler. *Atualizar elementos e transmissores* descarrega os elementos CelesTrak e os transmissores SatNOGS.

### MONITOR SDR

![MONITOR SDR](docs/img/monitor_sdr.png)

Duplo clique num transmissor: o recetor vai para o downlink com o Doppler e o desmodulador certo (FM, USB, LSB, CW). **Seguir o sinal** mantém o sinal mais forte dentro de ±6 kHz (FM) ou ±3 kHz (SSB/CW). Clique no espetro para ressintonizar, roda para a sintonia fina.

### Rotor

Prosistel D (Wi-Fi ou USB, só azimute) ou Combi-Track (AZ + EL): GOTO, STOP e SEGUIMENTO do satélite escolhido, pré-posicionado no azimute do AOS 5 minutos antes. Ao controlador só vão leituras, GOTO e STOP.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Recebe sozinho o próximo satélite SSTV (Doppler, rotor se desejado), passa ao seguinte se não ouvir SSTV e guarda as imagens na galeria.

## Recetor SDR QO-100 NB

![QO-100 NB](docs/img/nb_sdr.png)

Um clique no espetro NB escuta aí em USB, LSB, CW ou FM através do LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

RX da placa de som, de um ficheiro ou de um SDR (Martin, Scottie, Robot, PD; VIS até 0 dB, também sem VIS), galeria com telemetria, TX pela placa de som, Pluto ou HackRF em SSB; durante o envio vê-se a linha (SSTV) ou o pacote (SSDV) no ar.

## CW

![CW TX](docs/img/cw_tx.png)

Descodificador CW e CW TX com Pluto, HackRF ou LMX2595: durante a transmissão o texto aparece ao vivo (caracteres enviados a amarelo, o atual a vermelho com o seu Morse).

## Instalação

Windows 10/11: instalador `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sem direitos de administrador) ou zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` de *Releases*, extraia e execute `Pd4Pdx_Desktop.bat`; controladores com `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licença

Baseado no **ESP32-DATV v0.1.1 de SP8ESA** (PolyForm Noncommercial 1.0.0, Required Notice: Copyright (c) 2026 SP8ESA, ver `LICENSE`); os componentes de terceiros mantêm as suas licenças (ver o README em inglês). Apenas para uso de radioamador, dentro da sua licença.
