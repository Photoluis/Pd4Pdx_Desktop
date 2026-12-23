/* ESP32_PDX_DATV - station sequencer and antenna output of the ESP32-C5 - IZ7PDX
 * From the sequencer of the ESP32-S3-CAM_PDX DATV Beacon part 2 (station_seq.c), with the GPIO of each output chosen
 * by the host. Five outputs for external relays, active HIGH (at rest, board off or rebooting, with the external
 * pull-downs, the station is in RX with the PA off):
 *   K1 PTT IN    ESP output to the PA input (TX) / to the receiver (RX)
 *   K2 PTT OUT   antenna to the PA output (TX) / to the preamplifiers (RX)
 *   K3 PREAMP 1  on in RX only
 *   K4 PREAMP 2  on in RX only
 *   K5 EXTRA     TX mode (e.g. PA supply: last on, first off) or RX mode
 * RX -> TX: preamplifiers off, d1, K2, d2, K1, d3, K5 (TX mode), d4, then the RF.
 * TX -> RX: (RF already off) K5, d3, K1, d2, K2, d1, preamplifiers on; "hang" ms after the end of the TX.
 * Antenna: GPIO26 of the ESP32-C5-Zero, 1 = IPEX, 0 = PCB (ceramic), chosen per band at every TX start
 * (bit 0 = 13 cm on IPEX, bit 1 = 6 cm on IPEX). Everything is kept in NVS. */
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define PDX_SEQ_N        5
#define PDX_SEQ_D_MAX    1000u
#define PDX_SEQ_HANG_MAX 3000u

typedef struct {
    uint16_t version;
    uint8_t ant;                  /* bit 0: 13 cm on IPEX, bit 1: 6 cm on IPEX (0 = PCB) */
    uint8_t on;                   /* 0 = sequencer off: outputs always low */
    uint8_t en;                   /* bit 0..4 = K1..K5 used */
    uint8_t k5_tx;                /* 1 = K5 in TX mode, 0 = RX mode */
    int8_t gpio[PDX_SEQ_N];
    uint8_t reserved;
    uint16_t d_ms[4];
    uint16_t hang_ms;
} pdx_station_t;

extern pdx_station_t pdx_st;

void pdx_station_init(void);             /* at boot: NVS, antenna, outputs low then RX state */
/* "STATION ant on en k5 d1 d2 d3 d4 hang g1 g2 g3 g4 g5" (ant 0..3 = per-band mask): NULL = applied (saved if changed) */
const char *pdx_station_set(const char *args);
int pdx_station_line(char *b, unsigned n);   /* "OK STATION ..." */
bool pdx_station_gpio_ok(int g);
void pdx_station_ant_band(bool band6);   /* antenna output of the band (before the TX) */

void pdx_seq_tx(void);                   /* blocking: RX -> TX (before the RF) */
void pdx_seq_tx_end(void);               /* RX after "hang" (after the RF) */
