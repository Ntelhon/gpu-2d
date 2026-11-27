// SPDX-License-Identifier: Apache-2.0
/* G2D feature showcase, bare metal on Cheshire (Genesys2 board or the SoC simulation; docs/SHOWCASE.md).
 *
 *   start     UART at SC_UART_BAUD, LLC ways to cache (SC_LLC_CACHE), vg_lite and LVGL (VG-Lite draw unit, RGB565)
 *   check     every page rendered once at page time SC_CHECK_MS with the fixed status line SC_CHECK_STATUS; the
 *             CRC-32 of each frame goes to the UART ("SHOWCASE_CHECK page=<p> crc=<crc> err=<vg_lite error>"), to be
 *             compared with the host's frames (the same page, page time and status line on the golden model)
 *   run       the pages cycle every SC_PAGE_MS in real time (CLINT); UART keys: n / p next / previous page, space
 *             pause, s statistics now. The status strip shows frame rate, GPU busy share, draws and pixels per frame
 *             from G2D's performance counters; the UART gets the same every SC_STATS_MS ("SHOWCASE_STATS ...").
 *             SC_MAX_FRAMES > 0 (SoC simulation) stops after that many frames ("SHOWCASE_END").
 *   redraw    LVGL renders in DIRECT mode into a render buffer that keeps its content, so it repaints only what
 *             changed (status strip, panel gauges, a new page); the demo areas are drawn after it every frame.
 *   timing    per frame: LVGL, demo areas, frame copy, waits for the GPU (every driver wait goes through
 *             g2d_platform_wait_irq) and for the display; on the status strip and the UART ("SHOWCASE_CPU ...").
 *   video     LVGL and the demo areas render into one buffer; the GPU copies each finished frame into whichever of
 *             two display buffers axi_vga is not scanning out and the display flips to it. axi_vga takes a new start
 *             address at the next frame (fpga/cheshire/axi_vga_g2d), and its frame counter (debug register 0x50)
 *             tells when the previous display buffer is free again. 640 x 480 RGB565, ~60 Hz (SoC clock / 2).
 *   caches    CVA6's `fence` writes back and invalidates the whole D-cache (sw/hal/baremetal); the HAL fences before
 *             every kick, and LVGL's draw-buffer cache hooks fence as well. */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

#include "dif/clint.h"
#include "dif/uart.h"
#include "params.h"
#include "regs/cheshire.h"
#include "util.h"

#include "g2d_regs.h"
#include "lvgl.h"
#include "showcase.h"
#include "src/draw/lv_draw_buf_private.h"

#ifndef SC_UART_BAUD
#define SC_UART_BAUD 115200u
#endif
#ifndef SC_LLC_CACHE
#define SC_LLC_CACHE 1         /* LLC ways as cache (as DOOM): LVGL's CPU work is several times faster */
#endif
#ifndef SC_DIAG_STEP_MS
/* > 0: diagnostic build (SoC simulation): virtual time, this many ms per frame from 0, on page SC_DIAG_PAGE, no check
 * frames, the host's status text, and after every frame "SHOWCASE_DIAG frame= page_ms= render= disp=" (CRC-32 of the
 * render buffer and of the display buffer it was copied to): comparable with the host's frames (lvgl_demo_vg16
 * showcase, G2D_SHOWCASE_PAGE, G2D_SHOWCASE_DIRECT=1, 33 ms per frame). */
#define SC_DIAG_STEP_MS 0u
#endif
#ifndef SC_DIAG_PAGE
#define SC_DIAG_PAGE 0
#endif
#ifndef SC_MAX_FRAMES
#define SC_MAX_FRAMES 0u       /* 0: run forever */
#endif
#ifndef SC_STATS_MS
#define SC_STATS_MS 5000u
#endif
#ifndef G2D_CSR_BASE
#define G2D_CSR_BASE 0x48000000u   /* fpga/cheshire/g2d_chs_pkg.sv G2dCsrBase */
#endif
#define LLC_CFG_BASE 0x03001000u   /* __llc_base_addr__ (Cheshire sw/link/cheshire_addrs.ldh) */

#define FB_BYTES (SC_W * SC_H * 2u)

/* Frame buffers at fixed DRAM addresses above the G2D pool [0x8100_0000, 0x8300_0000), not in .bss: every frame
 * overwrites them, and start-up code zeroing 1.8 MB of .bss costs tens of minutes in the SoC simulation. */
