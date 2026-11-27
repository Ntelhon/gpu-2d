// SPDX-License-Identifier: Apache-2.0
/* G2D feature showcase: the VGLite demo areas of pages 1-4 (docs/SHOWCASE.md) and the images they use, generated
 * at start-up in integer arithmetic (no binary assets). Every demo area is clipped by the scissor to its tile, drawn
 * on a cleared background, and animated from the page time t (ms) only: angles in whole degrees through LVGL's
 * integer sine table, so host and board compute the same floats. */
#include <string.h>

#include "lvgl.h"        /* lv_trigo_sin */
#include "showcase.h"

#define PW 128             /* the generated picture */
#define PH 96
#define TILE_BG 0x0b141b

__attribute__((weak)) void sc_platform_cache_clean(void *p, uint32_t bytes) { (void)p; (void)bytes; }

/* ------------------------------------------------------------------------------------------- errors */

static vg_lite_error_t g_err;
static const char *g_where;
#define CK(call)                                                                                                     \
    do {                                                                                                             \
        vg_lite_error_t e_ = (call);                                                                                 \
        if (e_ != VG_LITE_SUCCESS && g_err == VG_LITE_SUCCESS) {                                                     \
            g_err = e_;                                                                                              \
            g_where = #call;                                                                                         \
        }                                                                                                            \
    } while (0)

/* ------------------------------------------------------------------------------------------- helpers */

static float sn(int deg)
{
    deg %= 360;
    if (deg < 0)
        deg += 360;
    return (float)lv_trigo_sin((int16_t)deg) / 32768.0f;
}
static float cs(int deg) { return sn(deg + 90); }

/* vg_lite colour (A<<24 | B<<16 | G<<8 | R) from 0xRRGGBB, premultiplied by a (the driver does not premultiply) */
static vg_lite_color_t col(uint32_t rgb, uint32_t a)
{
    uint32_t r = (rgb >> 16) & 255u, g = (rgb >> 8) & 255u, b = rgb & 255u;
    r = (r * a + 127u) / 255u;
    g = (g * a + 127u) / 255u;
    b = (b * a + 127u) / 255u;
    return a << 24 | b << 16 | g << 8 | r;
}

static vg_lite_color_ramp_t stop(float s, uint32_t rgb)
{
    vg_lite_color_ramp_t r;
    r.stop = s;
    r.red = (float)((rgb >> 16) & 255u) / 255.0f;
    r.green = (float)((rgb >> 8) & 255u) / 255.0f;
    r.blue = (float)(rgb & 255u) / 255.0f;
    r.alpha = 1.0f;
    return r;
}

/* FP32 path builder: opcodes are 32-bit integers in the float stream (VGLite path format). */
typedef struct {
    float d[400];
    int n;
    float x0, y0, x1, y1;
} sc_path_t;

static void pb_reset(sc_path_t *p)
{
    p->n = 0;
    p->x0 = p->y0 = 1e9f;
    p->x1 = p->y1 = -1e9f;
}
static void pb_op(sc_path_t *p, uint32_t op) { memcpy(&p->d[p->n++], &op, 4); }
static void pb_pt(sc_path_t *p, float x, float y)
{
    p->d[p->n++] = x;
    p->d[p->n++] = y;
    if (x < p->x0) p->x0 = x;
    if (y < p->y0) p->y0 = y;
    if (x > p->x1) p->x1 = x;
    if (y > p->y1) p->y1 = y;
}
static void pb_move(sc_path_t *p, float x, float y) { pb_op(p, VLC_OP_MOVE); pb_pt(p, x, y); }
static void pb_line(sc_path_t *p, float x, float y) { pb_op(p, VLC_OP_LINE); pb_pt(p, x, y); }
static void pb_cubic(sc_path_t *p, float ax, float ay, float bx, float by, float x, float y)
{
    pb_op(p, VLC_OP_CUBIC);
    pb_pt(p, ax, ay);
    pb_pt(p, bx, by);
    pb_pt(p, x, y);
}
static void pb_end(sc_path_t *p) { pb_op(p, VLC_OP_END); }

static void pb_circle(sc_path_t *p, float cx, float cy, float r)
{
    const float k = 0.5522847f * r;
    pb_move(p, cx + r, cy);
    pb_cubic(p, cx + r, cy + k, cx + k, cy + r, cx, cy + r);
    pb_cubic(p, cx - k, cy + r, cx - r, cy + k, cx - r, cy);
    pb_cubic(p, cx - r, cy - k, cx - k, cy - r, cx, cy - r);
    pb_cubic(p, cx + k, cy - r, cx + r, cy - k, cx + r, cy);
    pb_op(p, VLC_OP_CLOSE);
}

