/* ESP32_PDX_DATV - ESP32-C5 radio for the host protocol - IZ7PDX
 *
 * The register map, the DAC replay and the QPSK generator come from the ESP32-C5 Dual-Band DATV beacon (rf_c5.c, same
 * author, GPL-3.0), proven in RF at 13 and 6 cm with 333/250/125/100/66 kS:
 *   - replay control 0x600A900C: bit31 start, bit19 loop, bit17 = 40 MS/s, [13:0] words;
 *   - bank owner 0x60095004: 0x200 -> bank A 0x40820000, 0x400 -> bank B 0x40840000; the CPU swaps the owner every half
 *     bank (n = 12000 words = 300 us) and refills the bank it has just got back;
 *   - 0x600A9008 [20:17] = 0xF (source field) before every TX, force_txon() for the RF;
 *   - QPSK RRC 0.35 from a table qpsk_t[phase][8-symbol history], each phase held `hold` words, plus one extra word
 *     every fx.sr/fx.fr symbols (fractional symbol rate: 333 000 S/s exact).
 * New here: the symbols come from a ring filled from the native USB, polled at register level in the dead time of
 * every interval (the TX runs with interrupts masked on the only core), and the fill reports go back the same way. */
#include "rf_c5h.h"

#include <math.h>
#include <string.h>
#include "esp_attr.h"
#include "esp_cpu.h"
#include "esp_event.h"
#include "esp_heap_caps_init.h"
#include "esp_netif.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "heap_memory_layout.h"
#include "nvs_flash.h"
#include "soc/gpio_reg.h"
#include "soc/soc.h"
#include "soc/usb_serial_jtag_reg.h"

#define SRAM_OWNER 0x60095004u                 /* HP_SYSTEM_SRAM_USAGE_CONF_REG */
#define DUMP_BASE  0x600A9000u                 /* capture / replay block (MODEM0 + 0x9000) */
#define BANK_CAP   ((volatile uint32_t *)0x40830000u)
#define BANK_A     ((volatile uint32_t *)0x40820000u)
#define BANK_B     ((volatile uint32_t *)0x40840000u)
#define N_WORDS    12000u                      /* words per bank: 300 us at 40 MS/s */
#define STOP_MASK  (1u << 28)                  /* BOOT button */

SOC_RESERVE_MEMORY_REGION(0x40820000, 0x40840000, c5_rf_bank1);
SOC_RESERVE_MEMORY_REGION(0x40840000, 0x4084C000, c5_rf_bank2_lo);

extern void adctrig(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t);
extern void phy_set_freq(unsigned mhz, int khz);
extern void phy_stop_tx_tone(unsigned);
extern void phy_pbus_workmode(void);
extern void phy_pbus_xpd_rx_on(unsigned);
extern void phy_pbus_xpd_tx_off(void);
extern void phy_set_rxclk_en(unsigned);
extern void phy_txcal_work_mode(void);
extern void force_txon(int on);

/* required by librftest.a: no RF test shell */
int cmd_parse(char *cmd, char *name, int *argc, char **argv)
{
    (void)cmd; (void)name; (void)argc; (void)argv;
    return -1;
}

static inline uint32_t rd(uint32_t a) { return *(volatile uint32_t *)a; }
static inline void wr(uint32_t a, uint32_t v) { *(volatile uint32_t *)a = v; }

uint8_t pdx_ring[PDX_C5_RING_BYTES];
uint32_t pdx_ring_w, pdx_ring_rs;

static uint32_t cur_khz;
static bool rf_hw_ready;

volatile const char *pdx_rf_stage = "-";
#define TRY(x) do { pdx_rf_stage = #x; esp_err_t _e = (x); if (_e != ESP_OK) return _e; } while (0)