#ifndef SC_FB_BASE
#define SC_FB_BASE 0x84000000u
#endif
static uint8_t *const g_render = (uint8_t *)(uintptr_t)SC_FB_BASE;
static uint8_t *const g_disp[2] = {(uint8_t *)(uintptr_t)(SC_FB_BASE + 0x100000u),
                                   (uint8_t *)(uintptr_t)(SC_FB_BASE + 0x200000u)};

static const uint32_t k_max_frames = SC_MAX_FRAMES;
static uint64_t g_rtc_hz = 1000000u;
static uint32_t g_ms;               /* LVGL tick */
static uint32_t g_page_ms;
static int g_check = 1;             /* check mode: CRC the rendered frame instead of showing it */
static uint32_t g_crc;
static int g_err;
static const char *g_where = "";
static int g_shown = -1;            /* display buffer axi_vga was last given */
static uint64_t g_gpu_wait;         /* CLINT ticks spent waiting for the GPU (g2d_platform_wait_irq) */
static uint64_t g_vga_wait;         /* CLINT ticks spent waiting for axi_vga to take the last frame */
static uint32_t g_flip_frame;       /* axi_vga frame counter at that flip */

/* ------------------------------------------------------------------------------------------ platform */

static uint32_t now_ms(void) { return (uint32_t)(clint_get_mtime() * 1000u / g_rtc_hz); }
static uint32_t tick_cb(void) { return g_ms; }

static uint32_t csr(uint32_t off) { return *(volatile uint32_t *)(uintptr_t)(G2D_CSR_BASE + off); }
static void csr_wr(uint32_t off, uint32_t v) { *(volatile uint32_t *)(uintptr_t)(G2D_CSR_BASE + off) = v; }

static void sc_fence(void) { __asm__ volatile("fence" ::: "memory"); }
static void lv_cache_cb(const lv_draw_buf_t *b, const lv_area_t *a) { (void)b; (void)a; sc_fence(); }
void sc_platform_cache_clean(void *p, uint32_t bytes) { (void)p; (void)bytes; sc_fence(); }

static uint32_t crc_tab[256];
static uint32_t crc32(const uint8_t *p, uint32_t n)
{
    uint32_t c = 0xFFFFFFFFu, i;
    if (!crc_tab[1]) {
        for (i = 0; i < 256; i++) {
            uint32_t v = i;
            int k;
            for (k = 0; k < 8; k++)
                v = (v >> 1) ^ (0xEDB88320u & (0u - (v & 1u)));
            crc_tab[i] = v;
        }
    }
    for (i = 0; i < n; i++)
        c = crc_tab[(c ^ p[i]) & 0xFFu] ^ (c >> 8);
    return ~c;
}

/* axi_vga registers (Cheshire sw/include/regs/axi_vga.h offsets; G2D fork debug window at 0x40) */
#define VGA_CONTROL 0x00u
#define VGA_CLK_DIV 0x04u
#define VGA_H_VISIBLE 0x08u
#define VGA_H_FRONT 0x0Cu
#define VGA_H_SYNC 0x10u
#define VGA_H_BACK 0x14u
#define VGA_V_VISIBLE 0x18u
#define VGA_V_FRONT 0x1Cu
#define VGA_V_SYNC 0x20u
#define VGA_V_BACK 0x24u
#define VGA_START_LO 0x28u
#define VGA_START_HI 0x2Cu
#define VGA_FRAME_SIZE 0x30u
#define VGA_BURST_LEN 0x34u
#define VGA_DBG_FRAMES 0x50u      /* vertical sync pulses */

static volatile uint32_t *vga(uint32_t off) { return (volatile uint32_t *)((uintptr_t)&__vga_base_addr__ + off); }