static void pb_rrect(sc_path_t *p, float x, float y, float w, float h, float r)
{
    const float k = 0.5522847f * r;
    pb_move(p, x + r, y);
    pb_line(p, x + w - r, y);
    pb_cubic(p, x + w - r + k, y, x + w, y + r - k, x + w, y + r);
    pb_line(p, x + w, y + h - r);
    pb_cubic(p, x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h);
    pb_line(p, x + r, y + h);
    pb_cubic(p, x + r - k, y + h, x, y + h - r + k, x, y + h - r);
    pb_line(p, x, y + r);
    pb_cubic(p, x, y + r - k, x + r - k, y, x + r, y);
    pb_op(p, VLC_OP_CLOSE);
}

/* star with n points around (0, 0): radii ro (points) and ri (between), first point up */
static void pb_star(sc_path_t *p, int n, float ro, float ri)
{
    int k;
    for (k = 0; k < 2 * n; k++) {
        int a = -90 + k * 180 / n;
        float r = (k & 1) ? ri : ro;
        if (k == 0)
            pb_move(p, r * cs(a), r * sn(a));
        else
            pb_line(p, r * cs(a), r * sn(a));
    }
    pb_op(p, VLC_OP_CLOSE);
}

static vg_lite_error_t path_init(vg_lite_path_t *vp, sc_path_t *p, vg_lite_quality_t q)
{
    memset(vp, 0, sizeof *vp);
    return vg_lite_init_path(vp, VG_LITE_FP32, q, (vg_lite_uint32_t)p->n * 4u, p->d, p->x0, p->y0, p->x1, p->y1);
}

static void fill(vg_lite_buffer_t *t, sc_path_t *p, vg_lite_fill_t rule, vg_lite_quality_t q, vg_lite_matrix_t *m,
                 vg_lite_blend_t blend, vg_lite_color_t c)
{
    vg_lite_path_t vp;
    CK(path_init(&vp, p, q));
    CK(vg_lite_draw(t, &vp, rule, m, blend, c));
    vg_lite_clear_path(&vp);
}

static void mat_at(vg_lite_matrix_t *m, float x, float y)
{
    vg_lite_identity(m);
    vg_lite_translate(x, y, m);
}

/* The scissor is GPU state, not a property of the target: off while drawing into an off-screen buffer. */
static void scissor_tile(const sc_rect_t *t) { CK(vg_lite_set_scissor(t->x, t->y, t->x + t->w, t->y + t->h)); }
static void scissor_off(void) { CK(vg_lite_set_scissor(-1, -1, -1, -1)); }

/* the tile: scissor on, background cleared */
static void tile_begin(vg_lite_buffer_t *fb, const sc_rect_t *t)
{
    vg_lite_rectangle_t r = {t->x, t->y, t->w, t->h};
    scissor_tile(t);
    CK(vg_lite_clear(fb, &r, col(TILE_BG, 255)));
}

/* ------------------------------------------------------------------------------------------- images */

static uint32_t g_pic32[PH][PW];               /* ARGB32 (A<<24 | R<<16 | G<<8 | B) */
static vg_lite_buffer_t g_pic;                 /* BGRA8888: the ARGB32 words in memory */
static vg_lite_buffer_t g_fmt[6];              /* page 4: ARGB8888, RGB565, ARGB4444, A8, INDEX_8, NV12 */
static vg_lite_buffer_t g_aa[2], g_pd[6], g_check, g_mask;
static uint32_t g_clut[256];

static uint32_t mix(uint32_t a, uint32_t b, int t256)   /* 0xRRGGBB, t in [0, 256] */
{
    uint32_t o = 0;
    int s;
    for (s = 0; s < 24; s += 8) {
        int ca = (int)(a >> s & 255u), cb = (int)(b >> s & 255u);
        o |= (uint32_t)(ca + (cb - ca) * t256 / 256) << s;
    }
    return o;
}

static int iabs(int v) { return v < 0 ? -v : v; }

/* A sunset landscape: sky gradient, sun with a glow, two mountain ridges, a perspective checker field. */
static void gen_picture(void)
{
    int x, y;
    for (y = 0; y < PH; y++)
        for (x = 0; x < PW; x++) {
            uint32_t c = mix(0x182c78, 0xf08c5a, y * 256 / 66);
            int dx = x - 90, dy = y - 46, d2 = dx * dx + dy * dy;
            if (d2 <= 169)
                c = 0xffecaa;
            else if (d2 < 420)
                c = mix(c, 0xffd890, (420 - d2) * 160 / 251);
            if (y > 44 + iabs(x % 32 - 16) && y < 72)
                c = mix(0x5a465f, 0x2e2440, (y - 44) * 256 / 28);        /* far ridge (B < 100: not keyed) */
            if (y > 58 + iabs((x + 10) % 48 - 24) / 2)
                c = mix(0x2f6a4c, 0x1d4433, (y - 58) * 256 / 38);        /* near hills */
            if (y >= 74) {                                               /* field */
                int z = 640 / (y - 66), cell = (x - 64) * 6 / (y - 66);
                int chk = ((z >> 2) + (cell >= 0 ? cell : cell - 1)) & 1;
                c = mix(chk ? 0x4f9a52 : 0x3a7a40, 0x1a3a22, (95 - y) * 256 / 22);
            }
            g_pic32[y][x] = 0xff000000u | c;
        }
}

