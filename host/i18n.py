"""Languages of the GUI (v0.26.0: 12 languages, as PDX Beacon Studio). English text is the key; unknown text stays
English. Italian is complete (IT below); the other 10 languages translate the menus, keys and labels
(i18n_langs.tsv: en<TAB>de fr es pt nl pl cs ru ja zh), longer messages stay in English."""
import os

from qt import QtWidgets as W

# code, name shown in Settings (in its own language)
LANGUAGES = (("en", "English"), ("it", "Italiano"), ("de", "Deutsch"), ("fr", "Français"), ("es", "Español"),
             ("pt", "Português"), ("nl", "Nederlands"), ("pl", "Polski"), ("cs", "Čeština"), ("ru", "Русский"),
             ("ja", "日本語"), ("zh", "中文"))
_TSV_COLS = ("de", "fr", "es", "pt", "nl", "pl", "cs", "ru", "ja", "zh")

LANG = "en"

IT = {
    # HSmodem
    "HSmodem (DJ0ABR) · NB pictures": "HSmodem (DJ0ABR) · immagini NB", "HSmodem (DJ0ABR) · audio from the Pd4Pdx receivers": "HSmodem (DJ0ABR) · audio dai ricevitori Pd4Pdx",
    "Audio to HSmodem": "Audio verso HSmodem", "Open HSmodem (oscardata)": "Apri HSmodem (oscardata)", "audio level": "livello audio",
    "(speakers: only to listen)": "(altoparlanti: solo ascolto)", "Receiver error": "Errore del ricevitore",
    "Suppressed carrier (USB). AMSAT-DL multimedia beacon: 10489.995": "Portante soppressa (USB). Beacon multimediale AMSAT-DL: 10489,995",
    "HSmodem is not in sdr/hsmodem: run tools/get_hsmodem.py": "HSmodem non è in sdr/hsmodem: esegui tools/get_hsmodem.py",
    "No virtual audio cable found: install one (e.g. VB-Audio Virtual Cable), then choose 'CABLE Input' here and 'CABLE Output' as RX audio in oscardata -> Setup":
        "Nessun cavo audio virtuale: installane uno (es. VB-Audio Virtual Cable), poi scegli 'CABLE Input' qui e 'CABLE Output' come audio RX in oscardata -> Setup",
    "In oscardata -> Setup choose the twin input of the cable as RX audio (e.g. CABLE Output)": "In oscardata -> Setup scegli come audio RX l'ingresso gemello del cavo (es. CABLE Output)",
    "Receive only: Pd4Pdx does not transmit HSmodem": "Solo ricezione: Pd4Pdx non trasmette HSmodem",
    "Outside the receiver window: RX STOP and START to retune": "Fuori dalla finestra del ricevitore: RX STOP e START per risintonizzare",
    "oscardata started (it starts hsmodem.exe by itself)": "oscardata avviato (avvia da solo hsmodem.exe)",
    # IP CAM (RTSP)
    "no audio (silence will be sent)": "nessun audio (verrà inviato silenzio)", "secondary stream": "flusso secondario", "main stream": "flusso principale",
    "Wrong user or password (401 Unauthorized)": "Utente o password errati (401 Unauthorized)",
    "Access refused by the camera (403)": "Accesso rifiutato dalla telecamera (403)",
    "Stream path not found on the camera (404): check the path": "Percorso del flusso non trovato (404): controlla il percorso",
    "Connection refused: the camera is on but the RTSP port is closed (check port and RTSP enabled)": "Connessione rifiutata: la telecamera risponde ma la porta RTSP è chiusa (controlla porta e RTSP attivo)",
    "No answer from the camera: check address, port and network": "Nessuna risposta dalla telecamera: controlla indirizzo, porta e rete",
    "Camera unreachable from this computer (network)": "Telecamera non raggiungibile da questo computer (rete)",
    "The camera answered but the stream cannot be read (unsupported codec?)": "La telecamera risponde ma il flusso non si legge (codec non supportato?)",
    "No video stream from the camera": "Nessun flusso video dalla telecamera",
    "IP CAM": "IP CAM", "Cameras…": "Telecamere…", "Stream": "Flusso", "Secondary stream (lighter)": "Flusso secondario (più leggero)",
    "The camera's second, smaller stream: less CPU to decode": "Il secondo flusso della telecamera, più piccolo: meno CPU per decodificarlo",
    "From the camera": "Dalla telecamera", "TEST": "PROVA", "Check": "Verifica",
    "Connects to the camera (no TX): picture, codec, resolution, audio, errors": "Si collega alla telecamera (senza TX): immagine, codec, risoluzione, audio, errori",
    "Add / change cameras: name, address, port, path, user, password (local file only)": "Aggiungi / modifica telecamere: nome, indirizzo, porta, percorso, utente, password (solo file locale)",
    "(no camera: press Cameras…)": "(nessuna telecamera: premi Telecamere…)", "Testing the camera…": "Prova della telecamera…",
    "no picture": "nessuna immagine", "ERROR": "ERRORE", "IP CAM (RTSP) cameras": "Telecamere IP CAM (RTSP)",
    "New": "Nuova", "Delete": "Elimina", "Name": "Nome", "Address": "Indirizzo", "Port": "Porta",
    "Path (main stream)": "Percorso (flusso principale)", "Path (secondary stream)": "Percorso (flusso secondario)",
    "User": "Utente", "Password": "Password", "Save": "Salva", "Saved": "Salvata",
    "TEST main": "PROVA principale", "TEST secondary": "PROVA secondario",
    "(saved: leave empty to keep it)": "(salvata: lascia vuoto per tenerla)",
    "Any character is allowed: '@' and ':' are encoded in the URL (%40, %3A)": "Qualsiasi carattere: '@' e ':' sono codificati nell'URL (%40, %3A)",
    "The password is kept only in this local file, never in logs or on screen:": "La password resta solo in questo file locale, mai nel log o a schermo:",
    # header and actions
    "Stopped": "Fermo", "Starting…": "Avvio…", "On air": "In aria", "Stopping…": "Arresto…",
    "Pd4Pdx Desktop is already open. Two copies together retune the same receivers and transmitters.":
        "Pd4Pdx Desktop è già aperto. Due copie insieme risintonizzano gli stessi ricevitori e trasmettitori.",
    "Pluto retuned by another program": "Pluto risintonizzata da un altro programma",
    "click TX to choose the TX band": "clic su TX per scegliere la banda TX",
    "click RX to choose the RX band": "clic su RX per scegliere la banda RX",
    "TX band": "Banda TX", "RX band": "Banda RX",
    "Band not changed: {w} is on the air (PTT STOP first)": "Banda non cambiata: {w} è in onda (prima PTT STOP)",
    "TX {f:.3f} MHz: the chosen TX board does not transmit DATV on this band":
        "TX {f:.3f} MHz: la scheda TX scelta non trasmette DATV su questa banda",
    "Refresh": "Aggiorna", "BATC bandplan": "Band plan BATC", "Monitor": "Monitor", "Settings": "Impostazioni",
    "Start": "Avvia", "Stop": "Ferma", "Apply / Restart": "Applica / Riavvia",
    "Load profile": "Carica profilo", "Save profile": "Salva profilo", "Stop TX on close": "Ferma la TX alla chiusura",
    "Clear log": "Pulisci log", "Save log": "Salva log", "Browse": "Sfoglia", "Cal file": "File di taratura",
    "TX: stopped": "TX: ferma", "Buffer: —": "Buffer: —", "Auto · Espressif USB": "Auto · USB Espressif",
    # TX group
    "Source": "Sorgente", "TX MHz": "TX MHz", "Mod": "Modulazione", "Standard": "Standard", "FEC": "FEC",
    "SR kS/s": "SR kS/s", "Frame": "Frame", "Pilots": "Piloti", "PL": "PL", "Level": "Livello", "PPM": "PPM",
    "Time s": "Durata s", "PA enable": "Abilita PA", "Auto": "Auto", "Until Stop": "Fino a Stop",
    "Normal": "Normale", "Short": "Corto", "Unit (SDRangel)": "Unitario (SDRangel)", "Outer ring": "Anello esterno",
    "GPIO3 · high during TX · Apply/Restart": "GPIO3 · alto durante la TX · Applica/Riavvia",
    "Relative to the default level for this modulation (0 dB).": "Rispetto al livello predefinito della modulazione (0 dB).",
    # source group
    "Video file": "File video", "TS file": "File TS", "TS URL": "URL TS", "Camera": "Camera", "Test": "Monoscopio",
    "Null TS": "TS vuoto", "Carrier": "Portante", "Device": "Dispositivo", "Size": "Dimensione", "Cam FPS": "FPS camera",
    "Format": "Formato", "Audio": "Audio", "Audio device": "Dispositivo audio", "Silence": "Silenzio",
    "Auto (device)": "Auto (dispositivo)", "Service name": "Nome servizio", "Service provider": "Fornitore servizio",
    "Width px": "Larghezza px", "Video kb/s": "Video kb/s", "FPS": "FPS", "Encoder": "Encoder",
    "TS files keep their service metadata.": "I file TS mantengono i propri dati di servizio.",
    "Symbol rate in kS/s": "Symbol rate in kS/s",
    "DirectShow: webcam, OBS Virtual Camera, NDI Webcam, HDMI grabber": "DirectShow: webcam, OBS Virtual Camera, NDI Webcam, scheda HDMI",
    "H.265 needs a receiver with HEVC decoding (MiniTiouner, Ryde, recent players).\nNVENC needs an NVIDIA GPU.":
        "H.265 richiede un ricevitore che decodifichi HEVC (MiniTiouner, Ryde, lettori recenti).\nNVENC richiede una GPU NVIDIA.",
    "Dark / light look": "Aspetto", "Show the PROGRAM / PREVIEW window": "Mostra la finestra PROGRAM / PREVIEW",
    # monitor
    "PROGRAM monitor": "Monitor PROGRAM", "NO SIGNAL": "NESSUN SEGNALE", "● PROGRAM — ON AIR": "● PROGRAM — IN ARIA",
    "PREVIEW — NO TX": "PREVIEW — SENZA TX", "WAITING FOR VIDEO…": "IN ATTESA DEL VIDEO…",
    "Show program during TX": "Mostra il programma durante la TX", "Test source (no TX)": "Prova sorgente (senza TX)",
    "Stop test": "Ferma prova", "Source test (no TX)": "Prova sorgente (senza TX)", "Source test": "Prova sorgente", "TS copy": "copia TS",
    # band plan
    "QO-100 WB · click a channel to set TX": "QO-100 WB · clic su un canale per impostare la TX",
    "TX MHz ": "TX MHz", "DL MHz": "DL MHz", "Beacon": "Beacon", "local frequency": "frequenza locale",
    "Green: preferred narrow section": "Verde: sezione stretta preferita",
    # dynamic
    "Setup": "Impostazione", "Output": "Uscita", "video": "video", "audio": "audio", "TS limit": "Limite TS",
    "no re-encoding": "senza ricodifica", "Check TX settings": "Controlla le impostazioni TX",
    "TX error · see log": "Errore TX · vedi log", "Source test failed · see log": "Prova sorgente fallita · vedi log",
    "Check WB channel": "Controlla il canale WB", "Start anyway?": "Avviare comunque?",
    "TX unresponsive; stopping.": "La TX non risponde: arresto forzato.",
    # settings dialog
    "Language": "Lingua", "Zoom": "Ingrandimento", "Theme": "Tema", "Restart now": "Riavvia ora",
    "Zoom and language are applied when the program restarts.": "Ingrandimento e lingua si applicano al riavvio del programma.",
    "Restart is not possible during TX: the change will apply at the next start.":
        "Durante la TX non si può riavviare: la modifica vale dal prossimo avvio.",
    "Pd4Pdx (retro CRT)": "Pd4Pdx (retro CRT)", "Dark": "Scuro", "Light": "Chiaro", "Close": "Chiudi",
    # board and spectrum (IZ7PDX edition)
    "Board": "Scheda", "Spectrum": "Spettro",
    "ESP32-C3 (SP8ESA firmware)": "ESP32-C3 (firmware SP8ESA)", "ESP32-S3 (ESP32_PDX_DATV firmware)": "ESP32-S3 (firmware ESP32_PDX_DATV)",
    "ESP32-C5 (13 + 6 cm)": "ESP32-C5 (13 + 6 cm)",
    "QO-100 WB (2401–2410 MHz)": "QO-100 WB (2401–2410 MHz)", "13 cm full band (2300–2450 MHz)": "Banda 13 cm intera (2300–2450 MHz)",
    "6 cm full band (5650–5850 MHz, ESP32-C5)": "Banda 6 cm intera (5650–5850 MHz, ESP32-C5)",
    "13 cm · 2300–2450 MHz · click to set TX": "13 cm · 2300–2450 MHz · clic per impostare la TX",
    "6 cm · 5650–5850 MHz · click to set TX": "6 cm · 5650–5850 MHz · clic per impostare la TX",
    "All modes": "Tutti i modi", "NB · EME": "Banda stretta · EME", "All modes · ATV / DATV": "Tutti i modi · ATV / DATV",
    "Wideband data": "Dati a larga banda", "QO-100 WB uplink": "Uplink QO-100 WB", "Satellite": "Satellite",
    "Sat uplink · ATV": "Uplink sat · ATV", "Digital · wideband": "Digitale · larga banda", "ATV": "ATV", "NB": "Banda stretta",
    "outside this view": "fuori da questa vista", "This board cannot transmit on this band": "Questa scheda non trasmette su questa banda",
    "IARU R1, indicative: check your national plan": "IARU R1, indicativo: verifica il piano nazionale",
    "IARU Region 1 segments, indicative: check your national band plan": "Segmenti IARU Regione 1, indicativi: verifica il band plan nazionale",
    "Frequency outside the bands of the selected board": "Frequenza fuori dalle bande della scheda scelta",
    "Modulation not supported by the selected board": "Modulazione non supportata dalla scheda scelta",
    "TX PROGRAM monitor": "Monitor TX PROGRAM", "RX monitor": "Monitor RX", "TX PROGRAM · RX monitor": "Monitor TX PROGRAM · RX",
    "RX — NO SIGNAL": "RX — NESSUN SEGNALE", "RX: coming in a future version": "RX: in una prossima versione",
    "no data": "nessun dato", "PSK SYMBOLS": "SIMBOLI PSK", "IQ RAW": "IQ GREZZI",
    "QO-100 NB (2400.0–2400.5 MHz, narrow signals)": "QO-100 NB (2400,0–2400,5 MHz, segnali stretti)",
    "QO-100 NB · 2400.000–2400.500 MHz · narrow signals only": "QO-100 NB · 2400,000–2400,500 MHz · solo segnali stretti",
    "Beacon CW": "Beacon CW", "CW": "CW", "NB digital · FT8": "Digitali stretti · FT8", "Digital": "Digitali", "SSB": "SSB",
    "Beacon BPSK": "Beacon BPSK", "Mixed · experimental": "Misto · sperimentale", "FT8": "FT8", "BPSK beacon": "Beacon BPSK",
    "Narrow signals only (CW, SSB, FT8, SSTV… in a future version): DATV is not allowed in the NB transponder":
        "Solo segnali stretti (CW, SSB, FT8, SSTV… in una prossima versione): la DATV non è ammessa nel transponder NB",
    "QO-100 NB (2400.000–2400.500 MHz): narrow signals only, no DATV": "QO-100 NB (2400,000–2400,500 MHz): solo segnali stretti, niente DATV",
    "Symbol rate outside the range of the selected board": "Symbol rate fuori dai limiti della scheda scelta",
    "Antenna and sequencer (ESP32-C5)…": "Antenna e sequencer (ESP32-C5)…",
    "Antenna and sequencer (ESP32-C5)": "Antenna e sequencer (ESP32-C5)",
    "PCB (ceramic antenna)": "PCB (antenna ceramica)", "RF output": "Uscita RF",
    "Sequencer on (relays follow TX and RX)": "Sequencer acceso (i relè seguono TX e RX)",
    "Output": "Uscita", "Used": "Usata", "PTT IN": "PTT IN", "PTT OUT": "PTT OUT", "PREAMP 1": "PREAMP 1",
    "PREAMP 2": "PREAMP 2", "EXTRA": "EXTRA",
    "on in TX (e.g. PA supply: last on, first off)": "accesa in TX (es. alimentazione del PA: ultima ad accendersi, prima a spegnersi)",
    "on in RX": "accesa in RX",
    "d1: preamplifiers off → K2": "d1: preamplificatori spenti → K2", "d2: K2 → K1": "d2: K2 → K1",
    "d3: K1 → K5": "d3: K1 → K5", "d4: K5 → RF": "d4: K5 → RF",
    "Return to RX after the TX": "Ritorno in RX dopo la TX",
    "Outputs active HIGH, add external pull-downs: at rest (board off or rebooting) the station is in RX with the PA off. RX → TX: preamplifiers off, d1, K2, d2, K1, d3, K5, d4, RF; TX → RX in reverse order. Sent to the board at every TX start, which keeps them.":
        "Uscite attive ALTE, con pull-down esterni: a riposo (scheda spenta o in riavvio) la stazione è in RX con il PA spento. RX → TX: preamplificatori spenti, d1, K2, d2, K1, d3, K5, d4, RF; TX → RX in ordine inverso. Inviate alla scheda a ogni avvio della TX, che le conserva.",
    "Station: five different GPIO among 0 1 3 4 5 6 8 9 10 23 24 25": "Stazione: cinque GPIO diversi tra 0 1 3 4 5 6 8 9 10 23 24 25",
    "Station: delays 0..1000 ms, return to RX 0..3000 ms": "Stazione: ritardi 0..1000 ms, ritorno in RX 0..3000 ms",
    "Credits and license": "Crediti e licenza", "Callsign (QRZ)": "Nominativo (QRZ)",
    "RF output 13 cm": "Uscita RF 13 cm", "RF output 6 cm": "Uscita RF 6 cm",
    "None (TX only)": "Nessuna (solo TX)",
    "Board for the reception (full duplex with two USB boards): RX in a future version":
        "Scheda per la ricezione (full duplex con due schede USB): la RX arriva in una prossima versione",
    "Simulation (no RF)": "Simulazione (senza RF)", "RTL-SDR (RTL2832U)": "RTL-SDR (RTL2832U)",
    "ESP32-C5 13 cm (RX USB, coming)": "ESP32-C5 13 cm (RX USB, in arrivo)",
    "RX START": "RX START", "RX STOP": "RX STOP", "RX stopped": "RX ferma",
    "RX — SPECTRUM (demodulator in RX-3)": "RX — SPETTRO (demodulatore in RX-3)",
    "Downlink frequency (with an LNB: the RTL tunes downlink - LNB LO, set in Settings)":
        "Frequenza di downlink (con un LNB la RTL si sintonizza su downlink − LO del LNB, in Impostazioni)",
    "RTL frequency outside 24..1766 MHz": "Frequenza della RTL fuori da 24..1766 MHz",
    "ESP32-C5 reception: phase RX-4 (not yet available)": "Ricezione con l'ESP32-C5: fase RX-4 (non ancora disponibile)",
    "0 = no LNB: the RTL tunes the frequency itself": "0 = senza LNB: la RTL si sintonizza sulla frequenza stessa",
    "ADALM-Pluto": "ADALM-Pluto", "SDRplay (SoapySDR)": "SDRplay (SoapySDR)", "ADALM-Pluto (RX and TX)": "ADALM-Pluto (RX e TX)",
    "ADALM-Pluto: address": "ADALM-Pluto: indirizzo", "ADALM-Pluto: RX gain": "ADALM-Pluto: guadagno RX",
    "ADALM-Pluto: TX level": "ADALM-Pluto: livello TX", "Automatic (AGC)": "Automatico (AGC)",
    "TX attenuation of the Pluto: 0 dB = full power (about +7 dBm), -89.75 dB = minimum":
        "Attenuazione TX della Pluto: 0 dB = piena potenza (circa +7 dBm), -89,75 dB = minimo",
    "SDRplay: antenna input": "SDRplay: ingresso antenna", "Antenna": "Antenna", "RSPdx input: A and B up to 2 GHz (bias-T only on B), C up to 200 MHz": "Ingresso della RSPdx: A e B fino a 2 GHz (bias-T solo su B), C fino a 200 MHz", "SDRplay: LNA state": "SDRplay: stato LNA", "LNA state: 0 = most gain, 20 = most attenuation; raise it if a strong LNB overloads the RSP": "Stato LNA: 0 = guadagno massimo, 20 = attenuazione massima; alzalo se un LNB forte satura la RSP", "minimum": "minimo", "SDRplay: no RSP found (USB cable, or SDRconnect/SDRuno holding it)": "SDRplay: nessuna RSP trovata (cavo USB, oppure la tiene SDRconnect/SDRuno)", "SDRplay: the SDRplay API service does not answer: start \"SDRplay API Service\" (services.msc) or reboot the PC; close SDRconnect/SDRuno if they hold the RSP": "SDRplay: il servizio della SDRplay API non risponde: avvia \"SDRplay API Service\" (services.msc) o riavvia il PC; chiudi SDRconnect/SDRuno se tengono la RSP", "SDRplay: RX gain": "SDRplay: guadagno RX",
    "Pluto frequency outside 70..6000 MHz": "Frequenza della Pluto fuori da 70..6000 MHz",
    "SDRplay frequency outside 0..2000 MHz": "Frequenza dell'SDRplay fuori da 0..2000 MHz",
    "SCAN needs the RTL-SDR, the Pluto (or the simulation) as RX source":
        "La SCANSIONE richiede come sorgente RX la RTL-SDR, la Pluto (o la simulazione)",
    "SCAN needs the RTL-SDR, the Pluto, the SDRplay (or the simulation) as RX source":
        "Lo spettro richiede come ricevitore la RTL-SDR, la Pluto, l'SDRplay (o la simulazione)",
    "On air: PTT STOP before changing board (or turn on SWAP: stop and restart on the new board)":
        "In onda: PTT STOP prima di cambiare scheda (oppure SWAP attivo: ferma e riparte sulla nuova scheda)",
    "SWAP: transmission restarted on": "SWAP: trasmissione ripartita su",
    "RX stopped: new receiver chosen (SWAP off)": "RX fermato: scelto un nuovo ricevitore (SWAP spento)",
    "TX and RX synchronised by the slots (TX⇄RX) or free": "TX e RX sincronizzati dagli slot (TX⇄RX) oppure liberi",
    "SWAP on: choosing another TX board while on air stops it and restarts on the new one, another RX receiver restarts the RX on it. Off: TX change refused, RX stopped":
        "SWAP acceso: scegliendo un'altra scheda TX in onda la TX si ferma e riparte sulla nuova, un altro ricevitore RX fa ripartire l'RX su di esso. Spento: cambio TX rifiutato, RX fermato",
    "TX⇄RX SYNC": "TX⇄RX SYNC", "TX · RX FREE": "TX · RX LIBERI", "SWAP ON": "SWAP ON", "SWAP OFF": "SWAP OFF",
    "TX board changed while on air: stop and restart on the new board":
        "Scheda TX cambiata in onda: ferma e riparti sulla nuova scheda",
    "RX receiver changed while receiving: restart the RX on it (off: RX stopped)":
        "Ricevitore RX cambiato in ricezione: riparti con l'RX su di esso (spento: RX fermato)",
    "Station on air without a program (F5OEO filler only)": "Stazione in onda senza programma (solo riempimento F5OEO)",
    "Station on air without a program (null packets only)": "Stazione in onda senza programma (solo pacchetti nulli)",
    "LOCK and TS are fine: there is no video or audio to show": "LOCK e TS corretti: non c'è video né audio da mostrare",
    "Level: with the ESP32 boards the new level is used at the next PTT":
        "Livello: con le schede ESP32 il nuovo livello vale dal prossimo PTT",
    "TX spectrum: waiting for the transmission": "Spettro TX: in attesa della trasmissione",
    "Pluto: real DAC samples": "Pluto: campioni reali del DAC",
    "PTT OFF · preview of the settings": "PTT OFF · anteprima delle impostazioni",
    "ESP32: computed from the symbols sent": "ESP32: calcolato dai simboli inviati",
    "no data for": "nessun dato da", "attenuation": "attenuazione",
    "PTT: press to transmit, press again to stop": "PTT: premi per trasmettere, premi di nuovo per fermare",
    "PLAYER": "PLAYER",
    "SDRplay busy with the RX on the WB: this spectrum after RX STOP":
        "SDRplay occupata dall'RX sul WB: questo spettro dopo RX STOP",
    "Spectrum of the NB transponder (receiving NB signals: a future version)":
        "Spettro del transponder NB (la ricezione dei segnali NB: in una versione futura)",
    "NB: spectrum only (NB reception in a future version)": "NB: solo spettro (ricezione NB in una versione futura)",
    "RX signal ended: back to the whole spectrum (PLAY)":
        "Segnale RX finito: torno allo spettro completo (PLAY)",
    "Pluto transmitting above 1500 kS: its RX would change the TX clock, spectrum stopped until the end of the TX":
        "Pluto in TX sopra 1500 kS: il suo RX cambierebbe il clock della TX, spettro fermo fino alla fine della TX",
    "View": "Visualizza", "Tools": "Strumenti", "CW TX (LMX2595 · Pluto · HackRF)": "CW TX (LMX2595 · Pluto · HackRF)", "CW RX (decoder)": "CW RX (decodifica)", "Log": "Log", "TX PROGRAM · RX monitor": "TX PROGRAM · monitor RX",
    "Information over the RX video": "Informazioni sul video RX", "Sounds": "Suoni", "On": "Attivi", "Volume": "Volume",
    "NONE": "NESSUNO", "DING": "DING", "DOUBLE": "DOPPIO", "THREE TONES": "TRE TONI", "BELL": "CAMPANA",
    "ALARM": "ALLARME", "WHOOSH": "SOFFIO", "LOW": "BASSO", "TIC": "TIC", "FLIPT": "FLIPT",
    "Key": "Tasto", "Page / menu": "Pagina / menu", "Slot change": "Cambio slot", "RX lock": "Aggancio RX",
    "RX lock lost": "Aggancio RX perso", "TX on": "TX accesa", "TX off": "TX spenta",
    "SCAN: whole transponder with the RX receiver · click a signal to receive it":
        "SCAN: tutto il transponder con il ricevitore RX · clic su un segnale per riceverlo",
    "SCAN with {a} · RX with {b}: different receivers": "SCAN con {a} · RX con {b}: ricevitori diversi",
    "Sweep the whole WB transponder with the RX receiver (stops the RX)": "Scansione di tutto il transponder WB con il ricevitore RX (ferma l'RX)",
    "Linked: a click on a band plan slot also tunes the RX there, a click on a received signal also sets the TX slot and SR (never while transmitting)":
        "Collegati: un clic su uno slot del band plan sintonizza lì anche l'RX, un clic su un segnale ricevuto imposta anche lo slot e l'SR della TX (mai durante la trasmissione)",
    "RX DL": "RX DL", "Signal": "Segnale", "click to receive": "clic per riceverlo",
    "Click a signal to centre the RX on it": "Clic su un segnale per centrare l'RX",
    "SCAN needs the RTL-SDR (or the simulation) as RX source": "La SCAN richiede la RTL-SDR (o la simulazione) come sorgente RX",
    "RX on the beacon (or outside the WB uplink): the TX slot is not moved": "RX sul beacon (o fuori dall'uplink WB): lo slot TX non viene spostato",
    "Scanning…": "Scansione…", "Scan stopped": "Scansione fermata",
    "RX: video decoding": "RX: decodifica video","CPU": "CPU", "GPU NVIDIA (CUDA / NVDEC)": "GPU NVIDIA (CUDA / NVDEC)",
    "GPU D3D11 (any card)": "GPU D3D11 (qualsiasi scheda)",
    "Video decoding of the RX monitor (from the next RX START). The DVB-S2 demodulator (leandvb) always runs on the CPU.":
        "Decodifica del video del monitor RX (dal prossimo RX START). Il demodulatore DVB-S2 (leandvb) lavora sempre sulla CPU.",
    "RX: external player UDP port": "RX: porta UDP del player esterno",
    "Local UDP port of the external player (VLC: udp://@127.0.0.1:port)":
        "Porta UDP locale del player esterno (VLC: udp://@127.0.0.1:porta)",
    "Player": "Player", "Show the received TS in an external window (with audio) or in VLC":
        "Mostra il TS ricevuto in una finestra esterna (con audio) o in VLC",
    "External window with audio (ffplay)": "Finestra esterna con audio (ffplay)",
    "Pd4Pdx window with telemetry (external monitor)": "Finestra Pd4Pdx con telemetria (monitor esterno)",
    "Right click: telemetry on/off · double click or F: full screen · Esc: window":
        "Tasto destro: telemetria sì/no · doppio clic o F: schermo intero · Esc: finestra",
    "Right click: telemetry and spectrum on/off · double click or F: full screen · Esc: window":
        "Tasto destro: telemetria e spettro sì/no · doppio clic o F: schermo intero · Esc: finestra",
    "Start the transmission (while on air: apply the changes and restart)":
        "Avvia la trasmissione (in TX: applica le modifiche e riavvia)",
    "Continuous spectrum of the whole WB transponder (with the panorama receiver)":
        "Spettro continuo di tutto il transponder WB (con il ricevitore del panorama)",
    "Grey = spectrum of {age} ago (scan stopped) · PLAY to renew it":
        "Grigio = spettro di {age} fa (scansione ferma) · PLAY per aggiornarlo",
    "Same as the RX": "Lo stesso dell'RX",
    "The spectrum starts by itself (PLAY above) · click a signal to receive it":
        "Lo spettro parte da solo (PLAY in alto) · clic su un segnale per riceverlo",
    "BATC online · Goonhilly": "BATC online · Goonhilly",
    "Automatic (SDRplay wide, else BATC online, else the RX)":
        "Automatico (SDRplay largo, altrimenti BATC online, altrimenti l'RX)",
    "BATC online (internet)": "BATC online (internet)",
    "BATC online spectrum not available ({e}): local receiver":
        "Spettro BATC online non disponibile ({e}): ricevitore locale",
    "With the same receiver the spectrum stops while the RX decodes (one tuner); with a second receiver on the LNB (splitter) the spectrum stays continuous during the RX. Automatic: with the RTL or the Pluto the WB spectrum comes from the BATC online monitor (Goonhilly) when internet is there, so it never stops":
        "Con lo stesso ricevitore lo spettro si ferma mentre l'RX decodifica (un solo sintonizzatore); con un secondo ricevitore sul LNB (splitter) lo spettro resta continuo anche durante l'RX. Automatico: con la RTL o la Pluto lo spettro WB arriva dal monitor online della BATC (Goonhilly) quando c'è internet, così non si ferma mai",
    "With the same receiver the spectrum stops while the RX decodes (one tuner); with a second receiver on the LNB (splitter) the spectrum stays continuous during the RX":
        "Con lo stesso ricevitore lo spettro si ferma mentre l'RX decodifica (un solo sintonizzatore); con un secondo ricevitore sul LNB (splitter) lo spettro resta continuo anche durante l'RX",
    "RX: spectrum (PLAY) receiver": "RX: ricevitore dello spettro (PLAY)",
    "Start the spectrum (PLAY) when the program starts": "Avvia lo spettro (PLAY) all'avvio del programma",
    "Simulation": "Simulazione",
    "TX frequency (uplink)": "Frequenza TX (uplink)", "RX frequency (downlink)": "Frequenza RX (downlink)",
    "UDP output only (other players)": "Solo uscita UDP (altri player)",
    "Close the external player": "Chiudi il player esterno", "External player": "Player esterno",
    "Play automatically in the player window": "Riproduci automaticamente nella finestra player",
    "At the first LOCK the received audio/video opens by itself in the last player chosen (ffplay or VLC); "
    "if you close the window it stays closed until the next RX START":
        "Al primo LOCK l'audio/video ricevuto si apre da solo nell'ultimo player scelto (ffplay o VLC); "
        "se chiudi la finestra resta chiusa fino al prossimo RX START",
    "RTL busy: another program (SDR#, DVBS GUI...) is using it, or it was not released yet":
        "RTL occupata: la usa un altro programma (SDR#, DVBS GUI...) o non è stata ancora rilasciata",
    "Start the RX first: the external player shows the received TS": "Avvia prima l'RX: il player esterno mostra il TS ricevuto",
    "VLC not found: install it or use the external window": "VLC non trovato: installalo o usa la finestra esterna",
    "RX: LNB LO": "RX: LO del LNB","RX: RTL gain": "RX: guadagno RTL", "RX: RTL correction": "RX: correzione RTL",
    "not connected": "non collegata", "unknown board": "scheda sconosciuta", "No ESP32 board on USB": "Nessuna scheda ESP32 sulla USB",
    "Identify (opens the port: the board restarts)": "Identifica (apre la porta: la scheda si riavvia)",
    "It is the": "È la", "Forget this board": "Dimentica questa scheda", "Refresh": "Aggiorna",
    "USB boards: identify an unknown board, assign it, refresh": "Schede USB: identifica una scheda sconosciuta, assegnala, aggiorna",
    "unknown chip": "chip sconosciuto", "not identified": "non identificata",
    "not connected or not identified (USB ▾ menu)": "non collegata o non identificata (menu USB ▾)",
    "Silence (no audio)": "Silenzio (nessun audio)", "not found": "non trovato", "Audio level": "Livello audio",
    "Level of the audio input (peak, dBFS)": "Livello dell'ingresso audio (picco, dBFS)", "ESP32-C5 13 cm": "ESP32-C5 13 cm",
    "Simulation DVB-S2 (no RF)": "Simulazione DVB-S2 (senza RF)", "RX — SEARCHING DVB-S2…": "RX — RICERCA DVB-S2…",
    "● RX — LOCK": "● RX — AGGANCIATO", "RX — SPECTRUM ONLY (no leandvb)": "RX — SOLO SPETTRO (manca leandvb)",
    "dropped": "persi", "yes": "sì", "no": "no",
    "connected": "collegata", "absent": "assente", "TX with": "TX con", "RX with": "RX con", "also TX": "anche in TX",
    "SDRconnect?": "manca SDRconnect", "no RF": "senza RF",
    "receiver through the LNB (LNB LO in Settings)": "ricevitore dietro il LNB (LO del LNB in Impostazioni)",
    "it can receive while it transmits (full duplex)": "può ricevere mentre trasmette (full duplex)",
    "Audio of the received signal on the PC speakers (silent while an external player is open)":
        "Audio del segnale ricevuto sulle casse del PC (tace quando è aperto un player esterno)",
    "RX audio volume": "Volume dell'audio RX",
    "through the SDRplay API 3.x":"tramite la SDRplay API 3.x", "API?": "manca API",
    "SDRplay: install the SDRplay API 3.x (sdrplay.com, Downloads, API): SDRconnect alone does not give the IQ to other programs":
        "SDRplay: installa la SDRplay API 3.x (sdrplay.com, Downloads, API): SDRconnect da solo non passa l'IQ agli altri programmi",
    "General": "Generale", "Transmission (TX)": "Trasmissione (TX)", "Reception (RX)": "Ricezione (RX)",
    "Station": "Stazione", "TX board": "Scheda TX", "LNB and spectrum": "LNB e spettro", "Connection": "Collegamento",
    "System sounds": "Suoni di sistema", "Receiver change": "Cambio di ricevitore", "Video and player": "Video e player",
    "Gain": "Guadagno", "Frequency correction": "Correzione di frequenza", "Video decoding": "Decodifica video",
    "External player UDP port": "Porta UDP del player esterno", "Address": "Indirizzo", "RX gain": "Guadagno RX",
    "TX level": "Livello TX", "Antenna input": "Ingresso antenna", "LNA state": "Stato LNA",
    "Sound of every event": "Suono di ogni evento", "Band plan view": "Vista del band plan", "Look": "Aspetto",
    "Interface": "Interfaccia", "Serial port": "Porta seriale", "Reference": "Riferimento",
    "Reference frequency": "Frequenza di riferimento", "XO correction": "Correzione del quarzo",
    "LNB LO": "LO del LNB", "Spectrum (PLAY) receiver": "Ricevitore dello spettro (PLAY)",
    "Raspberry Pi Pico (VID 2E8A) with the USBDAALBFER firmware; the same port SATSAGEN uses (one program at a time)":
        "Raspberry Pi Pico (VID 2E8A) con il firmware USBDAALBFER; la stessa porta usata da SATSAGEN (un programma alla volta)",
    "SSTV RX (decoder)": "SSTV RX (decodifica)", "WAV file…": "File WAV…",
    "Waiting for a VIS code (start of an SSTV picture)": "In attesa di un codice VIS (inizio di un'immagine SSTV)",
    "WAV at full speed": "WAV a piena velocità", "waiting for a VIS code": "in attesa di un codice VIS",
    "Audio frequency now: 1200 sync, 1500 black, 2300 white, 1900 leader of the VIS":
        "Frequenza audio adesso: 1200 sincronismo, 1500 nero, 2300 bianco, 1900 preambolo del VIS",
    "level": "livello", "Open folder": "Apri cartella", "Change folder…": "Cambia cartella…",
    "Folder of the SSTV pictures": "Cartella delle immagini SSTV", "lines": "righe", "saved": "salvata",
    "clock": "orologio", "complete": "completa", "signal lost": "segnale perso", "audio ended": "audio finito",
    "stopped": "fermo",
    "RF spectrum in the SSTV window": "Spettro RF nella finestra SSTV",
    "Tick the pictures of the TX AUTO list; click = show it in the TX tab":
        "Spunta le immagini della scaletta TX AUTO; clic = mostrala nella scheda TX",
    "Add pictures…": "Aggiungi immagini…", "Add this one": "Aggiungi questa",
    "Add the picture loaded in the TX tab (or the test card)": "Aggiunge l'immagine caricata nella scheda TX (o il monoscopio)",
    "Earlier in the list": "Prima nella scaletta", "Later in the list": "Dopo nella scaletta", "Remove": "Rimuovi",
    "One transmission every N minutes (from start to start)": "Una trasmissione ogni N minuti (da inizio a inizio)",
    "Repeat the cycle of the ticked pictures": "Ripeti il ciclo delle immagini spuntate",
    "Number of cycles (∞ = until STOP)": "Numero di cicli (∞ = fino a STOP)", "Every": "Ogni",
    "TX AUTO off": "TX AUTO spento", "STOP TX AUTO": "STOP TX AUTO",
    "TX AUTO: tick at least one picture": "TX AUTO: spunta almeno un'immagine",
    "TX AUTO stopped": "TX AUTO fermato",
    "TX AUTO finished: {n} transmissions": "TX AUTO finito: {n} trasmissioni",
    "TX AUTO: picture {i}/{n} · cycle {c}/{cn} on the air": "TX AUTO: immagine {i}/{n} · ciclo {c}/{cn} in onda",
    "TX AUTO: next picture {i}/{n} · cycle {c}/{cn} in {t}": "TX AUTO: prossima immagine {i}/{n} · ciclo {c}/{cn} tra {t}",
    "picture not readable": "immagine non leggibile",
    "Checking the firmware of the board…": "Controllo del firmware della scheda…",
    "Pd4Pdx Desktop firmware found": "Firmware di Pd4Pdx Desktop presente",
    "Board firmware": "Firmware della scheda", "Firmware of this program": "Firmware di questo programma",
    "RF modulator": "Modulatore RF", "Open the web installer": "Apri l'installatore web",
    "SSTV (RX · TX · gallery)": "SSTV (RX · TX · galleria)",
    "S/N (sync pulses, 3 kHz)": "S/N (impulsi di sincronismo, 3 kHz)",
    "SSDV: the picture as a JPEG in packets (as the balloons), sent in RTTY; the receiver rebuilds it even with missing packets":
        "SSDV: l'immagine come JPEG a pacchetti (come i palloni), trasmessa in RTTY; chi riceve la ricostruisce anche con pacchetti mancanti",
    "Format": "Formato", "Image ID of the packets: it goes up by one after every transmission":
        "ID dell'immagine nei pacchetti: sale di uno dopo ogni trasmissione",
    "SSDV quality 0-7: higher = better picture, more packets, longer":
        "Qualità SSDV 0-7: più alta = immagine migliore, più pacchetti, più tempo",
    "Sound card (to a radio)": "Scheda audio (verso una radio)", "ADALM-Pluto SSB (uplink)": "ADALM-Pluto SSB (uplink)",
    "IQ file of the Pluto (test, no RF)": "File IQ della Pluto (prova, nessuna RF)",
    "Uplink dial frequency (suppressed carrier). QO-100 NB: 2400.000-2400.500 MHz":
        "Frequenza di sintonia dell'uplink (portante soppressa). QO-100 NB: 2400,000-2400,500 MHz",
    "Pluto TX attenuation (0 = maximum power)": "Attenuazione TX della Pluto (0 = potenza massima)",
    "Sound card: if it is connected to a transmitter, PLAY puts it on the air. ADALM-Pluto / HackRF: PLAY transmits on the uplink at once (no confirmation). IQ file: nothing goes on the air.":
        "Scheda audio: se è collegata a un trasmettitore, PLAY va in onda. ADALM-Pluto / HackRF: PLAY trasmette subito sull'uplink (nessuna conferma). File IQ: niente va in onda.",
    "TX PLUTO": "TX PLUTO", "WRITE IQ FILE": "SCRIVI FILE IQ", "RF transmission": "Trasmissione RF",
    "Transmit this picture with the ADALM-Pluto?": "Trasmettere questa immagine con la ADALM-Pluto?",
    "IQ file": "File IQ", "ON AIR (Pluto)": "IN ONDA (Pluto)", "writing IQ…": "scrivo l'IQ…",
    "transmission ended": "trasmissione finita",
    "RX (audio of the RX tab: SDR, sound card or file)": "RX (audio della scheda RX: SDR, scheda audio o file)",
    "Start the RX tab (for example the SDR on your downlink) to see here what comes back":
        "Avvia la scheda RX (per esempio l'SDR sul tuo downlink) per vedere qui quello che torna",
    "Decode RTTY / SSDV from the audio of the RX tab": "Decodifica RTTY / SSDV dall'audio della scheda RX",
    "Reverse": "Invertito", "Find tones again": "Cerca di nuovo i toni",
    "Images (callsign · ID · packets)": "Immagini (nominativo · ID · pacchetti)",
    "Text and telemetry": "Testo e telemetria", "SSDV picture": "Immagine SSDV", "Rebuild JPEG": "Ricostruisci JPEG",
    "JPEG rebuilt by the ssdv decoder: ": "JPEG ricostruito dal decoder ssdv: ",
    "The packets are saved (.bin). To rebuild the JPEG the ssdv decoder (Philip Heron, GPL-3.0) is needed: tools/build_ssdv.sh puts it in sdr/ssdv.":
        "I pacchetti vengono salvati (.bin). Per ricostruire il JPEG serve il decoder ssdv (Philip Heron, GPL-3.0): tools/build_ssdv.sh lo mette in sdr/ssdv.",
    "packets": "pacchetti", "missing": "mancanti", "first": "primo",
    "looking for the two tones…": "cerco i due toni…", "bytes": "byte", "bad stop": "stop errati",
    "to correct": "da correggere", "off": "spento",
    "SDR receiver (SSB / FM demodulator)": "Ricevitore SDR (demodulatore SSB / FM)",
    "Play the audio on the speakers while it is decoded (file: real time; SDR: live)":
        "Riproduce l'audio sugli altoparlanti mentre lo decodifica (file: tempo reale; SDR: dal vivo)",
    "QO-100 NB · LNB": "QO-100 NB · LNB",
    "Direct (no LNB)": "Diretto (senza LNB)",
    "ISS · ARISS 145.800 FM": "ISS · ARISS 145,800 FM",
    "2 m · 144.500 USB": "2 m · 144,500 USB",
    "70 cm · 432.500 USB": "70 cm · 432,500 USB",
    "20 m · 14.230 USB": "20 m · 14,230 USB",
    "Custom": "Personalizzata",
    "QO-100 NB uplink · 2400.370 USB": "QO-100 NB uplink · 2400,370 USB",
    "0 = direct": "0 = diretto",
    "Dial frequency (suppressed carrier) as on the air: the receiver tunes to dial - LO":
        "Frequenza di sintonia (portante soppressa) come in aria: il ricevitore va su sintonia - LO",
    "LO of this window: LNB or converter in front of the receiver (QO-100: 9750 or 9739). 0 = direct reception (2 m, 70 cm, HF). Independent of the LNB LO of the DATV RX.":
        "LO di questa finestra: LNB o convertitore davanti al ricevitore (QO-100: 9750 o 9739). 0 = ricezione diretta (2 m, 70 cm, HF). Indipendente dal LO del LNB dell'RX DATV.",
    "Frequency presets: QO-100 through the LNB or direct reception":
        "Preset di frequenza: QO-100 attraverso il LNB o ricezione diretta",
    "Uplink presets (the Pluto transmits directly on 70-6000 MHz)":
        "Preset di uplink (la Pluto trasmette direttamente su 70-6000 MHz)",
    "HackRF One (TX, 1-6000 MHz)": "HackRF One (TX, 1-6000 MHz)",
    "CW and SSTV from the Tools menu": "CW e SSTV dal menu Strumenti",
    "HackRF TX level below the maximum (TX VGA 0..47 dB); the Level slider of the TX adds to it":
        "Livello TX della HackRF sotto il massimo (TX VGA 0..47 dB); il cursore Livello del TX si somma",
    "RF amplifier (~+11 dB): only with an attenuator or a matched load on the output":
        "Amplificatore RF (~+11 dB): solo con un attenuatore o un carico adattato sull'uscita",
    "RF amp": "Amplificatore RF",
    "DATV TX 1-6000 MHz, 25-2000 kS, 2.4 MS/s; the level is applied at PTT (no live change). The HackRF has a carrier leak at the centre of the DATV channel.":
        "TX DATV 1-6000 MHz, 25-2000 kS, 2,4 MS/s; il livello vale dal PTT (non cambia in onda). La HackRF ha una fuga di portante al centro del canale DATV.",
    "HackRF: the IQ samples sent": "HackRF: i campioni IQ inviati",
    "HackRF One SSB (uplink)": "HackRF One SSB (uplink)",
    "HackRF level below the maximum (TX VGA 0..47 dB); RF amp in the Settings":
        "Livello della HackRF sotto il massimo (TX VGA 0..47 dB); amplificatore RF nelle Impostazioni",
    "TX HACKRF": "TX HACKRF",
    "ON AIR (HackRF)": "IN ONDA (HackRF)",
    "Transmit this picture with the HackRF One?": "Trasmettere questa immagine con la HackRF One?",
    "HackRF frequency outside 1..6000 MHz": "Frequenza della HackRF fuori da 1..6000 MHz",
    "receiver 1-6000 MHz, through the LNB (LNB LO in Settings)": "ricevitore 1-6000 MHz, attraverso il LNB (LO del LNB nelle Impostazioni)",
    "LNA gain": "Guadagno LNA",
    "VGA gain": "Guadagno VGA",
    "RX preamplifier (~+11 dB): only for weak signals, never with a strong LNB output":
        "Preamplificatore RX (~+11 dB): solo per segnali deboli, mai con l'uscita forte di un LNB",
    "HackRF One: half duplex, it is transmitting (PTT STOP first)": "HackRF One: half duplex, sta trasmettendo (prima PTT STOP)",
    "HackRF One: half duplex, it is receiving (RX STOP / spectrum STOP first)": "HackRF One: half duplex, sta ricevendo (prima RX STOP / STOP dello spettro)",
    "Receiver": "Ricevitore", "Dial": "Sintonia",
    "Downlink dial frequency (suppressed carrier) · LNB LO from the Settings":
        "Frequenza di sintonia del downlink (portante soppressa) · LO del LNB dalle Impostazioni",
    "Click on a signal to tune it · wheel ±10 Hz (Ctrl 1 Hz, Shift 100 Hz)":
        "Clic su un segnale per sintonizzarlo · rotella ±10 Hz (Ctrl 1 Hz, Shift 100 Hz)", "S/N (estimate)": "S/N (stima)",
    "Audio file (WAV, FLAC, MP3, OGG…)": "File audio (WAV, FLAC, MP3, OGG…)",
    "SDR (SSB demodulator: next phase)": "SDR (demodulatore SSB: prossima fase)",
    "Listen": "Ascolta", "Audio file: play it on the speakers while it is decoded (real time)":
        "File audio: lo riproduce sugli altoparlanti mentre lo decodifica (tempo reale)",
    "Full speed": "Piena velocità", "Audio file without listening: decoded as fast as possible":
        "File audio senza ascolto: decodificato alla massima velocità",
    "Also without VIS": "Anche senza VIS",
    "Start also a picture already in progress, recognised from its sync pulses":
        "Aggancia anche un'immagine già iniziata, riconosciuta dagli impulsi di sincronismo",
    "Audio file": "File audio", "sync": "sincronismo", "GALLERY": "GALLERIA",
    "Choose a picture": "Scegli un'immagine", "Play": "Riproduci",
    "Play the recorded audio here, with its spectrum (double click on a picture too)":
        "Riproduce qui l'audio registrato, con il suo spettro (anche doppio clic su un'immagine)",
    "Windows player": "Player di Windows", "Open the audio in the default player of the system":
        "Apre l'audio nel player predefinito del sistema",
    "Picture viewer": "Visualizzatore immagini", "Decode again": "Decodifica di nuovo",
    "Send the recorded audio to the RX tab": "Manda l'audio registrato alla scheda RX", "Delete": "Elimina",
    "Mode": "Modo", "Started by": "Avvio", "sync pulses (no VIS)": "impulsi di sincronismo (senza VIS)",
    "Received (UTC)": "Ricevuta (UTC)", "Lines": "Righe", "Sound card clock": "Orologio della scheda audio",
    "not recorded": "non registrato", "Picture": "Immagine",
    "below the horizon": "sotto l'orizzonte",
    "The RF spectrum of this receiver is in the main window (MONITOR SDR area)":
        "Lo spettro RF di questo ricevitore e' nella finestra principale (area MONITOR SDR)",
    "Direct reception": "Ricezione diretta", "Band": "Banda",
    "outside the amateur bands of the band plan": "fuori dalle bande radioamatoriali del band plan",
    "Satellite": "Satellite", "geostationary": "geostazionario", "Transponder": "Transponder",
    "beacons": "beacon", "Uplink": "Uplink", "Segment": "Segmento",
    "set your locator (Satellites window)": "imposta il tuo locatore (finestra Satelliti)",
    "no orbital elements: update them in the Satellites window":
        "nessun elemento orbitale: aggiornali nella finestra Satelliti",
    "Position": "Posizione", "Range": "Distanza", "Doppler on the dial": "Doppler sulla sintonia",
    "Sub-satellite point": "Punto sub-satellite", "in eclipse": "in eclisse",
    "pass in progress": "passaggio in corso", "next pass": "prossimo passaggio", "in": "tra",
    "Orbital elements": "Elementi orbitali", "days old": "giorni", "update them": "da aggiornare",
    "SSTV RX · RF spectrum": "SSTV RX · spettro RF",
    "The {d} is receiving for the {m} window: stop it there first":
        "La {d} sta ricevendo per la finestra {m}: fermala prima li'",
    "The {d} is transmitting for the SSTV window: stop it there first":
        "La {d} sta trasmettendo per la finestra SSTV: fermala prima li'",
    "spectrum PLAY": "PLAY dello spettro", "nothing was receiving": "nulla era in ricezione",
    "{m}: reception of the main window stopped ({w})": "{m}: ricezione della finestra principale fermata ({w})",
    "{m} ended: the main window can receive again": "{m} finito: la finestra principale puo' ricevere di nuovo",
    "Spectrum: an SSTV / HSmodem module is receiving, PLAY after it":
        "Spettro: un modulo SSTV / HSmodem sta ricevendo, PLAY dopo di lui",
    "Mark all": "Segna tutte", "Mark none": "Togli i segni", "Export…": "Esporta…",
    "Copy the marked pictures (or the selected ones) to a folder you choose, as JPEG or PNG":
        "Copia le immagini segnate (o quelle selezionate) in una cartella a scelta, in JPEG o PNG",
    "Delete marked": "Elimina segnate",
    "Delete the marked pictures (or the selected ones) with their audio and telemetry":
        "Elimina le immagini segnate (o quelle selezionate) con audio e telemetria",
    "{n} marked": "{n} segnate", "{n} selected": "{n} selezionate",
    "Delete {n} pictures, with their audio and telemetry?": "Eliminare {n} immagini, con audio e telemetria?",
    "{n} pictures exported to": "{n} immagini esportate in", "{n} pictures": "{n} immagini",
    "Choose…": "Scegli…", "Folder": "Cartella", "Format": "Formato", "cannot write": "impossibile scrivere",
    "Also the audio (WAV) and the telemetry (JSON)": "Anche l'audio (WAV) e la telemetria (JSON)",
    "joined late: lines at the bottom": "presa in ritardo: righe in fondo", "Joined late": "Presa in ritardo",
    # v0.30.0 operating modes
    "MODE": "MODO", "VOICE FM·AM·SSB": "FONIA FM·AM·SSB",
    "Mode not changed: {w} is on the air (PTT STOP first)": "Modo non cambiato: {w} e' in onda (prima PTT STOP)",
    "Mode {m}": "Modo {m}", "stopped: {w}": "fermati: {w}",
    # DATV TROPO (v0.31.0)
    "Correspondent station": "Stazione corrispondente", "Call": "Nominativo", "His locator": "Suo locatore",
    "My locator": "Mio locatore", "Your locator (the same of the Satellites window)": "Il tuo locatore (lo stesso della finestra Satelliti)",
    "ROTATOR GOTO": "GOTO ROTORE", "CONNECT ROTATOR": "COLLEGA ROTORE",
    "Turns the antenna to the azimuth of the correspondent (short path); the elevation is not changed":
        "Gira l'antenna sull'azimut del corrispondente (percorso breve); l'elevazione non cambia",
    "Connects the rotator chosen in Satellites → ROTATOR": "Collega il rotore scelto in Satelliti → ROTORE",
    "Rotator: not connected": "Rotore: non collegato", "Write your locator": "Scrivi il tuo locatore",
    "Write the locator of the correspondent": "Scrivi il locatore del corrispondente",
    "His antenna toward you: AZ {a:.1f}° · long path {k:.0f} km": "La sua antenna verso di te: AZ {a:.1f}° · percorso lungo {k:.0f} km",
    "Rotator: choose and set it in Satellites → ROTATOR": "Rotore: sceglilo e impostalo in Satelliti → ROTORE",
    "Rotator not connected: CONNECT ROTATOR first": "Rotore non collegato: prima COLLEGA ROTORE",
    "The rotator is tracking {s}: stop the tracking first": "Il rotore sta inseguendo {s}: ferma prima il tracking",
    "START QSO": "INIZIO QSO", "QSO RUNNING": "QSO IN CORSO", "SAVE QSO": "SALVA QSO",
    "e.g. MER 9 / D5 / 59": "es. MER 9 / D5 / 59", "what he reports": "il rapporto che ti passa",
    "note (power, antenna, conditions...)": "nota (potenza, antenna, condizioni...)",
    "Report sent": "Rapporto inviato", "Report received": "Rapporto ricevuto", "Note": "Nota",
    "searching": "ricerca", "best MER of the QSO": "MER migliore del QSO",
    "DATV RX stopped: RX START to receive the correspondent": "DATV RX fermo: RX START per ricevere il corrispondente",
    "error {e:+.1f}°": "errore {e:+.1f}°", "(tracking {s})": "(insegue {s})",
    "QSO not saved: write the call of the correspondent": "QSO non salvato: scrivi il nominativo del corrispondente",
    "QSO not saved": "QSO non salvato", "QSO saved": "QSO salvato", "QSO log": "Registro QSO",
    "Delete QSO": "Elimina QSO", "{n} QSO in the log": "{n} QSO nel registro",
    "Delete {n} QSO from the log?": "Eliminare {n} QSO dal registro?", "{n} QSO deleted": "{n} QSO eliminati",
    # CW (v0.33.0)
    "Transmit CW": "Trasmetti CW", "Yes": "Sì", "No": "No", "TUNE carrier": "Portante TUNE", "Yes, until I close the program": "Sì, fino alla chiusura del programma",
    "CW TX: {t} (the TX tile)": "CW TX: {t} (la tessera TX)",
    # QSO to the logging programs (v0.32.0)
    "Send to log": "Invia al log", "Export ADIF…": "Esporta ADIF…", "Log programs…": "Programmi di log…",
    "The selected QSO (or, with none selected, those not yet sent there) go to the logging program":
        "I QSO selezionati (o, senza selezione, quelli non ancora inviati lì) vanno al programma di log",
    "Nothing to send to {n}: every QSO is already there": "Niente da inviare a {n}: tutti i QSO ci sono già",
    "Log {n}: not sent ({e})": "Log {n}: non inviato ({e})", "{k} QSO sent to {n} ({w})": "{k} QSO inviati a {n} ({w})",
    "{k} QSO exported to {p}": "{k} QSO esportati in {p}", "Logging programs saved": "Programmi di log salvati",
    "At SAVE QSO": "Al SALVA QSO", "Name": "Nome", "Kind": "Tipo", "Address / file": "Indirizzo / file", "Port": "Porta",
    "ADIF file": "File ADIF",
    "UDP · ADIF text (Log4OM ADIF_MESSAGE)": "UDP · testo ADIF (Log4OM ADIF_MESSAGE)",
    "UDP · WSJT-X Logged ADIF (HRD Logbook QSO Forwarding)": "UDP · WSJT-X Logged ADIF (HRD Logbook QSO Forwarding)",
    "ADIF file (.adi) to import (QARTest, any logger)": "File ADIF (.adi) da importare (QARTest, qualsiasi log)",
    "Log4OM: Settings > Software integration > Connections > UDP inbound, type ADIF_MESSAGE, same port.\nHRD Logbook: Tools > Configure > QSO Forwarding > UDP Receive, port 2333.\nQARTest: File > Import ADIF of the file written here.":
        "Log4OM: Settings > Software integration > Connections > UDP inbound, tipo ADIF_MESSAGE, stessa porta.\nHRD Logbook: Tools > Configure > QSO Forwarding > UDP Receive, porta 2333.\nQARTest: importa (ADIF) il file scritto qui.",
    "Double click: the call and locator of that QSO go in the correspondent station":
        "Doppio clic: nominativo e locatore di quel QSO vanno nella stazione corrispondente",
    "no LNB: the RX receives the band directly": "senza LNB: l'RX riceve la banda direttamente",
    "TX voice: next phase": "TX in fonia: prossima fase",
    "photo not available": "foto non disponibile",
    "render": "rendering",
    "schematic": "disegno tecnico",
    "detail": "dettaglio",
    "public domain": "pubblico dominio",
    "Put the photo in": "Metti la foto in",
    'Format: JPG, PNG, WebP or BMP, at most 15 MB.\nSize: shorter side at least 400 px (800 px or more recommended).\nProportions: from 1:2.5 to 2.5:1; the picture is not cropped: it is fitted in a 800 x 800 square on a dark background.\nSaved as JPEG of about 300 KB at most.\nUse only pictures you may use: your own, free licences (CC0, CC BY, CC BY-SA, public domain) or with permission. Give author and source: they appear under the photo.': "Formato: JPG, PNG, WebP o BMP, al massimo 15 MB.\nDimensione: lato corto almeno 400 px (consigliati 800 px o piu').\nProporzioni: da 1:2.5 a 2.5:1; l'immagine non viene tagliata: entra in un quadrato 800 x 800 su fondo scuro.\nSalvata in JPEG di circa 300 KB al massimo.\nUsa solo immagini che puoi usare: tue, con licenza libera (CC0, CC BY, CC BY-SA, pubblico dominio) o con permesso. Indica autore e fonte: compaiono sotto la foto.",
    'Satellite images': 'Immagini dei satelliti',
    'Telemetry and packet: UmKA-1 (USP), AX.25 satellites (AFSK 1200, G3RUH 9600) with Doppler, terrestrial APRS / packet (tropo); MISSION CONTROL window; receive only': 'Telemetria e packet: UmKA-1 (USP), satelliti AX.25 (AFSK 1200, G3RUH 9600) con Doppler, APRS / packet terrestre (tropo); finestra MISSION CONTROL; solo ricezione',
    'Traffic': 'Traffico',
    'Radar': 'Radar',
    'Map': 'Mappa',
    'Wheel = zoom · drag = move · double click = my station · right click = views and map type':
        'Rotella = zoom · trascina = sposta · doppio clic = la mia stazione · tasto destro = viste e tipo di mappa',
    'My station (~100 km)': 'La mia stazione (~100 km)',
    'IARU region': 'Regione IARU',
    'All stations': 'Tutte le stazioni',
    'World': 'Mondo',
    'Offline map (built-in)': 'Mappa offline (interna)',
    'Satellite (Esri World Imagery)': 'Satellite (Esri World Imagery)',
    'Satellite + names (Esri)': 'Satellite + nomi (Esri)',
    'Streets (Esri World Street Map)': 'Stradale (Esri World Street Map)',
    'Stations heard': 'Stazioni ascoltate',
    'Stations': 'Stazioni',
    'Positions': 'Posizioni',
    'Telemetry': 'Telemetria',
    'Fixed (1 bit)': 'Corrette (1 bit)',
    'Last frames': 'Ultime trame',
    'No telemetry yet': 'Ancora nessuna telemetria',
    'CALL': 'NOMINATIVO',
    'AGO': 'FA',
    'KM': 'KM',
    'AZ': 'AZ',
    'TYPE': 'TIPO',
    'INFO': 'INFO',
    'position': 'posizione',
    'message': 'messaggio',
    'status': 'stato',
    'object': 'oggetto',
    'item': 'item',
    'weather': 'meteo',
    'other': 'altro',
    'Mic-E': 'Mic-E',
    'AX.25': 'AX.25',
    'No position yet (or locator missing in the settings)': 'Ancora nessuna posizione (o locatore mancante nelle impostazioni)',
    'stations': 'stazioni',
    'Last': 'Ultima',
    'Info': 'Info',
    'APRS / PACKET': 'APRS / PACKET',
    'APRS 144.800 · IARU R1 (Europe, Africa)': 'APRS 144.800 · IARU R1 (Europa, Africa)',
    'APRS 144.390 · Americas': 'APRS 144.390 · Americhe',
    'APRS 145.175 · Australia': 'APRS 145.175 · Australia',
    'APRS 145.825 · ISS and satellites': 'APRS 145.825 · ISS e satelliti',
    'APRS 432.500 · 70 cm': 'APRS 432.500 · 70 cm',
    'Packet 1200 AFSK · free frequency': 'Packet 1200 AFSK · frequenza libera',
    'Packet 9600 G3RUH · free frequency': 'Packet 9600 G3RUH · frequenza libera',
    'No chosen receiver reaches {f:.4f} MHz': 'Nessun ricevitore scelto arriva a {f:.4f} MHz',
    'Battery V': 'Batteria V',
    'Battery mA': 'Batteria mA',
    'Battery sensors (raw)': 'Sensori batteria (grezzi)',
    'CHARGING': 'IN CARICA',
    'CRITICAL': 'CRITICA',
    'DATA': 'DATI',
    'DECODING A RECORDING': 'DECODIFICA DI UNA REGISTRAZIONE',
    'Frames': 'Trame',
    'Last frame': 'Ultima trama',
    'MISSION CONTROL in a separate window': 'MISSION CONTROL in una finestra a parte',
    'OBC °C': 'OBC °C',
    'SEARCHING': 'RICERCA',
    'STOPPED': 'FERMO',
    'Solar mW': 'Solare mW',
    'Status': 'Stato',
    'Sun · shadow': 'Sole · ombra',
    'Temperature high': 'Temperatura alta',
    'Temperature low': 'Temperatura bassa',
    'The trend starts with the second telemetry frame': "L'andamento parte dalla seconda trama di telemetria",
    'Trend': 'Andamento',
    'Heater 1': 'Riscaldatore 1',
    'Heater 2': 'Riscaldatore 2',
    'current': 'corrente',
    'beacon': 'beacon',
    'estimated charge': 'carica stimata',
    'telemetry': 'telemetria',
    'Panel': 'Pannello',
    'solar': 'solare',
    'points': 'punti',
    'Only in the DATV QO-100 and DATV TROPO modes': 'Solo nei modi DATV QO-100 e DATV TROPO',
    'PREVIEW': 'ANTEPRIMA',
    'PASS': 'PASSAGGIO',
    '(click again or LIVE: back)': '(clic di nuovo o LIVE: ritorno)',
    'Click on a pass: PREVIEW in the sky and in the profile · click again or LIVE: back': 'Clic su un passaggio: ANTEPRIMA nel cielo e nel profilo · clic di nuovo o LIVE: ritorno',
    'Edit memory': 'Modifica memoria',
    'shown on the key (max 12)': 'mostrato sul tasto (max 12)',
    'Rename memory': 'Rinomina memoria',
    'Name (max 12, empty = frequency)': 'Nome (max 12, vuoto = frequenza)',
    'Recall': 'Richiama',
    'Store what is in use now': 'Memorizza quello in uso ora',
    'Store again (overwrite)': 'Memorizza di nuovo (sovrascrive)',
    'Rename…': 'Rinomina…',
    'Edit frequencies…': 'Modifica frequenze…',
    'Clear': 'Cancella',
    'Left click = recall · right click = menu (store, rename, edit, clear)': 'Clic = richiama · tasto destro = menu (memorizza, rinomina, modifica, cancella)',
    'SKY': 'CIELO',
    'DURATION': 'DURATA',
    'IN': 'TRA',
    'TIME': 'TEMPO',
    'Orbits': 'Orbite',
    'EQUIRECTANGULAR DARK': 'RETTANGOLARE SCURA',
    'EQUIRECTANGULAR LIGHT': 'RETTANGOLARE CHIARA',
    'PERIOD': 'PERIODO',
    'ALTITUDE': 'ALTEZZA',
    'DAYS': 'GIORNI',
    'epoch': 'epoca',
    'DISTANCE': 'DISTANZA',
    'RADIAL SPEED': 'VEL. RADIALE',
    'SUB-POINT': 'SOTTO',
    'GEOSTATIONARY: ALWAYS IN VIEW': 'GEOSTAZIONARIO: SEMPRE IN VISTA',
    'GEOSTATIONARY: NOT VISIBLE': 'GEOSTAZIONARIO: NON VISIBILE',
    'IN VIEW, LOS IN': 'IN VISTA, LOS TRA',
    'AOS IN': 'AOS TRA',
    'IN VIEW': 'IN VISTA',
    'No pass in the next hours': 'Nessun passaggio nelle prossime ore',
    'ROTATOR not connected': 'ROTORE non collegato',
    'GEOSTATIONARY SATELLITE: NO PASSES': 'SATELLITE GEOSTAZIONARIO: NESSUN PASSAGGIO',
    'Always at the same point of the sky': 'Sempre nello stesso punto del cielo',
    'PASS IN PROGRESS': 'PASSAGGIO IN CORSO',
    'NEXT PASS': 'PROSSIMO PASSAGGIO',
    'Time shown: from 12 hours ago to 12 hours ahead (the rotator always uses the real time)': "Tempo mostrato: da 12 ore fa a 12 ore avanti (il rotore usa sempre l'ora vera)",
    'ROTATOR window (map, sky, passes, time)': 'Finestra ROTORE (mappa, cielo, passaggi, tempo)',
    'TELEMETRY': 'TELEMETRIA',
    'Satellite telemetry: UmKA-1 GMSK 9600 / 4800 (USP) with the MONITOR SDR and Doppler; receive only': 'Telemetria dei satelliti: UmKA-1 GMSK 9600 / 4800 (USP) con il MONITOR SDR e il Doppler; solo ricezione',
    'receive only': 'solo ricezione',
    'TELEMETRY: receive only, nothing to transmit': 'TELEMETRIA: solo ricezione, nulla da trasmettere',
    'Decode a recording': 'Decodifica una registrazione',
    'Value': 'Valore',
    'Unit': 'Unità',
    'On board': 'Bordo',
    'On-board clock (UTC)': 'Orologio di bordo (UTC)',
    'Uptime': 'Tempo acceso',
    'OBC temperature': 'Temperatura del computer di bordo',
    'Downlink speed': 'Velocità del downlink',
    'Telemetry counter': 'Contatore telemetria',
    'Power supply resets': "Riavvii dell'alimentatore",
    'Sun / shadow': 'Sole / ombra',
    'Battery': 'Batteria',
    'Battery voltage': 'Tensione batteria',
    'Battery current': 'Corrente batteria',
    'Battery (beacon)': 'Batteria (beacon)',
    'Charger': 'Caricatore',
    'Battery low': 'Batteria bassa',
    'Battery critical': 'Batteria critica',
    'Solar panels': 'Pannelli solari',
    'Panel 1': 'Pannello 1',
    'Panel 2': 'Pannello 2',
    'Panel 3': 'Pannello 3',
    'Power channels': 'Canali di alimentazione',
    'Channel 1': 'Canale 1',
    'Channel 2': 'Canale 2',
    'Channel 3': 'Canale 3',
    'Channel 4': 'Canale 4',
    'Battery temperatures (raw)': 'Temperature batteria (grezze)',
    'Sensor 1': 'Sensore 1',
    'Sensor 2': 'Sensore 2',
    'Sensor 3': 'Sensore 3',
    'Sensor 4': 'Sensore 4',
    'Time (UTC)': 'Ora (UTC)',
    'Messages': 'Messaggi',
    'Bytes': 'Byte',
    'On-board console': 'Console di bordo',
    'No picture yet': 'Ancora nessuna immagine',
    'No satellite window': 'Finestra satelliti assente',
    'Transmitter not in the list': 'Trasmettitore non in elenco',
    'receiver not open': 'ricevitore non aperto',
    'Searching': 'In ricerca',
    'FM audio': 'Audio FM',
    'Recording': 'Registrazione',
    'Decoding': 'Decodifica',
    'frames': 'trame',
    'MONITOR SDR stopped': 'MONITOR SDR fermo',
    'Recording decoded': 'Registrazione decodificata',
    'with telemetry': 'con telemetria',
    'last frame': 'ultima trama',
    'Picture incomplete': 'Immagine incompleta',
    'blocks': 'blocchi',
    'no JPEG start yet': "manca ancora l'inizio del JPEG",
    'YES': 'SÌ',
    'SUN': 'SOLE',
    'SHADOW': 'OMBRA',
    'AI rendering': 'rendering AI',
    'ref.': 'rif.',
    'Double click: load a picture': 'Doppio clic: carica un\'immagine',
    'Preview': 'Anteprima',
    'Rules': 'Regole',
    'Choose picture': 'Scegli immagine',
    'Type': 'Tipo',
    'Author': 'Autore',
    'Licence': 'Licenza',
    'Source': 'Fonte',
    'Remove my picture': 'Togli la mia immagine',
    'Photograph of the satellite': 'Fotografia del satellite',
    'Photograph of a detail': 'Fotografia di un dettaglio',
    'Render / illustration': 'Rendering / illustrazione',
    'Technical drawing': 'Disegno tecnico',
    'Own photo (author = me)': 'Foto mia (autore = io)',
    'Public domain (e.g. NASA)': 'Pubblico dominio (es. NASA)',
    'Permission of the owner': 'Permesso del proprietario',
    'Personal use only (not to publish)': 'Solo uso personale (da non pubblicare)',
    'format not accepted': 'formato non accettato',
    'file too heavy': 'file troppo pesante',
    'not a readable picture': 'immagine non leggibile',
    'too small': 'troppo piccola',
    'shorter side at least': 'lato corto almeno',
    'small': 'piccola',
    'recommended': 'consigliati',
    'proportions too long': 'proporzioni troppo allungate',
    'accepted': 'accettata',
    'mine': 'mia',
    'program': 'programma',
    'none': 'nessuna',
    'Image': 'Immagine',
    'Pictures': 'Immagini',
    'own photo': 'foto propria',
    'Write the author of the picture.': "Scrivi l'autore dell'immagine.",
    'Saved': 'Salvata',
    'Satellite images (load · credits)': 'Immagini dei satelliti (carica · crediti)',
    "SSTV · SSDV in a separate window (full screen)": "SSTV · SSDV in una finestra a parte (a pieno schermo)",
    "Voice TX": "TX fonia", "VOICE TX": "TX FONIA", "Microphone": "Microfono", "Compressor": "Compressore",
    "Default microphone": "Microfono predefinito", "no CTCSS": "senza CTCSS", "Transmitter": "Trasmettitore",
    "IQ file (test, no RF)": "File IQ (prova, nessuna RF)", "microphone not available": "microfono non disponibile",
    "Microphone gain": "Guadagno del microfono", "HackRF RF amplifier (+11 dB)": "Amplificatore RF della HackRF (+11 dB)",
    "Time-out: the transmission stops by itself after this time":
        "Tempo massimo: la trasmissione si ferma da sola dopo questo tempo",
    "Voice TX: time-out ({m} min)": "TX fonia: tempo massimo raggiunto ({m} min)",
    "Voice TX: {t} (the TX tile)": "TX fonia: {t} (la tessera TX)",
    "TX frequency (suppressed carrier in SSB). With TX⇄RX SYNC it follows the receiver; QO-100 NB: the uplink of the downlink you listen to":
        "Frequenza TX (portante soppressa in SSB). Con TX⇄RX SYNC segue il ricevitore; QO-100 NB: l'uplink del downlink che ascolti",
    "Click a signal on the spectrum, or RX START. PTT = transmit with the microphone.":
        "Clic su un segnale dello spettro, o RX START. PTT = trasmetti col microfono.",
    "Demodulator": "Demodulatore", "Filter": "Filtro", "Squelch": "Squelch", "Tuning": "Sintonia",
    "channel": "canale", "receiver stopped": "ricevitore fermo", "OFF": "OFF",
    "Squelch: the audio opens when the channel is this many dB over the floor (0 = always open)":
        "Squelch: l'audio si apre quando il canale supera il fondo di tanti dB (0 = sempre aperto)",
    "Click a signal on the spectrum, or RX START. TX with the microphone: next phase.":
        "Clic su un segnale dello spettro, o RX START. TX col microfono: prossima fase.",
    "Click a signal on the spectrum first: then the arrows move by the step.":
        "Prima un clic su un segnale dello spettro: poi le frecce si spostano del passo.",
    "Detach in a window": "Stacca in una finestra", "Back in the main window": "Rientra nella finestra principale",
    "DVB-S2 through QO-100: WB transponder, LNB, beacon; DATV TX and RX, TX PROGRAM · RX monitor":
        "DVB-S2 via QO-100: transponder WB, LNB, beacon; DATV TX e RX, TX PROGRAM · RX monitor",
    "DVB-S2 between two ground stations: 70 cm - 6 cm received directly (no LNB)":
        "DVB-S2 tra due stazioni a terra (tropo): 70 cm - 6 cm ricevuti direttamente (senza LNB)",
    "SSTV pictures: RX, TX, gallery; the receiver is the SSTV RX":
        "Immagini SSTV: RX, TX, galleria; il ricevitore e' l'RX SSTV",
    "SSDV pictures (RTTY / FSK) from the audio of the SSTV RX, TX, gallery":
        "Immagini SSDV (RTTY / FSK) dall'audio dell'RX SSTV, TX, galleria",
    "CW: TX with the LMX2595, the Pluto or the HackRF, CW RX, MONITOR SDR in CW":
        "CW: TX con LMX2595, Pluto o HackRF, CW RX, MONITOR SDR in CW",
    "Voice FM / AM / SSB with the MONITOR SDR (TX in a later phase)":
        "Fonia FM / AM / SSB con il MONITOR SDR (TX in una fase successiva)",
    "yes: no VIS, the lines received are the end of the picture":
        "si': senza VIS, le righe ricevute sono la fine dell'immagine",
    "Delete this picture, its audio and its telemetry?": "Eliminare questa immagine, il suo audio e la telemetria?",
    "Load picture…": "Carica immagine…", "Test card": "Monoscopio", "Text 1": "Testo 1", "Text 2": "Testo 2",
    "top": "in alto", "bottom": "in basso", "Texts at": "Testi", "Duration": "Durata",
    "Audio output": "Uscita audio", "PLAY TX AUDIO": "PLAY AUDIO TX",
    "Save audio…": "Salva audio…", "ON AIR (audio)": "IN ONDA (audio)", "Pictures": "Immagini",
    "The audio goes to the chosen output: if it is connected to a transmitter (SSB/FM), PLAY puts it on the air. Transmission through the SDRs: next phase.":
        "L'audio va all'uscita scelta: se è collegata a un trasmettitore (SSB/FM), PLAY va in onda. Trasmissione con gli SDR: prossima fase.",
    "black": "nero", "white": "bianco", "too short": "troppo corta", "VIS found": "trovato il VIS",
    "TS received but no picture": "TS ricevuto ma nessuna immagine",
    "Wheel or ←/→: fine tuning 10 kHz (Ctrl 1 kHz, Shift 100 kHz) · click on a signal: tune to it":
        "Rotella o ←/→: sintonia fine 10 kHz (Ctrl 1 kHz, Shift 100 kHz) · clic su un segnale: sintonizza",
    "the station sends a damaged or undecodable video": "la stazione trasmette un video corrotto o non decodificabile",
    "not connected or not identified (🔌 menu)": "non collegata o non identificata (menu 🔌)",
    # v0.26.0: satellites, rotator, MONITOR SDR, SSTV AUTO, NB SDR
    "in": "tra",
    "RX": "RX",
    "VLC": "VLC",
    "end": "fine",
    "line": "riga",
    "Type": "Tipo",
    "SWAP": "SWAP",
    "pass": "passaggio",
    "Pluto": "Pluto",
    "Modes": "Modi",
    "window": "finestra",
    "packet": "pacchetto",
    "Max EL": "EL max",
    "Search": "Cerca",
    "in view": "in vista",
    "Rotator": "Rotore",
    "driver?": "driver?",
    "Locator": "Locatore",
    "ROTATOR": "ROTORE",
    "WAITING": "ATTESA",
    "CONNECT": "COLLEGA",
    "pictures": "immagini",
    "Position": "Posizione",
    "elements": "elementi",
    "USB port": "Porta USB",
    "follow ON": "segui ON",
    "searching": "ricerca",
    "RECEIVING": "RICEZIONE",
    "LISTENING": "ASCOLTO",
    "updating…": "aggiornamento…",
    "All bands": "Tutte le bande",
    "DISCONNECT": "SCOLLEGA",
    "follow OFF": "segui OFF",
    "Minimum EL": "EL minima",
    "SATELLITES": "SATELLITI",
    "Satellites": "Satelliti",
    "no elements": "nessun elemento",
    "Next passes": "Prossimi passaggi",
    "transmitters": "trasmettitori",
    "STOP PROGRAM": "FERMA PROGRAMMA",
    "SIGNAL LOCKED": "SEGNALE AGGANCIATO",
    "ALIGN": "ALLINEA",
    'Align the LNB on the NB beacons (BPSK 10489.750, CW 10489.500): found by itself within +-120 kHz.\nManual: right click on a beacon in the spectrum.': "Allinea l'LNB sui beacon NB (BPSK 10489,750, CW 10489,500): trovati da soli entro ±120 kHz.\nA mano: tasto destro su un beacon nello spettro.",
    'NB beacon not found: press PLAY, or right click on the beacon to align by hand': 'Beacon NB non trovato: premi PLAY, o tasto destro sul beacon per allineare a mano',
    'This is the BPSK beacon (10489.750): align the LNB here': "Questo è il beacon BPSK (10489,750): allinea l'LNB qui",
    'This is the lower CW beacon (10489.500): align the LNB here': "Questo è il beacon CW basso (10489,500): allinea l'LNB qui",
    'This is the upper beacon (10490.000): align the LNB here': "Questo è il beacon alto (10490,000): allinea l'LNB qui",
    'no chosen receiver reaches it': 'nessun ricevitore scelto ci arriva',
    'the chosen TX board does not reach it': 'la scheda TX scelta non ci arriva',
    'click: listen with the MONITOR SDR': 'clic: ascolta con il MONITOR SDR',
    'No chosen receiver reaches {f:.4f} MHz (RX tiles, or the Pluto / HackRF as TX)': 'Nessun ricevitore scelto arriva a {f:.4f} MHz (tessere RX, o Pluto / HackRF come TX)',
    'SDRplay: the wide spectrum is for the QO-100 only; in this band use the RTL, the Pluto or the HackRF (the MONITOR SDR can still use the SDRplay)': 'SDRplay: lo spettro largo è solo per il QO-100; in questa banda usa RTL, Pluto o HackRF (il MONITOR SDR può usare la SDRplay)',
    '4 m · 70.000–70.500 MHz · narrow signals': '4 m · 70,000–70,500 MHz · segnali stretti',
    '2 m · 144–146 MHz · narrow signals': '2 m · 144–146 MHz · segnali stretti',
    '70 cm · 430–440 MHz · click to set TX': '70 cm · 430–440 MHz · clic per la TX',
    '23 cm · 1240–1300 MHz · click to set TX': '23 cm · 1240–1300 MHz · clic per la TX',
    '9 cm · 3400–3410 MHz · narrow signals': '9 cm · 3400–3410 MHz · segnali stretti',
    'Beacons': 'Beacon',
    'CW · SSB': 'CW · SSB',
    'FM simplex': 'FM simplex',
    'FM repeater inputs': 'FM ingressi ripetitori',
    'FM repeater outputs': 'FM uscite ripetitori',
    'FM · repeaters': 'FM · ripetitori',
    'Digital · APRS': 'Digitali · APRS',
    'CW · digital': 'CW · digitali',
    'All modes · ATV · repeaters': 'Tutti i modi · ATV · ripetitori',
    'FM · digital': 'FM · digitali',
    'FM · APRS': 'FM · APRS',
    "Empty memory · right click = store what is in use now": "Memoria vuota · tasto destro = salva quello in uso adesso",
    "Left click = recall · right click = store again": "Clic = richiama · tasto destro = salva di nuovo",
    "stored": "salvata",
    "Memory recalled": "Memoria richiamata",
    "UTC time (for the satellite passes and the logs)": "Ora UTC (per i passaggi dei satelliti e i log)",
    "MONITOR SDR: click the QO-100 NB spectrum, or double click a transmitter in Satellites":
        "MONITOR SDR: clic sullo spettro QO-100 NB, o doppio clic su un trasmettitore in Satelliti",
    "Align the LNB on the NB BPSK beacon (10489.750): found by itself.\nManual: Shift + click on the beacon in the spectrum.":
        "Allinea l'LNB sul beacon BPSK del NB (10489,750): lo trova da solo.\nA mano: Shift + clic sul beacon nello spettro.",
    "NB beacon not found (spectrum running? +-30 kHz, 6 dB)": "Beacon NB non trovato (spettro acceso? ±30 kHz, 6 dB)",
    "Alignment refused: {f:.4f} MHz is too far from the beacon 10489.750":
        "Allineamento rifiutato: {f:.4f} MHz è troppo lontano dal beacon 10489,750",
    "NB beacon at {f:.4f} MHz ({e:+.0f} Hz): LNB LO {a:.6f} -> {b:.6f} MHz":
        "Beacon NB a {f:.4f} MHz ({e:+.0f} Hz): LO dell'LNB {a:.6f} -> {b:.6f} MHz",
    "Spectrum: the {d} is now used by an SDR window, the spectrum shows its band":
        "Spettro: {d} ora è usata da una finestra SDR, lo spettro mostra la sua banda",
    "Spectrum: the {d} is used by an SDR window, the spectrum shows its band":
        "Spettro: {d} è usata da una finestra SDR, lo spettro mostra la sua banda",
    "STOP TRACKING": "FERMA TRACKING",
    "Wi-Fi address": "Indirizzo Wi-Fi",
    "START PROGRAM": "AVVIA PROGRAMMA",
    "picture saved": "immagine salvata",
    "Follow signal": "Segui il segnale",
    "Next AOS (UTC)": "Prossimo AOS (UTC)",
    "no SSTV signal": "nessun segnale SSTV",
    "Program stopped": "Programma fermo",
    "Program started": "Programma avviato",
    "Choose a rotator": "Scegli un rotore",
    "set your locator": "imposta il tuo locatore",
    "Tracking from EL": "Tracking da EL",
    "DL now (Doppler)": "DL ora (Doppler)",
    "TRACKING (rotator)": "TRACKING (rotore)",
    "Choose a satellite": "Scegli un satellite",
    "Track with the rotator": "Segui con il rotore",
    "waiting for the repeat": "attesa della ripetizione",
    "Next SSTV passes (UTC)": "Prossimi passaggi SSTV (UTC)",
    "end of the transmission": "fine della trasmissione",
    "Pictures of this program": "Immagini di questo programma",
    "Connect the rotator first": "Collega prima il rotore",
    "Move when the error is over": "Muovi quando l'errore supera",
    "This transmitter has no downlink": "Questo trasmettitore non ha downlink",
    "Update elements and transmitters": "Aggiorna elementi e trasmettitori",
    "Next satellite without SSTV after": "Satellite seguente senza SSTV dopo",
    "No SSTV pass in the next 12 hours": "Nessun passaggio SSTV nelle prossime 12 ore",
    "QO-100 NB SDR receiver (SSB · CW)": "Ricevitore SDR QO-100 NB (SSB · CW)",
    "Rotator not connected: fixed antenna": "Rotore non collegato: antenna fissa",
    "Double click a transmitter in SATELLITES": "Doppio clic su un trasmettitore in SATELLITI",
    "Set your locator to compute the position": "Imposta il locatore per calcolare la posizione",
    "click on the spectrum to tune, wheel = fine": "clic sullo spettro per sintonizzare, rotella = fine",
    "Set your locator and update the elements first": "Imposta il locatore e aggiorna prima gli elementi",
    "SSTV AUTO is using the receiver: stop it first": "SSTV AUTO usa il ricevitore: fermalo prima",
    "click: listen with the NB SDR receiver (SSB / CW)": "clic: ascolta con il ricevitore SDR NB (SSB / CW)",
    "The pictures go to the SSTV gallery. Receive only.": "Le immagini vanno nella galleria SSTV. Solo ricezione.",
    "Choose a satellite and connect the rotator (ROTATOR tab)": "Scegli un satellite e collega il rotore (scheda ROTORE)",
    "Satellites (tracking · rotator · MONITOR SDR · SSTV AUTO)": "Satelliti (tracking · rotore · MONITOR SDR · SSTV AUTO)",
    "No elements yet: press 'Update elements and transmitters'": "Ancora nessun elemento: premi 'Aggiorna elementi e trasmettitori'",
    "CelesTrak elements and SatNOGS DB transmitters (internet, ~10 s)": "Elementi CelesTrak e trasmettitori SatNOGS DB (internet, ~10 s)",
    "LO of a converter in front of the receiver (0 = direct reception)": "LO di un convertitore davanti al ricevitore (0 = ricezione diretta)",
    "Transmitters (double click: MONITOR SDR on the downlink with Doppler)": "Trasmettitori (doppio clic: MONITOR SDR sul downlink con Doppler)",
    "No elements for this satellite: press 'Update elements and transmitters'": "Nessun elemento per questo satellite: premi 'Aggiorna elementi e trasmettitori'",
    "Your Maidenhead locator (4 or 6 characters): passes and Doppler are computed for it": "Il tuo locatore Maidenhead (4 o 6 caratteri): passaggi e Doppler sono calcolati per lui",
    "Narrow signals only: DATV is not allowed in the NB transponder · click the RX spectrum to listen (SSB/CW)": "Solo segnali stretti: la DATV non è ammessa nel transponder NB · clic sullo spettro RX per ascoltare (SSB/CW)",
    "File": "File",
    "Help": "Aiuto",
    "Quit": "Esci",
    "Restart": "Riavvia",
    "Video": "Video",
    "The language is applied after a restart": "La lingua si applica dopo il riavvio",    "Feedback and ranks": "Feedback e gradi",
    "Voice alerts (English)": "Avvisi vocali (inglese)",
    "On": "Acceso", "Voice": "Voce", "Volume": "Volume", "Position every": "Posizione ogni", "never": "mai",
    "Test": "Prova", "later": "più tardi",
    "BPSK beacon (AO-40 format)": "faro BPSK (formato AO-40)",
    "Satellite {s}: {t} -> mode {m}": "Satellite {s}: {t} -> modo {m}",
    "MONITOR SDR moved to {r}": "MONITOR SDR spostato su {r}", "SSTV RX moved to {r}": "RX SSTV spostato su {r}",
    "Window layout": "Disposizione delle finestre", "Window bar": "Barra delle finestre",
    "Auto (only with one monitor)": "Automatica (solo con un monitor)", "Always": "Sempre", "Off": "Spenta",
    "Guides when moving a panel": "Guide quando sposti un pannello",
    "Factory layout (default)": "Disposizione di fabbrica (predefinita)",
    "Save the current layout as…": "Salva la disposizione attuale come…",
    "Delete a saved layout": "Elimina una disposizione salvata", "Layout at start": "Disposizione all'avvio",
    "Last used": "Ultima usata", "Name of the layout": "Nome della disposizione",
    "Window layout saved": "Disposizione delle finestre salvata", "factory": "di fabbrica",
    "Windows": "Finestre", "Windows of the modules": "Finestre dei moduli", "this panel": "questo pannello",
    "Dock on the left of the window": "Attacca a sinistra della finestra",
    "Dock on the right of the window": "Attacca a destra della finestra",
    "Dock at the top of the window": "Attacca in alto nella finestra",
    "Dock at the bottom of the window": "Attacca in basso nella finestra",
    "On the left of {n}": "A sinistra di {n}", "On the right of {n}": "A destra di {n}",
    "Above {n}": "Sopra {n}", "Below {n}": "Sotto {n}", "On top of {n} (tab)": "Sovrapposto a {n} (scheda)",
    "Male 1": "Maschile 1", "Male 2": "Maschile 2", "Female 1": "Femminile 1", "Female 2": "Femminile 2",
    "Azimuth and elevation spoken during the pass": "Azimut ed elevazione detti durante il passaggio",
    "Click a column to sort · Next AOS = priority (in view first)":
        "Clic su una colonna per ordinare · Prossimo AOS = priorità (prima quelli in vista)",
}


