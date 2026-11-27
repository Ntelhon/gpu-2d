#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build the G2D feature showcase for Cheshire + G2D (docs/SHOWCASE.md): build/fpga/showcase/showcase.<variant>.elf
# (and .bin, the flat image OpenOCD loads) and expected.txt, the CRCs of the check frames rendered on the host's
# golden-model build (build/lvgl/sw/lvgl_demo_vg16, `make lvgl`).
#   variant board: UART 115200 (Genesys2), runs forever
#   variant sim:   UART 1562500 (SoC simulation), stops after SC_SIM_FRAMES frames of the run phase (default 1)
# Inputs: CHS_ROOT, RV_GCC_BIN (default from PATH), LVGL_DIR (default ~/tools/src/lvgl-9.6.0), JOBS (default 8),
#   SC_OUT (default build/fpga/showcase), SC_LLC_CACHE (default 1), SC_EXTRA_CFLAGS (e.g. the diagnostic build:
#   -DSC_DIAG_STEP_MS=33u -DSC_DIAG_PAGE=4, showcase_chs.c).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
CHS_ROOT=${CHS_ROOT:-$HOME/tools/src/cheshire}
LVGL_DIR=${LVGL_DIR:-$HOME/tools/src/lvgl-9.6.0}
JOBS=${JOBS:-8}
. "$(dirname "$0")/rv_gcc.sh"   # RV_GCC_BIN: a riscv64-unknown-elf-gcc that links RV64GC / LP64D
OUT=${SC_OUT:-$ROOT/build/fpga/showcase}
CC=$RV_GCC_BIN/riscv64-unknown-elf-gcc
HOST=$ROOT/build/lvgl/sw/lvgl_demo_vg16
[ -f "$LVGL_DIR/lvgl.h" ] || { echo "build_showcase_sw: LVGL not found at $LVGL_DIR (scripts/fetch_lvgl.sh)" >&2; exit 1; }
[ -x "$HOST" ] || { echo "build_showcase_sw: build the host showcase first (make lvgl): $HOST" >&2; exit 1; }
mkdir -p "$OUT"

make -s -C "$CHS_ROOT" CHS_SW_GCC_BINROOT="$RV_GCC_BIN" "$CHS_ROOT/sw/lib/libcheshire.a"
python3 "$ROOT/scripts/gen_vglite_stubs.py" "$ROOT/sw/include/vg_lite.h" "$OUT/vg_lite_stubs.c" \
  "$ROOT"/sw/driver/vg_lite/drv_*.c

ARCH="-march=rv64gc_zifencei -mabi=lp64d -mcmodel=medany -mstrict-align"
COMMON="$ARCH -O2 -std=gnu11 -ffp-contract=off -ffunction-sections -fdata-sections"
G2D_CFLAGS="$COMMON -I$ROOT/sw/include -I$ROOT/sw/include/generated -I$ROOT/sw/hal -I$ROOT/sw/lib/geom \
  -I$ROOT/sw/driver/vg_lite -I$CHS_ROOT/sw/include \
  -DG2D_BAREMETAL -DG2D_CSR_BASE=0x48000000u -DG2D_POOL_ADDR=0x81000000u -DG2D_POOL_BYTES=0x02000000u"
LV_CFLAGS="-I$LVGL_DIR -I$LVGL_DIR/include -I$ROOT/sw/apps/lvgl -I$ROOT/sw/apps/showcase \
  -DLV_CONF_INCLUDE_SIMPLE -DG2D_LV_VG=1 -DG2D_LV_DEPTH=16 -DG2D_LV_BAREMETAL=1"

# LVGL (MIT): every C source except the vendor VG-Lite driver (never built, docs/PROJECT_RULES.md), ThorVG and
# LVGL's VG-Lite simulator (C++, off in this configuration); compiled once, shared by both variants.
LO=$OUT/obj_lvgl
mkdir -p "$LO"
find "$LVGL_DIR/src" -name '*.c' ! -path '*/libs/vg_lite_driver/*' ! -path '*/libs/thorvg/*' \
  ! -path '*/debugging/vg_lite_tvg/*' | sort > "$OUT/lvgl_sources.txt"