static vg_lite_error_t alloc(vg_lite_buffer_t *b, int w, int h, vg_lite_buffer_format_t f)
{
    memset(b, 0, sizeof *b);
    b->width = w;
    b->height = h;
    b->format = f;
    return vg_lite_allocate(b);
}

static void clean(vg_lite_buffer_t *b) { sc_platform_cache_clean(b->memory, (uint32_t)(b->stride * b->height)); }

static void gen_formats(void)
{
    int x, y;
    CK(alloc(&g_fmt[0], PW, PH, VG_LITE_ARGB8888));     /* bytes A, R, G, B */
    CK(alloc(&g_fmt[1], PW, PH, VG_LITE_BGR565));       /* word R[15:11] G[10:5] B[4:0] */
    CK(alloc(&g_fmt[2], PW, PH, VG_LITE_BGRA4444));     /* word A[15:12] R G B[3:0] */
    CK(alloc(&g_fmt[3], PW, PH, VG_LITE_A8));
    CK(alloc(&g_fmt[4], PW, PH, VG_LITE_INDEX_8));
    CK(alloc(&g_fmt[5], PW, PH, VG_LITE_NV12));
    if (g_err != VG_LITE_SUCCESS)
        return;
    for (y = 0; y < PH; y++)
        for (x = 0; x < PW; x++) {
            uint32_t c = g_pic32[y][x], a = c >> 24, r = c >> 16 & 255u, g = c >> 8 & 255u, b = c & 255u;
            uint32_t l = (r * 77u + g * 150u + b * 29u) >> 8;
            uint8_t *p0 = (uint8_t *)g_fmt[0].memory + y * g_fmt[0].stride + x * 4;
            p0[0] = (uint8_t)a, p0[1] = (uint8_t)r, p0[2] = (uint8_t)g, p0[3] = (uint8_t)b;
            ((uint16_t *)((uint8_t *)g_fmt[1].memory + y * g_fmt[1].stride))[x] =
                (uint16_t)((r >> 3) << 11 | (g >> 2) << 5 | b >> 3);
            ((uint16_t *)((uint8_t *)g_fmt[2].memory + y * g_fmt[2].stride))[x] =
                (uint16_t)((a >> 4) << 12 | (r >> 4) << 8 | (g >> 4) << 4 | b >> 4);
            ((uint8_t *)g_fmt[3].memory)[y * g_fmt[3].stride + x] = (uint8_t)l;
            ((uint8_t *)g_fmt[4].memory)[y * g_fmt[4].stride + x] = (uint8_t)l;
            ((uint8_t *)g_fmt[5].memory)[y * g_fmt[5].stride + x] =
                (uint8_t)(((66 * (int)r + 129 * (int)g + 25 * (int)b + 128) >> 8) + 16);
        }
    for (y = 0; y < PH / 2; y++)                 /* NV12 chroma: U, V per 2 x 2 block (BT.601, limited range) */
        for (x = 0; x < PW / 2; x++) {
            int r = 0, g = 0, b = 0, i, j;
            uint8_t *uv = (uint8_t *)g_fmt[5].yuv.uv_memory + y * (int)g_fmt[5].yuv.uv_stride + x * 2;
            for (j = 0; j < 2; j++)
                for (i = 0; i < 2; i++) {
                    uint32_t c = g_pic32[2 * y + j][2 * x + i];
                    r += (int)(c >> 16 & 255u), g += (int)(c >> 8 & 255u), b += (int)(c & 255u);
                }
            r = (r + 2) / 4, g = (g + 2) / 4, b = (b + 2) / 4;
            uv[0] = (uint8_t)(((-38 * r - 74 * g + 112 * b + 128) >> 8) + 128);
            uv[1] = (uint8_t)(((112 * r - 94 * g - 18 * b + 128) >> 8) + 128);
        }
    g_fmt[3].apply_premult = 1;                  /* A8 = (a, 255, 255, 255): premultiplied before the tint */
    g_fmt[5].yuv.yuv2rgb = VG_LITE_YUV601;
    g_fmt[5].yuv.swizzle = VG_LITE_SWIZZLE_UV;
    for (x = 0; x < 6; x++)
        clean(&g_fmt[x]);
    sc_platform_cache_clean(g_fmt[5].yuv.uv_memory, g_fmt[5].yuv.uv_stride * (uint32_t)(PH / 2));
}

