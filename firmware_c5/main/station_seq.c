/* ESP32_PDX_DATV - station sequencer and antenna output of the ESP32-C5 - IZ7PDX (see station_seq.h) */
#include "station_seq.h"

#include <stdio.h>
#include <string.h>
#include "driver/gpio.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs.h"
#include "rf_c5h.h"

#define NVS_NS  "pdxdatv"
#define NVS_KEY "station"
#define ST_VERSION 2                      /* v2: antenna per band (v1: one antenna, 1 = IPEX) */

pdx_station_t pdx_st;
static SemaphoreHandle_t mtx;
static esp_timer_handle_t hang_timer;
static TaskHandle_t task;
static volatile bool st_tx, in_tx;
static volatile uint32_t gen;
static uint8_t out;

enum { K1, K2, K3, K4, K5 };

/* connector GPIO 0..10 and pads 23/24/25, without the strapping pins 2 and 7 (not 13/14 USB, 26 antenna, 27 LED, 28 BOOT) */
bool pdx_station_gpio_ok(int g) { return (g >= 0 && g <= 10 && g != 2 && g != 7) || g == 23 || g == 24 || g == 25; }

static void defaults(pdx_station_t *s)
{
    memset(s, 0, sizeof *s);
    s->version = ST_VERSION;
    s->ant = 3;                                  /* IPEX on both bands, as the beacon */
    s->on = 0;                                   /* factory: sequencer off, no output moves */
    s->en = 0x1F;
    s->k5_tx = 1;
    const int8_t g[PDX_SEQ_N] = {3, 4, 5, 6, 8};
    memcpy(s->gpio, g, sizeof g);
    s->d_ms[0] = 20; s->d_ms[1] = 30; s->d_ms[2] = 20; s->d_ms[3] = 50;
    s->hang_ms = 300;
}

static bool used(int k) { return pdx_st.on && (pdx_st.en >> k & 1u); }
static bool k5_tx(void) { return used(K5) && pdx_st.k5_tx; }
static bool k5_rx(void) { return used(K5) && !pdx_st.k5_tx; }

static void put(int k, bool on)
{
    if (pdx_station_gpio_ok(pdx_st.gpio[k])) gpio_set_level(pdx_st.gpio[k], on ? 1 : 0);
    if (on) out |= (uint8_t)(1u << k); else out &= (uint8_t)~(1u << k);
}

static void wait_ms(unsigned ms) { if (ms) vTaskDelay(pdMS_TO_TICKS(ms)); }

static void rx_static(void)
{
    put(K1, false); put(K2, false);
    if (!k5_rx()) put(K5, false);
    put(K3, used(K3)); put(K4, used(K4));
    if (k5_rx()) put(K5, true);
}

static void seq_to_tx(void)
{
    const bool pre = used(K3) || used(K4) || k5_rx();
    put(K3, false); put(K4, false);
    if (k5_rx()) put(K5, false);
    if (pre) wait_ms(pdx_st.d_ms[0]);
    if (used(K2)) { put(K2, true); wait_ms(pdx_st.d_ms[1]); }
    if (used(K1)) { put(K1, true); wait_ms(pdx_st.d_ms[2]); }
    if (k5_tx()) put(K5, true);
    if (out) wait_ms(pdx_st.d_ms[3]);
    st_tx = true;
}

static void seq_to_rx(void)
{
    if (k5_tx()) { put(K5, false); wait_ms(pdx_st.d_ms[2]); }
    if (out & (1u << K1)) { put(K1, false); wait_ms(pdx_st.d_ms[1]); }
    if (out & (1u << K2)) { put(K2, false); wait_ms(pdx_st.d_ms[0]); }
    rx_static();
    st_tx = false;
}

static void seq_task(void *arg)
{
    for (;;) {
        uint32_t g;
        xTaskNotifyWait(0, UINT32_MAX, &g, portMAX_DELAY);
        xSemaphoreTake(mtx, portMAX_DELAY);
        if (!in_tx && st_tx && g == gen) seq_to_rx();
        xSemaphoreGive(mtx);
    }
}

static void hang_cb(void *arg) { if (task) xTaskNotify(task, gen, eSetValueWithOverwrite); }

/* outputs of a configuration: pins as outputs, low */
static void pins_setup(const pdx_station_t *s)
{
    for (int k = 0; k < PDX_SEQ_N; k++) {
        const int g = s->gpio[k];
        if (!pdx_station_gpio_ok(g)) continue;
        gpio_set_level(g, 0);
        const gpio_config_t c = {.pin_bit_mask = 1ull << g, .mode = GPIO_MODE_OUTPUT, .pull_down_en = GPIO_PULLDOWN_ENABLE};
        gpio_config(&c);
        gpio_set_level(g, 0);
    }
}

static void pins_release(const pdx_station_t *old, const pdx_station_t *now)
{
    for (int k = 0; k < PDX_SEQ_N; k++) {
        const int g = old->gpio[k];
        if (!pdx_station_gpio_ok(g)) continue;
        bool still = false;
        for (int i = 0; i < PDX_SEQ_N; i++) still |= now->gpio[i] == g;
        if (still) continue;
        gpio_set_level(g, 0);
        const gpio_config_t c = {.pin_bit_mask = 1ull << g, .mode = GPIO_MODE_INPUT, .pull_down_en = GPIO_PULLDOWN_ENABLE};
        gpio_config(&c);
    }
}

static const char *check(const pdx_station_t *s)
{
    for (int k = 0; k < PDX_SEQ_N; k++) {
        if (!pdx_station_gpio_ok(s->gpio[k])) return "GPIO not allowed (0 1 3 4 5 6 8 9 10 23 24 25)";
        for (int i = 0; i < k; i++) if (s->gpio[i] == s->gpio[k]) return "the same GPIO on two outputs";
    }
    for (int i = 0; i < 4; i++) if (s->d_ms[i] > PDX_SEQ_D_MAX) return "delays 0..1000 ms";
    if (s->hang_ms > PDX_SEQ_HANG_MAX) return "return to RX 0..3000 ms";
    return NULL;
}

