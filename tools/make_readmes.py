"""Writes README_<lang>.md (11 languages) from one template: same pictures and structure as README.md (English,
the complete documentation). Run: python tools/make_readmes.py"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAMES = (("en", "English", "README.md"), ("it", "Italiano", "README_it.md"), ("de", "Deutsch", "README_de.md"),
         ("fr", "Français", "README_fr.md"), ("es", "Español", "README_es.md"), ("pt", "Português", "README_pt.md"),
         ("nl", "Nederlands", "README_nl.md"), ("pl", "Polski", "README_pl.md"), ("cs", "Čeština", "README_cs.md"),
         ("ru", "Русский", "README_ru.md"), ("ja", "日本語", "README_ja.md"), ("zh", "中文", "README_zh.md"))
VERSION = "0.56.3"

# keys: intro, b_tx, b_rx, b_nb, b_sat, b_lang, ver, full, h_sat, sat, h_mon, mon, h_rot, rot, h_auto, auto, h_nb, nb,
#       h_sstv, sstv, h_cw, cw, h_inst, inst, h_lic, lic
L = {}
L["it"] = dict(
    intro="Stazione DATV e banda stretta radioamatoriale per il PC (**Windows 10/11 e Linux**) nello stile di Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 con schede **ESP32-C3 / S3 / C5**, **ADALM-Pluto** o **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 con **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** o **HackRF One** (spettro QO-100 WB, clic per sintonizzare).",
    b_nb="**Banda stretta**: SSTV RX/TX, SSDV su RTTY, decoder CW, CW TX (LMX2595, Pluto, HackRF), immagini HSmodem, **ricevitore SDR QO-100 NB** (SSB / CW).",
    b_sat="**Satelliti**: passaggi e Doppler di 49 satelliti, i loro trasmettitori (SatNOGS DB), **rotore** (Prosistel D, Combi-Track), **RX DSP MONITOR** che segue il segnale, programma **SSTV AUTO**.",
    b_mode="**Modalità operativa** (riga MODO): DATV QO-100, DATV TROPO (corrispondente dal locatore, GOTO del rotore, registro QSO inviato a Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: un solo modo alla volta possiede ricevitore, display, spettro e PTT.",
    b_lang="Interfaccia in **12 lingue** (Impostazioni → Lingua).",
    ver="Versione", full="La documentazione completa è nel [README in inglese](README.md).",
    h_sat="Satelliti", sat="Elenco con ricerca e filtri per modo e banda, AZ/EL ora e prossimo AOS per il tuo locatore; per il satellite scelto posizione, Doppler, prossimi passaggi e trasmettitori con il downlink corretto dal Doppler. *Aggiorna elementi e trasmettitori* scarica gli elementi CelesTrak e i trasmettitori SatNOGS.",
    h_mon="RX DSP MONITOR", mon="Doppio clic su un trasmettitore: il ricevitore va sul downlink con il Doppler e il demodulatore giusto (FM, USB, LSB, CW). **Segui il segnale** tiene il segnale più forte entro ±6 kHz (FM) o ±3 kHz (SSB/CW). Clic sullo spettro per risintonizzare, rotella per la sintonia fine.",
    h_rot="Rotore", rot="Prosistel D (Wi-Fi o USB, solo azimut) o Combi-Track (AZ + EL): GOTO, STOP e TRACKING del satellite scelto, con preposizionamento sull'azimut dell'AOS 5 minuti prima. Al controller vanno solo letture, GOTO e STOP.",
    h_auto="SSTV AUTO", auto="Riceve da solo il prossimo satellite SSTV (Doppler, rotore se voluto), passa al seguente se non sente SSTV e mette le immagini nella galleria.",
    h_nb="Ricevitore SDR QO-100 NB", nb="Un clic sullo spettro NB ascolta lì in USB, LSB, CW o FM attraverso l'LNB.",
    h_sstv="SSTV · SSDV", sstv="RX dalla scheda audio, da file o da un SDR (Martin, Scottie, Robot, PD; VIS fino a 0 dB, anche senza VIS), galleria con telemetria, TX su scheda audio, Pluto o HackRF in SSB; durante l'invio si vede la riga (SSTV) o il pacchetto (SSDV) in aria.",
    h_cw="CW", cw="Decoder CW e CW TX con Pluto, HackRF o LMX2595: durante la trasmissione il testo è mostrato dal vivo (caratteri inviati in giallo, quello in aria in rosso con il suo Morse).",
    h_fb='Aiuta a migliorare Pd4Pdx: feedback, gradi e classifica', fb='**Strumenti → Feedback e gradi**: valuta un modulo, segnala un errore con i passi o racconta un collaudo in aria. Ogni feedback vale punti (1 valutazione, 5 commento o idea, 10 errore o collaudo) e fa salire di **grado** da Recluta a Generale, con **10 medaglie** da conquistare. **Vantaggi:** tu ottieni gradi, medaglie e una **pergamena** PNG/PDF col tuo nominativo; il progetto riceve prove vere su apparati, antenne e PC diversi e corregge prima gli errori; tutti vedono la [classifica pubblica]({url}), dove si scaricano pergamene e medaglie. **Privacy:** nulla parte prima della registrazione e del tasto INVIA; in classifica solo nominativo e punti, e solo se lo scegli.',
    h_inst="Installazione", inst="Windows 10/11: installatore `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (senza diritti di amministratore) oppure zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` dalla pagina *Releases*, estrailo e avvia `Pd4Pdx_Desktop.bat`; i driver con `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Licenza", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Vedi `LICENSE` e `THIRD_PARTY.md`. Solo uso radioamatoriale, nei limiti della propria licenza.")
L["de"] = dict(
    intro="Amateurfunk-Station für DATV und Schmalband am PC (**Windows 10/11 und Linux**) im Stil von Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 mit **ESP32-C3 / S3 / C5**, **ADALM-Pluto** oder **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 mit **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** oder **HackRF One** (QO-100-WB-Spektrum, Klick zum Abstimmen).",
    b_nb="**Schmalband**: SSTV RX/TX, SSDV über RTTY, CW-Dekoder, CW TX (LMX2595, Pluto, HackRF), HSmodem-Bilder, **QO-100-NB-SDR-Empfänger** (SSB / CW).",
    b_sat="**Satelliten**: Überflüge und Doppler von 49 Satelliten, ihre Sender (SatNOGS DB), **Rotor** (Prosistel D, Combi-Track), **RX DSP MONITOR** mit Signalverfolgung, Programm **SSTV AUTO**.",
    b_mode="**Betriebsart** (MODE-Zeile): DATV QO-100, DATV TROPO (Gegenstation aus dem Locator, Rotor-GOTO, QSO-Log an Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, Sprechfunk: immer nur eine Betriebsart besitzt Empfänger, Anzeigen, Spektrum und PTT.",
    b_lang="Oberfläche in **12 Sprachen** (Einstellungen → Sprache).",
    ver="Version", full="Die vollständige Dokumentation steht im [englischen README](README.md).",
    h_sat="Satelliten", sat="Liste mit Suche und Filtern nach Betriebsart und Band, AZ/EL jetzt und nächster AOS für Ihren Locator; für den gewählten Satelliten Position, Doppler, nächste Überflüge und Sender mit Doppler-korrigiertem Downlink. *Bahnelemente und Sender aktualisieren* lädt CelesTrak-Elemente und SatNOGS-Sender.",
    h_mon="RX DSP MONITOR", mon="Doppelklick auf einen Sender: der Empfänger geht mit Doppler und passendem Demodulator (FM, USB, LSB, CW) auf den Downlink. **Signal folgen** hält das stärkste Signal innerhalb ±6 kHz (FM) bzw. ±3 kHz (SSB/CW). Klick ins Spektrum zum Abstimmen, Mausrad für die Feinabstimmung.",
    h_rot="Rotor", rot="Prosistel D (WLAN oder USB, nur Azimut) oder Combi-Track (AZ + EL): GOTO, STOP und NACHFÜHRUNG des gewählten Satelliten, 5 Minuten vorher auf den AOS-Azimut vorpositioniert. An das Steuergerät gehen nur Abfragen, GOTO und STOP.",
    h_auto="SSTV AUTO", auto="Empfängt selbstständig den nächsten SSTV-Satelliten (Doppler, Rotor auf Wunsch), wechselt zum nächsten, wenn kein SSTV zu hören ist, und legt die Bilder in der Galerie ab.",
    h_nb="QO-100-NB-SDR-Empfänger", nb="Ein Klick ins NB-Spektrum hört dort in USB, LSB, CW oder FM über den LNB.",
    h_sstv="SSTV · SSDV", sstv="RX von Soundkarte, Datei oder SDR (Martin, Scottie, Robot, PD; VIS bis 0 dB, auch ohne VIS), Galerie mit Telemetrie, TX über Soundkarte, Pluto oder HackRF in SSB; beim Senden wird die Zeile (SSTV) bzw. das Paket (SSDV) angezeigt.",
    h_cw="CW", cw="CW-Dekoder und CW TX mit Pluto, HackRF oder LMX2595: während der Sendung wird der Text live angezeigt (gesendete Zeichen gelb, das aktuelle rot mit seinem Morsecode).",
    h_fb='Pd4Pdx verbessern: Feedback, Dienstgrade und Rangliste', fb='**Werkzeuge → Feedback und Dienstgrade**: ein Modul bewerten, einen Fehler mit den Schritten melden oder einen Test auf Sendung beschreiben. Jedes Feedback bringt Punkte (1 Bewertung, 5 Kommentar oder Idee, 10 Fehler oder Test) und hebt den **Dienstgrad** von Recluta bis Generale, mit **10 Medaillen**. **Vorteile:** Sie erhalten Dienstgrade, Medaillen und eine **Urkunde** PNG/PDF mit Ihrem Rufzeichen; das Projekt bekommt echte Tests mit verschiedenen Geräten, Antennen und PCs und behebt Fehler schneller; alle sehen die [öffentliche Rangliste]({url}) mit Urkunden und Medaillen zum Herunterladen. **Datenschutz:** nichts wird vor der Registrierung und SENDEN übertragen; in der Rangliste nur Rufzeichen und Punkte, und nur wenn Sie es wählen.',
    h_inst="Installation", inst="Windows 10/11: Installer `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (ohne Administratorrechte) oder zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` von *Releases* laden, entpacken, `Pd4Pdx_Desktop.bat` starten; Treiber mit `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Lizenz", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Siehe `LICENSE` und `THIRD_PARTY.md`. Nur für den Amateurfunk, im Rahmen Ihrer Lizenz.")
L["fr"] = dict(
    intro="Station radioamateur DATV et bande étroite pour PC (**Windows 10/11 et Linux**) dans le style de Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 avec cartes **ESP32-C3 / S3 / C5**, **ADALM-Pluto** ou **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 avec **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** ou **HackRF One** (spectre QO-100 WB, clic pour accorder).",
    b_nb="**Bande étroite** : SSTV RX/TX, SSDV sur RTTY, décodeur CW, CW TX (LMX2595, Pluto, HackRF), images HSmodem, **récepteur SDR QO-100 NB** (SSB / CW).",
    b_sat="**Satellites** : passages et Doppler de 49 satellites, leurs émetteurs (SatNOGS DB), **rotator** (Prosistel D, Combi-Track), **RX DSP MONITOR** qui suit le signal, programme **SSTV AUTO**.",
    b_mode="**Mode opératoire** (ligne MODE) : DATV QO-100, DATV TROPO (correspondant d'après le locator, GOTO du rotator, journal des QSO envoyé à Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, phonie : un seul mode à la fois possède récepteur, afficheurs, spectre et PTT.",
    b_lang="Interface en **12 langues** (Paramètres → Langue).",
    ver="Version", full="La documentation complète est dans le [README en anglais](README.md).",
    h_sat="Satellites", sat="Liste avec recherche et filtres par mode et bande, AZ/EL actuels et prochain AOS pour votre locator ; pour le satellite choisi : position, Doppler, prochains passages et émetteurs avec la descente corrigée du Doppler. *Mettre à jour éléments et émetteurs* télécharge les éléments CelesTrak et les émetteurs SatNOGS.",
    h_mon="RX DSP MONITOR", mon="Double clic sur un émetteur : le récepteur se place sur la descente avec le Doppler et le bon démodulateur (FM, USB, LSB, CW). **Suivre le signal** garde le signal le plus fort dans ±6 kHz (FM) ou ±3 kHz (SSB/CW). Clic sur le spectre pour réaccorder, molette pour l'accord fin.",
    h_rot="Rotator", rot="Prosistel D (Wi-Fi ou USB, azimut seul) ou Combi-Track (AZ + EL) : GOTO, STOP et SUIVI du satellite choisi, prépositionné sur l'azimut de l'AOS 5 minutes avant. Seules des lectures, GOTO et STOP sont envoyés au contrôleur.",
    h_auto="SSTV AUTO", auto="Reçoit tout seul le prochain satellite SSTV (Doppler, rotator si souhaité), passe au suivant sans SSTV et range les images dans la galerie.",
    h_nb="Récepteur SDR QO-100 NB", nb="Un clic sur le spectre NB écoute à cet endroit en USB, LSB, CW ou FM via le LNB.",
    h_sstv="SSTV · SSDV", sstv="RX depuis la carte son, un fichier ou un SDR (Martin, Scottie, Robot, PD ; VIS jusqu'à 0 dB, aussi sans VIS), galerie avec télémesure, TX vers la carte son, la Pluto ou la HackRF en SSB ; pendant l'envoi la ligne (SSTV) ou le paquet (SSDV) en cours est affiché.",
    h_cw="CW", cw="Décodeur CW et CW TX avec Pluto, HackRF ou LMX2595 : pendant l'émission le texte s'affiche en direct (caractères envoyés en jaune, celui en cours en rouge avec son Morse).",
    h_fb='Aidez à améliorer Pd4Pdx : retours, grades et classement', fb="**Outils → Retours et grades** : notez un module, signalez une erreur avec les étapes ou décrivez un essai en l'air. Chaque retour vaut des points (1 note, 5 commentaire ou idée, 10 erreur ou essai) et fait monter en **grade** de Recluta à Generale, avec **10 médailles** à gagner. **Avantages :** vous obtenez grades, médailles et un **parchemin** PNG/PDF à votre indicatif ; le projet reçoit de vrais essais sur des appareils, antennes et PC différents et corrige plus vite ; tout le monde voit le [classement public]({url}), où l'on télécharge parchemins et médailles. **Confidentialité :** rien ne part avant l'inscription et ENVOYER ; au classement seulement indicatif et points, et seulement si vous le choisissez.",
    h_inst="Installation", inst="Windows 10/11 : installateur `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sans droits d'administrateur) ou zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` depuis *Releases*, extrayez-le et lancez `Pd4Pdx_Desktop.bat` ; pilotes avec `Installa_driver.bat`. Linux : `bash install_linux.sh`.",
    h_lic="Licence", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Voir `LICENSE` et `THIRD_PARTY.md`. Usage radioamateur uniquement, dans les limites de votre licence.")
L["es"] = dict(
    intro="Estación de radioaficionado DATV y banda estrecha para PC (**Windows 10/11 y Linux**) con el estilo de Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 con placas **ESP32-C3 / S3 / C5**, **ADALM-Pluto** o **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 con **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** o **HackRF One** (espectro QO-100 WB, clic para sintonizar).",
    b_nb="**Banda estrecha**: SSTV RX/TX, SSDV sobre RTTY, decodificador CW, CW TX (LMX2595, Pluto, HackRF), imágenes HSmodem, **receptor SDR QO-100 NB** (SSB / CW).",
    b_sat="**Satélites**: pases y Doppler de 49 satélites, sus transmisores (SatNOGS DB), **rotor** (Prosistel D, Combi-Track), **RX DSP MONITOR** que sigue la señal, programa **SSTV AUTO**.",
    b_mode="**Modo operativo** (fila MODO): DATV QO-100, DATV TROPO (corresponsal desde el locator, GOTO del rotor, registro de QSO enviado a Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonía: un solo modo a la vez posee receptor, displays, espectro y PTT.",
    b_lang="Interfaz en **12 idiomas** (Ajustes → Idioma).",
    ver="Versión", full="La documentación completa está en el [README en inglés](README.md).",
    h_sat="Satélites", sat="Lista con búsqueda y filtros por modo y banda, AZ/EL actuales y próximo AOS para su localizador; para el satélite elegido posición, Doppler, próximos pases y transmisores con el enlace descendente corregido por Doppler. *Actualizar elementos y transmisores* descarga los elementos de CelesTrak y los transmisores de SatNOGS.",
    h_mon="RX DSP MONITOR", mon="Doble clic en un transmisor: el receptor va al enlace descendente con el Doppler y el demodulador adecuado (FM, USB, LSB, CW). **Seguir la señal** mantiene la señal más fuerte dentro de ±6 kHz (FM) o ±3 kHz (SSB/CW). Clic en el espectro para resintonizar, rueda para el ajuste fino.",
    h_rot="Rotor", rot="Prosistel D (Wi-Fi o USB, solo acimut) o Combi-Track (AZ + EL): GOTO, STOP y SEGUIMIENTO del satélite elegido, preposicionado en el acimut del AOS 5 minutos antes. Al controlador solo se envían lecturas, GOTO y STOP.",
    h_auto="SSTV AUTO", auto="Recibe por sí solo el siguiente satélite SSTV (Doppler, rotor si se desea), pasa al siguiente si no oye SSTV y guarda las imágenes en la galería.",
    h_nb="Receptor SDR QO-100 NB", nb="Un clic en el espectro NB escucha allí en USB, LSB, CW o FM a través del LNB.",
    h_sstv="SSTV · SSDV", sstv="RX desde la tarjeta de sonido, un archivo o un SDR (Martin, Scottie, Robot, PD; VIS hasta 0 dB, también sin VIS), galería con telemetría, TX por tarjeta de sonido, Pluto o HackRF en SSB; durante el envío se muestra la línea (SSTV) o el paquete (SSDV) en el aire.",
    h_cw="CW", cw="Decodificador CW y CW TX con Pluto, HackRF o LMX2595: durante la transmisión el texto se muestra en directo (caracteres enviados en amarillo, el actual en rojo con su Morse).",
    h_fb='Ayuda a mejorar Pd4Pdx: opiniones, grados y clasificación', fb='**Herramientas → Opiniones y grados**: valora un módulo, informa de un error con los pasos o cuenta una prueba en el aire. Cada opinión vale puntos (1 valoración, 5 comentario o idea, 10 error o prueba) y sube de **grado** de Recluta a Generale, con **10 medallas** por ganar. **Ventajas:** obtienes grados, medallas y un **pergamino** PNG/PDF con tu indicativo; el proyecto recibe pruebas reales con equipos, antenas y PC distintos y corrige antes; todos ven la [clasificación pública]({url}), donde se descargan pergaminos y medallas. **Privacidad:** nada sale antes del registro y de ENVIAR; en la clasificación solo indicativo y puntos, y solo si lo eliges.',
    h_inst="Instalación", inst="Windows 10/11: instalador `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sin derechos de administrador) o zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` de *Releases*, descomprímalo y ejecute `Pd4Pdx_Desktop.bat`; controladores con `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Licencia", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Ver `LICENSE` y `THIRD_PARTY.md`. Solo para uso de radioaficionado, dentro de su licencia.")
L["pt"] = dict(
    intro="Estação de radioamador DATV e banda estreita para PC (**Windows 10/11 e Linux**) no estilo do Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 com placas **ESP32-C3 / S3 / C5**, **ADALM-Pluto** ou **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 com **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** ou **HackRF One** (espetro QO-100 WB, clique para sintonizar).",
    b_nb="**Banda estreita**: SSTV RX/TX, SSDV sobre RTTY, descodificador CW, CW TX (LMX2595, Pluto, HackRF), imagens HSmodem, **recetor SDR QO-100 NB** (SSB / CW).",
    b_sat="**Satélites**: passagens e Doppler de 49 satélites, os seus transmissores (SatNOGS DB), **rotor** (Prosistel D, Combi-Track), **RX DSP MONITOR** que segue o sinal, programa **SSTV AUTO**.",
    b_mode="**Modo operativo** (linha MODO): DATV QO-100, DATV TROPO (correspondente a partir do locator, GOTO do rotor, registo de QSO enviado para Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: um só modo de cada vez possui recetor, mostradores, espectro e PTT.",
    b_lang="Interface em **12 idiomas** (Definições → Idioma).",
    ver="Versão", full="A documentação completa está no [README em inglês](README.md).",
    h_sat="Satélites", sat="Lista com pesquisa e filtros por modo e banda, AZ/EL atuais e próximo AOS para o seu locator; para o satélite escolhido posição, Doppler, próximas passagens e transmissores com o downlink corrigido pelo Doppler. *Atualizar elementos e transmissores* descarrega os elementos CelesTrak e os transmissores SatNOGS.",
    h_mon="RX DSP MONITOR", mon="Duplo clique num transmissor: o recetor vai para o downlink com o Doppler e o desmodulador certo (FM, USB, LSB, CW). **Seguir o sinal** mantém o sinal mais forte dentro de ±6 kHz (FM) ou ±3 kHz (SSB/CW). Clique no espetro para ressintonizar, roda para a sintonia fina.",
    h_rot="Rotor", rot="Prosistel D (Wi-Fi ou USB, só azimute) ou Combi-Track (AZ + EL): GOTO, STOP e SEGUIMENTO do satélite escolhido, pré-posicionado no azimute do AOS 5 minutos antes. Ao controlador só vão leituras, GOTO e STOP.",
    h_auto="SSTV AUTO", auto="Recebe sozinho o próximo satélite SSTV (Doppler, rotor se desejado), passa ao seguinte se não ouvir SSTV e guarda as imagens na galeria.",
    h_nb="Recetor SDR QO-100 NB", nb="Um clique no espetro NB escuta aí em USB, LSB, CW ou FM através do LNB.",
    h_sstv="SSTV · SSDV", sstv="RX da placa de som, de um ficheiro ou de um SDR (Martin, Scottie, Robot, PD; VIS até 0 dB, também sem VIS), galeria com telemetria, TX pela placa de som, Pluto ou HackRF em SSB; durante o envio vê-se a linha (SSTV) ou o pacote (SSDV) no ar.",
    h_cw="CW", cw="Descodificador CW e CW TX com Pluto, HackRF ou LMX2595: durante a transmissão o texto aparece ao vivo (caracteres enviados a amarelo, o atual a vermelho com o seu Morse).",
    h_fb='Ajude a melhorar o Pd4Pdx: opiniões, postos e classificação', fb='**Ferramentas → Opiniões e postos**: avalie um módulo, comunique um erro com os passos ou descreva um ensaio no ar. Cada opinião vale pontos (1 avaliação, 5 comentário ou ideia, 10 erro ou ensaio) e sobe de **posto** de Recluta a Generale, com **10 medalhas** para ganhar. **Vantagens:** recebe postos, medalhas e um **pergaminho** PNG/PDF com o seu indicativo; o projeto recebe ensaios reais com equipamentos, antenas e PC diferentes e corrige mais cedo; todos veem a [classificação pública]({url}), onde se descarregam pergaminhos e medalhas. **Privacidade:** nada sai antes do registo e de ENVIAR; na classificação só indicativo e pontos, e só se o escolher.',
    h_inst="Instalação", inst="Windows 10/11: instalador `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (sem direitos de administrador) ou zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` de *Releases*, extraia e execute `Pd4Pdx_Desktop.bat`; controladores com `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Licença", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Ver `LICENSE` e `THIRD_PARTY.md`. Apenas para uso de radioamador, dentro da sua licença.")
L["nl"] = dict(
    intro="Zendamateurstation voor DATV en smalband op de pc (**Windows 10/11 en Linux**) in de stijl van Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 met **ESP32-C3 / S3 / C5**-borden, **ADALM-Pluto** of **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 met **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** of **HackRF One** (QO-100 WB-spectrum, klik om af te stemmen).",
    b_nb="**Smalband**: SSTV RX/TX, SSDV via RTTY, CW-decoder, CW TX (LMX2595, Pluto, HackRF), HSmodem-beelden, **QO-100 NB SDR-ontvanger** (SSB / CW).",
    b_sat="**Satellieten**: overgangen en Doppler van 49 satellieten, hun zenders (SatNOGS DB), **rotor** (Prosistel D, Combi-Track), **RX DSP MONITOR** die het signaal volgt, programma **SSTV AUTO**.",
    b_mode="**Werkmodus** (MODE-rij): DATV QO-100, DATV TROPO (tegenstation uit de locator, rotor-GOTO, QSO-log naar Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, telefonie: steeds één modus bezit ontvanger, displays, spectrum en PTT.",
    b_lang="Interface in **12 talen** (Instellingen → Taal).",
    ver="Versie", full="De volledige documentatie staat in de [Engelse README](README.md).",
    h_sat="Satellieten", sat="Lijst met zoeken en filters op modus en band, AZ/EL nu en volgende AOS voor uw locator; voor de gekozen satelliet positie, Doppler, volgende overgangen en zenders met de voor Doppler gecorrigeerde downlink. *Elementen en zenders bijwerken* haalt CelesTrak-elementen en SatNOGS-zenders op.",
    h_mon="RX DSP MONITOR", mon="Dubbelklik op een zender: de ontvanger gaat naar de downlink met Doppler en de juiste demodulator (FM, USB, LSB, CW). **Signaal volgen** houdt het sterkste signaal binnen ±6 kHz (FM) of ±3 kHz (SSB/CW). Klik in het spectrum om af te stemmen, scrollwiel voor fijnafstemming.",
    h_rot="Rotor", rot="Prosistel D (wifi of USB, alleen azimut) of Combi-Track (AZ + EL): GOTO, STOP en VOLGEN van de gekozen satelliet, 5 minuten vooraf op het AOS-azimut gezet. Naar de controller gaan alleen uitlezingen, GOTO en STOP.",
    h_auto="SSTV AUTO", auto="Ontvangt zelf de volgende SSTV-satelliet (Doppler, rotor indien gewenst), gaat naar de volgende als er geen SSTV klinkt en zet de beelden in de galerij.",
    h_nb="QO-100 NB SDR-ontvanger", nb="Een klik in het NB-spectrum luistert daar in USB, LSB, CW of FM via de LNB.",
    h_sstv="SSTV · SSDV", sstv="RX van geluidskaart, bestand of SDR (Martin, Scottie, Robot, PD; VIS tot 0 dB, ook zonder VIS), galerij met telemetrie, TX via geluidskaart, Pluto of HackRF in SSB; tijdens het zenden ziet u de lijn (SSTV) of het pakket (SSDV) in de lucht.",
    h_cw="CW", cw="CW-decoder en CW TX met Pluto, HackRF of LMX2595: tijdens het zenden wordt de tekst live getoond (verzonden tekens geel, het huidige rood met zijn morse).",
    h_fb='Help Pd4Pdx verbeteren: feedback, rangen en ranglijst', fb="**Extra → Feedback en rangen**: beoordeel een module, meld een fout met de stappen of beschrijf een test in de lucht. Elke feedback levert punten op (1 beoordeling, 5 opmerking of idee, 10 fout of test) en verhoogt de **rang** van Recluta tot Generale, met **10 medailles**. **Voordelen:** u krijgt rangen, medailles en een **oorkonde** PNG/PDF met uw roepnaam; het project krijgt echte tests met verschillende apparatuur, antennes en pc's en lost fouten sneller op; iedereen ziet de [openbare ranglijst]({url}) met oorkondes en medailles om te downloaden. **Privacy:** er gaat niets weg vóór registratie en VERZENDEN; in de ranglijst alleen roepnaam en punten, en alleen als u dat kiest.",
    h_inst="Installatie", inst="Windows 10/11: installatieprogramma `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (zonder beheerdersrechten) of zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` via *Releases*, pak uit en start `Pd4Pdx_Desktop.bat`; stuurprogramma's met `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Licentie", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Zie `LICENSE` en `THIRD_PARTY.md`. Alleen voor zendamateurgebruik, binnen uw vergunning.")
L["pl"] = dict(
    intro="Krótkofalarska stacja DATV i wąskopasmowa na PC (**Windows 10/11 i Linux**) w stylu Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 z płytkami **ESP32-C3 / S3 / C5**, **ADALM-Pluto** lub **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 z **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** lub **HackRF One** (widmo QO-100 WB, kliknij, aby dostroić).",
    b_nb="**Wąskie pasmo**: SSTV RX/TX, SSDV przez RTTY, dekoder CW, CW TX (LMX2595, Pluto, HackRF), obrazy HSmodem, **odbiornik SDR QO-100 NB** (SSB / CW).",
    b_sat="**Satelity**: przeloty i Doppler 49 satelitów, ich nadajniki (SatNOGS DB), **rotator** (Prosistel D, Combi-Track), **RX DSP MONITOR** śledzący sygnał, program **SSTV AUTO**.",
    b_mode="**Tryb pracy** (wiersz MODE): DATV QO-100, DATV TROPO (korespondent z lokatora, GOTO rotora, dziennik QSO wysyłany do Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fonia: tylko jeden tryb naraz ma odbiornik, wyświetlacze, widmo i PTT.",
    b_lang="Interfejs w **12 językach** (Ustawienia → Język).",
    ver="Wersja", full="Pełna dokumentacja jest w [README po angielsku](README.md).",
    h_sat="Satelity", sat="Lista z wyszukiwaniem i filtrami trybu i pasma, AZ/EL teraz i najbliższy AOS dla Twojego lokatora; dla wybranego satelity pozycja, Doppler, najbliższe przeloty i nadajniki z downlinkiem skorygowanym o Doppler. *Aktualizuj elementy i nadajniki* pobiera elementy CelesTrak i nadajniki SatNOGS.",
    h_mon="RX DSP MONITOR", mon="Dwuklik na nadajniku: odbiornik przechodzi na downlink z Dopplerem i właściwym demodulatorem (FM, USB, LSB, CW). **Śledź sygnał** trzyma najsilniejszy sygnał w oknie ±6 kHz (FM) lub ±3 kHz (SSB/CW). Kliknij widmo, aby przestroić, kółko do dostrajania.",
    h_rot="Rotator", rot="Prosistel D (Wi-Fi lub USB, tylko azymut) lub Combi-Track (AZ + EL): GOTO, STOP i ŚLEDZENIE wybranego satelity, wstępne ustawienie na azymut AOS 5 minut wcześniej. Do sterownika trafiają tylko odczyty, GOTO i STOP.",
    h_auto="SSTV AUTO", auto="Sam odbiera następnego satelitę SSTV (Doppler, rotator na życzenie), przechodzi do kolejnego, gdy nie słychać SSTV, i zapisuje obrazy w galerii.",
    h_nb="Odbiornik SDR QO-100 NB", nb="Kliknięcie widma NB słucha w tym miejscu w USB, LSB, CW lub FM przez LNB.",
    h_sstv="SSTV · SSDV", sstv="RX z karty dźwiękowej, pliku lub SDR (Martin, Scottie, Robot, PD; VIS do 0 dB, także bez VIS), galeria z telemetrią, TX przez kartę dźwiękową, Pluto lub HackRF w SSB; podczas nadawania widać bieżącą linię (SSTV) lub pakiet (SSDV).",
    h_cw="CW", cw="Dekoder CW i CW TX z Pluto, HackRF lub LMX2595: podczas nadawania tekst jest pokazywany na żywo (wysłane znaki na żółto, bieżący na czerwono z kodem Morse'a).",
    h_fb='Pomóż ulepszyć Pd4Pdx: opinie, stopnie i ranking', fb='**Narzędzia → Opinie i stopnie**: oceń moduł, zgłoś błąd z krokami lub opisz test w eterze. Każda opinia daje punkty (1 ocena, 5 komentarz lub pomysł, 10 błąd lub test) i podnosi **stopień** od Recluta do Generale, z **10 medalami** do zdobycia. **Korzyści:** otrzymujesz stopnie, medale i **dyplom** PNG/PDF ze swoim znakiem; projekt dostaje prawdziwe testy na różnym sprzęcie, antenach i komputerach i szybciej poprawia błędy; wszyscy widzą [publiczny ranking]({url}), gdzie można pobrać dyplomy i medale. **Prywatność:** nic nie jest wysyłane przed rejestracją i WYŚLIJ; w rankingu tylko znak i punkty, i tylko jeśli tak wybierzesz.',
    h_inst="Instalacja", inst="Windows 10/11: instalator `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (bez uprawnień administratora) lub zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` z *Releases*, rozpakuj i uruchom `Pd4Pdx_Desktop.bat`; sterowniki przez `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Licencja", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Zob. `LICENSE` i `THIRD_PARTY.md`. Tylko do użytku krótkofalarskiego, w granicach Twojej licencji.")
L["cs"] = dict(
    intro="Radioamatérská stanice DATV a úzkopásmových provozů pro PC (**Windows 10/11 a Linux**) ve stylu Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 s deskami **ESP32-C3 / S3 / C5**, **ADALM-Pluto** nebo **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 s **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** nebo **HackRF One** (spektrum QO-100 WB, kliknutím naladíte).",
    b_nb="**Úzké pásmo**: SSTV RX/TX, SSDV přes RTTY, dekodér CW, CW TX (LMX2595, Pluto, HackRF), obrázky HSmodem, **přijímač SDR QO-100 NB** (SSB / CW).",
    b_sat="**Družice**: přelety a Doppler 49 družic, jejich vysílače (SatNOGS DB), **rotátor** (Prosistel D, Combi-Track), **RX DSP MONITOR** sledující signál, program **SSTV AUTO**.",
    b_mode="**Provozní režim** (řádek MODE): DATV QO-100, DATV TROPO (protistanice z lokátoru, GOTO rotátoru, deník QSO odesílaný do Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, fone: vždy jen jeden režim vlastní přijímač, displeje, spektrum a PTT.",
    b_lang="Rozhraní ve **12 jazycích** (Nastavení → Jazyk).",
    ver="Verze", full="Úplná dokumentace je v [anglickém README](README.md).",
    h_sat="Družice", sat="Seznam s hledáním a filtry podle provozu a pásma, AZ/EL nyní a další AOS pro váš lokátor; pro zvolenou družici poloha, Doppler, další přelety a vysílače s downlinkem opraveným o Doppler. *Aktualizovat elementy a vysílače* stáhne elementy CelesTrak a vysílače SatNOGS.",
    h_mon="RX DSP MONITOR", mon="Dvojklik na vysílač: přijímač se naladí na downlink s Dopplerem a správným demodulátorem (FM, USB, LSB, CW). **Sledovat signál** drží nejsilnější signál v okně ±6 kHz (FM) nebo ±3 kHz (SSB/CW). Kliknutím do spektra přeladíte, kolečkem jemně dolaďujete.",
    h_rot="Rotátor", rot="Prosistel D (Wi-Fi nebo USB, jen azimut) nebo Combi-Track (AZ + EL): GOTO, STOP a SLEDOVÁNÍ zvolené družice, 5 minut předem natočeno na azimut AOS. Do řídicí jednotky jdou jen dotazy, GOTO a STOP.",
    h_auto="SSTV AUTO", auto="Sám přijímá další družici se SSTV (Doppler, rotátor podle volby), přejde na další, když SSTV neslyší, a ukládá obrázky do galerie.",
    h_nb="Přijímač SDR QO-100 NB", nb="Kliknutím do spektra NB posloucháte na tom místě v USB, LSB, CW nebo FM přes LNB.",
    h_sstv="SSTV · SSDV", sstv="RX ze zvukové karty, souboru nebo SDR (Martin, Scottie, Robot, PD; VIS do 0 dB, i bez VIS), galerie s telemetrií, TX zvukovou kartou, Pluto nebo HackRF v SSB; při vysílání se zobrazuje aktuální řádek (SSTV) nebo paket (SSDV).",
    h_cw="CW", cw="Dekodér CW a CW TX s Pluto, HackRF nebo LMX2595: během vysílání se text zobrazuje živě (odeslané znaky žlutě, aktuální červeně s Morseovým kódem).",
    h_fb='Pomozte zlepšit Pd4Pdx: zpětná vazba, hodnosti a žebříček', fb='**Nástroje → Zpětná vazba a hodnosti**: ohodnoťte modul, nahlaste chybu s postupem nebo popište zkoušku na pásmu. Každá zpětná vazba dává body (1 hodnocení, 5 komentář nebo nápad, 10 chyba nebo zkouška) a zvyšuje **hodnost** od Recluta po Generale, s **10 medailemi**. **Výhody:** získáte hodnosti, medaile a **diplom** PNG/PDF se svou značkou; projekt dostane skutečné zkoušky s různými zařízeními, anténami a PC a opraví chyby dříve; všichni vidí [veřejný žebříček]({url}), kde lze stáhnout diplomy a medaile. **Soukromí:** nic se neodešle před registrací a ODESLAT; v žebříčku jen značka a body, a jen pokud si to zvolíte.',
    h_inst="Instalace", inst="Windows 10/11: instalátor `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (bez práv správce) nebo zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` z *Releases*, rozbalte a spusťte `Pd4Pdx_Desktop.bat`; ovladače přes `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Licence", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. Viz `LICENSE` a `THIRD_PARTY.md`. Pouze pro radioamatérský provoz v mezích vaší licence.")
L["ru"] = dict(
    intro="Любительская станция DATV и узкополосных видов связи для ПК (**Windows 10/11 и Linux**) в стиле Pd4Pdx.",
    b_tx="**DATV TX** DVB-S / DVB-S2 с платами **ESP32-C3 / S3 / C5**, **ADALM-Pluto** или **HackRF One**.",
    b_rx="**DATV RX** DVB-S2 с **RTL-SDR**, **ADALM-Pluto**, **SDRplay RSP** или **HackRF One** (спектр QO-100 WB, щелчок для настройки).",
    b_nb="**Узкая полоса**: SSTV RX/TX, SSDV по RTTY, декодер CW, CW TX (LMX2595, Pluto, HackRF), изображения HSmodem, **SDR-приёмник QO-100 NB** (SSB / CW).",
    b_sat="**Спутники**: пролёты и Доплер 49 спутников, их передатчики (SatNOGS DB), **поворотное устройство** (Prosistel D, Combi-Track), **RX DSP MONITOR** со слежением за сигналом, программа **SSTV AUTO**.",
    b_mode="**Режим работы** (строка MODE): DATV QO-100, DATV TROPO (корреспондент по локатору, GOTO поворотного устройства, журнал QSO с передачей в Log4OM / HRD Logbook / QARTest), SSTV, SSDV, CW, телефония: приёмник, индикаторы, спектр и PTT принадлежат только одному режиму.",
    b_lang="Интерфейс на **12 языках** (Настройки → Язык).",
    ver="Версия", full="Полная документация — в [README на английском](README.md).",
    h_sat="Спутники", sat="Список с поиском и фильтрами по виду связи и диапазону, текущие AZ/EL и ближайший AOS для вашего локатора; для выбранного спутника — положение, Доплер, ближайшие пролёты и передатчики с downlink с поправкой на Доплер. *Обновить элементы и передатчики* загружает элементы CelesTrak и передатчики SatNOGS.",
    h_mon="RX DSP MONITOR", mon="Двойной щелчок по передатчику: приёмник встаёт на downlink с учётом Доплера и с нужным демодулятором (FM, USB, LSB, CW). **Следить за сигналом** удерживает самый сильный сигнал в окне ±6 кГц (FM) или ±3 кГц (SSB/CW). Щелчок по спектру — перестройка, колесо — точная настройка.",
    h_rot="Поворотное устройство", rot="Prosistel D (Wi-Fi или USB, только азимут) или Combi-Track (AZ + EL): GOTO, СТОП и СЛЕЖЕНИЕ за выбранным спутником с предварительной установкой на азимут AOS за 5 минут. Контроллеру отправляются только запросы положения, GOTO и СТОП.",
    h_auto="SSTV AUTO", auto="Сам принимает следующий спутник с SSTV (Доплер, поворотка по желанию), переходит к следующему, если SSTV не слышно, и сохраняет изображения в галерею.",
    h_nb="SDR-приёмник QO-100 NB", nb="Щелчок по спектру NB — прослушивание в этом месте в USB, LSB, CW или FM через LNB.",
    h_sstv="SSTV · SSDV", sstv="Приём со звуковой карты, из файла или с SDR (Martin, Scottie, Robot, PD; VIS до 0 дБ, также без VIS), галерея с телеметрией, передача через звуковую карту, Pluto или HackRF в SSB; во время передачи видна текущая строка (SSTV) или пакет (SSDV).",
    h_cw="CW", cw="Декодер CW и CW TX с Pluto, HackRF или LMX2595: во время передачи текст показывается в реальном времени (переданные знаки жёлтым, текущий красным с кодом Морзе).",
    h_fb='Помогите улучшить Pd4Pdx: отзывы, звания и рейтинг', fb='**Инструменты → Отзывы и звания**: оцените модуль, сообщите об ошибке с шагами или опишите испытание в эфире. Каждый отзыв приносит очки (1 оценка, 5 комментарий или идея, 10 ошибка или испытание) и повышает **звание** от Recluta до Generale, с **10 медалями**. **Преимущества:** вы получаете звания, медали и **грамоту** PNG/PDF со своим позывным; проект получает реальные испытания на разной аппаратуре, антеннах и ПК и быстрее исправляет ошибки; все видят [публичный рейтинг]({url}), где можно скачать грамоты и медали. **Конфиденциальность:** ничего не отправляется до регистрации и кнопки ОТПРАВИТЬ; в рейтинге только позывной и очки, и только если вы это выбрали.',
    h_inst="Установка", inst="Windows 10/11: установщик `Pd4Pdx.Desktop.Setup.X.Y.Z.exe` (без прав администратора) или zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` со страницы *Releases*, распакуйте и запустите `Pd4Pdx_Desktop.bat`; драйверы — `Installa_driver.bat`. Linux: `bash install_linux.sh`.",
    h_lic="Лицензия", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. См. `LICENSE` и `THIRD_PARTY.md`. Только для любительской радиосвязи в рамках вашей лицензии.")
L["ja"] = dict(
    intro="PC用のアマチュア無線 DATV・狭帯域ステーション（**Windows 10/11 と Linux**）。Pd4Pdx のスタイルです。",
    b_tx="**DATV TX** DVB-S / DVB-S2：**ESP32-C3 / S3 / C5** ボード、**ADALM-Pluto**、**HackRF One**。",
    b_rx="**DATV RX** DVB-S2：**RTL-SDR**、**ADALM-Pluto**、**SDRplay RSP**、**HackRF One**（QO-100 WB スペクトラム、クリックで同調）。",
    b_nb="**狭帯域**：SSTV 送受信、RTTY による SSDV、CW デコーダ、CW 送信（LMX2595、Pluto、HackRF）、HSmodem 画像、**QO-100 NB SDR 受信機**（SSB / CW）。",
    b_sat="**衛星**：49 衛星のパスとドップラー、送信機一覧（SatNOGS DB）、**ローテーター**（Prosistel D、Combi-Track）、信号を追従する **RX DSP MONITOR**、**SSTV AUTO** プログラム。",
    b_mode="**運用モード**（MODE 行）：DATV QO-100、DATV TROPO（ロケーターから相手局、ローテーター GOTO、Log4OM / HRD Logbook / QARTest へ送る QSO ログ）、SSTV、SSDV、CW、音声：受信機・表示・スペクトラム・PTT は常に一つのモードだけが使います。",
    b_lang="インターフェースは **12 言語**（設定 → 言語）。",
    ver="バージョン", full="完全なドキュメントは[英語の README](README.md) にあります。",
    h_sat="衛星", sat="検索とモード・バンドのフィルター付き一覧、あなたのロケーターでの現在の AZ/EL と次の AOS。選んだ衛星の位置、ドップラー、次のパス、ドップラー補正済みダウンリンク付きの送信機。*軌道要素と送信機を更新* で CelesTrak の軌道要素と SatNOGS の送信機を取得します。",
    h_mon="RX DSP MONITOR", mon="送信機をダブルクリックすると、受信機がドップラー補正と適切な復調（FM、USB、LSB、CW）でダウンリンクに同調します。**信号追従** は予測周波数の ±6 kHz（FM）または ±3 kHz（SSB/CW）内の最も強い信号を保持します。スペクトラムをクリックで再同調、ホイールで微調整。",
    h_rot="ローテーター", rot="Prosistel D（Wi-Fi または USB、方位のみ）または Combi-Track（AZ + EL）：選んだ衛星の GOTO、STOP、追尾。AOS の 5 分前に AOS 方位へ事前移動します。コントローラーには位置の読み取り、GOTO、STOP のみを送ります。",
    h_auto="SSTV AUTO", auto="次の SSTV 衛星を自動で受信し（ドップラー、必要ならローテーター）、SSTV が聞こえなければ次の衛星へ移り、画像をギャラリーに保存します。",
    h_nb="QO-100 NB SDR 受信機", nb="NB スペクトラムをクリックすると、LNB 経由でその場所を USB、LSB、CW、FM で受信します。",
    h_sstv="SSTV · SSDV", sstv="サウンドカード、ファイル、SDR から受信（Martin、Scottie、Robot、PD。VIS は 0 dB まで、VIS なしでも可）、テレメトリ付きギャラリー、サウンドカード・Pluto・HackRF（SSB）で送信。送信中は送出中のライン（SSTV）またはパケット（SSDV）を表示します。",
    h_cw="CW", cw="CW デコーダと Pluto、HackRF、LMX2595 による CW 送信。送信中はテキストをリアルタイム表示します（送信済みの文字は黄色、送出中の文字は赤でモールス符号付き）。",
    h_fb='Pd4Pdx の改善に協力：フィードバック、階級、ランキング', fb='**ツール → フィードバックと階級**：モジュールの評価、手順付きの不具合報告、実際の運用テストの報告ができます。フィードバックごとにポイント（評価 1、コメント・提案 5、不具合・テスト 10）が入り、**階級**が Recluta から Generale まで上がり、**10 個のメダル**があります。**メリット：** あなたは階級・メダル・コールサイン入りの**賞状** PNG/PDF を得られ、プロジェクトはさまざまな機器・アンテナ・PC での実際のテストを受けて早く不具合を直せます。誰でも賞状とメダルをダウンロードできる[公開ランキング]({url})を見られます。**プライバシー：** 登録して送信を押すまで何も送られません。ランキングに出るのはコールサインとポイントのみで、選んだ場合だけです。',
    h_inst="インストール", inst="Windows 10/11：インストーラー `Pd4Pdx.Desktop.Setup.X.Y.Z.exe`（管理者権限不要）、または zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip` をダウンロードして展開し、`Pd4Pdx_Desktop.bat` を実行。ドライバーは `Installa_driver.bat`。Linux：`bash install_linux.sh`。",
    h_lic="ライセンス", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. `LICENSE` と `THIRD_PARTY.md` を参照してください。アマチュア無線の用途に限り、免許の範囲内でご使用ください。")
L["zh"] = dict(
    intro="面向 PC 的业余无线电 DATV 与窄带电台（**Windows 10/11 和 Linux**），采用 Pd4Pdx 风格。",
    b_tx="**DATV 发射** DVB-S / DVB-S2：**ESP32-C3 / S3 / C5** 板卡、**ADALM-Pluto** 或 **HackRF One**。",
    b_rx="**DATV 接收** DVB-S2：**RTL-SDR**、**ADALM-Pluto**、**SDRplay RSP** 或 **HackRF One**（QO-100 宽带频谱，点击即可调谐）。",
    b_nb="**窄带**：SSTV 收发、基于 RTTY 的 SSDV、CW 解码、CW 发射（LMX2595、Pluto、HackRF）、HSmodem 图像、**QO-100 窄带 SDR 接收机**（SSB / CW）。",
    b_sat="**卫星**：49 颗卫星的过境与多普勒、其发射机列表（SatNOGS DB）、**天线转台**（Prosistel D、Combi-Track）、跟踪信号的 **RX DSP MONITOR**、**SSTV AUTO** 程序。",
    b_mode="**操作模式**（MODE 行）：DATV QO-100、DATV TROPO（由网格定位对方台站、旋转器 GOTO、QSO 日志发送到 Log4OM / HRD Logbook / QARTest）、SSTV、SSDV、CW、话音：接收机、显示、频谱和 PTT 每次只属于一个模式。",
    b_lang="界面支持 **12 种语言**（设置 → 语言）。",
    ver="版本", full="完整文档见[英文 README](README.md)。",
    h_sat="卫星", sat="带搜索及模式、频段筛选的列表，按您的网格坐标显示当前方位/仰角和下次 AOS；所选卫星的位置、多普勒、下次过境以及已做多普勒校正的下行发射机。*更新轨道根数与发射机* 会下载 CelesTrak 轨道根数和 SatNOGS 发射机。",
    h_mon="RX DSP MONITOR", mon="双击某个发射机：接收机按多普勒校正并用合适的解调方式（FM、USB、LSB、CW）调到下行频率。**跟踪信号** 在预测频率 ±6 kHz（FM）或 ±3 kHz（SSB/CW）范围内锁定最强信号。点击频谱重新调谐，滚轮微调。",
    h_rot="天线转台", rot="Prosistel D（Wi-Fi 或 USB，仅方位）或 Combi-Track（方位 + 仰角）：对所选卫星执行 GOTO、STOP 和跟踪，并提前 5 分钟转到 AOS 方位。发送给控制器的只有位置查询、GOTO 和 STOP。",
    h_auto="SSTV AUTO", auto="自动接收下一颗 SSTV 卫星（多普勒，可选转台），若听不到 SSTV 则切换到下一颗，并把图像存入图库。",
    h_nb="QO-100 窄带 SDR 接收机", nb="点击窄带频谱即可通过 LNB 在该处以 USB、LSB、CW 或 FM 收听。",
    h_sstv="SSTV · SSDV", sstv="从声卡、文件或 SDR 接收（Martin、Scottie、Robot、PD；VIS 低至 0 dB，也可无 VIS），带遥测的图库，通过声卡、Pluto 或 HackRF（SSB）发射；发送时显示正在发出的行（SSTV）或数据包（SSDV）。",
    h_cw="CW", cw="CW 解码器以及使用 Pluto、HackRF 或 LMX2595 的 CW 发射：发射过程中实时显示文字（已发字符为黄色，当前字符为红色并附莫尔斯码）。",
    h_fb='帮助改进 Pd4Pdx：反馈、军衔与排行榜', fb='**工具 → 反馈与军衔**：为模块评分、报告带步骤的错误，或描述一次实际上空测试。每条反馈都有积分（评分 1，评论或建议 5，错误或测试 10），**军衔**从 Recluta 升到 Generale，共有 **10 枚奖章**。**好处：** 你获得军衔、奖章和带呼号的**奖状** PNG/PDF；项目获得不同设备、天线和电脑上的真实测试，更快修正错误；所有人都能看到[公开排行榜]({url})并下载奖状和奖章。**隐私：** 注册并按发送之前不会发出任何内容；排行榜只显示呼号和积分，且仅在你选择时显示。',
    h_inst="安装", inst="Windows 10/11：安装程序 `Pd4Pdx.Desktop.Setup.X.Y.Z.exe`（无需管理员权限），或 zip `Pd4Pdx_Desktop-vX.Y.Z-win64.zip`，解压后运行 `Pd4Pdx_Desktop.bat`；驱动用 `Installa_driver.bat` 安装。Linux：`bash install_linux.sh`。",
    h_lic="许可", lic="PolyForm Noncommercial 1.0.0 · **Pd4Pdx Desktop by IZ7PDX**. 见 `LICENSE` 和 `THIRD_PARTY.md`。仅限业余无线电用途，并须在您的执照范围内使用。")


BORN = {'it': 'Pd4Pdx Desktop è **appena nato**: funziona già, ma può migliorare molto con il tuo aiuto. Usa **Strumenti → Feedback e gradi** per segnalare errori, idee e collaudi.', 'de': 'Pd4Pdx Desktop ist **gerade erst geboren**: es funktioniert schon, kann aber mit Ihrer Hilfe noch viel besser werden. Nutzen Sie **Werkzeuge → Feedback und Dienstgrade** für Fehler, Ideen und Tests.', 'fr': "Pd4Pdx Desktop **vient de naître** : il fonctionne déjà, mais peut beaucoup s'améliorer avec votre aide. Utilisez **Outils → Feedback et grades** pour signaler erreurs, idées et essais.", 'es': 'Pd4Pdx Desktop **acaba de nacer**: ya funciona, pero puede mejorar mucho con tu ayuda. Usa **Herramientas → Feedback y grados** para informar de errores, ideas y pruebas.', 'pt': 'O Pd4Pdx Desktop **acabou de nascer**: já funciona, mas pode melhorar muito com a sua ajuda. Use **Ferramentas → Feedback e postos** para relatar erros, ideias e testes.', 'nl': 'Pd4Pdx Desktop is **net geboren**: het werkt al, maar kan met jouw hulp nog veel beter worden. Gebruik **Extra → Feedback en rangen** voor fouten, ideeën en tests.', 'pl': 'Pd4Pdx Desktop **dopiero się narodził**: już działa, ale z Twoją pomocą może być znacznie lepszy. Użyj **Narzędzia → Opinie i stopnie**, aby zgłaszać błędy, pomysły i testy.', 'cs': 'Pd4Pdx Desktop **se právě narodil**: už funguje, ale s vaší pomocí se může hodně zlepšit. Chyby, nápady a zkoušky hlaste přes **Nástroje → Zpětná vazba a hodnosti**.', 'ru': 'Pd4Pdx Desktop **только что родился**: он уже работает, но с вашей помощью может стать намного лучше. Сообщайте об ошибках, идеях и испытаниях через **Инструменты → Отзывы и звания**.', 'ja': 'Pd4Pdx Desktop は**生まれたばかり**です。すでに動作しますが、皆さんの協力で大きく改善できます。不具合・アイデア・運用テストは **ツール → フィードバックと階級** からお寄せください。', 'zh': 'Pd4Pdx Desktop **刚刚诞生**：已经可以使用，但在您的帮助下还能大幅改进。请通过 **工具 → 反馈与军衔** 报告错误、想法和测试结果。'}

# public page of the feedback server (Apps Script web app of the author)
FEEDBACK_PAGE = "https://script.google.com/macros/s/AKfycbxIhFOUISKT3NlHpPmaq3PzTaF8rhw9yaz9TgCjgxG8OXs4Bqly4uB4aVdgdGcfqggq/exec"


NEW = {'it': "**Novità 0.54-0.56**: DVB-S2 su tutte le bande terrestri da 4 m a 3 cm (3 cm anche in **3a armonica** con Pluto/HackRF: serve un filtro passa banda), monitor TX PROGRAM e RX affiancati, ON AIR a dissolvenza, **riduzione del rumore** NR 1/2/3 nel RX DSP MONITOR, dimensione del testo di ogni finestra (Ctrl +/-/0), **QSO SSTV** (nominativo letto dall'immagine ricevuta, CQ / risposta con miniatura / TNX QSO 73) e galleria di **QR code**, avviso «LNB spento?», spettro BATC sempre acceso nel WB, Pluto a 4,8 MS/s con il collegamento USB, S-meter corretto sui segnali continui.", 'de': '**Neu in 0.54-0.56**: DVB-S2 auf allen terrestrischen Bändern von 4 m bis 3 cm (3 cm auch über die **3. Harmonische** mit Pluto/HackRF: Bandpassfilter nötig), TX PROGRAM und RX-Monitor nebeneinander, ON AIR mit Überblendung, **Rauschminderung** NR 1/2/3 im RX DSP MONITOR, Textgröße je Fenster (Strg +/-/0), **SSTV-QSO** (Rufzeichen aus dem empfangenen Bild gelesen, CQ / Antwort mit Miniatur / TNX QSO 73) und **QR-Code**-Galerie, Warnung „LNB aus?“, BATC-Spektrum im WB immer an, Pluto mit 4,8 MS/s über USB, S-Meter bei Dauersignalen korrigiert.', 'fr': "**Nouveautés 0.54-0.56** : DVB-S2 sur toutes les bandes terrestres de 4 m à 3 cm (3 cm aussi en **3e harmonique** avec Pluto/HackRF : filtre passe-bande obligatoire), moniteurs TX PROGRAM et RX côte à côte, ON AIR en fondu, **réduction de bruit** NR 1/2/3 dans le RX DSP MONITOR, taille du texte par fenêtre (Ctrl +/-/0), **QSO SSTV** (indicatif lu dans l'image reçue, CQ / réponse avec vignette / TNX QSO 73) et galerie de **QR codes**, alerte « LNB éteint ? », spectre BATC toujours actif en WB, Pluto à 4,8 MS/s en USB, S-mètre corrigé sur les signaux continus.", 'es': '**Novedades 0.54-0.56**: DVB-S2 en todas las bandas terrestres de 4 m a 3 cm (3 cm también en **3.er armónico** con Pluto/HackRF: hace falta un filtro pasa banda), monitores TX PROGRAM y RX lado a lado, ON AIR con fundido, **reducción de ruido** NR 1/2/3 en el RX DSP MONITOR, tamaño del texto por ventana (Ctrl +/-/0), **QSO SSTV** (indicativo leído de la imagen recibida, CQ / respuesta con miniatura / TNX QSO 73) y galería de **códigos QR**, aviso «¿LNB apagado?», espectro BATC siempre activo en WB, Pluto a 4,8 MS/s por USB, S-meter corregido con señales continuas.', 'pt': '**Novidades 0.54-0.56**: DVB-S2 em todas as bandas terrestres de 4 m a 3 cm (3 cm também na **3.ª harmónica** com Pluto/HackRF: é preciso um filtro passa-banda), monitores TX PROGRAM e RX lado a lado, ON AIR com desvanecimento, **redução de ruído** NR 1/2/3 no RX DSP MONITOR, tamanho do texto por janela (Ctrl +/-/0), **QSO SSTV** (indicativo lido da imagem recebida, CQ / resposta com miniatura / TNX QSO 73) e galeria de **códigos QR**, aviso «LNB desligado?», espectro BATC sempre ativo no WB, Pluto a 4,8 MS/s por USB, S-meter corrigido em sinais contínuos.', 'nl': '**Nieuw in 0.54-0.56**: DVB-S2 op alle terrestrische banden van 4 m tot 3 cm (3 cm ook via de **3e harmonische** met Pluto/HackRF: bandfilter verplicht), TX PROGRAM- en RX-monitor naast elkaar, ON AIR met vervaging, **ruisonderdrukking** NR 1/2/3 in de RX DSP MONITOR, tekstgrootte per venster (Ctrl +/-/0), **SSTV-QSO** (roepnaam gelezen uit het ontvangen beeld, CQ / antwoord met miniatuur / TNX QSO 73) en **QR-code**-galerij, waarschuwing „LNB uit?”, BATC-spectrum in WB altijd aan, Pluto op 4,8 MS/s via USB, S-meter gecorrigeerd bij continue signalen.', 'pl': '**Nowości 0.54-0.56**: DVB-S2 na wszystkich pasmach naziemnych od 4 m do 3 cm (3 cm także na **3. harmonicznej** z Pluto/HackRF: wymagany filtr pasmowy), monitory TX PROGRAM i RX obok siebie, ON AIR z wygaszaniem, **redukcja szumu** NR 1/2/3 w RX DSP MONITOR, rozmiar tekstu dla każdego okna (Ctrl +/-/0), **QSO SSTV** (znak odczytany z odebranego obrazu, CQ / odpowiedź z miniaturą / TNX QSO 73) i galeria **kodów QR**, ostrzeżenie „LNB wyłączony?”, widmo BATC zawsze włączone w WB, Pluto 4,8 MS/s przez USB, poprawiony S-metr przy sygnałach ciągłych.', 'cs': '**Novinky 0.54-0.56**: DVB-S2 na všech pozemních pásmech od 4 m do 3 cm (3 cm také na **3. harmonické** s Pluto/HackRF: nutný pásmový filtr), monitory TX PROGRAM a RX vedle sebe, ON AIR s prolínáním, **potlačení šumu** NR 1/2/3 v RX DSP MONITOR, velikost textu pro každé okno (Ctrl +/-/0), **SSTV QSO** (značka přečtená z přijatého obrázku, CQ / odpověď s náhledem / TNX QSO 73) a galerie **QR kódů**, upozornění „LNB vypnutý?“, spektrum BATC ve WB vždy zapnuté, Pluto 4,8 MS/s přes USB, opravený S-metr u trvalých signálů.', 'ru': '**Новое в 0.54-0.56**: DVB-S2 на всех наземных диапазонах от 4 м до 3 см (3 см также на **3-й гармонике** с Pluto/HackRF: нужен полосовой фильтр), мониторы TX PROGRAM и RX рядом, ON AIR с плавным миганием, **шумоподавление** NR 1/2/3 в RX DSP MONITOR, размер текста для каждого окна (Ctrl +/-/0), **SSTV QSO** (позывной читается с принятой картинки, CQ / ответ с миниатюрой / TNX QSO 73) и галерея **QR-кодов**, предупреждение «LNB выключен?», спектр BATC в WB всегда включён, Pluto 4,8 MS/s по USB, исправлен S-метр на непрерывных сигналах.', 'ja': '**0.54〜0.56 の新機能**: 4 m から 3 cm までの全地上バンドで DVB-S2(3 cm は Pluto/HackRF の **第3高調波** でも可:バンドパスフィルター必須)、TX PROGRAM と RX モニターの横並び、ON AIR のフェード表示、RX DSP MONITOR の **ノイズリダクション** NR 1/2/3、ウィンドウごとの文字サイズ(Ctrl +/-/0)、**SSTV QSO**(受信画像からコールサインを読み取り、CQ / サムネイル付き返信 / TNX QSO 73)と **QR コード** ギャラリー、「LNB オフ?」の警告、WB で常に BATC スペクトラム、USB 接続の Pluto で 4.8 MS/s、連続信号での S メーター修正。', 'zh': '**0.54-0.56 新功能**：4 m 至 3 cm 所有地面波段支持 DVB-S2（3 cm 也可用 Pluto/HackRF 的 **三次谐波**：必须加带通滤波器），TX PROGRAM 与 RX 监视并排显示，ON AIR 渐变闪烁，RX DSP MONITOR **降噪** NR 1/2/3，每个窗口的文字大小（Ctrl +/-/0），**SSTV QSO**（从收到的图像读取呼号，CQ / 带缩略图回复 / TNX QSO 73）和 **二维码** 图库，“LNB 关闭？”提示，WB 中 BATC 频谱始终开启，USB 连接的 Pluto 4.8 MS/s，修正连续信号的 S 表。'}


def bar(code):
    out = []
    for c, name, fn in NAMES:
        out.append(name if c == code else f"[{name}]({fn})")
    return "*" + " · ".join(out) + "*"


def page(code):
    t = L[code]
    return f"""# Pd4Pdx Desktop by IZ7PDX

