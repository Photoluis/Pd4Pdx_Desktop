/* ESP32_PDX_DATV - firmware for the ESP32-C5 - IZ7PDX
 *
 * Speaks the USB protocol of the ESP32-DATV host (SP8ESA, v0.1.1) on the native USB of the ESP32-C5-Zero, so that
 * host/tx_dvbs.py and the GUI drive it like the ESP32-C3 and the ESP32-S3. Modulator of the ESP32-C5 Dual-Band DATV
 * beacon (rf_c5h.c): QPSK RRC 0.35, 13 cm (2300..2450 MHz) and 6 cm (5650..5850 MHz), 25..500 kS.
 *   INFO      -> "ESP32DATV 1 CHIP ESP32C5 CLEAN_TX 1 FW <ver> MODS QPSK SR_MAX 500000 BANDS 13,6 STATION 1"
 *   QPSKT f_MHz baud sps amp secs ifm target dci16 dcq16 gq ph
 *             -> "OK QPSKT LO <Hz> BAUD <Bd> OUT 40000000 AMP <codes> SPS <phases> TARGET <pairs> PA 0 PA_ARMED 0 CHIP ESP32C5 ..."
 *      then raw symbol bytes (4 QPSK symbols per byte, bit 0 = I, bit 1 = Q, 1 = +1, first symbol in the low bits);
 *      4-byte fill reports B7 fill_lo fill_hi underruns (fill in pairs of 2 bytes, without a hidden reserve of ~60 ms);
 *      the TX ends when the host stops and the ring has drained: "TX END symbols=... (buffer drained)".
 *   STATION   -> current antenna and sequencer;  STATION ant on en k5tx d1 d2 d3 d4 hang g1 g2 g3 g4 g5 -> set + NVS
 * LED (WS2812 on GPIO27) as on the beacon: yellow = waiting, red blinking = TX 13 cm, blue blinking = TX 6 cm
 * (1 Hz at -40 dB .. 5 Hz at -5 dB). The BOOT button stops a TX. */
#include <ctype.h>
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "driver/gpio.h"
#include "esp_system.h"
#include "esp_attr.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "led_status.h"
#include "rf_c5h.h"
#include "station_seq.h"

#define FW_VERSION     "PDX-C5-0.2.1"
#define REPORT_US      2000
#define PREFILL_MAX_US 3000000
#define IDLE_END_MS    150

static volatile bool rf_ready;
static RTC_NOINIT_ATTR uint32_t boot_count, boot_magic;   /* survive a warm reset: count boots (diagnostics) */
static volatile const char *boot_stage = "start";   /* INFO shows where the boot is (diagnostics) */
static esp_err_t rf_err = ESP_OK;
static char line_out[240];

static void say(const char *s)
{
    pdx_usb_write(s, (int)strlen(s), 20000);
    pdx_usb_write("\r\n", 2, 20000);
}

static void report(uint32_t reserve)
{
    const uint32_t fill = pdx_ring_w - (pdx_ring_rs >> 2);
    const uint32_t pairs = fill > reserve ? (fill - reserve) / 2u : 0u;
    const uint8_t rep[4] = {0xB7, (uint8_t)(pairs & 255u), (uint8_t)(pairs >> 8), 0};
    pdx_usb_write(rep, 4, 2000);
}

