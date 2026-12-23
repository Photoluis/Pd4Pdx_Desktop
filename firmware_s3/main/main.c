/* ESP32_PDX_DATV - firmware for the ESP32-S3 - IZ7PDX
 *
 * Speaks the USB protocol of the ESP32-DATV host (SP8ESA, v0.1.1) so that host/tx_dvbs.py and the GUI drive an ESP32-S3
 * the same way as the ESP32-C3. The I/Q modulator is the one of the ESP32-S3-CAM_PDX DATV Beacon (rf_s3.c: Wi-Fi TX
 * DAC, RRC 0.35, QPSK, about 2 MS/s). LED (WS2812 on GPIO48) as on the beacon: yellow = waiting, red blinking = TX
 * (1 Hz at -40 dB .. 5 Hz at -5 dB of the DAC full scale).
 *
 * Link: the native USB Serial/JTAG port and UART0 (USB-UART bridge, e.g. CH343) at LINK_BAUD; the first port that
 * sends a command becomes the active one.
 *   INFO                    -> "ESP32DATV 1 CHIP ESP32S3 CLEAN_TX 1 FW <ver> MODS QPSK"
 *   QPSKT f_MHz baud sps amp secs ifm target dci16 dcq16 gq ph
 *                           -> "OK QPSKT LO <Hz> BAUD <Bd> OUT <S/s> AMP <codes> SPS <n> TARGET <pairs> PA 0 PA_ARMED 0 CHIP ESP32S3"
 *     then raw symbol bytes (4 QPSK symbols per byte, bit 0 = I, bit 1 = Q, 1 = +1, first symbol in the low bits);
 *     the ESP sends 4-byte fill reports B7 fill_lo fill_hi underruns (fill in pairs of 2 bytes) among the text lines.
 *     When the host stops sending, the buffer drains and the TX ends: "TX END symbols=... (buffer drained)".
 *   PSK8T / A16T / A32T     -> ERR (QPSK only in this version)
 * The reported fill leaves out a reserve of ~60 ms of symbols kept in the ring: the host keeps its usual small target
 * (sized for the C3 native USB) while the S3 rides out the extra latency of a USB-UART bridge. */
#include <ctype.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "driver/uart.h"
#include "driver/usb_serial_jtag.h"
#include "esp_attr.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include <math.h>
#include "led_status.h"
#include "rf_s3.h"

#define FW_VERSION  "PDX-S3-0.2.0"
#define LINK_BAUD   3000000
#define RING_BYTES  32768u                  /* 131072 symbols: 0.13 s at 1 MBd, internal RAM */
#define UART_PORT   UART_NUM_0
#define REPORT_US   2000                    /* fill report period while streaming */
#define IDLE_END_US 150000                  /* no bytes for this long + empty ring = the host has finished */
#define PREFILL_MAX_US 3000000

enum { PORT_NONE, PORT_USB, PORT_UART };

static DRAM_ATTR uint8_t ring_buf[RING_BYTES];
static pdx_rf_ring_t ring = {.buf = ring_buf, .size = RING_BYTES};

typedef struct {
    uint32_t khz, baud, amp, secs, target;
    int dci, dcq;
} tx_req_t;

static tx_req_t req;
static SemaphoreHandle_t req_sem, tuned_sem;
static volatile int active_port = PORT_NONE;
static volatile bool streaming, drained, tx_running, tx_done;
static volatile uint32_t reserve_bytes;
static volatile bool tune_ok;
static volatile bool rf_ready;
static char end_line[160];
static char ok_line[200];

/* ---------------------------------------------------------------- link I/O (core 1 only) */
static bool usb_ok;

static void link_write(const void *data, size_t n)
{
    if (active_port == PORT_USB && usb_ok) usb_serial_jtag_write_bytes(data, n, 0);
    else uart_write_bytes(UART_PORT, data, n);
}

static void link_print(const char *s)
{
    link_write(s, strlen(s));
    link_write("\r\n", 2);
}

/* reads from the active port, or from both while none is active */
static int link_read(uint8_t *buf, size_t n, int *from)
{
    int got;
    if (active_port != PORT_UART && usb_ok) {
        got = usb_serial_jtag_read_bytes(buf, n, 0);
        if (got > 0) { *from = PORT_USB; return got; }
    }
    if (active_port != PORT_USB) {
        got = uart_read_bytes(UART_PORT, buf, n, 0);
        if (got > 0) { *from = PORT_UART; return got; }
    }
    return 0;
}

/* ---------------------------------------------------------------- TX (core 0) */
static IRAM_ATTR bool tx_abort(void) { return drained; }