int sc_draw_init(void)
{
    int i, y;
    g_err = VG_LITE_SUCCESS;
    gen_picture();
    CK(alloc(&g_pic, PW, PH, VG_LITE_BGRA8888));
    if (g_err == VG_LITE_SUCCESS) {
        for (y = 0; y < PH; y++)
            memcpy((uint8_t *)g_pic.memory + y * g_pic.stride, g_pic32[y], PW * 4);
        g_pic.apply_premult = 1;                 /* colour-keyed texels (A = 0) vanish */
        clean(&g_pic);
    }
    gen_formats();
    for (i = 0; i < 2; i++)
        CK(alloc(&g_aa[i], 44, 71, VG_LITE_BGRA8888));
    for (i = 0; i < 6; i++)
        CK(alloc(&g_pd[i], 52, 64, VG_LITE_BGRA8888));
    CK(alloc(&g_check, 2, 2, VG_LITE_BGR565));
    if (g_err == VG_LITE_SUCCESS) {
        uint16_t *c = (uint16_t *)g_check.memory;
        c[0] = 0x4a69, c[1] = 0x2945;
        c = (uint16_t *)((uint8_t *)g_check.memory + g_check.stride);
        c[0] = 0x2945, c[1] = 0x4a69;
        clean(&g_check);
    }
    CK(vg_lite_create_masklayer(&g_mask, 176, 142));
    return g_err == VG_LITE_SUCCESS ? 0 : (int)g_err;
}

/* ------------------------------------------------------------------------------------------- page 1: paths */

static void p1_star(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms, vg_lite_fill_t rule, uint32_t rgb)
{
    sc_path_t p;
    vg_lite_matrix_t m;
    int k;
    pb_reset(&p);
    for (k = 0; k < 5; k++) {                    /* pentagram: every second vertex of a pentagon */
        int a = -90 + k * 144;
        if (k == 0)
            pb_move(&p, 62 * cs(a), 62 * sn(a));
        else
            pb_line(&p, 62 * cs(a), 62 * sn(a));
    }
    pb_op(&p, VLC_OP_CLOSE);
    pb_end(&p);
    mat_at(&m, (float)(t->x + t->w / 2), (float)(t->y + t->h / 2) + 4);
    vg_lite_rotate((float)(int)(ms * 30u / 1000u % 360u), &m);
    fill(fb, &p, rule, VG_LITE_HIGH, &m, VG_LITE_BLEND_SRC_OVER, col(rgb, 255));
}

static void p1_aa(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    static const vg_lite_quality_t q[2] = {VG_LITE_LOW, VG_LITE_HIGH};
    int i, k, rot = (int)(ms * 20u / 1000u % 360u);
    for (i = 0; i < 2; i++) {
        sc_path_t p;
        vg_lite_matrix_t m;
        scissor_off();
        CK(vg_lite_clear(&g_aa[i], NULL, col(TILE_BG, 255)));
        pb_reset(&p);
        for (k = 0; k < 3; k++) {                /* three thin blades */
            int a = k * 120;
            pb_move(&p, 0, 0);
            pb_line(&p, 19 * cs(a - 9), 19 * sn(a - 9));
            pb_line(&p, 19 * cs(a + 9), 19 * sn(a + 9));
            pb_op(&p, VLC_OP_CLOSE);
        }
        pb_circle(&p, 0, 26, 8);
        pb_end(&p);
        mat_at(&m, 22, 30);
        vg_lite_rotate((float)rot, &m);
        fill(&g_aa[i], &p, VG_LITE_FILL_NON_ZERO, q[i], &m, VG_LITE_BLEND_SRC_OVER, col(0x67ddbb, 255));
        scissor_tile(t);
        mat_at(&m, (float)(t->x + i * 88), (float)t->y);
        vg_lite_scale(2, 2, &m);                 /* enlarged 2 x, point sampled: the edge pixels show */
        CK(vg_lite_blit(fb, &g_aa[i], &m, VG_LITE_BLEND_NONE, 0, VG_LITE_FILTER_POINT));
    }
}

static void p1_linear(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    vg_lite_ext_linear_gradient_t g;
    vg_lite_color_ramp_t ramp[4] = {stop(0.0f, 0x67ddbb), stop(0.35f, 0x4f8cff), stop(0.7f, 0xa45cff),
                                    stop(1.0f, 0xffbd66)};
    vg_lite_linear_gradient_parameter_t gp;
    vg_lite_path_t vp;
    sc_path_t p;
    vg_lite_matrix_t m;
    int a = (int)(ms * 45u / 1000u % 360u);
    pb_reset(&p);
    pb_rrect(&p, 12, 12, (float)t->w - 24, (float)t->h - 24, 18);
    pb_end(&p);
    gp.X0 = 88 - 50 * cs(a), gp.Y0 = 71 - 50 * sn(a), gp.X1 = 88 + 50 * cs(a), gp.Y1 = 71 + 50 * sn(a);
    memset(&g, 0, sizeof g);
    mat_at(&m, (float)t->x, (float)t->y);
    CK(vg_lite_set_linear_grad(&g, 4, ramp, gp, VG_LITE_GRADIENT_SPREAD_REFLECT, 0));
    *vg_lite_get_linear_grad_matrix(&g) = m;
    CK(vg_lite_update_linear_grad(&g));
    CK(path_init(&vp, &p, VG_LITE_HIGH));
    CK(vg_lite_draw_linear_grad(fb, &vp, VG_LITE_FILL_NON_ZERO, &m, &g, 0, VG_LITE_BLEND_SRC_OVER,
                                VG_LITE_FILTER_LINEAR));
    vg_lite_clear_path(&vp);
    CK(vg_lite_clear_linear_grad(&g));
}