/* ------------------------------------------------------------------ QPSKT */
static void cmd_qpskt(char *args)
{
    double f_mhz = 0;
    long v[10] = {0};
    if (sscanf(args, "%lf %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld", &f_mhz, &v[0], &v[1], &v[2], &v[3], &v[4], &v[5],
               &v[6], &v[7], &v[8], &v[9]) < 11) { say("ERR QPSKT needs: f_MHz baud sps amp secs ifm target dci dcq gq ph"); return; }
    const uint32_t khz = (uint32_t)(f_mhz * 1000.0 + 0.5);
    const long baud = v[0], amp = v[2] ? v[2] : 300, secs = v[3], ifm = v[4], target = v[5];
    const bool b13 = khz >= 2300000u && khz <= 2450000u, b6 = khz >= 5650000u && khz <= 5850000u;
    if (!b13 && !b6) { say("ERR ESP32-C5: frequency outside 2300..2450 and 5650..5850 MHz"); return; }
    uint32_t hold;
    const uint32_t phases = baud > 0 ? pdx_rf_sps((uint32_t)baud, &hold) : 0;
    if (!phases) { say("ERR ESP32-C5: symbol rate 25000..500000 Bd"); return; }
    if (ifm != 0) { say("ERR ESP32-C5: IF offset (ifm) not supported, set it to 0"); return; }
    if (amp < 1 || amp > 480) { say("ERR amp 1..480"); return; }
    if (target < 64 || target > 8000) { say("ERR target 64..8000"); return; }
    if (!pdx_rf_tune_khz(khz)) { say("ERR tuning failed"); return; }
    pdx_station_ant_band(b6);                                      /* antenna output of this band */
    const uint32_t c5amp = (uint32_t)((amp * PDX_C5_AMP_MAX + 240) / 480);
    uint32_t reserve = (uint32_t)baud / 4u * 60u / 1000u;          /* ~60 ms of symbols */
    reserve = reserve < 1024u ? 1024u : reserve > 8192u ? 8192u : reserve;
    reserve &= ~3u;
    snprintf(line_out, sizeof line_out, "OK QPSKT LO %" PRIu32 "000 BAUD %ld OUT 40000000 AMP %" PRIu32 " SPS %" PRIu32
             " HOLD %" PRIu32 " TARGET %ld PA 0 PA_ARMED 0 CHIP ESP32C5 RESERVE %" PRIu32 " ANT %s",
             khz, baud, c5amp, phases, hold, target, reserve, (pdx_st.ant >> (b6 ? 1 : 0)) & 1u ? "IPEX" : "PCB");
    pdx_ring_w = pdx_ring_rs = 0;
    say(line_out);

    pdx_seq_tx();                                                  /* relays RX -> TX before the RF */
    /* prefill: the reserve, or what the host sends within 3 s (short streams) */
    static uint8_t buf[64];
    const int64_t t0 = esp_timer_get_time();
    int64_t last_rx = t0, last_rep = 0;
    while (pdx_ring_w < reserve && esp_timer_get_time() - t0 < PREFILL_MAX_US) {
        const int n = pdx_usb_read(buf, sizeof buf);
        const int64_t now = esp_timer_get_time();
        for (int i = 0; i < n; i++) pdx_ring[pdx_ring_w++ & (PDX_C5_RING_BYTES - 1u)] = buf[i];
        if (n) last_rx = now;
        else if (pdx_ring_w && now - last_rx > IDLE_END_MS * 1000) break;   /* a short stream has already ended */
        if (now - last_rep >= REPORT_US) { last_rep = now; report(reserve); }
    }
    if (!pdx_ring_w) {
        pdx_seq_tx_end();
        say("TX END symbols=0 (no data from the host)");
        return;
    }
    const double db = 20.0 * log10((double)amp / 480.0);
    if (b6) pdx_led_tx6(db); else pdx_led_tx(db);                  /* blinking red (13 cm) / blue (6 cm) */
    const pdx_tx_req_t q = {.sr = (uint32_t)baud, .amp = c5amp, .reserve_bytes = reserve, .idle_end_ms = IDLE_END_MS,
                            .max_ms = (uint32_t)(secs > 0 && secs <= 86400 ? secs : 86400) * 1000u};
    pdx_tx_res_t r;
    const int64_t tx0 = esp_timer_get_time();
    const char *e = pdx_rf_tx_host(&q, &r);
    const uint32_t ms = (uint32_t)((esp_timer_get_time() - tx0) / 1000);
    pdx_led_idle();
    pdx_seq_tx_end();
    if (e) { snprintf(line_out, sizeof line_out, "TX END symbols=0 (%s)", e); say(line_out); return; }
    snprintf(line_out, sizeof line_out, "TX END symbols=%" PRIu32 " ms=%" PRIu32 " underruns=%" PRIu32 " late=%" PRIu32
             " overruns=%" PRIu32 " fill_max=%" PRIu32 " usb=%" PRIu32 " (%s)", r.symbols, ms, r.underruns, r.late_max,
             r.overruns, r.fill_max, r.usb_bytes, r.stopped ? "BOOT button" : r.drained ? "buffer drained" : "time limit");
    say(line_out);
    /* the host stops sending when it reads TX END: what is still on the way is symbols, not commands */
    const int64_t t1 = esp_timer_get_time();
    while (esp_timer_get_time() - t1 < 300000) {
        if (!pdx_usb_read(buf, sizeof buf)) vTaskDelay(1);
    }
}

