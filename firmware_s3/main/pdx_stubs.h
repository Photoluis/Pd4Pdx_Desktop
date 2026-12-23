/* ESP32_PDX_DATV S3 firmware - IZ7PDX
 * rf_s3.c comes from the ESP32-S3-CAM_PDX DATV Beacon: no station sequencer and no crystal table here
 * (the host applies the PPM correction to the frequency it sends). */
#pragma once
#include <stdint.h>

static inline void pdx_seq_tx(void) {}
static inline void pdx_seq_tx_end(void) {}
static inline int32_t pdx_xtal_corr_hz(uint64_t f_hz) { (void)f_hz; return 0; }