esp_err_t pdx_rf_init(void)
{
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        TRY(nvs_flash_erase());
        e = nvs_flash_init();
    }
    TRY(e);
    TRY(esp_netif_init());
    TRY(esp_event_loop_create_default());
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    TRY(esp_wifi_init(&cfg));
    TRY(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    TRY(esp_wifi_set_mode(WIFI_MODE_NULL));    /* no frames from the driver: the Wi-Fi only calibrates the PHY */
    TRY(esp_wifi_start());
    TRY(esp_wifi_set_ps(WIFI_PS_NONE));
    TRY(esp_wifi_set_promiscuous(true));
    TRY(esp_wifi_set_channel(1, WIFI_SECOND_CHAN_NONE));
    pdx_rf_stage = "ok";
    return ESP_OK;
}

static void rx_idle(void)
{
    phy_stop_tx_tone(1);
    phy_pbus_workmode();
    phy_pbus_xpd_tx_off();
    phy_pbus_xpd_rx_on(1);
    phy_set_rxclk_en(1);
}

/* short RX capture: configures the dump block the first time (as in the beacon) */
static void capture_prep(void)
{
    rx_idle();
    for (unsigned j = 0; j < 256; j++) BANK_CAP[j] = 0xA5A0055Au;
    const uint32_t owner = rd(SRAM_OWNER);
    adctrig(255, 0, 0, 0, 0, 0, 0, 0, 0);
    wr(SRAM_OWNER, owner);
}

bool pdx_rf_tune_khz(uint32_t khz)
{
    if (khz < 2300000u || (khz > 2500000u && khz < 4900000u) || khz > 5900000u) return false;
    phy_set_freq(khz / 1000u, (int)(khz % 1000u));   /* the host already applied the crystal correction */
    rx_idle();
    cur_khz = khz;
    if (!rf_hw_ready) {
        rf_hw_ready = true;
        capture_prep();
    }
    return true;
}

uint32_t pdx_rf_khz(void) { return cur_khz; }

static void dump_src_cfg(void) { wr(DUMP_BASE + 8u, (rd(DUMP_BASE + 8u) & ~0x1E0000u) | 0x1E0000u); }

/* ------------------------------------------------------------------ USB Serial/JTAG, register level */
int pdx_usb_read(uint8_t *buf, int n)
{
    int i = 0;
    while (i < n && (REG_READ(USB_SERIAL_JTAG_EP1_CONF_REG) & USB_SERIAL_JTAG_SERIAL_OUT_EP_DATA_AVAIL))
        buf[i++] = (uint8_t)REG_READ(USB_SERIAL_JTAG_EP1_REG);
    return i;
}

void pdx_usb_write(const void *data, int n, uint32_t timeout_us)
{
    const uint8_t *p = data;
    const int64_t t0 = esp_timer_get_time();
    while (n > 0) {
        if (REG_READ(USB_SERIAL_JTAG_EP1_CONF_REG) & USB_SERIAL_JTAG_SERIAL_IN_EP_DATA_FREE) {
            int k = 0;
            while (k < 64 && n > 0 && (REG_READ(USB_SERIAL_JTAG_EP1_CONF_REG) & USB_SERIAL_JTAG_SERIAL_IN_EP_DATA_FREE)) {
                REG_WRITE(USB_SERIAL_JTAG_EP1_REG, *p++);
                n--;
                k++;
            }
            REG_WRITE(USB_SERIAL_JTAG_EP1_CONF_REG, USB_SERIAL_JTAG_WR_DONE);
        } else if (esp_timer_get_time() - t0 > (int64_t)timeout_us) {
            return;                              /* nobody reads the port: drop */
        }
    }
}

/* ------------------------------------------------------------------ QPSK RRC 0.35 */
#define QPSK_SPS_MAX 16u
static uint16_t qpsk_t[QPSK_SPS_MAX][256];
static uint32_t qsps = 15;
static struct { uint32_t p, hi, hq, hold; } qg;
static struct { uint32_t acc, fr, sr, rem, w; } fx;

uint32_t pdx_rf_sps(uint32_t sr, uint32_t *hold)
{
    if (sr < PDX_C5_SR_MIN || sr > PDX_C5_SR_MAX) return 0;
    for (int minh = 8; minh >= 2; minh -= 6)
        for (uint32_t q = 16; q >= 6; q--) {
            const uint32_t h = 40000000u / (q * sr);
            if (h >= (uint32_t)minh && 40000000u - q * h * sr < sr) { *hold = h; return q; }
        }
    return 0;
}

