// SPDX-License-Identifier: Apache-2.0
/* LVGL host demo on the G2D stack (Phase 6): renders frames of an LVGL demo with simulated time and dumps
 * them, so the VG-Lite build (our vg_lite driver on the software backend) and the software-renderer
 * build produce comparable screenshots (sw/tests/test_lvgl.py), and the recorder (G2D_RECORD) captures
 * the GPU command stream for replay on the RTL (SYS-06).
 *
 *   lvgl_demo DEMO W H FRAMES OUT_PREFIX DUMP_EVERY
 *     DEMO: widgets | benchmark | vector | formats | panel | showcase;  dumps OUT_PREFIX_<frame>.raw every DUMP_EVERY
 *     frames and at the end
 *   showcase (vg builds, 640 x 480): the G2D feature showcase (docs/SHOWCASE.md); the pages change every 8 s of
 *     simulated time, or G2D_SHOWCASE_PAGE=<0..4> shows one page. A VGLite error ends the program with exit code 3.
 *   G2D_FB_INFO=<file>: writes the frame buffer's address, stride and size (v1.2, FPGA VGA demo)
 *
 * Time is simulated (lv_tick_set_cb): every frame advances 33 ms, so both builds see identical states.
 * The VG-Lite build passes pointers as GPU addresses (LVGL's lv_vg_lite_buffer_from_draw_buf), so the
 * program is linked non-PIE and the software backend runs in identity mode with malloc kept off mmap:
 * every buffer the GPU reads or writes lies below 4 GB. */
#include <malloc.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lvgl.h"
#include "control_panel.h"
#if G2D_SHOWCASE
#include "showcase.h"
#endif
#include "demos/lv_demos.h"
#if LV_USE_DRAW_VG_LITE
#include "vg_lite.h"
#include "vg_lite_g2d.h"
#endif

/* Live RTL backend only (dv/live): GPU performance counters; weak default elsewhere. */
__attribute__((weak)) int g2d_hal_perf(uint64_t out[8]) { (void)out; return 0; }

static uint32_t g_ms;
static uint32_t tick_cb(void) { return g_ms; }

static uint8_t *g_frame;      /* last flushed frame, tightly packed */
static int32_t g_w, g_h;
static uint32_t g_bpp;

#if G2D_SHOWCASE
static int g_showcase;        /* showcase mode: the demo areas are drawn into the rendered frame in flush_cb */
static int g_direct;          /* G2D_SHOWCASE_DIRECT=1: as on the board (showcase_chs.c): LVGL DIRECT mode, only the
                                 changed areas repainted, the demo areas drawn after lv_refr_now */
static uint32_t g_page_ms;
static int g_sc_err;
static void *g_disp;          /* DIRECT mode: the display buffer the GPU copies the finished frame into */

static void showcase_flush(lv_display_t *disp, uint8_t *px)
{
    vg_lite_buffer_t fb;
    const char *where;
    int e;
    memset(&fb, 0, sizeof fb);
    fb.width = g_w;
    fb.height = g_h;
    fb.stride = (int32_t)lv_draw_buf_width_to_stride((uint32_t)g_w, lv_display_get_color_format(disp));
    fb.format = g_bpp == 2 ? VG_LITE_BGR565 : VG_LITE_BGRA8888;
    fb.memory = px;
    fb.address = (uint32_t)(uintptr_t)px;        /* identity mode: GPU address = pointer (below 4 GB) */
    e = showcase_draw(&fb, g_page_ms, &where);
    if (e && !g_sc_err) {
        fprintf(stderr, "showcase page %d at %u ms: vg_lite error %d in %s\n", showcase_page(), (unsigned)g_page_ms, e,
                where);
        g_sc_err = e;
    }
}
#endif

