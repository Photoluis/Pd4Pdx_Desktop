# Pd4Pdx RTL Debug

Ricevitore DVB-S2 minimale per la sola RTL-SDR, per capire perché la RTL riceve "a tratti".

- La catena di ricezione è quella **congelata della v0.6.2** del 06/12/2026, l'ultima che decodificava dal vivo il beacon QO-100 WB senza interruzioni (`rtl_core_v062.py`).
- Usa gli stessi binari leandvb/ldpc_tool di `rx/bin`. All'avvio lo strumento ne controlla lo SHA-256 rispetto alla v0.6.2.
- Funziona **solo in ricezione**: non trasmette e non tocca le schede, la Pluto o la SDRplay.

## Avvio

`RTL_Debug.bat`, oppure il collegamento "Pd4Pdx RTL Debug" sul Desktop. Usa il `.venv` di Pd4Pdx Desktop.

Chiudi prima il Pd4Pdx Desktop o qualsiasi altro programma che usa la RTL.

## Tasti

| Tasto | Cosa fa |
|---|---|
| START RX | Ricezione con le impostazioni della riga in alto. Ogni secondo scrive una riga in `logs/rtl_debug_*.csv`. |
| VIDEO (ffplay) | Apre il video ricevuto. |
| REC IQ 10 s | Salva i byte grezzi della RTL in `rec/*.u8`, con le impostazioni in un `.json` accanto. |
| DECODE FILE | Decodifica una registrazione senza tempo reale. Se si sgancia anche qui, la causa è il segnale e non il PC o l'USB. |
| PLAY FILE | Riproduce una registrazione nella catena in tempo reale. |
| AUTO TEST | Sette prove da 20 s sullo stesso segnale, poi una tabella in `logs/autotest_*.csv`. Le prove sono: v0.6.2 esatta, rate 2,048 e 1,92 MS/s, lotto LDPC 1 (di oggi), guadagno 8,7 e 29,7 dB, poi di nuovo v0.6.2. |

## Le misure

| Misura | Cosa indica |
|---|---|
| TS pkt/s | Pacchetti TS al secondo. Riferimento per il beacon 1500 kS: circa 1400 (il 06/12 con la RTL erano 1390). |
| CC errors | Pacchetti TS persi. |
| stalls | Pause del TS oltre 0,5 s. |
| frame-lock losses | Sganci del frame. |
| LDPC failures | Frame che il correttore non riesce a riparare. |
| USB delivery | Campioni arrivati rispetto alla velocità nominale. Sotto 100 % vuol dire campioni persi prima del programma. Va letta su prove lunghe, dopo 20 s o più. |
| buffer lost / queue drops | Campioni scartati dal programma perché era in ritardo. |
| level / clipped | Livello in dBFS e percentuale di campioni tagliati. Il taglio indica un ingresso troppo forte. |