static void tx_task(void *arg)
{
    for (;;) {
        xSemaphoreTake(req_sem, portMAX_DELAY);
        tune_ok = pdx_rf_tune(req.khz);
        xSemaphoreGive(tuned_sem);
        if (!tune_ok) continue;
        /* wait for the reserve (or the host's first block at low rates), then RF on */
        const int64_t t0 = esp_timer_get_time();
        while (streaming && ring.w - ring.r < reserve_bytes && esp_timer_get_time() - t0 < PREFILL_MAX_US) esp_rom_delay_us(200);
        uint32_t ms = 0;
        const pdx_rf_stats_t *st = pdx_rf_last_stats();
        if (ring.w != ring.r && !drained) {
            tx_running = true;
            pdx_led_tx(20.0 * log10((double)req.amp / PDX_RF_AMP_MAX));   /* red blinking, 1..5 Hz with the level (as the beacon) */
            ms = pdx_rf_tx_qpsk_ring((int)req.amp, req.baud, req.dci / 16, req.dcq / 16, req.secs * 1000u, &ring, tx_abort);
            tx_running = false;
            pdx_led_idle();                                                /* yellow: waiting */
            snprintf(end_line, sizeof end_line, "TX END symbols=%" PRIu32 " ms=%" PRIu32 " underruns=%" PRIu32 " late=%" PRIu32
                     " (%s)", st->samples / (st->fs_hz / req.baud), ms, st->underruns, st->late,
                     drained ? "buffer drained" : "time limit");
        } else {
            snprintf(end_line, sizeof end_line, "TX END symbols=0 (no data from the host)");
        }
        tx_done = true;
    }
}

/* ---------------------------------------------------------------- commands (core 1) */
static void cmd_qpskt(char *args)
{
    double f_mhz = 0;
    long v[11] = {0};
    int n = sscanf(args, "%lf %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld", &f_mhz, &v[0], &v[1], &v[2], &v[3], &v[4], &v[5],
                   &v[6], &v[7], &v[8], &v[9]);
    if (n < 11) { link_print("ERR QPSKT needs: f_MHz baud sps amp secs ifm target dci dcq gq ph"); return; }
    const uint32_t khz = (uint32_t)(f_mhz * 1000.0 + 0.5);
    const long baud = v[0], amp = v[2] ? v[2] : 300, secs = v[3], ifm = v[4], target = v[5];
    if (khz < PDX_RF_FMIN_KHZ || khz > PDX_RF_FMAX_KHZ) { link_print("ERR frequency outside 2300..2450 MHz"); return; }
    if (baud < 10000 || baud > (long)PDX_RF_SR_MAX) { link_print("ERR ESP32-S3: symbol rate 10000..1000000 Bd"); return; }
    if (ifm != 0) { link_print("ERR ESP32-S3: IF offset (ifm) not supported, set it to 0"); return; }
    if (amp < 1 || amp > PDX_RF_AMP_MAX) { link_print("ERR amp 1..480"); return; }
    if (target < 64 || target > 8000) { link_print("ERR target 64..8000"); return; }
    req = (tx_req_t){.khz = khz, .baud = (uint32_t)baud, .amp = (uint32_t)amp, .secs = secs > 0 && secs <= 86400 ? (uint32_t)secs : 86400u,
                     .target = (uint32_t)target, .dci = (int)v[6], .dcq = (int)v[7]};
    uint32_t reserve = (uint32_t)baud / 4u * 60u / 1000u;          /* ~60 ms of symbols */
    reserve = reserve < 1024u ? 1024u : reserve > 16384u ? 16384u : reserve;
    reserve_bytes = reserve & ~3u;
    ring.w = ring.r = 0;
    drained = false;
    tx_done = false;
    streaming = true;
    xSemaphoreGive(req_sem);
    xSemaphoreTake(tuned_sem, portMAX_DELAY);
    if (!tune_ok) { streaming = false; link_print("ERR tuning failed"); return; }
    const uint32_t sps = pdx_rf_qpsk_sps(req.baud);
    snprintf(ok_line, sizeof ok_line, "OK QPSKT LO %.0f BAUD %" PRIu32 " OUT %" PRIu32 " AMP %ld SPS %" PRIu32 " TARGET %ld PA 0 PA_ARMED 0 CHIP ESP32S3 RESERVE %" PRIu32,
             pdx_rf_lo_hz(), req.baud, req.baud * sps, amp, sps, target, reserve_bytes);
    link_print(ok_line);
}