static void p1_radial(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    vg_lite_radial_gradient_t g;
    vg_lite_color_ramp_t ramp[4] = {stop(0.0f, 0xfff3d6), stop(0.25f, 0xffbd66), stop(0.6f, 0xff6b6b),
                                    stop(1.0f, 0x3a1c4a)};
    vg_lite_radial_gradient_parameter_t gp;
    vg_lite_path_t vp;
    sc_path_t p;
    vg_lite_matrix_t m;
    int a = (int)(ms * 72u / 1000u % 360u);
    pb_reset(&p);
    pb_circle(&p, 88, 71, 64);
    pb_end(&p);
    gp.cx = 88, gp.cy = 71, gp.r = 64, gp.fx = 88 + 40 * cs(a), gp.fy = 71 + 40 * sn(a);
    memset(&g, 0, sizeof g);
    mat_at(&m, (float)t->x, (float)t->y);
    CK(vg_lite_set_radial_grad(&g, 4, ramp, gp, VG_LITE_GRADIENT_SPREAD_PAD, 0));
    *vg_lite_get_radial_grad_matrix(&g) = m;
    CK(vg_lite_update_radial_grad(&g));
    CK(path_init(&vp, &p, VG_LITE_HIGH));
    CK(vg_lite_draw_radial_grad(fb, &vp, VG_LITE_FILL_NON_ZERO, &m, &g, 0, VG_LITE_BLEND_SRC_OVER,
                                VG_LITE_FILTER_LINEAR));
    vg_lite_clear_path(&vp);
    CK(vg_lite_clear_radial_grad(&g));
}

static void p1_pattern(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    static vg_lite_float_t dash[2] = {10, 7};
    vg_lite_path_t vp;
    sc_path_t p;
    vg_lite_matrix_t m, pm;
    pb_reset(&p);
    pb_star(&p, 6, 64, 36);
    pb_end(&p);
    mat_at(&m, (float)(t->x + t->w / 2), (float)(t->y + t->h / 2));
    vg_lite_rotate(-(float)(int)(ms * 12u / 1000u % 360u), &m);
    mat_at(&pm, (float)t->x - (float)(ms * 24u / 1000u % (unsigned)PW), (float)t->y - 4);
    vg_lite_scale(1.5f, 1.5f, &pm);               /* the picture scrolls through the star, repeated */
    CK(path_init(&vp, &p, VG_LITE_HIGH));
    CK(vg_lite_draw_pattern(fb, &vp, VG_LITE_FILL_NON_ZERO, &m, &g_pic, &pm, VG_LITE_BLEND_SRC_OVER,
                            VG_LITE_PATTERN_REPEAT, 0, 0, VG_LITE_FILTER_BI_LINEAR));
    vg_lite_clear_path(&vp);
    CK(path_init(&vp, &p, VG_LITE_HIGH));        /* the outline, dashed, the dashes crawl */
    CK(vg_lite_set_path_type(&vp, VG_LITE_DRAW_STROKE_PATH));
    CK(vg_lite_set_stroke(&vp, VG_LITE_CAP_ROUND, VG_LITE_JOIN_ROUND, 3.0f, 4.0f, dash, 2,
                          (float)(ms * 20u / 1000u % 17u), col(0xf2f6ed, 255)));
    CK(vg_lite_update_stroke(&vp));
    CK(vg_lite_draw(fb, &vp, VG_LITE_FILL_NON_ZERO, &m, VG_LITE_BLEND_SRC_OVER, 0));
    vg_lite_clear_path(&vp);
}

/* ------------------------------------------------------------------------------------------- page 2: blits */

/* The picture as a card (scale S) swinging about its vertical (axis 0) or horizontal (axis 1) centre line, seen in
 * perspective from distance f: a 3 x 3 homography, image texel (u, v) to target. With uc = S (u - 64),
 * vc = S (v - 48) and k = sin / f: axis 0: w = 1 + k uc, x w = cos uc + cx w, y w = vc + cy w; axis 1 likewise in v. */
static void card3d(vg_lite_buffer_t *fb, float cx, float cy, int deg, int axis)
{
    const float f = 220.0f, S = 1.25f;
    float c = cs(deg), k = sn(deg) / f;
    vg_lite_matrix_t m;
    memset(&m, 0, sizeof m);
    if (axis == 0) {
        float w0 = 1 - 64 * S * k;
        m.m[0][0] = (c + cx * k) * S, m.m[0][1] = 0, m.m[0][2] = -64 * c * S + cx * w0;
        m.m[1][0] = cy * k * S, m.m[1][1] = S, m.m[1][2] = -48 * S + cy * w0;
        m.m[2][0] = k * S, m.m[2][1] = 0, m.m[2][2] = w0;
    } else {
        float w0 = 1 - 48 * S * k;
        m.m[0][0] = S, m.m[0][1] = cx * k * S, m.m[0][2] = -64 * S + cx * w0;
        m.m[1][0] = 0, m.m[1][1] = (c + cy * k) * S, m.m[1][2] = -48 * c * S + cy * w0;
        m.m[2][0] = 0, m.m[2][1] = k * S, m.m[2][2] = w0;
    }
    m.scaleX = m.scaleY = S;
    CK(vg_lite_blit(fb, &g_pic, &m, VG_LITE_BLEND_SRC_OVER, 0, VG_LITE_FILTER_BI_LINEAR));
}