static void flush_cb(lv_display_t *disp, const lv_area_t *area, uint8_t *px)
{
    int32_t y, w = lv_area_get_width(area);
    uint32_t stride = lv_draw_buf_width_to_stride((uint32_t)g_w, lv_display_get_color_format(disp));
    /* full render mode: px is the whole frame with the draw buffer's stride */
#if G2D_SHOWCASE
    if (g_direct) {             /* DIRECT mode: the buffer is the frame; copied whole after the demo areas */
        lv_display_flush_ready(disp);
        return;
    }
    if (g_showcase)
        showcase_flush(disp, px);
#endif
    for (y = area->y1; y <= area->y2; y++)
        memcpy(g_frame + ((size_t)y * (size_t)g_w + (size_t)area->x1) * g_bpp,
               px + (size_t)(y - area->y1) * stride, (size_t)w * g_bpp);
    lv_display_flush_ready(disp);
}

static void dump(const char *prefix, int frame)
{
    char name[512];
    FILE *f;
    snprintf(name, sizeof name, "%s_%04d.raw", prefix, frame);
    f = fopen(name, "wb");
    if (!f) {
        perror(name);
        exit(2);
    }
    fwrite(g_frame, g_bpp, (size_t)g_w * (size_t)g_h, f);
    fclose(f);
}


/* "formats": one image per source format the G2D driver converts on the CPU (A4, ARGB1555, ARGB4444,
 * ARGB2222; rendering.md §9.6) and an ARGB8888 control, drawn 1:1 and scaled by 1.5 on a grey background,
 * so the VG-Lite build can be compared with LVGL's software renderer decoding the same bytes. */
#define FMT_W 48
#define FMT_H 40
static uint8_t g_fmt_data[5][FMT_H * FMT_W * 4] __attribute__((aligned(64)));
static lv_image_dsc_t g_fmt_dsc[5];

static void formats_demo(void)
{
    static const lv_color_format_t cfs[5] = {LV_COLOR_FORMAT_A4, LV_COLOR_FORMAT_ARGB1555, LV_COLOR_FORMAT_ARGB4444,
                                             LV_COLOR_FORMAT_ARGB2222, LV_COLOR_FORMAT_ARGB8888};
    lv_obj_t *scr = lv_screen_active();
    uint32_t s = 0x12345u;
    int k, x, y;
    lv_obj_set_style_bg_color(scr, lv_color_hex(0x8090a0), 0);
    for (k = 0; k < 5; k++) {
        uint32_t bpp = lv_color_format_get_bpp(cfs[k]), stride = (FMT_W * bpp + 7) / 8;
        uint8_t *d = g_fmt_data[k];
        for (y = 0; y < FMT_H; y++)
            for (x = 0; x < (int)stride; x++) {
                /* smooth gradients plus noise, alpha ramp across the image */
                s ^= s << 13; s ^= s >> 17; s ^= s << 5;
                d[y * stride + x] = (uint8_t)((x * 5 + y * 3) ^ (s >> 28));
            }
        lv_image_dsc_t *dsc = &g_fmt_dsc[k];
        memset(dsc, 0, sizeof *dsc);
        dsc->header.magic = LV_IMAGE_HEADER_MAGIC;
        dsc->header.cf = cfs[k];
        dsc->header.w = FMT_W;
        dsc->header.h = FMT_H;
        dsc->header.stride = stride;
        dsc->data = d;
        dsc->data_size = stride * FMT_H;
        lv_obj_t *img = lv_image_create(scr);
        lv_image_set_src(img, dsc);
        lv_obj_set_pos(img, 8 + k * 60, 8);
        if (cfs[k] == LV_COLOR_FORMAT_A4)
            lv_obj_set_style_image_recolor_opa(img, LV_OPA_COVER, 0), lv_obj_set_style_image_recolor(img, lv_color_hex(0xffd040), 0);
        lv_obj_t *big = lv_image_create(scr);
        lv_image_set_src(big, dsc);
        lv_image_set_scale(big, 384);
        lv_obj_set_pos(big, 8 + k * 60, 80);
        if (cfs[k] == LV_COLOR_FORMAT_A4)
            lv_obj_set_style_image_recolor_opa(big, LV_OPA_COVER, 0), lv_obj_set_style_image_recolor(big, lv_color_hex(0x40d0ff), 0);
    }
}