static void handle_line(char *line)
{
    while (*line && isspace((unsigned char)*line)) line++;
    char *end = line + strlen(line);
    while (end > line && isspace((unsigned char)end[-1])) *--end = 0;
    if (!*line) return;
    if (!strcmp(line, "INFO")) {
        link_print("ESP32DATV 1 CHIP ESP32S3 CLEAN_TX 1 FW " FW_VERSION " MODS QPSK");
    } else if (!strncmp(line, "QPSKT ", 6)) {
        cmd_qpskt(line + 6);
    } else if (!strncmp(line, "PSK8T", 5) || !strncmp(line, "A16T", 4) || !strncmp(line, "A32T", 4)) {
        link_print("ERR ESP32-S3 firmware " FW_VERSION ": only QPSK (DVB-S, DVB-S2 QPSK) for now");
    } else if (!strncmp(line, "PA ", 3)) {
        link_print("ERR no PA enable output on this firmware");
    } else {
        link_print("ERR unknown command");
    }
}

static void link_task(void *arg)
{
    /* drivers installed from core 1: their interrupts stay on core 1 while core 0 runs the DAC loop with interrupts masked */
    const uart_config_t uc = {.baud_rate = LINK_BAUD, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
                              .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT};
    uart_driver_install(UART_PORT, 32768, 4096, 0, NULL, 0);
    uart_param_config(UART_PORT, &uc);
    uart_set_pin(UART_PORT, 43, 44, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);   /* U0TXD / U0RXD: not routed when the console is off */
    usb_serial_jtag_driver_config_t jc = {.rx_buffer_size = 16384, .tx_buffer_size = 2048};
    usb_ok = usb_serial_jtag_driver_install(&jc) == ESP_OK;
    link_print("PDX-S3 BOOT " FW_VERSION);
    while (!rf_ready) esp_rom_delay_us(1000);
    link_print("PDX-S3 RF READY");

    static uint8_t buf[4096];
    static char line[256];
    size_t ll = 0;
    int64_t last_rx = 0, last_rep = 0;
    uint32_t overflow = 0;
    for (;;) {
        int from = PORT_NONE;
        const int n = link_read(buf, streaming ? sizeof buf : 64, &from);
        const int64_t now = esp_timer_get_time();
        if (n > 0) {
            last_rx = now;
            if (streaming) {
                /* raw symbols into the ring; no framing, no commands until the TX has ended */
                uint32_t w = ring.w;
                for (int i = 0; i < n; i++) {
                    if (w - ring.r >= RING_BYTES) { overflow++; continue; }
                    ring_buf[w & (RING_BYTES - 1u)] = buf[i];
                    w++;
                }
                __asm__ volatile("memw" ::: "memory");
                ring.w = w;
            } else {
                if (active_port == PORT_NONE) active_port = from;
                for (int i = 0; i < n; i++) {
                    if (buf[i] == '\n') { line[ll] = 0; handle_line(line); ll = 0; }
                    else if (ll < sizeof line - 1) line[ll++] = (char)buf[i];
                }
            }
        }
        if (streaming) {
            const uint32_t fill = ring.w - ring.r;
            if (now - last_rep >= REPORT_US) {
                last_rep = now;
                const uint32_t pairs = fill > reserve_bytes ? (fill - reserve_bytes) / 2u : 0u;
                const uint32_t under = pdx_rf_last_stats()->underruns;
                const uint8_t rep[4] = {0xB7, (uint8_t)(pairs > 65535u ? 255u : pairs & 255u), (uint8_t)(pairs > 65535u ? 255u : pairs >> 8),
                                        (uint8_t)(under > 255u ? 255u : under)};
                link_write(rep, 4);
            }
            if (tx_running && fill == 0 && now - last_rx > IDLE_END_US) drained = true;
            if (!tx_running && !tx_done && now - last_rx > PREFILL_MAX_US) drained = true;
            if (tx_done) {
                streaming = false;
                link_print(end_line);
                if (overflow) { char m[64]; snprintf(m, sizeof m, "WARN ring overflow %" PRIu32 " bytes", overflow); link_print(m); }
                overflow = 0;
                ll = 0;
            }
        } else {
            esp_rom_delay_us(200);   /* busy wait: the FreeRTOS tick stops while core 0 transmits */
        }
    }
}

void app_main(void)
{
    req_sem = xSemaphoreCreateBinary();
    tuned_sem = xSemaphoreCreateBinary();
    xTaskCreatePinnedToCore(link_task, "pdx_link", 8192, NULL, 9, NULL, 1);
    pdx_rf_init();
    pdx_led_init();                                                        /* WS2812 on GPIO48: yellow = ready */
    xTaskCreatePinnedToCore(tx_task, "pdx_tx", 6144, NULL, 10, NULL, 0);
    rf_ready = true;
}