export CC COMMON G2D_CFLAGS LV_CFLAGS LO ROOT LVGL_DIR
# shellcheck disable=SC2016
xargs -P "$JOBS" -I{} sh -c 'o="$LO/$(echo "{}" | sed "s|$LVGL_DIR/src/||; s|/|_|g; s|\.c$|.o|")";
  [ "$o" -nt "{}" ] && [ "$o" -nt "$ROOT/sw/apps/lvgl/lv_conf.h" ] && exit 0;
  $CC $COMMON $LV_CFLAGS -I$ROOT/sw/include -w -include "$ROOT/sw/apps/lvgl/g2d_lvgl_compat.h" -c "{}" -o "$o"' \
  < "$OUT/lvgl_sources.txt"
lv_objs=("$LO"/*.o)

for v in board sim; do
  baud=115200; frames=0
  if [ $v = sim ]; then baud=1562500; frames=${SC_SIM_FRAMES:-1}; fi
  O=$OUT/obj_$v
  mkdir -p "$O"
  objs=()
  for s in "$ROOT"/sw/driver/vg_lite/drv_*.c "$ROOT/sw/lib/geom/g2d_geom.c" "$ROOT/sw/hal/baremetal/g2d_hal_baremetal.c" \
           "$OUT/vg_lite_stubs.c"; do
    # shellcheck disable=SC2086
    $CC $G2D_CFLAGS -Wall -Wextra -c "$s" -o "$O/$(basename "${s%.*}").o"
    objs+=("$O/$(basename "${s%.*}").o")
  done
  for s in "$ROOT/sw/apps/showcase/showcase.c" "$ROOT/sw/apps/showcase/sc_draw.c" \
           "$ROOT/sw/apps/lvgl/control_panel.c" "$ROOT/sw/apps/showcase/showcase_chs.c"; do
    # shellcheck disable=SC2086
    $CC $G2D_CFLAGS $LV_CFLAGS -Wall -Wextra -Wno-cpp -DSC_UART_BAUD=${baud}u -DSC_MAX_FRAMES=${frames}u \
      -DSC_LLC_CACHE=${SC_LLC_CACHE:-1} ${SC_EXTRA_CFLAGS:-} -c "$s" -o "$O/$(basename "${s%.*}").o"
    objs+=("$O/$(basename "${s%.*}").o")
  done
  $CC $ARCH -static -nostartfiles -T"$ROOT/sw/apps/showcase/showcase_dram.ld" -L"$CHS_ROOT/sw/link" \
    -Wl,--gc-sections "${objs[@]}" "${lv_objs[@]}" "$CHS_ROOT/sw/lib/libcheshire.a" -lm -lc -lgcc \
    -o "$OUT/showcase.$v.elf"
  "$RV_GCC_BIN/riscv64-unknown-elf-objcopy" -O binary "$OUT/showcase.$v.elf" "$OUT/showcase.$v.bin"
  "$RV_GCC_BIN/riscv64-unknown-elf-size" "$OUT/showcase.$v.elf" | tail -1
done

# expected check frames: the host renders each page at the board's check time (showcase.h SC_CHECK_MS = frame 30)
python3 - "$HOST" "$OUT" <<'PY'
import os, subprocess, sys, tempfile, zlib
host, out = sys.argv[1], sys.argv[2]
lines = []
with tempfile.TemporaryDirectory() as tmp:
    for page in range(5):
        env = {**os.environ, "G2D_SHOWCASE_PAGE": str(page), "G2D_SHOWCASE_CHECK": "1"}
        p = subprocess.run([host, "showcase", "640", "480", "30", f"{tmp}/p", "30"], env=env, capture_output=True,
                           text=True)
        if p.returncode:
            sys.exit(f"build_showcase_sw: host check frame of page {page} failed:\n{p.stderr[-2000:]}")
        crc = zlib.crc32(open(f"{tmp}/p_0030.raw", "rb").read())
        lines.append(f"SHOWCASE_CHECK page={page} crc={crc:08x} err=0")
open(f"{out}/expected.txt", "w").write("\n".join(lines) + "\n")
print(f"build_showcase_sw: {out}/expected.txt")
PY
