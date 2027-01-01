# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · Español · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Estación de radioaficionado DATV y banda estrecha para PC (**Windows 10/11 y Linux**) con el estilo de Pd4Pdx.

> 🎆 **¡Feliz año 2027 a todos los radioaficionados y a sus familias!** 73 de IZ7PDX

> 🐣 Pd4Pdx Desktop **acaba de nacer**: ya funciona, pero puede mejorar mucho con tu ayuda. Usa **Herramientas → Feedback y grados** para informar de errores, ideas y pruebas.

- **DATV TX** DVB-S / DVB-S2 con placas **ESP32-C3 / S3 / C5**, **ADALM-Pluto** o **HackRF One**.
- **DATV RX** DVB-S2 con **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** o **HackRF One** (espectro QO-100 WB, clic para sintonizar).
- **Banda estrecha**: SSTV RX/TX, SSDV sobre RTTY, decodificador CW, CW TX (LMX2595, Pluto, HackRF), imágenes HSmodem, **receptor SDR QO-100 NB** (SSB / CW).
- **Satélites**: pases y Doppler de 60 satélites, sus transmisores (SatNOGS DB), **rotor** (Prosistel, Yaesu GS-232, SPID, Hamlib), **RX DSP MONITOR** que sigue la señal, programa **SSTV AUTO**.
- **Modo operativo** (fila MODO): DATV QO-100, DATV TROPO (corresponsal desde el locator, GOTO del rotor, registro de QSO enviado a Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonía: un solo modo a la vez posee receptor, displays, espectro y PTT.
- Interfaz en **12 idiomas** (Ajustes → Idioma).

**Novedades 0.79-0.81**

- **STATION**: esquema de bloques animado del SDR a la antena, con potencias, PIRE, ganancia y avisos; 13 ejemplos listos y modelos propios. Relés coaxiales A-B-C-D e **instrumentos de medida** (vatímetros, medidores de ROE, Bird 43, cargas ficticias, analizador de espectro con sondas).
- **STATION CONTROL**: conmutadores de antena con comandos serie, **antena de cada banda**, relés biestables, esquema de conexiones de cada relé.
- **Movimiento del rotor** (velocidad, sentido, alarmas) también en los ajustes del ROTATOR.
- **Capturas** también con los menús abiertos: F12 ventana, F10 menú, F9 todos los monitores, Mayús+F12 cada ventana. HF / VHF+ es ahora Mayús+F9.

> ⚠ Potencias, niveles y ROE del esquema son **estimaciones a partir de los datos de los bloques**, no medidas. Transverters y sensores de potencia aún no probados con equipos reales.

![STATION](docs/img/station_relay.png)

![STATION](docs/img/station_bench.png)

**Novedades 0.57-0.78**

- **Bandas HF, MF, LF y VLF**, memoria de cada banda, modo **FT8 · FT4 · FT2** y **voz digital** RADE de FreeDV.
- **PLUTO+ / LibreSDR en red**: recepción a 10 MS/s; transmisión apagada hasta que la habilites.
- **ROTATOR** en tres páginas: satélite, **estación en tierra** (paisaje real, zona de Fresnel, perfil del terreno, QRZ.com) y ajustes con presets, Luna/Sol, viento y control remoto.
- **STATION CONTROL**: relés en puertos serie o en placas ESP32 / ESP8266, secuencia de TX, **transverters** y conversores con LO y FI.
- **Satélites**: 60 en la lista, **avisos de los pases en el teléfono**, estado AMSAT, nivel de **tu propia señal** mientras transmites.
- **Radiosondas**, mapa APRS con trazas y rutas, FSK ID y reducción de ruido en SSTV.
- **Alineación de frecuencias** entre los SDR, espectro de toda la banda recibida, cada ventana en cualquier monitor.

> ⚠ Probados hasta ahora **sin RF** o solo en simulación: TX del PLUTO+, relés y placas PDX STATION, transverters, FT2 y voz digital en el aire. Primera prueba con carga ficticia, y cuéntanos el resultado.

| ROTATOR · GROUND STATION | FT8 · FT4 · FT2 | STATION CONTROL |
|---|---|---|
| ![Ground station](docs/img/ground_station.png) | ![FTx](docs/img/ftx.png) | ![Station control](docs/img/station_control.png) |

Versión **0.81.1** · La documentación completa está en el [README en inglés](README.md).

## Satélites

![Satellites](docs/img/satellites.png)

Lista con búsqueda y filtros por modo y banda, AZ/EL actuales y próximo AOS para su localizador; para el satélite elegido posición, Doppler, próximos pases y transmisores con el enlace descendente corregido por Doppler. *Actualizar elementos y transmisores* descarga los elementos de CelesTrak y los transmisores de SatNOGS.

### RX DSP MONITOR

![RX DSP MONITOR](docs/img/monitor_sdr.png)

Doble clic en un transmisor: el receptor va al enlace descendente con el Doppler y el demodulador adecuado (FM, USB, LSB, CW). **Seguir la señal** mantiene la señal más fuerte dentro de ±6 kHz (FM) o ±3 kHz (SSB/CW). Clic en el espectro para resintonizar, rueda para el ajuste fino.

### Rotor

![ROTATOR](docs/img/rotator.png)

Prosistel D (Wi-Fi o USB, solo acimut) o Combi-Track (AZ + EL): GOTO, STOP y SEGUIMIENTO del satélite elegido, preposicionado en el acimut del AOS 5 minutos antes. Al controlador solo se envían lecturas, GOTO y STOP.

### SSTV AUTO

![SSTV AUTO](docs/img/sstv_auto.png)

Recibe por sí solo el siguiente satélite SSTV (Doppler, rotor si se desea), pasa al siguiente si no oye SSTV y guarda las imágenes en la galería.

## Receptor SDR QO-100 NB

![QO-100 NB](docs/img/nb_sdr.png)

Un clic en el espectro NB escucha allí en USB, LSB, CW o FM a través del LNB.

## SSTV · SSDV

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

![SSTV QSO](docs/img/sstv_qso.png)

RX desde la tarjeta de sonido, un archivo o un SDR (Martin, Scottie, Robot, PD; VIS hasta 0 dB, también sin VIS), galería con telemetría, TX por tarjeta de sonido, Pluto o HackRF en SSB; durante el envío se muestra la línea (SSTV) o el paquete (SSDV) en el aire.

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## CW

![CW TX](docs/img/cw_tx.png)

Decodificador CW y CW TX con Pluto, HackRF o LMX2595: durante la transmisión el texto se muestra en directo (caracteres enviados en amarillo, el actual en rojo con su Morse).

## Ayuda a mejorar Pd4Pdx: opiniones, grados y clasificación

**Herramientas → Opiniones y grados**: valora un módulo, informa de un error con los pasos o cuenta una prueba en el aire. Cada opinión vale puntos (1 valoración, 5 comentario o idea, 10 error o prueba) y sube de **grado** de Recluta a Generale, con **10 medallas** por ganar. **Ventajas:** obtienes grados, medallas y un **pergamino** PNG/PDF con tu indicativo; el proyecto recibe pruebas reales con equipos, antenas y PC distintos y corrige antes; todos ven la [clasificación pública](https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec), donde se descargan pergaminos y medallas. **Privacidad:** nada sale antes del registro y de ENVIAR; en la clasificación solo indicativo y puntos, y solo si lo eliges.

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## Instalación

Windows 10/11: instalador `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sin derechos de administrador) o zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` de *Releases*, descomprímalo y ejecute `Pd4Pdx_Desktop.bat`; controladores con `Installa_driver.bat`. Linux: `bash install_linux.sh`.

## Licencia

PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Ver `LICENSE` y `THIRD_PARTY.md`. Solo para uso de radioaficionado, dentro de su licencia.

**IZ7PDX – Pd4Pdx Desktop**: <https://github.com/Photoluis/Pd4Pdx_Desktop> · **SP8ESA**: <https://github.com/SP8ESA> ([ESP32-DATV](https://github.com/SP8ESA/ESP32-DATV), original code)