static void p2_rotate(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    vg_lite_matrix_t m;
    float s = 0.85f + 0.3f * sn((int)(ms * 90u / 1000u % 360u));
    mat_at(&m, (float)(t->x + t->w / 2), (float)(t->y + t->h / 2));
    vg_lite_rotate((float)(int)(ms * 40u / 1000u % 360u), &m);
    vg_lite_scale(s, s, &m);
    vg_lite_translate(-PW / 2, -PH / 2, &m);
    CK(vg_lite_blit(fb, &g_pic, &m, VG_LITE_BLEND_SRC_OVER, 0, VG_LITE_FILTER_BI_LINEAR));
}

static void p2_filter(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms, vg_lite_filter_t f)
{
    vg_lite_matrix_t m;                          /* 5.5 x of the sun and the ridge, panning slowly */
    float u0 = 70 + 10 * sn((int)(ms * 30u / 1000u % 360u)), v0 = 32;
    mat_at(&m, (float)t->x - u0 * 5.5f, (float)t->y - v0 * 5.5f);
    vg_lite_scale(5.5f, 5.5f, &m);
    CK(vg_lite_blit(fb, &g_pic, &m, VG_LITE_BLEND_SRC_OVER, 0, f));
}

/* ------------------------------------------------------------------------------------------- page 3: blending */

static void p3_porter_duff(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    static const vg_lite_blend_t modes[6] = {VG_LITE_BLEND_SRC_OVER, VG_LITE_BLEND_DST_OVER, VG_LITE_BLEND_SRC_IN,
                                             VG_LITE_BLEND_DST_IN, VG_LITE_BLEND_SUBTRACT, VG_LITE_BLEND_NONE};
    int i;
    float ox = 4 * sn((int)(ms * 90u / 1000u % 360u));
    for (i = 0; i < 6; i++) {
        sc_path_t p;
        vg_lite_matrix_t m;
        scissor_off();
        CK(vg_lite_clear(&g_pd[i], NULL, 0));                     /* transparent */
        pb_reset(&p);
        pb_circle(&p, 20, 22, 16);
        pb_end(&p);
        vg_lite_identity(&m);
        fill(&g_pd[i], &p, VG_LITE_FILL_NON_ZERO, VG_LITE_HIGH, &m, VG_LITE_BLEND_SRC_OVER, col(0x67ddbb, 255));
        pb_reset(&p);
        pb_rrect(&p, 18 + ox, 22, 28, 28, 5);
        pb_end(&p);
        fill(&g_pd[i], &p, VG_LITE_FILL_NON_ZERO, VG_LITE_HIGH, &m, modes[i], col(0xffbd66, 230));
        scissor_tile(t);
        mat_at(&m, (float)(t->x + 3 + (i % 3) * 58), (float)(t->y + 4 + (i / 3) * 70));
        CK(vg_lite_blit(fb, &g_pd[i], &m, VG_LITE_BLEND_SRC_OVER, 0, VG_LITE_FILTER_POINT));
    }
}

static void pic_fit(vg_lite_buffer_t *fb, const sc_rect_t *t, vg_lite_buffer_t *src, vg_lite_blend_t blend,
                    vg_lite_color_t c, vg_lite_filter_t f)
{
    vg_lite_matrix_t m;                          /* the picture filling the tile (1.4 x, centred) */
    mat_at(&m, (float)(t->x + t->w / 2), (float)(t->y + t->h / 2));
    vg_lite_scale(1.4f, 1.48f, &m);
    vg_lite_translate(-PW / 2, -PH / 2, &m);
    CK(vg_lite_blit(fb, src, &m, blend, c, f));
}

static void p3_svg(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    static const vg_lite_blend_t modes[6] = {SVG2_BLEND_MULTIPLY, SVG2_BLEND_SCREEN, SVG2_BLEND_DARKEN,
                                             SVG2_BLEND_LIGHTEN, SVG2_BLEND_DIFFERENCE, SVG2_BLEND_EXCLUSION};
    int i;
    pic_fit(fb, t, &g_pic, VG_LITE_BLEND_SRC_OVER, 0, VG_LITE_FILTER_BI_LINEAR);
    for (i = 0; i < 6; i++) {
        sc_path_t p;
        vg_lite_matrix_t m;
        float dy = 6 * sn((int)(ms * 120u / 1000u % 360u) + i * 60);
        pb_reset(&p);
        pb_circle(&p, 0, 0, 22);
        pb_end(&p);
        mat_at(&m, (float)(t->x + 30 + (i % 3) * 58), (float)(t->y + 36 + (i / 3) * 70) + dy);
        fill(fb, &p, VG_LITE_FILL_NON_ZERO, VG_LITE_HIGH, &m, modes[i], col(i & 1 ? 0x4fc3ff : 0xff6b6b, 255));
    }
}

