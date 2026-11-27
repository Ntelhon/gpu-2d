// SPDX-License-Identifier: Apache-2.0
/* G2D feature showcase (docs/SHOWCASE.md): pages of feature demos at 640 x 480. LVGL draws the frame, titles and the
 * status strip; each page's demo areas are drawn with the VGLite API into the rendered frame (showcase_draw).
 * Platform code (host runner sw/apps/lvgl/main.c, board runner showcase_chs.c) owns the display and the clock:
 *   showcase_create()            once, after vg_lite_init and lv_init, on the active screen
 *   showcase_set_page(p)         when the page changes (page time restarts at 0)
 *   showcase_update(page_ms)     every frame before LVGL renders (LVGL-side animation)
 *   showcase_draw(fb, page_ms)   every frame after LVGL rendered into fb (the VGLite demo areas)
 * showcase_update invalidates only what changed: a platform that renders the full screen into a fresh buffer every
 * frame (the host runner, LVGL FULL mode) invalidates the screen itself.
 * All animation is a function of the page time, in integer or exactly rounded float arithmetic, so the same page
 * time gives the same frame on every platform (board check mode). */
#ifndef G2D_SHOWCASE_H
#define G2D_SHOWCASE_H

#include <stdint.h>

#include "vg_lite.h"

#define SC_W 640
#define SC_H 480
#define SC_PAGES 5
#define SC_PAGE_MS 8000u     /* page duration when the pages cycle */
/* Check frames (board start-up and host): page time and status line fixed, so the board's CRC of each page equals
 * the host's (frame 30 of `lvgl_demo_vg16 showcase` with G2D_SHOWCASE_PAGE=<p> G2D_SHOWCASE_CHECK=1: 30 x 33 ms). */
#define SC_CHECK_MS 990u
#define SC_CHECK_STATUS "G2D 2D / 2.5D GPU  |  640 x 480 RGB565  |  check frame"

typedef struct {
    int x, y, w, h;
} sc_rect_t;

int showcase_create(void);                       /* 0, or the first VGLite error while creating the images */
void showcase_set_page(int page);
int showcase_page(void);
const char *showcase_page_name(int page);
void showcase_update(uint32_t page_ms);
void showcase_set_status(const char *text);      /* bottom strip */
/* Draws the current page's demo areas into fb (640 x 480 BGR565) and waits for the GPU. Returns 0, or the first
 * VGLite error of the frame (where: the failing call). */
int showcase_draw(vg_lite_buffer_t *fb, uint32_t page_ms, const char **where);
/* The finished frame src copied to dst by the GPU (blend NONE, point sampling) and waited for: the board's copy into
 * the display buffer, also used by the host's DIRECT mode so its tests see the same copy. Returns the VGLite error. */
int showcase_present(vg_lite_buffer_t *dst, vg_lite_buffer_t *src);

/* Layout shared by the LVGL side and the demo areas: card i of a page (0 = none), and the demo area inside it. */
int sc_card(int page, int i, sc_rect_t *card);
void sc_tile_of(const sc_rect_t *card, sc_rect_t *tile);

/* sc_draw.c */
int sc_draw_init(void);
int sc_draw_page(int page, vg_lite_buffer_t *fb, uint32_t t, const char **where);

/* Platforms: called after the CPU wrote buffers the GPU reads (weak default: nothing; the board cleans the D-cache). */
void sc_platform_cache_clean(void *p, uint32_t bytes);

#endif
