# Changelog

All notable changes to G2D are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
releases are tagged on `main`. Detailed results, test reports and decisions per release are in `docs/STATUS.md` and
`docs/PHASES.md`.

## [Unreleased]

### Added
- Public release tooling: `scripts/repin_docs.py` (re-pins the documentation's GitHub links and the v2.3 manuals'
  baseline to another repository / commit, moving line anchors; `--verify`) and `scripts/publish_public.sh`
  (snapshot of `main` into the public repository; docs/PROJECT_RULES.md "Public release").
- `CITATION.cff` (Citation File Format 1.2.0; GitHub "Cite this repository") and a "Citing G2D" section with
  BibTeX and APA in the README; `scripts/tests/test_citation.py` keeps both on the latest release.
- v2.3 technical manuals (`docs/v2.3`): GPU IP User Guide, Integration Guide and Software Guide (Markdown sources
  and PDFs), their figures and generators, and the review records (traceability, discrepancy register, validation).
  Pinned to the `v2.3` release; reference checks: `hardware_reference.py --check`, `generate_reference.py --check`,
  `elaboration_audit.py`.

### Fixed
- v2.3 manuals and review records no longer link to the development log (`docs/HANDOFF.md`, not published):
  the links go to `docs/STATUS.md`, `docs/ASIC.md` and `docs/FPGA.md`.
- Documentation corrected against the RTL (docs/v2.3 discrepancy register D-01 .. D-12):
  - `spec/arch.md`: configuration writes are not posted (B after the write); READY is high during the core-reset
    delay (known deviation, integration rule until v2.4); memory table (pixel queue 256 × 119, edge state
    2 × 512 × 52, active list 1024 × 9, 45 048 B); `MAX_BURST_BYTES` at most 256 beats; RID -> RREADY is combinational.
  - `docs/ASIC.md`: the RID -> RREADY path does not follow AXI's no-combinational-path rule (it said AXI allows
    it); s12 / s13 synthesis area is standard cells only.
  - `docs/INTEGRATION.md`: HAL path `sw/hal`, unmeasured `FEATURES` area saving, R-channel register slice and the
    reset-window rule. `docs/PROGRAMMING.md`: Linux close does not drain, `SYNC` is `mb()`, pool address limit.
    `docs/FPGA.md`: FPG-18 repeat-sweep result.
- Planned RTL for v2.4: R-channel register slice (Q-RTL-1) and READY gating after reset (Q-RTL-11).

## [2.3] - 2026-11-26

### Added
- spec/bandwidth.md §8.1: re-measure of the v2.3 RTL against v2.2 (LVGL busy cycles +0.1 to +0.4 % in dw64 /
  dw128o8, up to +2.3 % in the dw128 test configuration; prf02 unchanged and passing).
- docs/ASIC.md "Cross-check: Design Compiler on FreePDK45": summary of an external synthesis of the v2.3 RTL at
  45 nm and 600 MHz (1.449 mm2 of logic without SRAMs, 57 403 flip-flops, WNS -0.47 ns, about 470 MHz at best;
  the worst path is AXI RID to RREADY). Q-RTL-1 updated.
- docs/ASIC.md "v2.3 layout p23b":
  - Second RTL round on IHP SG13G2: slow corner 45.3 MHz (p23a 41.6), typical 71.5 MHz, fast 104.6 MHz, hold met
    in all corners, 0 routing DRC, 0 XOR differences, 3255 antenna nets (p23a 3771).
  - All 250 slow-corner failing paths analysed (pre-route hold-delay cells and logic-only rasterizer paths).
  - Antenna breakdown.
- docs/REVIEW_2026-11-26.md (external review) with a response table: docs fixes for R-7, N-1 (AxPROT reset is
  Secure), N-4 (`stop_i` / `clr_i` rule) and N-6 (600 MHz wording).
- ASIC layout p23a (IHP SG13G2, docs/ASIC.md "v2.3 layout"): the routed netlist passes the gate-level path streams
  (defect 0 of p20e fixed), hold met in all corners (defect 1 fixed), slow-corner core clock 31.3 -> 41.6 MHz
  (defect 2 improved; typical 66.8 MHz, fast 101.9 MHz), GDS XOR clean. DRC / LVS still need a larger machine.