static void p3_mask(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    vg_lite_path_t vp;
    sc_path_t p;
    vg_lite_matrix_t m;
    int a = (int)(ms * 60u / 1000u % 360u);
    CK(vg_lite_fill_masklayer(&g_mask, NULL, 0));
    pb_reset(&p);                                /* two spotlights circling */
    pb_circle(&p, 88 + 46 * cs(a), 71 + 30 * sn(a), 36);
    pb_circle(&p, 88 - 46 * cs(a), 71 - 30 * sn(a), 26);
    pb_end(&p);
    vg_lite_identity(&m);
    CK(path_init(&vp, &p, VG_LITE_HIGH));
    CK(vg_lite_render_masklayer(&g_mask, VG_LITE_UNION_MASK, &vp, VG_LITE_FILL_NON_ZERO, 0xff000000u, &m));
    vg_lite_clear_path(&vp);
    CK(vg_lite_set_masklayer(&g_mask, t->x, t->y));
    CK(vg_lite_enable_masklayer());
    pic_fit(fb, t, &g_pic, VG_LITE_BLEND_SRC_OVER, 0, VG_LITE_FILTER_BI_LINEAR);
    CK(vg_lite_disable_masklayer());
}

static void p3_color_key(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    vg_lite_color_key4_t key;
    vg_lite_path_t vp;
    sc_path_t p;
    vg_lite_matrix_t m, pm;
    pb_reset(&p);                                /* checkerboard behind the picture: a repeated 2 x 2 image */
    pb_rrect(&p, 0, 0, (float)t->w, (float)t->h, 0.01f);
    pb_end(&p);
    mat_at(&m, (float)t->x, (float)t->y);
    pm = m;
    vg_lite_scale(11, 11, &pm);
    CK(path_init(&vp, &p, VG_LITE_LOW));
    CK(vg_lite_draw_pattern(fb, &vp, VG_LITE_FILL_NON_ZERO, &m, &g_check, &pm, VG_LITE_BLEND_NONE,
                            VG_LITE_PATTERN_REPEAT, 0, 0, VG_LITE_FILTER_POINT));
    vg_lite_clear_path(&vp);
    memset(key, 0, sizeof key);                  /* the blue sky becomes transparent; the keyed range breathes */
    key[0].enable = 1;
    key[0].low_r = 0, key[0].low_g = 0, key[0].low_b = 100;
    key[0].high_r = (uint8_t)(110 + 60 * sn((int)(ms * 60u / 1000u % 360u))), key[0].high_g = 120;
    key[0].high_b = 255;
    key[0].alpha = 0;
    CK(vg_lite_set_color_key(key));
    pic_fit(fb, t, &g_pic, VG_LITE_BLEND_SRC_OVER, 0, VG_LITE_FILTER_POINT);
    key[0].enable = 0;
    CK(vg_lite_set_color_key(key));
}

static void p3_color_matrix(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    static const float sepia[3][3] = {{0.393f, 0.769f, 0.189f}, {0.349f, 0.686f, 0.168f}, {0.272f, 0.534f, 0.131f}};
    vg_lite_pixel_matrix_t pm;
    vg_lite_pixel_channel_enable_t on = {1, 1, 1, 1}, off = {0, 0, 0, 0};
    float f = 0.5f + 0.5f * sn((int)(ms * 60u / 1000u % 360u));   /* original <-> sepia */
    int o, j;
    memset(pm, 0, sizeof pm);
    pm[0] = 1;                                   /* row A: A' = A */
    for (o = 0; o < 3; o++)                      /* rows R, G, B: columns A, R, G, B, bias */
        for (j = 0; j < 3; j++)
            pm[5 * (o + 1) + 1 + j] = (1 - f) * (o == j ? 1.0f : 0.0f) + f * sepia[o][j];
    CK(vg_lite_set_pixel_matrix(pm, &on));
    pic_fit(fb, t, &g_pic, VG_LITE_BLEND_SRC_OVER, 0, VG_LITE_FILTER_BI_LINEAR);
    CK(vg_lite_set_pixel_matrix(pm, &off));     /* identity again */
}