TABLES = {"it": IT}


def _load_tsv(path=None):
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "i18n_langs.tsv")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return
    for code in _TSV_COLS:
        TABLES.setdefault(code, {})
    for line in lines:
        if not line or line.startswith("#"):
            continue
        cells = line.split("\t")
        for code, val in zip(_TSV_COLS, cells[1:]):
            if val:
                TABLES[code][cells[0]] = val


_load_tsv()


def table():
    return TABLES.get(LANG, {})


def T(text):
    return TABLES.get(LANG, {}).get(text, text) if LANG != "en" else text


def set_language(lang):
    global LANG
    LANG = lang if lang in dict(LANGUAGES) else "en"


def translate_tree(root):
    """Translate the static texts of every child widget once, after the window is built."""
    if LANG == "en":
        return
    IT = table()                                       # v0.26.0: table of the chosen language (name kept)
    widgets = [root] + root.findChildren(W.QWidget)
    for act in root.findChildren(W.QAction):           # v0.26.0: menus
        if act.text() in IT:
            act.setText(IT[act.text()])
        if act.toolTip() in IT:
            act.setToolTip(IT[act.toolTip()])
    for w in widgets:
        if isinstance(w, W.QTabWidget):                # v0.26.0: tabs
            for i in range(w.count()):
                if w.tabText(i) in IT:
                    w.setTabText(i, IT[w.tabText(i)])
        if isinstance(w, (W.QRadioButton, W.QToolButton)) and w.text() in IT:
            w.setText(IT[w.text()])
        if isinstance(w, W.QMenu) and w.title() in IT:
            w.setTitle(IT[w.title()])
        if isinstance(w, (W.QLabel, W.QPushButton, W.QCheckBox)) and w.text() in IT:
            w.setText(IT[w.text()])
        elif isinstance(w, W.QGroupBox) and w.title() in IT:
            w.setTitle(IT[w.title()])
        elif isinstance(w, W.QDockWidget) and w.windowTitle() in IT:
            w.setWindowTitle(IT[w.windowTitle()])
        if isinstance(w, W.QComboBox):
            for i in range(w.count()):
                if w.itemText(i) in IT:
                    w.setItemText(i, IT[w.itemText(i)])
        if isinstance(w, (W.QSpinBox, W.QDoubleSpinBox)) and w.specialValueText() in IT:
            w.setSpecialValueText(IT[w.specialValueText()])
        if w.toolTip() in IT:
            w.setToolTip(IT[w.toolTip()])
