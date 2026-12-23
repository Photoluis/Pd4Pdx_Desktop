/* ESP32_PDX_DATV - ESP32-C5 radio for the host protocol - IZ7PDX
 * Modulator from the ESP32-C5 Dual-Band DATV beacon (rf_c5.c): Wi-Fi TX DAC replay from two RAM banks swapped by the
 * CPU (ping-pong at 40 MS/s), QPSK RRC 0.35 computed in real time, fractional symbol rate. Here the symbols come from
 * the host over the native USB, read at register level inside the TX loop (single core, interrupts masked). */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

#define PDX_C5_ANT_GPIO   26          /* ESP32-C5-Zero antenna switch: 1 = IPEX, 0 = PCB (ceramic) */
#define PDX_C5_AMP_MAX    480         /* DAC peak at host amplitude 480 (10-bit DAC, +-511; the table is scaled to its worst-case peak, so it never clips). 0.2.0 had 300 = -4.1 dB vs the C3 */
#define PDX_C5_SR_MIN     25000u
#define PDX_C5_SR_MAX     500000u
#define PDX_C5_RING_BYTES 16384u      /* 65536 symbols: 0.13 s at 500 kS (bank 0 is small) */

esp_err_t pdx_rf_init(void);
extern volatile const char *pdx_rf_stage;   /* last init step started (diagnostics) */
bool pdx_rf_tune_khz(uint32_t khz);   /* 2300..2500 MHz and 4900..5900 MHz */
uint32_t pdx_rf_khz(void);
/* phases x hold at 40 MS/s for a symbol rate; 0 = not realizable */
uint32_t pdx_rf_sps(uint32_t sr, uint32_t *hold);

/* symbol ring (4 symbols per byte, bit 0 = I, bit 1 = Q, 1 = +1, first symbol in the low bits), bank 0 */
extern uint8_t pdx_ring[PDX_C5_RING_BYTES];
extern uint32_t pdx_ring_w;           /* bytes written */
extern uint32_t pdx_ring_rs;          /* symbols read */

/* USB Serial/JTAG at register level (no driver, no interrupts) */
int pdx_usb_read(uint8_t *buf, int n);
void pdx_usb_write(const void *data, int n, uint32_t timeout_us);

typedef struct {
    uint32_t sr, amp, max_ms, reserve_bytes, idle_end_ms;
} pdx_tx_req_t;
typedef struct {
    uint32_t intervals, symbols, underruns, overruns, late_max, fill_max, stopped, drained, usb_bytes, ring_overflow;
} pdx_tx_res_t;
/* runs the whole TX (blocking, interrupts masked): reads the host symbols, sends the fill reports, ends when the ring has
 * drained and the host has been silent for idle_end_ms, at max_ms, or with BOOT (GPIO28) pressed. NULL = done */
const char *pdx_rf_tx_host(const pdx_tx_req_t *q, pdx_tx_res_t *r);
