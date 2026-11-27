# Cooling-loop control panel

The `panel` mode renders a 640 × 480 instrument panel with LVGL. Two gauges display coolant temperature and line pressure. At 80 °C the status changes to HIGH TEMPERATURE and clears when the temperature falls below the threshold. Values come from a fixed eight-second synthetic trace sampled every 250 ms. The gauges interpolate between samples. The history shows the latest complete samples, seeded from the previous cycle at startup.

From the repository root, build the LVGL demos with the prerequisites in `docs/TOOLS.md`, then render a preview with Pillow installed in your Python environment.

```sh
make lvgl
python3 sw/apps/lvgl/preview_panel.py build/cooling-loop.png
```

Open the animated PNG in a browser to see the complete cycle (generated, not committed). To capture individual RGB565 framebuffers instead:

```sh
mkdir -p build/panel-frames
build/lvgl/sw/lvgl_demo_vg16 panel 640 480 240 build/panel-frames/frame 8
```

Each file is a tightly packed little-endian RGB565 image of 614400 bytes. At 33 ms of simulated time per frame, frames 8, 120 and 232 show normal operation, high temperature and recovery. The host uses the existing full-frame render mode. Its simulated frame interval does not measure GPU latency or physical display refresh. The `vg16` build exercises the G2D driver and golden-model HAL. Board replay can use the existing `scripts/fpga_lvgl.py --demo panel` flow with the Cheshire-linked build (see `docs/FPGA.md`).
