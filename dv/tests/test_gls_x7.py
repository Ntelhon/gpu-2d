# SPDX-License-Identifier: Apache-2.0
"""Xilinx 7-series netlist simulation of the rasterizer (OPEN_QUESTIONS Q-FPGA-10): g2d_raster from the RTL through
sv2v and Yosys synth_xilinx -family xc7 (scripts/gls_x7.sh), simulated with Yosys' Xilinx primitive models on the
rasterizer unit bench (test_raster.py), bit-exact against the golden model.

It checks the mapping to DSP48E1, LUT RAM, SRL, carry chains and LUTs with an open synthesizer. Block RAMs are mapped
to LUT RAM (-nobram): Yosys' RAMB18E1 / RAMB36E1 models carry timing only. Vivado's own netlist with block RAMs needs
Vivado's simulation library (separate step). Opt-in (G2D_GLS_X7=1): synthesis + build take about 1 h 15 min."""

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/fpga/yosys_x7/raster"


def test_x7_raster():
    if os.environ.get("G2D_GLS_X7") != "1":
        pytest.skip("Xilinx netlist simulation is opt-in (G2D_GLS_X7=1, netlist from scripts/gls_x7.sh)")
    nl = OUT / "g2d_raster_x7_flat.v"
    if not nl.exists():
        pytest.skip("no xc7 rasterizer netlist (scripts/gls_x7.sh)")
    import runner
    runner.run("g2d_raster", "test_raster", params={}, tag="x7", sources=[nl, OUT / "xc7_cells.v"], with_sva=False,
               extra_build_args=["--no-timing", "-Wno-fatal", str(ROOT / "dv/tests/gls_x7.vlt")])
