// SPDX-License-Identifier: Apache-2.0
/* G2D feature showcase, LVGL side (docs/SHOWCASE.md): page frames, captions, page switching, status strip. The
 * demo areas are in sc_draw.c; page 5 is the cooling-loop panel (sw/apps/lvgl/control_panel.c). */
#include <string.h>

#include "control_panel.h"
#include "lvgl.h"
#include "showcase.h"
/* LVGL internals: the VG-Lite draw unit caches the scissor it set last (lv_vg_lite_set_scissor_area). The demo
 * areas change the scissor behind its back, so the cache is invalidated after them. */
#include "src/core/lv_global.h"
#include "src/draw/lv_draw_private.h"
#include "src/draw/vg_lite/lv_draw_vg_lite_type.h"

#define BG      0x101c26
#define SURFACE 0x192c39
#define INK     0xf2f6ed
#define MUTED   0xb1c3cb
#define MINT    0x67ddbb

static const char *const k_names[SC_PAGES] = {"Paths & gradients", "Blits & 2.5D", "Blending & effects",
                                              "Pixel formats", "Cooling loop"};
static const char *const k_captions[SC_PAGES - 1][6] = {
    {"Non-zero fill", "Even-odd fill", "Anti-aliasing: low | high", "Linear gradient", "Radial gradient + focus",
     "Image paint + dashes"},
    {"Perspective blits (3 x 3 matrix)", "Rotate + scale, bilinear", "Point sampling", "Bilinear filter",
     "Gaussian filter"},
    {"Porter-Duff", "SVG 2 blend modes", "Mask layer", "Colour key", "Colour matrix", "Dither: off | on"},
    {"32-bit ARGB8888", "16-bit RGB565", "16-bit ARGB4444", "A8 + paint colour", "Index 8 + cycling CLUT",
     "YUV NV12"},
};

static lv_obj_t *g_page_obj[SC_PAGES], *g_status;
static int g_page;

int sc_card(int page, int i, sc_rect_t *c)
{
    if (page < 0 || page >= SC_PAGES - 1 || i < 0 || i >= 6)
        return 0;
    if (page == 1) {                     /* blits: the perspective card spans two columns, five cards */
        if (i == 0) {
            *c = (sc_rect_t){20, 84, 396, 180};
            return 1;
        }
        if (i == 5)
            return 0;
        i = i == 1 ? 2 : i + 1;          /* card 1 at column 2 of row 0; cards 2..4 fill row 1 */
    }
    c->x = 20 + (i % 3) * 204;
    c->y = 84 + (i / 3) * 192;
    c->w = 192;
    c->h = 180;
    return 1;
}

void sc_tile_of(const sc_rect_t *card, sc_rect_t *t)
{
    *t = (sc_rect_t){card->x + 8, card->y + 30, card->w - 16, card->h - 38};
}

static lv_obj_t *box(lv_obj_t *parent, int x, int y, int w, int h, unsigned color, int radius)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_remove_style_all(o);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(o, radius, 0);
    lv_obj_set_scrollable(o, false);
    return o;
}

static lv_obj_t *label(lv_obj_t *parent, int x, int y, const char *text, const lv_font_t *font, unsigned color)
{
    lv_obj_t *o = lv_label_create(parent);
    lv_obj_set_style_text_font(o, font, 0);
    lv_obj_set_style_text_color(o, lv_color_hex(color), 0);
    lv_label_set_text(o, text);
    lv_obj_set_pos(o, x, y);
    return o;
}

static void feature_page(lv_obj_t *page_obj, int p)
{
    sc_rect_t c;
    int i;
    label(page_obj, 20, 12, "G2D FEATURE SHOWCASE", &lv_font_montserrat_12, MINT);
    label(page_obj, 18, 34, k_names[p], &lv_font_montserrat_32, INK);
    lv_obj_t *badge = box(page_obj, 427, 33, 193, 34, MINT, 6);
    lv_obj_t *bt = label(badge, 0, 0, "LIVE ON THE GPU", &lv_font_montserrat_14, BG);
    lv_obj_center(bt);
    for (i = 0; i < 6; i++)
        if (sc_card(p, i, &c)) {
            lv_obj_t *card = box(page_obj, c.x, c.y, c.w, c.h, SURFACE, 12);
            label(card, 10, 7, k_captions[p][i], &lv_font_montserrat_14, INK);
        }
}

