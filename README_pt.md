# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · [Español](README_es.md) · Português · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Estação de radioamador DATV e banda estreita para PC (**Windows 10/11 e Linux**) no estilo do Pd4Pdx.

> 🎆 **Feliz ano de 2027 a todos os radioamadores e às suas famílias!** 73 de IZ7PDX

> 🐣 O Pd4Pdx Desktop **acabou de nascer**: já funciona, mas pode melhorar muito com a sua ajuda. Use **Ferramentas → Feedback e postos** para relatar erros, ideias e testes.

- **DATV TX** DVB-S / DVB-S2 com placas **ESP32-C3 / S3 / C5**, **ADALM-Pluto** ou **HackRF One**.
- **DATV RX** DVB-S2 com **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** ou **HackRF One** (espetro QO-100 WB, clique para sintonizar).
- **Banda estreita**: SSTV RX/TX, SSDV sobre RTTY, descodificador CW, CW TX (LMX2595, Pluto, HackRF), imagens HSmodem, **recetor SDR QO-100 NB** (SSB / CW).
- **Satélites**: passagens e Doppler de 60 satélites, os seus transmissores (SatNOGS DB), **rotor** (Prosistel, Yaesu GS-232, SPID, Hamlib), **RX DSP MONITOR** que segue o sinal, programa **SSTV AUTO**.
- **Modo operativo** (linha MODO): DATV QO-100, DATV TROPO (correspondente a partir do locator, GOTO do rotor, registo de QSO enviado para Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: um só modo de cada vez possui recetor, mostradores, espectro e PTT.
- Interface em **12 idiomas** (Definições → Idioma).

**Novidades 0.79-0.81**

- **STATION**: esquema de blocos animado do SDR à antena, com potências, EIRP, ganho e avisos; 13 exemplos prontos e modelos próprios. Relés coaxiais A-B-C-D e **instrumentos de medida** (wattímetros, medidores de ROE, Bird 43, cargas fictícias, analisador de espectro com sondas).
- **STATION CONTROL**: comutadores de antena com comandos série, **antena de cada banda**, relés biestáveis, esquema de ligações de cada relé.
- **Movimento do rotor** (velocidade, sentido, alarmes) também nas definições do ROTATOR.
- **Capturas de ecrã** também com os menus abertos: F12 janela, F10 menu, F9 todos os monitores, Shift+F12 cada janela. HF / VHF+ é agora Shift+F9.

> ⚠ Potências, níveis e ROE do esquema são **estimativas a partir dos dados dos blocos**, não medidas. Transverters e sensores de potência ainda não testados em equipamento real.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novidades 0.57-0.78**

- **Bandas HF, MF, LF e VLF**, memória de cada banda, modo **FT8 · FT4 · FT2** e **voz digital** RADE do FreeDV.
- **PLUTO+ / LibreSDR em rede**: receção a 10 MS/s; transmissão desligada até a ativar.
- **ROTATOR** em três páginas: satélite, **estação em terra** (paisagem real, zona de Fresnel, perfil do terreno, QRZ.com) e ajustes com presets, Lua/Sol, vento e controlo remoto.
- **STATION CONTROL**: relés em portas série ou em placas ESP32 / ESP8266, sequência de TX, **transverters** e conversores com LO e FI.
- **Satélites**: 60 na lista, **avisos das passagens no telemóvel**, estado AMSAT, nível do **próprio sinal** durante a emissão.
- **Radiossondas**, mapa APRS com trajetos e percursos, FSK ID e redução de ruído em SSTV.
- **Alinhamento de frequências** entre os SDR, espectro de toda a banda recebida, cada janela em qualquer monitor.

> ⚠ Testados até agora **sem RF** ou só em simulação: TX do PLUTO+, relés e placas PDX STATION, transverters, FT2 e voz digital no ar. Primeiro teste com carga fictícia, e conte-nos o resultado.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Versão **0.81.1** · A documentação completa está no [README em inglês](README.md).

## Satélites

![Satellites](docs/img/satellites.png)

Lista com pesquisa e filtros por modo e banda, AZ/EL atuais e próximo AOS para o seu locator; para o satélite escolhido posição, Doppler, próximas passagens e transmissores com o downlink corrigido pelo Doppler. *Atualizar elementos e transmissores* descarrega os elementos CelesTrak e os transmissores SatNOGS.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Duplo clique num transmissor: o recetor vai para o downlink com o Doppler e o desmodulador certo (FM, USB, LSB, CW). **Seguir o sinal** mantém o sinal mais forte dentro de ±6 kHz (FM) ou ±3 kHz (SSB/CW). Clique no espetro para ressintonizar, roda para a sintonia fina.

### Rotor

![ROTATOR](docs/img/rotator.png)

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

![SSTV QSO](docs/img/sstv_qso.png)

RX da placa de som, de um ficheiro ou de um SDR (Martin, Scottie, Robot, PD; VIS até 0 dB, também sem VIS), galeria com telemetria, TX pela placa de som, Pluto ou HackRF em SSB; durante o envio vê-se a linha (SSTV) ou o pacote (SSDV) no ar.

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

Descodificador CW e CW TX com Pluto, HackRF ou LMX2595: durante a transmissão o texto aparece ao vivo (caracteres enviados a amarelo, o atual a vermelho com o seu Morse).

## Ajude a melhorar o Pd4Pdx: opiniões, postos e classificação

**Ferramentas → Opiniões e postos**: avalie um módulo, comunique um erro com os passos ou descreva um ensaio no ar. Cada opinião vale pontos (1 avaliação, 5 comentário ou ideia, 10 erro ou ensaio) e sobe de **posto** de Recluta a Generale, com **10 medalhas** para ganhar. **Vantagens:** recebe postos, medalhas e um **pergaminho** PNG/PDF com o seu indicativo; o projeto recebe ensaios reais com equipamentos, antenas e PC diferentes e corrige mais cedo; todos veem a [classificação pública](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), onde se descarregam pergaminhos e medalhas. **Privacidade:** nada sai antes do registo e de ENVIAR; na classificação só indicativo e pontos, e só se o escolher.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Instalação

Windows 10/11: instalador `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sem direitos de administrador) ou zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` de *Releases*, extraia e execute `Pd4Pdx_Desktop.bat`; controladores com `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licença

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Ver `LICENSE` e `THIRD_PARTY.md`. Apenas para uso de radioamador, dentro da sua licença.

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