static void handle_line(char *line)
{
    while (*line && isspace((unsigned char)*line)) line++;
    char *end = line + strlen(line);
    while (end > line && isspace((unsigned char)end[-1])) *--end = 0;
    if (!*line) return;
    if (!strcmp(line, "INFO")) {
        snprintf(line_out, sizeof line_out, "ESP32DATV 1 CHIP ESP32C5 CLEAN_TX 1 FW " FW_VERSION
                 " MODS QPSK SR_MAX 500000 BANDS 13,6 STATION 2 BOOT %s RESET %d BOOTS %" PRIu32 " RF %s", (const char *)boot_stage,
                 (int)esp_reset_reason(), boot_count, (const char *)pdx_rf_stage);   /* RF last: the step name has spaces */
        say(line_out);
    } else if (!rf_ready || rf_err != ESP_OK) {
        say(rf_err != ESP_OK ? "ERR radio init failed" : "ERR radio not ready yet");
    } else if (!strncmp(line, "QPSKT ", 6)) {
        cmd_qpskt(line + 6);
    } else if (!strcmp(line, "STATION")) {
        pdx_station_line(line_out, sizeof line_out);
        say(line_out);
    } else if (!strncmp(line, "STATION ", 8)) {
        const char *e = pdx_station_set(line + 8);
        if (e) { snprintf(line_out, sizeof line_out, "ERR %s", e); say(line_out); }
        else { pdx_station_line(line_out, sizeof line_out); say(line_out); }
    } else if (!strncmp(line, "PSK8T", 5) || !strncmp(line, "A16T", 4) || !strncmp(line, "A32T", 4)) {
        say("ERR ESP32-C5 firmware " FW_VERSION ": only QPSK (DVB-S, DVB-S2 QPSK)");
    } else if (!strncmp(line, "PA ", 3)) {
        say("ERR no PA enable output: use the STATION sequencer");
    } else {
        say("ERR unknown command");
    }
}

/* the link task runs the TX itself: its stack is in bank 0 (static), never in the banks the radio owns during the TX */
static StackType_t link_stack[6144];
static StaticTask_t link_tcb;

static void link_task(void *arg)
{
    say("PDX-C5 BOOT " FW_VERSION);   /* the USB is served from now on, also while the radio starts */
    static uint8_t buf[64];
    static char line[256];
    size_t ll = 0;
    for (;;) {
        const int n = pdx_usb_read(buf, sizeof buf);
        for (int i = 0; i < n; i++) {
            if (buf[i] == '\n') { line[ll] = 0; handle_line(line); ll = 0; }
            else if (ll < sizeof line - 1) line[ll++] = (char)buf[i];
        }
        if (!n) vTaskDelay(1);
    }
}

void app_main(void)
{
    if (boot_magic != 0x5044B007u) { boot_magic = 0x5044B007u; boot_count = 0; }
    boot_count++;
    /* highest priority: the USB is served even if the Wi-Fi/PHY start spins (one core) */
    xTaskCreateStatic(link_task, "pdx_link", sizeof link_stack / sizeof link_stack[0], NULL, configMAX_PRIORITIES - 1,
                      link_stack, &link_tcb);
    const gpio_config_t boot = {.pin_bit_mask = 1ull << 28, .mode = GPIO_MODE_INPUT, .pull_up_en = GPIO_PULLUP_ENABLE};
    gpio_config(&boot);
    boot_stage = "rf";
    rf_err = pdx_rf_init();
    boot_stage = rf_err == ESP_OK ? "station" : "rf_failed";
    pdx_station_init();                                            /* antenna and relays from NVS, RX state */
    boot_stage = "led";
    pdx_led_init();                                                /* yellow: waiting */
    boot_stage = rf_err == ESP_OK ? "ready" : "rf_failed";
    rf_ready = true;
}