static void vga_on(const uint8_t *fb)
{
    *vga(VGA_CONTROL) = 0;
    *vga(VGA_CLK_DIV) = 2;           /* 640 x 480 at ~59.5 Hz from the 50 MHz SoC clock, VESA porches */
    *vga(VGA_H_VISIBLE) = SC_W;
    *vga(VGA_H_FRONT) = 16;
    *vga(VGA_H_SYNC) = 96;
    *vga(VGA_H_BACK) = 48;
    *vga(VGA_V_VISIBLE) = SC_H;
    *vga(VGA_V_FRONT) = 10;
    *vga(VGA_V_SYNC) = 2;
    *vga(VGA_V_BACK) = 33;
    *vga(VGA_START_LO) = (uint32_t)(uintptr_t)fb;
    *vga(VGA_START_HI) = 0;
    *vga(VGA_FRAME_SIZE) = FB_BYTES;
    *vga(VGA_BURST_LEN) = 15;
    *vga(VGA_CONTROL) = 1;
}

static void llc_to_cache(void)
{
    volatile uint32_t *llc = (volatile uint32_t *)(uintptr_t)LLC_CFG_BASE;
    llc[0] = 0;                      /* CFG_SPM_LOW / HIGH: no way as scratchpad */
    llc[1] = 0;
    llc[4] = 1;                      /* COMMIT_CFG */
}

/* ------------------------------------------------------------------------------------------ display */

static vg_lite_buffer_t fb_desc(uint8_t *p)
{
    vg_lite_buffer_t b;
    memset(&b, 0, sizeof b);
    b.width = SC_W;
    b.height = SC_H;
    b.stride = SC_W * 2;
    b.format = VG_LITE_BGR565;
    b.memory = p;
    b.address = (uint32_t)(uintptr_t)p;
    return b;
}

/* the finished frame to the display buffer axi_vga is not scanning out, then flip */
static void present(void)
{
    vg_lite_buffer_t src = fb_desc(g_render), dst;
    int d = g_shown < 0 ? 0 : g_shown ^ 1;
    if (g_shown >= 0) {
        uint64_t t0 = clint_get_mtime();
        while (*vga(VGA_DBG_FRAMES) == g_flip_frame) {}   /* d was on screen until axi_vga took g_shown */
        g_vga_wait += clint_get_mtime() - t0;
    }
    dst = fb_desc(g_disp[d]);
    if (showcase_present(&dst, &src) && !g_err) {
        g_err = -1;
        g_where = "present";
    }
    if (g_shown < 0)
        vga_on(g_disp[d]);
    else
        *vga(VGA_START_LO) = (uint32_t)(uintptr_t)g_disp[d];
    g_flip_frame = *vga(VGA_DBG_FRAMES);
    g_shown = d;
}

/* DIRECT mode: LVGL has written the changed areas into g_render; nothing to copy here */
static void flush_cb(lv_display_t *disp, const lv_area_t *area, uint8_t *px)
{
    (void)area;
    (void)px;
    lv_display_flush_ready(disp);
}

/* the demo areas over LVGL's frame */
static void draw_demos(void)
{
    vg_lite_buffer_t fb = fb_desc(g_render);
    const char *where;
    int e = showcase_draw(&fb, g_page_ms, &where);
    if (e && !g_err) {
        g_err = e;
        g_where = where;
    }
}

/* per-frame time split, CLINT ticks summed over the statistics interval */
typedef struct {
    uint64_t frame, lvgl, lvgl_gpu, demo, demo_gpu, copy, copy_gpu, vga;
} sc_times_t;

static uint32_t ms10(uint64_t ticks, uint32_t n)   /* average per frame in 0.1 ms */
{
    return (uint32_t)(ticks * 10000u / g_rtc_hz / (n ? n : 1u));
}

/* ------------------------------------------------------------------------------------------ main */

