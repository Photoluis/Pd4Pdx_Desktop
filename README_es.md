# Pd4Pdx Desktop by IZ7PDX

*[English](README.md) · [Italiano](README_it.md) · [Deutsch](README_de.md) · [Français](README_fr.md) · Español · [Português](README_pt.md) · [Nederlands](README_nl.md) · [Polski](README_pl.md) · [Čeština](README_cs.md) · [Русский](README_ru.md) · [日本語](README_ja.md) · [中文](README_zh.md)*

![Pd4Pdx Desktop](docs/img/main_en.png)

Estación de radioaficionado DATV y banda estrecha para PC (**Windows 10/11 y Linux**) con el estilo de Pd4Pdx.

> 🐣 Pd4Pdx Desktop **acaba de nacer**: ya funciona, pero puede mejorar mucho con tu ayuda. Usa **Herramientas → Feedback y grados** para informar de errores, ideas y pruebas.

- **DATV TX** DVB-S / DVB-S2 con placas **ESP32-C3 / S3 / C5**, **ADALM-Pluto** o **HackRF One**.
- **DATV RX** DVB-S2 con **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** o **HackRF One** (espectro QO-100 WB, clic para sintonizar).
- **Banda estrecha**: SSTV RX/TX, SSDV sobre RTTY, decodificador CW, CW TX (LMX2595, Pluto, HackRF), imágenes HSmodem, **receptor SDR QO-100 NB** (SSB / CW).
- **Satélites**: pases y Doppler de 49 satélites, sus transmisores (SatNOGS DB), **rotor** (Prosistel D, Combi-Track), **RX DSP MONITOR** que sigue la señal, programa **SSTV AUTO**.
- **Modo operativo** (fila MODO): DATV QO-100, DATV TROPO (corresponsal desde el locator, GOTO del rotor, registro de QSO enviado a Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonía: un solo modo a la vez posee receptor, displays, espectro y PTT.
- Interfaz en **12 idiomas** (Ajustes → Idioma).

**Novedades 0.54-0.56**: DVB-S2 en todas las bandas terrestres de 4 m a 3 cm (3 cm también en **3.er armónico** con Pluto/HackRF: hace falta un filtro pasa banda), monitores TX PROGRAM y RX lado a lado, ON AIR con fundido, **reducción de ruido** NR 1/2/3 en el RX DSP MONITOR, tamaño del texto por ventana (Ctrl +/-/0), **QSO SSTV** (indicativo leído de la imagen recibida, CQ / respuesta con miniatura / TNX QSO 73) y galería de **códigos QR**, aviso «¿LNB apagado?», espectro BATC siempre activo en WB, Pluto a 4,8 MS/s por USB, S-meter corregido con señales continuas.

Versión **0.56.3** · La documentación completa está en el [README en inglés](README.md).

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