static void p3_dither(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms)
{
    vg_lite_color_ramp_t ramp[2] = {stop(0.0f, 0x061018), stop(1.0f, 0x1c3c58)};
    vg_lite_linear_gradient_parameter_t gp = {0, 0, 0, 142};
    int i;
    (void)ms;
    for (i = 0; i < 2; i++) {                    /* a dark RGB565 gradient: banding left, dithered right */
        vg_lite_ext_linear_gradient_t g;
        vg_lite_path_t vp;
        sc_path_t p;
        vg_lite_matrix_t m;
        pb_reset(&p);
        pb_rrect(&p, (float)(i * 89), 0, 87, (float)t->h, 0.01f);
        pb_end(&p);
        mat_at(&m, (float)t->x, (float)t->y);
        memset(&g, 0, sizeof g);
        CK(vg_lite_set_linear_grad(&g, 2, ramp, gp, VG_LITE_GRADIENT_SPREAD_PAD, 0));
        *vg_lite_get_linear_grad_matrix(&g) = m;
        CK(vg_lite_update_linear_grad(&g));
        if (i)
            CK(vg_lite_enable_dither());
        CK(path_init(&vp, &p, VG_LITE_LOW));
        CK(vg_lite_draw_linear_grad(fb, &vp, VG_LITE_FILL_NON_ZERO, &m, &g, 0, VG_LITE_BLEND_NONE,
                                    VG_LITE_FILTER_LINEAR));
        vg_lite_clear_path(&vp);
        if (i)
            CK(vg_lite_disable_dither());
        CK(vg_lite_clear_linear_grad(&g));
    }
}

/* ------------------------------------------------------------------------------------------- page 4: formats */

static uint32_t heat(int v)                       /* palette ramp for the index image, 0xRRGGBB */
{
    static const uint32_t k[5] = {0x0a0a40, 0x6a1b9a, 0xe8572a, 0xffd34e, 0xfffbe8};
    int s = v * 4 / 256;
    return mix(k[s], k[s + 1], (v * 4 % 256));
}

static void p4_format(vg_lite_buffer_t *fb, const sc_rect_t *t, uint32_t ms, int i)
{
    vg_lite_matrix_t m;
    vg_lite_color_t c = 0;
    mat_at(&m, (float)(t->x + t->w / 2), (float)(t->y + t->h / 2));
    vg_lite_rotate(4 * sn((int)(ms * 60u / 1000u % 360u) + i * 50), &m);
    vg_lite_scale(1.3f, 1.3f, &m);
    vg_lite_translate(-PW / 2, -PH / 2, &m);
    if (i == 3) {                                /* A8: the paint colour through the alpha values */
        g_fmt[3].image_mode = VG_LITE_MULTIPLY_IMAGE_MODE;
        c = col(0x67ddbb, 255);
    } else if (i == 4) {                         /* index 8: the CLUT cycles */
        int k, sh = (int)(ms * 64u / 1000u);
        for (k = 0; k < 256; k++)
            g_clut[k] = 0xff000000u | heat((k + sh) & 255);
        CK(vg_lite_set_CLUT(256, g_clut));
    }
    CK(vg_lite_blit(fb, &g_fmt[i], &m, VG_LITE_BLEND_SRC_OVER, c,
                    i == 4 ? VG_LITE_FILTER_POINT : VG_LITE_FILTER_BI_LINEAR));
}

/* ------------------------------------------------------------------------------------------- pages */

int sc_draw_page(int page, vg_lite_buffer_t *fb, uint32_t t, const char **where)
{
    sc_rect_t card, r;
    int i;
    g_err = VG_LITE_SUCCESS;
    g_where = "";
    for (i = 0; i < 6; i++) {
        if (!sc_card(page, i, &card))
            continue;
        sc_tile_of(&card, &r);
        tile_begin(fb, &r);
        switch (page * 8 + i) {
        case 0: p1_star(fb, &r, t, VG_LITE_FILL_NON_ZERO, 0x67ddbb); break;
        case 1: p1_star(fb, &r, t, VG_LITE_FILL_EVEN_ODD, 0xffbd66); break;
        case 2: p1_aa(fb, &r, t); break;
        case 3: p1_linear(fb, &r, t); break;
        case 4: p1_radial(fb, &r, t); break;
        case 5: p1_pattern(fb, &r, t); break;
        case 8:   /* two cards swinging +-60 degrees, about the vertical and the horizontal axis */
            card3d(fb, (float)(r.x + r.w / 4), (float)(r.y + r.h / 2), (int)(60 * sn((int)(t * 72u / 1000u % 360u))), 0);
            card3d(fb, (float)(r.x + 3 * r.w / 4), (float)(r.y + r.h / 2),
                   (int)(55 * sn((int)(t * 54u / 1000u % 360u) + 90)), 1);
            break;
        case 9: p2_rotate(fb, &r, t); break;
        case 10: p2_filter(fb, &r, t, VG_LITE_FILTER_POINT); break;
        case 11: p2_filter(fb, &r, t, VG_LITE_FILTER_BI_LINEAR); break;
        case 12: p2_filter(fb, &r, t, VG_LITE_FILTER_GAUSSIAN); break;
        case 16: p3_porter_duff(fb, &r, t); break;
        case 17: p3_svg(fb, &r, t); break;
        case 18: p3_mask(fb, &r, t); break;
        case 19: p3_color_key(fb, &r, t); break;
        case 20: p3_color_matrix(fb, &r, t); break;
        case 21: p3_dither(fb, &r, t); break;
        default: p4_format(fb, &r, t, i); break;
        }
    }
    CK(vg_lite_set_scissor(0, 0, SC_W, SC_H));
    CK(vg_lite_finish());
    *where = g_where;
    return g_err == VG_LITE_SUCCESS ? 0 : (int)g_err;
}