static float rrc_f(float t, float b)
{
    const float pi = 3.14159265f;
    if (fabsf(t) < 1e-6f) return 1.0f - b + 4.0f * b / pi;
    if (fabsf(fabsf(t) - 1.0f / (4.0f * b)) < 1e-4f)
        return b / 1.41421356f * ((1.0f + 2.0f / pi) * sinf(pi / (4.0f * b)) + (1.0f - 2.0f / pi) * cosf(pi / (4.0f * b)));
    return (sinf(pi * t * (1.0f - b)) + 4.0f * b * t * cosf(pi * t * (1.0f + b))) / (pi * t * (1.0f - 16.0f * b * b * t * t));
}

static void qpsk_build(int amp)
{
    float taps[QPSK_SPS_MAX][8], vmax = 0;
    for (unsigned p = 0; p < qsps; p++) {
        float s = 0;
        for (unsigned m = 0; m < 8; m++) {
            taps[p][m] = rrc_f((float)p / (float)qsps + (float)m - 3.5f, 0.35f);
            s += fabsf(taps[p][m]);
        }
        if (s > vmax) vmax = s;                 /* the history with all signs matching the taps */
    }
    for (unsigned p = 0; p < qsps; p++)
        for (unsigned h = 0; h < 256; h++) {
            float s = 0;
            for (unsigned m = 0; m < 8; m++) s += ((h >> m) & 1u ? -1.0f : 1.0f) * taps[p][m];   /* bit m = symbol n-m */
            qpsk_t[p][h] = (uint16_t)((int)lroundf(s / vmax * (float)amp) & 0x3FF);
        }
}

static uint32_t under_events, empty_now;

/* the next cnt words of the waveform, symbols from the ring (empty ring: symbol 0, counted as one underrun event) */
static IRAM_ATTR __attribute__((noinline)) void qpsk_gen_ring(uint32_t *d, uint32_t cnt)
{
    uint32_t p = qg.p, hi = qg.hi, hq = qg.hq, rs = pdx_ring_rs;
    const uint32_t ns = qsps, hold = qg.hold, wb = pdx_ring_w;
    uint32_t acc = fx.acc, rem = fx.rem, w = fx.w;
    const uint32_t fr = fx.fr, sr = fx.sr;
    const uint8_t *const ring = pdx_ring;
    uint32_t *const end = d + cnt;
    while (rem && d < end) { *d++ = w; rem--; }
    while (d < end) {
        w = (uint32_t)qpsk_t[p][hi] | ((uint32_t)qpsk_t[p][hq] << 10);
        uint32_t c = hold;
        if (p == 0) {
            acc += fr;
            if (acc >= sr) { acc -= sr; c++; }
        }
        if (++p == ns) {
            p = 0;
            uint32_t s = 0;
            if ((rs >> 2) != wb) {
                s = (ring[(rs >> 2) & (PDX_C5_RING_BYTES - 1u)] >> ((rs & 3u) * 2u)) & 3u;
                rs++;
                empty_now = 0;
            } else if (!empty_now) {
                empty_now = 1;
                under_events++;
            }
            hi = ((hi << 1) | (~s & 1u)) & 255u;           /* history bit 1 = -1 */
            hq = ((hq << 1) | ((~s >> 1) & 1u)) & 255u;
        }
        const uint32_t room = (uint32_t)(end - d);
        if (c == 8 && room >= 8) {                         /* 333 kS (15 x 8), 500 kS (10 x 8) */
            d[0] = w; d[1] = w; d[2] = w; d[3] = w; d[4] = w; d[5] = w; d[6] = w; d[7] = w;
            d += 8;
        } else if (c == 10 && room >= 10) {                /* 250 kS (16 x 10) */
            d[0] = w; d[1] = w; d[2] = w; d[3] = w; d[4] = w; d[5] = w; d[6] = w; d[7] = w; d[8] = w; d[9] = w;
            d += 10;
        } else if (c <= room) {                            /* lower rates: blocks of 8 */
            uint32_t k = c;
            while (k >= 8u) {
                d[0] = w; d[1] = w; d[2] = w; d[3] = w; d[4] = w; d[5] = w; d[6] = w; d[7] = w;
                d += 8; k -= 8u;
            }
            while (k) { *d++ = w; k--; }
        } else {
            for (uint32_t i = 0; i < room; i++) *d++ = w;
            rem = c - room;
        }
    }
    qg.p = p; qg.hi = hi; qg.hq = hq; pdx_ring_rs = rs;
    fx.acc = acc; fx.rem = rem; fx.w = w;
}

