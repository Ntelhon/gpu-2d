// SPDX-License-Identifier: Apache-2.0
/* Replayable cooling-loop instrumentation for the 640 x 480 LVGL demo. */
#include "control_panel.h"
#include "lvgl.h"

#define BG      0x101c26
#define SURFACE 0x192c39
#define TRACK   0x344b59
#define INK     0xf2f6ed
#define MUTED   0xb1c3cb
#define MINT    0x67ddbb
#define GOLD    0xffbd66

enum { SAMPLE_MS = 250, TRACE_LEN = 32, HISTORY = 33, HIGH_TEMP = 80 };

/* One closed eight-second cycle. Pressure is in tenths of a bar. */
static const struct { int temp, pressure; } trace[TRACE_LEN] = {
    {62,22},{63,23},{63,23},{65,24},{67,25},{69,25},{68,26},{70,26},
    {72,27},{74,28},{75,28},{77,29},{79,30},{81,32},{84,33},{86,34},
    {85,34},{83,33},{81,32},{80,31},{78,30},{76,29},{73,28},{71,27},
    {70,26},{68,25},{67,25},{65,24},{64,23},{63,23},{62,22},{62,22}
};

typedef struct {
    lv_obj_t *arc, *value, *needle;
    lv_point_precise_t ends[2];
    int min, max;
} gauge_t;

static gauge_t temp_gauge, pressure_gauge;
static lv_obj_t *trend, *status_box, *status_text;
static lv_point_precise_t history[HISTORY];

static lv_obj_t *box(lv_obj_t *parent, int x, int y, int w, int h, unsigned color, int radius)
{
    lv_obj_t *obj = lv_obj_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_size(obj, w, h);
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(obj, radius, 0);
    lv_obj_set_scrollable(obj, false);
    return obj;
}

static lv_obj_t *label(lv_obj_t *parent, int x, int y, const char *text,
                       const lv_font_t *font, unsigned color)
{
    lv_obj_t *obj = lv_label_create(parent);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    lv_label_set_text(obj, text);
    lv_obj_set_pos(obj, x, y);
    return obj;
}

static lv_obj_t *line(lv_obj_t *parent, int x, int y, int w, int h, unsigned color, int width)
{
    lv_obj_t *obj = lv_line_create(parent);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_size(obj, w, h);
    lv_obj_set_style_line_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_line_width(obj, width, 0);
    lv_obj_set_style_line_rounded(obj, true, 0);
    return obj;
}

