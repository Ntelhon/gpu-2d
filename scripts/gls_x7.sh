#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Xilinx 7-series netlist of the rasterizer g2d_raster for dv/tests/test_gls_x7.py (OPEN_QUESTIONS Q-FPGA-10):
# sv2v of the RTL, Yosys synth_xilinx -family xc7 -nobram (DSP48E1, LUT RAM, SRL, CARRY4 and LUTs as on the FPGA; block
# RAMs become LUT RAM because Yosys' RAMB18E1 / RAMB36E1 models carry timing only, no behaviour), then the simple
# cells (LUT, MUXF, FD*, CARRY4, INV, BUFG) flattened into logic; DSP / LUT RAM / SRL stay instances simulated with
# Yosys' xilinx/cells_sim.v models. Output: build/fpga/yosys_x7/raster/g2d_raster_x7_flat.v and xc7_cells.v.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$ROOT/build/fpga/yosys_x7/raster
SV2V=${SV2V:-$(command -v sv2v || echo "$HOME/tools/nix-profiles/sv2v/bin/sv2v")}
YOSYS=${YOSYS:-$(command -v yosys || ls /nix/store/*-yosys-0.*/bin/yosys 2>/dev/null | tail -n 1)}
[ -x "$SV2V" ] && [ -x "$YOSYS" ] || { echo "gls_x7: sv2v or yosys not found" >&2; exit 1; }
CELLS=$(dirname "$(dirname "$YOSYS")")/share/yosys/xilinx/cells_sim.v
[ -f "$CELLS" ] || { echo "gls_x7: no $CELLS" >&2; exit 1; }
mkdir -p "$OUT"
FILES=$(make -s --no-print-directory -C "$ROOT" -f Makefile -f <(printf 'g2d-print-rtl:\n\t@echo $(RTL_PKGS) $(RTL_SRCS)\n') \
        g2d-print-rtl)
(cd "$ROOT" && "$SV2V" -DSYNTHESIS --top=g2d_raster $FILES) > "$OUT/g2d_raster.v"
python3 - "$CELLS" "$OUT" <<'PY'
import re, sys
src = open(sys.argv[1]).read()
mods = {m.group(1): m.group(0) for m in re.finditer(r"^module\s+(\w+)\b.*?^endmodule", src, re.S | re.M)}
simple = ["LUT1", "LUT2", "LUT3", "LUT4", "LUT5", "LUT6", "MUXF7", "MUXF8", "FDRE", "FDCE", "FDSE", "FDPE", "CARRY4",
          "INV", "BUFG"]
hard = ["RAM32M", "RAM64M", "SRL16E", "SRLC32E", "DSP48E1"]
open(sys.argv[2] + "/simple_cells.v", "w").write("\n".join(mods[m] for m in simple))
open(sys.argv[2] + "/xc7_cells.v", "w").write("// Yosys xilinx/cells_sim.v models (ISC licence)\n" + "\n".join(mods[m] for m in hard))
PY
(cd "$OUT" && "$YOSYS" -q -l synth.log -p "read_verilog -sv g2d_raster.v; synth_xilinx -family xc7 -top g2d_raster -flatten \
  -noiopad -nobram; stat; write_verilog -noattr g2d_raster_x7.v; design -reset; read_verilog simple_cells.v; \
  read_verilog -lib xc7_cells.v; read_verilog g2d_raster_x7.v; hierarchy -top g2d_raster; proc; flatten; opt_clean -purge; \
  write_verilog -noattr g2d_raster_x7_flat.v")
echo "gls_x7: $OUT/g2d_raster_x7_flat.v"