int showcase_create(void)
{
    lv_obj_t *scr = lv_screen_active();
    int p;
    lv_obj_set_style_bg_color(scr, lv_color_hex(BG), 0);
    lv_obj_set_scrollbar_mode(scr, LV_SCROLLBAR_MODE_OFF);
    for (p = 0; p < SC_PAGES; p++) {
        lv_obj_t *o = lv_obj_create(scr);
        lv_obj_remove_style_all(o);
        lv_obj_set_pos(o, 0, 0);
        lv_obj_set_size(o, SC_W, SC_H);
        lv_obj_set_scrollable(o, false);
        g_page_obj[p] = o;
        if (p < SC_PAGES - 1)
            feature_page(o, p);
        else
            control_panel_create(o);
        lv_obj_set_hidden(o, true);
    }
    g_status = label(scr, 20, 465, "", &lv_font_montserrat_12, MUTED);
    g_page = -1;
    showcase_set_page(0);
    return sc_draw_init();
}

void showcase_set_page(int page)
{
    page = ((page % SC_PAGES) + SC_PAGES) % SC_PAGES;
    if (page == g_page)
        return;
    if (g_page >= 0)
        lv_obj_set_hidden(g_page_obj[g_page], true);
    lv_obj_set_hidden(g_page_obj[page], false);
    g_page = page;
}

int showcase_page(void) { return g_page; }

const char *showcase_page_name(int page) { return page >= 0 && page < SC_PAGES ? k_names[page] : "?"; }

void showcase_update(uint32_t page_ms)
{
    if (g_page == SC_PAGES - 1)
        control_panel_update(page_ms);
    /* Only what changed is invalidated: a platform that keeps its render buffer (the board, LVGL DIRECT mode) lets
     * LVGL repaint just those areas; the demo areas are redrawn every frame by showcase_draw anyway. */
}

void showcase_set_status(const char *text) { lv_label_set_text(g_status, text); }

/* The scissor is GPU state that outlives a draw: LVGL leaves its last clip area set. LVGL caches what it set last, so
 * after we change the scissor it must set its own again on its next draw. */
static vg_lite_error_t scissor_off(void)
{
    lv_draw_unit_t *u;
    for (u = LV_GLOBAL_DEFAULT()->draw_info.unit_head; u; u = u->next)
        if (u->name && !strcmp(u->name, "VG_LITE"))
            ((lv_draw_vg_lite_unit_t *)u)->current_scissor_area = (lv_area_t){-1, -1, -2, -2};
    return vg_lite_set_scissor(-1, -1, -1, -1);
}

/* Scissor off first: with LVGL's last clip area still set (the panel page has no demo areas to reset it), only that
 * area was copied and the display buffers kept old frames elsewhere (board run 2026-11-25: page 5 flickering). */
int showcase_present(vg_lite_buffer_t *dst, vg_lite_buffer_t *src)
{
    vg_lite_matrix_t m;
    vg_lite_error_t e = scissor_off();
    vg_lite_identity(&m);
    if (e == VG_LITE_SUCCESS)
        e = vg_lite_blit(dst, src, &m, VG_LITE_BLEND_NONE, 0, VG_LITE_FILTER_POINT);
    if (e == VG_LITE_SUCCESS)
        e = vg_lite_finish();
    return (int)e;
}

int showcase_draw(vg_lite_buffer_t *fb, uint32_t page_ms, const char **where)
{
    int e = 0;
    *where = "";
    if (g_page < SC_PAGES - 1)
        e = sc_draw_page(g_page, fb, page_ms, where);
    if (scissor_off() != VG_LITE_SUCCESS && !e) {    /* every page leaves the scissor off, the panel page too */
        e = -1;
        *where = "scissor off";
    }
    return e;
}
