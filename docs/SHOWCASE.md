# G2D feature showcase

An application that shows what the G2D IP does: live on the Genesys2 (Cheshire, VGA monitor) and on the host (golden
model) for previews and tests. Branch `feat-showcase`; it contains the cooling-loop panel of `feat-control-panel`
(merged, the generated preview PNG left out).

## Status (2026-11-25)

| Step | State |
|---|---|
| 1. Host app (`lvgl_demo_vg16 showcase`, `G2D_SHOWCASE_PAGE=<0..4>`) | Done; `test_showcase_pages` (every VGLite call succeeds, pages animate and differ) |
| 2. Live RTL | Done; `test_showcase_on_rtl`: two frames of every page byte-identical to the golden model (dw64) |
| 3. Bare metal on Cheshire (`make showcase-sw`) | Done (LVGL 9.6 for RV64, 520 KB code); SoC-simulation smoke run: check frames = expected.txt |
| 4. Package, `run_showcase.sh` (`make showcase-package`) | Done; board runs 1-3 by the user (below), all pages correct in run 3 |
| 5. Docs | README, FPGA.md §7, CHANGELOG |

Found on the way: perspective blits far from the target origin (page 2's card turning about its horizontal axis)
returned `VG_LITE_INVALID_ARGUMENT`; the driver now scales the inverse matrix's w row into its s1.30 range
(rendering.md §9.3 step 3, fixed on `main`).

Preview on the host: `G2D_SHOWCASE_PAGE=1 build/lvgl/sw/lvgl_demo_vg16 showcase 640 480 45 /tmp/p 0` writes
`/tmp/p_0045.raw` (RGB565, 640 × 480); without `G2D_SHOWCASE_PAGE` the pages change every 8 s of simulated time.

## Decisions (user, 2026-11-23)

| Question | Answer |
|---|---|
| Where it runs | Live on the board (bare metal on Cheshire, VGA output, pages cycling) and on the host (golden model) |
| How it draws | LVGL draws the frame, titles and statistics; each page has a demo area drawn directly with the VGLite API |
| Feature groups | Paths and gradients; blits and 2.5D; blending and effects; formats and performance |
| Control-panel branch | Kept as one page (the "real UI" page) |

## Board run 1 (2026-11-23) and what changed after it

Check frames 5 / 5 bit-exact; 6.0-8.8 fps with the GPU busy 11-20 %: the 50 MHz CVA6 was the limit (LVGL redrew the
whole screen every frame, the driver's path geometry runs on the CPU, the CPU polls while the GPU works).

- **Partial redraw**: the board renders with LVGL in DIRECT mode into a buffer that keeps its content; only changed
  areas are repainted (status strip, panel gauges, a new page), the demo areas after LVGL every frame. The host runner
  can do the same (`G2D_SHOWCASE_DIRECT=1`); `test_showcase_direct_mode_matches_full` checks every frame of all pages
  against the full redraw. That test found OPEN_QUESTIONS Q-API-31 (`vg_lite_blit_rect` rect offset), fixed in the
  driver in v2.2 (the rect's top-left texel at the matrix origin, as LVGL expects; rendering.md §7.2).
- **CPU time split** per frame on the status strip and the UART: `SHOWCASE_CPU page= frame_ms= cpu_ms= lvgl_ms=(gpu)
  demos_ms=(gpu) copy_ms=(gpu) vga_wait_ms=`: wall time of LVGL, the demo areas and the frame copy, each with the time
  spent waiting for the GPU (every driver wait, `g2d_platform_wait_irq`), and the wait for the display; `cpu_ms` is the
  frame minus both waits.

## Board run 2 (2026-11-25, partial redraw, package bfb0b0f)

Check frames 5 / 5 bit-exact. Frame rate per page (SHOWCASE_STATS / SHOWCASE_CPU, steady state):

| Page | fps | GPU busy | frame ms | CPU ms | Where the time goes |
|---|---|---|---|---|---|
| 1 Paths and gradients | 15.9-16.5 | 19 % | 61-63 | 53-55 | demo areas 53 ms (path geometry on the CPU), GPU 3.5 ms |
| 2 Blits and 2.5D | 57.5-59.5 | 75-78 % | 17 | 8 | display-rate (VGA 60 Hz); GPU busy most of the frame |
| 3 Blending and effects | 20.7-43.3 | 30-59 % | 23-48 | 14-39 | demo areas 12-39 ms (varies with the animation) |
| 4 Pixel formats | 57.5 | 70 % | 17 | 9 | display-rate |
| 5 Control panel | 12.5 | 7 % | 79 | 78 | LVGL 75 ms (CPU), and the picture flickered |

Page 5 flickered (gone and back several times a second): its 178 kpx per frame were less than the 307 kpx of the frame
copy alone. The copy into the display buffer is a GPU blit, and the scissor is GPU state: LVGL left its last clip area
set, and on the panel page no demo area reset it (the other pages end with the scissor off), so only that area was
copied and the two display buffers kept old content elsewhere. The check frames did not see it (they take the CRC of
the render buffer, before the copy). Fix: `showcase_present` (shared by the board and the host's DIRECT mode) turns
the scissor off before the copy, and `showcase_draw` leaves it off on every page. The host's DIRECT mode now copies
the frame with the GPU as the board does, so `test_showcase_direct_mode_matches_full` reproduced the fault (frame
990, page 5) and passes with the fix. Page 5's LVGL time (75 ms: the panel's gauges and charts redrawn by the CPU-side
LVGL code every frame) is the next performance item.

Board run 3 (2026-11-25, package 88415bc): page 5 steady, no flicker (user). (A run in between had the earlier
program loaded: `copy_ms=1.3` on page 5 is the sign of the old copy.) For investigations of this kind the board
program has a diagnostic build (`SC_EXTRA_CFLAGS="-DSC_DIAG_STEP_MS=33u -DSC_DIAG_PAGE=<page>"` for
`build_showcase_sw.sh`, SoC simulation): virtual time as on the host and per-frame CRCs of the render and display
buffers (`SHOWCASE_DIAG`), comparable with the host's DIRECT-mode frames.

## Pages

640 × 480 RGB565 (the format `axi_vga` scans out). Every page: a title bar (page name, page n / N) and a status bar
(frame rate, GPU busy share, draws and pixels per frame from the performance counters; `--` on the host model, which
has no cycle counts).

1. **Paths and gradients**: a rotating star drawn with the non-zero and the even-odd fill rule side by side; the same
   curve at the four quality levels (anti-aliasing), enlarged; linear gradient; radial gradient with a moving focal
   point; image paint on a path; a dashed stroke.
2. **Blits and 2.5D**: a generated picture on a card that turns in perspective (3 × 3 matrix), rotation and scaling;
   point, bilinear and Gaussian sampling of the same enlarged image side by side.
3. **Blending and effects**: Porter-Duff and SVG blend modes as a grid; an A8 mask layer revealing an image; colour
   key; colour matrix (grey, sepia); gamma; dithering of an RGB565 gradient on / off.
4. **Formats**: one source picture in ARGB8888, RGB565, ARGB4444, A8 (tinted), L8, indexed 4 / 8-bit with a CLUT and
   YUV (NV12, YUY2), each blitted into the frame.
5. **Cooling loop**: the control panel of `feat-control-panel` (gauges, alarm, history) as an everyday LVGL UI.

Images are generated at start-up by code (no binary assets in git).

## Architecture

| Part | Files |
|---|---|
| Pages, LVGL UI, page switching | `sw/apps/showcase/showcase.c`, `showcase.h` |
| VGLite demo areas (one function per page) and the images generated at start-up (picture, YUV, indexed) | `sw/apps/showcase/sc_draw.c` |
| Host runner | `sw/apps/lvgl/main.c` mode `showcase` (simulated time, frames dumped as in the other demos) |
| Board runner | `sw/apps/showcase/showcase_chs.c`: LVGL on the bare-metal HAL, VGA double buffer, real time, UART keys (`n` / `p` page, space pause), statistics over the UART |
| Board build / package / run | `fpga/scripts/build_showcase_sw.sh`, `package_showcase.sh`, `run_showcase.sh` (`--program` as the other run scripts); `make showcase-sw`, `make showcase-package` |
| Board linker script (program in DRAM) | `sw/apps/showcase/showcase_dram.ld` |
| Preview | `scripts/showcase_preview.py`: all pages from the host build (golden model) as one animated PNG, `docs/img/showcase.png` (shown in the README) |

The demo areas are drawn after LVGL has rendered the frame, into the same frame buffer, every frame. The board
runner uses the standard board bitstream (`FPGA_TRIM_MASK=6`, VGA kept); no new bitstream.

## Verification

- Host: every page renders with every VGLite call returning success (no `NOT_SUPPORT`); the cooling-loop alarm test.
- Live RTL (`dv/live`): frames of every page bit-exact against the golden model (as `test_lvgl_frames_on_rtl`).
- Board: a check mode at start-up renders the first frame of every page with simulated time and the statistics hidden
  and prints its CRC; `run_showcase.sh` compares them with the host's (expected file in the package), then the demo
  runs freely.

## Steps (plan)

1. Host app: pages, demo areas, assets, host runner, preview, host tests.
2. Live RTL bit-exact test of the pages.
3. Bare-metal build: LVGL for RV64 on the bare-metal HAL, `showcase_chs.c`, VGA, UART keys; a short SoC-simulation
   smoke run (first frame).
4. Package and `run_showcase.sh`; board run by the user.
5. Docs: README, FPGA.md, CHANGELOG, STATUS.

Assumptions (say if wrong): 640 × 480 RGB565 only; pages change every 8 s on the board; no keyboard (PS/2) needed.