int main(void)
{
    lv_display_t *disp;
    lv_draw_buf_handlers_t *hs[3];
    uint32_t page_start, stats_t0, print_t0, stats_frames = 0, total = 0, fps10 = 0;
    uint32_t busy_pct = 0, draws_pf = 0, kpx_pf = 0, frozen_ms = 0;
    uint32_t c_frame = 0, c_lvgl = 0, c_demo = 0, c_copy = 0, c_gpu = 0, c_vga = 0, c_cpu = 0;
    sc_times_t acc;
    char shown_status[192] = "";
    uint64_t core_hz;
    int page = 0, paused = 0, i;
    char status[192];

    g_rtc_hz = CHS_REGS->rtc_freq.f.ref_freq;
    core_hz = clint_get_core_freq(g_rtc_hz, 2500);
    uart_init(&__uart_base_addr__, (core_hz + 50000u) / 100000u * 100000u, SC_UART_BAUD);
    printf("SHOWCASE_BOOT core_hz=%lu\n", (unsigned long)core_hz);
    if (SC_LLC_CACHE)
        llc_to_cache();
    if (vg_lite_init(SC_W, SC_H) != VG_LITE_SUCCESS) {
        printf("SHOWCASE_ERROR vg_lite_init\n");
        return 1;
    }
    csr_wr(G2D_CSR_PERF_CTRL, G2D_CSR_PERF_CTRL_EN_MASK | G2D_CSR_PERF_CTRL_CLEAR_MASK);

    lv_init();
    lv_tick_set_cb(tick_cb);
    hs[0] = lv_draw_buf_get_handlers();
    hs[1] = lv_draw_buf_get_font_handlers();
    hs[2] = lv_draw_buf_get_image_handlers();
    for (i = 0; i < 3; i++) {
        hs[i]->invalidate_cache_cb = lv_cache_cb;
        hs[i]->flush_cache_cb = lv_cache_cb;
    }
    disp = lv_display_create(SC_W, SC_H);
    lv_display_set_buffers(disp, g_render, NULL, FB_BYTES, LV_DISPLAY_RENDER_MODE_DIRECT);
    lv_display_set_flush_cb(disp, flush_cb);
    if ((i = showcase_create()) != 0) {
        printf("SHOWCASE_ERROR showcase_create vg_lite error %d\n", i);
        return 1;
    }

    /* check mode: one frame per page at a fixed page time, CRC to the UART */
    showcase_set_status(SC_CHECK_STATUS);
    for (i = 0; i < (SC_DIAG_STEP_MS ? 0 : SC_PAGES); i++) {
        g_err = 0;
        g_ms = SC_CHECK_MS;
        g_page_ms = SC_CHECK_MS;
        showcase_set_page(i);
        showcase_update(g_page_ms);
        lv_timer_handler();
        lv_refr_now(disp);
        draw_demos();
        sc_fence();                  /* drop stale lines: the CPU reads what the GPU wrote */
        g_crc = crc32(g_render, FB_BYTES);
        printf("SHOWCASE_CHECK page=%d crc=%08x err=%d%s%s\n", i, (unsigned)g_crc, g_err, g_err ? " at " : "",
               g_err ? g_where : "");
    }
    g_check = 0;
    g_err = 0;

    printf("SHOWCASE_RUN pages=%d page_ms=%u (keys: n next, p previous, space pause, s stats)\n", SC_PAGES,
           (unsigned)SC_PAGE_MS);
    page_start = stats_t0 = print_t0 = SC_DIAG_STEP_MS ? 0u : now_ms();
    if (SC_DIAG_STEP_MS) {
        page = SC_DIAG_PAGE;
        showcase_set_status("G2D 2D / 2.5D GPU  |  640 x 480 RGB565  |  golden model (host)");
    }
    memset(&acc, 0, sizeof acc);
    csr_wr(G2D_CSR_PERF_CTRL, G2D_CSR_PERF_CTRL_EN_MASK | G2D_CSR_PERF_CTRL_CLEAR_MASK);
    for (;;) {
        uint64_t f0 = clint_get_mtime(), p0, g0;
        uint32_t t = SC_DIAG_STEP_MS ? (total + 1u) * SC_DIAG_STEP_MS : now_ms();
        int key = uart_read_ready(&__uart_base_addr__) ? uart_read(&__uart_base_addr__) : -1;
        if (key == 'n' || key == 'p') {
            page = (page + (key == 'n' ? 1 : SC_PAGES - 1)) % SC_PAGES;
            page_start = t;
            frozen_ms = 0;
        } else if (key == ' ') {
            paused = !paused;
            if (paused)
                frozen_ms = t - page_start;
            else
                page_start = t - frozen_ms;
        }
        if (!paused && t - page_start >= SC_PAGE_MS) {
            page = (page + 1) % SC_PAGES;
            page_start = t;
        }
        g_ms = t;
        g_page_ms = paused ? frozen_ms : t - page_start;
        showcase_set_page(page);
        showcase_update(g_page_ms);
        if (t - stats_t0 >= 1000u || key == 's') {   /* frame rate and GPU load over the last second */
            uint32_t dt = t - stats_t0 ? t - stats_t0 : 1u, n = stats_frames ? stats_frames : 1u;
            uint32_t busy, draws, px;
            csr_wr(G2D_CSR_PERF_CTRL, G2D_CSR_PERF_CTRL_EN_MASK | G2D_CSR_PERF_CTRL_SNAPSHOT_MASK);
            busy = csr(G2D_CSR_PERF_BUSY_CYCLES);
            draws = csr(G2D_CSR_PERF_DRAWS);
            px = csr(G2D_CSR_PERF_PIXELS_OUT);
            csr_wr(G2D_CSR_PERF_CTRL, G2D_CSR_PERF_CTRL_EN_MASK | G2D_CSR_PERF_CTRL_CLEAR_MASK);
            fps10 = stats_frames * 10000u / dt;
            busy_pct = (uint32_t)((uint64_t)busy * 100u / ((uint64_t)core_hz * dt / 1000u + 1u));
            draws_pf = draws / n;
            kpx_pf = px / n / 1000u;
            c_frame = ms10(acc.frame, n);
            c_lvgl = ms10(acc.lvgl, n);
            c_demo = ms10(acc.demo, n);
            c_copy = ms10(acc.copy, n);
            c_gpu = ms10(acc.lvgl_gpu + acc.demo_gpu + acc.copy_gpu, n);
            c_vga = ms10(acc.vga, n);
            c_cpu = c_frame > c_gpu + c_vga ? c_frame - c_gpu - c_vga : 0;
            if (key == 's' || t - print_t0 >= SC_STATS_MS) {
                printf("SHOWCASE_STATS page=%d fps=%u.%u gpu_busy=%u%% draws_per_frame=%u kpx_per_frame=%u frames=%u%s\n",
                       page, (unsigned)(fps10 / 10u), (unsigned)(fps10 % 10u), (unsigned)busy_pct,
                       (unsigned)draws_pf, (unsigned)kpx_pf, (unsigned)total, g_err ? " ERROR" : "");
                printf("SHOWCASE_CPU page=%d frame_ms=%u.%u cpu_ms=%u.%u lvgl_ms=%u.%u(gpu %u.%u) demos_ms=%u.%u(gpu %u.%u) "
                       "copy_ms=%u.%u(gpu %u.%u) vga_wait_ms=%u.%u\n",
                       page, (unsigned)(c_frame / 10u), (unsigned)(c_frame % 10u), (unsigned)(c_cpu / 10u),
                       (unsigned)(c_cpu % 10u), (unsigned)(c_lvgl / 10u), (unsigned)(c_lvgl % 10u),
                       (unsigned)(ms10(acc.lvgl_gpu, n) / 10u), (unsigned)(ms10(acc.lvgl_gpu, n) % 10u),
                       (unsigned)(c_demo / 10u), (unsigned)(c_demo % 10u), (unsigned)(ms10(acc.demo_gpu, n) / 10u),
                       (unsigned)(ms10(acc.demo_gpu, n) % 10u), (unsigned)(c_copy / 10u), (unsigned)(c_copy % 10u),
                       (unsigned)(ms10(acc.copy_gpu, n) / 10u), (unsigned)(ms10(acc.copy_gpu, n) % 10u),
                       (unsigned)(c_vga / 10u), (unsigned)(c_vga % 10u));
                print_t0 = t;
            }
            stats_t0 = t;
            stats_frames = 0;
            memset(&acc, 0, sizeof acc);
        }
        snprintf(status, sizeof status,
                 "page %d/%d%s | %u.%u fps | GPU busy %u%% | %u draws | frame %u ms: CPU %u, GPU wait %u, VGA wait %u",
                 page + 1, SC_PAGES, paused ? " (paused)" : "", (unsigned)(fps10 / 10u), (unsigned)(fps10 % 10u),
                 (unsigned)busy_pct, (unsigned)draws_pf, (unsigned)((c_frame + 5u) / 10u), (unsigned)((c_cpu + 5u) / 10u),
                 (unsigned)((c_gpu + 5u) / 10u), (unsigned)((c_vga + 5u) / 10u));
        if (!SC_DIAG_STEP_MS && strcmp(status, shown_status)) {      /* a new text invalidates the strip: only when it changed */
            showcase_set_status(status);
            strcpy(shown_status, status);
        }
        p0 = clint_get_mtime();
        g0 = g_gpu_wait;
        lv_timer_handler();
        lv_refr_now(disp);
        acc.lvgl += clint_get_mtime() - p0;
        acc.lvgl_gpu += g_gpu_wait - g0;
        p0 = clint_get_mtime();
        g0 = g_gpu_wait;
        draw_demos();
        acc.demo += clint_get_mtime() - p0;
        acc.demo_gpu += g_gpu_wait - g0;
        p0 = clint_get_mtime();
        g0 = g_gpu_wait;
        g_vga_wait = 0;
        present();
        acc.copy += clint_get_mtime() - p0 - g_vga_wait;
        acc.copy_gpu += g_gpu_wait - g0;
        acc.vga += g_vga_wait;
        acc.frame += clint_get_mtime() - f0;
        if (SC_DIAG_STEP_MS) {
            sc_fence();              /* the CPU reads what the GPU wrote */
            printf("SHOWCASE_DIAG frame=%u page_ms=%u render=%08x disp=%08x\n", (unsigned)(total + 1u),
                   (unsigned)g_page_ms, (unsigned)crc32(g_render, FB_BYTES), (unsigned)crc32(g_disp[g_shown], FB_BYTES));
        }
        if (g_err) {
            printf("SHOWCASE_ERROR page=%d vg_lite error %d at %s\n", page, g_err, g_where);
            g_err = 0;
        }
        stats_frames++;
        total++;
        if (k_max_frames && total >= k_max_frames)
            break;
    }
    printf("SHOWCASE_END frames=%u\n", (unsigned)total);
    uart_write_flush(&__uart_base_addr__);
    return 0;
}