### Changed
- `g2d_dst_rd` (destination reader and the mask reader's byte reader): the span's beat count is computed on entry
  to the span queue and the read request leaves through a register slice, so no combinational path runs from the span
  queue through the read arbiter into the other read clients (the slow-corner critical path of the v2.0 ASIC layout).
  One more clock from span to request; results unchanged (spec/arch.md §6.3).
- ASIC timing, second round (docs/ASIC.md): the AXI read engine takes each client request through a register slice
  and splits bursts in two steps (calculate, then issue); `g2d_grad` has an input register (one stage more);
  `g2d_dst_rd` takes spans through a register slice. A few clocks more latency; throughput and results unchanged.
- `scripts/asic_ihp.py pnr --exclude-cell` (default `sg13g2_buf_1`): cells place and route may not use.
- `scripts/asic_ihp.py pnr`: repair after global routing on by default (`--no-post-grt` for the v2.0 flow), SRAM
  hold margin 1.3 ns, 3 detailed-routing threads, the memory-heavy steps skipped unless `--all-steps` (now also
  `Magic.DRC`, `KLayout.DRC`, `Magic.SpiceExtraction`, `Netgen.LVS`). `resume` restarts a run stopped before its
  first finished step and finds the next step by name; new `final --tag` hard-links the views into `final/` when
  LibreLane's copy runs out of disk.

## [2.2] - 2026-11-25

### Changed
- `vg_lite_blit_rect`: the matrix now maps the rect's top-left texel to its origin, as LVGL's VG-Lite unit and its
  simulator expect (rendering.md §7.2, OPEN_QUESTIONS Q-API-31). Driver only, hardware unchanged. Code that called
  `blit_rect` with a non-zero `rect.x / rect.y` and a matrix for the whole image must translate by `(rect.x, rect.y)`.
  LVGL's `LV_VG_LITE_DISABLE_BLIT_RECT_OFFSET` workaround is no longer set.
- `run_board.sh` and `run_doom.sh` no longer program the FPGA by default; `--program` does (`--no-program` is still
  accepted and does nothing).
- SPDX identifier of hardware descriptions corrected from `SHL-2.1` to `Apache-2.0 WITH SHL-2.1` (the SPDX licence
  list carries the Solderpad Hardware License v2.1 as an exception to Apache-2.0); `scripts/spdx.py --check` now
  rejects a hardware file with another identifier. The licence itself is unchanged.
- CI actions moved to their Node.js 24 releases (`actions/checkout@v5`, `actions/cache@v5`,
  `actions/setup-python@v6`).
- Repository documentation revised: README, LICENSE, THIRD_PARTY; new CONTRIBUTING, SECURITY, CHANGELOG, document
  index (`docs/README.md`) and GitHub issue / pull-request templates.

### Added
- G2D feature showcase (docs/SHOWCASE.md): five 640 × 480 pages (paths and gradients, blits and 2.5D, blending and
  effects, pixel formats, and the cooling-loop panel) drawn by LVGL and the VGLite API. Host: `lvgl_demo_vg16
  showcase`; live RTL: frames byte-identical to the golden model (`test_showcase_on_rtl`); board: `make
  showcase-sw`, `make showcase-package`, `run_showcase.sh` (check frames against the golden model's CRCs, then the
  pages on the VGA monitor with frame rate and GPU load).
- Showcase animation in the README (`docs/img/showcase.png`, animated PNG of all pages, generated from the golden
  model by `scripts/showcase_preview.py`).
- Vivado netlist simulation, used to find the FPGA path-rendering fault: `fpga/genesys2/export_raster.tcl` (Vivado's
  netlist of a module, out of context), `scripts/netsim_raster.py` (a unit bench on that netlist in Verilator, Vivado's
  block-RAM models adapted, the other primitives from Yosys, `dv/models/xc7_cells_yosys.v`), `scripts/vcd_diff.py`
  (first divergence between the RTL and netlist waveforms); open-synthesizer check `scripts/gls_x7.sh`.
- A 640 × 480 LVGL cooling-loop panel with a repeatable sensor trace and a high-temperature alarm.
- `LICENSES/SHL-0.51.txt` (licence of the `axi_vga` fork and the Cheshire patch).
- `make linux-image`: SD-card image of Cheshire's Linux for the Genesys2 with the G2D kernel driver, the G2D
  device-tree node and a self-test run at boot (`g2d-selftest`: the Linux HAL test on the real `/dev/g2d` against
  the golden model's CRCs); `scripts/tests/test_linux_image.py`. The buildroot builds and the board boot are not
  verified yet (OPEN_QUESTIONS Q-LNX-5).

### Fixed
- Showcase on the board: the control-panel page flickered, because the GPU frame copy into the display buffer ran with
  LVGL's last scissor still set; the copy now turns the scissor off (docs/SHOWCASE.md board run 2). The host's
  DIRECT-mode test copies the frame the same way, and caught it.
- Perspective blits and pattern draws far from the target origin (e.g. a card turning about its horizontal axis in
  the lower half of a 640 x 480 screen) returned `VG_LITE_INVALID_ARGUMENT`: the driver scaled the inverse matrix by
  the draw rectangle's corners only, which can leave the w row outside its s1.30 range. It now scales that row just
  into range (rendering.md §9.3 step 3); every matrix that worked before gives the same coefficients. The hardware
  is unchanged (exact for any coefficients): 102 such blits are byte-identical on the live RTL and the golden model.
- FPGA path rendering (Q-FPGA-10): Vivado 2024.2 built the rasterizer's parity-buffer read enable
  (`pass_par_q == 1'(b)` in a generate loop) inverted, so every path was drawn from empty edge state on the board.
  The enables are now decoded outside the loop; the same form in `g2d_wind_acc` is replaced as well.
  Board run 2026-11-23 of the fixed bitstream: every scene, LVGL, VGA and the IRQ test bit-exact.
- `vgl_scene` (test program): the paint colour of gradient draws (`gpaint`) was kept from one script to the next.
  The bare-metal FPGA test runs every script in one program, so in the DRAM-delay sweep `paths_1` drew its radial
  gradients with the paint colour `radial_1` had left (wrong CRC at every delay; the GPU drew what it was asked).
  Each script now starts with paint colour 0. New live-RTL test `test_scene_sequence_on_rtl`: scripts one after
  another on one GPU instance (`vgl_multi_live`, `G2D_LIVE_KEEP=1`), each checked against its own software run.
- `make fpga-package` refuses a bitstream whose build did not end with `G2D_IMPL_DONE` (timing not met or
  implementation failed); before, a bitstream kept for inspection could be packaged.
- FPGA software scripts pick a `riscv64-unknown-elf-gcc` that links RV64GC / LP64D (`fpga/scripts/rv_gcc.sh`) and
  rebuild Cheshire's objects when the compiler changes: with Vivado's environment, Xilinx Vitis' 32-bit compiler of
  the same name came first on PATH and `make fpga-sw` failed to link.
- FPGA: the untrimmed Cheshire with every G2D unit exceeds the XC7K325T by 491 LUTs; `make fpga` and
  `make fpga-package` take `FPGA_TRIM_MASK`, and board builds use `FPGA_TRIM_MASK=6` (iDMA and bus-error units off).
- Device tree for Cheshire (`sw/linux/dts/g2d-cheshire.dtsi`): `riscv,ndev = <58>` for the PLIC. Cheshire's
  `cheshire.dtsi` declares 51 sources, so Linux could not map the G2D interrupt (PLIC source 58).
- `test_linux_hal.c` runs on a real `/dev/g2d` as well as on the host's fake device (`g2d_hal_linux_fd()` in the
  Linux HAL).

## [2.1] - 2026-11-16

### Fixed
- `g2d_raster`: indexing with `~cur_q` was converted wrongly by sv2v 0.0.13.1 (the operand is widened before the
  NOT), so the synthesized netlist lost path draws. The inverted parity is now a 1-bit signal (`nxt_par`).

### Added
- `dv/tests/test_sv2v_equiv.py`: the rasterizer unit bench and a top-level subset on the sv2v output, in `make test`.
- Gate-level simulation of the IHP netlist runs the bench in black-box mode.

## [2.0] - 2026-11-16

### Added
- Driver: HAL interface v2 (lock hooks, interrupt-driven wait, 64-bit GPU addresses, timer), memory attribute and
  QoS API, faster stroke geometry (unit-circle tables, bit-exact with the previous output).
- FreeRTOS HAL with host and SoC-simulation tests.
- Linux kernel driver, uapi header, devicetree binding and user-space HAL.
- ASIC reference layout on IHP SG13G2 130 nm (LibreLane), signoff STA per corner, gate-level simulation
  (`docs/ASIC.md`, with its known defects).
- Programming manual (`docs/PROGRAMMING.md`) and closure of all open items (`docs/CLOSURE_V2.md`).

## [1.9] - 2026-11-12

### Added
- Configuration-bus adapters and generated top-level wrappers: AXI4, APB, AHB-Lite, OBI, PULP `reg_intf`,
  Wishbone, TileLink-UL.
- Memory attributes (AxCACHE / AxPROT / AxQOS) and a bandwidth throttle; interrupt level / pulse option.
- Memory wrappers for FPGA and ASIC, SDC template, FuseSoC core, Bender package, IP-XACT description, integration
  guide (`docs/INTEGRATION.md`).

## [1.8] - 2026-11-12

### Changed
- Board-readiness work on the Cheshire / Genesys2 platform: VGA scan-out fork with real bursts and debug counters,
  audit findings (`docs/AUDIT_2026-11.md`), SoC-simulation coverage of the board scenarios.

## [1.7] - 2026-10-27

### Changed
- Timing: G2D out-of-context on the Kintex-7 at 100 MHz met (fmax about 114 MHz) through added pipeline stages and
  register slices.
- Area: `FEATURES` parameter to remove optional units; a trimmed Cheshire with the full G2D fits the XC7K325T.
- Performance: more outstanding source-cache fills, edge-list setup overlap in the rasterizer, faster golden model.

## [1.6] - 2026-10-26 (including 1.6b)

### Added
- Mask layers, `vg_lite_scissor_rects` with several rectangles, OpenVG / SVG 2 / Porter-Duff blend families,
  stencil and recolour image modes, target mirroring, `vg_lite_blit2`.
- 3 x 3 Gaussian filter, YUV sources (NV12 / NV16 / NV24 / YV12 / YV16 / YV24 / YUY2 and alpha variants), colour
  unit (gamma, pixel matrix, colour transform), OpenVG sRGB / linear formats, 24-bit sources in hardware.
- Driver robustness: quiesce on error, sticky fault, per-buffer target list, fault-injection tests.

## [1.5] - 2026-10-24

### Added
- Image paint on vector paths; radial gradients with a focal point.

## [1.4] - 2026-10-24

### Added
- 4444 / 5551 / 2222 formats in every channel order, sub-byte alpha and luminance, indexed colour with a CLUT,
  dithering, exact wrap modes with border colour, gradient spread FILL, transparency mode.

## [1.3] - 2026-10-20

### Added
- Driver: elliptical arcs, path break, projective path matrices, dashed strokes, command-buffer and memory-pool
  configuration, frame delimiter.

## [1.2] - 2026-10-19

### Added
- Board readiness: DRAM latency model in the SoC simulation, latency probe, trimmed Cheshire variant, VGA output test
  with bit-exact capture.

## [1.1] - 2026-10-18

### Added
- Optional clock-domain crossings on the configuration and memory ports, with formal proof of the asynchronous FIFO.

## [1.0] - 2026-10-18

### Added
- First release: register map and generator, golden model, rectangle fill, transformed blits, blending, anti-aliased
  paths and gradients, VGLite driver with software and hardware backends, LVGL demonstrations, verification
  environment (cocotb, SVA, coverage, regression) and the Cheshire / Genesys2 FPGA integration.