int main(int argc, char **argv)
{
    int frames, every, i;
    lv_display_t *disp;
    void *buf;
    uint32_t stride, size;
    if (argc != 7) {
        fprintf(stderr, "usage: %s widgets|benchmark|vector|formats|panel|showcase W H FRAMES OUT_PREFIX DUMP_EVERY\n",
                argv[0]);
        return 2;
    }
    g_w = atoi(argv[2]);
    g_h = atoi(argv[3]);
    frames = atoi(argv[4]);
    every = atoi(argv[6]);
    int panel = !strcmp(argv[1], "panel");
    if ((panel || !strcmp(argv[1], "showcase")) && (g_w != 640 || g_h != 480)) {
        fprintf(stderr, "%s requires a 640 x 480 display\n", argv[1]);
        return 2;
    }
#if G2D_SHOWCASE
    g_showcase = !strcmp(argv[1], "showcase");
    g_direct = g_showcase && getenv("G2D_SHOWCASE_DIRECT") != NULL;
    const char *fixed_page = getenv("G2D_SHOWCASE_PAGE");
#endif
    mallopt(M_MMAP_THRESHOLD, 1 << 30);    /* heap blocks stay in the brk heap, below 4 GB */
#if LV_USE_DRAW_VG_LITE
    setenv("G2D_MODEL_IDENTITY", "1", 1);
    if (vg_lite_init(0, 0) != VG_LITE_SUCCESS) {
        fprintf(stderr, "vg_lite_init failed\n");
        return 1;
    }
    /* v1.4: COLOR-pattern colour as a plain colour (rendering.md §7.5 BORDER_SOLID; default: texel) */
#if !defined(G2D_LV_TVG)   /* our driver only (not LVGL's vg_lite_tvg simulator) */
    if (getenv("G2D_PATTERN_COLOR_SOLID"))
        vg_lite_g2d_set_pattern_color_mode(VG_LITE_G2D_PATTERN_COLOR_SOLID);
#endif
#endif
    lv_init();
    lv_tick_set_cb(tick_cb);
    disp = lv_display_create(g_w, g_h);
    g_bpp = lv_color_format_get_size(lv_display_get_color_format(disp));
    stride = lv_draw_buf_width_to_stride((uint32_t)g_w, lv_display_get_color_format(disp));
    size = stride * (uint32_t)g_h;
    if (posix_memalign(&buf, LV_DRAW_BUF_ALIGN, size) != 0)
        buf = NULL;
    g_frame = calloc((size_t)g_w * (size_t)g_h, g_bpp);
    if (!buf || !g_frame || (uintptr_t)buf + size > ((uint64_t)1 << 32)) {
        fprintf(stderr, "frame buffer not below 4 GB\n");
        return 1;
    }
#if G2D_SHOWCASE
    if (g_direct) {
        if (posix_memalign(&g_disp, LV_DRAW_BUF_ALIGN, size) != 0 || (uintptr_t)g_disp + size > ((uint64_t)1 << 32)) {
            fprintf(stderr, "display buffer not below 4 GB\n");
            return 1;
        }
        memset(g_disp, 0, size);
        lv_display_set_buffers(disp, buf, NULL, size, LV_DISPLAY_RENDER_MODE_DIRECT);
    }
    else
#endif
        lv_display_set_buffers(disp, buf, NULL, size, LV_DISPLAY_RENDER_MODE_FULL);
    if (getenv("G2D_FB_INFO")) {   /* v1.2: where the frame lives (GPU address in identity mode), for the VGA demo */
        FILE *fi = fopen(getenv("G2D_FB_INFO"), "w");
        if (fi) {
            fprintf(fi, "addr=0x%08lx stride=%u w=%d h=%d bpp=%u\n", (unsigned long)(uintptr_t)buf, (unsigned)stride,
                    (int)g_w, (int)g_h, (unsigned)g_bpp);
            fclose(fi);
        }
    }
    lv_display_set_flush_cb(disp, flush_cb);

    if (panel)
        control_panel_create(lv_screen_active());
#if G2D_SHOWCASE
    else if (g_showcase) {
        int e = showcase_create();
        if (e) {
            fprintf(stderr, "showcase_create: vg_lite error %d\n", e);
            return 3;
        }
        if (getenv("G2D_SHOWCASE_CHECK"))     /* the board's check frames (showcase_chs.c) */
            showcase_set_status(SC_CHECK_STATUS);
        else
            showcase_set_status(g_bpp == 2 ? "G2D 2D / 2.5D GPU  |  640 x 480 RGB565  |  golden model (host)"
                                           : "G2D 2D / 2.5D GPU  |  640 x 480 ARGB8888  |  golden model (host)");
    }
#endif
    else if (!strcmp(argv[1], "widgets"))
        lv_demo_widgets();
    else if (!strcmp(argv[1], "benchmark"))
        lv_demo_benchmark();
    else if (!strcmp(argv[1], "formats"))
        formats_demo();
    else if (!strcmp(argv[1], "vector"))
        lv_demo_vector_graphic_not_buffered();   /* lv_vector API: strokes, gradients, images, arcs */
    else {
        fprintf(stderr, "unknown demo %s\n", argv[1]);
        return 2;
    }
    FILE *stats = getenv("G2D_FRAME_STATS") ? fopen(getenv("G2D_FRAME_STATS"), "w") : NULL;
    uint64_t prev[8] = {0}, cur[8];
    if (stats)
        fprintf(stats, "frame busy_cycles draws pixels_out rd_beats wr_beats rd_stall wr_stall\n");
    for (i = 1; i <= frames; i++) {
        g_ms += 33;
        if (panel)
            control_panel_update(g_ms);
#if G2D_SHOWCASE
        if (g_showcase) {
            int page = fixed_page ? atoi(fixed_page) : (int)((g_ms / SC_PAGE_MS) % SC_PAGES);
            showcase_set_page(page);
            g_page_ms = fixed_page ? g_ms : g_ms % SC_PAGE_MS;
            showcase_update(g_page_ms);
            if (!g_direct)
                lv_obj_invalidate(lv_screen_active());   /* FULL mode: the whole frame every time (demo areas in flush) */
        }
#endif
        lv_timer_handler();
        lv_refr_now(disp);
#if G2D_SHOWCASE
        if (g_direct) {             /* as the board's present(): the frame copied by the GPU into a display buffer */
            vg_lite_buffer_t src, dst;
            int e;
            showcase_flush(disp, buf);
            memset(&src, 0, sizeof src);
            src.width = g_w;
            src.height = g_h;
            src.stride = (int32_t)stride;
            src.format = g_bpp == 2 ? VG_LITE_BGR565 : VG_LITE_BGRA8888;
            dst = src;
            src.memory = buf;
            src.address = (uint32_t)(uintptr_t)buf;
            dst.memory = g_disp;
            dst.address = (uint32_t)(uintptr_t)g_disp;
            if ((e = showcase_present(&dst, &src)) != 0 && !g_sc_err) {
                fprintf(stderr, "showcase page %d: vg_lite error %d in the frame copy\n", showcase_page(), e);
                g_sc_err = e;
            }
            for (int y = 0; y < g_h; y++)
                memcpy(g_frame + (size_t)y * (size_t)g_w * g_bpp, (uint8_t *)g_disp + (size_t)y * stride,
                       (size_t)g_w * g_bpp);
        }
#endif
#if LV_USE_DRAW_VG_LITE
        if (stats && (vg_lite_finish(), g2d_hal_perf(cur))) {   /* per-frame GPU work (live RTL backend) */
            int k;
            fprintf(stats, "%d", i);
            for (k = 0; k < 7; k++)
                fprintf(stats, " %llu", (unsigned long long)((cur[k] - prev[k]) & 0xFFFFFFFFull));
            fprintf(stats, "\n");
            for (k = 0; k < 8; k++)
                prev[k] = cur[k];
        }
#endif
        if ((every > 0 && i % every == 0) || i == frames)
            dump(argv[5], i);
    }
    if (stats)
        fclose(stats);
#if G2D_SHOWCASE
    if (g_sc_err)
        return 3;
#endif
    lv_deinit();
#if LV_USE_DRAW_VG_LITE
    vg_lite_close();
#endif
    printf("rendered %d frames\n", frames);
    return 0;
}