static void gauge_create(gauge_t *g, lv_obj_t *screen, int x, const char *name, const char *unit,
                         const char *low, const char *high, int min, int max, unsigned color)
{
    lv_obj_t *card = box(screen, x, 88, 296, 216, SURFACE, 12);
    label(card, 16, 12, name, &lv_font_montserrat_18, INK);
    lv_obj_t *arc = lv_arc_create(card);
    g->arc = arc;
    g->min = min;
    g->max = max;
    lv_obj_remove_style_all(arc);
    lv_obj_set_clickable(arc, false);
    lv_obj_set_pos(arc, 64, 49);
    lv_obj_set_size(arc, 168, 168);
    lv_arc_set_rotation(arc, 150);
    lv_arc_set_bg_angles(arc, 0, 240);
    lv_arc_set_range(arc, min, max);
    lv_obj_set_style_arc_color(arc, lv_color_hex(TRACK), LV_PART_MAIN);
    lv_obj_set_style_arc_color(arc, lv_color_hex(color), LV_PART_INDICATOR);
    lv_obj_set_style_arc_width(arc, 8, LV_PART_MAIN);
    lv_obj_set_style_arc_width(arc, 8, LV_PART_INDICATOR);
    g->needle = line(card, 64, 49, 168, 168, color, 3);
    g->value = label(card, 68, 108, "", &lv_font_montserrat_40, INK);
    lv_obj_set_width(g->value, 160);
    lv_obj_set_style_text_align(g->value, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_t *units = label(card, 68, 158, unit, &lv_font_montserrat_14, MUTED);
    lv_obj_set_width(units, 160);
    lv_obj_set_style_text_align(units, LV_TEXT_ALIGN_CENTER, 0);
    label(card, 42, 184, low, &lv_font_montserrat_14, MUTED);
    lv_obj_t *end = label(card, 0, 184, high, &lv_font_montserrat_14, MUTED);
    lv_obj_align(end, LV_ALIGN_TOP_RIGHT, -42, 184);
}

static void gauge_set(gauge_t *g, int value)
{
    int angle = 150 + (value - g->min) * 240 / (g->max - g->min);
    int dx = lv_trigo_sin(angle + 90), dy = lv_trigo_sin(angle);
    for (int i = 0; i < 2; ++i) {
        int r = i ? 72 : 58;
        g->ends[i].x = 84 + r * dx / LV_TRIGO_SIN_MAX;
        g->ends[i].y = 84 + r * dy / LV_TRIGO_SIN_MAX;
    }
    lv_line_set_points(g->needle, g->ends, 2);
    lv_arc_set_value(g->arc, value);
}

void control_panel_create(lv_obj_t *screen)
{
    lv_obj_set_style_bg_color(screen, lv_color_hex(BG), 0);
    label(screen, 20, 12, "PUMP STATION  /  LOOP 01", &lv_font_montserrat_12, MINT);
    label(screen, 18, 34, "Cooling loop", &lv_font_montserrat_32, INK);
    status_box = box(screen, 427, 33, 193, 34, MINT, 6);
    status_text = label(status_box, 0, 0, "", &lv_font_montserrat_14, BG);
    lv_obj_center(status_text);

    gauge_create(&temp_gauge, screen, 20, "Coolant temperature", "°C", "40", "100", 40, 100, MINT);
    gauge_create(&pressure_gauge, screen, 324, "Line pressure", "bar", "0.0", "5.0", 0, 50, GOLD);

    lv_obj_t *card = box(screen, 20, 316, 600, 148, SURFACE, 12);
    label(card, 16, 10, "Temperature history", &lv_font_montserrat_18, INK);
    label(card, 445, 13, "8 s   /   250 ms", &lv_font_montserrat_14, MUTED);
    for (int row = 0; row < 3; ++row) {
        int y = 44 + row * 36;
        label(card, 16, y - 8, (const char *[]){"90°","75°","60°"}[row], &lv_font_montserrat_12, MUTED);
        box(card, 52, y, 529, 1, TRACK, 0);
    }
    trend = line(card, 52, 44, 530, 74, MINT, 3);
    label(card, 52, 124, "-8 s", &lv_font_montserrat_12, MUTED);
    label(card, 552, 124, "Now", &lv_font_montserrat_12, MUTED);
    control_panel_update(0);
}

void control_panel_update(uint32_t elapsed_ms)
{
    unsigned sample = (elapsed_ms / SAMPLE_MS) % TRACE_LEN;
    unsigned next = (sample + 1) % TRACE_LEN;
    int t = (int)(elapsed_ms % SAMPLE_MS);
    int temp = trace[sample].temp + (trace[next].temp - trace[sample].temp) * t / SAMPLE_MS;
    int p = trace[sample].pressure + (trace[next].pressure - trace[sample].pressure) * t / SAMPLE_MS;
    gauge_set(&temp_gauge, temp);
    gauge_set(&pressure_gauge, p);
    lv_label_set_text_fmt(temp_gauge.value, "%d", temp);
    lv_label_set_text_fmt(pressure_gauge.value, "%d.%d", p / 10, p % 10);
    bool hot = temp >= HIGH_TEMP;
    lv_obj_set_style_bg_color(status_box, lv_color_hex(hot ? GOLD : MINT), 0);
    lv_label_set_text(status_text, hot ? "HIGH TEMPERATURE" : "NORMAL OPERATION");
    lv_obj_center(status_text);
    for (unsigned i = 0; i < HISTORY; ++i) {
        unsigned index = (sample + i) % TRACE_LEN;
        history[i].x = (int)i * 528 / (HISTORY - 1);
        history[i].y = (90 - trace[index].temp) * 72 / 30;
    }
    lv_line_set_points(trend, history, HISTORY);
}