/* bank of the interval: the high half first (it plays first), then the low half */
static IRAM_ATTR __attribute__((noinline)) void bank_fill(volatile uint32_t *dst)
{
    uint32_t *d = (uint32_t *)dst;
    qpsk_gen_ring(d + N_WORDS / 2u, N_WORDS - N_WORDS / 2u);
    qpsk_gen_ring(d, N_WORDS / 2u);
}

/* ------------------------------------------------------------------ TX loop */
static pdx_tx_res_t res;
static uint32_t last_rx, last_rep, reserve;

#define REPORT_CYC  480000u                    /* fill report every 2 ms */
#define GUARD_CYC   400u                       /* stop polling the USB this long before the bank swap */

static IRAM_ATTR __attribute__((noinline)) void usb_service(uint32_t deadline)
{
    uint32_t w = pdx_ring_w;
    const uint32_t full = (pdx_ring_rs >> 2) + PDX_C5_RING_BYTES;
    if (esp_cpu_get_cycle_count() - last_rep >= REPORT_CYC &&
        (REG_READ(USB_SERIAL_JTAG_EP1_CONF_REG) & USB_SERIAL_JTAG_SERIAL_IN_EP_DATA_FREE)) {
        last_rep = esp_cpu_get_cycle_count();
        const uint32_t fill = w - (pdx_ring_rs >> 2);
        const uint32_t pairs = fill > reserve ? (fill - reserve) / 2u : 0u;
        const uint32_t pl = pairs > 65535u ? 65535u : pairs;
        const uint32_t un = under_events > 255u ? 255u : under_events;
        REG_WRITE(USB_SERIAL_JTAG_EP1_REG, 0xB7);
        REG_WRITE(USB_SERIAL_JTAG_EP1_REG, pl & 255u);
        REG_WRITE(USB_SERIAL_JTAG_EP1_REG, pl >> 8);
        REG_WRITE(USB_SERIAL_JTAG_EP1_REG, un);
        REG_WRITE(USB_SERIAL_JTAG_EP1_CONF_REG, USB_SERIAL_JTAG_WR_DONE);
    }
    while ((int32_t)(deadline - esp_cpu_get_cycle_count()) > 0) {
        if (!(REG_READ(USB_SERIAL_JTAG_EP1_CONF_REG) & USB_SERIAL_JTAG_SERIAL_OUT_EP_DATA_AVAIL)) continue;
        if (w == full) { res.ring_overflow++; break; }     /* host ahead of its target: leave it in the USB FIFO */
        pdx_ring[w & (PDX_C5_RING_BYTES - 1u)] = (uint8_t)REG_READ(USB_SERIAL_JTAG_EP1_REG);
        w++;
        res.usb_bytes++;
        last_rx = esp_cpu_get_cycle_count();
    }
    pdx_ring_w = w;
}