{bar(code)}

![Pd4Pdx Desktop](docs/img/main_en.png)

{t['intro']}

> 🐣 {BORN[code]}

- {t['b_tx']}
- {t['b_rx']}
- {t['b_nb']}
- {t['b_sat']}
- {t['b_mode']}
- {t['b_lang']}

{NEW[code]}

{t['ver']} **{VERSION}** · {t['full']}

## {t['h_sat']}

![Satellites](docs/img/satellites.png)

{t['sat']}

### {t['h_mon']}

![RX DSP MONITOR](docs/img/monitor_sdr.png)

{t['mon']}

### {t['h_rot']}

![ROTATOR](docs/img/rotator.png)

{t['rot']}

### {t['h_auto']}

![SSTV AUTO](docs/img/sstv_auto.png)

{t['auto']}

## {t['h_nb']}

![QO-100 NB](docs/img/nb_sdr.png)

{t['nb']}

## {t['h_sstv']}

| RX | TX | Gallery |
|---|---|---|
| ![SSTV RX](docs/img/sstv_rx.png) | ![SSTV TX](docs/img/sstv_tx.png) | ![Gallery](docs/img/sstv_gallery.png) |

![SSTV QSO](docs/img/sstv_qso.png)

{t['sstv']}

| MISSION CONTROL · UmKA-1 | APRS |
|---|---|
| ![MISSION CONTROL](docs/img/mission_control.png) | ![APRS](docs/img/aprs.png) |

## {t['h_cw']}

![CW TX](docs/img/cw_tx.png)

{t['cw']}

## {t['h_fb']}

{t['fb'].format(url=FEEDBACK_PAGE)}

| ![Feedback](docs/img/feedback.png) | ![Certificate](docs/img/certificate.png) |
|---|---|

## {t['h_inst']}

{t['inst']}

## {t['h_lic']}

{t['lic']}
"""


if __name__ == "__main__":
    for code, _name, fn in NAMES[1:]:
        with open(os.path.join(ROOT, fn), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(page(code))
        print("written", fn)