static bool ant_band6;
static void ant_apply(void) { gpio_set_level(PDX_C5_ANT_GPIO, (pdx_st.ant >> (ant_band6 ? 1 : 0)) & 1u); }
void pdx_station_ant_band(bool band6) { ant_band6 = band6; ant_apply(); }

void pdx_station_init(void)
{
    defaults(&pdx_st);
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READONLY, &h) == ESP_OK) {
        pdx_station_t tmp;
        size_t len = sizeof tmp;
        if (nvs_get_blob(h, NVS_KEY, &tmp, &len) == ESP_OK && len == sizeof tmp && (tmp.version == 1 || tmp.version == ST_VERSION)) {
            if (tmp.version == 1) { tmp.ant = tmp.ant ? 3 : 0; tmp.version = ST_VERSION; }   /* one antenna -> both bands */
            if (!check(&tmp)) pdx_st = tmp;
        }
        nvs_close(h);
    }
    const gpio_config_t a = {.pin_bit_mask = 1ull << PDX_C5_ANT_GPIO, .mode = GPIO_MODE_INPUT_OUTPUT};
    gpio_config(&a);
    ant_apply();
    pins_setup(&pdx_st);
    out = 0;
    mtx = xSemaphoreCreateMutex();
    const esp_timer_create_args_t ta = {.callback = hang_cb, .name = "seq_hang"};
    esp_timer_create(&ta, &hang_timer);
    xTaskCreate(seq_task, "seq", 2560, NULL, 5, &task);
    rx_static();
}

const char *pdx_station_set(const char *args)
{
    int v[14];
    if (sscanf(args, "%d %d %d %d %d %d %d %d %d %d %d %d %d %d", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6], &v[7],
               &v[8], &v[9], &v[10], &v[11], &v[12], &v[13]) != 14)
        return "STATION needs: ant on en k5tx d1 d2 d3 d4 hang g1 g2 g3 g4 g5";
    if (st_tx) return "sequencer in TX: try again after the transmission";
    for (int i = 4; i < 9; i++) if (v[i] < 0 || v[i] > 65535) return "delays 0..1000 ms, return to RX 0..3000 ms";
    pdx_station_t s = pdx_st;
    if (v[0] < 0 || v[0] > 3) return "ant 0..3 (bit 0: 13 cm on IPEX, bit 1: 6 cm on IPEX)";
    s.ant = (uint8_t)v[0];
    s.on = v[1] ? 1 : 0;
    s.en = (uint8_t)(v[2] & 0x1F);
    s.k5_tx = v[3] ? 1 : 0;
    for (int i = 0; i < 4; i++) s.d_ms[i] = (uint16_t)v[4 + i];
    s.hang_ms = (uint16_t)v[8];
    for (int k = 0; k < PDX_SEQ_N; k++) s.gpio[k] = (int8_t)(v[9 + k] < -1 || v[9 + k] > 30 ? -1 : v[9 + k]);
    const char *e = check(&s);
    if (e) return e;
    xSemaphoreTake(mtx, portMAX_DELAY);
    for (int k = 0; k < PDX_SEQ_N; k++) put(k, false);     /* old pins low before any change */
    const pdx_station_t old = pdx_st;
    pins_release(&old, &s);
    pdx_st = s;
    pins_setup(&pdx_st);
    out = 0;
    ant_apply();
    rx_static();
    xSemaphoreGive(mtx);
    if (memcmp(&old, &s, sizeof s)) {                          /* NVS written only when something changed */
        nvs_handle_t h;
        if (nvs_open(NVS_NS, NVS_READWRITE, &h) != ESP_OK) return "NVS";
        esp_err_t er = nvs_set_blob(h, NVS_KEY, &pdx_st, sizeof pdx_st);
        if (er == ESP_OK) er = nvs_commit(h);
        nvs_close(h);
        if (er != ESP_OK) return "NVS write";
    }
    return NULL;
}

int pdx_station_line(char *b, unsigned n)
{
    return snprintf(b, n, "OK STATION ANT %d ANT13 %s ANT6 %s SEQ %d EN %d K5 %s D %u %u %u %u HANG %u GPIO %d %d %d %d %d OUT %d",
                    pdx_st.ant, pdx_st.ant & 1u ? "IPEX" : "PCB", pdx_st.ant & 2u ? "IPEX" : "PCB", pdx_st.on, pdx_st.en, pdx_st.k5_tx ? "TX" : "RX", pdx_st.d_ms[0],
                    pdx_st.d_ms[1], pdx_st.d_ms[2], pdx_st.d_ms[3], pdx_st.hang_ms, pdx_st.gpio[0], pdx_st.gpio[1],
                    pdx_st.gpio[2], pdx_st.gpio[3], pdx_st.gpio[4], out);
}

void pdx_seq_tx(void)
{
    if (!mtx) return;
    xSemaphoreTake(mtx, portMAX_DELAY);
    esp_timer_stop(hang_timer);
    in_tx = true;
    if (!st_tx && pdx_st.on) seq_to_tx();
    xSemaphoreGive(mtx);
}

void pdx_seq_tx_end(void)
{
    in_tx = false;
    gen++;
    if (!st_tx || !hang_timer) return;
    esp_timer_stop(hang_timer);
    if (pdx_st.hang_ms) esp_timer_start_once(hang_timer, (uint64_t)pdx_st.hang_ms * 1000u);
    else hang_cb(NULL);
}