/* ------------------------------------------------------------------------------------------ newlib */

extern char __bss_end;               /* showcase_dram.ld */
#define HEAP_END ((char *)0x80F00000u)  /* 1 MB below the stack at the top of the 16 MB program region */

int _write(int fd, const char *p, int n)
{
    int i;
    if (fd != 1 && fd != 2) {
        errno = EBADF;
        return -1;
    }
    for (i = 0; i < n; i++) {
        if (p[i] == '\n')
            uart_write_str(&__uart_base_addr__, (void *)"\r", 1);
        uart_write_str(&__uart_base_addr__, (void *)&p[i], 1);
    }
    return n;
}

void *_sbrk(ptrdiff_t inc)
{
    static char *brk;
    char *old;
    if (!brk)
        brk = &__bss_end;
    if (brk + inc > HEAP_END) {
        errno = ENOMEM;
        return (void *)-1;
    }
    old = brk;
    brk += inc;
    return old;
}

int _read(int fd, char *p, int n) { (void)fd; (void)p; (void)n; return 0; }
int _close(int fd) { (void)fd; return -1; }
int _fstat(int fd, struct stat *st) { (void)fd; st->st_mode = S_IFCHR; return 0; }
int _isatty(int fd) { (void)fd; return 1; }
int _lseek(int fd, int off, int whence) { (void)fd; (void)off; (void)whence; return 0; }
int _open(const char *name, int flags, int mode) { (void)name; (void)flags; (void)mode; errno = ENOENT; return -1; }
int _kill(int pid, int sig) { (void)pid; (void)sig; errno = EINVAL; return -1; }
int _getpid(void) { return 1; }
int _gettimeofday(void *tv, void *tz) { (void)tv; (void)tz; errno = ENOSYS; return -1; }

/* G2D HAL platform hooks (sw/hal/baremetal; the cache hooks' `fence` defaults are correct on CVA6) */
void g2d_platform_delay_us(uint32_t us)
{
    uint64_t end = clint_get_mtime() + ((uint64_t)us * g_rtc_hz + 999999u) / 1000000u;
    while (clint_get_mtime() < end) {}
}
int g2d_platform_time_us(uint64_t *us)
{
    *us = clint_get_mtime() * 1000000u / g_rtc_hz;
    return 1;
}
/* every driver wait for the GPU comes here (sw/hal/baremetal hal_wait): polled as the HAL default, timed */
void g2d_platform_wait_irq(uint32_t timeout_us)
{
    uint64_t t0 = clint_get_mtime();
    g2d_platform_delay_us(timeout_us < 10u ? timeout_us : 10u);
    g_gpu_wait += clint_get_mtime() - t0;
}