static IRAM_ATTR __attribute__((noinline)) void tx_loop(uint32_t max_intervals, uint32_t idle_cyc, uint32_t oa, uint32_t ob,
                                                        uint32_t t0)
{
    volatile uint32_t *own = (volatile uint32_t *)SRAM_OWNER;
    const uint32_t per = N_WORDS * 6u;                            /* 40 MS/s = 6 CPU cycles per word */
    uint32_t tsw = t0 + 50u + (N_WORDS / 2u) * 6u;                /* first swap: interval 0 */
    uint32_t j;
    for (j = 0; j < max_intervals; j++) {
        if ((j & 255u) == 0 && (~REG_READ(GPIO_IN_REG) & STOP_MASK)) { res.stopped = 1; break; }
        while ((int32_t)(esp_cpu_get_cycle_count() - tsw) < 0) {}
        const uint32_t late = esp_cpu_get_cycle_count() - tsw;
        *own = (j & 1u) ? oa : ob;                                /* j even -> B plays, A is refilled */
        if (late > res.late_max) res.late_max = late;
        const uint32_t f0 = esp_cpu_get_cycle_count();
        bank_fill((j & 1u) ? BANK_B : BANK_A);
        const uint32_t fc = esp_cpu_get_cycle_count() - f0;
        if (fc > res.fill_max) res.fill_max = fc;
        usb_service(tsw + per - GUARD_CYC);
        if ((int32_t)(esp_cpu_get_cycle_count() - (tsw + per)) > 0) res.overruns++;
        if ((pdx_ring_rs >> 2) == pdx_ring_w && esp_cpu_get_cycle_count() - last_rx > idle_cyc) { res.drained = 1; j++; break; }
        tsw += per;
    }
    res.intervals = j;
}

const char *pdx_rf_tx_host(const pdx_tx_req_t *q, pdx_tx_res_t *r)
{
    uint32_t hold;
    qsps = pdx_rf_sps(q->sr, &hold);
    if (!qsps) { qsps = 15; return "symbol rate not realizable"; }
    fx.sr = q->sr;
    fx.fr = 40000000u - qsps * hold * q->sr;
    fx.acc = fx.rem = fx.w = 0;
    qpsk_build((int)(q->amp > PDX_C5_AMP_MAX ? PDX_C5_AMP_MAX : q->amp));
    qg.p = qg.hi = qg.hq = 0;
    qg.hold = hold;
    res = (pdx_tx_res_t){0};
    under_events = 0;
    empty_now = 0;
    reserve = q->reserve_bytes;
    const uint32_t rs0 = pdx_ring_rs;

    esp_wifi_set_promiscuous(false);                              /* no RX DMA into the Wi-Fi buffers of bank 2 */
    vTaskDelay(pdMS_TO_TICKS(20));
    const uint32_t ctrl = DUMP_BASE + 0x0Cu;
    const uint32_t owner0 = rd(SRAM_OWNER), ctrl0 = rd(ctrl);
    const uint32_t base = owner0 & ~0x10F00u, oa = base | 0x200u, ob = base | 0x400u;
    qpsk_gen_ring((uint32_t *)BANK_A, N_WORDS / 2u);              /* interval -1: only the low half of A plays */
    bank_fill(BANK_B);
    const uint64_t maxi = (uint64_t)q->max_ms * 40000u / N_WORDS;
    const uint32_t max_intervals = maxi > 0xFFFFFFF0u ? 0xFFFFFFF0u : (uint32_t)maxi;
    const uint32_t idle_cyc = q->idle_end_ms * 240000u;

    dump_src_cfg();
    force_txon(1);
    esp_rom_delay_us(3000);
    static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
    taskENTER_CRITICAL(&mux);
    last_rx = last_rep = esp_cpu_get_cycle_count();
    wr(SRAM_OWNER, oa);
    wr(ctrl, ctrl0 & ~(1u << 31));
    const uint32_t cv = 0x80000u | 0x20000u | N_WORDS;            /* loop, 40 MS/s, n words */
    wr(ctrl, cv);
    const uint32_t t0 = esp_cpu_get_cycle_count();
    wr(ctrl, cv | (1u << 31));
    tx_loop(max_intervals, idle_cyc, oa, ob, t0);
    wr(ctrl, rd(ctrl) & ~(1u << 31));
    wr(ctrl, ctrl0);
    wr(SRAM_OWNER, owner0);
    taskEXIT_CRITICAL(&mux);
    force_txon(0);
    phy_txcal_work_mode();
    pdx_rf_tune_khz(cur_khz);
    esp_wifi_set_promiscuous(true);
    res.symbols = pdx_ring_rs - rs0;
    res.underruns = under_events;
    *r = res;
    return NULL;
}
